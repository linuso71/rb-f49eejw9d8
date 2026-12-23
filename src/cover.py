"""Clickbait cover (thumbnail) for every video, drawn in code.

Layout (1080x1920, key content kept inside the Instagram 3:4 grid crop, y 240..1680):
  top      badge pill + huge outlined text, one *highlighted* word in a yellow box
  middle   a tilted snapshot of the video's busiest frame with a hand-drawn red circle
  bottom   a shocked code-drawn character (white sticker outline) + a fat red arrow to the circle
  behind   the video blurred and darkened, sun rays in the theme colour, vignette

script["cover"] (all optional):
  {"text": "Khargosh *haara* nahi tha!", "badge": "UNKAHA SACH", "look": {...people.py look...},
   "snap_t": 12.0, "bg_t": 20.0, "mark": "?!", "side": "left"}
"""
from __future__ import annotations

import json
import math
import re
import subprocess
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

from . import config, people

W, H = 1080, 1920
YELLOW, RED, WHITE, BLACK = (255, 214, 0), (235, 30, 36), (255, 255, 255), (0, 0, 0)
DEVANAGARI = re.compile(r"[ऀ-ॿ]")
FONT_DIR = config.FONTS


def _font(text: str, size: int):
    from PIL import ImageFont
    name = "Mukta-ExtraBold.ttf" if DEVANAGARI.search(text) else "Anton-Regular.ttf"
    return ImageFont.truetype(str(Path(FONT_DIR) / name), size)


def _duration(video: Path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(video)],
                         capture_output=True, text=True).stdout
    try:
        return float(json.loads(out)["format"]["duration"])
    except Exception:
        return 30.0


def _grab(video: Path, t: float) -> Image.Image | None:
    p = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, t):.2f}", "-i", str(video), "-frames:v", "1",
                        "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True)
    if p.returncode or not p.stdout:
        return None
    from io import BytesIO
    return Image.open(BytesIO(p.stdout)).convert("RGB").resize((W, H))


def _busy(im: Image.Image) -> float:
    a = np.asarray(im.convert("L").resize((108, 192)), dtype=np.float32)
    return float(np.abs(np.diff(a, axis=0)).mean() + np.abs(np.diff(a, axis=1)).mean() + a.std() * 0.3)


def _hotspot(im: Image.Image, focus_y: float | None = None) -> tuple[float, float]:
    """Centre (0..1) of the most detailed area of the snapshot: where the red circle goes.
    focus_y (0..1) pulls it toward a band, e.g. the ground line where the characters stand."""
    a = np.asarray(im.convert("L").resize((60, 60)), dtype=np.float32)
    e = np.abs(np.diff(a, axis=0))[:, :-1] + np.abs(np.diff(a, axis=1))[:-1, :]
    best, pos = -1.0, (0.5, 0.5)
    for y in range(8, 44, 2):
        for x in range(8, 44, 2):
            v = e[y:y + 14, x:x + 14].mean() - 0.002 * ((x - 22) ** 2 + (y - 22) ** 2)   # prefer central
            if focus_y is not None:
                v -= 0.03 * ((y + 7) / 59 - focus_y) ** 2 * 3600 / 59
            if v > best:
                best, pos = v, ((x + 7) / 59, (y + 7) / 59)
    return pos


def _background(frame: Image.Image | None, accent) -> Image.Image:
    if frame is None:
        bg = Image.new("RGB", (W, H), tuple(int(c * 0.35) for c in accent))
    else:
        bg = frame.filter(ImageFilter.GaussianBlur(26))
        bg = Image.blend(bg, Image.new("RGB", (W, H), (10, 10, 20)), 0.45)
    rays = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(rays)
    cx, cy = W / 2, 1000
    for k in range(18):
        a0, a1 = k * 20, k * 20 + 9
        pts = [(cx, cy)] + [(cx + 2400 * math.cos(math.radians(a)), cy + 2400 * math.sin(math.radians(a)))
                            for a in (a0, a1)]
        d.polygon(pts, fill=46)
    bg = Image.composite(Image.new("RGB", (W, H), accent), bg, rays)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    r = np.sqrt(((xx - W / 2) / (W * 0.75)) ** 2 + ((yy - 1000) / (H * 0.6)) ** 2)
    v = np.clip(1.15 - r * 0.75, 0.35, 1.0)[..., None]
    return Image.fromarray((np.asarray(bg, dtype=np.float32) * v).astype(np.uint8))


