"""A podcast reel for the 3D studio (shots_podcast.py), made from a finished 2D podcast job.

    uv run python tools/blender/podcast_job.py JOB_DIR SCRIPT.json OUT_DIR

JOB_DIR: the 2D job (voice, music, word times). SCRIPT.json: the same lines, with the diagrams and photos for the wall TV.
OUT_DIR gets what render-farm.yml needs: final.mp4 (sound), captions.ass, meta.json, scene_data.json (who speaks when,
camera, word times) and screen.mp4 (what the TV shows, frame by frame)."""
import json
import re
import shutil
import subprocess
import sys
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT), str(ROOT / "tools/blender")]
from make_video import FPS, _ts, shot_bounds  # noqa: E402
from PIL import Image, ImageDraw  # noqa: E402
from src import config, diagram, library  # noqa: E402

BOX = (20, 262, 1060, 952)          # the part of the 1080x1920 diagram canvas that the TV shows
CAPTION_Y = 1640                    # inside the speech box of make_video.dialogue_captions
SPOKEN = re.compile(r"\{\\c&H00(?!FFFFFF)[0-9A-Fa-f]{6}&\}([^{]+)")


def spoken_words(ass: str) -> list[dict]:
    """The highlighted word of every caption line, with its times."""
    out = []
    for line in ass.splitlines():
        if line.startswith("Dialogue:"):
            p = line.split(",", 9)
            # an emphasised word has a colour of its own; the spoken one is in the colour of the Chip style
            hits = [m for m in SPOKEN.finditer(p[9])]
            if hits:
                out.append({"start": _ts(p[1]), "end": _ts(p[2]), "hits": [h.group(1).strip() for h in hits]})
    return out


def main(job: Path, script_file: Path, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    meta = json.loads((job / "meta.json").read_text(encoding="utf-8"))
    script = json.loads(script_file.read_text(encoding="utf-8"))
    scenes, old = script["scenes"], meta["script"]["scenes"]
    if [s["say"] for s in scenes] != [s["say"] for s in old]:
        sys.exit("the script's lines are not the ones spoken in the job")
    ass = (job / "captions.ass").read_text(encoding="utf-8")
    bounds = shot_bounds(job)
    marks = spoken_words(ass)

    data, i = {"show": script.get("show", "PODCAST"), "screen": "screen.mp4", "cues": []}, 0
    config.FPS = FPS
    seed = zlib.crc32(script["topic"].encode()) % 100000
    for k, (name, prompt) in enumerate((script.get("photos") or {}).items()):
        diagram.PHOTOS[name] = library.picture(prompt, seed + k, (script.get("photo_labels") or {}).get(name, ""),
                                               suffix=script.get("photo_style", "realistic photo, no text"))
    bg = Image.new("RGBA", (config.W, config.H), (9, 14, 28, 255))
    d = ImageDraw.Draw(bg)
    for y in range(BOX[1] + 20, BOX[3], 46):
        for x in range(BOX[0] + 20, BOX[2], 46):
            d.ellipse([x - 1.5, y - 1.5, x + 1.5, y + 1.5], fill=(34, 44, 70, 255))
    w, h = BOX[2] - BOX[0], BOX[3] - BOX[1]
    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{w}x{h}", "-r", str(FPS),
                           "-i", "-", "-c:v", "libx264", "-crf", "12", "-g", "12", "-pix_fmt", "yuv420p", str(out / "screen.mp4")],
                          stdin=subprocess.PIPE)
    prev = []
    for sc, (f0, f1) in zip(scenes, bounds):
        said = re.sub(r"\[[a-z ]+\]\s*", "", sc.get("sub") or sc["say"]).split()
        mine = marks[i:i + len(said)]
        i += len(said)
        if data["cues"] and abs(mine[0]["start"] * FPS + 1 - f0) > 1:
            sys.exit(f"line {len(data['cues'])} starts at frame {f0}, but its first word at {mine[0]['start'] * FPS + 1:.0f}")
        t0, dur = (f0 - 1) / FPS, (f1 - f0 + 1) / FPS
        words = [{"w": x, "start": max(0.0, m["start"] - t0), "end": max(0.0, m["end"] - t0)} for x, m in zip(said, mine)]
        for x, m in zip(said, mine):
            if not any(re.sub(r"\W", "", x).upper() == re.sub(r"\W", "", y).upper() for h_ in m["hits"] for y in h_.split()):
                sys.exit(f"caption and script disagree at {x!r}: {m}")
        n = 0
        for frame in diagram.frames(bg, sc["diagram"], prev, words, dur, (255, 214, 0)):
            if n < f1 - f0 + 1:
                ff.stdin.write(frame.convert("RGB").crop(BOX).tobytes())
                n += 1
        if n != f1 - f0 + 1:
            sys.exit(f"screen: {n} pictures for {f1 - f0 + 1} frames")
        items, carried = diagram.compose(prev, diagram.validate(sc["diagram"]))
        prev = diagram.final_state(diagram.resolve(items, diagram.Timeline(words, dur), carried))
        data["cues"].append({"host": sc["host"], "react": sc.get("react"),
                             "view": sc.get("view") or ("wide" if sc["diagram"].get("items") else "close"),
                             "words": [[round(x["start"] * FPS), round(x["end"] * FPS)] for x in words]})
    ff.stdin.close()
    if ff.wait():
        sys.exit("screen.mp4 failed")
    if i != len(marks):
        sys.exit(f"{len(marks)} caption words, {i} script words")

    names = {k: (script.get("hosts") or {}).get(k, {}).get("name", n) for k, n in (("A", "Arjun"), ("B", "Meera"))}
    meta["script"] = script
    meta["story_spec"] = {"characters": [{"id": "B", "name": names["B"], "color": "8A2BA0"}, {"id": "A", "name": names["A"], "color": "B0521C"}],
                          "scenes": [{"speaker": s["host"]} for s in scenes]}
    (out / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1), encoding="utf-8")
    (out / "scene_data.json").write_text(json.dumps(data))
    (out / "captions.ass").write_text(re.sub(r"\\pos\(540,\d+\)", rf"\\pos(540,{CAPTION_Y})", ass), encoding="utf-8")
    shutil.copy2(job / "final.mp4", out / "final.mp4")
    print(f"{out}: {len(scenes)} lines, {bounds[-1][1]} frames, wide/close: {''.join(c['view'][0] for c in data['cues'])}")


if __name__ == "__main__":
    main(*(Path(x) for x in sys.argv[1:4]))
