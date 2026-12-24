"""Render one Blender video on many GitHub machines at once (.github/workflows/render-farm.yml). Standard library only.

    python tools/blender/farm.py submit SRC_DIR SHOTS_MODULE NAME [--machines 20] [--percent 100] [--samples 16]
        (laptop) copies the source job + the shots' ASSETS to the private Drive folder reels-bot/_farm/, starts the workflow
    python tools/blender/farm.py plan SRC_DIR SHOTS_MODULE PLAN.json --machines N     (GitHub) equal-sized shares of the work
    python tools/blender/farm.py render PLAN.json INDEX OUT_DIR                       (GitHub) one share -> one silent segment
    python tools/blender/farm.py join PLAN.json SEGMENTS_DIR SRC_DIR OUT.mp4          (GitHub) segments + voice + captions

A shots module may define, as plain literals (read without Blender):
    WEIGHTS = [1, 1, 2.9, ...]     relative seconds per frame of each shot, so heavy shots are cut into more shares
    CAST = ["obavva", "guard"]     characters of cast_india.py, built on GitHub from the free Blender Studio files
    ASSETS = ["assets/characters/costumed/queen_19d8052a.blend", ...]   other files the shots load, relative to the project

`plan --stills` renders only two pictures of every shot (to look at before the full video)."""
import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_video import BLENDER, FPS, ROOT, join_video, shot_bounds  # noqa: E402

DRIVE = "gdrive:reels-bot/_farm"
SOURCE_FILES = ("final.mp4", "captions.ass", "meta.json")
DATA_FILES = ("scene_data.json", "screen.mp4")           # only for shots made from data (podcast_job.py)


