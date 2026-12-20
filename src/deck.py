"""Landscape slide-deck videos (1920x1080, YouTube long-form): narrated "PPT" screens.

A deck script is JSON (see scripts/deck/*.json):

{
  "title": "YouTube title", "lang": "hi", "voice": "hi-IN-MadhurNeural", "rate": "+0%",
  "footer": "Life Systems", "music": ["Deliberate Thought", "Wallpaper"],
  "description": "YouTube description (chapters + music credit are added)",
  "slides": [
    {"layout": "cover" | "section" | "center",           # center is the default
     "chapter": "Intro",                                 # starts a YouTube chapter here
     "kicker": "MOVE 1",                                 # small pill, top left
     "heading": "See your whole life", "mark": "whole life",   # mark = words underlined in the heading
     "sub": "one line under the heading",
     "say": "narration for this slide",
     "body": {"type": "bullets", "items": [{"text": "Too vague", "on": "vague"}, "Too big"]}
            # or a list of blocks, placed side by side
    }
  ]
}

Items in a block appear one by one, like PPT click-builds. An item's "on" is a word from the narration: the item
appears when that word is spoken (edge-tts word timings). Items without "on" are spread over the narration.

Block types: bullets, steps, pills, cycle, wheel, big, cards, checks, streak, letters, meter, timeline, quote, duo,
image. See the builders below for their fields.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import math
import re
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import config, music, tts

W, H, FPS = 1920, 1080, 30
S = 2                     # supersampling for smooth shapes (layers are drawn at 2x, then scaled down once)
SR = 24000
TRANS = 0.45              # crossfade between slides (s)

# ---- theme ---------------------------------------------------------------------------------------------------------
BG = (246, 241, 232)
DARK = (27, 45, 66)
INK = (30, 41, 59)
CREAM = (250, 246, 238)
MUTED = (118, 120, 128)
FAINT = (222, 214, 200)
CARD = (255, 253, 249)
GOLD = (233, 180, 64)
COLORS = {
    "teal": (36, 138, 126), "coral": (226, 106, 74), "gold": GOLD, "navy": (44, 72, 110),
    "plum": (128, 88, 160), "green": (72, 150, 92), "sky": (70, 140, 200), "rose": (210, 98, 140),
    "red": (204, 70, 60), "ink": INK, "muted": MUTED,
}
CYCLE = ["teal", "coral", "gold", "plum", "sky", "green", "rose", "navy"]


def col(name, default="teal"):
    if isinstance(name, (list, tuple)):
        return tuple(name)
    return COLORS.get(name or default, COLORS[default])


def tint(c, k=0.82):
    """Light version of a colour (mixed with the card colour)."""
    return tuple(int(a * (1 - k) + b * k) for a, b in zip(c, CARD))


def shade(c, k=0.25):
    return tuple(int(a * (1 - k)) for a in c)


# ---- fonts ---------------------------------------------------------------------------------------------------------
FACES = {"head": "NotoSerifDisplay-Bold.ttf", "serif": "NotoSerif-SemiBold.ttf", "body": "Montserrat-SemiBold.ttf",
         "bold": "Montserrat-ExtraBold.ttf", "deva": "Mukta-ExtraBold.ttf"}
DEVA = re.compile("[\u0900-\u097F]")
_FC: dict = {}


def font(kind: str, size: float, text: str = "") -> ImageFont.FreeTypeFont:
    """A font at 2x size. Devanagari text switches to Mukta."""
    if DEVA.search(text or ""):
        kind = "deva"
    key = (kind, int(size))
    if key not in _FC:
        _FC[key] = ImageFont.truetype(str(config.FONTS / FACES[kind]), int(size * S))
    return _FC[key]


def tw(text: str, f) -> float:
    """Text width at 1x."""
    return f.getlength(text) / S


def wrap(text: str, f, max_w: float) -> list[str]:
    lines, cur = [], ""
    for w in str(text).split():
        cand = (cur + " " + w).strip()
        if cur and tw(cand, f) > max_w:
            lines.append(cur)
            cur = w
        else:
            cur = cand
    if cur:
        lines.append(cur)
    return lines or [""]


# ---- drawing at 2x with a 1x API ------------------------------------------------------------------------------------
class Canvas:
    def __init__(self, w: float, h: float):
        self.w, self.h = int(math.ceil(w)), int(math.ceil(h))
        self.im = Image.new("RGBA", (self.w * S, self.h * S), (0, 0, 0, 0))
        self.d = ImageDraw.Draw(self.im)

    @staticmethod
    def _s(*v):
        return [int(round(x * S)) for x in v]

    def rect(self, x, y, w, h, r=0, fill=None, outline=None, width=0):
        self.d.rounded_rectangle(self._s(x, y, x + w, y + h), radius=int(r * S), fill=fill, outline=outline,
                                 width=int(width * S))

    def circle(self, cx, cy, r, fill=None, outline=None, width=0):
        self.d.ellipse(self._s(cx - r, cy - r, cx + r, cy + r), fill=fill, outline=outline, width=int(width * S))

    def line(self, pts, fill, width=4, caps=True):
        self.d.line([tuple(self._s(*p)) for p in pts], fill=fill, width=int(width * S), joint="curve")
        if caps:
            for p in (pts[0], pts[-1]):
                self.circle(p[0], p[1], width / 2, fill=fill)

    def poly(self, pts, fill):
        self.d.polygon([tuple(self._s(*p)) for p in pts], fill=fill)

    def pie(self, cx, cy, r, a0, a1, fill):
        self.d.pieslice(self._s(cx - r, cy - r, cx + r, cy + r), a0, a1, fill=fill)

    def text(self, x, y, txt, f, fill, anchor="la"):
        self.d.text((x * S, y * S), txt, font=f, fill=fill, anchor=anchor)

    def shadow(self, x, y, w, h, r, blur=16, off=8, alpha=34):
        sh = Image.new("RGBA", self.im.size, (0, 0, 0, 0))
        ImageDraw.Draw(sh).rounded_rectangle(self._s(x, y + off, x + w, y + h + off), radius=int(r * S),
                                             fill=(60, 40, 20, alpha))
        self.im.alpha_composite(sh.filter(ImageFilter.GaussianBlur(blur * S)))
        self.d = ImageDraw.Draw(self.im)

    def card(self, x, y, w, h, r=26, fill=CARD, shadow=True, outline=None):
        if shadow:
            self.shadow(x, y, w, h, r)
        self.rect(x, y, w, h, r, fill=fill, outline=outline, width=2 if outline else 0)

    def tick(self, cx, cy, size, fill, width=None):
        s = size
        self.line([(cx - 0.42 * s, cy + 0.02 * s), (cx - 0.12 * s, cy + 0.32 * s), (cx + 0.45 * s, cy - 0.3 * s)],
                  fill, width or max(4, s * 0.16))

    def cross(self, cx, cy, size, fill, width=None):
        s, wd = size * 0.36, width or max(4, size * 0.16)
        self.line([(cx - s, cy - s), (cx + s, cy + s)], fill, wd)
        self.line([(cx - s, cy + s), (cx + s, cy - s)], fill, wd)

    def arrow(self, pts, fill, width=4, head=16):
        self.line(pts, fill, width)
        (x0, y0), (x1, y1) = pts[-2], pts[-1]
        a = math.atan2(y1 - y0, x1 - x0)
        tip = (x1 + math.cos(a) * head * 0.35, y1 + math.sin(a) * head * 0.35)
        self.poly([tip, (tip[0] - head * math.cos(a - 0.5), tip[1] - head * math.sin(a - 0.5)),
                   (tip[0] - head * math.cos(a + 0.5), tip[1] - head * math.sin(a + 0.5))], fill)

    def icon(self, name, cx, cy, size, fill):
        s = size
        if name == "check":
            self.tick(cx, cy, s, fill)
        elif name == "cross":
            self.cross(cx, cy, s, fill)
        elif name in ("down", "up", "right"):
            d = {"down": (0, 1), "up": (0, -1), "right": (1, 0)}[name]
            self.arrow([(cx - d[0] * s * 0.35, cy - d[1] * s * 0.35), (cx + d[0] * s * 0.25, cy + d[1] * s * 0.25)],
                       fill, max(4, s * 0.14), s * 0.42)
        elif name == "swap":
            self.arrow([(cx - s * 0.38, cy - s * 0.16), (cx + s * 0.28, cy - s * 0.16)], fill, max(4, s * 0.12),
                       s * 0.32)
            self.arrow([(cx + s * 0.38, cy + s * 0.2), (cx - s * 0.28, cy + s * 0.2)], fill, max(4, s * 0.12),
                       s * 0.32)
        elif name == "plus":
            self.line([(cx - s * 0.3, cy), (cx + s * 0.3, cy)], fill, max(4, s * 0.15))
            self.line([(cx, cy - s * 0.3), (cx, cy + s * 0.3)], fill, max(4, s * 0.15))
        elif name == "clock":
            self.circle(cx, cy, s * 0.36, outline=fill, width=max(3, s * 0.1))
            self.line([(cx, cy - s * 0.2), (cx, cy), (cx + s * 0.15, cy + s * 0.08)], fill, max(3, s * 0.09))
        elif name == "star":
            pts = []
            for k in range(10):
                r = s * (0.42 if k % 2 == 0 else 0.18)
                a = -math.pi / 2 + k * math.pi / 5
                pts.append((cx + r * math.cos(a), cy + r * math.sin(a)))
            self.poly(pts, fill)
        else:  # a short text glyph, e.g. "1" or "?"
            f = font("bold", s * 0.55, name)
            self.text(cx, cy, name, f, fill, "mm")

    def done(self) -> Image.Image:
        return self.im.resize((self.w, self.h), Image.LANCZOS)


# ---- layers and animation --------------------------------------------------------------------------------------------
@dataclass
class Layer:
    im: Image.Image
    x: int
    y: int
    t0: float
    anim: str = "rise"      # rise | fade | wipe | pop | grow | drop
    dur: float = 0.5


def lay(c: Canvas, x, y, t0, anim="rise", dur=None) -> Layer:
    dur = dur or {"wipe": 0.6, "pop": 0.45, "grow": 0.7, "fade": 0.45}.get(anim, 0.5)
    return Layer(c.done(), int(round(x)), int(round(y)), t0, anim, dur)


def _out3(p):
    return 1 - (1 - p) ** 3


def _back(p):
    c = 1.6
    return 1 + (c + 1) * (p - 1) ** 3 + c * (p - 1) ** 2


_ALPHA_LUT: dict = {}


def _alpha(im: Image.Image, k: float) -> Image.Image:
    if k >= 0.999:
        return im
    q = int(k * 32)
    if q not in _ALPHA_LUT:
        _ALPHA_LUT[q] = [int(v * q / 32) for v in range(256)]
    r, g, b, a = im.split()
    return Image.merge("RGBA", (r, g, b, a.point(_ALPHA_LUT[q])))


def place(L: Layer, p: float):
    """The layer's image and position at animation progress p (0..1)."""
    e = _out3(p)
    im, x, y = L.im, L.x, L.y
    if L.anim == "fade":
        im = _alpha(im, e)
    elif L.anim == "rise":
        im, y = _alpha(im, min(1, p * 1.6)), y + int((1 - e) * 34)
    elif L.anim == "drop":
        im, y = _alpha(im, min(1, p * 1.6)), y - int((1 - e) * 34)
    elif L.anim == "wipe":
        im = im.crop((0, 0, max(1, int(im.width * e)), im.height))
    elif L.anim in ("pop", "grow"):
        sc = (0.55 + 0.45 * _back(p)) if L.anim == "pop" else (0.08 + 0.92 * e)
        w, h = max(1, int(im.width * sc)), max(1, int(im.height * sc))
        im = _alpha(im.resize((w, h), Image.BILINEAR), min(1, p * 2.2))
        x, y = L.x + (L.im.width - w) // 2, L.y + (L.im.height - h) // 2
    return im, x, y


