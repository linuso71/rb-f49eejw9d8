"""Podcast style: two code-drawn hosts with headphones at a desk with boom mics, tech diagrams above.

Frame layout (1080x1920):
  y 270..~960   diagram area (diagram items should stay at y <= 62 in the 0..100 diagram grid)
  y ~1050       captions (render.py puts them here for style "podcast")
  y 1130..1920  studio: foam-panel wall, neon show sign, two hosts facing each other, desk, nameplates, waveform

script: "style": "podcast", "show": "SYSTEM DESIGN CHAI",
        "hosts": {"A": {"name": "Arjun", "look": {...}, "chatterbox": {"ref": "assets/voices/host_m.wav"}},
                  "B": {"name": "Meera", ...}}
scene:  "host": "A" | "B", "react": "shock|think|laugh" (optional, for the listener)
"""
from __future__ import annotations

import math
from functools import lru_cache

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import config, people

W, H = 1080, 1920
TOP = 1130            # studio starts here
DESK = 1585           # desk top line
SCALE = 1.0
HOST_X = {"A": 235, "B": 845}
HOST_COL = {"A": (80, 170, 255), "B": (255, 110, 170)}

DEFAULT_HOSTS = {
    "A": {"name": "Arjun", "look": {"outfit": "scholar", "head": "none", "hold": "none", "beard": "none",
                                    "glasses": False, "color": "#2f5d8a", "color2": "#1c2230", "skin": "wheat",
                                    "headphones": True}},
    "B": {"name": "Meera", "look": {"outfit": "woman", "head": "none", "hold": "none", "female": True,
                                    "color": "#c2410c", "color2": "#7c2d12", "skin": "wheat", "headphones": True,
                                    "headphones_color": "#e5e7eb"}},
}


EDGE = {"A": "en-US-AndrewNeural", "B": "en-US-AvaNeural"}


def prepare(script: dict) -> dict:
    """Fill each scene's voice from its host (Chatterbox clone, edge-tts fallback) and make every scene a
    diagram scene (an empty one keeps the previous diagram on screen)."""
    hosts = {k: {**DEFAULT_HOSTS[k], **((script.get("hosts") or {}).get(k) or {})} for k in ("A", "B")}
    hindi = (script.get("lang") or config.LANG) == "hi"
    for sc in script["scenes"]:
        key = sc.get("host", "A") if sc.get("host") in hosts else "A"
        h = hosts[key]
        if hindi:   # Chatterbox speaks only English: Hindi podcasts use Indic Parler (edge-tts as fallback)
            sc.setdefault("parler", HI_PARLER[key])
            sc.setdefault("voice", HI_EDGE[key])
        else:
            sc.setdefault("chatterbox", h.get("chatterbox") or {"ref": f"assets/voices/host_{'m' if key == 'A' else 'f'}.wav"})
            sc.setdefault("voice", h.get("edge") or EDGE[key])
        sc.setdefault("diagram", {"keep": True, "items": []})
    return script


def _font(size, bold=True):
    return ImageFont.truetype(str(config.FONT_BOLD if bold else config.FONT_SEMI), size)


