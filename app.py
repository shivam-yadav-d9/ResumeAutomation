"""Entry point: auth gate + role-aware navigation (st.navigation)."""
import streamlit as st
from database.connection import init_db
from services.auth import authenticate, PAGE_ACCESS

st.set_page_config(page_title="AI Resume Analyzer", page_icon="📄", layout="wide")


@st.cache_resource
def _boot():
    init_db()
    return True

_boot()


def login():
    st.title("📄 Enterprise AI Resume Analyzer")
    with st.form("login"):
        email = st.text_input("Email")
        pw = st.text_input("Password", type="password")
        if st.form_submit_button("Sign in"):
            u = authenticate(email, pw)
            if u:
                st.session_state["user"] = u
                st.rerun()
            st.error("Invalid credentials")
    st.caption("First run: use ADMIN_EMAIL / ADMIN_PASSWORD from your .env (defaults in .env.example). Change the password in Settings.")


user = st.session_state.get("user")
if not user:
    login()
    st.stop()

from views import dashboard, upload, processing, candidates, profile, skills, jd_match, duplicates, reports, settings_page  # noqa: E402

REGISTRY = [
    ("dashboard", dashboard.render, "Dashboard", "📊"), ("upload", upload.render, "Upload", "⬆️"),
    ("processing", processing.render, "Processing", "⚙️"), ("candidates", candidates.render, "Candidates", "👥"),
    ("profile", profile.render, "Profile", "🧾"), ("skills", skills.render, "Skills", "🧠"),
    ("jd", jd_match.render, "JD Matching", "🎯"), ("duplicates", duplicates.render, "Duplicates", "♊"),
    ("reports", reports.render, "Reports", "📥"), ("settings", settings_page.render, "Settings", "🔧"),
]
allowed = PAGE_ACCESS[user["role"]]  # viewers never even see restricted pages
pages = [st.Page(fn, title=t, icon=i, url_path=k) for k, fn, t, i in REGISTRY if k in allowed]
with st.sidebar:
    st.write(f"**{user['email']}** ({user['role']})")
    if st.button("Sign out"):
        st.session_state.clear(); st.rerun()
st.navigation(pages).run()
