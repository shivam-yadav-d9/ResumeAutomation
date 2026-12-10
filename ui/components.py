import streamlit as st

def kpi_row(items: dict):
    cols = st.columns(len(items))
    for c, (k, v) in zip(cols, items.items()):
        c.metric(k, v)

def can_write() -> bool:
    return st.session_state.get("user", {}).get("role") in ("admin", "recruiter")
