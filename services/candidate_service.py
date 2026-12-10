"""Read/analytics/correction use-cases. Dashboard numbers come from SQL aggregations, never whole-table loads."""
import json
import pandas as pd
from sqlalchemy import select, func, text as sqltext
from database.connection import engine, session_scope
from database.models import (Candidate, Resume, Skill, CandidateSkill, ResumeScore, CandidateAuditHistory, Education, WorkExperience,
                             JobDescription, ScoringConfig, CandidateJobMatch, ResumeSource, ProcessingLog)
from modules.matching.matcher import parse_jd, match_candidates
from services.auth import require_role

EDITABLE = {"full_name", "email", "phone", "current_location", "linkedin_url", "github_url", "total_experience_years", "review_status"}


def df(sql: str, **params) -> pd.DataFrame:
    return pd.read_sql(sqltext(sql), engine, params=params)


def kpis() -> dict:
    r = df("""SELECT (SELECT COUNT(*) FROM candidates) AS candidates,
              (SELECT COUNT(*) FROM resumes) AS resumes,
              (SELECT COUNT(*) FROM resume_sources WHERE status='failed') AS failed,
              (SELECT COUNT(*) FROM resume_sources WHERE status='duplicate') AS duplicates,
              (SELECT COUNT(*) FROM candidates WHERE is_fresher=1) AS freshers,
              (SELECT ROUND(AVG(total_experience_years),1) FROM candidates) AS avg_exp,
              (SELECT ROUND(AVG(score),1) FROM resume_scores WHERE score_type='quality') AS avg_quality,
              (SELECT ROUND(AVG(score),1) FROM resume_scores WHERE score_type='ats') AS avg_ats""")
    return {k: (0 if pd.isna(v) else v) for k, v in r.iloc[0].to_dict().items()}


def candidates_df(skills=None, min_exp=None, max_exp=None, level=None, location=None, grad_year=None, name_q=None, min_quality=None) -> pd.DataFrame:
    q = """SELECT c.id, c.full_name, c.email, c.phone, c.current_location, c.total_experience_years AS exp_years, c.is_fresher,
           c.highest_level, c.graduation_year, c.review_status,
           (SELECT s.score FROM resume_scores s JOIN resumes r ON r.id=s.resume_id WHERE r.candidate_id=c.id AND r.is_latest_version=1 AND s.score_type='quality') AS quality,
           (SELECT s.score FROM resume_scores s JOIN resumes r ON r.id=s.resume_id WHERE r.candidate_id=c.id AND r.is_latest_version=1 AND s.score_type='ats') AS ats
           FROM candidates c WHERE 1=1"""
    p = {}
    if min_exp is not None: q += " AND c.total_experience_years >= :mine"; p["mine"] = min_exp
    if max_exp is not None: q += " AND c.total_experience_years <= :maxe"; p["maxe"] = max_exp
    if level: q += " AND c.highest_level = :lvl"; p["lvl"] = level
    if location: q += " AND LOWER(c.current_location) LIKE :loc"; p["loc"] = f"%{location.lower()}%"
    if grad_year: q += " AND c.graduation_year = :gy"; p["gy"] = int(grad_year)
    if name_q: q += " AND (LOWER(c.full_name) LIKE :nq OR LOWER(c.email) LIKE :nq)"; p["nq"] = f"%{name_q.lower()}%"
    for i, sk in enumerate(skills or []):  # candidate must have ALL selected skills
        q += f" AND c.id IN (SELECT cs.candidate_id FROM candidate_skills cs JOIN skills s ON s.id=cs.skill_id WHERE s.canonical_name = :sk{i})"
        p[f"sk{i}"] = sk
    out = df(q + " ORDER BY c.id DESC", **p)
    if min_quality: out = out[out["quality"].fillna(0) >= min_quality]
    return out


def skill_stats() -> pd.DataFrame:
    return df("""SELECT s.canonical_name AS skill, s.category, COUNT(cs.candidate_id) AS candidates
                 FROM skills s JOIN candidate_skills cs ON cs.skill_id=s.id GROUP BY s.id ORDER BY candidates DESC""")


def skill_pairs(limit=15) -> pd.DataFrame:
    return df("""SELECT a.canonical_name AS skill_a, b.canonical_name AS skill_b, COUNT(*) AS together
                 FROM candidate_skills x JOIN candidate_skills y ON x.candidate_id=y.candidate_id AND x.skill_id<y.skill_id
                 JOIN skills a ON a.id=x.skill_id JOIN skills b ON b.id=y.skill_id GROUP BY x.skill_id, y.skill_id
                 ORDER BY together DESC LIMIT :n""", n=limit)


def dashboard_frames() -> dict:
    return {
        "exp": df("SELECT CASE WHEN total_experience_years<1 THEN '0-1' WHEN total_experience_years<3 THEN '1-3' WHEN total_experience_years<6 THEN '3-6' WHEN total_experience_years<10 THEN '6-10' ELSE '10+' END AS bucket, COUNT(*) AS n FROM candidates GROUP BY bucket"),
        "level": df("SELECT COALESCE(highest_level,'Unknown') AS level, COUNT(*) AS n FROM candidates GROUP BY highest_level"),
        "grad": df("SELECT graduation_year AS year, COUNT(*) AS n FROM candidates WHERE graduation_year IS NOT NULL GROUP BY graduation_year ORDER BY year"),
        "loc": df("SELECT current_location AS location, COUNT(*) AS n FROM candidates WHERE current_location IS NOT NULL GROUP BY current_location ORDER BY n DESC LIMIT 10"),
        "scores": df("SELECT score_type, score FROM resume_scores"),
        "status": df("SELECT status, COUNT(*) AS n FROM resume_sources GROUP BY status"),
    }


