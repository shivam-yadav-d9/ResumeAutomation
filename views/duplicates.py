import streamlit as st
from database.connection import session_scope
from database.models import DuplicateRecord
from services import candidate_service as cs, duplicate_service as ds
from ui.components import can_write


def render():
    st.title("♊ Duplicate review")
    st.caption("Suggestions only. Nothing is merged automatically.")
    d = cs.df("""SELECT d.id, d.match_type, d.similarity, d.status, a.id AS a_id, a.full_name AS a_name, a.email AS a_email,
                 b.id AS b_id, b.full_name AS b_name, b.email AS b_email FROM duplicate_records d
                 JOIN candidates a ON a.id=d.candidate_id JOIN candidates b ON b.id=d.duplicate_candidate_id WHERE d.status='suggested'""")
    if d.empty:
        st.success("No pending duplicate suggestions."); return
    for _, r in d.iterrows():
        with st.container(border=True):
            st.write(f"**{r.match_type}** ({r.similarity:.2f}) - A: #{r.a_id} {r.a_name} <{r.a_email}>  |  B: #{r.b_id} {r.b_name} <{r.b_email}>")
            if can_write():
                c1, c2, c3 = st.columns(3)
                u = st.session_state["user"]
                if c1.button(f"Merge into A (#{r.a_id})", key=f"ma{r.id}"):
                    with session_scope() as s: ds.merge(s, int(r.id), u["id"], int(r.a_id))
                    st.rerun()
                if c2.button(f"Merge into B (#{r.b_id})", key=f"mb{r.id}"):
                    with session_scope() as s: ds.merge(s, int(r.id), u["id"], int(r.b_id))
                    st.rerun()
                if c3.button("Not a duplicate", key=f"d{r.id}"):
                    with session_scope() as s:
                        x = s.get(DuplicateRecord, int(r.id)); x.status, x.reviewed_by = "dismissed", u["id"]
                    st.rerun()