@lru_cache(maxsize=4)
def _studio(show: str) -> Image.Image:
    """Static part: dark dot grid above, studio wall + neon sign below."""
    im = Image.new("RGBA", (W, H), (11, 13, 16, 255))
    d = ImageDraw.Draw(im)
    for y in range(40, TOP, 48):
        for x in range(24, W, 48):
            d.ellipse([x - 1.5, y - 1.5, x + 1.5, y + 1.5], fill=(32, 36, 42, 255))
    # wall: vertical gradient deep purple -> navy
    g = np.linspace(0, 1, H - TOP)[:, None]
    top, bot = np.array([34, 22, 58]), np.array([14, 18, 40])
    wall = (top * (1 - g) + bot * g).astype(np.uint8)
    wall = np.repeat(wall[:, None, :], W, axis=1)
    im.paste(Image.fromarray(wall, "RGB"), (0, TOP))
    d = ImageDraw.Draw(im)
    # acoustic foam panels
    for row in range(4):
        for col in range(9):
            x0, y0 = 18 + col * 118, TOP + 40 + row * 112
            if y0 > DESK - 40:
                continue
            shade = 46 + ((row + col) % 2) * 8
            d.rounded_rectangle([x0, y0, x0 + 104, y0 + 98], radius=10, fill=(shade, 34, shade + 24))
            for k in range(3):
                d.line([x0 + 14, y0 + 22 + k * 28, x0 + 90, y0 + 22 + k * 28], fill=(shade - 12, 26, shade + 10), width=6)
    # soft fade from the diagram area into the studio
    fade = Image.new("RGBA", (W, 120), (0, 0, 0, 0))
    fd = ImageDraw.Draw(fade)
    for y in range(120):
        fd.line([0, y, W, y], fill=(11, 13, 16, int(255 * (1 - y / 120))))
    im.alpha_composite(fade, (0, TOP))
    # neon show sign between the hosts
    f = _font(40)
    lines = show.split("\n") if "\n" in show else _split(show)
    glow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    gd = ImageDraw.Draw(glow)
    for k, line in enumerate(lines):
        gd.text((W / 2, TOP + 120 + k * 52), line, font=f, fill=(255, 70, 160, 255), anchor="mm")
    im.alpha_composite(glow.filter(ImageFilter.GaussianBlur(10)))
    im.alpha_composite(glow.filter(ImageFilter.GaussianBlur(3)))
    d = ImageDraw.Draw(im)
    for k, line in enumerate(lines):
        d.text((W / 2, TOP + 120 + k * 52), line, font=f, fill=(255, 220, 240), anchor="mm")
    # "ON AIR" light
    d.rounded_rectangle([W / 2 - 74, TOP + 210 + 52 * (len(lines) - 1), W / 2 + 74, TOP + 254 + 52 * (len(lines) - 1)],
                        radius=10, fill=(200, 30, 40))
    d.text((W / 2, TOP + 232 + 52 * (len(lines) - 1)), "ON AIR", font=_font(26), fill=(255, 235, 235), anchor="mm")
    return im


def _split(show: str) -> list[str]:
    w = show.split()
    if len(w) <= 2:
        return [show]
    h = (len(w) + 1) // 2
    return [" ".join(w[:h]), " ".join(w[h:])]


def _desk(im: Image.Image, names: dict, active: str | None, level: float, t: float):
    d = ImageDraw.Draw(im)
    d.rectangle([0, DESK, W, DESK + 26], fill=(92, 62, 44))                 # desk top edge
    d.rectangle([0, DESK + 26, W, H], fill=(52, 36, 30))                    # front
    d.line([0, DESK + 2, W, DESK + 2], fill=(150, 110, 80), width=4)
    # nameplates
    for k, x in HOST_X.items():
        on = k == active
        f = _font(40)
        name = names[k]
        w = f.getlength(name) + 60
        col = HOST_COL[k] if on else (70, 74, 86)
        d.rounded_rectangle([x - w / 2, DESK + 60, x + w / 2, DESK + 126], radius=14, fill=(24, 26, 34),
                            outline=col, width=5)
        d.text((x, DESK + 93), name, font=f, fill=(255, 255, 255) if on else (150, 154, 166), anchor="mm")
    # waveform in the middle of the desk, coloured by who is talking
    col = HOST_COL.get(active, (90, 94, 110))
    cx, cy = W / 2, DESK + 93
    for i in range(-9, 10):
        a = level * (0.35 + 0.65 * abs(math.sin(t * 11 + i * 1.7))) * (1 - abs(i) / 12)
        hgt = 8 + 50 * a
        d.rounded_rectangle([cx + i * 14 - 4, cy - hgt, cx + i * 14 + 4, cy + hgt], radius=4, fill=col)


def _mic(d: ImageDraw.ImageDraw, mx: float, my: float, face: int, base_x: float):
    arm = (60, 62, 70)
    elbow = (base_x + face * -10, my + 150)
    d.line([(base_x, DESK + 4), elbow, (mx - face * 30, my + 30)], fill=arm, width=12, joint="curve")
    d.rounded_rectangle([mx - 30, my - 52, mx + 30, my + 52], radius=28, fill=(36, 38, 44))
    for k in range(5):
        d.line([mx - 20, my - 30 + k * 14, mx + 20, my - 30 + k * 14], fill=(80, 84, 96), width=4)
    d.ellipse([base_x - 40, DESK - 8, base_x + 40, DESK + 10], fill=(40, 42, 50))


def _talking(words, t) -> bool:
    return any(w["start"] - 0.03 <= t <= w["end"] + 0.06 for w in words)


