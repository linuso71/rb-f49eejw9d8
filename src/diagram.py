"""Animated explainer diagrams, drawn with Pillow and synced to the narration.

A scene may carry a "diagram" instead of relying on an image:

  "diagram": {
    "keep": false,                       # true = start from the previous scene's finished diagram
    "items": [
      {"id": "ring", "type": "ring", "x": 50, "y": 50, "r": 36},
      {"id": "s1", "type": "server", "label": "S1", "ring": "ring", "angle": 0, "color": "blue", "on": "servers"},
      {"id": "k1", "type": "dot", "label": "K1", "ring": "ring", "angle": 40, "color": "yellow",
       "move_on": "clockwise", "move_angle": 90},
      {"type": "arrow", "from": "k1", "to": "s1", "label": "hash", "on": "lands"},
      {"type": "text", "text": "hash(key) % N", "x": 50, "y": 8, "size": "l"},
      {"type": "cross", "target": "s1", "on": "dies"},
      {"type": "box", "id": "lb", "label": "Load Balancer", "x": 50, "y": 20, "color": "purple"}
    ]
  }

Coordinates are percentages of the diagram area (x across, y down). "angle" is degrees clockwise from 12 o'clock.
Timing keys take a word from the narration: on (appear), move_on (+ move_to [x,y] or move_angle),
color_on (+ color_to), hide_on. Items without "on" appear one after another.
Types: box, server, db, user, cloud, dot, ring, arrow, text, cross, check.
"""
from __future__ import annotations

import json
import math
import zlib
import re
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from . import config

# diagram area on the 1080x1920 frame (between the header and the captions)
AX, AY, AW, AH = 50, 270, 980, 990
S = 2                                   # supersampling factor for smooth edges
G = 1.3                                 # global element scale
POP, HIDE, MOVE, DRAW = 0.35, 0.25, 0.7, 0.45   # animation durations (s)

COLORS = {
    "blue": (59, 130, 246), "green": (34, 197, 94), "red": (239, 68, 68), "yellow": (250, 204, 21),
    "purple": (168, 85, 247), "orange": (249, 115, 22), "gray": (100, 116, 139), "white": (241, 245, 249),
    "cyan": (6, 182, 212), "pink": (236, 72, 153),
}
PANEL = (15, 23, 42)
TYPES = {"box", "server", "db", "user", "cloud", "dot", "ring", "arrow", "text", "cross", "check", "sticker", "burst",
         "bubble", "photo", "label", "card", "curve", "note", "pill", "stack", "group"}
DEV_TYPES = {"term", "title", "code", "seq", "counter", "bar", "grid", "chips"}
FLOW_TYPES = {"card", "curve", "note", "pill", "stack", "group"} | DEV_TYPES
TYPES |= DEV_TYPES
PHOTOS: dict = {}     # key -> RGB image for "photo" items (scrapbook polaroids), filled by render.py
STICKERS: dict = {}   # name -> RGBA cut-out (or list of poses), filled by render.py
ENTER = 0.55                             # slide-in duration for stickers
BURST = 1.4                              # particle burst lifetime
BEAT = 2.0                               # beats per second for motion "beat" (render.py sets it for songs)

_font_cache: dict = {}


def font(size: int, display: bool = False) -> ImageFont.FreeTypeFont:
    if config.LANG == "hi":
        path = config.FONT_HINDI
    else:
        path = config.FONT_DISPLAY if display else config.FONT_BOLD
    size = max(4, int(size))
    key = (str(path), size)
    if key not in _font_cache:
        _font_cache[key] = ImageFont.truetype(str(path), size)
    return _font_cache[key]


def col(name, default="white"):
    if isinstance(name, (list, tuple)) and len(name) == 3:
        return tuple(name)
    return COLORS.get(str(name).lower(), COLORS[default])


def _clean(w: str) -> str:
    return re.sub(r"[^\wऀ-ॿ]", "", w.lower())


def ease_out_back(p: float) -> float:
    c1 = 1.70158
    return 1 + (c1 + 1) * (p - 1) ** 3 + c1 * (p - 1) ** 2


def ease_in_out(p: float) -> float:
    p = min(max(p, 0.0), 1.0)
    return 0.5 - 0.5 * math.cos(math.pi * p)


def lerp(a, b, t):
    return a + (b - a) * t


def mix(c1, c2, t):
    return tuple(int(lerp(a, b, t)) for a, b in zip(c1, c2))


# ---- timing ----------------------------------------------------------------------

class Timeline:
    """Maps cue words to times within the scene, using the TTS word timings."""

    def __init__(self, words: list[dict], dur: float, start_after: float = 0.0):
        self.words, self.dur, self.start_after = words, dur, start_after

    def at(self, cue) -> float | None:
        if cue is None or cue == "":
            return None
        if isinstance(cue, (int, float)):
            return max(self.start_after, float(cue))
        first = _clean(str(cue).split()[0]) if str(cue).split() else ""
        if not first:
            return None
        for w in self.words:
            if w["start"] >= self.start_after - 0.05 and _clean(w["w"]).startswith(first):
                return w["start"]
        for w in self.words:  # cue was spoken before start_after (e.g. during the hook)
            if _clean(w["w"]).startswith(first):
                return max(w["start"], self.start_after)
        return None


