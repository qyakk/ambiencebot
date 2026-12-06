"""Animate a still room picture as a seamless loop: a rendered fire (frames on black, or a video of them) and/or
the weather in the windows (rain on the glass and outside, snow), plus candles and fairy lights.

Adds around the fire: the picture's logs kept in front, flames lighting the firebox, heat shimmer above the
flames, faint smoke, glowing ash and charred log glow that breathe, embers rising from the logs, firelight on
the room that follows the real fire brightness, flickering candles and twinkling fairy lights.

python composite_fire.py picture.jpg frames_dir|fire.mp4|none out.mp4 [--fire x0,y0,x1,y1 --logs y]
    [--windows "x0,y0,x1,y1;..." --weather rain|snow|storm] [--seconds 16] [--xfade 1.5] [--size 3840x2160]
"""
import argparse
import glob
import math
import os
import subprocess

import sys

import cv2
import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import weather as wx  # noqa: E402


def pnoise(h, w, scale, rng, aniso=1.0):
    f = np.fft.fft2(rng.standard_normal((h, w)))
    fy = np.fft.fftfreq(h)[:, None] * aniso; fx = np.fft.fftfreq(w)[None, :]
    f *= np.exp(-(fx ** 2 + fy ** 2) * (math.pi * scale) ** 2)
    n = np.real(np.fft.ifft2(f)); n = (n - n.mean()) / (n.std() + 1e-9)
    return np.clip(0.5 + 0.2 * n, 0, 1).astype(np.float32)


