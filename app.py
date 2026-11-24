"""Resume Enhancer — local web app. Run:  python app.py  then open http://127.0.0.1:5000"""
from __future__ import annotations

import io
import json
import os
import re

from flask import Flask, Response, jsonify, render_template, request, send_file, stream_with_context

from resume_enhancer import coverletter, enhancer, exporters, llm, parsers

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024
app.config["TEMPLATES_AUTO_RELOAD"] = True


@app.get("/")
def index():
    return render_template("index.html", accept=",".join(parsers.SUPPORTED))


@app.get("/api/status")
def status():
    return jsonify(llm.status())


@app.post("/api/parse")
def parse():
    f = request.files.get("file")
    if not f or not f.filename:
        return jsonify(error="No file uploaded."), 400
    try:
        text = parsers.extract_text(f.filename, f.read())
    except parsers.ParseError as e:
        return jsonify(error=str(e)), 422
    return jsonify(text=text, filename=f.filename)


@app.post("/api/enhance")
def enhance():
    p = request.get_json(force=True, silent=True) or {}
    text = (p.get("text") or "").strip()
    if not text:
        return jsonify(error="Resume text is empty."), 400
    events = enhancer.enhance(text, jd=p.get("jd") or "", model=p.get("model") or llm.DEFAULT_MODEL,
                              add_summary=bool(p.get("add_summary", True)))
    return _ndjson(events)


@app.post("/api/cover-letter")
def cover_letter():
    p = request.get_json(force=True, silent=True) or {}
    resume, jd = (p.get("resume") or "").strip(), (p.get("jd") or "").strip()
    if len(resume) < 30:
        return jsonify(error="Add your resume first."), 400
    if len(jd) < 40:
        return jsonify(error="Paste the job description to write a cover letter."), 400
    events = coverletter.generate(resume, jd, model=p.get("model") or llm.DEFAULT_MODEL,
                                  company=(p.get("company") or "")[:80], manager=(p.get("manager") or "")[:80],
                                  tone=p.get("tone") or "professional")
    return _ndjson(events)


def _ndjson(events):
    def stream():
        try:
            for ev in events:
                yield json.dumps(ev) + "\n"
        except llm.LLMError as e:
            yield json.dumps({"type": "error", "message": str(e)}) + "\n"
        except Exception as e:  # never leave the UI hanging
            app.logger.exception("enhance failed")
            yield json.dumps({"type": "error", "message": f"Unexpected error: {e}"}) + "\n"

    return Response(stream_with_context(stream()), mimetype="application/x-ndjson",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


@app.post("/api/export")
def export():
    p = request.get_json(force=True, silent=True) or {}
    base = re.sub(r"[^\w\- ]+", "", p.get("filename") or "resume").strip() or "resume"
    try:
        data, mime, ext = exporters.export(p.get("markdown") or "", p.get("format") or "pdf",
                                           kind="letter" if p.get("kind") == "letter" else "resume")
    except ValueError as e:
        return jsonify(error=str(e)), 400
    return send_file(io.BytesIO(data), mimetype=mime, as_attachment=True, download_name=f"{base}.{ext}")


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5000))
    print(f"\n  Resume Enhancer running at http://127.0.0.1:{port}\n  Model: {llm.DEFAULT_MODEL} via {llm.OLLAMA_URL}\n")
    app.run(host="127.0.0.1", port=port, threaded=True, debug=False)
