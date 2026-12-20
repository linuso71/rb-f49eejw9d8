"""Animated 2D "world" style (flat vector, parallax): layered scenery drawn in code, time of day + weather,
a moving camera, and procedurally animated characters. No AI images needed.

Scene spec (script scene["world"]):
{
  "time": "day" | "sunset" | "night",
  "weather": null | "fireflies" | "rain" | "leaves" | "fog",
  "camera": {"x": 800} | {"from": 0, "to": 900} | {"follow": "hare", "lead": 120},
  "zoom": [1.0, 1.08],              # slow push across the scene;  "punch_on": "cue" -> quick dramatic zoom
  "shake_on": "cue",
  "fade_in": true,
  "actors": [{"id": "hare", "kind": "hare", "x": 600, "to_x": 1500, "move_on": "cue", "move_dur": 3,
              "action": "run", "then": "idle", "switch_on": "cue", "switch_to": "sleep", "face": 1,
              "emote": "!", "emote_on": "cue", "tears": false, "scale": 1.0, "color": "white"}],
  "props": [{"type": "tree" | "pine" | "bush" | "thorns" | "rock" | "finish" | "sign" | "pond" | "crowd" | "flowers",
             "x": 900, "text": "...", "front": false, "n": 6}],
  "card": {"text": "10 मिनट पहले…", "on": "cue"},  # big board in the sky (like a highway gantry sign)
  "picture": {"image": "<script photos id>", "label": "...", "on": "cue"}   # framed AI picture in the sky
}
World x is in pixels along one long continuous world, so every scene of a video shares the same landscape.
"""
from __future__ import annotations

import math
import random
from functools import lru_cache

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter, ImageFont

from . import config, look

W, H = 1080, 1920
HZ = 1090            # horizon line
GY = 1420            # where characters stand (captions go below, at CAP_Y)
CAP_Y = 1640
WORLD = 4200         # world width (px) the camera can travel over
FPS = 30

PAL = {
    "day": dict(sky=((92, 168, 236), (198, 232, 250)), far=(150, 192, 205), mid=(112, 172, 128), near=(84, 150, 92),
                ground=((104, 170, 74), (58, 118, 50)), canopy=((58, 138, 72), (84, 166, 84)), trunk=(112, 80, 56),
                path=(212, 186, 132), tint=None, cloud=(255, 255, 255)),
    "sunset": dict(sky=((72, 58, 128), (252, 160, 104)), far=(176, 112, 130), mid=(126, 92, 112), near=(96, 80, 88),
                   ground=((104, 112, 62), (52, 66, 40)), canopy=((66, 90, 60), (90, 112, 66)), trunk=(86, 60, 50),
                   path=(196, 150, 112), tint=(255, 214, 186), cloud=(255, 196, 170)),
    "night": dict(sky=((8, 14, 40), (38, 54, 102)), far=(38, 54, 92), mid=(28, 44, 72), near=(22, 40, 56),
                  ground=((30, 58, 46), (10, 26, 22)), canopy=((20, 46, 44), (28, 60, 52)), trunk=(40, 36, 44),
                  path=(66, 72, 92), tint=(168, 178, 218), cloud=(70, 84, 120)),
}


def _font(size: int, display: bool = False) -> ImageFont.FreeTypeFont:
    path = config.FONTS / ("Anton-Regular.ttf" if display else "Mukta-ExtraBold.ttf")
    if not path.exists():
        path = config.FONT_HINDI
    return ImageFont.truetype(str(path), size, layout_engine=ImageFont.Layout.RAQM)


def ease(p: float) -> float:
    p = min(1.0, max(0.0, p))
    return p * p * (3 - 2 * p)


def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))


def ell(cx, cy, rx, ry, ang=0.0, n=40):
    """Rotated ellipse as a polygon (angle in degrees)."""
    c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    pts = []
    for k in range(n):
        a = 2 * math.pi * k / n
        x, y = rx * math.cos(a), ry * math.sin(a)
        pts.append((cx + x * c - y * s, cy + x * s + y * c))
    return pts


def vgrad(w, h, top, bot) -> Image.Image:
    t = np.linspace(0, 1, h)[:, None]
    arr = (np.array(top)[None, None, :] * (1 - t[..., None]) + np.array(bot)[None, None, :] * t[..., None])
    return Image.fromarray(np.repeat(arr, w, axis=1).astype(np.uint8), "RGB")


# ---------------------------------------------------------------- scenery (built once per time of day)

def _ridge(rnd, width, base, amp, waves):
    phases = [(rnd.uniform(0, 6.28), rnd.uniform(0.6, 1.6)) for _ in range(waves)]
    xs = np.arange(0, width + 8, 8)
    ys = base + sum(amp / (k + 1) * np.sin(xs / (380 / ((k + 1) * f)) + p) for k, (p, f) in enumerate(phases))
    return list(zip(xs.tolist(), ys.tolist()))


def _tree(d, x, y, s, pal, rnd, kind="round"):
    c1, c2 = pal["canopy"]
    d.rectangle([x - 10 * s, y - 120 * s, x + 10 * s, y], fill=pal["trunk"])
    if kind == "pine":
        for k in range(3):
            w, top = (78 - k * 16) * s, y - (90 + k * 55) * s
            d.polygon([(x - w, top + 80 * s), (x + w, top + 80 * s), (x, top - 30 * s)], fill=c1 if k % 2 else c2)
    else:
        for (dx, dy, r, c) in [(-34, -150, 62, c1), (36, -158, 58, c1), (0, -200, 70, c2), (-10, -140, 60, c2)]:
            d.ellipse([x + (dx - r) * s, y + (dy - r) * s, x + (dx + r) * s, y + (dy + r) * s], fill=c)


TIMEMUL = {"day": (255, 255, 255), "sunset": (236, 192, 172), "night": (78, 92, 140)}
PLACE = {   # day colours; other times are multiplied by TIMEMUL
    "desert": dict(far=(222, 176, 120), mid=(210, 160, 104), near=(198, 146, 94), ground=((232, 196, 136), (204, 160, 104)),
                   path=(240, 214, 160), canopy=((120, 140, 70), (140, 160, 80)), trunk=(120, 90, 60)),
    "mountains": dict(far=(150, 166, 196), mid=(110, 140, 150), near=(84, 130, 96)),
    "sea": dict(ground=((236, 214, 166), (214, 186, 136)), path=(240, 222, 180), water=((70, 150, 200), (40, 104, 160))),
    "court": dict(wall=((236, 206, 160), (206, 166, 116)), ground=((226, 204, 176), (190, 160, 128)), path=(170, 34, 50)),
}
PLACE["shipyard"] = PLACE["sea"]
SEA = ("sea", "shipyard")


def _mul(c, m):
    return tuple(int(c[i] * m[i] / 255) for i in range(3))


def place_pal(place: str, time: str) -> dict:
    pal = dict(PAL[time])
    m = TIMEMUL[time]
    for k, v in PLACE.get(place, {}).items():
        pal[k] = tuple(_mul(c, m) for c in v) if isinstance(v[0], tuple) else _mul(v, m)
    return pal


