"""Batch orchestration: register sources, analyze in parallel, save sequentially (SQLite-safe), isolated failures."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import date
from pathlib import Path
import shutil
from sqlalchemy import select, delete, func
from config import settings
from database.connection import session_scope
from database.models import (UploadBatch, ResumeSource, Resume, Candidate, Education, WorkExperience, Skill, CandidateSkill,
                             Project, Certification, ResumeScore, ProcessingLog)
from modules.extraction.extractor import extract_text
from modules.preprocessing.normalize import normalize_text
from modules.information_extraction.extract import build_record
from modules.scoring.scoring import quality_score, ats_score
from modules.ingestion import ingest
from services import duplicate_service
from utils.helpers import sha256_file
from utils.logger import get_logger

log = get_logger("batch")


def log_event(s, source_id, stage, level, msg, resume_id=None, attempt=1):
    s.add(ProcessingLog(source_id=source_id, resume_id=resume_id, stage=stage, level=level, message=msg[:1000], attempt=attempt))


def create_batch(user_id, source_type) -> int:
    with session_scope() as s:
        b = UploadBatch(user_id=user_id, source_type=source_type, status="created")
        s.add(b); s.flush()
        return b.id


def register_file(batch_id, path: Path, original_filename: str, **meta) -> int:
    with session_scope() as s:
        src = ResumeSource(batch_id=batch_id, local_path=str(path), original_filename=original_filename,
                           source_file_name=meta.get("source_file_name"), sheet_name=meta.get("sheet"),
                           row_number=meta.get("row"), url=meta.get("url"), url_status=meta.get("url_status", "ok"))
        s.add(src); s.flush()
        return src.id


def register_failed(batch_id, error, **meta) -> int:
    with session_scope() as s:
        src = ResumeSource(batch_id=batch_id, status="failed", error=error, url=meta.get("url"), url_status=meta.get("url_status", "failed"),
                           sheet_name=meta.get("sheet"), row_number=meta.get("row"), source_file_name=meta.get("source_file_name"))
        s.add(src); s.flush()
        log_event(s, src.id, "download", "ERROR", error)
        return src.id


def register_zip(batch_id, zip_path, workdir: Path):
    files = ingest.extract_zip(zip_path, workdir)
    return [register_file(batch_id, f["path"], f["original_filename"], source_file_name=Path(zip_path).name) for f in files]


def register_links(batch_id, links: list[dict], source_file_name: str, progress=None):
    dest = settings.STORAGE_DIR / "downloads" / str(batch_id)
    for i, l in enumerate(links):
        meta = dict(source_file_name=source_file_name, sheet=l["sheet"], row=l["row"], url=l["url"])
        if l["url_status"] != "ok":
            register_failed(batch_id, f"link {l['url_status']}", url_status=l["url_status"], **{k: v for k, v in meta.items() if k != "url_status"})
        else:
            try:
                f = ingest.download_url(l["url"], dest)
                register_file(batch_id, f["path"], f["original_filename"], **meta)
            except Exception as e:
                register_failed(batch_id, str(e), url_status="failed", **{k: v for k, v in meta.items()})
        if progress: progress((i + 1) / max(len(links), 1))


# ---------- pure analysis (thread-safe, no DB) ----------
def analyze_file(path: str) -> dict:
    p = Path(path)
    sha = sha256_file(p)
    ex = extract_text(p)
    if ex["status"] == "failed":
        return {"sha": sha, "error": ex["error"], "extraction": ex}
    text = normalize_text(ex["pages"])
    if not text:
        return {"sha": sha, "error": f"no text extracted (status={ex['status']})", "extraction": ex}
    meta = {"file_sha256": sha, "extraction_method": ex["method"], "page_count": ex["page_count"], "ocr_confidence": ex["ocr_confidence"],
            "model_name": settings.MODEL_NAME, "analysis_version": settings.ANALYSIS_VERSION}
    rec = build_record(text, meta)
    q = quality_score(rec)
    a = ats_score(rec, text, ex["page_count"], ex["status"], ex["method"])
    return {"sha": sha, "text": text, "extraction": ex, "record": rec, "quality": q, "ats": a, "ext": p.suffix.lower().strip(".")}


def _d(s):
    return date.fromisoformat(s) if s else None


def save_analysis(s, source: ResumeSource, an: dict) -> int | None:
    """Persist one analysis. Returns resume id, or None if a duplicate file."""
    if s.scalar(select(Resume.id).where(Resume.file_sha256 == an["sha"])):
        source.status, source.error = "duplicate", "identical file already processed"
        log_event(s, source.id, "dedupe", "WARN", "exact duplicate file (SHA-256)")
        return None
    rec, P = an["record"], an["record"].personal
    cand = None
    if P["email"].value:
        cand = s.scalar(select(Candidate).where(Candidate.email == P["email"].value))
    if not cand and P["phone"].value:
        cand = s.scalar(select(Candidate).where(Candidate.phone == P["phone"].value))
    if cand:  # new version of an existing person
        for r in cand.resumes:
            r.is_latest_version = False
        for coll in (cand.education, cand.experience, cand.skills, cand.projects, cand.certifications):
            for row in list(coll):
                s.delete(row)
        s.flush()
    else:
        cand = Candidate(); s.add(cand)
    levels = [e.level for e in rec.education if e.level]
    corrected = set(cand.corrected_fields or [])
    def setf(attr, val):
        if attr not in corrected:
            setattr(cand, attr, val)
    setf("full_name", P["full_name"].value); setf("email", P["email"].value); setf("phone", P["phone"].value)
    setf("current_location", P["current_location"].value); setf("linkedin_url", P["linkedin"].value); setf("github_url", P["github"].value)
    cand.total_experience_years = rec.experience_summary.get("total_years", 0.0)
    cand.is_fresher = cand.total_experience_years < 1
    cand.highest_level = "PG" if "PG" in levels else "UG" if "UG" in levels else (levels[0] if levels else None)
    cand.graduation_year = max([e.graduation_year for e in rec.education if e.graduation_year and e.level in ("UG", "PG")] or [0]) or None
    cand.extra_links = {"portfolio": P["portfolio"].value}
    s.flush()
    for e in rec.education:
        s.add(Education(candidate_id=cand.id, **e.model_dump(exclude={"institution"}), institution=e.institution))
    for e in rec.experience:
        s.add(WorkExperience(candidate_id=cand.id, company=e.company, designation=e.designation, start_date=_d(e.start_date), end_date=_d(e.end_date),
                             date_precision=e.precision, is_current=e.is_current, is_internship=e.is_internship,
                             responsibilities=e.responsibilities, confidence=e.confidence, evidence=e.evidence))
    skill_ids = {sk.canonical_name: sk.id for sk in s.scalars(select(Skill))}
    for sk in rec.skills:
        if sk.canonical in skill_ids:
            s.add(CandidateSkill(candidate_id=cand.id, skill_id=skill_ids[sk.canonical], source_type=sk.source_type, confidence=sk.confidence, evidence=sk.evidence))
    for p in rec.projects:
        s.add(Project(candidate_id=cand.id, name=p["name"], description=p["description"], tech_stack=p["tech_stack"]))
    for c in rec.certifications:
        s.add(Certification(candidate_id=cand.id, **c))
    ex = an["extraction"]
    res = Resume(candidate_id=cand.id, source_id=source.id, file_sha256=an["sha"], file_path=source.local_path, file_type=an["ext"], page_count=ex["page_count"],
                 extraction_method=ex["method"], extraction_status=ex["status"], ocr_confidence=ex["ocr_confidence"], extracted_text=an["text"],
                 extracted_json=rec.model_dump(mode="json"), model_name=settings.MODEL_NAME, analysis_version=settings.ANALYSIS_VERSION, is_latest_version=True)
    s.add(res); s.flush()
    for kind in ("quality", "ats"):
        s.add(ResumeScore(resume_id=res.id, score_type=kind, score=an[kind]["score"], breakdown=an[kind]["breakdown"],
                          recommendations=an[kind]["recommendations"], analysis_version=settings.ANALYSIS_VERSION))
    source.status = "processed"
    log_event(s, source.id, "save", "INFO", f"saved candidate {cand.id}", resume_id=res.id)
    duplicate_service.detect_for_candidate(s, cand)
    return res.id


def process_batch(batch_id: int, progress=None) -> dict:
    """Analyze all pending sources of a batch with controlled concurrency; every failure ends as 'failed' with a reason."""
    with session_scope() as s:
        pend = [(x.id, x.local_path) for x in s.scalars(select(ResumeSource).where(ResumeSource.batch_id == batch_id, ResumeSource.status == "pending"))]
        failed_before_analysis = s.scalar(select(func.count(ResumeSource.id)).where(
            ResumeSource.batch_id == batch_id, ResumeSource.status == "failed"
        )) or 0
        s.get(UploadBatch, batch_id).status = "processing"
    results, done = {}, 0
    with ThreadPoolExecutor(max_workers=settings.WORKERS) as ex:
        futs = {ex.submit(analyze_file, path): sid for sid, path in pend}
        for f in as_completed(futs):
            sid = futs[f]
            try:
                results[sid] = f.result()
            except Exception as e:
                results[sid] = {"error": f"analysis crashed: {e}"}
            done += 1
            if progress: progress(done / max(len(pend), 1), f"{done}/{len(pend)}")
    stats = {"processed": 0, "duplicate": 0, "failed": failed_before_analysis}
    for sid, an in results.items():
        try:
            with session_scope() as s:
                src = s.get(ResumeSource, sid)
                if an.get("error"):
                    src.status, src.error = "failed", an["error"]
                    log_event(s, sid, "extract", "ERROR", an["error"])
                    stats["failed"] += 1
                    continue
                rid = save_analysis(s, src, an)
                stats["processed" if rid else "duplicate"] += 1
        except Exception as e:
            with session_scope() as s:
                src = s.get(ResumeSource, sid)
                src.status, src.error = "failed", f"save failed: {e}"[:500]
                log_event(s, sid, "save", "ERROR", str(e))
            stats["failed"] += 1
    with session_scope() as s:
        s.get(UploadBatch, batch_id).status = "done"
    return stats
