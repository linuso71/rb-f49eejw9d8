"""Real-article scenes for news videos: the article page (site, headline, byline, main photo, the paragraph)
drawn in code from the extracted text, the camera scrolls to the quoted sentence and a yellow highlighter
sweeps across it. Also: real photos (the article's own, Wikipedia lead images) for the other scenes.

script["article"] = {"site", "title", "url", "author", "date", "paragraphs": [...], "images": [{"url", "alt"}]}
scene: "quote" (exact sentence from the article), "highlight" (words inside it), "photo" (article photo index),
       "wiki" (English Wikipedia title for a real photo/logo)
"""
from __future__ import annotations

import io
import re
import zlib
from functools import lru_cache
from pathlib import Path

import httpx
import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from . import config

W, H = 1080, 1920
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36"}
WIKI_UA = {"User-Agent": "reels-bot/1.0 (personal short-video generator)"}
FONTS = Path(config.FONTS)
CARD_X, CARD_W, PAD = 60, 960, 50
TOP, BOTTOM = 300, 1290          # visible window of the page (captions sit below, at 1385)
MARK = (255, 226, 60)


def _f(name: str, size: int):
    return ImageFont.truetype(str(FONTS / name), size)


# ---- text matching --------------------------------------------------------------------------------

_TR = str.maketrans({"’": "'", "‘": "'", "“": '"', "”": '"', "–": "-", "—": "-",
                     " ": " "})


def _norm_map(text: str) -> tuple[str, list[int]]:
    """Lower-cased, ASCII-quoted, single-spaced text + index map back to the original."""
    out, idx, prev_space = [], [], False
    for i, ch in enumerate(text.translate(_TR)):
        if ch.isspace():
            if prev_space:
                continue
            ch, prev_space = " ", True
        else:
            prev_space = False
        out.append(ch.lower())
        idx.append(i)
    return "".join(out), idx


def _toks(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if len(w) > 2}


def find_quote(paragraphs: list[str], quote: str) -> tuple[int, int, int] | None:
    """(paragraph index, start, end) of the quote in the article; near-misses snap to the closest sentence."""
    q, _ = _norm_map(quote.strip().strip('"'))
    q = q.strip(" .")
    if len(q) < 12:
        return None
    for pi, p in enumerate(paragraphs):
        n, idx = _norm_map(p)
        k = n.find(q)
        if k >= 0:
            return pi, idx[k], idx[k + len(q) - 1] + 1
    best, where = 0.0, None
    qt = _toks(quote)
    for pi, p in enumerate(paragraphs):
        for m in re.finditer(r"[^.!?]+[.!?]?", p):
            st = _toks(m.group())
            if st and qt:
                sc = len(qt & st) / max(len(qt), len(st))
                if sc > best:
                    best, where = sc, (pi, m.start() + (len(m.group()) - len(m.group().lstrip())), m.end())
    return where if best >= 0.6 else None


def _article(story) -> dict:
    paras = [p.strip() for p in re.split(r"\n+", story.body or "") if len(p.strip()) > 40]
    return {"site": (story.info or {}).get("site") or story.source, "source": story.source, "title": story.title,
            "url": story.url, "author": (story.info or {}).get("author", ""),
            "date": (story.info or {}).get("date", ""), "paragraphs": paras,
            "images": story.images or ([{"url": story.image, "alt": ""}] if story.image else [])}


def articles(script: dict) -> list[dict]:
    """All articles of a script: a roundup has one per story, a normal news video one."""
    return script.get("articles") or ([script["article"]] if script.get("article") else [])


def art_of(script: dict, i: int) -> int:
    return script["scenes"][i].get("_art") or 0


