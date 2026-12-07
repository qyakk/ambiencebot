"""The pipeline: weekly ideas -> /go -> produce one video -> private upload -> review issue -> /approve schedules it."""
import datetime as dt
import json
import random
import subprocess
import sys
from pathlib import Path
from zoneinfo import ZoneInfo

from . import audio, gh, images, llm, metadata, notify, scenes, thumbs, youtube
from .common import DATA, TOOLS, VAULT, WORK, Stop, iso, load, log, now, project_dir, projects, run, save, save_projects, settings

sys.path.insert(0, str(TOOLS))
COMMANDS = """**Reply with one of these:**
- `/approve` schedules it for the next free slot ({slot} ET)
- `/approve 2026-12-16 19:30` schedules it for that time (ET)
- `/title 2` or `/thumb 3` switches to another option
- `/redo still`, `/redo audio`, `/redo title` or `/redo thumbnail` makes that part again
- `/translate` makes the title and description in other languages again
- `/reject` deletes the private video"""


# ---------------------------------------------------------------- scheduling
def _ts(s: str) -> dt.datetime:
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def next_slot(ps: dict) -> dt.datetime:
    s = settings()
    tz = ZoneInfo(s["tz"])
    taken = {p.get("publish_at") for p in ps.values()}
    start = now().astimezone(tz) + dt.timedelta(days=s["lead_days_min"])
    for day in range(60):
        d = (start + dt.timedelta(days=day)).date()
        for slot in s["publish_slots"]:
            dow, hm = slot.split()
            if d.strftime("%a") != dow:
                continue
            h, m = map(int, hm.split(":"))
            t = dt.datetime.combine(d, dt.time(h, m), tz)
            if t > start and iso(t) not in taken:
                return t
    raise RuntimeError("no free slot in the next 60 days")


# ---------------------------------------------------------------- ideas
def ideas():
    s = settings()
    old = load("ideas.json", {})
    if old.get("issue") and old.get("state") == "open":
        gh.close(old["issue"], "A new batch is up, so this one is closed.")
    ps = projects()
    tz = ZoneInfo(s["tz"])
    month = now().astimezone(tz).month
    cutoff = now() - dt.timedelta(days=s["concept_cooldown_days"])
    busy = {p["concept"] for p in ps.values() if _ts(p["created"]) > cutoff} | {q["concept"] for q in load("queue.json", [])}
    pool = [c for c in scenes.CONCEPTS if c["code"] not in busy and month in c.get("months", range(1, 13))]
    if len(pool) < 3:   # everything used recently: allow new versions of older rooms
        pool = [c for c in scenes.CONCEPTS if month in c.get("months", range(1, 13))]
    rng = random.Random(now().strftime("%Y-%W"))
    rng.shuffle(pool)
    pool.sort(key=lambda c: 0 if len(c.get("months", range(12))) <= 4 else 1)   # in-season rooms first
    avoid = [p["axes"] for p in ps.values()]
    items = []
    for i, c in enumerate(pool[: s["ideas_per_batch"]], 1):
        ax = scenes.pick_axes(c, rng, avoid, s["min_axis_difference"])
        avoid.append(ax)
        items.append({"n": i, "concept": c["code"], "axes": ax, "length_h": s["video"]["length_h"]})
    lines = [f"{len(items)} rooms for the coming weeks. Pick the ones to make; they render one at a time and each comes "
             f"back to you as a private video before anything is scheduled.\n"]
    for it in items:
        c = scenes.concept(it["concept"])
        a = it["axes"]
        lines.append(f"{it['n']}. **{c['place']}** ({c['code']}, {c['pillar']}): {a['weather']}, {a['time']}, "
                     f"{a['camera']}, {a['palette']} · {it['length_h']} h")
    lines.append("\n**Reply** `/go 1 3 5` to make those, or `/go all`.")
    n = gh.issue(f"Ideas for the week of {now().astimezone(tz):%b %d}", "\n".join(lines), labels=["ideas"])
    save("ideas.json", {"issue": n, "state": "open", "items": items, "created": iso(now())})
    notify.ping("New ideas to pick", "Reply /go with the numbers you want.", f"https://github.com/{s['public_repo']}/issues/{n}")