# ---- timing: cue words -> appear times --------------------------------------------------------------------------------
def _norm(s: str) -> str:
    return re.sub(r"[^\w\u0900-\u097F]|[\u0964\u0965]", "", str(s).lower())


class Clock:
    """Hands out appear times for a slide's items, in order."""

    def __init__(self, words: list[dict], s0: float, s1: float, n: int):
        self.words, self.s0, self.s1, self.n = words, s0, s1, max(1, n)
        self.k, self.last = 0, s0 - 0.2

    def find(self, cue: str, after: float):
        c = _norm(cue.split()[0]) if cue.strip() else ""
        if not c:
            return None
        for w in self.words:
            if w["start"] < after:
                continue
            wn = _norm(w["w"])
            if wn and (wn.startswith(c) or (len(wn) >= 3 and c.startswith(wn))):
                return w["start"]
        return None

    def next(self, item=None) -> float:
        cue = item.get("on") if isinstance(item, dict) else None
        t = self.find(cue, self.last + 0.05) if cue else None
        if cue and t is None:              # said earlier than the item before it: any order is fine
            t = self.find(cue, 0.0)
        if t is None:
            if cue and self.words:
                print(f"    ! cue word not heard: {cue!r} (spread evenly instead)")
            t = max(self.s0 + (self.s1 - self.s0) * (0.04 + 0.8 * self.k / self.n), self.last + 0.3)
        self.k += 1
        self.last = t
        return t


def txt(item) -> str:
    return item.get("text", "") if isinstance(item, dict) else str(item)


# ---- blocks -------------------------------------------------------------------------------------------------------------
# Each builder: (spec, box=(x0, y0, x1, y1), clock, dark) -> list[Layer]. Items get clock.next() in order.
def n_beats(b: dict) -> int:
    t = b["type"]
    if t in ("bullets", "steps", "pills", "cycle", "cards", "checks", "letters", "timeline", "duo"):
        return len(b.get("items", []))
    if t == "wheel":
        return len(b.get("areas", [])) + (1 if b.get("highlight") else 0)
    if t == "streak":
        return 2 if b.get("caption") else 1
    if t == "meter":
        return 2
    return 1


def b_bullets(b, box, clock, dark):
    x0, y0, x1, y1 = box
    items = b["items"]
    fs = b.get("size", 50)
    numbered = b.get("numbered", False)
    max_w = min(x1 - x0 - 120, b.get("width", 1100))
    rows = []
    for i, it in enumerate(items):
        f = font("body", fs, txt(it))
        lines = wrap(txt(it), f, max_w)
        note = it.get("note") if isinstance(it, dict) else None
        fn = font("body", fs * 0.62, note or "")
        h = len(lines) * fs * 1.32 + (fs * 0.9 if note else 0)
        rows.append((it, f, lines, note, fn, h))
    gap = fs * 0.75
    total = sum(r[5] for r in rows) + gap * (len(rows) - 1)
    width = max(max(tw(l, r[1]) for l in r[2]) for r in rows) + 80
    x = x0 + (x1 - x0 - width) / 2 if b.get("align", "center") == "center" else x0
    y = y0 + (y1 - y0 - total) / 2
    out = []
    for i, (it, f, lines, note, fn, h) in enumerate(rows):
        c = Canvas(width + 20, h + 20)
        color = col(it.get("color") if isinstance(it, dict) else None, CYCLE[i % len(CYCLE)])
        cy = fs * 0.66
        if numbered:
            c.circle(30, cy, 30, fill=color)
            c.text(30, cy, str(i + 1), font("bold", 30), CARD, "mm")
        else:
            c.circle(20, cy, 13, fill=color)
        ink = CREAM if dark else INK
        for k, line in enumerate(lines):
            c.text(86, k * fs * 1.32, line, f, ink)
        if note:
            c.text(86, len(lines) * fs * 1.32 + 4, note, fn, MUTED if not dark else FAINT)
        out.append(lay(c, x, y, clock.next(it)))
        y += h + gap
    return out


