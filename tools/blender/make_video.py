"""Re-make an existing video's picture in Blender 3D, keeping its voice, music and captions.

    uv run python tools/blender/make_video.py SOURCE_VIDEO_DIR SHOTS_MODULE OUT_DIR [--samples 16] [--percent 100]

Scene timings come from the source captions (each scene's first spoken word). Every shot is rendered by its
own Blender process (tools/blender/run_shot.py), then ffmpeg joins the frames with the source audio and burns
the captions."""
import argparse
import json
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BLENDER = ROOT / "out" / "_tools" / "blender-5.3.1-linux-x64" / "blender"
FPS = 24


def _ts(s):
    h, m, x = s.split(":")
    return int(h) * 3600 + int(m) * 60 + float(x)


def scene_starts(src: Path) -> list[float]:
    """Start time of each scene: the first highlighted caption word of that scene."""
    scenes = json.loads((src / "meta.json").read_text())["script"]["scenes"]
    words = []
    for line in (src / "captions.ass").read_text(encoding="utf-8").splitlines():
        if not line.startswith("Dialogue:"):
            continue
        p = line.split(",", 9)
        hl = re.search(r"\{\\c&H00(?!FFFFFF)[0-9A-Fa-f]{6}&\}([^{\s]+)", p[9])
        if not hl:
            continue
        w = hl.group(1)
        if words and words[-1][2] == w and abs(words[-1][1] - _ts(p[1])) < 0.02:
            words[-1] = (words[-1][0], _ts(p[2]), w)
        else:
            words.append((_ts(p[1]), _ts(p[2]), w))
    spoken = [re.sub(r"\[[a-z ]+\]", "", sc.get("sub", sc["say"])).split() for sc in scenes]      # [laugh] is heard, not captioned
    lines = [x.split(",", 9) for x in (src / "captions.ass").read_text(encoding="utf-8").splitlines()
             if x.startswith("Dialogue:") and ",Cap," in x]
    if len(lines) == sum(map(len, spoken)):                   # one caption line per word: no need to guess from the colours
        words = [(_ts(p[1]), _ts(p[2]), "") for p in lines]
    starts, i = [], 0
    for said in spoken:
        starts.append(words[min(i, len(words) - 1)][0])
        i += len(said)
    starts[0] = 0.0
    return starts


def shot_bounds(src: Path) -> list[tuple[int, int]]:
    """First and last frame (1-based, inclusive) of each scene."""
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(src / "final.mp4")], capture_output=True, text=True).stdout)
    starts = scene_starts(src) + [dur]
    return [(round(starts[i] * FPS) + 1, round(starts[i + 1] * FPS)) for i in range(len(starts) - 1)]


def _ass_time(t: float) -> str:
    cs = round(t * 100)
    return f"{cs // 360000}:{cs // 6000 % 60:02d}:{cs // 100 % 60:02d}.{cs % 100:02d}"


def _round_box(x0, y0, x1, y1, r, point=""):
    """ASS drawing of a rounded box; point: extra corners on the top edge."""
    k = r * 0.45
    return (f"m {x0 + r} {y0} {point}l {x1 - r} {y0} b {x1 - k:.0f} {y0} {x1} {y0 + k:.0f} {x1} {y0 + r} l {x1} {y1 - r} "
            f"b {x1} {y1 - k:.0f} {x1 - k:.0f} {y1} {x1 - r} {y1} l {x0 + r} {y1} b {x0 + k:.0f} {y1} {x0} {y1 - k:.0f} "
            f"{x0} {y1 - r} l {x0} {y0 + r} b {x0} {y0 + k:.0f} {x0 + k:.0f} {y0} {x0 + r} {y0}")


SPEAKER_COLORS = ("2A1FC4", "1F7A2E", "B0521C", "8A2BA0")      # BBGGRR: red, green, blue, purple


