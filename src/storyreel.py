"""Story / history reels: a simple story spec (what an LLM can reliably write) -> full scrapbook script.

Story spec:
{
  "title", "hook_text", "caption", "hashtags": [...], "label": "GUMNAAM BHARAT", "topic": "...",
  "characters": [{"id": "cow", "name": "Cowasjee", "look": "18th century cart driver ...", "voice": "male_young"}],
  "photos":     [{"id": "pune", "prompt": "old Pune street in 1793 ...", "label": "PUNE, 1793"}],
  "scenes": [{"speaker": "narrator" | "<character id>", "say": "<Devanagari>", "sub": "<Roman Hinglish>",
              "photo": "<photo id or null>", "banner": "PUNE, 1793" | null, "show": ["cow", ...],
              "dark": false, "music": "mystery|tension|thinking|proud|sad|adventure" | null}]
}
Layout (positions, sizes, bubbles, name tags, voices, soundtrack) is decided here, not by the LLM.
"""
from __future__ import annotations

import json

from . import config

# voice archetypes -> Indic Parler-TTS description (main engine) + edge-tts settings (fallback)
_Q = " The recording is of very high quality, with the speaker's voice sounding clear and very close up."
VOICES = {
    "narrator": {"parler": "Divya's voice is warm and slightly expressive, narrating a story at a moderate pace."},
    "female": {"parler": "Rani's voice is clear and expressive, speaking with emotion at a moderate pace.",
               "voice": "hi-IN-SwaraNeural", "pitch": "-6Hz"},
    "female_young": {"parler": "Rani speaks with a slightly higher pitch and a lively, youthful tone at a moderate pace.",
                     "voice": "hi-IN-SwaraNeural", "pitch": "+8Hz", "rate": "+4%"},
    "male": {"parler": "Aman's voice is clear and natural, speaking at a moderate pace with a slightly expressive tone.",
             "voice": "hi-IN-MadhurNeural"},
    "male_young": {"parler": "Rohit speaks with a slightly higher pitch and a fast pace, sounding young and energetic.",
                   "voice": "hi-IN-MadhurNeural", "pitch": "+8Hz", "rate": "+6%"},
    "male_old": {"parler": "Aman speaks slowly with a low pitch, sounding like a calm, wise old man.",
                 "voice": "hi-IN-MadhurNeural", "pitch": "-10Hz", "rate": "-8%"},
    "male_deep": {"parler": "Rohit speaks loudly with a low pitch, sounding stern and threatening.",
                  "voice": "hi-IN-MadhurNeural", "pitch": "-16Hz", "rate": "-4%", "fx": "villain"},
    # British / foreign characters: Parler Jatin with a slight British accent (strong accents garble the Hindi)
    "foreigner": {"parler": "Jatin speaks with a slight British accent, in a firm, serious and clear voice at a moderate pace.",
                  "voice": "en-US-AndrewMultilingualNeural", "rate": "+6%"},
    # Indic Parler slips into English for child voices, so kids use edge-tts (pitched-up Swara)
    "kid": {"voice": "hi-IN-SwaraNeural", "pitch": "+35Hz", "rate": "+10%"},
}
EMOTION = {
    "calm": "The tone is calm and gentle.", "excited": "The speaker sounds excited and animated.",
    "sad": "The speaker sounds sad and emotional.", "angry": "The speaker sounds angry and forceful.",
    "whisper": "The speaker speaks in a soft, hushed whisper.", "proud": "The speaker sounds proud and inspired.",
    "fear": "The speaker sounds scared and tense.", "suspense": "The speaker speaks slowly, building suspense.",
}


# a male narrator (Aman) frees Divya; male characters then move to Kabir/Karan so nobody sounds like the narrator
MALE_NARRATOR = {
    "narrator": {"parler": "Aman narrates a story in a deep, calm and slightly expressive voice at a moderate pace."},
    "male_old": {"parler": "Kabir speaks slowly with a low pitch, sounding like a calm, wise old man.",
                 "voice": "hi-IN-MadhurNeural", "pitch": "-10Hz", "rate": "-8%"},
    "male": {"parler": "Karan's voice is confident and clear, speaking at a moderate pace.",
             "voice": "hi-IN-MadhurNeural"},
}


EN_EDGE = {"hi-IN-SwaraNeural": "en-IN-NeerjaNeural", "hi-IN-MadhurNeural": "en-IN-PrabhatNeural"}


def voice_for(kind: str, emotion: str | None, narrator: str = "female", lang: str = "hi") -> dict:
    table = {**VOICES, **MALE_NARRATOR} if narrator == "male" else VOICES
    v = dict(table.get(kind, table["male"]))
    if lang == "en" and v.get("voice") in EN_EDGE:
        v["voice"] = EN_EDGE[v["voice"]]
    if "parler" in v:
        v["parler"] = v["parler"] + (" " + EMOTION[emotion] if emotion in EMOTION else "") + _Q
    return v


TAG_COLORS = ["orange", "blue", "red", "green", "purple", "pink"]
MUSIC = {  # several Kevin MacLeod (incompetech, CC BY) tracks per mood; each story gets its own mix
    "mystery": ["Eastern Thought", "Desert City", "Ancient Rite", "Shamanistic", "Mystic Force", "Echoes of Time"],
    "tension": ["Lightless Dawn", "Impact Prelude", "Return of Lazarus", "Crypto", "Ossuary 6 - Air"],
    "thinking": ["Thinking Music", "Clean Soul", "Aretes", "Long Road Ahead"],
    "proud": ["Dreams Become Real", "Sovereign", "Inspired", "Hero Theme"],
    "sad": ["Heartbreaking", "Sad Trio", "Lost Time"],
    "adventure": ["Hero Theme", "Rite of Passage", "Sovereign", "Mystic Force"],
}


def pick_track(mood: str, topic: str, used: set) -> str:
    """Deterministic per story (same story -> same music), different between stories, no repeats in one video."""
    import zlib
    options = MUSIC.get(mood) or MUSIC["mystery"]
    start = zlib.crc32((topic + mood).encode()) % len(options)
    for k in range(len(options)):
        t = options[(start + k) % len(options)]
        if t not in used:
            return t
    return options[start]
BACKDROP_STYLE = ("flat 2D vector cartoon background, simple clean shapes, soft muted colours, like an animated "
                  "explainer video, empty place with no people, no text, wide clear floor area at the bottom")
PHOTO_STYLE = ("vintage hand-painted storybook illustration, warm sepia tones, soft paper texture, "
               "no text, no letters, no watermark")
STICKER_STYLE = ("flat 2D vector cartoon character, simple clean shapes, bold outlines, full body, centered, "
                 "plain pure white background, no shadow, no text")