def resolve(items: list[dict], tl: Timeline, carried: int) -> list[dict]:
    """Attach absolute times; items without a cue appear in sequence."""
    out = []
    auto = [i for i, it in enumerate(items) if i >= carried and tl.at(it.get("on")) is None]
    span = max(0.6, (tl.dur - tl.start_after) * 0.55)
    for i, it in enumerate(items):
        it = dict(it)
        if i < carried:
            it["_t"] = -10.0  # already on screen
        else:
            t = tl.at(it.get("on"))
            if t is None:
                k = auto.index(i)
                t = tl.start_after + 0.15 + span * k / max(1, len(auto))
            it["_t"] = t
        it["_move_t"] = tl.at(it.get("move_on")) if ("move_to" in it or "move_angle" in it) else None
        it["_color_t"] = tl.at(it.get("color_on")) if "color_to" in it else None
        it["_hide_t"] = tl.at(it.get("hide_on"))
        for key, cue in (("_glow_t", "glow_on"), ("_flow_t", "flow_on"), ("_fill_t", "fill_on"), ("_seal_t", "seal_on"),
                         ("_hl_t", "hl_on")):
            v = tl.at(it.get(cue)) if it.get(cue) is not None else None
            if v is not None:
                it[key] = v
        out.append(it)
    return out


def final_state(items: list[dict]) -> list[dict]:
    """The diagram as it looks at the end of a scene, for "keep": true in the next one."""
    done = []
    for it in items:
        if it.get("_hide_t") is not None:
            continue
        it = {k: v for k, v in it.items() if not k.startswith("_") and k not in ("on", "hide_on")}
        if "move_to" in it:
            it["x"], it["y"] = it.pop("move_to")
            it.pop("ring", None)
        if "move_angle" in it:
            it["angle"] = it.pop("move_angle")
        it.pop("move_on", None)
        if "color_to" in it:
            it["color"] = it.pop("color_to")
        it.pop("color_on", None)
        for cue in ("glow_on", "flow_on", "fill_on"):
            it.pop(cue, None)
        if it.pop("seal_on", None) is not None:
            it["sealed"] = True
        done.append(it)
    return done


# ---- geometry ----------------------------------------------------------------------

import threading
_CAM = threading.local()   # per render thread: camera top (in % of the area height) for panning tall diagrams


def px(x, y):
    return AW * x / 100 * S, AH * (y - getattr(_CAM, "y", 0.0)) / 100 * S


def item_pos(it: dict, by_id: dict, t: float):
    """Current centre (canvas px) of an item, following ring placement and moves."""
    def base(itm, angle=None, xy=None):
        if xy is not None:
            return px(*xy)
        if itm.get("ring") and itm["ring"] in by_id:
            r = by_id[itm["ring"]]
            cx, cy = px(r.get("x", 50), r.get("y", 50))
            rad = AW * r.get("r", 35) / 100 * S
            a = math.radians((angle if angle is not None else itm.get("angle", 0)) - 90)
            return cx + rad * math.cos(a), cy + rad * math.sin(a)
        return px(itm.get("x", 50), itm.get("y", 50))

    mt = it.get("_move_t")
    if mt is None or t < mt:
        return base(it)
    p = ease_in_out((t - mt) / MOVE)
    if "move_angle" in it and it.get("ring"):
        a0, a1 = it.get("angle", 0), it["move_angle"]
        if a1 < a0:
            a1 += 360  # always travel clockwise around the ring
        return base(it, angle=lerp(a0, a1, p))
    x0, y0 = base(it)
    x1, y1 = base(it, xy=it["move_to"])
    return lerp(x0, x1, p), lerp(y0, y1, p)


def item_radius(it: dict) -> float:
    return {"dot": 26, "server": 82, "db": 80, "user": 70, "cloud": 90, "box": 70}.get(it.get("type"), 60) * S * G


# ---- drawing ----------------------------------------------------------------------

def label_below(d, cx, top, text, size=34, color=(241, 245, 249)):
    if not text:
        return
    f = font(size * S)
    while f.getlength(text) > 300 * S and size > 22:
        size -= 2
        f = font(size * S)
    d.text((cx, top), text, font=f, fill=color, anchor="ma", stroke_width=3 * S, stroke_fill=(0, 0, 0))


