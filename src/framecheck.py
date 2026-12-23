"""Visual QA: sample frames from a video / folder / image and ask Gemini vision to flag glitches.

    uv run python -m src.framecheck PATH [--n 8] [--job JOB_DIR]     (exit 1 on any high-severity issue)
    from src.framecheck import check, job_scenes; check(path, scenes=job_scenes(job_dir)) -> dict
With scenes (a job's meta.json + captions.ass) it looks at 3 frames of every scene and also asks whether each scene
shows what the script says it should. The pipeline runs it only with FRAME_CHECK=1.
Never raises: on API failure returns {"ok": None, "error": ...}.
"""
import argparse
import base64
import json
import re
import subprocess
import sys
import tempfile
from pathlib import Path

import httpx

from . import config

IMG_EXT = {".png", ".jpg", ".jpeg", ".webp"}
WIDTH = 540

PROMPT = """You are a strict visual QA reviewer for short vertical cartoon/animated videos, checked just before publishing.
You get {n} frames in order. Frame k is labelled with its time in seconds (the text before each image).
Look carefully at every frame and report REAL, clearly visible glitches only. Checklist:
1. Characters with missing, blank, white/empty eyes (no pupils/irises), or eyes rolled up. Zoom mentally on every face: a face with plain white eye areas and no pupils is HIGH.
2. Distorted faces or anatomy (melted, extra/missing limbs, wrong proportions that look broken).
3. Body parts or clothes clipping through each other.
4. Jewellery (bangles, necklaces, earrings), props or weapons floating off the body, detached from the hand/ear/neck, or misplaced.
5. Characters cut off awkwardly at the frame edge (not just natural partial framing).
6. Characters overlapping each other confusingly.
7. Floating objects or characters not touching the ground when they should.
8. Green-screen fringes/halos around cutouts.
9. Empty or blank frames, or a scene that is mostly empty when it should show content.
10. Captions/subtitles unreadable, cut off, overlapping, or outside the frame; obvious spelling errors in any visible text.
11. For 3D/abstract/diagram scenes: objects intersecting or piled on top of each other, objects placed where they make no sense or off the intended layout, connecting lines that end in empty space, large dead/empty areas where the scene should show its subject, the subject too small or hard to make out (report as medium or high if most of the frame is empty or unclear).
12. Anything creepy, broken or off-model.
{scene_rules}Severity: high = viewers would immediately notice and it must be fixed before publishing (blank eyes, broken face, empty frame, detached jewellery, major clipping, unreadable captions); medium = noticeable flaw; low = minor nitpick.
Do NOT flag: stylised flat art style, simple backgrounds, intentional motion blur, characters naturally partly out of frame, or things you are unsure about (if unsure, use low).
Reply with ONLY strict JSON, no markdown:
{{"ok": true|false, "issues": [{{"frame_time": <seconds as number>, "severity": "high|medium|low", "what": "<short>", "where": "<position in frame / which character>"}}]}}
"ok" is false if there is any high or medium issue, otherwise true. Use an empty issues list if nothing is wrong."""


SCENE_RULES = """13. SCENE MATCH. Every frame is labelled with its scene number; this is what each scene should show:
{scenes}
Compare the frames of each scene with its narration and plan. Report as medium or high (start "what" with "scene mismatch:") when the main subject is missing or wrong, the place or time of day is clearly wrong, or the scene is mostly empty although it should show its subject. Different art style, simplified staging, extra background details and metaphors are fine.
14. FROZEN SCENE: if all frames of one scene look identical, report it as low.
Also rate EVERY scene honestly as a demanding art director would; add this key to the JSON:
"scenes": [{{"scene": <number>, "filled": 1-5, "clear": 1-5, "why": "<short>"}}]
filled: 5 = the picture is rich, subject large, surroundings complete; 3 = acceptable; 2 = big dead areas, small subject; 1 = mostly empty/black.
clear: 5 = a viewer with the sound off understands what is shown; 3 = roughly; 2 = objects are hard to recognise, cut off, badly placed or piled up; 1 = makes no sense.
"""


