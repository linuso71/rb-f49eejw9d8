"""Gemini draws a missing place IN CODE, safely: a flat-cartoon background for the animated world (src/world.py).

When a story needs a place none of the code-drawn places fit (a railway station, a mine, a temple inside...),
the writer asks for a "backdrop". Before paying for an AI image, this module tries to have Gemini draw it:

  1. Gemini writes a small Python function draw(d, W, H, rnd) using only flat shapes (rectangles, ellipses, polygons,
     lines, arcs) - the same style as src/sets.py.
  2. check() reads the code without running it and refuses anything but plain drawing: no imports, no files, no
     text, no names starting with "_", no exec/eval/open/getattr..., only a short list of safe built-ins.
  3. It runs in a separate Python process with an EMPTY environment (no API keys), CPU / memory / file-size limits,
     a time limit, and no network when the system allows it (unshare). Its only output is a PNG.
  4. Gemini looks at the picture and scores it; a weak one gets one retry with the problems listed.
  5. A good result goes into the picture library (kind "backdrop", source "code", code kept next to it), so later
     videos reuse it for free. If it fails, the caller falls back to an AI image as before.

    uv run python -m src.codegen "old Indian railway station platform with a steam train"   # try one by hand
"""
from __future__ import annotations

import ast
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from functools import lru_cache
from pathlib import Path

from PIL import Image

W, H = 1080, 1300          # the backdrop canvas: sky / walls; the floor line (horizon) is at y = 1090
HZ = 1090

PROMPT = """Write Python code that draws the BACKGROUND of a scene for a flat 2D cartoon (vector style, like a children's
animated explainer): {desc}

The characters are drawn later by other code, standing on the floor in front of this background, so:
- draw only the place: sky or walls, buildings, machines, furniture, trees... NO people, NO animals, NO text or letters.
- the canvas is {W} x {H}; the floor line (where back walls meet the floor / the far ground) is y = {HZ}. Fill the
  WHOLE canvas from y = 0 down to y = {H}: background first, then big shapes, then details. Below y = {HZ} draw only
  the start of the floor or ground (it continues out of frame).
- flat colours, soft pleasant palette, clear simple shapes, a little detail (windows, beams, rivets, tiles, lamps).
  Big things should be big: this is a full-screen background on a phone.

Write exactly one function:

def draw(d, W, H, rnd):
    # d is a PIL ImageDraw.Draw on an RGBA canvas. rnd is a random.Random. math is available as `math`.
    ...

Allowed: d.rectangle, d.rounded_rectangle, d.ellipse, d.polygon, d.line, d.arc, d.chord, d.pieslice; colours as
(r, g, b) or (r, g, b, a) tuples; for/if/while, lists, tuples, ranges; math.sin/cos/pi...; rnd.random/uniform/randint/
choice; helper functions you define yourself; mix(c1, c2, t) blends two colours; vgrad(d, x0, y0, x1, y1, top, bottom)
fills a vertical gradient rectangle.
NOT allowed (the code is refused): import, open, eval, exec, print, d.text, fonts, files, anything starting with "_".
Keep it under 140 lines (use loops for repeated things). Return ONLY the Python code, no explanations, no markdown
fences.{fix}"""

JUDGE = """This picture was drawn by code to be the background for a flat 2D cartoon scene: "{desc}".
Characters will stand on the floor in front of it later (the lower part).
Answer ONLY JSON: {{"score": 1-10, "is_the_place": true|false, "problems": "short list, or empty"}}
Score high only if a viewer would recognise the place at a glance, it looks clean and pleasant in a flat cartoon style,
fills the frame (no big empty or black areas), has no broken or random-looking shapes and no text."""

BAN_NAMES = {"eval", "exec", "open", "compile", "__import__", "globals", "locals", "vars", "getattr", "setattr",
             "delattr", "input", "breakpoint", "help", "exit", "quit", "memoryview", "type", "object", "super",
             "classmethod", "staticmethod", "property", "dir", "id", "print", "os", "sys", "subprocess", "Image",
             "ImageDraw", "ImageFont", "__builtins__", "builtins"}
BAN_ATTRS = {"text", "textbbox", "textlength", "multiline_text", "font", "bitmap", "im", "draw", "load", "save",
             "fromarray", "frombytes", "open", "system", "popen", "remove", "unlink", "write", "read", "format",
             "format_map", "mro"}
BAN_NODES = (ast.Import, ast.ImportFrom, ast.Global, ast.Nonlocal, ast.ClassDef, ast.With, ast.AsyncWith,
             ast.AsyncFunctionDef, ast.Await, ast.Yield, ast.YieldFrom, ast.Try)
SAFE_BUILTINS = ["range", "len", "min", "max", "abs", "int", "float", "round", "enumerate", "zip", "list", "tuple",
                 "dict", "sum", "sorted", "reversed", "bool", "map", "filter", "any", "all", "divmod", "pow", "set",
                 "True", "False", "None", "isinstance", "str"]

# runs in the separate process: reads the code on stdin, writes a PNG to argv[1]
RUNNER = r'''
import sys, math, random
from PIL import Image, ImageDraw
src = sys.stdin.read()
out, W, H = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
import builtins
safe = {k: getattr(builtins, k) for k in %r if hasattr(builtins, k)}
def mix(a, b, t):
    return tuple(int(a[i] + (b[i] - a[i]) * t) for i in range(3))
def vgrad(d, x0, y0, x1, y1, top, bottom):
    h = max(1, int(y1 - y0))
    for k in range(h):
        d.line([(x0, y0 + k), (x1, y0 + k)], fill=mix(top, bottom, k / h))
g = {"__builtins__": safe, "math": math, "mix": mix, "vgrad": vgrad}
exec(compile(src, "<gemini>", "exec"), g)
im = Image.new("RGBA", (W, H), (200, 210, 220, 255))
g["draw"](ImageDraw.Draw(im), W, H, random.Random(7))
im.save(out)
''' % (SAFE_BUILTINS,)


