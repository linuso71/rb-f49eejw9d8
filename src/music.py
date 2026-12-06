"""Background music: a random file from assets/music, or a generated royalty-free synth bed."""
from __future__ import annotations

import random
import wave

import numpy as np

from . import config

SR = 44100
BPM = 96
# Am - F - C - G, as MIDI notes
PROGRESSION = [(57, 60, 64), (53, 57, 60), (48, 52, 55), (55, 59, 62)]


def _hz(m: int) -> float:
    return 440.0 * 2 ** ((m - 69) / 12)


def synth_bed(seconds: float = 64.0) -> np.ndarray:
    n = int(seconds * SR)
    t = np.arange(n) / SR
    out = np.zeros(n)
    beat = 60 / BPM
    bar = beat * 4
    rng = np.random.default_rng(7)

    # pads: one chord per bar, soft attack/release, slightly detuned
    for b in range(int(seconds / bar) + 1):
        s, e = int(b * bar * SR), min(n, int((b + 1) * bar * SR))
        if s >= n:
            break
        tt = t[s:e] - t[s]
        env = np.minimum(1, tt / 0.6) * np.minimum(1, (bar - tt) / 0.5)
        chord = PROGRESSION[b % len(PROGRESSION)]
        sig = np.zeros(e - s)
        for m in chord:
            for det in (-0.12, 0.12):
                f = _hz(m + 12) * (1 + det / 100)
                sig += np.sin(2 * np.pi * f * tt) * 0.12
        sig += np.sin(2 * np.pi * _hz(chord[0] - 12) * tt) * 0.22  # sub bass
        out[s:e] += sig * env

    # soft kick on 1 and 3, hats on off-beats
    kick_len = int(0.25 * SR)
    kt = np.arange(kick_len) / SR
    kick = np.sin(2 * np.pi * (50 + 70 * np.exp(-kt * 30)) * kt) * np.exp(-kt * 14) * 0.55
    hat_len = int(0.04 * SR)
    hat = rng.standard_normal(hat_len) * np.exp(-np.arange(hat_len) / SR * 120) * 0.05
    hat = np.diff(hat, prepend=0)  # crude high-pass
    for k in range(int(seconds / beat)):
        p = int(k * beat * SR)
        if k % 2 == 0 and p + kick_len < n:
            out[p:p + kick_len] += kick
        q = int((k + 0.5) * beat * SR)
        if q + hat_len < n:
            out[q:q + hat_len] += hat

    out = np.tanh(out * 1.2)
    return out / np.max(np.abs(out)) * 0.8


# Kevin MacLeod / incompetech.com — CC BY 4.0: free incl. commercial use, credit required (added to caption).
INCOMPETECH = "https://incompetech.com/music/royalty-free/mp3-royaltyfree/"
LIBRARY = {
    "news": ["Investigations", "Aitech", "Cyborg Ninja", "Ether Vox", "Voxel Revolution", "Space Fighter Loop"],
    "topic": ["Chill Wave", "Cool Vibes", "Digital Lemonade", "Tech Talk", "Deliberate Thought", "Wallpaper",
              "Inspired"],
    "fun": ["Fluffing a Duck", "Monkeys Spinning Monkeys", "Sneaky Snitch", "Hyperfun", "Carefree", "Wholesome",
            "Pixel Peeker Polka - faster"],
    # learning / system-design explainers: calm, steady, lo-fi-ish beds that never fight the teacher's voice
    "learn": ["Tech Talk", "Deliberate Thought", "Chill Wave", "Cool Vibes", "Digital Lemonade", "Wallpaper",
              "Airport Lounge", "Lobby Time", "Backbay Lounge", "Floating Cities"],
}


def pick_track(seed: str, mood: str = "news"):
    """Return (path, credit). Your own files in assets/music/ win; else a mood-matched incompetech track;
    else the generated synth bed."""
    config.MUSIC_DIR.mkdir(parents=True, exist_ok=True)
    rnd = random.Random(seed)
    own = [p for p in config.MUSIC_DIR.iterdir()
           if p.suffix.lower() in {".mp3", ".wav", ".m4a", ".ogg"} and not p.name.startswith("_")]
    if own:
        return rnd.choice(sorted(own)), ""
    title = rnd.choice(LIBRARY.get(mood, LIBRARY["news"]))
    path = fetch_track(title)
    if path is None:
        return synth_bed_file(), ""
    return path, credit_for([title])


def credit_for(titles: list[str]) -> str:
    names = ", ".join(f'"{t}"' for t in dict.fromkeys(titles))
    return f"Music: {names} by Kevin MacLeod (incompetech.com), CC BY 4.0"


def fetch_track(title: str):
    cache = config.MUSIC_DIR / "_cache" / f"{title}.mp3"
    if not cache.exists():
        try:
            import urllib.parse

            import httpx

            r = httpx.get(INCOMPETECH + urllib.parse.quote(title) + ".mp3", timeout=60, follow_redirects=True)
            r.raise_for_status()
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_bytes(r.content)
        except Exception as e:
            print(f"  ! music download failed for {title}: {e}")
            return None
    return cache


