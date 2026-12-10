import bcrypt
from database.connection import session_scope
from database.models import User

PAGE_ACCESS = {
    "admin": {"dashboard", "upload", "processing", "candidates", "profile", "skills", "jd", "duplicates", "reports", "settings"},
    "recruiter": {"dashboard", "upload", "processing", "candidates", "profile", "skills", "jd", "duplicates", "reports"},
    "viewer": {"dashboard", "candidates", "profile", "skills", "reports"},
}
WRITE_ROLES = {"admin", "recruiter"}


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


def authenticate(email: str, password: str):
    with session_scope() as s:
        u = s.query(User).filter(User.email == email.strip().lower(), User.is_active.is_(True)).first()
        if u and bcrypt.checkpw(password.encode(), u.password_hash.encode()):
            return {"id": u.id, "email": u.email, "role": u.role}
    return None


def create_user(email: str, password: str, role: str):
    if role not in PAGE_ACCESS:
        raise ValueError("invalid role")
    with session_scope() as s:
        s.add(User(email=email.strip().lower(), password_hash=hash_password(password), role=role))


def require_role(user: dict | None, allowed=WRITE_ROLES):
    """Enforced in the service layer, not only by hiding pages."""
    if not user or user["role"] not in allowed:
        raise PermissionError("You do not have permission for this action.")