def profile(candidate_id: int) -> dict | None:
    with session_scope() as s:
        c = s.get(Candidate, candidate_id)
        if not c: return None
        r = s.scalar(select(Resume).where(Resume.candidate_id == c.id, Resume.is_latest_version.is_(True)))
        scores = {x.score_type: {"score": x.score, "breakdown": x.breakdown, "recommendations": x.recommendations} for x in (r.scores if r else [])}
        return {
            "candidate": {k: getattr(c, k) for k in ("id", "full_name", "email", "phone", "current_location", "linkedin_url", "github_url", "total_experience_years", "highest_level", "graduation_year", "review_status")},
            "education": [{k: getattr(e, k) for k in ("degree", "specialization", "institution", "graduation_year", "cgpa", "percentage", "level", "confidence", "evidence")} for e in c.education],
            "experience": [{k: str(getattr(e, k)) if k.endswith("date") else getattr(e, k) for k in ("company", "designation", "start_date", "end_date", "is_current", "responsibilities", "confidence", "evidence")} for e in c.experience],
            "skills": [{"skill": cs.skill.canonical_name, "category": cs.skill.category, "source": cs.source_type, "confidence": cs.confidence, "evidence": cs.evidence} for cs in c.skills],
            "projects": [{"name": p.name, "description": p.description, "tech": p.tech_stack} for p in c.projects],
            "scores": scores, "text": r.extracted_text if r else "", "file_path": r.file_path if r else None,
            "versions": len(c.resumes), "conflicts": (r.extracted_json or {}).get("conflicts", []) if r else [],
            "summary": (r.extracted_json or {}).get("experience_summary", {}) if r else {},
        }


def correct_field(user: dict, candidate_id: int, field: str, new_value):
    require_role(user)
    if field not in EDITABLE:
        raise ValueError("field not editable")
    with session_scope() as s:
        c = s.get(Candidate, candidate_id)
        old = getattr(c, field)
        setattr(c, field, new_value)
        c.corrected_fields = sorted(set(c.corrected_fields or []) | {field})
        s.add(CandidateAuditHistory(candidate_id=c.id, user_id=user["id"], table_name="candidates", field_name=field, old_value=str(old), new_value=str(new_value), action="correct"))


def audit_df(candidate_id: int) -> pd.DataFrame:
    return df("SELECT changed_at, user_id, field_name, old_value, new_value, action FROM candidate_audit_history WHERE candidate_id=:c ORDER BY id DESC", c=candidate_id)


def run_jd_match(user: dict, title: str, jd_text: str, weights: dict | None = None) -> pd.DataFrame:
    require_role(user)
    req = parse_jd(jd_text)
    with session_scope() as s:
        cfg = s.scalar(select(ScoringConfig).where(ScoringConfig.is_default.is_(True)))
        w = weights or cfg.weights
        jd = JobDescription(title=title, raw_text=jd_text, parsed_requirements=req); s.add(jd); s.flush()
        cands = []
        for c in s.scalars(select(Candidate)):
            r = s.scalar(select(Resume).where(Resume.candidate_id == c.id, Resume.is_latest_version.is_(True)))
            if r:
                cands.append({"id": c.id, "text": r.extracted_text or "", "skills": {cs.skill.canonical_name for cs in c.skills},
                              "years": c.total_experience_years, "level": c.highest_level, "name": c.full_name})
        res = match_candidates(jd_text, req, cands, w)
        names = {c["id"]: c["name"] for c in cands}
        for r in res:
            s.add(CandidateJobMatch(candidate_id=r["candidate_id"], job_id=jd.id, config_id=cfg.id, match_score=r["score"], components=r["components"],
                                    matched_skills=r["matched"], missing_skills=r["missing"], explanation=r["explanation"], rank=r["rank"]))
        rows = [{"rank": r["rank"], "candidate_id": r["candidate_id"], "name": names[r["candidate_id"]], "score": r["score"],
                 "matched": ", ".join(r["matched"]), "missing": ", ".join(r["missing"]), "explanation": r["explanation"]} for r in res]
    return pd.DataFrame(rows), req


def set_match_review(user: dict, job_id: int, candidate_id: int, status: str):
    require_role(user)
    with session_scope() as s:
        m = s.scalar(select(CandidateJobMatch).where(CandidateJobMatch.job_id == job_id, CandidateJobMatch.candidate_id == candidate_id))
        if m: m.review_status, m.reviewed_by = status, user["id"]


def processing_logs(limit=200) -> pd.DataFrame:
    return df("SELECT created_at, source_id, stage, level, message FROM processing_logs ORDER BY id DESC LIMIT :n", n=limit)


def failed_sources() -> pd.DataFrame:
    return df("SELECT id, batch_id, original_filename, url, sheet_name, row_number, status, error FROM resume_sources WHERE status IN ('failed','duplicate') ORDER BY id DESC LIMIT 500")
