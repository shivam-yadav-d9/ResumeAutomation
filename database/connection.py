import json
from contextlib import contextmanager
from sqlalchemy import create_engine, event
from sqlalchemy.orm import sessionmaker
from config import settings
from config.constants import DEFAULT_MATCH_WEIGHTS
from database.models import Base, Skill, ScoringConfig, User

_connect_args = {"check_same_thread": False} if settings.DATABASE_URL.startswith("sqlite") else {}
engine = create_engine(settings.DATABASE_URL, connect_args=_connect_args, future=True)

if settings.DATABASE_URL.startswith("sqlite"):
    @event.listens_for(engine, "connect")
    def _pragma(dbapi_conn, _):
        cur = dbapi_conn.cursor()
        cur.execute("PRAGMA journal_mode=WAL")
        cur.execute("PRAGMA foreign_keys=ON")
        cur.close()

SessionLocal = sessionmaker(bind=engine, expire_on_commit=False, future=True)


@contextmanager
def session_scope():
    s = SessionLocal()
    try:
        yield s
        s.commit()
    except Exception:
        s.rollback()
        raise
    finally:
        s.close()


def init_db():
    """Create tables and seed skills, default scoring config and the admin user."""
    from services.auth import hash_password
    Base.metadata.create_all(engine)
    with session_scope() as s:
        if not s.query(Skill).first():
            data = json.loads(settings.SKILLS_FILE.read_text(encoding="utf-8"))
            for cat, skills in data.items():
                for name, aliases in skills.items():
                    s.add(Skill(canonical_name=name, category=cat, aliases=aliases))
        if not s.query(ScoringConfig).first():
            s.add(ScoringConfig(name="default", weights=DEFAULT_MATCH_WEIGHTS, is_default=True))
        if not s.query(User).first():
            s.add(User(email=settings.ADMIN_EMAIL, password_hash=hash_password(settings.ADMIN_PASSWORD), role="admin"))
