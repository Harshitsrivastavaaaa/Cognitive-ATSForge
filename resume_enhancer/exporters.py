"""Render the enhanced resume markdown to PDF, DOCX, TXT, HTML or MD.

Markdown subset used throughout the app:
  # Name            -> name line
  plain lines after the name, before the first section -> contact line(s)
  ## Section        -> section heading
  ### A | B | Dates -> entry heading (last part right-aligned when it is a date)
  - text            -> bullet
  **bold**          -> inline bold
  ---               -> ends the letterhead (cover letters)
In letter mode, blank lines are kept as paragraph gaps.
"""
from __future__ import annotations

import html
import io
import os
import re

ACCENT_HEX = "1F3A5F"
DATE_HINT = re.compile(r"\b(19|20)\d{2}\b|present|current", re.I)


def parse_blocks(md: str, letter: bool = False) -> list[tuple[str, str]]:
    blocks: list[tuple[str, str]] = []
    in_header, seen_name = True, False
    for raw in md.replace("\r\n", "\n").split("\n"):
        s = raw.strip()
        if not s:
            if letter and blocks and blocks[-1][0] not in ("gap", "rule", "name", "contact"):
                blocks.append(("gap", ""))
            continue
        if s == "---":
            in_header = False
            blocks.append(("rule", ""))
        elif s.startswith("# "):
            blocks.append(("name", s[2:].strip()))
            seen_name = True
        elif s.startswith("## "):
            in_header = False
            blocks.append(("h2", s[3:].strip()))
        elif s.startswith("### "):
            in_header = False
            blocks.append(("h3", s[4:].strip()))
        elif re.match(r"^[-*•]\s+", s):
            blocks.append(("bullet", re.sub(r"^[-*•]\s+", "", s)))
        elif in_header and seen_name:
            blocks.append(("contact", s))
        else:
            blocks.append(("para", s))
    return blocks


def split_entry(text: str) -> tuple[str, str, str]:
    """'Title | Company | Dates' -> ('Title', 'Company', 'Dates')."""
    parts = [p.strip() for p in re.split(r"\s+\|\s+", text) if p.strip()]
    date = parts.pop() if len(parts) > 1 and DATE_HINT.search(parts[-1]) else ""
    title = parts[0] if parts else ""
    return title.strip("* "), " | ".join(parts[1:]), date


def inline_runs(text: str) -> list[tuple[str, bool]]:
    runs = []
    for i, part in enumerate(re.split(r"\*\*(.+?)\*\*", text)):
        if part:
            runs.append((part, i % 2 == 1))
    return runs


def plain(text: str) -> str:
    return re.sub(r"\*\*(.+?)\*\*", r"\1", text)


# --------------------------------------------------------------------------- DOCX

