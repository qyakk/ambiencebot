"""Stills from xKiro's image API (ported from gta6bot stories._image + aithumb._poll), then a 16:9 crop and a 4K upscale."""
import os
import time
from pathlib import Path

import requests
from PIL import Image, ImageFilter

from .common import log, settings

API = "https://api.xkiro.com/v1"
LAST_AI = False   # did the last to_4k() use the AI upscaler (False = Lanczos fallback)


def _poll(job_id: str, key: str, timeout=300) -> str:
    end = time.time() + timeout
    while time.time() < end:
        time.sleep(4)
        r = requests.get(f"{API}/images/generations/{job_id}", headers={"Authorization": f"Bearer {key}"}, timeout=60)
        if r.status_code == 429:
            time.sleep(10)
            continue
        r.raise_for_status()
        d = r.json()
        if d.get("status") == "succeeded":
            return d["data"][0]["url"]
        if d.get("status") in ("failed", "blocked"):
            raise RuntimeError(f"image job {d.get('status')}: {d.get('error')}")
    raise RuntimeError("image job timed out")


def generate(prompt: str, out: Path) -> Path | None:
    key = os.environ.get("XKIRO_API_KEY", "")
    if not key:
        raise SystemExit("XKIRO_API_KEY secret is missing")
    cfg = settings()["images"]
    for attempt in range(6):
        try:
            r = requests.post(f"{API}/images/generations", headers={"Authorization": f"Bearer {key}"}, timeout=180,
                              json={"model": cfg["model"], "prompt": prompt, "size": cfg["size"], "n": 1})
            if r.status_code == 429:
                time.sleep(20 + 10 * attempt)
                continue
            r.raise_for_status()
            job = r.json()
            url = job["data"][0]["url"] if job.get("data") else _poll(job["id"], key)
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_bytes(requests.get(url, timeout=180).content)
            return out
        except Exception as ex:
            log.warning("Image failed (%s), retrying", str(ex)[:160])
            time.sleep(5)
    return None


def to_4k(src: Path, dst: Path) -> Path:
    """Center-crop to 16:9 and upscale to 3840x2160: AI x2 first (real detail), then a small Lanczos step to size."""
    import numpy as np
    from . import upscale
    im = Image.open(src).convert("RGB")
    w, h = im.size
    tw, th = (w, round(w * 9 / 16)) if w / h < 16 / 9 else (round(h * 16 / 9), h)
    im = im.crop(((w - tw) // 2, (h - th) // 2, (w - tw) // 2 + tw, (h - th) // 2 + th))
    # the model works from 1920x1080 (exactly half of 4K); an older Lanczos-only 4K picture is brought back down first
    half = im.resize((1920, 1080), Image.LANCZOS)
    big = upscale.ai_x2(np.asarray(half))
    global LAST_AI
    LAST_AI = big is not None
    im = Image.fromarray(big) if big is not None else im.resize((3840, 2160), Image.LANCZOS)
    im = im.filter(ImageFilter.UnsharpMask(radius=1.0, percent=35, threshold=3))
    im.save(dst, "PNG", optimize=True)
    return dst
