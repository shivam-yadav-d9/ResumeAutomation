"""JD parsing + hybrid candidate matching: skill overlap, semantic (TF-IDF or embeddings), experience, qualification."""
import re
import numpy as np
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from config import settings
from config.constants import DEFAULT_MATCH_WEIGHTS
from modules.information_extraction.extract import extract_skills

QUAL_PATTERNS = {"UG": r"b\.?\s?tech|b\.?\s?e\b|bachelor|b\.?\s?sc|bca|graduate", "PG": r"m\.?\s?tech|master|mba|mca|m\.?\s?sc|post.?graduate"}


def parse_jd(text: str) -> dict:
    skills = sorted({s.canonical for s in extract_skills(text)})
    yrs = re.findall(r"(\d{1,2})\+?\s*(?:-\s*\d+\s*)?(?:years|yrs)", text, re.I)
    quals = [k for k, p in QUAL_PATTERNS.items() if re.search(p, text, re.I)]
    return {"skills": skills, "min_years": min(map(int, yrs)) if yrs else None, "qualification": quals}


def _semantic(jd_text: str, texts: list[str]) -> np.ndarray:
    if settings.USE_EMBEDDINGS:
        try:
            from sentence_transformers import SentenceTransformer
            m = SentenceTransformer("all-MiniLM-L6-v2")
            emb = m.encode([jd_text] + texts, normalize_embeddings=True)
            return emb[1:] @ emb[0]
        except Exception:
            pass
    if not texts:
        return np.array([])
    vec = TfidfVectorizer(stop_words="english", ngram_range=(1, 2), sublinear_tf=True)
    X = vec.fit_transform([jd_text] + texts)
    return cosine_similarity(X[0], X[1:]).ravel()


def match_candidates(jd_text: str, jd_req: dict, candidates: list[dict], weights: dict | None = None) -> list[dict]:
    """candidates: [{id, text, skills:set, years, level}] -> ranked results with full explanation (no protected attributes used)."""
    w = {**DEFAULT_MATCH_WEIGHTS, **(weights or {})}
    tot = sum(w.values()) or 1
    sem = _semantic(jd_text, [c["text"] for c in candidates])
    jd_sk = set(jd_req.get("skills", []))
    res = []
    for c, s in zip(candidates, sem):
        matched = sorted(jd_sk & c["skills"])
        missing = sorted(jd_sk - c["skills"])
        sk = len(matched) / len(jd_sk) if jd_sk else 0.0
        my = jd_req.get("min_years")
        ex = min((c["years"] or 0) / my, 1.0) if my else 1.0
        q = jd_req.get("qualification") or []
        ql = 1.0 if not q else 1.0 if (c["level"] in q or (c["level"] == "PG" and "UG" in q)) else 0.4
        comp = {"skills": sk, "semantic": float(s), "experience": ex, "qualification": ql}
        score = sum(comp[k] * w[k] for k in comp) / tot * 100
        expl = (f"Matched {len(matched)}/{len(jd_sk)} required skills; semantic similarity {s:.2f}; "
                f"experience {c['years'] or 0}y vs required {my or 'n/a'}y.")
        res.append({"candidate_id": c["id"], "score": round(score, 1), "components": {k: round(v, 3) for k, v in comp.items()},
                    "matched": matched, "missing": missing, "explanation": expl})
    res.sort(key=lambda r: r["score"], reverse=True)
    for i, r in enumerate(res, 1):
        r["rank"] = i
    return res
