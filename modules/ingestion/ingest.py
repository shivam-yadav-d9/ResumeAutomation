"""Ingestion: safe ZIP extraction, Excel/CSV link detection, safe URL download."""
import ipaddress, re, socket, time, zipfile
from pathlib import Path
from urllib.parse import urlparse
import pandas as pd
import requests
from config import settings
from utils.helpers import safe_filename

MAGIC = {".pdf": [b"%PDF"], ".docx": [b"PK\x03\x04"]}


class IngestionError(Exception):
    pass


def magic_ok(path: Path) -> bool:
    ext = path.suffix.lower()
    if ext == ".txt":
        return True
    head = path.read_bytes()[:8]
    if ext == ".pdf":
        return head.startswith(MAGIC[".pdf"][0])
    if ext == ".docx":
        if not head.startswith(MAGIC[".docx"][0]):
            return False
        try:
            with zipfile.ZipFile(path) as package:
                package.getinfo("word/document.xml")
            return True
        except (KeyError, OSError, zipfile.BadZipFile):
            return False
    return False


# ---------- ZIP ----------
def extract_zip(zip_path, dest: Path) -> list[dict]:
    """Safely extract PDF/DOCX/TXT files; blocks path traversal and zip bombs."""
    dest = Path(dest).resolve()
    dest.mkdir(parents=True, exist_ok=True)
    out = []
    with zipfile.ZipFile(zip_path) as z:
        infos = [i for i in z.infolist() if not i.is_dir()]
        if len(infos) > settings.MAX_ZIP_FILES:
            raise IngestionError(f"ZIP has too many files ({len(infos)})")
        if sum(i.file_size for i in infos) > settings.MAX_ZIP_UNCOMPRESSED_MB * 1024 * 1024:
            raise IngestionError("ZIP uncompressed size exceeds limit (possible zip bomb)")
        for i, info in enumerate(infos):
            original = info.filename
            ext = Path(original).suffix.lower()
            if ext not in settings.ALLOWED_EXT or original.startswith("__MACOSX"):
                continue
            if info.file_size > settings.MAX_FILE_MB * 1024 * 1024:
                continue
            target = (dest / f"{i:05d}_{safe_filename(original)}").resolve()
            if dest not in target.parents:  # path traversal guard
                continue
            with z.open(info) as src, open(target, "wb") as dst:
                dst.write(src.read())
            if magic_ok(target):
                out.append({"path": target, "original_filename": original})
            else:
                target.unlink(missing_ok=True)
    return out


# ---------- Excel / CSV ----------
def read_tabular(file_or_path, filename: str) -> dict[str, pd.DataFrame]:
    if filename.lower().endswith((".xlsx", ".xlsm", ".xls")):
        sheets = pd.read_excel(file_or_path, sheet_name=None, dtype=str)
        if filename.lower().endswith((".xlsx", ".xlsm")):
            if hasattr(file_or_path, "seek"):
                file_or_path.seek(0)
            import openpyxl

            workbook = openpyxl.load_workbook(file_or_path, data_only=False)
            try:
                for sheet_name, df in sheets.items():
                    if sheet_name not in workbook.sheetnames:
                        continue
                    worksheet = workbook[sheet_name]
                    for row in worksheet.iter_rows(min_row=2):
                        df_row = row[0].row - 2
                        for cell in row[:len(df.columns)]:
                            target = _excel_link_target(cell)
                            if target:
                                if df_row >= len(df):
                                    df = df.reindex(range(df_row + 1))
                                    sheets[sheet_name] = df
                                df.iat[df_row, cell.column - 1] = target
            finally:
                workbook.close()
        return sheets
    return {"csv": pd.read_csv(file_or_path, dtype=str)}


def _excel_link_target(cell) -> str | None:
    if cell.hyperlink and cell.hyperlink.target:
        return cell.hyperlink.target
    if isinstance(cell.value, str):
        formula = re.match(r'^\s*=\s*HYPERLINK\s*\(\s*"((?:[^"]|"")*)"', cell.value, re.I)
        if formula:
            return formula.group(1).replace('""', '"')
    return None


def detect_url_columns(df: pd.DataFrame) -> list[str]:
    cols = []
    for c in df.columns:
        s = df[c].dropna().astype(str)
        if len(s) and (s.str.strip().str.match(r"^https?://", case=False).mean() >= 0.3):
            cols.append(c)
    return cols


