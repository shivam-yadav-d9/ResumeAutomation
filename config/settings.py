"""Single source of truth for settings. Secrets come only from the environment."""
import os
from pathlib import Path

try:
    from dotenv import load_dotenv
    load_dotenv()
except Exception:  # dotenv optional
    pass

BASE_DIR = Path(__file__).resolve().parent.parent
DATABASE_URL = os.getenv("DATABASE_URL", f"sqlite:///{BASE_DIR / 'resume_analyzer.db'}")
STORAGE_DIR = Path(os.getenv("STORAGE_DIR", BASE_DIR / "storage"))
ORIGINALS_DIR = STORAGE_DIR / "originals"
REPORTS_DIR = STORAGE_DIR / "reports"
SKILLS_FILE = BASE_DIR / "config" / "skills" / "skills.json"

ADMIN_EMAIL = os.getenv("ADMIN_EMAIL", "admin@example.com")
ADMIN_PASSWORD = os.getenv("ADMIN_PASSWORD", "ChangeMe123!")
USE_EMBEDDINGS = os.getenv("USE_EMBEDDINGS", "0") == "1"

MAX_FILE_MB = 15
MAX_ZIP_FILES = 5000
MAX_ZIP_UNCOMPRESSED_MB = 1000
ALLOWED_EXT = {".pdf", ".docx", ".txt"}
DOWNLOAD_TIMEOUT = 20
DOWNLOAD_RETRIES = 3
WORKERS = int(os.getenv("WORKERS", "4"))
ANALYSIS_VERSION = "1.0"
MODEL_NAME = "rules+tfidf"
ROLES = ["admin", "recruiter", "viewer"]

for _d in (ORIGINALS_DIR, REPORTS_DIR):
    _d.mkdir(parents=True, exist_ok=True)
