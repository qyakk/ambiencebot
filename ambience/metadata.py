"""Titles, description and tags. Templates first; the LLM may only reword the story line and titles,
and anything it writes passes the same banned-claims rules as QC (plan Section 9)."""
import re

from . import llm

BANNED = re.compile(r"real (4k )?footage|filmed|shot on|recorded live|not ai|100% real|guaranteed|cure|heal|insomnia|"
                    r"immerse|journey|embark|tapestry|sanctuary|unwind", re.I)
HEADLINE = {"fireplace": "Fireplace", "rain": "Rain", "storm": "Rain and Thunder", "snowstorm": "Snowstorm",
            "tavern": "Tavern Hearth", "rain_fire": "Rain and Fireplace", "storm_fire": "Thunderstorm and Fireplace",
            "snow_fire": "Snowfall and Fireplace", "space": "Spaceship"}
HASHTAG = {"storm": "thunderstorm", "rain_fire": "rain", "storm_fire": "thunderstorm", "snow_fire": "fireplace", "space": "space"}
TAGS = {"fireplace": ["fireplace", "crackling fire", "fireplace sounds", "cozy fireplace", "fireplace ambience"],
        "rain": ["rain sounds", "rain on window", "rain for sleep", "rainy night", "rain ambience"],
        "storm": ["thunderstorm", "rain and thunder", "storm sounds", "thunder for sleep"],
        "snowstorm": ["snowstorm", "blizzard sounds", "winter ambience", "wind sounds"],
        "tavern": ["tavern ambience", "medieval tavern", "fantasy ambience", "cozy tavern"],
        "rain_fire": ["rain sounds", "rain on window", "fireplace", "rain and fireplace", "cozy cabin", "4k ambience"],
        "storm_fire": ["thunderstorm", "rain and thunder", "fireplace", "storm sounds for sleep", "cozy cabin",
                       "4k ambience"],
        "snow_fire": ["fireplace", "snowfall", "winter ambience", "cozy cabin", "christmas ambience", "4k ambience"],
        "space": ["space ambience", "spaceship ambience", "brown noise", "sleep sounds", "deep space", "4k ambience"]}


def _hours(sec: int) -> str:
    h = sec // 3600
    return f"{h} Hour" + ("s" if h != 1 else "")


def build(brief: dict, sound_words: list[str], used_assets: list[dict], length_s: int) -> dict:
    prof, place, story = brief["sound"], brief["place"], brief["story"]
    head = HEADLINE.get(prof, "Ambience")
    weather = brief["axes"]["weather"]
    hrs = _hours(length_s)
    titles = [f"{place} · {head}, {weather.title()} · {hrs}",
              f"{head} in {place} · {hrs} for Sleep and Study",
              f"{place} · {hrs} of {sound_words[0].title()}, No Music"]
    out = llm.chat(
        "Write 3 YouTube titles for a long ambience video. Plain, calm, specific, at most 60 characters (search and "
        "suggestions cut longer ones off), main sound words first, title case, "
        "no emoji, no ALL CAPS, no claims about health, no words like 'immerse' or 'journey'. Each must name the place "
        f"and end with ' · {hrs}'. Place: {place}. Scene: {story}. Main sound: {head}. Weather: {weather}. "
        'Return JSON {"titles": [..3..]}', temperature=0.7)
    if out and isinstance(out.get("titles"), list):
        good = [t.strip() for t in out["titles"] if isinstance(t, str) and len(t) <= 66 and not BANNED.search(t)]
        titles = (good + titles)[:3]
    titles.sort(key=lambda t: len(t) > 60)          # the ones that show in full first
    credits = [r["attribution_text"] for r in used_assets if r.get("attribution_required") == "yes" and r.get("attribution_text")]
    # first line echoes the title's words (what YouTube and Google read first to decide who it's for)
    lines = [f"{hrs} of {head.lower()} in {place}, for sleep, study and relaxing.", "", story, "",
             f"{hrs} of {', '.join(sound_words)}. No talking and no music.",
             "Leave it on to fall asleep, to get some work done, or just to keep the room warm.", "",
             "How this was made: the room is imagined, not a real place. The picture was made with AI image tools "
             "and animated with code; the sound is layered from recordings and checked by a person before upload."]
    if credits:
        lines += ["", "Sound credits:"] + credits
    lines += ["", f"#{HASHTAG.get(prof, prof)}ambience #sleepsounds #longnightinn"]
    tags = TAGS.get(prof, []) + ["ambience", "sleep sounds", "study ambience", place.lower(),
                                 f"{length_s // 3600} hours", "long night inn"]
    seen, tags_out = set(), []
    for t in tags:
        if t not in seen and len(",".join(tags_out + [t])) <= 480:
            seen.add(t)
            tags_out.append(t)
    return {"title_options": titles, "title": titles[0], "description": "\n".join(lines), "tags": tags_out,
            "contains_synthetic_media": True}


def story(c: dict, axes: dict) -> str:
    fallback = f"{c['seed'][0].upper()}{c['seed'][1:]}. {axes['time'][0].upper()}{axes['time'][1:]}, {axes['weather']}."
    out = llm.chat(
        "Write ONE or TWO short sentences (max 30 words) that set the scene for a long ambience video. Plain words, "
        "present tense, no people, no 'you', no clichés like 'cozy haven', 'escape', 'immerse', 'journey'. "
        f"Place: {c['place']}. Details: {c['seed']}. Time: {axes['time']}. Weather: {axes['weather']}. "
        'Return JSON {"story": "..."}', temperature=0.8)
    s = (out or {}).get("story", "") if isinstance(out, dict) else ""
    return s.strip() if s and len(s) < 260 and not BANNED.search(s) else fallback


def translate(title: str, description: str, langs: list[str]) -> dict:
    """Title and description in other languages, for YouTube's localizations: each viewer sees the version in their
    own language, and search matches it. The hashtag line stays as it is."""
    lines = description.rstrip().split("\n")
    tags_line = lines[-1] if lines and lines[-1].startswith("#") else ""
    body = "\n".join(lines[:-1] if tags_line else lines).rstrip()
    out = {}
    for i in range(0, len(langs), 6):
        batch = langs[i:i + 6]
        res = llm.chat(
            "Translate this YouTube title and description for a calm ambience video into each of these languages "
            f"(YouTube language codes): {', '.join(batch)}. Translate naturally, the way a native speaker would write it, "
            "keep the calm tone, keep the '·' separator and the number of hours in the title, keep the line breaks, "
            "no emoji, add nothing. Keep the channel name Long Night Inn and the room's name in English if a translation "
            'would sound odd. Return JSON {"<code>": {"title": "...", "description": "..."}, ...} with every code.\n\n'
            f"TITLE:\n{title}\n\nDESCRIPTION:\n{body}", temperature=0.2)
        for code in batch:
            v = (res or {}).get(code)
            if not isinstance(v, dict):
                continue
            t = str(v.get("title", "")).replace("<", "").replace(">", "").strip()
            d = str(v.get("description", "")).replace("<", "").replace(">", "").strip()
            if not t or not d or len(t) > 100:
                continue
            if tags_line:
                d += "\n\n" + tags_line
            while len(d.encode()) > 4900:
                d = d[:-50]
            out[code] = {"title": t, "description": d}
    return out
