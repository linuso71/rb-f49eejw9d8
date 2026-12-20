"""More places and props for the "world" style (science, work and everyday-life stories), drawn in code.

Indoor rooms (a wall instead of the sky, like the palace "court"): lab, clinic, study, workshop, classroom.
Outdoor: farm (crop rows), shipyard (beach + water; use the ship_frame / timber props).

Props (drawn on the history-prop layer, so they get the time-of-day light): lab_table, microscope, telescope, globe,
books, blackboard, loom, machine, plough, well, bed, desk, map, lamp, cart, haystack, ship_frame, timber, bookshelf.
Each draw function takes (d, x, y, s, t): x = centre, y = the floor line the characters stand on, s = scale.
"""
from __future__ import annotations

import math
import random

from PIL import Image, ImageDraw

ROOMS = {   # wall top/bottom, floor near/far, trim
    "lab": dict(wall=((214, 228, 234), (186, 204, 214)), ground=((224, 228, 230), (192, 198, 204)), trim=(110, 132, 150)),
    "clinic": dict(wall=((228, 242, 234), (198, 222, 210)), ground=((238, 238, 232), (208, 208, 200)), trim=(84, 148, 128)),
    "study": dict(wall=((156, 110, 74), (122, 84, 56)), ground=((164, 116, 72), (124, 86, 52)), trim=(86, 58, 36)),
    "workshop": dict(wall=((176, 128, 92), (144, 100, 70)), ground=((156, 130, 100), (120, 98, 74)), trim=(96, 66, 44)),
    "classroom": dict(wall=((240, 228, 198), (216, 200, 164)), ground=((180, 132, 88), (142, 102, 66)), trim=(122, 88, 58)),
}
INDOOR = {"court"} | set(ROOMS)
ROOM_LIGHT = {"day": (255, 255, 255), "sunset": (246, 218, 196), "night": (150, 140, 170)}   # indoors stays lit


def _m(c, k):
    return tuple(int(c[i] * k[i] / 255) for i in range(3))


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def room_pal(place: str, time: str) -> dict:
    r = ROOMS[place]
    k = ROOM_LIGHT[time]
    return {"wall": tuple(_m(c, k) for c in r["wall"]), "ground": tuple(_m(c, k) for c in r["ground"]),
            "trim": _m(r["trim"], k), "night": time == "night"}


# ---- room walls (parallax layers) -----------------------------------------------------------------------------------
def _window(d, x, y, w, h, frame, night):
    glass = (40, 52, 96) if night else (178, 214, 236)
    d.rectangle([x - 8, y - 8, x + w + 8, y + h + 8], fill=frame)
    d.rectangle([x, y, x + w, y + h], fill=glass)
    if night:
        d.ellipse([x + w * 0.62, y + h * 0.16, x + w * 0.62 + 34, y + h * 0.16 + 34], fill=(240, 236, 200))
    else:
        d.polygon([(x + w * 0.15, y + h), (x + w * 0.45, y), (x + w * 0.6, y), (x + w * 0.3, y + h)],
                  fill=mix(glass, (255, 255, 255), 0.35))
    d.line([(x + w / 2, y), (x + w / 2, y + h)], fill=frame, width=8)
    d.line([(x, y + h / 2), (x + w, y + h / 2)], fill=frame, width=8)


def _shelf_bottles(d, x, y, w, rnd):
    d.rectangle([x, y, x + w, y + 14], fill=(120, 110, 100))
    bx = x + 12
    while bx < x + w - 30:
        h = rnd.uniform(40, 80)
        c = rnd.choice([(80, 170, 120), (90, 140, 220), (220, 110, 90), (230, 190, 70), (170, 110, 200)])
        if rnd.random() < 0.5:
            d.rectangle([bx, y - h, bx + 26, y], fill=mix(c, (255, 255, 255), 0.25))
            d.rectangle([bx + 8, y - h - 14, bx + 18, y - h], fill=(200, 200, 200))
        else:
            d.polygon([(bx, y), (bx + 34, y), (bx + 22, y - h * 0.7), (bx + 12, y - h * 0.7)], fill=c)
            d.rectangle([bx + 12, y - h, bx + 22, y - h * 0.7], fill=(210, 220, 226))
        bx += rnd.uniform(36, 54)


