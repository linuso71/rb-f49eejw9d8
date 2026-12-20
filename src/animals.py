"""Animal characters for the animated world (src/world.py), drawn in code in the same flat style as src/people.py.

draw(kind, t, action, ph) -> RGBA image, canvas 900x900, feet on y=880, facing right.
Kinds: lion, tiger, dog, cow, goat, monkey, crow, ant, wild_elephant (horse and the royal elephant live in people.py).
Actions are the same words people use (idle, walk, run, talk, cheer, fight, sad, bow, think, angry, shock, guard,
kneel, sleep); each animal turns them into its own body language: talk opens the mouth, angry/fight is a roar or a
lunge, cheer is a hop (a flap for the crow), sad hangs the head and tail, kneel/sleep lies down.
"""
from __future__ import annotations

import math

from PIL import Image, ImageDraw

from .people import _limb, _pt, dark


def _ell(cx, cy, rx, ry, ang=0.0, n=40):
    c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    return [(cx + rx * math.cos(2 * math.pi * k / n) * c - ry * math.sin(2 * math.pi * k / n) * s,
             cy + rx * math.cos(2 * math.pi * k / n) * s + ry * math.sin(2 * math.pi * k / n) * c) for k in range(n)]


def _eye(d, x, y, r, closed=False, angry=False, sad=False):
    if closed:
        d.arc([x - r, y - r * 0.6, x + r, y + r * 0.9], 20, 160, fill=(30, 24, 26), width=max(3, int(r * 0.45)))
        return
    d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 255, 255))
    d.ellipse([x - r * 0.25, y - r * 0.6, x + r * 0.75, y + r * 0.6], fill=(30, 24, 26))
    d.ellipse([x + r * 0.05, y - r * 0.45, x + r * 0.4, y - r * 0.1], fill=(255, 255, 255))
    if angry:
        d.line([x - r * 1.1, y - r * 1.5, x + r * 1.1, y - r * 0.8], fill=(30, 24, 26), width=max(3, int(r * 0.45)))
    if sad:
        d.line([x - r * 1.1, y - r * 0.8, x + r * 1.1, y - r * 1.5], fill=(30, 24, 26), width=max(3, int(r * 0.45)))


def _mood(action, t, ph):
    """Common body language: (bob, swing, head_dy, mouth 0..1, lying, lunge, tail_up)."""
    p = ph * 2 * math.pi
    bob, swing, head_dy, mouth, lying, lunge, tail = math.sin(t * 2.0) * 3, 0.0, 0.0, 0.0, False, 0.0, 0.5
    if action == "walk":
        bob, swing = -abs(math.sin(p)) * 8, math.sin(p) * 22
    elif action == "run":
        bob, swing, tail = -abs(math.sin(p)) * 26, math.sin(p) * 40, 0.9
    elif action == "talk":
        mouth = 0.5 + 0.5 * abs(math.sin(t * 9))
    elif action == "cheer":
        bob, tail, mouth = -abs(math.sin(t * 6)) * 60, 1.0, 0.6
    elif action in ("sad", "bow"):
        head_dy, tail = 46, 0.0
    elif action in ("angry", "fight"):
        mouth = 0.8 + 0.2 * math.sin(t * 14)
        lunge = 14 + (math.sin(t * 7) * 18 if action == "fight" else 0)
        tail = 1.0
    elif action == "shock":
        bob, mouth, tail = -abs(math.sin(t * 3)) * 18, 0.9, 1.0
    elif action in ("kneel", "sleep"):
        lying = True
    elif action == "think":
        head_dy = -10
    return bob, swing, head_dy, mouth, lying, lunge, tail


