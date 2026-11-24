"""Resume rewriting with a small local LLM, built so a 1B model can't damage the facts.

Code owns the structure: names, job titles, companies, dates, education and the skill list
are parsed and formatted without the LLM. The LLM only does what small models do well:
rewording one role's bullet points at a time, and writing a short summary. Every line it
writes is checked; if it adds a tool, skill or number that isn't in the original resume,
the original wording is kept.
"""
from __future__ import annotations

import re
from collections import Counter

from . import llm
from . import skills as sk
from .sections import Section, split_sections

SYSTEM = """You are an expert resume writer. You improve the wording of resume content.
STRICT RULES:
- Keep the meaning and facts exactly. Never add tools, technologies, numbers, results or responsibilities that are not in the input.
- Never overstate the person's role: "helped" or "assisted" must not become "led" or "managed".
- Start every bullet with a strong action verb (Built, Led, Designed, Improved, Automated, Developed...).
- Be concise and professional. No "I", "my" or "we".
- Output only what is asked for. No explanations, notes or preamble."""

LLM_BULLET_KINDS = {"experience", "projects", "volunteer"}
ENTRY_KINDS = {"experience", "projects", "volunteer", "education"}

_MONTH = r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?"
DATE_RANGE = re.compile(
    rf"(?:{_MONTH}\s*,?\s*)?(?:19|20)\d{{2}}\s*(?:-|–|—|to)\s*(?:(?:{_MONTH}\s*,?\s*)?(?:19|20)\d{{2}}|present|current|now|date)",
    re.I)
SINGLE_DATE = re.compile(rf"(?:{_MONTH}\s*,?\s*)?(?:19|20)\d{{2}}|present", re.I)
METRIC_NUM = re.compile(r"\d[\d,.]*")


# --------------------------------------------------------------------------- keywords / scoring

_STOP = set("""a an and are as at be by for from has have in is it its of on or that the to with will you your we our
they this these those can may must should would about across all also any using use used work working team teams
strong ability experience years year skills skill knowledge understanding including include required preferred plus
role job position candidate candidates responsibilities requirements qualifications etc new well good excellent other
within based help ensure support develop build make who what how more one two three per""".split())


def extract_keywords(jd: str, model: str) -> list[str]:
    prompt = (f"JOB DESCRIPTION:\n\"\"\"\n{jd[:5000]}\n\"\"\"\n\n"
              "List the 15 most important hard skills, tools, technologies and qualifications this job asks for. "
              "Output ONLY a comma-separated list of short keywords (1-3 words each).")
    raw = llm.chat(model, "You extract keywords from job descriptions. Output only a comma-separated list.",
                   prompt, temperature=0.1, max_tokens=200)
    jd_l = jd.lower()
    kws: list[str] = []
    seen = set()

    def add(k: str):
        key = sk.canonical(k).lower()
        if key not in seen:
            seen.add(key)
            kws.append(k)

    for c in re.split(r"[,\n;]", raw):
        c = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", c).strip(" .*\"'`:")
        if 1 < len(c) <= 40 and c.lower() in jd_l and c.lower() not in _STOP:
            add(c)
    for t in sk.terms_in(jd):  # always include known tech the JD names
        add(sk.CANON.get(t, t))
    if len(kws) < 6:
        tokens = re.findall(r"[A-Za-z][A-Za-z0-9+#./-]{1,30}", jd)
        counts = Counter(t.strip(".") for t in tokens
                         if t.lower() not in _STOP and (t[0].isupper() or re.search(r"[+#\d]", t)))
        for t, _ in counts.most_common(15):
            add(t)
    return kws[:20]


def _has(text_l: str, kw: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(kw.lower()) + r"(?![a-z0-9])", text_l) is not None


def coverage(text: str, keywords: list[str]) -> dict:
    t = text.lower()
    present = sk.terms_in(text, keywords)
    found = [k for k in keywords if _has(t, k) or sk.canonical(k).lower() in present]
    missing = [k for k in keywords if k not in found]
    pct = round(100 * len(found) / len(keywords)) if keywords else 0
    return {"score": pct, "found": found, "missing": missing}


# --------------------------------------------------------------------------- deterministic formatting

def _cap(s: str) -> str:
    s = s.strip().rstrip(";")
    return s[:1].upper() + s[1:] if s else s