def _sticker(im: Image.Image, border: int = 12) -> Image.Image:
    """White outline around an RGBA cut-out, like a die-cut sticker."""
    a = im.getchannel("A").point(lambda v: 255 if v > 40 else 0)
    big = a.filter(ImageFilter.MaxFilter(border * 2 + 1))
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    out.paste(WHITE + (255,), (0, 0), big)
    sh = Image.new("RGBA", im.size, (0, 0, 0, 0))
    sh.paste((0, 0, 0, 150), (0, 0), big.filter(ImageFilter.GaussianBlur(14)))
    res = Image.new("RGBA", im.size, (0, 0, 0, 0))
    res.alpha_composite(sh, (0, 0))
    res.alpha_composite(out)
    res.alpha_composite(im)
    return res


CROP = {"story": (40, 330, 1040, 1520), "tech": (40, 250, 1040, 1300), "podcast": (40, 250, 1040, 990)}   # below the top label, above captions
FOCUS = {"story": (1420 - 330) / (1520 - 330) - 0.05}                       # world style: feet line GY=1420


def _snapshot(frame: Image.Image, angle: float, kind: str, point=None) -> tuple[Image.Image, tuple[float, float]]:
    box = CROP.get(kind, CROP["tech"])
    crop = frame.crop(box)
    crop = crop.resize((640, int(640 * crop.height / crop.width)))
    if point:
        hx, hy = (point[0] - box[0]) / (box[2] - box[0]), (point[1] - box[1]) / (box[3] - box[1])
    else:
        hx, hy = _hotspot(crop, FOCUS.get(kind))
    b = 14
    card = Image.new("RGBA", (crop.width + 2 * b, crop.height + 2 * b), WHITE + (255,))
    card.paste(crop, (b, b))
    hot = (b + hx * crop.width, b + hy * crop.height)
    pad = 60
    canvas = Image.new("RGBA", (card.width + 2 * pad, card.height + 2 * pad), (0, 0, 0, 0))
    canvas.paste(card, (pad, pad))
    hot = (hot[0] + pad, hot[1] + pad)
    sh = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sh.paste((0, 0, 0, 170), (0, 0), canvas.getchannel("A").filter(ImageFilter.GaussianBlur(16)))
    full = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    full.alpha_composite(sh, (10, 16))
    full.alpha_composite(canvas)
    rot = full.rotate(angle, resample=Image.BICUBIC, expand=False)
    cx, cy = rot.width / 2, rot.height / 2
    a = math.radians(-angle)   # PIL rotates counter-clockwise for positive angles
    dx, dy = hot[0] - cx, hot[1] - cy
    hot = (cx + dx * math.cos(a) - dy * math.sin(a), cy + dx * math.sin(a) + dy * math.cos(a))
    return rot, hot


def _red_circle(d: ImageDraw.ImageDraw, x: float, y: float, rx: float, ry: float):
    for k, (w, col) in enumerate(((22, WHITE), (13, RED))):
        pts = []
        for i in range(0, 380, 6):   # a bit more than a full turn, wobbly: hand drawn
            a = math.radians(i - 30)
            wob = 1 + 0.05 * math.sin(i * 0.05) + i / 380 * 0.08
            pts.append((x + rx * wob * math.cos(a), y + ry * wob * math.sin(a)))
        d.line(pts, fill=col, width=w, joint="curve")


def _arrow(d: ImageDraw.ImageDraw, p0, p1, bend: float):
    mx, my = (p0[0] + p1[0]) / 2, (p0[1] + p1[1]) / 2
    nx, ny = -(p1[1] - p0[1]), p1[0] - p0[0]
    ln = math.hypot(nx, ny) or 1
    c = (mx + nx / ln * bend, my + ny / ln * bend)
    pts = [((1 - s) ** 2 * p0[0] + 2 * (1 - s) * s * c[0] + s ** 2 * p1[0],
            (1 - s) ** 2 * p0[1] + 2 * (1 - s) * s * c[1] + s ** 2 * p1[1]) for s in np.linspace(0, 0.86, 30)]
    tip = p1
    bx, by = pts[-1]
    ang = math.atan2(tip[1] - by, tip[0] - bx)
    head = [tip, (tip[0] - 95 * math.cos(ang - 0.55), tip[1] - 95 * math.sin(ang - 0.55)),
            (tip[0] - 95 * math.cos(ang + 0.55), tip[1] - 95 * math.sin(ang + 0.55))]
    fine = [((1 - s) ** 2 * p0[0] + 2 * (1 - s) * s * c[0] + s ** 2 * p1[0],
             (1 - s) ** 2 * p0[1] + 2 * (1 - s) * s * c[1] + s ** 2 * p1[1]) for s in np.linspace(0, 0.86, 200)]
    for w, col, grow in ((52, WHITE, 12), (34, RED, 0)):
        r = w / 2
        for x, y in fine:
            d.ellipse([x - r, y - r, x + r, y + r], fill=col)
        hc = (sum(p[0] for p in head) / 3, sum(p[1] for p in head) / 3)
        hh = [(hc[0] + (px - hc[0]) * (1 + grow / 50), hc[1] + (py - hc[1]) * (1 + grow / 50)) for px, py in head]
        d.polygon(hh, fill=col)