# ---- four-legged animals from one template ------------------------------------------------------------------------
QUAD = {
    #        body,            belly,           body rx/ry, leg, head r, extras
    "lion":  dict(c=(214, 160, 76), b=(240, 206, 140), rx=230, ry=120, leg=230, hr=92, mane=(150, 82, 40),
                  ears="round", tail="tuft", snout=(244, 222, 170)),
    "tiger": dict(c=(232, 130, 40), b=(248, 236, 220), rx=250, ry=110, leg=220, hr=86, stripes=(40, 26, 20),
                  ears="round", tail="long", snout=(250, 240, 228)),
    "dog":   dict(c=(176, 120, 70), b=(232, 206, 170), rx=170, ry=86, leg=190, hr=74, ears="flop", tail="up",
                  patch=(110, 70, 40), snout=(232, 206, 170)),
    "cow":   dict(c=(246, 244, 238), b=(250, 248, 244), rx=260, ry=140, leg=240, hr=84, ears="side", tail="rope",
                  horns=(220, 200, 160), hump=True, spots=(70, 60, 56), snout=(236, 176, 170)),
    "jackal": dict(c=(168, 136, 98), b=(226, 210, 180), rx=160, ry=74, leg=200, hr=64, ears="tall", tail="bushy",
                   snout=(214, 196, 166), long_snout=True),
    "goat":  dict(c=(236, 230, 216), b=(246, 242, 232), rx=170, ry=92, leg=210, hr=66, ears="side", tail="short",
                  horns=(150, 130, 100), beard=(220, 214, 200), snout=(226, 214, 200)),
}