def draw_item(d: ImageDraw.ImageDraw, it: dict, c, cx, cy, s: float, by_id, t):
    k = s * S * G
    s = s * G
    typ = it.get("type")
    label = str(it.get("label", ""))
    if typ == "box":
        f = font(int(40 * k))
        w = max(220 * k, f.getlength(label) + 70 * k)
        h = 104 * k
        d.rounded_rectangle([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], radius=24 * k,
                            fill=mix(PANEL, c, 0.28), outline=c, width=max(1, int(5 * k)))
        d.text((cx, cy), label, font=f, fill=(255, 255, 255), anchor="mm")
    elif typ == "server":
        w, h = 140 * k, 128 * k
        d.rounded_rectangle([cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2], radius=16 * k,
                            fill=(30, 41, 59), outline=c, width=max(1, int(5 * k)))
        for j in range(3):
            y = cy - h / 2 + (22 + j * 34) * k
            d.rounded_rectangle([cx - w / 2 + 16 * k, y, cx + w / 2 - 16 * k, y + 22 * k], radius=6 * k,
                                fill=mix((30, 41, 59), c, 0.35))
            d.ellipse([cx + w / 2 - 40 * k, y + 6 * k, cx + w / 2 - 30 * k, y + 16 * k], fill=c)
        label_below(d, cx, cy + h / 2 + 10 * k, label, int(36 * s))
    elif typ == "db":
        w, h, e = 128 * k, 138 * k, 34 * k
        top, bot = cy - h / 2, cy + h / 2
        body = mix(PANEL, c, 0.35)
        d.rectangle([cx - w / 2, top + e / 2, cx + w / 2, bot - e / 2], fill=body)
        d.ellipse([cx - w / 2, bot - e, cx + w / 2, bot], fill=body, outline=c, width=max(1, int(5 * k)))
        d.rectangle([cx - w / 2 + 3 * k, top + e / 2, cx + w / 2 - 3 * k, bot - e / 2], fill=body)
        d.line([cx - w / 2, top + e / 2, cx - w / 2, bot - e / 2], fill=c, width=max(1, int(5 * k)))
        d.line([cx + w / 2, top + e / 2, cx + w / 2, bot - e / 2], fill=c, width=max(1, int(5 * k)))
        d.ellipse([cx - w / 2, top, cx + w / 2, top + e], fill=mix(PANEL, c, 0.55), outline=c,
                  width=max(1, int(5 * k)))
        label_below(d, cx, bot + 10 * k, label, int(36 * s))
    elif typ == "user":
        r = 30 * k
        d.ellipse([cx - r, cy - 62 * k, cx + r, cy - 62 * k + 2 * r], fill=c)
        d.pieslice([cx - 62 * k, cy + 4 * k, cx + 62 * k, cy + 120 * k], 180, 360, fill=c)
        label_below(d, cx, cy + 70 * k, label, int(36 * s))
    elif typ == "cloud":
        fill = mix(PANEL, c, 0.35)
        for ox, oy, r in [(-60, 10, 46), (0, -18, 62), (62, 8, 48), (-25, 30, 40), (30, 32, 40)]:
            d.ellipse([cx + (ox - r) * k, cy + (oy - r) * k, cx + (ox + r) * k, cy + (oy + r) * k], fill=fill)
        f = font(int(34 * k))
        d.text((cx, cy + 6 * k), label, font=f, fill=(255, 255, 255), anchor="mm")
    elif typ == "dot":
        r = 24 * k
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=c, outline=(255, 255, 255), width=max(1, int(4 * k)))
        if label:
            f = font(int(30 * k))
            d.text((cx, cy - r - 8 * k), label, font=f, fill=c, anchor="mb",
                   stroke_width=3 * S, stroke_fill=(0, 0, 0))
    elif typ == "ring":
        rad = AW * it.get("r", 35) / 100 * S * (s / G)
        for wdt, shade in [(26, 0.18), (14, 0.4), (6, 1.0)]:
            d.ellipse([cx - rad, cy - rad, cx + rad, cy + rad], outline=mix(PANEL, c, shade),
                      width=int(wdt * S))
    elif typ == "text":
        size = {"s": 38, "m": 52, "l": 72, "xl": 96}.get(it.get("size", "m"), 52)
        txt = str(it.get("text", label))
        max_w = 2 * min(cx, AW * S - cx) - 24 * S       # keep text inside the area
        px_size = size * k
        f = font(int(px_size), display=size >= 72)
        while f.getlength(txt) > max_w and px_size > 20 * S:
            px_size *= 0.92
            f = font(int(px_size), display=size >= 72)
        d.text((cx, cy), txt, font=f, fill=c, anchor="mm",
               stroke_width=4 * S, stroke_fill=(0, 0, 0))
    elif typ in ("cross", "check"):
        r = 70 * k
        wdt = max(1, int(16 * k))
        if typ == "cross":
            d.line([cx - r, cy - r, cx + r, cy + r], fill=c, width=wdt)
            d.line([cx - r, cy + r, cx + r, cy - r], fill=c, width=wdt)
        else:
            d.line([cx - r, cy, cx - r * 0.25, cy + r * 0.7, cx + r, cy - r * 0.8], fill=c, width=wdt,
                   joint="curve")


def draw_arrow(d, it, by_id, items_state, t, c):
    a, b = by_id.get(it.get("from")), by_id.get(it.get("to"))
    if not a or not b or a["id"] not in items_state or b["id"] not in items_state:
        return
    p = min(1.0, max(0.0, (t - it["_t"]) / DRAW))
    if p <= 0:
        return
    (x0, y0), (x1, y1) = items_state[a["id"]], items_state[b["id"]]
    ang = math.atan2(y1 - y0, x1 - x0)
    ra, rb = item_radius(a), item_radius(b)
    sx, sy = x0 + ra * math.cos(ang), y0 + ra * math.sin(ang)
    ex, ey = x1 - rb * math.cos(ang), y1 - rb * math.sin(ang)
    ex, ey = lerp(sx, ex, ease_in_out(p)), lerp(sy, ey, ease_in_out(p))
    wdt = int(8 * S)
    if it.get("style") == "dashed":
        L = math.hypot(ex - sx, ey - sy)
        n = max(1, int(L / (34 * S)))
        for j in range(n):
            if j % 2 == 0:
                t0, t1 = j / n, min(1, (j + 1) / n)
                d.line([lerp(sx, ex, t0), lerp(sy, ey, t0), lerp(sx, ex, t1), lerp(sy, ey, t1)], fill=c, width=wdt)
    else:
        d.line([sx, sy, ex, ey], fill=c, width=wdt)
    h = 36 * S
    d.polygon([(ex, ey), (ex - h * math.cos(ang - 0.45), ey - h * math.sin(ang - 0.45)),
               (ex - h * math.cos(ang + 0.45), ey - h * math.sin(ang + 0.45))], fill=c)
    if it.get("label") and p > 0.6:
        f = font(36 * S)
        mx, my = (sx + ex) / 2, (sy + ey) / 2
        tw = f.getlength(it["label"])
        d.rounded_rectangle([mx - tw / 2 - 18 * S, my - 26 * S, mx + tw / 2 + 18 * S, my + 26 * S],
                            radius=26 * S, fill=PANEL, outline=c, width=3 * S)
        d.text((mx, my), it["label"], font=f, fill=(255, 255, 255), anchor="mm")