def b_steps(b, box, clock, dark):
    """Numbered agenda. active = index highlighted (others muted); done = indexes ticked."""
    x0, y0, x1, y1 = box
    items, active, done = b["items"], b.get("active"), set(b.get("done", []))
    fs = 56
    rows = []
    for it in items:
        f = font("serif", fs, txt(it))
        desc = it.get("desc") if isinstance(it, dict) else None
        rows.append((it, f, desc, font("body", 33, desc or ""), fs * 1.25 + (52 if desc else 0)))
    gap = 46
    total = sum(r[4] for r in rows) + gap * (len(rows) - 1)
    width = max(max(tw(txt(r[0]), r[1]), tw(r[2] or "", r[3])) for r in rows) + 150
    x, y = x0 + (x1 - x0 - width) / 2, y0 + (y1 - y0 - total) / 2
    out = []
    for i, (it, f, desc, fd, h) in enumerate(rows):
        on = active is None or active == i
        c = Canvas(width + 20, h + 20)
        color = col(it.get("color") if isinstance(it, dict) else None, "coral" if active == i else "teal")
        cy = fs * 0.62
        if i in done:
            c.circle(34, cy, 32, fill=col("green"))
            c.tick(34, cy + 2, 34, CARD)
        elif on:
            c.circle(34, cy, 32, fill=color)
            c.text(34, cy, str(i + 1), font("bold", 30), CARD, "mm")
        else:
            c.circle(34, cy, 31, outline=FAINT, width=3)
            c.text(34, cy, str(i + 1), font("bold", 30), MUTED, "mm")
        ink = (CREAM if dark else INK) if on else (MUTED if not dark else (150, 160, 175))
        c.text(100, 0, txt(it), f, ink)
        if desc:
            c.text(102, fs * 1.3, desc, fd, MUTED if not dark else FAINT)
        out.append(lay(c, x, y, clock.next(it)))
        y += h + gap
    return out


def b_pills(b, box, clock, dark):
    x0, y0, x1, y1 = box
    items = b["items"]
    fs = b.get("size", 48)
    pads, gap = 42, 28
    sizes = []
    for it in items:
        f = font("body", fs, txt(it))
        sizes.append((it, f, tw(txt(it), f) + pads * 2, fs * 2.0))
    rows, cur, cw = [], [], 0
    for s in sizes:
        if cur and cw + s[2] + gap > (x1 - x0) * 0.86:
            rows.append(cur)
            cur, cw = [], 0
        cur.append(s)
        cw += s[2] + gap
    rows.append(cur)
    ph = sizes[0][3]
    y = y0 + (y1 - y0 - (len(rows) * ph + (len(rows) - 1) * gap)) / 2
    out = []
    i = 0
    for row in rows:
        rw = sum(s[2] for s in row) + gap * (len(row) - 1)
        x = x0 + (x1 - x0 - rw) / 2
        for it, f, w, h in row:
            color = col(it.get("color") if isinstance(it, dict) else None, CYCLE[i % len(CYCLE)])
            c = Canvas(w + 24, h + 24)
            c.shadow(6, 6, w, h, h / 2, blur=8, off=4, alpha=26)
            c.rect(6, 6, w, h, h / 2, fill=tint(color, 0.8))
            c.text(6 + w / 2, 6 + h / 2, txt(it), f, shade(color, 0.35), "mm")
            out.append(lay(c, x - 6, y - 6, clock.next(it), "pop"))
            x += w + gap
            i += 1
        y += ph + gap
    return out


def b_cycle(b, box, clock, dark):
    """Nodes on a circle joined by arrows (a vicious/virtuous circle)."""
    x0, y0, x1, y1 = box
    items = b["items"]
    n = len(items)
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    rx, ry = min((x1 - x0) / 2 - 260, 520), (y1 - y0) / 2 - 70
    angs = [-90 + 360 * i / n for i in range(n)]
    pos = [(cx + rx * math.cos(math.radians(a)), cy + ry * math.sin(math.radians(a))) for a in angs]
    out = []
    times = [clock.next(it) for it in items]
    color = col(b.get("color"), "coral")
    for i in range(n):  # arrows first so the node cards sit on top
        a0, a1 = angs[i] + 360 / n * 0.24, angs[i] + 360 / n * 0.76
        pts = [(cx + rx * math.cos(math.radians(a)), cy + ry * math.sin(math.radians(a)))
               for a in np.linspace(a0, a1, 24)]
        c = Canvas(x1 - x0, y1 - y0)
        c.arrow([(p[0] - x0, p[1] - y0) for p in pts], tint(color, 0.35), 5, 22)
        t = times[(i + 1) % n] - 0.25 if i + 1 < n else times[-1] + 0.6
        out.append(lay(c, x0, y0, t, "fade"))
    for i, (it, (px, py)) in enumerate(zip(items, pos)):
        f = font("body", 42, txt(it))
        w, h = tw(txt(it), f) + 80, 96
        c = Canvas(w + 30, h + 30)
        c.card(15, 12, w, h, 20)
        c.text(15 + w / 2, 12 + h / 2, txt(it), f, INK, "mm")
        out.append(lay(c, px - w / 2 - 15, py - h / 2 - 12, times[i], "pop"))
    return out


def b_wheel(b, box, clock, dark):
    """Wheel of life: areas [{label, score, before?}] scored 0..10, highlight = labels drawn in coral."""
    x0, y0, x1, y1 = box
    areas = b["areas"]
    n = len(areas)
    hl = set(b.get("highlight", []))
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    R = min((y1 - y0) / 2 - 78, (x1 - x0) / 2 - 200, 330)
    pad = 190
    side = 2 * (R + pad)
    ox, oy = cx - side / 2, cy - side / 2
    lc = side / 2
    out = []
    t_first = clock.s0 + 0.1
    g = Canvas(side, side)
    for k in range(1, 11):
        g.circle(lc, lc, R * k / 10, outline=FAINT if k < 10 else (200, 190, 172), width=2 if k < 10 else 3)
    for i in range(n):
        a = math.radians(-90 + 360 * i / n)
        g.line([(lc, lc), (lc + R * math.cos(a), lc + R * math.sin(a))], FAINT, 2, caps=False)
    fl = font("body", 26)
    for i, ar in enumerate(areas):
        a = math.radians(-90 + 360 * (i + 0.5) / n)
        lx, ly = lc + (R + 64) * math.cos(a), lc + (R + 54) * math.sin(a)
        g.text(lx, ly - 16, ar["label"], font("body", 31, ar["label"]), INK if not dark else CREAM, "mm")
        if "before" in ar:  # last round's score as a dashed arc
            rb = R * ar["before"] / 10
            for k in range(8):
                s0 = -90 + 360 * i / n + (360 / n) * k / 8
                g.d.arc(Canvas._s(lc - rb, lc - rb, lc + rb, lc + rb), s0 + 2, s0 + 360 / n / 8 - 2,
                        fill=MUTED, width=3 * S)
    out.append(lay(g, ox, oy, t_first, "fade"))
    times = [clock.next(ar) for ar in areas]
    base = col(b.get("color"), "teal")
    for i, ar in enumerate(areas):
        color = col("coral") if ar["label"] in hl else base
        c = Canvas(side, side)
        c.pie(lc, lc, R * ar["score"] / 10, -90 + 360 * i / n + 0.6, -90 + 360 * (i + 1) / n - 0.6,
              fill=tint(color, 0.35) + (235,))
        out.append(lay(c, ox, oy, times[i], "grow"))
        a = math.radians(-90 + 360 * (i + 0.5) / n)
        lx, ly = lc + (R + 64) * math.cos(a), lc + (R + 54) * math.sin(a)
        s = f'{ar["before"]} → {ar["score"]}' if "before" in ar else str(ar["score"])
        fs = font("bold", 32)
        sc = Canvas(tw(s, fs) + 20, 48)
        sc.text(sc.w / 2, 24, s, fs, color if ar["label"] in hl else shade(base, 0.1), "mm")
        out.append(lay(sc, ox + lx - sc.w / 2, oy + ly + 10, times[i] + 0.15, "fade"))
    if hl:   # a second pass: highlighted wedges get an outline ring when their beat comes
        t = clock.next(b.get("highlight_on") and {"on": b["highlight_on"]})
        c = Canvas(side, side)
        for i, ar in enumerate(areas):
            if ar["label"] in hl:
                r = R * ar["score"] / 10
                c.d.pieslice(Canvas._s(lc - r, lc - r, lc + r, lc + r), -90 + 360 * i / n + 0.6,
                             -90 + 360 * (i + 1) / n - 0.6, outline=col("coral"), width=5 * S)
        out.append(lay(c, ox, oy, t, "fade"))
    return out