def _quad(d, kind, t, action, ph):
    P = QUAD[kind]
    c, belly = P["c"], P["b"]
    dk = dark(c, 0.22)
    bob, swing, head_dy, mouth, lying, lunge, tail_up = _mood(action, t, ph)
    rx, ry, L, hr = P["rx"], P["ry"], P["leg"], P["hr"]
    cx = 420 + lunge
    by = (880 - ry * 0.75) if lying else (880 - L - ry * 0.35 + bob)
    d.ellipse([cx - rx - 20, 866, cx + rx + 60, 896], fill=(0, 0, 0, 50))
    # legs: far pair darker, drawn first
    p = ph * 2 * math.pi
    legs = [(cx + rx * 0.55, 1, True), (cx - rx * 0.6, -1, True), (cx + rx * 0.62, -1, False), (cx - rx * 0.52, 1, False)]
    for k, (lx, ph_sign, far) in enumerate(legs):
        col = dk if far else c
        if lying:
            fx = lx + 70
            d.rounded_rectangle([lx - 20, 846, fx + 20, 880], radius=16, fill=col)
            continue
        a = ph_sign * swing * (1 if k % 2 == 0 else -1)
        hip = (lx, by + ry * 0.35)
        knee = _pt(hip, a, L * 0.52)
        foot = _pt(knee, a * 0.5 - (12 if action == "run" else 0), L * 0.5)
        foot = (foot[0], min(foot[1], 872))
        w = 44 if kind in ("lion", "tiger", "cow") else 34
        _limb(d, hip, knee, w, col)
        _limb(d, knee, foot, w - 8, col)
        hoof = (60, 50, 44) if kind in ("cow", "goat") else dark(col, 0.1)
        d.ellipse([foot[0] - w * 0.55, foot[1] - 12, foot[0] + w * 0.8, foot[1] + 8], fill=hoof)
    # tail
    tx, ty = cx - rx * 0.92, by - ry * 0.3
    ang = -150 + tail_up * 100 + math.sin(t * 3.2) * 14
    if P["tail"] in ("long", "tuft", "rope"):
        pts = [(tx, ty)]
        for j in range(1, 6):
            pts.append(_pt(pts[-1], ang + 180 + j * (12 if P["tail"] != "rope" else -6) + math.sin(t * 3 + j) * 8, 34))
        d.line(pts, fill=c if kind != "tiger" else c, width=18 if kind != "cow" else 12, joint="curve")
        if P["tail"] in ("tuft", "rope"):
            ex, ey = pts[-1]
            d.ellipse([ex - 22, ey - 22, ex + 22, ey + 22], fill=P.get("mane", (90, 80, 70)))
    elif P["tail"] == "bushy":
        e = _pt((tx, ty), 200 - tail_up * 60 + math.sin(t * 3) * 8, 150)
        d.polygon(_ell((tx + e[0]) / 2, (ty + e[1]) / 2, 90, 34, math.degrees(math.atan2(e[1] - ty, e[0] - tx))), fill=dk)
    elif P["tail"] == "up":
        e = _pt((tx, ty), ang + 180 - 40, 110)
        d.line([(tx, ty), e], fill=c, width=22)
    else:
        d.polygon(_ell(tx - 10, ty - 10, 34, 18, 40), fill=c)
    # body
    d.polygon(_ell(cx, by, rx, ry), fill=c)
    d.polygon(_ell(cx + 20, by + ry * 0.45, rx * 0.7, ry * 0.42), fill=belly)
    if P.get("hump"):
        d.polygon(_ell(cx + rx * 0.55, by - ry * 0.75, 70, 50), fill=c)
    if P.get("spots"):
        for (sx, sy, sr) in ((-0.4, -0.2, 0.32), (0.2, -0.35, 0.26), (-0.05, 0.2, 0.22)):
            d.polygon(_ell(cx + rx * sx, by + ry * sy, rx * sr, ry * sr * 1.2, 20), fill=P["spots"])
    if P.get("patch"):
        d.polygon(_ell(cx - rx * 0.2, by - ry * 0.4, rx * 0.35, ry * 0.45), fill=P["patch"])
    if P.get("stripes"):
        for j in range(7):
            sx = cx - rx * 0.8 + j * rx * 0.26
            d.polygon([(sx, by - ry * 0.95), (sx + 26, by - ry * 0.95), (sx + 6, by - ry * 0.1)], fill=P["stripes"])
    # head
    hx = cx + rx * 0.95 + hr * 0.35
    hy = by - ry * 0.55 - hr * 0.4 + head_dy + (30 if lying else 0)
    if P.get("mane"):
        for j in range(14):
            a = j / 14 * 2 * math.pi
            mx, my = hx - 16 + math.cos(a) * hr * 1.15, hy + math.sin(a) * hr * 1.15
            d.ellipse([mx - hr * 0.42, my - hr * 0.42, mx + hr * 0.42, my + hr * 0.42], fill=P["mane"])
    if P.get("horns"):
        if kind == "cow":
            d.line([(hx - 30, hy - hr * 0.8), (hx - 70, hy - hr * 1.5), (hx - 40, hy - hr * 1.8)], fill=P["horns"],
                   width=18, joint="curve")
            d.line([(hx + 20, hy - hr * 0.8), (hx + 50, hy - hr * 1.5), (hx + 30, hy - hr * 1.8)], fill=P["horns"],
                   width=18, joint="curve")
        else:
            d.line([(hx - 10, hy - hr * 0.8), (hx - 50, hy - hr * 1.6), (hx - 90, hy - hr * 1.4)], fill=P["horns"],
                   width=16, joint="curve")
    ear = P["ears"]
    if ear == "tall":
        for ex in (-hr * 0.55, -hr * 0.05):
            d.polygon([(hx + ex - 22, hy - hr * 0.6), (hx + ex + 4, hy - hr * 1.75), (hx + ex + 26, hy - hr * 0.55)], fill=dk)
    elif ear == "round":
        for ex in (-hr * 0.55, hr * 0.15):
            d.ellipse([hx + ex - 26, hy - hr - 18, hx + ex + 26, hy - hr + 34], fill=dk)
    elif ear == "flop":
        d.polygon(_ell(hx - hr * 0.5, hy - hr * 0.1, 26, 62, 18 + math.sin(t * 3) * 6), fill=P.get("patch", dk))
    else:
        d.polygon(_ell(hx - hr * 0.75, hy - hr * 0.45, 52, 20, -20 + math.sin(t * 2) * 8), fill=dk)
    d.ellipse([hx - hr, hy - hr, hx + hr, hy + hr], fill=c)
    if P.get("stripes"):
        for j in range(3):
            d.polygon([(hx - 30 + j * 26, hy - hr), (hx - 16 + j * 26, hy - hr), (hx - 22 + j * 26, hy - hr * 0.5)],
                      fill=P["stripes"])
    # snout and mouth
    sx, sy = hx + hr * 0.62, hy + hr * 0.25
    if P.get("long_snout"):
        sx += hr * 0.35
        d.polygon([(hx + hr * 0.2, sy - hr * 0.45), (sx + hr * 0.5, sy - hr * 0.1), (sx + hr * 0.4, sy + hr * 0.3),
                   (hx + hr * 0.2, sy + hr * 0.45)], fill=c)
    d.polygon(_ell(sx, sy, hr * 0.55, hr * 0.42), fill=P["snout"])
    nose = (60, 40, 40) if kind not in ("cow",) else (180, 110, 110)
    d.ellipse([sx + hr * 0.25, sy - hr * 0.28, sx + hr * 0.55, sy - hr * 0.02], fill=nose)
    if mouth > 0.05:
        mo = hr * 0.42 * mouth
        d.chord([sx - hr * 0.1, sy, sx + hr * 0.5, sy + mo + 10], 0, 180, fill=(120, 30, 40))
        if kind in ("lion", "tiger", "dog") and mouth > 0.6:
            d.polygon([(sx + 4, sy + 4), (sx + 14, sy + 4), (sx + 9, sy + 22)], fill=(255, 255, 255))
            d.polygon([(sx + hr * 0.3, sy + 4), (sx + hr * 0.3 + 10, sy + 4), (sx + hr * 0.3 + 5, sy + 22)],
                      fill=(255, 255, 255))
    else:
        d.arc([sx - hr * 0.1, sy - 2, sx + hr * 0.4, sy + 22], 20, 160, fill=(70, 40, 40), width=4)
    if P.get("beard"):
        d.polygon([(sx - 10, sy + hr * 0.3), (sx + 30, sy + hr * 0.3), (sx + 6, sy + hr * 0.95)], fill=P["beard"])
    blink = (t % 3.7) < 0.12
    _eye(d, hx + hr * 0.15, hy - hr * 0.3, hr * 0.17, closed=blink or action == "sleep",
         angry=action in ("angry", "fight"), sad=action == "sad")