def go(issue: int, args: list[str]):
    b = load("ideas.json", {})
    if b.get("issue") != issue:
        gh.comment(issue, "That isn't the current ideas batch.")
        return
    nums = {it["n"] for it in b["items"]} if (not args or args[0] == "all") else {int(a) for a in args if a.isdigit()}
    q = load("queue.json", [])
    picked = [it for it in b["items"] if it["n"] in nums]
    q += [{"concept": it["concept"], "axes": it["axes"], "length_h": it["length_h"]} for it in picked]
    save("queue.json", q)
    b["state"] = "closed"
    save("ideas.json", b)
    if youtube.logged_in():
        gh.close(issue, f"Queued {len(picked)} video(s). The first one starts rendering now; you'll get a review issue for each.")
    else:
        gh.close(issue, f"Queued {len(picked)} video(s). They start as soon as the **YouTube login** workflow has run "
                        "(nothing renders before then, so no time is wasted on a video that can't be uploaded).")
    gh.dispatch("produce.yml")


# ---------------------------------------------------------------- one video
def _pick_still(cands: list[Path]) -> int:
    from PIL import Image
    import io
    jpgs = []
    for p in cands:
        im = Image.open(p).convert("RGB")
        im.thumbnail((768, 432))
        b = io.BytesIO()
        im.save(b, "JPEG", quality=80)
        jpgs.append(b.getvalue())
    out = llm.chat("These are candidate stills for a calm ambience video (numbered in order, starting at 1). Pick the best "
                   "one: photorealistic, no text or letters, no people or hands, no warped lines or melted objects, a clear "
                   'calm composition. Return JSON {"best": n, "reason": "..."}', images=jpgs, temperature=0.2)
    try:
        return max(0, min(len(cands) - 1, int(out["best"]) - 1))
    except Exception:
        return 0


def _zones(still: Path, effect: str) -> dict:
    from PIL import Image
    import io
    im = Image.open(still).convert("RGB")
    im.thumbnail((1024, 576))
    b = io.BytesIO()
    im.save(b, "JPEG", quality=85)
    out = llm.chat("Find these regions in the image and give each as [x0, y0, x1, y1] fractions of width and height "
                   "(0 = left/top, 1 = right/bottom), or null if absent: fire (the flames only), window (the glass you can "
                   'see outside through), candle (the flame). Return JSON {"fire": ..., "window": ..., "candle": ...}',
                   images=[b.getvalue()], temperature=0.1) or {}
    ok = lambda v: isinstance(v, list) and len(v) == 4 and all(isinstance(x, (int, float)) for x in v) and v[2] > v[0] and v[3] > v[1]
    z = {k: [max(0.0, min(1.0, float(x))) for x in v] for k, v in out.items() if k in ("fire", "window", "candle") and ok(v)}
    if not z.get("fire") and effect == "embers":
        z["fire"] = [0.38, 0.55, 0.62, 0.85]
    return z


def _manifest(p: dict, c: dict, still: Path, w: Path, audio_block: dict, used: list[dict], loop: Path | None = None) -> dict:
    s = settings()
    if loop:   # the clip already moves (fire, candles, lights): no fake flicker, particles or zoom on top
        v = s["video"]
        return {"project_id": p["id"], "width": v["width"], "height": v["height"], "fps": v["fps"],
                "tile_seconds": v["tile_seconds"], "duration_seconds": p["length_s"], "image": str(still),
                "loop_video": str(loop), "audio": audio_block,
                # a fire composite already loops seamlessly; a downloaded clip gets its end blended into its start
                "loop_xfade_s": 0.0 if p.get("fire_fit") else 0.6,
                "audio_ledger": [{"asset_id": r["asset_id"], "attribution_required": r.get("attribution_required") == "yes",
                                  "attribution_text": r.get("attribution_text", "")} for r in used],
                "ai_generated": True, "fade_in_s": 4, "fade_out_s": 8, "encoder": v["encoder"], "crf": v["crf"],
                "x264_preset": v["x264_preset"], "workdir": str(w), "out": str(w / f"{p['id']}.mp4")}
    z = p.get("zones", {})
    eff = c["effect"]
    if eff == "embers":
        f = z["fire"]
        parts = {"type": "embers", "count": 90, "color": [255, 150, 60],
                 "area": [f[0], max(0.0, f[1] - 0.3), f[2], f[3]]}
    elif eff in ("snow", "rain"):
        area = z.get("window") or [0, 0, 1, 1]
        parts = {"type": eff, "count": 220 if eff == "snow" else 260,
                 "color": [235, 240, 250] if eff == "snow" else [200, 210, 230], "area": area}
    else:
        parts = {"type": "dust", "count": 60, "color": [255, 230, 180], "area": [0.1, 0.1, 0.9, 0.9]}
    parts["seed"] = p["seed"]
    src = z.get("fire") or z.get("candle")
    flick = {"amount": 0.0}
    if src:
        cx, cy = (src[0] + src[2]) / 2, (src[1] + src[3]) / 2
        r = max(0.25, min(0.6, 1.8 * max(src[2] - src[0], src[3] - src[1])))
        flick = {"amount": 0.05 if z.get("fire") else 0.03, "center": [cx, cy], "radius": r, "hz": [0.3, 3.0],
                 "seed": p["seed"] % 997}
    v = s["video"]
    return {"project_id": p["id"], "width": v["width"], "height": v["height"], "fps": v["fps"],
            "tile_seconds": v["tile_seconds"], "duration_seconds": p["length_s"], "image": str(still),
            "motion": {"zoom_amp": 0.025, "drift_px": 8, "parallax_px": 0, "cycles": 1},
            "flicker": flick, "particles": parts, "audio": audio_block,
            "audio_ledger": [{"asset_id": r["asset_id"], "attribution_required": r.get("attribution_required") == "yes",
                              "attribution_text": r.get("attribution_text", "")} for r in used],
            "ai_generated": True, "fade_in_s": 4, "fade_out_s": 8, "encoder": v["encoder"], "crf": v["crf"],
            "x264_preset": v["x264_preset"], "workdir": str(w), "out": str(w / f"{p['id']}.mp4")}


