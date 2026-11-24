"""Split resume text into a header (name/contact) and named sections."""
from __future__ import annotations

import re
from dataclasses import dataclass, field

ALIASES = {
    "summary": ["summary", "professional summary", "profile", "professional profile", "about me", "about",
                "objective", "career objective", "career summary", "executive summary", "personal statement",
                "summary of qualifications", "overview"],
    "experience": ["experience", "work experience", "professional experience", "employment history",
                   "work history", "employment", "career history", "relevant experience", "internships",
                   "internship", "experience and internships", "professional background"],
    "projects": ["projects", "personal projects", "key projects", "academic projects", "selected projects",
                 "project experience", "side projects"],
    "skills": ["skills", "technical skills", "core competencies", "key skills", "competencies", "technologies",
               "skills and tools", "tools and technologies", "tech stack", "core skills", "areas of expertise",
               "expertise", "skill set", "skills and abilities", "technical proficiencies"],
    "education": ["education", "academic background", "education and training", "academics",
                  "educational background", "qualifications", "academic qualifications"],
    "certifications": ["certifications", "certificates", "licenses", "licenses and certifications",
                       "certifications and licenses", "courses", "training", "certifications and training",
                       "professional development", "coursework", "relevant coursework"],
    "awards": ["awards", "achievements", "honors", "honours", "accomplishments", "awards and honors",
               "honors and awards", "awards and achievements", "key achievements"],
    "publications": ["publications", "research", "papers", "research and publications"],
    "volunteer": ["volunteer", "volunteering", "volunteer experience", "community service",
                  "leadership", "leadership and activities", "activities", "extracurricular activities",
                  "extracurriculars", "positions of responsibility"],
    "languages": ["languages", "language skills"],
    "interests": ["interests", "hobbies", "hobbies and interests", "personal interests"],
    "references": ["references", "referees"],
}

TITLES = {
    "summary": "Professional Summary", "experience": "Experience", "projects": "Projects", "skills": "Skills",
    "education": "Education", "certifications": "Certifications", "awards": "Awards & Achievements",
    "publications": "Publications", "volunteer": "Leadership & Activities", "languages": "Languages",
    "interests": "Interests", "references": "References",
}

# Fuzzy roots, used only for ALL-CAPS or colon-terminated lines.
_ROOTS = [("experience", "experience"), ("employment", "experience"), ("project", "projects"),
          ("skill", "skills"), ("competenc", "skills"), ("education", "education"), ("academic", "education"),
          ("certif", "certifications"), ("licen", "certifications"), ("course", "certifications"),
          ("summary", "summary"), ("profile", "summary"), ("objective", "summary"), ("award", "awards"),
          ("achievement", "awards"), ("honor", "awards"), ("publication", "publications"),
          ("volunteer", "volunteer"), ("leadership", "volunteer"), ("activit", "volunteer"),
          ("language", "languages"), ("interest", "interests"), ("hobb", "interests"), ("reference", "references")]


def _norm(s: str) -> str:
    s = s.strip().lower().replace("&", " and ")
    s = re.sub(r"[#*_:|/\-–—•.]+", " ", s)
    return re.sub(r"\s+", " ", s).strip()


LOOKUP = {_norm(a): kind for kind, aliases in ALIASES.items() for a in aliases}


@dataclass
class Section:
    kind: str
    title: str
    lines: list[str] = field(default_factory=list)

    @property
    def body(self) -> str:
        return "\n".join(self.lines).strip()

    @property
    def display_title(self) -> str:
        return TITLES.get(self.kind) or self.title.strip(" :#*").title()


@dataclass
class ParsedResume:
    header: str
    sections: list[Section]


def heading_kind(line: str) -> str | None:
    s = line.strip().strip("#* ")
    if not s or len(s) > 45 or s.startswith("- "):
        return None
    n = _norm(s)
    if n in LOOKUP:
        return LOOKUP[n]
    letters = re.sub(r"[^A-Za-z]", "", s)
    is_caps = len(letters) >= 4 and s.upper() == s
    if (is_caps or s.endswith(":")) and len(n.split()) <= 5 and not re.search(r"\d|@", s):
        for root, kind in _ROOTS:
            if root in n:
                return kind
        if is_caps and len(n.split()) <= 3:
            return "other"
    return None


def split_sections(text: str) -> ParsedResume:
    header: list[str] = []
    sections: list[Section] = []
    cur: Section | None = None
    seen_content = False
    for line in text.split("\n"):
        stripped = line.strip()
        kind = heading_kind(stripped) if seen_content else None
        if kind is None and seen_content and ":" in stripped[:40]:
            # "Skills: Python, SQL" — heading and content on one line
            head, rest = stripped.split(":", 1)
            k = LOOKUP.get(_norm(head))
            if k and rest.strip():
                cur = Section(k, head, [rest.strip()])
                sections.append(cur)
                continue
        if stripped:
            seen_content = True
        if kind:
            # merge repeated headings of the same kind (e.g. two-column PDFs)
            existing = next((s for s in sections if s.kind == kind and kind != "other"), None)
            if existing:
                cur = existing
            else:
                cur = Section(kind, stripped)
                sections.append(cur)
            continue
        (cur.lines if cur else header).append(line)

    # A long paragraph right under the contact block is an unlabeled summary.
    if not any(s.kind == "summary" for s in sections):
        keep, summary = [], []
        for i, l in enumerate(header):
            if i > 0 and len(l.split()) >= 12 and "@" not in l:
                summary.append(l)
            else:
                keep.append(l)
        if summary:
            header = keep
            sections.insert(0, Section("summary", "Summary", summary))

    return ParsedResume("\n".join(header).strip(), [s for s in sections if s.body])
