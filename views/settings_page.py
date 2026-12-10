import streamlit as st
from database.connection import session_scope
from database.models import User, ScoringConfig
from services.auth import create_user, hash_password, require_role, PAGE_ACCESS


def render():
    st.title("🔧 Settings (admin)")
    u = st.session_state["user"]
    require_role(u, {"admin"})
    st.subheader("Users")
    with session_scope() as s:
        st.dataframe([{"id": x.id, "email": x.email, "role": x.role, "active": x.is_active} for x in s.query(User)], hide_index=True)
    with st.form("newuser"):
        e = st.text_input("Email"); p = st.text_input("Password", type="password"); r = st.selectbox("Role", list(PAGE_ACCESS))
        if st.form_submit_button("Create user") and e and len(p) >= 8:
            try: create_user(e, p, r); st.success("Created"); st.rerun()
            except Exception as ex: st.error(str(ex))
    with st.form("pw"):
        np_ = st.text_input("Change my password", type="password")
        if st.form_submit_button("Update") and len(np_) >= 8:
            with session_scope() as s: s.get(User, u["id"]).password_hash = hash_password(np_)
            st.success("Password updated")
    st.subheader("Default JD scoring weights")
    with session_scope() as s:
        cfg = s.query(ScoringConfig).filter_by(is_default=True).first()
        w = {k: st.slider(k, 0.0, 1.0, float(v), 0.05, key=f"w_{k}") for k, v in cfg.weights.items()}
        if st.button("Save weights"):
            cfg.weights = w; st.success("Saved")