def _check_quotes(script: dict, max_per_art: int) -> int:
    arts = articles(script)
    n_ok, per = 0, {}
    for i, sc in enumerate(script["scenes"]):
        q = sc.get("quote")
        if isinstance(q, list):
            q = sc["quote"] = next((x for x in q if isinstance(x, str) and x.strip()), None)
        a = art_of(script, i)
        paras = arts[a]["paragraphs"] if a < len(arts) else []
        if not q or not paras or i == 0 or i == len(script["scenes"]) - 1:
            sc.pop("quote", None)
            continue
        loc = find_quote(paras, q)
        if loc is None:
            print(f"  ~ scene {i + 1}: quote not found in the article, dropped")
            sc.pop("quote", None)
            continue
        prev = script["scenes"][i - 1]
        if prev.get("_quote") or n_ok >= 3 or per.get(a, 0) >= max_per_art:   # never two article pages in a row
            sc.pop("quote", None)
            continue
        sc["_quote"] = list(loc)
        per[a] = per.get(a, 0) + 1
        n_ok += 1
    return n_ok


def attach(script: dict, story) -> dict:
    """Store the article on the script and keep only quotes that really are in it."""
    script["article"] = _article(story)
    n_ok = _check_quotes(script, max_per_art=3)
    print(f"  article: {len(script['article']['paragraphs'])} paragraphs, {len(script['article']['images'])} photos, "
          f"{n_ok} quoted scenes")
    return script


def attach_many(script: dict, stories: list) -> dict:
    """Roundup: one article per story; scene["story"] says which one a scene is about (hook/outro: the first).
    Max one article page per story, 3 in all."""
    script["articles"] = [_article(s) for s in stories]
    for sc in script["scenes"]:
        sc["_art"] = sc.get("story") if isinstance(sc.get("story"), int) else 0
    n_ok = _check_quotes(script, max_per_art=1)
    print(f"  articles: {len(stories)} stories, {n_ok} quoted scenes")
    return script


# ---- real images --------------------------------------------------------------------------------------

def _load(data: bytes, min_side: int = 380) -> Image.Image | None:
    try:
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(data)))
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGBA", im.size, (255, 255, 255, 255))
            bg.alpha_composite(im)
            im = bg
        im = im.convert("RGB")
        ok = min(im.size) >= min_side or (max(im.size) >= 700 and min(im.size) >= 160)   # wide logos are fine
        return im if ok else None
    except Exception:
        return None


def fetch_image(url: str, cache_dir: Path, headers=UA, photo: bool = True) -> Image.Image | None:
    if not url:
        return None
    p = cache_dir / f"real_{zlib.crc32(url.encode()):08x}.jpg"
    if p.exists():
        return Image.open(p).convert("RGB")
    try:
        r = httpx.get(url, headers=headers, timeout=30, follow_redirects=True)
        r.raise_for_status()
        im = _load(r.content)
    except Exception as e:
        print(f"  ! image {url[:70]}: {e}")
        return None
    if im is not None and photo and (im.width / im.height > 2.4 or im.height / im.width > 2.4):
        print(f"  ~ skipped banner-shaped image {im.size}: {url[:60]}")     # ad banners, not news photos
        return None
    if im is not None:
        im.save(p, quality=92)
    return im


def wiki_image(title: str, cache_dir: Path) -> Image.Image | None:
    """Lead image (photo or logo) of an English Wikipedia article: free-licensed, real."""
    try:
        r = httpx.get("https://en.wikipedia.org/w/api.php", headers=WIKI_UA, timeout=20, params={
            "action": "query", "format": "json", "generator": "search", "gsrsearch": title, "gsrlimit": 1,
            "prop": "pageimages", "piprop": "thumbnail", "pithumbsize": 1280})
        pages = (r.json().get("query") or {}).get("pages") or {}
        for pg in pages.values():
            url = (pg.get("thumbnail") or {}).get("source")
            if url:
                print(f"    wiki '{title}' -> {pg.get('title')}")
                return fetch_image(url, cache_dir, WIKI_UA, photo=False)
    except Exception as e:
        print(f"  ! wiki image '{title}': {e}")
    return None


def is_logo(im: Image.Image) -> bool:
    """A logo / flat graphic (few flat colours on a plain background), not a photo: shows nothing on screen."""
    import numpy as np
    a = np.asarray(im.convert("RGB").resize((96, 96)), dtype=np.int16) // 32
    keys = a[..., 0] * 64 + a[..., 1] * 8 + a[..., 2]
    frac = np.sort(np.unique(keys, return_counts=True)[1])[::-1] / keys.size
    return frac[:3].sum() >= 0.85 and (frac > 0.01).sum() <= 8