def _localize(meta: dict, meta_f: Path, force: bool = False) -> int:
    """Translate the title and description (kept in meta.json, so it happens once per title). Returns the count."""
    langs = settings().get("languages") or []
    if not langs:
        return 0
    if force or meta.get("loc_for") != meta["title"] or not meta.get("localizations"):
        ok = youtube.languages()
        want = [next((a for a in alt.split("|") if a in ok), None) for alt in langs]
        want = [w for w in want if w]
        meta["localizations"] = metadata.translate(meta["title"], meta["description"], want)
        meta["loc_for"] = meta["title"]
        meta_f.write_text(json.dumps(meta, indent=1))
        log.info("Translated the title and description into %d languages", len(meta["localizations"]))
    return len(meta["localizations"])


def _localize_quietly(vid: str, meta: dict, meta_f: Path):
    try:
        if _localize(meta, meta_f):
            youtube.update_meta(vid, meta)
    except Exception as ex:                     # translations are a bonus: never lose a video over them
        log.warning("Translations not added: %s", ex)


def _review_body(p: dict, meta: dict, qc: dict, thumb_urls: list[str], ps: dict) -> str:
    warns = [f"- {r['check']}: {r['detail']}" for r in qc.get("checks", []) if r["status"] != "PASS"]
    tsel, msel = p.get("thumb_choice", 1), meta["title"]
    out = [f"## {meta['title']}",
           f"**Private on YouTube:** https://youtu.be/{p['video_id']} (only you can watch it, signed in to the channel)",
           f"**QC:** {qc.get('status', '?')}" + ("\n" + "\n".join(warns) if warns else ""),
           f"**Languages:** English + {len(meta.get('localizations') or {})} translations of the title and description "
           "(YouTube shows each viewer their own language)", "",
           "### Thumbnails (in use: " + str(tsel) + ")", " ".join(f"**{i}** ![]({u})" for i, u in enumerate(thumb_urls, 1)),
           "", "### Titles"]
    out += [f"{i}. {t}" + (" (in use)" if t == msel else "") for i, t in enumerate(meta["title_options"], 1)]
    out += ["", "### Description", "```", meta["description"], "```", "", COMMANDS.format(slot=f"{next_slot(ps):%a %b %d, %H:%M}")]
    return "\n".join(out)


