"""Hybrid rules-based information extraction. Missing values stay None (never invented).
Protected attributes (gender, age, religion, photo...) are deliberately never extracted."""
import json, re
from datetime import date
from functools import lru_cache
from config import settings, constants
from modules.common.schemas import (CandidateRecord, FieldValue, EducationItem, ExperienceItem, SkillItem)
from modules.preprocessing.normalize import split_sections

EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
PHONE_RE = re.compile(r"(?<![\d/])\+?\d[\d\s\-().]{8,17}\d(?![\d/])")
LINKEDIN_RE = re.compile(r"(?:https?://)?(?:[a-z]{2,3}\.)?linkedin\.com/in/[\w\-%]+/?", re.I)
GITHUB_RE = re.compile(r"(?:https?://)?(?:www\.)?github\.com/[\w\-]+/?", re.I)
URL_RE = re.compile(r"https?://[^\s,;|)]+", re.I)
NAME_STOP = re.compile(r"resume|curriculum|vitae|cv\b|email|phone|mobile|address|http|www|@|\d", re.I)
LOCATION_RE = re.compile(r"(?:location|address|city|based in)\s*[:\-]\s*([A-Za-z ,.]{3,60})", re.I)

MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}
DATE_RE = r"(?:(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?,?\s+\d{4}|\d{1,2}/\d{4}|\d{4})"
RANGE_RE = re.compile(rf"({DATE_RE})\s*(?:-|–|—|to)\s*({DATE_RE}|present|current|till date|ongoing|now)", re.I)
DEGREE_RE = re.compile(
    r"\b(b\.?\s?tech|b\.?\s?e\.?|b\.?\s?sc|b\.?\s?com|b\.?\s?a\.?|bca|bba|m\.?\s?tech|m\.?\s?sc|mba|mca|m\.?\s?e\.?|m\.?\s?s\.?|m\.?\s?com|ph\.?\s?d|bachelor[^,\n|]*|master[^,\n|]*|diploma[^,\n|]*|12th|10th|hsc|ssc|higher secondary)\b", re.I)
INSTITUTION_RE = re.compile(r"[^\n|,]*\b(university|college|institute|school|iit|nit|iiit|academy|vidyalaya)\b[^\n|,]*", re.I)
TITLE_WORDS = re.compile(r"engineer|developer|analyst|manager|intern|lead|consultant|architect|designer|scientist|executive|associate|officer|administrator|specialist|trainee|director|head|programmer|tester|recruiter|coordinator", re.I)
PG_RE = re.compile(r"^(m\.?\s?tech|m\.?\s?sc|mba|mca|m\.?\s?e\.?|m\.?\s?s\.?|m\.?\s?com|ph\.?\s?d|master)", re.I)
UG_RE = re.compile(r"^(b\.?\s?tech|b\.?\s?e\.?|b\.?\s?sc|b\.?\s?com|b\.?\s?a\.?|bca|bba|bachelor|diploma)", re.I)


# ---------- skills ----------
@lru_cache(maxsize=1)
def load_skill_patterns():
    data = json.loads(settings.SKILLS_FILE.read_text(encoding="utf-8"))
    pats = []
    for cat, skills in data.items():
        for canon, aliases in skills.items():
            names = {canon.lower(), *[a.lower() for a in aliases]}
            rx = "|".join(re.escape(n) for n in sorted(names, key=len, reverse=True))
            pats.append((canon, cat, re.compile(rf"(?<![A-Za-z0-9+#.]){'(?:' + rx + ')'}(?![A-Za-z0-9+#])", re.I)))
    return pats


def extract_skills(text: str, skills_section: str = "") -> list[SkillItem]:
    out = []
    for canon, cat, rx in load_skill_patterns():
        m = rx.search(text)
        if m:
            s, e = max(0, m.start() - 40), min(len(text), m.end() + 40)
            in_sec = bool(skills_section and rx.search(skills_section))
            out.append(SkillItem(name=m.group(0), canonical=canon, category=cat,
                                 source_type="explicit", confidence=0.95 if in_sec else 0.8,
                                 evidence=text[s:e].replace("\n", " ").strip()))
    return out


# ---------- personal ----------
def _fv(value, conf, snippet="", source="explicit"):
    return FieldValue(value=value, confidence=conf if value else 0.0, source_type=source, evidence={"snippet": snippet} if value else {})


