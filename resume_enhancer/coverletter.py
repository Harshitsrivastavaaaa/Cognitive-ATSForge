"""Cover letter writer, built so a 1B model can't put false claims in the letter.

Code owns the letter's frame: letterhead (name and contact from the resume), date, greeting,
sign-off, and the choice of which resume achievements to feature (picked by relevance to
the job). The LLM writes three short paragraphs, one prompt each. Every sentence is checked;
sentences that claim tools, skills or numbers that aren't in the resume are dropped, and a
paragraph that comes back unusable is replaced by a clean template paragraph.
"""
from __future__ import annotations

import json
import re
from datetime import date

from . import llm
from . import skills as sk
from .enhancer import (_cap, _has, _invented_numbers, coverage, extract_keywords, format_entry_header,
                       format_header, parse_entries)
from .sections import split_sections

SYSTEM = """You are an expert cover letter writer. You write in the first person as the candidate.
STRICT RULES:
- Use ONLY facts from the candidate's resume. Never invent employers, projects, numbers, results, skills or tools.
- Sound natural and specific, not generic. Short sentences. No clichés like "I am writing to express".
- Output ONLY the paragraph text. No greeting, no sign-off, no placeholders like [Company], no notes."""

TONES = {
    "professional": "polished and professional",
    "enthusiastic": "warm and enthusiastic, but still professional",
    "concise": "brief and direct; every sentence must count",
}

PLACEHOLDER = re.compile(r"\[[^\]]*\]|\{[^}]*\}|<[^>]*>|\b(your name|company name|hiring manager's name|xyz|abc corp)\b", re.I)
SALUTATION = re.compile(r"^(dear|to whom|hi|hello|sincerely|best regards|kind regards|regards|thank you,|yours)\b", re.I)


# --------------------------------------------------------------------------- facts from resume / JD

def _clean_resume_text(text: str) -> str:
    """Accept either raw resume text or the enhanced markdown produced by the app."""
    text = re.sub(r"^#{1,3}\s*", "", text, flags=re.M)
    return text.replace("**", "")


def candidate_facts(resume: str) -> dict:
    text = _clean_resume_text(resume)
    parsed = split_sections(text)
    header_md = format_header(parsed.header)
    lines = header_md.split("\n") if header_md else []
    name = lines[0][2:].strip() if lines and lines[0].startswith("# ") else ""
    contact = lines[1] if len(lines) > 1 else ""

    latest_role, bullets, skills_list = "", [], []
    for s in parsed.sections:
        if s.kind in ("experience", "projects", "volunteer"):
            for head, bl in parse_entries(s.body):
                h = format_entry_header(head)
                if h and not latest_role and s.kind == "experience":
                    latest_role = h[4:].split(" | ")[0].strip()
                bullets += [b for b in bl if len(b) > 15]
        elif s.kind == "skills":
            for line in s.body.split("\n"):
                line = re.sub(r"^[^:]{1,40}:\s*", "", line.strip().lstrip("-• "))
                skills_list += [x.strip(" .") for x in re.split(r"[,;|•]", line) if 1 < len(x.strip()) < 40]
        elif s.kind == "summary" and not latest_role:
            m = re.match(r"([A-Z][A-Za-z /&-]{3,40}?)\s+(?:with|experienced|specializing|skilled)\b", s.body)
            if m:
                latest_role = m.group(1)
    return {"name": name, "contact": contact, "latest_role": latest_role, "bullets": bullets,
            "skills": list(dict.fromkeys(skills_list)), "text": text}


def job_facts(jd: str, model: str) -> dict:
    """Job title and company, only accepted when they literally appear in the posting."""
    title = company = ""
    try:
        raw = llm.chat(model, "You extract facts from job postings. Reply with JSON only.",
                       f"JOB POSTING:\n\"\"\"\n{jd[:3000]}\n\"\"\"\n\nReply with JSON: "
                       '{"title": "<job title>", "company": "<company name>"}. Use "" if not stated.',
                       temperature=0, max_tokens=80)
        m = re.search(r"\{.*\}", raw, re.S)
        data = json.loads(m.group(0)) if m else {}
        jd_l = jd.lower()
        t, c = str(data.get("title", "")).strip(), str(data.get("company", "")).strip()
        title = t if t and t.lower() in jd_l and len(t) < 70 else ""
        company = c if c and c.lower() in jd_l and len(c) < 60 and c.lower() not in ("the company", "company") else ""
    except (llm.LLMError, ValueError):
        pass
    if not title:  # first short line of a posting is very often the title
        first = next((l.strip(" #*:-") for l in jd.split("\n") if l.strip()), "")
        if 0 < len(first) <= 60 and len(first.split()) <= 8:
            title = re.split(r"\s+[-–—|]\s+", first)[0].strip()
    return {"title": title, "company": company}