def b_big(b, box, clock, dark):
    """A big number or word: label (small pill above), value, sub (below)."""
    x0, y0, x1, y1 = box
    cx = (x0 + x1) / 2
    t = clock.next(b)
    color = col(b.get("color"), "coral")
    fv = font("bold", b.get("size", 200), b["value"])
    vh = b.get("size", 200)
    fsub = font("body", 40, b.get("sub", ""))
    total = vh * 1.1 + (90 if b.get("label") else 0) + (80 if b.get("sub") else 0)
    y = y0 + (y1 - y0 - total) / 2
    out = []
    if b.get("label"):
        fl = font("bold", 24, b["label"])
        w = tw(b["label"], fl) + 48
        c = Canvas(w + 4, 52)
        c.rect(2, 2, w, 46, 23, outline=color, width=3)
        c.text(2 + w / 2, 25, b["label"], fl, color, "mm")
        out.append(lay(c, cx - w / 2, y, t - 0.15, "fade"))
        y += 90
    c = Canvas(tw(b["value"], fv) + 40, vh * 1.25)
    c.text(c.w / 2, vh * 0.62, b["value"], fv, color, "mm")
    out.append(lay(c, cx - c.w / 2, y - vh * 0.08, t, "pop", 0.55))
    y += vh * 1.12
    if b.get("sub"):
        c = Canvas(tw(b["sub"], fsub) + 40, 64)
        c.text(c.w / 2, 30, b["sub"], fsub, MUTED if not dark else FAINT, "mm")
        out.append(lay(c, cx - c.w / 2, y, t + 0.45))
    return out


def b_cards(b, box, clock, dark):
    """Cards side by side: [{tag, icon, title, text, bar: {value, color, label}, stamp, color}], arrows: true."""
    x0, y0, x1, y1 = box
    items = b["items"]
    n = len(items)
    arrows = b.get("arrows", False)
    gap = 110 if arrows else 50
    cw = min(b.get("card_w", 660), (x1 - x0 - gap * (n - 1)) / n)
    ft = font("serif", b.get("title_size", 44))
    # measure the tallest card so all share one height
    def parts(it):
        f_t = font("serif", b.get("title_size", 54), it.get("title", ""))
        f_x = font("body", 34, it.get("text", ""))
        tl = wrap(it.get("title", ""), f_t, cw - 70)
        xl = wrap(it.get("text", ""), f_x, cw - 70) if it.get("text") else []
        return f_t, f_x, tl, xl
    hs = []
    for it in items:
        f_t, f_x, tl, xl = parts(it)
        h = 56 + (128 if it.get("icon") else 0) + (54 if it.get("tag") else 0) + len(tl) * f_t.size / S * 1.2 \
            + (16 + len(xl) * 48 if xl else 0) + (92 if it.get("bar") else 0) + 40
        hs.append(h)
    ch = max(hs)
    total_w = cw * n + gap * (n - 1)
    x = x0 + (x1 - x0 - total_w) / 2
    y = y0 + (y1 - y0 - ch) / 2
    out = []
    for i, it in enumerate(items):
        t = clock.next(it)
        color = col(it.get("color"), CYCLE[i % len(CYCLE)])
        f_t, f_x, tl, xl = parts(it)
        c = Canvas(cw + 60, ch + 80)
        ox, oy = 30, 30
        c.card(ox, oy, cw, ch, 28, fill=CARD)
        c.rect(ox, oy, cw, 10, 5, fill=color)
        yy = oy + 50
        if it.get("icon"):
            c.circle(ox + cw / 2, yy + 50, 52, fill=tint(color, 0.75))
            c.icon(it["icon"], ox + cw / 2, yy + 50, 64, color)
            yy += 128
        if it.get("tag"):
            fg = font("bold", 26, it["tag"])
            c.text(ox + cw / 2, yy + 12, it["tag"].upper(), fg, color, "mm")
            yy += 54
        for line in tl:
            c.text(ox + cw / 2, yy, line, f_t, INK, "ma")
            yy += f_t.size / S * 1.2
        if xl:
            yy += 16
            for line in xl:
                c.text(ox + cw / 2, yy, line, f_x, MUTED, "ma")
                yy += 48
        layers = [lay(c, x - ox, y - oy, t, "rise")]
        if it.get("bar"):
            bar = it["bar"]
            bc = col(bar.get("color"), "teal")
            bx, by, bw = ox + 40, oy + ch - 74, cw - 80
            c.rect(bx, by, bw, 18, 9, fill=FAINT)
            fill = Canvas(cw + 60, ch + 80)
            fill.rect(bx, by, max(18, bw * bar["value"] / 100), 18, 9, fill=bc)
            lab = bar.get("label", f'{bar["value"]}%')
            fill.text(bx + max(18, bw * bar["value"] / 100), by - 28, lab, font("bold", 28), bc, "mm")
            layers[0] = lay(c, x - ox, y - oy, t, "rise")
            layers.append(lay(fill, x - ox, y - oy, t + 0.5, "wipe", 0.9))
        if it.get("stamp"):
            fs_ = font("bold", 28, it["stamp"])
            sw = tw(it["stamp"], fs_) + 40
            st = Canvas(sw + 20, 70)
            sc = col(it.get("stamp_color"), "red")
            st.rect(10, 10, sw, 46, 23, fill=sc)
            st.text(10 + sw / 2, 33, it["stamp"], fs_, CARD, "mm")
            im = st.done().rotate(8, resample=Image.BICUBIC, expand=True)
            layers.append(Layer(im, int(x + cw - sw * 0.8), int(y - 30), t + 0.9, "pop", 0.45))
        out += layers
        if arrows and i < n - 1:
            a = Canvas(gap, 60)
            a.arrow([(22, 30), (gap - 30, 30)], MUTED, 5, 20)
            out.append(lay(a, x + cw, y + ch / 2 - 30, t + 0.4, "wipe"))
        x += cw + gap
    return out


def b_checks(b, box, clock, dark):
    """A checklist card; each row appears with its tick (or cross: {"text", "x": true})."""
    x0, y0, x1, y1 = box
    items = b["items"]
    fs = 48
    rows = [(it, font("body", fs, txt(it))) for it in items]
    width = min(x1 - x0, max(tw(txt(it), f) for it, f in rows) + 230)
    rh = 104
    h = rh * len(rows) + 70
    x, y = x0 + (x1 - x0 - width) / 2, y0 + (y1 - y0 - h) / 2
    t_first = clock.s0 + 0.05
    c = Canvas(width + 60, h + 60)
    c.card(30, 30, width, h, 28)
    out = [lay(c, x - 30, y - 30, t_first, "fade")]
    for i, (it, f) in enumerate(rows):
        t = clock.next(it)
        r = Canvas(width, rh)
        bad = isinstance(it, dict) and it.get("x")
        r.rect(54, rh / 2 - 27, 54, 54, 12, outline=(190, 180, 165), width=3)
        r.text(140, rh / 2, txt(it), f, INK, "lm")
        out.append(lay(r, x, y + 35 + i * rh, t, "rise"))
        m = Canvas(60, 60)
        (m.cross if bad else m.tick)(30, 30, 48, col("red") if bad else col("green"))
        out.append(lay(m, x + 51, y + 35 + i * rh + rh / 2 - 30, t + 0.35, "pop"))
    return out


def b_streak(b, box, clock, dark):
    """A row of day boxes: marks = "vvvx.." (v tick, x cross, . empty); labels = optional day names; caption."""
    x0, y0, x1, y1 = box
    marks = b["marks"]
    n = len(marks)
    sz, gap = 140, 30
    total = n * sz + (n - 1) * gap
    x, y = x0 + (x1 - x0 - total) / 2, y0 + (y1 - y0) / 2 - sz / 2 - (40 if b.get("caption") else 0)
    t = clock.next(b)
    labels = b.get("labels") or []
    out = []
    g = Canvas(total + 20, sz + 70)
    for i in range(n):
        g.rect(10 + i * (sz + gap), 10, sz, sz, 22, fill=CARD, outline=(200, 190, 172), width=3)
        if i < len(labels):
            g.text(10 + i * (sz + gap) + sz / 2, sz + 44, labels[i], font("body", 28, labels[i]), MUTED, "mm")
    out.append(lay(g, x - 10, y - 10, t - 0.3, "fade"))
    step = b.get("step", 0.32)
    for i, m in enumerate(marks):
        if m == ".":
            continue
        c = Canvas(sz, sz)
        if m == "v":
            c.rect(0, 0, sz, sz, 22, fill=tint(col("green"), 0.78))
            c.tick(sz / 2, sz / 2 + 4, 76, col("green"))
        else:
            c.rect(0, 0, sz, sz, 22, fill=tint(col("red"), 0.78))
            c.cross(sz / 2, sz / 2, 76, col("red"))
        out.append(lay(c, x + i * (sz + gap), y, t + i * step, "pop"))
    if b.get("caption"):
        tc = clock.next({"on": b.get("caption_on")} if b.get("caption_on") else None)
        f = font("serif", 54, b["caption"])
        c = Canvas(tw(b["caption"], f) + 40, 80)
        c.text(c.w / 2, 40, b["caption"], f, col(b.get("caption_color"), "coral"), "mm")
        out.append(lay(c, (x0 + x1) / 2 - c.w / 2, y + sz + 80, tc))
    return out