def extract_personal(text: str, sections: dict) -> dict[str, FieldValue]:
    head = sections.get("header", "") or text[:600]
    p = {}
    emails = EMAIL_RE.findall(text)
    p["email"] = _fv(emails[0].lower() if emails else None, 0.98, emails[0] if emails else "")
    if len(set(e.lower() for e in emails)) > 1:
        p["email"].conflicts = sorted(set(e.lower() for e in emails))[1:]
    phone, snip = None, ""
    for m in PHONE_RE.finditer(text[:2500]):
        digits = re.sub(r"\D", "", m.group(0))
        if 10 <= len(digits) <= 13 and not re.fullmatch(r"(?:(?:19|20)\d{2}\D*){2,}", m.group(0).strip()):
            phone, snip = ("+" if m.group(0).strip().startswith("+") else "") + digits, m.group(0)
            break
    p["phone"] = _fv(phone, 0.9, snip)
    name = None
    for line in head.splitlines()[:6]:
        l = line.strip(" \t|-•")
        words = l.split()
        if 1 < len(words) <= 4 and not NAME_STOP.search(l) and all(re.fullmatch(r"[A-Za-z.'\-]+", w) for w in words):
            name = l.title() if l.isupper() else l
            break
    p["full_name"] = _fv(name, 0.75, name or "")
    li, gh = LINKEDIN_RE.search(text), GITHUB_RE.search(text)
    p["linkedin"] = _fv(li.group(0) if li else None, 0.95, li.group(0) if li else "")
    p["github"] = _fv(gh.group(0) if gh else None, 0.95, gh.group(0) if gh else "")
    loc = LOCATION_RE.search(text)
    p["current_location"] = _fv(loc.group(1).strip(" ,.") if loc else None, 0.7, loc.group(0) if loc else "")
    others = [u for u in URL_RE.findall(text) if "linkedin" not in u.lower() and "github" not in u.lower()]
    p["portfolio"] = _fv(others[0] if others else None, 0.6, others[0] if others else "")
    return p


# ---------- dates ----------
def parse_date(s: str, end: bool = False):
    """Returns (date, precision). Year-only dates keep precision='year' and are never guessed as months."""
    s = s.strip().lower()
    today = date.today()
    if s in ("present", "current", "till date", "ongoing", "now"):
        return today, "month"
    m = re.match(r"([a-z]+)\.?,?\s+(\d{4})", s)
    if m and m.group(1)[:3] in MONTHS:
        return date(int(m.group(2)), MONTHS[m.group(1)[:3]], 1), "month"
    m = re.match(r"(\d{1,2})/(\d{4})", s)
    if m and 1 <= int(m.group(1)) <= 12:
        return date(int(m.group(2)), int(m.group(1)), 1), "month"
    m = re.match(r"(\d{4})", s)
    if m:
        y = int(m.group(1))
        return (date(y, 12, 1) if end else date(y, 1, 1)), "year"
    return None, None


def _mi(d: date) -> int:
    return d.year * 12 + d.month


def summarize_experience(items: list[ExperienceItem]) -> dict:
    """Merge overlapping intervals, report gaps and overlaps (gaps are reported, never penalized)."""
    iv = []
    for e in items:
        if e.start_date and e.end_date:
            a, b = date.fromisoformat(e.start_date), date.fromisoformat(e.end_date)
            if b >= a:
                iv.append((_mi(a), _mi(b) + 1, e))
    iv.sort(key=lambda x: x[0])
    merged, overlaps, gaps = [], [], []
    for a, b, e in iv:
        if merged and a < merged[-1][1]:
            overlaps.append({"company": e.company, "months": min(b, merged[-1][1]) - a})
            merged[-1][1] = max(merged[-1][1], b)
        else:
            if merged and a - merged[-1][1] >= constants.GAP_MONTHS_THRESHOLD:
                gaps.append({"months": a - merged[-1][1]})
            merged.append([a, b])
    months = sum(b - a for a, b in merged)
    return {"total_years": round(months / 12, 1), "gaps": gaps, "overlaps": overlaps}


def extract_experience(section: str) -> list[ExperienceItem]:
    lines = [l.strip() for l in section.splitlines() if l.strip()]
    items, cur, prev = [], None, ""
    for line in lines:
        m = RANGE_RE.search(line)
        if m:
            if cur:
                items.append(cur)
            head = (line[:m.start()] + " " + line[m.end():]).strip(" \t|,-–—@()")
            if not head and prev:
                head = prev
            comp = desig = None
            parts = [x.strip() for x in re.split(r"\s+at\s+|\s+@\s+|\s*\|\s*|\s+-\s+|\s+–\s+|,\s*", head) if x.strip()]
            for part in parts:
                if TITLE_WORDS.search(part) and not desig:
                    desig = part
                elif not comp:
                    comp = part
            sd, p1 = parse_date(m.group(1))
            ed, p2 = parse_date(m.group(2), end=True)
            cur = ExperienceItem(company=comp, designation=desig, start_date=sd.isoformat() if sd else None,
                                 end_date=ed.isoformat() if ed else None, precision="year" if "year" in (p1, p2) else "month",
                                 is_current=m.group(2).lower() in ("present", "current", "till date", "ongoing", "now"),
                                 is_internship="intern" in head.lower(), confidence=0.8 if comp and desig else 0.55,
                                 evidence=line)
        elif cur:
            cur.responsibilities += (("\n" if cur.responsibilities else "") + line.lstrip("•-*▪ ").strip())
        prev = line
    if cur:
        items.append(cur)
    return items