def _planned(scene):
    """One line of what a scene should show, from the script (any engine: 3D/2D world, diagram, picture)."""
    w = scene.get("world") or {}
    bits = []
    if isinstance(w, dict) and w:
        bits.append(f"place: {w.get('place', '?')}, time: {w.get('time', '?')}")
        for a in w.get("actors") or []:
            look = a.get("look") or {}
            bits.append(" ".join(str(x) for x in (a.get("id"), a.get("kind"), look.get("outfit"),
                                                  look.get("hold") and f"holding {look['hold']}") if x))
        if props := [str(q.get("type")) for q in w.get("props") or []]:
            bits.append("props: " + ", ".join(props))
    items = (scene.get("diagram") or {}).get("items") or []
    if names := [str(i.get("name") or i.get("sticker") or i.get("text") or i.get("id")) for i in items]:
        bits.append("items: " + ", ".join(names))
    prompt = str(scene.get("image_prompt") or "")
    if len(prompt.split()) > 2:                     # a real picture description, not just a tag like "world"
        bits.append(prompt)
    return "; ".join(bits)[:500]


def job_scenes(job_dir) -> list[dict]:
    """[{start, end, say, shows}] of a finished job folder."""
    from tools.blender.make_video import scene_starts
    job = Path(job_dir)
    scenes = json.loads((job / "meta.json").read_text(encoding="utf-8"))["script"]["scenes"]
    starts = scene_starts(job)
    ends = starts[1:] + [_duration(job / "final.mp4")]
    return [{"start": a, "end": b, "say": s.get("sub") or s.get("say", ""), "shows": _planned(s)}
            for a, b, s in zip(starts, ends, scenes)]


def _run(cmd):
    return subprocess.run(cmd, capture_output=True, check=True).stdout


def _duration(path):
    out = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)])
    return float(out.decode().strip())


def _jpeg(src, t=None):
    cmd = ["ffmpeg", "-v", "error"]
    if t is not None:
        cmd += ["-ss", f"{t:.3f}"]
    cmd += ["-i", str(src), "-frames:v", "1", "-vf", f"scale={WIDTH}:-2", "-q:v", "4", "-f", "image2pipe", "-vcodec", "mjpeg", "-"]
    return _run(cmd)


def _darkness(jpg) -> float:
    """Share of the picture that is nearly black (0-1)."""
    import io

    from PIL import Image
    h = Image.open(io.BytesIO(jpg)).convert("L").histogram()
    return sum(h[:24]) / sum(h)


def _dark_scenes(frames, scenes):
    """Gemini forgives big black areas, so measure them. Night scenes of good videos stay under ~55%."""
    out = []
    for i, s in enumerate(scenes, 1):
        d = [_darkness(j) for t, j in frames if s["start"] <= t < s["end"]]
        if d and min(d) > 0.7:
            out.append({"frame_time": round((s["start"] + s["end"]) / 2, 2), "severity": "medium", "where": f"scene {i}",
                        "what": f"mostly empty: {round(100 * sum(d) / len(d))}% of the picture is nearly black"})
    return out


def sample_frames(path, n=8, scene_times=None):
    """-> list of (time_seconds, jpeg_bytes)."""
    p = Path(path)
    if p.is_dir():
        files = sorted(f for f in p.iterdir() if f.suffix.lower() in IMG_EXT)
        if not files:
            raise ValueError(f"no images in {p}")
        idx = sorted({round(i * (len(files) - 1) / max(n - 1, 1)) for i in range(min(n, len(files)))})
        return [(float(i), _jpeg(files[i])) for i in idx]
    if p.suffix.lower() in IMG_EXT:
        return [(0.0, _jpeg(p))]
    dur = _duration(p)
    times = [dur * (i + 0.5) / n for i in range(n)]
    for s in scene_times or []:
        a, b = (s if isinstance(s, (list, tuple)) else (s, None))
        times.append(a + 0.1)
        if b is not None:
            times.append(max(b - 0.15, 0))
    times = sorted({round(min(max(t, 0), max(dur - 0.1, 0)), 2) for t in times})
    return [(t, _jpeg(p, t)) for t in times]


