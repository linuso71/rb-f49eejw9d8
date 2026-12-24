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
if os.environ.get("TWEAK"):                      # speed-test.yml: what would make this shot faster?
    import bpy
    sc, tweak = bpy.context.scene, os.environ["TWEAK"].split("+")
    lamps = sorted((o for o in sc.objects if o.type == "LIGHT"), key=lambda o: -o.data.energy)
    if "box" in tweak:
        r = sc.render
        r.use_border = r.use_crop_to_border = True
        r.border_min_x, r.border_max_x, r.border_min_y, r.border_max_y = 0.12, 0.90, 0.30, 0.57
    if "noshadow" in tweak:
        for o in lamps:
            o.data.use_shadow = False
    if "keyshadow" in tweak:
        for o in lamps[1:]:
            o.data.use_shadow = False
    if "empty" in tweak:
        for o in sc.objects:
            o.hide_render = o.type not in ("CAMERA", "LIGHT")
    if "oneray" in tweak:
        sc.eevee.shadow_ray_count = sc.eevee.shadow_step_count = 1
    print("LAMPS", len(lamps), "RAYTRACING", sc.eevee.use_raytracing, "SHADOW", sc.eevee.shadow_ray_count, sc.eevee.shadow_step_count,
          "MESHES", sum(o.type == "MESH" and not o.hide_render for o in sc.objects), flush=True)
    last_t = [time.time()]

    def tick(*_):
        print(f"FRAME {sc.frame_current}: {time.time() - last_t[0]:.1f}s", flush=True)
        last_t[0] = time.time()
    bpy.app.handlers.render_post.append(tick)
t0 = time.time()
if preview:
    mid = f0 + n // 2
    kit.render(out, mid, mid)
else:
    kit.render(out, first, last)
print(f"SHOT {module} {shot}: {1 if preview else last - first + 1} frames in {time.time() - t0:.0f}s", flush=True)