# ---- monkey ------------------------------------------------------------------------------------------------------
def _monkey(d, t, action, ph):
    c, face = (130, 86, 54), (236, 196, 156)
    dk = dark(c, 0.2)
    bob, swing, head_dy, mouth, lying, lunge, tail_up = _mood(action, t, ph)
    if action == "cheer":
        bob = -abs(math.sin(t * 5)) * 90
    hip = (440 + lunge, 690 + bob)
    d.ellipse([300, 866, 600, 896], fill=(0, 0, 0, 50))
    # tail: a curl behind
    pts = [(hip[0] - 50, hip[1] + 10)]
    for j in range(1, 9):
        pts.append(_pt(pts[-1], 250 - j * 28 + math.sin(t * 2.5 + j * 0.6) * 10, 40))
    d.line(pts, fill=dk, width=16, joint="curve")
    # legs (bent)
    for k, s in enumerate((-1, 1)):
        a = s * swing
        knee = (hip[0] + 40 + a, hip[1] + 90)
        foot = (hip[0] + 10 + a * 1.4 + s * 20, 872)
        col = dk if k == 0 else c
        _limb(d, (hip[0] + s * 20, hip[1]), knee, 38, col)
        _limb(d, knee, foot, 32, col)
        d.ellipse([foot[0] - 20, foot[1] - 14, foot[0] + 36, foot[1] + 8], fill=dark(face, 0.15))
    sh = (hip[0] + 30, hip[1] - 210)
    d.polygon(_ell((hip[0] + sh[0]) / 2, (hip[1] + sh[1]) / 2, 86, 130, 14), fill=c)        # body
    d.polygon(_ell((hip[0] + sh[0]) / 2 + 16, (hip[1] + sh[1]) / 2 + 20, 50, 86, 14), fill=face)
    # arms
    for k, s in enumerate((-1, 1)):
        if action == "cheer":
            el, hand = _pt(sh, 160 + s * 30, 120), _pt(_pt(sh, 160 + s * 30, 120), 180 + s * 20, 110)
        elif action in ("point", "talk") and s == 1:
            el = _pt(sh, -70 + math.sin(t * 4) * 8, 120)
            hand = _pt(el, -80, 110)
        else:
            el = _pt(sh, 10 + s * 18 + swing * 0.6 * s, 130)
            hand = _pt(el, -10 + s * 10, 120)
        col = dk if k == 0 else c
        _limb(d, sh, el, 30, col)
        _limb(d, el, hand, 26, col)
        d.ellipse([hand[0] - 18, hand[1] - 18, hand[0] + 18, hand[1] + 18], fill=dark(face, 0.1))
    hx, hy = sh[0] + 30, sh[1] - 90 + head_dy
    for ex in (-80, 80):
        d.ellipse([hx + ex - 34, hy - 30, hx + ex + 34, hy + 38], fill=c)
        d.ellipse([hx + ex - 18, hy - 14, hx + ex + 18, hy + 22], fill=face)
    d.ellipse([hx - 88, hy - 92, hx + 88, hy + 84], fill=c)
    d.polygon(_ell(hx + 24, hy + 10, 66, 62), fill=face)
    d.polygon(_ell(hx + 40, hy + 46, 52, 30), fill=dark(face, 0.06))
    if mouth > 0.05:
        d.chord([hx + 10, hy + 36, hx + 74, hy + 46 + 40 * mouth], 0, 180, fill=(120, 30, 40))
    else:
        d.arc([hx + 14, hy + 30, hx + 70, hy + 62], 20, 160, fill=(70, 40, 40), width=4)
    blink = (t % 3.1) < 0.12
    for ex in (0, 52):
        _eye(d, hx + ex, hy - 4, 14, closed=blink, angry=action in ("angry", "fight"), sad=action == "sad")


