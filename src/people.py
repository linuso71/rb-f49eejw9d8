"""Code-drawn people, animals and history props for the "world" style (flat vector, like a 2D explainer cartoon).

A person is a small 2D rig (torso, head, two-part arms and legs) posed per frame from an action
(idle/walk/run/talk/point/cheer/fight/sad/bow/think/angry/ride/fall), dressed from a "look":

look = {"outfit": "king|queen|woman|villager|soldier|sage|scholar|merchant|british|portuguese|child",
        "skin": "light|wheat|brown|dark", "color": "#b22", "color2": "#fc3", "hair": "black|gray|white|brown",
        "beard": "none|mustache|beard|white_beard", "head": "auto|turban|crown|helmet|morion|bicorne|cap|veil|none",
        "hold": "none|sword|spear|staff|flag|scroll|telescope|torch", "shield": false, "glasses": false,
        "female": false, "mood": "normal|angry|sad|happy|shock", "headphones": false}
"""
from __future__ import annotations

import math

from PIL import Image, ImageChops, ImageDraw

SKIN = {"light": (240, 205, 175), "wheat": (222, 176, 132), "brown": (184, 132, 92), "dark": (132, 90, 62)}
HAIR = {"black": (30, 26, 28), "gray": (130, 130, 134), "white": (236, 236, 236), "brown": (96, 60, 36)}
OUTFIT = {   # defaults per outfit: color, color2, lower garment, headwear, beard, extras
    "king": dict(color=(150, 30, 60), color2=(236, 186, 60), lower="coat", head="turban", beard="mustache", jewel=True),
    "queen": dict(color=(176, 30, 70), color2=(236, 186, 60), lower="skirt", head="crown", female=True, jewel=True),
    "woman": dict(color=(220, 110, 40), color2=(60, 120, 170), lower="skirt", head="veil", female=True),
    "villager": dict(color=(236, 232, 220), color2=(170, 120, 70), lower="dhoti", head="turban", beard="mustache"),
    "soldier": dict(color=(176, 120, 50), color2=(110, 110, 120), lower="trousers", head="helmet", beard="mustache",
                    armor=True, hold="spear"),
    "sage": dict(color=(232, 128, 40), color2=(200, 90, 30), lower="robe", head="none", beard="white_beard",
                 hair="white", hold="staff", tilak=True),
    "scholar": dict(color=(240, 238, 230), color2=(70, 70, 80), lower="trousers", head="cap", beard="mustache",
                    vest=True, glasses=True, hold="scroll"),
    "merchant": dict(color=(232, 196, 80), color2=(150, 40, 40), lower="dhoti", head="turban", beard="mustache",
                     belly=True),
    "british": dict(color=(190, 30, 36), color2=(245, 245, 245), lower="trousers", head="bicorne", beard="none",
                    belts=True, boots=True, hold="sword", skin="light"),
    "portuguese": dict(color=(50, 50, 70), color2=(200, 170, 90), lower="trousers", head="morion", beard="beard",
                       boots=True, hold="sword", skin="light", hair="brown"),
    "child": dict(color=(80, 150, 220), color2=(240, 200, 80), lower="trousers", head="none", beard="none", child=True),
}


def _rgb(c, default):
    if isinstance(c, (list, tuple)) and len(c) >= 3:
        return tuple(int(v) for v in c[:3])
    if isinstance(c, str) and c.startswith("#") and len(c) in (4, 7):
        c = c[1:]
        if len(c) == 3:
            c = "".join(ch * 2 for ch in c)
        return tuple(int(c[i:i + 2], 16) for i in (0, 2, 4))
    NAMED = {"red": (190, 40, 40), "maroon": (130, 30, 50), "saffron": (240, 140, 40), "orange": (236, 130, 40),
             "yellow": (240, 200, 60), "gold": (230, 180, 60), "green": (60, 140, 70), "blue": (50, 90, 170),
             "navy": (30, 40, 90), "purple": (110, 50, 140), "pink": (230, 100, 150), "white": (240, 240, 236),
             "black": (40, 40, 44), "brown": (130, 86, 50), "gray": (130, 130, 136), "teal": (40, 140, 140),
             "cream": (240, 226, 190)}
    return NAMED.get(str(c).lower(), default) if c else default


def dark(c, k=0.25):
    return tuple(int(v * (1 - k)) for v in c)


def resolve_look(look: dict | None) -> dict:
    look = dict(look or {})
    base = OUTFIT.get(look.get("outfit", "villager"), OUTFIT["villager"])
    L = dict(base)
    for k, v in look.items():
        if v not in (None, "", "auto"):
            L[k] = v
    L["color"] = _rgb(L.get("color"), base["color"])
    L["color2"] = _rgb(L.get("color2"), base["color2"])
    L["skin_rgb"] = SKIN.get(L.get("skin", "wheat"), SKIN["wheat"])
    L["hair_rgb"] = HAIR.get(L.get("hair", "black"), HAIR["black"])
    if L.get("female") and L.get("beard") in (None, "mustache", "beard"):
        L["beard"] = "none"
    return L


# ------------------------------------------------------------------ poses