def pick_highlights(bullets: list[str], keywords: list[str], n: int = 3) -> list[str]:
    scored = []
    for i, b in enumerate(bullets):
        bl = b.lower()
        score = sum(2 for k in keywords if _has(bl, k)) + (1 if re.search(r"\d", b) else 0)
        scored.append((-score, i, b))
    scored.sort()
    return [b for _, _, b in scored[:n]]


# --------------------------------------------------------------------------- paragraph writing

SOURCE_CLAIM = re.compile(r",?\s*(?:as\s+)?(?:advertised|posted|listed|seen|found)\s+(?:on|in|at|through)\s+"
                          r"(?:the\s+)?([A-Za-z]\w*(?:\.\w+)*(?:\s[A-Z]\w*(?:\.\w+)*)?)", re.I)
CLICHES = [
    (re.compile(r"^I am writing to (?:express my (?:strong |keen )?interest in|apply for)\s+", re.I), "I am excited to apply for "),
    (re.compile(r"^I am writing to\s+", re.I), "I would like to "),
]


def _filter_paragraph(raw: str, facts_src: str, keywords: list[str], number_src: str, jd: str = "") -> str:
    """facts_src: the resume only (skills/tools must come from it). number_src: where numbers may come from."""
    text = " ".join(l.strip().lstrip("-*#> ").strip() for l in raw.replace("**", "").split("\n") if l.strip())
    text = re.sub(r"^(paragraph\s*\d*|opening|closing|body)\s*[:\-]\s*", "", text, flags=re.I).strip('" ')
    kept = []
    text = re.sub(r"^(dear|hi|hello|to)\s[^,.]{0,50},\s*", "", text, flags=re.I)  # keep what follows a greeting
    for pat, repl in CLICHES:
        text = pat.sub(repl, text)
    for sent in re.split(r"(?<=[.!?])\s+", text):
        s = sent.strip()
        # "as advertised on LinkedIn": the model can't know where the job was seen, unless the posting says so
        m = SOURCE_CLAIM.search(s)
        if m and m.group(1).lower() not in jd.lower():
            if re.fullmatch(r"[\s.!?\"')]*", s[m.end():]):
                s = (s[:m.start()].rstrip(" ,") + s[m.end():]).strip()  # trailing clause: trim it
            else:
                continue  # claim inside the sentence: drop the sentence
        if not s or SALUTATION.match(s) or PLACEHOLDER.search(s):
            continue
        if re.match(r"^(here|sure|certainly|okay)\b", s, re.I):
            continue
        if _invented_numbers(s, number_src) or sk.new_terms(s, facts_src, keywords):
            continue
        kept.append(_cap(s))
    return " ".join(kept).strip()


def _write(model: str, prompt: str, facts_src: str, keywords: list[str], number_src: str, max_tokens: int,
           jd: str = ""):
    raw = ""
    for tok in llm.chat_stream(model, SYSTEM, prompt, temperature=0.4, max_tokens=max_tokens):
        raw += tok
        yield {"type": "token", "text": tok}
    return _filter_paragraph(raw, facts_src, keywords, number_src, jd)


def _join(items: list[str]) -> str:
    items = [i for i in items if i]
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1] if items else ""


def _as_a(role: str) -> str:
    """'Software Developer' -> 'a software developer', 'Engineer' -> 'an engineer' (acronyms kept)."""
    role = " ".join(w if (w.isupper() and len(w) > 1) else w.lower() for w in role.split())
    return ("an " if role[:1].lower() in "aeiou" else "a ") + role


def _lower_first(s: str) -> str:
    s = s.strip().rstrip(".")
    return s[:1].lower() + s[1:] if s[:2] != s[:2].upper() else s