def literal(module: str, name: str, default):
    """A top-level literal of a shots module, without importing it (it needs bpy)."""
    if not re.fullmatch(r"shots_[a-z0-9_]+", module):
        sys.exit(f"bad shots module name: {module!r}")
    for node in ast.parse((ROOT / "tools/blender" / f"{module}.py").read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and any(getattr(t, "id", None) == name for t in node.targets):
            return ast.literal_eval(node.value)
    return default


def assets_of(module: str) -> list[str]:
    files = literal(module, "ASSETS", [])
    for f in files:
        if f.startswith("/") or ".." in Path(f).parts:
            sys.exit(f"asset outside the project: {f}")
    return files


def split(bounds, weights, machines, only=None) -> list[list[dict]]:
    """Cut the frames (in order) into `machines` runs of about equal work. A piece = part of one shot."""
    cost = [(i, f, weights[i]) for i, (f0, f1) in enumerate(bounds)
            if only is None or i in only for f in range(f0, f1 + 1)]
    machines = max(1, min(machines, len(cost)))
    total, done, shares = sum(c for *_, c in cost), 0.0, [[] for _ in range(machines)]
    for shot, f, c in cost:
        k = min(machines - 1, int((done + c / 2) / total * machines))
        done += c
        if shares[k] and shares[k][-1]["shot"] == shot:
            shares[k][-1]["last"] = f
        else:
            shares[k].append({"shot": shot, "first": f, "last": f})
    runs = []
    for s in filter(None, shares):                           # a share is one unbroken run of frames: cut it where shots are left out
        for piece in s:
            if runs and runs[-1][0] is s and runs[-1][1][-1]["last"] + 1 == piece["first"]:
                runs[-1][1].append(piece)
            else:
                runs.append((s, [piece]))
    return [r for _, r in runs]


def plan(a):
    bounds = shot_bounds(a.src)
    data = a.src / "scene_data.json"                         # shots made from data (podcast): every line costs the same
    weights = [1] * len(bounds) if data.exists() else literal(a.shots, "WEIGHTS", [1] * len(bounds))
    if len(weights) != len(bounds):
        sys.exit(f"{a.shots}: {len(weights)} WEIGHTS for {len(bounds)} shots")
    if a.stills:                                             # two moments of every shot, one shot per machine
        shares = [[{"shot": i, "first": f, "last": f} for f in (f0 + (f1 - f0) * 3 // 10, f0 + (f1 - f0) * 8 // 10)]
                  for i, (f0, f1) in enumerate(bounds) if a.only is None or i in a.only]
    else:
        shares = split(bounds, weights, a.machines, a.only)
    a.plan.parent.mkdir(parents=True, exist_ok=True)
    for f in DATA_FILES:
        if (a.src / f).exists():
            shutil.copy2(a.src / f, a.plan.parent / f)
    a.plan.write_text(json.dumps({"shots": a.shots, "bounds": bounds, "percent": a.percent, "samples": a.samples,
                                  "chunk": literal(a.shots, "CHUNK", 0),
                                  "stills": a.stills, "shares": shares}))
    for i, s in enumerate(shares):
        print(f"machine {i}: " + ", ".join(f"shot {p['shot']} frames {p['first']}-{p['last']}" for p in s), file=sys.stderr)
    print("shares=" + json.dumps(list(range(len(shares)))))         # -> $GITHUB_OUTPUT


def data_env(folder: Path) -> dict:
    data = (folder / "scene_data.json").resolve()
    return {**os.environ, "LAYERS": "1", **({"SCENE_DATA": str(data)} if data.exists() else {})}


def render(a):
    p = json.loads(a.plan.read_text())
    share = p["shares"][a.index]
    a.out = a.out.resolve()                 # Blender does not write to paths relative to the current folder
    frames = a.out / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    for piece in share:
        f0, f1 = p["bounds"][piece["shot"]]
        want = [frames / f"{f:05d}.png" for f in range(piece["first"], piece["last"] + 1)]
        chunk = p.get("chunk") or len(want)                  # CHUNK: a new Blender every so many frames (its memory use grows)
        for attempt in range(1, -(-len(want) // chunk) + 2):
            todo = [int(w.stem) for w in want if not w.exists()]
            if not todo:
                break
            t0 = time.time()
            log = a.out / f"shot{piece['shot']}_try{attempt}.log"
            with log.open("w") as fh:
                subprocess.run([str(BLENDER), "-b", "--factory-startup", "--disable-autoexec",
                                "-P", str(ROOT / "tools/blender/run_shot.py"), "--", p["shots"], str(piece["shot"]),
                                str(f0), str(f1 - f0 + 1), str(frames), str(p["samples"]), str(p["percent"]), "0",
                                str(todo[0]), str(min(piece["last"], todo[0] + chunk - 1))], stdout=fh, stderr=subprocess.STDOUT,
                               env=data_env(a.plan.parent))
            left = sum(not w.exists() for w in want)
            took, made = time.time() - t0, len(todo) - left
            missed = min(chunk, len(todo)) - made
            print(f"shot {piece['shot']}: {made} frames in {took:.0f}s ({took / max(1, made):.1f}s/frame), {left} missing",
                  flush=True)
            if missed > 0:
                print(log.read_text(errors="replace")[-3000:], flush=True)
        if any(not w.exists() for w in want):
            sys.exit(f"shot {piece['shot']} is incomplete")
        if (frames / f"layers_{piece['shot']}.json").exists():                 # hosts, TV and still studio -> whole pictures
            screen = a.plan.parent / "screen.mp4"
            subprocess.run([sys.executable, str(ROOT / "tools/blender/layers.py"), str(frames), str(piece["shot"]), str(piece["first"]),
                            str(piece["last"]), *([str(screen)] if screen.exists() else [])], check=True)
    if p.get("stills"):
        for piece in share:
            (frames / f"{piece['first']:05d}.png").rename(a.out / f"still_{piece['shot']:02d}_{piece['first']:05d}.png")
        return
    first, last = share[0]["first"], share[-1]["last"]
    seg = a.out / f"seg_{first:05d}_{last:05d}.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-start_number", str(first),
                    "-i", str(frames / "%05d.png"), "-frames:v", str(last - first + 1), "-c:v", "libx264",
                    "-preset", "medium", "-crf", "8", "-bf", "0", "-pix_fmt", "yuv420p", str(seg)], check=True)
    print(seg)


def cover(a):
    """The shots module's COVER picture -> OUT_DIR/cover3d.png (src/cover.py puts the title on it)."""
    out = a.out.resolve()
    out.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([str(BLENDER), "-b", "--factory-startup", "--disable-autoexec",
                        "-P", str(ROOT / "tools/blender/run_shot.py"), "--", a.shots, "cover", "1", "1", str(out), "48", "100"],
                       capture_output=True, text=True, env=data_env(Path("plan")))
    if not (out / "00001.png").exists():
        sys.exit((r.stdout + r.stderr)[-3000:])
    (out / "00001.png").rename(out / "cover3d.png")


def join(a):
    p = json.loads(a.plan.read_text())
    lines = []
    for s in p["shares"]:
        first, last = s[0]["first"], s[-1]["last"]
        seg = (a.segments / f"seg_{first:05d}_{last:05d}.mp4").resolve()
        n = subprocess.run(["ffprobe", "-v", "error", "-count_packets", "-select_streams", "v", "-show_entries",
                            "stream=nb_read_packets", "-of", "csv=p=0", str(seg)], capture_output=True, text=True).stdout
        if n.strip(" ,\n") != str(last - first + 1):
            sys.exit(f"{seg.name}: expected {last - first + 1} frames, found {n.strip() or 'none'}")
        lines.append(f"file '{seg}'\n")
    listing = a.segments / "list.txt"
    listing.write_text("".join(lines))
    a.out.parent.mkdir(parents=True, exist_ok=True)
    join_video(["-f", "concat", "-safe", "0", "-i", str(listing)], a.src, a.out, p["bounds"][-1][1])
    print(a.out)


def assets(a):
    """List the ASSETS (for rclone --files-from) and print a cache key made from their Drive sizes and dates."""
    files = assets_of(a.shots)
    a.list.write_text("".join(f + "\n" for f in files))
    info = ""
    if files:
        info = subprocess.run(["rclone", "lsjson", "-R", "--files-only", "--files-from", str(a.list), f"{DRIVE}/assets"],
                              capture_output=True, text=True, check=True).stdout
        found = {x["Path"] for x in json.loads(info)}
        if missing := set(files) - found:
            sys.exit(f"not on Drive: {sorted(missing)}")
    print("key=farm-assets-" + hashlib.sha1(info.encode()).hexdigest()[:16])
    print(f"count={len(files)}")


def cast(a):
    """Build the shots module's CAST (assets/characters/costumed/cast_*.blend); the rig files must be in out/_assets."""
    rigs = {"rain": "rain/rain_v3.4.blend", "snow": "snow/Snow v4.3/snow_v4.3.blend"}
    src = (ROOT / "tools/blender/cast_india.py").read_text(encoding="utf-8")
    for role in literal(a.shots, "CAST", []):
        out = ROOT / f"assets/characters/costumed/cast_{role}.blend"
        if out.exists():
            continue
        m = re.search(rf'"{role}": \{{"rig": "(\w+)"', src)
        if not m:
            sys.exit(f"cast_india.py has no role {role}")
        r = subprocess.run([str(BLENDER), "-b", "--factory-startup", "--disable-autoexec",
                            str(ROOT / "out/_assets/blender_studio" / rigs[m.group(1)]),
                            "-P", str(ROOT / "tools/blender/cast_india.py"), "--", role], capture_output=True, text=True)
        if not out.exists() or "Traceback" in r.stdout + r.stderr:
            out.unlink(missing_ok=True)
            sys.exit(f"cast {role} failed:\n" + (r.stdout + r.stderr)[-3000:])
        print(f"cast {role}: {out.stat().st_size // 1_000_000} MB", flush=True)


def submit(a):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", a.name):
        sys.exit("NAME: small letters, digits and dashes only")
    files = assets_of(a.shots)
    if missing := [f for f in (*[a.src / s for s in SOURCE_FILES], *[ROOT / f for f in files]) if not Path(f).exists()]:
        sys.exit(f"missing: {missing}")
    for s in SOURCE_FILES:
        subprocess.run(["rclone", "copyto", str(a.src / s), f"{DRIVE}/{a.name}/{s}"], check=True)
    for s in DATA_FILES:
        if (a.src / s).exists():
            subprocess.run(["rclone", "copyto", str(a.src / s), f"{DRIVE}/{a.name}/{s}"], check=True)
    for f in files:
        subprocess.run(["rclone", "copyto", str(ROOT / f), f"{DRIVE}/assets/{f}"], check=True)
    subprocess.run(["gh", "workflow", "run", "render-farm.yml", "-f", f"name={a.name}", "-f", f"shots={a.shots}",
                    "-f", f"machines={a.machines}", "-f", f"percent={a.percent}", "-f", f"samples={a.samples}"],
                   check=True, cwd=ROOT)


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for cmd, args in {"submit": ("src:path", "shots", "name"), "plan": ("src:path", "shots", "plan:path"),
                      "render": ("plan:path", "index:int", "out:path"), "assets": ("shots", "list:path"),
                      "cast": ("shots",), "cover": ("shots", "out:path"), "join": ("plan:path", "segments:path", "src:path", "out:path")}.items():
        sp = sub.add_parser(cmd)
        for x in args:
            name, _, kind = x.partition(":")
            sp.add_argument(name, type={"path": Path, "int": int}.get(kind, str))
        if cmd == "plan":
            sp.add_argument("--stills", action="store_true")
            sp.add_argument("--only", type=lambda t: [int(x) for x in t.split(",")] if t else None, default=None,
                            help="only these shots, e.g. 3,4 (a video is then not joined)")
        if cmd in ("submit", "plan"):
            sp.add_argument("--machines", type=int, default=20)
            sp.add_argument("--percent", type=int, default=100)
            sp.add_argument("--samples", type=int, default=16)
    a = ap.parse_args()
    globals()[a.cmd](a)


if __name__ == "__main__":
    main()
