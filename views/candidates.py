import streamlit as st
from services import candidate_service as cs


def render():
    st.title("👥 Candidates")
    sk = cs.skill_stats()
    with st.expander("Filters", expanded=True):
        c1, c2, c3, c4 = st.columns(4)
        name_q = c1.text_input("Name / email")
        skills = c2.multiselect("Skills (all of)", sk["skill"].tolist() if len(sk) else [])
        lo, hi = c3.slider("Experience (yrs)", 0.0, 30.0, (0.0, 30.0))
        level = c4.selectbox("Education level", ["", "UG", "PG", "12th", "10th"])
        c5, c6, c7 = st.columns(3)
        loc = c5.text_input("Location contains")
        gy = c6.number_input("Graduation year (0 = any)", 0, 2100, 0)
        mq = c7.slider("Min quality score", 0, 100, 0)
    d = cs.candidates_df(skills or None, lo, hi, level or None, loc or None, gy or None, name_q or None, mq or None)
    st.caption(f"{len(d)} candidates")
    st.dataframe(d, use_container_width=True, hide_index=True)
    if len(d):
        pick = st.selectbox("Open profile", d["id"].tolist(), format_func=lambda i: f"{i} - {d.set_index('id').loc[i,'full_name']}")
        st.session_state["profile_id"] = int(pick)
        st.caption("Selected - open the Profile page from the sidebar.")
