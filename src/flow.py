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
    else:  # api / anything else: "{ }"
        f = _font(r * 1.0)
        d.text((cx, cy), "{ }", font=f, fill=colr, anchor="mm")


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
