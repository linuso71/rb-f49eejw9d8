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


def _trim(src: Path, dst: Path) -> None:
    """Trim leading/trailing silence and normalise to 24 kHz mono wav."""
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-i", str(src), "-af",
                    "silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.05,"
                    "areverse,silenceremove=start_periods=1:start_threshold=-45dB:start_silence=0.1,areverse",
                    "-ac", "1", "-ar", "24000", str(dst)], check=True)


USED: set = set()   # voice cache files used by this render (for the job's re-render bundle)


def parler_batch(jobs: list[dict], workdir: Path) -> bool:
    """Voice lines with Indic Parler-TTS via tools/parler_worker.py in its own venv. Returns success."""
    if not jobs:
        return True
    py = config.env("PARLER_PYTHON", str(config.ROOT / ".parler" / "bin" / "python"))
    if not Path(py).exists():
        print(f"  ! Indic Parler not installed ({py}); using edge-tts instead")
        parler_batch.error = f"Indic Parler not installed ({py})"
        return False
    jf = workdir / "parler_jobs.json"
    jf.write_text(json.dumps(jobs, ensure_ascii=False))
    print(f"  Indic Parler: {len(jobs)} lines (slow on CPU, please wait)…")
    p = subprocess.run([py, "-W", "ignore", str(config.ROOT / "tools" / "parler_worker.py"), str(jf)],
                       capture_output=True, text=True)
    for line in p.stdout.splitlines():
        if line.startswith("[parler]"):
            print("   ", line)
    if p.returncode != 0:
        print("  ! Indic Parler failed:", p.stderr.strip()[-600:])
        parler_batch.error = "Indic Parler crashed: " + p.stderr.strip()[-400:]
        return False
    return True


parler_batch.error = ""

TAG = re.compile(r"\[(laugh|chuckle|sigh|gasp|cough|clear throat|sniff|groan|shush)\]\s*", re.I)


def spoken(text: str) -> str:
    """Caption text: the line without Chatterbox sound tags like [laugh]."""
    return re.sub(r"\s{2,}", " ", TAG.sub("", text)).strip()