def b_letters(b, box, clock, dark):
    """Letter circles with a word under each (e.g. S M A R T)."""
    x0, y0, x1, y1 = box
    items = b["items"]
    n = len(items)
    r, gap = 92, 90
    total = n * 2 * r + (n - 1) * gap
    x, cy = x0 + (x1 - x0 - total) / 2, (y0 + y1) / 2 - 30
    out = []
    for i, it in enumerate(items):
        t = clock.next(it)
        color = col(it.get("color"), "gold")
        c = Canvas(2 * r + 120, 2 * r + 90)
        cx = c.w / 2
        c.circle(cx, r + 4, r, fill=tint(color, 0.45))
        c.text(cx, r + 4, it["letter"], font("head", 100), shade(color, 0.55), "mm")
        c.text(cx, 2 * r + 50, it.get("word", ""), font("body", 34, it.get("word", "")), INK if not dark else CREAM,
               "mm")
        out.append(lay(c, x + i * (2 * r + gap) - 60, cy - r - 4, t, "pop"))
    return out


def b_meter(b, box, clock, dark):
    """A 0..100 % scale with a highlighted zone [lo, hi] and a marker at value (drops in on marker_on)."""
    x0, y0, x1, y1 = box
    w = min(1300, x1 - x0 - 160)
    x, y = (x0 + x1) / 2 - w / 2, (y0 + y1) / 2
    t1 = clock.next(b)
    lo, hi = b.get("zone", [75, 92])
    color = col(b.get("color"), "teal")
    c = Canvas(w + 80, 300)
    ox, by = 40, 130                     # bar top inside the canvas
    c.rect(ox, by, w, 30, 15, fill=FAINT)
    c.rect(ox, by - 10, w * lo / 100, 50, 14, fill=None)
    c.rect(ox + w * lo / 100, by - 10, w * (hi - lo) / 100, 50, 14, fill=tint(color, 0.45))
    fl = font("body", 32)
    c.text(ox, by + 80, b.get("left", "too easy"), fl, MUTED, "lm")
    c.text(ox + w, by + 80, b.get("right", "too hard"), fl, MUTED, "rm")
    c.text(ox + w * 0.5, by + 80, "50%", fl, MUTED, "mm")
    c.text(ox + w * (lo + hi) / 200, by + 140, b.get("zone_label", "sweet spot"), font("bold", 34), color, "mm")
    out = [lay(c, x - ox, y - by, t1, "fade")]
    t2 = clock.next({"on": b.get("marker_on")} if b.get("marker_on") else None)
    v = b.get("value", 85)
    m = Canvas(260, 130)
    m.text(130, 40, f"{v}%", font("bold", 64), color, "mm")
    m.poly([(130 - 24, 88), (130 + 24, 88), (130, 120)], INK)
    out.append(lay(m, x + w * v / 100 - 130, y - 128, t2, "drop"))
    return out


def b_timeline(b, box, clock, dark):
    """Points on a line: items [{label, text}]; mark = index drawn as the goal (gold star)."""
    x0, y0, x1, y1 = box
    items = b["items"]
    n = len(items)
    w = min(1400, x1 - x0 - 120)
    x, y = (x0 + x1) / 2 - w / 2, (y0 + y1) / 2 - 20
    t0 = clock.s0 + 0.05
    c = Canvas(w + 40, 30)
    c.line([(20, 15), (w + 20, 15)], FAINT, 8)
    out = [lay(c, x - 20, y - 15, t0, "wipe", 1.0)]
    mark = b.get("mark", n - 1)
    for i, it in enumerate(items):
        t = clock.next(it)
        px = x + w * i / max(1, n - 1)
        color = col(it.get("color"), "gold" if i == mark else "teal")
        d = Canvas(340, 260)
        if i == mark:
            d.circle(170, 40, 38, fill=color)
            d.icon("star", 170, 40, 54, CARD)
        else:
            d.circle(170, 40, 24, fill=color)
        d.text(170, 118, it["label"], font("bold", 40, it["label"]), INK, "mm")
        if it.get("text"):
            for k, line in enumerate(wrap(it["text"], font("body", 30, it["text"]), 300)):
                d.text(170, 168 + k * 38, line, font("body", 30, it["text"]), MUTED, "mm")
        out.append(lay(d, px - 170, y - 40, t, "pop"))
    return out


def b_quote(b, box, clock, dark):
    x0, y0, x1, y1 = box
    t = clock.next(b)
    f = font("head", b.get("size", 60), b["text"])
    lines = wrap(b["text"], f, min(1300, x1 - x0 - 100))
    lh = b.get("size", 60) * 1.3
    h = len(lines) * lh + 200
    c = Canvas(x1 - x0, h)
    c.text(c.w / 2, 60, "\u201c", font("head", 160), GOLD, "mm")
    ink = CREAM if dark else INK
    for k, line in enumerate(lines):
        c.text(c.w / 2, 120 + k * lh, line, f, ink, "ma")
    if b.get("by"):
        c.text(c.w / 2, 140 + len(lines) * lh, "— " + b["by"], font("body", 30, b["by"]), MUTED, "ma")
    return [lay(c, x0, y0 + (y1 - y0 - h) / 2, t)]


def b_duo(b, box, clock, dark):
    """Two (or three) round badges with a symbol between them: items [{text, sub, color}], symbol."""
    x0, y0, x1, y1 = box
    items = b["items"]
    n = len(items)
    r, gap = 145, 240
    total = n * 2 * r + (n - 1) * gap
    x, cy = x0 + (x1 - x0 - total) / 2, (y0 + y1) / 2 - 30
    out = []
    for i, it in enumerate(items):
        t = clock.next(it)
        color = col(it.get("color"), CYCLE[i % len(CYCLE)])
        c = Canvas(2 * r + 160, 2 * r + 110)
        cx = c.w / 2
        dashed = it.get("dashed")
        if dashed:
            for k in range(24):
                c.d.arc(Canvas._s(cx - r, 4, cx + r, 4 + 2 * r), k * 15, k * 15 + 9, fill=color, width=4 * S)
        else:
            c.circle(cx, r + 4, r, fill=tint(color, 0.7))
        f = font("serif", 60 if len(it["text"]) < 8 else 40, it["text"])
        c.text(cx, r + 4, it["text"], f, shade(color, 0.3), "mm")
        if it.get("sub"):
            c.text(cx, 2 * r + 60, it["sub"], font("body", 34, it["sub"]), MUTED if not dark else FAINT, "mm")
        out.append(lay(c, x + i * (2 * r + gap) - 80, cy - r - 4, t, "pop"))
        if i < n - 1 and b.get("symbol"):
            s = Canvas(gap, 120)
            s.text(gap / 2, 60, b["symbol"], font("bold", 90), MUTED, "mm")
            out.append(lay(s, x + i * (2 * r + gap) + 2 * r, cy - 60, t + 0.35, "fade"))
    return out