ROW = {1: [50], 2: [27, 73], 3: [18, 50, 82], 4: [14, 38, 62, 86]}


def normalize(story: dict) -> dict:
    """LLMs sometimes return photos/characters as plain strings or lists; coerce everything into the spec shape.
    Raises ValueError if the story still isn't usable."""
    def as_dict(x, k, key_field, fallback_field):
        if isinstance(x, dict):
            x = dict(x)
        elif isinstance(x, str):
            x = {fallback_field: x}
        elif isinstance(x, (list, tuple)) and x:
            x = {key_field: str(x[0]), fallback_field: str(x[-1])}
        else:
            raise ValueError(f"bad entry {x!r}")
        x.setdefault(key_field, f"{key_field[0]}{k}")
        x[key_field] = str(x[key_field])
        return x
    story = dict(story)
    story["photos"] = [as_dict(p, k, "id", "prompt") for k, p in enumerate(story.get("photos") or [])]
    for p in story["photos"]:
        p.setdefault("prompt", p.get("description", p["id"]))
        p.setdefault("label", "")
    story["characters"] = [as_dict(c, k, "id", "look") for k, c in enumerate(story.get("characters") or [])]
    for c in story["characters"]:
        c.setdefault("name", c["id"].replace("_", " ").title())
        c.setdefault("look", c.get("description", c["name"]))
        c.setdefault("voice", "male")
    scenes = []
    for sc in story.get("scenes") or []:
        if not isinstance(sc, dict) or not sc.get("say"):
            continue
        sc = dict(sc)
        sc.setdefault("sub", sc["say"])
        sc["show"] = [str(x) for x in sc.get("show") or [] if isinstance(x, (str, int))]
        if sc.get("photo") is not None and not isinstance(sc["photo"], str):
            sc["photo"] = str(sc["photo"])
        scenes.append(sc)
    if len(scenes) < 6:
        raise ValueError(f"only {len(scenes)} usable scenes")
    story["scenes"] = scenes
    return story


def build(story: dict, avoid_tracks: set | None = None, bubble_style: str | None = None,
          lang: str | None = None) -> dict:
    """avoid_tracks: music used in the last few videos, so consecutive stories don't sound the same."""
    story = normalize(story)
    lang = lang or story.get("lang") or config.LANG
    chars = {c["id"]: c for c in story.get("characters", [])
             if c.get("id", "").lower() != "narrator" and c.get("name", "").lower() != "narrator"}
    color = {cid: TAG_COLORS[k % len(TAG_COLORS)] for k, cid in enumerate(chars)}
    photos = {p["id"]: p for p in story.get("photos", [])}
    bubble_style = bubble_style or story.get("bubble_style") or config.env("BUBBLE_STYLE", "side")
    narrator = story.get("narrator") if story.get("narrator") in ("male", "female") else "female"
    scenes, cues, last_music = [], [], None
    topic = story.get("topic", story.get("title", ""))
    for i, sc in enumerate(story["scenes"]):
        spk = sc.get("speaker", "narrator")
        show = [c for c in sc.get("show", []) if c in chars]
        if spk not in chars and sc.get("photo") not in photos and not show:
            show = list(chars)[:3]  # never leave a scene empty: bring the cast back
        items = []
        if spk in chars and bubble_style == "top":  # dialogue layout: speaker centred, bubble above the head
            others = [c for c in show if c != spk]
            items.append({"id": spk, "type": "sticker", "sticker": spk, "x": 50 if not others else 64,
                          "y": 72, "w": 30, "on": 0.0, "motion": "float", "talk": True,
                          "name": chars[spk]["name"], "tag_color": color[spk]})
            for o in others[:2]:
                items.append({"id": o, "type": "sticker", "sticker": o, "x": 20, "y": 74, "w": 22,
                              "on": 0.0, "motion": "float", "name": chars[o]["name"], "tag_color": color[o]})
            items.append({"type": "bubble", "text": sc.get("sub", ""), "speaker": chars[spk]["name"],
                          "x": 50, "y": 13, "target": spk, "on": 0.2, "tag_color": color[spk]})
        elif spk in chars:  # dialogue layout (comic style): speaker on one side, bubble beside the head
            others = [c for c in show if c != spk]
            left = list(chars).index(spk) % 2 == 0          # each character keeps "their" side
            sx, bx = (30, 69) if left else (70, 31)
            items.append({"id": spk, "type": "sticker", "sticker": spk, "x": sx, "y": 66, "w": 34,
                          "on": 0.0, "motion": "float", "talk": True,
                          "name": chars[spk]["name"], "tag_color": color[spk]})
            for o in others[:1]:  # a listener, smaller, under the bubble
                items.append({"id": o, "type": "sticker", "sticker": o, "x": bx + (8 if left else -8), "y": 78,
                              "w": 20, "on": 0.0, "motion": "float", "name": chars[o]["name"],
                              "tag_color": color[o], "flip": not left})
            items.append({"type": "bubble", "text": sc.get("sub", ""), "speaker": chars[spk]["name"],
                          "x": bx, "y": 34, "target": spk, "on": 0.2, "tag_color": color[spk],
                          "side": True, "maxw": 390})
        else:  # narration layout: polaroid on top, characters along the bottom
            ph = sc.get("photo")
            if ph not in photos and not show:  # unknown photo id from the LLM: show the cast, never an empty page
                show = list(chars)[:3]
            if ph in photos:
                full = not show
                items.append({"type": "photo", "image": ph, "x": 50 if full else 46, "y": 44 if full else 32,
                              "w": 74 if full else 60, "label": photos[ph].get("label", ""), "on": 0.0,
                              "rot": (-3, 2, -2, 3)[i % 4]})
            xs = ROW.get(len(show[:4]), [50])
            if len(show) == 1 and ph in photos:
                xs = [76]  # keep a lone character off the polaroid's caption
            for k, c in enumerate(show[:4]):
                items.append({"id": c, "type": "sticker", "sticker": c, "x": xs[k],
                              "y": 60 if ph in photos else 52, "w": 30 if len(show) < 3 else 24,
                              "on": round(0.15 * k, 2), "motion": "float", "name": chars[c]["name"],
                              "tag_color": color[c]})
        if sc.get("banner"):
            items.append({"type": "label", "text": str(sc["banner"]).upper(), "x": 50, "y": 3, "on": 0.0,
                          "size": 40})
        voice = voice_for(chars[spk].get("voice", "male") if spk in chars else "narrator", sc.get("emotion"),
                          narrator, lang)
        scenes.append({"say": sc["say"], "sub": sc.get("sub"), "emphasis": [], "image": "history",
                       "image_prompt": "history", "diagram": {"items": items, "dark": bool(sc.get("dark"))},
                       **voice})
        m = sc.get("music")
        # at most 4 music sections, each at least 2 scenes long (frequent switching sounds choppy)
        if m in MUSIC and m != last_music and len(cues) < 4 and (not cues or i - cues[-1]["scene"] >= 2):
            cues.append({"scene": i, "track": pick_track(m, topic, {c["track"] for c in cues} | (avoid_tracks or set()))})
            last_music = m
    if not cues or cues[0]["scene"] != 0:
        cues.insert(0, {"scene": 0, "track": pick_track("mystery", topic,
                                                        {c["track"] for c in cues} | (avoid_tracks or set()))})
    return {
        "topic": story.get("topic", story.get("title", "story")), "style": "scrapbook", "mood": "history",
        "label": story.get("label", "GUMNAAM BHARAT"), "title": story.get("title", ""),
        "hook_text": story.get("hook_text", ""), "caption": story.get("caption", ""),
        "cover_text": story.get("cover_text", ""), "cover": story.get("cover", {}),
        "hashtags": story.get("hashtags", []), "target_seconds": 95,
        "sticker_suffix": STICKER_STYLE, "photo_style": PHOTO_STYLE,
        "characters": {cid: c["look"] for cid, c in chars.items()},
        "pose_action": "talk", "pose_style": "flat 2D vector cartoon, simple clean shapes, bold outlines",
        "photos": {pid: p["prompt"] for pid, p in photos.items()},
        "soundtrack": cues, "scenes": scenes,
    }