def pose(action: str, t: float, ph: float) -> dict:
    """Joint angles in degrees. 0 = straight down, + = toward the facing direction."""
    p = ph * 2 * math.pi
    P = dict(shf=8, elf=10, shb=-6, elb=10, hipf=2, knf=0, hipb=-2, knb=0, lean=0, bob=math.sin(t * 2.1) * 2,
             head=0, mouth=0.0)
    if action == "walk":
        s = math.sin(p)
        P.update(hipf=24 * s, knf=-28 * max(0, math.sin(p + 1.4)), hipb=-24 * s, knb=-28 * max(0, math.sin(p + 1.4 + math.pi)),
                 shf=-22 * s, elf=18, shb=22 * s, elb=18, bob=-abs(s) * 6)
    elif action == "run":
        s = math.sin(p)
        P.update(hipf=46 * s, knf=-80 * max(0, math.sin(p + 1.2)) - 10, hipb=-46 * s,
                 knb=-80 * max(0, math.sin(p + 1.2 + math.pi)) - 10, shf=-50 * s, elf=80, shb=50 * s, elb=80,
                 lean=12, bob=-abs(s) * 22)
    elif action in ("talk", "angry"):
        g = math.sin(t * 2.6)
        P.update(shf=40 + 18 * g, elf=55 + 20 * math.sin(t * 3.3), shb=-4, elb=20, head=4 * math.sin(t * 1.7),
                 mouth=abs(math.sin(t * 13)) * (1.0 if action == "talk" else 1.2))
        if action == "angry":
            P.update(shf=70 + 25 * abs(math.sin(t * 5)), elf=30, lean=6)
    elif action == "point":
        P.update(shf=92, elf=0, shb=-8, elb=15, lean=3, mouth=abs(math.sin(t * 13)) * 0.6)
    elif action == "cheer":
        b = abs(math.sin(t * 6))
        P.update(shf=140 - 10 * b, elf=20, shb=-160 + 10 * b, elb=-10, bob=-b * 26, mouth=0.8)
    elif action == "fight":
        c = (t * 1.4) % 1
        sw = 150 - 120 * min(1, c / 0.25) if c < 0.5 else 30 + 120 * (c - 0.5) / 0.5
        P.update(shf=sw, elf=20, shb=40, elb=60, hipf=22, knf=-25, hipb=-22, knb=-10, lean=8, mouth=0.6)
    elif action == "shock":   # hands flung up, leaning back
        j = math.sin(t * 9) * 3
        P.update(shf=150 + j, elf=35, shb=-150 - j, elb=-35, lean=-6, head=6, mouth=1.0, bob=-4)
    elif action == "sad":
        P.update(shf=4, elf=4, shb=-2, elb=4, head=-14, lean=-4, bob=1)
    elif action == "bow":   # namaste
        P.update(shf=38, elf=105, shb=38, elb=105, head=-8, lean=6)
    elif action == "think":
        P.update(shf=30, elf=140, shb=10, elb=80, head=-6 + 3 * math.sin(t))
    elif action == "ride":
        P.update(hipf=78, knf=-82, hipb=70, knb=-80, shf=55, elf=40, shb=50, elb=40, bob=math.sin(p) * 6)
    elif action == "guard":   # standing with a spear upright
        P.update(shf=24, elf=78, shb=-6, elb=10)
    elif action == "kneel":
        P.update(hipf=88, knf=-90, hipb=-10, knb=-100, bob=70, shf=38, elf=105, shb=38, elb=105, head=-6)
    return P


def _pt(o, a, l):
    r = math.radians(a)
    return (o[0] + l * math.sin(r), o[1] + l * math.cos(r))


def _limb(d, a, b, w, col):
    d.line([a, b], fill=col, width=int(w))
    for q in (a, b):
        d.ellipse([q[0] - w / 2, q[1] - w / 2, q[0] + w / 2, q[1] + w / 2], fill=col)