def generate(resume: str, jd: str, model: str = llm.DEFAULT_MODEL, company: str = "", manager: str = "",
             title: str = "", tone: str = "professional"):
    """Generator of NDJSON-able events; the final 'done' event carries the letter markdown."""
    tone_desc = TONES.get(tone, TONES["professional"])
    facts = candidate_facts(resume)
    src = facts["text"]

    yield {"type": "status", "message": "Reading the job description…"}
    keywords = extract_keywords(jd, model)
    job = job_facts(jd, model) if not (company and title) else {"title": title, "company": company}
    title = (title or job["title"] or "this").strip()
    company = (company or job["company"]).strip()
    role_phrase = f"the {title} role" if title != "this" else "this role"
    at_company = f" at {company}" if company else ""
    org = company or "your team"

    # only real skills/tools in "skilled in …" (not generic job words such as "Backend")
    matched = [k for k in coverage(src, keywords)["found"] if sk.canonical(k) in sk.CATEGORY_OF]
    top_skills = list(dict.fromkeys(matched + [s for s in facts["skills"] if s not in matched]))[:4]
    highlights = pick_highlights(facts["bullets"], keywords)
    yield {"type": "facts", "title": title if title != "this" else "", "company": company,
           "highlights": highlights, "skills": top_skills}

    # letter frame (deterministic)
    head = [f"# {facts['name'] or 'Your Name'}"]
    if facts["contact"]:
        head.append(facts["contact"])
    today = date.today()
    frame_top = [f"{today.strftime('%B')} {today.day}, {today.year}", "",
                 *(l for l in (manager.strip() or "Hiring Manager", company) if l), "",
                 f"Dear {manager.strip() or 'Hiring Manager'},"]
    yield {"type": "header", "content": "\n".join(head) + "\n---\n" + "\n".join(frame_top)}

    context = src[:2200]
    skills_txt = _join(top_skills) if top_skills else "my core skills"
    latest = facts["latest_role"]
    paragraphs = []

    # 1. Opening
    yield {"type": "section_start", "index": 0, "total": 3, "title": "Opening"}
    p = yield from _write(model,
        f"RESUME:\n\"\"\"\n{context}\n\"\"\"\n\nJOB POSTING (excerpt):\n\"\"\"\n{jd[:1200]}\n\"\"\"\n\n"
        f"Write the OPENING paragraph (2-3 sentences) of a cover letter for {role_phrase}{at_company}. "
        f"Say which role you are applying for, who you are"
        f"{f' (currently/most recently: {latest})' if latest else ''}, and your strongest relevant skills "
        f"({skills_txt}). Tone: {tone_desc}. First person.",
        src, keywords, src, 220, jd)
    who = f"As {_as_a(latest)}" if latest else "With hands-on experience"
    who_sentence = f"{who} skilled in {skills_txt}, I would welcome the opportunity to bring that experience to {org}."
    if len(p) < 60:
        p = f"I am excited to apply for {role_phrase}{at_company}. {who_sentence}"
    else:
        if title != "this" and not _has(p.lower(), title.lower()):
            p = f"I am excited to apply for {role_phrase}{at_company}. " + p  # the opening must name the role
        if len(re.split(r"(?<=[.!?])\s+", p)) < 2:
            p += " " + who_sentence  # a one-line opening also says who the candidate is
    paragraphs.append(p)
    yield {"type": "section_done", "index": 0, "title": "Opening", "content": p}

    # 2. Evidence
    yield {"type": "section_start", "index": 1, "total": 3, "title": "Experience"}
    bullets_txt = "\n".join(f"- {b}" for b in highlights) or "- (see resume)"
    p = yield from _write(model,
        f"The candidate's most relevant achievements, copied from their resume:\n{bullets_txt}\n\n"
        f"The job asks for: {', '.join(keywords[:10])}.\n\n"
        "Write the MIDDLE paragraph (3-4 sentences) of the cover letter, in the first person. Turn the achievements "
        "above into a short story of what you have done and how it fits this job. Keep every number exactly as given. "
        f"Do not mention anything that is not in the achievements. Tone: {tone_desc}.",
        src, keywords, src, 300, jd)
    if len(p) < 80 and highlights:
        p = "Some highlights from my recent work: " + "; ".join(_lower_first(b) for b in highlights) + "."
    paragraphs.append(p)
    yield {"type": "section_done", "index": 1, "title": "Experience", "content": p}

    # 3. Closing
    yield {"type": "section_start", "index": 2, "total": 3, "title": "Closing"}
    p = yield from _write(model,
        f"JOB POSTING (excerpt):\n\"\"\"\n{jd[:1500]}\n\"\"\"\n\n"
        f"Write the CLOSING paragraph (2-3 sentences) of a cover letter for {role_phrase}{at_company}. Say what "
        "excites you about this role, using only what the posting says about the team or work. Then thank the reader "
        f"and say you would welcome an interview. Tone: {tone_desc}. Do not claim any skill or tool that is not in "
        "your resume, even if the posting mentions it. First person.",
        # skills/tools must come from the resume; only numbers may also come from the posting
        src, keywords, src + "\n" + jd, 200, jd)
    if len(p) < 60:
        p = (f"I would welcome the chance to discuss how I can contribute to {org}. "
             "Thank you for your time and consideration.")
    paragraphs.append(p)
    yield {"type": "section_done", "index": 2, "title": "Closing", "content": p}

    body = "\n\n".join(paragraphs)
    letter = ("\n".join(head) + "\n---\n" + "\n".join(frame_top) + "\n\n" + body + "\n\n"
              + "Sincerely,\n" + (facts["name"] or "Your Name") + "\n")
    yield {"type": "done", "markdown": letter}
