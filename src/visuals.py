"""Images for each scene (article / Pexels / AI), the hook card and the persistent overlay."""
from __future__ import annotations

import hashlib
import io
import math
import random
import re
import time
import urllib.parse
from datetime import datetime
from pathlib import Path

import httpx
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from . import config

W, H = config.W, config.H
ZOOM = 1.12                       # plates are this much bigger than the frame → room for Ken Burns
PW, PH = int(W * ZOOM), int(H * ZOOM)
WHITE = (255, 255, 255)
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) reels-bot/0.1"}

# (top colour, bottom colour, glow colours, accent)
THEMES = [
    ((8, 10, 32), (38, 12, 70), [(120, 60, 255), (0, 190, 255)], (255, 214, 10)),
    ((2, 18, 24), (4, 52, 60), [(0, 230, 180), (40, 120, 255)], (255, 214, 10)),
    ((22, 6, 18), (60, 10, 40), [(255, 60, 120), (255, 150, 40)], (0, 229, 255)),
    ((6, 8, 14), (24, 30, 48), [(70, 110, 255), (180, 80, 255)], (57, 255, 136)),
]


def pick_theme(seed: str):
    return random.Random(seed).choice(THEMES)


def font(path: Path, size: int) -> ImageFont.FreeTypeFont:
    return ImageFont.truetype(str(path), size)


def display_font() -> Path:
    return config.FONT_HINDI if config.LANG == "hi" else config.FONT_DISPLAY


# ---- image sources ---------------------------------------------------------------

def _load(data: bytes, min_side: int = 500) -> Image.Image | None:
    try:
        img = ImageOps.exif_transpose(Image.open(io.BytesIO(data))).convert("RGB")
        return img if min(img.size) >= min_side else None
    except Exception:
        return None


def article_image(url: str) -> Image.Image | None:
    if not url:
        return None
    try:
        r = httpx.get(url, headers=UA, timeout=30, follow_redirects=True)
        r.raise_for_status()
        return _load(r.content)
    except Exception as e:
        print(f"  ! article image: {e}")
        return None


def pexels_photo(query: str, used: set[int]) -> Image.Image | None:
    if not config.PEXELS_API_KEY:
        return None
    try:
        r = httpx.get(
            "https://api.pexels.com/v1/search",
            params={"query": query, "orientation": "portrait", "per_page": 15},
            headers={"Authorization": config.PEXELS_API_KEY}, timeout=20,
        )
        r.raise_for_status()
        for p in r.json().get("photos", []):
            if p["id"] in used:
                continue
            used.add(p["id"])
            img = httpx.get(p["src"]["large2x"], timeout=30, follow_redirects=True)
            img.raise_for_status()
            if (im := _load(img.content)):
                return im
    except Exception as e:
        print(f"  ! pexels '{query}': {e}")
    return None


def _strip_mark(im: Image.Image) -> Image.Image:
    """Free-tier Pollinations stamps a small logo bottom-right; crop the bottom strip away."""
    return im.crop((0, 0, im.width, int(im.height * 0.95)))


USED: set = set()   # cache files used by this render (for the job's re-render bundle)
BACKUP: list = []   # prompts that had to use the lower-quality backup generator (Pollinations)


_CF_DEAD: set = set()   # Cloudflare accounts whose daily allowance is used up in this run


def cloudflare_image(prompt: str, seed: int) -> Image.Image | None:
    """Cloudflare Workers AI (FLUX.1 schnell): ~3 s, free daily allowance per account. Tries each configured
    account in order (primary first for daily runs, the test account first locally). Returns a 1024x1024 image."""
    for n, (acc, tok) in enumerate(config.CF_ACCOUNTS):
        if acc in _CF_DEAD:
            continue
        im = _cf_one(acc, tok, prompt, n + 1)
        if im is not None:
            return im
    return None


def _cf_one(acc: str, tok: str, prompt: str, n: int) -> Image.Image | None:
    url = f"https://api.cloudflare.com/client/v4/accounts/{acc}/ai/run/{config.CF_IMAGE_MODEL}"
    for attempt in range(3):
        try:
            r = httpx.post(url, headers={"Authorization": f"Bearer {tok}"},
                           json={"prompt": prompt[:2000], "steps": 6}, timeout=90)
            if r.status_code == 429:
                print(f"    cloudflare account #{n}: daily allowance used up" +
                      (", trying the next account" if len(config.CF_ACCOUNTS) > n else ""))
                _CF_DEAD.add(acc)
                return None
            r.raise_for_status()
            data = r.json()
            b64 = (data.get("result") or {}).get("image")
            if b64:
                import base64
                return _load(base64.b64decode(b64))
            print(f"  ! cloudflare: unexpected response {str(data)[:200]}")
        except Exception as e:
            print(f"  ! cloudflare attempt {attempt + 1}: {str(e)[:160]}")
            time.sleep(3)
    return None