def _host(k: str, look: dict, action: str, t: float, mood: str | None) -> Image.Image:
    L = dict(look)
    if mood:
        L["mood"] = mood
    L.setdefault("headphones", True)
    im = people.draw_person(L, action, t, 0.0)
    im = im.resize((int(600 * SCALE), int(900 * SCALE)), Image.LANCZOS)
    return im.transpose(Image.FLIP_LEFT_RIGHT) if k == "B" else im


def background(scene: dict, words: list[dict], dur: float, hosts: dict, show: str, seed: int = 0):
    """f(t) -> RGBA frame with the studio and the animated hosts (diagram.frames draws on top)."""
    hosts = {k: {**DEFAULT_HOSTS[k], **(hosts.get(k) or {})} for k in ("A", "B")}
    names = {k: hosts[k]["name"] for k in hosts}
    speaker = scene.get("host", "A")
    react = scene.get("react")
    react_on = scene.get("react_at", 0.55)    # fraction of the line when the listener reacts
    base = _studio(show)

    def frame(t: float) -> Image.Image:
        im = base.copy()
        talking = _talking(words, t)
        for k in ("A", "B"):
            look = hosts[k].get("look", {})
            if k == speaker:
                action = "talk" if talking else "idle"
                mood = None
            else:
                p = t / max(dur, 0.1)
                if react and p >= react_on:
                    action = {"shock": "shock", "think": "think", "laugh": "cheer"}.get(react, "idle")
                    mood = "shock" if react == "shock" else None
                else:
                    action, mood = "idle", None
            sp = _host(k, look, action, t + (1.3 if k == "B" else 0), mood)
            nod = 0 if k == speaker else int(4 * math.sin(t * 2.2 + (1 if k == "B" else 0)))
            x = HOST_X[k] - sp.width // 2
            y = DESK + 70 - int(520 * SCALE) + nod     # hip just below the desk top
            im.alpha_composite(sp, (x, y))
            # head centre in the frame (from the rig: head ~ (300, 172) on the 600x900 canvas)
            hy = y + 172 * SCALE
            face = 1 if k == "A" else -1
            _mic(ImageDraw.Draw(im), HOST_X[k] + face * 150, hy + 92, face, HOST_X[k] + face * 190)
        level = 1.0 if talking else 0.08
        _desk(im, names, speaker if talking else None, level, t)
        return im

    return frame


# ---- writer: topic / content / script / instructions -> podcast script ------------------------------------------

HI_PARLER = {   # Hindi podcast: Indic Parler voices (Chatterbox only speaks English)
    "A": "Aman's voice is clear and natural, speaking at a moderate pace with a friendly, curious tone like a "
         "podcast host. The recording is of very high quality, with the speaker's voice sounding clear and very close up.",
    "B": "Divya's voice is warm, lively and expressive, speaking at a moderate pace like a podcast co-host. The "
         "recording is of very high quality, with the speaker's voice sounding clear and very close up.",
}
HI_EDGE = {"A": "hi-IN-MadhurNeural", "B": "hi-IN-SwaraNeural"}
FOLLOW = {"en": "Follow for more conversations like this!", "hi": "ऐसी और बातचीत के लिए follow करो!"}