def _parse(text):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.M).strip()
    d = json.loads(text)
    if not isinstance(d, dict) or not isinstance(d.get("issues"), list):
        raise ValueError("bad shape")
    issues = []
    for i in d["issues"]:
        sev = str(i.get("severity", "low")).lower()
        issues.append({"frame_time": i.get("frame_time"), "severity": sev if sev in ("high", "medium", "low") else "low",
                       "what": str(i.get("what", "")), "where": str(i.get("where", ""))})
    for sc in d.get("scenes") or []:                # weak scenes count as issues even when no single glitch was named
        try:
            low = min(int(sc["filled"]), int(sc["clear"]))
        except (KeyError, TypeError, ValueError):
            continue
        if low <= 2:
            issues.append({"frame_time": None, "severity": "high" if low == 1 else "medium", "where": f"scene {sc.get('scene')}",
                           "what": f"weak scene (filled {sc['filled']}/5, clear {sc['clear']}/5): {sc.get('why', '')}"})
    ok = not any(i["severity"] in ("high", "medium") for i in issues)
    return {"ok": ok, "issues": issues, **({"scenes": d["scenes"]} if d.get("scenes") else {})}


def _ask(parts):
    """One generateContent call; quota/overload -> fallback model, other key. Returns text."""
    last = None
    for key in config.GEMINI_KEYS:
        for model in (config.GEMINI_MODEL, config.GEMINI_FALLBACK_MODEL):
            try:
                r = httpx.post(
                    f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                    headers={"x-goog-api-key": key},
                    json={"contents": [{"parts": parts}],
                          "generationConfig": {"temperature": 0.2, "responseMimeType": "application/json"}},
                    timeout=180)
                if r.status_code == 429 or r.status_code >= 500:
                    last = RuntimeError(f"{model}: HTTP {r.status_code}")
                    continue
                r.raise_for_status()
                cand = r.json()["candidates"][0]
                return "".join(p.get("text", "") for p in cand["content"]["parts"] if not p.get("thought"))
            except Exception as e:  # noqa: BLE001
                last = RuntimeError(f"{model}: {type(e).__name__}")
    raise last or RuntimeError("no Gemini key")


def check(path, n=8, scene_times=None, scenes=None) -> dict:
    """scenes: from job_scenes(); path must then be that job's video (same timing)."""
    try:
        rules, scene_of = "", lambda t: ""
        if scenes:
            frames, last = [], _duration(path) - 0.2      # a re-made video can be a little shorter than its source
            for s in scenes:                        # early, middle, late: the edges may sit inside a transition
                for k in (0.12, 0.5, 0.88):
                    t = round(min(s["start"] + (s["end"] - s["start"]) * k, last), 2)
                    frames.append((t, _jpeg(path, t)))
            rules = SCENE_RULES.format(scenes="\n".join(
                f"Scene {i}: narration: {s['say'][:300]}" + (f" | plan: {s['shows']}" if s["shows"] else "")
                for i, s in enumerate(scenes, 1)))
            scene_of = lambda t: f" (scene {max(1, sum(s['start'] <= t for s in scenes))})"  # noqa: E731
        else:
            frames = sample_frames(path, n, scene_times)
        parts = [{"text": PROMPT.format(n=len(frames), scene_rules=rules)}]
        for t, jpg in frames:
            parts.append({"text": f"Frame at {t:.2f}s{scene_of(t)}:"})
            parts.append({"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(jpg).decode()}})
        err = None
        for attempt in range(2):
            text = _ask(parts)
            try:
                res = _parse(text)
                if scenes and (dark := _dark_scenes(frames, scenes)):
                    res["issues"] += dark
                    res["ok"] = False
                res["frames_checked"] = [t for t, _ in frames]
                return res
            except Exception as e:  # noqa: BLE001
                err = f"malformed reply: {e}"
        return {"ok": None, "error": err}
    except Exception as e:  # noqa: BLE001
        return {"ok": None, "error": str(e)[:300]}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("path")
    ap.add_argument("--n", type=int, default=8)
    ap.add_argument("--job", help="job folder with meta.json, captions.ass, final.mp4: check scene by scene")
    a = ap.parse_args(argv)
    res = check(a.path, a.n, scenes=job_scenes(a.job) if a.job else None)
    print(json.dumps(res, indent=2, ensure_ascii=False))
    return 1 if any(i["severity"] == "high" for i in res.get("issues", [])) else 0


if __name__ == "__main__":
    sys.exit(main())
