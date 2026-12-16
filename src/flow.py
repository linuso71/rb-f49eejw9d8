"""Dark "tech explainer" diagram pieces (KodeKloud-style): cards with icons, curved connectors with flowing data
dots, handwritten notes, pills, filling storage blocks and group frames. Plugged into diagram.render_layer.

Item types (coordinates in % of the diagram area like other items; y may go beyond 100 — the scene "camera"
pans down to it):
  card   {id, x, y, label, icon, color, size:"s|m|l", glow_on}
  curve  {from, to, color, flow:true, flow_on, dashed, label}      smooth S-curve, drawn on, then dots stream along
  note   {x, y, text, color, size}                                  handwritten annotation (Kalam: Hindi + English)
  pill   {x, y, text, color}                                        outlined tag, e.g. "every 15s"
  stack  {id, x, y, label, blocks, fill_on, seal_on, color}         storage card whose blocks fill up one by one
  group  {x, y, w, h, label}                                        thin outline frame around a group of nodes
Icons: user, browser, phone, lb, server, api, db, cache, queue, cloud, bucket, lock, gear, chart, mail, globe
"""
from __future__ import annotations

import math
import re

from PIL import ImageDraw, ImageFont

from . import config

TECH = {
    "bg": (11, 13, 16), "card": (22, 25, 31), "card2": (28, 32, 40), "line": (205, 214, 224),
    "orange": (232, 160, 60), "teal": (64, 196, 196), "blue": (88, 140, 255), "purple": (150, 110, 255),
    "green": (110, 200, 90), "red": (240, 90, 90), "pink": (236, 90, 170), "yellow": (240, 200, 70),
    "gray": (110, 118, 130), "white": (235, 238, 242),
}
SIZES = {"s": (175, 160), "m": (215, 195), "l": (270, 240)}   # card w, h at 1x (diagram px)
_fonts: dict = {}


def _font(size: int, hand: bool = False) -> ImageFont.FreeTypeFont:
    path = (config.FONTS / "Kalam-Bold.ttf") if hand else (config.FONT_HINDI if config.LANG == "hi"
                                                                   else config.FONT_SEMI)
    key = (str(path), max(6, int(size)))
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(str(path), key[1])
    return _fonts[key]


def tcol(name, default="teal"):
    if isinstance(name, (list, tuple)):
        return tuple(name)
    return TECH.get(str(name), TECH[default])


def mix(a, b, t):
    return tuple(int(x + (y - x) * t) for x, y in zip(a, b))


# ---- icons (simple line/shape glyphs drawn in a box of size r) ----------------------------