def _photo(im: Image.Image | None, what: str) -> Image.Image | None:
    if im is not None and is_logo(im):
        print(f"    ~ {what}: just a logo, an AI / stock image is used instead")
        return None
    return im


def real_images(script: dict, cache_dir: Path, skip: set[int]) -> dict[int, Image.Image]:
    """Scene index -> real image (article photo the writer picked, else the Wikipedia lead image)."""
    arts = articles(script)
    if not arts:
        return {}
    imgs_of = lambda a: arts[a].get("images") or []
    out, used = {}, {a: set() for a in range(len(arts))}
    for i, sc in enumerate(script["scenes"]):
        if i in skip:
            continue
        a = art_of(script, i)
        imgs = imgs_of(a)
        k = sc.get("photo")
        if isinstance(k, int) and 0 <= k < len(imgs) and k not in used[a]:
            im = _photo(fetch_image(imgs[k]["url"], cache_dir), f"scene {i + 1} article photo")
            used[a].add(k)
            if im is not None:
                out[i] = im
                continue
        if sc.get("wiki"):
            im = _photo(wiki_image(str(sc["wiki"]), cache_dir), f"scene {i + 1} wiki '{sc['wiki']}'")
            if im is not None:
                out[i] = im
            else:
                print(f"    wiki '{sc['wiki']}': no usable image")
    if 0 not in out and 0 not in skip and imgs_of(0) and 0 not in used[0]:    # the hook gets the main photo
        im = _photo(fetch_image(imgs_of(0)[0]["url"], cache_dir), "hook article photo")
        used[0].add(0)
        if im is not None:
            out[0] = im
    # article photos nobody picked still beat stock/AI images: give them to scenes without a real image
    # (the last scene is the call to action). In a roundup a story's main photo is fine too (no hero page).
    multi = len(arts) > 1
    spare = {a: [k for k in range(0 if multi else 1, len(imgs_of(a))) if k not in used[a]] for a in range(len(arts))}
    for i in range(1 if multi else 0, len(script["scenes"]) - 1):
        a = art_of(script, i)
        while i not in skip and i not in out and spare[a]:
            im = _photo(fetch_image(imgs_of(a)[spare[a].pop(0)]["url"], cache_dir), f"scene {i + 1} spare photo")
            if im is not None:
                out[i] = im
    return out


def hero_path(art: dict, cache_dir: Path) -> str | None:
    imgs = art.get("images") or []
    if imgs and fetch_image(imgs[0]["url"], cache_dir) is not None:
        return str(cache_dir / f"real_{zlib.crc32(imgs[0]['url'].encode()):08x}.jpg")
    return None


# ---- article page -----------------------------------------------------------------------------------------

def _wrap_words(text: str, spans: list[tuple[int, int, str]], width: int, line_h: int, x0: int, y0: int,
                d: ImageDraw.ImageDraw | None, fonts: dict, colors: dict):
    """Lay out text word by word. spans: (start, end, style) char ranges with style 'quote'. Returns word boxes
    [(x0, y0, x1, y1, char_start, char_end)] and the bottom y."""
    boxes = []
    x, y = x0, y0
    for m in re.finditer(r"\S+", text):
        st = "body"
        for a, b, s in spans:
            if m.start() < b and m.end() > a:
                st = s
        f = fonts[st]
        w = f.getlength(m.group())
        sp = f.getlength(" ")
        if x > x0 and x + w > x0 + width:
            x, y = x0, y + line_h
        if d is not None:
            d.text((x, y), m.group(), font=f, fill=colors[st])
        boxes.append((x, y, x + w, y + line_h, m.start(), m.end(), st))
        x += w + sp
    return boxes, y + line_h


