# Enterprise AI Resume Analyzer & Talent Intelligence Platform

Streamlit + SQLAlchemy app that ingests resumes (files, ZIP, Excel/CSV links including Excel hyperlink cells such as "View"), extracts structured candidate data with
evidence and confidence, scores resumes (Quality, ATS), matches candidates to job descriptions, flags duplicates for
manual review, and exports reports.

## Quick start
```bash
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
cp .env.example .env                                    # set ADMIN_PASSWORD
python scripts/init_db.py
streamlit run app.py
```
Login with `ADMIN_EMAIL` / `ADMIN_PASSWORD`. Create Recruiter/Viewer users in **Settings**.

Try it with synthetic resumes: `python scripts/seed_demo_resumes.py storage/demo_samples` then upload that folder's files.

## Tests
`pytest --cov=modules --cov=services tests`

## Architecture
UI (`views/`, role-aware `st.navigation`) -> `services/` -> `database/` + `modules/` (pure logic).
`views/` is used instead of `pages/` so Streamlit cannot auto-expose pages before login.

Pipeline per resume: hash -> parse (PDF/DOCX/TXT, OCR if scanned) -> normalize + sections -> rules/skill dictionary
-> validate -> save normalized rows -> Quality + ATS scores -> duplicate suggestions. Failures are isolated per file and
always end as `failed` with a reason.

## Switching to PostgreSQL
`pip install psycopg2-binary`, set `DATABASE_URL=postgresql+psycopg2://user:pass@host/db`, run `scripts/init_db.py`.

## Optional features
- OCR: `pip install pytesseract Pillow` and install the Tesseract binary.
- Semantic embeddings: `pip install sentence-transformers`, set `USE_EMBEDDINGS=1` (default is TF-IDF).

## Not included yet (honest scope)
Celery/Redis workers (batches use a thread pool), Alembic migration scripts (tables are created with `create_all`),
Google Drive / OneDrive OAuth (public links only), LLM gap-filling, PDF report export, pgvector, Docker files,
measured accuracy (needs your hand-labeled gold set) and measured performance at 5,000+ resumes.

## Fairness and privacy
Gender, age, religion and photos are never extracted or used in scoring. Rankings are advisory; duplicates are never auto-merged;
every manual correction is audited. Do not log resume text; encrypt the DB/disk at rest for production.
