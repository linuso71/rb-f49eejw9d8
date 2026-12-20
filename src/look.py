"""Finishing pass for the animated world (src/world.py): depth, light, shadow, texture and glow.

Baked once per scene (cached with the scenery):
  depth()     far hills fade into the sky haze and go soft, the near foreground goes out of focus,
              every layer gets a faint paper grain so flat colours look painted, hill tops catch the light.
  overlay()   sun rays (outdoors) or window light beams (indoors), a colour grade for the time of day
              and a vignette.
Per frame:
  shade()     characters get a dark outline, a rim of light on the sun side and a shaded far side.
  shadow()    a soft shadow cast on the ground, long at sunset, short indoors.
  dust()      specks floating in the light beams indoors.
  bloom()     lamps, fire, moon and windows glow at night, at sunset and indoors.
  drift()     a tiny hand-held sway for the camera.
"""
from __future__ import annotations

import math
import random
from functools import lru_cache

import numpy as np
from PIL import Image, ImageChops, ImageDraw, ImageFilter

W, H = 1080, 1920

# where the light comes from, per time of day (screen x of the sun, warmth, how long shadows are)
LIGHT = {
    "day":    {"sun": (830, 420), "rim": (255, 244, 210), "rim_a": 0.55, "len": 0.32, "shadow_a": 70,
               "grade": ((255, 236, 200), 0.06, (40, 70, 120), 0.05), "rays": (255, 246, 214, 46)},
    "sunset": {"sun": (640, 910), "rim": (255, 186, 120), "rim_a": 0.75, "len": 0.7, "shadow_a": 80,
               "grade": ((255, 170, 110), 0.12, (70, 40, 100), 0.12), "rays": (255, 196, 140, 60)},
    "night":  {"sun": (780, 470), "rim": (180, 200, 255), "rim_a": 0.45, "len": 0.14, "shadow_a": 60,
               "grade": ((90, 110, 190), 0.10, (10, 14, 40), 0.22), "rays": (200, 214, 255, 22)},
}
INDOOR_LIGHT = {"day": (255, 238, 196, 24), "sunset": (255, 196, 140, 34), "night": (255, 214, 140, 16)}


