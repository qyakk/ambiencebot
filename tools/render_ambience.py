#!/usr/bin/env python3
"""
render_ambience.py - turn one still image + licensed audio into a long, seamless ambience video.

How it works (fast, cheap, no AI video credits):
  1. VISUAL TILE: render a short "tile" (default 5 min) frame by frame in Python:
     slow breathing zoom + drift, optional depth parallax, region-masked light flicker,
     and procedural particles (embers / rain / snow / dust). Every motion is periodic
     over the tile length, so frame N == frame 0 and the tile loops with no seam.
  2. LONG VIDEO: the tile is encoded once, then repeated with FFmpeg's concat demuxer
     using stream copy (no re-encode), so a 3-hour or 10-hour video takes seconds to assemble.
     Only the first tile (fade-in) and the last partial tile (fade-out) are re-encoded.
  3. AUDIO: one or more ambience beds are turned into seamless loops (equal-power crossfade
     of tail into head), layered with different loop lengths so they never line up, and
     sprinkled with randomized one-shot "detail" sounds (gain, pan and timing jitter).
     Mixed in streaming chunks (constant RAM even for 10 h), loudness-matched to a LUFS
     target, limited, and encoded to AAC (384 kbps).
  4. MUX: video + audio are stream-copied into the final MP4.

Daytime-friendly: while it runs, Windows is kept from sleeping (the screen may still turn off), the
process and its FFmpeg children run at below-normal priority, and OpenCV leaves 2 CPU cores free,
so the PC stays usable. Manifest keys: "stay_awake" (default true), "cpu_threads" (default cores - 2).

Usage:  python render_ambience.py manifest.json
Needs:  ffmpeg + ffprobe on PATH, Python 3.10+, numpy, opencv-python-headless
"""
import json, math, os, random, subprocess, sys, tempfile
from pathlib import Path

import cv2
import numpy as np

SR = 48000  # audio sample rate


# ---------------------------------------------------------------- helpers
def run(cmd, **kw):
    print("  $", " ".join(str(c) for c in cmd)[:220], flush=True)
    return subprocess.run(cmd, check=True, **kw)


def ffprobe_duration(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
                          "-of", "csv=p=0", str(path)], capture_output=True, text=True, check=True)
    return float(out.stdout.strip())