CTA = {"hi": "अगली कहानी आप किस पर सुनना चाहते हैं? कमेंट में बताइए, और ऐसी ही गुमनाम कहानियों के लिए फॉलो करें!",
       "en": "Which story should we tell next? Tell us in the comments, and follow for more forgotten Indian stories!"}
# Ulti Kahani: gentle piano / strings (Kevin MacLeod, incompetech, CC BY), one per video, soft under the voice
WARM_TRACKS = ["Touching Moments Two - Higher", "Healing", "At Rest", "Bittersweet", "Heartbreaking", "Lost Time",
               "Meditation Impromptu 01", "Meditation Impromptu 02"]
CTA_OTHER = {"hi": "अगली बार कौन सी कहानी उल्टी करके सुनाएँ? कमेंट में बताइए, और फॉलो करें!",
             "en": "Whose side of which story should we tell next? Tell us in the comments, and follow!"}
LINES = {
    "hi": ('"say" = Hindi in Devanagari (write numbers/years in Hindi words, e.g. "सत्रह सौ बानवे"; English names in '
           'Devanagari). "sub" = the SAME words as "say", just written in Roman letters (years as digits) - a '
           'transliteration, NOT a translation: write "Purtgaali", "Angrez", "Arab Sagar", never "Portuguese", '
           '"British", "Arabian Sea", so the subtitles match exactly what the viewer hears.'),
    "en": ('"say" = simple spoken Indian English (years as words the way they are said, e.g. "seventeen ninety-two"; '
           'keep Indian names and places as they are). "sub" = the same line with years as digits.'),
}


SCRAPBOOK_VISUALS = """"look": English description for a flat cartoon (clothes, era, age) — no real photos, no text.
Photos: 5–8 English prompts for vintage storybook illustrations of places/objects/scenes (no gore, no text,
NEVER a portrait or face of the real historical person — show their work, tools, places, crowds from afar instead);
each scene may reference one photo id. "banner": a short ALL CAPS place/date label or null.
"dark": true for night / war / sad scenes.
"""
SCRAPBOOK_SCHEMA = """ "characters": [{"id": "...", "name": "Name", "look": "...", "voice": "..."}],
 "photos": [{"id": "...", "prompt": "...", "label": "SHORT CAPTION"}],
 "scenes": [{"speaker": "narrator", "say": "...", "sub": "...", "photo": "id or null", "banner": "... or null",
              "show": ["character ids visible"], "dark": false, "music": "mystery", "emotion": "suspense"}],"""

# ---- "world" style: an animated 2D cartoon world drawn in code (src/world.py, src/people.py) + a few AI pictures
OUTFITS = ["king", "queen", "woman", "villager", "soldier", "sage", "scholar", "merchant", "british", "portuguese",
           "child"]
PLACES = ["meadow", "village", "city", "court", "sea", "desert", "mountains", "farm", "shipyard", "lab", "clinic",
          "study", "workshop", "classroom"]
INDOOR = {"court", "lab", "clinic", "study", "workshop", "classroom"}
ANIMALS = ["lion", "tiger", "dog", "jackal", "cow", "goat", "monkey", "crow", "ant", "crocodile", "wild_elephant",
           "hare", "tortoise", "fawn"]
TIMES = ["day", "sunset", "night"]
ACTIONS = ["idle", "walk", "talk", "point", "cheer", "fight", "sad", "bow", "think", "angry", "shock", "guard", "kneel"]
PROPS = ["fort", "palace", "temple", "hut", "tent", "palm", "ship", "boat", "cannon", "throne", "flagpole", "torchpost",
         "tree", "pine", "bush", "rock", "pond", "flowers", "crowd",
         # src/sets.py: science, work and everyday things
         "lab_table", "microscope", "telescope", "globe", "books", "bookshelf", "blackboard", "loom", "machine",
         "plough", "well", "bed", "desk", "map", "lamp", "cart", "haystack", "ship_frame", "timber"]
FURNITURE = {"lab_table", "microscope", "telescope", "globe", "books", "bookshelf", "blackboard", "loom", "machine",
             "plough", "well", "bed", "desk", "map", "lamp", "cart", "haystack", "ship_frame", "timber"}
EFFECTS = ["rain", "fog", "fireflies", "leaves", "fire_arrows", "cannon_fire", "burning_ships"]
LOOK_KEYS = {"skin": ["light", "wheat", "brown", "dark"],
             "head": ["auto", "turban", "crown", "helmet", "morion", "bicorne", "cap", "veil", "none"],
             "hold": ["none", "sword", "spear", "staff", "flag", "scroll", "telescope", "torch"],
             "beard": ["none", "mustache", "beard", "white_beard"], "hair": ["black", "gray", "white", "brown"]}
COLOR_NAMES = ["red", "maroon", "saffron", "orange", "yellow", "gold", "green", "blue", "navy", "purple", "pink",
               "white", "black", "brown", "gray", "teal", "cream"]

