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
           "thunderstorm-hearth": f"{REAL} {WINDOWS}", "wizard-tower": f"{REAL} {WINDOWS}",
           "rainy-penthouse": f"{REAL} {WINDOWS}", "blizzard-cabin": f"{REAL} {WINDOWS}",
           "santa-workshop": f"{REAL} {WINDOWS} No elves, no Santa, no reindeer, no faces on any toy or doll, no "
                             "writing on labels, lists or signs.",
           "orbital-quarters": REAL.replace("at night: natural", "in deep space: natural").replace(
               "against cold blue night outside", "against the black of space outside") +
           " The window shows only black space and many small sharp stars: no planet, no moon, no nebula, no ships."}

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
    "santa-workshop": [
        ("Workbenches and the hearth",
         "Santa's workshop at the North Pole late on a snowy night, everyone gone to bed. Long old wooden workbenches "
         "covered with half-finished hand-carved wooden toys: rocking horses, toy trains, sailboats, spinning tops, "
         "tin soldiers, carving tools, curls of wood shavings, spools of red and gold ribbon, stacks of wrapped "
         "presents. A big stone fireplace with a log fire on the right, a tall Christmas tree with warm lights, garlands "
         "of pine and warm string lights along the timber beams. Tall frosted multi-pane windows at the back with heavy "
         "snow falling over a snowy pine forest and a few warm cabin lights far away."),
        ("Toy shelves by the window",
         "A cozy corner of Santa's toy workshop on a snowy night: wall shelves full of finished wooden toys and "
         "dolls with plain blank faces, a carpenter's bench with a half-painted toy train, paint pots and brushes, a "
         "big wingback armchair with a red wool blanket next to a crackling stone fireplace, stockings on the mantel, "
         "and a large arched window of falling snow over snow-covered workshop roofs and pine trees. Warm golden light, "
         "cold blue snow outside."),
        ("Wrapping room",
         "The gift-wrapping room of Santa's workshop at night: a long table with rolls of red, green and gold paper, "
         "ribbons, bows and piles of wrapped presents, big sacks of gifts by the door, a wooden sleigh-shaped toy "
         "chest, lanterns and candles, a small cast-iron stove glowing in the corner, and tall windows full of falling "
         "snow and a snowy forest in blue night light. Warm, magical, quiet, still."),
    ],
    "wizard-tower": [
        ("Arched windows in the storm",
         "The round top room of an old stone tower on a stormy night. Three tall pointed-arch windows with thin iron "
         "leading look out on rain-swept dark mountains and a churning sky. A stone hearth with a log fire on the left, "
         "an oak desk with candles, plain leather-bound books with no titles, a brass astrolabe, rolled maps, a sleeping "
         "armchair with a wool throw. Candlelight and firelight against the cold storm, deep shadows in the vaulted roof."),
        ("Bed in the tower",
         "A wizard's bedchamber at the top of a stone tower during a storm: a heavy four-poster bed with dark velvet "
         "curtains drawn back, a large round window behind it with rain running down the glass and storm clouds over a "
         "black forest far below, a stone fireplace with a log fire, candles in iron holders, shelves of plain jars."),
        ("Reading nook by the rain",
         "A deep stone window alcove in an ancient tower library at night: a cushioned seat with blankets, a tall "
         "pointed-arch window streaming with rain over dark hills, stacks of plain leather books, a glowing lantern, and "
         "beside the alcove a stone fireplace with a gentle fire. Warm gold light, cold blue storm."),
    ],
    "rainy-penthouse": [
        ("Sofa above the city",
         "A dark modern penthouse living room high above a big city on a rainy night: a deep low sofa with soft "
         "blankets faces a wall of floor-to-ceiling windows, rain streaming down the glass, the city far below a soft "
         "blur of amber and white lights through the wet glass and low cloud. One warm floor lamp, a book on a side "
         "table, a rug, polished concrete floor, everything else in shadow."),
        ("Bed by the glass",
         "A minimalist penthouse bedroom at night in heavy rain: a large bed with grey linen faces tall windows, "
         "raindrops and streaks on the glass, the night city glowing out of focus far below with tall towers fading "
         "into cloud. A dim bedside lamp, dark wood floor, deep shadows."),
        ("Reading chair in the rain",
         "A corner of a penthouse library at night: a leather reading chair and a small brass lamp beside two huge "
         "windows meeting at the corner, rain on the glass, a vast city of soft blurred lights below under low cloud. "
         "Shelves of plain books, a blanket over the chair, warm lamp light against the cold wet city."),
    ],
    "blizzard-cabin": [
        ("Bed facing the blizzard",
         "Inside a small log cabin bedroom during a blizzard at night. The view is from the bed: thick wool blankets "
         "and pillows in the foreground, then a big multi-pane window full of driving snow and snow-buried pines in "
         "blue darkness. Snow piled on the outside sill. In the right corner a small stone fireplace with a glowing log "
         "fire, an oil lamp on the nightstand, warm firelight on the log walls."),
        ("Armchair by the snowy window",
         "A cozy log cabin room in a snowstorm at night: a worn armchair with a knit blanket beside a large window of "
         "heavy falling snow and a white forest, a stone fireplace with a log fire on the left, a stack of firewood, a "
         "lantern, snowshoes on the wall. Warm amber light inside, cold blue snow outside."),
        ("Loft bed and stove",
         "A cabin sleeping loft in a blizzard: a low bed under the roof beams, a wide window at the gable end packed "
         "with swirling snow and dark pines, a small cast-iron wood stove glowing below the window, quilts, a candle, "
         "deep shadows."),
    ],
    "orbital-quarters": [
        ("Bunk by the star window",
         "A quiet sleeping cabin on a space station. A neat bunk with grey blankets and a pillow in the foreground "
         "faces a wide curved window showing deep black space full of small sharp stars. Soft amber reading light from "
         "a small lamp, brushed metal and pale panels, a mug and a closed paper book on a fold-out shelf, cables "
         "neatly clipped along the wall. Calm, dim, believable near-future design."),
        ("Lounge window in orbit",
         "A dim observation lounge on a space station at night-cycle: a low padded bench with a blanket faces a huge "
         "window of black space and countless small stars. Warm amber floor strips, brushed steel, a plant in a pot, "
         "two mugs on a small table. Realistic near-future interior, quiet and still."),
        ("Captain's cabin",
         "A small private cabin on a long-haul starship: a wide window of black space and sharp stars above a built-in "
         "bed with a heavy blanket, a desk with a warm desk lamp and a paper notebook, worn metal surfaces, soft "
         "indirect amber light. Realistic and lived-in, no screens."),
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
