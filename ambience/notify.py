"""Optional phone ping through ntfy (as gta6bot's bot/phone.py). Topic comes from the NTFY_TOPIC secret."""
import base64
import os

import requests

from .common import log, settings


def ping(title: str, message: str, url: str | None = None):
    topic = os.environ.get("NTFY_TOPIC", "").strip()
    if not topic:
        return
    h = {"Title": "=?UTF-8?B?" + base64.b64encode(title.encode()).decode() + "?=", "Tags": "candle"}
    if url:
        h["Click"] = url
    try:
        requests.post(f"{settings()['notify']['ntfy_server'].rstrip('/')}/{topic}", data=message.encode(),
                      headers=h, timeout=30).raise_for_status()
    except Exception as ex:   # never let a ping break a run
        log.warning("Phone ping failed: %s", ex)
