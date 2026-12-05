"""Sample room pictures to pick a look before a video is made: python run.py samples --theme christmas-fireplace"""

from PIL import Image

from . import gh, images
from .common import WORK, log, now

COMMON = ("Photorealistic, high detail, shallow depth of field, rich warm amber and deep red palette, deep soft shadows, "
          "everything lit only by the fire, candles and warm fairy lights. 16:9 landscape. No people, no animals, "
          "no text, no letters, no logos, no watermark, no TV.")

THEMES = {
    "christmas-fireplace": [
        ("Arched stone hearth",
         "A cozy Christmas fireplace at night seen straight on at eye level. A large arched fireplace of rough rounded "
         "fieldstone fills the middle of the frame, with a roaring log fire inside: bright orange flames and glowing "
         "embers under crossed logs. A thick evergreen garland follows the whole arch, packed with hundreds of tiny "
         "warm-white fairy lights, red berries, pinecones and glossy red ornaments. Clusters of ivory pillar candles of "
         "different heights burn on the stone hearth on both sides of the fire. The rest of the room is dark and warm."),
        ("Christmas living room",
         "A wide view of an old-fashioned living room on Christmas night. On the left a stone fireplace with a lit log "
         "fire, a garland full of warm lights along the mantel and a large lit wreath above it. On the right a tall "
         "Christmas tree covered in warm white lights and red and gold ornaments. Red velvet curtains on a tall dark "
         "window, a leather armchair, wrapped presents, poinsettias and candles on a low table. Warm, dim and quiet."),
        ("Mantel with two trees",
         "A Christmas fireplace seen straight on: a cream stone surround with a dark wooden mantel, a lively log fire "
         "in the middle as the brightest point. A lush garland with warm fairy lights, red berries and ornaments drapes "
         "across the mantel, red knit stockings hang from it. Two snow-dusted Christmas trees full of warm lights stand "
         "on either side. Wrapped presents with red ribbons and a few pillar candles on the hearth, a deep red rug."),
    ],
}


def make(theme: str = "christmas-fireplace") -> int:
    shots = THEMES[theme]
    stamp = f"{now():%Y%m%d-%H%M}"
    out_dir = WORK / "samples"
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = []
    for i, (label, prompt) in enumerate(shots, 1):
        raw = images.generate(f"{prompt} {COMMON}", out_dir / f"raw{i}.png")
        if not raw:
            rows.append(f"**{i}. {label}**: the image service didn't return a picture.")
            continue
        full = images.to_4k(raw, out_dir / f"sample-{theme}-{stamp}-{i}.png")
        gh.upload_asset("stills", full)                      # full size kept in the private vault for the video
        prev = out_dir / f"sample-{theme}-{stamp}-{i}.jpg"
        im = Image.open(full).convert("RGB"); im.thumbnail((1600, 900)); im.save(prev, "JPEG", quality=88)
        url = gh.upload_asset("previews", prev, vault=False)
        rows.append(f"**{i}. {label}**\n\n![{label}]({url})")
        log.info("Sample %d ready: %s", i, label)
    body = ("Three looks for the room. Reply with the number you like (or say what to change).\n\n"
            + "\n\n---\n\n".join(rows))
    return gh.issue(f"Pick a room: {theme.replace('-', ' ')} ({stamp})", body, labels=["samples"])
