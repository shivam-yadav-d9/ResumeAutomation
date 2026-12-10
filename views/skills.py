import plotly.express as px
import streamlit as st
from services import candidate_service as cs


def render():
    st.title("🧠 Skills analytics")
    sk = cs.skill_stats()
    if sk.empty:
        st.info("No skills yet."); return
    st.plotly_chart(px.bar(sk.head(25), x="skill", y="candidates", color="category", title="Skill frequency"), use_container_width=True)
    st.plotly_chart(px.treemap(sk, path=["category", "skill"], values="candidates", title="Skills by category"), use_container_width=True)
    a, b = st.columns(2)
    a.subheader("Most common combinations"); a.dataframe(cs.skill_pairs(), use_container_width=True)
    b.subheader("Rare skills (1 candidate)"); b.dataframe(sk[sk["candidates"] == 1], use_container_width=True)
    ex = cs.df("SELECT CASE WHEN total_experience_years<1 THEN 'Fresher' WHEN total_experience_years<3 THEN '1-3y' WHEN total_experience_years<6 THEN '3-6y' ELSE '6y+' END AS band, COUNT(*) AS n FROM candidates GROUP BY band")
    st.plotly_chart(px.pie(ex, names="band", values="n", title="Experience bands"), use_container_width=True)