def produce(pid: str | None = None, redo: str | None = None):
    s = settings()
    ps = projects()
    if not youtube.logged_in():
        # Don't spend an hour rendering a video that can't be uploaded: it waits in the queue instead.
        log.warning("No YouTube login yet: videos wait in the queue until the 'YouTube login' workflow has run")
        if pid and pid in ps:
            _tell(ps[pid], "Waiting for the YouTube login. Run the **YouTube login** workflow, then send the same reply again.")
        return
    if pid and redo == "translate":           # one id or several, comma-separated; no rendering
        for one in [x.strip() for x in pid.split(",") if x.strip()]:
            p, d = ps[one], project_dir(one)
            meta = json.loads((d / "meta.json").read_text())
            n = _localize(meta, d / "meta.json", force=True)
            youtube.update_meta(p["video_id"], meta)
            log.info("%s: title and description in English + %d languages", one, n)
        return
    if pid is None:
        if any(p["status"] == "PRODUCING" for p in ps.values()):
            log.info("Another video is still producing")
            return
        if sum(p["status"] == "REVIEW" for p in ps.values()) >= s["max_review_open"]:
            log.info("%d videos already wait for review: not starting another", s["max_review_open"])
            return
        q = load("queue.json", [])
        if not q:
            log.info("Queue is empty")
            return
        item = q.pop(0)
        save("queue.json", q)
        n = sum(p["concept"] == item["concept"] for p in ps.values()) + 1
        pid = f"{now():%Y%m%d}-{item['concept'].replace('-', '')}-v{n:02d}"
        ps[pid] = {"id": pid, "concept": item["concept"], "axes": item["axes"], "length_s": int(item["length_h"] * 3600),
                   "status": "PRODUCING", "created": iso(now()), "issue": None, "video_id": None,
                   "seed": random.randrange(1, 10**6)}
        for k in ("still", "loop", "fire_fit"):  # a picked picture and its animation (a clip, or a fire/weather fit)
            if item.get(k):
                ps[pid][k] = item[k]
    p = ps[pid]
    p["status"], p["error"] = "PRODUCING", None
    save_projects(ps)
    try:
        _make(p, redo, ps)
    except (Stop, SystemExit) as ex:
        p["status"], p["error"] = "BLOCKED", str(ex)
        _tell(p, f"**This video is on hold.** {ex}")
    except BaseException as ex:      # includes a cancelled run, so a project is never left stuck as PRODUCING
        p["status"], p["error"] = "FAILED", (str(ex) or type(ex).__name__)[:500]
        _tell(p, f"**Something broke while making this video:** `{str(ex)[:300]}`\nReply `/redo` to try again.")
        raise
    finally:
        save_projects(ps)
    if load("queue.json", []):
        gh.dispatch("produce.yml")              # the next queued video starts right away (runs never overlap)


def _tell(p: dict, text: str):
    c = scenes.concept(p["concept"])
    if p.get("issue"):
        gh.comment(p["issue"], text)
    else:
        p["issue"] = gh.issue(f"{c['place']} ({p['id']})", text, labels=["video"])
    notify.ping(f"Long Night Inn: {c['place']}", text[:200], f"https://github.com/{settings()['public_repo']}/issues/{p['issue']}")


