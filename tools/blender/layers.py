"""Put a layered shot together (run_shot.py with LAYERS=1): the still studio + the TV picture + the box where the hosts move.

    python3 tools/blender/layers.py FRAMES_DIR SHOT FIRST LAST [SCREEN.mp4]

The boxes FRAMES_DIR/00001.png ... are replaced by whole pictures. Needs Pillow and ffmpeg."""
import json
import subprocess
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

FPS = 24


def solve(a, b):
    """Gaussian elimination for the 8 perspective numbers."""
    n = len(b)
    m = [row[:] + [v] for row, v in zip(a, b)]
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(m[r][i]))
        m[i], m[p] = m[p], m[i]
        for r in range(n):
            if r != i:
                k = m[r][i] / m[i][i]
                m[r] = [x - k * y for x, y in zip(m[r], m[i])]
    return [m[i][n] / m[i][i] for i in range(n)]


def perspective(dst, src):
    """Coefficients that take a point of the finished picture (dst) back to the TV video (src)."""
    a, b = [], []
    for (x, y), (u, v) in zip(dst, src):
        a += [[x, y, 1, 0, 0, 0, -u * x, -u * y], [0, 0, 0, x, y, 1, -v * x, -v * y]]
        b += [u, v]
    return solve(a, b)


def screen_pictures(video, first, last):
    w, h = (int(x) for x in subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=width,height",
                                            "-of", "csv=p=0", video], capture_output=True, text=True, check=True).stdout.split(",")[:2])
    ff = subprocess.Popen(["ffmpeg", "-v", "error", "-i", video, "-vf", f"select='between(n,{first - 1},{last - 1})'", "-fps_mode",
                           "passthrough", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    for _ in range(first, last + 1):
        yield Image.frombytes("RGB", (w, h), ff.stdout.read(w * h * 3))
    ff.stdout.close()
    ff.wait()


def main(frames, shot, first, last, video=None):
    d = json.loads((frames / f"layers_{shot}.json").read_text())
    plate = Image.open(frames / f"plate_{shot}.png").convert("RGB")
    W, H = plate.size
    x0, y0, x1, y1 = d["box"]
    soft = 18                                                 # the box fades into the plate over so many pixels
    mask = Image.new("L", (x1 - x0, y1 - y0), 0)
    ImageDraw.Draw(mask).rectangle([soft, soft, x1 - x0 - soft, y1 - y0 - soft], fill=255)
    mask = mask.filter(ImageFilter.GaussianBlur(soft / 2.5))
    pics = screen_pictures(video, first, last) if video else None
    coeff = tvmask = None
    for f in range(first, last + 1):
        im = plate.copy()
        if pics:
            tv = next(pics)
            if coeff is None:
                w, h = tv.size
                coeff = perspective(d["tv"], [(0, h), (w, h), (w, 0), (0, 0)])
                tvmask = Image.new("L", (W * 2, H * 2), 0)
                ImageDraw.Draw(tvmask).polygon([(x * 2, y * 2) for x, y in d["tv"]], fill=255)
                tvmask = tvmask.resize((W, H), Image.LANCZOS)
            im.paste(tv.transform((W, H), Image.PERSPECTIVE, coeff, Image.BICUBIC), (0, 0), tvmask)
        box = Image.open(frames / f"{f:05d}.png").convert("RGBA")
        if box.size == (W, H):                               # already whole
            continue
        if box.size != mask.size:
            sys.exit(f"frame {f}: box {box.size}, expected {mask.size}")
        im.paste(box.convert("RGB"), (x0, y0), ImageChops.multiply(box.getchannel("A"), mask))
        p = (f - d["f0"]) / max(1, d["n"] - 1)
        z = 1 + (d["zoom"] - 1) * p
        cx, cy = (x0 + x1) / 2 if d["zoom"] > 1.05 else W / 2, H * 0.45
        w, h = W / z, H / z
        left, top = min(max(cx - w / 2, 0), W - w), min(max(cy - h / 2, 0), H - h)
        im = im.resize((W, H), Image.BICUBIC, box=(left, top, left + w, top + h))
        im.save(frames / f"{f:05d}.png", compress_level=1)


if __name__ == "__main__":
    a = sys.argv[1:]
    main(Path(a[0]), a[1], int(a[2]), int(a[3]), a[4] if len(a) > 4 else None)