WORLD_VISUALS = f"""VISUALS: the video is an animated, flat 2D cartoon world DRAWN BY CODE. Use ONLY these building blocks.
Character "look" (an object): {{"outfit": {"|".join(OUTFITS)}, "skin": {"|".join(LOOK_KEYS["skin"])},
  "color": main clothes colour, "color2": second colour (colours: {", ".join(COLOR_NAMES)}),
  "head": {"|".join(LOOK_KEYS["head"])}, "hold": {"|".join(LOOK_KEYS["hold"])},
  "beard": {"|".join(LOOK_KEYS["beard"])}, "hair": {"|".join(LOOK_KEYS["hair"])}, "glasses": true|false,
  "female": true|false}}. Pick the closest outfit: scientist/doctor/engineer/teacher -> scholar; farmer/worker/common
  man -> villager; any woman -> woman (or queen); British officer -> british; any other European -> portuguese;
  monk/saint -> sage; trader -> merchant. Indian characters: skin wheat or brown.
  An ANIMAL character (a fable, a loyal dog, a temple elephant, a tiger in the forest) has "animal":
  {"|".join(ANIMALS)} instead of a look; animals use the same actions (talk opens the mouth, angry roars, cheer hops,
  kneel lies down) and can speak in fables. Use them only when the story has them.
Per scene:
  "place": {"|".join(PLACES)}. court = inside a palace hall; city = town with buildings; lab = science lab;
    clinic = doctor's room / hospital; study = room with books, maps and a desk (scholars, surveyors, writers);
    workshop = craft or machine workshop (weavers, smiths, inventors); classroom = school; farm = crop fields;
    shipyard = beach where ships are built. "time": {"|".join(TIMES)}.
  "cast": ids of characters on screen (0–4). The speaker MUST be in it (unless the speaker is the narrator).
  "acts": {{"<id>": action}} for cast members; action: {"|".join(ACTIONS)} (bow = namaste, guard = standing guard).
  "change": up to 2 of {{"who": id, "to": action, "on": "<ONE word copied exactly from this scene's say>"}}.
  "enter": [ids that walk in from the side at the start], "horse": [ids riding a horse].
  "props": up to 3 of {"|".join(PROPS)} (ship/boat only at sea or shipyard; throne only in court). Pick props that
    show the story's work: lab_table/microscope for science, bed/lamp for medicine, desk/map/globe/telescope for
    study and surveys, loom for weaving, machine for inventions, plough/well/haystack for farming, ship_frame/timber
    for ship building, blackboard/books for teaching.
  "effect": null | {"|".join(EFFECTS)} (no weather indoors), "effect_on": a word from say (when it starts).
  "card": a 1–3 word sky signboard (a year, place or number), or null; "card_on": a word from say.
  "picture": a picture id or null; "picture_on": a word from say. A picture is a framed illustration popping
    up in the sky: use it to SHOW what the cartoon world cannot draw — an invention, machine, medicine,
    document, map, building, landscape or object the line talks about.
  "zoom_on": one dramatic word from say for a quick camera zoom, or null.
  "backdrop": a backdrop id or null — ONLY when no place above fits at all (e.g. railway station, mine, printing
    press, market, temple inside, factory floor, observatory dome). Then the backdrop is the background and
    "place" only decides the floor.
"pictures": 3–6 pictures. Either a NEW one: {{"id", "prompt": English prompt for a vintage storybook illustration
  (objects, inventions, places, maps, scenes from afar; no text, no gore, NEVER a portrait or face of a real person),
  "label"}}, or one from the LIBRARY below when it fits: {{"id", "lib": "<library id>", "label"}}.
"backdrops": 0–2 AI backgrounds for those scenes: {{"id", "prompt": English description of the empty place (no people,
  no text), "floor": "indoor"|"outdoor"}}, or one from the BACKDROP LIBRARY below: {{"id", "lib": "<library id>",
  "floor": "indoor"|"outdoor"}}. Prefer the places above; most stories need no backdrop.
"cover_scene": the number (1 = first) of the most striking scene to show circled on the thumbnail: a dramatic
moment with the cast in action, a picture popping up, or a big effect, not the hook or the last scene.
Rules: every scene shows something: a cast or a picture. Same id = same look in every scene. A scene has a card or a
picture, not both. Scene 1 has neither (the hook text is on screen). Vary place and time to follow the story.
"""
WORLD_SCHEMA = """ "characters": [{"id": "...", "name": "Name", "voice": "...", "look": {"outfit": "...", "skin": "...", "color": "...", "color2": "...", "head": "...", "hold": "...", "beard": "...", "female": false}}],
 "pictures": [{"id": "...", "prompt": "...", "label": "SHORT CAPTION"}],
 "scenes": [{"speaker": "narrator", "say": "...", "sub": "...", "emotion": "suspense", "music": "mystery",
              "place": "village", "time": "day", "cast": ["..."], "acts": {"...": "talk"}, "change": [],
              "enter": [], "horse": [], "props": ["hut"], "effect": null, "effect_on": null,
              "card": null, "card_on": null, "picture": null, "picture_on": null, "zoom_on": null, "backdrop": null}],
 "backdrops": [],
 "cover_scene": 7,"""


def _library_block(text: str) -> str:
    from . import library
    out = ""
    lines = library.shortlist(text, 30)
    if lines:
        out += "LIBRARY (pictures already made; reuse by id when one fits the line):\n" + "\n".join(lines) + "\n"
    bds = library.shortlist(text, 15, kind="backdrop")
    if bds:
        out += "BACKDROP LIBRARY (backgrounds already made):\n" + "\n".join(bds) + "\n"
    return out


