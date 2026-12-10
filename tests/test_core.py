import io, sys, zipfile
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import pytest
from modules.preprocessing.normalize import normalize_text, split_sections
from modules.information_extraction.extract import build_record, parse_date, summarize_experience, extract_experience
from modules.scoring.scoring import quality_score, ats_score
from modules.matching.matcher import parse_jd, match_candidates
from modules.ingestion import ingest

RESUME = """Rahul Sharma
rahul.sharma@example.com | +91 98765 43210
Location: Pune, Maharashtra
linkedin.com/in/rahulsharma | github.com/rahul-dev

SUMMARY
Backend developer with 5 years of experience building APIs.

EXPERIENCE
Software Engineer, Acme Technologies   Jan 2019 - Dec 2021
• Built REST API services using Python, Django and PostgreSQL serving 2M users.
• Deployed on AWS with Docker and CI/CD pipelines.
Senior Software Engineer at Beta Corp   Mar 2022 - Present
• Led a team of 5 engineers building microservices in Python and FastAPI.

EDUCATION
B.Tech in Computer Science, Pune University 2014 - 2018  CGPA: 8.4/10

SKILLS
Python, Django, FastAPI, PostgreSQL, Docker, AWS, Git, React

PROJECTS
Resume Parser
• NLP tool built with Python and spaCy
"""


def test_dates_partial_precision():
    d, p = parse_date("2019")
    assert p == "year" and d.year == 2019
    d, p = parse_date("Mar 2022")
    assert p == "month" and d.month == 3


def test_overlap_merging():
    items = extract_experience("Dev, A  Jan 2020 - Dec 2020\nDev, B  Jun 2020 - Dec 2021")
    s = summarize_experience(items)
    assert s["total_years"] == 2.0 and s["overlaps"]


def test_full_extraction_and_scores():
    text = normalize_text([RESUME])
    rec = build_record(text, {})
    P = rec.personal
    assert P["email"].value == "rahul.sharma@example.com"
    assert P["phone"].value.endswith("9876543210")
    assert P["full_name"].value == "Rahul Sharma"
    assert P["current_location"].value.startswith("Pune")
    assert len(rec.experience) == 2 and rec.experience[1].is_current
    assert rec.education and rec.education[0].level == "UG" and rec.education[0].cgpa == 8.4
    names = {s.canonical for s in rec.skills}
    assert {"Python", "Django", "PostgreSQL", "AWS", "Docker"} <= names
    q = quality_score(rec); a = ats_score(rec, text, 1, "ok", "pymupdf")
    assert 50 < q["score"] <= 100 and 50 < a["score"] <= 100
    assert "breakdown" in q and "recommendations" in q


def test_missing_values_are_none():
    rec = build_record("Just some random words without structure at all, nothing useful here really.", {})
    assert rec.personal["email"].value is None and rec.personal["phone"].value is None
    assert "email" in rec.quality_flags["missing_fields"] or "full_name" in rec.quality_flags["missing_fields"]


def test_matching_ranks_better_candidate_first():
    jd = "Looking for Python Django PostgreSQL developer with 3+ years experience, B.Tech."
    req = parse_jd(jd)
    assert {"Python", "Django", "PostgreSQL"} <= set(req["skills"]) and req["min_years"] == 3
    cands = [{"id": 1, "text": "python django postgresql api", "skills": {"Python", "Django", "PostgreSQL"}, "years": 5, "level": "UG"},
             {"id": 2, "text": "retail sales marketing", "skills": {"Sales"}, "years": 1, "level": "UG"}]
    r = match_candidates(jd, req, cands)
    assert r[0]["candidate_id"] == 1 and r[0]["score"] > r[1]["score"]


def test_zip_path_traversal_blocked(tmp_path):
    z = tmp_path / "evil.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("../../evil.txt", "x" * 100)
        zf.writestr("ok/resume.txt", "hello resume " * 20)
        zf.writestr("run.exe", "MZ")
    out = ingest.extract_zip(z, tmp_path / "dest")
    names = [o["path"].name for o in out]
    assert all((tmp_path / "dest").resolve() in o["path"].resolve().parents for o in out)
    assert not any(n.endswith(".exe") for n in names)


def test_ssrf_blocked():
    with pytest.raises(ingest.IngestionError):
        ingest.download_url("http://127.0.0.1/secret.pdf", Path("/tmp/x"))


def test_excel_resume_view_hyperlinks_are_detected():
    from openpyxl import Workbook

    workbook = Workbook()
    sheet = workbook.active
    sheet["B1"] = "Resume"
    sheet["B2"] = "View"
    sheet["B2"].hyperlink = "https://example.com/resume-one.pdf"
    sheet["B3"] = '=HYPERLINK("https://example.com/resume-two.pdf","View")'
    file = io.BytesIO()
    workbook.save(file)
    workbook.close()
    file.seek(0)

    sheets = ingest.read_tabular(file, "resumes.xlsx")
    frame = sheets["Sheet"]
    assert ingest.detect_url_columns(frame) == ["Resume"]
    links = ingest.collect_links(sheets, {"Sheet": ["Resume"]})
    assert [link["url"] for link in links] == [
        "https://example.com/resume-one.pdf",
        "https://example.com/resume-two.pdf",
    ]


def test_download_url_detects_docx_with_opaque_long_filename(tmp_path, monkeypatch):
    package = io.BytesIO()
    with zipfile.ZipFile(package, "w") as archive:
        archive.writestr("word/document.xml", "<document/>")
    body = package.getvalue()

    class FakeResponse:
        def __init__(self, status, headers=None, content=b""):
            self.status_code = status
            self.headers = headers or {}
            self.content = content
            self.is_redirect = status in (301, 302, 303, 307, 308)

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def raise_for_status(self):
            if self.status_code >= 400:
                raise RuntimeError(f"HTTP {self.status_code}")

        def iter_content(self, chunk_size):
            for start in range(0, len(self.content), chunk_size):
                yield self.content[start:start + chunk_size]

    responses = [
        FakeResponse(307, {"Location": "https://files.example/resume"}),
        FakeResponse(200, {"Content-Type": "application/octet-stream"}, body),
    ]
    monkeypatch.setattr(ingest, "_is_public_host", lambda _host: True)
    monkeypatch.setattr(ingest.requests, "get", lambda *_args, **_kwargs: responses.pop(0))

    result = ingest.download_url(
        "https://source.example/Public/Export/" + "x" * 200,
        tmp_path,
    )
    assert result["path"].suffix == ".docx"
    assert ingest.magic_ok(result["path"])


def test_process_batch_counts_download_failures(tmp_path, monkeypatch):
    from contextlib import contextmanager
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from database.models import Base, ResumeSource, UploadBatch
    from services import batch_processor

    engine = create_engine(f"sqlite:///{tmp_path / 'batch.db'}")
    Base.metadata.create_all(engine)
    LocalSession = sessionmaker(bind=engine, expire_on_commit=False)

    @contextmanager
    def local_session_scope():
        session = LocalSession()
        try:
            yield session
            session.commit()
        except Exception:
            session.rollback()
            raise
        finally:
            session.close()

    with local_session_scope() as session:
        batch = UploadBatch(source_type="excel", status="created")
        session.add(batch)
        session.flush()
        session.add(ResumeSource(
            batch_id=batch.id,
            status="failed",
            error="file content does not match its type",
        ))
        batch_id = batch.id

    monkeypatch.setattr(batch_processor, "session_scope", local_session_scope)
    stats = batch_processor.process_batch(batch_id)

    assert stats == {"processed": 0, "duplicate": 0, "failed": 1}
    engine.dispose()