def format_header(header: str) -> str:
    lines = [l.strip(" |•·") for l in header.split("\n") if l.strip(" |•·")]
    if not lines:
        return ""
    first = re.split(r"\s*[|•·◦▪]\s*", lines[0])
    name, pieces = first[0].strip(), [p.strip() for p in first[1:] if p.strip()]
    for l in lines[1:]:
        pieces += [p.strip() for p in re.split(r"\s*[|•·◦▪]\s*", l) if p.strip()]
    pieces = list(dict.fromkeys(pieces))
    return f"# {name}" + ("\n" + " | ".join(pieces) if pieces else "")


def _is_description(line: str) -> bool:
    """Inside an entry, long sentence-like lines are bullets even without a bullet marker."""
    s = line.strip()
    if DATE_RANGE.search(s) and len(s) < 120:
        return False
    return len(s) > 95 or (s.endswith(".") and len(s.split()) > 6) or (s[:1].islower() and len(s.split()) > 4)


def parse_entries(body: str) -> list[tuple[list[str], list[str]]]:
    """Split a section into (header_lines, bullets) entries."""
    entries: list[tuple[list[str], list[str]]] = []
    head: list[str] = []
    bullets: list[str] = []
    for raw in body.split("\n"):
        s = raw.strip()
        if not s:
            continue
        if s.startswith("- ") or _is_description(s):
            bullets.append(s[2:].strip() if s.startswith("- ") else s)
            continue
        head_dated = bool(head) and SINGLE_DATE.search(" ".join(head)) is not None
        if bullets or (head_dated and (len(head) >= 2 or SINGLE_DATE.search(s))):
            entries.append((head, bullets))
            head, bullets = [], []
        head.append(s)
    if head or bullets:
        entries.append((head, bullets))
    return entries


def format_entry_header(head: list[str]) -> str:
    parts: list[str] = []
    for line in head:
        parts += [p.strip() for p in re.split(r"\s+\|\s+|\s+[–—]\s+(?=[A-Z])", line) if p.strip()]
    if not parts:
        return ""
    date = ""
    for i, p in enumerate(parts):
        m = DATE_RANGE.search(p)
        if m:
            rest = (p[:m.start()] + p[m.end():]).strip(" ,|()")
            date = m.group(0)
            parts[i] = rest
            break
    else:  # single year such as a graduation date at the end of a line
        m = SINGLE_DATE.search(parts[-1])
        if m and m.end() >= len(parts[-1].rstrip(" )")) - 1:
            date = m.group(0)
            parts[-1] = parts[-1][:m.start()].strip(" ,|(-–")
    parts = [p for p in parts if p]
    if date:
        parts.append(date.strip())
    return "### " + " | ".join(parts)


def format_skills(body: str, keywords: list[str]) -> str:
    groups: dict[str, list[str]] = {}
    for raw in body.split("\n"):
        s = raw.strip().lstrip("-• ").replace("**", "")
        if not s:
            continue
        m = re.match(r"^([A-Za-z][A-Za-z0-9 &/+.-]{1,40}):\s*(.+)$", s)
        explicit = m.group(1).strip() if m else None
        items = re.split(r"\s*[,;|•·]\s*|\s{2,}", m.group(2) if m else s)
        for it in items:
            it = it.strip(" .")
            if not it or len(it) > 50:
                continue
            name = sk.canonical(it)
            cat = explicit or sk.CATEGORY_OF.get(name, "Other")
            bucket = groups.setdefault(cat, [])
            if name.lower() not in (b.lower() for b in bucket):
                bucket.append(name)
    if not groups:
        return ""
    if list(groups) == ["Other"]:
        groups = {"Skills": groups["Other"]}
    kw = {sk.canonical(k).lower() for k in keywords} | {k.lower() for k in keywords}

    def rel(x: str) -> int:
        return 0 if x.lower() in kw else 1

    order = sorted(groups, key=lambda c: (c == "Other", min(rel(x) for x in groups[c]) if kw else 0,
                                          list(groups).index(c)))
    lines = []
    for cat in order:
        items = sorted(groups[cat], key=rel) if kw else groups[cat]
        lines.append(f"**{cat}:** " + ", ".join(items))
    return "\n".join(lines)


def format_plain(body: str, kind: str) -> str:
    if kind in ENTRY_KINDS:
        out = []
        for head, bullets in parse_entries(body):
            h = format_entry_header(head)
            if h:
                out.append(h)
            out += [f"- {_cap(b)}" for b in bullets]
        return "\n".join(out)
    out = []
    for line in body.split("\n"):
        s = line.strip()
        if s:
            out.append("- " + _cap(s[2:]) if s.startswith("- ") else s)
    return "\n".join(out)


# --------------------------------------------------------------------------- LLM-backed pieces

