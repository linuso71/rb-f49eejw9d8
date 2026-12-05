"""Narration via edge-tts with per-word timestamps (used for word-by-word captions)."""
from __future__ import annotations

import asyncio
import json
import re
import subprocess
from pathlib import Path

import edge_tts

from . import config


def duration(path: Path) -> float:
    out = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "json", str(path)],
        capture_output=True, text=True, check=True,
    ).stdout
    return float(json.loads(out)["format"]["duration"])


async def _speak(text: str, mp3: Path, voice: str | None = None, rate: str | None = None,
                 pitch: str | None = None) -> list[dict]:
    comm = edge_tts.Communicate(
        text, voice or config.VOICES[config.LANG], rate=rate or config.TTS_RATE, pitch=pitch or config.TTS_PITCH,
        boundary="WordBoundary",
    )
    words = []
    with open(mp3, "wb") as f:
        async for chunk in comm.stream():
            if chunk["type"] == "audio":
                f.write(chunk["data"])
            elif chunk["type"] == "WordBoundary":
                words.append({
                    "w": chunk["text"],
                    "start": chunk["offset"] / 1e7,
                    "end": (chunk["offset"] + chunk["duration"]) / 1e7,
                })
    return words


def estimate_words(text: str, total: float) -> list[dict]:
    """Fallback timings if the engine gave no boundaries: spread by word length."""
    ws = text.split()
    weights = [len(w) + 2 for w in ws]
    t, out = 0.05, []
    for w, k in zip(ws, weights):
        d = (total - 0.1) * k / sum(weights)
        out.append({"w": w, "start": t, "end": t + d * 0.9})
        t += d
    return out


def attach_punctuation(text: str, words: list[dict]) -> list[dict]:
    """edge-tts boundaries drop punctuation; map them back onto the script's tokens."""
    toks = text.split()
    norm = lambda s: re.sub(r"[^\w\u0900-\u097F]|[\u0964\u0965]", "", s.lower())  # keep Devanagari marks
    i = 0
    for wd in words:
        target = norm(wd["w"])
        for j in range(i, min(i + 4, len(toks))):
            if norm(toks[j]).startswith(target) or target.startswith(norm(toks[j])):
                wd["w"] = toks[j]
                i = j + 1
                break
    return words


def synth_scenes(scenes: list[dict], workdir: Path) -> list[dict]:
    """Writes scene_N.mp3, returns [{audio, dur, words}] per scene."""
    out = []
    for i, sc in enumerate(scenes):
        mp3 = workdir / f"scene_{i}.mp3"
        for attempt in range(3):
            try:
                words = asyncio.run(_speak(sc["say"], mp3, sc.get("voice"), sc.get("rate"), sc.get("pitch")))
                break
            except Exception as e:
                print(f"  ! tts attempt {attempt + 1}: {e}")
                if attempt == 2:
                    raise
        dur = duration(mp3)
        words = attach_punctuation(sc["say"], words) if words else estimate_words(sc["say"], dur)
        out.append({"audio": mp3, "dur": dur, "words": words})
        print(f"  scene {i}: {dur:.1f}s, {len(words)} words")
    return out
