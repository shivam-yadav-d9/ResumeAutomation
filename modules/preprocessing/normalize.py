"""Text normalization, header/footer removal and section detection."""
import re
from collections import Counter

SECTION_KEYWORDS = {
    "summary": ["summary", "professional summary", "objective", "career objective", "profile", "about me", "about"],
    "education": ["education", "academic background", "academics", "educational qualification", "educational qualifications", "qualifications", "academic qualifications"],
    "experience": ["experience", "work experience", "professional experience", "employment history", "work history", "employment", "internships", "internship"],
    "skills": ["skills", "technical skills", "key skills", "core competencies", "technologies", "tech stack", "skill set", "areas of expertise"],
    "projects": ["projects", "academic projects", "personal projects", "key projects", "project work"],
    "certifications": ["certifications", "certificates", "licenses", "licenses & certifications", "courses", "training"],
    "awards": ["awards", "achievements", "honors", "accomplishments"],
    "languages": ["languages"],
}
_LOOKUP = {k: sec for sec, ks in SECTION_KEYWORDS.items() for k in ks}


def remove_repeated_lines(pages: list[str]) -> list[str]:
    if len(pages) < 3:
        return pages
    cnt = Counter()
    for p in pages:
        for l in {l.strip() for l in p.splitlines() if l.strip()}:
            cnt[l] += 1
    rep = {l for l, c in cnt.items() if c >= max(3, len(pages) * 0.6) and len(l) < 80}
    return ["\n".join(l for l in p.splitlines() if l.strip() not in rep) for p in pages]


def normalize_text(pages: list[str]) -> str:
    text = "\n".join(remove_repeated_lines(pages))
    text = text.replace("\r", "\n").replace("\u00a0", " ").replace("\u2022", "•")
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    text = re.sub(r"[^\S\n]*\n[^\S\n]*", "\n", text)
    return text.strip()


def heading_of(line: str):
    s = re.sub(r"[^A-Za-z& ]", "", line).strip().lower()
    if not s or len(line.strip()) > 45 or len(s.split()) > 4:
        return None
    return _LOOKUP.get(s)


def split_sections(text: str) -> dict[str, str]:
    """Return {'header': ..., 'education': ..., ...}; text before the first heading is 'header'."""
    sections, current, buf = {}, "header", []
    for line in text.splitlines():
        h = heading_of(line)
        if h:
            sections[current] = "\n".join(buf).strip() if current not in sections else sections[current] + "\n" + "\n".join(buf)
            current, buf = h, []
        else:
            buf.append(line)
    sections[current] = "\n".join(buf).strip() if current not in sections else sections[current] + "\n" + "\n".join(buf)
    return {k: v for k, v in sections.items() if v.strip()}