def _skyline(d, rnd, lw, base, col, kind):
    """Distant silhouettes: palaces/forts (city), huts (village)."""
    x = rnd.uniform(0, 200)
    while x < lw:
        if kind == "city":
            w, h = rnd.uniform(120, 260), rnd.uniform(120, 300)
            d.rectangle([x, base - h, x + w, base + 20], fill=col)
            if rnd.random() < 0.6:
                d.ellipse([x + w * 0.2, base - h - w * 0.45, x + w * 0.8, base - h + w * 0.15], fill=col)
                d.line([(x + w / 2, base - h - w * 0.45), (x + w / 2, base - h - w * 0.6)], fill=col, width=4)
            else:
                for k in range(int(w // 30)):
                    d.rectangle([x + k * 30, base - h - 18, x + k * 30 + 16, base - h], fill=col)
            x += w + rnd.uniform(10, 90)
        else:
            w = rnd.uniform(110, 170)
            d.rectangle([x, base - 70, x + w, base + 20], fill=col)
            d.polygon([(x - 20, base - 60), (x + w / 2, base - 140), (x + w + 20, base - 60)], fill=mix(col, (0, 0, 0), 0.15))
            x += w + rnd.uniform(120, 400)


@lru_cache(maxsize=8)
def scenery(time: str, seed: int, place: str = "meadow", tone: str = ""):
    """Parallax layers: list of (image, y_offset, factor). Same seed -> same landscape at any time of day."""
    from . import sets
    if place in sets.ROOMS:      # lab / clinic / study / workshop / classroom (src/sets.py)
        sky, walls, floor = sets.room(place, time, seed, W, H, HZ, WORLD)
        fg = Image.new("RGBA", (int(W + WORLD * 1.35 + 200), 260), (0, 0, 0, 0))
        return look.depth(sky, walls + [(floor, HZ, 1.0), (fg, H - 150, 1.35)], place, time, True, seed, tone)
    sky, layers = _scenery_flat(time, seed, place, tone)
    return look.depth(sky, layers, place, time, place in INDOOR, seed, tone)


def _scenery_flat(time: str, seed: int, place: str = "meadow", tone: str = ""):
    from . import sets
    pal = place_pal(place, time)
    rnd = random.Random(seed)
    layers = []
    sky = Image.new("RGBA", (W, H), pal["ground"][1] + (255,))
    if place == "court":    # indoors: a palace wall with arches instead of the sky
        sky.paste(vgrad(W, HZ + 120, *pal["wall"]), (0, 0))
    else:
        sky.paste(vgrad(W, HZ + 120, *pal["sky"]), (0, 0))
    if time == "night" and place != "court":
        d = ImageDraw.Draw(sky)
        for _ in range(140):
            x, y, r = rnd.uniform(0, W), rnd.uniform(0, HZ - 150), rnd.choice([1, 1, 2, 2, 3])
            d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 240, rnd.randint(120, 255)))
    if place == "court":
        for factor, gap, wcol in ((0.3, 330, mix(pal["wall"][1], (0, 0, 0), 0.12)), (0.7, 560, mix(pal["wall"][1], (0, 0, 0), 0.3))):
            lw = int(W + WORLD * factor + 200)
            im = Image.new("RGBA", (lw, HZ + 140), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            x = 0
            while x < lw:
                if factor < 0.5:      # arch niches on the back wall
                    d.chord([x + 40, 300, x + 250, 560], 180, 360, fill=wcol)
                    d.rectangle([x + 40, 430, x + 250, HZ - 60], fill=wcol)
                    d.rectangle([x, HZ - 40, x + gap, HZ + 140], fill=mix(wcol, (0, 0, 0), 0.1))
                else:                 # carved pillars in front
                    d.rectangle([x + 20, 220, x + 110, HZ + 140], fill=wcol)
                    d.rectangle([x, 200, x + 130, 250], fill=mix(wcol, (255, 230, 150), 0.25))
                    d.rectangle([x, HZ + 60, x + 130, HZ + 140], fill=mix(wcol, (255, 230, 150), 0.25))
                x += gap
            if factor > 0.5:          # hanging lamps
                for lx in range(260, lw, gap):
                    d.line([(lx, 0), (lx, 300)], fill=(90, 70, 40), width=4)
                    d.polygon([(lx - 30, 300), (lx + 30, 300), (lx, 360)], fill=(230, 180, 60))
            layers.append((im, 0, factor))
    else:
        ridges = [("far", HZ - 150, 70, 0.15, pal["far"], 0), ("mid", HZ - 70, 55, 0.35, pal["mid"], 26),
                  ("near", HZ + 10, 35, 0.6, pal["near"], 34)]
        if place == "mountains":
            ridges[0] = ("far", HZ - 330, 230, 0.12, pal["far"], 0)
            ridges[1] = ("mid", HZ - 150, 110, 0.3, pal["mid"], 30)
        if place == "desert":
            ridges = [(n, b, a * 0.6, f, c, 2 if n == "near" else 0) for n, b, a, f, c, _ in ridges]
        if place in SEA:
            ridges = [("far", HZ - 40, 25, 0.12, pal["far"], 0)]
        elif place != "mountains":      # a pale far-away range fills the empty sky above the hills
            ridges.insert(0, ("distant", HZ - 270, 140, 0.05, mix(pal["far"], pal["sky"][1], 0.35), 0))
        for name, base, amp, factor, col, trees in ridges:
            lw = int(W + WORLD * factor + 200)
            top = int(base - amp * 2.2 - 260)
            im = Image.new("RGBA", (lw, HZ + 140 - top), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            pts = [(x, y - top) for x, y in _ridge(rnd, lw, base, amp, 3)]
            d.polygon(pts + [(lw, im.height), (0, im.height)], fill=col)
            if place == "mountains" and name == "far":   # snow caps
                snow = _mul((246, 248, 252), TIMEMUL[time])
                ys = [q[1] for q in pts]
                lim = min(ys) + (max(ys) - min(ys)) * 0.3
                for i in range(1, len(pts) - 1):
                    if pts[i][1] < lim and pts[i][1] <= pts[i - 1][1] and pts[i][1] <= pts[i + 1][1]:
                        x0, y0 = pts[i]
                        d.polygon([(x0 - 70, y0 + 60), (x0, y0), (x0 + 70, y0 + 60), (x0 + 30, y0 + 45), (x0, y0 + 70),
                                   (x0 - 30, y0 + 45)], fill=snow)
            if place in ("city", "village") and name == ("mid" if place == "city" else "near"):
                _skyline(d, rnd, lw, int(np.mean([q[1] for q in pts])) + 10, mix(col, (0, 0, 0), 0.12), place)
            for _ in range(trees):  # tree silhouettes standing on the ridge
                x = rnd.uniform(0, lw)
                yy = np.interp(x, [p[0] for p in pts], [p[1] for p in pts])
                s = (0.45 if name == "mid" else 0.75) * rnd.uniform(0.8, 1.2)
                tp = dict(pal, canopy=(mix(col, (0, 0, 0), 0.18), mix(col, (0, 0, 0), 0.08)), trunk=mix(col, (0, 0, 0), 0.3))
                _tree(d, x, yy + 6, s, tp, rnd, rnd.choice(["round", "pine"]))
            layers.append((im, top, factor))
    # ground (moves with the camera)
    gw = W + WORLD + 200
    g = vgrad(gw, H - HZ, *pal["ground"]).convert("RGBA")
    d = ImageDraw.Draw(g)
    py = GY - HZ
    if place in SEA:        # open water down to the beach
        g.paste(vgrad(gw, py - 70, *pal["water"]), (0, 0))
    if place == "court":    # marble floor + red carpet
        for x in range(0, gw, 160):
            d.line([(x, 0), (x - 300, H - HZ)], fill=mix(pal["ground"][0], (0, 0, 0), 0.08), width=3)
        d.rectangle([0, py - 40, gw, py + 60], fill=pal["path"])
        d.rectangle([0, py - 40, gw, py - 28], fill=_mul((230, 180, 60), TIMEMUL[time]))
        d.rectangle([0, py + 48, gw, py + 60], fill=_mul((230, 180, 60), TIMEMUL[time]))
    elif place not in SEA:
        if place == "farm":
            sets.farm_ground(d, gw, py, pal["ground"], rnd)
        if not (tone == "moody" and place in ("meadow", "mountains", "farm")):   # storybook look: open grass
            d.rectangle([0, py - 34, gw, py + 46], fill=pal["path"])            # dirt track the characters use
            d.rectangle([0, py - 34, gw, py - 28], fill=mix(pal["path"], (0, 0, 0), 0.15))
    if place not in ("court", "farm") + SEA:
        dense = 30 if place == "desert" else 9
        for _ in range(int(gw / dense)):                                    # grass tufts + pebbles
            x, y = rnd.uniform(0, gw), rnd.uniform(10, H - HZ)
            if py - 40 < y < py + 52:
                if rnd.random() < 0.3:
                    r = rnd.uniform(2, 5)
                    d.ellipse([x - r, y - r * 0.6, x + r, y + r * 0.6], fill=mix(pal["path"], (0, 0, 0), 0.25))
                continue
            h = rnd.uniform(8, 22) * (0.5 + y / (H - HZ))
            c = mix(pal["ground"][0], (255, 255, 255) if rnd.random() < 0.5 else (0, 0, 0), 0.12)
            d.polygon([(x - 4, y), (x + 4, y), (x + rnd.uniform(-6, 6), y - h)], fill=c)
        for _ in range(int(gw / 120) if place != "desert" else 0):           # little flowers
            x, y = rnd.uniform(0, gw), rnd.choice([rnd.uniform(20, py - 50), rnd.uniform(py + 70, 700)])
            c = rnd.choice([(250, 220, 90), (250, 140, 160), (255, 255, 255), (190, 150, 250)])
            if time == "night":
                c = mix(c, pal["ground"][1], 0.6)
            for a in range(5):
                ax, ay = x + 6 * math.cos(a * 1.26), y + 6 * math.sin(a * 1.26)
                d.ellipse([ax - 4, ay - 4, ax + 4, ay + 4], fill=c)
    layers.append((g, HZ, 1.0))
    # foreground bushes (move faster than the ground)
    fw = int(W + WORLD * 1.35 + 200)
    fg = Image.new("RGBA", (fw, 260), (0, 0, 0, 0))
    if place not in ("court",):
        d = ImageDraw.Draw(fg)
        fc = mix(pal["ground"][1], (0, 0, 0), 0.35)
        x = 0.0
        while x < fw:
            x += rnd.uniform(300, 700) * (2.5 if place in ("sea", "shipyard", "desert") else 1)
            for k in range(rnd.randint(3, 6)):
                r = rnd.uniform(50, 110)
                cx = x + k * r * 0.9
                d.ellipse([cx - r, 260 - r * 1.1, cx + r, 260 + r], fill=fc)
    layers.append((fg, H - 150, 1.35))
    return sky, layers


def waves(frame, pal, t, cx):
    """Moving wave lines on the sea."""
    d = ImageDraw.Draw(frame)
    top, bot = HZ, GY - 70
    wc = mix(pal["water"][0], (255, 255, 255), 0.35)
    for k in range(14):
        y = top + (bot - top) * (k + 0.5) / 14
        sp = 20 + k * 6
        length = 40 + k * 8
        for j in range(6):
            x = (j * 260 + k * 90 + t * sp - cx * (0.4 + 0.6 * k / 14)) % (W + 300) - 150
            d.line([(x, y), (x + length, y)], fill=wc, width=2 + k // 5)
    # foam on the beach
    for j in range(8):
        x = (j * 170 + math.sin(t * 1.2 + j) * 30 - cx) % (W + 200) - 100
        d.ellipse([x - 70, bot - 8 + math.sin(t * 1.5 + j) * 6, x + 70, bot + 10 + math.sin(t * 1.5 + j) * 6],
                  fill=(250, 250, 250))


# ---------------------------------------------------------------- characters

FUR = {"white": ((244, 242, 238), (226, 222, 216)), "brown": ((184, 132, 88), (160, 112, 72)),
       "gray": ((170, 170, 178), (146, 146, 156))}


def _eye(d, x, y, r, closed=False, sad=False):
    if closed:
        d.arc([x - r, y - r * 0.6, x + r, y + r * 0.9], 200 if sad else 20, 340 if sad else 160,
              fill=(40, 30, 30), width=max(2, int(r * 0.45)))
        return
    d.ellipse([x - r, y - r, x + r, y + r], fill=(30, 24, 26))
    d.ellipse([x - r * 0.15, y - r * 0.65, x + r * 0.45, y - r * 0.05], fill=(255, 255, 255))
    if sad:
        d.line([x - r * 1.2, y - r * 1.5, x + r * 0.9, y - r * 1.0], fill=(40, 30, 30), width=max(2, int(r * 0.4)))


def draw_hare(d, t, action, ph, color="white"):
    """Canvas 600x520, feet on y=500, facing right."""
    c1, c2 = FUR.get(color, FUR["white"])
    pink = (246, 170, 180)
    blink = (t % 3.3) < 0.12
    if action in ("sleep", "fall"):
        br = math.sin(t * 2) * 4                                   # slow breathing
        d.ellipse([130, 478, 480, 508], fill=(0, 0, 0, 60))
        d.polygon(ell(270, 420 - br / 2, 120, 72 + br), fill=c1)    # curled body
        d.polygon(ell(220, 440, 62, 50), fill=c2)                   # haunch
        d.ellipse([130, 395, 182, 447], fill=(255, 255, 255))       # tail
        d.ellipse([300, 470, 380, 500], fill=c2)                    # front paws
        hx, hy = 385, 420
        d.ellipse([hx - 66, hy - 58, hx + 66, hy + 58], fill=c1)     # head resting
        for k, a in enumerate((-100, -112)):                        # ears flat along the back
            cx_, cy_ = hx - 40 - 75 + k * 10, hy - 40 - k * 14
            d.polygon(ell(cx_, cy_, 84, 26, 8 + k * 6), fill=c2 if k == 0 else c1)
            d.polygon(ell(cx_, cy_, 60, 11, 8 + k * 6), fill=pink)
        d.ellipse([hx + 18, hy + 6, hx + 54, hy + 34], fill=(255, 236, 236))
        _eye(d, hx + 22, hy - 6, 12, closed=True)
        d.ellipse([hx + 56, hy + 4, hx + 70, hy + 16], fill=pink)
        return
    if action == "run":
        p = ph * 2 * math.pi
        bob, st, ear = -abs(math.sin(p)) * 46, 1 + 0.16 * math.sin(p), -62
        lf, lb = math.sin(p) * 46, -math.sin(p) * 46
    elif action == "walk":
        p = ph * 2 * math.pi
        bob, st, ear = -abs(math.sin(p)) * 14, 1.0, -20
        lf, lb = math.sin(p) * 18, -math.sin(p) * 18
    elif action == "jump":
        p = ph * 2 * math.pi
        bob, st, ear, lf, lb = -abs(math.sin(p)) * 90, 1.0, -10, 10, -10
    else:
        bob, st, lf, lb = math.sin(t * 2.2) * 3, 1.0, 0, 0
        ear = {"sad": 115, "chew": -15}.get(action, -8 + math.sin(t * 1.3) * 4)
    sad = action == "sad"
    head_dy = 30 if sad else 0
    chew = math.sin(t * 9) * 10 if action == "chew" else 0
    d.ellipse([170 - abs(bob) * 0.3, 485, 430 + abs(bob) * 0.3, 510], fill=(0, 0, 0, 60))
    by = 380 + bob
    d.ellipse([228 + lb - 40, 478 + bob * 0.4, 228 + lb + 44, 500 + bob * 0.4], fill=c2)   # back foot
    d.polygon(ell(290, by, 105 * st, 72 / st), fill=c1)                                     # body
    d.polygon(ell(225, by + 18, 58, 54), fill=c2)                                          # haunch
    d.ellipse([150, by - 30, 200, by + 20], fill=(255, 255, 255))                          # tail
    d.rounded_rectangle([352 + lf - 13, by + 20, 352 + lf + 13, 498 + bob * 0.4], radius=12, fill=c2)  # front leg
    hx, hy = 382 + chew, by - 92 + head_dy
    ex, ey = hx - 18, hy - 58
    for k, (dx, col, w_) in enumerate(((-16, c2, 30), (6, c1, 30))):                         # ears
        a = ear + k * 8
        cx = ex + dx + 70 * math.sin(math.radians(a))
        cy = ey - 70 * math.cos(math.radians(a))
        d.polygon(ell(cx, cy, w_, 84, a), fill=col)
        d.polygon(ell(cx, cy, w_ * 0.45, 62, a), fill=pink)
    d.ellipse([hx - 64, hy - 58, hx + 64, hy + 58], fill=c1)                               # head
    d.ellipse([hx + 20, hy + 6, hx + 54, hy + 34], fill=(255, 236, 236))                   # cheek
    _eye(d, hx + 22, hy - 10, 11, closed=blink or action == "tired", sad=sad)
    d.ellipse([hx + 54, hy + 4, hx + 68, hy + 16], fill=pink)
    d.arc([hx + 36, hy + 10, hx + 62, hy + 30], 20, 150 if not sad else 30, fill=(70, 50, 50), width=3)


def draw_tortoise(d, t, action, ph, color=None):
    """Canvas 600x520, feet on y=500, facing right."""
    shell, rim, skin = (82, 142, 70), (58, 108, 52), (156, 186, 112)
    blink = (t % 3.7) < 0.12
    walk = action in ("walk", "run")
    p = ph * 2 * math.pi
    sw = math.sin(p) * (14 if walk else 0)
    bob = -abs(math.sin(p)) * 5 if walk else math.sin(t * 1.8) * 2
    sad = action in ("sad", "cry")
    cheer = action in ("cheer", "jump")
    if cheer:
        bob -= abs(math.sin(t * 7)) * 30
    d.ellipse([140, 484, 470, 510], fill=(0, 0, 0, 60))
    for k, (lx, col) in enumerate(((180, rim), (330, rim), (215, skin), (365, skin))):  # back legs first
        off = sw if k % 2 == 0 else -sw
        d.rounded_rectangle([lx + off - 20, 430 + bob, lx + off + 22, 500], radius=14, fill=col)
    hx = 450 + (sw * 0.4 if walk else 0)
    hy = (395 if sad else (330 if cheer else 360)) + bob
    d.polygon([(380, 420 + bob), (hx - 20, hy - 10), (hx - 6, hy + 30), (390, 455 + bob)], fill=skin)  # neck
    d.ellipse([hx - 44, hy - 40, hx + 44, hy + 38], fill=skin)
    _eye(d, hx + 12, hy - 8, 9, closed=blink, sad=sad)
    d.arc([hx + 4, hy + 4, hx + 36, hy + 24], 200 if sad else 20, 340 if sad else 150, fill=(50, 70, 40), width=3)
    d.pieslice([140, 270 + bob, 440, 520 + bob], 180, 360, fill=shell)                      # shell dome
    for (cx, cy, r) in ((290, 330, 38), (220, 360, 30), (360, 360, 30), (290, 385, 22), (180, 385, 16), (400, 385, 16)):
        d.regular_polygon((cx, cy + bob, r), 6, fill=mix(shell, (0, 0, 0), 0.18))
    d.rounded_rectangle([132, 384 + bob, 448, 410 + bob], radius=12, fill=rim)
    d.polygon([(140, 400 + bob), (112, 418 + bob), (146, 412 + bob)], fill=skin)            # tail
    if action == "cry":
        for k in range(2):
            ty = hy + ((t * 60 + k * 30) % 60)
            d.ellipse([hx + 18, ty, hx + 28, ty + 14], fill=(120, 190, 255))


def draw_fawn(d, t, action, ph, color=None):
    """Baby deer. Canvas 600x520, feet on y=500, facing right."""
    body, dark, spot = (204, 144, 86), (170, 112, 64), (250, 236, 210)
    blink = (t % 2.9) < 0.12
    shake = math.sin(t * 40) * 7 if action == "stuck" else 0
    p = ph * 2 * math.pi
    run = action in ("run", "walk", "jump")
    bob = -abs(math.sin(p)) * (40 if action == "run" else 14) if run else math.sin(t * 2) * 2
    d.ellipse([170, 488, 430, 510], fill=(0, 0, 0, 60))
    by = 360 + bob
    for k, lx in enumerate((220, 250, 340, 370)):
        sw = (math.sin(p + k * 1.6) * 22 if run else 0) + (math.sin(t * 30 + k) * 10 if action == "stuck" else 0)
        d.line([(lx + shake, by + 20), (lx + sw + shake, 498)], fill=dark if k % 2 == 0 else body, width=16)
    d.polygon(ell(295 + shake, by, 100, 52), fill=body)
    for (sx, sy) in ((260, -18), (300, -26), (335, -12), (240, 4), (285, 2)):
        d.ellipse([sx + shake - 7, by + sy - 6, sx + shake + 7, by + sy + 6], fill=spot)
    d.polygon([(370 + shake, by - 20), (410 + shake, by - 110), (440 + shake, by - 95), (395 + shake, by + 10)], fill=body)
    hx, hy = 438 + shake, by - 120 + (25 if action == "stuck" else 0)
    for k, a in enumerate((-40, 30)):
        d.polygon(ell(hx - 16 + k * 26, hy - 40, 14, 34, a), fill=dark)
    d.ellipse([hx - 38, hy - 34, hx + 38, hy + 30], fill=body)
    d.ellipse([hx + 18, hy + 4, hx + 58, hy + 30], fill=(226, 180, 130))
    d.ellipse([hx + 50, hy + 6, hx + 62, hy + 18], fill=(40, 30, 30))
    _eye(d, hx + 10, hy - 8, 10, closed=blink, sad=action == "stuck")
    if action == "stuck":   # tears
        ty = hy + ((t * 70) % 50)
        d.ellipse([hx + 14, ty, hx + 23, ty + 12], fill=(120, 190, 255))


DRAW = {"hare": draw_hare, "tortoise": draw_tortoise, "fawn": draw_fawn}
SPEED = {"hare": {"run": 2.6, "walk": 1.4, "jump": 1.6}, "tortoise": {"walk": 0.9, "run": 1.4},
         "fawn": {"run": 2.4, "walk": 1.3, "jump": 1.5}, "person": {"walk": 1.1, "run": 1.9, "ride": 1.8},
         "horse": {"walk": 1.0, "run": 1.9}, "elephant": {"walk": 0.6, "run": 0.9}}
from .sets import INDOOR, PROPS as SET_PROPS
HISTORY_PROPS = {"ship", "boat", "fort", "palace", "temple", "hut", "tent", "palm", "cannon", "throne", "flagpole",
                 "torchpost"} | set(SET_PROPS)


def draw_history_prop(d, p, x, t, pal, fired):
    from . import people as P
    k, s = p["type"], float(p.get("scale", 1.0))
    if k in ("ship", "boat"):
        y = p.get("y", HZ + 210)
        sc = s * (0.75 if k == "ship" else 0.35)
        P.ship(d, x, y, sc, t, sail=P._rgb(p.get("sail"), (240, 232, 210)), cross=bool(p.get("cross")),
               flag=P._rgb(p.get("flag"), (200, 40, 40)), hull=P._rgb(p.get("hull"), (110, 70, 40)),
               fire=False)
    elif k == "fort":
        P.fort(d, x, p.get("y", GY - 70), s, P._rgb(p.get("color"), (206, 160, 104)))
    elif k == "palace":
        P.palace(d, x, p.get("y", GY - 70), s, P._rgb(p.get("color"), (238, 222, 196)))
    elif k == "temple":
        P.temple(d, x, p.get("y", GY - 70), s, t=t)
    elif k == "hut":
        P.hut(d, x, p.get("y", GY - 60), s)
    elif k == "tent":
        P.tent(d, x, p.get("y", GY - 60), s, P._rgb(p.get("color"), (236, 226, 200)))
    elif k == "palm":
        P.palm(d, x, p.get("y", GY - 50), s * 1.2, t)
    elif k == "cannon":
        P.cannon(d, x, p.get("y", GY + 10), s * 1.2, p.get("face", 1))
    elif k == "throne":
        P.throne(d, x, p.get("y", GY - 20), s)
    elif k == "flagpole":
        y = p.get("y", GY - 40)
        d.line([(x, y), (x, y - 520 * s)], fill=(110, 80, 54), width=10)
        w_ = math.sin(t * 5) * 10
        d.polygon([(x, y - 520 * s), (x + 200 * s, y - 490 * s + w_), (x, y - 400 * s)],
                  fill=P._rgb(p.get("color"), (240, 140, 40)))
    elif k in SET_PROPS:     # science / work / everyday props (src/sets.py), standing on the floor line
        SET_PROPS[k](d, x, p.get("y", GY + 18), s, t)
    elif k == "torchpost":
        y = p.get("y", GY - 30)
        d.line([(x, y), (x, y - 300 * s)], fill=(90, 64, 40), width=12)
        fl = 1 + 0.2 * math.sin(t * 17 + x)
        d.ellipse([x - 26, y - 300 * s - 70 * fl, x + 26, y - 300 * s + 10], fill=(250, 150, 40))
        d.ellipse([x - 12, y - 300 * s - 40 * fl, x + 12, y - 300 * s + 4], fill=(255, 230, 120))


BASE_SCALE = {"hare": 1.45, "tortoise": 1.45, "fawn": 1.45, "person": 1.0, "horse": 1.0, "elephant": 1.0}
ANIMAL_KINDS = {"lion", "tiger", "dog", "jackal", "cow", "goat", "monkey", "crow", "ant", "crocodile", "wild_elephant"}


def actor_sprite(kind, t, action, ph, face, scale, tint, color=None, look=None, rider=None):
    from . import people
    if kind == "person":
        im = people.draw_person(look or {}, action, t, ph)
    elif kind == "horse":
        im = people.draw_horse(t, action, ph, people._rgb(color, (120, 80, 50)), rider)
    elif kind == "elephant":
        im = people.draw_elephant(t, action, ph, people._rgb(color, (140, 140, 150)))
    elif kind in ANIMAL_KINDS:      # src/animals.py: lion, tiger, dog, cow, goat, monkey, crow, ant, wild elephant
        from . import animals
        im = animals.draw(kind, t, action, ph)
    else:
        im = Image.new("RGBA", (600, 520), (0, 0, 0, 0))
        DRAW[kind](ImageDraw.Draw(im), t, action, ph, color)
    k = 0.5 * scale
    im = im.resize((int(im.width * k), int(im.height * k)), Image.LANCZOS)
    if face < 0:
        im = im.transpose(Image.FLIP_LEFT_RIGHT)
    if tint:
        rgb = ImageChops.multiply(im.convert("RGB"), Image.new("RGB", im.size, tint))
        rgb.putalpha(im.getchannel("A"))
        im = rgb
    return im


# ---------------------------------------------------------------- props

def draw_prop(img: Image.Image, p: dict, sx: float, t: float, pal: dict, tint):
    d = ImageDraw.Draw(img)
    kind, x = p["type"], sx
    rnd = random.Random(int(p.get("x", 0)))
    if kind in ("tree", "pine"):
        s = p.get("scale", 2.2)
        _tree(d, x, GY - 30, s, pal, rnd, "pine" if kind == "pine" else "round")
    elif kind == "bush":
        c = pal["canopy"][1]
        for k in range(4):
            r = 60 - k * 6
            d.ellipse([x - 120 + k * 70 - r, GY - 60 - r, x - 120 + k * 70 + r, GY - 60 + r], fill=c)
    elif kind == "thorns":
        c, th = mix(pal["canopy"][0], (0, 0, 0), 0.45), mix(pal["trunk"], (0, 0, 0), 0.25)
        if not p.get("front"):
            for k in range(6):
                r = 70 - abs(k - 2.5) * 8
                d.ellipse([x - 170 + k * 68 - r, GY - 90 - r, x - 170 + k * 68 + r, GY - 40 + r * 0.4], fill=c)
            return
        for k in range(9):
            a0 = rnd.uniform(-1.2, 1.2) + math.pi * (k / 7) - math.pi / 2
            pts = [(x + math.cos(a0 + j * 0.2) * j * 28, GY - 10 - abs(math.sin(a0 + 1.57)) * j * 26) for j in range(7)]
            d.line(pts, fill=th, width=8)
            for (px_, py_) in pts[1::2]:
                d.polygon([(px_, py_), (px_ + 12, py_ - 14), (px_ + 4, py_ + 2)], fill=th)
    elif kind == "rock":
        d.ellipse([x - 70, GY - 70, x + 70, GY + 10], fill=mix(pal["far"], (90, 90, 90), 0.6))
    elif kind == "pond":
        water = mix(pal["sky"][1], (40, 90, 140), 0.45)
        d.ellipse([x - 300, GY + 70, x + 300, GY + 190], fill=water)
        for k in range(3):
            yy = GY + 110 + k * 22
            w = 160 - k * 30 + math.sin(t * 2 + k) * 20
            d.line([x - w, yy, x + w, yy], fill=mix(water, (255, 255, 255), 0.35), width=4)
    elif kind == "finish":
        for dx in (-230, 230):
            d.rectangle([x + dx - 9, GY - 460, x + dx + 9, GY], fill=(120, 90, 60))
        wave = math.sin(t * 3) * 6
        d.polygon([(x - 225, GY - 455), (x + 225, GY - 455 + wave), (x + 225, GY - 345 + wave), (x - 225, GY - 345)],
                  fill=(236, 70, 70))
        for k in range(18):
            c = (255, 255, 255) if k % 2 else (30, 30, 30)
            d.rectangle([x - 225 + k * 25, GY - 455, x - 200 + k * 25, GY - 437], fill=c)
        d.text((x, GY - 395 + wave / 2), p.get("text", "FINISH"), font=_font(70, True), fill=(255, 255, 255), anchor="mm")
    elif kind == "sign":
        d.rectangle([x - 8, GY - 250, x + 8, GY], fill=(110, 80, 54))
        f = _font(52)
        tw = f.getlength(p.get("text", "")) + 60
        d.rounded_rectangle([x - tw / 2, GY - 330, x + tw / 2, GY - 220], radius=12, fill=(196, 146, 92),
                            outline=(110, 74, 44), width=6)
        d.text((x, GY - 275), p.get("text", ""), font=f, fill=(70, 40, 20), anchor="mm")
    elif kind == "flowers":
        for k in range(12):
            fx, fy = x + rnd.uniform(-200, 200), GY + rnd.uniform(60, 160)
            c = rnd.choice([(250, 220, 90), (250, 140, 160), (255, 255, 255)])
            d.ellipse([fx - 9, fy - 9, fx + 9, fy + 9], fill=c)
    elif kind == "crowd":
        n = int(p.get("n", 6))
        if p.get("people"):   # history crowd: small villagers in mixed clothes, cheering
            looks = [{"outfit": "villager", "skin": "brown"}, {"outfit": "woman", "skin": "wheat", "color": "green"},
                     {"outfit": "villager", "skin": "wheat", "color": "saffron"}, {"outfit": "woman", "skin": "brown"},
                     {"outfit": "child", "skin": "wheat"}, {"outfit": "villager", "skin": "dark", "color": "blue"}]
            for k in range(n):
                ax = x - (n - 1) * 60 + k * 120
                spr = actor_sprite("person", t + k * 0.41, p.get("action", "cheer"), (t + k * 0.3) % 1,
                                   1 if ax < x else -1, 0.62, tint, look=looks[k % len(looks)])
                img.alpha_composite(spr, (int(ax - spr.width / 2), int(GY - 70 - spr.height)))
            return
        for k in range(n):
            kind2 = ("hare", "tortoise", "fawn")[k % 3]
            ax = x - (n - 1) * 70 + k * 140
            spr = actor_sprite(kind2, t + k * 0.37, "jump" if kind2 != "tortoise" else "cheer", (t * 1.6 + k * 0.3) % 1,
                               1 if ax < x else -1, 0.55, tint, ("brown", "gray", "white")[k % 3])
            img.alpha_composite(spr, (int(ax - spr.width / 2), int(GY - 40 - spr.height)))


# ---------------------------------------------------------------- weather / sky objects

def sky_objects(frame: Image.Image, time: str, t: float, cam: float):
    d = ImageDraw.Draw(frame)
    if time == "day":
        cx, cy = 830 - cam * 0.02, 420
        glow = Image.new("RGBA", (420, 420), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse([60, 60, 360, 360], fill=(255, 250, 200, 90))
        frame.alpha_composite(glow.filter(ImageFilter.GaussianBlur(40)), (int(cx - 210), int(cy - 210)))
        d.ellipse([cx - 75, cy - 75, cx + 75, cy + 75], fill=(255, 244, 190))
    elif time == "sunset":
        cx, cy = 640 - cam * 0.02, HZ - 180
        glow = Image.new("RGBA", (700, 700), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse([100, 100, 600, 600], fill=(255, 190, 120, 120))
        frame.alpha_composite(glow.filter(ImageFilter.GaussianBlur(70)), (int(cx - 350), int(cy - 350)))
        d.ellipse([cx - 130, cy - 130, cx + 130, cy + 130], fill=(255, 196, 120))
    else:
        cx, cy = 780 - cam * 0.02, 470
        glow = Image.new("RGBA", (500, 500), (0, 0, 0, 0))
        ImageDraw.Draw(glow).ellipse([90, 90, 410, 410], fill=(220, 230, 255, 70))
        frame.alpha_composite(glow.filter(ImageFilter.GaussianBlur(50)), (int(cx - 250), int(cy - 250)))
        d.ellipse([cx - 85, cy - 85, cx + 85, cy + 85], fill=(244, 242, 226))
        for (dx, dy, r) in ((-25, -20, 18), (30, 15, 12), (-5, 35, 9)):
            d.ellipse([cx + dx - r, cy + dy - r, cx + dx + r, cy + dy + r], fill=(222, 220, 204))


@lru_cache(maxsize=16)
def _wisp(col, k):
    """A soft, stretched high cloud (drawn once, then reused every frame)."""
    rnd = random.Random(k * 13 + 5)
    w = int(rnd.uniform(320, 560))
    im = Image.new("RGBA", (w + 80, 90), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    for j in range(7):
        cx, cy = 40 + rnd.uniform(0.1, 0.9) * w, 45 + rnd.uniform(-12, 12)
        rx, ry = rnd.uniform(0.15, 0.32) * w, rnd.uniform(6, 13)
        d.ellipse([cx - rx, cy - ry, cx + rx, cy + ry], fill=tuple(col) + (120,))
    return im.filter(ImageFilter.GaussianBlur(6))


def sky_life(frame, time, t, cam, seed, place, kites=False):
    """Flocks of birds crossing the sky (day and sunset) and, over villages and towns, kites on long strings."""
    if time == "night":
        return
    rnd = random.Random(seed * 7 + 1)
    d = ImageDraw.Draw(frame)
    col = (44, 40, 52, 210) if time == "day" else (40, 24, 30, 230)
    for f in range(2 if place not in SEA else 3):     # flocks
        fx0, fy = rnd.uniform(-400, 1500), rnd.uniform(260, 700)
        sp = rnd.uniform(28, 55) * rnd.choice([1, -1])
        n = rnd.randint(3, 7)
        cxf = (fx0 + t * sp - cam * 0.06) % 2200 - 500
        for k in range(n):
            bx = cxf - abs(k - n // 2) * 90 * (1 if sp > 0 else -1) + (k - n // 2) * 12
            by = fy + abs(k - n // 2) * 42 + (k % 2) * 10 + math.sin(t * 1.3 + k) * 6
            s = rnd.uniform(1.3, 1.8) * (1 - f * 0.25)
            fl = math.sin(t * 9 + k * 1.7)
            wy = -14 * fl * s
            for side in (-1, 1):       # each wing: a curved stroke from the body out to the tip
                d.line([(bx, by + 3 * s), (bx + side * 9 * s, by - 5 * s - 4 * fl * s), (bx + side * 24 * s, by + wy)],
                       fill=col, width=max(3, int(3.5 * s)), joint="curve")
    if not kites or time != "day":
        return
    for k, (kx0, ky0, c1, c2) in enumerate(((260, 560, (230, 60, 70), (250, 200, 60)),
                                           (640, 250, (60, 140, 220), (250, 250, 250)))):
        kx = kx0 - cam * 0.04 + math.sin(t * 0.9 + k) * 30
        ky = ky0 + math.sin(t * 1.3 + k * 2) * 18
        a = math.sin(t * 1.1 + k) * 0.18                   # sway
        pts = [(kx + 48 * math.sin(a + q * math.pi / 2) * (1.3 if q % 2 == 0 else 1),
                ky - 58 * math.cos(a + q * math.pi / 2) * (1.3 if q % 2 == 0 else 1)) for q in range(4)]
        d.line([pts[2], (kx + 420 + k * 120, HZ + 200)], fill=(250, 250, 250, 120), width=2)    # string down to a roof
        d.polygon(pts, fill=c1)
        d.polygon([pts[0], pts[1], (kx, ky), pts[3]], fill=c2)
        d.line([pts[0], pts[2]], fill=(90, 60, 40), width=3)
        tail = [pts[2]]
        for j in range(1, 6):
            tail.append((pts[2][0] - 10 * j + math.sin(t * 5 + j) * 10, pts[2][1] + 22 * j))
        d.line(tail, fill=c2, width=4, joint="curve")


def clouds(frame, pal, t, cam, seed):
    rnd = random.Random(seed)
    d = ImageDraw.Draw(frame)
    for k in range(4):            # thin high streaks, slower than the puffy clouds
        y = rnd.uniform(170, 400)
        x = (rnd.uniform(0, 2800) + t * rnd.uniform(3, 7) - cam * 0.03) % 2800 - 700
        frame.alpha_composite(_wisp(pal["cloud"], k), (int(x), int(y)))
    for k in range(6):
        y = rnd.uniform(380, HZ - 260)
        x = (rnd.uniform(0, 2600) + t * rnd.uniform(6, 18) - cam * 0.08) % 2600 - 600
        s = rnd.uniform(0.7, 1.4)
        c = pal["cloud"] + (230,)
        for (dx, dy, r) in ((0, 0, 60), (70, -25, 75), (150, 0, 60), (75, 15, 60)):
            d.ellipse([x + (dx - r) * s, y + (dy - r) * s, x + (dx + r) * s, y + (dy + r) * s], fill=c)


def weather(frame, kind, t, seed):
    if not kind:
        return
    rnd = random.Random(seed)
    if kind == "fireflies":
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        for k in range(26):
            bx, by, sp = rnd.uniform(0, W), rnd.uniform(HZ - 200, H - 300), rnd.uniform(0.3, 0.9)
            x = bx + math.sin(t * sp + k) * 60
            y = by + math.cos(t * sp * 1.3 + k * 2) * 40
            a = int(140 + 115 * math.sin(t * 3 + k))
            d.ellipse([x - 14, y - 14, x + 14, y + 14], fill=(230, 255, 140, a // 3))
            d.ellipse([x - 5, y - 5, x + 5, y + 5], fill=(250, 255, 190, a))
        frame.alpha_composite(lay.filter(ImageFilter.GaussianBlur(2)))
    elif kind == "rain":
        d = ImageDraw.Draw(frame)
        for k in range(160):
            x = (rnd.uniform(0, W + 300) - t * 300) % (W + 300)
            y = (rnd.uniform(0, H) + t * 1800 * rnd.uniform(0.8, 1.2)) % H
            d.line([x, y, x - 10, y + 40], fill=(200, 215, 255, 150), width=3)
    elif kind == "leaves":
        d = ImageDraw.Draw(frame)
        for k in range(18):
            x = (rnd.uniform(0, W) + t * 60 + math.sin(t + k) * 40) % W
            y = (rnd.uniform(0, H) + t * rnd.uniform(80, 160)) % H
            d.polygon(ell(x, y, 14, 7, t * 90 + k * 40, 12), fill=rnd.choice([(230, 150, 60), (200, 90, 50), (240, 200, 80)]))
    elif kind == "fire_arrows":   # burning arrows arcing from the shore toward the sea
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        for k in range(9):
            r2 = random.Random(seed * 31 + k)
            x0, h_ = r2.uniform(-150, 250), r2.uniform(520, 760)
            x1 = x0 + r2.uniform(850, 1150)

            def at(q):
                return x0 + (x1 - x0) * q, GY - 80 - math.sin(q * math.pi) * h_ + q * 160
            ph_ = (t * 0.55 + k / 9) % 1
            pts = [at(max(0.0, ph_ - j * 0.018)) for j in range(9)]
            for j in range(len(pts) - 1):
                d.line([pts[j], pts[j + 1]], fill=(255, 150 + j * 8, 60, 230 - j * 22), width=max(2, 12 - j))
            x, y = pts[0]
            d.ellipse([x - 16, y - 16, x + 16, y + 16], fill=(255, 220, 120, 255))
        frame.alpha_composite(lay.filter(ImageFilter.GaussianBlur(6)))
        frame.alpha_composite(lay)
    elif kind == "fog":
        lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(lay)
        for k in range(5):
            y = HZ - 120 + k * 120
            x = (t * (20 + k * 8) + k * 300) % 600 - 600
            for j in range(4):
                d.ellipse([x + j * 600, y - 70, x + j * 600 + 700, y + 70], fill=(220, 225, 235, 70))
        frame.alpha_composite(lay.filter(ImageFilter.GaussianBlur(30)))


def sky_card(frame, text, p):
    """Big board in the sky, like a highway gantry sign (pops in)."""
    if p <= 0:
        return
    s = 0.6 + 0.4 * ease(p / 0.25) if p < 0.25 else 1.0
    f = _font(int(84 * s))
    tw = f.getlength(text) + 80 * s
    cx, cy = W / 2, 640
    d = ImageDraw.Draw(frame)
    d.rounded_rectangle([cx - tw / 2 + 10, cy - 65 * s + 14, cx + tw / 2 + 10, cy + 85 * s + 14], radius=14,
                        fill=(0, 0, 0, 90))
    d.rounded_rectangle([cx - tw / 2, cy - 75 * s, cx + tw / 2, cy + 75 * s], radius=14, fill=(18, 20, 24),
                        outline=(80, 84, 92), width=6)
    d.text((cx, cy), text, font=f, fill=(255, 196, 64), anchor="mm")


def emote(frame, x, y, icon, p):
    if p <= 0 or p > 2.2:
        return
    s = ease(p / 0.2) if p < 0.2 else 1.0
    r = 46 * s
    d = ImageDraw.Draw(frame)
    y -= 20 * math.sin(min(p, 0.4) * 4)
    d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255), outline=(30, 30, 30), width=5)
    d.text((x, y + 2), icon, font=_font(max(10, int(62 * s)), True), fill=(230, 60, 60) if icon == "!" else (40, 40, 40),
           anchor="mm")


def name_tag(frame, x, y, name):
    f = _font(40)
    tw = f.getlength(name) + 36
    d = ImageDraw.Draw(frame)
    d.rounded_rectangle([x - tw / 2, y - 58, x + tw / 2, y - 6], radius=24, fill=(255, 255, 255, 235),
                        outline=(40, 40, 40), width=3)
    d.text((x, y - 32), name, font=f, fill=(40, 30, 30), anchor="mm")


def smoke(frame, x, y, p, s=1.0):
    from .people import smoke as _smoke
    _smoke(frame, x, y, p, s)


def zzz(frame, x, y, t):
    d = ImageDraw.Draw(frame)
    for k in range(3):
        ph = (t * 0.6 + k / 3) % 1
        d.text((x + ph * 60 + k * 10, y - ph * 140), "z", font=_font(int(40 + ph * 30), True),
               fill=(255, 255, 255, int(255 * (1 - ph))), anchor="mm")


_BD_CACHE: dict = {}


def backdrop_sky(name, img, sky0, time):
    """The AI background fills the wall/sky area (cover-cropped), lit for the time of day, fading into the floor."""
    key = (name, time, id(sky0))
    if key not in _BD_CACHE:
        h = HZ + 90
        im = img.convert("RGB")
        k = max(W / im.width, h / im.height)
        im = im.resize((int(im.width * k) + 1, int(im.height * k) + 1), Image.LANCZOS)
        im = im.crop(((im.width - W) // 2, 0, (im.width - W) // 2 + W, h))
        if time != "day":
            im = ImageChops.multiply(im, Image.new("RGB", im.size, TIMEMUL[time]))
        mask = Image.new("L", (W, h), 255)
        md = ImageDraw.Draw(mask)
        for y in range(h - 90, h):   # soft edge into the floor
            md.line([(0, y), (W, y)], fill=int(255 * (h - y) / 90))
        sky = sky0.copy()
        sky.paste(im, (0, 0), mask)
        _BD_CACHE[key] = sky
    return _BD_CACHE[key]


def backdrop_floor(name, sky, time):
    """A plain floor in the colour of the backdrop's own bottom edge, so picture and floor read as one place."""
    key = ("floor", name, time)
    if key not in _BD_CACHE:
        strip = np.asarray(sky.convert("RGB").crop((0, HZ - 40, W, HZ - 10)), dtype=np.float32)
        c = tuple(int(v) for v in strip.reshape(-1, 3).mean(0))
        gw = W + WORLD + 200
        g = vgrad(gw, H - HZ, mix(c, (0, 0, 0), 0.04), mix(c, (0, 0, 0), 0.35)).convert("RGBA")
        d = ImageDraw.Draw(g)
        for y in (30, 90, 190, 340):       # faint floor lines for depth
            d.line([(0, y), (gw, y)], fill=mix(c, (0, 0, 0), 0.12), width=2)
        _BD_CACHE[key] = (g, HZ, 1.0)
    return _BD_CACHE[key]


_PIC_CACHE: dict = {}


def picture(frame, name, label, p, rot=-3):
    """A framed AI picture (storybook illustration) that pops into the sky, for things the code world can't draw
    (an invention, a document, a map...). Images come from the script's "photos" (render loads them into
    diagram.PHOTOS)."""
    if p <= 0:
        return
    from .diagram import PHOTOS
    img = PHOTOS.get(name)
    if img is None:
        return
    key = (name, label, rot)
    if key not in _PIC_CACHE:
        side, pad, lab_h = 620, 22, (84 if label else 22)
        card = Image.new("RGBA", (side + 2 * pad, side + pad + lab_h), (252, 248, 238, 255))
        im = img.convert("RGB")
        k = side / min(im.size)
        im = im.resize((int(im.width * k) + 1, int(im.height * k) + 1), Image.LANCZOS)
        im = im.crop(((im.width - side) // 2, (im.height - side) // 2, (im.width - side) // 2 + side,
                      (im.height - side) // 2 + side))
        card.paste(im, (pad, pad))
        if label:
            d = ImageDraw.Draw(card)
            f = _font(44)
            while f.getlength(label) > side and f.size > 24:
                f = _font(f.size - 4)
            d.text((card.width / 2, side + pad + lab_h / 2 - 4), label, font=f, fill=(60, 44, 34), anchor="mm")
        shadow = Image.new("RGBA", (card.width + 60, card.height + 60), (0, 0, 0, 0))
        ImageDraw.Draw(shadow).rectangle([30, 42, 30 + card.width, 42 + card.height], fill=(0, 0, 0, 110))
        shadow = shadow.filter(ImageFilter.GaussianBlur(14))
        shadow.alpha_composite(card, (30, 30))
        _PIC_CACHE[key] = shadow.rotate(rot, resample=Image.BICUBIC, expand=True)
    base = _PIC_CACHE[key]
    s = (0.55 + 0.45 * ease(p / 0.3)) if p < 0.3 else 1.0 + 0.015 * math.sin(p * 1.3)
    im = base.resize((max(1, int(base.width * s)), max(1, int(base.height * s))), Image.BILINEAR)
    if p < 0.3:
        a = im.getchannel("A").point(lambda v: int(v * min(1.0, p / 0.18)))
        im.putalpha(a)
    frame.alpha_composite(im, (int(W / 2 - im.width / 2), int(600 - im.height / 2)))


# ---------------------------------------------------------------- scene renderer

def _cue_time(cue, words, default=None):
    if cue is None:
        return default
    if isinstance(cue, (int, float)):
        return float(cue)
    first = str(cue).split()[0].strip("…,.!?।").lower() if str(cue).split() else ""
    for w in words:
        if w["w"].strip("…,.!?।\"'").lower().startswith(first):
            return w["start"]
    return default


def frames(spec: dict, words: list[dict], dur: float, seed: int = 7, scene_index: int = 0):
    """Yields RGB frames for one scene."""
    time = spec.get("time", "day")
    place = spec.get("place", "meadow")
    pal = place_pal(place, time)
    tone = spec.get("tone", "")
    sky, layers = scenery(time, seed, place, tone)
    bd = spec.get("backdrop")
    if bd:   # AI background for a place the code can't draw; the code still draws the floor and characters
        from .diagram import PHOTOS
        img = PHOTOS.get(bd.get("image"))
        if img is not None:
            floor = "classroom" if bd.get("floor") == "indoor" else "meadow"
            pal = place_pal("meadow", time)
            sky0, base = scenery(time, seed, floor, tone)
            sky = backdrop_sky(bd["image"], img, sky0, time)
            layers = [backdrop_floor(bd["image"], sky, time), base[-1] if floor == "meadow" else base[-1]]
            if bd.get("floor") == "indoor":
                layers[1] = (Image.new("RGBA", (1, 1), (0, 0, 0, 0)), H - 150, 1.35)
            place = "backdrop"
    speaker = spec.get("speaker")
    fx_t = _cue_time((spec.get("fx_on") or {}).get("on"), words) if spec.get("fx_on") else None
    tint = pal["tint"]
    actors = spec.get("actors") or []
    props = spec.get("props") or []
    cam = spec.get("camera") or {"x": 0}
    zoom = spec.get("zoom") or [1.0, 1.06]
    punch = _cue_time(spec.get("punch_on"), words)
    shake = _cue_time(spec.get("shake_on"), words)
    card = spec.get("card")
    card_t = _cue_time(card.get("on"), words, 0.3) if card else None
    pic = spec.get("picture")
    pic_t = _cue_time(pic.get("on"), words, 0.4) if pic else None
    st = []
    for a in actors:
        mv = _cue_time(a.get("move_on"), words, 0.0)
        md = float(a.get("move_dur", max(0.8, dur - mv - 0.3)))
        st.append(dict(a, _mv=mv, _md=md, _sw=_cue_time(a.get("switch_on"), words), _em=_cue_time(a.get("emote_on"), words)))

    props = [dict(p, _fire=_cue_time(p.get("fire_on"), words), _burn=_cue_time(p.get("burn_on"), words),
                  _mv=_cue_time(p.get("move_on"), words, 0.0)) for p in props]

    def prop_x(p, t):
        if "to_x" not in p:
            return p.get("x", 0)
        md = float(p.get("move_dur", max(0.8, dur - p["_mv"])))
        return p.get("x", 0) + (p["to_x"] - p.get("x", 0)) * ease((t - p["_mv"]) / md)

    def actor_x(a, t):
        if "to_x" not in a:
            return a.get("x", 600)
        p = (t - a["_mv"]) / a["_md"]
        p = min(1.0, max(0.0, p))
        return a.get("x", 600) + (a["to_x"] - a.get("x", 600)) * p

    def actor_action(a, t):
        if a["_sw"] is not None and t >= a["_sw"]:
            return a.get("switch_to", "idle")
        if "to_x" in a:
            moving = a["_mv"] <= t <= a["_mv"] + a["_md"]
            return a.get("action", "run") if moving else (a.get("then", "idle") if t > a["_mv"] else a.get("before", "idle"))
        return a.get("action", "idle")

    indoor = place in INDOOR or (bd or {}).get("floor") == "indoor"
    kites = place in ("village", "city", "farm", "meadow") and scene_index % 3 == 1
    light, finish = look.overlay(place if place != "backdrop" else "meadow", time, indoor, place == "backdrop", tone)
    sun_x = look.LIGHT.get(time, look.LIGHT["day"])["sun"][0]
    glow = (time != "day" or bool(spec.get("fx_on")) or
            any(p["type"] in ("cannon", "torchpost") or p.get("burning") or p.get("_burn") is not None for p in props))
    n = int(round(dur * FPS))
    for fi in range(n):
        t = fi / FPS
        # camera
        if "follow" in cam:
            tgt = next((a for a in st if a.get("id") == cam["follow"]), st[0] if st else None)
            cx = (actor_x(tgt, t) if tgt else 600) + cam.get("lead", 0) - W / 2
        elif "from" in cam:
            cx = cam["from"] + (cam["to"] - cam["from"]) * ease(t / max(0.1, dur))
        else:
            cx = cam.get("x", 0)
        cx = min(WORLD, max(0, cx))
        frame = sky.copy()
        if place not in INDOOR and place != "backdrop":
            sky_objects(frame, time, t, cx)
            clouds(frame, pal, t, cx, seed + 3)
            sky_life(frame, time, t, cx, seed + scene_index, place, kites)
        for im, y0, f in layers[:-2]:
            ox = int(cx * f)
            frame.alpha_composite(im, (0, y0), (ox, 0, ox + W, im.height))
        g, gy0, _ = layers[-2]
        ox = int(cx)
        frame.paste(g.crop((ox, 0, ox + W, g.height)), (0, gy0))
        if place in SEA:
            waves(frame, pal, t, cx)
        hist = [p for p in props if p["type"] in HISTORY_PROPS]
        if hist:   # drawn in true colours on their own layer, then lit for the time of day
            lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            dl = ImageDraw.Draw(lay)
            for p in sorted(hist, key=lambda p: p.get("y", GY)):
                fired = {"burn": t - p["_burn"] if p.get("_burn") is not None else -1}
                draw_history_prop(dl, p, prop_x(p, t) - cx, t, pal, fired)
            from .people import ship as _ship, tint_image
            frame.alpha_composite(tint_image(lay, tint))
            fire = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            df, lit = ImageDraw.Draw(fire), False
            for p in hist:
                if p["type"] in ("ship", "boat") and (p.get("burning") or (p.get("_burn") is not None and t >= p["_burn"])):
                    sc = float(p.get("scale", 1.0)) * (0.75 if p["type"] == "ship" else 0.35)
                    _ship(df, prop_x(p, t) - cx, p.get("y", HZ + 210), sc, t, fire="only")
                    lit = True
            if lit:
                frame.alpha_composite(fire.filter(ImageFilter.GaussianBlur(3)))
                frame.alpha_composite(fire)
        for p in props:
            if p["type"] in HISTORY_PROPS:
                continue
            if not p.get("front") or p["type"] == "thorns":
                draw_prop(frame, dict(p, front=False), p.get("x", 0) - cx, t, pal, tint)
        for a in sorted(st, key=lambda a: a.get("z", 0)):
            ax = actor_x(a, t) - cx
            act = actor_action(a, t)
            sp = SPEED.get(a["kind"], {}).get(act, 1.0)
            face = a.get("face", 1 if a.get("to_x", 0) >= a.get("x", 0) else -1)
            if speaker and a.get("id") == speaker and act == "idle":
                act = "talk"
            spr = actor_sprite(a["kind"], t + (sum(map(ord, a.get("id", ""))) % 7), act, (t * sp) % 1, face,
                               a.get("scale", BASE_SCALE.get(a["kind"], 1.0)), tint, a.get("color"), a.get("look"),
                               a.get("rider"))
            top = GY + 20 - spr.height + a.get("dy", 0)
            look.shadow(frame, spr, ax, top + spr.height, time, indoor, sun_x)
            spr = look.shade(spr, time, 1 if sun_x > ax else -1, indoor)
            top -= 4
            frame.alpha_composite(spr, (int(ax - spr.width / 2), int(top)))
            if speaker and a.get("id") == speaker and a.get("name"):
                bb = spr.getchannel("A").getbbox()
                name_tag(frame, ax, top + (bb[1] if bb else 0) - 6, a["name"])
            if act == "sleep":
                zzz(frame, ax + 60 * face, top + 40, t)
            if a.get("emote") and a["_em"] is not None:
                emote(frame, ax + 40 * face, top - 30, a["emote"], t - a["_em"])
        for p in props:
            if p["type"] == "cannon" and p.get("_fire") is not None:
                face = p.get("face", 1)
                mx = prop_x(p, t) - cx + 190 * 1.2 * p.get("scale", 1.0) * face
                smoke(frame, mx, p.get("y", GY + 10) - 70, t - p["_fire"], 1.2)
            if p["type"] in HISTORY_PROPS:
                continue
            if p.get("front") or p["type"] == "thorns":
                draw_prop(frame, dict(p, front=True), p.get("x", 0) - cx, t, pal, tint)
        frame.alpha_composite(light)
        if indoor:
            look.dust(frame, t, seed + scene_index, time)
        if card:
            sky_card(frame, card["text"], t - card_t)
        if pic:
            picture(frame, pic.get("image"), pic.get("label", ""), t - pic_t)
        wk = spec.get("weather")
        if fx_t is not None and t >= fx_t:
            wk = spec["fx_on"].get("weather")
        weather(frame, wk, t, seed + scene_index)
        fg, fy0, ff = layers[-1]
        ox = int(cx * ff)
        frame.alpha_composite(fg, (0, fy0), (ox, 0, ox + W, fg.height))
        # zoom (slow push + dramatic punch) and shake
        z = zoom[0] + (zoom[1] - zoom[0]) * ease(t / max(0.1, dur))
        z = max(z, 1.025)          # a little room for the hand-held sway
        if punch is not None and t >= punch:
            z += 0.12 * ease((t - punch) / 0.35)
        dx, dy = look.drift(t, seed + scene_index)
        shake_t = shake if shake is not None else next((p["_fire"] for p in props if p.get("_fire") is not None
                                                         and 0 <= t - p["_fire"] < 0.5), None)
        if shake_t is not None and 0 <= t - shake_t < 0.5:
            amp = 18 * (1 - (t - shake_t) / 0.5)
            dx, dy = dx + amp * math.sin(t * 90), dy + amp * math.cos(t * 70)
        if z != 1.0 or dx or dy:
            fx, fy = W / 2 + dx, GY - 150 + dy        # zoom toward the characters
            w2, h2 = W / z, H / z
            l = min(W - w2, max(0, fx - w2 / 2))
            tp = min(H - h2, max(0, fy - h2 * (GY - 150) / H))
            frame = frame.crop((int(l), int(tp), int(l + w2), int(tp + h2))).resize((W, H), Image.BILINEAR)
        frame.alpha_composite(finish)
        if glow:
            frame = look.bloom(frame.convert("RGB"), 0.6 if time == "day" else 0.8)
        if spec.get("fade_in") and t < 0.35:
            frame = Image.blend(Image.new(frame.mode, (W, H), 0), frame, ease(t / 0.35))
        yield frame.convert("RGB")