def to_docx(md: str, letter: bool = False) -> bytes:
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_TAB_ALIGNMENT
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt, RGBColor

    accent = RGBColor.from_string(ACCENT_HEX)
    doc = Document()
    sec = doc.sections[0]
    for side in ("left_margin", "right_margin"):
        setattr(sec, side, Inches(1.0 if letter else 0.7))
    sec.top_margin = sec.bottom_margin = Inches(0.8 if letter else 0.6)
    width = sec.page_width - sec.left_margin - sec.right_margin

    normal = doc.styles["Normal"]
    normal.font.name = "Calibri"
    normal.font.size = Pt(10.5)
    normal.element.get_or_add_rPr().get_or_add_rFonts().set(qn("w:eastAsia"), "Calibri")
    normal.paragraph_format.space_after = Pt(2)
    normal.paragraph_format.space_before = Pt(0)

    def add_runs(p, text, size=None, bold_all=False):
        for t, b in inline_runs(text):
            r = p.add_run(t)
            r.bold = b or bold_all
            if size:
                r.font.size = Pt(size)

    def bottom_border(p):
        ppr = p._p.get_or_add_pPr()
        bdr = OxmlElement("w:pBdr")
        bottom = OxmlElement("w:bottom")
        for k, v in (("w:val", "single"), ("w:sz", "6"), ("w:space", "1"), ("w:color", ACCENT_HEX)):
            bottom.set(qn(k), v)
        bdr.append(bottom)
        ppr.append(bdr)

    for kind, text in parse_blocks(md, letter):
        if kind == "rule":
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(14)
            bottom_border(p)
            continue
        if kind == "gap":
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(0)
            continue
        if kind == "para" and letter:
            p = doc.add_paragraph()
            p.paragraph_format.space_after = Pt(0)
            p.paragraph_format.line_spacing = 1.15
            add_runs(p, text, size=11)
            continue
        if kind == "name":
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            r = p.add_run(plain(text))
            r.bold, r.font.size, r.font.color.rgb = True, Pt(20), accent
            p.paragraph_format.space_after = Pt(2)
        elif kind == "contact":
            p = doc.add_paragraph()
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            add_runs(p, text, size=9.5)
        elif kind == "h2":
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(10)
            p.paragraph_format.space_after = Pt(3)
            p.paragraph_format.keep_with_next = True
            r = p.add_run(plain(text).upper())
            r.bold, r.font.size, r.font.color.rgb = True, Pt(11.5), accent
            ppr = p._p.get_or_add_pPr()
            bdr = OxmlElement("w:pBdr")
            bottom = OxmlElement("w:bottom")
            for k, v in (("w:val", "single"), ("w:sz", "6"), ("w:space", "1"), ("w:color", ACCENT_HEX)):
                bottom.set(qn(k), v)
            bdr.append(bottom)
            ppr.append(bdr)
        elif kind == "h3":
            title, rest, date = split_entry(text)
            p = doc.add_paragraph()
            p.paragraph_format.space_before = Pt(4)
            p.paragraph_format.keep_with_next = True
            p.paragraph_format.tab_stops.add_tab_stop(width, WD_TAB_ALIGNMENT.RIGHT)
            r = p.add_run(title)
            r.bold = True
            if rest:
                p.add_run(" | " + plain(rest))
            if date:
                r = p.add_run("\t" + date)
                r.italic = True
        elif kind == "bullet":
            p = doc.add_paragraph(style="List Bullet")
            p.paragraph_format.space_after = Pt(1)
            add_runs(p, text)
        else:
            p = doc.add_paragraph()
            add_runs(p, text)

    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# --------------------------------------------------------------------------- PDF