def _energy_start(path, min_t: float = 1.5) -> float:
    """First point where the track is properly playing (skips quiet intros)."""
    import subprocess
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", "8000", "-f", "s16le", "-"],
                         capture_output=True).stdout
    a = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768
    if len(a) < 16000:
        return 0.0
    rms = np.sqrt(np.convolve(a ** 2, np.ones(4000) / 4000, mode="valid")[::4000])  # 0.5 s windows
    target = 0.7 * np.percentile(rms, 90)
    for k, v in enumerate(rms):
        if k * 0.5 >= min_t and v >= target:
            return max(0.0, k * 0.5 - 0.25)
    return 0.0


def soundtrack(cues: list[dict], scene_starts: list[float], total: float, out_path, lufs: float):
    """Stitch mood sections: each cue = {"scene": i, "track": title, "offset": s|"auto"}.
    Sections are levelled to the same loudness and crossfade at the boundaries. Returns (path, credit)."""
    import subprocess
    cues = sorted(cues, key=lambda c: c["scene"])
    ins, parts, titles = [], [], []
    xf = 0.8
    for k, c in enumerate(cues):
        path = fetch_track(c["track"])
        if path is None:
            continue
        start = scene_starts[min(c["scene"], len(scene_starts) - 1)] if k else 0.0
        end = scene_starts[cues[k + 1]["scene"]] if k + 1 < len(cues) else total
        dur = max(0.5, end - start)
        off = c.get("offset", "auto")
        off = _energy_start(path) if off == "auto" else float(off)
        n = len(ins) // 2
        ins += ["-i", str(path)]
        fin = 0.05 if k == 0 else 0.4
        parts.append(
            f"[{n}:a]aresample=44100,aformat=channel_layouts=mono,atrim={off:.2f}:{off + dur + xf:.2f},"
            f"asetpts=PTS-STARTPTS,loudnorm=I={lufs}:TP=-8:LRA=7,afade=t=in:d={fin},"
            f"afade=t=out:st={max(0.0, dur):.2f}:d={xf},adelay={int(start * 1000)}[m{n}]"
        )
        titles.append(c["track"])
    n = len(parts)
    filt = ";".join(parts) + ";" + "".join(f"[m{i}]" for i in range(n)) + \
        f"amix=inputs={n}:duration=longest:normalize=0,atrim=0:{total:.3f}[out]"
    p = subprocess.run(["ffmpeg", "-y", "-v", "error", *ins, "-filter_complex", filt, "-map", "[out]", str(out_path)],
                       capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(p.stderr[-1500:])
    return out_path, credit_for(titles)


def synth_bed_file():
    bed = config.MUSIC_DIR / "_synth_bed.wav"
    if not bed.exists():
        data = (synth_bed() * 32767).astype(np.int16)
        with wave.open(str(bed), "wb") as w:
            w.setnchannels(1)
            w.setsampwidth(2)
            w.setframerate(SR)
            w.writeframes(data.tobytes())
    return bed


# ---- sound effects -----------------------------------------------------------------

def _whoosh(dur: float = 0.45, seed: int = 0) -> np.ndarray:
    """Noise swept through a resonant band-pass: the classic transition whoosh."""
    n = int(dur * SR)
    rng = np.random.default_rng(seed)
    noise = rng.standard_normal(n)
    t = np.arange(n) / n
    freq = 300 + 3500 * np.sin(np.pi * t) ** 2          # sweep up then down
    out = np.zeros(n)
    y1 = y2 = 0.0
    for i in range(n):                                   # 2-pole resonator, coefficients per sample
        w = 2 * np.pi * freq[i] / SR
        r = 0.985
        y = noise[i] * (1 - r) + 2 * r * np.cos(w) * y1 - r * r * y2
        y2, y1 = y1, y
        out[i] = y
    env = np.sin(np.pi * t) ** 1.5
    out *= env
    return out / (np.max(np.abs(out)) + 1e-9) * 0.7


def _impact(dur: float = 0.9) -> np.ndarray:
    n = int(dur * SR)
    t = np.arange(n) / SR
    boom = np.sin(2 * np.pi * (38 + 90 * np.exp(-t * 18)) * t) * np.exp(-t * 4.5)
    crack = np.random.default_rng(3).standard_normal(n) * np.exp(-t * 40) * 0.35
    out = np.tanh((boom + crack) * 1.6)
    return out / np.max(np.abs(out)) * 0.9


def sfx_track(cuts: list[float], total: float, path, enabled: bool = True) -> None:
    """Impact at t=0 and a whoosh just before every scene cut, as one mono wav (silence if disabled)."""
    n = int(total * SR) + SR
    out = np.zeros(n)
    if enabled:
        hit = _impact()
        out[: len(hit)] += hit
    for k, c in enumerate(cuts if enabled else []):
        w = _whoosh(seed=k) * 0.8
        s = max(0, int((c - 0.22) * SR))
        e = min(n, s + len(w))
        out[s:e] += w[: e - s]
    out = np.clip(out, -1, 1)
    with wave.open(str(path), "wb") as wv:
        wv.setnchannels(1)
        wv.setsampwidth(2)
        wv.setframerate(SR)
        wv.writeframes((out * 32767).astype(np.int16).tobytes())
