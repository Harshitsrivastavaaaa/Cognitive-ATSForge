"""Extract plain text from resume files: PDF, DOCX, Apple Pages, ODT, RTF, TXT, MD."""
from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path

SUPPORTED = (".pdf", ".docx", ".pages", ".odt", ".rtf", ".txt", ".md")


class ParseError(Exception):
    pass


def extract_text(filename: str, data: bytes) -> str:
    ext = Path(filename).suffix.lower()
    try:
        if ext == ".pdf":
            text = _pdf(data)
        elif ext == ".docx":
            text = _docx(data)
        elif ext == ".pages":
            text = _pages(data)
        elif ext == ".odt":
            text = _odt(data)
        elif ext == ".rtf":
            text = _rtf(data.decode("latin-1", "ignore"))
        elif ext in (".txt", ".md"):
            text = _decode(data)
        elif ext == ".doc":
            raise ParseError("Legacy .doc files aren't supported. Open it in Word and use Save As > .docx, then upload again.")
        else:
            raise ParseError(f"Unsupported file type '{ext or '?'}'. Supported: {', '.join(SUPPORTED)}")
    except ParseError:
        raise
    except Exception as e:  # corrupt / unexpected files
        raise ParseError(f"Could not read this {ext} file: {e}") from e

    text = normalize(text)
    if len(text.strip()) < 30:
        raise ParseError(
            "No readable text found. If this is a scanned/image PDF, export it as a text-based PDF or DOCX and try again."
        )
    return text


# --------------------------------------------------------------------------- normalize

_BULLET_SYM = "•●▪■◦○◆◇►▶➢➤✓✔·\uf0b7\uf0a7\uf076\uf0d8"


def normalize(text: str) -> str:
    for a, b in (("\r\n", "\n"), ("\r", "\n"), ("\u2029", "\n"), ("\u2028", "\n"), ("\x0b", "\n"),
                 ("\xa0", " "), ("\ufffc", ""), ("\u200b", ""), ("\t", "   ")):
        text = text.replace(a, b)
    out: list[str] = []
    pending_bullet = False
    for raw in text.split("\n"):
        line = re.sub(r" {3,}", " | ", raw.strip())
        line = re.sub(r" {2}", " ", line)
        if not line:
            if out and out[-1] != "":
                out.append("")
            continue
        m = re.match(rf"^(?:[{_BULLET_SYM}]\s*|[-*–—]\s+)(.*)$", line)
        if m:
            body = m.group(1).strip()
            if not body:
                pending_bullet = True
                continue
            line = "- " + body
        elif pending_bullet:
            line = "- " + line
        pending_bullet = False
        # Re-join a bullet that the PDF wrapped onto the next line.
        if out and out[-1].startswith("- ") and not line.startswith("- ") and line[0].islower():
            out[-1] += " " + line
            continue
        out.append(line)
    return "\n".join(out).strip()


def _decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16", "cp1252", "latin-1"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", "ignore")


# --------------------------------------------------------------------------- PDF

def _pdf(data: bytes) -> str:
    from pypdf import PdfReader

    reader = PdfReader(io.BytesIO(data))
    if reader.is_encrypted:
        try:
            reader.decrypt("")
        except Exception:
            raise ParseError("This PDF is password protected. Remove the password and upload again.")
    return "\n\n".join((p.extract_text() or "") for p in reader.pages)


# --------------------------------------------------------------------------- DOCX

_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
_MC_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"


def _docx_paragraphs(root) -> list[str]:
    """Every w:p in document order (body, tables, text boxes), without duplicates."""
    lines = []
    for p in root.iter(_W + "p"):
        if any(a.tag == _MC_FALLBACK for a in p.iterancestors()):
            continue  # text-box fallback copies duplicate the real content
        buf = []
        for el in p.iter(_W + "t", _W + "tab", _W + "br", _W + "cr"):
            if next(el.iterancestors(_W + "p"), None) is not p:
                continue  # belongs to a nested paragraph (text box inside this one)
            tag = el.tag[len(_W):]
            if tag == "t":
                buf.append(el.text or "")
            else:
                buf.append("   " if tag == "tab" else "\n")
        text = "".join(buf).strip()
        if not text:
            continue
        ppr = p.find(_W + "pPr")
        is_list = ppr is not None and ppr.find(_W + "numPr") is not None
        if not is_list and ppr is not None:
            style = ppr.find(_W + "pStyle")
            is_list = style is not None and "list" in (style.get(_W + "val") or "").lower()
        lines.append(("- " + text) if is_list else text)
    return lines


