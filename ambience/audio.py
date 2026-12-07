"""Audio library: license ledger (data/audio_assets.csv in the vault), intake of new recordings, and picking
the beds and detail sounds for a video (layer templates from plan Section 8).

Getting sounds in: upload recordings to the vault release "audio-inbox" (drag files onto the release page on GitHub).
Name each file after what it is, e.g. fire.m4a, rain-window.m4a, pops.m4a, wind-cc0.flac. The daily job converts them,
checks them, and opens an issue where you reply /verify ... before any video may use them."""
import csv
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path

import numpy as np

from . import gh
from .common import DATA, TOOLS, VAULT, WORK, Stop, now, run

LEDGER = DATA / "audio_assets.csv"
FIELDS = ["asset_id", "file_name", "sha256", "role", "category", "source_type", "source_name", "source_url", "creator",
          "license", "license_url", "commercial_ok", "attribution_required", "attribution_text", "obtained_date",
          "proof_url", "duration_s", "sample_rate", "qc_status", "license_status", "verified_by", "notes"]
EVENT_CATS = {"pops", "logs", "clinks", "drips", "thunder", "creaks", "birds", "chirps", "door", "pages", "kettle"}

# profile -> beds (first one required) and detail events; levels relative to the main bed
PROFILES = {
    "fireplace": {"beds": [("fire", 0), ("room", -14)], "events": [("pops", 6, (-14, -8), 2), ("logs", 0.2, (-8, -4), 60)],
                  "target": -24, "words": ["crackling fire", "soft room tone"]},
    "rain": {"beds": [("rain", 0), ("rain-distant", -10)], "events": [("drips", 3, (-20, -16), 4)],
             "target": -21, "words": ["steady rain", "soft drips"]},
    "storm": {"beds": [("rain", 0), ("wind", -10)], "events": [("thunder", 0.25, (-6, -2), 90)],
              "target": -23, "words": ["rain", "wind", "distant thunder"]},
    "snowstorm": {"beds": [("wind", 0), ("snow", -8)], "events": [("creaks", 0.1, (-20, -16), 120)],
                  "target": -23, "words": ["blizzard wind", "snow on the glass"]},
    "tavern": {"beds": [("fire", 0), ("murmur", -8)], "events": [("clinks", 2, (-16, -12), 8)],
               "target": -21, "words": ["hearth fire", "a quiet room"]},
    # rooms with weather outside and a fire inside: both are real recordings, the weather leads
    "rain_fire": {"beds": [("rain", 0), ("fire", -7), ("room", -18)], "events": [("pops", 3, (-18, -12), 3)],
                  "target": -23, "words": ["rain on the window", "a crackling wood fire"]},
    "storm_fire": {"beds": [("storm", 0), ("fire", -8)], "events": [("thunder", 0.15, (-6, -2), 120)],
                   "target": -24, "words": ["rain", "wind", "distant thunder", "a crackling fire"]},
    "space": {"beds": [("engine", 0), ("brown", -5), ("room", -18)], "events": [],
              "target": -24, "words": ["deep engine hum", "soft brown noise"]},
    "snow_fire": {"beds": [("fire", 0), ("wind", -16), ("room", -16)], "events": [("pops", 5, (-14, -8), 2)],
                  "target": -23, "words": ["crackling fire", "soft winter wind"]},
}
PROCEDURAL = {"room", "wind", "rain-distant", "snow", "engine", "brown"}   # beds we can synthesize (no recording)
SYNTH_MAIN = {"engine", "brown"}     # a spaceship's hum and brown noise ARE synthetic sounds: fine as the main bed


# ---------------------------------------------------------------- ledger
def ledger() -> list[dict]:
    if not LEDGER.exists():
        return []
    with open(LEDGER, newline="") as f:
        return list(csv.DictReader(f))


