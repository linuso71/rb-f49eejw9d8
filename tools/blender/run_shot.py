"""Render one shot of a 3D reel inside Blender.
blender -b --factory-startup -P tools/blender/run_shot.py -- MODULE SHOT|cover F0 N OUT_DIR [SAMPLES] [PERCENT] [PREVIEW] [FIRST LAST]
MODULE: shots_abbakka | shots_caching (a file in tools/blender). PREVIEW=1 renders only the middle frame.
FIRST LAST: render only these frames of the shot (the shot itself is still built whole, so shares match up)."""
import importlib
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import kit  # noqa: E402

a = sys.argv[sys.argv.index("--") + 1:]
module, shot, f0, n, out = a[0], a[1], int(a[2]), int(a[3]), a[4]
samples = int(a[5]) if len(a) > 5 else 16
percent = int(a[6]) if len(a) > 6 else 100
preview = len(a) > 7 and a[7] == "1"
first, last = (int(a[8]), int(a[9])) if len(a) > 9 else (f0, f0 + n - 1)

kit.reset()
kit.engine(samples=samples, percent=percent)
mod = importlib.import_module(module)
(mod.COVER if shot == "cover" else mod.SHOTS[int(shot)])(f0, n)
if "actors" in sys.modules:                      # never render a character whose clothes are missing or left behind
    sys.modules["actors"].check_clothes(sorted({first, (first + last) // 2, last}))
if "CHECK_ONLY" in os.environ:
    sys.exit(0)
t0 = time.time()
if preview:
    mid = f0 + n // 2
    kit.render(out, mid, mid)
else:
    kit.render(out, first, last)
print(f"SHOT {module} {shot}: {1 if preview else last - first + 1} frames in {time.time() - t0:.0f}s", flush=True)
