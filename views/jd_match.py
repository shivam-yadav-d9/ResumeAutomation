import streamlit as st
from services import candidate_service as cs
from config.constants import DEFAULT_MATCH_WEIGHTS
from ui.components import can_write


def render():
    st.title("🎯 Job description matching")
    if not can_write():
        st.warning("Your role cannot run matching."); return
    title = st.text_input("Job title")
    up = st.file_uploader("Upload JD (txt) or paste below", type=["txt"])
    text = up.read().decode("utf-8", "ignore") if up else st.text_area("Job description", height=220)
    with st.expander("Scoring weights (configurable)"):
        w = {k: st.slider(k, 0.0, 1.0, v, 0.05) for k, v in DEFAULT_MATCH_WEIGHTS.items()}
    st.caption("Protected attributes (gender, age, religion, photo) are never used. Rankings are advisory - a human decides.")
    if st.button("Match candidates", disabled=not (title and text)):
        res, req = cs.run_jd_match(st.session_state["user"], title, text, w)
        st.write("Parsed requirements:", req)
        st.dataframe(res, use_container_width=True, hide_index=True)
        st.session_state["last_match"] = res
    if "last_match" in st.session_state and len(st.session_state["last_match"]):
        from services.export_service import to_csv_bytes
        st.download_button("Export ranking (CSV)", to_csv_bytes(st.session_state["last_match"]), "jd_match.csv")