def extract_education(section: str) -> list[EducationItem]:
    lines = [l.strip() for l in section.splitlines() if l.strip()]
    items = []
    for i, line in enumerate(lines):
        dm = DEGREE_RE.search(line)
        if not dm:
            continue
        window = " ".join(lines[max(0, i - 1): i + 2])
        inst = INSTITUTION_RE.search(line) or INSTITUTION_RE.search(window)
        years = [int(y) for y in re.findall(r"\b((?:19|20)\d{2})\b", window)]
        cg = re.search(r"(?:cgpa|gpa)[:\s]*([0-9](?:\.\d{1,2})?)|([0-9]\.\d{1,2})\s*/\s*10", window, re.I)
        pc = re.search(r"(\d{2}(?:\.\d+)?)\s*%", window)
        deg = dm.group(0).strip()
        spec = re.search(r"(?:in|of)\s+([A-Za-z &]{3,50}?)(?:[,|(\n]|\s{2,}|$)", line[dm.end() - 0:] if False else line)
        level = "PG" if PG_RE.match(deg) else "UG" if UG_RE.match(deg) else "12th" if re.match(r"12th|hsc|higher", deg, re.I) else "10th" if re.match(r"10th|ssc", deg, re.I) else None
        if items and items[-1].degree == deg and items[-1].evidence == line:
            continue
        items.append(EducationItem(degree=deg, specialization=spec.group(1).strip() if spec else None,
                                   institution=inst.group(0).strip(" -–|") if inst else None,
                                   start_year=min(years) if len(years) > 1 else None,
                                   graduation_year=max(years) if years else None,
                                   cgpa=float(cg.group(1) or cg.group(2)) if cg else None,
                                   percentage=float(pc.group(1)) if pc else None, level=level,
                                   confidence=0.8 if inst and years else 0.55, evidence=line))
    return items


def extract_projects(section: str) -> list[dict]:
    projs, cur = [], None
    for l in [x.strip() for x in section.splitlines() if x.strip()]:
        if not l.startswith(("•", "-", "*", "▪")) and len(l) < 80:
            cur = {"name": l.rstrip(":"), "description": ""}
            projs.append(cur)
        elif cur:
            cur["description"] += (" " if cur["description"] else "") + l.lstrip("•-*▪ ")
    for p in projs:
        p["tech_stack"] = [s.canonical for s in extract_skills(p["name"] + " " + p["description"])]
    return projs[:20]


def extract_certs(section: str) -> list[dict]:
    out = []
    for l in [x.strip(" •-*▪\t") for x in section.splitlines() if x.strip()]:
        y = re.search(r"\b((?:19|20)\d{2})\b", l)
        out.append({"name": l[:200], "issuer": None, "year": int(y.group(1)) if y else None})
    return out[:30]


# ---------- main ----------
def build_record(text: str, meta: dict) -> CandidateRecord:
    sections = split_sections(text)
    rec = CandidateRecord(meta=meta)
    rec.personal = extract_personal(text, sections)
    rec.education = extract_education(sections.get("education", ""))
    rec.experience = extract_experience(sections.get("experience", ""))
    rec.experience_summary = summarize_experience(rec.experience)
    claim = re.search(r"(\d{1,2})\+?\s*(?:years|yrs)\s+(?:of\s+)?(?:experience|exp)", text, re.I)
    if claim:
        rec.experience_summary["claimed_years"] = int(claim.group(1))
        calc = rec.experience_summary["total_years"]
        if abs(calc - int(claim.group(1))) > 2:
            rec.conflicts.append({"field": "experience", "values": [calc, int(claim.group(1))], "note": "computed vs claimed years differ"})
    rec.skills = extract_skills(text, sections.get("skills", ""))
    rec.projects = extract_projects(sections.get("projects", ""))
    rec.certifications = extract_certs(sections.get("certifications", ""))
    missing = [k for k in ("full_name", "email", "phone") if not rec.personal[k].value]
    if not rec.education: missing.append("education")
    if not rec.experience: missing.append("experience")
    if not rec.skills: missing.append("skills")
    rec.quality_flags = {"missing_fields": missing, "inconsistent_dates": [e.evidence for e in rec.experience if e.start_date and e.end_date and e.end_date < e.start_date],
                         "invalid_contacts": [k for k in ("email", "phone") if rec.personal[k].value is None], "sections_found": sorted(sections)}
    return rec