def check(code: str) -> None:
    """Refuse anything but plain drawing code (raises ValueError with the reason)."""
    if len(code) > 20000:
        raise ValueError("code too long")
    tree = ast.parse(code)
    if not any(isinstance(n, ast.FunctionDef) and n.name == "draw" for n in tree.body):
        raise ValueError("no draw() function")
    for n in tree.body:
        if not isinstance(n, (ast.FunctionDef, ast.Assign, ast.Expr)) or (isinstance(n, ast.Expr) and not
                                                                            isinstance(n.value, ast.Constant)):
            raise ValueError(f"only functions and constants at the top level (line {n.lineno})")
    for n in ast.walk(tree):
        if isinstance(n, BAN_NODES):
            raise ValueError(f"{type(n).__name__} not allowed (line {n.lineno})")
        if isinstance(n, ast.Name) and (n.id in BAN_NAMES or (n.id.startswith("_") and n.id != "_")):
            raise ValueError(f"name {n.id!r} not allowed (line {n.lineno})")
        if isinstance(n, ast.Attribute) and (n.attr.startswith("_") or n.attr in BAN_ATTRS):
            raise ValueError(f"attribute .{n.attr} not allowed (line {n.lineno})")
        if isinstance(n, ast.Constant) and isinstance(n.value, str) and len(n.value) > 200:
            raise ValueError("long strings not allowed")


@lru_cache(maxsize=1)
def _netless() -> list[str]:
    """A prefix that runs a command with no network at all, if this machine allows it (Linux user namespaces)."""
    if sys.platform != "linux" or not shutil.which("unshare"):
        return []
    try:
        ok = subprocess.run(["unshare", "-rn", "true"], capture_output=True, timeout=10).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        ok = False
    return ["unshare", "-rn"] if ok else []


def _limits():
    import resource
    resource.setrlimit(resource.RLIMIT_CPU, (30, 30))                 # seconds of CPU
    resource.setrlimit(resource.RLIMIT_AS, (2 << 30, 2 << 30))       # 2 GB of memory
    resource.setrlimit(resource.RLIMIT_FSIZE, (30 << 20, 30 << 20))  # files up to 30 MB (the PNG)
    os.setsid()


def run(code: str) -> Image.Image:
    """Run checked drawing code in a locked-down process; returns the picture."""
    check(code)
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "out.png"
        env = {"PATH": "/usr/bin:/bin", "HOME": tmp, "PYTHONDONTWRITEBYTECODE": "1"}   # no keys, nothing else
        cmd = _netless() + [sys.executable, "-I", "-c", RUNNER, str(out), str(W), str(H)]   # -I: ignore env/user site
        r = subprocess.run(cmd, input=code, text=True, capture_output=True, timeout=45, cwd=tmp, env=env,
                           preexec_fn=_limits if os.name == "posix" else None)
        if r.returncode != 0 or not out.exists():
            raise RuntimeError((r.stderr or "no picture").strip().splitlines()[-1][:300])
        return Image.open(out).convert("RGBA").copy()


def _code_from(raw: str) -> str:
    raw = raw.strip()
    m = re.search(r"```(?:python)?\n(.*?)```", raw, re.S)
    return (m.group(1) if m else raw).strip()


def judge(img: Image.Image, desc: str) -> dict:
    from .script import call_gemini
    buf = io.BytesIO()
    img.convert("RGB").resize((540, 650)).save(buf, "PNG")
    raw = call_gemini(JUDGE.format(desc=desc), image=buf.getvalue())
    v = json.loads(re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M))
    return {"score": int(v.get("score", 0)), "ok": bool(v.get("is_the_place")), "problems": str(v.get("problems", ""))}


def make(desc: str, tries: int = 3, min_score: int = 7) -> tuple[Image.Image, str] | None:
    """Have Gemini draw this place in code. Returns (picture, code), or None if no good drawing came back."""
    from .script import call_gemini
    fix = ""
    for k in range(tries):
        try:
            code = _code_from(call_gemini(PROMPT.format(desc=desc, W=W, H=H, HZ=HZ, fix=fix), json_mode=False))
            img = run(code)
            v = judge(img, desc)
            print(f"      code drawing {k + 1}: score {v['score']}/10{' - ' + v['problems'][:120] if v['problems'] else ''}")
            if v["ok"] and v["score"] >= min_score:
                return img, code
            fix = (f"\n\nYour previous attempt scored {v['score']}/10. Problems: {v['problems']}. Fix them; here is "
                   f"that code to improve:\n{code[:8000]}")
        except Exception as e:     # refused, crashed or timed out: tell Gemini what went wrong and try again
            print(f"      code drawing {k + 1} failed: {str(e)[:160]}")
            fix = f"\n\nYour previous attempt failed: {str(e)[:300]}. Follow the rules exactly."
    return None


if __name__ == "__main__":
    desc = " ".join(sys.argv[1:]) or "old Indian railway station platform with a steam train, iron pillars"
    got = make(desc)
    if not got:
        sys.exit("no good drawing")
    out = Path("out") / "codegen_test.png"
    out.parent.mkdir(exist_ok=True)
    got[0].save(out)
    print(f"saved {out}")