# ---- crow --------------------------------------------------------------------------------------------------------
def _crow(d, t, action, ph):
    c, sheen, beak = (34, 34, 44), (70, 76, 104), (56, 52, 50)
    bob, swing, head_dy, mouth, lying, lunge, tail_up = _mood(action, t, ph)
    fly = action in ("cheer", "shock", "run")
    hop = -abs(math.sin(t * 5)) * 60 if fly else (-abs(math.sin(ph * 2 * math.pi)) * 16 if action == "walk" else 0)
    peck = max(0.0, math.sin(t * 1.3)) ** 8 * 50 if action == "idle" else 0
    by = 700 + hop
    d.ellipse([340, 866, 560, 892], fill=(0, 0, 0, 45))
    for s in (-14, 14):                                                     # thin legs
        d.line([(450 + s, by + 70), (450 + s + 10, 874)], fill=(60, 56, 52), width=9)
        d.line([(440 + s, 876), (488 + s, 876)], fill=(60, 56, 52), width=8)
    d.polygon([(330, by - 20), (210, by + 30), (230, by + 70), (350, by + 40)], fill=c)        # tail
    d.polygon(_ell(440, by, 130, 82, -12), fill=c)                                              # body
    flap = math.sin(t * 16) * 60 if fly else math.sin(t * 2) * 4
    d.polygon([(380, by - 30), (520, by - 40 - flap), (480, by + 30), (360, by + 40)], fill=sheen)  # wing
    hx, hy = 560, by - 80 + head_dy + peck
    d.ellipse([hx - 64, hy - 60, hx + 64, hy + 60], fill=c)
    op = 22 * mouth
    d.polygon([(hx + 50, hy - 6), (hx + 140, hy + 8), (hx + 50, hy + 14)], fill=beak)            # upper beak
    d.polygon([(hx + 50, hy + 16), (hx + 124, hy + 20 + op), (hx + 50, hy + 28 + op * 0.4)], fill=dark(beak, 0.2))
    _eye(d, hx + 18, hy - 16, 13, closed=(t % 3.3) < 0.1, angry=action in ("angry", "fight"), sad=action == "sad")


