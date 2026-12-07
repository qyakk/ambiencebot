"""Turn a filmed fireplace clip into a fire element on black, framed like fire01 (so room fits carry over).

python build_real_element.py src.mp4 track.npy out.mp4 --start 7.75 --frames 780
Steps: steady the camera drift (track.npy = cumulative shift per source frame), resample to 30 fps, crop to the
fire01 framing, key out the firebox (dark bricks, grey grate, logs) keeping flames and white-hot cores, soften the
very top edge of the source frame, encode.
"""
import argparse
import subprocess

import cv2
import numpy as np

ap = argparse.ArgumentParser()
ap.add_argument("src"); ap.add_argument("track"); ap.add_argument("out")
ap.add_argument("--start", type=float, default=7.75); ap.add_argument("--frames", type=int, default=780)
ap.add_argument("--crop", default="249,-208,1508,1131", help="x0,y0,w,h in source pixels (may extend past the edges)")
ap.add_argument("--size", default="1440x1080")
a = ap.parse_args()
t = np.load(a.track)
cap = cv2.VideoCapture(a.src)
sfps = cap.get(cv2.CAP_PROP_FPS)
x0, y0, cw, ch = [int(v) for v in a.crop.split(",")]
W, H = [int(v) for v in a.size.split("x")]


def smooth(v, lo, hi):
    u = np.clip((v - lo) / (hi - lo), 0, 1)
    return u * u * (3 - 2 * u)


# the source frame's own top edge (flames sometimes reach it): fade so tips never end in a hard line
yy = np.arange(1080, dtype=np.float32)[:, None]
top_fade = smooth(yy, 0, 70)

enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}", "-r", "30",
                        "-i", "-", "-c:v", "libx264", "-preset", "slow", "-crf", "12", "-pix_fmt", "yuv420p",
                        "-movflags", "+faststart", a.out], stdin=subprocess.PIPE)
want = [int(round((a.start + n / 30.0) * sfps)) for n in range(a.frames)]
i, n, frame = -1, 0, None
ref = t[want[0]]
while n < len(want):
    while i < want[n]:
        ok, frame = cap.read()
        if not ok:
            raise SystemExit(f"clip ended at frame {i}")
        i += 1
    dx, dy = t[i] - ref
    M = np.float32([[1, 0, -dx], [0, 1, -dy]])
    f = cv2.warpAffine(frame, M, (frame.shape[1], frame.shape[0]), flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
    hsv = cv2.cvtColor(f, cv2.COLOR_BGR2HSV).astype(np.float32)
    S, V = hsv[..., 1], hsv[..., 2]
    lum = cv2.cvtColor(f, cv2.COLOR_BGR2GRAY).astype(np.float32)
    # flames: bright; firebox bricks are dark, the grate is grey (low saturation); white-hot cores stay
    alpha = smooth(lum, 50, 115) * np.maximum(smooth(S, 70, 140), smooth(V, 175, 235)) * top_fade
    f = (f.astype(np.float32) * alpha[..., None])
    # place into the fire01 framing (crop may extend past the source: black there)
    canvas = np.zeros((ch, cw, 3), np.float32)
    sx0, sy0 = max(0, x0), max(0, y0)
    sx1, sy1 = min(f.shape[1], x0 + cw), min(f.shape[0], y0 + ch)
    canvas[sy0 - y0:sy1 - y0, sx0 - x0:sx1 - x0] = f[sy0:sy1, sx0:sx1]
    out = cv2.resize(canvas, (W, H), interpolation=cv2.INTER_AREA)
    enc.stdin.write(np.clip(out, 0, 255).astype(np.uint8).tobytes())
    n += 1
enc.stdin.close(); enc.wait()
print("wrote", a.out, n, "frames")