def story_prompt(done_topics: list[str], topic: str | None = None, content: str | None = None,
                 script: str | None = None, lang: str = "hi", instructions: str | None = None,
                 style: str = "scrapbook", series: str = "gumnaam") -> str:
    """auto: the LLM picks a new topic. topic: write about that topic. content: use ONLY the given notes/article.
    script: keep the user's own lines word-for-word and only add what the video needs."""
    avoid = "\n".join(f"- {t}" for t in done_topics[-60:]) or "- (none yet)"
    if script:
        task = f"""The USER WROTE THE SCRIPT below. Keep its meaning and wording exactly — do not add, drop or rewrite lines,
except: convert each line to Devanagari for "say" (if it is in Roman Hinglish) and Roman letters for "sub".
Lines look like "SPEAKER (voice, emotion): text" or "NARRATOR: text"; the bracket part is optional — if missing,
choose a fitting voice/emotion yourself. Use the user's speakers as characters (narrator stays the narrator).
Only invent the visual parts: character "look", photos, banners, music, show lists.
USER SCRIPT:
{script[:6000]}
"""
    elif content:
        task = f"""Write the story using ONLY the facts in the USER CONTENT below (notes or an article). Do not add facts
from elsewhere; if something is not in the content, leave it out. {f'Topic: {topic}.' if topic else ''}
USER CONTENT:
{content[:8000]}
"""
    elif topic:
        task = f"""Write the story about this topic chosen by the user: "{topic}".
Use only well-documented facts about it."""
    elif instructions:
        task = "Pick the story the user's instructions below ask for (real and well documented)."
    elif series == "otherside":
        task = f"""Pick ONE famous Indian story and retell it from the OTHER SIDE: through the eyes of a side character, the
"villain", or someone the usual telling forgets. Good sources: Panchatantra and Jataka tales (the crocodile in "the
monkey and the crocodile", the jackal, the lion in "the lion and the hare", the crow, the tortoise's geese friends),
Akbar–Birbal (a jealous courtier, the person Birbal outwitted, Akbar himself), Tenali Raman (the thief, the court
wrestler, the king), Hitopadesha, Vikram–Betaal, and side characters of the epics told with respect (Urmila,
Kumbhakarna, Shabari, Ekalavya, Vibhishana, Barbarik, Mandodari...).
Do NOT repeat any of these already-made stories:
{avoid}"""
    else:
        task = f"""Pick ONE story that is real, well documented, and NOT widely known (avoid the famous ones everyone has
heard: Bhagat Singh, Rani Laxmibai, Shivaji's main battles, Taj Mahal, zero, Aryabhata, etc.). Good areas: forgotten
scientists, healers, traders, navies, women warriors, inventors, kingdoms, engineering feats, everyday heroes.
Do NOT repeat any of these already-made topics:
{avoid}"""
    if instructions:
        task += ("\n\nUSER INSTRUCTIONS - follow them (story, angle, tone, characters, points to cover), as long as the "
                 "facts stay documented and the JSON format below is kept:\n" + instructions[:3000])
    if script and lang == "en":
        task = task.replace('convert each line to Devanagari for "say" (if it is in Roman Hinglish) and Roman letters for "sub"',
                            'if a line is not in English, translate it faithfully into simple Indian English for "say"')
    hi = lang == "hi"
    narration = "Narration in conversational Hindi." if hi else "Narration in simple, warm Indian English."
    lines = LINES[lang]
    words_hint = ("Use simple, common Hindi words that are easy to pronounce; avoid rare Sanskrit-heavy words when a "
                  "simpler one exists." if hi else "Use simple, common English words; short sentences.")
    hook_lang = "Hindi" if hi else "English"
    cover_lang = "Hinglish" if hi else "English"
    title_lang = "Hindi/Hinglish" if hi else "English"
    cap_lang = "in Hinglish (Hindi words written in English/Roman letters, NOT Devanagari)" if hi else "in English"
    if series == "otherside":
        intro = f"""You write 60–90 second Instagram Reels for an Indian series "Ulti Kahani": a famous Indian tale or fable
everyone learnt as a child, seen again through a HIDDEN REASON nobody asked about, so the whole story flips. Audience:
Indian youth who know the famous version by heart. {narration}
WHAT MAKES IT WORK (model example, do not reuse it): "The ant brought the proud elephant down... but that same night
the ants cried the most. Because nobody asked why the elephant came to the anthill every night. The ants thought he
came to crush their home. He came to stand guard: a bear dug up anthills at night and the elephant's thumping kept it
away. The night the elephant fell, the bear came. Every home has such an elephant: papa's scolding feels like noise,
but it is a guard." The twist re-explains the SAME events; the payoff is emotional and relatable.
TONE: warm and gripping, like a friend telling a secret; a light smile here and there is good, but the twist and the
feeling come first. No jokes that break the mood, no husband-wife or "Indian pati" clichés."""
        facts = """THE TWIST: before writing, think of 3 possible hidden reasons and pick the one that is (a) the most surprising,
(b) fully consistent with EVERY well-known event of the original (nothing in the famous version may be changed or
contradicted, the ending stays the same), (c) makes the blamed or ignored character sympathetic, and (d) lands on a
feeling the viewer knows from real life (parents, a sibling, a teacher, a friend, being misunderstood). The new reading
is offered as "nobody ever asked...", never as a claim that the original text says it.
CHARACTERS: the reveal is about a real character of that story (the villain, the loser, a side character); never an
invented witness. Animals are characters (see ANIMAL below) and speak. Prefer stories whose characters can be drawn:
fables with the animals listed under ANIMAL, Akbar's or Krishnadevaraya's court, villages, forests.
Most scenes show 2–3 characters together. Treat religious stories with respect: never mock a god, a saint or a faith,
and never show or voice the major gods (Rama, Sita, Krishna, Shiva, Hanuman, Durga...) as on-screen characters.
Look: a moody storybook; use "sunset" and "night" often, "rain" for the sad moment, open places (meadow, village,
court) and few props. Never use the hashtag #doosrapehlu or the words "Doosra Pehlu" (another channel's name)."""
        structure = f"""STRUCTURE (11–14 scenes, 170–220 spoken words total, short spoken sentences):
1. Hook (scene 1): the famous outcome + a painful contradiction, e.g. "चींटी ने हाथी को गिराया... पर उसी रात सबसे
   ज़्यादा चींटियाँ ही रोईं।" Make the viewer NEED the answer.
2. The famous version in 1–2 lines, exactly as everyone remembers it.
3. The question nobody asked (one line).
4. What the others believed (with 1–2 short dialogue lines, speaker = character id).
5. The reveal, step by step: the hidden reason, shown with the characters acting it out.
6. The famous moment again, now hurting differently (the cost of the misunderstanding).
7. The mirror: one or two lines linking it to everyday Indian life, ending on a line people will want to share.
8. Final scene: exactly: "{CTA_OTHER[lang]}"
Also add to the JSON: "twist": the hidden reason in one English sentence."""
        label = "ULTI KAHANI"
    else:
        intro = f"""You write 60–90 second Instagram Reels for an Indian channel "Gumnaam Bharat": TRUE, lesser-known stories
from Indian history that make Indians proud. Audience: Indian youth. {narration}"""
        facts = """FACTS: use only facts you are confident are historically documented (or given by the user). No invented names, quotes,
numbers or dates. Dialogue lines may be dramatised but must fit the documented events. If unsure, leave it out."""
        structure = f"""STRUCTURE (10–13 scenes, 170–220 spoken words total):
1. Hook (scene 1): a surprising claim or question in one line.
2. Setting: year + place + main character.
3. Problem / conflict.
4. 2–3 short dialogue scenes spoken BY characters (speaker = character id), each one line.
5. The turning point / achievement.
6. Proof / legacy (what the world got from it, what it is called today).
7. Final scene: one proud line, then exactly: "{CTA[lang]}" """
        label = "GUMNAAM BHARAT"
    return f"""{intro}

{task}

{facts}

{structure}

Each scene has exactly one speaker. {lines}{config.numbers_rule(lang)}
2–4 characters. voice: one of female, female_young, male, male_young, male_old, male_deep, foreigner, kid.
"music" per scene: mystery | tension | thinking | proud | sad | adventure (change it only when the mood changes).
"narrator": "male" or "female" — pick the narrator voice that best fits this story's mood (e.g. war, kings,
explorers, adventure -> often male; science, social reform, emotional or women-led stories -> often female; vary it).
"emotion" per scene (how the line is spoken): calm | excited | sad | angry | whisper | proud | fear | suspense.
{words_hint}
Write acronyms in CAPITALS (they are spoken letter by letter) and give the full form the first time, e.g.
"TTL, यानी Time To Live".
{WORLD_VISUALS + _library_block(topic or instructions or content or "") if style == "world" else SCRAPBOOK_VISUALS}
Return ONLY JSON:
{{"topic": "short English topic name", "title": "{title_lang} reel title with an emoji, max 70 chars", "narrator": "male",
 "hook_text": "2–5 word {hook_lang} on-screen hook", "cover_text": "3–6 word {cover_lang} thumbnail text, one *starred* word, clickbait but true", "label": "{label}",
{WORLD_SCHEMA if style == "world" else SCRAPBOOK_SCHEMA}
 "caption": "Instagram caption {cap_lang}, 2–3 lines, emojis, ends with a question; NO @handles or account names",
 "hashtags": ["#indianhistory", "... 8–12 total"]}}"""