def _site_color(site: str):
    pal = [(10, 140, 70), (200, 30, 40), (30, 90, 200), (120, 60, 180), (220, 110, 20), (20, 20, 20)]
    return pal[zlib.crc32(site.encode()) % len(pal)]


@lru_cache(maxsize=16)
def _page(key: str, art_json: str, pi: int, qa: int, qb: int, hero_path: str):
    """Full article card for one quote (RGBA, CARD_W wide) + quote word boxes + quote centre y."""
    import json
    art = json.loads(art_json)
    paras = art["paragraphs"]
    inner = CARD_W - 2 * PAD
    tmp = Image.new("RGBA", (CARD_W, 6000), (0, 0, 0, 0))
    d = ImageDraw.Draw(tmp)
    y = PAD
    site = art.get("site") or ""
    d.text((PAD, y), site.upper(), font=_f("Montserrat-ExtraBold.ttf", 34), fill=_site_color(site))
    if art.get("date"):
        d.text((CARD_W - PAD, y + 4), art["date"], font=_f("Montserrat-SemiBold.ttf", 26), fill=(120, 120, 126),
               anchor="ra")
    y += 62
    d.line([PAD, y, CARD_W - PAD, y], fill=(225, 225, 228), width=2)
    y += 26
    hf = {"body": _f("NotoSerifDisplay-Bold.ttf", 54)}
    _, y = _wrap_words(art.get("title", ""), [], inner, 66, PAD, y, d, hf, {"body": (18, 18, 22)})
    if art.get("author"):
        y += 8
        d.text((PAD, y), "By " + art["author"].replace(";", ","), font=_f("Montserrat-SemiBold.ttf", 26),
               fill=(110, 110, 118))
        y += 44
    y += 16
    if hero_path:
        hero = Image.open(hero_path).convert("RGB")
        hh = int(inner * 9 / 16)
        hero = ImageOps.fit(hero, (inner, hh), Image.LANCZOS, centering=(0.5, 0.4))
        tmp.paste(hero, (PAD, y))
        y += hh + 34
    fonts = {"body": _f("NotoSerif-Regular.ttf", 40), "quote": _f("NotoSerif-SemiBold.ttf", 40)}
    colors = {"body": (88, 88, 94), "quote": (14, 14, 18)}
    first = max(0, pi - 1)
    if first > 0:
        d.text((PAD, y), "…", font=fonts["body"], fill=colors["body"])
        y += 50
    qboxes = []
    for k in range(first, min(len(paras), pi + 2)):
        spans = [(qa, qb, "quote")] if k == pi else []
        boxes, y = _wrap_words(paras[k], spans, inner, 62, PAD, y, d, fonts, colors)
        if k == pi:
            qboxes = [b for b in boxes if b[6] == "quote"]
        y += 26
    hgt = y + PAD
    text = tmp.crop((0, 0, CARD_W, hgt))
    qy = (qboxes[0][1] + qboxes[-1][3]) / 2 if qboxes else hgt / 2
    return text, qboxes, qy


