"""AI upscaling for 4K stills: Real-ESRGAN x2 (BSD-3, xinntao/Real-ESRGAN) run in tiles on the CPU.

Lanczos alone only enlarges the pixels; the model redraws fine texture (wood grain, stone, fabric, needles) so a
1792x1024 picture holds up on a 4K screen. About 1-2 minutes on a GitHub runner. Falls back to Lanczos when torch
isn't installed, so nothing breaks on machines without it."""
from pathlib import Path

import numpy as np

from .common import log

WEIGHTS_URL = "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.1/RealESRGAN_x2plus.pth"
CACHE = Path.home() / ".cache" / "ambiencebot"


def _model():
    import requests
    import torch
    from spandrel import ModelLoader
    f = CACHE / "RealESRGAN_x2plus.pth"
    if not f.exists():
        CACHE.mkdir(parents=True, exist_ok=True)
        f.write_bytes(requests.get(WEIGHTS_URL, timeout=300).content)
    torch.set_num_threads(max(1, torch.get_num_threads()))
    return ModelLoader().load_from_file(str(f)).eval()


def ai_x2(rgb: np.ndarray, tile: int = 256, pad: int = 16) -> np.ndarray | None:
    """uint8 RGB HxWx3 -> uint8 RGB 2Hx2Wx3, or None when the model can't run here."""
    try:
        import torch
        model = _model()
    except Exception as ex:
        log.warning("AI upscaler unavailable (%s): using Lanczos", str(ex)[:120])
        return None
    S = model.scale
    img = rgb.astype(np.float32) / 255
    H, W = img.shape[:2]
    out = np.zeros((H * S, W * S, 3), np.float32)
    with torch.inference_mode():
        for y in range(0, H, tile):
            for x in range(0, W, tile):
                y0, x0, y1, x1 = max(0, y - pad), max(0, x - pad), min(H, y + tile + pad), min(W, x + tile + pad)
                t = torch.from_numpy(np.ascontiguousarray(img[y0:y1, x0:x1].transpose(2, 0, 1)))[None]
                o = model(t)[0].clamp(0, 1).numpy().transpose(1, 2, 0)
                hh, ww = min(tile, H - y) * S, min(tile, W - x) * S
                oy, ox = (y - y0) * S, (x - x0) * S
                out[y * S:y * S + hh, x * S:x * S + ww] = o[oy:oy + hh, ox:ox + ww]
    return (out * 255 + 0.5).clip(0, 255).astype(np.uint8)