def render_layer(items: list[dict], t: float, accent) -> tuple[Image.Image | None, tuple]:
    """Diagram layer (AW x AH RGBA) at time t, plus a signature to skip identical frames."""
    by_id = {it["id"]: it for it in items if "id" in it}
    sig, drawn = [], []
    positions = {}
    for it in items:
        if t < it["_t"]:
            continue
        ht = it.get("_hide_t")
        if ht is not None and t >= ht + HIDE:
            continue
        if it.get("sealed") and "_seal_t" not in it:
            it["_seal_t"] = -10.0
        if it["type"] == "burst":
            if t > it["_t"] + BURST:
                continue
            pos = item_pos(it, by_id, t)
            drawn.append((it, col(it.get("color", "yellow")), pos, 1.0))
            sig.append((id(it), round(t, 3)))
            continue
        p = min(1.0, (t - it["_t"]) / POP)
        s = max(0.0, ease_out_back(p)) if it["type"] not in ("arrow", "ring") else 1.0
        if it["type"] == "sticker" and it.get("enter", "pop") != "pop":
            s = 1.0
        if it["type"] == "ring":
            s = ease_in_out(p) * 0.2 + 0.8 if p < 1 else 1.0
        if ht is not None and t >= ht:
            s *= 1 - ease_in_out((t - ht) / HIDE)
        c = col(it.get("color", "yellow" if it["type"] in ("ring", "dot") else "white"))
        if it["type"] == "cross":
            c = col(it.get("color", "red"))
        if it["type"] == "check":
            c = col(it.get("color", "green"))
        if it["type"] in ("ring",) and "color" not in it:
            c = accent
        ct = it.get("_color_t")
        if ct is not None and t >= ct:
            c = mix(c, col(it["color_to"]), ease_in_out((t - ct) / 0.4))
        if it["type"] in ("cross", "check") and it.get("target") in by_id:
            pos = positions.get(it["target"]) or item_pos(by_id[it["target"]], by_id, t)
        else:
            pos = item_pos(it, by_id, t)
        if it["type"] == "sticker":
            if it.get("dance"):
                it["_pose"] = int((t + it.get("_bt0", 0.0)) * BEAT * float(it.get("dance_speed", 1)))
            elif it.get("_talk") is not None:  # gesture poses 1-3 while speaking, idle pose 0 otherwise
                talking = any(s0 <= t < e0 for s0, e0 in it["_talk"])
                it["_pose"] = (1 + int(t / 0.55) % 3) if talking else 0
            pos, extra = sticker_motion(it, pos, t)
            sig.append((id(it), round(t, 3)))
            it["_rot"], it["_sc"] = extra
        if "id" in it:
            positions[it["id"]] = pos
        drawn.append((it, c, pos, s))
        if it["type"] in DEV_TYPES:
            sig.append((id(it), round(t, 3)))
        arrow_p = min(1.0, (t - it["_t"]) / DRAW) if it["type"] == "arrow" else 0
        sig.append((id(it), round(s, 3), round(pos[0], 1), round(pos[1], 1), c, round(arrow_p, 3)))
    if not drawn:
        return None, ()
    canvas = Image.new("RGBA", (AW * S, AH * S), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)
    from . import flow
    for it, c, (cx, cy), s in drawn:   # group frames at the very back
        if it["type"] == "group":
            x0, y0 = px(it.get("x", 5), it.get("y", 5))
            x1, y1 = px(it.get("x", 5) + it.get("w", 50), it.get("y", 5) + it.get("h", 30))
            flow.draw_group(d, it, x0, y0, x1, y1, S)
    for it, c, (cx, cy), s in drawn:
        if it["type"] == "curve":
            flow.draw_curve(d, it, by_id, positions, t, S, G)
    for it, c, (cx, cy), s in drawn:   # rings & arrows first so nodes sit on top
        if it["type"] == "ring":
            draw_item(d, it, c, cx, cy, s, by_id, t)
    for it, c, _, _ in drawn:
        if it["type"] == "arrow":
            draw_arrow(d, it, by_id, positions, t, c)
    for it, c, (cx, cy), s in drawn:
        if it["type"] == "sticker":
            if s > 0.05:
                draw_sticker(canvas, it, cx, cy, s)
            d = ImageDraw.Draw(canvas)
        elif it["type"] == "burst":
            draw_burst(d, it, cx, cy, t, c)
        elif it["type"] == "bubble":
            if s > 0.05:
                t_it = by_id.get(it.get("target"))
                it["_anchor"] = px(t_it.get("x", 50), t_it.get("y", 50)) if t_it else None
                draw_bubble(d, it, cx, cy, s, positions)
        elif it["type"] == "photo":
            if s > 0.05:
                draw_photo(canvas, it, cx, cy, s)
                d = ImageDraw.Draw(canvas)
        elif it["type"] == "label":
            pass  # drawn last, on top of photos and characters
        elif it["type"] == "card" and s > 0.05:
            flow.draw_card(d, it, cx, cy, s, t, S, G)
        elif it["type"] == "stack" and s > 0.05:
            flow.draw_stack(d, it, cx, cy, s, t, S, G)
        elif it["type"] == "note" and s > 0.05:
            flow.draw_note(d, it, cx, cy, s, S)
        elif it["type"] == "pill" and s > 0.05:
            flow.draw_pill(d, it, cx, cy, s, S)
        elif it["type"] in DEV_TYPES and s > 0.05:
            fn = {"title": flow.draw_title, "seq": flow.draw_seq, "counter": flow.draw_counter, "bar": flow.draw_bar,
                  "grid": flow.draw_grid, "chips": flow.draw_chips}.get(it["type"])
            if it["type"] == "term":
                flow.draw_term(d, it, t, S, AW)
            elif it["type"] == "code":
                flow.draw_code(d, it, cx, cy, t, S, G)
            elif fn:
                fn(d, it, cx, cy, t, S)
    for it, c, (cx, cy), s in drawn:
        if it["type"] == "label" and s > 0.05:
            draw_label(d, it, cx, cy, s)
        elif it["type"] not in ("ring", "arrow") and it["type"] not in FLOW_TYPES and s > 0.05:
            draw_item(d, it, c, cx, cy, s, by_id, t)
    return canvas.resize((AW, AH), Image.LANCZOS), tuple(sig)