def ai_image(prompt: str, seed: int, size: tuple[int, int] = (1080, 1920),
             suffix: str = "vertical 9:16, cinematic photo, high detail, no text, no watermark") -> Image.Image | None:
    """AI image, cached by prompt. Cloudflare Workers AI first (fast) if configured, else Pollinations.ai
    (free but 1 image / 45 s per IP without POLLINATIONS_API_KEY, so we wait politely)."""
    full = f"{prompt}, {suffix}"
    key = prompt if size == (1080, 1920) else f"{prompt}|{size}|{suffix}"
    cache = config.OUT / "_cache" / "ai" / (hashlib.sha1(key.encode()).hexdigest()[:16] + ".jpg")
    cache_cf = cache.with_name(cache.stem + "-cf.jpg")  # Cloudflare images carry no watermark
    if cache_cf.exists():
        USED.add(cache_cf)
        return Image.open(cache_cf).convert("RGB")
    if cache.exists():
        USED.add(cache)
        return _strip_mark(Image.open(cache).convert("RGB"))
    im = cloudflare_image(full, seed)
    if im is not None:
        cache.parent.mkdir(parents=True, exist_ok=True)
        im.save(cache_cf, quality=92)
        USED.add(cache_cf)
        return im
    url = "https://image.pollinations.ai/prompt/" + urllib.parse.quote(full)
    params = {"width": size[0], "height": size[1], "seed": seed, "nologo": "true", "model": "flux"}
    headers = dict(UA)
    if config.POLLINATIONS_API_KEY:
        headers["Authorization"] = f"Bearer {config.POLLINATIONS_API_KEY}"
    for attempt in range(7):
        try:
            r = httpx.get(url, params=params, headers=headers, timeout=150, follow_redirects=True)
            if r.status_code >= 500:
                print(f"    image server error {r.status_code}, retrying in 25s…")
                time.sleep(25)
                continue
            if r.status_code in (402, 429):
                m = re.search(r"[Rr]etry after (\d+)", r.text)
                wait = int(m.group(1)) + 2 if m else 46
                print(f"    rate-limited, waiting {wait}s…")
                time.sleep(wait)
                continue
            r.raise_for_status()
            if (im := _load(r.content)):
                cache.parent.mkdir(parents=True, exist_ok=True)
                im.save(cache, quality=92)
                USED.add(cache)
                BACKUP.append(prompt[:60])
                return _strip_mark(im)
        except Exception as e:
            print(f"  ! ai image attempt {attempt + 1}: {str(e)[:120]}")
    return None


def scene_images(scenes: list[dict], article_img_url: str, seed: int, wd: Path,
                 skip: set[int] = frozenset()) -> list[Image.Image | None]:
    """One image per scene, following config.IMAGE_SOURCES order. Cached as wd/image_N.jpg."""
    cached = [wd / f"image_{i}.jpg" for i in range(len(scenes))]
    out: list[Image.Image | None] = [Image.open(p).convert("RGB") if p.exists() else None for p in cached]
    used: set[int] = set()
    for src in config.IMAGE_SOURCES:
        if len(skip) == len(scenes):
            break
        missing = [i for i, im in enumerate(out) if im is None and i not in skip]
        if not missing:
            break
        if src == "article" and 0 in missing:
            out[0] = article_image(article_img_url)
        elif src == "pexels":
            for i in missing:
                out[i] = pexels_photo(scenes[i]["image"], used)
        elif src == "ai":   # 3 at a time (network-bound)
            from concurrent.futures import ThreadPoolExecutor
            with ThreadPoolExecutor(max_workers=3) as ex:
                futs = {i: ex.submit(ai_image, scenes[i]["image_prompt"], seed + i) for i in missing}
                for i, f in futs.items():
                    out[i] = f.result()
                    print(f"    ai image {i + 1}/{len(scenes)}")
        got = sum(im is not None for im in out)
        print(f"  images after '{src}': {got}/{len(scenes) - len(skip)}")
    for im, p in zip(out, cached):
        if im is not None and not p.exists():
            im.save(p, quality=90)
    # never leave a scene bare if some other scene got an image: reuse (Ken Burns differs per scene)
    have = [im for im in out if im is not None]
    if have:
        out = [im if (im is not None or i in skip) else ImageOps.mirror(have[i % len(have)])
               for i, im in enumerate(out)]
    return out


# ---- plates (what the Ken Burns camera moves over) ----------------------------------

def _cover(img: Image.Image, w: int, h: int) -> Image.Image:
    return ImageOps.fit(img, (w, h), Image.LANCZOS, centering=(0.5, 0.4))