_FONT_PAIRS = [
    (r"C:\Windows\Fonts\calibri.ttf", r"C:\Windows\Fonts\calibrib.ttf"),
    (r"C:\Windows\Fonts\arial.ttf", r"C:\Windows\Fonts\arialbd.ttf"),
    (r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\segoeuib.ttf"),
    ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    ("/Library/Fonts/Arial.ttf", "/Library/Fonts/Arial Bold.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
     "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
]
_LATIN1 = str.maketrans({"•": "-", "–": "-", "—": "-", "‘": "'", "’": "'", "“": '"', "”": '"', "…": "...", "→": "->"})


def to_pdf(md: str, letter: bool = False) -> bytes:
    from fpdf import FPDF

    pdf = FPDF(format="A4")
    pdf.set_margins(*((24, 20, 24) if letter else (16, 14, 16)))
    pdf.set_auto_page_break(True, 14)
    pdf.add_page()

    fam, unicode_ok = "helvetica", False
    for reg, bold in _FONT_PAIRS:
        if os.path.exists(reg) and os.path.exists(bold):
            pdf.add_font("Body", "", reg)
            pdf.add_font("Body", "B", bold)
            pdf.add_font("Body", "I", reg)
            fam, unicode_ok = "Body", True
            break

    def t(s: str) -> str:
        # neutralise fpdf2's other markdown markers (--underline--, __italic__)
        s = s.replace("--", "–").replace("__", "_")
        if not unicode_ok:
            s = s.translate(_LATIN1).encode("latin-1", "replace").decode("latin-1")
        return s

    accent = tuple(int(ACCENT_HEX[i:i + 2], 16) for i in (0, 2, 4))
    dark, gray = (30, 30, 30), (85, 85, 85)
    W = pdf.epw
    L = pdf.l_margin
    bullet = "•" if unicode_ok else "-"

    for kind, text in parse_blocks(md, letter):
        if kind == "rule":
            pdf.ln(3)
            pdf.set_draw_color(*accent)
            pdf.set_line_width(0.35)
            pdf.line(L, pdf.get_y(), L + W, pdf.get_y())
            pdf.ln(8)
            continue
        if kind == "gap":
            pdf.ln(4.5)
            continue
        if kind == "para" and letter:
            pdf.set_font(fam, "", 11)
            pdf.set_text_color(*dark)
            pdf.multi_cell(W, 5.8, t(text), markdown=True, new_x="LMARGIN", new_y="NEXT")
            continue
        if kind == "name":
            pdf.set_font(fam, "B", 20)
            pdf.set_text_color(*accent)
            pdf.multi_cell(W, 9, t(plain(text)), align="C", new_x="LMARGIN", new_y="NEXT")
        elif kind == "contact":
            pdf.set_font(fam, "", 9.5)
            pdf.set_text_color(*gray)
            pdf.multi_cell(W, 4.6, t(text), align="C", markdown=True, new_x="LMARGIN", new_y="NEXT")
        elif kind == "h2":
            pdf.ln(3)
            pdf.set_font(fam, "B", 11.5)
            pdf.set_text_color(*accent)
            if pdf.will_page_break(14):
                pdf.add_page()
            pdf.cell(W, 6, t(plain(text).upper()), new_x="LMARGIN", new_y="NEXT")
            pdf.set_draw_color(*accent)
            pdf.set_line_width(0.35)
            pdf.line(L, pdf.get_y(), L + W, pdf.get_y())
            pdf.ln(1.8)
        elif kind == "h3":
            title, rest, date = split_entry(text)
            pdf.ln(1)
            if pdf.will_page_break(11):
                pdf.add_page()
            y = pdf.get_y()
            pdf.set_font(fam, "I", 9.5)
            dw = pdf.get_string_width(t(date)) + 1 if date else 0
            # title first, then date, so the PDF text layer reads in a natural order for ATS parsers
            pdf.set_font(fam, "", 10.5)
            pdf.set_text_color(*dark)
            left = f"**{t(title)}**" + (f" | {t(plain(rest))}" if rest else "")
            pdf.multi_cell(W - dw - 3, 5.2, left, markdown=True, new_x="LMARGIN", new_y="NEXT")
            if date:
                end_y = pdf.get_y()
                pdf.set_font(fam, "I", 9.5)
                pdf.set_text_color(*gray)
                pdf.set_xy(L + W - dw, y)
                pdf.cell(dw, 5.2, t(date), align="R")
                pdf.set_xy(L, end_y)
        elif kind == "bullet":
            pdf.set_font(fam, "", 10.2)
            pdf.set_text_color(*dark)
            pdf.set_x(L + 2)
            pdf.cell(4, 5, bullet)
            pdf.multi_cell(W - 6, 5, t(text), markdown=True, new_x="LMARGIN", new_y="NEXT")
        else:
            pdf.set_font(fam, "", 10.2)
            pdf.set_text_color(*dark)
            pdf.multi_cell(W, 5, t(text), markdown=True, new_x="LMARGIN", new_y="NEXT")
            pdf.ln(0.6)

    return bytes(pdf.output())


# --------------------------------------------------------------------------- TXT / HTML

def to_txt(md: str, letter: bool = False) -> str:
    out: list[str] = []
    for kind, text in parse_blocks(md, letter):
        text = plain(text)
        if kind in ("gap", "rule"):
            out.append("")
        elif kind == "name":
            out.append(text.upper())
        elif kind == "h2":
            out += ["", text.upper(), "-" * len(text)]
        elif kind == "h3":
            title, rest, date = split_entry(text)
            out.append(" | ".join(x for x in (title, rest, date) if x))
        elif kind == "bullet":
            out.append("  • " + text)
        else:
            out.append(text)
    return "\n".join(out).strip() + "\n"


def to_html(md: str, letter: bool = False) -> str:
    def inl(s):
        return re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", html.escape(s))

    body, in_list, name = [], False, "Resume"
    for kind, text in parse_blocks(md, letter):
        if kind != "bullet" and in_list:
            body.append("</ul>")
            in_list = False
        if kind == "rule":
            body.append("<hr>")
        elif kind == "gap":
            body.append('<div class="gap"></div>')
        elif kind == "name":
            name = plain(text)
            body.append(f"<h1>{inl(text)}</h1>")
        elif kind == "contact":
            body.append(f'<p class="contact">{inl(text)}</p>')
        elif kind == "h2":
            body.append(f"<h2>{inl(text)}</h2>")
        elif kind == "h3":
            title, rest, date = split_entry(text)
            body.append(f'<div class="entry"><span><strong>{html.escape(title)}</strong>'
                        f'{" | " + inl(rest) if rest else ""}</span><em>{html.escape(date)}</em></div>')
        elif kind == "bullet":
            if not in_list:
                body.append("<ul>")
                in_list = True
            body.append(f"<li>{inl(text)}</li>")
        else:
            body.append(f"<p>{inl(text)}</p>")
    if in_list:
        body.append("</ul>")
    css = (f"body{{font-family:Calibri,Arial,sans-serif;max-width:780px;margin:32px auto;padding:0 24px;color:#1e1e1e;"
           f"font-size:14px;line-height:1.45}}h1{{text-align:center;color:#{ACCENT_HEX};margin:0;font-size:28px}}"
           f".contact{{text-align:center;color:#555;margin:4px 0 8px}}h2{{color:#{ACCENT_HEX};text-transform:uppercase;"
           f"font-size:15px;border-bottom:1.5px solid #{ACCENT_HEX};padding-bottom:2px;margin:18px 0 6px}}"
           f".entry{{display:flex;justify-content:space-between;gap:12px;margin-top:8px}}.entry em{{color:#555;"
           f"white-space:nowrap}}ul{{margin:3px 0 4px;padding-left:20px}}li{{margin:1px 0}}p{{margin:3px 0}}"
           f"hr{{border:0;border-top:1.5px solid #{ACCENT_HEX};margin:10px 0 22px}}.gap{{height:14px}}"
           f"@media print{{body{{margin:0 auto}}}}")
    if letter:
        css += "p{margin:0;font-size:15px;line-height:1.55}"
        name = f"Cover Letter - {name}"
    return (f"<!doctype html><html><head><meta charset='utf-8'><title>{html.escape(name)}</title>"
            f"<style>{css}</style></head><body>{''.join(body)}</body></html>")


FORMATS = {
    "pdf": ("application/pdf", "pdf"),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", "docx"),
    "txt": ("text/plain; charset=utf-8", "txt"),
    "md": ("text/markdown; charset=utf-8", "md"),
    "html": ("text/html; charset=utf-8", "html"),
}


def export(md: str, fmt: str, kind: str = "resume") -> tuple[bytes, str, str]:
    fmt = fmt.lower().lstrip(".")
    if fmt not in FORMATS:
        raise ValueError(f"Unknown format '{fmt}'. Choose one of: {', '.join(FORMATS)}")
    if not md.strip():
        raise ValueError("Nothing to export yet.")
    letter = kind == "letter"
    if fmt == "pdf":
        data = to_pdf(md, letter)
    elif fmt == "docx":
        data = to_docx(md, letter)
    elif fmt == "txt":
        data = to_txt(md, letter).encode("utf-8")
    elif fmt == "html":
        data = to_html(md, letter).encode("utf-8")
    else:
        data = md.encode("utf-8")
    mime, ext = FORMATS[fmt]
    return data, mime, ext
