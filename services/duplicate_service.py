"""Duplicate SUGGESTIONS only (exact email/phone, controlled fuzzy name). Merging is always manual."""
from rapidfuzz import fuzz
from sqlalchemy import select, or_
from config.constants import FUZZY_NAME_THRESHOLD
from database.models import Candidate, DuplicateRecord, CandidateAuditHistory, CandidateSkill, Resume


def _exists(s, a, b):
    return s.scalar(select(DuplicateRecord.id).where(or_(
        (DuplicateRecord.candidate_id == a) & (DuplicateRecord.duplicate_candidate_id == b),
        (DuplicateRecord.candidate_id == b) & (DuplicateRecord.duplicate_candidate_id == a))))


def detect_for_candidate(s, cand: Candidate):
    others = s.scalars(select(Candidate).where(Candidate.id != cand.id)).all()
    for o in others:
        mt, sim = None, 0.0
        if cand.email and o.email and cand.email == o.email:
            mt, sim = "email", 1.0
        elif cand.phone and o.phone and cand.phone[-10:] == o.phone[-10:]:
            mt, sim = "phone", 1.0
        elif cand.linkedin_url and o.linkedin_url and cand.linkedin_url.rstrip("/").lower() == o.linkedin_url.rstrip("/").lower():
            mt, sim = "linkedin", 1.0
        elif cand.full_name and o.full_name:
            r = fuzz.token_sort_ratio(cand.full_name.lower(), o.full_name.lower())
            if r >= FUZZY_NAME_THRESHOLD:
                mt, sim = "fuzzy_name", r / 100
        if mt and not _exists(s, cand.id, o.id):
            s.add(DuplicateRecord(candidate_id=cand.id, duplicate_candidate_id=o.id, match_type=mt, similarity=sim))


def merge(s, record_id: int, user_id: int, keep: int):
    """Manual merge: move resumes/skills of the other candidate into `keep`, log it, delete the other."""
    rec = s.get(DuplicateRecord, record_id)
    other = rec.duplicate_candidate_id if keep == rec.candidate_id else rec.candidate_id
    kept_skills = {cs.skill_id for cs in s.scalars(select(CandidateSkill).where(CandidateSkill.candidate_id == keep))}
    for r in s.scalars(select(Resume).where(Resume.candidate_id == other)):
        r.candidate_id, r.is_latest_version = keep, False
    for cs in s.scalars(select(CandidateSkill).where(CandidateSkill.candidate_id == other)):
        if cs.skill_id in kept_skills: s.delete(cs)
        else: cs.candidate_id = keep
    s.add(CandidateAuditHistory(candidate_id=keep, user_id=user_id, table_name="candidates", field_name="merge", old_value=str(other), new_value=str(keep), action="merge"))
    for d in s.scalars(select(DuplicateRecord).where(or_(DuplicateRecord.candidate_id == other, DuplicateRecord.duplicate_candidate_id == other))):
        s.delete(d)
    s.flush()
    s.delete(s.get(Candidate, other))
