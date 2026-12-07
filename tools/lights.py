"""Living light sources in a still room picture, each periodic over the loop so the video repeats seamlessly.

Candle and lantern flames move like real ones: the tip sways and stretches from the wick, the flame brightens as it
stretches, and the warm light around it follows. String lights and bulbs stay steady with only the faint shimmer of
real bulbs, and electric lamps don't flicker at all.
"""
import math

import cv2
import numpy as np


def loopnoise(rng, N, fps, f_lo, f_hi, beta=1.5, n=28):
    """Smooth random signal (unit std) with a 1/f^beta spectrum between f_lo..f_hi Hz, exactly periodic over N frames."""
    L = N / fps
    cmin = max(1, int(round(f_lo * L)))
    cmax = max(cmin + 1, int(round(f_hi * L)))
    cs = np.unique(np.geomspace(cmin, cmax, n).round().astype(int))
    t = np.arange(N) / N
    s = np.zeros(N)
    for c in cs:
        s += (c / L) ** ((1 - beta) / 2) * np.sin(2 * np.pi * (c * t + rng.random()))
    return (s / (s.std() + 1e-9)).astype(np.float32)


def find(img, k, exclude=None, flames=None):
    """Bulbs found in the picture, plus the flames given by the fit.
    flames: list of (x, y_tip, y_wick) fractions, one per candle or lantern flame. Flames aren't guessed: a wrong
    guess would make a bulb or a glint wobble, so rooms without a list keep their candles still.
    Returns (flames as x, y, w, h boxes in pixels, bulbs as cx, cy, r)."""
    H, W = img.shape[:2]
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    Vv = hsv[..., 2]
    n, lab, st, cen = cv2.connectedComponentsWithStats((Vv > 236).astype(np.uint8), 8)
    boxes = []
    for (fx, ft, fw) in flames or []:
        h = max(3.0, (fw - ft) * H)
        w = max(3.0 * k, 0.5 * h)
        boxes.append((int(fx * W - w / 2), int(ft * H), int(round(w)), int(round(h))))
    bulbs = []
    for i in range(1, n):
        x, y, w, h, area = st[i]
        cx, cy = cen[i]
        if exclude is not None and exclude[int(cy), int(cx)] > 0.3:
            continue
        if any(math.hypot(cx - (bx + bw / 2), cy - (by + bh)) < 4.5 * bh for (bx, by, bw, bh) in boxes):
            continue                                   # glints on a lantern's glass follow its flame, not on their own
        if area <= 90 * k * k:
            bulbs.append((cx, cy, max(2.5 * k, math.sqrt(area) * 1.5)))
        # big or wide bright areas are electric lamps (or the sky): left steady
    return boxes, bulbs