def draw_person(look: dict, action: str, t: float, ph: float) -> Image.Image:
    """Canvas 600x900, feet on y=880, facing right. Returns RGBA."""
    L = resolve_look(look)
    im = Image.new("RGBA", (600, 900), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    P = pose(action, t, ph)
    if L.get("mood") == "angry" and action == "talk":
        P = pose("angry", t, ph)
    skin, hair, c1, c2 = L["skin_rgb"], L["hair_rgb"], L["color"], L["color2"]
    lower = L.get("lower", "trousers")
    sk = 0.78 if L.get("child") else 1.0
    if L.get("child"):
        P["bob"] += 0
    hip = (300, 520 + P["bob"])
    lean = P["lean"]
    sh = _pt(hip, 180 + lean, 240 * sk)              # shoulder centre (up = 180°)
    d.ellipse([170, 866, 430, 896], fill=(0, 0, 0, 55))

    def leg(hip_a, kn_a, col, front):
        thigh, shin = 175 * sk, 175 * sk
        k = _pt(hip, hip_a, thigh)
        f = _pt(k, hip_a + kn_a, shin)
        if f[1] > 872 and action not in ("kneel",):  # keep feet on the ground line
            dy = f[1] - 872
            k, f = (k[0], k[1] - dy * 0.5), (f[0], 872)
        w = 50 if lower == "dhoti" else 42
        _limb(d, hip, k, w, col)
        _limb(d, k, f, w - 6, col)
        boot = (40, 32, 30) if L.get("boots") else (dark(skin, 0.1) if lower in ("dhoti", "robe") else (70, 52, 40))
        d.ellipse([f[0] - 24, f[1] - 16, f[0] + 46, f[1] + 12], fill=boot)

    def arm(sh_pt, sh_a, el_a, col, front):
        u, fo = 125 * sk, 120 * sk
        e = _pt(sh_pt, sh_a, u)
        h = _pt(e, sh_a + el_a, fo)
        _limb(d, sh_pt, e, 36, col)
        _limb(d, e, h, 32, col)
        d.ellipse([h[0] - 21, h[1] - 21, h[0] + 21, h[1] + 21], fill=skin if front else dark(skin, 0.12))
        return h, sh_a + el_a

    legcol = {"dhoti": (244, 240, 230), "trousers": dark(c2, 0.2) if L.get("outfit") not in ("british",) else (240, 240, 236),
              "skirt": skin, "robe": dark(c1, 0.15), "coat": (240, 236, 226)}.get(lower, dark(c1, 0.3))
    if L.get("outfit") == "portuguese":
        legcol = (60, 60, 80)
    shb = (sh[0] - 30, sh[1] + 6)
    shf = (sh[0] + 18, sh[1] + 6)
    # back arm + back leg (shaded)
    hb, ab = arm(shb, P["shb"] + lean, P["elb"], dark(c1, 0.25), False)
    if L.get("shield"):
        d.ellipse([hb[0] - 70, hb[1] - 90, hb[0] + 70, hb[1] + 50], fill=(120, 80, 40), outline=(200, 160, 60), width=10)
        d.ellipse([hb[0] - 14, hb[1] - 34, hb[0] + 14, hb[1] - 6], fill=(220, 190, 90))
    if lower not in ("skirt",):
        leg(P["hipb"], P["knb"], dark(legcol, 0.18), False)
    # lower garment over the legs
    sway = math.sin(t * 3) * 6 + (P["hipf"] * 0.6 if action in ("walk", "run") else 0)
    if lower == "skirt":
        d.polygon([(hip[0] - 62, hip[1] - 20), (hip[0] + 62, hip[1] - 20), (hip[0] + 120 + sway, 868),
                   (hip[0] - 118 + sway, 868)], fill=c1)
        d.polygon([(hip[0] - 116 + sway, 838), (hip[0] + 118 + sway, 838), (hip[0] + 120 + sway, 868),
                   (hip[0] - 118 + sway, 868)], fill=c2)
        for fx in (-40, 50):
            d.ellipse([hip[0] + fx - 22 + sway, 860, hip[0] + fx + 34 + sway, 884], fill=dark(skin, 0.1))
    else:
        leg(P["hipf"], P["knf"], legcol, True)
    if lower == "dhoti":
        d.polygon([(hip[0] - 50, hip[1] - 10), (hip[0] + 56, hip[1] - 10), (hip[0] + 30 + sway * 0.5, hip[1] + 190),
                   (hip[0] - 10 + sway * 0.5, hip[1] + 200)], fill=(250, 248, 240))
    if lower in ("coat", "robe"):   # long jama / robe flaring to the shins
        ln = 250 if lower == "coat" else 300
        d.polygon([(hip[0] - 60, hip[1] - 30), (hip[0] + 64, hip[1] - 30), (hip[0] + 96 + sway, hip[1] + ln),
                   (hip[0] - 92 + sway, hip[1] + ln)], fill=c1)
        d.line([(hip[0] - 90 + sway, hip[1] + ln - 6), (hip[0] + 94 + sway, hip[1] + ln - 6)], fill=c2, width=12)
    # torso
    def T(lx, ly):   # torso-local (x right, y up from hip) -> canvas, rotated by lean
        r = math.radians(lean)
        return (hip[0] + lx * math.cos(r) + ly * math.sin(r), hip[1] - ly * math.cos(r) + lx * math.sin(r))
    tl = 240 * sk
    belly = 22 if L.get("belly") else 0
    body = [T(-58, -10), T(58 + belly, -10), T(66 + belly, tl * 0.45), T(62, tl - 10), T(-60, tl - 10), T(-62, tl * 0.4)]
    d.polygon(body, fill=c1)
    if L.get("armor"):
        d.polygon([T(-50, 30), T(54, 30), T(56, tl - 30), T(-52, tl - 30)], fill=dark(c2, 0.05))
        for yy in range(50, int(tl - 30), 45):
            d.line([T(-48, yy), T(52, yy)], fill=dark(c2, 0.35), width=5)
    if L.get("vest"):
        d.polygon([T(-58, 20), T(-6, 20), T(-6, tl - 10), T(-60, tl - 10)], fill=c2)
        d.polygon([T(14, 20), T(60, 20), T(62, tl - 10), T(14, tl - 10)], fill=c2)
    if L.get("belts"):
        d.line([T(-50, tl - 15), T(55, 15)], fill=(245, 245, 245), width=14)
        d.line([T(50, tl - 15), T(-55, 15)], fill=(245, 245, 245), width=14)
        for yy in (60, 120, 180):
            d.ellipse([T(30, yy)[0] - 6, T(30, yy)[1] - 6, T(30, yy)[0] + 6, T(30, yy)[1] + 6], fill=(240, 200, 80))
    if lower in ("coat", "dhoti", "robe") or L.get("outfit") in ("king", "queen"):
        d.line([T(-60, 6), T(62 + belly, 6)], fill=c2, width=22)     # sash / kamarbandh
    if L.get("female"):   # dupatta across the body
        d.polygon([T(-40, tl - 8), T(-10, tl - 8), T(64, 20), T(40, 0)], fill=c2)
    if L.get("jewel"):
        for k in range(7):
            q = T(-30 + k * 10, tl - 40 - abs(k - 3) * 9)
            d.ellipse([q[0] - 7, q[1] - 7, q[0] + 7, q[1] + 7], fill=(250, 240, 200))
    # head
    hc = _pt(sh, 180 + lean + P["head"], 108 * (0.95 if L.get("child") else 1))
    hr = 82 if L.get("child") else 74
    d.rectangle([sh[0] - 16, sh[1] - 30, sh[0] + 16, sh[1] + 10], fill=dark(skin, 0.08))   # neck
    hx, hy = hc
    if L.get("female") and L.get("head") != "veil":
        d.ellipse([hx - hr - 30, hy - 30, hx - hr + 34, hy + 34], fill=hair)              # bun
    d.ellipse([hx - hr, hy - hr, hx + hr, hy + hr], fill=skin)
    d.ellipse([hx - 22, hy - 6, hx - 2, hy + 22], fill=dark(skin, 0.1))                 # ear
    mood = L.get("mood", "normal")
    sadf = action == "sad" or mood == "sad"
    angry = action == "angry" or mood == "angry" or action == "fight"
    shock = mood == "shock"
    if L.get("head", "none") in ("none", "cap", "crown"):                              # hair
        d.chord([hx - hr - 4, hy - hr - 8, hx + hr + 2, hy + hr * 0.3], 175, 360, fill=hair)
        d.pieslice([hx - hr - 4, hy - hr + 6, hx + hr * 0.4, hy + hr * 0.75], 120, 260, fill=hair)   # back of head
        if L.get("female"):
            d.polygon([(hx - hr - 4, hy - 10), (hx - hr * 0.3, hy - 10), (hx - hr * 0.2, hy + hr + 40),
                       (hx - hr - 10, hy + hr + 30)], fill=hair)
    ex, ey = hx + 34, hy - 4
    blink = (t % 3.1) < 0.12 and not shock
    if shock:                                                                           # wide white eyes
        d.ellipse([ex - 18, ey - 22, ex + 18, ey + 22], fill=(255, 255, 255), outline=(30, 24, 26), width=4)
        d.ellipse([ex - 2, ey - 8, ex + 12, ey + 8], fill=(30, 24, 26))
    elif blink:
        d.line([ex - 10, ey, ex + 10, ey], fill=(30, 24, 26), width=5)
    else:
        d.ellipse([ex - 10, ey - 12, ex + 10, ey + 12], fill=(30, 24, 26))
        d.ellipse([ex - 1, ey - 9, ex + 6, ey - 2], fill=(255, 255, 255))
    if shock and L.get("head", "none") in ("none", "cap", "crown", "veil"):
        d.arc([ex - 24, ey - 58, ex + 20, ey - 26], 200, 340, fill=dark(hair, 0.0), width=7)
    elif angry:
        d.line([ex - 22, ey - 30, ex + 16, ey - 16], fill=dark(hair, 0.0), width=8)
    elif sadf:
        d.line([ex - 18, ey - 18, ex + 16, ey - 30], fill=dark(hair, 0.0), width=7)
    else:
        d.line([ex - 16, ey - 26, ex + 16, ey - 28], fill=dark(hair, 0.0), width=6)
    if L.get("glasses"):
        d.ellipse([ex - 22, ey - 20, ex + 22, ey + 20], outline=(40, 40, 40), width=5)
        d.line([ex - 22, ey - 2, hx - 10, ey - 6], fill=(40, 40, 40), width=4)
    d.polygon([(hx + hr - 6, hy + 2), (hx + hr + 14, hy + 22), (hx + hr - 6, hy + 28)], fill=dark(skin, 0.08))  # nose
    mx, my = hx + 44, hy + 40
    m = P["mouth"]
    if shock:
        d.ellipse([mx - 16, my - 10, mx + 12, my + 30], fill=(110, 30, 40))
        d.ellipse([mx - 9, my + 14, mx + 6, my + 26], fill=(220, 90, 100))
    elif m > 0.15:
        d.ellipse([mx - 14, my - 6 * m - 2, mx + 14, my + 10 * m + 2], fill=(110, 30, 40))
    elif sadf:
        d.arc([mx - 18, my, mx + 14, my + 20], 200, 340, fill=(110, 50, 50), width=5)
    else:
        d.arc([mx - 18, my - 14, mx + 14, my + 6], 20, 160, fill=(110, 50, 50), width=5)
    beard = L.get("beard", "none")
    bc = HAIR["white"] if beard == "white_beard" else hair
    if beard in ("beard", "white_beard"):
        d.polygon([(hx - 30, hy + 10), (hx + hr - 4, hy + 24), (hx + 50, hy + (130 if beard == "white_beard" else 96)),
                   (hx + 4, hy + (120 if beard == "white_beard" else 88)), (hx - 34, hy + 50)], fill=bc)
        if m > 0.15:
            d.ellipse([mx - 14, my - 6 * m, mx + 14, my + 8 * m], fill=(110, 30, 40))
    if beard in ("mustache", "beard", "white_beard"):
        d.polygon([(hx + 26, hy + 34), (hx + 62, hy + 28), (hx + 84, hy + 40), (hx + 60, hy + 40), (hx + 34, hy + 44)],
                  fill=bc)
    if L.get("female"):
        d.ellipse([ex - 32, ey - 44, ex - 20, ey - 32], fill=(200, 30, 50))               # bindi
    if L.get("tilak"):
        d.rectangle([ex - 30, ey - 60, ex - 22, ey - 28], fill=(220, 60, 40))
    head = L.get("head", "none")
    if head == "turban":
        tc = c2 if L.get("outfit") in ("king", "merchant") else _rgb(L.get("turban"), (240, 140, 40))
        if L.get("outfit") == "villager":
            tc = (240, 240, 236) if not L.get("turban") else tc
        d.ellipse([hx - hr - 8, hy - hr - 46, hx + hr + 10, hy - 6], fill=tc)
        for k in range(3):
            d.arc([hx - hr, hy - hr - 40 + k * 14, hx + hr + 4, hy - 12 + k * 6], 190, 350, fill=dark(tc, 0.25), width=5)
        if L.get("jewel"):
            d.ellipse([hx + 20, hy - hr - 30, hx + 46, hy - hr - 4], fill=(230, 40, 60))
            d.polygon([(hx + 30, hy - hr - 26), (hx + 60, hy - hr - 110), (hx + 44, hy - hr - 24)], fill=(250, 250, 250))
    elif head == "crown":
        d.rectangle([hx - hr + 8, hy - hr - 6, hx + hr - 8, hy - hr + 26], fill=(236, 186, 60))
        for k in range(5):
            x0 = hx - hr + 8 + k * (2 * hr - 16) / 4
            d.polygon([(x0 - 14, hy - hr - 4), (x0, hy - hr - 44), (x0 + 14, hy - hr - 4)], fill=(236, 186, 60))
            d.ellipse([x0 - 6, hy - hr - 52, x0 + 6, hy - hr - 40], fill=(230, 50, 70))
    elif head == "helmet":
        d.chord([hx - hr - 6, hy - hr - 16, hx + hr + 6, hy + 30], 180, 360, fill=(150, 150, 160))
        d.polygon([(hx - 8, hy - hr - 12), (hx, hy - hr - 60), (hx + 8, hy - hr - 12)], fill=(150, 150, 160))
        d.rectangle([hx - hr - 6, hy - 10, hx + hr + 6, hy + 6], fill=(120, 120, 130))
    elif head == "morion":
        d.chord([hx - hr, hy - hr - 30, hx + hr, hy + 10], 180, 360, fill=(170, 170, 180))
        d.polygon([(hx - 40, hy - hr - 20), (hx, hy - hr - 70), (hx + 40, hy - hr - 20)], fill=(170, 170, 180))
        d.ellipse([hx - hr - 40, hy - 26, hx + hr + 40, hy + 4], fill=(150, 150, 160))
    elif head == "bicorne":
        d.chord([hx - hr - 50, hy - hr - 70, hx + hr + 50, hy + 10], 180, 360, fill=(30, 30, 36))
        d.ellipse([hx + 10, hy - hr - 40, hx + 34, hy - hr - 16], fill=(236, 186, 60))
    elif head == "cap":
        d.polygon([(hx - hr + 4, hy - hr + 30), (hx + hr - 4, hy - hr + 30), (hx + hr - 14, hy - hr - 14),
                   (hx - hr + 14, hy - hr - 14)], fill=(244, 244, 240))
    elif head == "veil":
        d.chord([hx - hr - 12, hy - hr - 14, hx + hr + 4, hy + hr], 150, 390, fill=c2)
        d.polygon([(hx - hr - 12, hy), (hx - hr + 20, hy), (hx - hr, hy + 210), (hx - hr - 40, hy + 200)], fill=c2)
    if L.get("headphones"):   # podcast host: band over the head, cup over the ear
        hc_ = _rgb(L.get("headphones_color"), (40, 42, 50))
        d.arc([hx - hr - 10, hy - hr - 14, hx + hr + 6, hy + hr - 10], 190, 330, fill=hc_, width=14)
        d.rounded_rectangle([hx - 34, hy - 22, hx + 4, hy + 40], radius=16, fill=hc_)
        d.rounded_rectangle([hx - 26, hy - 12, hx - 4, hy + 30], radius=10, fill=(90, 94, 110))
    # front arm + held item
    hf, af = arm(shf, P["shf"] + lean, P["elf"], c1, True)
    hold = L.get("hold", "none")
    if hold == "sword":
        tip = _pt(hf, af + 180, 210)
        d.line([hf, tip], fill=(210, 214, 224), width=12)
        d.line([_pt(hf, af + 90, 26), _pt(hf, af - 90, 26)], fill=(200, 160, 60), width=10)
    elif hold in ("spear", "staff", "flag", "torch"):
        top, bot = (hf[0], hf[1] - (300 if hold != "torch" else 120)), (hf[0], min(880, hf[1] + (200 if hold != "torch" else 40)))
        d.line([top, bot], fill=(120, 84, 50), width=12)
        if hold == "spear":
            d.polygon([(top[0] - 14, top[1] + 10), (top[0], top[1] - 50), (top[0] + 14, top[1] + 10)], fill=(200, 204, 214))
        if hold == "flag":
            w_ = math.sin(t * 5) * 10
            d.polygon([(top[0], top[1]), (top[0] + 150, top[1] + 20 + w_), (top[0] + 140, top[1] + 90 + w_),
                       (top[0], top[1] + 80)], fill=_rgb(L.get("flag"), (240, 140, 40)))
        if hold == "torch":
            fl = 1 + 0.15 * math.sin(t * 17)
            d.ellipse([top[0] - 22, top[1] - 60 * fl, top[0] + 22, top[1] + 10], fill=(250, 150, 40))
            d.ellipse([top[0] - 11, top[1] - 34 * fl, top[0] + 11, top[1] + 6], fill=(255, 230, 120))
    elif hold == "scroll":
        d.rounded_rectangle([hf[0] - 10, hf[1] - 50, hf[0] + 16, hf[1] + 40], radius=10, fill=(240, 226, 180))
    elif hold == "telescope":
        d.line([hf, _pt(hf, af + 160, 140)], fill=(150, 110, 60), width=22)
    if action == "fall":
        im = im.rotate(-82, center=(300, 860), resample=Image.BICUBIC)
    return im


# ------------------------------------------------------------------ animals

def draw_horse(t, action, ph, color=(120, 80, 50), rider=None):
    """Canvas 900x900, hooves at y=880, facing right. rider: look dict, drawn sitting."""
    im = Image.new("RGBA", (900, 900), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c, dk = color, dark(color, 0.25)
    p = ph * 2 * math.pi
    run = action in ("run", "walk")
    amp = 38 if action == "run" else (18 if action == "walk" else 0)
    bob = -abs(math.sin(p)) * (20 if action == "run" else 6) if run else math.sin(t * 1.8) * 2
    by = 560 + bob
    d.ellipse([230, 868, 700, 896], fill=(0, 0, 0, 55))
    for k, (lx, side) in enumerate(((300, 1), (340, -1), (580, -1), (620, 1))):
        a = math.sin(p + k * 1.3) * amp
        col = dk if k in (1, 2) else c
        knee = _pt((lx, by + 40), a, 160)
        hoof = _pt(knee, a * 0.4 - (20 if run else 0), 150)
        hoof = (hoof[0], min(hoof[1], 878))
        _limb(d, (lx, by + 40), knee, 34, col)
        _limb(d, knee, hoof, 26, col)
        d.ellipse([hoof[0] - 18, hoof[1] - 10, hoof[0] + 24, hoof[1] + 6], fill=(40, 30, 30))
    d.ellipse([230, by - 90, 690, by + 100], fill=c)                         # body
    nb = math.sin(p) * 6 if run else 0
    d.polygon([(600, by - 40), (690, by - 230 + nb), (760, by - 200 + nb), (700, by + 20)], fill=c)  # neck
    d.polygon(_ell_poly(770, by - 220 + nb, 80, 42, 28), fill=c)           # head
    d.ellipse([772, by - 250 + nb, 790, by - 232 + nb], fill=(20, 20, 20))
    d.polygon([(690, by - 236 + nb), (705, by - 290 + nb), (722, by - 234 + nb)], fill=dk)  # ear
    for k in range(6):                                                    # mane
        x0 = 640 + k * 14
        d.polygon([(x0, by - 120 - k * 20 + nb), (x0 - 40, by - 100 - k * 20 + nb), (x0 + 10, by - 90 - k * 20 + nb)],
                  fill=(40, 30, 30))
    tw = math.sin(t * 4) * 20
    d.polygon([(240, by - 50), (150, by + 40 + tw), (170, by + 140 + tw), (250, by + 10)], fill=(40, 30, 30))  # tail
    if rider is not None:
        d.rectangle([380, by - 100, 540, by - 70], fill=(150, 30, 40))                  # saddle cloth
        pr = draw_person(rider, "ride", t, ph).resize((540, 810))
        # rider's hip (300, 520 on the person canvas -> 270, 468 at 0.9x) sits on the saddle
        canvas = Image.new("RGBA", (900, 1300), (0, 0, 0, 0))
        canvas.alpha_composite(im, (0, 400))
        canvas.alpha_composite(pr, (460 - 270, int(400 + by - 95 - 468)))
        return canvas
    return im


def draw_elephant(t, action, ph, color=(140, 140, 150), howdah=True):
    """Canvas 1000x900, feet on y=880, facing right."""
    im = Image.new("RGBA", (1000, 900), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c, dk = color, dark(color, 0.2)
    p = ph * 2 * math.pi
    walk = action in ("walk", "run")
    bob = -abs(math.sin(p)) * 6 if walk else math.sin(t * 1.4) * 2
    d.ellipse([220, 866, 800, 896], fill=(0, 0, 0, 55))
    for k, lx in enumerate((320, 380, 600, 660)):
        a = math.sin(p + k * 1.6) * (14 if walk else 0)
        col = dk if k in (1, 2) else c
        top = (lx, 560 + bob)
        foot = _pt(top, a, 310)
        d.line([top, (foot[0], 878)], fill=col, width=80)
        d.ellipse([foot[0] - 44, 856, foot[0] + 44, 892], fill=col)
    d.ellipse([220, 300 + bob, 760, 640 + bob], fill=c)                       # body
    d.ellipse([640, 280 + bob, 880, 520 + bob], fill=c)                       # head
    sw = math.sin(t * 1.6) * 18
    trunk = [(840 + 0, 430 + bob), (880, 520 + bob), (900 + sw * 0.5, 620 + bob), (905 + sw, 720 + bob)]
    d.line(trunk, fill=c, width=56, joint="curve")
    d.ellipse([trunk[-1][0] - 28, trunk[-1][1] - 18, trunk[-1][0] + 28, trunk[-1][1] + 18], fill=c)
    d.polygon([(830, 500 + bob), (930, 540 + bob), (840, 520 + bob)], fill=(246, 240, 226))   # tusk
    ef = math.sin(t * 2.5) * 10
    d.polygon(_ell_poly(690, 410 + bob, 70, 110, -10 + ef), fill=dk)        # ear
    d.ellipse([790, 360 + bob, 808, 378 + bob], fill=(20, 20, 20))
    if howdah:   # royal elephant: cloth and seat; a wild one has neither
        d.polygon([(400, 330 + bob), (700, 330 + bob), (720, 520 + bob), (380, 520 + bob)], fill=(170, 30, 50))
        d.line([(380, 512 + bob), (720, 512 + bob)], fill=(236, 186, 60), width=14)
        d.rectangle([430, 200 + bob, 670, 330 + bob], fill=(220, 170, 60))
        d.chord([420, 110 + bob, 680, 300 + bob], 180, 360, fill=(190, 40, 60))
    return im


def _ell_poly(cx, cy, rx, ry, ang, n=36):
    c, s = math.cos(math.radians(ang)), math.sin(math.radians(ang))
    return [(cx + rx * math.cos(2 * math.pi * k / n) * c - ry * math.sin(2 * math.pi * k / n) * s,
             cy + rx * math.cos(2 * math.pi * k / n) * s + ry * math.sin(2 * math.pi * k / n) * c) for k in range(n)]


# ------------------------------------------------------------------ history props (drawn on the world frame)

def ship(d, x, y, s, t, sail=(240, 232, 210), cross=False, flag=(200, 40, 40), hull=(110, 70, 40), fire=False):
    roll = math.sin(t * 1.3 + x * 0.01) * 4
    yy = y + math.sin(t * 1.3 + x * 0.01) * 6 * s
    if fire == "only":     # flames drawn separately so the night tint doesn't dull them
        for k in range(5):
            fl = 1 + 0.25 * math.sin(t * 15 + k * 2)
            fx = x + (-150 + k * 70) * s
            d.ellipse([fx - 34 * s, yy - 150 * s * fl, fx + 34 * s, yy], fill=(250, 130, 30, 235))
            d.ellipse([fx - 16 * s, yy - 90 * s * fl, fx + 16 * s, yy - 5 * s], fill=(255, 226, 120, 245))
        return
    d.polygon([(x - 260 * s, yy - 40 * s), (x + 260 * s, yy - 50 * s + roll), (x + 200 * s, yy + 50 * s),
               (x - 200 * s, yy + 50 * s)], fill=hull)
    d.line([(x - 250 * s, yy - 20 * s), (x + 250 * s, yy - 28 * s + roll)], fill=dark(hull, 0.35), width=max(2, int(8 * s)))
    for k in range(4):
        d.rectangle([x - 150 * s + k * 90 * s, yy - 10 * s, x - 132 * s + k * 90 * s, yy + 6 * s], fill=(30, 24, 20))
    for mx, h in ((-90, 360), (80, 420)):
        X = x + mx * s
        d.line([(X, yy - 40 * s), (X, yy - h * s)], fill=(90, 60, 40), width=max(2, int(10 * s)))
        for k, (w, top) in enumerate(((120, h - 40), (95, h - 170))):
            bulge = 14 * s * (1 + 0.2 * math.sin(t * 2 + k))
            d.polygon([(X - w * s, yy - top * s), (X + w * s, yy - top * s), (X + w * s + bulge, yy - (top - 110) * s),
                       (X - w * s + bulge, yy - (top - 110) * s)], fill=sail)
            if cross:
                cx_, cy_ = X + bulge / 2, yy - (top - 55) * s
                d.rectangle([cx_ - 8 * s, cy_ - 40 * s, cx_ + 8 * s, cy_ + 40 * s], fill=(200, 30, 30))
                d.rectangle([cx_ - 30 * s, cy_ - 8 * s, cx_ + 30 * s, cy_ + 8 * s], fill=(200, 30, 30))
        w_ = math.sin(t * 6 + mx) * 6 * s
        d.polygon([(X, yy - h * s), (X + 70 * s, yy - h * s + 14 * s + w_), (X, yy - h * s + 30 * s)], fill=flag)
    if fire is True:
        for k in range(5):
            fl = 1 + 0.25 * math.sin(t * 15 + k * 2)
            fx = x + (-150 + k * 70) * s
            d.ellipse([fx - 30 * s, yy - 120 * s * fl, fx + 30 * s, yy], fill=(250, 140, 40, 230))
            d.ellipse([fx - 15 * s, yy - 70 * s * fl, fx + 15 * s, yy - 5 * s], fill=(255, 226, 120, 240))


def fort(d, x, y, s, col=(206, 160, 104)):
    dk = dark(col, 0.2)
    d.rectangle([x - 420 * s, y - 330 * s, x + 420 * s, y], fill=col)
    for k in range(15):
        bx = x - 420 * s + k * 60 * s
        d.rectangle([bx, y - 372 * s, bx + 34 * s, y - 330 * s], fill=col)
    for tx in (-420, 420):
        d.rectangle([x + (tx - 80) * s, y - 460 * s, x + (tx + 80) * s, y], fill=dk)
        d.chord([x + (tx - 90) * s, y - 540 * s, x + (tx + 90) * s, y - 400 * s], 180, 360, fill=dark(col, 0.35))
    d.chord([x - 110 * s, y - 280 * s, x + 110 * s, y + 60 * s], 180, 360, fill=(70, 46, 30))
    d.rectangle([x - 110 * s, y - 110 * s, x + 110 * s, y], fill=(70, 46, 30))
    for k in range(4):
        d.rectangle([x + (-300 + k * 180) * s, y - 220 * s, x + (-276 + k * 180) * s, y - 180 * s], fill=dark(col, 0.45))


def palace(d, x, y, s, col=(238, 222, 196)):
    dk = dark(col, 0.15)
    d.rectangle([x - 380 * s, y - 300 * s, x + 380 * s, y], fill=col)
    for k in range(5):
        ax = x + (-300 + k * 150) * s
        d.chord([ax - 50 * s, y - 220 * s, ax + 50 * s, y - 60 * s], 180, 360, fill=dk)
        d.rectangle([ax - 50 * s, y - 140 * s, ax + 50 * s, y], fill=dk)
    d.ellipse([x - 150 * s, y - 560 * s, x + 150 * s, y - 260 * s], fill=col)
    d.polygon([(x - 10 * s, y - 556 * s), (x, y - 640 * s), (x + 10 * s, y - 556 * s)], fill=(220, 180, 70))
    for cx in (-330, 330):
        d.rectangle([x + (cx - 40) * s, y - 400 * s, x + (cx + 40) * s, y - 300 * s], fill=col)
        d.chord([x + (cx - 60) * s, y - 470 * s, x + (cx + 60) * s, y - 360 * s], 180, 360, fill=dk)


def temple(d, x, y, s, col=(222, 170, 110), flag=(240, 130, 40), t=0.0):
    d.rectangle([x - 200 * s, y - 220 * s, x + 200 * s, y], fill=col)
    for k in range(5):
        w = (180 - k * 30) * s
        d.polygon([(x - w, y - (220 + k * 80) * s), (x + w, y - (220 + k * 80) * s), (x + w * 0.8, y - (300 + k * 80) * s),
                   (x - w * 0.8, y - (300 + k * 80) * s)], fill=dark(col, 0.06 * k))
    d.ellipse([x - 26 * s, y - 650 * s, x + 26 * s, y - 600 * s], fill=(230, 180, 60))
    d.line([(x, y - 650 * s), (x, y - 760 * s)], fill=(90, 60, 40), width=max(2, int(6 * s)))
    w_ = math.sin(t * 5) * 8 * s
    d.polygon([(x, y - 760 * s), (x + 90 * s, y - 735 * s + w_), (x, y - 710 * s)], fill=flag)
    d.chord([x - 70 * s, y - 180 * s, x + 70 * s, y + 40 * s], 180, 360, fill=(70, 46, 30))
    d.rectangle([x - 70 * s, y - 70 * s, x + 70 * s, y], fill=(70, 46, 30))


def hut(d, x, y, s):
    d.rectangle([x - 130 * s, y - 160 * s, x + 130 * s, y], fill=(186, 130, 84))
    d.polygon([(x - 170 * s, y - 150 * s), (x, y - 300 * s), (x + 170 * s, y - 150 * s)], fill=(196, 160, 80))
    d.rectangle([x - 34 * s, y - 100 * s, x + 34 * s, y], fill=(80, 52, 32))


def tent(d, x, y, s, col=(236, 226, 200)):
    d.polygon([(x - 180 * s, y), (x, y - 260 * s), (x + 180 * s, y)], fill=col)
    d.polygon([(x - 40 * s, y), (x, y - 160 * s), (x + 40 * s, y)], fill=dark(col, 0.4))
    d.line([(x, y - 260 * s), (x, y - 320 * s)], fill=(90, 60, 40), width=max(2, int(6 * s)))


def palm(d, x, y, s, t, col=(60, 130, 70), trunk=(130, 96, 60)):
    top = (x + 40 * s, y - 520 * s)
    d.line([(x, y), (x + 20 * s, y - 260 * s), top], fill=trunk, width=max(3, int(30 * s)), joint="curve")
    for k in range(7):
        a = -150 + k * 50 + math.sin(t * 1.5 + k) * 4
        end = (top[0] + 220 * s * math.cos(math.radians(a)), top[1] + 220 * s * math.sin(math.radians(a)) + 60 * s)
        mid = (top[0] + 120 * s * math.cos(math.radians(a)), top[1] + 120 * s * math.sin(math.radians(a)) - 10 * s)
        d.line([top, mid, end], fill=col, width=max(3, int(34 * s)), joint="curve")


def cannon(d, x, y, s, face=1):
    d.ellipse([x - 70 * s, y - 70 * s, x + 30 * s, y + 30 * s], fill=(90, 60, 40), outline=(50, 34, 24), width=8)
    d.polygon([(x - 90 * s * face, y - 50 * s), (x + 170 * s * face, y - 80 * s), (x + 170 * s * face, y - 40 * s),
               (x - 90 * s * face, y - 10 * s)], fill=(50, 50, 56))
    d.ellipse([x + (150 if face > 0 else -190) * s, y - 86 * s, x + (190 if face > 0 else -150) * s, y - 34 * s],
              fill=(30, 30, 34))


def smoke(frame: Image.Image, x, y, p, s=1.0):
    """Cannon blast at p seconds after firing: flash, then expanding smoke."""
    if p < 0 or p > 2.5:
        return
    lay = Image.new("RGBA", frame.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(lay)
    if p < 0.15:
        r = 90 * s
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 230, 140, 230))
    for k in range(6):
        r = (40 + 140 * min(1, p / 1.2)) * s * (0.7 + 0.1 * k)
        cx, cy = x + (k - 2.5) * 40 * s + p * 40 * s, y - p * 60 * s - k * 12 * s
        a = int(200 * max(0, 1 - p / 2.5))
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(220, 220, 220, a))
    frame.alpha_composite(lay)


def throne(d, x, y, s):
    d.rectangle([x - 110 * s, y - 360 * s, x + 110 * s, y - 120 * s], fill=(200, 150, 50))
    d.chord([x - 130 * s, y - 470 * s, x + 130 * s, y - 250 * s], 180, 360, fill=(220, 170, 60))
    d.rectangle([x - 130 * s, y - 140 * s, x + 130 * s, y - 80 * s], fill=(170, 30, 50))
    d.rectangle([x - 120 * s, y - 80 * s, x - 90 * s, y], fill=(160, 110, 40))
    d.rectangle([x + 90 * s, y - 80 * s, x + 120 * s, y], fill=(160, 110, 40))


def tint_image(im: Image.Image, tint) -> Image.Image:
    if not tint:
        return im
    rgb = ImageChops.multiply(im.convert("RGB"), Image.new("RGB", im.size, tint))
    rgb.putalpha(im.getchannel("A"))
    return rgb