def dialogue_captions(src: Path, out: Path) -> Path:
    """captions.ass plus a speech box with the speaker's name, behind the words, whenever a character talks."""
    text = (src / "captions.ass").read_text(encoding="utf-8")
    meta = json.loads((src / "meta.json").read_text(encoding="utf-8"))
    spec = meta.get("story_spec") or {}
    names = {c["id"]: c.get("name") or c["id"] for c in spec.get("characters") or []}
    bounds, events = shot_bounds(src), []
    if meta.get("label") and "Style: Chip," in text:         # the label and date the 2D engine draws into its own picture
        day = datetime.fromisoformat(meta["created_at"]).strftime("%-d %b %Y").upper() if meta.get("created_at") else ""
        events.append(f"Dialogue: 0,0:00:00.00,{_ass_time(bounds[-1][1] / FPS)},Chip,,0,0,0,,{{\\an7\\pos(76,158)}}{meta['label']}"
                      f"{{\\rSrc\\fs34\\bord2\\3c&H202020&}}    {day}")
    for sc, (f0, f1) in zip(spec.get("scenes") or [], bounds):
        who = sc.get("speaker")
        if who not in names:
            continue
        a, b = _ass_time((f0 - 1) / FPS + 0.05), _ass_time(f1 / FPS - 0.05)
        own = next((c.get("color") for c in spec["characters"] if c["id"] == who), None)
        color = own or SPEAKER_COLORS[list(names).index(who) % len(SPEAKER_COLORS)]
        w = 70 + 34 * len(names[who])
        fade = r"\fad(120,100)"
        head = f"Dialogue: 0,{a},{b},Cap,,0,0,0,,"
        base = r"{\an7\pos(0,0)\p1\shad0" + fade
        events += [head + base + rf"\bord7\3c&H{color}&\1c&H1E1614&\1a&H30&}}" + _round_box(70, 1530, 1010, 1750, 46, "l 700 1530 l 690 1470 l 780 1530 "),
                   head + base + rf"\bord4\3c&HFFFFFF&\1c&H{color}&}}" + _round_box(110, 1486, 110 + w, 1562, 36),
                   head + rf"{{\an5\pos({110 + w // 2},1525){fade}\fs58\bord0\shad0}}" + names[who]]
    lines = text.splitlines()
    at = next(i for i, x in enumerate(lines) if x.startswith("Dialogue:"))
    out.write_text("\n".join(lines[:at] + events + lines[at:]) + "\n", encoding="utf-8")
    return out


def join_video(picture: list[str], src: Path, out: Path, total: int):
    """Picture (ffmpeg input arguments) + the source's audio and captions -> out."""
    fonts = ROOT / "assets" / "fonts"
    ass = str(dialogue_captions(src, out.with_suffix(".ass"))).replace(":", r"\:").replace("'", r"\'")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *picture, "-i", str(src / "final.mp4"),
                    "-vf", f"setpts=N/{FPS}/TB,subtitles='{ass}':fontsdir='{fonts}'", "-r", str(FPS), "-map", "0:v", "-map", "1:a",
                    "-frames:v", str(total), "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                    "-pix_fmt", "yuv420p", "-c:a", "copy", str(out)], check=True)
    made = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v", "-show_entries", "stream=nb_read_packets",
                           "-of", "csv=p=0", str(out)], capture_output=True, text=True).stdout.strip(" ,\n")
    if made != str(total):                                   # joined segments once lost 13 frames, and the voice ran ahead
        raise SystemExit(f"{out.name}: {made} frames, expected {total}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("src", type=Path)
    ap.add_argument("shots")
    ap.add_argument("out", type=Path)
    ap.add_argument("--samples", type=int, default=16)
    ap.add_argument("--percent", type=int, default=100)
    ap.add_argument("--only", type=int, nargs="*", help="render only these shot numbers")
    ap.add_argument("--jobs", type=int, default=1, help="render this many shots at once")
    a = ap.parse_args()
    src, out = a.src.resolve(), a.out.resolve()
    frames = out / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    bounds = shot_bounds(src)
    t_all = time.time()
    todo = []
    for i, (f0, f1) in enumerate(bounds):
        if a.only and i not in a.only:
            continue
        if all((frames / f"{f:05d}.png").exists() for f in range(f0, f1 + 1)):
            print(f"shot {i}: already rendered", flush=True)
            continue
        todo.append((i, f0, f1))

    def render(job):
        i, f0, f1 = job
        n = f1 - f0 + 1
        t0 = time.time()
        r = subprocess.run([str(BLENDER), "-b", "--factory-startup", "--disable-autoexec", "-P", str(ROOT / "tools/blender/run_shot.py"),
                            "--", a.shots, str(i), str(f0), str(n), str(frames), str(a.samples), str(a.percent)],
                           capture_output=True, text=True)
        if r.returncode or "Traceback" in r.stdout + r.stderr:
            return i, (r.stdout + r.stderr)[-2500:]
        print(f"shot {i}: {n} frames in {time.time() - t0:.0f}s ({(time.time() - t0) / n:.1f}s/frame)", flush=True)
        return i, None

    with ThreadPoolExecutor(max_workers=max(1, a.jobs)) as pool:
        for i, err in pool.map(render, todo):
            if err:
                print(err)
                sys.exit(f"shot {i} failed")
    join_video(["-framerate", str(FPS), "-start_number", "1", "-i", str(frames / "%05d.png")], src, out / "final.mp4",
               bounds[-1][1])
    print(f"done: {out / 'final.mp4'} in {(time.time() - t_all) / 60:.1f} min", flush=True)


if __name__ == "__main__":
    main()
