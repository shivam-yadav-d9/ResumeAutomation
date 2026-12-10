import streamlit as st
from services import candidate_service as cs


def render():
    st.title("⚙️ Processing status")
    st.caption("Every resume ends as processed, duplicate or failed (with a reason). Nothing is silently dropped.")
    st.dataframe(cs.dashboard_frames()["status"], use_container_width=True)
    st.subheader("Failed / duplicate files")
    st.dataframe(cs.failed_sources(), use_container_width=True)
    st.subheader("Recent logs")
    st.dataframe(cs.processing_logs(), use_container_width=True)
