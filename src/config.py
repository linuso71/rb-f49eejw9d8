"""Central settings. Everything can be overridden with env vars (or a local .env file)."""
from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / ".env")


def env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


# ---- paths -------------------------------------------------------------
ASSETS = ROOT / "assets"
FONTS = ASSETS / "fonts"
MUSIC_DIR = ASSETS / "music"
DATA = ROOT / "data"
DB_PATH = DATA / "posted.db"
OUT = ROOT / "out"

FONT_DISPLAY = FONTS / "Anton-Regular.ttf"        # big headline text
FONT_BOLD = FONTS / "Montserrat-ExtraBold.ttf"    # captions
FONT_SEMI = FONTS / "Montserrat-SemiBold.ttf"     # labels, handle
FONT_HINDI = FONTS / "Mukta-ExtraBold.ttf"        # Devanagari + Latin (captions & hook in Hindi)

# ---- channel / niche ---------------------------------------------------
NICHE = env("NICHE", "AI & tech news")
LANG = env("LANG_MODE", "en").lower()          # "en" (Indian English) or "hi" (Hindi); generate.py --lang overrides
HANDLE = env("HANDLE", "")   # empty = no handle shown on videos
BRAND_LABEL = env("BRAND_LABEL", "AI NEWS")

# RSS sources: "name|url" separated by newlines or commas.
DEFAULT_FEEDS = """
TechCrunch AI|https://techcrunch.com/category/artificial-intelligence/feed/
The Verge AI|https://www.theverge.com/rss/ai-artificial-intelligence/index.xml
The Decoder|https://the-decoder.com/feed/
Ars Technica|https://feeds.arstechnica.com/arstechnica/index
Wired AI|https://www.wired.com/feed/tag/ai/latest/rss
MIT Tech Review|https://www.technologyreview.com/topic/artificial-intelligence/feed
Google News AI|https://news.google.com/rss/search?q=artificial+intelligence+when:1d&hl=en-IN&gl=IN&ceid=IN:en
Hacker News|https://hnrss.org/frontpage?points=150
"""
FEEDS = [
    tuple(x.split("|", 1))
    for x in (env("FEEDS") or DEFAULT_FEEDS).replace(",", "\n").splitlines()
    if "|" in x
]
MAX_AGE_HOURS = int(env("MAX_AGE_HOURS", "36"))

# ---- script / LLM ------------------------------------------------------
GEMINI_API_KEY = env("GEMINI_API_KEY")
# KEY_PROFILE: "prod" (GitHub daily runs) uses the primary keys first; "test" (local testing) uses the second
# keys first, so testing never eats the daily run's free allowance. Either way it falls back to the other.
KEY_PROFILE = env("KEY_PROFILE", "prod").lower()
_g = [k for k in (env("GEMINI_API_KEY"), env("GEMINI_API_KEY2")) if k]
GEMINI_KEYS = list(reversed(_g)) if KEY_PROFILE == "test" else _g
GEMINI_MODEL = env("GEMINI_MODEL", "gemini-flash-latest")
GEMINI_FALLBACK_MODEL = env("GEMINI_FALLBACK_MODEL", "gemini-flash-lite-latest")  # used when the main model is overloaded
GROQ_API_KEY = env("GROQ_API_KEY")
GROQ_MODEL = env("GROQ_MODEL", "openai/gpt-oss-120b")
# Order to try. "template" is an offline, no-LLM fallback so a run never dies.
LLM_ORDER = [p.strip() for p in env("LLM_ORDER", "gemini,groq,template").split(",") if p.strip()]
TARGET_SECONDS = int(env("TARGET_SECONDS", "40"))

# ---- voice ---------------------------------------------------------------
# Per-language defaults; samples of the options are in out/voice_samples/.
VOICES = {
    "en": env("VOICE_EN", "en-US-AndrewMultilingualNeural"),
    "hi": env("VOICE_HI", "hi-IN-SwaraNeural"),
}
TTS_RATE = env("TTS_RATE", "+10%")
TTS_PITCH = env("TTS_PITCH", "+0Hz")

