"""Turn TTS speech into a sung kids' song + generate an original backing track.

Script format (one scene = one bar or more):
  "song": {"bpm": 120, "voice": "hi-IN-SwaraNeural", "backing_db": -5},
  "scenes": [
    {"instrumental": true, "bars": 2, "chords": ["C", "G"], "bell": "E4 G4|A4|C5 C5|G4 ..."},
    {"tokens": [["शिमला", 1, "E4 G4"], ["मिर्च,", 1, "A4"], ["कच", 0.5, "C5"], ["-", 0.5], ["कच!", 1, "G4"]],
     "chords": ["C"]},
    ...
  ]
A token is [word, beats, notes]; notes are split evenly over the word's syllables, "-" is a rest,
"speak" keeps the word spoken (e.g. a final "YEAH!").
"""
from __future__ import annotations

import asyncio
import subprocess
import wave
from pathlib import Path

import numpy as np

from . import config, tts

SR_V = 24000   # TTS sample rate (vocals are processed here)
SR = 44100     # mix rate
NOTE = {"C": 0, "C#": 1, "D": 2, "D#": 3, "E": 4, "F": 5, "F#": 6, "G": 7, "G#": 8, "A": 9, "A#": 10, "B": 11}
CHORDS = {"C": ["C", "E", "G"], "G": ["G", "B", "D"], "Am": ["A", "C", "E"], "F": ["F", "A", "C"],
          "Dm": ["D", "F", "A"], "Em": ["E", "G", "B"], "D": ["D", "F#", "A"], "E": ["E", "G#", "B"]}


def hz(note: str) -> float:
    name, octave = note[:-1], int(note[-1])
    return 440.0 * 2 ** ((NOTE[name] + 12 * (octave + 1) - 69) / 12)


def midi_hz(name: str, octave: int) -> float:
    return hz(f"{name}{octave}")


# ---- vocals --------------------------------------------------------------------------

def _decode(mp3: Path, sr: int) -> np.ndarray:
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(mp3), "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.int16).astype(np.float64) / 32768


