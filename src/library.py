"""Shared picture library: AI pictures made once are kept in the repo and reused by later videos.

assets/library/pictures/<id>.webp   the picture (768 px, WebP)
assets/library/pictures/<id>.json   {"desc": the prompt it was made from, "label": "...", "tags": [...],
                                     "kind": "picture" | "backdrop", "added": "2026-12-20"}

One small JSON per picture (no shared index file), so two GitHub runs that each add pictures never conflict when
they push. The GitHub workflow commits assets/library together with the topic record.

Use:
  shortlist(text)        -> ["id: description", ...] most relevant pictures, for the writer's prompt
  get(id)                -> PIL image or None
  similar(prompt)        -> id of an existing picture made from an almost identical prompt, or None
  picture(prompt, ...)   -> the image: reused from the library when possible, else made with AI and saved
"""
from __future__ import annotations

import json
import re
import time
from functools import lru_cache
from pathlib import Path

from PIL import Image

from . import config

DIR = config.ASSETS / "library" / "pictures"
STOP = set("a an the of in on at with and or to for from by into over under near very soft warm vintage hand "
           "painted storybook illustration style tones texture paper sepia no text letters watermark detailed "
           "high detail cinematic scene view showing shows old".split())


def _words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", s.lower()) if len(w) > 2 and w not in STOP}


@lru_cache(maxsize=1)
def index() -> dict[str, dict]:
    """All pictures' metadata, read once per run (milliseconds even for thousands)."""
    out = {}
    if DIR.exists():
        for f in DIR.glob("*.json"):
            try:
                m = json.loads(f.read_text())
            except Exception:
                continue
            if (DIR / f"{f.stem}.webp").exists():
                m["_words"] = _words(m.get("desc", "") + " " + m.get("label", "") + " " + " ".join(m.get("tags", [])))
                out[f.stem] = m
    return out


def shortlist(text: str = "", n: int = 30, kind: str = "picture") -> list[str]:
    """The n pictures (or backdrops) most related to `text` (word overlap), as "id: description" lines."""
    idx = {k: m for k, m in index().items() if m.get("kind", "picture") == kind}
    if not idx:
        return []
    q = _words(text)
    ranked = sorted(idx.items(), key=lambda kv: (-len(q & kv[1]["_words"]), kv[0]))
    return [f"{k}: {m.get('label') or ''} - {m.get('desc', '')[:110]}".replace(" -  ", " ") for k, m in ranked[:n]]


def get(pid: str) -> Image.Image | None:
    f = DIR / f"{pid}.webp"
    return Image.open(f).convert("RGB") if f.exists() else None


def similar(prompt: str, threshold: float = 0.6, kind: str = "picture") -> str | None:
    """An existing picture made from (almost) the same prompt: word overlap (Jaccard) >= threshold."""
    q = _words(prompt)
    if not q:
        return None
    best, score = None, 0.0
    for k, m in index().items():
        if m.get("kind", "picture") != kind:
            continue
        w = _words(m.get("desc", ""))
        j = len(q & w) / max(1, len(q | w))
        if j > score:
            best, score = k, j
    return best if score >= threshold else None


def _new_id(label: str, prompt: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "_", (label or " ".join(list(_words(prompt))[:4])).lower()).strip("_")[:40] or "pic"
    pid, k = base, 2
    while (DIR / f"{pid}.webp").exists():
        pid, k = f"{base}_{k}", k + 1
    return pid


def add(img: Image.Image, prompt: str, label: str = "", kind: str = "picture") -> str:
    DIR.mkdir(parents=True, exist_ok=True)
    pid = _new_id(label, prompt)
    im = img.convert("RGB")
    k = 768 / max(im.size)
    if k < 1:
        im = im.resize((int(im.width * k), int(im.height * k)), Image.LANCZOS)
    im.save(DIR / f"{pid}.webp", "WEBP", quality=82, method=6)
    tags = sorted(_words(prompt + " " + label))[:16]
    (DIR / f"{pid}.json").write_text(json.dumps({"desc": prompt, "label": label, "tags": tags, "kind": kind,
                                                 "added": time.strftime("%Y-%m-%d")}, ensure_ascii=False, indent=1))
    index.cache_clear()
    return pid


def picture(prompt: str, seed: int, label: str = "", suffix: str = "vintage illustration, no text",
            kind: str = "picture") -> Image.Image:
    """"lib:<id>" -> that library picture. Otherwise reuse a near-identical one, or make it with AI and save it."""
    from . import visuals
    if prompt.startswith("lib:"):
        im = get(prompt[4:])
        if im is not None:
            print(f"      from library: {prompt[4:]}")
            return im
        raise visuals.ImageError(f"library picture {prompt[4:]!r} not found")
    hit = similar(prompt, kind=kind)
    if hit:
        print(f"      reused from library: {hit}")
        return get(hit)
    im = visuals.ai_image(prompt, seed, size=(1024, 1024), suffix=suffix)
    if config.env("LIBRARY_SAVE", "on") != "off":
        print(f"      saved to library: {add(im, prompt, label, kind)}")
    return im
