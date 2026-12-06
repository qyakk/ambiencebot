#!/usr/bin/env python3
"""
qc_ambience.py - automated quality checks for one ambience render, run before the approval message.

  python qc_ambience.py --manifest m.json --video out.mp4 --tile out_tile.mp4 \
                        [--metadata meta.json] [--thumb thumb.jpg] [--published-hashes hashes.json]
  python qc_ambience.py --asset bed.wav --crossfade 4      # ingest check for one audio bed

Writes a JSON report to stdout. Exit code 1 if any check FAILs (the pipeline then stops and alerts you),
0 if everything passes or only WARNs (warnings are listed in the approval message).
"""
import argparse, json, math, re, subprocess, sys
from pathlib import Path

import numpy as np

SR = 48000
results = []


def add(name, status, detail):
    results.append({"check": name, "status": status, "detail": detail})


def probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", str(path)],
                         capture_output=True, text=True, check=True)
    return json.loads(out.stdout)


def gray_frames(path, w=160, h=90, ss=None, t=None, last=False):
    cmd = ["ffmpeg", "-v", "error"]
    if last:
        cmd += ["-sseof", "-1"]
    if ss is not None:
        cmd += ["-ss", str(ss)]
    cmd += ["-i", str(path)]
    if t is not None:
        cmd += ["-t", str(t)]
    cmd += ["-vf", f"scale={w}:{h},format=gray", "-f", "rawvideo", "-"]
    raw = subprocess.run(cmd, capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.uint8).reshape(-1, h, w).astype(np.float32)


def audio_window(path, ss, t):
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", str(ss), "-i", str(path), "-t", str(t), "-vn",
                          "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"], capture_output=True, check=True).stdout
    return np.frombuffer(raw, np.float32).reshape(-1, 2)


def loudness(path, ss, t):
    # start decoding 2 s early and drop those seconds: an AAC decoder started mid-stream adds a false spike
    pre = min(2.0, float(ss))
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", str(ss - pre), "-i", str(path), "-t", str(t + pre),
                        "-vn", "-af", f"atrim=start={pre},asetpts=PTS-STARTPTS,ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True)
    txt = r.stderr[r.stderr.rfind("Summary:"):]
    i = float(re.search(r"I:\s+(-?[\d.]+) LUFS", txt).group(1))
    tp = float(re.search(r"Peak:\s+(-?[\d.]+|-inf) dBFS", txt).group(1))
    return i, tp


# ------------------------------------------------------------------ video checks
def check_format(m, info):
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    a = [s for s in info["streams"] if s["codec_type"] == "audio"]
    dur = float(info["format"]["duration"])
    ok_res = (v["width"], v["height"]) == (m["width"], m["height"])
    add("resolution", "PASS" if ok_res else "FAIL", f'{v["width"]}x{v["height"]} (want {m["width"]}x{m["height"]})')
    ar = v["width"] / v["height"]
    add("aspect_ratio", "PASS" if abs(ar - 16 / 9) < 0.01 else "FAIL", f"{ar:.3f}")
    add("min_resolution", "PASS" if v["height"] >= 1080 else "FAIL", f'{v["height"]}p')
    add("duration", "PASS" if abs(dur - m["duration_seconds"]) <= 2 else "FAIL",
        f'{dur:.1f}s (want {m["duration_seconds"]}s)')
    add("video_codec", "PASS" if v["codec_name"] == "h264" else "WARN", v["codec_name"])
    if not a:
        add("audio_stream", "FAIL", "no audio stream")
    else:
        a = a[0]
        ok = a["codec_name"] == "aac" and int(a["sample_rate"]) == SR and a["channels"] == 2
        add("audio_stream", "PASS" if ok else "WARN", f'{a["codec_name"]} {a["sample_rate"]} Hz {a["channels"]} ch')
    size_gb = int(info["format"]["size"]) / 1e9
    add("file_size", "PASS" if size_gb < 250 else "FAIL", f"{size_gb:.2f} GB (YouTube max 256 GB)")
    add("max_length", "PASS" if dur <= 12 * 3600 else "FAIL", "YouTube max 12 h")


def check_tile(tile, fps):
    f = gray_frames(tile)
    diffs = np.abs(np.diff(f, axis=0)).mean(axis=(1, 2))           # normal frame-to-frame change
    seam = np.abs(f[0] - f[-1]).mean()                              # the jump when the tile repeats
    typical = float(np.median(diffs))
    # compare with the 99th-percentile change: keyframe boundaries jump a little in every encode,
    # so a seam that is no bigger than those is invisible
    ref = float(np.percentile(diffs, 99))
    ratio = seam / max(ref, 1e-3)
    add("loop_seam", "PASS" if ratio <= 1.5 else ("WARN" if ratio <= 3 else "FAIL"),
        f"seam jump {seam:.2f} vs 99th-pct frame change {ref:.2f} (ratio {ratio:.2f}, want <= 1.5)")
    mad = float(np.median(np.abs(diffs - typical))) + 1e-3
    spikes = int(np.sum(diffs > typical + 12 * mad + 2))
    add("glitch_spikes", "PASS" if spikes == 0 else "FAIL", f"{spikes} sudden frame jumps (warping/glitch candidates)")
    lum = f.mean(axis=(1, 2))
    # flicker: strong brightness oscillation at >3 Hz is uncomfortable; firelight should stay gentle
    spec = np.abs(np.fft.rfft(lum - lum.mean()))
    freqs = np.fft.rfftfreq(len(lum), 1 / fps)
    hf = spec[freqs > 3].sum() / max(spec.sum(), 1e-6)
    swing = float(lum.max() - lum.min())
    add("flicker", "PASS" if swing < 25 and hf < 0.5 else "WARN",
        f"brightness swing {swing:.1f}/255, high-frequency share {hf:.2f}")
    black = float((lum < 8).mean())
    add("black_frames", "PASS" if black == 0 else "FAIL", f"{black * 100:.1f}% of tile frames near-black")