def sing_word(x: np.ndarray, notes: list[float], dur: float) -> np.ndarray:
    """WORLD vocoder: stretch the spoken word to `dur` seconds and force its pitch onto `notes`."""
    import pyworld as pw

    fp = 5.0
    x = np.ascontiguousarray(x)
    f0, sp, ap = pw.wav2world(x, SR_V, frame_period=fp)
    n = len(f0)
    if n < 3:
        return np.zeros(int(dur * SR_V))
    N = max(3, int(dur * 1000 / fp))
    # keep the first consonant natural (~40 ms), stretch the rest (mostly the vowel)
    keep = min(n - 2, 8)
    idx = np.concatenate([np.arange(keep), np.linspace(keep, n - 1, N - keep)]).round().astype(int)
    sp2, ap2, voiced = sp[idx], ap[idx], f0[idx] > 0
    if voiced.sum() < 3:  # whisper-ish word: give it a voice anyway
        voiced[:] = True
    t = np.arange(N) * fp / 1000
    # give each note an equal share of the *voiced* frames (syllable vowels), not of the clock time,
    # so a leading consonant like "sh" doesn't eat the first note
    cum = np.cumsum(voiced) / max(1, voiced.sum())
    which = np.minimum((cum * len(notes) - 1e-9).astype(int), len(notes) - 1)
    which = np.maximum(which, 0)
    target = np.array(notes, dtype=float)[which]
    # small glide between notes (edge-padded so word ends don't sag) + vibrato on longer notes
    padded = np.pad(target, (2, 2), mode="edge")
    target = np.convolve(padded, np.ones(4) / 4, mode="same")[2:-2]
    vib = np.where(t > 0.18, 0.22 * np.sin(2 * np.pi * 5.5 * t) * np.minimum(1, (t - 0.18) / 0.15), 0)
    target = target * 2 ** (vib / 12)
    f0_new = np.where(voiced, target, 0.0)
    y = pw.synthesize(np.ascontiguousarray(f0_new), np.ascontiguousarray(sp2), np.ascontiguousarray(ap2),
                      SR_V, frame_period=fp)
    env = np.ones(len(y))
    r = min(len(y) // 4, int(0.012 * SR_V))
    if r > 0:
        env[:r] = np.linspace(0, 1, r)
        env[-r:] = np.linspace(1, 0, r)
    return y * env


def _closing(mask: np.ndarray, gap: int) -> np.ndarray:
    """Fill unvoiced gaps shorter than `gap` frames (keeps a sung vowel continuous)."""
    m = mask.copy()
    idx = np.flatnonzero(mask)
    for a, b in zip(idx[:-1], idx[1:]):
        if 1 < b - a <= gap:
            m[a:b] = True
    return m


def sing_line(x: np.ndarray, bounds: list[dict], toks: list, spb: float, length: float) -> tuple[np.ndarray, list]:
    """Sing a whole line in ONE vocoder pass: legato between words, vowels land on the beat,
    consonants keep their natural speed, smooth pitch glides. Returns (audio, word timings)."""
    import pyworld as pw

    fp = 5.0
    fs = SR_V
    f0, sp, ap = pw.wav2world(np.ascontiguousarray(x), fs, frame_period=fp)
    F = len(f0)
    voiced_src = f0 > 0
    energy = sp.sum(1)
    quiet = int(np.argmin(energy[: max(2, min(F, 30))]))  # a silent frame from the lead-in
    sec = lambda fr: fr * fp / 1000

    # 1. per sung word: source frames + where its vowel starts/ends
    words = []
    k = 0
    pos = 0.0
    for ti, tok in enumerate(toks):
        beats = float(tok[1])
        if tok[0] == "-":
            pos += beats
            continue
        b = bounds[k]
        nxt = bounds[k + 1]["start"] if k + 1 < len(bounds) else sec(F)
        a = max(0, int((b["start"] - 0.02) * 1000 / fp))
        e = min(F - 1, int(min(nxt, b["end"] + 0.06) * 1000 / fp))
        vs = np.flatnonzero(voiced_src[a:e + 1])
        v0 = a + (vs[0] if len(vs) else 0)
        v1 = a + (vs[-1] if len(vs) else e - a)
        nxt_tok = toks[ti + 1] if ti + 1 < len(toks) else None
        words.append({"tok": tok, "a": a, "v0": v0, "v1": max(v1, v0 + 1), "e": max(e, v1 + 1),
                      "T": pos * spb, "beats": beats,
                      "legato": nxt_tok is not None and nxt_tok[0] != "-"})
        pos += beats
        k += 1

    # 2. timing knots (output seconds -> source frame)
    for i, w in enumerate(words):
        w["cons"] = min(0.06, sec(w["v0"] - w["a"]))       # onset consonant, sung *before* the beat
        w["tail"] = min(0.045, sec(w["e"] - w["v1"]))      # final consonant, kept short
    knots_t, knots_f = [0.0], [quiet]
    timing = []
    for i, w in enumerate(words):
        start = max(knots_t[-1] + 1e-3, w["T"] - w["cons"])
        if i + 1 < len(words) and w["legato"]:
            end = words[i + 1]["T"] - words[i + 1]["cons"]
        else:
            end = w["T"] + w["beats"] * spb * (0.9 if w["beats"] >= 1 else 0.8)
        end = max(end, w["T"] + 0.08)
        vowel_on = max(start + 1e-3, w["T"])
        vowel_off = max(vowel_on + 0.04, end - w["tail"])
        if knots_t[-1] < start - 1e-3:  # silence before this word (rest / line start)
            knots_t.append(start - 1e-3); knots_f.append(quiet)
        knots_t += [start, vowel_on, vowel_off, end]
        knots_f += [w["a"], w["v0"], w["v1"], w["e"]]
        w["start"], w["end"], w["von"], w["voff"] = start, end, vowel_on, vowel_off
        timing.append({"w": w["tok"][0], "start": w["T"], "end": end})
    if knots_t[-1] < length:
        knots_t += [knots_t[-1] + 1e-3, length]
        knots_f += [quiet, quiet]

    # 3. resample the spectral envelope along the warped time axis (log-domain interpolation)
    N = int(length * 1000 / fp)
    tt = np.arange(N) * fp / 1000
    src = np.interp(tt, knots_t, knots_f)
    lo = np.clip(np.floor(src).astype(int), 0, F - 1)
    hi = np.clip(lo + 1, 0, F - 1)
    fr = (src - lo)[:, None]
    sp_o = np.exp(np.log(sp[lo] + 1e-12) * (1 - fr) + np.log(sp[hi] + 1e-12) * fr)
    ap_o = ap[lo] * (1 - fr) + ap[hi] * fr

    # 4. pitch: notes spread over each word's vowel time, glides between, vibrato on long notes
    target = np.full(N, np.nan)
    voiced = np.zeros(N, bool)
    for w in words:
        if len(w["tok"]) > 2 and w["tok"][2] == "speak":
            m = (tt >= w["start"]) & (tt < w["end"])
            target[m] = np.interp(src[m], np.arange(F), np.where(voiced_src, f0, np.nan))
            voiced[m] = voiced_src[np.clip(src[m].round().astype(int), 0, F - 1)]
            continue
        notes = [hz(n) for n in str(w["tok"][2]).split()]
        m = (tt >= w["start"]) & (tt < w["end"])
        idx = np.flatnonzero(m)
        if not len(idx):
            continue
        # syllable notes split over the vowel span; onset consonant carries the first note
        span = np.clip((tt[idx] - w["von"]) / max(1e-3, w["voff"] - w["von"]), 0, 0.999)
        target[idx] = np.array(notes)[(span * len(notes)).astype(int)]
        vmask = voiced_src[np.clip(src[idx].round().astype(int), 0, F - 1)]
        vmask |= (tt[idx] >= w["von"]) & (tt[idx] < w["voff"])   # keep the sung vowel voiced
        voiced[idx] = vmask
        dur = w["voff"] - w["von"]
        if dur > 0.28:  # gentle vibrato after the note settles
            t_rel = tt[idx] - w["von"]
            ramp = np.clip((t_rel - 0.15) / 0.15, 0, 1)
            target[idx] *= 2 ** (0.25 * np.sin(2 * np.pi * 5.5 * t_rel) * ramp / 12)
    voiced = _closing(voiced, 8)
    # fill gaps in the contour and glide (~35 ms) between notes
    good = ~np.isnan(target)
    if good.any():
        target = np.interp(np.arange(N), np.flatnonzero(good), target[good])
        k = 7
        target = np.convolve(np.pad(target, (k, k), mode="edge"), np.ones(k) / k, mode="same")[k:-k]
    f0_o = np.where(voiced, target, 0.0)
    y = pw.synthesize(np.ascontiguousarray(f0_o), np.ascontiguousarray(sp_o), np.ascontiguousarray(ap_o),
                      fs, frame_period=fp)
    n = int(length * fs)
    y = np.pad(y, (0, max(0, n - len(y))))[:n]
    # soften every word's edges a little (no clicks at rests)
    env = np.ones(n)
    for w in words:
        for edge, up in ((w["start"], True), (w["end"], False)):
            c = int(edge * fs)
            r = int(0.012 * fs)
            if up and 0 <= c < n:
                env[c:min(n, c + r)] *= np.linspace(0, 1, min(n, c + r) - c)
            elif not up and 0 < c <= n:
                env[max(0, c - r):c] *= np.linspace(1, 0, c - max(0, c - r))
    return y * env, timing


def build_vocals(scenes: list[dict], spb: float, voice: str, wd: Path) -> tuple[list[np.ndarray], list[list[dict]]]:
    """Per scene: sung audio (exact scene length) + word timings for captions/animation cues."""
    audios, timings = [], []
    for i, sc in enumerate(scenes):
        length = (sc.get("bars", 1) * 4) * spb
        toks = sc.get("tokens") or []
        sung = [t for t in toks if t[0] != "-"]
        if not sung or sc.get("instrumental"):
            audios.append(np.zeros(int(length * SR_V)))
            timings.append([])
            continue
        mp3 = wd / f"sing_{i}.mp3"
        bounds = asyncio.run(tts._speak(" ".join(t[0] for t in sung), mp3, voice, "+0%", "+0Hz"))
        x = _decode(mp3, SR_V)
        if len(bounds) != len(sung):  # engine merged/split words: fall back to an even split
            L = len(x) / SR_V
            bounds = [{"start": L * k / len(sung), "end": L * (k + 1) / len(sung)} for k in range(len(sung))]
        y, words_t = sing_line(x, bounds, toks, spb, length)
        audios.append(y)
        timings.append(words_t)
    return audios, timings


def reverb(x: np.ndarray, sr: int, wet: float = 0.16, decay: float = 0.45) -> np.ndarray:
    """Small room reverb (exponentially decaying noise impulse) to blend the voice into the track."""
    n = int(decay * sr)
    t = np.arange(n) / sr
    ir = np.random.default_rng(5).standard_normal(n) * np.exp(-t * 6.0 / decay)
    ir[: int(0.012 * sr)] = 0  # pre-delay
    ir /= np.sqrt((ir ** 2).sum())
    from numpy.fft import irfft, rfft
    L = 1 << int(np.ceil(np.log2(len(x) + n)))
    wetsig = irfft(rfft(x, L) * rfft(ir, L), L)[: len(x)]
    return x * (1 - wet) + wetsig * wet * 2.2


# ---- backing track -------------------------------------------------------------------

def _pluck(freq: float, dur: float, bright: float = 0.5) -> np.ndarray:
    """Karplus-Strong plucked string (ukulele-ish)."""
    n = int(dur * SR)
    p = max(2, int(SR / freq))
    rng = np.random.default_rng(int(freq))
    buf = rng.uniform(-1, 1, p)
    out = np.zeros(n)
    for i in range(n):
        out[i] = buf[i % p]
        buf[i % p] = 0.5 * (buf[i % p] + buf[(i + 1) % p]) * (0.994 + 0.004 * bright)
    return out


def _bell(freq: float, dur: float) -> np.ndarray:
    t = np.arange(int(dur * SR)) / SR
    mod = np.sin(2 * np.pi * freq * 3.5 * t) * 1.8 * np.exp(-t * 6)
    return np.sin(2 * np.pi * freq * t + mod) * np.exp(-t * 4.5)


def _kick() -> np.ndarray:
    t = np.arange(int(0.3 * SR)) / SR
    return np.sin(2 * np.pi * (48 + 90 * np.exp(-t * 35)) * t) * np.exp(-t * 11)


def _clap() -> np.ndarray:
    t = np.arange(int(0.18 * SR)) / SR
    noise = np.random.default_rng(1).standard_normal(len(t))
    noise = np.diff(noise, prepend=0)
    env = np.exp(-t * 28) + 0.6 * np.exp(-((t - 0.012) ** 2) / 1e-5) + 0.5 * np.exp(-((t - 0.024) ** 2) / 1e-5)
    return noise * env * 0.5


def _hat() -> np.ndarray:
    t = np.arange(int(0.05 * SR)) / SR
    noise = np.diff(np.random.default_rng(2).standard_normal(len(t) + 1))
    return noise * np.exp(-t * 90) * 0.25


def build_backing(scenes: list[dict], spb: float) -> np.ndarray:
    total_beats = sum(sc.get("bars", 1) * 4 for sc in scenes)
    n = int((total_beats * spb + 1.5) * SR)
    drums, bass, chords, bell = (np.zeros(n) for _ in range(4))
    kick, clap, hat = _kick(), _clap(), _hat()
    pluck_cache: dict = {}

    def add(buf, sig, at, gain=1.0):
        s = int(at * SR)
        e = min(n, s + len(sig))
        if s < n:
            buf[s:e] += sig[: e - s] * gain

    beat0 = 0.0
    for sc in scenes:
        bars = sc.get("bars", 1)
        chs = sc.get("chords") or ["C"] * bars
        for b in range(bars):
            ch = chs[min(b, len(chs) - 1)]
            notes = CHORDS.get(ch, CHORDS["C"])
            bar_t = (beat0 + 4 * b) * spb
            for q in range(4):
                bt = bar_t + q * spb
                if q in (0, 2):
                    add(drums, kick, bt, 0.9)
                else:
                    add(drums, clap, bt, 0.55)
                add(drums, hat, bt + spb / 2, 0.6)
                add(drums, hat, bt, 0.3)
                # bass: root on the beat, octave pop on the and of 4
                f = midi_hz(notes[0], 2)
                t = np.arange(int(spb * 0.9 * SR)) / SR
                sig = (np.sin(2 * np.pi * f * t) + 0.3 * np.sin(4 * np.pi * f * t)) * np.exp(-t * 3)
                add(bass, sig, bt, 0.5)
                # ukulele strum on the off-beats
                for j, nm in enumerate(notes):
                    key = (nm, 4)
                    if key not in pluck_cache:
                        pluck_cache[key] = _pluck(midi_hz(nm, 4), 0.6)
                    add(chords, pluck_cache[key], bt + spb / 2 + j * 0.012, 0.22)
        # bell doubles the vocal melody (and plays the hook in instrumental scenes)
        if sc.get("bell"):
            pos = 0.0
            for chunk in sc["bell"].split("|"):
                ns = chunk.split()
                for nm in ns:
                    step = 1.0 / max(1, len(ns))
                    if nm != "-":
                        add(bell, _bell(hz(nm), 0.5), (beat0 + pos) * spb, 0.25)
                    pos += step
        pos = 0.0
        for tok in sc.get("tokens") or []:
            if tok[0] != "-" and len(tok) > 2 and tok[2] != "speak":
                ns = str(tok[2]).split()
                for k, nm in enumerate(ns):
                    add(bell, _bell(hz(nm), 0.4), (beat0 + pos + k * float(tok[1]) / len(ns)) * spb, 0.12)
            pos += float(tok[1])
        beat0 += 4 * bars
    mix = drums * 0.8 + bass * 0.7 + chords + bell
    # gentle lowpass on the whole bed (soft, kid-friendly)
    mix = np.convolve(mix, np.ones(3) / 3, mode="same")
    return mix / (np.max(np.abs(mix)) + 1e-9) * 0.85


def write_wav(path: Path, data: np.ndarray, sr: int) -> Path:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes((np.clip(data, -1, 1) * 32767).astype(np.int16).tobytes())
    return path


def make(script: dict, wd: Path) -> list[dict]:
    """Returns the `voice` list render.py expects (audio path, exact duration, word timings per scene)
    and writes backing.wav into wd."""
    song = script["song"]
    spb = 60.0 / song.get("bpm", 120)
    voice = song.get("voice") or config.VOICES[config.LANG]
    scenes = script["scenes"]
    print(f"  singing {sum(1 for s in scenes if not s.get('instrumental'))} lines…")
    audios, timings = build_vocals(scenes, spb, voice, wd)
    print("  composing backing track…")
    write_wav(wd / "backing.wav", build_backing(scenes, spb), SR)
    out = []
    full = reverb(np.concatenate(audios), SR_V)           # one continuous reverb tail across bars
    full = full / (np.max(np.abs(full)) + 1e-9) * 0.9
    cuts = np.cumsum([0] + [len(a) for a in audios])
    for i, words in enumerate(timings):
        a = full[cuts[i]:cuts[i + 1]]
        p = write_wav(wd / f"scene_{i}.wav", a, SR_V)
        out.append({"audio": p, "dur": len(a) / SR_V, "words": words})
    return out