def save_ledger(rows: list[dict]):
    LEDGER.parent.mkdir(parents=True, exist_ok=True)
    with open(LEDGER, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        for r in rows:
            w.writerow({k: r.get(k, "") for k in FIELDS})


def verify(asset_ids: list[str], who: str, source_url: str = "") -> list[str]:
    rows, done = ledger(), []
    for r in rows:
        if r["asset_id"] in asset_ids and r["license_status"] == "pending":
            if r["source_type"] == "cc0" and not (source_url or r["source_url"]):
                continue   # a CC0 file needs the page it came from
            r.update(license_status="verified", verified_by=who, source_url=source_url or r["source_url"])
            done.append(r["asset_id"])
    save_ledger(rows)
    return done


# ---------------------------------------------------------------- intake
def _duration(p: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                         capture_output=True, text=True).stdout.strip()
    return float(out or 0)


def _split_events(src: Path, stem: str, max_n=12) -> list[Path]:
    """A long recording of pops/clinks becomes up to 12 one-shots cut around its loudest moments."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(src), "-f", "f32le", "-ac", "1", "-ar", "48000", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, np.float32)
    env = np.convolve(np.abs(x), np.ones(480) / 480, mode="same")
    floor = 4 * float(np.median(env))
    hop = 4800                                    # look at 0.1 s blocks, loudest first
    blocks = env[: len(env) // hop * hop].reshape(-1, hop).max(axis=1)
    peaks = []
    for b in np.argsort(blocks)[::-1]:
        if len(peaks) >= max_n or blocks[b] < floor:
            break
        idx = int(b * hop + np.argmax(env[b * hop:(b + 1) * hop]))
        if all(abs(idx - p) > 48000 for p in peaks):
            peaks.append(idx)
    outs = []
    for k, p in enumerate(sorted(peaks)):
        start = max(0, p / 48000 - 0.15)
        o = src.parent / f"{stem}_{k + 1:02d}.flac"
        run(["ffmpeg", "-v", "error", "-y", "-ss", f"{start:.3f}", "-t", "1.6", "-i", src, "-ac", "2", "-ar", "48000",
             "-af", "afade=t=out:st=1.3:d=0.3", "-sample_fmt", "s32", o])
        outs.append(o)
    return outs


def _event_level(f: Path) -> str:
    """One-shots fail only when really clipped. A loud but clean pop is turned down to -3 dBFS instead of rejected."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(f), "-f", "f32le", "-ac", "2", "-ar", "48000", "-"],
                         capture_output=True).stdout
    x = np.frombuffer(raw, np.float32)
    if not len(x):
        return "FAIL"
    a = np.abs(x[: len(x) // 2 * 2]).reshape(-1, 2).max(axis=1)
    hot = a >= 0.999
    if int(np.sum(hot[2:] & hot[1:-1] & hot[:-2])) > 4:     # 3+ samples in a row at full scale = clipped
        return "FAIL"
    peak, target = float(a.max()), 10 ** (-3 / 20)
    if peak > target:
        tmp = f.with_name(f.stem + "_lvl.flac")
        run(["ffmpeg", "-v", "error", "-y", "-i", f, "-af", f"volume={target / peak:.4f}", "-sample_fmt", "s32", tmp])
        tmp.replace(f)
    return "PASS"


def intake() -> list[dict]:
    """Converts everything in the vault release audio-inbox into checked library assets (license pending)."""
    rows = ledger()
    added = []
    inbox = WORK / "inbox"
    # two ways in: the vault release audio-inbox, or files committed to the vault's inbox/ folder (big files)
    sources = [(a["name"], "release") for a in gh.assets("audio-inbox")]
    repo_inbox = VAULT / "inbox"
    if repo_inbox.is_dir():
        sources += [(p.name, "repo") for p in sorted(repo_inbox.iterdir())
                    if p.is_file() and p.suffix.lower() in (".wav", ".flac", ".m4a", ".mp3", ".ogg", ".aif", ".aiff")]
    for name, where in sources:
        stem = Path(name).stem.lower()
        side = {}
        if where == "repo" and (repo_inbox / f"{Path(name).stem}.json").exists():   # where it came from, for the ledger
            side = json.loads((repo_inbox / f"{Path(name).stem}.json").read_text())
        parts = re.split(r"[-_ ]+", stem)
        source = "cc0" if "cc0" in parts else "own"
        # a trailing number is just a second file of the same sound (wind-cc0-2.flac is still "wind")
        cat_parts = [p for p in parts if p not in ("cc0", "own", "bed", "event") and not p.isdigit()]
        category = "-".join(cat_parts) or "misc"
        role = "event" if (cat_parts and cat_parts[0] in EVENT_CATS) or "event" in parts else "bed"
        if where == "release":
            src = gh.download_asset("audio-inbox", name, inbox / name)
        else:
            inbox.mkdir(parents=True, exist_ok=True)
            src = inbox / name
            shutil.copy(repo_inbox / name, src)
        n = sum(1 for r in rows if r["category"] == category) + 1
        base = f"aud_{category.replace('-', '')}_{source}_{n:04d}"
        if role == "event" and _duration(src) > 8:
            files = _split_events(src, base)
        else:
            out = inbox / f"{base}.flac"
            run(["ffmpeg", "-v", "error", "-y", "-i", src, "-ac", "2", "-ar", "48000", "-af", "highpass=f=30",
                 "-sample_fmt", "s32", out])
            files = [out]
        for f in files:
            if role == "bed":   # length, clipping and loop checks only make sense for long beds
                qc = subprocess.run(["python", TOOLS / "qc_ambience.py", "--asset", f], capture_output=True, text=True)
                try:
                    qc_status = json.loads(qc.stdout)["status"]
                except Exception:
                    qc_status = "FAIL"
            else:
                qc_status = _event_level(f)
            sha = hashlib.sha256(f.read_bytes()).hexdigest()
            row = {"asset_id": f.stem, "file_name": f.name, "sha256": sha, "role": role, "category": category,
                   "source_type": source, "source_name": "Long Night Inn recording" if source == "own" else "",
                   "creator": "Long Night Inn" if source == "own" else "",
                   "license": "own recording" if source == "own" else "CC0 1.0",
                   "license_url": "" if source == "own" else "https://creativecommons.org/publicdomain/zero/1.0/",
                   "commercial_ok": "yes", "attribution_required": "no", "obtained_date": now().date().isoformat(),
                   "duration_s": f"{_duration(f):.1f}", "sample_rate": "48000", "qc_status": qc_status,
                   "license_status": "pending", "notes": f"from inbox file {name}"}
            for k in ("source_name", "source_url", "proof_url", "creator", "license", "license_url",
                      "attribution_required", "attribution_text", "notes"):
                if side.get(k):
                    row[k] = side[k]
            gh.upload_asset("audio-library", f)
            rows.append(row)
            added.append(row)
        if where == "release":
            gh.delete_asset("audio-inbox", name)
        else:                                   # processed: remove from the vault inbox (the commit records it)
            (repo_inbox / name).unlink()
            (repo_inbox / f"{Path(name).stem}.json").unlink(missing_ok=True)
    save_ledger(rows)
    return added


# ---------------------------------------------------------------- choosing sound for a video
def _procedural(category: str, seconds: int, out: Path) -> Path:
    """Wind, room tone, distant rain or snow hiss: filtered noise with slow movement (never a pure tone)."""
    rng = np.random.default_rng(abs(hash(category)) % 2**32)
    sr, n = 48000, seconds * 48000
    lp = {"room": 0.0015, "wind": 0.004, "rain-distant": 0.06, "snow": 0.12, "engine": 0.0009, "brown": 0.02}[category]
    from scipy.signal import lfilter
    chans = []
    for _ in range(2):
        noise = rng.normal(0, 1, n).astype(np.float32)
        y = lfilter([lp], [1, -(1 - lp)], noise).astype(np.float32)   # one-pole low-pass
        t = np.arange(n) / sr
        depth = 0.12 if category in SYNTH_MAIN else 0.35               # a ship's hum barely breathes
        mod = (1 - depth) + depth * np.sin(2 * np.pi * rng.uniform(0.01, 0.04) * t + rng.uniform(0, 6))
        y = y * mod
        chans.append(y / (np.abs(y).max() + 1e-9) * 0.5)
    st = np.stack(chans, 1).astype(np.float32)
    raw = out.with_suffix(".f32")
    st.tofile(raw)
    run(["ffmpeg", "-v", "error", "-y", "-f", "f32le", "-ar", "48000", "-ac", "2", "-i", raw, out])
    raw.unlink()
    return out


def choose(profile: str, lib_dir: Path, seed: int) -> tuple[dict, list[dict]]:
    """Returns (manifest audio block, ledger rows used). Raises Stop when the main bed has no verified recording."""
    p = PROFILES[profile]
    rows = [r for r in ledger() if r["license_status"] == "verified" and r["qc_status"] != "FAIL"]
    rng = np.random.default_rng(seed)
    beds, used = [], []
    for i, (cat, gain) in enumerate(p["beds"]):
        cands = [r for r in rows if r["role"] == "bed" and r["category"] == cat]
        if not cands:
            if i == 0 and cat not in SYNTH_MAIN:
                raise Stop(f"No verified **{cat}** recording yet. Upload one to the vault's audio-inbox release "
                           f"(e.g. `{cat}.m4a`, 3-10 minutes), then reply `/verify` on the audio issue.")
            if cat in PROCEDURAL:
                f = _procedural(cat, 600, lib_dir / f"proc_{cat}.flac")
                beds.append({"file": str(f), "gain_db": gain, "crossfade_s": 5, "segment_s": [20, 60]})
            continue
        r = cands[rng.integers(len(cands))]
        f = gh.download_asset("audio-library", r["file_name"], lib_dir / r["file_name"])
        beds.append({"file": str(f), "gain_db": gain, "crossfade_s": 4, "segment_s": [20, 60]})
        used.append(r)
    events = []
    for cat, per_min, gains, gap in p["events"]:
        cands = [r for r in rows if r["role"] == "event" and r["category"] == cat]
        if len(cands) < 4:          # fewer than 4 files and the ear starts to recognize them
            continue
        files = [str(gh.download_asset("audio-library", r["file_name"], lib_dir / r["file_name"])) for r in cands[:12]]
        events.append({"files": files, "per_minute": per_min, "gain_db": list(gains), "pan": [-0.4, 0.4], "min_gap_s": gap})
        used += cands[:12]
    block = {"beds": beds, "events": events, "target_lufs": p["target"], "true_peak_max": -1.5, "seed": seed}
    return block, used
