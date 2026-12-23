"""Speed test: a procedural village street at night, built only from Python (no downloaded assets).
Run: blender -b --factory-startup -P tools/blender_test_scene.py -- ENGINE OUT_DIR [FRAMES] [SAMPLES]
ENGINE: cycles | eevee | workbench. Renders a vertical 1080x1920 shot with a slow camera push and prints seconds per frame."""
import math
import random
import sys
import time

import bpy

args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ENGINE = (args[0] if args else "cycles").lower()
OUT = args[1] if len(args) > 1 else "/tmp/bl"
FRAMES = int(args[2]) if len(args) > 2 else 3
SAMPLES = int(args[3]) if len(args) > 3 else 32
random.seed(4)

bpy.ops.wm.read_factory_settings(use_empty=True)
sc = bpy.context.scene


def mat(name, color, rough=0.8, emit=None, strength=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    if emit:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = strength
    return m


def box(name, loc, size, m, rot=0.0):
    bpy.ops.mesh.primitive_cube_add(location=loc)
    o = bpy.context.object
    o.name, o.scale, o.rotation_euler[2] = name, (size[0] / 2, size[1] / 2, size[2] / 2), rot
    o.data.materials.append(m)
    return o


def bevel(o, w=0.04):
    md = o.modifiers.new("bev", "BEVEL")
    md.width, md.segments = w, 2


# materials: warm plaster walls, clay roofs, wet stone road, glowing windows
walls = [mat(f"wall{i}", c) for i, c in enumerate([(0.55, 0.42, 0.30), (0.62, 0.50, 0.36), (0.45, 0.33, 0.26),
                                                   (0.58, 0.36, 0.28)])]
roof = mat("roof", (0.32, 0.12, 0.08), 0.7)
road = mat("road", (0.05, 0.05, 0.06), 0.25)        # low roughness = wet, reflective street
window = mat("window", (0.1, 0.06, 0.02), 0.5, emit=(1.0, 0.55, 0.18), strength=6.0)
wood = mat("wood", (0.18, 0.10, 0.05), 0.9)
skin = mat("cloth", (0.55, 0.12, 0.10), 0.8)

bpy.ops.mesh.primitive_plane_add(size=60, location=(0, 10, 0))
bpy.context.object.data.materials.append(road)

# two rows of houses along the street
for side in (-1, 1):
    y = -2.0
    while y < 30:
        w, d, h = random.uniform(3, 4.5), random.uniform(3, 4), random.uniform(3.2, 5.5)
        x = side * (3.2 + d / 2)
        house = box("house", (x, y + w / 2, h / 2), (d, w, h), random.choice(walls))
        bevel(house)
        # pitched roof: a scaled, rotated cube
        r = box("roof", (x, y + w / 2, h + 0.55), (d * 0.78, w + 0.3, d * 0.78), roof)
        r.rotation_euler = (0, math.radians(45), 0)
        r.scale = (d * 0.36, (w + 0.3) / 2, d * 0.36)
        for k in range(int(h // 1.7)):           # windows facing the street
            for j in range(max(1, int(w // 1.6))):
                if random.random() < 0.75:
                    box("win", (x - side * (d / 2 + 0.01), y + 0.8 + j * 1.4, 1.2 + k * 1.6),
                        (0.06, 0.6, 0.8), window)
        y += w + random.uniform(0.2, 0.8)

# lantern posts with warm point lights
for i, y in enumerate(range(1, 30, 6)):
    x = 2.2 if i % 2 else -2.2
    box("post", (x, y, 1.4), (0.12, 0.12, 2.8), wood)
    bpy.ops.object.light_add(type="POINT", location=(x, y, 2.9))
    L = bpy.context.object.data
    L.energy, L.color, L.shadow_soft_size = 180, (1.0, 0.62, 0.30), 0.3

# a figure walking up the street (simple capsule body + head)
bpy.ops.mesh.primitive_cylinder_add(radius=0.28, depth=1.1, location=(0.4, 6, 0.85))
bpy.context.object.data.materials.append(skin)
bpy.ops.mesh.primitive_uv_sphere_add(radius=0.2, location=(0.4, 6, 1.6))
bpy.context.object.data.materials.append(mat("head", (0.6, 0.42, 0.3)))

# moonlight + night sky + fog
bpy.ops.object.light_add(type="SUN", rotation=(math.radians(55), 0, math.radians(-30)))
bpy.context.object.data.energy, bpy.context.object.data.color = 0.6, (0.55, 0.65, 1.0)
world = bpy.data.worlds.new("night")
sc.world = world
world.use_nodes = True
bg = world.node_tree.nodes["Background"]
bg.inputs["Color"].default_value, bg.inputs["Strength"].default_value = (0.012, 0.018, 0.045, 1), 1.0
vol = world.node_tree.nodes.new("ShaderNodeVolumePrincipled")
vol.inputs["Density"].default_value = 0.025
vol.inputs["Color"].default_value = (0.6, 0.65, 0.8, 1)
world.node_tree.links.new(vol.outputs[0], world.node_tree.nodes["World Output"].inputs["Volume"])

# vertical camera, low angle, slow push up the street
bpy.ops.object.camera_add(location=(0, -6, 1.5), rotation=(math.radians(86), 0, 0))
cam = bpy.context.object
cam.data.lens = 24
sc.camera = cam
sc.frame_start, sc.frame_end = 1, FRAMES
cam.keyframe_insert("location", frame=1)
cam.location.y = -6 + 0.05 * FRAMES
cam.keyframe_insert("location", frame=FRAMES)

r = sc.render
r.resolution_x, r.resolution_y, r.resolution_percentage = 1080, 1920, 100
r.threads_mode, r.threads = "FIXED", 4            # GitHub runners have 4 CPUs
r.image_settings.file_format = "PNG"
r.filepath = f"{OUT}/{ENGINE}_"
if ENGINE == "cycles":
    r.engine = "CYCLES"
    sc.cycles.device = "CPU"
    sc.cycles.samples = SAMPLES
    sc.cycles.use_denoising = True
    sc.cycles.volume_step_rate = 4.0
elif ENGINE == "eevee":
    r.engine = "BLENDER_EEVEE" if "BLENDER_EEVEE" in {e.identifier for e in
                                                     bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items} else "BLENDER_EEVEE_NEXT"
    sc.eevee.taa_render_samples = SAMPLES
else:
    r.engine = "BLENDER_WORKBENCH"

t0 = time.time()
bpy.ops.render.render(animation=True)
el = time.time() - t0
print(f"RESULT engine={ENGINE} frames={FRAMES} samples={SAMPLES} total={el:.1f}s per_frame={el / FRAMES:.1f}s", flush=True)
