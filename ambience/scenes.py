"""Rooms of the inn (concepts), the variation axes, and the image-prompt templates (plan Section 6)."""
import random

# Each concept is a named room. sound = audio profile (audio.py), template = prompt below, effect = particle layer.
CONCEPTS = [
    {"code": "XM-01", "pillar": "Christmas", "place": "The Christmas Hearth", "template": "fireplace", "sound": "fireplace",
     "effect": "embers", "seed": "an arched fieldstone fireplace wrapped in a lit garland, pillar candles on the hearth",
     "months": [11, 12]},
    {"code": "XM-02", "pillar": "Christmas", "place": "The Christmas Parlor", "template": "fireplace", "sound": "fireplace",
     "effect": "embers", "seed": "a living room on Christmas night, a lit tree, a wreath over the fireplace, snow outside",
     "months": [11, 12]},
    {"code": "XM-03", "pillar": "Christmas", "place": "The Stocking Mantel", "template": "fireplace", "sound": "fireplace",
     "effect": "embers", "seed": "a stone fireplace with stockings on the mantel between two snowy lit trees",
     "months": [11, 12]},
    {"code": "XM-04", "pillar": "Christmas", "place": "The Snowed-In Christmas Loft", "template": "fireplace",
     "sound": "snow_fire", "effect": "snow", "seed": "a dark cabin living room on Christmas night, a lit tree, a stone "
     "fireplace and a huge window full of falling snow", "months": [11, 12]},
    {"code": "RA-10", "pillar": "Rain Rooms", "place": "The Rain Cabin Bedroom", "template": "rain_room",
     "sound": "rain_fire", "effect": "rain", "seed": "a cabin bedroom in a pine forest, the bed facing tall rainy windows, "
     "a small wood stove glowing in the corner"},
    {"code": "ST-05", "pillar": "Storm Watch", "place": "The Thunderstorm Hearth Room", "template": "fireplace",
     "sound": "storm_fire", "effect": "rain", "seed": "a hearth room in a storm, a leather armchair by a big stone "
     "fireplace, rain streaming down a tall arched window"},
    {"code": "XM-05", "pillar": "Christmas", "place": "Santa's Workshop", "template": "fireplace",
     "sound": "snow_fire", "effect": "snow", "seed": "Santa's toy workshop at the North Pole late at night: workbenches "
     "of half-made wooden toys, ribbons and presents, a stone fireplace, tall windows of falling snow",
     "months": [11, 12]},
    {"code": "OR-04", "pillar": "Old Realms", "place": "The Wizard's Tower", "template": "fireplace",
     "sound": "storm_fire", "effect": "rain", "seed": "the top room of an old stone tower in a storm: tall arched "
     "windows, rain on the glass, candles, a hearth fire, books and brass instruments"},
    {"code": "CI-01", "pillar": "City Nights", "place": "The Rainy City Penthouse", "template": "rain_room",
     "sound": "rain", "effect": "rain", "seed": "a dark penthouse high above a city at night, floor-to-ceiling windows "
     "streaming with rain, the city lights blurred far below, a low lamp and a deep sofa"},
    {"code": "SN-07", "pillar": "Snowbound", "place": "The Blizzard Cabin Bedroom", "template": "fireplace",
     "sound": "snow_fire", "effect": "snow", "seed": "a log cabin bedroom in a blizzard, the bed facing a big window "
     "of driving snow, a small stone fireplace glowing beside it", "months": [11, 12, 1, 2]},
    {"code": "SP-01", "pillar": "Far Out", "place": "The Orbital Quarters", "template": "rain_room",
     "sound": "space", "effect": "dust", "seed": "a quiet sleeping cabin on a space station, a wide window of slowly "
     "drifting stars, soft amber reading light, a bunk with grey blankets"},
    {"code": "HE-01", "pillar": "Hearths", "place": "The Ferryman's Cabin", "template": "fireplace", "sound": "fireplace",
     "effect": "embers", "seed": "a small log cabin by a frozen river, a stone fireplace, the third night of a snowstorm",
     "months": [10, 11, 12, 1, 2, 3]},
    {"code": "HE-02", "pillar": "Hearths", "place": "The Reading Room Hearth", "template": "fireplace", "sound": "fireplace",
     "effect": "embers", "seed": "a wood-panelled reading room with tall shelves of plain unmarked books and a deep armchair"},
    {"code": "HE-05", "pillar": "Hearths", "place": "Frozen Lake Lodge", "template": "fireplace", "sound": "fireplace",
     "effect": "embers", "seed": "a timber lodge with a wide window over a frozen lake under moonlight",
     "months": [11, 12, 1, 2]},
    {"code": "HE-06", "pillar": "Hearths", "place": "Christmas Eve Parlor", "template": "fireplace", "sound": "fireplace",
     "effect": "embers", "seed": "a Victorian parlor on Christmas Eve, a decorated tree with warm lights, stockings on the mantel",
     "months": [12]},
    {"code": "SN-01", "pillar": "Snowbound", "place": "Snowstorm Window", "template": "snow_window", "sound": "snowstorm",
     "effect": "snow", "seed": "a frosted cabin window, pines bending in a heavy snowstorm, a candle on the sill",
     "months": [11, 12, 1, 2]},
    {"code": "SN-05", "pillar": "Snowbound", "place": "Winter Village Window", "template": "snow_window", "sound": "snowstorm",
     "effect": "snow", "seed": "a window over a small snowy village on Christmas night, warm lights in every house",
     "months": [12]},
    {"code": "SN-06", "pillar": "Snowbound", "place": "High Pass Refuge", "template": "fireplace", "sound": "fireplace",
     "effect": "embers", "seed": "a stone mountain refuge high on a pass, a small iron stove, blizzard outside the window",
     "months": [11, 12, 1, 2, 3]},
    {"code": "RA-01", "pillar": "Rain Rooms", "place": "Attic Skylight", "template": "rain_room", "sound": "rain",
     "effect": "rain", "seed": "a quiet attic bedroom with a slanted skylight above the bed, rain on the glass"},
    {"code": "RA-03", "pillar": "Rain Rooms", "place": "The Greenhouse Study", "template": "rain_room", "sound": "rain",
     "effect": "rain", "seed": "a small glass greenhouse turned into a study, potted ferns, rain streaming down the panes"},
    {"code": "ST-01", "pillar": "Storm Watch", "place": "The Lighthouse Keeper's Room", "template": "rain_room",
     "sound": "storm", "effect": "rain", "seed": "the round keeper's room at the top of a lighthouse, a storm over the sea"},
    {"code": "OR-01", "pillar": "Old Realms", "place": "The Drowsy Goose Tavern", "template": "tavern", "sound": "tavern",
     "effect": "embers", "seed": "a medieval tavern after closing, a big hearth, empty benches, rain outside"},
    {"code": "OR-03", "pillar": "Old Realms", "place": "The Wizard's Study", "template": "castle_library",
     "sound": "fireplace", "effect": "dust", "seed": "a tower study with spiral bookshelves, candles and moonlit windows"},
    {"code": "CA-03", "pillar": "Study Rooms", "place": "The Old University Library", "template": "library",
     "sound": "rain", "effect": "dust", "seed": "a vaulted old library at night, green desk lamps, rain on tall windows"},
    {"code": "GR-02", "pillar": "Grand Rooms", "place": "The Night Express", "template": "train", "sound": "rain",
     "effect": "rain", "seed": "a sleeper cabin on a night train, rain streaking the window, a reading lamp"},
]

