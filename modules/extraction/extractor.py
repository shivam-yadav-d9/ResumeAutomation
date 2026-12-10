"""Text extraction: PDF (PyMuPDF, pdfplumber fallback), DOCX, TXT, OCR for scans."""
from pathlib import Path


def _pdf(path) -> dict:
    try:
        import pymupdf as fitz
    except ImportError:
        import fitz
    pages, method, ocr_conf = [], "pymupdf", None
    with fitz.open(path) as doc:
        for p in doc:
            pages.append(p.get_text("text"))
        n = len(doc)
        if sum(len(t.strip()) for t in pages) < 80 * max(n, 1) * 0.2:  # looks scanned / empty
            try:
                import pytesseract
                from PIL import Image
                import io
                pages, confs = [], []
                for p in doc:
                    pix = p.get_pixmap(dpi=200)
                    img = Image.open(io.BytesIO(pix.tobytes("png")))
                    data = pytesseract.image_to_data(img, output_type=pytesseract.Output.DICT)
                    words = [w for w in data["text"] if w.strip()]
                    confs += [float(c) for c, w in zip(data["conf"], data["text"]) if w.strip() and float(c) >= 0]
                    pages.append(" ".join(words) if not words else pytesseract.image_to_string(img))
                method = "ocr"
                ocr_conf = round(sum(confs) / len(confs) / 100, 3) if confs else 0.0
            except Exception:
                method = "needs_ocr"
    if method in ("pymupdf", "needs_ocr") and sum(len(t.strip()) for t in pages) < 50:
        try:
            import pdfplumber
            with pdfplumber.open(path) as pdf:
                alt = [(pg.extract_text() or "") for pg in pdf.pages]
            if sum(len(t) for t in alt) > sum(len(t) for t in pages):
                pages, method = alt, "pdfplumber"
        except Exception:
            pass
    return {"pages": pages, "method": method, "ocr_confidence": ocr_conf}


def _docx(path) -> dict:
    import docx
    d = docx.Document(path)
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            cells = []
            for c in row.cells:
                if c.text not in cells:
                    cells.append(c.text)
            parts.append(" | ".join(cells))
    return {"pages": ["\n".join(parts)], "method": "python-docx", "ocr_confidence": None}


def _txt(path) -> dict:
    raw = Path(path).read_bytes()
    for enc in ("utf-8", "utf-16", "latin-1"):
        try:
            return {"pages": [raw.decode(enc)], "method": "text", "ocr_confidence": None}
        except Exception:
            continue
    return {"pages": [""], "method": "text", "ocr_confidence": None}


def extract_text(path) -> dict:
    """Returns {pages, method, page_count, status, error, ocr_confidence}."""
    ext = Path(path).suffix.lower()
    try:
        res = {".pdf": _pdf, ".docx": _docx, ".txt": _txt}[ext](path)
        total = sum(len(p.strip()) for p in res["pages"])
        status = "ok" if total >= 50 and res["method"] != "needs_ocr" else ("needs_ocr" if res["method"] == "needs_ocr" else "empty")
        return {**res, "page_count": len(res["pages"]), "status": status, "error": None}
    except KeyError:
        return {"pages": [], "method": None, "page_count": 0, "status": "failed", "error": f"unsupported type {ext}", "ocr_confidence": None}
    except Exception as e:
        return {"pages": [], "method": None, "page_count": 0, "status": "failed", "error": str(e)[:300], "ocr_confidence": None}
