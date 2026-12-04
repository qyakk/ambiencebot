"""Three 1280x720 thumbnail options from the still: full frame, full frame + length badge, tighter crop + badge."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont


def _font(size: int):
    for name in ("DejaVuSans-Bold.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def _badge(im: Image.Image, text: str) -> Image.Image:
    im = im.copy()
    d = ImageDraw.Draw(im, "RGBA")
    f = _font(46)
    w = d.textlength(text, font=f)
    x, y, pad = 44, 720 - 44 - 70, 22
    d.rounded_rectangle([x, y, x + w + 2 * pad, y + 70], radius=16, fill=(12, 18, 32, 200))
    d.text((x + pad, y + 10), text, font=f, fill=(244, 231, 197, 255))
    return im


def make(still: Path, out_dir: Path, pid: str, hours: int, focus=(0.5, 0.62)) -> list[Path]:
    src = Image.open(still).convert("RGB")
    full = src.resize((1280, 720), Image.LANCZOS)
    W, H = src.size
    cw, ch = int(W / 1.3), int(H / 1.3)
    cx = min(max(int(focus[0] * W) - cw // 2, 0), W - cw)
    cy = min(max(int(focus[1] * H) - ch // 2, 0), H - ch)
    tight = src.crop((cx, cy, cx + cw, cy + ch)).resize((1280, 720), Image.LANCZOS)
    label = f"{hours} HOURS" if hours != 1 else "1 HOUR"
    outs = []
    for i, im in enumerate([full, _badge(full, label), _badge(tight, label)], 1):
        p = out_dir / f"{pid}_thumb{i}.jpg"
        q = 90
        im.save(p, "JPEG", quality=q, optimize=True)
        while p.stat().st_size > 1_900_000 and q > 60:
            q -= 8
            im.save(p, "JPEG", quality=q, optimize=True)
        outs.append(p)
    return outs
