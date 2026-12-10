"""Explainable Quality and ATS-compatibility scores (configurable weights)."""
from config.constants import DEFAULT_QUALITY_WEIGHTS
from modules.common.schemas import CandidateRecord


def quality_score(rec: CandidateRecord, weights: dict | None = None) -> dict:
    w = weights or DEFAULT_QUALITY_WEIGHTS
    P, recs, br = rec.personal, [], {}
    contact = sum(1 for k in ("full_name", "email", "phone") if P[k].value) / 3
    if contact < 1: recs.append("Add complete contact details (name, email, phone).")
    edu = 1.0 if rec.education and all(e.graduation_year for e in rec.education) else 0.6 if rec.education else 0
    if edu < 1: recs.append("Add education with degree, institution and graduation year.")
    if rec.experience:
        bullets = sum(1 for e in rec.experience if len(e.responsibilities) > 40) / len(rec.experience)
        dated = sum(1 for e in rec.experience if e.start_date) / len(rec.experience)
        exp = 0.5 * bullets + 0.5 * dated
        if bullets < 1: recs.append("Describe responsibilities and measurable outcomes for each role.")
    else:
        exp = 0.3 if rec.projects else 0
        recs.append("Add work experience (or internships) with dates.")
    n = len(rec.skills)
    sk = min(n / 8, 1.0)
    if n < 8: recs.append("List more relevant technical skills.")
    pr = min(len(rec.projects) / 2, 1.0)
    if not rec.projects: recs.append("Add 1-2 projects with the technologies used.")
    links = sum(1 for k in ("linkedin", "github", "portfolio") if P[k].value) / 2
    links = min(links, 1.0)
    if links < 1: recs.append("Add LinkedIn / GitHub / portfolio links.")
    comp = {"contact": contact, "education": edu, "experience": exp, "skills": sk, "projects": pr, "links": links}
    total = sum(comp[k] * w[k] for k in comp) / sum(w.values()) * 100
    br = {k: {"value": round(v, 2), "weight": w[k]} for k, v in comp.items()}
    return {"score": round(total, 1), "breakdown": br, "recommendations": recs}


def ats_score(rec: CandidateRecord, text: str, page_count: int, status: str, method: str | None) -> dict:
    recs, comp = [], {}
    comp["text_extractable"] = 1.0 if status == "ok" and method != "ocr" else 0.5 if method == "ocr" else 0.0
    if comp["text_extractable"] < 1: recs.append("Use a text-based PDF/DOCX, not a scanned image.")
    secs = set(rec.quality_flags.get("sections_found", []))
    core = {"education", "experience", "skills"}
    comp["standard_sections"] = len(core & secs) / 3
    if comp["standard_sections"] < 1: recs.append("Use standard headings: Education, Experience, Skills.")
    comp["contact_parsed"] = sum(1 for k in ("email", "phone") if rec.personal[k].value) / 2
    if comp["contact_parsed"] < 1: recs.append("Place email and phone at the top in plain text.")
    comp["dates_parsed"] = (sum(1 for e in rec.experience if e.start_date) / len(rec.experience)) if rec.experience else 0.5
    if comp["dates_parsed"] < 1: recs.append("Use consistent date formats such as 'Jan 2021 - Mar 2023'.")
    words = len(text.split())
    comp["length"] = 1.0 if 250 <= words <= 1200 and page_count <= 3 else 0.6
    if comp["length"] < 1: recs.append("Keep the resume to 1-3 pages (about 250-1200 words).")
    weights = {"text_extractable": 30, "standard_sections": 25, "contact_parsed": 15, "dates_parsed": 15, "length": 15}
    total = sum(comp[k] * weights[k] for k in comp) / sum(weights.values()) * 100
    return {"score": round(total, 1), "breakdown": {k: {"value": round(v, 2), "weight": weights[k]} for k, v in comp.items()}, "recommendations": recs}