def _noise(w: int, h: int, seed: int, amp: float) -> np.ndarray:
    """Soft paper grain: fine noise plus a few larger blotches, around 1.0."""
    rnd = np.random.default_rng(seed)
    fine = rnd.normal(0, 1, (h, w)).astype(np.float32)
    sw, sh = max(2, w // 40), max(2, h // 40)
    big = Image.fromarray(((rnd.normal(0, 1, (sh, sw)) * 40) + 128).clip(0, 255).astype(np.uint8))
    big = np.asarray(big.resize((w, h), Image.BICUBIC), np.float32) / 128 - 1
    return 1 + amp * (fine * 0.6 + big * 0.9)


def _grain(im: Image.Image, seed: int, amp: float = 0.035) -> Image.Image:
    a = np.asarray(im).astype(np.float32)
    n = _noise(im.width, im.height, seed, amp)[..., None]
    a[..., :3] = (a[..., :3] * n).clip(0, 255)
    return Image.fromarray(a.astype(np.uint8), im.mode)


def _rim_top(im: Image.Image, col, alpha: float, px: int = 5) -> Image.Image:
    """Light the top edge of a hill silhouette (sunlit crest)."""
    a = im.getchannel("A")
    shifted = ImageChops.offset(a, 0, px)
    edge = ImageChops.subtract(a, shifted).filter(ImageFilter.GaussianBlur(2))
    edge = edge.point(lambda v: int(v * alpha))
    lit = Image.new("RGBA", im.size, tuple(col) + (0,))
    lit.putalpha(edge)
    out = im.copy()
    out.alpha_composite(lit)
    return out


def _muted(im: Image.Image, time: str) -> Image.Image:
    """Storybook look: softer colours, a little darker and cooler."""
    from PIL import ImageEnhance
    a = im.getchannel("A")
    rgb = ImageEnhance.Color(im.convert("RGB")).enhance(0.72)
    rgb = ImageEnhance.Brightness(rgb).enhance(0.9 if time == "day" else 0.85)
    out = rgb.convert("RGBA")
    out.putalpha(a)
    return out


def depth(sky: Image.Image, layers: list, place: str, time: str, indoor: bool, seed: int = 0, tone: str = ""):
    """Bake atmosphere and texture into the scenery layers. Same inputs and outputs as world.scenery().
    tone="moody": the muted storybook look (softer colours, darker grass, heavier vignette)."""
    if tone == "moody":
        sky = _muted(sky, time)
        layers = [(_muted(im, time), y, f) for im, y, f in layers]
    L = LIGHT.get(time, LIGHT["day"])
    sky = _grain(sky, seed + 1, 0.02)
    haze = sky.getpixel((W // 2, 1000))[:3]
    out = []
    back = layers[:-2]
    for i, (im, y0, f) in enumerate(back):
        if not indoor:
            far = 1 - i / max(1, len(back))            # 1 for the farthest hill
            k = 0.10 + 0.32 * far                      # fade into the sky haze
            col = Image.new("RGBA", im.size, haze + (255,))
            col.putalpha(im.getchannel("A"))
            im = Image.blend(im, col, k)
            im = _rim_top(im, L["rim"], (0.35 + 0.3 * far) * (0.4 if time == "night" else 1.0))
            im = im.filter(ImageFilter.GaussianBlur(1.0 + 2.4 * far))
        else:                                          # the back wall sits a little soft and darker
            if f < 0.5:
                im = im.filter(ImageFilter.GaussianBlur(1.6))
                dark = Image.new("RGBA", im.size, (20, 14, 10, 0))
                dark.putalpha(im.getchannel("A").point(lambda v: v * 22 // 255))
                im = im.copy()
                im.alpha_composite(dark)
        out.append((_grain(im, seed + 10 + i, 0.025), y0, f))
    g, gy, gf = layers[-2]
    g = _grain(g, seed + 30, 0.04)
    # the ground darkens a little toward the viewer, which pushes the floor back
    shade = Image.new("RGBA", g.size, (0, 0, 0, 0))
    sh = np.zeros((g.height, 1), np.uint8)
    sh[:, 0] = np.clip(np.linspace(0, 1, g.height) ** 1.6 * 60, 0, 255).astype(np.uint8)
    shade.putalpha(Image.fromarray(sh).resize(g.size))
    g = g.copy()
    g.alpha_composite(shade)
    out.append((g, gy, gf))
    fg, fy, ff = layers[-1]
    fg = fg.filter(ImageFilter.GaussianBlur(7))      # out of focus, close to the lens
    out.append((fg, fy, ff))
    return sky, out


@lru_cache(maxsize=12)
def overlay(place: str, time: str, indoor: bool, backdrop: bool = False, tone: str = "") -> tuple[Image.Image, Image.Image]:
    """(light, finish). light: rays/beams drawn over the scene before cards; finish: grade + vignette at the end."""
    L = LIGHT.get(time, LIGHT["day"])
    light = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(light)
    if indoor:
        col = INDOOR_LIGHT.get(time, INDOOR_LIGHT["day"])
        for x0, w in ((-120, 150), (130, 110), (420, 170), (760, 90)):   # slanted window beams
            d.polygon([(x0 + 260, 180), (x0 + 260 + w, 180), (x0 + w + 40, 1500), (x0 - 80, 1500)], fill=col)
        light = light.filter(ImageFilter.GaussianBlur(26))
        fade = np.clip((1480 - np.arange(H, dtype=np.float32)) / 420, 0, 1)[:, None]   # beams thin out on the floor
        light.putalpha(Image.fromarray((np.asarray(light.getchannel("A"), np.float32) * fade).astype(np.uint8)))
    elif not backdrop:
        sx, sy = L["sun"]
        col = L["rays"]
        rnd = random.Random(5)
        for k in range(9):
            a = math.radians(rnd.uniform(25, 155))
            w = math.radians(rnd.uniform(2.5, 6))
            r = 2400
            pts = [(sx, sy), (sx + r * math.cos(a - w), sy + r * math.sin(a - w)),
                   (sx + r * math.cos(a + w), sy + r * math.sin(a + w))]
            d.polygon(pts, fill=col[:3] + (int(col[3] * rnd.uniform(0.5, 1.0)),))
        light = light.filter(ImageFilter.GaussianBlur(30))
        # rays fade before they reach the ground and the captions
        fade = np.ones((H, 1), np.float32)
        fade[:, 0] = np.clip((1400 - np.arange(H)) / 500, 0, 1)
        a = np.asarray(light.getchannel("A"), np.float32) * fade
        light.putalpha(Image.fromarray(a.astype(np.uint8)))
    # finish: warm/cool split grade + vignette
    top, ka, bot, kb = L["grade"]
    if indoor and time == "day":
        top, ka = (255, 226, 180), 0.07
    fin = np.zeros((H, W, 4), np.float32)
    ys = np.linspace(0, 1, H)[:, None]
    for c in range(3):
        fin[..., c] = top[c] * (1 - ys) + bot[c] * ys
    fin[..., 3] = (ka * (1 - ys) + kb * ys) * 255
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    v = np.sqrt(((xx - W / 2) / (W * 0.62)) ** 2 + ((yy - H * 0.48) / (H * 0.6)) ** 2)
    vig = np.clip((v - 0.62) / 0.6, 0, 1) ** 1.5 * (0.6 if tone == "moody" else 0.42) * 255
    if tone == "moody":     # a cool wash also tones down the characters' bright clothes a little
        fin[..., 0] = fin[..., 0] * 0.5 + 40 * 0.5
        fin[..., 1] = fin[..., 1] * 0.5 + 52 * 0.5
        fin[..., 2] = fin[..., 2] * 0.5 + 70 * 0.5
        fin[..., 3] = np.maximum(fin[..., 3], 0.13 * 255)
    # vignette darkens: blend toward black where it's stronger than the grade
    a_g = fin[..., 3] / 255
    a_v = vig / 255
    a = a_g + a_v * (1 - a_g)
    for c in range(3):
        fin[..., c] = np.where(a > 0, (fin[..., c] * a_g * (1 - a_v)) / np.maximum(a, 1e-4), 0)
    fin[..., 3] = a * 255
    finish = Image.fromarray(fin.clip(0, 255).astype(np.uint8), "RGBA")
    return light, finish


_RING = [0] + [min(200, v * 8) for v in range(1, 256)]
_SOLID = [0 if v < 120 else v for v in range(256)]


@lru_cache(maxsize=64)
def _side(w: int, h: int, face_light: int, indoor: bool) -> Image.Image:
    g = np.linspace(0, 1, w, dtype=np.float32)
    if face_light > 0:
        g = g[::-1]
    g = (np.clip(g - 0.35, 0, 1) / 0.65) ** 1.2 * (70 if not indoor else 55)
    return Image.fromarray(np.repeat(g[None, :], h, 0).astype(np.uint8))


def shade(spr: Image.Image, time: str, face_light: int, indoor: bool) -> Image.Image:
    """Outline, rim light toward the light and a shaded far side. face_light: +1 light from the right, -1 left."""
    L = LIGHT.get(time, LIGHT["day"])
    a = spr.getchannel("A")
    pad = 4
    big = Image.new("RGBA", (spr.width + pad * 2, spr.height + pad * 2), (0, 0, 0, 0))
    ab = Image.new("L", big.size, 0)
    ab.paste(a.point(_SOLID), (pad, pad))       # the body only, not its faint ground shadow
    # outline: a thin dark ring around the silhouette
    ring = ab.filter(ImageFilter.BoxBlur(2)).point(_RING)
    ol = Image.new("RGBA", big.size, (26, 20, 24, 0))
    ol.putalpha(ring)
    big.alpha_composite(ol)
    big.alpha_composite(spr, (pad, pad))
    # shaded far side: a soft horizontal gradient darkening, only inside the figure
    sh = ImageChops.multiply(_side(big.width, big.height, face_light, indoor), ab)
    dk = Image.new("RGBA", big.size, (16, 10, 30, 0))
    dk.putalpha(sh)
    big.alpha_composite(dk)
    # rim light: the edge on the light side
    shifted = ImageChops.offset(ab, -6 * face_light, 3)
    rim = ImageChops.subtract(ab, shifted).filter(ImageFilter.GaussianBlur(1.2))
    rim = rim.point(lambda v: int(v * L["rim_a"]))
    lit = Image.new("RGBA", big.size, L["rim"] + (0,))
    lit.putalpha(rim)
    big.alpha_composite(lit)
    return big


def shadow(frame: Image.Image, spr: Image.Image, x: float, feet_y: float, time: str, indoor: bool, cx_sun: float):
    """A soft shadow on the ground, falling away from the light."""
    L = LIGHT.get(time, LIGHT["day"])
    ln = 0.14 if indoor else L["len"]
    a = spr.getchannel("A").point(_SOLID)
    box = a.getbbox()
    if not box:
        return
    feet_y = feet_y - (spr.height - box[3])             # the lowest solid pixel (the feet), not the canvas edge
    a = a.crop((0, box[1], spr.width, box[3]))
    sh_h = max(4, int(a.height * ln))
    a = a.resize((spr.width, sh_h), Image.BILINEAR).transpose(Image.FLIP_TOP_BOTTOM)
    away = -1 if x < cx_sun else 1                      # away from the sun
    if indoor:
        away = 1
    k = 1.2 * away                                      # horizontal lean of the shadow per pixel of its length
    pad = int(abs(k) * sh_h) + 20
    a2 = Image.new("L", (spr.width + pad * 2, sh_h), 0)
    a2.paste(a, (pad, 0))
    a2 = a2.transform(a2.size, Image.AFFINE, (1, -k, 0, 0, 1, 0), Image.BILINEAR)
    a2 = a2.filter(ImageFilter.GaussianBlur(5 if not indoor else 7))
    a2 = a2.point(lambda v: v * L["shadow_a"] // 255)
    s = Image.new("RGBA", a2.size, (10, 8, 24, 0))
    s.putalpha(a2)
    frame.alpha_composite(s, (int(x - a2.width / 2), int(feet_y - 8)))


def dust(frame: Image.Image, t: float, seed: int, time: str):
    """Specks of dust floating in the light beams indoors."""
    if time == "night":
        return
    rnd = random.Random(seed)
    d = ImageDraw.Draw(frame)
    for _ in range(34):
        bx, by = rnd.uniform(0, W), rnd.uniform(250, 1350)
        sp = rnd.uniform(6, 16)
        x = (bx + math.sin(t * 0.6 + by) * 22 + t * sp) % W
        y = (by - t * sp * 0.6 + math.cos(t * 0.8 + bx) * 14) % 1200 + 200
        r = rnd.uniform(1.5, 3.2)
        al = int(110 + 80 * math.sin(t * 2 + bx))
        d.ellipse([x - r, y - r, x + r, y + r], fill=(255, 246, 220, max(0, al)))


def bloom(rgb: Image.Image, strength: float = 0.8, thresh: int = 200) -> Image.Image:
    """Bright things glow: lamps, fire, the moon, windows. RGB in, RGB out; worked out at 1/6 size."""
    small = rgb.reduce(6)
    lum = small.convert("L").point(lambda v: 0 if v < thresh else min(255, (v - thresh) * 255 // max(1, 255 - thresh)))
    bright = Image.composite(small, Image.new("RGB", small.size), lum)
    bright = bright.filter(ImageFilter.GaussianBlur(5))
    if strength != 1:
        bright = bright.point(lambda v: int(v * strength))
    up = bright.resize(rgb.size, Image.BILINEAR)
    return ImageChops.add(rgb, up)


def drift(t: float, seed: int) -> tuple[float, float]:
    """A tiny hand-held camera sway, in pixels."""
    p = seed * 0.37
    return (5 * math.sin(t * 0.73 + p) + 2.5 * math.sin(t * 1.9 + p * 2),
            4 * math.sin(t * 0.91 + p + 1) + 2 * math.sin(t * 2.3 + p))