# ---- cartoon bits: stickers & particle bursts --------------------------------------

def sticker_motion(it: dict, pos, t: float):
    """Slide-in entrance + idle motion. Returns new position and (rotation, scale)."""
    cx, cy = pos
    rot, sc = 0.0, 1.0
    enter = it.get("enter", "pop")
    if enter != "pop":
        p = min(1.0, max(0.0, (t - it["_t"]) / ENTER))
        k = 1 - ease_out_back(p)  # 1 → 0 with a little overshoot
        dist = {"left": (-1, 0), "right": (1, 0), "top": (0, -1), "bottom": (0, 1)}.get(enter, (0, 0))
        cx += dist[0] * k * AW * S * 0.9
        cy += dist[1] * k * AH * S * 0.9
    live = max(0.0, t - it["_t"])
    for s0, e0 in it.get("_talk", ()):  # while speaking: a slow, natural lean and a slight lift
        if s0 <= t < e0:
            rot += 2.5 * math.sin(2 * math.pi * 0.7 * (t - s0))
            cy -= 6 * S * abs(math.sin(math.pi * 0.9 * (t - s0)))
            break
    m = it.get("motion", "float")
    tb = t + it.get("_bt0", 0.0)  # time on the song's beat grid
    if m == "beat":  # hop on every beat with a little squash & stretch
        ph = (tb * BEAT) % 1.0
        cy -= math.sin(math.pi * ph) * 40 * S
        sc = 1 + 0.06 * math.cos(2 * math.pi * ph)
        rot = 4 * math.sin(math.pi * tb * BEAT)
    elif m == "bounce":
        cy -= abs(math.sin(math.pi * 1.6 * live)) * 34 * S
    elif m == "float":
        cy += math.sin(2 * math.pi * 0.5 * live + hash(it.get("id", "")) % 7) * 14 * S
    elif m == "wobble":
        rot = math.sin(2 * math.pi * 1.1 * live) * 7
    elif m == "shake":
        cx += math.sin(2 * math.pi * 11 * live) * 9 * S
        rot = math.sin(2 * math.pi * 7 * live) * 3
    elif m == "spin":
        rot = -live * 220
    elif m == "pulse":
        sc = 1 + 0.06 * math.sin(2 * math.pi * 1.4 * live)
    return (cx, cy), (rot, sc)


_sticker_cache: dict = {}
_TOPS: dict = {}   # sticker id -> (x, y of the head top) as drawn in the current frame


def draw_sticker(canvas: Image.Image, it: dict, cx, cy, s: float):
    img = STICKERS.get(it.get("sticker", ""))
    if img is None:
        return
    if isinstance(img, list):  # pose set: change pose on every beat when dancing
        img = img[(it.get("_pose", 0)) % len(img)]
    target = AW * S * it.get("w", 40) / 100 * s * it.get("_sc", 1.0)
    w = int(target)
    if isinstance(STICKERS.get(it.get("sticker", "")), list):
        # pose sets share one canvas as wide as the widest pose (arms out), so size them by HEIGHT:
        # "w" means the figure stands about 1.7x that tall, whatever pose it is in
        w = int(min(target * 2.1 * img.width / max(1, img.height), target * 2.2))
    if w < 4:
        return
    key = (id(img), w, bool(it.get("flip")))
    if key not in _sticker_cache:
        im = img.resize((w, max(1, int(img.height * w / img.width))), Image.BILINEAR)
        _sticker_cache[key] = im.transpose(Image.FLIP_LEFT_RIGHT) if it.get("flip") else im
        if len(_sticker_cache) > 400:
            _sticker_cache.pop(next(iter(_sticker_cache)))
    im = _sticker_cache[key]
    rot = it.get("_rot", 0.0)
    if abs(rot) > 0.3:
        im = im.rotate(rot, resample=Image.BILINEAR, expand=True)
    # never let the figure (plus its name tag) run off the frame
    tag_h = 64 * S if it.get("name") else 0
    cy = min(cy, canvas.height - im.height / 2 - tag_h - 4 * S)
    cy = max(cy, im.height / 2)
    cx = min(max(cx, im.width / 2), canvas.width - im.width / 2)
    canvas.alpha_composite(im, (int(cx - im.width / 2), int(cy - im.height / 2)))
    _TOPS[it.get("id", "")] = (cx, cy - im.height / 2 + 24 * S)  # top of the figure (inside the sticker outline)
    if it.get("name") and s > 0.6:  # name tag pill under the character
        d = ImageDraw.Draw(canvas)
        f = font(int(38 * S))
        txt = str(it["name"]).upper()
        tw = f.getlength(txt)
        y = cy + im.height / 2 - 6 * S
        colr = col(it.get("tag_color", "orange"))
        d.rounded_rectangle([cx - tw / 2 - 20 * S, y, cx + tw / 2 + 20 * S, y + 58 * S], radius=12 * S,
                            fill=colr, outline=(30, 20, 10), width=3 * S)
        d.text((cx, y + 29 * S), txt, font=f, fill=(255, 255, 255), anchor="mm",
               stroke_width=2 * S, stroke_fill=(30, 20, 10))