def b_image(b, box, clock, dark):
    """An AI picture (Cloudflare FLUX, cached), rounded, with a soft shadow."""
    from . import visuals
    x0, y0, x1, y1 = box
    t = clock.next(b)
    seed = int(hashlib.sha1(b["prompt"].encode()).hexdigest()[:6], 16)
    try:
        img = visuals.ai_image(b["prompt"], seed, size=(1600, 900),
                               suffix=b.get("style", "soft warm editorial illustration, muted colours, no text"))
    except Exception as e:
        print(f"    ! image skipped: {e}")
        return []
    w, h = x1 - x0, y1 - y0
    k = max(w / img.width, h / img.height)
    img = img.resize((int(img.width * k) + 1, int(img.height * k) + 1), Image.LANCZOS)
    img = img.crop(((img.width - w) // 2, (img.height - h) // 2, (img.width - w) // 2 + int(w),
                    (img.height - h) // 2 + int(h)))
    c = Canvas(w + 60, h + 60)
    c.shadow(30, 30, w, h, 28)
    c.done()
    out = c.done()
    mask = Image.new("L", (int(w), int(h)), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, int(w) - 1, int(h) - 1), radius=28, fill=255)
    out.paste(img.convert("RGB"), (30, 30), mask)
    return [Layer(out, int(x0 - 30), int(y0 - 30), t, "fade", 0.7)]


BLOCKS = {"bullets": b_bullets, "steps": b_steps, "pills": b_pills, "cycle": b_cycle, "wheel": b_wheel,
          "big": b_big, "cards": b_cards, "checks": b_checks, "streak": b_streak, "letters": b_letters,
          "meter": b_meter, "timeline": b_timeline, "quote": b_quote, "duo": b_duo, "image": b_image}


# ---- a slide ---------------------------------------------------------------------------------------------------------
@dataclass
class Built:
    base: Image.Image
    layers: list
    dur: float


def heading_layers(sl, dark, x0, x1, y, t, align="center", size=None):
    """Heading (+ hand-drawn underline under sl["mark"]) and sub line. Returns layers and the y below them."""
    out = []
    size = size or sl.get("heading_size", 72)
    hd = sl["heading"]
    f = font("head", size, hd)
    lines = wrap(hd, f, x1 - x0 - 80)
    lh = size * 1.22
    ink = CREAM if dark else INK
    c = Canvas(x1 - x0, len(lines) * lh + 40)
    pos = []
    for k, line in enumerate(lines):
        lx = (c.w - tw(line, f)) / 2 if align == "center" else 0
        c.text(lx, k * lh, line, f, ink)
        pos.append((lx, k * lh, line))
    out.append(lay(c, x0, y, t, "rise"))
    mark = sl.get("mark")
    if mark:
        for lx, ly, line in pos:
            i = line.find(mark)
            if i < 0:
                continue
            mx = lx + tw(line[:i], f)
            mw = tw(mark, f)
            u = Canvas(mw + 40, 40)
            pts = [(20 + mw * k / 20, 18 + 5 * math.sin(k / 20 * math.pi * 1.3 + 0.4)) for k in range(21)]
            u.line(pts, GOLD, 9)
            out.append(lay(u, x0 + mx - 20, y + ly + size * 1.08, t + 0.5, "wipe", 0.55))
            break
    y += len(lines) * lh + 8
    if sl.get("sub"):
        fs = font("body", 34, sl["sub"])
        sub_lines = wrap(sl["sub"], fs, x1 - x0 - 120)
        c = Canvas(x1 - x0, 52 * len(sub_lines) + 10)
        for k, line in enumerate(sub_lines):
            c.text(c.w / 2 if align == "center" else 0, k * 52, line, fs, FAINT if dark else MUTED,
                   "ma" if align == "center" else "la")
        out.append(lay(c, x0, y + 18, t + 0.25, "rise"))
        y += 52 * len(sub_lines) + 26
    return out, y


def base_image(sl, i, n, footer, dark):
    """Background + slide chrome (kicker pill, footer, slide counter, progress segments)."""
    im = Image.new("RGB", (W, H), DARK if dark else BG)
    c = Canvas(W, H)
    if dark:   # soft rings for the cover / section screens
        for k, r in enumerate((420, 560, 700)):
            c.circle(W - 210, H + 90, r, outline=(255, 255, 255, 14 - k * 3), width=3)
        c.circle(150, -60, 260, outline=(255, 255, 255, 12), width=3)
    else:
        c.rect(0, 0, W, 10, 0, fill=COLORS["teal"])
    if sl.get("kicker"):
        fk = font("bold", 22, sl["kicker"])
        kw = tw(sl["kicker"], fk) + 44
        kc = GOLD if dark else col(sl.get("kicker_color"), "coral")
        c.rect(110, 58, kw, 44, 22, fill=kc)
        c.text(110 + kw / 2, 80, sl["kicker"], fk, DARK if dark else CARD, "mm")
    fm = font("body", 22, footer)
    muted = (140, 152, 168) if dark else (150, 146, 138)
    if footer:
        c.text(110, H - 56, footer, fm, muted, "lm")
    c.text(W - 110, H - 56, f"{i + 1:02d} / {n:02d}", font("body", 22), muted, "rm")
    seg_w = (W - 220 - (n - 1) * 6) / n
    for k in range(n):
        fill = (GOLD if dark else COLORS["teal"]) if k <= i else ((60, 80, 104) if dark else FAINT)
        c.rect(110 + k * (seg_w + 6), H - 26, seg_w, 6, 3, fill=fill)
    im.paste(c.done(), (0, 0), c.done())
    return im


def build_slide(sl, i, n, footer, words, s0, s1, dur) -> Built:
    layout = sl.get("layout", "center")
    dark = layout in ("cover", "section")
    base = base_image(sl, i, n, footer, dark)
    blocks = sl.get("body") or []
    if isinstance(blocks, dict):
        blocks = [blocks]
    clock = Clock(words, s0, s1, sum(n_beats(b) for b in blocks))
    layers: list[Layer] = []
    t_head = 0.12
    if layout == "cover":
        y = (380 if sl.get("sub") else 420) if not blocks else 180
        if sl.get("eyebrow"):
            fe = font("bold", 28, sl["eyebrow"])
            c = Canvas(W, 60)
            c.text(W / 2, 30, sl["eyebrow"], fe, GOLD, "mm")
            layers.append(lay(c, 0, y - 80, t_head, "fade"))
        hl, y = heading_layers(sl, True, 160, W - 160, y, t_head + 0.1, size=sl.get("heading_size", 104))
        layers += hl
        box = (160, y + 20, W - 160, H - 110)
    elif layout == "section":
        num = sl.get("number", "")
        f = font("head", 220, num)
        c = Canvas(W, 260)
        c.text(W / 2, 130, num, f, GOLD, "mm")
        layers.append(lay(c, 0, 190, t_head, "pop", 0.6))
        hl, y = heading_layers(sl, True, 160, W - 160, 470, t_head + 0.35, size=sl.get("heading_size", 92))
        layers += hl
        box = (160, y + 20, W - 160, H - 110)
    else:
        y = 120
        if sl.get("heading"):
            hl, y = heading_layers(sl, False, 120, W - 120, y, t_head)
            layers += hl
        box = (110, y + 30, W - 110, H - 100)
    if blocks:
        x0, y0, x1, y1 = box
        ws = [b.get("weight", 1) for b in blocks]
        x = x0
        for b, wgt in zip(blocks, ws):
            bw = (x1 - x0) * wgt / sum(ws)
            layers += BLOCKS[b["type"]](b, (x, y0, x + bw, y1), clock, dark)
            x += bw
    return Built(base, layers, dur)


def render_frame(B: Built, t: float) -> tuple[Image.Image, bool]:
    """The slide at time t, and whether anything is still moving."""
    im = B.base.copy()
    moving = False
    for L in B.layers:
        if t < L.t0:
            continue
        p = (t - L.t0) / L.dur
        if p < 1:
            moving = True
        lim, x, y = place(L, min(1.0, p))
        im.paste(lim, (x, y), lim)
    return im, moving


# ---- voice ---------------------------------------------------------------------------------------------------------
def _decode(mp3: Path) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp3), "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768


async def _voice_all(slides, lang, voice, rate, cache: Path):
    sem = asyncio.Semaphore(4)

    async def one(sl):
        say = sl.get("say", "").strip()
        if not say:
            return None
        spoken = tts.spell_acronyms(say, lang)
        key = hashlib.sha1(f"{voice}|{rate}|{spoken}".encode()).hexdigest()[:16]
        mp3, js = cache / f"{key}.mp3", cache / f"{key}.json"
        if not (mp3.exists() and js.exists()):
            async with sem:
                for attempt in range(4):
                    try:
                        words = await tts._speak(spoken, mp3, voice, rate, "+0Hz")
                        break
                    except Exception as e:
                        print(f"    ! edge-tts retry {attempt + 1}: {str(e)[:100]}")
                        await asyncio.sleep(2 + attempt * 3)
                else:
                    raise RuntimeError("edge-tts failed for: " + say[:60])
            words = tts.attach_punctuation(say, words)
            js.write_text(json.dumps(words, ensure_ascii=False))
        return mp3, json.loads(js.read_text())

    return await asyncio.gather(*(one(sl) for sl in slides))