# ---- visuals -------------------------------------------------------------
PEXELS_API_KEY = env("PEXELS_API_KEY")
POLLINATIONS_API_KEY = env("POLLINATIONS_API_KEY")
CF_ACCOUNT_ID = env("CF_ACCOUNT_ID")
CF_API_TOKEN = env("CF_API_TOKEN")
CF_IMAGE_MODEL = env("CF_IMAGE_MODEL", "@cf/black-forest-labs/flux-1-schnell")
_cf = [(a, t) for a, t in ((env("CF_ACCOUNT_ID"), env("CF_API_TOKEN")), (env("CF_ACCOUNT_ID2"), env("CF_API_TOKEN2")))
       if a and t]
CF_ACCOUNTS = list(reversed(_cf)) if KEY_PROFILE == "test" else _cf
# Where scene images come from, tried in order (gradient background if all fail):
#   article = the story's own header image (hook scene only; it's the publisher's copyright!)
#   pexels  = free stock photos (needs PEXELS_API_KEY)
#   ai      = AI-generated via Pollinations (free, no key)
IMAGE_SOURCES = [x.strip() for x in env("IMAGE_SOURCES", "pexels,ai").split(",") if x.strip()]
# Gumnaam Kahaniyan look: "world" = animated 2D world drawn in code (+ a few AI pictures), "scrapbook" = the old
# AI-image scrapbook. World falls back to scrapbook if the LLM's world story can't be used.
STORY_STYLE = env("STORY_STYLE", "world").lower()
HOOK_LABEL = env("HOOK_LABEL", "")   # optional pill above the hook text, e.g. "BREAKING"
SFX = env("SFX", "off").lower() == "on"   # whoosh at cuts + impact on the hook (off by default)
SFX_DB = float(env("SFX_DB", "-14"))

W, H, FPS = 1080, 1920, 30
MUSIC_LUFS = float(env("MUSIC_LUFS", "-32"))   # music bed loudness (voice ends up ~-14)


def date_label() -> str:
    """The date stamped on videos, like "25 DEC 2026": env DATE_LABEL (2026-12-25 or 25 Dec 2026), else today."""
    from datetime import datetime
    raw = env("DATE_LABEL")
    for fmt in ("%Y-%m-%d", "%d %b %Y", "%d %B %Y", "%d-%m-%Y", "%d/%m/%Y"):
        try:
            return datetime.strptime(raw, fmt).strftime("%d %b %Y").upper()
        except ValueError:
            pass
    if raw:
        print(f"  DATE_LABEL {raw!r} not understood, using today's date")
    return datetime.now().strftime("%d %b %Y").upper()


# ---- LANG per thread (for --lang both) --------------------------------------------------------------------------
# config.LANG is read everywhere. In --lang both the English script is written in a background thread while the
# Hindi video is rendered, so that one thread gets its own LANG (thread_lang("en")); every other thread, including
# render worker threads, keeps using the shared value.
import sys as _sys
import threading as _threading
import types as _types

_tl = _threading.local()


class _Config(_types.ModuleType):
    @property
    def LANG(self):
        own = getattr(_tl, "lang", None)
        return own if own else self.__dict__["_LANG"]

    @LANG.setter
    def LANG(self, value):
        if getattr(_tl, "lang", None):
            _tl.lang = value
        else:
            self.__dict__["_LANG"] = value


def thread_lang(value: str) -> None:
    """Give the calling thread its own LANG."""
    _tl.lang = value


_LANG = globals().pop("LANG")
_sys.modules[__name__].__class__ = _Config


# ---- numbers spoken in English (Hindi videos whose caption language is Hinglish or English) -------------------
NUM_EN = False   # set by generate.py --caption hinglish|english


def numbers_rule(lang: str | None = None) -> str:
    """Extra writer rule for Hindi scripts when numbers must be spoken in English."""
    if (lang or LANG) != "hi" or not NUM_EN:  # noqa: F821  (LANG is provided by the module class)
        return ""
    return ("\nNUMBERS (only numbers, nothing else): the narration stays in HINDI written in Devanagari exactly as the "
            "LANGUAGE rule says. Only the numbers inside the Hindi sentences are said the English way, written as English "
            "words in Latin letters: \"Apple ने eight point five billion dollars की डील की\", \"forty-eight घंटे में\", "
            "\"twenty twenty-six तक\", \"fifteen percent तेज़\". Never Hindi number words (पांच, अड़तालीस, सौ, हज़ार, "
            "लाख, करोड़) and never digits.")
