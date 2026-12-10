import io
import pandas as pd
from services import candidate_service as cs


def to_csv_bytes(frame: pd.DataFrame) -> bytes:
    return frame.to_csv(index=False).encode("utf-8")


def to_excel_bytes(sheets: dict[str, pd.DataFrame]) -> bytes:
    buf = io.BytesIO()
    with pd.ExcelWriter(buf, engine="xlsxwriter") as xw:
        for name, d in sheets.items():
            d.to_excel(xw, sheet_name=name[:31], index=False)
            ws = xw.sheets[name[:31]]
            for i, col in enumerate(d.columns):
                width = min(max([len(str(col))] + [len(str(v)) for v in d[col].head(200)]) + 2, 50)
                ws.set_column(i, i, width)
    return buf.getvalue()


def management_summary() -> dict[str, pd.DataFrame]:
    k = cs.kpis()
    return {"Summary": pd.DataFrame([k]), "Candidates": cs.candidates_df(), "Skills": cs.skill_stats(), "Top skill pairs": cs.skill_pairs(30)}


def candidate_text_report(profile: dict) -> bytes:
    c = profile["candidate"]
    lines = [f"CANDIDATE REPORT: {c['full_name']}", "=" * 50, f"Email: {c['email']}  Phone: {c['phone']}", f"Location: {c['current_location']}",
             f"Experience: {c['total_experience_years']} years   Level: {c['highest_level']}", ""]
    for k, v in profile["scores"].items():
        lines.append(f"{k.upper()} score: {v['score']}")
        lines += [f"  - {r}" for r in v["recommendations"]]
    lines += ["", "SKILLS: " + ", ".join(s["skill"] for s in profile["skills"]), "", "EXPERIENCE:"]
    lines += [f"  {e['designation']} @ {e['company']} ({e['start_date']} to {e['end_date']})" for e in profile["experience"]]
    lines += ["", "EDUCATION:"] + [f"  {e['degree']} - {e['institution']} ({e['graduation_year']})" for e in profile["education"]]
    return "\n".join(lines).encode("utf-8")