def rows_of(tex, rows, off):
    return tex[(np.arange(rows) + int(off)) % tex.shape[0]]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image"); ap.add_argument("frames"); ap.add_argument("out")
    ap.add_argument("--fire", default=""); ap.add_argument("--logs", type=float, default=0.0)
    ap.add_argument("--windows", default="", help="window boxes x0,y0,x1,y1 (fractions), ';' between windows")
    ap.add_argument("--weather", default="", help="rain | snow | storm")
    ap.add_argument("--glass-clean", default="", help="none | specks (default: none for rain, specks otherwise)")
    ap.add_argument("--rain-density", type=float, default=1.0); ap.add_argument("--snow-count", type=int, default=2600)
    ap.add_argument("--seconds", type=float, default=20); ap.add_argument("--xfade", type=float, default=1.5)
    ap.add_argument("--size", default="1920x1080"); ap.add_argument("--fps", type=int, default=30)
    ap.add_argument("--fire-scale", type=float, default=1.25); ap.add_argument("--fire-gain", type=float, default=1.0)
    ap.add_argument("--fire-lift", type=float, default=0.10, help="flame bed below the log tops, fraction of fire height")
    ap.add_argument("--start", type=int, default=0, help="first rendered frame to use (skip the warm-up)")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--fire-black", type=float, default=30, help="cut the faint haze below this level")
    ap.add_argument("--fire-sat", type=float, default=1.35, help="flame colour saturation")
    ap.add_argument("--fire-soft", type=float, default=1.0, help="blur (px) that smooths fine simulation grain")
    ap.add_argument("--front-dark", type=float, default=0, help="pixels darker than this anywhere in the fire opening "
                    "stay in front of the flames (a stove's door frame); 0 = only the logs")
    a = ap.parse_args()
    W, H = map(int, a.size.split("x")); FPS = a.fps; k = W / 1920.0
    rng = np.random.default_rng(a.seed)
    N, D = int(a.seconds * FPS), int(a.xfade * FPS); L = N / FPS

    has_fire = bool(a.fire) and a.frames != "none"
    files = []
    if has_fire:
        frames_dir = a.frames
        if os.path.isfile(a.frames):                   # a video of the fire: unpack it to frames first
            import tempfile
            frames_dir = tempfile.mkdtemp(prefix="fire_")
            subprocess.run(["ffmpeg", "-v", "error", "-i", a.frames, "-q:v", "2", os.path.join(frames_dir, "f%05d.jpg")], check=True)
        files = sorted(glob.glob(os.path.join(frames_dir, "*.png")) + glob.glob(os.path.join(frames_dir, "*.jpg")))[a.start:]
        if len(files) < N + D:
            raise SystemExit(f"need {N + D} fire frames, have {len(files)}")
        files = files[:N + D]

    img = cv2.resize(cv2.imread(a.image), (W, H), interpolation=cv2.INTER_LANCZOS4)

    # --- weather in the windows: find the glass, take out what the AI froze there, set up the moving layers
    windows = [[float(v) for v in b.split(",")] for b in a.windows.split(";") if b.strip()]
    glass = outside_rain = on_glass = None
    if windows and a.weather:
        glass = wx.glass_mask(img, windows)
        level = a.glass_clean or ("none" if a.weather == "rain" else "specks")
        img = np.clip(wx.clean_glass(img, glass, k, level), 0, 255).astype(np.uint8)
        wrng = np.random.default_rng(a.seed + 101)
        if a.weather == "snow":
            outside_rain = wx.Falling("snow", glass, N, k, wrng, a.snow_count, wind=0.06, color=(240, 236, 230))
        else:
            storm = a.weather == "storm"
            outside_rain = wx.Falling("rain", glass, N, k, wrng, 1300 if storm else 900, wind=0.22 if storm else 0.10)
            on_glass = wx.RainOnGlass(glass, N, k, wrng, density=a.rain_density * (1.3 if storm else 1.0))
    if not has_fire:
        a.fire, a.logs = "0,0,0,0", 0.0
    hsv = cv2.cvtColor(img, cv2.COLOR_BGR2HSV)
    Hh, Ss, Vv = [hsv[..., i].astype(np.float32) for i in range(3)]
    fx0, fy0, fx1, fy1 = [float(v) for v in a.fire.split(",")]
    log_top = a.logs
    rows = np.arange(H, dtype=np.float32)[:, None]; cols = np.arange(W, dtype=np.float32)[None, :]
    box = ((cols >= (fx0 - 0.05) * W) & (cols <= (fx1 + 0.05) * W) & (rows >= (fy0 - 0.1) * H) & (rows <= (fy1 + 0.03) * H)).astype(np.float32)
    if not has_fire:
        box[:] = 0

    # --- paint out the picture's flames above the logs (keep logs and embers), darken the firebox behind
    # only the bright flames inside the fire opening (not warm-lit stone around it)
    inner = ((cols >= fx0 * W) & (cols <= fx1 * W) & (rows >= (fy0 - 0.03) * H) & (rows <= (log_top + 0.04) * H)).astype(np.float32)
    flame = (((Vv > 150) & (Hh < 32) & (Ss > 70)) | (Vv > 215)).astype(np.float32) * inner   # incl. white-hot tips
    core = cv2.GaussianBlur(flame, (0, 0), 3 * k)
    hole = (cv2.dilate((core > 0.25).astype(np.uint8), np.ones((int(9 * k) | 1,) * 2, np.uint8)) > 0) & (inner > 0)
    small = cv2.resize(img, (W // 2, H // 2)); hm = cv2.resize(hole.astype(np.uint8) * 255, (W // 2, H // 2))
    filled = cv2.resize(cv2.inpaint(small, hm, 9, cv2.INPAINT_TELEA), (W, H), interpolation=cv2.INTER_CUBIC)
    feather = np.clip((log_top * H - rows) / (0.07 * H) + 0.15, 0, 1)
    hf = (cv2.GaussianBlur(hole.astype(np.float32), (0, 0), 5 * k) * feather)[..., None]
    base = img.astype(np.float32) * (1 - hf) + cv2.GaussianBlur(filled, (0, 0), 6 * k).astype(np.float32) * 0.30 * hf

    # --- logs stay in front of the new flames
    logs = ((Vv < 105) & (rows > (log_top - 0.03) * H)).astype(np.float32) * box
    if a.front_dark > 0:
        logs = np.maximum(logs, (Vv < a.front_dark).astype(np.float32) * box)
    occl = 1 - 0.88 * np.clip(cv2.GaussianBlur(logs, (0, 0), 2.0 * k) * 1.5, 0, 1)

    # --- glowing ash and charred-log glow: orange pixels on and under the logs breathe slowly
    glowing = ((Hh < 22) & (Ss > 110) & (Vv > 70) & (rows > (log_top - 0.02) * H)).astype(np.float32) * box
    glowing = cv2.GaussianBlur(glowing, (0, 0), 1.5 * k)
    ash_tex = pnoise(256, W, 14 * k, rng)

    # --- placement of the rendered fire
    eh, ew = cv2.imread(files[0]).shape[:2] if has_fire else (1, 1)
    bw = int((fx1 - fx0) * W * a.fire_scale); bh = int(bw * eh / ew)
    ex0 = int((fx0 + fx1) / 2 * W - bw / 2)
    ey1 = int(log_top * H + a.fire_lift * bh); ey0 = ey1 - bh
    ramp = np.clip((bh - 1 - np.arange(bh)) / (0.10 * bh), 0, 1).astype(np.float32)[:, None, None]
    xs = np.arange(bw, dtype=np.float32) / bw
    side = np.clip(np.minimum(xs, 1 - xs) / 0.2, 0, 1) ** 1.3                  # soft sides, no box edges
    ramp = ramp * side[None, :, None]

    def place(el):
        layer = np.zeros((H, W, 3), np.float32)
        sx0, sy0, sx1, sy1 = max(0, ex0), max(0, ey0), min(W, ex0 + bw), min(H, ey1)
        layer[sy0:sy1, sx0:sx1] = el[sy0 - ey0:sy1 - ey0, sx0 - ex0:sx1 - ex0]
        return layer

    def load(i):
        e = cv2.imread(files[i])
        if a.fire_soft > 0:
            e = cv2.GaussianBlur(e, (0, 0), a.fire_soft)
        e = cv2.resize(e, (bw, bh), interpolation=cv2.INTER_AREA).astype(np.float32)
        e = np.clip((e - a.fire_black) * (255.0 / (255.0 - a.fire_black)), 0, 255)       # no pale haze
        lum = e.mean(axis=2, keepdims=True)
        e = np.clip(lum + (e - lum) * a.fire_sat, 0, 255)                                   # richer orange/red
        return e

    # brightness of each fire frame (drives room light and embers); loop-blended like the frames
    bright = np.array([cv2.imread(f, cv2.IMREAD_REDUCED_GRAYSCALE_4).mean() for f in files] or [0.0] * (N + D), np.float32)
    for j in range(D):
        w_ = (j + 1) / (D + 1); bright[j] = bright[N + j] * (1 - w_) + bright[j] * w_
    bright = bright[:N]; bmean = bright.mean(); bstd = bright.std() + 1e-6

    # --- shimmer and smoke textures (scroll upward a whole number of times per loop)
    sh_x, sh_y = pnoise(384, W, 9 * k, rng, 0.6), pnoise(384, W, 9 * k, rng, 0.6)
    smoke_tex = pnoise(512, W, 30 * k, rng, 0.5)
    smoke_mask = cv2.GaussianBlur(((cols >= fx0 * W) & (cols <= fx1 * W) & (rows >= (fy0 - 0.02) * H) & (rows <= log_top * H)).astype(np.float32), (0, 0), 25 * k)

    # --- room light falloff (reaches floor and hearth more than the ceiling)
    fcx, fcy = (fx0 + fx1) / 2 * W, (log_top + 0.02) * H
    X, Y = np.meshgrid(np.arange(W, dtype=np.float32), np.arange(H, dtype=np.float32))
    fall = np.exp(-(((X - fcx) / (0.55 * W)) ** 2 + ((Y - fcy) / np.where(Y > fcy, 0.75 * H, 0.5 * H)) ** 2))[..., None]

    # --- candles and fairy lights
    bm = (Vv > 236).astype(np.uint8)
    n, lab, st, cen = cv2.connectedComponentsWithStats(bm, 8)
    lights, candles = [], []
    for i in range(1, n):
        x, y, w_, h_, area = st[i]; cx, cy = cen[i]
        if box[int(cy), int(cx)] > 0: continue
        if glass is not None and glass[int(cy), int(cx)] > 0.3: continue   # sky glints aren't lights
        if area <= 70 * k * k and rng.random() < 0.6:
            lights.append((cx, cy, max(3.0, math.sqrt(area) * 1.6), int(rng.integers(1, 4)), rng.random(), rng.uniform(0.25, 0.5)))
        elif 70 * k * k < area <= 1500 * k * k and h_ >= w_ * 1.1:
            candles.append((cx, cy, math.sqrt(area) * 1.3, rng.random()))
    kern = {}
    def blob(r):
        key = round(r, 1)
        if key not in kern:
            s = int(r * 3) | 1; g = cv2.getGaussianKernel(2 * s + 1, r); kern[key] = ((g @ g.T) / (g @ g.T).max()).astype(np.float32)
        return kern[key]

    # --- embers from the logs: each repeats a whole number of times per loop
    mg = 0.15 * (fx1 - fx0)
    em = [dict(x=rng.uniform(fx0 + mg, fx1 - mg) * W, y=rng.uniform(log_top, log_top + 0.6 * (fy1 - log_top)) * H,
               reps=int(rng.integers(2, 6)), ph=rng.random(), life=rng.uniform(0.25, 0.6), rise=rng.uniform(0.18, 0.38) * H * min(1.0, (fx1 - fx0) / 0.25),
               sway=rng.uniform(4, 16) * k, size=rng.uniform(0.8, 2.2) * k, hot=rng.uniform(0.5, 1.0)) for _ in range(40 if has_fire else 0)]

    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-crf", "16" if W <= 1920 else "17",
                            "-preset", "medium" if W <= 1920 else "fast",
                            "-pix_fmt", "yuv420p", a.out], stdin=subprocess.PIPE)
    for f in range(N):
        t = f / FPS
        if has_fire:
            el = load(f)
            if f < D:                                               # crossfade the tail into the head: seamless loop
                w_ = (f + 1) / (D + 1); el = load(N + f) * (1 - w_) + el * w_
            el *= a.fire_gain * ramp
            fl = place(el) * occl[..., None]
            flum = cv2.cvtColor(np.clip(fl, 0, 255).astype(np.uint8), cv2.COLOR_BGR2GRAY).astype(np.float32) / 255
            pulse = (bright[f] - bmean) / bstd                      # fire brighter or dimmer than usual right now

            # heat shimmer: the air above the flames wobbles the background slightly
            heat = cv2.GaussianBlur(cv2.resize(flum, (W // 8, H // 8)), (0, 0), 3)
            heat = cv2.resize(heat, (W, H)); heat = np.roll(heat, -int(0.06 * H), axis=0) * box
            off = 4 * 384 * t / L
            dxs = (rows_of(sh_x, H, off) - 0.5) * 2; dys = (rows_of(sh_y, H, off) - 0.5) * 2
            amp = np.clip(heat * 9, 0, 1) * 2.4 * k
            frame = cv2.remap(base, X + amp * dxs, Y + amp * dys, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)

            # flames light the firebox behind them
            glow = cv2.resize(cv2.GaussianBlur(cv2.resize(fl, (W // 8, H // 8)), (0, 0), 6), (W, H))
            frame += glow * (0.6 * box + 0.1)[..., None] * (frame / 255 + 0.25) * 0.9

            # glowing ash / charred wood breathe
            at = rows_of(ash_tex, H, 2 * 256 * t / L)
            frame *= 1 + glowing[..., None] * ((at - 0.5) * 1.1 + 0.08 * pulse)[..., None]

            # the fire itself
            frame = 255 - (255 - frame) * (255 - np.clip(fl, 0, 255)) / 255

            # faint smoke drifting up from the flame tips
            sm = cv2.GaussianBlur(cv2.resize(flum, (W // 8, H // 8)), (0, 0), 5)
            sm = np.roll(cv2.resize(sm, (W, H)), -int(0.12 * H), axis=0) * smoke_mask
            sm *= rows_of(smoke_tex, H, 3 * 512 * t / L)
            sm = np.clip(sm * 0.55, 0, 0.10)[..., None]
            frame = frame * (1 - sm) + np.array([62, 64, 68], np.float32) * sm

            # room light follows the fire
            frame *= 1 + (0.035 * pulse + 0.02 * math.sin(2 * math.pi * 11 * t / L)) * fall
        else:
            frame = base.copy()

        # candles flicker, fairy lights twinkle
        gain = np.ones((H, W), np.float32)
        for (cx, cy, r, kk, ph, depth) in lights:
            b = blob(r); s = b.shape[0] // 2; x0, y0 = int(cx) - s, int(cy) - s
            if x0 < 0 or y0 < 0 or x0 + b.shape[1] > W or y0 + b.shape[0] > H: continue
            gain[y0:y0 + b.shape[0], x0:x0 + b.shape[1]] += depth * math.sin(2 * math.pi * (kk * t / L + ph)) * b
        for (cx, cy, r, ph) in candles:
            b = blob(r * 1.4); s = b.shape[0] // 2; x0, y0 = int(cx) - s, int(cy) - s
            if x0 < 0 or y0 < 0 or x0 + b.shape[1] > W or y0 + b.shape[0] > H: continue
            v = 0.14 * (math.sin(2 * math.pi * (23 * t / L + ph)) + 0.6 * math.sin(2 * math.pi * (41 * t / L + ph * 3)))
            gain[y0:y0 + b.shape[0], x0:x0 + b.shape[1]] += v * b
        frame *= gain[..., None]

        # embers rising from the logs
        layer = np.zeros((H, W), np.float32) if em else None
        for e in em:
            u = (e["reps"] * t / L + e["ph"]) % 1.0
            if u > e["life"]: continue
            p = u / e["life"]
            yy = e["y"] - p * e["rise"]; xx = e["x"] + e["sway"] * math.sin(2 * math.pi * (p * 1.5 + e["ph"]))
            if 0 <= xx < W and 0 <= yy < H:
                cv2.circle(layer, (int(xx), int(yy)), max(1, int(round(e["size"]))), e["hot"] * (1 - p) ** 1.5, -1, cv2.LINE_AA)
        if em:
            layer = cv2.GaussianBlur(layer, (0, 0), 1.0 * k) * occl
            frame += layer[..., None] * np.array([50, 150, 255], np.float32)

        # the weather behind and on the window glass
        if outside_rain is not None:
            frame = outside_rain.apply(frame, f)
        if on_glass is not None:
            frame = on_glass.apply(frame, None, f)

        enc.stdin.write(np.clip(frame, 0, 255).astype(np.uint8).tobytes())
    enc.stdin.close(); enc.wait()
    print("done", N, "frames,", len(lights), "lights,", len(candles), "candles,",
          f"weather {a.weather or 'none'} in {len(windows)} window(s)")


if __name__ == "__main__":
    main()