AXES = {
    "time": ["late night", "midnight", "blue hour", "the small hours before dawn"],
    "camera": ["armchair point of view", "wide view of the room", "low view close to the hearth", "view from the doorway"],
    "palette": ["amber and walnut", "ember orange and slate blue", "candle gold and deep ink blue",
                "warm lamp light against cold moonlight"],
    "weather": {"embers": ["light snowfall", "heavy snow", "a clear frosty night", "steady rain"],
                "snow": ["heavy snow", "a blizzard", "gentle snowfall"],
                "rain": ["steady rain", "heavy rain", "soft drizzle"],
                "dust": ["steady rain", "a clear moonlit night", "light snowfall"]},
}

GLOBAL = ("Photorealistic, natural film look, subtle grain, no HDR glow. 16:9 landscape. The camera is locked off; "
          "compose it as a still photograph with clear, uncluttered areas where fire, candles or the window will move. "
          "Moving elements sit well inside the frame, away from its edges. "
          "Avoid: text, letters, numbers, signs, logos, watermarks, signatures, people, hands, faces, animals, characters, "
          "readable book titles, clocks, screens, mirrors, duplicated objects, warped straight lines, melted objects, "
          "impossible architecture, floating furniture, blur, cartoon or illustration styles.")

TEMPLATES = {
    "fireplace": ("Photorealistic {seed}, at {time}. A fireplace with a steady log fire is the focal point in the lower "
                  "middle of the frame; armchairs, a wool throw, a side table with a mug; {weather} visible through a small "
                  "window. Camera: {camera}, 35 mm, f/2.8, fire and mantel sharp. Lighting: firelight key at 2200 K, cool fill "
                  "from the window, deep soft shadows, no ceiling lights. Palette: {palette}."),
    "snow_window": ("Photorealistic view through {seed}, at {time}, {weather}. Thick snow on the sill outside; a warm interior "
                    "edge frames the view. Camera: 1 m from the window, 50 mm, f/2.8, glass and frost sharp, the outside soft. "
                    "Lighting: cool blue exterior, warm candle rim on the frame. Palette: {palette}."),
    "rain_room": ("Photorealistic {seed}, at {time}, {weather}. Rain on the glass is clearly visible in the upper part of the "
                  "frame; a warm lamp glows inside. Camera: {camera}, 28 mm, f/2.8. Lighting: one warm lamp, cool light from "
                  "outside, wet reflections on the glass. Palette: {palette}."),
    "tavern": ("Photorealistic {seed}, at {time}, {weather} beyond the leaded windows. A large stone hearth with a lively fire, "
               "heavy wooden tables, tankards, hanging iron lanterns. Camera: {camera}, 28 mm, f/4. Lighting: deep firelight "
               "and lantern glow, the room in shadow. Palette: {palette}."),
    "castle_library": ("Photorealistic {seed}, at {time}, {weather} beyond tall arched windows. Shelves of plain unmarked books, "
                       "a reading desk with candles, a stone fireplace. Camera: {camera}, 24 mm, f/4. Lighting: candle and fire "
                       "warm key, moonlight shafts through drifting dust. Palette: {palette}."),
    "library": ("Photorealistic {seed}, at {time}, {weather}. Long reading tables, green-shaded desk lamps, shelves of plain "
                "unmarked books, nobody present. Camera: {camera}, 28 mm, f/4. Lighting: pools of warm lamp light, dim aisles. "
                "Palette: {palette}."),
    "train": ("Photorealistic {seed}, at {time}, {weather}; dark countryside and distant lights outside. A made-up berth, a small "
              "table with a lamp and a cup of tea. Camera: {camera}, 28 mm, f/2.8. Lighting: one warm lamp, rain-blurred lights "
              "outside. Palette: {palette}."),
}


def concept(code: str) -> dict:
    return next(c for c in CONCEPTS if c["code"] == code)


def pick_axes(c: dict, rng: random.Random, avoid: list[dict], min_diff: int) -> dict:
    best, best_d = None, -1
    for _ in range(40):
        ax = {"time": rng.choice(AXES["time"]), "camera": rng.choice(AXES["camera"]),
              "palette": rng.choice(AXES["palette"]), "weather": rng.choice(AXES["weather"][c["effect"]])}
        d = min((sum(ax[k] != a.get(k) for k in ax) for a in avoid), default=4)
        if d >= min_diff:
            return ax
        if d > best_d:
            best, best_d = ax, d
    return best


def prompt(c: dict, axes: dict) -> str:
    return TEMPLATES[c["template"]].format(seed=c["seed"], **axes) + " " + GLOBAL