def gradient_plate(theme, seed: int) -> Image.Image:
    top, bottom, glows, _ = theme
    rnd = random.Random(seed)
    k = np.linspace(0, 1, PH)[:, None, None]
    arr = (np.array(top) * (1 - k) + np.array(bottom) * k).repeat(PW, axis=1)
    glow = Image.new("RGB", (PW // 4, PH // 4))
    g = ImageDraw.Draw(glow)
    for i in range(3):
        c = glows[i % len(glows)]
        cx, cy, r = rnd.randint(0, PW // 4), rnd.randint(0, PH // 4), rnd.randint(70, 140)
        g.ellipse([cx - r, cy - r, cx + r, cy + r], fill=tuple(int(v * 0.55) for v in c))
    glow = glow.filter(ImageFilter.GaussianBlur(45)).resize((PW, PH), Image.BICUBIC)
    return Image.fromarray(np.clip(arr + np.asarray(glow), 0, 255).astype(np.uint8))


def make_plate(img: Image.Image | None, theme, seed: int, card_y: float = 0.40, max_h: float = 0.42) -> Image.Image:
    """card_y / max_h: centre and max height of the photo card (fractions of the plate), e.g. lower and
    smaller on the hook scene so the hook text has the top half to itself."""
    if img is None:
        return gradient_plate(theme, seed)
    if img.width / img.height <= 0.8:              # portrait → full bleed
        return _cover(img, PW, PH)
    # landscape → blurred fill + sharp rounded card
    bg = _cover(img, PW // 4, PH // 4).filter(ImageFilter.GaussianBlur(10)).resize((PW, PH), Image.BICUBIC)
    bg = Image.blend(bg, Image.new("RGB", bg.size, (0, 0, 0)), 0.45)
    cw = PW - 110
    ch = min(int(cw * img.height / img.width), int(PH * max_h))
    card = _cover(img, cw, ch)
    mask = Image.new("L", (cw, ch), 0)
    ImageDraw.Draw(mask).rounded_rectangle([0, 0, cw - 1, ch - 1], radius=34, fill=255)
    x, y = (PW - cw) // 2, int(PH * card_y) - ch // 2
    shadow = Image.new("L", bg.size, 0)
    shadow.paste(mask, (x, y + 18))
    bg.paste((0, 0, 0), (0, 0), shadow.filter(ImageFilter.GaussianBlur(28)).point(lambda v: v * 0.7))
    bg.paste(card, (x, y), mask)
    return bg


# ---- hook card + overlay -----------------------------------------------------------

def wrap(words: list[str], f: ImageFont.FreeTypeFont, max_w: int) -> list[list[str]]:
    lines, cur = [], []
    for w in words:
        if cur and f.getlength(" ".join(cur + [w])) > max_w:
            lines.append(cur)
            cur = [w]
        else:
            cur.append(w)
    if cur:
        lines.append(cur)
    return lines


def hook_card(text: str, theme, out: Path) -> Path:
    """Huge hook text for the first scene. The punchiest word (a number, else the last word) gets the accent."""
    accent = theme[3]
    words = [w.replace("\u00a0", " ") for w in text.replace("\u00a0", "\u0001").split()]
    words = [w.replace("\u0001", " ") for w in words]
    numeric = [w for w in words if re.search(r"\d", w)]
    hl = numeric[0] if numeric else (words[-1] if words else "")
    fpath = display_font()
    max_w, max_block = 960, 560
    size = 190
    while size > 80:
        f = font(fpath, size)
        lines = wrap(words, f, max_w)
        lh = int(size * (1.05 if config.LANG == "en" else 1.25))
        if lh * len(lines) <= max_block and all(f.getlength(" ".join(l)) <= max_w for l in lines):
            break
        size -= 6
    block_h = lh * len(lines)
    y0 = 760 - block_h // 2

    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)
    space = f.getlength(" ")
    for i, line in enumerate(lines):
        x = (W - f.getlength(" ".join(line))) / 2
        for w in line:
            fill = accent if w == hl else WHITE
            d.text((x, y0 + i * lh), w, font=f, fill=fill, stroke_width=4, stroke_fill=(0, 0, 0))
            x += f.getlength(w) + space
    if config.HOOK_LABEL:
        pf = font(config.FONT_BOLD, 42)
        pw = int(pf.getlength(config.HOOK_LABEL)) + 60
        px, py = (W - pw) // 2, y0 - 105
        d.rounded_rectangle([px, py, px + pw, py + 74], radius=14, fill=(230, 30, 40))
        d.text((W / 2, py + 37), config.HOOK_LABEL, font=pf, fill=WHITE, anchor="mm")
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    shadow.paste((0, 0, 0, 220), (0, 0), layer.getchannel("A"))
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    canvas.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(18)), (0, 12))
    canvas.alpha_composite(layer)
    canvas.save(out)
    return out


def hook_anim(text: str, theme, cy: int = 760, max_block: int = 640):
    """Animated hook: each line on a black strip that wipes in, words punch in one by one, the key word
    (one with *stars*, else a number, else the longest) in a yellow box, landing last. Returns f(t) -> RGBA."""
    raw = [w.replace("\u00a0", " ") for w in text.split()]
    hl = {i for i, w in enumerate(raw) if "*" in w}
    words = [w.replace("*", "") for w in raw]
    if config.LANG == "en":
        words = [w.upper() for w in words]
    if not hl and words:
        num = [i for i, w in enumerate(words) if re.search(r"\d", w)]
        hl = {num[0] if num else max(range(len(words)), key=lambda i: len(words[i]))}
    fpath = display_font()
    lh_k = 1.02 if config.LANG == "en" else 1.3
    size = 170
    while size > 70:
        f = font(fpath, size)
        lines = wrap(words, f, 900)
        lh_try = int(size * lh_k) + 2 * int(size * 0.10)
        fits = len(lines) * lh_try + (len(lines) - 1) * int(size * 0.16) <= max_block
        if len(lines) <= 3 and fits and all(f.getlength(" ".join(l)) <= 900 for l in lines):
            break
        size -= 6
    # map wrapped lines back to word indexes
    idx, k = [], 0
    for line in lines:
        idx.append(list(range(k, k + len(line))))
        k += len(line)
    sp = f.getlength(" ")
    pad_x, pad_y, gap = 30, int(size * 0.10), int(size * 0.16)
    lh = int(size * lh_k) + 2 * pad_y
    block_h = len(lines) * lh + (len(lines) - 1) * gap
    y0 = cy - block_h // 2
    boxes, sprites = [], []
    order = 0
    for li, ws in enumerate(idx):
        widths = [f.getlength(words[i]) for i in ws]
        line_w = sum(widths) + sp * (len(ws) - 1) + 2 * pad_x
        x = (W - line_w) / 2
        y = y0 + li * (lh + gap)
        boxes.append((x, y, x + line_w, y + lh, li * 0.07))
        cx = x + pad_x
        for i, w_ in zip(ws, widths):
            key = i in hl
            im = Image.new("RGBA", (int(w_ + 60), lh + 40), (0, 0, 0, 0))
            d = ImageDraw.Draw(im)
            if key:
                d.rounded_rectangle([6, 14, w_ + 54, lh + 26], radius=14, fill=(255, 214, 0))
            gb = f.getbbox(words[i])            # centre the actual letters in the strip
            d.text((30 - gb[0] + (w_ - (gb[2] - gb[0])) / 2, im.height / 2 - (gb[1] + gb[3]) / 2), words[i], font=f,
                   fill=(12, 12, 14) if key else WHITE)
            start = 0.10 + 0.07 * order if not key else None
            sprites.append([im, cx + w_ / 2, y + lh / 2, start, key])
            cx += w_ + sp
            order += 1
    last = 0.10 + 0.07 * order
    for spr in sprites:
        if spr[4]:
            spr[3] = last + 0.04            # the key word lands last, with a bigger punch
    # each strip wipes in just before its first word (never an empty strip waiting for words)
    per_line, k = [], 0
    for ws in idx:
        per_line.append(min(sprites[k + j][3] for j in range(len(ws))) - 0.05)
        k += len(ws)
    # strip edge follows the words: [(time, right edge)] per line
    edges, k = [], 0
    for li, ws in enumerate(idx):
        ev = sorted((sprites[k + j][3], sprites[k + j][1] + sprites[k + j][0].width / 2 - 30 + pad_x)
                    for j in range(len(ws)))
        edges.append(ev)
        k += len(ws)
    boxes = [(x0, y_, x1, y1, per_line[li]) for li, (x0, y_, x1, y1, _) in enumerate(boxes)]

    def strip_right(li, x0, t):
        r = x0
        for st, edge in edges[li]:
            if t >= st - 0.05:
                p_ = min(1.0, (t - st + 0.05) / 0.12)
                r = r + (edge - r) * (1 - (1 - p_) ** 3)
        return r
    ang = -2.5

    def frame(t: float) -> Image.Image:
        layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        d = ImageDraw.Draw(layer)
        for li, (x0, y_, x1, y1, st) in enumerate(boxes):
            if t < st:
                continue
            d.rectangle([x0, y_, min(x1, strip_right(li, x0, t)), y1], fill=(14, 14, 18, 238))
            d.rectangle([x0, y_, x0 + 10, y1], fill=theme[3] + (255,) if len(theme[3]) == 3 else theme[3])
        for im, cx, cy, st, key in sprites:
            if t < st:
                continue
            p = min(1.0, (t - st) / (0.16 if key else 0.12))
            sc = 1 + (0.45 if key else 0.18) * (1 - p) ** 2
            if key and p >= 1:
                sc = 1 + 0.03 * math.sin((t - st) * 7)        # the key word keeps breathing
            spr = im if abs(sc - 1) < 0.005 else im.resize((int(im.width * sc), int(im.height * sc)), Image.BILINEAR)
            layer.alpha_composite(spr, (int(cx - spr.width / 2), int(cy - spr.height / 2)))
        top, bot = int(y0 - 120), int(y0 + block_h + 120)
        region = layer.crop((0, top, W, bot)).rotate(ang, resample=Image.BICUBIC, center=(W / 2, (bot - top) / 2))
        out = Image.new("RGBA", (W, H), (0, 0, 0, 0))
        sh = Image.new("RGBA", region.size, (0, 0, 0, 0))
        sh.paste((0, 0, 0, 150), (0, 0), region.getchannel("A"))
        out.alpha_composite(sh.filter(ImageFilter.GaussianBlur(12)), (8, top + 14))
        out.alpha_composite(region, (0, top))
        return out

    return frame


def frame_overlay(theme, source: str, label: str, out: Path, light: bool = False) -> Path:
    """Persistent layer: top/bottom shading for legibility, brand pill + date + source, handle."""
    accent = theme[3]
    a = np.zeros((H, 1), dtype=np.float32)
    y = np.arange(H)
    a[:, 0] = np.where(y < 480, 190 * (1 - y / 480) ** 1.5, 0)
    if light:   # drawn worlds: only a soft band behind the captions
        a[:, 0] += np.where(y > 1450, 150 * np.clip((y - 1450) / 200, 0, 1), 0)
    else:
        a[:, 0] += np.where(y > 880, 235 * ((y - 880) / (H - 880)) ** 1.2, 0)
    alpha = Image.fromarray(np.clip(a, 0, 255).astype(np.uint8).repeat(W, axis=1), "L")
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    img.putalpha(alpha)
    d = ImageDraw.Draw(img)
    lf, sf = font(config.FONT_BOLD, 36), font(config.FONT_SEMI, 30)
    label = label.upper()
    lw = int(lf.getlength(label)) + 44
    x, y0 = 60, 150
    d.rounded_rectangle([x, y0, x + lw, y0 + 60], radius=12, fill=accent)
    d.text((x + lw / 2, y0 + 30), label, font=lf, fill=(10, 10, 10), anchor="mm")
    d.text((x + lw + 22, y0 + 30), datetime.now().strftime("%d %b %Y").upper(), font=sf,
           fill=(255, 255, 255, 230), anchor="lm")
    if source:
        src = re.sub(r"\s*\(via Google News\)", "", source)
        d.text((x, y0 + 84), f"Source: {src}", font=sf, fill=(255, 255, 255, 190))
    if config.HANDLE and config.HANDLE != "@yourhandle":
        d.text((W / 2, 1545), config.HANDLE, font=font(config.FONT_SEMI, 34), fill=(255, 255, 255, 200),
               anchor="mm")
    img.save(out)
    return out


# ---- cartoon style: stickers + animated sunburst ------------------------------------

GREEN = config.env("STICKER_BG", "white").lower() == "green"   # green screen keeps white clothes (testing)
_BG = ("on a solid flat bright green chroma key background (#00FF00), no green clothing" if GREEN
       else "isolated on a solid flat pure white background")
STICKER_SUFFIX = ("cute 3D cartoon character, full body, centered, isolated on a solid flat pure white background, "
                  "no gradient, no floor, no shadow, no text") if not GREEN else (
                  f"cute 3D cartoon character, full body, centered, {_BG}, no gradient, no floor, no shadow, no text")


_SEG = None
SEG_URL = "https://github.com/danielgatis/rembg/releases/download/v0.0.0/silueta.onnx"
import threading as _threading
_SEG_LOCK = _threading.Lock()


def ml_mask(img: Image.Image) -> np.ndarray | None:
    """Subject mask (0..1) from the small 'silueta' background-removal model (rembg project, ~43 MB, CPU).
    It recognises the figure itself, so white clothes on a white background survive. None if unavailable."""
    global _SEG
    try:
        import onnxruntime as ort
        path = config.ASSETS / "models" / "silueta.onnx"
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            r = httpx.get(SEG_URL, timeout=120, follow_redirects=True)
            r.raise_for_status()
            path.write_bytes(r.content)
        with _SEG_LOCK:
            if _SEG is None:
                _SEG = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
        x = np.asarray(img.convert("RGB").resize((320, 320), Image.LANCZOS)).astype(np.float32)
        x = x / max(1.0, x.max())
        x = (x - np.array([0.485, 0.456, 0.406])) / np.array([0.229, 0.224, 0.225])
        out = _SEG.run(None, {_SEG.get_inputs()[0].name: x.transpose(2, 0, 1)[None].astype(np.float32)})[0][0, 0]
        out = (out - out.min()) / max(1e-6, out.max() - out.min())
        return np.asarray(Image.fromarray((out * 255).astype(np.uint8)).resize(img.size, Image.LANCZOS)) / 255.0
    except Exception as e:
        print(f"  ! background-removal model unavailable ({str(e)[:80]}); using colour cut-out")
        return None


def cutout(img: Image.Image) -> Image.Image:
    """Remove the background, then add a white sticker outline + soft shadow.

    The generator rarely gives pure white, so we learn the background colours from the image border
    (a handful of colour clusters), mark every pixel close to one of them, and flood-fill that mask from
    the border. Only background connected to the edge is removed, so eye whites etc. survive."""
    im = img.convert("RGB")
    w, h = im.size
    sw = 360
    sh = max(1, round(h * sw / w))
    small = np.asarray(im.resize((sw, sh), Image.BILINEAR).filter(ImageFilter.GaussianBlur(1))).astype(np.int16)
    # background colour model: k-means clusters of the border pixels
    border = np.concatenate([small[:3].reshape(-1, 3), small[-3:].reshape(-1, 3),
                             small[:, :3].reshape(-1, 3), small[:, -3:].reshape(-1, 3)]).astype(np.float32)
    centers = border[np.random.default_rng(0).choice(len(border), 10, replace=False)]
    for _ in range(10):
        lab = np.argmin(((border[:, None] - centers[None]) ** 2).sum(-1), axis=1)
        centers = np.stack([border[lab == k].mean(0) if np.any(lab == k) else centers[k] for k in range(len(centers))])
    near_bg = np.sqrt(((small[:, :, None, :] - centers[None, None]) ** 2).sum(-1)).min(-1) < 42
    # seal the character's outline: thicken everything that is NOT background-coloured (outlines, skin, cloth)
    # so the fill can't leak through tiny gaps into white clothes; the band is given back to the bg afterwards
    wall = Image.fromarray((~near_bg * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5))
    near_bg_open = near_bg & (np.asarray(wall) == 0)
    bg = np.zeros((sh, sw), bool)
    bg[0, :] = bg[-1, :] = bg[:, 0] = bg[:, -1] = True
    bg &= near_bg_open
    step = 6  # max colour change between neighbouring background pixels
    for _ in range(3000):  # grow the background from the border: smooth steps AND background-like colour
        grow = np.zeros_like(bg)
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            nb = np.roll(bg, (dy, dx), axis=(0, 1))
            if dy: nb[0 if dy > 0 else -1, :] = False
            if dx: nb[:, 0 if dx > 0 else -1] = False
            diff = np.abs(small - np.roll(small, (dy, dx), axis=(0, 1))).max(-1)
            grow |= nb & (diff <= step) & near_bg_open
        new = bg | grow
        if new.sum() == bg.sum():
            break
        bg = new
    # give the sealed band next to the outline back to the background (only where it is background-coloured)
    grown = np.asarray(Image.fromarray((bg * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(5))) > 0
    bg = bg | (grown & near_bg)
    mask = Image.fromarray(np.where(bg, 0, 255).astype(np.uint8), "L").resize((w, h), Image.BILINEAR)
    fg = np.asarray(mask) > 127
    m = ml_mask(im)
    if m is not None:
        # the AI mask decides what the figure is; the colour result only adds thin details (swords, fingers)
        # right next to it, never background blobs elsewhere
        ai = m > 0.5
        near = np.asarray(Image.fromarray((ai * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(15))) > 0
        fg = ai | (fg & near)
    alpha = Image.fromarray((fg * 255).astype(np.uint8), "L").filter(ImageFilter.MinFilter(3))
    alpha = alpha.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(1.2))
    bbox = alpha.point(lambda v: 255 if v > 40 else 0).getbbox()
    if not bbox:
        return im.convert("RGBA")
    rgba = im.convert("RGBA")
    arr = np.asarray(rgba).copy()
    r, g, b = arr[..., 0].astype(int), arr[..., 1].astype(int), arr[..., 2].astype(int)
    edge = np.asarray(alpha.filter(ImageFilter.MinFilter(9))) < 250   # only the outline band, never the inside
    spill = (g > np.maximum(r, b) + 12) & edge & GREEN   # green-screen fringe: pull green down on the edge
    arr[..., 1] = np.where(spill, np.maximum(r, b) + 12, g).clip(0, 255)
    rgba = Image.fromarray(arr.astype(np.uint8), "RGBA")
    rgba.putalpha(alpha)
    rgba, alpha = rgba.crop(bbox), alpha.crop(bbox)
    pad = 30
    size = (rgba.width + 2 * pad, rgba.height + 2 * pad)
    a2 = Image.new("L", size, 0)
    a2.paste(alpha, (pad, pad))
    outline = a2.filter(ImageFilter.MaxFilter(17)).filter(ImageFilter.GaussianBlur(1.5))
    shadow = outline.filter(ImageFilter.GaussianBlur(12)).point(lambda v: int(v * 0.35))
    out = Image.new("RGBA", (size[0], size[1] + 14), (0, 0, 0, 0))
    out.paste((0, 0, 0, 255), (0, 14), shadow)
    out.paste((255, 255, 255, 255), (0, 0), outline)
    out.alpha_composite(rgba, (pad, pad))
    return out


def sticker(prompt: str, seed: int, suffix: str | None = None) -> Image.Image | None:
    img = ai_image(prompt, seed, size=(1024, 1024), suffix=suffix or STICKER_SUFFIX)
    return cutout(img) if img is not None else None


FUN_BG = [((255, 190, 11), (255, 214, 90)), ((56, 189, 248), (125, 211, 252)), ((52, 211, 153), (134, 239, 172)),
          ((244, 114, 182), (249, 168, 212)), ((251, 146, 60), (253, 186, 116)), ((167, 139, 250), (196, 181, 253))]


def sunburst(index: int):
    """Returns f(t) -> RGBA frame: a slowly rotating cartoon sunburst in a bright colour."""
    base, ray = FUN_BG[index % len(FUN_BG)]
    cx, cy, R, n = W / 2, 760, 2400, 18
    vign = Image.new("L", (W, H), 0)
    vd = ImageDraw.Draw(vign)
    for r in range(0, 1300, 20):  # soft darkening towards the edges for depth
        vd.ellipse([cx - 1300 + r, cy - 1500 + r, cx + 1300 - r, cy + 1500 - r], fill=int(70 * (1 - r / 1300) ** 2))
    vign = vign.filter(ImageFilter.GaussianBlur(40))
    dark = Image.new("RGBA", (W, H), (0, 0, 0, 255))

    def frame(t: float) -> Image.Image:
        img = Image.new("RGBA", (W, H), base + (255,))
        d = ImageDraw.Draw(img)
        a0 = math.radians(t * 9 * (1 if index % 2 == 0 else -1))
        for k in range(n):
            a = a0 + 2 * math.pi * k / n
            b = a + math.pi / n
            d.polygon([(cx, cy), (cx + R * math.cos(a), cy + R * math.sin(a)),
                       (cx + R * math.cos(b), cy + R * math.sin(b))], fill=ray + (255,))
        img.paste(dark, (0, 0), vign)
        return img

    return frame


BG_SUFFIX = ("children's cartoon background illustration, bright cheerful colours, simple shapes, "
             "empty scene with no characters and no people, no text")


def cartoon_bg(prompt: str, seed: int, index: int):
    """Illustrated scene background (Cloudflare/Pollinations) with a slow camera drift. Returns f(t) or None."""
    img = ai_image(prompt, seed, size=(1024, 1024), suffix=BG_SUFFIX)
    if img is None:
        return None
    scale = 1.10
    bw, bh = int(W * scale), int(H * scale)
    base = ImageOps.fit(img, (bw, bh), Image.LANCZOS, centering=(0.5, 0.6))
    base = Image.blend(base, Image.new("RGB", base.size, (255, 255, 255)), 0.08).convert("RGBA")
    zoom_in = index % 2 == 0

    def frame(t: float) -> Image.Image:
        k = min(1.0, t / 6.0)
        z = 1 + (scale - 1) * (k if zoom_in else 1 - k) * 0.9
        cw, ch = bw / z / scale * 1.0, bh / z / scale * 1.0
        cw, ch = min(bw, W * (scale / z)), min(bh, H * (scale / z))
        x0 = (bw - cw) / 2 + (bw - cw) * 0.3 * math.sin(t * 0.25)
        y0 = (bh - ch) / 2
        return base.resize((W, H), Image.BILINEAR, box=(x0, y0, x0 + cw, y0 + ch))

    return frame


POSE_ACTIONS = {
    "dance": "four different happy dance poses",
    "talk": ("four poses: top-left standing relaxed with arms down, top-right explaining with one hand raised, "
             "bottom-left pointing forward while talking, bottom-right both arms open while talking"),
}


def _figure_boxes(img: Image.Image, n: int) -> list[tuple[int, int, int, int]]:
    """Find the n separate figures on a character sheet (instead of cutting fixed quadrants, which beheads any
    pose whose head crosses the middle line). Falls back to quadrants if the figures can't be separated."""
    w, h = img.size
    sw, sh = 256, max(1, round(h * 256 / w))
    a = np.asarray(img.convert("RGB").resize((sw, sh), Image.BILINEAR)).astype(np.int16)
    fg = np.abs(a - a[[0, 0, -1, -1], [0, -1, 0, -1]].mean(0)).max(-1) > 28   # differs from the paper colour
    m = Image.fromarray((fg * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(7))  # join a figure's parts
    lab = np.array(m)
    comps = []
    val = 1
    for y in range(sh):
        for x in range(sw):
            if lab[y, x] == 255 and val < 250:
                im = Image.fromarray(lab).copy()  # fromarray images are read-only views
                ImageDraw.floodfill(im, (x, y), val)
                lab = np.array(im)
                ys, xs = np.nonzero(lab == val)
                comps.append((len(ys), xs.min(), ys.min(), xs.max(), ys.max()))
                val += 1
    comps = sorted(comps, reverse=True)[:n]
    if len(comps) < n or comps[-1][0] < 0.03 * sw * sh:
        return [(qx * w // 2, qy * h // 2, (qx + 1) * w // 2, (qy + 1) * h // 2) for qy in range(2) for qx in range(2)]
    comps.sort(key=lambda c: (round(c[2] / (sh / 2)), c[1]))  # reading order: top row first, left to right
    k = w / sw
    pad = 10
    return [(max(0, int(x0 * k) - pad), max(0, int(y0 * k) - pad), min(w, int((x1 + 1) * k) + pad),
             min(h, int((y1 + 1) * k) + pad)) for _, x0, y0, x1, y1 in comps]


POSE_SUFFIX = "full body, consistent character design"


def pose_prompt(desc: str, style: str | None = None, action: str = "dance") -> str:
    look = style or "3D Pixar style, bright colours"
    return (f"character sheet of ONE {desc} shown four times in a 2 by 2 grid, the exact same character in "
            f"{POSE_ACTIONS.get(action, POSE_ACTIONS['dance'])}, {look}, " +
            # NOTE: images are cached by their exact prompt, so keep this wording stable (changing it
            # silently regenerates every character)
            ("each pose clearly separated, on a solid flat bright green chroma key background (#00FF00), "
             "no green clothing, no text" if GREEN else
             "each pose separated with white space, plain pure white background, no text"))


def pose_sheet(desc: str, seed: int, style: str | None = None, action: str = "dance") -> list[Image.Image] | None:
    """One image with the same character in 4 poses (2x2) -> 4 cut-out stickers of equal canvas size,
    bottom-aligned so swapping poses looks like movement, not jumping. Pose 0 is the idle/first pose."""
    img = ai_image(pose_prompt(desc, style, action), seed, size=(1024, 1024), suffix=POSE_SUFFIX)
    if img is None:
        return None
    poses = [cutout(img.crop(b)) for b in _figure_boxes(img, 4)]
    # drop bad drawings: a pose much shorter than the tallest (e.g. a headless armour stand) or much wider than a
    # standing person (two figures merged). Keep at least one.
    tallest = max(p.height for p in poses)
    good = [p for p in poses if p.height >= 0.8 * tallest and p.width <= 0.9 * p.height]
    if good and len(good) < len(poses):
        print(f"    (dropped {len(poses) - len(good)} bad pose(s) from the character sheet)")
    poses = good or poses
    H_ = max(p.height for p in poses)
    W_ = max(p.width for p in poses)
    out = []
    for p in poses:  # same canvas for every pose, feet on the same line
        c = Image.new("RGBA", (W_, H_), (0, 0, 0, 0))
        c.alpha_composite(p, ((W_ - p.width) // 2, H_ - p.height))
        out.append(c)
    return out


def paper_bg(index: int, dark: bool = False):
    """Scrapbook paper (or dark chalk-board) background with grain and vignette; slow drift. Returns f(t)."""
    rnd = np.random.default_rng(100 + index)
    base = np.array((40, 36, 33) if dark else (233, 222, 196), dtype=np.float32)
    bw, bh = int(W * 1.06), int(H * 1.06)
    grain = rnd.normal(0, 7 if not dark else 5, (bh // 2, bw // 2)).astype(np.float32)
    grain = np.array(Image.fromarray(grain).resize((bw, bh), Image.BILINEAR))
    blot = rnd.normal(0, 1, (12, 7)).astype(np.float32)
    blot = np.array(Image.fromarray(blot).resize((bw, bh), Image.BICUBIC)) * (10 if not dark else 6)
    yy, xx = np.mgrid[0:bh, 0:bw]
    vig = 1 - 0.28 * (((xx - bw / 2) / (bw / 2)) ** 2 + ((yy - bh * 0.45) / (bh / 1.6)) ** 2)
    arr = (base[None, None, :] + (grain + blot)[..., None]) * vig[..., None]
    img = Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8)).convert("RGBA")

    def frame(t: float) -> Image.Image:
        x0 = (bw - W) / 2 + 12 * math.sin(t * 0.2 + index)
        y0 = (bh - H) / 2 + 10 * math.cos(t * 0.17 + index)
        return img.crop((int(x0), int(y0), int(x0) + W, int(y0) + H))

    return frame


def tech_bg(index: int = 0):
    """Near-black canvas with a faint dot grid (KodeKloud-style explainer look). Returns f(t)."""
    img = Image.new("RGBA", (W, H), (11, 13, 16, 255))
    d = ImageDraw.Draw(img)
    for y in range(40, H, 48):
        for x in range(24, W, 48):
            d.ellipse([x - 1.5, y - 1.5, x + 1.5, y + 1.5], fill=(32, 36, 42, 255))
    return lambda t: img.copy()
