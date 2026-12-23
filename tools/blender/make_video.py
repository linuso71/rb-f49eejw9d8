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
        hl = re.search(r"\{\\c&H000AD6FF&\}([^{\s]+)", p[9])
        if not hl:
            continue
        w = hl.group(1)
        if words and words[-1][2] == w and abs(words[-1][1] - _ts(p[1])) < 0.02:
            words[-1] = (words[-1][0], _ts(p[2]), w)
        else:
            words.append((_ts(p[1]), _ts(p[2]), w))
    starts, i = [], 0
    for sc in scenes:
        starts.append(words[min(i, len(words) - 1)][0])
        i += len(sc.get("sub", sc["say"]).split())
    starts[0] = 0.0
    return starts


def shot_bounds(src: Path) -> list[tuple[int, int]]:
    """First and last frame (1-based, inclusive) of each scene."""
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(src / "final.mp4")], capture_output=True, text=True).stdout)
    starts = scene_starts(src) + [dur]
    return [(round(starts[i] * FPS) + 1, round(starts[i + 1] * FPS)) for i in range(len(starts) - 1)]


def join_video(picture: list[str], src: Path, out: Path, total: int):
    """Picture (ffmpeg input arguments) + the source's audio and captions -> out."""
    fonts = ROOT / "assets" / "fonts"
    ass = str(src / "captions.ass").replace(":", r"\:").replace("'", r"\'")
    subprocess.run(["ffmpeg", "-v", "error", "-y", *picture, "-i", str(src / "final.mp4"),
                    "-vf", f"subtitles='{ass}':fontsdir='{fonts}'", "-map", "0:v", "-map", "1:a",
                    "-frames:v", str(total), "-c:v", "libx264", "-preset", "medium", "-crf", "19",
                    "-pix_fmt", "yuv420p", "-c:a", "copy", "-shortest", str(out)], check=True)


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