STORY_JUDGE = """You are a strict editor of a viral Indian Reels series that retells famous tales through a hidden reason
nobody asked about (the twist must flip how we see the SAME events, and land on a real-life feeling).
Story: {title}
Twist: {twist}
Lines (in order):
{lines}
Score 1-10 each: "hook" (would a scroller stop and need the answer?), "twist" (surprising AND it re-explains the famous
events rather than adding jokes), "consistent" (true/false: every well-known event of the original still happens, same
ending), "feeling" (does the end hit a real emotion and make people want to share or tag someone?), "clarity" (a
viewer understands it once, no confusing jumps). Then "overall" 1-10 and "fix": the 1-3 most important changes.
Answer ONLY JSON: {{"hook": 0, "twist": 0, "consistent": true, "feeling": 0, "clarity": 0, "overall": 0, "fix": "..."}}"""


def judge_story(story: dict) -> dict:
    """A second Gemini pass grades an Ulti Kahani story; weak ones are rewritten with its notes."""
    from .script import call_gemini
    import re as _re
    lines = "\n".join(f"- {sc.get('speaker', '')}: {sc.get('say', '')}" for sc in story.get("scenes", []))
    raw = call_gemini(STORY_JUDGE.format(title=story.get("topic", ""), twist=story.get("twist", "(none given)"),
                                         lines=lines))
    v = json.loads(_re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=_re.M))
    v["ok"] = bool(v.get("consistent")) and int(v.get("overall", 0)) >= 8 and int(v.get("twist", 0)) >= 7
    return v


# ---- world style: story spec -> world script (layout decided here, never by the LLM) -------------------------------
SLOTS = {1: [540], 2: [320, 760], 3: [230, 540, 850], 4: [160, 400, 680, 920]}   # screen x of the cast, by count
BACK_SLOTS = [880, 170, 540]          # buildings behind the cast
FURNITURE_SPOTS = [540, 140, 940, 330, 760, 40, 1040]   # screen x where furniture may stand
FURNITURE_W = {"blackboard": 220, "map": 200, "machine": 200, "bookshelf": 190, "loom": 180, "ship_frame": 220,
               "telescope": 120}   # how far tall things must stand from a character (low things may stand behind)
EDGE_SLOTS = [60, 1020, 1000, 80]     # small props at the edges
PLACE_PROPS = {"village": ["hut", "palm"], "city": ["palace"], "court": ["throne"], "sea": ["palm", "ship"],
               "desert": ["tent"], "mountains": ["pine", "rock"], "meadow": ["tree", "flowers"],
               "farm": ["haystack", "well"], "shipyard": ["ship_frame", "timber"], "lab": ["lab_table", "microscope"],
               "clinic": ["bed", "lamp"], "study": ["desk", "globe"], "workshop": ["machine", "lamp"],
               "classroom": ["blackboard", "books"]}


def _norm_word(w: str) -> str:
    import re
    return re.sub(r"[^\w\u0900-\u097F]|[\u0964\u0965]", "", str(w).lower())


def _cue(cue, say: str, frac: float | None = 0.55):
    """A cue word that really is in the line (the renderer matches its first word against spoken words).
    Not found -> the word at about `frac` of the line (None: no cue)."""
    toks = [t for t in say.split() if _norm_word(t)]
    if not toks:
        return None
    if cue:
        c = _norm_word(str(cue).split()[0]) if str(cue).split() else ""
        for t in toks:
            n = _norm_word(t)
            if c and (n.startswith(c) or (len(n) >= 3 and c.startswith(n))):
                return t.strip("…,.!?।\"'")
    if frac is None:
        return None
    return toks[min(len(toks) - 1, int(len(toks) * frac))].strip("…,.!?।\"'")


def _look(raw) -> dict:
    """Coerce an LLM look (object or free text) into a people.py look with only known values."""
    from . import people
    if isinstance(raw, str):   # free text: guess the outfit from words in it
        t = raw.lower()
        guess = next((o for o, words in (
            ("queen", ["queen", "rani"]), ("king", ["king", "raja", "maharaja"]),
            ("british", ["british", "english officer"]), ("portuguese", ["portuguese", "dutch", "french", "european"]),
            ("soldier", ["soldier", "warrior", "army"]), ("sage", ["sage", "monk", "saint", "rishi"]),
            ("scholar", ["scientist", "doctor", "engineer", "teacher", "scholar", "professor"]),
            ("merchant", ["merchant", "trader"]), ("child", ["child", "boy", "girl"]),
            ("woman", ["woman", "lady", "mother"])) if any(w in t for w in words)), "villager")
        raw = {"outfit": guess, "female": guess in ("queen", "woman") or "girl" in t}
    look = {"outfit": raw.get("outfit") if raw.get("outfit") in OUTFITS else "villager"}
    for k, allowed in LOOK_KEYS.items():
        if raw.get(k) in allowed:
            look[k] = raw[k]
    for k in ("color", "color2"):
        if isinstance(raw.get(k), str) and (raw[k].lower() in COLOR_NAMES or raw[k].startswith("#")):
            look[k] = raw[k].lower()
    for k in ("glasses", "female"):
        if isinstance(raw.get(k), bool):
            look[k] = raw[k]
    look.setdefault("skin", "wheat" if look["outfit"] not in ("british", "portuguese") else "light")
    if look["outfit"] in ("queen", "woman"):
        look["female"] = True
    people.resolve_look(look)    # raises on anything the renderer can't draw
    return look