# ------------------------------------------------------------------ audio checks
def check_audio(m, video, dur):
    target = m["audio"].get("target_lufs", -20)
    wins = [(60, 180), (dur / 2, 180), (max(0, dur - 300), 180)]
    for name, (ss, t) in zip(["start", "middle", "end"], wins):
        i, tp = loudness(video, ss, t)
        add(f"loudness_{name}", "PASS" if abs(i - target) <= 1.5 else "WARN", f"{i:.1f} LUFS (target {target})")
        add(f"true_peak_{name}", "PASS" if tp <= -1.0 else "FAIL", f"{tp:.1f} dBTP (max -1.0)")
    x = audio_window(video, 60, 600)
    clipped = int(np.sum(np.abs(x) >= 0.999))
    add("clipping", "PASS" if clipped == 0 else "FAIL", f"{clipped} clipped samples in a 10-min window")
    # silence / dropouts: 1-second RMS blocks far below the median
    blocks = x[: len(x) // SR * SR].reshape(-1, SR, 2)
    rms = np.sqrt((blocks ** 2).mean(axis=(1, 2))) + 1e-9
    db = 20 * np.log10(rms)
    mid = db[5:-10] if len(db) > 30 else db         # the first and last seconds are the intended fade in/out
    drop = int(np.sum(mid < np.median(db) - 25))
    add("dropouts", "PASS" if drop == 0 else "FAIL", f"{drop} one-second blocks 25 dB below the median")
    # repetition: autocorrelation of the 10 Hz loudness envelope AFTER removing slow drift (3 s moving
    # average). Identical audio repeating at lag L gives a sharp peak near 1.0 at L; natural sound stays low.
    env = np.sqrt((x[: len(x) // 4800 * 4800].reshape(-1, 4800, 2) ** 2).mean(axis=(1, 2)))
    env = np.log(env + 1e-6)
    env = env - np.convolve(env, np.ones(30) / 30, "same")
    env = (env - env.mean()) / (env.std() + 1e-9)
    ac = np.correlate(env, env, "full")[len(env) - 1:] / len(env)
    lags = np.arange(len(ac)) / 10.0
    band = (lags >= 3) & (lags <= 300)
    peak = float(ac[band].max()); at = float(lags[band][ac[band].argmax()])
    add("audible_repetition", "PASS" if peak < 0.35 else ("WARN" if peak < 0.6 else "FAIL"),
        f"strongest repeat {peak:.2f} at {at:.0f}s (identical loop ~1.0, natural ambience < 0.3)")


def check_asset(path, xfade):
    """Ingest check for one ambience bed: length, clipping, and click at the loop point."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", path, "-f", "f32le", "-ac", "2", "-ar", str(SR), "-"],
                         capture_output=True, check=True).stdout
    x = np.frombuffer(raw, np.float32).reshape(-1, 2)
    n = int(xfade * SR)
    add("asset_length", "PASS" if len(x) >= 180 * SR else "WARN",
        f"{len(x) / SR:.0f}s (beds under 3 min repeat audibly; layer two or record longer)")
    add("asset_clipping", "PASS" if np.sum(np.abs(x) >= 0.999) == 0 else "FAIL", "full-scale samples")
    t = np.linspace(0, math.pi / 2, n, dtype=np.float32)[:, None]
    loop = x[: len(x) - n].copy()
    loop[:n] = x[:n] * np.sin(t) + x[len(x) - n:] * np.cos(t)
    d = np.abs(np.diff(loop, axis=0)).max(axis=1)
    jump = float(np.abs(loop[0] - loop[-1]).max())
    typical = float(np.percentile(d, 99.9))
    add("asset_loop_click", "PASS" if jump <= typical else "FAIL", f"wrap jump {jump:.4f} vs 99.9th pct step {typical:.4f}")


# ------------------------------------------------------------------ metadata, thumbnail, still
BANNED = [r"\breal (4k )?footage\b", r"\bfilmed\b", r"\bshot on\b", r"\brecorded (on location|live)\b",
          r"\bnot ai\b", r"\b100% real\b", r"\bguaranteed\b", r"\bcures?\b", r"\bheals?\b", r"\binsomnia treatment\b"]


def check_metadata(meta, m):
    t, d, tags = meta.get("title", ""), meta.get("description", ""), meta.get("tags", [])
    add("title_length", "PASS" if 0 < len(t) <= 100 else "FAIL", f"{len(t)} chars (max 100)")
    caps = [w for w in re.findall(r"[A-Z]{4,}", t) if w not in ("ASMR",)]
    add("title_caps", "PASS" if not caps else "WARN", f"shouting words: {caps}")
    add("desc_length", "PASS" if 200 <= len(d) <= 5000 else "WARN", f"{len(d)} chars")
    add("tags_length", "PASS" if len(",".join(tags)) <= 500 else "FAIL", f"{len(','.join(tags))} chars (max 500)")
    hits = [p for p in BANNED if re.search(p, (t + " " + d).lower())]
    add("false_claims", "PASS" if not hits else "FAIL", f"banned phrases: {hits}")
    if m.get("ai_generated", True):
        add("ai_disclosure_flag", "PASS" if meta.get("contains_synthetic_media") is True else "FAIL",
            "realistic AI visuals must be disclosed")
        add("ai_note_in_description", "PASS" if re.search(r"\bai\b|generated", d.lower()) else "WARN",
            "description should say how the scene was made")
    stamps = re.findall(r"^(\d{1,2}:\d{2}(?::\d{2})?)\s", d, re.M)
    if stamps:
        secs = [sum(int(p) * 60 ** i for i, p in enumerate(reversed(s.split(":")))) for s in stamps]
        ok = secs[0] == 0 and len(secs) >= 3 and all(b - a >= 10 for a, b in zip(secs, secs[1:]))
        add("chapters", "PASS" if ok else "FAIL", f"{len(secs)} chapters, first at {stamps[0]}")
    for asset in m.get("audio_ledger", []):  # every CC-BY asset must be credited in the description
        if asset.get("attribution_required"):
            add(f"credit_{asset['asset_id']}", "PASS" if asset["attribution_text"] in d else "FAIL",
                asset["attribution_text"])


def check_thumb(path):
    from PIL import Image
    im = Image.open(path)
    size_mb = Path(path).stat().st_size / 1e6
    add("thumb_size", "PASS" if im.size == (1280, 720) else "FAIL", f"{im.size} (want 1280x720)")
    add("thumb_bytes", "PASS" if size_mb < 2 else "FAIL", f"{size_mb:.2f} MB (max 2 MB)")
    g = np.asarray(im.convert("L"), np.float32)
    add("thumb_contrast", "PASS" if g.std() > 35 else "WARN", f"luma std {g.std():.0f} (low = muddy on small screens)")


def dhash(path, n=16):
    from PIL import Image
    g = np.asarray(Image.open(path).convert("L").resize((n + 1, n)), np.float32)
    return (g[:, 1:] > g[:, :-1]).flatten()


def check_still(path, published):
    h = dhash(path)
    if published:
        dist = min(int(np.sum(h != np.array(p, bool))) for p in published.values())
        add("still_uniqueness", "PASS" if dist >= 40 else "FAIL", f"min Hamming distance {dist}/256 to published stills (want >= 40)")
    try:
        import pytesseract
        from PIL import Image
        # only confident, word-shaped finds count: rain streaks, bark and needles read as low-confidence garbage
        d = pytesseract.image_to_data(Image.open(path), output_type=pytesseract.Output.DICT)
        words = [w for w, c in zip(d["text"], d["conf"]) if float(c) >= 75 and re.fullmatch(r"[A-Za-z]{3,}|\d{3,}", w.strip())]
        real = len(words) >= 2 or any(len(w) >= 5 for w in words)
        add("still_text_watermark", "FAIL" if real else "PASS", f"OCR words: {words[:8]}" if words else "no text")
    except ImportError:
        add("still_text_watermark", "WARN", "pytesseract not installed; check by eye")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manifest"); ap.add_argument("--video"); ap.add_argument("--tile")
    ap.add_argument("--metadata"); ap.add_argument("--thumb"); ap.add_argument("--published-hashes")
    ap.add_argument("--asset"); ap.add_argument("--crossfade", type=float, default=4)
    a = ap.parse_args()
    if a.asset:
        check_asset(a.asset, a.crossfade)
    else:
        m = json.loads(Path(a.manifest).read_text())
        info = probe(a.video)
        check_format(m, info)
        check_tile(a.tile, m["fps"])
        check_audio(m, a.video, float(info["format"]["duration"]))
        if a.metadata:
            check_metadata(json.loads(Path(a.metadata).read_text()), m)
        if a.thumb:
            check_thumb(a.thumb)
        pub = json.loads(Path(a.published_hashes).read_text()) if a.published_hashes else {}
        check_still(m["image"], pub)
    status = "FAIL" if any(r["status"] == "FAIL" for r in results) else (
        "WARN" if any(r["status"] == "WARN" for r in results) else "PASS")
    print(json.dumps({"status": status, "checks": results}, indent=2))
    sys.exit(1 if status == "FAIL" else 0)


if __name__ == "__main__":
    main()
