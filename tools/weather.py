"""Weather seen through the room's windows, as layers over a still or a fire loop. Everything repeats a whole number
of times per loop, so the clip loops with no seam.

- clean_glass(): paint out rain streaks, snowflakes and lightning that the AI froze into the picture
- RainOnGlass: beads that come and go, drops that slide down in starts and stops leaving a trail, all refracting
  the out-of-focus view behind them and catching the warm room light
- FallingRain / FallingSnow: precipitation outside at several depths, behind the glass
"""
import math

import cv2
import numpy as np


def glass_mask(img, boxes, warm=8):
    """Window glass inside the given boxes: everything that is not the warm-lit frame, sill or room."""
    H, W = img.shape[:2]
    b, r = img[..., 0].astype(np.float32), img[..., 2].astype(np.float32)
    box = np.zeros((H, W), np.uint8)
    for x0, y0, x1, y1 in boxes:
        box[int(y0 * H):int(y1 * H), int(x0 * W):int(x1 * W)] = 1
    k = max(1, round(W / 1600))
    frame = cv2.GaussianBlur(((r - b) > warm).astype(np.float32), (0, 0), 1.0 * k) > 0.5
    m = (box > 0) & ~frame
    m = cv2.morphologyEx(m.astype(np.uint8), cv2.MORPH_OPEN, np.ones((3 * k + 1,) * 2, np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((5 * k + 1,) * 2, np.uint8))
    return cv2.GaussianBlur(m.astype(np.float32), (0, 0), 1.2 * k)


def clean_glass(img, mask, k, level="specks"):
    """Remove frozen precipitation (snowflakes, streaks) and lightning in the glass, then defocus the outside a little.
    level: none (faint painted rain blends with the animated rain) | specks (snowflakes, streaks, small bolts)"""
    if level == "none":
        soft = cv2.GaussianBlur(img.astype(np.float32), (0, 0), 0.6 * k)
        return img.astype(np.float32) * (1 - mask[..., None]) + soft * mask[..., None]
    g = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    med = cv2.medianBlur(g, int(15 * k) | 1).astype(np.float32)
    cand = (((g.astype(np.float32) - med) > 38) & (mask > 0.3)).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(cand, 8)
    keep = np.zeros(n, bool)                 # isolated small blobs and thin streaks; not snow lying on branches
    for i in range(1, n):
        x, y, w, h, area = st[i]
        keep[i] = area <= 60 * k * k and max(w, h) <= 14 * k or (w <= 3 * k and h >= 4 * w)
    spots = keep[lab].astype(np.uint8)
    spots = cv2.dilate(spots, np.ones((int(2 * k) | 1,) * 2, np.uint8))
    half = cv2.resize(img, (img.shape[1] // 2, img.shape[0] // 2))
    hs = cv2.resize(spots * 255, (half.shape[1], half.shape[0]), interpolation=cv2.INTER_NEAREST)
    fixed = cv2.resize(cv2.inpaint(half, hs, 5, cv2.INPAINT_TELEA), (img.shape[1], img.shape[0]), interpolation=cv2.INTER_CUBIC)
    out = np.where(spots[..., None] > 0, fixed, img).astype(np.float32)
    soft = cv2.GaussianBlur(out, (0, 0), 0.7 * k)                       # the camera is focused on the room
    m = mask[..., None]
    return out * (1 - m) + soft * m


def _dome(r):
    s = int(math.ceil(r)) + 1
    yy, xx = np.mgrid[-s:s + 1, -s:s + 1].astype(np.float32)
    d = np.sqrt(xx ** 2 + yy ** 2) / max(r, 0.5)
    return np.sqrt(np.clip(1 - d ** 2, 0, 1)).astype(np.float32)


class RainOnGlass:
    def __init__(self, mask, N, k, rng, density=1.0):
        self.N, self.k = N, k
        H, W = mask.shape
        ys, xs = np.nonzero(mask > 0.5)
        self.ok = len(xs) > 0
        if not self.ok:
            return
        self.y0, self.y1, self.x0, self.x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
        h, w = self.y1 - self.y0, self.x1 - self.x0
        self.mask = mask[self.y0:self.y1, self.x0:self.x1]
        area = float((mask > 0.5).sum())
        nb = int(area / (420 * k * k) * density)
        pick = rng.integers(0, len(xs), nb)
        self.beads = [(int(xs[i] - self.x0), int(ys[i] - self.y0), rng.uniform(0.6, 2.1) * k, int(rng.integers(1, 3)),
                       rng.random(), rng.uniform(0.35, 0.9)) for i in pick]
        nd = int(area / (9000 * k * k) * density)
        self.drops = []
        for _ in range(nd):
            i = rng.integers(0, len(xs))
            self.drops.append(dict(x=float(xs[i] - self.x0), r=rng.uniform(2.2, 4.8) * k, reps=int(rng.integers(1, 4)),
                                   ph=rng.random(), dur=rng.uniform(0.25, 0.7), wob=rng.uniform(1, 4) * k,
                                   hop=rng.uniform(0.04, 0.12), trail=rng.uniform(0.15, 0.5)))
        self.stamps = {}
        self.h, self.w = h, w

    def stamp(self, r):
        key = round(r * 2) / 2
        if key not in self.stamps:
            self.stamps[key] = _dome(key)
        return self.stamps[key]

    def add(self, hf, x, y, r, a):
        st = self.stamp(r); s = st.shape[0] // 2
        x, y = int(x), int(y)
        xa, ya, xb, yb = max(0, x - s), max(0, y - s), min(self.w, x + s + 1), min(self.h, y + s + 1)
        if xa >= xb or ya >= yb:
            return
        np.maximum(hf[ya:yb, xa:xb], a * st[ya - (y - s):yb - (y - s), xa - (x - s):xb - (x - s)], out=hf[ya:yb, xa:xb])

    def height(self, n):
        p = n / self.N
        hf = np.zeros((self.h, self.w), np.float32)
        for (x, y, r, c, ph, a) in self.beads:          # beads swell and dry out
            v = 0.5 + 0.5 * math.sin(2 * math.pi * (c * p + ph))
            if v > 0.25:
                self.add(hf, x, y, r * (0.7 + 0.3 * v), a * v)
        for d in self.drops:                            # drops that run: start, stop, wobble, leave a trail
            u = (d["reps"] * p + d["ph"]) % 1.0
            if u > d["dur"]:
                continue
            q = u / d["dur"]
            q = q + d["hop"] * math.sin(2 * math.pi * 3 * q) / (2 * math.pi * 3) * 6     # stop-and-go
            y = q * self.h
            x = d["x"] + d["wob"] * math.sin(2 * math.pi * (2 * q + d["ph"]))
            tl = int(d["trail"] * self.h * min(1.0, q * 3))                 # thin wet trail behind the drop
            step = max(3, int(2 * self.k))
            prev = (x, y - d["r"] * 0.5)
            for j in range(step, tl, step):
                yy = y - d["r"] * 0.5 - j
                if yy < 0:
                    break
                fade = 1 - j / max(tl, 1)
                xx = d["x"] + d["wob"] * math.sin(2 * math.pi * (2 * max(q - j / self.h, 0) + d["ph"]))
                cv2.line(hf, (int(prev[0]), int(prev[1])), (int(xx), int(yy)), 0.32 * fade,
                         max(1, int(round(d["r"] * 0.45 * (0.5 + 0.5 * fade)))), cv2.LINE_AA)
                prev = (xx, yy)
            self.add(hf, x, y, d["r"], 1.0)
        return hf

    def apply(self, frame, outside, n, light=(0.55, -0.8)):
        """frame/outside: float32 BGR full images. outside = the defocused view behind the glass."""
        if not self.ok:
            return frame
        k = self.k
        hf = cv2.GaussianBlur(self.height(n), (0, 0), 0.6 * k)
        gx = cv2.Sobel(hf, cv2.CV_32F, 1, 0, ksize=3); gy = cv2.Sobel(hf, cv2.CV_32F, 0, 1, ksize=3)
        cov = np.clip(hf * 3.0, 0, 1) * self.mask
        Y, X = np.mgrid[0:self.h, 0:self.w].astype(np.float32)
        s = 14 * k                                                       # lens strength: drops show a flipped view
        sub = (outside[self.y0:self.y1, self.x0:self.x1] if outside is not None
               else cv2.GaussianBlur(frame[self.y0:self.y1, self.x0:self.x1], (0, 0), 3 * k))
        ref = cv2.remap(sub, (X - s * gx).astype(np.float32), (Y - s * gy).astype(np.float32), cv2.INTER_LINEAR,
                        borderMode=cv2.BORDER_REFLECT)
        ref = ref * 1.04                                                 # drops gather a little light
        rim = np.clip(np.sqrt(gx ** 2 + gy ** 2) * 1.4, 0, 1) * (hf < 0.55)
        spec = np.clip(-(gx * light[0] + gy * light[1]) * 2.0 - 0.75, 0, 1) ** 3   # warm room light on the drops
        reg = frame[self.y0:self.y1, self.x0:self.x1]
        c = cov[..., None]
        reg = reg * (1 - c) + ref * c
        reg = reg * (1 - 0.45 * (rim * self.mask)[..., None])
        reg = reg + (spec * self.mask)[..., None] * np.array([120, 165, 225], np.float32) * 0.35
        frame[self.y0:self.y1, self.x0:self.x1] = reg
        return frame


class Falling:
    """Rain streaks or snowflakes outside, at several depths. kind: rain | snow."""
    def __init__(self, kind, mask, N, k, rng, count, wind=0.12, color=(205, 200, 190), fps=30):
        self.kind, self.N, self.k, self.mask, self.fps = kind, N, k, mask, fps
        H, W = mask.shape
        ys, xs = np.nonzero(mask > 0.3)
        self.ok = len(xs) > 0
        if not self.ok:
            return
        self.y0, self.y1, self.x0, self.x1 = int(ys.min()), int(ys.max()) + 1, int(xs.min()), int(xs.max()) + 1
        self.h, self.w = self.y1 - self.y0, self.x1 - self.x0
        self.p = []
        for _ in range(count):
            z = rng.uniform(0, 1) ** 1.6                       # 0 far .. 1 near
            if kind == "rain":
                laps = int(rng.integers(6, 14) * (0.6 + 0.8 * z))
                self.p.append((rng.uniform(-0.1, 1.1), rng.random(), max(1, laps), z, rng.uniform(0.4, 1.0)))
            else:
                # gentle snowfall: a far flake takes ~40 s to cross the window, a near one ~10 s. One drift per loop,
                # fading in and out at the ends of its path so the loop never jumps (near flakes fade off-window)
                v = 0.025 + 0.075 * z ** 1.3                    # window heights per second
                self.p.append((rng.uniform(-0.05, 1.05), rng.random(), v, z, rng.uniform(0.5, 1.0),
                               rng.uniform(5, 18 + 30 * z) * k, int(rng.integers(1, 3)), rng.random(),
                               rng.random(), rng.uniform(0.6, 1.4)))
        self.wind, self.color = wind, np.array(color, np.float32)

    def apply(self, frame, n):
        if not self.ok:
            return frame
        p = n / self.N; k = self.k
        layer = np.zeros((self.h, self.w), np.float32)
        if self.kind == "rain":
            for (x, ph, laps, z, b) in self.p:
                f = (ph + laps * p) % 1.0
                y = f * (self.h * 1.15) - 0.1 * self.h
                ln = (14 + 46 * z) * k
                xx = x * self.w + self.wind * y
                cv2.line(layer, (int(xx), int(y)), (int(xx + self.wind * ln), int(y + ln)), (0.05 + 0.20 * z) * b,
                         max(1, int(round((0.5 + 1.0 * z) * k))), cv2.LINE_AA)
            layer = cv2.GaussianBlur(layer, (0, 0), 0.8 * k)
        else:
            L = self.N / self.fps                                # seconds per loop
            for (x, ph, v, z, b, sway, sc, sp, ys, wob) in self.p:
                u = (ph + p) % 1.0                               # this flake's place in its one drift per loop
                d = v * L * self.h                                # how far it falls in that time (px)
                if d > 1.05 * self.h:                             # near flake: start above the glass, end below it
                    y0 = -0.05 * self.h - ys * (d - self.h)
                else:                                             # far flake: anywhere, fading in and out softly
                    y0 = -0.1 * d + ys * (self.h + 0.1 * d - 0.6 * d)
                y = y0 + d * u
                if y < -10 * k or y > self.h + 10 * k:
                    continue
                env = min(1.0, u / 0.12, (1 - u) / 0.12)
                env = env * env * (3 - 2 * env)
                xx = (x * self.w + sway * math.sin(2 * math.pi * (sc * p + sp)) * wob
                      + self.wind * y * 0.6)
                r = (0.7 + 4.0 * z ** 2.2) * k
                cv2.circle(layer, (int(xx), int(y)), max(1, int(round(r))),
                           env * (0.45 + 0.5 * z) * b * (0.55 if z > 0.75 else 1), -1, cv2.LINE_AA)
            layer = cv2.GaussianBlur(layer, (0, 0), 0.9 * k)
        a = (layer * self.mask[self.y0:self.y1, self.x0:self.x1])[..., None]
        reg = frame[self.y0:self.y1, self.x0:self.x1]
        frame[self.y0:self.y1, self.x0:self.x1] = reg + (self.color - reg) * np.clip(a, 0, 1) * 0.9
        return frame