def normalize_world(story: dict) -> dict:
    """Coerce a world story into shape; raise ValueError if it isn't usable."""
    story = dict(story)
    chars = []
    for k, c in enumerate(story.get("characters") or []):
        if not isinstance(c, dict):
            continue
        c = dict(c)
        c["id"] = str(c.get("id") or f"c{k}")
        if c["id"].lower() == "narrator":
            continue
        c.setdefault("name", c["id"].replace("_", " ").title())
        c.setdefault("voice", "male")
        lk = c.get("look") if isinstance(c.get("look"), dict) else {}
        animal = str(c.get("animal") or lk.get("animal") or "").lower().replace(" ", "_")
        animal = {"elephant": "wild_elephant", "bird": "crow", "deer": "fawn", "rabbit": "hare", "turtle": "tortoise",
                  "fox": "jackal", "wolf": "jackal", "alligator": "crocodile"}.get(animal, animal)
        if animal in ANIMALS:
            c["animal"] = animal
        else:
            c.pop("animal", None)
        c["look"] = _look(c.get("look") if isinstance(c.get("look"), (dict, str)) and not c.get("animal") else {})
        chars.append(c)
    if not chars:
        raise ValueError("no characters")
    story["characters"] = chars
    pics = []
    for k, p in enumerate(story.get("pictures") or story.get("photos") or []):
        if isinstance(p, str):
            p = {"id": f"p{k}", "prompt": p}
        if isinstance(p, dict) and p.get("lib"):
            from . import library
            if str(p["lib"]) in library.index():
                pics.append({"id": str(p.get("id") or f"p{k}"), "prompt": "lib:" + str(p["lib"]),
                             "label": p.get("label") or library.index()[str(p["lib"])].get("label", "")})
        elif isinstance(p, dict) and p.get("prompt"):
            pics.append({"id": str(p.get("id") or f"p{k}"), "prompt": p["prompt"], "label": p.get("label") or ""})
    story["pictures"] = pics
    bds = []
    for k, b in enumerate(story.get("backdrops") or []):
        if not isinstance(b, dict):
            continue
        floor = "indoor" if b.get("floor") == "indoor" else "outdoor"
        bid = str(b.get("id") or f"b{k}")
        if b.get("lib"):
            from . import library
            m = library.index().get(str(b["lib"]))
            if m and m.get("kind") == "backdrop":
                bds.append({"id": bid, "prompt": "lib:" + str(b["lib"]), "floor": floor})
        elif b.get("prompt"):
            bds.append({"id": bid, "prompt": b["prompt"], "floor": floor})
    story["backdrops"] = bds[:3]
    scenes = [dict(sc) for sc in story.get("scenes") or [] if isinstance(sc, dict) and sc.get("say")]
    if len(scenes) < 6:
        raise ValueError(f"only {len(scenes)} usable scenes")
    story["scenes"] = scenes
    story["style"] = "world"
    return story


# camera moves, varied scene to scene: (pan from, pan to, (zoom start, zoom end))
CAMERA_MOVES = [
    (0, 40, (1.0, 1.08)),        # slow push in
    (-70, 70, (1.06, 1.06)),     # pan right
    (30, 10, (1.14, 1.03)),      # pull out, revealing the scene
    (70, -70, (1.06, 1.06)),     # pan left
    (0, 30, (1.03, 1.13)),       # stronger push in, for tension
]