# ---- ant ---------------------------------------------------------------------------------------------------------
def _ant(d, t, action, ph):
    c = (150, 46, 34)
    dk = dark(c, 0.3)
    bob, swing, head_dy, mouth, lying, lunge, tail_up = _mood(action, t, ph)
    p = ph * 2 * math.pi
    walking = action in ("walk", "run")
    by = 690 + bob * 0.6
    d.ellipse([200, 866, 700, 892], fill=(0, 0, 0, 45))
    for k, lx in enumerate((340, 430, 520)):                                 # six legs, three each side
        for side in (0, 1):
            a = (math.sin(p + k * 2.1 + side * math.pi) * 26) if walking else math.sin(t * 2 + k) * 3
            hip = (lx, by + 20)
            knee = (lx + (k - 1) * 70 + a, by - 70 + side * 14)
            foot = (lx + (k - 1) * 120 + a * 1.6, 874)
            col = dk if side == 0 else c
            d.line([hip, knee, foot], fill=col, width=12, joint="curve")
    d.polygon(_ell(250, by - 10, 150, 110, -10), fill=c)                     # gaster
    d.line([(370, by), (410, by)], fill=c, width=26)
    d.polygon(_ell(440, by - 6, 80, 54, -8), fill=c)                         # thorax
    if action in ("cheer", "point", "talk"):                                 # waving front arms
        for s in (0, 1):
            a = math.sin(t * 6 + s) * 20
            d.line([(500, by - 20), (560, by - 140 - a), (600 + s * 20, by - 220 - a)], fill=dk if s == 0 else c,
                   width=12, joint="curve")
    hx, hy = 600, by - 70 + head_dy
    for s in (0, 1):                                                         # antennae
        w = math.sin(t * 4 + s * 2) * 14
        d.line([(hx + 10, hy - 70), (hx + 40 + s * 40, hy - 170 + w), (hx + 100 + s * 40, hy - 200 + w)],
               fill=dk, width=9, joint="curve")
        d.ellipse([hx + 90 + s * 40, hy - 212 + w, hx + 114 + s * 40, hy - 188 + w], fill=dk)
    d.ellipse([hx - 84, hy - 84, hx + 84, hy + 84], fill=c)
    if mouth > 0.05:
        d.chord([hx + 20, hy + 26, hx + 76, hy + 30 + 36 * mouth], 0, 180, fill=(70, 16, 20))
    else:
        d.arc([hx + 18, hy + 18, hx + 72, hy + 48], 20, 160, fill=(60, 16, 20), width=5)
    _eye(d, hx + 30, hy - 18, 24, closed=(t % 3.5) < 0.1 or action == "sleep",
         angry=action in ("angry", "fight"), sad=action == "sad")