def _docx(data: bytes) -> str:
    from docx import Document

    doc = Document(io.BytesIO(data))
    lines: list[str] = []
    for section in doc.sections:  # contact details often live in the page header
        try:
            for t in _docx_paragraphs(section.header._element):
                if t not in lines:
                    lines.append(t)
        except Exception:
            pass
    lines += _docx_paragraphs(doc.element.body)
    return "\n".join(lines)


# --------------------------------------------------------------------------- ODT

def _odt(data: bytes) -> str:
    import xml.etree.ElementTree as ET

    ns = "{urn:oasis:names:tc:opendocument:xmlns:text:1.0}"
    root = ET.fromstring(zipfile.ZipFile(io.BytesIO(data)).read("content.xml"))
    lines = []
    for el in root.iter():
        if el.tag in (ns + "p", ns + "h"):
            t = "".join(el.itertext()).strip()
            if t:
                lines.append(t)
    return "\n".join(lines)


# --------------------------------------------------------------------------- RTF

def _rtf(text: str) -> str:
    text = re.sub(r"\\'([0-9a-fA-F]{2})", lambda m: bytes.fromhex(m.group(1)).decode("cp1252", "ignore"), text)
    text = re.sub(r"\\u(-?\d+)\??", lambda m: chr(int(m.group(1)) % 65536), text)
    # drop destination groups such as font tables, colour tables, pictures
    text = re.sub(r"\{\\\*[^{}]*\}", "", text)
    for dest in ("fonttbl", "colortbl", "stylesheet", "info", "pict", "header", "footer"):
        text = re.sub(r"\{\\" + dest + r"(?:[^{}]|\{[^{}]*\})*\}", "", text)
    text = re.sub(r"\\(par|line)\b ?", "\n", text)
    text = re.sub(r"\\tab\b ?", "   ", text)
    text = re.sub(r"\\bullet\b ?", "•", text)
    text = re.sub(r"\\[a-zA-Z]+-?\d* ?", "", text)
    text = text.replace("\\{", "{").replace("\\}", "}").replace("\\\\", "\\")
    return text.replace("{", "").replace("}", "")


# --------------------------------------------------------------------------- Apple Pages

def _pages(data: bytes) -> str:
    try:
        z = zipfile.ZipFile(io.BytesIO(data))
    except zipfile.BadZipFile:
        raise ParseError(
            "This .pages file is a package folder, not a single file. In Pages use File > Export To > Word or PDF "
            "(or zip the .pages folder) and upload that."
        )
    names = z.namelist()

    # Older Pages versions embed a full PDF preview.
    for n in names:
        if n.lower().endswith("preview.pdf"):
            try:
                t = _pdf(z.read(n))
                if len(t.strip()) > 50:
                    return t
            except Exception:
                pass

    # Modern Pages (5+): text lives in snappy-compressed protobuf ".iwa" archives.
    iwa = sorted((n for n in names if n.lower().endswith(".iwa")),
                 key=lambda n: (not n.endswith("Document.iwa"), n))
    found: list[str] = []
    for n in iwa:
        try:
            raw = _iwa_decompress(z.read(n))
            for msg in _iwa_messages(raw):
                _proto_strings(msg, found)
        except Exception:
            continue
    texts = [s for s in dict.fromkeys(found) if _looks_like_content(s)]
    if not texts or sum(len(t) for t in texts) < 50:
        raise ParseError("Couldn't read text from this .pages file. In Pages use File > Export To > Word or PDF and upload that.")
    texts.sort(key=len, reverse=True)  # main body storage first, then text boxes
    return "\n".join(texts)