def _invented_numbers(out: str, src: str) -> bool:
    src_digits = re.sub(r"[\s,]", "", src)
    return any(n.replace(",", "").strip(".") not in src_digits for n in METRIC_NUM.findall(out))


def check_bullet(new: str, orig: str, resume: str, keywords: list[str]) -> str | None:
    new = re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", new).replace("**", "").strip().strip('"')
    if not new or len(new) < 0.5 * len(orig) or len(new) > max(2.6 * len(orig), len(orig) + 140):
        return None
    if re.search(r"\b(I|my|we|our)\b", new):
        return None
    if _invented_numbers(new, orig):
        return None
    if sk.new_terms(new, resume, keywords):
        return None
    if any(_has(orig.lower(), k) and not _has(new.lower(), k) for k in keywords):
        return None  # never lose a job keyword the original already had
    if re.search(r"\b(helped|assisted|supported|contributed)\b", orig, re.I) and \
            re.match(r"(led|managed|headed|directed|spearheaded|owned)\b", new, re.I):
        return None
    return _cap(new)


def rewrite_bullets(bullets: list[str], role: str, model: str, keywords: list[str], resume: str, stats: Counter):
    """Generator: yields token events, returns the rewritten bullets (same count and order)."""
    result: list[str] = []
    for start in range(0, len(bullets), 7):
        batch = bullets[start:start + 7]
        numbered = "\n".join(f"{i + 1}. {b}" for i, b in enumerate(batch))
        parts = [f"Rewrite each resume bullet point below{f' for the role: {role}' if role else ''}.",
                 "For each one: start with a strong action verb, fix grammar and capitalization, make it concise "
                 "and professional. Keep it ONE line. Keep the same meaning. Do not add any tool, technology, "
                 "number or result that is not already in that bullet."]
        if keywords:
            parts.append("If a bullet already involves one of these job keywords, name it using this exact "
                         "wording: " + ", ".join(keywords) + ". Never add a keyword the bullet doesn't support.")
        parts.append(f"Return exactly {len(batch)} numbered lines, in the same order.\n\nBULLETS:\n{numbered}\n\nREWRITTEN:")
        raw = ""
        for tok in llm.chat_stream(model, SYSTEM, "\n\n".join(parts), temperature=0.25,
                                   max_tokens=60 + 70 * len(batch)):
            raw += tok
            yield {"type": "token", "text": tok}
        yield {"type": "token", "text": "\n"}
        got = {}
        for line in raw.split("\n"):
            m = re.match(r"^\s*(?:\*\*)?(\d+)[.)](?:\*\*)?\s*(.+)$", line)
            if m and 1 <= int(m.group(1)) <= len(batch):
                got.setdefault(int(m.group(1)) - 1, m.group(2))
        for i, orig in enumerate(batch):
            ok = check_bullet(got.get(i, ""), orig, resume, keywords)
            stats["kept" if ok is None else "rewritten"] += 1
            result.append(ok or _cap(orig))
    return result


def _relevance(text: str, keywords: list[str]) -> int:
    t = text.lower()
    return sum(1 for k in keywords if _has(t, k))


def rewrite_entry_section(section: Section, model: str, keywords: list[str], resume: str, stats: Counter):
    out: list[str] = []
    for head, bullets in parse_entries(section.body):
        h = format_entry_header(head)
        if h:
            out.append(h)
            yield {"type": "token", "text": h + "\n"}
        if bullets:
            role = h[4:].split(" | ")[0] if h else ""
            new = yield from rewrite_bullets(bullets, role, model, keywords, resume, stats)
            if keywords:  # most relevant bullets first (stable)
                new = sorted(new, key=lambda b: -_relevance(b, keywords))
            out += [f"- {b}" for b in new]
    return "\n".join(out)


def _first_name(header_md: str) -> str:
    m = re.match(r"# (.+)", header_md)
    return m.group(1).strip() if m else ""


