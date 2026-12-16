"""Caption language option (on-screen subtitles AND the post caption): hindi | hinglish | english.

"default" (or empty) keeps each video type's usual captions. Otherwise one LLM call writes, for every scene, the
subtitle line in the chosen language/script (scene["sub"], which render.py shows instead of the spoken words), plus
the post caption. When the chosen caption language is the narration's own language and script (Hindi captions on
a Hindi voice, English on English) the spoken words themselves are shown, so the timing is exact.
"""
from __future__ import annotations

import json
import re

from . import config

MODES = ("hindi", "hinglish", "english")
DESC = {
    "hindi": "Hindi in Devanagari script (keep brand / tech names like AI, Google, ChatGPT in English letters)",
    "hinglish": "Hinglish: Hindi words written in Roman/English letters, the way Indians text (e.g. 'Yeh AI sab "
                "kuch yaad rakhta hai'); keep English words as they are",
    "english": "simple, natural English",
}


def _prompt(lines: list[str], caption: str, mode: str, lang: str) -> str:
    numbered = "\n".join(f"{i}: {t}" for i, t in enumerate(lines))
    same_script = (mode == "hinglish" and lang == "hi")
    how = ("TRANSLITERATE each line (same words, Roman letters — not a translation)" if same_script
           else "TRANSLATE each line faithfully, keeping it short and spoken-sounding")
    return f"""A short video's narration is below, one line per scene ({'Hindi' if lang == 'hi' else 'English'}).
On-screen subtitles must be in {DESC[mode]}.
{how}. Keep names, numbers and facts exactly. Return the same number of lines, in the same order.
Also rewrite the post caption below in {DESC[mode]} — whatever language it is in now (keep its emojis and the
question at the end; no hashtags, no @handles).

NARRATION:
{numbered}

POST CAPTION:
{caption}

Return ONLY JSON: {{"subs": ["line 0", "line 1", ...], "caption": "..."}}"""


def apply(script: dict, mode: str | None, lang: str | None = None) -> dict:
    """Set subtitles + post caption for the chosen caption language. Safe: on any failure the video keeps its
    usual captions."""
    mode = (mode or "").strip().lower()
    if mode not in MODES:
        return script
    lang = lang or config.LANG
    scenes = script["scenes"]
    script["caption_mode"] = mode
    native = (mode == "hindi" and lang == "hi") or (mode == "english" and lang == "en")
    if mode == "english" and lang == "en":     # English video: captions and post caption already are English
        for sc in scenes:
            sc.pop("sub", None)
        print("  captions: english (spoken words)")
        return script
    need_subs = not native
    if mode == "hinglish" and lang == "hi" and all(sc.get("sub") and sc["sub"] != sc["say"] for sc in scenes):
        need_subs = False          # the writer already gave Roman transliterations
    from .script import PROVIDERS
    out = None
    for name in [p for p in config.LLM_ORDER if p in PROVIDERS]:
        try:
            from .tts import spoken
            raw = PROVIDERS[name](_prompt([spoken(sc["say"]) for sc in scenes], script.get("caption", ""), mode, lang))
            raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M)
            out = json.loads(raw)
            if need_subs and len(out.get("subs") or []) != len(scenes):
                raise ValueError(f"got {len(out.get('subs') or [])} subtitle lines for {len(scenes)} scenes")
            break
        except Exception as e:
            print(f"  ! captions ({name}): {str(e)[:160]}")
            out = None
    if native:
        for sc in scenes:          # show exactly what is spoken
            sc.pop("sub", None)
    elif need_subs and out:
        for sc, sub in zip(scenes, out["subs"]):
            if isinstance(sub, str) and sub.strip():
                sc["sub"] = sub.strip()
    elif need_subs:
        print(f"  ! captions: could not write {mode} subtitles; keeping the usual ones")
        script.pop("caption_mode", None)
    if out and isinstance(out.get("caption"), str) and out["caption"].strip():
        script["caption"] = out["caption"].strip()
    print(f"  captions: {mode} ({'spoken words' if native else 'subtitles + post caption'})")
    return script
