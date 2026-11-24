"""Thin client for a local Ollama server (fully offline once the model is pulled)."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request

_host = os.environ.get("OLLAMA_HOST", "127.0.0.1:11434").rstrip("/")
if _host.startswith("0.0.0.0"):
    _host = _host.replace("0.0.0.0", "127.0.0.1", 1)
OLLAMA_URL = _host if _host.startswith("http") else f"http://{_host}"
DEFAULT_MODEL = os.environ.get("RESUME_MODEL", "gemma3:1b")


class LLMError(Exception):
    pass


def _open(path: str, payload: dict | None = None, timeout: float = 900):
    data = json.dumps(payload).encode() if payload is not None else None
    req = urllib.request.Request(OLLAMA_URL + path, data=data, headers={"Content-Type": "application/json"},
                                 method="POST" if data else "GET")
    try:
        return urllib.request.urlopen(req, timeout=timeout)
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="ignore")
        if e.code == 404 and "not found" in body:
            model = (payload or {}).get("model", "")
            raise LLMError(f"Model '{model}' is not installed. Run: ollama pull {model}") from e
        raise LLMError(f"Ollama error {e.code}: {body[:300]}") from e
    except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as e:
        raise LLMError(f"Cannot reach Ollama at {OLLAMA_URL}. Start the Ollama app and try again. ({e})") from e


def list_models() -> list[str]:
    with _open("/api/tags", timeout=5) as r:
        return [m["name"] for m in json.load(r).get("models", [])]


def status() -> dict:
    try:
        models = list_models()
    except LLMError as e:
        return {"ok": False, "error": str(e), "models": [], "default": DEFAULT_MODEL}
    default = DEFAULT_MODEL if DEFAULT_MODEL in models else (models[0] if models else DEFAULT_MODEL)
    return {"ok": True, "models": models, "default": default, "has_default": DEFAULT_MODEL in models}


def chat_stream(model: str, system: str, user: str, temperature: float = 0.3, max_tokens: int = 1200):
    payload = {
        "model": model,
        "stream": True,
        "keep_alive": "15m",
        "messages": [{"role": "system", "content": system}, {"role": "user", "content": user}],
        "options": {"temperature": temperature, "top_p": 0.9, "repeat_penalty": 1.1,
                    "num_ctx": 8192, "num_predict": max_tokens},
    }
    with _open("/api/chat", payload) as r:
        for line in r:
            if not line.strip():
                continue
            ev = json.loads(line)
            if ev.get("error"):
                raise LLMError(ev["error"])
            chunk = ev.get("message", {}).get("content", "")
            if chunk:
                yield chunk
            if ev.get("done"):
                break


def chat(model: str, system: str, user: str, **kw) -> str:
    return "".join(chat_stream(model, system, user, **kw))