def _books_row(d, x, y, w, h, rnd):
    bx = x
    while bx < x + w - 10:
        bw = rnd.uniform(14, 28)
        bh = h * rnd.uniform(0.7, 1.0)
        c = rnd.choice([(150, 40, 40), (40, 80, 130), (50, 110, 70), (180, 140, 60), (110, 60, 110), (200, 180, 140)])
        d.rectangle([bx, y - bh, bx + bw, y], fill=c)
        d.line([(bx + 3, y - bh + 10), (bx + bw - 3, y - bh + 10)], fill=mix(c, (255, 230, 150), 0.5), width=2)
        bx += bw + 2


def _chalk(d, x, y, w, h, rnd):
    """Chalk marks on a blackboard: no letters, just sums, shapes and arrows."""
    chalk = (236, 236, 226)
    for k in range(5):
        lx, ly = x + 30 + rnd.uniform(0, w - 200), y + 30 + k * (h - 60) / 5
        for j in range(rnd.randint(4, 8)):     # a squiggly "line of working"
            sx = lx + j * 26
            d.arc([sx, ly, sx + 22, ly + 22], rnd.choice([0, 90, 180]), rnd.choice([200, 270, 360]), fill=chalk, width=3)
    cx, cy = x + w * 0.75, y + h * 0.45
    d.ellipse([cx - 60, cy - 60, cx + 60, cy + 60], outline=chalk, width=4)
    d.line([(cx - 60, cy), (cx + 60, cy)], fill=chalk, width=3)
    d.polygon([(x + w * 0.55, y + h * 0.8), (x + w * 0.68, y + h * 0.55), (x + w * 0.8, y + h * 0.8)], outline=chalk)