def prompt(done_topics: list[str], topic: str | None = None, content: str | None = None,
           script_text: str | None = None, lang: str = "en", instructions: str | None = None) -> str:
    from . import learnreel
    task = learnreel.task_text(done_topics, topic, content, script_text, instructions,
                               "Pick ONE interesting topic people argue or wonder about (tech, AI, science, money, "
                               "careers, everyday life) that suits a two-person conversation.")
    language = ("Write `say` in conversational Devanagari Hindi, keeping English terms in English letters (AI, "
                "server, job, data…). `sub` = the same line transliterated to Roman letters (NOT translated). "
                "No sound tags." if lang == "hi" else
                "Write `say` in natural spoken Indian English; `sub` = same text. You may start a few lines with a "
                "sound tag [laugh] or [chuckle] where it fits (max 3 in the whole script).")
    return f"""You write 60-80 second vertical PODCAST reels: two hosts talk at a studio desk, with an animated
box-and-arrow diagram above them that illustrates what they say.
Host A = Arjun (explains, knows the topic). Host B = Meera (asks the questions the viewer would ask, pushes back,
reacts, sometimes jokes). They sound like friends, not a lecture.

{task}

{language}{config.numbers_rule(lang)}

Rules:
- 10 to 14 lines alternating mostly A/B (a host may speak twice in a row rarely). Each `say` 8-24 words.
  Line 1 is a hook by B or A: a surprising question or claim. End with a clear takeaway, then the LAST line ends with
  exactly: "{FOLLOW[lang]}"
- If the topic is a debate ("good or bad", "worth it or not"), give BOTH sides fairly with concrete examples, then
  a balanced conclusion. Accurate facts only; no personal medical, legal or investment advice.
- `react` (optional) = how the LISTENING host reacts on that line: "shock", "think" or "laugh".
- `show`: the podcast name, 2-4 words ALL CAPS (e.g. "AI CHAI", "MONEY TALKS", "SYSTEM DESIGN CHAI").
- `label`: subject in 1-2 words ALL CAPS ("AI", "TECH", "MONEY", "SCIENCE", "SYSTEM DESIGN").
- `nodes`: 3-6 boxes on a grid with rows 0-1 (only TWO rows) and cols 0-2; `icon` one of: {", ".join(learnreel.ICONS)} or a 1-3
  character symbol ("₹", "%", "?"). `color` one of: {", ".join(learnreel.COLORS)}. `kind` "stack" (can fill up /
  run out) or "card". Labels max 14 chars, English.
- Line `actions` (0-3 per line) happen on a spoken `cue` word copied exactly from that line's `say`: show, connect
  (from,to; optional dashed), glow, note (max 16 chars), pill (a number/short tag), fill, expire (text). A line
  may have no actions (the diagram stays). Show a node before glowing / annotating it.
- title: catchy, one emoji, max 70 chars. cover_text: THUMBNAIL text, 3-6 words, clickbait but TRUE, ONE word in
  *stars* ({"Hinglish in Roman letters" if lang == "hi" else "English"}).
  caption: 2-3 lines {"in Hinglish (Roman letters)" if lang == "hi" else "in English"}, ends with a question. hashtags: 8-10, no @handles.

Return ONLY JSON:
{{"topic": "...", "show": "AI CHAI", "label": "AI", "title": "...", "cover_text": "...", "caption": "...",
 "hashtags": ["#podcast", ...],
 "nodes": [{{"id": "ai", "label": "AI", "icon": "robot", "color": "purple", "row": 0, "col": 1, "kind": "card"}}],
 "scenes": [{{"host": "B", "react": "think", "say": "...", "sub": "...", "actions": [{{"do": "show", "node": "ai", "cue": "..."}}]}}]}}
"""


def build_spec(spec: dict, lang: str = "en") -> dict:
    """Writer spec -> render script (style "podcast"). The diagram uses the learning-video layout, squeezed into
    the area above the studio."""
    from . import learnreel
    spec = dict(spec)
    spec["_no_cta"] = True
    nodes = [dict(n) for n in spec.get("nodes") or [] if isinstance(n, dict)][:6]   # two rows fit above the studio
    for n in nodes:
        try:
            n["row"] = min(1, max(0, int(n.get("row", 0))))
        except (TypeError, ValueError):
            n["row"] = 0
    spec["nodes"] = nodes
    tech = learnreel.build(spec, lang, y_range=(6, 62))
    src_scenes = learnreel.normalize(spec)["scenes"]
    scenes = []
    for k, (sc, src) in enumerate(zip(tech["scenes"], src_scenes)):
        host = src.get("host") if src.get("host") in ("A", "B") else ("B" if k % 2 == 0 else "A")
        out = {"host": host, "say": sc["say"], "sub": sc["sub"], "emphasis": [], "diagram": sc["diagram"]}
        if src.get("react") in ("shock", "think", "laugh"):
            out["react"] = src["react"]
        if k == len(src_scenes) - 1 and "follow" not in sc["say"].lower():
            out["say"] = f"{out['say']} {FOLLOW[lang]}"
            out["sub"] = f"{out['sub']} {FOLLOW[lang]}" if lang == "en" else out["sub"]
        scenes.append(out)
    show = str(spec.get("show") or "TECH CHAI").upper()[:24]
    return {"topic": tech["topic"], "style": "podcast", "show": show, "label": tech["label"], "mood": "learn",
            "track": spec.get("track") or "Chill Wave", "title": tech["title"], "hook_text": "",
            "cover_text": tech.get("cover_text", ""), "cover": {"badge": show, **(spec.get("cover") or {})},
            "target_seconds": 85, "caption": tech["caption"], "hashtags": tech["hashtags"], "lang": lang,
            "scenes": scenes}