def _sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?।])\s+", text.strip())
    out = []
    for p in parts:   # glue short bits to a neighbour: Chatterbox may never finish a very short line
        if not p:
            continue
        if out and (len(p) < 40 or len(out[-1]) < 40):
            out[-1] += " " + p
        else:
            out.append(p)
    return out


_WHISPER = None


def _map_times(text: str, heard: list[dict]) -> list[dict]:
    """The script's own words with times taken from what Whisper heard (it writes "85%" for "eighty-five",
    drops or adds words): matched words take their time, unmatched runs share the time around them."""
    import difflib
    toks = text.split()
    nt = lambda s: re.sub(r"[^a-z0-9]", "", s.lower())
    a, b = [nt(t) for t in toks], [nt(w["w"]) for w in heard]
    out: list = [None] * len(toks)
    for tag, i1, i2, j1, j2 in difflib.SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if tag == "equal":
            for k in range(i2 - i1):
                out[i1 + k] = (heard[j1 + k]["start"], heard[j1 + k]["end"])
        elif tag == "replace":
            s0, e0 = heard[j1]["start"], heard[j2 - 1]["end"]
            for k in range(i2 - i1):
                out[i1 + k] = (s0 + (e0 - s0) * k / (i2 - i1), s0 + (e0 - s0) * (k + 1) / (i2 - i1))
    total = heard[-1]["end"] if heard else len(toks) * 0.3
    for k in range(len(out)):             # words Whisper missed: between their neighbours
        if out[k] is None:
            prev = next((out[j][1] for j in range(k - 1, -1, -1) if out[j]), 0.0)
            nxt_j = next((j for j in range(k + 1, len(out)) if out[j]), None)
            nxt = out[nxt_j][0] if nxt_j is not None else total
            gap_n = (nxt_j if nxt_j is not None else len(out)) - k
            out[k] = (prev, prev + (nxt - prev) / max(1, gap_n))
    return [{"w": t, "start": float(s_), "end": float(e_)} for t, (s_, e_) in zip(toks, out)]


def _heard(audio24: np.ndarray, cache: Path) -> list[dict]:
    """Whisper word timings for one (trimmed) sentence clip. No prompt: a prompt makes Whisper skip or invent
    text on long clips."""
    global _WHISPER
    if cache.exists():
        return json.loads(cache.read_text())
    if _WHISPER is None:
        from faster_whisper import WhisperModel
        _WHISPER = WhisperModel(config.env("DECK_WHISPER", "base.en"), device="cpu", compute_type="int8")
    n16 = int(len(audio24) * 16000 / SR)   # 24 kHz -> 16 kHz (linear is fine for timings)
    audio16 = np.interp(np.linspace(0, len(audio24) - 1, n16), np.arange(len(audio24)), audio24).astype(np.float32)
    segs, _ = _WHISPER.transcribe(audio16, language="en", word_timestamps=True, beam_size=1)
    words = [{"w": w.word.strip(), "start": float(w.start), "end": float(w.end)} for s in segs for w in s.words]
    cache.write_text(json.dumps(words, ensure_ascii=False))
    return words