def _varint(b: bytes, i: int) -> tuple[int, int]:
    res = shift = 0
    while True:
        if i >= len(b) or shift > 63:
            raise ValueError("bad varint")
        c = b[i]
        i += 1
        res |= (c & 0x7F) << shift
        if not c & 0x80:
            return res, i
        shift += 7


def _snappy(buf: bytes) -> bytes:
    _, pos = _varint(buf, 0)
    out = bytearray()
    n = len(buf)
    while pos < n:
        tag = buf[pos]
        pos += 1
        t = tag & 3
        if t == 0:
            ln = tag >> 2
            if ln >= 60:
                nb = ln - 59
                ln = int.from_bytes(buf[pos:pos + nb], "little")
                pos += nb
            ln += 1
            out += buf[pos:pos + ln]
            pos += ln
            continue
        if t == 1:
            ln = ((tag >> 2) & 7) + 4
            off = ((tag >> 5) << 8) | buf[pos]
            pos += 1
        elif t == 2:
            ln = (tag >> 2) + 1
            off = int.from_bytes(buf[pos:pos + 2], "little")
            pos += 2
        else:
            ln = (tag >> 2) + 1
            off = int.from_bytes(buf[pos:pos + 4], "little")
            pos += 4
        if off <= 0 or off > len(out):
            raise ValueError("bad snappy offset")
        for _ in range(ln):
            out.append(out[-off])
    return bytes(out)


def _iwa_decompress(data: bytes) -> bytes:
    out = bytearray()
    i = 0
    while i + 4 <= len(data):
        if data[i] != 0:
            raise ValueError("unexpected IWA chunk type")
        ln = int.from_bytes(data[i + 1:i + 4], "little")
        out += _snappy(data[i + 4:i + 4 + ln])
        i += 4 + ln
    return bytes(out)


def _fields(b: bytes):
    i, n, res = 0, len(b), []
    while i < n:
        key, i = _varint(b, i)
        wt, f = key & 7, key >> 3
        if f == 0:
            raise ValueError
        if wt == 0:
            v, i = _varint(b, i)
        elif wt == 1:
            v, i = b[i:i + 8], i + 8
        elif wt == 5:
            v, i = b[i:i + 4], i + 4
        elif wt == 2:
            ln, i = _varint(b, i)
            v, i = b[i:i + ln], i + ln
        else:
            raise ValueError
        if i > n:
            raise ValueError
        res.append((f, wt, v))
    return res


def _iwa_messages(raw: bytes):
    i = 0
    while i < len(raw):
        ln, i = _varint(raw, i)
        info, i = raw[i:i + ln], i + ln
        for f, wt, v in _fields(info):
            if f == 2 and wt == 2:
                mlen = next((x for ff, ww, x in _fields(v) if ff == 3 and ww == 0), 0)
                yield raw[i:i + mlen]
                i += mlen


def _proto_strings(b: bytes, out: list[str], depth: int = 0) -> None:
    if depth > 40:
        return
    try:
        fields = _fields(b)
    except ValueError:
        return
    for _, wt, v in fields:
        if wt != 2 or not v:
            continue
        try:
            s = v.decode("utf-8")
            printable = sum(ch.isprintable() or ch in "\n\t\u2029\u2028\ufffc" for ch in s)
            if printable / len(s) > 0.97 and re.search(r"[A-Za-z]", s):
                out.append(s)
                continue
        except UnicodeDecodeError:
            pass
        _proto_strings(v, out, depth + 1)


_STYLE_NAMES = {"body", "title", "subtitle", "heading", "caption", "bullet", "free form", "none", "normal"}


def _looks_like_content(s: str) -> bool:
    t = s.strip()
    if len(t) < 3 or t.lower() in _STYLE_NAMES or re.match(r"^heading \d$", t.lower()):
        return False
    if "@" in t or re.search(r"\+?\d[\d\s().-]{7,}", t):
        return True
    return bool(re.search(r"\s", t)) and not re.match(r"^[\w.\-/:]+$", t)