def _background(hero: Image.Image | None, accent) -> Image.Image:
    if hero is not None:
        bg = ImageOps.fit(hero, (W // 4, H // 4), Image.LANCZOS).filter(ImageFilter.GaussianBlur(8))
        bg = bg.resize((W, H), Image.BICUBIC)
        bg = Image.blend(bg, Image.new("RGB", (W, H), (8, 8, 12)), 0.62)
    else:
        g = np.linspace(0, 1, H)[:, None, None]
        top, bot = np.array([24, 26, 40]), np.array([8, 8, 14])
        bg = Image.fromarray(np.repeat((top * (1 - g) + bot * g).astype(np.uint8), W, axis=1))
    return bg.convert("RGBA")


def _ease(p):
    p = min(1.0, max(0.0, p))
    return p * p * (3 - 2 * p)


def frames(art: dict, scene: dict, dur: float, hero_path: str | None, accent, first: bool, cache_dir: Path):
    import json
    pi, qa, qb = scene["_quote"]
    art_json = json.dumps({k: art.get(k) for k in ("site", "title", "author", "date", "paragraphs")}, sort_keys=True)
    text, qboxes, qy = _page(f"{pi}:{qa}", art_json, pi, qa, qb, hero_path or "")
    hero = Image.open(hero_path).convert("RGB") if hero_path else None
    bg = _background(hero, accent)
    # highlighter: the "highlight" words inside the quote (else the whole quote)
    para = art["paragraphs"][pi]
    hl_a, hl_b = qa, qb
    hl = scene.get("highlight") or ""
    if isinstance(hl, list):    # the writer sometimes returns ["words"] instead of "words"
        hl = next((x for x in hl if isinstance(x, str) and x.strip()), "")
    hl = str(hl).strip()
    if hl:
        n, idx = _norm_map(para[qa:qb])
        h, _ = _norm_map(hl)
        k = n.find(h.strip(" ."))
        if k >= 0:
            hl_a, hl_b = qa + idx[k], qa + idx[k + len(h.strip(' .')) - 1] + 1
    marks = [b for b in qboxes if b[4] < hl_b and b[5] > hl_a] or qboxes
    # group marked words into line runs
    runs = []
    for b in marks:
        if runs and abs(runs[-1][1] - b[1]) < 2:
            runs[-1][2] = b[2]
        else:
            runs.append([b[0], b[1], b[2], b[3]])
    total_w = sum(r[2] - r[0] for r in runs) or 1
    h_start, h_dur = 0.55, min(1.8, max(0.8, dur * 0.4))
    page_h = text.height
    win = BOTTOM - TOP
    target = min(max(0, qy - win * 0.42), max(0, page_h - win))      # quote a bit above the window middle
    start = 0.0 if first else max(0.0, target - 260)
    mask = Image.new("L", (CARD_W, win), 255)                         # fade the card out at the window bottom
    md = ImageDraw.Draw(mask)
    for k in range(70):
        md.line([0, win - 70 + k, CARD_W, win - 70 + k], fill=int(255 * (1 - k / 70)))
    rmask = Image.new("L", (CARD_W, win), 0)
    ImageDraw.Draw(rmask).rounded_rectangle([0, 0, CARD_W - 1, win + 40], radius=28, fill=255)
    mask = Image.fromarray(np.minimum(np.asarray(mask), np.asarray(rmask)))
    shadow = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sh = Image.new("RGBA", (CARD_W, win), (0, 0, 0, 170))
    sh.putalpha(mask.point(lambda v: v * 170 // 255))
    shadow.alpha_composite(sh, (CARD_X + 8, TOP + 18))
    shadow = shadow.filter(ImageFilter.GaussianBlur(22))
    n = round(dur * config.FPS)
    for f in range(n):
        t = f / config.FPS
        off = start + (target - start) * _ease((t - (0.25 if first else 0.0)) / (1.6 if first else 0.7))
        oy = int(off)
        card = Image.new("RGBA", (CARD_W, win), (255, 255, 255, 255))
        cd = ImageDraw.Draw(card)
        p = _ease((t - h_start) / h_dur)
        left = p * total_w
        for x0, y0, x1, y1 in runs:                                   # marker sweeps line by line
            seg = min(x1 - x0, left)
            if seg <= 0:
                break
            cd.rounded_rectangle([x0 - 6, y0 - oy + 8, x0 + seg + 6, y1 - oy - 4], radius=6, fill=MARK)
            left -= x1 - x0
        visible = text.crop((0, oy, CARD_W, oy + win))
        card.alpha_composite(visible)
        frame = bg.copy()
        frame.alpha_composite(shadow)
        z = 1.0 + 0.06 * _ease(t / max(dur, 0.1))                           # slow push-in
        if z > 1.001:
            cw, ch = int(CARD_W * z), int(win * z)
            card_z = card.resize((cw, ch), Image.BICUBIC)
            m_z = mask.resize((cw, ch), Image.BICUBIC)
            frame.paste(card_z, (CARD_X - (cw - CARD_W) // 2, TOP - (ch - win) // 2), m_z)
        else:
            frame.paste(card, (CARD_X, TOP), mask)
        yield frame
