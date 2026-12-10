"""Generates SYNTHETIC test resumes (PDF/DOCX/TXT) into a folder. For testing only - never loaded into the app automatically."""
import sys
from pathlib import Path
import docx
try:
    import pymupdf as fitz
except ImportError:
    import fitz

R1 = open(Path(__file__).resolve().parent.parent / "tests" / "test_core.py").read().split('RESUME = """')[1].split('"""')[0]
R2 = """Priya Nair
priya.nair@example.com
+91 91234 56780
Location: Bengaluru

EDUCATION
MBA, Christ University 2018 - 2020

EXPERIENCE
Marketing Executive, BrightAds Pvt Ltd   Jul 2020 - Aug 2023
• Ran digital marketing and SEO campaigns that grew leads by 40 percent for enterprise clients.

SKILLS
SEO, Marketing, Excel, Communication, Sales
"""
R3 = """Aman Verma
aman.verma@example.com
9988776655

EDUCATION
B.Tech in Information Technology, XYZ Institute of Technology 2020 - 2024  CGPA: 8.1/10

PROJECTS
Chat App
• Built with React, Node.js and MongoDB

SKILLS
Python, React, Node.js, MongoDB, Git
"""

def main(out: Path):
    out.mkdir(parents=True, exist_ok=True)
    d = fitz.open(); y = 60; page = d.new_page()
    for line in R1.splitlines():
        if y > 780: page = d.new_page(); y = 60
        page.insert_text((50, y), line, fontsize=10); y += 14
    d.save(out / "rahul_sharma.pdf")
    doc = docx.Document()
    for line in R2.splitlines(): doc.add_paragraph(line)
    doc.save(out / "priya_nair.docx")
    (out / "aman_verma.txt").write_text(R3)
    (out / "rahul_copy.txt").write_text(R1)  # same person, different file -> same candidate (new version)
    return out

if __name__ == "__main__":
    print(main(Path(sys.argv[1] if len(sys.argv) > 1 else "storage/demo_samples")))
