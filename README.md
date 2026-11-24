# Resume Enhancer (offline)

Local-First AI Resume Enhancer & Cover Letter Generator is a privacy-focused, offline-capable career optimization suite engineered to run entirely on standard consumer hardware using quantized 1B and 2B parameter local Large Language Models (LLMs). Designed to eliminate cloud API costs and third-party data exposure, the system ingests a user's base resume alongside a target job description to perform automated gap analysis, Applicant Tracking System (ATS) keyword extraction, and semantic alignment. Its dual-model architecture intelligently routes tasks for optimal speed and quality—utilizing a lightweight 1B model for rapid parsing, keyword matching, and structural formatting, while leveraging a 2B model for nuanced contextual rewriting, impact-driven bullet point enhancement, and persuasive, role-specific cover letter synthesis. Running locally with low-latency inference on standard CPUs and entry-level GPUs, the platform exports clean, ATS-compliant documents while guaranteeing that sensitive personal and employment records never leave the user's machine.

## Features
- **Upload any format:** PDF, Word (.docx), Apple Pages (.pages), ODT, RTF, TXT/MD, or paste text.
- **Enhance:** rewrites each section with action verbs, clean structure and ATS-friendly formatting.
- **Tailor to a job:** paste a job description. The tool pulls out its key skills, rewrites the resume to use them where they genuinely fit, and shows a before→after keyword-match score plus the keywords that are still missing.
- **Guardrails for a small model:** sections are rewritten one at a time, invented metrics (%/$/numbers not in your original) are removed, and if a section comes back incomplete, your original wording is kept.
- **Review and edit:** live preview, an editor for manual changes, and your original text alongside.
- **Download as:** PDF, Word (.docx, which also opens in Pages), TXT, HTML or Markdown.

## Run
Requirements: Python 3.10+ and [Ollama](https://ollama.com).

**Windows (one click):** double-click `run.bat`. It sets everything up, pulls the model if it's missing, and opens the browser.

**Manual:**
```powershell
ollama pull gemma3:1b
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.venv\Scripts\python app.py
```
Then open http://127.0.0.1:5000

## Configuration (environment variables)
| Variable | Default | Purpose |
|---|---|---|
| `RESUME_MODEL` | `gemma3:1b` | Default model. Any model you've installed in Ollama also shows up in the dropdown. |
| `OLLAMA_HOST` | `127.0.0.1:11434` | Ollama address |
| `PORT` | `5000` | Web app port |

## Notes
- **Speed:** on a CPU-only machine, a 1B model produces a few tokens per second, so a full resume can take several minutes. You'll see the text appear as it's written. A GPU makes it much faster.
- **Quality:** a 1B model is small. Always review the result before sending it. If you have the hardware, `gemma2:2b` or a 3B model gives better wording.
- **.pages files:** text is read straight from the Pages file. If a complex layout doesn't come through cleanly, use File › Export To › Word in Pages. To get a Pages file back, download as .docx and open it in Pages.
- **Scanned PDFs** (images only) have no text to read. Export a text-based PDF instead.

## Project layout
```
app.py                       Flask server (upload, streaming enhance, export)
resume_enhancer/parsers.py   File → text (PDF, DOCX, Pages/IWA, ODT, RTF, TXT)
resume_enhancer/sections.py  Section detection
resume_enhancer/enhancer.py  Prompts, chunking, cleanup, keyword scoring
resume_enhancer/llm.py       Ollama client
resume_enhancer/exporters.py PDF / DOCX / TXT / HTML / MD output
templates/, static/          Web UI
```