# ---- crocodile ---------------------------------------------------------------------------------------------------
def _crocodile(d, t, action, ph):
    c, belly = (86, 128, 70), (196, 206, 140)
    dk = dark(c, 0.25)
    bob, swing, head_dy, mouth, lying, lunge, tail_up = _mood(action, t, ph)
    p = ph * 2 * math.pi
    walk = action in ("walk", "run")
    by = 800 + (bob * 0.3 if not walk else 0)
    d.ellipse([60, 866, 860, 896], fill=(0, 0, 0, 50))
    sw = math.sin(t * 2.4 + (p if walk else 0)) * 26                       # tail sway
    tail = [(300, by), (200, by + 10 + sw * 0.3), (110, by + 30 + sw * 0.7), (30, by + 54 + sw)]
    for k, lx in enumerate((300, 360, 560, 620)):                           # short stubby legs
        a = math.sin(p + k * 1.6) * (18 if walk else 0)
        col = dk if k in (1, 2) else c
        _limb(d, (lx, by + 20), (lx + 30 + a, 872), 30, col)
        d.ellipse([lx + 10 + a, 860, lx + 60 + a, 880], fill=col)
    d.line(tail, fill=c, width=60, joint="curve")
    d.polygon([tail[-1], (tail[-1][0] - 40, tail[-1][1] + 14), (tail[-2][0], tail[-2][1] + 20)], fill=c)
    d.polygon(_ell(460, by, 210, 62), fill=c)                               # body
    d.polygon(_ell(470, by + 34, 170, 24), fill=belly)
    for j in range(9):                                                      # back ridges
        x = 280 + j * 44
        d.polygon([(x, by - 50), (x + 16, by - 76), (x + 32, by - 50)], fill=dk)
    gape = 70 * mouth + (30 if action in ("angry", "fight") else 0)
    hx, hy = 680 + lunge, by - 20 + head_dy * 0.4
    d.polygon([(hx - 40, hy - 40), (hx + 200, hy - 10 - gape), (hx + 210, hy + 4 - gape * 0.8), (hx - 30, hy + 10)],
              fill=c)                                                       # upper jaw
    d.polygon([(hx - 30, hy + 10), (hx + 190, hy + 20), (hx + 196, hy + 40), (hx - 30, hy + 40)], fill=dark(c, 0.1))
    if gape > 4:
        d.polygon([(hx - 20, hy + 8), (hx + 196, hy + 2 - gape * 0.85), (hx + 190, hy + 20)], fill=(170, 60, 60))
    for j in range(6):                                                      # teeth
        x = hx + 20 + j * 30
        d.polygon([(x, hy + 14), (x + 10, hy + 14), (x + 5, hy + 26)], fill=(250, 250, 240))
    d.ellipse([hx - 10, hy - 74, hx + 50, hy - 20], fill=c)                 # eye bump
    _eye(d, hx + 22, hy - 48, 16, closed=(t % 4) < 0.12 or action == "sleep", angry=action in ("angry", "fight"),
         sad=action == "sad")


KINDS = ["lion", "tiger", "dog", "jackal", "cow", "goat", "monkey", "crow", "ant", "crocodile", "wild_elephant",
         "hare", "tortoise", "fawn"]
SCALE = {"jackal": 0.8, "crocodile": 1.3, "hare": 1.1, "tortoise": 1.1, "fawn": 1.1, "lion": 1.0, "tiger": 1.0, "dog": 0.8, "cow": 1.05, "goat": 0.8, "monkey": 0.85, "crow": 1.0, "ant": 0.7,
         "wild_elephant": 1.15}
SPEED = {"walk": 1.0, "run": 1.8}


def draw(kind: str, t: float, action: str, ph: float) -> Image.Image:
    if kind == "wild_elephant":
        from .people import draw_elephant
        return draw_elephant(t, "walk" if action in ("walk", "run") else "idle", ph, howdah=False)
    im = Image.new("RGBA", (900, 900), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    if kind in QUAD:
        _quad(d, kind, t, action, ph)
    elif kind == "monkey":
        _monkey(d, t, action, ph)
    elif kind == "crow":
        _crow(d, t, action, ph)
    elif kind == "ant":
        _ant(d, t, action, ph)
    elif kind == "crocodile":
        _crocodile(d, t, action, ph)
    return im
