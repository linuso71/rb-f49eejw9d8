"""Sync animation to a finished song: beat grid + per-word lyric timings.

Lyric timing: Whisper transcribes the song in short overlapping windows (singing over music confuses it, so its
words are often wrong but its *timings* are good). We then align the known lyrics to what it heard by sound
similarity (Hindi is transliterated to Latin first) with a monotonic sequence alignment, and interpolate any
words it missed between matched anchors.
"""
from __future__ import annotations

import difflib
import re
import subprocess

import numpy as np

_model = None


def _load(path: str, sr: int, vocal: bool) -> np.ndarray:
    af = ["-af", "pan=mono|c0=0.5*c0+0.5*c1,highpass=f=180,lowpass=f=5000,dynaudnorm"] if vocal else ["-ac", "1"]
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), *af, "-ar", str(sr), "-f", "f32le", "-"],
                         capture_output=True, check=True).stdout
    return np.frombuffer(raw, dtype=np.float32)


# ---- beats -----------------------------------------------------------------------------

def beats(path: str, bpm_hint: float | None = None) -> tuple[float, np.ndarray]:
    """Tempo (BPM) and beat times from a spectral-flux onset envelope + autocorrelation + phase search."""
    sr, hop = 22050, 512
    a = _load(path, sr, vocal=False)
    n_fft = 2048
    frames = 1 + (len(a) - n_fft) // hop
    win = np.hanning(n_fft).astype(np.float32)
    spec = np.abs(np.fft.rfft(np.stack([a[i * hop:i * hop + n_fft] * win for i in range(frames)]), axis=1))
    flux = np.maximum(0, np.diff(np.log1p(spec), axis=0)).sum(1)
    flux = (flux - flux.mean()) / (flux.std() + 1e-9)
    fps = sr / hop
    ac = np.correlate(flux, flux, mode="full")[len(flux) - 1:]
    lo, hi = int(fps * 60 / 180), int(fps * 60 / 70)  # 70–180 BPM
    lags = np.arange(lo, hi)
    score = ac[lo:hi] * np.exp(-0.5 * (np.log2(60 * fps / lags / (bpm_hint or 115)) / 0.6) ** 2)
    period = lags[int(np.argmax(score))]
    bpm = 60 * fps / period
    # best phase: sum of onset strength on the grid
    phases = [flux[p::period].sum() for p in range(period)]
    p0 = int(np.argmax(phases))
    times = (np.arange(p0, len(flux), period) + 1) / fps
    return float(bpm), times


# ---- lyrics -----------------------------------------------------------------------------

_DEV = {
    "अ": "a", "आ": "aa", "इ": "i", "ई": "ee", "उ": "u", "ऊ": "oo", "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "au",
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n", "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n", "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m", "य": "y", "र": "r", "ल": "l", "व": "v", "श": "sh",
    "ष": "sh", "स": "s", "ह": "h", "ा": "a", "ि": "i", "ी": "ee", "ु": "u", "ू": "oo", "े": "e", "ै": "ai",
    "ो": "o", "ौ": "au", "ं": "n", "ँ": "n", "ः": "h", "्": "", "़": "", "ृ": "ri", "ॉ": "o",
}


def translit(s: str) -> str:
    out = []
    for ch in s.lower():
        if ch in _DEV:
            out.append(_DEV[ch])
        elif ch.isascii() and ch.isalnum():
            out.append(ch)
    return "".join(out)


def _norm(s: str) -> str:
    s = translit(s)
    s = re.sub(r"(.)\1+", r"\1", s)          # collapse doubled letters
    return s.replace("aa", "a").replace("ee", "i").replace("oo", "u").replace("w", "v")


def transcribe(path: str, lang: str, prompt: str | None = None) -> list[tuple[str, float, float]]:
    global _model
    from faster_whisper import WhisperModel

    if _model is None:
        _model = WhisperModel("base", device="cpu", compute_type="int8")
    a = _load(path, 16000, vocal=True)
    sr, win, hop = 16000, 8.0, 5.0
    words: list[tuple[str, float, float]] = []
    s = 0.0
    while s < len(a) / sr - 1:
        seg = a[int(s * sr):int((s + win) * sr)]
        out, _ = _model.transcribe(seg, language=lang, word_timestamps=True, vad_filter=False, beam_size=5,
                                   condition_on_previous_text=False, no_speech_threshold=0.95,
                                   log_prob_threshold=None, initial_prompt=prompt)
        for x in out:
            for w in x.words:
                st = s + w.start
                if not words or st > words[-1][1] + 0.15:
                    words.append((w.word.strip(), st, s + w.end))
        s += hop
    return words


