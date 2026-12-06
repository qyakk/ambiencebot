"""Sample room pictures to pick a look before a video is made: python run.py samples --theme christmas-fireplace"""

from PIL import Image

from . import gh, images
from .common import WORK, log, now

COMMON = ("Photorealistic, high detail, shallow depth of field, rich warm amber and deep red palette, deep soft shadows, "
          "everything lit only by the fire, candles and warm fairy lights. 16:9 landscape. No people, no animals, "
          "no text, no letters, no logos, no watermark, no TV.")

# The look of the channel from Dec 2026 on: real-photo darkness and detail, made to be shown in 4K.
REAL = ("Ultra-realistic photograph taken on a full-frame cinema camera with a 35 mm lens at night: natural low-light "
        "exposure, true darkness with deep blacks, warm practical light (fire, lamps, candles) against cold blue night "
        "outside, realistic materials and textures, crisp fine detail everywhere, subtle film grain, no HDR glow, "
        "no fantasy haze. 16:9 landscape. No people, no animals, no text, no letters, no numbers, no logos, "
        "no watermark, no TV, no screens.")
WINDOWS = ("The window glass is large, clean and unobstructed by curtains, so the weather outside is clearly visible "
           "through it.")
COMMONS = {"rain-cabin-bedroom": f"{REAL} {WINDOWS}", "snowed-in-loft": f"{REAL} {WINDOWS}",
           "thunderstorm-hearth": f"{REAL} {WINDOWS}"}

THEMES = {
    "rain-cabin-bedroom": [
        ("Bed facing the forest windows",
         "Inside a small wooden cabin bedroom deep in a pine forest, on a night of steady rain. The view is from the bed: "
         "a rumpled linen duvet and soft pillows fill the bottom of the frame, then a wall of tall floor-to-ceiling "
         "windows in dark timber frames looks out on wet pine trunks fading into blue-black mist. Raindrops and thin "
         "streaks on the glass catch a little warm light. In the right corner a small black cast-iron wood stove glows "
         "behind its glass door. On the bedside table an oil lamp burns low beside an old brass room key on a plain "
         "wooden tag. Most of the room is in deep shadow."),
        ("Attic bed under slanted windows",
         "A cabin attic bedroom at night in heavy rain: a low bed with thick wool blankets under a steep timber roof, "
         "with two large slanted roof windows above the bed showing a dark stormy sky and rain running down the panes. "
         "A small stone fireplace with a gentle log fire on the side wall is the main light, a brass lantern hangs from a "
         "beam. Wooden floor, a sheepskin rug, an old brass room key on a plain wooden tag on the nightstand."),
        ("Corner windows over the valley",
         "A bed tucked into the corner of a timber cabin room where two big windows meet, at night in steady rain. "
         "Through the wet glass: a dark forested mountain valley in rain and low cloud, one tiny warm light of a "
         "distant cabin far below. Across the room a stone fireplace with a calm log fire throws warm light over the "
         "knit blankets and wooden walls. A candle and an old brass room key on a plain wooden tag on the sill."),
    ],
    "snowed-in-loft": [
        ("Sofa facing the snowy window",
         "A dark cozy cabin living room on Christmas night. A deep sofa piled with knit blankets and cushions faces a "
         "huge window: heavy snow falls on tall snow-laden pines in blue night light outside. On the left a tall "
         "Christmas tree covered in warm white lights, on the right a stone fireplace with a lively log fire and a "
         "garland of warm lights along the mantel. Candles and mugs on a low wooden table. Warm golden light inside, "
         "cold blue snow outside."),
        ("A-frame loft bedroom",
         "A bedroom in the loft of an A-frame cabin on Christmas night: a big bed with flannel blankets faces the tall "
         "triangular window at the front of the cabin, full of falling snow and snowy pine forest in the dark. A small "
         "lit Christmas tree and a little cast-iron stove with a glowing fire beside the bed, warm string lights along "
         "the timber beams, an old brass room key on a plain wooden tag on the nightstand."),
        ("Window seat by the fire",
         "A cushioned window seat in a stone-and-timber lodge room on a snowy Christmas night. Through tall "
         "multi-pane windows: snow falling over a sleeping valley with a few warm village lights far away. On the "
         "right a stone fireplace with a log fire, a fresh pine garland with warm lights over the mantel, red and gold "
         "ornaments, wool blankets, a lantern with a candle on the seat."),
    ],
    "thunderstorm-hearth": [
        ("Floor cushions by the fire",
         "A cozy cabin lounge on a night of thunderstorm: a sunken seating nest of floor cushions, blankets and pillows "
         "in the middle, a large stone fireplace with a roaring log fire on the left, and a long wall of tall windows "
         "on the right with rain lashing the glass and a dark wind-bent forest outside under heavy storm clouds. "
         "A low wooden table with a candle and a book with a plain cover. Warm firelight inside, cold storm outside."),
        ("Leather armchair and storm window",
         "An old wood-panelled hearth room at night during a storm: a worn leather armchair with a wool throw beside a "
         "big stone fireplace with a log fire, a tall arched window behind it streaming with rain, and beyond the glass "
         "a black stormy moor and churning clouds. Shelves of plain unmarked books, a brass lamp turned low, an old "
         "brass room key on a plain wooden tag on the side table."),
        ("Bed between fire and storm",
         "A large timber cabin bedroom at night in a thunderstorm: a big bed with heavy blankets, a stone fireplace with "
         "a crackling fire facing the bed, and tall windows along the far wall with rain streaming down the glass and "
         "storm-dark pines thrashing outside. Rugs on wide plank floors, a lantern on the nightstand, deep shadows."),
    ],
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
        raw = images.generate(f"{prompt} {COMMONS.get(theme, COMMON)}", out_dir / f"raw{i}.png")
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
