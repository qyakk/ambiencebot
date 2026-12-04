"""xKiro (OpenAI-compatible) text calls, ported from gta6bot's bot/llm.py. Returns None when no key or every
model fails, so callers always have a template fallback."""
import base64
import json
import os
import re
import time

import requests

from .common import log, settings

API = "https://api.xkiro.com/v1"
_DEAD: set = set()


def _parse_json(text: str):
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip())
    try:
        return json.loads(text)
    except Exception:
        m = re.search(r"\{.*\}", text, re.S)
        if m:
            return json.loads(m.group(0))
        raise


def chat(prompt: str, want_json=True, images: list | None = None, temperature=0.8):
    key = os.environ.get("XKIRO_API_KEY", "")
    if not key:
        return None
    cfg = settings()["llm"]
    content = [{"type": "text", "text": prompt}]
    for img in images or []:   # jpeg bytes
        content.append({"type": "image_url", "image_url": {"url": "data:image/jpeg;base64," + base64.b64encode(img).decode()}})
    for model in [cfg["model"], *cfg.get("fallbacks", [])]:
        if model in _DEAD:
            continue
        body = {"model": model, "temperature": temperature,
                "messages": [{"role": "user", "content": content if images else prompt}]}
        if want_json:
            body["response_format"] = {"type": "json_object"}
        for attempt in range(4):
            try:
                r = requests.post(f"{API}/chat/completions", json=body, timeout=180,
                                  headers={"Authorization": f"Bearer {key}"})
                if r.status_code == 429 or r.status_code >= 500:
                    time.sleep(15 * (attempt + 1))
                    continue
                if r.status_code >= 400:
                    log.warning("Model %s unavailable (%s): %s", model, r.status_code, r.text[:160])
                    if r.status_code in (403, 404):
                        _DEAD.add(model)
                    break
                text = r.json()["choices"][0]["message"]["content"]
                return _parse_json(text) if want_json else text.strip()
            except Exception as ex:
                log.warning("AI call failed (%s)", str(ex)[:160])
                time.sleep(5)
    return None