def align(lyric_words: list[str], heard: list[tuple[str, float, float]]) -> list[tuple[float, float]]:
    """Monotonic alignment (Needleman–Wunsch) on sound similarity; returns (start, end) for every lyric word."""
    A = [_norm(w) for w in lyric_words]
    B = [_norm(w) for w, _, _ in heard]
    n, m = len(A), len(B)
    sim = np.zeros((n, m))
    for i in range(n):
        for j in range(m):
            if A[i] and B[j]:
                sim[i, j] = difflib.SequenceMatcher(None, A[i], B[j]).ratio()
    gap = -0.15
    D = np.zeros((n + 1, m + 1))
    D[1:, 0] = gap * np.arange(1, n + 1)
    D[0, 1:] = gap * np.arange(1, m + 1)
    for i in range(1, n + 1):
        for j in range(1, m + 1):
            D[i, j] = max(D[i - 1, j - 1] + sim[i - 1, j - 1] - 0.35, D[i - 1, j] + gap, D[i, j - 1] + gap)
    i, j, match = n, m, {}
    while i > 0 and j > 0:
        if D[i, j] == D[i - 1, j - 1] + sim[i - 1, j - 1] - 0.35:
            if sim[i - 1, j - 1] >= 0.45:
                match[i - 1] = (heard[j - 1][1], heard[j - 1][2], sim[i - 1, j - 1])
            i, j = i - 1, j - 1
        elif D[i, j] == D[i - 1, j] + gap:
            i -= 1
        else:
            j -= 1
    # interpolate the words we couldn't match between their matched neighbours
    align.confidence = [match[k][2] if k in match else 0.0 for k in range(n)]
    times: list[tuple[float, float] | None] = [match[k][:2] if k in match else None for k in range(n)]
    known = [k for k in range(n) if times[k]]
    if not known:
        return [(0.5 + 0.45 * k, 0.5 + 0.45 * k + 0.35) for k in range(n)]
    for k in range(n):
        if times[k]:
            continue
        prev = max([q for q in known if q < k], default=None)
        nxt = min([q for q in known if q > k], default=None)
        if prev is not None and nxt is not None:
            f = (k - prev) / (nxt - prev)
            st = times[prev][0] + f * (times[nxt][0] - times[prev][0])
        elif prev is not None:
            st = times[prev][0] + 0.42 * (k - prev)
        else:
            st = max(0.0, times[nxt][0] - 0.42 * (nxt - k))
        times[k] = (st, st + 0.3)
    return [(float(a), float(b)) for a, b in times]


def lyric_timings(path: str, lyrics: str, lang: str) -> list[dict]:
    """[{line, words: [{w, start, end}]}] for each non-empty, non-[section] lyric line."""
    lines = [l.strip() for l in lyrics.splitlines() if l.strip() and not l.strip().startswith("[")]
    flat = [(li, w) for li, l in enumerate(lines) for w in l.split()]
    # two passes: unbiased (honest timings) + lyric-hinted (hears the right words more often); align to both
    # and keep, per word, the anchor from whichever pass matched it with higher similarity
    plain = transcribe(path, lang)
    hinted = transcribe(path, lang, prompt=" ".join(lines))
    heard = sorted(plain + hinted, key=lambda x: x[1])
    t = align([w for _, w in flat], heard)
    matched = len(heard)
    conf = align.confidence
    # 1. line starts: trust a line's start only if one of its first two words matched well
    first = {}
    k = 0
    for li, l in enumerate(lines):
        n_w = len(l.split())
        for q in range(n_w):  # earliest confidently matched word in the line locates its start
            if conf[k + q] >= 0.6:
                first[li] = t[k + q][0] - 0.38 * q
                break
        k += n_w
    counts = [len(l.split()) for l in lines]
    starts: list[float] = []
    for li in range(len(lines)):
        if li in first and (not starts or first[li] > starts[-1] + 0.25 * counts[li - 1]):
            starts.append(first[li])
            continue
        prev = starts[-1] if starts else None
        nxt_li = min([q for q in first if q > li], default=None)
        if prev is not None and nxt_li is not None:
            span = first[nxt_li] - prev
            w_before = counts[li - 1]
            w_total = sum(counts[li - 1:nxt_li])
            starts.append(prev + span * w_before / max(1, w_total))
        elif prev is not None:
            starts.append(prev + 0.45 * counts[li - 1])
        else:
            starts.append(max(0.0, (first[nxt_li] if nxt_li is not None else 1.0) - 0.45 * sum(counts[li:nxt_li or li + 1])))
    # 2. words: keep well-matched times that fall inside the line's slot, spread the rest evenly
    out = [{"line": l, "words": []} for l in lines]
    k = 0
    for li, l in enumerate(lines):
        ws = l.split()
        s0 = starts[li]
        s1 = starts[li + 1] - 0.2 if li + 1 < len(lines) else s0 + 0.45 * len(ws) + 0.6
        s1 = max(s1, s0 + 0.2 * len(ws))
        even = [s0 + (s1 - s0) * q / len(ws) for q in range(len(ws))]
        anchored = [t[k + q][0] if conf[k + q] >= 0.6 and s0 - 0.1 <= t[k + q][0] <= s1 else None
                    for q in range(len(ws))]
        for q in range(len(ws)):  # drop anchors that would cram the other words together
            if anchored[q] is not None and ((s1 - anchored[q]) < 0.15 * (len(ws) - q - 1)
                                            or (anchored[q] - s0) < 0.15 * q):
                anchored[q] = None
        times_l = []
        for q in range(len(ws)):
            if anchored[q] is not None:
                times_l.append(anchored[q])
                continue
            pq = max([x for x in range(q) if anchored[x] is not None], default=None)
            nq = min([x for x in range(q + 1, len(ws)) if anchored[x] is not None], default=None)
            a_t = anchored[pq] if pq is not None else s0
            a_i = pq if pq is not None else -1
            b_t = anchored[nq] if nq is not None else s1
            b_i = nq if nq is not None else len(ws)
            times_l.append(a_t + (b_t - a_t) * (q - a_i) / (b_i - a_i) if pq is not None or q else max(s0, even[q]))
        for q, w in enumerate(ws):
            st = times_l[q]
            en = times_l[q + 1] if q + 1 < len(ws) else min(s1, st + 0.6)
            out[li]["words"].append({"w": w, "start": float(st), "end": float(max(en - 0.02, st + 0.12))})
        k += len(ws)
    # keep words strictly increasing
    last = -1.0
    for L in out:
        for w in L["words"]:
            w["start"] = max(w["start"], last + 0.08)
            w["end"] = max(w["end"], w["start"] + 0.12)
            last = w["start"]
    print(f"  lyric sync: heard {matched} words for {len(flat)} lyric words")
    return out