def _parse(text: str) -> tuple[list[str], set[int]]:
    words, hl = [], set()
    for i, w in enumerate(text.split()):
        if w.startswith("*") or w.endswith("*") or "*" in w:
            hl.add(i)
        words.append(w.replace("*", ""))
    if not hl and words:
        num = [i for i, w in enumerate(words) if re.search(r"\d", w)]
        hl = {num[0] if num else max(range(len(words)), key=lambda i: len(words[i]))}
    return words, hl


def _title(canvas: Image.Image, text: str, top: int, max_w: int = 980, max_h: int = 520) -> int:
    words, hl = _parse(text)
    upper = not DEVANAGARI.search(text)
    if upper:
        words = [w.upper() for w in words]
    size = 230
    while size > 70:
        f = _font(text, size)
        sp = f.getlength(" ")
        lines, cur = [], []
        for i, w in enumerate(words):
            trial = cur + [i]
            if cur and sum(f.getlength(words[j]) for j in trial) + sp * len(cur) + 40 * len(hl & set(trial)) > max_w:
                lines.append(cur)
                cur = [i]
            else:
                cur = trial
        lines.append(cur)
        lh = int(size * (1.0 if upper else 1.22))
        if len(lines) <= 3 and lh * len(lines) <= max_h:
            break
        size -= 8
    layer = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    stroke = max(6, size // 16)
    for li, line in enumerate(lines):
        widths = [f.getlength(words[j]) + (40 if j in hl else 0) for j in line]
        x = (W - (sum(widths) + sp * (len(line) - 1))) / 2
        y = top + li * lh
        for j, wd in zip(line, widths):
            if j in hl:
                bb = d.textbbox((x + 20, y), words[j], font=f)
                box = [bb[0] - 20, bb[1] - 14, bb[2] + 20, bb[3] + 14]
                d.rounded_rectangle([box[0] + 8, box[1] + 10, box[2] + 8, box[3] + 10], radius=16, fill=BLACK)
                d.rounded_rectangle(box, radius=16, fill=YELLOW, outline=BLACK, width=6)
                d.text((x + 20, y), words[j], font=f, fill=BLACK)
            else:
                d.text((x, y), words[j], font=f, fill=WHITE, stroke_width=stroke, stroke_fill=BLACK)
            x += wd + sp
    lay = layer.rotate(2.0, resample=Image.BICUBIC, center=(W / 2, top + lh * len(lines) / 2))
    sh = Image.new("RGBA", canvas.size, (0, 0, 0, 0))
    sh.paste((0, 0, 0, 200), (0, 0), lay.getchannel("A").filter(ImageFilter.GaussianBlur(14)))
    canvas.alpha_composite(sh, (0, 14))
    canvas.alpha_composite(lay)
    return top + lh * len(lines)


def _badge(canvas: Image.Image, text: str, y: int):
    f = _font(text, 54)
    d = ImageDraw.Draw(canvas)
    w = f.getlength(text) + 70
    x0 = (W - w) / 2
    d.rounded_rectangle([x0 + 6, y + 8, x0 + w + 6, y + 92], radius=18, fill=BLACK)
    d.rounded_rectangle([x0, y, x0 + w, y + 84], radius=18, fill=RED, outline=WHITE, width=5)
    d.text((W / 2, y + 42), text, font=f, fill=WHITE, anchor="mm")


DEFAULT_LOOK = {
    "story": {"outfit": "villager", "head": "none", "mood": "shock", "hold": "none", "beard": "none"},
    "podcast": {"outfit": "scholar", "head": "none", "glasses": True, "hold": "none", "beard": "none",
                "color": "#2b6cb0", "color2": "#1a202c", "mood": "shock", "headphones": True},
    "tech": {"outfit": "scholar", "head": "none", "glasses": True, "hold": "none", "beard": "none",
             "color": "#2b6cb0", "color2": "#1a202c", "mood": "shock"},
}


def make_3d(picture: Path, out: Path, spec: dict | None, fallback_text: str = "") -> Path:
    """Cover from a finished 3D picture (render-farm.yml): only the badge and the title go on top, no 2D character."""
    spec = spec or {}
    im = Image.open(picture).convert("RGB").resize((W, H), Image.LANCZOS)
    shade = np.linspace(1, 0, H)[:, None] ** 1.6 * 0.55                 # darker sky behind the title
    im = Image.fromarray((np.asarray(im, dtype=np.float32) * (1 - shade[..., None])).astype(np.uint8)).convert("RGBA")
    y = 230
    if spec.get("badge"):
        _badge(im, spec["badge"], y)
        y += 120
    if text := spec.get("text") or fallback_text:
        _title(im, text, y)
    im.convert("RGB").save(out, quality=93)
    return out


def make(video: Path, out: Path, spec: dict | None, accent=(255, 200, 0), kind: str = "story",
         fallback_text: str = "", seed: int = 0) -> Path:
    spec = dict(spec or {})
    dur = _duration(video)
    # snapshot: the busiest of a few candidate frames (after the hook, before the CTA)
    cands = [spec["snap_t"]] if spec.get("snap_t") is not None else [dur * f for f in (0.3, 0.45, 0.6, 0.75)]
    frames = [(f, t) for t in cands if (f := _grab(video, t)) is not None]
    snap = max(frames, key=lambda ft: _busy(ft[0]))[0] if frames else None
    bgf = _grab(video, spec.get("bg_t", dur * 0.5)) or snap

    canvas = _background(bgf, accent).convert("RGBA")
    left = spec.get("side", "left") == "left"
    y = 230
    if spec.get("badge"):
        _badge(canvas, spec["badge"], y)
        y += 120
    text = spec.get("text") or fallback_text
    bottom = _title(canvas, text, y) if text else y

    d = ImageDraw.Draw(canvas)
    hot = None
    if snap is not None:
        card, h = _snapshot(snap, -5 if left else 5, kind, spec.get("circle"))
        cx = W - card.width + 70 if left else -70
        cy = max(bottom + 10, 700)
        canvas.alpha_composite(card, (int(cx), int(cy)))
        hot = (cx + h[0], cy + h[1])

    look = dict(DEFAULT_LOOK.get(kind, DEFAULT_LOOK["story"]))
    look.update(spec.get("look") or {})
    look["mood"] = "shock"
    person = people.draw_person(people.resolve_look(look), "shock", 0.31, 0.0)
    if not left:
        person = person.transpose(Image.FLIP_LEFT_RIGHT)
    person = person.crop(person.getbbox() or (0, 0, person.width, person.height))
    sc = 1500 / person.height                    # big: the face sells it; legs run off the bottom edge
    person = person.resize((int(person.width * sc), int(person.height * sc)), Image.LANCZOS)
    person = _sticker(person, 14)
    px = -30 if left else W - person.width + 30
    py = 1010
    canvas.alpha_composite(person, (px, py))

    d = ImageDraw.Draw(canvas)
    if hot is not None:
        _red_circle(d, hot[0], hot[1], 120, 95)
        out_x = 1 if left else -1                                      # away from the character
        for ang in (60, 35, 90, 10, -20, -45):                         # below-outside first, then sideways, up
            a = math.radians(ang)
            start = (hot[0] + out_x * 400 * math.cos(a), hot[1] + 400 * math.sin(a))
            if 90 < start[0] < W - 90 and 760 < start[1] < 1700:
                break
        else:
            start = (min(max(start[0], 90), W - 90), min(max(start[1], 760), 1700))
        vx, vy = start[0] - hot[0], start[1] - hot[1]
        ln = math.hypot(vx, vy) or 1
        end = (hot[0] + vx / ln * 135, hot[1] + vy / ln * 115)         # stop at the circle's rim
        _arrow(d, start, end, 60 * out_x)

    mark = spec.get("mark", "?!")
    if mark:
        f = _font(mark, 210)
        mx = px + person.width * (0.85 if left else 0.15)
        my = py - 40
        d.text((mx, my), mark, font=f, fill=RED, stroke_width=10, stroke_fill=WHITE, anchor="mm")

    canvas.convert("RGB").save(out, quality=92)
    return out
