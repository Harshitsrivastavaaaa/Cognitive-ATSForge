# Resume Enhancer (offline)

A local web app that rewrites your resume with a small on-device LLM (**Gemma 3 1B** via Ollama).
Nothing leaves your computer.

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