def draw_bubble(d, it, cx, cy, s, positions):
    """Comic speech bubble; the tail points at the speaking sticker ("target")."""
    text = str(it.get("text", ""))
    size = int(44 * S * s)
    f = font(size)
    maxw = it.get("maxw", 520) * S * s
    words, lines, cur = text.split(), [], ""
    for w in words:
        trial = (cur + " " + w).strip()
        if cur and f.getlength(trial) > maxw:
            lines.append(cur)
            cur = w
        else:
            cur = trial
    if cur:
        lines.append(cur)
    lh = size * 1.25
    tw = max(f.getlength(l) for l in lines) if lines else 0
    w, h = tw + 64 * S * s, lh * len(lines) + 44 * S * s
    cx = min(max(cx, w / 2 + 8 * S), AW * S - w / 2 - 8 * S)          # keep the bubble inside the frame
    cy = min(max(cy, h / 2 + 30 * S), AH * S - h / 2 - 8 * S)
    x0, y0 = cx - w / 2, cy - h / 2
    # FIXED tail: worked out from where the speaker is placed in the layout (not where it sways each frame),
    # so it never wobbles or flips sides
    anchor = it.get("_anchor")            # (x, y) of the speaker's layout position, set in render_layer
    tail = None
    if anchor:
        ax, ay = anchor
        if it.get("side"):                # bubble beside the speaker: tail on the edge facing them
            to_left = ax < cx
            ex = x0 if to_left else x0 + w
            ey = y0 + h * 0.62
            reach = 58 * S * s
            tail = [(ex, ey - 20 * S * s), (ex, ey + 20 * S * s), (ex - reach if to_left else ex + reach, ey + 30 * S * s)]
        else:                             # bubble above the speaker: short tail down, leaning towards them
            bx = min(max(ax, x0 + 60 * S), x0 + w - 60 * S)
            by = y0 + h
            tail = [(bx - 24 * S * s, by), (bx + 24 * S * s, by), (bx + (ax - bx) * 0.15, by + 52 * S * s)]
        d.polygon(tail, fill=(255, 255, 255), outline=(20, 20, 20))
        d.line([tail[0], tail[2], tail[1]], fill=(20, 20, 20), width=int(5 * S * s))
    d.rounded_rectangle([x0, y0, x0 + w, y0 + h], radius=int(36 * S * s), fill=(255, 255, 255),
                        outline=(20, 20, 20), width=int(5 * S * s))
    if tail:  # hide the tail's base line inside the bubble
        d.line([tail[0], tail[1]], fill=(255, 255, 255), width=int(9 * S * s))
    for k, line in enumerate(lines):
        d.text((cx, y0 + 22 * S * s + lh * (k + 0.5)), line, font=f, fill=(20, 20, 20), anchor="mm")
    if it.get("speaker"):
        sf = font(int(28 * S * s))
        st = str(it["speaker"]).upper()
        sw = sf.getlength(st)
        colr = col(it.get("tag_color", "red"))
        d.rounded_rectangle([cx - sw / 2 - 16 * S * s, y0 - 22 * S * s, cx + sw / 2 + 16 * S * s, y0 + 22 * S * s],
                            radius=10 * S * s, fill=colr, outline=(20, 20, 20), width=int(3 * S * s))
        d.text((cx, y0), st, font=sf, fill=(255, 255, 255), anchor="mm")


_photo_cache: dict = {}


