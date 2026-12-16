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
LINES = {
    "hi": ('"say" = Hindi in Devanagari (write numbers/years in Hindi words, e.g. "सत्रह सौ बानवे"; English names in '
           'Devanagari). "sub" = the SAME words as "say", just written in Roman letters (years as digits) - a '
           'transliteration, NOT a translation: write "Purtgaali", "Angrez", "Arab Sagar", never "Portuguese", '
           '"British", "Arabian Sea", so the subtitles match exactly what the viewer hears.'),
    "en": ('"say" = simple spoken Indian English (years as words the way they are said, e.g. "seventeen ninety-two"; '
           'keep Indian names and places as they are). "sub" = the same line with years as digits.'),
}


def story_prompt(done_topics: list[str], topic: str | None = None, content: str | None = None,
                 script: str | None = None, lang: str = "hi", instructions: str | None = None) -> str:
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
    return f"""You write 60–90 second Instagram Reels for an Indian channel "Gumnaam Bharat": TRUE, lesser-known stories
from Indian history that make Indians proud. Audience: Indian youth. {narration}

{task}

FACTS: use only facts you are confident are historically documented (or given by the user). No invented names, quotes,
numbers or dates. Dialogue lines may be dramatised but must fit the documented events. If unsure, leave it out.

STRUCTURE (10–13 scenes, 170–220 spoken words total):
1. Hook (scene 1): a surprising claim or question in one line.
2. Setting: year + place + main character.
3. Problem / conflict.
4. 2–3 short dialogue scenes spoken BY characters (speaker = character id), each one line.
5. The turning point / achievement.
6. Proof / legacy (what the world got from it, what it is called today).
7. Final scene: one proud line, then exactly: "{CTA[lang]}"

Each scene has exactly one speaker. {lines}{config.numbers_rule(lang)}
2–4 characters. voice: one of female, female_young, male, male_young, male_old, male_deep, foreigner, kid.
"look": English description for a flat cartoon (clothes, era, age) — no real photos, no text.
Photos: 5–8 English prompts for vintage storybook illustrations of places/objects/scenes (no gore, no text,
NEVER a portrait or face of the real historical person — show their work, tools, places, crowds from afar instead);
each scene may reference one photo id. "banner": a short ALL CAPS place/date label or null.
"music" per scene: mystery | tension | thinking | proud | sad | adventure (change it only when the mood changes).
"narrator": "male" or "female" — pick the narrator voice that best fits this story's mood (e.g. war, kings,
explorers, adventure -> often male; science, social reform, emotional or women-led stories -> often female; vary it).
"emotion" per scene (how the line is spoken): calm | excited | sad | angry | whisper | proud | fear | suspense.
{words_hint}
Write acronyms in CAPITALS (they are spoken letter by letter) and give the full form the first time, e.g.
"TTL, यानी Time To Live".
"dark": true for night / war / sad scenes.

Return ONLY JSON:
{{"topic": "short English topic name", "title": "{title_lang} reel title with an emoji, max 70 chars", "narrator": "male",
 "hook_text": "2–5 word {hook_lang} on-screen hook", "cover_text": "3–6 word {cover_lang} thumbnail text, one *starred* word, clickbait but true", "label": "GUMNAAM BHARAT",
 "characters": [{{"id": "...", "name": "Name", "look": "...", "voice": "..."}}],
 "photos": [{{"id": "...", "prompt": "...", "label": "SHORT CAPTION"}}],
 "scenes": [{{"speaker": "narrator", "say": "...", "sub": "...", "photo": "id or null", "banner": "... or null",
              "show": ["character ids visible"], "dark": false, "music": "mystery", "emotion": "suspense"}}],
 "caption": "Instagram caption {cap_lang}, 2–3 lines, emojis, ends with a question; NO @handles or account names",
 "hashtags": ["#indianhistory", "... 8–12 total"]}}"""
