from pathlib import Path
import streamlit as st
from services import candidate_service as cs, export_service as ex
from ui.components import can_write


def render():
    st.title("🧾 Candidate profile")
    d = cs.candidates_df()
    if d.empty:
        st.info("No candidates yet."); return
    ids = d["id"].tolist()
    default = ids.index(st.session_state["profile_id"]) if st.session_state.get("profile_id") in ids else 0
    cid = st.selectbox("Candidate", ids, index=default, format_func=lambda i: f"{i} - {d.set_index('id').loc[i,'full_name']}")
    p = cs.profile(cid)
    c = p["candidate"]
    st.header(c["full_name"] or "(name not found)")
    a, b, e = st.columns(3)
    a.write(f"📧 {c['email']}\n\n📞 {c['phone']}"); b.write(f"📍 {c['current_location']}\n\n🎓 {c['highest_level']} ({c['graduation_year']})")
    e.write(f"💼 {c['total_experience_years']} yrs computed from dates\n\n🗂 {p['versions']} resume version(s)")
    for k, v in p["scores"].items():
        st.progress(min(v["score"] / 100, 1.0), f"{k.upper()} score: {v['score']}")
    t1, t2, t3, t4, t5, t6 = st.tabs(["Experience", "Education", "Skills", "Recommendations", "Resume text", "Correct / Audit"])
    with t1:
        st.json(p["summary"]) if p["summary"] else None
        st.dataframe(p["experience"], use_container_width=True)
    with t2: st.dataframe(p["education"], use_container_width=True)
    with t3: st.dataframe(p["skills"], use_container_width=True)
    with t4:
        for k, v in p["scores"].items():
            st.subheader(k.upper()); st.json(v["breakdown"])
            for r in v["recommendations"]: st.write("• " + r)
        if p["conflicts"]: st.warning(p["conflicts"])
    with t5: st.text_area("Extracted text", p["text"], height=400)
    with t6:
        if can_write():
            f = st.selectbox("Field", sorted(cs.EDITABLE))
            v = st.text_input("New value")
            if st.button("Save correction") and v:
                cs.correct_field(st.session_state["user"], cid, f, float(v) if f == "total_experience_years" else v)
                st.success("Saved (audited)."); st.cache_data.clear()
        st.dataframe(cs.audit_df(cid), use_container_width=True)
    fp = p["file_path"]
    c1, c2 = st.columns(2)
    if fp and Path(fp).exists():
        c1.download_button("Download original resume", Path(fp).read_bytes(), file_name=Path(fp).name)
    c2.download_button("Download candidate report", ex.candidate_text_report(p), file_name=f"candidate_{cid}.txt")