def draw_photo(canvas: Image.Image, it: dict, cx, cy, s: float):
    """Scrapbook polaroid: white frame, caption strip, a piece of tape, slight tilt, soft shadow."""
    img = PHOTOS.get(it.get("image", ""))
    if img is None:
        return
    w = int(AW * S * it.get("w", 46) / 100 * s)
    if w < 8:
        return
    key = (it.get("image"), w, it.get("label", ""), it.get("rot", 0))
    if key not in _photo_cache:
        pad, bottom = int(w * 0.05), int(w * 0.17)
        inner = img.resize((w - 2 * pad, w - 2 * pad), Image.LANCZOS)
        card = Image.new("RGBA", (w, w - 2 * pad + pad + bottom), (250, 247, 238, 255))
        card.paste(inner, (pad, pad))
        cd = ImageDraw.Draw(card)
        if it.get("label"):  # caption shrinks (and wraps to 2 lines) so it always fits inside the polaroid
            txt = str(it["label"]).upper()
            size = int(bottom * 0.42)
            lines = [txt]
            while size > 10:
                lf = font(size)
                if lf.getlength(txt) <= w * 0.88:
                    lines = [txt]
                    break
                words = txt.split()
                if len(words) > 1:
                    cut = max(1, len(words) // 2)
                    two = [" ".join(words[:cut]), " ".join(words[cut:])]
                    if max(lf.getlength(x) for x in two) <= w * 0.88 and size <= bottom * 0.34:
                        lines = two
                        break
                size -= 2
            lf = font(size)
            lh = size * 1.1
            y0 = w - pad + bottom * 0.45 - lh * (len(lines) - 1) / 2
            for k, line in enumerate(lines):
                cd.text((w / 2, y0 + k * lh), line, font=lf, fill=(60, 45, 30), anchor="mm")
        tape = Image.new("RGBA", (int(w * 0.32), int(w * 0.09)), (235, 220, 160, 190))
        out = Image.new("RGBA", (card.width + 40, card.height + 60), (0, 0, 0, 0))
        sh = Image.new("RGBA", card.size, (0, 0, 0, 110))
        out.alpha_composite(sh, (26, 40))
        out.alpha_composite(card, (20, 30))
        out.alpha_composite(tape.rotate(-4, expand=True), (int(out.width / 2 - tape.width / 2), 8))
        out = out.rotate(it.get("rot", 0), resample=Image.BICUBIC, expand=True)
        _photo_cache[key] = out
        if len(_photo_cache) > 300:
            _photo_cache.pop(next(iter(_photo_cache)))
    out = _photo_cache[key]
    canvas.alpha_composite(out, (int(cx - out.width / 2), int(cy - out.height / 2)))


def draw_label(d, it, cx, cy, s):
    """Dark scrapbook label (scene titles, captions on the page)."""
    txt = str(it.get("text", ""))
    f = font(int(it.get("size", 34) * S * s))
    tw = f.getlength(txt)
    pad = 20 * S * s
    bg = col(it.get("bg", "white")) if it.get("bg") else (35, 28, 22)
    d.rectangle([cx - tw / 2 - pad, cy - 30 * S * s, cx + tw / 2 + pad, cy + 30 * S * s], fill=bg)
    d.text((cx, cy), txt, font=f, fill=col(it.get("color", "white")) if it.get("color") else (245, 232, 200),
           anchor="mm")


# ---- whole-frame effects: ambient particles, circle wipe, beat zoom -----------------

def ambient(frame: Image.Image, kind: str, t: float, seed: int) -> None:
    """Soft floating decorations drawn straight onto the frame."""
    import random as _r
    layer = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    rnd = _r.Random(seed)
    W_, H_ = frame.size
    for k in range(14):
        speed = rnd.uniform(70, 150)
        x = rnd.uniform(40, W_ - 40) + 30 * math.sin(t * rnd.uniform(0.8, 1.6) + k)
        y = (rnd.uniform(0, H_) - t * speed) % (H_ + 200) - 100
        sz = rnd.uniform(26, 48)
        a = int(rnd.uniform(110, 190))
        colr = rnd.choice([(255, 255, 255), (255, 240, 150), (255, 200, 230)]) + (a,)
        kd = kind if kind != "mix" else rnd.choice(["notes", "stars", "hearts"])
        if kd == "notes":
            d.ellipse([x - sz * 0.45, y + sz * 0.5, x + sz * 0.25, y + sz * 0.95], fill=colr)
            d.rectangle([x + sz * 0.16, y - sz * 0.5, x + sz * 0.27, y + sz * 0.75], fill=colr)
            d.polygon([(x + sz * 0.27, y - sz * 0.5), (x + sz * 0.7, y - sz * 0.25), (x + sz * 0.27, y - sz * 0.1)],
                      fill=colr)
        elif kd == "stars":
            r1, r2 = sz * 0.6, sz * 0.25
            ang0 = t * 1.5 + k
            pts = [(x + (r1 if j % 2 == 0 else r2) * math.cos(ang0 + j * math.pi / 5),
                    y + (r1 if j % 2 == 0 else r2) * math.sin(ang0 + j * math.pi / 5)) for j in range(10)]
            d.polygon(pts, fill=colr)
        elif kd == "hearts":
            r = sz * 0.3
            d.ellipse([x - 2 * r, y - r, x, y + r], fill=colr)
            d.ellipse([x, y - r, x + 2 * r, y + r], fill=colr)
            d.polygon([(x - 2 * r, y + r * 0.2), (x + 2 * r, y + r * 0.2), (x, y + 2.4 * r)], fill=colr)
        else:  # bubbles
            d.ellipse([x - sz * 0.5, y - sz * 0.5, x + sz * 0.5, y + sz * 0.5], outline=colr, width=4)
    frame.alpha_composite(layer)


def iris(frame: Image.Image, t: float, color, dur: float = 0.3) -> None:
    """Circle wipe at the start of a scene: a coloured cover with a growing hole."""
    if t >= dur:
        return
    p = ease_in_out(t / dur)
    W_, H_ = frame.size
    r = p * math.hypot(W_, H_) / 2
    cover = Image.new("L", frame.size, 255)
    ImageDraw.Draw(cover).ellipse([W_ / 2 - r, H_ * 0.42 - r, W_ / 2 + r, H_ * 0.42 + r], fill=0)
    frame.paste(tuple(color) + (255,), (0, 0), cover)


def beat_zoom(frame: Image.Image, t: float) -> Image.Image:
    ph = (t * BEAT) % 1.0
    z = 1 + 0.03 * max(0.0, 1 - ph / 0.35) ** 2
    if z <= 1.001:
        return frame
    W_, H_ = frame.size
    cw, ch = W_ / z, H_ / z
    return frame.resize((W_, H_), Image.BILINEAR, box=((W_ - cw) / 2, (H_ - ch) / 2, (W_ + cw) / 2, (H_ + ch) / 2))


PARTY = [(250, 204, 21), (239, 68, 68), (59, 130, 246), (34, 197, 94), (236, 72, 153), (255, 255, 255)]


def draw_burst(d, it, cx, cy, t, c):
    """Confetti (falls) or sparkles (twinkle outwards), seeded so every frame agrees."""
    age = t - it["_t"]
    n = int(it.get("count", 26))
    rnd = __import__("random").Random(hash(it.get("id", "b")) & 0xFFFF)
    sparkle = it.get("kind", "confetti") == "sparkle"
    for _ in range(n):
        a = rnd.uniform(0, 2 * math.pi)
        v = rnd.uniform(380, 900) * S
        size = rnd.uniform(9, 18) * S
        colr = c if sparkle else rnd.choice(PARTY)
        x = cx + math.cos(a) * v * age
        y = cy + math.sin(a) * v * age + (0 if sparkle else 900 * S * age * age)
        fade = max(0.0, 1 - age / BURST)
        r = size * (fade if sparkle else 1)
        if r < 1:
            continue
        if sparkle:  # four-point star
            d.polygon([(x, y - 2.2 * r), (x + 0.5 * r, y - 0.5 * r), (x + 2.2 * r, y), (x + 0.5 * r, y + 0.5 * r),
                       (x, y + 2.2 * r), (x - 0.5 * r, y + 0.5 * r), (x - 2.2 * r, y), (x - 0.5 * r, y - 0.5 * r)],
                      fill=colr)
        else:
            ang = a + age * 9
            pts = [(x + r * math.cos(ang + q), y + r * 0.55 * math.sin(ang + q)) for q in (0, 1.6, 3.14, 4.7)]
            d.polygon(pts, fill=colr)


def validate(diagram: dict) -> dict:
    items = []
    for n, it in enumerate(diagram.get("items") or []):
        if not isinstance(it, dict):
            continue
        if it.get("type") not in TYPES and not ("id" in it and "type" not in it):
            continue  # unknown type (typeless items with an id are updates to carried items)
        it = dict(it)
        if "id" not in it:   # unique per content: a kept scene's new items must not overwrite carried ones
            it["id"] = f"_{n}_{zlib.crc32(json.dumps(it, sort_keys=True, default=str).encode()):08x}"
        for k in ("x", "y"):
            if k in it:
                it[k] = min(98.0, max(2.0, float(it[k])))
        items.append(it)
    return {"keep": bool(diagram.get("keep")), "items": items}


def compose(prev_items: list[dict], spec: dict) -> tuple[list[dict], int]:
    """Carried items (if keep) + new ones. A new item reusing a carried id updates it in place
    (e.g. recolour or move a key that is already on screen)."""
    if not spec["keep"]:
        return [it for it in spec["items"] if "type" in it], 0
    base = [dict(it) for it in prev_items]
    idx = {it["id"]: n for n, it in enumerate(base) if "id" in it}
    new = []
    for it in spec["items"]:
        if "type" not in it and it.get("id") not in idx:
            continue  # update for an item that isn't on screen
        if it.get("id") in idx:
            upd = {k: v for k, v in it.items() if k not in ("on", "type")}
            base[idx[it["id"]]].update(upd)
        else:
            new.append(it)
    return base + new, len(base)


def frames(bg: Image.Image, diagram: dict, prev_items: list[dict], words: list[dict], dur: float,
           accent, start_after: float = 0.0, fx: dict | None = None):
    """Yield frames for a diagram scene. fx (optional): {"ambient": "notes|stars|hearts|bubbles|mix",
    "wipe": rgb, "beat_zoom": bool, "seed": int}."""
    fx = fx or {}
    spec = validate(diagram)
    all_items, n_carried = compose(prev_items, spec)
    items = resolve(all_items, Timeline(words, dur, start_after), n_carried)
    talk = [(w["start"], w["end"] + 0.05) for w in words]
    for it in items:
        if it.get("type") == "sticker":
            it["_bt0"] = fx.get("beat_shift", 0.0)
            it["_talk"] = talk if it.get("talk") else []
    n = round(dur * config.FPS)
    last_sig, last_frame = None, None
    has_flow = any(it.get("type") in ("curve", "card", "stack") for it in items)
    dynamic = callable(bg) or fx.get("ambient") or fx.get("beat_zoom") or has_flow
    cam_to = float((diagram.get("camera") or {}).get("y", fx.get("cam_from", 0.0)))
    cam_from = float(fx.get("cam_from", cam_to))
    for f in range(n):
        t = f / config.FPS
        _CAM.y = cam_from + (cam_to - cam_from) * ease_in_out(min(1.0, t / 0.9))   # smooth pan at scene start
        layer, sig = render_layer(items, t, accent)
        if not dynamic and t >= 0.3 and sig == last_sig and last_frame is not None:
            yield last_frame
            continue
        frame = bg(t) if callable(bg) else bg.copy()
        if fx.get("ambient"):
            ambient(frame, fx["ambient"], t, fx.get("seed", 0))
        if layer is not None:
            frame.alpha_composite(layer, (AX, AY))
        if fx.get("beat_zoom"):
            frame = beat_zoom(frame, t + fx.get("beat_shift", 0.0))
        if fx.get("wipe") is not None:
            iris(frame, t, fx["wipe"])
        last_sig, last_frame = sig, frame
        yield frame
    return final_state(items)