def _make(p: dict, redo: str | None, ps: dict):
    c = scenes.concept(p["concept"])
    d, w = project_dir(p["id"]), WORK / p["id"]
    w.mkdir(parents=True, exist_ok=True)
    brief_f = d / "brief.json"
    if not brief_f.exists():
        brief_f.write_text(json.dumps({"project_id": p["id"], "concept": c["code"], "place": c["place"],
                                       "pillar": c["pillar"], "story": metadata.story(c, p["axes"]), "axes": p["axes"],
                                       "sound": c["sound"], "prompt": scenes.prompt(c, p["axes"])}, indent=1))
    brief = json.loads(brief_f.read_text())
    still = w / f"{p['id']}_still.png"
    if redo in ("still", "all") or not p.get("still"):
        cands = []
        for i in range(settings()["images"]["candidates"]):
            raw = images.generate(brief["prompt"], w / f"cand{i + 1}.png")
            if raw:
                cands.append(images.to_4k(raw, w / f"cand{i + 1}_4k.png"))
        if not cands:
            raise RuntimeError("the image API returned no stills")
        cands[_pick_still(cands)].rename(still)
        gh.upload_asset("stills", still)
        p["still"], p["zones"] = still.name, _zones(still, c["effect"])
    elif not still.exists():
        gh.download_asset("stills", p["still"], still)
    if settings()["video"]["width"] >= 3840 and not p.get("still_ai"):
        images.to_4k(still, still)           # pictures picked before the AI upscaler existed get real 4K detail
        if not images.LAST_AI:
            raise Stop("The 4K upscaler didn't load on the runner, so the picture would only be stretched. "
                       "Nothing was rendered; reply `/redo` once it's fixed.")
        p["still_ai"] = True
    fit = p.get("fire_fit")
    if fit and "zones" not in p:
        p["zones"] = {k: v for k, v in (("fire", fit.get("fire")), ("window", (fit.get("windows") or [None])[0])) if v}
    if "zones" not in p:
        p["zones"] = _zones(still, c["effect"])
    loop = None
    if p.get("loop"):
        loop = w / p["loop"]
        if not loop.exists():
            gh.download_asset("loops", p["loop"], loop)
    elif fit:          # the room comes alive: a rendered (Mantaflow) fire and/or weather in the windows
        loop = w / f"{p['id']}_fireloop.mp4"
        if redo in ("still", "all") or not loop.exists():
            v = settings()["video"]
            args = [still]
            if fit.get("fire"):
                el = VAULT / "elements" / fit["element"]
                if not el.exists():
                    raise Stop(f"The fire render `{fit['element']}` isn't in the vault's elements/ folder.")
                args += [el, loop, "--fire", ",".join(str(x) for x in fit["fire"]), "--logs", str(fit["logs"]),
                         "--fire-scale", str(fit.get("scale", 1.35)), "--fire-lift", str(fit.get("lift", 0.22)),
                         "--fire-black", str(fit.get("black", 50)), "--fire-sat", str(fit.get("sat", 1.4)),
                         "--fire-soft", str(fit.get("soft", 1.4)), "--front-dark", str(fit.get("front_dark", 0)),
                         "--fire-stretch", str(fit.get("stretch", 1.0)), "--hole-fill", str(fit.get("hole_fill", 0.30))]
            else:
                args += ["none", loop]
            if fit.get("windows") and fit.get("weather"):
                args += ["--windows", ";".join(",".join(str(x) for x in b) for b in fit["windows"]),
                         "--weather", fit["weather"], "--rain-density", str(fit.get("rain_density", 1.0)),
                         "--snow-count", str(fit.get("snow_count", 3200))]
                if fit.get("glass_clean"):
                    args += ["--glass-clean", fit["glass_clean"]]
            if fit.get("candles"):                  # candle/lantern flames [x, y_tip, y_wick] that should move
                args += ["--candles", ";".join(",".join(str(v) for v in c) for c in fit["candles"])]
            run(["python", TOOLS / "composite_fire.py", *args, "--seconds", str(fit.get("seconds", 16)),
                 "--xfade", str(fit.get("xfade", 1.5)), "--start", str(fit.get("start", 30)),
                 "--size", f"{v['width']}x{v['height']}", "--fps", str(v["fps"]), "--seed", str(p["seed"] % 1000)])
    import qc_ambience
    p["dhash"] = [int(b) for b in qc_ambience.dhash(still)]

    used_f, meta_f = d / "used.json", d / "meta.json"
    if redo in ("title", "thumbnail"):
        used = json.loads(used_f.read_text())
    else:
        block, used = audio.choose(c["sound"], w / "lib", p["seed"])
        used_f.write_text(json.dumps(used, indent=1))
        m = _manifest(p, c, still, w, block, used, loop)
        (w / "manifest.json").write_text(json.dumps(m, indent=1))
        (d / "manifest.json").write_text(json.dumps(m, indent=1))
    if redo != "thumbnail" or not meta_f.exists():
        meta = metadata.build(brief, audio.PROFILES[c["sound"]]["words"], used, p["length_s"])
        meta_f.write_text(json.dumps(meta, indent=1))
    meta = json.loads(meta_f.read_text())
    z = p.get("zones", {}).get("fire") or p.get("zones", {}).get("window") or [0.3, 0.4, 0.7, 0.8]
    tfiles = thumbs.make(still, w, p["id"], p["length_s"] // 3600, ((z[0] + z[2]) / 2, (z[1] + z[3]) / 2))
    urls = [gh.upload_asset("previews", t, vault=False) for t in tfiles]
    p["thumbs"] = [t.name for t in tfiles]
    thumb = tfiles[p.get("thumb_choice", 1) - 1]

    if redo in ("title", "thumbnail") and p.get("video_id"):
        youtube.update_meta(p["video_id"], meta)
        _localize_quietly(p["video_id"], meta, meta_f)
        youtube.set_thumbnail(p["video_id"], thumb)
        qc = json.loads((d / "qc.json").read_text()) if (d / "qc.json").exists() else {}
    else:
        subprocess.run([sys.executable, TOOLS / "render_ambience.py", w / "manifest.json"], check=True)
        video, tile = w / f"{p['id']}.mp4", w / f"{p['id']}_tile.mp4"
        (w / "meta.json").write_text(json.dumps(meta))
        pub = DATA / "published_hashes.json"
        if not pub.exists():
            pub.write_text("{}")
        r = subprocess.run([sys.executable, TOOLS / "qc_ambience.py", "--manifest", w / "manifest.json", "--video", video,
                            "--tile", tile, "--metadata", w / "meta.json", "--thumb", thumb, "--published-hashes", pub],
                           capture_output=True, text=True)
        qc = json.loads(r.stdout)
        (d / "qc.json").write_text(json.dumps(qc, indent=1))
        if qc["status"] == "FAIL":
            bad = "\n".join(f"- {x['check']}: {x['detail']}" for x in qc["checks"] if x["status"] == "FAIL")
            raise Stop(f"QC failed, so nothing was uploaded:\n{bad}\nReply `/redo still` or `/redo audio`.")
        if p.get("video_id"):
            try:
                youtube.delete(p["video_id"])
            except Exception as ex:
                log.warning("Couldn't delete the old private version: %s", ex)
        p["video_id"] = youtube.upload(video, meta, thumb)
        _localize_quietly(p["video_id"], meta, meta_f)
        st = youtube.wait_processed(p["video_id"], minutes=45)
        log.info("YouTube processing: %s", st.get("processingDetails", {}).get("processingStatus"))
    p["status"] = "REVIEW"
    body = _review_body(p, meta, qc, urls, ps)
    if p.get("issue"):
        gh.edit_issue(p["issue"], body=body, state="open")
        gh.comment(p["issue"], "Updated: new version above.")
    else:
        p["issue"] = gh.issue(f"Review: {meta['title']}", body, labels=["video"])
    notify.ping("Ready for review", meta["title"], f"https://github.com/{settings()['public_repo']}/issues/{p['issue']}")


# ---------------------------------------------------------------- the owner's commands
def command(issue: int, body: str, who: str):
    line = next((l.strip() for l in body.splitlines() if l.strip().startswith("/")), "")
    if not line:
        return
    cmd, *args = line.split()
    cmd = cmd.lower()
    ps = projects()
    p = next((x for x in ps.values() if x.get("issue") == issue), None)
    if cmd == "/go":
        return go(issue, args)
    if cmd == "/verify":
        return _verify(issue, args, who)
    if cmd == "/status":
        rows = [f"- {x['id']}: {x['status']}" + (f" (publishes {x['publish_at']})" if x.get("publish_at") else "")
                for x in sorted(ps.values(), key=lambda x: x["created"])[-15:]]
        return gh.comment(issue, f"Queue: {len(load('queue.json', []))} waiting\n" + "\n".join(rows or ["(no videos yet)"]))
    if p is None:
        return gh.comment(issue, "That command works on a video's review issue.")
    d = project_dir(p["id"])
    if cmd == "/approve":
        moving = p["status"] == "SCHEDULED" and bool(args)       # /approve <time> on a scheduled video moves it
        if (p["status"] != "REVIEW" and not moving) or not p.get("video_id"):
            return gh.comment(issue, f"This video is {p['status']}, not waiting for review."
                              + (" To move it, reply `/approve 2026-12-16 19:30` (ET)." if p["status"] == "SCHEDULED" else ""))
        tz = ZoneInfo(settings()["tz"])
        try:
            when = dt.datetime.strptime(" ".join(args[:2]), "%Y-%m-%d %H:%M").replace(tzinfo=tz) if args else next_slot(ps)
        except ValueError:
            return gh.comment(issue, "Use `/approve` or `/approve 2026-12-16 19:30` (ET).")
        if when < now() + dt.timedelta(minutes=10):
            return gh.comment(issue, "That time has passed or is too close. Pick a time at least 10 minutes ahead.")
        # never go public while YouTube is still making the HD/4K versions: the first viewers would get a blurry
        # video and leave, and those first minutes decide who else is shown it
        try:
            st = youtube.status(p["video_id"])
            ready = (st.get("processingDetails", {}).get("processingStatus") == "succeeded"
                     and st.get("contentDetails", {}).get("definition") == "hd")
        except Exception as e:
            log.warning("couldn't read processing status: %s", e)
            ready = True
        if not ready and when < now() + dt.timedelta(hours=12):
            return gh.comment(issue, "YouTube hasn't finished the HD/4K versions of this video yet, so going public now "
                                     "would show the first viewers a blurry picture. Pick a time at least 12 hours "
                                     "ahead, or try again later.")
        youtube.schedule(p["video_id"], iso(when))
        pl = settings()["youtube"].get("playlists", {}).get(scenes.concept(p["concept"])["pillar"])
        if pl and not moving:
            try:                         # the video is already scheduled: a playlist hiccup mustn't undo that
                youtube.add_to_playlist(p["video_id"], pl)
            except Exception as e:
                log.warning("playlist add failed for %s: %s", p["video_id"], e)
        p.update(status="SCHEDULED", publish_at=iso(when), approved_by=who)
        pub = load("published_hashes.json", {})
        pub[p["id"]] = p.get("dhash", [])
        save("published_hashes.json", pub)
        save_projects(ps)
        return gh.close(issue, f"{'Moved to' if moving else 'Scheduled for'} **{when:%a %b %d, %H:%M} ET**. "
                               "It stays private until then.")
    if cmd == "/reject":
        if p.get("video_id"):
            youtube.delete(p["video_id"])
        p["status"] = "REJECTED"
        save_projects(ps)
        return gh.close(issue, "Deleted the private video. The room goes back in the pool for a future batch.")
    if cmd in ("/title", "/thumb") and args and args[0].isdigit():
        if p["status"] != "REVIEW" or not p.get("video_id"):
            return gh.comment(issue, f"This video is {p['status']}; titles and thumbnails can change once it's in review.")
        k = int(args[0])
        if cmd == "/title":
            meta = json.loads((d / "meta.json").read_text())
            if not 1 <= k <= len(meta["title_options"]):
                return gh.comment(issue, "No title with that number.")
            meta["title"] = meta["title_options"][k - 1]
            (d / "meta.json").write_text(json.dumps(meta, indent=1))
            youtube.update_meta(p["video_id"], meta)
            _localize_quietly(p["video_id"], meta, d / "meta.json")
            save_projects(ps)
            return gh.comment(issue, f"Title is now: **{meta['title']}**")
        if not 1 <= k <= len(p.get("thumbs", [])):
            return gh.comment(issue, "No thumbnail with that number.")
        t = gh.download_asset("previews", p["thumbs"][k - 1], WORK / p["thumbs"][k - 1], vault=False)
        youtube.set_thumbnail(p["video_id"], t)
        p["thumb_choice"] = k
        save_projects(ps)
        return gh.comment(issue, f"Thumbnail {k} is set.")
    if cmd == "/translate":
        if not p.get("video_id"):
            return gh.comment(issue, "This video isn't on YouTube yet.")
        meta = json.loads((d / "meta.json").read_text())
        n = _localize(meta, d / "meta.json", force=True)
        youtube.update_meta(p["video_id"], meta)
        save_projects(ps)
        return gh.comment(issue, f"The title and description are now in English + {n} other languages.")
    if cmd == "/redo":
        what = (args[0].lower() if args else "all").rstrip("s")
        if what not in ("still", "audio", "title", "thumbnail", "all"):
            return gh.comment(issue, "Use `/redo still`, `/redo audio`, `/redo title` or `/redo thumbnail`.")
        if what == "title":
            (d / "meta.json").unlink(missing_ok=True)
        gh.comment(issue, f"Making a new {what if what != 'all' else 'version'}. This takes "
                          f"{'a few minutes' if what in ('title', 'thumbnail') else 'about an hour'}.")
        p["status"] = "PRODUCING"
        save_projects(ps)
        return gh.dispatch("produce.yml", {"project": p["id"], "redo": what})
    gh.comment(issue, f"I don't know `{cmd}`. " + COMMANDS.format(slot=f"{next_slot(ps):%a %b %d, %H:%M}"))


def _verify(issue: int, args: list[str], who: str):
    m = load("audio_issues.json", {})
    ids = m.get(str(issue), [])
    if not ids:
        return gh.comment(issue, "No sounds are waiting for a check on this issue.")
    url = next((a for a in args if a.startswith("http")), "")
    want = ids if (not args or args[0] == "all") else [a for a in args if a.startswith("aud_")]
    done = audio.verify(want, who, url)
    left = [a for a in ids if a not in done and a in {r["asset_id"] for r in audio.ledger() if r["license_status"] == "pending"}]
    m[str(issue)] = left
    save("audio_issues.json", m)
    msg = f"Verified: {', '.join(done) or 'none'}."
    if left:
        msg += f" Still waiting: {', '.join(left)} (CC0 files need the page they came from: `/verify aud_x https://...`)."
        gh.comment(issue, msg)
    else:
        gh.close(issue, msg + " All sounds on this issue are ready to use.")
    blocked = [p for p in projects().values() if p["status"] == "BLOCKED"]
    for p in blocked[:1]:
        gh.dispatch("produce.yml", {"project": p["id"], "redo": "audio"})


# ---------------------------------------------------------------- daily housekeeping
def daily():
    added = audio.intake()
    if added:
        lines = [f"- `{r['asset_id']}`: {r['category']} ({r['role']}, {r['source_type']}), {r['duration_s']} s, QC {r['qc_status']}"
                 for r in added]
        body = ("New sounds from the audio-inbox are in the library but **not usable until you confirm their rights.**\n\n"
                + "\n".join(lines) + "\n\nReply `/verify all` if they're all your own recordings. For a CC0 download reply "
                "`/verify aud_xxx https://link-to-its-page`. Anything with an unclear license: just leave it.")
        n = gh.issue(f"New sounds to check ({len(added)})", body, labels=["audio"])
        m = load("audio_issues.json", {})
        m[str(n)] = [r["asset_id"] for r in added]
        save("audio_issues.json", m)
        notify.ping("New sounds to check", f"{len(added)} file(s)", f"https://github.com/{settings()['public_repo']}/issues/{n}")
    if gh.TOKEN_EXPIRY:   # warn a week before the vault token runs out
        exp = dt.datetime.strptime(gh.TOKEN_EXPIRY.replace(" UTC", ""), "%Y-%m-%d %H:%M:%S").replace(tzinfo=dt.timezone.utc)
        warned = load("token_warned.json", {})
        if exp - now() < dt.timedelta(days=7) and warned.get("expiry") != gh.TOKEN_EXPIRY:
            gh.issue("The vault token expires soon", f"`VAULT_TOKEN` stops working on **{exp:%b %d}**. Make a new one at "
                     "https://github.com/settings/personal-access-tokens (Regenerate on *ambiencebot vault*), then paste it "
                     "into the VAULT_TOKEN secret of this repo. Everything stops until you do.", labels=["setup"])
            save("token_warned.json", {"expiry": gh.TOKEN_EXPIRY})
    ps = projects()
    for p in ps.values():
        if p["status"] == "SCHEDULED" and p.get("publish_at") and _ts(p["publish_at"]) < now():
            p["status"] = "PUBLISHED"
    save_projects(ps)
    q, b = load("queue.json", []), load("ideas.json", {})
    active = sum(p["status"] in ("PRODUCING", "REVIEW", "BLOCKED") for p in ps.values())
    if not q and b.get("state") != "open" and active == 0:
        ideas()
    elif q and not any(p["status"] == "PRODUCING" for p in ps.values()):
        gh.dispatch("produce.yml")


# ---------------------------------------------------------------- animated rooms
def from_loop(url: str, still: str, concept: str, hours: float = 3.0, sound_note: str = ""):
    """Queue a video made from a picked sample picture (vault 'stills') and its animated clip (a download link)."""
    import requests
    c = scenes.concept(concept)
    if not any(a["name"] == still for a in gh.assets("stills")):
        raise SystemExit(f"No picture called {still} in the vault's stills")
    name = Path(still).stem + "-loop.mp4"
    dest = WORK / name
    dest.parent.mkdir(parents=True, exist_ok=True)
    with requests.get(url, stream=True, timeout=600) as r:
        r.raise_for_status()
        with open(dest, "wb") as f:
            for chunk in r.iter_content(1 << 20):
                f.write(chunk)
    if dest.stat().st_size < 50_000:
        raise SystemExit("The download is too small to be a video: check the link")
    gh.upload_asset("loops", dest)
    q = load("queue.json", [])
    q.append({"concept": concept, "axes": scenes.pick_axes(c, random.Random(), [], 0), "length_h": hours,
              "still": still, "loop": name})
    save("queue.json", q)
    log.info("Queued %s (%s h) with the animated loop %s", c["place"], hours, name)
    gh.dispatch("produce.yml")
