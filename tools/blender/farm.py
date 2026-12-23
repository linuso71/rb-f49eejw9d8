"""Render one Blender video on many GitHub machines at once (.github/workflows/render-farm.yml). Standard library only.

    python tools/blender/farm.py submit SRC_DIR SHOTS_MODULE NAME [--machines 20] [--percent 100] [--samples 16]
        (laptop) copies the source job + the shots' ASSETS to the private Drive folder reels-bot/_farm/, starts the workflow
    python tools/blender/farm.py plan SRC_DIR SHOTS_MODULE PLAN.json --machines N     (GitHub) equal-sized shares of the work
    python tools/blender/farm.py render PLAN.json INDEX OUT_DIR                       (GitHub) one share -> one silent segment
    python tools/blender/farm.py join PLAN.json SEGMENTS_DIR SRC_DIR OUT.mp4          (GitHub) segments + voice + captions

A shots module may define, as plain literals (read without Blender):
    WEIGHTS = [1, 1, 2.9, ...]     relative seconds per frame of each shot, so heavy shots are cut into more shares
    ASSETS = ["assets/characters/costumed/queen_19d8052a.blend", ...]   files the shots load, relative to the project"""
import argparse
import ast
import hashlib
import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_video import BLENDER, FPS, ROOT, join_video, shot_bounds  # noqa: E402

DRIVE = "gdrive:reels-bot/_farm"
SOURCE_FILES = ("final.mp4", "captions.ass", "meta.json")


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


def split(bounds, weights, machines) -> list[list[dict]]:
    """Cut the frames (in order) into `machines` runs of about equal work. A piece = part of one shot."""
    cost = [(i, f, weights[i]) for i, (f0, f1) in enumerate(bounds) for f in range(f0, f1 + 1)]
    machines = max(1, min(machines, len(cost)))
    total, done, shares = sum(c for *_, c in cost), 0.0, [[] for _ in range(machines)]
    for shot, f, c in cost:
        k = min(machines - 1, int((done + c / 2) / total * machines))
        done += c
        if shares[k] and shares[k][-1]["shot"] == shot:
            shares[k][-1]["last"] = f
        else:
            shares[k].append({"shot": shot, "first": f, "last": f})
    return [s for s in shares if s]


def plan(a):
    bounds = shot_bounds(a.src)
    weights = literal(a.shots, "WEIGHTS", [1] * len(bounds))
    if len(weights) != len(bounds):
        sys.exit(f"{a.shots}: {len(weights)} WEIGHTS for {len(bounds)} shots")
    shares = split(bounds, weights, a.machines)
    a.plan.parent.mkdir(parents=True, exist_ok=True)
    a.plan.write_text(json.dumps({"shots": a.shots, "bounds": bounds, "percent": a.percent, "samples": a.samples,
                                  "shares": shares}))
    for i, s in enumerate(shares):
        print(f"machine {i}: " + ", ".join(f"shot {p['shot']} frames {p['first']}-{p['last']}" for p in s), file=sys.stderr)
    print("shares=" + json.dumps(list(range(len(shares)))))         # -> $GITHUB_OUTPUT


def render(a):
    p = json.loads(a.plan.read_text())
    share = p["shares"][a.index]
    a.out = a.out.resolve()                 # Blender does not write to paths relative to the current folder
    frames = a.out / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    for piece in share:
        f0, f1 = p["bounds"][piece["shot"]]
        want = [frames / f"{f:05d}.png" for f in range(piece["first"], piece["last"] + 1)]
        for attempt in (1, 2):
            todo = [int(w.stem) for w in want if not w.exists()]
            if not todo:
                break
            t0 = time.time()
            log = a.out / f"shot{piece['shot']}_try{attempt}.log"
            with log.open("w") as fh:
                subprocess.run([str(BLENDER), "-b", "--factory-startup", "--disable-autoexec",
                                "-P", str(ROOT / "tools/blender/run_shot.py"), "--", p["shots"], str(piece["shot"]),
                                str(f0), str(f1 - f0 + 1), str(frames), str(p["samples"]), str(p["percent"]), "0",
                                str(todo[0]), str(piece["last"])], stdout=fh, stderr=subprocess.STDOUT)
            left = sum(not w.exists() for w in want)
            took, made = time.time() - t0, len(todo) - left
            print(f"shot {piece['shot']}: {made} frames in {took:.0f}s ({took / max(1, made):.1f}s/frame), {left} missing",
                  flush=True)
            if left:
                print(log.read_text(errors="replace")[-3000:], flush=True)
        if any(not w.exists() for w in want):
            sys.exit(f"shot {piece['shot']} is incomplete")
    first, last = share[0]["first"], share[-1]["last"]
    seg = a.out / f"seg_{first:05d}_{last:05d}.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-framerate", str(FPS), "-start_number", str(first),
                    "-i", str(frames / "%05d.png"), "-frames:v", str(last - first + 1), "-c:v", "libx264",
                    "-preset", "medium", "-crf", "8", "-bf", "0", "-pix_fmt", "yuv420p", str(seg)], check=True)
    print(seg)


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


def submit(a):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", a.name):
        sys.exit("NAME: small letters, digits and dashes only")
    files = assets_of(a.shots)
    if missing := [f for f in (*[a.src / s for s in SOURCE_FILES], *[ROOT / f for f in files]) if not Path(f).exists()]:
        sys.exit(f"missing: {missing}")
    for s in SOURCE_FILES:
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
                      "join": ("plan:path", "segments:path", "src:path", "out:path")}.items():
        sp = sub.add_parser(cmd)
        for x in args:
            name, _, kind = x.partition(":")
            sp.add_argument(name, type={"path": Path, "int": int}.get(kind, str))
        if cmd in ("submit", "plan"):
            sp.add_argument("--machines", type=int, default=20)
            sp.add_argument("--percent", type=int, default=100)
            sp.add_argument("--samples", type=int, default=16)
    a = ap.parse_args()
    globals()[a.cmd](a)


if __name__ == "__main__":
    main()