def load_audio(path):
    """Decode any audio file to float32 stereo @ SR via ffmpeg."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-f", "f32le", "-ac", "2",
                          "-ar", str(SR), "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32).reshape(-1, 2).copy()



_ENC_CACHE = {}


def video_encoder_args(m):
    """libx264 (default) or h264_nvenc (RTX GPUs). NVENC is tested once with a tiny encode; if it isn't usable
    (no NVIDIA GPU, old driver, FFmpeg built without it) the render falls back to libx264 automatically."""
    want = m.get("encoder", "libx264")
    gop = str(m["fps"] * 2)
    if want == "h264_nvenc":
        if "nvenc" not in _ENC_CACHE:
            t = subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", "color=c=black:s=256x144:d=0.2",
                                "-c:v", "h264_nvenc", "-f", "null", "-"], capture_output=True)
            _ENC_CACHE["nvenc"] = t.returncode == 0
            if not _ENC_CACHE["nvenc"]:
                print("  NVENC not available here, falling back to libx264", flush=True)
        if _ENC_CACHE["nvenc"]:
            return ["-c:v", "h264_nvenc", "-preset", m.get("nvenc_preset", "p5"), "-tune", "hq", "-rc", "vbr",
                    "-cq", str(m.get("cq", 21)), "-b:v", "0", "-g", gop, "-pix_fmt", "yuv420p"]
    return ["-c:v", "libx264", "-preset", m.get("x264_preset", "medium"), "-crf", str(m.get("crf", 19)),
            "-pix_fmt", "yuv420p", "-g", gop, "-x264-params", f"keyint_min={gop}:scenecut=0"]


def check_disk(path, need_bytes, what):
    import shutil
    free = shutil.disk_usage(path).free  # works for a folder on any drive, Windows included
    print(f"  disk: {free / 1e9:.1f} GB free, {what} needs about {need_bytes / 1e9:.1f} GB", flush=True)
    if free < need_bytes:
        sys.exit(f"not enough disk space for {what}: {free / 1e9:.1f} GB free, need {need_bytes / 1e9:.1f} GB "
                 f"(point 'workdir' and 'out' at a bigger drive)")


# ---------------------------------------------------------------- visual tile
class Particles:
    """Procedural particles whose motion is exactly periodic over the tile (n_frames)."""

    # per-kind physics in real seconds/Hz; converted to WHOLE cycles per tile so the loop is exact
    SPEC = {  # kind: (seconds to cross the area, sway Hz, sway px, twinkle Hz, size px)
        "embers": ((3, 8), (0.2, 0.8), (4, 18), (0.5, 3.0), (0.8, 2.2)),
        "rain":   ((0.35, 0.8), (0, 0), (0, 0), (0.0, 0.0), (1.0, 1.6)),
        "snow":   ((8, 20), (0.08, 0.3), (6, 20), (0.0, 0.0), (1.2, 3.5)),
        "dust":   ((20, 60), (0.02, 0.06), (10, 40), (0.1, 0.5), (0.6, 1.6)),
    }

    def __init__(self, kind, count, w, h, n_frames, fps, seed, color, area=None):
        self.kind, self.w, self.h, self.N = kind, w, h, n_frames
        T = n_frames / fps
        rng = np.random.default_rng(seed)
        self.color = np.array(color[::-1], dtype=np.float32)  # RGB -> BGR for cv2
        # area = [x0, y0, x1, y1] as fractions: where particles live (e.g. above the fire)
        ax0, ay0, ax1, ay1 = area or [0, 0, 1, 1]
        self.x0 = rng.uniform(ax0, ax1, count) * w
        self.yspan = (ay1 - ay0) * h
        self.ytop = ay0 * h
        self.y0 = rng.uniform(0, 1, count)
        cross, sway_hz, sway_px, tw_hz, size = self.SPEC[kind]
        cyc = lambda hz: np.maximum(np.round(hz * T), 0).astype(int)   # Hz -> whole cycles per tile
        self.laps = np.maximum(1, np.round(T / rng.uniform(*cross, count))).astype(int)
        self.sway_cyc = cyc(rng.uniform(*sway_hz, count))
        self.sway_amp = rng.uniform(*sway_px, count)
        self.flick_cyc = cyc(rng.uniform(*tw_hz, count))
        self.phase = rng.uniform(0, 2 * math.pi, count)
        self.size = rng.uniform(*size, count)
        self.bright = rng.uniform(0.35, 1.0, count)

    def draw(self, layer, n):
        layer[:] = 0
        p = n / self.N  # 0..1 position in the loop
        tau = 2 * math.pi
        if self.kind == "dust":  # slow closed orbits instead of falling
            xs = self.x0 + self.sway_amp * np.sin(tau * self.sway_cyc * p + self.phase)
            ys = self.ytop + self.y0 * self.yspan + 0.5 * self.sway_amp * np.cos(tau * self.sway_cyc * p + self.phase)
        else:
            direction = -1 if self.kind == "embers" else 1   # embers rise, rain/snow fall
            frac = (self.y0 + direction * self.laps * p) % 1.0
            ys = self.ytop + frac * self.yspan
            xs = self.x0 + self.sway_amp * np.sin(tau * self.sway_cyc * p + self.phase)
        alpha = self.bright * (0.6 + 0.4 * np.sin(tau * self.flick_cyc * p + self.phase))
        if self.kind == "embers":  # fade out as they rise to the top of their area
            alpha *= np.clip((ys - self.ytop) / (0.35 * self.yspan), 0, 1)
        for x, y, s, a in zip(xs, ys, self.size, alpha):
            c = tuple(float(v * a) for v in self.color)
            if self.kind == "rain":
                cv2.line(layer, (int(x), int(y)), (int(x - 3), int(y + 26 * s)), c, 1, cv2.LINE_AA)
            else:
                cv2.circle(layer, (int(x), int(y)), max(1, int(round(s))), c, -1, cv2.LINE_AA)
        if self.kind in ("embers", "snow"):
            layer[:] = cv2.GaussianBlur(layer, (0, 0), 1.2)


def build_flicker_mask(w, h, cfg):
    """Radial mask (1 at the light source, 0 far away) so only the area near the fire flickers."""
    cx, cy, r = cfg.get("center", [0.5, 0.65]) + [cfg.get("radius", 0.45)]
    yy, xx = np.mgrid[0:h, 0:w].astype(np.float32)
    d = np.sqrt(((xx / w - cx) * (w / h)) ** 2 + (yy / h - cy) ** 2)
    return np.clip(1 - d / r, 0, 1)[..., None] ** 1.5


def render_tile(m, workdir):
    W, H, FPS = m["width"], m["height"], m["fps"]
    N = int(m["tile_seconds"] * FPS)
    over = m.get("oversample", 1.15)  # render from a slightly larger image so zoom never shows edges
    src = cv2.imread(m["image"], cv2.IMREAD_COLOR)
    if src is None:
        sys.exit(f"cannot read image {m['image']}")
    SW, SH = int(W * over), int(H * over)
    src = cv2.resize(src, (SW, SH), interpolation=cv2.INTER_LANCZOS4).astype(np.float32)
    depth = None
    if m.get("depth_map"):
        depth = cv2.resize(cv2.imread(m["depth_map"], cv2.IMREAD_GRAYSCALE), (SW, SH)).astype(np.float32) / 255.0
        gx, gy = np.meshgrid(np.arange(SW, dtype=np.float32), np.arange(SH, dtype=np.float32))
    mo = m.get("motion", {})
    zoom_amp, drift_px, zoom_cyc = mo.get("zoom_amp", 0.025), mo.get("drift_px", 10), mo.get("cycles", 1)
    par_px = mo.get("parallax_px", 6)
    fl = m.get("flicker", {})
    fl_amt = fl.get("amount", 0.0)
    fl_mask = build_flicker_mask(W, H, fl) if fl_amt > 0 else None
    pc = m.get("particles", {"type": "none"})
    parts = None
    if pc.get("type", "none") != "none":
        parts = Particles(pc["type"], pc.get("count", 120), W, H, N, FPS, pc.get("seed", 1),
                          pc.get("color", [255, 160, 70]), pc.get("area"))
        layer = np.zeros((H, W, 3), np.float32)
    rng = np.random.default_rng(fl.get("seed", 3))
    # flicker = sum of sines with INTEGER cycles per tile -> periodic, but irregular-looking
    T_s = m["tile_seconds"]
    fl_cycles = np.round(rng.uniform(*fl.get("hz", [0.3, 3.0]), 6) * T_s)  # real flicker Hz -> whole cycles
    fl_w = rng.uniform(0.3, 1.0, 6); fl_w /= fl_w.sum()
    fl_ph = rng.uniform(0, 2 * math.pi, 6)

    tile = workdir / "tile.mp4"
    enc = subprocess.Popen([
        "ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
        "-r", str(FPS), "-i", "-", *video_encoder_args(m), "-movflags", "+faststart", str(tile)],
        stdin=subprocess.PIPE)
    tau = 2 * math.pi
    for n in range(N):
        p = n / N
        # breathing zoom: 1 -> 1+amp -> 1 over the tile (cos easing keeps velocity 0 at the seam)
        z = 1 + zoom_amp * (1 - math.cos(tau * zoom_cyc * p)) / 2
        dx = drift_px * math.sin(tau * p)
        dy = 0.5 * drift_px * math.sin(2 * tau * p)
        img = src
        if depth is not None:  # 2.5D parallax: near pixels (bright depth) shift more than far ones
            off = par_px * math.sin(tau * p)
            img = cv2.remap(src, gx + depth * off, gy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
        # affine: scale about the centre, then crop W x H with sub-pixel drift (no zoompan jitter)
        s = (W / SW) * z * over
        M = np.array([[s, 0, W / 2 - s * SW / 2 + dx], [0, s, H / 2 - s * SH / 2 + dy]], np.float32)
        frame = cv2.warpAffine(img, M, (W, H), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REFLECT)
        if fl_mask is not None:
            f = float(np.sum(fl_w * np.sin(tau * fl_cycles * p + fl_ph)))
            frame = frame * (1 + fl_amt * f * fl_mask)
        if parts is not None:
            parts.draw(layer, n)
            frame = 255 - (255 - frame) * (255 - layer) / 255  # screen blend
        enc.stdin.write(np.clip(frame, 0, 255).astype(np.uint8).tobytes())
        if n % (FPS * 30) == 0:
            print(f"  tile frame {n}/{N}", flush=True)
    enc.stdin.close()
    if enc.wait() != 0:
        sys.exit("tile encode failed")
    return tile


def _decode(m):
    """Frames of the loop clip, one at a time (a 16 s 4K clip is 12 GB raw: never hold it all)."""
    W, H, FPS = m["width"], m["height"], m["fps"]
    vf = f"scale={W}:{H}:force_original_aspect_ratio=increase,crop={W}:{H},fps={FPS}"
    p = subprocess.Popen(["ffmpeg", "-v", "error", "-i", m["loop_video"], "-vf", vf, "-f", "rawvideo",
                          "-pix_fmt", "bgr24", "-"], stdout=subprocess.PIPE, bufsize=W * H * 3 * 2)
    fsz = W * H * 3
    while True:
        b = p.stdout.read(fsz)
        if len(b) < fsz:
            break
        yield np.frombuffer(b, np.uint8).reshape(H, W, 3)
    p.stdout.close()
    p.wait()


def loop_tile(m, workdir):
    """Tile from an animated clip (AI, 3D or composited) instead of a still. The clip's end is crossfaded into its
    start, so it repeats with no jump, and the tile holds a whole number of loops so tile-to-tile joins are seamless
    too. Streams the clip (decoded once per loop) and keeps only the few frames it blends."""
    W, H, FPS = m["width"], m["height"], m["fps"]
    want = max(1, int(round(m.get("loop_xfade_s", 0.6) * FPS)))
    head, n = [], 0
    for fr in _decode(m):                    # count frames, keep the head that the tail fades into
        if n < want:
            head.append(fr.copy())
        n += 1
    if n < FPS * 2:
        sys.exit(f"loop clip too short: {n} frames")
    d = max(1, min(want, n // 4))
    head = head[:d]
    L = n - d
    reps = max(1, int(round(m["tile_seconds"] * FPS / L)))
    m["tile_seconds"] = reps * L / FPS       # the tile is an exact number of loops
    tile = workdir / "tile.mp4"
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{W}x{H}",
                            "-r", str(FPS), "-i", "-", *video_encoder_args(m), "-movflags", "+faststart", str(tile)],
                           stdin=subprocess.PIPE)
    for r in range(reps):
        for i, fr in enumerate(_decode(m)):  # ... f[d..n-d-1], then f[n-d+j] fading into f[j] -> f[d] ...
            if i < d:
                continue
            if i < n - d:
                enc.stdin.write(fr.tobytes())
            elif i < n:
                j = i - (n - d); a = (j + 1) / (d + 1)
                enc.stdin.write((fr.astype(np.float32) * (1 - a) + head[j].astype(np.float32) * a).astype(np.uint8).tobytes())
        print(f"  loop {r + 1}/{reps} ({L / FPS:.1f} s each)", flush=True)
    enc.stdin.close()
    if enc.wait() != 0:
        sys.exit("tile encode failed")
    return tile


def assemble_video(m, tile, workdir):
    """first tile with fade-in + N stream-copied tiles + last partial tile with fade-out."""
    T, total = m["tile_seconds"], m["duration_seconds"]
    fi, fo = m.get("fade_in_s", 4), m.get("fade_out_s", 8)
    enc = video_encoder_args(m)
    first = workdir / "first.mp4"
    run(["ffmpeg", "-v", "error", "-y", "-i", tile, "-vf", f"fade=t=in:st=0:d={fi}", *enc, first])
    k = int((total - T) // T)
    rem = total - T - k * T
    if rem < fo + 1 and k > 0:  # no tail or too short a tail: the last full tile becomes the fade-out tail
        k, rem = k - 1, rem + T
    parts = [first] + [tile] * k
    if rem > 0:
        last = workdir / "last.mp4"
        run(["ffmpeg", "-v", "error", "-y", "-i", tile, "-t", f"{rem:.3f}",
             "-vf", f"fade=t=out:st={rem - fo:.3f}:d={fo}", *enc, last])
        parts.append(last)
    lst = workdir / "concat.txt"
    lst.write_text("".join(f"file '{Path(p).resolve().as_posix()}'\n" for p in parts))  # forward slashes: Windows-safe
    return lst  # the concat list is muxed straight into the final file: no multi-GB intermediate copy


# ---------------------------------------------------------------- audio
def make_seamless_loop(x, xfade_s):
    """Equal-power crossfade of the tail into the head -> loop with no click and no gap."""
    n = int(xfade_s * SR)
    if len(x) < 3 * n:
        raise ValueError("audio bed too short for its crossfade")
    t = np.linspace(0, math.pi / 2, n, dtype=np.float32)[:, None]
    body = x[: len(x) - n].copy()
    body[:n] = x[:n] * np.sin(t) + x[len(x) - n:] * np.cos(t)
    return body


class Mixer:
    def __init__(self, m, total_s, seed):
        a = m["audio"]
        self.total = int(total_s * SR)
        self.beds = []
        rng = random.Random(seed)
        for b in a.get("beds", []):
            src = load_audio(b["file"])
            g = 10 ** (b.get("gain_db", 0) / 20)
            xf = int(b.get("crossfade_s", 4) * SR)
            if b.get("mode", "shuffle") == "loop":   # plain seamless loop (only for very long, even beds)
                self.beds.append(("loop", make_seamless_loop(src, b.get("crossfade_s", 4)), g, int(b.get("offset_s", 0) * SR)))
                continue
            # shuffle-splice: random 20-60 s pieces of the recording, joined with equal-power crossfades,
            # so the bed never repeats in the same order (no audible loop, even from a 3-minute source)
            lo, hi = [int(v * SR) for v in b.get("segment_s", [20, 60])]
            hi = min(hi, len(src) - 1)
            lo = min(lo, hi)
            sched, t, last = [], 0, -10 ** 12
            while t < self.total:
                L = rng.randint(lo, hi)
                s0 = rng.randint(0, len(src) - L)
                if abs(s0 - last) < L and len(src) > 3 * hi:   # avoid replaying the piece we just used
                    s0 = (s0 + len(src) // 2) % (len(src) - L)
                sched.append((t, s0, L)); last = s0
                t += L - xf
            self.beds.append(("shuffle", src, g, (sched, xf)))
        self.events = []  # (start_sample, sample_array_stereo)
        for ev in a.get("events", []):
            clips = [load_audio(f) for f in ev["files"]]
            t, last_clip = ev.get("min_gap_s", 3), -1
            rate = ev["per_minute"] / 60.0
            while t < total_s - 2:
                t += max(ev.get("min_gap_s", 3), rng.expovariate(rate))
                choices = [i for i in range(len(clips)) if i != last_clip] or [0]  # never same clip twice in a row
                i = rng.choice(choices); last_clip = i
                g = 10 ** (rng.uniform(*ev.get("gain_db", [-12, -6])) / 20)
                pan = rng.uniform(*ev.get("pan", [-0.5, 0.5]))
                lr = np.array([math.cos((pan + 1) * math.pi / 4), math.sin((pan + 1) * math.pi / 4)], np.float32) * math.sqrt(2)
                self.events.append((int(t * SR), clips[i] * g * lr))
        self.events.sort(key=lambda e: e[0])
        self.fi, self.fo = int(m.get("fade_in_s", 4) * SR), int(m.get("fade_out_s", 8) * SR)

    def chunk(self, start, n):
        out = np.zeros((n, 2), np.float32)
        idx = np.arange(start, start + n)
        end = start + n
        for kind, src, g, extra in self.beds:
            if kind == "loop":
                out += src[(idx + extra) % len(src)] * g
                continue
            sched, xf = extra
            for t0, s0, L in sched:
                if t0 >= end:
                    break
                if t0 + L <= start:
                    continue
                a0, b0 = max(t0, start), min(t0 + L, end)
                k = np.arange(a0 - t0, b0 - t0)
                env = np.minimum(1.0, np.minimum(k / xf, (L - k) / xf))
                env = np.sin(env * math.pi / 2).astype(np.float32)       # equal-power fade in/out
                out[a0 - start:b0 - start] += src[s0 + k[0]: s0 + k[-1] + 1] * (env * g)[:, None]
        for s, clip in self.events:
            if s >= end:
                break
            if s + len(clip) <= start:
                continue
            a, b = max(s, start), min(s + len(clip), end)
            out[a - start:b - start] += clip[a - s:b - s]
        env = np.ones(n, np.float32)
        env = np.minimum(env, np.clip(idx / max(self.fi, 1), 0, 1))
        env = np.minimum(env, np.clip((self.total - idx) / max(self.fo, 1), 0, 1))
        return (out * env[:, None]).astype(np.float32)


def measure(path):
    """Integrated loudness (LUFS) and true peak (dBTP) of an audio file."""
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-af", "ebur128=peak=true",
                        "-f", "null", "-"], capture_output=True, text=True).stderr
    r = r[r.rfind("Summary:"):]
    i = float(r.split("I:")[1].split()[0])
    tp = float(r.split("Peak:")[1].split()[0])
    return i, tp


def master_chain(ceiling_db):
    # 16 kHz low-pass + 4x-oversampled limiter: catches inter-sample peaks and stops the AAC encoder
    # from overshooting on sharp crackles (YouTube re-encodes again, so we leave headroom)
    lim = 10 ** (ceiling_db / 20)
    return (f"lowpass=f=16000,aresample=192000,alimiter=limit={lim:.4f}:attack=1:release=80:level=false,"
            f"aresample={SR}")


def encode(x_iter, out, chain, bitrate="384k"):  # YouTube recommends 384 kbps stereo
    enc = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", str(SR), "-ac", "2", "-i", "-",
                            "-af", chain, "-c:a", "aac", "-b:a", bitrate, str(out)], stdin=subprocess.PIPE)
    for x in x_iter:
        enc.stdin.write(x.astype(np.float32).tobytes())
    enc.stdin.close()
    if enc.wait() != 0:
        sys.exit("audio encode failed")


def render_audio(m, workdir):
    total_s = m["duration_seconds"]
    mix = Mixer(m, total_s, m["audio"].get("seed", 11))
    target = m["audio"].get("target_lufs", -20)   # crackly beds (fire, thunder): -22 to -24 sounds better
    tp_max = m["audio"].get("true_peak_max", -1.5)
    # calibrate on a representative 2-minute window, measured AFTER limiter + AAC (what YouTube receives)
    n = min(120 * SR, mix.total)
    probe_x = mix.chunk(min(60 * SR, max(0, mix.total - n)), n)
    probe = workdir / "probe.m4a"
    encode([probe_x], probe, f"lowpass=f=16000")                 # loudness before any limiting
    raw_i, _ = measure(probe)
    gain_db, ceiling = target - raw_i, -2.0
    for _ in range(4):
        encode([probe_x * np.float32(10 ** (gain_db / 20))], probe, master_chain(ceiling))
        i, tp = measure(probe)
        print(f"  calibrate: gain {gain_db:+.1f} dB, ceiling {ceiling:.1f} dBFS -> {i:.1f} LUFS, {tp:.1f} dBTP")
        if tp <= tp_max:
            break
        ceiling -= tp - tp_max + 0.3
    if target - i > 2:
        print(f"  WARNING: limiter is removing {target - i:.1f} LU; this bed is very peaky. "
              f"Use a lower target_lufs (e.g. {round(i)}) for this sound profile.")
    step = 60 * SR
    g = np.float32(10 ** (gain_db / 20))
    audio = workdir / "audio.m4a"
    for attempt in range(3):   # the probe is only 2 minutes: check the whole file, fix its level and peaks
        encode((mix.chunk(s, min(step, mix.total - s)) * g for s in range(0, mix.total, step)), audio, master_chain(ceiling))
        i, tp = measure(audio)
        print(f"  full mix: {i:.1f} LUFS, {tp:.1f} dBTP (ceiling {ceiling:.1f})")
        off = target - i                 # long recordings drift: the 2-minute probe can miss by a few dB
        if tp <= tp_max and abs(off) <= 1.0:
            break
        if abs(off) > 1.0:
            gain_db += max(-6.0, min(6.0, off))
            g = np.float32(10 ** (gain_db / 20))
        if tp > tp_max:
            ceiling -= tp - tp_max + 0.3
    return audio


# ---------------------------------------------------------------- daytime mode
class StayAwake:
    """Keep Windows awake for the length of a render and lower the priority so the PC stays usable.
    FFmpeg child processes inherit BELOW_NORMAL priority. On other systems it only applies nice(10)."""
    ES_CONTINUOUS, ES_SYSTEM_REQUIRED, BELOW_NORMAL = 0x80000000, 0x00000001, 0x00004000

    def __init__(self, enabled=True):
        self.enabled = enabled

    def __enter__(self):
        if not self.enabled:
            return self
        if os.name == "nt":
            import ctypes
            k = ctypes.windll.kernel32
            k.SetPriorityClass(k.GetCurrentProcess(), self.BELOW_NORMAL)
            k.SetThreadExecutionState(self.ES_CONTINUOUS | self.ES_SYSTEM_REQUIRED)
            print("  daytime mode: sleep blocked until the render ends, priority below normal")
        else:
            try:
                os.nice(10)
            except OSError:
                pass
        return self

    def __exit__(self, *exc):
        if self.enabled and os.name == "nt":
            import ctypes
            ctypes.windll.kernel32.SetThreadExecutionState(self.ES_CONTINUOUS)  # normal sleep rules again
        return False


# ---------------------------------------------------------------- main
def main():
    m = json.loads(Path(sys.argv[1]).read_text())
    cv2.setNumThreads(int(m.get("cpu_threads", max(1, (os.cpu_count() or 4) - 2))))
    with StayAwake(m.get("stay_awake", True)):
        _render(m)


def _render(m):
    out = Path(m["out"]); out.parent.mkdir(parents=True, exist_ok=True)
    workdir = Path(m.get("workdir") or tempfile.mkdtemp(prefix="amb_")); workdir.mkdir(parents=True, exist_ok=True)
    print("1/4 rendering visual tile")
    tile = loop_tile(m, workdir) if m.get("loop_video") else render_tile(m, workdir)
    rate = tile.stat().st_size / m["tile_seconds"]                      # bytes per second of picture
    check_disk(out.parent, int(rate * m["duration_seconds"] * 1.15 + 0.05e9 * m["duration_seconds"] / 3600),
               "the final video")
    print("2/4 assembling long video"); video = assemble_video(m, tile, workdir)
    print("3/4 mixing audio"); audio = render_audio(m, workdir)
    print("4/4 muxing")
    run(["ffmpeg", "-v", "error", "-y", "-f", "concat", "-safe", "0", "-i", video, "-i", audio,
         "-map", "0:v", "-map", "1:a", "-c", "copy",
         "-t", str(m["duration_seconds"]), "-movflags", "+faststart", out])
    tile_copy = out.with_name(out.stem + "_tile.mp4")
    os.replace(tile, tile_copy)  # keep the tile: QC uses it for the seam check, re-renders reuse it
    preview = out.with_name(out.stem + "_preview.mp4")  # 3 x 20 s excerpts for the approval message
    T, D = m["tile_seconds"], m["duration_seconds"]
    picks = [10, D / 2, min(T, D) - 10]  # start, middle, and straddling the first tile seam
    # each piece is its own seeked input, scaled down first: a split of the full 4K stream would buffer minutes of
    # decoded frames between the pieces (tens of GB) and run the machine out of memory
    ins = []
    for s in picks:
        ins += ["-ss", f"{s:.3f}", "-t", "20", "-i", out]
    g = "".join(f"[{i}:v]scale=1280:-2,setpts=PTS-STARTPTS[v{i}];[{i}:a]asetpts=PTS-STARTPTS[a{i}];" for i in range(3))
    g += "[v0][a0][v1][a1][v2][a2]concat=n=3:v=1:a=1[v][a]"
    run(["ffmpeg", "-v", "error", "-y", *ins, "-filter_complex", g, "-map", "[v]", "-map", "[a]",
         "-c:v", "libx264", "-crf", "26", "-preset", "veryfast", "-c:a", "aac", preview])
    print(json.dumps({"video": str(out), "preview": str(preview), "tile": str(tile_copy),
                      "duration_s": ffprobe_duration(out)}))


if __name__ == "__main__":
    main()