def build_world(story: dict, avoid_tracks: set | None = None, lang: str | None = None) -> dict:
    import zlib
    story = normalize_world(story)
    lang = lang or story.get("lang") or config.LANG
    chars = {c["id"]: c for c in story["characters"]}
    pics = {p["id"]: p for p in story["pictures"]}
    bds = {b["id"]: b for b in story.get("backdrops") or []}
    narrator = story.get("narrator") if story.get("narrator") in ("male", "female") else "female"
    topic = story.get("topic", story.get("title", ""))
    seed = zlib.crc32(topic.encode())
    scenes, cues, last_music = [], [], None
    place = "village"
    for i, sc in enumerate(story["scenes"]):
        say = sc["say"]
        spk = sc.get("speaker", "narrator")
        place = sc.get("place") if sc.get("place") in PLACES else place
        time_ = sc.get("time") if sc.get("time") in TIMES else "day"
        cast = [c for c in dict.fromkeys(str(x) for x in (sc.get("cast") or sc.get("show") or [])) if c in chars]
        if spk in chars and spk not in cast:
            cast.insert(0, spk)
        cast = cast[:4]
        pic = sc.get("picture") if sc.get("picture") in pics and i > 0 else None
        if not cast and not pic:      # never an empty world: bring the main character back
            cast = [next(iter(chars))]
        cam = 200 + (seed // 7 + i * 530) % 2600          # a different stretch of the landscape per scene
        acts = sc.get("acts") if isinstance(sc.get("acts"), dict) else {}
        changes = {}
        for ch in sc.get("change") or []:
            if isinstance(ch, dict) and ch.get("who") in cast and ch.get("to") in ACTIONS and ch["who"] not in changes:
                changes[ch["who"]] = ch
        enter = {str(x) for x in sc.get("enter") or []}
        horse = {str(x) for x in sc.get("horse") or []}
        actors = []
        for k, cid in enumerate(cast):
            sx = SLOTS[len(cast)][k]
            face = 1 if sx < 540 or (sx == 540 and k == 0) else -1
            act = acts.get(cid) if acts.get(cid) in ACTIONS else ("idle" if cid == spk else "idle")
            a = {"id": cid, "kind": "person", "look": chars[cid]["look"], "x": cam + sx, "face": face,
                 "action": act, "name": chars[cid]["name"], "scale": 1.3 if len(cast) <= 3 else 1.15}
            if chars[cid].get("animal"):     # src/animals.py
                from .animals import SCALE as ASCALE
                a.update(kind=chars[cid]["animal"], scale=round(a["scale"] * ASCALE[chars[cid]["animal"]], 2))
                a.pop("look")
            elif cid in horse:
                a.update(kind="horse", rider=chars[cid]["look"], action="idle", scale=1.0)
            if cid in enter:
                start = cam + (-160 if sx <= 540 else 1240)
                a.update(x=start, to_x=cam + sx, move_on=0.0, move_dur=2.2, action="walk", then=act)
                a.pop("face")
                if cid in horse:
                    a["action"] = "walk"
                    a["then"] = "idle"
            if cid in changes:
                a.update(switch_on=_cue(changes[cid].get("on"), say), switch_to=changes[cid]["to"])
            actors.append(a)
        props, back, edge = [], list(BACK_SLOTS), list(EDGE_SLOTS)
        cast_x, used = [SLOTS[len(cast)][k] for k in range(len(cast))], set()
        wanted = [p for p in sc.get("props") or [] if p in PROPS][:3] or PLACE_PROPS.get(place, [])
        for p in wanted:
            if p in ("ship", "boat"):
                if place not in ("sea", "shipyard"):
                    continue
                n = sum(1 for q in props if q["type"] in ("ship", "boat"))
                x0 = cam + (820 if n == 0 else 1080)
                props.append({"type": p, "x": x0 + 160, "to_x": x0, "move_dur": 9,
                              "y": 1300 if p == "ship" else 1240, **({"cross": True} if n else {})})
            elif p == "throne":
                if place == "court":
                    props.append({"type": "throne", "x": cam + 540})
            elif p in ("fort", "palace", "temple", "hut", "tent") and back:
                if place not in INDOOR:
                    props.append({"type": p, "x": cam + back.pop(0), "scale": 0.9})
            elif p in FURNITURE:      # science / work things stand on the floor beside the cast, never behind them
                spots = [x for x in FURNITURE_SPOTS if x not in used]
                if spots:
                    x = max(spots, key=lambda x: min([abs(x - c) for c in cast_x] or [999]))
                    if min([abs(x - c) for c in cast_x] or [999]) >= FURNITURE_W.get(p, 0):
                        used.add(x)
                        props.append({"type": p, "x": cam + x})
            elif p == "crowd":
                props.append({"type": "crowd", "people": True, "n": 5, "x": cam + (540 if not cast else 880)})
            elif edge:
                props.append({"type": p, "x": cam + edge.pop(0)})
        eff = sc.get("effect") if sc.get("effect") in EFFECTS else None
        move = CAMERA_MOVES[(i + len(say)) % len(CAMERA_MOVES)] if i else CAMERA_MOVES[0]
        spec = {"place": place, "time": time_, "camera": {"from": cam + move[0], "to": cam + move[1]},
                "zoom": list(move[2]),
                "actors": actors, "props": props, "fade_in": i == 0,
                **({"tone": "moody"} if story.get("_series") == "otherside" else {})}
        if spk in chars:
            spec["speaker"] = spk
        if eff in ("rain", "fog", "fireflies", "leaves", "fire_arrows") and place not in INDOOR:
            on = _cue(sc.get("effect_on"), say, None)
            if on:
                spec["fx_on"] = {"weather": eff, "on": on}
            else:
                spec["weather"] = eff
        elif eff == "cannon_fire":
            spec["props"].append({"type": "cannon", "x": cam + 120, "face": 1,
                                  "fire_on": _cue(sc.get("effect_on"), say, 0.4)})
        elif eff == "burning_ships" and place in ("sea", "shipyard"):
            on = _cue(sc.get("effect_on"), say, None)
            for q in spec["props"]:
                if q["type"] in ("ship", "boat"):
                    q.update({"burn_on": on} if on else {"burning": True})
        if sc.get("card") and i > 0 and not pic:
            spec["card"] = {"text": str(sc["card"])[:22], "on": _cue(sc.get("card_on"), say, 0.15)}
        if pic:
            spec["picture"] = {"image": pic, "label": pics[pic]["label"][:28],
                               "on": _cue(sc.get("picture_on"), say, 0.2)}
        z = _cue(sc.get("zoom_on"), say, None)
        if z:
            spec["punch_on"] = z
        if sc.get("backdrop") in bds:
            spec["backdrop"] = {"image": "bd_" + sc["backdrop"], "floor": bds[sc["backdrop"]]["floor"]}
        voice = voice_for(chars[spk].get("voice", "male") if spk in chars else "narrator", sc.get("emotion"),
                          narrator, lang)
        sub = say if story.get("_series") == "otherside" else (sc.get("sub") or say)   # Ulti Kahani: Hindi-script captions
        scenes.append({"say": say, "sub": sub, "emphasis": [], "image": "world",
                       "image_prompt": "world", "world": spec, **voice})
        m = sc.get("music")
        if m in MUSIC and m != last_music and len(cues) < 4 and (not cues or i - cues[-1]["scene"] >= 2):
            cues.append({"scene": i, "track": pick_track(m, topic, {c["track"] for c in cues} | (avoid_tracks or set()))})
            last_music = m
    if not cues or cues[0]["scene"] != 0:
        cues.insert(0, {"scene": 0, "track": pick_track("mystery", topic,
                                                        {c["track"] for c in cues} | (avoid_tracks or set()))})
    used_pics = {s_["world"]["picture"]["image"] for s_ in scenes if s_["world"].get("picture")}
    used_bds = {s_["world"]["backdrop"]["image"][3:] for s_ in scenes if s_["world"].get("backdrop")}
    main = next((c for c in chars.values() if not c.get("animal")), next(iter(chars.values())))
    extra = {}
    if story.get("_series") == "otherside":   # one soft piano / strings bed for the whole story, like a told tale
        import zlib as _z
        warm = [t for t in WARM_TRACKS if t not in (avoid_tracks or set())] or WARM_TRACKS
        cues = [{"scene": 0, "track": warm[_z.crc32((topic or "").encode()) % len(warm)]}]
        extra["music_lufs"] = config.MUSIC_LUFS + 7   # soft piano has quiet gaps: sit ~18 dB under the voice
    return {
        "topic": topic or "story", "style": "world", "mood": "history",
        "label": "ULTI KAHANI" if story.get("_series") == "otherside" else story.get("label", "GUMNAAM BHARAT"),
        "title": story.get("title", ""),
        "hook_text": story.get("hook_text", ""), "caption": story.get("caption", ""),
        "cover_text": story.get("cover_text", ""),
        "cover": {"text": story.get("cover_text") or story.get("hook_text", ""), "look": main["look"],
                  **({"scene": int(story["cover_scene"]) - 1} if str(story.get("cover_scene", "")).isdigit()
                     and 1 < int(story["cover_scene"]) < len(scenes) else {})},
        "hashtags": story.get("hashtags", []), "target_seconds": 95,
        "photo_style": PHOTO_STYLE, "photos": {pid: pics[pid]["prompt"] for pid in used_pics},
        "photo_labels": {pid: pics[pid]["label"] for pid in used_pics},
        "backdrops": {"bd_" + b: bds[b]["prompt"] for b in used_bds}, "backdrop_style": BACKDROP_STYLE,
        "soundtrack": cues, "scenes": scenes, **extra,
    }