def icon(d: ImageDraw.ImageDraw, kind: str, cx, cy, r, colr):
    w = max(2, int(r * 0.11))
    k = kind or "server"
    if k == "user":
        d.ellipse([cx - r * .28, cy - r * .62, cx + r * .28, cy - r * .06], outline=colr, width=w)
        d.arc([cx - r * .58, cy - r * .02, cx + r * .58, cy + r * 1.1], 180, 360, fill=colr, width=w)
    elif k in ("browser", "phone"):
        if k == "phone":
            d.rounded_rectangle([cx - r * .34, cy - r * .62, cx + r * .34, cy + r * .62], r * .12, outline=colr, width=w)
            d.ellipse([cx - r * .06, cy + r * .42, cx + r * .06, cy + r * .54], fill=colr)
        else:
            d.rounded_rectangle([cx - r * .62, cy - r * .48, cx + r * .62, cy + r * .48], r * .1, outline=colr, width=w)
            d.line([cx - r * .62, cy - r * .22, cx + r * .62, cy - r * .22], fill=colr, width=w)
            for k2 in range(3):
                d.ellipse([cx - r * .52 + k2 * r * .16, cy - r * .4, cx - r * .44 + k2 * r * .16, cy - r * .32], fill=colr)
    elif k == "lb":
        d.ellipse([cx - r * .14, cy - r * .62, cx + r * .14, cy - r * .34], outline=colr, width=w)
        d.line([cx, cy - r * .34, cx, cy], fill=colr, width=w)
        for dx in (-.5, 0, .5):
            d.line([cx, cy, cx + r * dx, cy + r * .4], fill=colr, width=w)
            d.ellipse([cx + r * dx - r * .12, cy + r * .4, cx + r * dx + r * .12, cy + r * .64], outline=colr, width=w)
    elif k == "server":
        for j in range(3):
            y0 = cy - r * .6 + j * r * .42
            d.rounded_rectangle([cx - r * .6, y0, cx + r * .6, y0 + r * .32], r * .06, outline=colr, width=w)
            d.ellipse([cx + r * .36, y0 + r * .11, cx + r * .46, y0 + r * .21], fill=colr)
    elif k == "db":
        d.ellipse([cx - r * .55, cy - r * .62, cx + r * .55, cy - r * .3], outline=colr, width=w)
        d.line([cx - r * .55, cy - r * .46, cx - r * .55, cy + r * .46], fill=colr, width=w)
        d.line([cx + r * .55, cy - r * .46, cx + r * .55, cy + r * .46], fill=colr, width=w)
        d.arc([cx - r * .55, cy - r * .16, cx + r * .55, cy + r * .16], 0, 180, fill=colr, width=w)
        d.arc([cx - r * .55, cy + r * .3, cx + r * .55, cy + r * .62], 0, 180, fill=colr, width=w)
    elif k == "cache":
        d.polygon([(cx + r * .12, cy - r * .66), (cx - r * .42, cy + r * .08), (cx - r * .02, cy + r * .08),
                   (cx - r * .14, cy + r * .66), (cx + r * .44, cy - r * .12), (cx + r * .04, cy - r * .12)], fill=colr)
    elif k == "queue":
        for j in range(4):
            x0 = cx - r * .62 + j * r * .32
            d.rounded_rectangle([x0, cy - r * .3, x0 + r * .24, cy + r * .3], r * .05, outline=colr, width=w)
    elif k == "cloud":
        for ox, oy, rr in ((-.3, .1, .3), (0, -.12, .38), (.32, .08, .3)):
            d.ellipse([cx + r * (ox - rr), cy + r * (oy - rr), cx + r * (ox + rr), cy + r * (oy + rr)], outline=colr, width=w)
    elif k == "bucket":
        d.polygon([(cx - r * .5, cy - r * .4), (cx + r * .5, cy - r * .4), (cx + r * .38, cy + r * .6),
                   (cx - r * .38, cy + r * .6)], outline=colr, width=w)
        d.ellipse([cx - r * .5, cy - r * .55, cx + r * .5, cy - r * .25], outline=colr, width=w)
    elif k == "lock":
        d.rounded_rectangle([cx - r * .48, cy - r * .1, cx + r * .48, cy + r * .6], r * .08, outline=colr, width=w)
        d.arc([cx - r * .32, cy - r * .62, cx + r * .32, cy + r * .1], 180, 360, fill=colr, width=w)
    elif k == "gear":
        for a in range(8):
            ang = a * math.pi / 4
            d.line([cx + math.cos(ang) * r * .3, cy + math.sin(ang) * r * .3,
                    cx + math.cos(ang) * r * .62, cy + math.sin(ang) * r * .62], fill=colr, width=w + 2)
        d.ellipse([cx - r * .4, cy - r * .4, cx + r * .4, cy + r * .4], outline=colr, width=w)
    elif k == "chart":
        for j, hgt in enumerate((.4, .75, .55, 1.0)):
            x0 = cx - r * .6 + j * r * .32
            d.rectangle([x0, cy + r * .6 - r * 1.1 * hgt, x0 + r * .22, cy + r * .6], fill=colr)
    elif k == "mail":
        d.rectangle([cx - r * .6, cy - r * .4, cx + r * .6, cy + r * .4], outline=colr, width=w)
        d.line([cx - r * .6, cy - r * .4, cx, cy + r * .08, cx + r * .6, cy - r * .4], fill=colr, width=w)
    elif k == "globe":
        d.ellipse([cx - r * .6, cy - r * .6, cx + r * .6, cy + r * .6], outline=colr, width=w)
        d.ellipse([cx - r * .25, cy - r * .6, cx + r * .25, cy + r * .6], outline=colr, width=w)
        d.line([cx - r * .6, cy, cx + r * .6, cy], fill=colr, width=w)
    elif k == "bulb":
        d.ellipse([cx - r * .42, cy - r * .66, cx + r * .42, cy + r * .16], outline=colr, width=w)
        d.rectangle([cx - r * .2, cy + r * .2, cx + r * .2, cy + r * .5], outline=colr, width=w)
        d.line([cx - r * .14, cy + r * .62, cx + r * .14, cy + r * .62], fill=colr, width=w)
    elif k == "heart":
        d.ellipse([cx - r * .6, cy - r * .5, cx, cy + r * .06], fill=colr)
        d.ellipse([cx, cy - r * .5, cx + r * .6, cy + r * .06], fill=colr)
        d.polygon([(cx - r * .57, cy - r * .1), (cx + r * .57, cy - r * .1), (cx, cy + r * .62)], fill=colr)
    elif k == "book":
        d.polygon([(cx, cy - r * .4), (cx - r * .62, cy - r * .55), (cx - r * .62, cy + r * .45), (cx, cy + r * .6)],
                  outline=colr, width=w)
        d.polygon([(cx, cy - r * .4), (cx + r * .62, cy - r * .55), (cx + r * .62, cy + r * .45), (cx, cy + r * .6)],
                  outline=colr, width=w)
    elif k == "clock":
        d.ellipse([cx - r * .6, cy - r * .6, cx + r * .6, cy + r * .6], outline=colr, width=w)
        d.line([cx, cy, cx, cy - r * .4], fill=colr, width=w)
        d.line([cx, cy, cx + r * .3, cy + r * .1], fill=colr, width=w)
    elif k == "leaf":   # pointed leaf (lens shape, tilted) with a midrib
        pts = []
        for j in range(41):
            u = j / 40
            along, wid = -0.68 + 1.36 * u, 0.36 * math.sin(math.pi * u)
            pts.append((along, wid))
        pts += [(a, -w_) for a, w_ in reversed(pts)]
        c, s_ = math.cos(-math.pi / 4), math.sin(-math.pi / 4)
        d.polygon([(cx + r * (a * c - b * s_), cy + r * (a * s_ + b * c)) for a, b in pts], fill=colr)
        d.line([cx - r * .48 * c, cy - r * .48 * s_, cx + r * .48 * c, cy + r * .48 * s_], fill=(255, 255, 255),
               width=max(1, w // 2))
    elif k == "sun":
        d.ellipse([cx - r * .32, cy - r * .32, cx + r * .32, cy + r * .32], fill=colr)
        for a in range(8):
            ang = a * math.pi / 4
            d.line([cx + math.cos(ang) * r * .45, cy + math.sin(ang) * r * .45,
                    cx + math.cos(ang) * r * .66, cy + math.sin(ang) * r * .66], fill=colr, width=w)
    elif k == "drop":
        d.ellipse([cx - r * .42, cy - r * .1, cx + r * .42, cy + r * .66], fill=colr)
        d.polygon([(cx, cy - r * .66), (cx - r * .38, cy + r * .12), (cx + r * .38, cy + r * .12)], fill=colr)
    elif k == "fire":   # flame: round base + three tongues
        d.ellipse([cx - r * .45, cy - r * .05, cx + r * .45, cy + r * .66], fill=colr)
        d.polygon([(cx - r * .45, cy + r * .3), (cx - r * .38, cy - r * .3), (cx - r * .15, cy + r * .05),
                   (cx, cy - r * .7), (cx + r * .15, cy + r * .05), (cx + r * .38, cy - r * .3),
                   (cx + r * .45, cy + r * .3)], fill=colr)
        d.ellipse([cx - r * .16, cy + r * .25, cx + r * .16, cy + r * .58], fill=(255, 255, 255))
    elif k == "star":
        pts = [(cx + math.cos(-math.pi / 2 + j * math.pi / 5) * r * (.66 if j % 2 == 0 else .28),
                cy + math.sin(-math.pi / 2 + j * math.pi / 5) * r * (.66 if j % 2 == 0 else .28)) for j in range(10)]
        d.polygon(pts, fill=colr)
    elif k == "house":
        d.polygon([(cx, cy - r * .66), (cx - r * .62, cy - r * .06), (cx + r * .62, cy - r * .06)], outline=colr, width=w)
        d.rectangle([cx - r * .45, cy - r * .06, cx + r * .45, cy + r * .6], outline=colr, width=w)
        d.rectangle([cx - r * .12, cy + r * .2, cx + r * .12, cy + r * .6], fill=colr)
    elif k == "people":
        for ox, sc_ in ((-.3, .8), (.3, .8), (0, 1.0)):
            cxx = cx + r * ox
            d.ellipse([cxx - r * .18 * sc_, cy - r * .5 * sc_, cxx + r * .18 * sc_, cy - r * .14 * sc_], outline=colr, width=w)
            d.arc([cxx - r * .36 * sc_, cy - r * .08, cxx + r * .36 * sc_, cy + r * .66], 180, 360, fill=colr, width=w)
    elif k in ("check", "cross"):
        if k == "check":
            d.line([cx - r * .5, cy, cx - r * .12, cy + r * .4, cx + r * .55, cy - r * .45], fill=colr, width=w + 3)
        else:
            d.line([cx - r * .45, cy - r * .45, cx + r * .45, cy + r * .45], fill=colr, width=w + 3)
            d.line([cx - r * .45, cy + r * .45, cx + r * .45, cy - r * .45], fill=colr, width=w + 3)
    else:   # money / percent / question / brain / robot / any 1-3 character symbol: draw it as text
        glyph = {"money": "₹", "rupee": "₹", "dollar": "$", "percent": "%", "question": "?", "warning": "!",
                 "brain": "IQ", "robot": "AI", "ai": "AI", "plus": "+", "minus": "−"}.get(k)
        if glyph is None:
            glyph = k if 0 < len(str(k)) <= 3 and k not in ("api",) else "{ }"
        f = _font(r * (1.25 if len(glyph) == 1 else 0.95 if len(glyph) == 2 else 0.75))
        d.text((cx, cy), glyph, font=f, fill=colr, anchor="mm")


# ---- pieces ----------------------------------------------------------------------------------

def card_box(it, cx, cy, S, G):
    w, h = SIZES.get(it.get("size", "m"), SIZES["m"])
    w, h = w * S * G, h * S * G
    return cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2


def draw_card(d, it, cx, cy, s, t, S, G):
    colr = tcol(it.get("color", "teal"))
    x0, y0, x1, y1 = card_box(it, cx, cy, S, G * s)
    gt = it.get("_glow_t")
    glow = 0.0
    if gt is not None and t >= gt:
        glow = 0.55 + 0.45 * math.sin((t - gt) * 6)        # pulsing highlight while it is being talked about
    for k in range(4, 0, -1):                                # soft outer glow (opaque steps on the dark bg)
        if glow > 0:
            g = mix(TECH["bg"], colr, 0.12 * glow * (5 - k) / 4)
            d.rounded_rectangle([x0 - k * 6 * S, y0 - k * 6 * S, x1 + k * 6 * S, y1 + k * 6 * S], 22 * S, fill=g)
    d.rounded_rectangle([x0, y0, x1, y1], 18 * S * s, fill=TECH["card"], outline=mix(colr, TECH["white"], glow * .3),
                        width=max(1, int(4 * S * s)))
    tile = (y1 - y0) * 0.46
    tx, ty = (x0 + x1) / 2, y0 + (y1 - y0) * 0.38
    d.rounded_rectangle([tx - tile / 2, ty - tile / 2, tx + tile / 2, ty + tile / 2], tile * 0.18, fill=TECH["white"])
    icon(d, it.get("icon", "server"), tx, ty, tile * 0.42, mix(colr, (20, 20, 20), 0.15))
    lab = str(it.get("label", ""))
    size = (y1 - y0) * 0.13
    f = _font(size)
    while f.getlength(lab) > (x1 - x0) * 0.9 and size > 8:
        size *= 0.92
        f = _font(size)
    d.text((tx, y1 - (y1 - y0) * 0.14), lab, font=f, fill=TECH["white"], anchor="mm")


def bezier(p0, p3, vertical=True, n=48):
    (x0, y0), (x3, y3) = p0, p3
    if vertical:
        dy = (y3 - y0) * 0.55
        p1, p2 = (x0, y0 + dy), (x3, y3 - dy)
    else:
        dx = (x3 - x0) * 0.55
        p1, p2 = (x0 + dx, y0), (x3 - dx, y3)
    pts = []
    for i in range(n + 1):
        u = i / n
        a, b, c, e = (1 - u) ** 3, 3 * u * (1 - u) ** 2, 3 * u * u * (1 - u), u ** 3
        pts.append((a * x0 + b * p1[0] + c * p2[0] + e * x3, a * y0 + b * p1[1] + c * p2[1] + e * y3))
    return pts


def anchor_points(a_it, b_it, pa, pb, S, G):
    """Connect the closest edges of two items (bottom->top when stacked, side->side when level)."""
    ax0, ay0, ax1, ay1 = card_box(a_it, pa[0], pa[1], S, G)
    bx0, by0, bx1, by1 = card_box(b_it, pb[0], pb[1], S, G)
    if abs(pb[1] - pa[1]) >= abs(pb[0] - pa[0]) * 0.6:
        if pb[1] > pa[1]:
            return (pa[0], ay1), (pb[0], by0), True
        return (pa[0], ay0), (pb[0], by1), True
    if pb[0] > pa[0]:
        return (ax1, pa[1]), (bx0, pb[1]), False
    return (ax0, pa[1]), (bx1, pb[1]), False


def draw_curve(d, it, items_by_id, positions, t, S, G):
    a, b = items_by_id.get(it.get("from")), items_by_id.get(it.get("to"))
    if not a or not b or a.get("id") not in positions or b.get("id") not in positions:
        return
    p0, p3, vert = anchor_points(a, b, positions[a["id"]], positions[b["id"]], S, G)
    pts = bezier(p0, p3, vert)
    prog = min(1.0, max(0.0, (t - it["_t"]) / 0.6))
    if prog <= 0:
        return
    m = max(2, int(len(pts) * prog))
    colr = tcol(it.get("color", "white"), "white")
    wdt = max(1, int(4 * S))
    if it.get("dashed"):
        for i in range(0, m - 1, 3):
            d.line([pts[i], pts[min(i + 1, m - 1)]], fill=colr, width=wdt)
    else:
        d.line(pts[:m], fill=colr, width=wdt, joint="curve")
    # streaming data dots once the line is drawn (and after flow_on, if given)
    ft = it.get("_flow_t", it["_t"] + 0.6)
    if it.get("flow", True) and prog >= 1 and t >= ft:
        dot = tcol(it.get("dot", "teal"))
        n, speed = int(it.get("dots", 3)), float(it.get("speed", 0.45))
        for k in range(n):
            u = ((t - ft) * speed + k / n) % 1.0
            x, y = pts[int(u * (len(pts) - 1))]
            for rr, sh in ((14, .25), (9, .55), (5, 1.0)):
                d.ellipse([x - rr * S, y - rr * S, x + rr * S, y + rr * S], fill=mix(TECH["bg"], dot, sh))
    if it.get("label") and prog >= 1:
        mx, my = pts[len(pts) // 2]
        f = _font(30 * S, hand=True)
        d.text((mx + 14 * S, my), it["label"], font=f, fill=tcol(it.get("label_color", "teal")), anchor="lm")


def draw_note(d, it, cx, cy, s, S):
    f = _font(it.get("size", 36) * S * s, hand=True)
    d.text((cx, cy), str(it.get("text", "")), font=f, fill=tcol(it.get("color", "teal")), anchor="mm")


def draw_pill(d, it, cx, cy, s, S):
    txt = str(it.get("text", ""))
    f = _font(32 * S * s)
    w = f.getlength(txt) + 44 * S * s
    colr = tcol(it.get("color", "orange"))
    d.rounded_rectangle([cx - w / 2, cy - 30 * S * s, cx + w / 2, cy + 30 * S * s], 10 * S * s,
                        fill=mix(TECH["bg"], colr, 0.12), outline=colr, width=max(1, int(3 * S * s)))
    d.text((cx, cy), txt, font=f, fill=colr, anchor="mm")


def draw_stack(d, it, cx, cy, s, t, S, G):
    colr = tcol(it.get("color", "orange"))
    n = int(it.get("blocks", 4))
    w, h = 330 * S * G * s, 150 * S * G * s
    x0, y0 = cx - w / 2, cy - h / 2
    d.rounded_rectangle([x0, y0, x0 + w, y0 + h], 14 * S, fill=TECH["card"], outline=TECH["gray"], width=max(1, int(2 * S)))
    d.text((x0 + 18 * S, y0 + 14 * S), str(it.get("label", "")), font=_font(30 * S * s), fill=TECH["gray"])
    ft, st = it.get("_fill_t"), it.get("_seal_t")
    shown = n if ft is None else max(0, min(n, int((t - ft) / 0.45) + 1)) if t >= ft else 0
    sealed = st is not None and t >= st
    bw, gap = (w - 40 * S) / n - 10 * S, 10 * S
    for k in range(shown):
        bx = x0 + 20 * S + k * (bw + gap)
        c = tcol("teal") if sealed else colr
        d.rounded_rectangle([bx, y0 + 60 * S * s, bx + bw, y0 + h - 18 * S], 6 * S, outline=c, width=max(1, int(3 * S)),
                            fill=mix(TECH["card"], c, 0.15))
    if sealed:
        d.text((x0 + w - 16 * S, y0 + 12 * S), it.get("seal_text", "sealed"), font=_font(28 * S, hand=True),
               fill=tcol("teal"), anchor="ra")


def draw_group(d, it, x0, y0, x1, y1, S):
    d.rounded_rectangle([x0, y0, x1, y1], 22 * S, outline=(60, 66, 76), width=max(1, int(2 * S)))
    if it.get("label"):
        d.text((x0 + 20 * S, y0 + 14 * S), str(it["label"]), font=_font(26 * S), fill=(150, 158, 170))


# ---- "dev explainer" pieces: terminal line, kinetic titles, code window, sequence trace, counters, bars, grids, chips
#   term    {text}                                   prompt "~/learn $ <text>" typed at the top-left
#   title   {x, y, lines:["MORE *TOKENS*", ...], size, color, hl}   big stacked text, *word* = highlight colour
#   code    {x, y, w, file, lines:[...], hl:[1,2], hl_on}            editor window that types itself in
#   seq     {x, y, w, h, left, right, msgs:[{"text":..,"dir":"r|l"}], rapid:0}  request/response trace
#   counter {x, y, from, to, label, prefix, suffix, color, dur}      number ticking up (or down)
#   bar     {x, y, w, from, to, label, color, dur, note}             meter filling to a %
#   grid    {x, y, w, h, rows, cols, color, label}                   cells filling one by one
#   chips   {x, y, items:[...], color}                               row of tags popping in one by one

_MONO: dict = {}


def _mono(size: int, bold: bool = False):
    key = (max(6, int(size)), bold)
    if key not in _MONO:
        name = "DejaVuSansMono-Bold.ttf" if bold else "DejaVuSansMono.ttf"
        p = config.FONTS / name
        _MONO[key] = ImageFont.truetype(str(p if p.exists() else config.FONT_SEMI), key[0])
    return _MONO[key]


def _big(size: int):
    path = config.FONT_HINDI if config.LANG == "hi" else config.FONTS / "Montserrat-ExtraBold.ttf"
    key = ("big", str(path), max(6, int(size)))
    if key not in _fonts:
        _fonts[key] = ImageFont.truetype(str(path), key[2])
    return _fonts[key]


def _since(it, t):
    return t - it.get("_t", 0.0)


def draw_term(d, it, t, S, AW):
    """Terminal prompt line typing in at the top-left of the area."""
    txt = str(it.get("text", ""))
    n = int(max(0, _since(it, t)) * 28)
    shown = txt[:n]
    f = _mono(26 * S)
    x, y = 30 * S, 12 * S
    d.text((x, y), "~/learn $ ", font=f, fill=tcol("green"))
    x2 = x + f.getlength("~/learn $ ")
    d.text((x2, y), shown, font=f, fill=TECH["white"])
    if int(t * 2) % 2 == 0 or n < len(txt):
        cx = x2 + f.getlength(shown) + 4 * S
        d.rectangle([cx, y + 4 * S, cx + 14 * S, y + 30 * S], fill=TECH["white"])


def _rich_words(line):
    """'MORE *TOKENS*' -> [("MORE", False), ("TOKENS", True)]"""
    out = []
    for w in line.split():
        hl = w.startswith("*") and w.rstrip(".,!?").endswith("*")
        out.append((w.replace("*", ""), hl))
    return out


def draw_title(d, it, cx, cy, t, S):
    lines = it.get("lines") or [it.get("text", "")]
    size = it.get("size", 78) * S
    base, hl = tcol(it.get("color", "white")), tcol(it.get("hl", "orange"))
    f = _big(size)
    gap = size * 1.18
    y0 = cy - gap * (len(lines) - 1) / 2
    for k, line in enumerate(lines):
        p = min(1.0, max(0.0, (_since(it, t) - k * 0.18) / 0.3))
        if p <= 0:
            continue
        words = _rich_words(line)
        widths = [f.getlength(w) for w, _ in words]
        space = f.getlength(" ")
        total = sum(widths) + space * (len(words) - 1)
        x = cx - total / 2
        yy = y0 + k * gap + (1 - p) * 40 * S
        for (w, h_), wd in zip(words, widths):
            c = hl if h_ else base
            c = mix(TECH["bg"], c, p)
            d.text((x, yy), w, font=f, fill=c, anchor="lm")
            x += wd + space


KW = {"const", "let", "await", "async", "return", "function", "def", "import", "from", "if", "else", "for", "in",
      "SET", "GET", "INCR", "EXPIRE", "DEL", "HSET", "LPUSH", "SELECT", "WHERE", "FROM", "INSERT", "new", "class"}


def draw_code(d, it, cx, cy, t, S, G):
    lines = [str(x) for x in it.get("lines", [])]
    w = it.get("w", 820) * S
    lh = 44 * S
    h = 70 * S + lh * max(1, len(lines)) + 24 * S
    x0, y0 = cx - w / 2, cy - h / 2
    colr = tcol(it.get("color", "green"))
    d.rounded_rectangle([x0, y0, x0 + w, y0 + h], 18 * S, fill=(16, 19, 24), outline=mix(colr, TECH["bg"], 0.3),
                        width=max(1, int(3 * S)))
    for k, c in enumerate(((240, 90, 90), (240, 200, 70), (110, 200, 90))):
        d.ellipse([x0 + (24 + k * 30) * S, y0 + 22 * S, x0 + (42 + k * 30) * S, y0 + 40 * S], fill=c)
    d.text((x0 + 130 * S, y0 + 31 * S), str(it.get("file", "main.ts")), font=_mono(24 * S), fill=TECH["gray"], anchor="lm")
    total_chars = int(max(0, _since(it, t)) * float(it.get("cps", 38)))
    hl_t = it.get("_hl_t")
    hl_on = hl_t is not None and t >= hl_t
    f = _mono(30 * S)
    used = 0
    for i, line in enumerate(lines):
        ly = y0 + 70 * S + i * lh
        if hl_on and i in (it.get("hl") or []):
            a = min(1.0, (t - hl_t) / 0.3)
            d.rectangle([x0 + 8 * S, ly - 4 * S, x0 + w - 8 * S, ly + lh - 8 * S], fill=mix((16, 19, 24), colr, 0.22 * a))
        d.text((x0 + 22 * S, ly), f"{i + 1}", font=_mono(24 * S), fill=(80, 86, 96))
        vis = line[:max(0, total_chars - used)]
        used += len(line) + 1
        x = x0 + 70 * S
        for tok in re.split(r"(\s+|[(){}\[\],.;:=]|\"[^\"]*\")", vis):
            if not tok:
                continue
            c = TECH["white"]
            if tok in KW:
                c = tcol("purple")
            elif tok.startswith('"'):
                c = tcol("orange")
            elif tok.replace(".", "").isdigit():
                c = tcol("yellow")
            elif tok in "(){}[],.;:=":
                c = (150, 158, 170)
            d.text((x, ly), tok, font=f, fill=c)
            x += f.getlength(tok)
        if 0 < len(vis) < len(line) or (len(vis) == len(line) and total_chars - used < 0 and len(vis) > 0):
            d.rectangle([x + 2 * S, ly + 2 * S, x + 16 * S, ly + 34 * S], fill=colr)


def draw_seq(d, it, cx, cy, t, S):
    """Two boxes with lifelines; messages zig-zag down. rapid>0 = a blur of many round trips."""
    w, h = it.get("w", 760) * S, it.get("h", 640) * S
    x0, y0 = cx - w / 2, cy - h / 2
    L, R = x0 + w * 0.18, x0 + w * 0.82
    for X, name, c in ((L, it.get("left", "CLIENT"), tcol(it.get("lcolor", "blue"))),
                       (R, it.get("right", "SERVER"), tcol(it.get("rcolor", "orange")))):
        f = _mono(30 * S, True)
        bw = f.getlength(name) + 50 * S
        d.rounded_rectangle([X - bw / 2, y0, X + bw / 2, y0 + 70 * S], 10 * S, fill=mix(TECH["bg"], c, 0.15), outline=c,
                            width=max(1, int(3 * S)))
        d.text((X, y0 + 35 * S), name, font=f, fill=c, anchor="mm")
        for yy in range(int(y0 + 80 * S), int(y0 + h), int(18 * S)):
            d.line([(X, yy), (X, yy + 8 * S)], fill=(70, 76, 86), width=max(1, int(2 * S)))
    el = max(0.0, _since(it, t))
    rapid = int(it.get("rapid", 0))
    if rapid:
        n = min(rapid, int(el * rapid / 2.2) + 1)
        for k in range(n):
            yy = y0 + 100 * S + (h - 130 * S) * k / rapid
            c = tcol("orange") if k % 2 == 0 else tcol("blue")
            d.line([(L + 6 * S, yy), (R - 6 * S, yy)], fill=c, width=max(1, int(2 * S)))
        if it.get("count_label"):
            f = _mono(26 * S)
            d.text((cx, y0 + h + 30 * S), f"{it['count_label']}  {n}", font=f, fill=TECH["white"], anchor="mm")
        return
    msgs = it.get("msgs", [])
    for k, m in enumerate(msgs):
        p = min(1.0, max(0.0, (el - k * 0.7) / 0.45))
        if p <= 0:
            break
        yy = y0 + 130 * S + k * (h - 170 * S) / max(1, len(msgs))
        right = m.get("dir", "r") == "r"
        a, b = (L, R) if right else (R, L)
        e = a + (b - a) * p
        c = tcol(m.get("color", "orange" if right else "blue"))
        d.line([(a, yy), (e, yy)], fill=c, width=max(1, int(4 * S)))
        if p >= 1:
            s_ = 1 if right else -1
            d.polygon([(b, yy), (b - 18 * S * s_, yy - 10 * S), (b - 18 * S * s_, yy + 10 * S)], fill=c)
        d.text(((L + R) / 2, yy - 24 * S), str(m.get("text", "")), font=_mono(24 * S), fill=c, anchor="mm")


def _fmt(v, it):
    dec = int(it.get("decimals", 0))
    s = f"{v:,.{dec}f}"
    return f"{it.get('prefix', '')}{s}{it.get('suffix', '')}"


def draw_counter(d, it, cx, cy, t, S):
    a, b = float(it.get("from", 0)), float(it.get("to", 100))
    p = min(1.0, max(0.0, _since(it, t) / float(it.get("dur", 1.4))))
    p = 1 - (1 - p) ** 3
    v = a + (b - a) * p
    c = tcol(it.get("color", "green"))
    if it.get("label"):
        d.text((cx, cy - 110 * S), str(it["label"]).upper(), font=_mono(28 * S, True), fill=TECH["white"], anchor="mm")
    d.text((cx, cy), _fmt(v, it), font=_big(it.get("size", 130) * S), fill=c, anchor="mm")
    if it.get("unit"):
        d.text((cx, cy + 95 * S), str(it["unit"]), font=_mono(28 * S), fill=TECH["gray"], anchor="mm")


def draw_bar(d, it, cx, cy, t, S):
    w = it.get("w", 760) * S
    a, b = float(it.get("from", 0)), float(it.get("to", 100))
    p = min(1.0, max(0.0, _since(it, t) / float(it.get("dur", 1.2))))
    v = a + (b - a) * (1 - (1 - p) ** 2)
    c = tcol(it.get("color", "red"))
    x0 = cx - w / 2
    if it.get("label"):
        d.text((x0, cy - 46 * S), str(it["label"]).upper(), font=_mono(24 * S, True), fill=TECH["white"], anchor="lm")
        d.text((x0 + w, cy - 46 * S), it.get("value_text") or f"{v:.0f}%", font=_mono(26 * S, True), fill=c, anchor="rm")
    d.rounded_rectangle([x0, cy - 16 * S, x0 + w, cy + 16 * S], 16 * S, fill=(30, 34, 42))
    if v > 0.5:
        d.rounded_rectangle([x0, cy - 16 * S, x0 + w * v / 100, cy + 16 * S], 16 * S, fill=c)
    if it.get("note"):
        d.text((cx, cy + 50 * S), str(it["note"]), font=_mono(22 * S), fill=TECH["gray"], anchor="mm")


def draw_grid(d, it, cx, cy, t, S):
    w, h = it.get("w", 760) * S, it.get("h", 520) * S
    rows, cols = int(it.get("rows", 8)), int(it.get("cols", 6))
    x0, y0 = cx - w / 2, cy - h / 2
    c = tcol(it.get("color", "red"))
    d.rounded_rectangle([x0, y0, x0 + w, y0 + h], 14 * S, outline=c, width=max(1, int(3 * S)), fill=(18, 20, 26))
    if it.get("label"):
        d.text((cx, y0 + 34 * S), str(it["label"]).upper(), font=_mono(26 * S, True), fill=TECH["white"], anchor="mm")
    n = rows * cols
    shown = min(n, int(max(0, _since(it, t)) * n / float(it.get("dur", 2.0))))
    cw, ch = (w - 60 * S) / cols, (h - 100 * S) / rows
    for k in range(shown):
        r, q = divmod(k, cols)
        bx, by = x0 + 30 * S + q * cw, y0 + 70 * S + r * ch
        d.rounded_rectangle([bx + 4 * S, by + 4 * S, bx + cw - 4 * S, by + ch - 4 * S], 6 * S,
                            fill=mix((18, 20, 26), c, 0.35), outline=mix((18, 20, 26), c, 0.7))


def draw_chips(d, it, cx, cy, t, S):
    items = [str(x) for x in it.get("items", [])]
    f = _mono(26 * S, True)
    c = tcol(it.get("color", "purple"))
    ws = [f.getlength(x) + 44 * S for x in items]
    total = sum(ws) + 16 * S * (len(items) - 1)
    x = cx - total / 2
    for k, (txt, w) in enumerate(zip(items, ws)):
        p = min(1.0, max(0.0, (_since(it, t) - k * 0.25) / 0.25))
        if p <= 0:
            break
        yy = cy + (1 - p) * 20 * S
        d.rounded_rectangle([x, yy - 30 * S, x + w, yy + 30 * S], 30 * S, fill=mix(TECH["bg"], c, 0.25 * p), outline=mix(TECH["bg"], c, p),
                            width=max(1, int(3 * S)))
        d.text((x + w / 2, yy), txt, font=f, fill=mix(TECH["bg"], TECH["white"], p), anchor="mm")
        x += w + 16 * S