class Lights:
    def __init__(self, img, N, fps, k, rng, exclude=None, flames=None):
        self.k = k
        self.flames, self.bulbs = find(img, k, exclude, flames)
        H, W = img.shape[:2]
        self.H, self.W = H, W
        self.fl = []
        for (x, y, w, h) in self.flames:
            sway = loopnoise(rng, N, fps, 0.15, 6.0, 1.7)
            stretch = loopnoise(rng, N, fps, 0.3, 9.0, 1.4)
            gust = np.clip(loopnoise(rng, N, fps, 0.05, 0.4, 2.0), 0, None)      # now and then a draught
            fh = max(h, 4)
            bx0, bx1 = int(x + w / 2 - 3.0 * max(w, fh * 0.45)), int(x + w / 2 + 3.0 * max(w, fh * 0.45))
            by0, by1 = int(y - 1.6 * fh), int(y + h + 0.5 * fh)
            bx0, by0, bx1, by1 = max(0, bx0), max(0, by0), min(W, bx1), min(H, by1)
            if bx1 - bx0 < 4 or by1 - by0 < 4:
                continue
            yy, xx = np.mgrid[by0:by1, bx0:bx1].astype(np.float32)
            base, cx = float(y + h), float(x + w / 2)
            hb = np.clip((base - yy) / fh, 0, 1.8)
            # an oval around the flame: inside it the flame moves, outside (wax, wick, lantern glass) nothing does
            d = np.sqrt(((xx - cx) / (1.3 * max(w, 0.45 * fh))) ** 2 + ((yy - (base - 0.55 * fh)) / (1.0 * fh)) ** 2)
            m = np.clip((1.3 - d) / 0.55, 0, 1)
            m = m * m * (3 - 2 * m)
            win = m * (yy < base)
            # light pool around the flame (on the lantern glass, table, wall)
            R = int(5.0 * fh)
            gy, gx = np.mgrid[-R:R + 1, -R:R + 1].astype(np.float32)
            pool = np.exp(-(gx ** 2 + gy ** 2) / (2 * (2.0 * fh) ** 2))
            self.fl.append(dict(x=xx, y=yy, hb=hb, win=win, m=m[..., None], box=(bx0, by0, bx1, by1), base=base, fh=fh,
                                sway=sway, stretch=stretch, gust=gust, pool=pool, pc=(int(cx), int(base - 0.5 * fh)), R=R))
        self.bl = [(cx, cy, r, loopnoise(rng, N, fps, 0.08, 0.8, 2.0)) for (cx, cy, r) in self.bulbs]
        self._kern = {}
        self._S = np.zeros((H, W), np.float32)
        self._W = np.zeros((H, W), np.float32)
        for (cx, cy, r, _) in self.bl:
            b = self._blob(r)
            sz = b.shape[0] // 2
            x0, y0 = int(cx) - sz, int(cy) - sz
            if x0 < 0 or y0 < 0 or x0 + b.shape[1] > W or y0 + b.shape[0] > H:
                continue
            self._W[y0:y0 + b.shape[0], x0:x0 + b.shape[1]] += b

    def _blob(self, r):
        key = round(r, 1)
        if key not in self._kern:
            s = int(r * 3) | 1
            g = cv2.getGaussianKernel(2 * s + 1, r)
            self._kern[key] = ((g @ g.T) / (g @ g.T).max()).astype(np.float32)
        return self._kern[key]

    def apply(self, frame, f):
        """frame: float32 BGR, modified in place and returned."""
        H, W = self.H, self.W
        gain = np.ones((H, W), np.float32)
        for c in self.fl:
            g = 1.0 + 0.6 * c["gust"][f]                                     # a draught: more sway, a slight dip
            sw = (0.07 * c["sway"][f] * g) * c["fh"]                        # tip sideways, px
            s = 1.0 + 0.045 * max(-2.2, min(2.2, c["stretch"][f])) - 0.03 * (g - 1)   # taller / shorter
            br = 1.0 + 0.015 * c["stretch"][f] + 0.006 * c["sway"][f] - 0.02 * (g - 1)
            x, y, hb, win = c["x"], c["y"], c["hb"], c["win"]
            sx = x - sw * hb ** 1.6 * win
            sy = y + win * ((c["base"] - (c["base"] - y) / s) - y)
            bx0, by0, bx1, by1 = c["box"]
            src = frame[by0:by1, bx0:bx1]
            moved = cv2.remap(src, sx - bx0, sy - by0, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            frame[by0:by1, bx0:bx1] = moved * (1 + (br - 1) * c["m"])
            # the warm light around it follows the flame
            R, (pcx, pcy) = c["R"], c["pc"]
            x0, y0 = pcx - R, pcy - R
            gx0, gy0, gx1, gy1 = max(0, x0), max(0, y0), min(W, x0 + 2 * R + 1), min(H, y0 + 2 * R + 1)
            if gx1 > gx0 and gy1 > gy0:
                gain[gy0:gy1, gx0:gx1] += (br - 1) * 0.5 * c["pool"][gy0 - y0:gy1 - y0, gx0 - x0:gx1 - x0]
        # bulbs: each drifts a few percent on its own; where their glows overlap they average, not add up
        if self.bl:
            S, Wt = self._S, self._W
            S[:] = 0
            for (cx, cy, r, sig) in self.bl:
                b = self._blob(r)
                sz = b.shape[0] // 2
                x0, y0 = int(cx) - sz, int(cy) - sz
                if x0 < 0 or y0 < 0 or x0 + b.shape[1] > W or y0 + b.shape[0] > H:
                    continue
                S[y0:y0 + b.shape[0], x0:x0 + b.shape[1]] += sig[f] * b
            gain += 0.03 * S / np.maximum(Wt, 1.0)
        frame *= gain[..., None]
        return frame