def write_summary(existing: str, resume: str, name: str, jd: str, keywords: list[str], model: str):
    parts = []
    if existing:
        parts.append(f"Rewrite this resume summary:\n\"\"\"\n{existing}\n\"\"\"")
    else:
        parts.append("Write a professional summary for the resume below.")
    parts.append(f"RESUME (the only source of facts):\n\"\"\"\n{resume[:3000]}\n\"\"\"")
    if jd:
        parts.append(f"Target job (use it only to choose what to emphasize):\n\"\"\"\n{jd[:1000]}\n\"\"\"\n"
                     "Mention only skills and experience that appear in the RESUME, never ones that only appear in the job.")
    parts.append("Write 2-3 sentences, about 50-70 words, in resume style with no name and no pronouns. "
                 "Do NOT repeat the bullet points. Describe the person: start with their job title and main area, "
                 "then their key skills, then what they bring to a team.\n"
                 "Example style: \"Software developer with experience building backend APIs and internal tools. "
                 "Skilled in Python, Flask and SQL. Known for ...\"\nSummary:")
    raw = ""
    for tok in llm.chat_stream(model, SYSTEM, "\n\n".join(parts), temperature=0.3, max_tokens=200):
        raw += tok
        yield {"type": "token", "text": tok}

    text = " ".join(l.strip().lstrip("-#*> ").strip() for l in raw.replace("**", "").split("\n")
                    if l.strip() and not re.match(r"^(here|sure|summary|professional summary)\b.*:?$", l.strip(), re.I))
    text = text.strip('" ')
    subjects = [re.escape(n) for n in (name, name.split()[0] if name else "") if n] + \
               ["The candidate", "This candidate", "Candidate", "He", "She", "They"]
    subj = re.compile(rf"^(?:{'|'.join(subjects)})\s+(?:is\s+an?\s+|is\s+)?", re.I)
    kept = []
    for sent in re.split(r"(?<=[.!?])\s+", text):
        sent = _cap(subj.sub("", sent.strip()))
        if not sent or re.search(r"\b(I|my|we|our)\b", sent):
            continue
        if _invented_numbers(sent, resume) or sk.new_terms(sent, resume, keywords):
            continue
        if name and name.split()[0].lower() in sent.lower():
            continue
        lead = re.search(r"\b(led|managed|headed|directed|spearheaded|supervised|mentored)\b", sent, re.I)
        if lead and not re.search(rf"\b{lead.group(1)}\b", resume, re.I):
            continue  # don't claim leadership the resume doesn't mention
        kept.append(sent)
    summary = " ".join(kept[:4]).strip()
    return summary if len(summary) >= 40 else (existing.strip() if existing else "")


# --------------------------------------------------------------------------- main pipeline

def enhance(text: str, jd: str = "", model: str = llm.DEFAULT_MODEL, add_summary: bool = True):
    jd = (jd or "").strip()
    parsed = split_sections(text)
    keywords: list[str] = []
    stats: Counter = Counter()

    if jd:
        yield {"type": "status", "message": "Reading the job description…"}
        keywords = extract_keywords(jd, model)
        yield {"type": "keywords", "keywords": keywords, "before": coverage(text, keywords)}

    header_md = format_header(parsed.header)
    yield {"type": "header", "content": header_md}

    plan = list(parsed.sections)
    if not any(s.kind == "summary" for s in plan) and (add_summary or jd):
        plan.insert(0, Section("summary", "Professional Summary"))
    if not any(s.body for s in plan if s.kind != "summary"):  # no headings detected: one block of bullets
        plan.append(Section("experience", "Experience", text.split("\n")))

    resume_body = "\n".join(s.body for s in parsed.sections) or text
    parts = [header_md] if header_md else []
    for i, s in enumerate(plan):
        title = s.display_title
        yield {"type": "section_start", "index": i, "total": len(plan), "title": title}
        if s.kind == "summary":
            name = _first_name(header_md)
            content = yield from write_summary(s.body, resume_body, name, jd, keywords, model)
            if not content and jd:
                yield {"type": "token", "text": "\n"}
                own = [k for k in keywords if _has(resume_body.lower(), k)]
                content = yield from write_summary(s.body, resume_body, name, "", own, model)
        elif s.kind in LLM_BULLET_KINDS:
            content = yield from rewrite_entry_section(s, model, keywords, text, stats)
        elif s.kind == "skills":
            content = format_skills(s.body, keywords)
        else:
            content = format_plain(s.body, s.kind)
        if content:
            parts.append(f"## {title}\n{content}")
        yield {"type": "section_done", "index": i, "title": title, "content": content}

    if stats["kept"]:
        yield {"type": "note", "message": f"Kept the original wording for {stats['kept']} bullet(s) where the model "
                                          "tried to add tools or numbers that aren't in your resume."}
    if keywords:
        missing = coverage("\n".join(parts), keywords)["missing"]
        if missing:
            yield {"type": "note", "message": "Job keywords not in your resume: " + ", ".join(missing) +
                   ". Add them in the Edit tab only if they're true for you."}

    markdown = "\n\n".join(parts).strip() + "\n"
    done = {"type": "done", "markdown": markdown}
    if keywords:
        done["after"] = coverage(markdown, keywords)
    yield done