def collect_links(sheets: dict[str, pd.DataFrame], mapping: dict[str, list[str]]) -> list[dict]:
    """mapping: sheet -> URL columns. Flags missing and duplicate links, keeps sheet + row."""
    rows, seen = [], set()
    for sheet, cols in mapping.items():
        df = sheets[sheet]
        for idx, r in df.iterrows():
            for c in cols:
                url = str(r[c]).strip() if pd.notna(r[c]) else ""
                status = "ok"
                if not url:
                    status = "missing"
                elif not re.match(r"^https?://", url, re.I):
                    status = "invalid"
                elif url in seen:
                    status = "duplicate"
                seen.add(url)
                rows.append({"sheet": sheet, "row": int(idx) + 2, "url": url, "url_status": status})
    return rows


# ---------- URL download ----------
def _is_public_host(host: str) -> bool:
    try:
        for info in socket.getaddrinfo(host, None):
            ip = ipaddress.ip_address(info[4][0])
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
                return False
        return True
    except Exception:
        return False


def normalize_drive_url(url: str) -> str:
    m = re.search(r"drive\.google\.com/file/d/([\w-]+)", url) or re.search(r"[?&]id=([\w-]+)", url)
    if "drive.google.com" in url and m:
        return f"https://drive.google.com/uc?export=download&id={m.group(1)}"
    return url


def _download_extension(filename: str, content_type: str, head: bytes) -> str:
    if head.startswith(b"%PDF"):
        return ".pdf"
    if head.startswith(b"PK\x03\x04"):
        return ".docx"

    content_type = content_type.lower().split(";", 1)[0].strip()
    if "pdf" in content_type:
        return ".pdf"
    if "wordprocessingml" in content_type or "officedocument.word" in content_type:
        return ".docx"
    if content_type == "text/plain":
        return ".txt"

    ext = Path(filename).suffix.lower()
    if ext in settings.ALLOWED_EXT:
        return ext
    if ext:
        raise IngestionError(f"unsupported type {ext}")
    raise IngestionError(f"unable to identify a supported resume file type ({content_type or 'unknown content type'})")


def download_url(url: str, dest_dir: Path) -> dict:
    """Download a public URL (SSRF-safe, size-limited, retried). Returns {path, original_filename}."""
    url = normalize_drive_url(url.strip())
    p = urlparse(url)
    if p.scheme not in ("http", "https") or not p.hostname:
        raise IngestionError("invalid URL")
    if not _is_public_host(p.hostname):
        raise IngestionError("blocked: host is private or unresolvable")
    dest_dir.mkdir(parents=True, exist_ok=True)
    last = None
    for attempt in range(settings.DOWNLOAD_RETRIES):
        target = None
        try:
            with requests.get(url, stream=True, timeout=settings.DOWNLOAD_TIMEOUT, allow_redirects=False) as r:
                if r.is_redirect:
                    loc = requests.compat.urljoin(url, r.headers.get("Location", ""))
                    if not _is_public_host(urlparse(loc).hostname or ""):
                        raise IngestionError("blocked redirect")
                    url = loc
                    continue
                if r.status_code in (401, 403):
                    raise IngestionError("access denied (private link needs authorization)")
                r.raise_for_status()
                cd = r.headers.get("Content-Disposition", "")
                name = (re.search(r'filename="?([^";]+)', cd) or [None, Path(p.path).name or "download"])[1]
                chunks = iter(r.iter_content(65536))
                first_chunk = next(chunks, b"")
                if not first_chunk:
                    raise IngestionError("empty download")
                ext = _download_extension(name, r.headers.get("Content-Type", ""), first_chunk)
                if ext == ".txt":
                    preview = first_chunk.lstrip()[:32].lower()
                    if "html" in r.headers.get("Content-Type", "").lower() or preview.startswith((b"<!doctype html", b"<html")):
                        raise IngestionError("HTML page returned instead of a resume file")
                stem = safe_filename(Path(name).stem if Path(name).suffix else name)
                stem = stem[:120].rstrip(" .") or "resume"
                target = dest_dir / f"{time.time_ns()}_{stem}{ext}"
                size, limit = len(first_chunk), settings.MAX_FILE_MB * 1024 * 1024
                if size > limit:
                    raise IngestionError("file too large")
                with open(target, "wb") as f:
                    f.write(first_chunk)
                    for chunk in chunks:
                        size += len(chunk)
                        if size > limit:
                            raise IngestionError("file too large")
                        f.write(chunk)
                if not magic_ok(target):
                    raise IngestionError("file content does not match its type (or HTML page returned)")
                return {"path": target, "original_filename": name}
        except IngestionError:
            if target:
                target.unlink(missing_ok=True)
            raise
        except Exception as e:
            if target:
                target.unlink(missing_ok=True)
            last = e
            time.sleep(1.5 ** attempt)
    raise IngestionError(f"download failed: {last}")
