"""Build an animated music-video reel from a finished song (e.g. ACE-Step) + lyrics + a choreography spec.

Spec (JSON):
{
  "audio": "out/song_tests/hathi_dada_hi_take1.wav", "lang": "hi", "lyrics": "...one line per lyric line...",
  "title", "caption", "hashtags", "label", "hook_text",
  "characters": {"elephant": "cute cartoon baby elephant ..."},   # 4-pose dancing sheets
  "stickers": {"drum": "..."},                                      # single props
  "backgrounds": {"jungle": "..."},
  "lines": [ {"bg": "jungle", "ambient": "notes",
              "cast": [{"char": "elephant", "x": 50, "y": 48, "w": 56, "enter": "pop"}],
              "pop": [{"match": "झूम", "text": "झूम!", "burst": "confetti"}],
              "items": [...raw diagram items...]}, ...one per lyric line ],
  "outro": {...same shape, used after the last line if the song continues...}
}
"""
from __future__ import annotations

import re
import subprocess
import wave
from pathlib import Path

import numpy as np

from . import config, songsync

POP_X = [22, 50, 78]
POP_COLORS = ["red", "yellow", "green", "pink", "cyan", "orange"]


def _dur(path) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


def _q(t: float) -> float:
    return round(t * config.FPS) / config.FPS


def _clean(w: str) -> str:
    return re.sub(r"[^\wऀ-ॿ]", "", w.lower())


def _items(ch: dict, words: list[dict]) -> list[dict]:
    items = []
    for k, c in enumerate(ch.get("cast", [])):
        it = {"id": c.get("id", f"c{k}_{c['char']}"), "type": "sticker", "sticker": c["char"],
              "x": c.get("x", 50), "y": c.get("y", 48), "w": c.get("w", 44), "on": c.get("on", 0.0),
              "motion": c.get("motion", "beat"), "dance": c.get("dance", True),
              "dance_speed": c.get("dance_speed", 1)}
        for key in ("enter", "move_on", "move_to", "hide_on", "flip"):
            if key in c:
                it[key] = c[key]
        items.append(it)
    n = 0
    for p in ch.get("pop", []):
        for w in words:
            if _clean(w["w"]).startswith(_clean(p["match"])):
                x = POP_X[n % 3]
                items.append({"type": "text", "text": p.get("text", w["w"]), "x": x, "y": p.get("y", 88),
                              "size": p.get("size", "xl"), "color": POP_COLORS[n % len(POP_COLORS)],
                              "on": round(w["start"], 3)})
                if p.get("burst"):
                    items.append({"type": "burst", "x": x, "y": p.get("y", 88) - 8, "on": round(w["start"], 3),
                                  "kind": p["burst"], "color": "yellow", "count": 14})
                n += 1
    items += ch.get("items", [])
    return items


def build(spec: dict, wd: Path) -> tuple[dict, list[dict]]:
    """Returns (script for render.render, voice list with silent audio + word timings per scene)."""
    src = Path(spec["audio"])
    song = wd / "song.wav"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-ar", "44100", "-ac", "2", str(song)], check=True)
    total = _q(_dur(song))
    print("  detecting beats…")
    bpm, beat_times = songsync.beats(str(song), spec.get("bpm_hint"))
    print(f"  {bpm:.1f} BPM")
    print("  syncing lyrics…")
    lines = songsync.lyric_timings(str(song), spec["lyrics"], spec.get("lang", config.LANG))
    choreo = spec.get("lines", [])
    if len(choreo) < len(lines):
        choreo = choreo + [choreo[-1] if choreo else {}] * (len(lines) - len(choreo))

    # scene boundaries: each line starts its scene slightly before its first sung word
    bounds, chs, line_words = [], [], []
    first = _q(max(0.0, lines[0]["words"][0]["start"] - 0.12))
    if first > 1.2:
        bounds.append(0.0)
        chs.append(spec.get("intro") or choreo[0])
        line_words.append([])
    for li, L in enumerate(lines):
        st = 0.0 if (li == 0 and not bounds) else _q(max(L["words"][0]["start"] - 0.12, (bounds[-1] + 0.5) if bounds else 0))
        bounds.append(st)
        chs.append(choreo[li])
        line_words.append(L["words"])
    last_end = lines[-1]["words"][-1]["end"]
    if spec.get("outro") and total - last_end > 1.8:
        bounds.append(_q(last_end + 0.35))
        chs.append(spec["outro"])
        line_words.append([])
    bounds.append(total)

    silent = wd / "silence.wav"
    with wave.open(str(silent), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(24000)
        w.writeframes(np.zeros(2400, dtype=np.int16).tobytes())

    scenes, voice = [], []
    for i in range(len(chs)):
        s0, s1 = bounds[i], bounds[i + 1]
        words = [{"w": w["w"], "start": max(0.0, w["start"] - s0), "end": max(0.05, w["end"] - s0)}
                 for w in line_words[i]]
        ch = chs[i]
        dg = {"items": _items(ch, words), "bg": ch.get("bg"), "ambient": ch.get("ambient", "notes")}
        scenes.append({"say": " ".join(w["w"] for w in words) or "…", "diagram": dg,
                       "emphasis": [p["match"] for p in ch.get("pop", [])]})
        voice.append({"audio": silent, "dur": round(s1 - s0, 6), "words": words})

    script = {
        "topic": spec.get("title", "song"), "style": "cartoon", "mood": "fun",
        "label": spec.get("label", "KIDS SONG"), "title": spec.get("title", ""),
        "hook_text": spec.get("hook_text", ""), "caption": spec.get("caption", ""),
        "hashtags": spec.get("hashtags", []),
        "characters": spec.get("characters", {}), "stickers": spec.get("stickers", {}),
        "backgrounds": spec.get("backgrounds", {}),
        "song": {"bpm": bpm, "beat0": float(beat_times[0]) if len(beat_times) else 0.0, "track": str(song),
                 "backing_db": 0, "credit": spec.get("credit", "")},
        "scenes": scenes,
    }
    return script, voice