def _chatterbox_watched(jobs: list[dict], wd: Path) -> None:
    """Run the Chatterbox worker with a watchdog. Chatterbox sometimes hangs on a line (endless talk or a stuck
    thread pool); if no new file appears in time, the worker is killed and restarted, with another seed for the
    stuck line (its output path, so its cache entry, stays the same). The worker skips lines already done."""
    py = config.env("CHATTERBOX_PYTHON", str(config.ROOT / ".chatterbox" / "bin" / "python"))
    if not Path(py).exists():
        raise RuntimeError(f"Chatterbox not installed ({py}); run tools/setup_chatterbox.sh")
    jf = wd / "chatterbox_jobs.json"
    tries: dict[str, int] = {}
    t_start, n0 = time.time(), sum(Path(j["out"]).exists() for j in jobs)
    while True:
        todo = [j for j in jobs if not Path(j["out"]).exists()]
        if not todo:
            return
        jf.write_text(json.dumps(todo, ensure_ascii=False))
        p = subprocess.Popen([py, "-W", "ignore", str(config.ROOT / "tools" / "chatterbox_worker.py"), str(jf)],
                             stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        last, t_last = len(todo), time.time() + 30          # + model load time
        while p.poll() is None:
            time.sleep(3)
            left = [j for j in todo if not Path(j["out"]).exists()]
            if len(left) < last:
                last, t_last = len(left), time.time()
                done = len(jobs) - len(left)
                rate = (time.time() - t_start) / max(1, done - n0)
                print(f"    chatterbox {done}/{len(jobs)}  (~{rate * len(left) / 60:.0f} min left)", flush=True)
                continue
            if left and time.time() - t_last > max(120, len(left[0]["text"]) * 2.2):
                stuck = left[0]
                k = tries[stuck["out"]] = tries.get(stuck["out"], 0) + 1
                print(f"    ! stuck on: {stuck['text'][:60]!r}; restarting (try {k + 1})", flush=True)
                p.kill()
                p.wait()
                if k >= 4:
                    raise RuntimeError("Chatterbox kept hanging on: " + stuck["text"][:80])
                stuck["seed"] = int(stuck.get("seed", 7)) + 101 * k
                break
        else:
            if p.returncode != 0 and any(not Path(j["out"]).exists() for j in todo):
                k = len(tries)
                tries[f"crash{k}"] = 1
                if k >= 3:
                    raise RuntimeError("Chatterbox worker keeps crashing")
                print("    ! Chatterbox worker crashed, restarting", flush=True)


def _voice_chatterbox(slides, cb: dict, wd: Path):
    """Each slide's narration with Chatterbox, one job per sentence, joined with short pauses.
    Returns [(audio np.float32 @ SR, words)] or None per slide."""
    cache = config.OUT / "_cache" / "voice"
    cache.mkdir(parents=True, exist_ok=True)
    model = config.env("CHATTERBOX_MODEL", "turbo")
    ref = str((config.ROOT / cb.get("ref", "assets/voices/host_m.wav")).resolve())
    ref_id = hashlib.sha1(Path(ref).read_bytes()).hexdigest()[:10]
    plan, jobs = [], []
    for sl in slides:
        sents = _sentences(tts.spell_acronyms(sl.get("say", ""), "en")) if sl.get("say", "").strip() else []
        files = []
        for s in sents:
            key = hashlib.sha1(f"{s}|{ref_id}|{model}|{cb.get('exaggeration', 0.5)}|{cb.get('seed', 7)}"
                               .encode()).hexdigest()[:16]
            f = cache / f"chatterbox_{key}.wav"
            files.append(f)
            if not f.exists() and str(f) not in {j["out"] for j in jobs}:
                jobs.append({"text": s, "ref": ref, "out": str(f), "exaggeration": cb.get("exaggeration", 0.5),
                             "cfg": cb.get("cfg", 0.5), "temperature": cb.get("temperature", 0.8),
                             "seed": cb.get("seed", 7)})
        plan.append((sl, files, sents))
    if jobs:
        print(f"  Chatterbox: {len(jobs)} new sentences to voice", flush=True)
        _chatterbox_watched(jobs, wd)
    gap_s = float(cb.get("gap", 0.32))
    out = []
    tmp = wd / "_trim.wav"
    for sl, files, spoken in plan:
        if not files:
            out.append(None)
            continue
        sents = _sentences(sl["say"])        # the script's spelling (files hold the spoken form)
        parts, words, t = [], [], 0.0
        for f, sent in zip(files, sents if len(sents) == len(files) else spoken):
            tts._trim(f, tmp)
            a = _decode(tmp)
            heard = _heard(a, f.with_suffix(".trim.words.json"))
            words += [dict(w, start=w["start"] + t, end=w["end"] + t) for w in _map_times(sent, heard)]
            parts += [a, np.zeros(int(SR * gap_s), np.float32)]
            t += len(a) / SR + gap_s
        out.append((np.concatenate(parts[:-1]), words))
    return out


# ---- subtitles and chapters ------------------------------------------------------------------------------------------
def _ts(t: float, srt=True) -> str:
    h, rem = divmod(t, 3600)
    m, s = divmod(rem, 60)
    if srt:
        return f"{int(h):02d}:{int(m):02d}:{int(s):02d},{int((s % 1) * 1000):03d}"
    return f"{int(h)}:{int(m):02d}:{int(s):02d}" if h else f"{int(m)}:{int(s):02d}"


def srt(all_words: list[dict]) -> str:
    cues, cur = [], []
    for w in all_words:
        cur.append(w)
        text = " ".join(x["w"] for x in cur)
        if len(text) > 52 or re.search(r"[.?!।]$", w["w"]):
            cues.append(cur)
            cur = []
    if cur:
        cues.append(cur)
    out = []
    for k, c in enumerate(cues, 1):
        end = c[-1]["end"] + 0.25
        if k < len(cues):
            end = min(end, cues[k][0]["start"])
        out.append(f"{k}\n{_ts(c[0]['start'])} --> {_ts(end)}\n{' '.join(x['w'] for x in c)}\n")
    return "\n".join(out)


def slug(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", s.lower()).strip("-")[:40] or "deck"


# ---- main -----------------------------------------------------------------------------------------------------------
def make(script_path: Path, stills: bool = False, only: tuple[int, int] | None = None,
         out_dir: Path | None = None) -> Path:
    spec = json.loads(Path(script_path).read_text())
    slides = spec["slides"]
    n_all = len(slides)
    idx = list(range(n_all))
    if only:
        idx = [i for i in idx if only[0] <= i + 1 <= only[1]]
    lang = spec.get("lang", "hi")
    voice = spec.get("voice") or config.VOICES[lang]
    rate = spec.get("rate", "+0%")
    footer = spec.get("footer", config.HANDLE)
    name = Path(script_path).name.split(".")[0]
    wd = out_dir or config.OUT / f"{time.strftime('%Y%m%d-%H%M')}-deck-{lang}-{slug(name)}"
    wd.mkdir(parents=True, exist_ok=True)
    print(f"deck: {len(idx)} slides -> {wd}")

    if stills:   # quick look: each slide's finished state, no voice
        (wd / "stills").mkdir(exist_ok=True)
        for i in idx:
            B = build_slide(slides[i], i, n_all, footer, [], 0.4, 4.0, 5.0)
            render_frame(B, 99)[0].save(wd / "stills" / f"{i + 1:02d}.png")
            print(f"  still {i + 1:02d}")
        return wd / "stills"

    cb = spec.get("chatterbox")
    if cb and lang == "en" and config.env("TTS_ENGINE", "") != "edge":
        print(f"  voice: Chatterbox, ref {cb.get('ref', 'assets/voices/host_m.wav')}")
        voiced = _voice_chatterbox([slides[i] for i in idx], cb, wd)
    else:
        cache = config.OUT / "_cache" / "deck_tts"
        cache.mkdir(parents=True, exist_ok=True)
        print(f"  voice: {voice} {rate}")
        voiced = [(_decode(v[0]), v[1]) if v else None
                  for v in asyncio.run(_voice_all([slides[i] for i in idx], lang, voice, rate, cache))]

    # timeline
    plan, t, all_words, chapters = [], 0.0, [], []
    for k, (i, v) in enumerate(zip(idx, voiced)):
        sl = slides[i]
        lead = sl.get("lead", 0.7 if k == 0 else 0.5)
        tail = sl.get("tail", 1.3 if sl.get("layout") in ("section", "cover") else 0.8)
        audio, words = v if v else (np.zeros(int(SR * sl.get("hold", 3.0)), np.float32), [])
        sp = len(audio) / SR
        words = [dict(w, start=w["start"] + lead, end=w["end"] + lead) for w in words]
        dur = lead + sp + tail
        plan.append((i, t, dur, audio, words, lead, lead + sp))
        all_words += [dict(w, start=w["start"] + t, end=w["end"] + t) for w in words]
        if sl.get("chapter"):
            chapters.append((t, sl["chapter"]))
        t += dur
    total = t
    print(f"  length: {_ts(total, False)}")

    # narration track
    voice_arr = np.zeros(int(total * SR) + SR, np.float32)
    for i, st, dur, audio, words, s0, s1 in plan:
        a = int((st + s0) * SR)
        voice_arr[a:a + len(audio)] += audio
    import wave
    with wave.open(str(wd / "voice.wav"), "wb") as wv:
        wv.setnchannels(1)
        wv.setsampwidth(2)
        wv.setframerate(SR)
        wv.writeframes((np.clip(voice_arr[:int(total * SR)], -1, 1) * 32767).astype(np.int16).tobytes())

    # music: a new track at every section screen, crossfaded
    tracks = spec.get("music") or music.LIBRARY["learn"]
    starts = [p[1] for p in plan]
    cue_at = [0] + [k for k, p in enumerate(plan) if slides[p[0]].get("layout") == "section" and k > 0]
    cues = [{"scene": k, "track": tracks[j % len(tracks)]} for j, k in enumerate(cue_at)]
    credit = ""
    try:
        mpath, credit = music.soundtrack(cues, starts, total, wd / "music.wav",
                                         float(spec.get("music_lufs", config.MUSIC_LUFS)))
    except Exception as e:
        print(f"  ! music failed ({str(e)[:120]}), using the synth bed")
        mpath = music.synth_bed_file()
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(wd / "voice.wav"), "-stream_loop", "-1", "-i",
                    str(mpath), "-filter_complex",
                    "[0:a]aresample=48000,loudnorm=I=-16:TP=-1.5:LRA=11[v];[1:a]aresample=48000[m];"
                    f"[v][m]amix=inputs=2:normalize=0:duration=first,atrim=0:{total:.3f},alimiter=limit=0.95[a]",
                    "-map", "[a]", "-ac", "2", str(wd / "mix.wav")], check=True)

    # video
    print("  rendering frames…")
    enc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}", "-r", str(FPS),
         "-i", "-", "-i", str(wd / "mix.wav"), "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset",
         "medium", "-crf", "19", "-tune", "stillimage", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "192k",
         "-movflags", "+faststart", "-shortest", str(wd / "final.mp4")], stdin=subprocess.PIPE)
    prev_last, t_start = None, time.time()
    for k, (i, st, dur, audio, words, s0, s1) in enumerate(plan):
        B = build_slide(slides[i], i, n_all, footer, words, s0, s1, dur)
        nf = round((st + dur) * FPS) - round(st * FPS)
        last_bytes, last_im = None, None
        for f in range(nf):
            tt = f / FPS
            in_trans = prev_last is not None and tt < TRANS
            if last_bytes is not None and not in_trans and not still_moving(B, tt):
                enc.stdin.write(last_bytes)
                continue
            im, _ = render_frame(B, tt)
            last_im = im
            if in_trans:
                im = Image.blend(prev_last, im, _out3(tt / TRANS))
                last_bytes = None
                enc.stdin.write(im.tobytes())
                continue
            last_bytes = im.tobytes()
            enc.stdin.write(last_bytes)
        prev_last = render_frame(B, dur)[0]
        if k == 0:
            prev_last.save(wd / "thumbnail.jpg", quality=92)
        print(f"  slide {i + 1:02d}/{n_all}  {dur:5.1f}s  ({time.time() - t_start:.0f}s)")
    enc.stdin.close()
    if enc.wait() != 0:
        raise RuntimeError("ffmpeg encode failed")

    # extras for YouTube
    (wd / "subtitles.srt").write_text(srt(all_words))
    chap = "\n".join(f"{_ts(ct, False)} {name_}" for ct, name_ in chapters)
    desc = spec.get("description", "").strip()
    full = "\n\n".join(x for x in (desc, "Chapters\n" + chap if chap else "", credit) if x)
    (wd / "description.txt").write_text(full + "\n")
    (wd / "meta.json").write_text(json.dumps({"title": spec.get("title", ""), "script": str(script_path),
                                              "voice": voice, "seconds": round(total, 1), "chapters": chapters,
                                              "music": credit}, ensure_ascii=False, indent=1))
    print(f"done: {wd / 'final.mp4'}  ({_ts(total, False)}, {time.time() - t_start:.0f}s render)")
    return wd / "final.mp4"


def still_moving(B: Built, t: float) -> bool:
    """True if a layer is mid-animation at t, or one starts within the last frame (state changed)."""
    for L in B.layers:
        if L.t0 - 1 / FPS <= t < L.t0 + L.dur + 1 / FPS:
            return True
    return False