def room(place: str, time: str, seed: int, W: int, H: int, HZ: int, WORLD: int):
    """(sky, wall layers, floor image) for an indoor room."""
    from .world import vgrad
    pal = room_pal(place, time)
    rnd = random.Random(seed)
    sky = Image.new("RGBA", (W, H), pal["ground"][1] + (255,))
    sky.paste(vgrad(W, HZ + 120, *pal["wall"]), (0, 0))
    layers = []
    trim, night = pal["trim"], pal["night"]
    wall_dark = mix(pal["wall"][1], (0, 0, 0), 0.12)
    for factor, gap in ((0.3, 520), (0.7, 700)):
        lw = int(W + WORLD * factor + 200)
        im = Image.new("RGBA", (lw, HZ + 140), (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        x = 60
        k = 0
        while x < lw:
            if factor < 0.5:      # the back wall's furniture
                if place == "lab":
                    (_window if k % 2 == 0 else lambda *a: None)(d, x, 260, 260, 300, trim, night)
                    if k % 2:
                        for sy in (420, 600, 780):
                            _shelf_bottles(d, x - 40, sy, 340, rnd)
                elif place == "clinic":
                    if k % 2 == 0:
                        _window(d, x, 260, 240, 300, trim, night)
                        d.rectangle([x - 40, 240, x + 30, 600], fill=(206, 120, 110))       # curtains
                        d.rectangle([x + 210, 240, x + 280, 600], fill=(206, 120, 110))
                    else:
                        d.rectangle([x, 330, x + 260, HZ - 20], fill=(236, 236, 230))     # medicine cabinet
                        d.rectangle([x, 330, x + 260, HZ - 20], outline=trim, width=8)
                        d.rectangle([x + 105, 380, x + 155, 500], fill=(210, 50, 50))
                        d.rectangle([x + 70, 415, x + 190, 465], fill=(210, 50, 50))
                        for sy in (620, 800):
                            _shelf_bottles(d, x + 10, sy, 240, rnd)
                elif place == "study":
                    d.rectangle([x - 20, 200, x + 360, HZ - 10], fill=mix(trim, (0, 0, 0), 0.1))   # bookshelf
                    for sy in range(330, HZ - 40, 150):
                        d.rectangle([x - 10, sy, x + 350, sy + 12], fill=mix(trim, (255, 220, 160), 0.2))
                        _books_row(d, x, sy, 340, 110, rnd)
                    if k % 2:   # framed map next to it
                        mx = x + 400
                        d.rectangle([mx, 300, mx + 220, 470], fill=(170, 130, 60))
                        d.rectangle([mx + 12, 312, mx + 208, 458], fill=(236, 214, 164))
                        d.polygon([(mx + 50, 340), (mx + 120, 330), (mx + 150, 380), (mx + 110, 440), (mx + 60, 420)],
                                  fill=(150, 180, 120))
                elif place == "workshop":
                    d.rectangle([x, 300, x + 340, 620], fill=mix(trim, (255, 220, 170), 0.35))   # pegboard
                    for j in range(4):       # hanging tools
                        tx = x + 40 + j * 80
                        d.line([(tx, 330), (tx, 470 + (j % 2) * 60)], fill=(80, 80, 86), width=10)
                        if j % 2:
                            d.rectangle([tx - 26, 330, tx + 26, 360], fill=(90, 90, 96))   # hammer head
                        else:
                            d.polygon([(tx - 6, 470), (tx + 30, 470), (tx + 6, 530)], fill=(150, 150, 160))  # saw/chisel
                    if k % 2:
                        _window(d, x + 420, 280, 170, 200, trim, night)
                elif place == "classroom":
                    if k % 2 == 0:
                        d.rectangle([x - 14, 300, x + 560, 700], fill=trim)
                        d.rectangle([x, 314, x + 546, 686], fill=(46, 74, 60))
                        _chalk(d, x, 314, 546, 372, rnd)
                    else:
                        _window(d, x, 280, 220, 260, trim, night)
                d.rectangle([x - 300, HZ - 30, x + gap, HZ + 140], fill=mix(wall_dark, (0, 0, 0), 0.15))  # skirting
            else:                 # ceiling beam + hanging light, in front
                d.rectangle([x, 0, x + 70, 70], fill=trim)
                lx = x + 35
                d.line([(lx, 70), (lx, 230)], fill=(70, 60, 50), width=4)
                lit = (255, 226, 140) if night else (236, 226, 190)
                if place in ("lab", "clinic", "classroom"):
                    d.rectangle([lx - 70, 230, lx + 70, 250], fill=(220, 220, 214))
                    d.rectangle([lx - 64, 250, lx + 64, 262], fill=lit)
                else:
                    d.polygon([(lx - 34, 230), (lx + 34, 230), (lx + 20, 290), (lx - 20, 290)], fill=(120, 90, 50))
                    d.ellipse([lx - 16, 262, lx + 16, 300], fill=lit)
            x += gap
            k += 1
        layers.append((im, 0, factor))
    # floor
    from .world import GY
    gw = W + WORLD + 200
    g = vgrad(gw, H - HZ, *pal["ground"]).convert("RGBA")
    d = ImageDraw.Draw(g)
    if place in ("lab", "clinic"):                        # tiles
        for x in range(0, gw, 130):
            d.line([(x, 0), (x - 260, H - HZ)], fill=mix(pal["ground"][0], (0, 0, 0), 0.08), width=3)
        for y in (40, 120, 240, 400, 600):
            d.line([(0, y), (gw, y)], fill=mix(pal["ground"][0], (0, 0, 0), 0.08), width=3)
    else:                                                  # wooden planks
        for y in range(18, H - HZ, 46):
            d.line([(0, y), (gw, y)], fill=mix(pal["ground"][1], (0, 0, 0), 0.18), width=3)
            off = (y * 37) % 400
            for x in range(off, gw, 400):
                d.line([(x, y), (x, y + 46)], fill=mix(pal["ground"][1], (0, 0, 0), 0.18), width=3)
    if place == "study":                                   # rug under the characters
        py = GY - HZ
        d.rectangle([0, py - 30, gw, py + 70], fill=_m((150, 40, 50), ROOM_LIGHT[time]))
        d.rectangle([0, py - 30, gw, py - 20], fill=_m((220, 170, 70), ROOM_LIGHT[time]))
        d.rectangle([0, py + 60, gw, py + 70], fill=_m((220, 170, 70), ROOM_LIGHT[time]))
    return sky, layers, g


def farm_ground(d, gw, py, ground, rnd):
    """Crop rows above and below the path (outdoor farm)."""
    leaf = mix(ground[0], (40, 110, 30), 0.45)
    soil = mix(ground[1], (110, 80, 50), 0.55)
    for band in ((6, py - 50), (py + 70, py + 420)):
        y = band[0]
        k = 0
        while y < band[1]:
            d.rectangle([0, y, gw, y + 14], fill=soil)
            for x in range(int(rnd.uniform(0, 40)), gw, 46):
                h = 18 + (y / 20) + (k % 2) * 6
                d.polygon([(x - 9, y + 8), (x + 9, y + 8), (x + 3, y - h)], fill=leaf)
                d.polygon([(x - 2, y + 8), (x + 14, y + 2), (x + 18, y - h * 0.6)], fill=mix(leaf, (255, 255, 255), 0.12))
            y += 40 + y / 14
            k += 1


# ---- props ----------------------------------------------------------------------------------------------------------
WOOD, DARKWOOD, BRASS, STEEL = (150, 104, 62), (104, 70, 42), (206, 166, 70), (150, 156, 166)


def _table(d, x, y, s, w=420, h=250, col=WOOD):
    w, h = w * s, h * s
    d.rectangle([x - w / 2 + 20 * s, y - h, x - w / 2 + 42 * s, y], fill=mix(col, (0, 0, 0), 0.25))
    d.rectangle([x + w / 2 - 42 * s, y - h, x + w / 2 - 20 * s, y], fill=mix(col, (0, 0, 0), 0.25))
    d.rectangle([x - w / 2, y - h - 26 * s, x + w / 2, y - h], fill=col)
    return y - h - 26 * s     # table-top y


def lab_table(d, x, y, s, t):
    top = _table(d, x, y, s, col=(230, 232, 236))
    for k, (dx, c) in enumerate(((-140, (80, 190, 130)), (-40, (90, 140, 230)), (70, (230, 110, 90)))):
        fx = x + dx * s
        if k == 1:   # round flask on a burner
            d.ellipse([fx - 40 * s, top - 90 * s, fx + 40 * s, top - 10 * s], fill=(214, 232, 240))
            d.chord([fx - 40 * s, top - 90 * s, fx + 40 * s, top - 10 * s], 10, 170, fill=c)
            d.rectangle([fx - 10 * s, top - 140 * s, fx + 10 * s, top - 80 * s], fill=(214, 232, 240))
            for b in range(3):   # bubbles rising
                ph = (t * 0.8 + b / 3) % 1
                d.ellipse([fx - 4 * s + b * 6, top - 60 * s - ph * 110 * s, fx + 6 * s + b * 6,
                           top - 50 * s - ph * 110 * s], fill=(255, 255, 255))
        else:        # conical flask
            d.polygon([(fx - 44 * s, top), (fx + 44 * s, top), (fx + 12 * s, top - 90 * s), (fx - 12 * s, top - 90 * s)],
                      fill=(214, 232, 240))
            d.polygon([(fx - 40 * s, top - 2), (fx + 40 * s, top - 2), (fx + 26 * s, top - 40 * s),
                       (fx - 26 * s, top - 40 * s)], fill=c)
            d.rectangle([fx - 12 * s, top - 130 * s, fx + 12 * s, top - 90 * s], fill=(214, 232, 240))
    rx = x + 160 * s           # test-tube rack
    d.rectangle([rx - 40 * s, top - 30 * s, rx + 40 * s, top - 18 * s], fill=WOOD)
    for k in range(3):
        d.rounded_rectangle([rx - 32 * s + k * 24 * s, top - 90 * s, rx - 20 * s + k * 24 * s, top - 6 * s],
                            radius=6, fill=((220, 90, 90), (90, 180, 120), (90, 130, 220))[k])


def microscope(d, x, y, s, t):
    top = _table(d, x, y, s, w=300)
    m = 1.2 * s
    d.rounded_rectangle([x - 60 * m, top - 20 * m, x + 60 * m, top], radius=6, fill=(40, 44, 52))
    d.line([(x + 30 * m, top - 20 * m), (x + 30 * m, top - 120 * m), (x - 10 * m, top - 170 * m)], fill=(40, 44, 52),
           width=int(22 * m), joint="curve")
    d.rectangle([x - 50 * m, top - 70 * m, x + 20 * m, top - 58 * m], fill=STEEL)                 # stage
    d.line([(x - 40 * m, top - 80 * m), (x - 5 * m, top - 200 * m)], fill=(220, 222, 228), width=int(26 * m))  # tube
    d.line([(x - 5 * m, top - 200 * m), (x + 4 * m, top - 230 * m)], fill=(40, 44, 52), width=int(18 * m))


def telescope(d, x, y, s, t):
    for a in (-0.35, 0.0, 0.35):   # tripod
        d.line([(x, y - 300 * s), (x + math.sin(a) * 200 * s, y)], fill=DARKWOOD, width=int(12 * s))
    d.line([(x - 160 * s, y - 230 * s), (x + 170 * s, y - 420 * s)], fill=BRASS, width=int(40 * s))
    d.line([(x + 120 * s, y - 392 * s), (x + 200 * s, y - 438 * s)], fill=mix(BRASS, (0, 0, 0), 0.2), width=int(52 * s))
    d.ellipse([x - 16 * s, y - 316 * s, x + 16 * s, y - 284 * s], fill=(60, 60, 60))


def globe(d, x, y, s, t):
    d.polygon([(x - 70 * s, y), (x + 70 * s, y), (x + 20 * s, y - 30 * s), (x - 20 * s, y - 30 * s)], fill=DARKWOOD)
    d.rectangle([x - 8 * s, y - 200 * s, x + 8 * s, y - 30 * s], fill=DARKWOOD)
    cy, r = y - 250 * s, 110 * s
    d.ellipse([x - r, cy - r, x + r, cy + r], fill=(70, 130, 200))
    sh = (t * 18) % 220 - 110          # continents slide round
    for dx, dy, rx, ry in ((-40, -30, 40, 28), (30, 20, 34, 44), (90, -40, 26, 20), (-100, 40, 30, 22)):
        cx = x + ((dx + sh + 110) % 220 - 110) * s
        if abs(cx - x) < r - 20 * s:
            d.ellipse([cx - rx * s, cy + dy * s - ry * s, cx + rx * s, cy + dy * s + ry * s], fill=(110, 170, 90))
    d.arc([x - r - 18 * s, cy - r - 18 * s, x + r + 18 * s, cy + r + 18 * s], 100, 290, fill=BRASS, width=int(10 * s))


def books(d, x, y, s, t):
    top = _table(d, x, y, s, w=300, h=200)
    by = top
    for k, (w, c) in enumerate(((200, (150, 40, 40)), (180, (40, 80, 130)), (210, (60, 120, 70)), (170, (180, 140, 60)))):
        d.rectangle([x - w / 2 * s + k * 6, by - 30 * s, x + w / 2 * s + k * 6, by], fill=c)
        d.rectangle([x - w / 2 * s + k * 6 + 6, by - 24 * s, x + w / 2 * s + k * 6 - 2, by - 20 * s], fill=(240, 230, 200))
        by -= 30 * s
    d.polygon([(x + 60 * s, by), (x + 150 * s, by - 10 * s), (x + 150 * s, by + 4), (x + 60 * s, by + 10)],
              fill=(240, 236, 220))


def blackboard(d, x, y, s, t):
    for a in (-1, 1):
        d.line([(x + a * 150 * s, y), (x + a * 110 * s, y - 520 * s)], fill=DARKWOOD, width=int(16 * s))
    d.rectangle([x - 210 * s, y - 500 * s, x + 210 * s, y - 220 * s], fill=DARKWOOD)
    d.rectangle([x - 196 * s, y - 486 * s, x + 196 * s, y - 234 * s], fill=(46, 74, 60))
    _chalk(d, x - 196 * s, y - 486 * s, 392 * s, 252 * s, random.Random(int(x) // 50))


def loom(d, x, y, s, t):
    w, h = 460 * s, 380 * s
    for a in (-1, 1):
        d.rectangle([x + a * w / 2 - 16 * s, y - h, x + a * w / 2 + 16 * s, y], fill=DARKWOOD)
    d.rectangle([x - w / 2, y - h, x + w / 2, y - h + 26 * s], fill=WOOD)
    d.rectangle([x - w / 2, y - 120 * s, x + w / 2, y - 96 * s], fill=WOOD)
    for k in range(int(w / (10 * s))):          # warp threads
        lx = x - w / 2 + 20 * s + k * 10 * s
        if lx > x + w / 2 - 20 * s:
            break
        d.line([(lx, y - h + 26 * s), (lx, y - 120 * s)], fill=(236, 226, 200), width=2)
    cloth_top = y - 230 * s
    d.rectangle([x - w / 2 + 20 * s, cloth_top, x + w / 2 - 20 * s, y - 120 * s], fill=(176, 40, 70))   # woven silk
    for k in range(5):
        d.line([(x - w / 2 + 20 * s, cloth_top + 14 * s + k * 20 * s), (x + w / 2 - 20 * s, cloth_top + 14 * s + k * 20 * s)],
               fill=(230, 180, 70), width=int(4 * s))
    sx = x + math.sin(t * 2.2) * (w / 2 - 50 * s)      # shuttle flying across
    d.polygon([(sx - 40 * s, cloth_top - 8 * s), (sx + 40 * s, cloth_top - 8 * s), (sx + 20 * s, cloth_top - 22 * s),
               (sx - 20 * s, cloth_top - 22 * s)], fill=(120, 80, 40))


def _gear(d, cx, cy, r, teeth, ang, col):
    pts = []
    for k in range(teeth * 2):
        a = ang + k * math.pi / teeth
        rr = r if k % 2 == 0 else r * 0.82
        pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
    d.polygon(pts, fill=col)
    d.ellipse([cx - r * 0.3, cy - r * 0.3, cx + r * 0.3, cy + r * 0.3], fill=mix(col, (0, 0, 0), 0.35))


def machine(d, x, y, s, t):
    d.rectangle([x - 220 * s, y - 260 * s, x + 220 * s, y], fill=(96, 104, 116))
    d.rectangle([x - 220 * s, y - 260 * s, x + 220 * s, y - 236 * s], fill=(70, 76, 86))
    _gear(d, x - 90 * s, y - 360 * s, 110 * s, 12, t * 1.2, STEEL)
    _gear(d, x + 80 * s, y - 330 * s, 76 * s, 9, -t * 1.2 * 12 / 9 + 0.2, BRASS)
    d.rectangle([x + 150 * s, y - 520 * s, x + 190 * s, y - 260 * s], fill=(70, 76, 86))             # chimney
    for k in range(3):
        ph = (t * 0.5 + k / 3) % 1
        r = (20 + ph * 50) * s
        d.ellipse([x + 170 * s - r, y - 540 * s - ph * 200 * s - r, x + 170 * s + r, y - 540 * s - ph * 200 * s + r],
                  fill=(200, 200, 204, int(200 * (1 - ph))))
    d.ellipse([x - 160 * s, y - 180 * s, x - 120 * s, y - 140 * s], fill=(230, 80, 60) if int(t * 2) % 2 else (120, 40, 30))


def plough(d, x, y, s, t):
    d.line([(x - 200 * s, y - 60 * s), (x + 140 * s, y - 30 * s)], fill=DARKWOOD, width=int(18 * s))    # beam
    d.line([(x + 100 * s, y - 30 * s), (x + 180 * s, y - 240 * s)], fill=DARKWOOD, width=int(14 * s))   # handle
    d.polygon([(x + 90 * s, y - 40 * s), (x + 150 * s, y - 30 * s), (x + 60 * s, y)], fill=STEEL)        # share
    d.line([(x - 200 * s, y - 60 * s), (x - 260 * s, y - 120 * s)], fill=DARKWOOD, width=int(12 * s))


def well(d, x, y, s, t):
    d.rectangle([x - 130 * s, y - 150 * s, x + 130 * s, y], fill=(176, 110, 80))
    for k in range(3):
        for j in range(5):
            bx = x - 130 * s + j * 52 * s + (k % 2) * 26 * s
            d.rectangle([bx, y - 150 * s + k * 50 * s, bx + 48 * s, y - 104 * s + k * 50 * s],
                        outline=(140, 84, 60), width=3)
    d.ellipse([x - 130 * s, y - 170 * s, x + 130 * s, y - 130 * s], fill=(60, 50, 50))
    for a in (-1, 1):
        d.rectangle([x + a * 120 * s - 10 * s, y - 380 * s, x + a * 120 * s + 10 * s, y - 150 * s], fill=DARKWOOD)
    d.polygon([(x - 170 * s, y - 370 * s), (x + 170 * s, y - 370 * s), (x, y - 460 * s)], fill=(160, 80, 60))
    sw = math.sin(t * 1.5) * 10 * s
    d.line([(x, y - 370 * s), (x + sw, y - 230 * s)], fill=(120, 100, 70), width=3)
    d.rectangle([x + sw - 22 * s, y - 230 * s, x + sw + 22 * s, y - 190 * s], fill=(130, 130, 140))


def bed(d, x, y, s, t):
    d.rectangle([x - 260 * s, y - 170 * s, x + 260 * s, y - 140 * s], fill=STEEL)
    for a in (-1, 1):
        d.rectangle([x + a * 250 * s - 10 * s, y - (300 if a < 0 else 210) * s, x + a * 250 * s + 10 * s, y], fill=STEEL)
    d.rounded_rectangle([x - 250 * s, y - 220 * s, x + 250 * s, y - 170 * s], radius=14, fill=(246, 246, 240))
    d.rounded_rectangle([x - 240 * s, y - 250 * s, x - 130 * s, y - 210 * s], radius=16, fill=(255, 255, 255))
    d.rounded_rectangle([x - 110 * s, y - 214 * s, x + 250 * s, y - 160 * s], radius=10, fill=(120, 170, 210))


def desk(d, x, y, s, t):
    top = _table(d, x, y, s, w=440, h=240, col=DARKWOOD)
    d.rectangle([x - 200 * s, top + 26 * s, x - 40 * s, y - 20 * s], fill=mix(DARKWOOD, (0, 0, 0), 0.15))  # drawers
    d.polygon([(x - 150 * s, top), (x + 10 * s, top), (x + 30 * s, top - 8 * s), (x - 130 * s, top - 8 * s)],
              fill=(244, 238, 220))                                                                    # papers
    d.ellipse([x + 70 * s, top - 34 * s, x + 110 * s, top], fill=(30, 30, 50))                         # ink pot
    d.line([(x + 90 * s, top - 30 * s), (x + 140 * s, top - 120 * s)], fill=(240, 240, 240), width=int(6 * s))  # quill
    fl = 1 + 0.15 * math.sin(t * 15)                                                                    # oil lamp
    d.ellipse([x + 150 * s, top - 30 * s, x + 210 * s, top], fill=BRASS)
    d.ellipse([x + 170 * s, top - 30 * s - 40 * s * fl, x + 190 * s, top - 24 * s], fill=(255, 190, 60))


def wall_map(d, x, y, s, t):
    d.line([(x - 120 * s, y), (x - 100 * s, y - 470 * s)], fill=DARKWOOD, width=int(12 * s))
    d.line([(x + 120 * s, y), (x + 100 * s, y - 470 * s)], fill=DARKWOOD, width=int(12 * s))
    d.rectangle([x - 200 * s, y - 470 * s, x + 200 * s, y - 200 * s], fill=(236, 214, 164))
    d.rectangle([x - 200 * s, y - 470 * s, x + 200 * s, y - 200 * s], outline=(150, 110, 60), width=int(8 * s))
    d.polygon([(x - 90 * s, y - 430 * s), (x + 10 * s, y - 440 * s), (x + 60 * s, y - 380 * s), (x + 30 * s, y - 300 * s),
               (x - 10 * s, y - 230 * s), (x - 50 * s, y - 300 * s), (x - 120 * s, y - 360 * s)], fill=(160, 186, 120))
    for k in range(6):      # dotted route
        d.ellipse([x - 70 * s + k * 22 * s, y - 380 * s + k * 18 * s, x - 62 * s + k * 22 * s, y - 372 * s + k * 18 * s],
                  fill=(190, 40, 40))
    d.line([(x + 50 * s, y - 280 * s), (x + 74 * s, y - 256 * s)], fill=(190, 40, 40), width=int(6 * s))
    d.line([(x + 74 * s, y - 280 * s), (x + 50 * s, y - 256 * s)], fill=(190, 40, 40), width=int(6 * s))


def lamp(d, x, y, s, t):
    d.polygon([(x - 50 * s, y), (x + 50 * s, y), (x + 14 * s, y - 30 * s), (x - 14 * s, y - 30 * s)], fill=BRASS)
    d.rectangle([x - 8 * s, y - 330 * s, x + 8 * s, y - 30 * s], fill=BRASS)
    d.chord([x - 50 * s, y - 370 * s, x + 50 * s, y - 310 * s], 0, 180, fill=BRASS)
    fl = 1 + 0.18 * math.sin(t * 16 + x)
    d.ellipse([x - 50 * s, y - 380 * s - 70 * s * fl, x + 50 * s, y - 330 * s], fill=(255, 200, 90, 90))
    d.ellipse([x - 14 * s, y - 360 * s - 44 * s * fl, x + 14 * s, y - 336 * s], fill=(255, 170, 50))
    d.ellipse([x - 6 * s, y - 352 * s - 24 * s * fl, x + 6 * s, y - 338 * s], fill=(255, 240, 160))


def cart(d, x, y, s, t):
    d.rectangle([x - 200 * s, y - 210 * s, x + 160 * s, y - 180 * s], fill=WOOD)
    d.line([(x + 160 * s, y - 195 * s), (x + 330 * s, y - 150 * s)], fill=DARKWOOD, width=int(14 * s))
    for k in range(4):
        d.rectangle([x - 190 * s + k * 90 * s, y - 280 * s, x - 176 * s + k * 90 * s, y - 210 * s], fill=DARKWOOD)
    r = 110 * s
    cx, cy = x - 20 * s, y - r
    d.ellipse([cx - r, cy - r, cx + r, cy + r], outline=DARKWOOD, width=int(16 * s))
    for k in range(8):
        a = k * math.pi / 4
        d.line([(cx, cy), (cx + r * math.cos(a), cy + r * math.sin(a))], fill=DARKWOOD, width=int(8 * s))
    d.ellipse([cx - 18 * s, cy - 18 * s, cx + 18 * s, cy + 18 * s], fill=DARKWOOD)


def haystack(d, x, y, s, t):
    c = (226, 186, 90)
    d.chord([x - 200 * s, y - 380 * s, x + 200 * s, y + 20 * s], 180, 360, fill=c)
    d.rectangle([x - 200 * s, y - 180 * s, x + 200 * s, y], fill=c)
    rnd = random.Random(int(x))
    for _ in range(40):
        sx, sy = x + rnd.uniform(-180, 180) * s, y - rnd.uniform(10, 300) * s
        if (sx - x) ** 2 / (200 * s) ** 2 + ((sy - (y - 180 * s)) / (200 * s)) ** 2 < 1 or sy > y - 180 * s:
            d.line([(sx, sy), (sx + rnd.uniform(-20, 20) * s, sy - 22 * s)], fill=(190, 150, 60), width=3)


def ship_frame(d, x, y, s, t):
    d.rectangle([x - 360 * s, y - 40 * s, x + 360 * s, y], fill=(120, 110, 100))          # slipway blocks
    keel_y = y - 70 * s
    d.line([(x - 380 * s, keel_y - 60 * s), (x - 340 * s, keel_y), (x + 330 * s, keel_y), (x + 400 * s, keel_y - 120 * s)],
           fill=DARKWOOD, width=int(22 * s), joint="curve")
    for k in range(9):      # ribs
        rx = x - 280 * s + k * 70 * s
        h = (230 - abs(k - 4) * 22) * s
        d.arc([rx - 60 * s, keel_y - h, rx + 60 * s, keel_y + h * 0.3], 180, 360, fill=WOOD, width=int(12 * s))
    d.line([(x - 300 * s, keel_y - 200 * s), (x + 310 * s, keel_y - 200 * s)], fill=WOOD, width=int(10 * s))  # gunwale
    for a in (-1, 1):      # scaffolding
        d.line([(x + a * 420 * s, y), (x + a * 420 * s, y - 420 * s)], fill=(170, 140, 100), width=int(10 * s))
        d.line([(x + a * 420 * s, y - 300 * s), (x + a * 300 * s, y - 300 * s)], fill=(170, 140, 100), width=int(10 * s))


def timber(d, x, y, s, t):
    r = 34 * s
    for row, n in enumerate((4, 3, 2)):
        for k in range(n):
            cx = x + (k - (n - 1) / 2) * 2 * r
            cy = y - r - row * 1.7 * r
            d.rectangle([cx - r * 0.2, cy - r, cx + r * 3, cy + r], fill=WOOD)
            d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(206, 160, 104))
            d.ellipse([cx - r * 0.5, cy - r * 0.5, cx + r * 0.5, cy + r * 0.5], outline=(160, 116, 70), width=3)


def bookshelf(d, x, y, s, t):
    w, h = 300 * s, 520 * s
    d.rectangle([x - w / 2, y - h, x + w / 2, y], fill=DARKWOOD)
    rnd = random.Random(int(x))
    for k in range(4):
        sy = y - h + 40 * s + k * 120 * s
        d.rectangle([x - w / 2 + 10 * s, sy + 96 * s, x + w / 2 - 10 * s, sy + 108 * s], fill=WOOD)
        _books_row(d, x - w / 2 + 14 * s, sy + 96 * s, w - 28 * s, 90 * s, rnd)


PROPS = {"lab_table": lab_table, "microscope": microscope, "telescope": telescope, "globe": globe, "books": books,
         "blackboard": blackboard, "loom": loom, "machine": machine, "plough": plough, "well": well, "bed": bed,
         "desk": desk, "map": wall_map, "lamp": lamp, "cart": cart, "haystack": haystack, "ship_frame": ship_frame,
         "timber": timber, "bookshelf": bookshelf}