def chatterbox_batch(jobs: list[dict], workdir: Path) -> bool:
    """Voice lines with Chatterbox (realistic English, voice cloned from a short reference clip)
    via tools/chatterbox_worker.py in its own venv (tools/setup_chatterbox.sh). Returns success."""
    if not jobs:
        return True
    py = config.env("CHATTERBOX_PYTHON", str(config.ROOT / ".chatterbox" / "bin" / "python"))
    if not Path(py).exists():
        print(f"  ! Chatterbox not installed ({py}); using edge-tts instead")
        chatterbox_batch.error = f"Chatterbox not installed ({py})"
        return False
    jf = workdir / "chatterbox_jobs.json"
    jf.write_text(json.dumps(jobs, ensure_ascii=False))
    print(f"  Chatterbox: {len(jobs)} lines (CPU, please wait)…")
    p = subprocess.Popen([py, "-W", "ignore", str(config.ROOT / "tools" / "chatterbox_worker.py"), str(jf)],
                         stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
    for line in p.stdout:
        if line.startswith("[chatterbox"):
            print("   ", line.rstrip(), flush=True)
    err = p.stderr.read()
    if p.wait() != 0:
        print("  ! Chatterbox failed:", err.strip()[-600:])
        chatterbox_batch.error = "Chatterbox crashed: " + err.strip()[-400:]
        return False
    return True


chatterbox_batch.error = ""


def gemini_tts(text: str, voice: str, style: str, out: Path) -> bool:
    """One line with Gemini TTS (used for the 'foreigner' voice)."""
    import base64
    import wave

    import httpx
    if not config.GEMINI_API_KEY:
        return False
    import hashlib
    import shutil
    import time as _time
    cache = config.OUT / "_cache" / "voice" / ("gemini_" + hashlib.sha1(f"{text}|{voice}|{style}".encode()).hexdigest()[:16] + ".wav")
    if cache.exists():                     # voiced before: no API call (re-renders cost nothing)
        shutil.copy(cache, out)
        USED.add(cache)
        return True
    for attempt in range(4):
        ok, wait = _gemini_tts_once(text, voice, style, out)
        if ok:
            cache.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(out, cache)
            USED.add(cache)
            return True
        if not wait or attempt == 3:
            return False
        print(f"  … gemini tts busy (per-minute limit), waiting {wait}s")
        _time.sleep(wait)
    return False


def _gemini_tts_once(text: str, voice: str, style: str, out: Path) -> tuple[bool, int]:
    """One Gemini TTS call. Returns (ok, seconds_to_wait_before_retry or 0 = give up)."""
    import base64
    import wave

    import httpx
    try:
        r = httpx.post(
            f"https://generativelanguage.googleapis.com/v1beta/models/{config.env('GEMINI_TTS_MODEL', 'gemini-2.5-flash-preview-tts')}:generateContent",
            headers={"x-goog-api-key": config.GEMINI_API_KEY},
            json={"contents": [{"parts": [{"text": f"{style}: {text}"}]}],
                  "generationConfig": {"responseModalities": ["AUDIO"],
                                       "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": voice}}}}},
            timeout=120)
        if r.status_code == 429:
            daily = "PerDay" in r.text or "per day" in r.text.lower()
            print("  ! gemini tts: daily voice quota used up" if daily else "  ! gemini tts: 429 rate limit")
            return False, 0 if daily else 25
        r.raise_for_status()
        pcm = base64.b64decode(r.json()["candidates"][0]["content"]["parts"][0]["inlineData"]["data"])
        with wave.open(str(out), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(24000)
            w.writeframes(pcm)
        return True, 0
    except Exception as e:
        print(f"  ! gemini tts: {str(e)[:160]}")
        return False, 0


HI_LETTERS = {"A": "ए", "B": "बी", "C": "सी", "D": "डी", "E": "ई", "F": "एफ़", "G": "जी", "H": "एच", "I": "आई",
              "J": "जे", "K": "के", "L": "एल", "M": "एम", "N": "एन", "O": "ओ", "P": "पी", "Q": "क्यू", "R": "आर",
              "S": "एस", "T": "टी", "U": "यू", "V": "वी", "W": "डब्ल्यू", "X": "एक्स", "Y": "वाई", "Z": "ज़ेड"}
# ALL-CAPS words that are normally said as a word, not letter by letter
SAY_AS_WORD = {"OK", "NASA", "ISRO", "UNESCO", "RAM", "ROM", "LAN", "WAN", "PIN", "GIF", "SIM", "RADAR", "LASER"}


_ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen " \
        "seventeen eighteen nineteen".split()
_TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def _en_int(n: int) -> str:
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + ("-" + _ONES[n % 10] if n % 10 else "")
    if n < 1000:
        return _ONES[n // 100] + " hundred" + (" " + _en_int(n % 100) if n % 100 else "")
    for size, name in ((10 ** 12, "trillion"), (10 ** 9, "billion"), (10 ** 6, "million"), (1000, "thousand")):
        if n >= size:
            return _en_int(n // size) + " " + name + (" " + _en_int(n % size) if n % size else "")
    return str(n)


def _en_number(tok: str) -> str:
    """'48' -> forty-eight · '8.5' -> eight point five · '2026' -> twenty twenty-six · '1,200' -> one thousand two hundred"""
    t = tok.replace(",", "")
    if "." in t:
        a, b = t.split(".", 1)
        return _en_int(int(a or 0)) + " point " + " ".join(_ONES[int(c)] for c in b if c.isdigit())
    n = int(t)
    if "," not in tok and len(t) == 4 and 1100 <= n <= 2099 and not (2000 <= n <= 2009):   # a year
        hi, lo = divmod(n, 100)
        return _en_int(hi) + " " + ("hundred" if lo == 0 else ("oh " + _ONES[lo] if lo < 10 else _en_int(lo)))
    return _en_int(n)


def numbers_to_english(text: str) -> str:
    """For the VOICE only (Hindi videos with Hinglish / English captions): digits are read as English words."""
    import re as _re
    text = _re.sub(r"(\d+(?:,\d{2,3})*(?:\.\d+)?)\s*%", lambda m: _en_number(m.group(1)) + " percent", text)
    scale = {"k": "thousand", "m": "million", "mn": "million", "b": "billion", "bn": "billion", "t": "trillion",
             "thousand": "thousand", "million": "million", "billion": "billion", "trillion": "trillion"}
    unit = r"(?:\s*(billion|million|trillion|thousand)\b|(bn|mn|[kmbt])\b)?"
    text = _re.sub(r"[$]\s*(\d+(?:,\d{2,3})*(?:\.\d+)?)" + unit,
                   lambda m: _en_number(m.group(1)) + "".join(" " + scale[g.lower()] for g in m.groups()[1:] if g)
                   + " dollars", text, flags=_re.I)
    text = _re.sub(r"(\d+(?:,\d{2,3})*(?:\.\d+)?)(bn|mn|[kmbt])\b",            # 8.5B, 200M without a $ sign
                   lambda m: _en_number(m.group(1)) + " " + scale[m.group(2).lower()], text, flags=_re.I)
    return _re.sub(r"\d+(?:,\d{2,3})*(?:\.\d+)?", lambda m: " " + _en_number(m.group(0)) + " ", text).replace("  ", " ")


def voice_text(text: str, lang: str) -> str:
    """What the voice engine is given: acronyms spelled out, and (when asked) numbers in English."""
    if lang == "hi" and config.NUM_EN:
        text = numbers_to_english(text)
    return spell_acronyms(text, lang)


def spell_acronyms(text: str, lang: str) -> str:
    """For the VOICE only: say ALL-CAPS terms (TTL, API, CDN, DB…) letter by letter. Subtitles keep the original."""
    import re as _re

    def rep(m):
        w = m.group(0)
        if w in SAY_AS_WORD:
            return w
        if lang == "hi":
            return " ".join(HI_LETTERS[c] for c in w)
        return " ".join(w)            # English: "T T L"
    return _re.sub(r"(?<![A-Za-z])[A-Z]{2,6}(?![a-z])", rep, text)


def parler_lines(scenes: list[dict]) -> tuple[dict, list[dict]]:
    """Which scenes are voiced by Indic Parler: ({scene index: cache file}, [worker jobs for lines not cached yet]).
    The cache file name comes from the line + voice description, so any machine computes the same names
    (the GitHub workflow voices a video's lines on several machines at once and joins the files)."""
    import hashlib
    cache = config.OUT / "_cache" / "voice"
    cache.mkdir(parents=True, exist_ok=True)
    raw, jobs = {}, []
    for i, sc in enumerate(scenes):
        if sc.get("parler") and config.env("TTS_ENGINE", "parler") == "parler":
            key = hashlib.sha1((voice_text(sc["say"], config.LANG) + "|" + sc["parler"]).encode()).hexdigest()[:16]
            raw[i] = cache / f"parler_{key}.wav"   # already voiced before? the worker skips existing files
            if not raw[i].exists():
                jobs.append({"text": voice_text(sc["say"], config.LANG), "description": sc["parler"],
                             "out": str(raw[i])})
    return raw, jobs


def synth_scenes(scenes: list[dict], workdir: Path) -> list[dict]:
    """Voices every scene. Engines per scene: "parler" (Indic Parler description), "gemini_voice", else edge-tts.
    Writes scene_N.wav/mp3, returns [{audio, dur, words}] per scene."""
    import hashlib
    cache = config.OUT / "_cache" / "voice"
    raw, jobs = parler_lines(scenes)
    if jobs and not parler_batch(jobs, workdir):
        raise RuntimeError(f"Indic Parler failed, no backup voice is used: {parler_batch.error or 'unknown error'}")
    cb_jobs = []
    model = config.env("CHATTERBOX_MODEL", "turbo")
    for i, sc in enumerate(scenes):   # "chatterbox": {"ref": "assets/voices/host_f.wav", "exaggeration": 0.5}
        cb = sc.get("chatterbox")
        if cb and config.env("TTS_ENGINE", "parler") != "edge":
            ref = str((config.ROOT / cb["ref"]).resolve()) if cb.get("ref") else None
            ref_id = hashlib.sha1(Path(ref).read_bytes()).hexdigest()[:10] if ref and Path(ref).exists() else ""
            key = hashlib.sha1(f"{sc['say']}|{ref_id}|{model}|{cb.get('exaggeration', 0.5)}"
                               f"|{cb.get('seed', 7)}".encode()).hexdigest()[:16]
            raw[i] = cache / f"chatterbox_{key}.wav"
            if not raw[i].exists():
                cb_jobs.append({"text": sc["say"], "ref": ref, "out": str(raw[i]),
                                "exaggeration": cb.get("exaggeration", 0.5), "cfg": cb.get("cfg", 0.5),
                                "temperature": cb.get("temperature", 0.8), "seed": cb.get("seed", 7)})
    if cb_jobs and not chatterbox_batch(cb_jobs, workdir):
        raise RuntimeError(f"Chatterbox failed, no backup voice is used: {chatterbox_batch.error or 'unknown error'}")
    USED.update(p for p in raw.values() if Path(p).exists())
    USED.update(p for p in raw.values() if Path(p).exists())
    out = []
    for i, sc in enumerate(scenes):
        words = None
        audio = workdir / f"scene_{i}.wav"
        forced_edge = config.env("TTS_ENGINE", "parler") == "edge"      # an explicit choice, not a fallback
        wanted = ("edge" if forced_edge else "chatterbox" if sc.get("chatterbox") else
                  "parler" if sc.get("parler") and config.env("TTS_ENGINE", "parler") == "parler" else
                  "gemini" if sc.get("gemini_voice") else "edge")
        if wanted in ("parler", "chatterbox") and not (i in raw and Path(raw[i]).exists()):
            raise RuntimeError(f"scene {i + 1}: {wanted} produced no audio (no backup voice is used)")
        if i in raw and Path(raw[i]).exists():
            _trim(raw[i], audio)
            engine = "chatterbox" if sc.get("chatterbox") else "parler"
        elif sc.get("gemini_voice") and gemini_tts(voice_text(spoken(sc["say"]), config.LANG), sc["gemini_voice"],
                                                   sc.get("gemini_style", "Say"),
                                                   workdir / f"scene_{i}_raw.wav"):
            _trim(workdir / f"scene_{i}_raw.wav", audio)
            engine = "gemini"
        elif wanted == "gemini":
            raise RuntimeError(f"scene {i + 1}: Gemini TTS failed for voice {sc['gemini_voice']} (no backup voice is used)")
        else:
            engine = "edge"
            audio = workdir / f"scene_{i}.mp3"
            for attempt in range(3):
                try:
                    words = asyncio.run(_speak(voice_text(spoken(sc["say"]), config.LANG), audio, sc.get("voice"),
                                               sc.get("rate"), sc.get("pitch")))
                    break
                except Exception as e:
                    print(f"  ! tts attempt {attempt + 1}: {e}")
                    if attempt == 2:
                        raise
        dur = duration(audio)
        words = attach_punctuation(spoken(sc["say"]), words) if words else estimate_words(spoken(sc["say"]), dur)
        out.append({"audio": audio, "dur": dur, "words": words, "engine": engine, "wanted": wanted})
        flag = "" if engine == wanted else f"  <-- FALLBACK (wanted {wanted})"
        print(f"  scene {i}: {dur:.1f}s, {len(words)} words [{engine}]{flag}")
    return out


def voice_report(voice: list[dict], scenes: list[dict]) -> tuple[bool, str]:
    """(fallback_used, human-readable report) — which engine actually voiced each line."""
    fb = [i for i, v in enumerate(voice) if v.get("engine") != v.get("wanted")]
    lines = ["VOICE REPORT", "STATUS: " + ("FALLBACK VOICES USED on %d of %d lines" % (len(fb), len(voice))
                                          if fb else "OK - all lines used the intended voices"), ""]
    if fb and parler_batch.error:
        lines += ["Why: " + parler_batch.error, ""]
    if fb and chatterbox_batch.error:
        lines += ["Why: " + chatterbox_batch.error, ""]
    for i, (v, sc) in enumerate(zip(voice, scenes)):
        mark = "  <-- FALLBACK" if i in fb else ""
        lines.append(f"scene {i + 1:2d}: wanted {v.get('wanted'):6s} used {v.get('engine'):6s}{mark} | {sc['say'][:60]}")
    return bool(fb), "\n".join(lines) + "\n"
