import plotly.express as px
import streamlit as st
from services import candidate_service as cs
from ui.components import kpi_row


@st.cache_data(ttl=30)
def _load():
    return cs.kpis(), cs.dashboard_frames()


def render():
    st.title("📊 Dashboard")
    k, f = _load()
    kpi_row({"Candidates": int(k["candidates"]), "Resumes": int(k["resumes"]), "Freshers": int(k["freshers"]), "Avg exp (yrs)": k["avg_exp"]})
    kpi_row({"Avg quality": k["avg_quality"], "Avg ATS": k["avg_ats"], "Failed": int(k["failed"]), "Duplicate files": int(k["duplicates"])})
    if not k["candidates"]:
        st.info("No data yet. Go to Upload and process some resumes.")
        return
    a, b = st.columns(2)
    if len(f["exp"]): a.plotly_chart(px.bar(f["exp"], x="bucket", y="n", title="Experience distribution (years)"), use_container_width=True)
    if len(f["level"]): b.plotly_chart(px.pie(f["level"], names="level", values="n", title="Highest education level"), use_container_width=True)
    c, d = st.columns(2)
    if len(f["grad"]): c.plotly_chart(px.bar(f["grad"], x="year", y="n", title="Graduation year"), use_container_width=True)
    if len(f["loc"]): d.plotly_chart(px.bar(f["loc"], x="location", y="n", title="Top locations"), use_container_width=True)
    if len(f["scores"]): st.plotly_chart(px.histogram(f["scores"], x="score", color="score_type", barmode="overlay", nbins=20, title="Score distribution"), use_container_width=True)
    sk = cs.skill_stats().head(15)
    if len(sk): st.plotly_chart(px.bar(sk, x="skill", y="candidates", color="category", title="Top skills"), use_container_width=True)
