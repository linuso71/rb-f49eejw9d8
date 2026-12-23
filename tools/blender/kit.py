"""Blender building kit for 3D reels: run inside Blender (bpy). Everything is made from Python: no downloaded assets.

Pieces: sky, ocean, ships, boats, fort walls, houses, palms, people (queen, soldier, messenger, fisher),
torches, fire, smoke, flaming arrows, cannon flashes, 3D text, tech props (phone, server, database, cache chip,
data packets, clock) and camera moves. A shot script calls these, then kit.render(...)."""
from __future__ import annotations

import math
import random
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[2]
FONTS = ROOT / "assets" / "fonts"
FPS = 24
rng = random.Random(3)


# ---------------------------------------------------------------- scene + render setup
def reset(fps=FPS):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    sc = bpy.context.scene
    sc.render.fps = fps
    sc.render.resolution_x, sc.render.resolution_y = 1080, 1920
    return sc


def engine(samples=16, threads=0, percent=100):
    sc = bpy.context.scene
    r = sc.render
    names = {e.identifier for e in bpy.types.RenderSettings.bl_rna.properties["engine"].enum_items}
    r.engine = "BLENDER_EEVEE" if "BLENDER_EEVEE" in names else "BLENDER_EEVEE_NEXT"
    sc.eevee.taa_render_samples = samples
    r.resolution_percentage = percent
    if threads:
        r.threads_mode, r.threads = "FIXED", threads
    r.image_settings.file_format = "PNG"
    r.film_transparent = False
    try:
        sc.view_settings.view_transform = "AgX"
        sc.view_settings.look = "AgX - Punchy"
    except TypeError:
        pass


def render(out_dir, f0, f1):
    sc = bpy.context.scene
    sc.frame_start, sc.frame_end = f0, f1
    sc.render.filepath = str(Path(out_dir) / "#####")
    bpy.ops.render.render(animation=True)


# ---------------------------------------------------------------- materials + primitives
_mats = {}


def mat(color, rough=0.6, metal=0.0, emit=None, strength=0.0, alpha=1.0, name=None):
    key = name or (tuple(round(c, 3) for c in color), rough, metal, emit and tuple(emit), strength, alpha)
    if key in _mats:
        return _mats[key]
    m = bpy.data.materials.new(str(name or f"m{len(_mats)}"))
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    if emit:
        b.inputs["Emission Color"].default_value = (*emit, 1)
        b.inputs["Emission Strength"].default_value = strength
    if alpha < 1:
        b.inputs["Alpha"].default_value = alpha
        try:
            m.surface_render_method = "BLENDED"
        except AttributeError:
            m.blend_method = "BLEND"
    _mats[key] = m
    return m


def hexc(h):
    h = h.lstrip("#")
    srgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4 for c in srgb)


def _finish(o, m, smooth=False, parent=None, bevel=0.0):
    if m:
        o.data.materials.append(m)
    if smooth:
        bpy.ops.object.shade_smooth()
    if bevel:
        md = o.modifiers.new("bevel", "BEVEL")
        md.width, md.segments = bevel, 3
    if parent:
        o.parent = parent
    return o


def cube(loc, size, m=None, rot=(0, 0, 0), parent=None, bevel=0.0):
    bpy.ops.mesh.primitive_cube_add(location=loc, rotation=rot)
    o = bpy.context.object
    o.scale = (size[0] / 2, size[1] / 2, size[2] / 2)
    return _finish(o, m, parent=parent, bevel=bevel)


def cyl(loc, r, depth, m=None, rot=(0, 0, 0), verts=32, parent=None, r2=None, smooth=True):
    if r2 is None:
        bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=depth, location=loc, rotation=rot, vertices=verts)
    else:
        bpy.ops.mesh.primitive_cone_add(radius1=r, radius2=r2, depth=depth, location=loc, rotation=rot, vertices=verts)
    return _finish(bpy.context.object, m, smooth=smooth, parent=parent)


def cone(loc, r, depth, m=None, rot=(0, 0, 0), verts=32, parent=None, smooth=True):
    bpy.ops.mesh.primitive_cone_add(radius1=r, depth=depth, location=loc, rotation=rot, vertices=verts)
    return _finish(bpy.context.object, m, smooth=smooth, parent=parent)


def sphere(loc, r, m=None, scale=(1, 1, 1), parent=None, seg=32):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=loc, segments=seg, ring_count=seg // 2)
    o = bpy.context.object
    o.scale = scale
    return _finish(o, m, smooth=True, parent=parent)


def torus(loc, R, r, m=None, rot=(0, 0, 0), parent=None):
    bpy.ops.mesh.primitive_torus_add(location=loc, major_radius=R, minor_radius=r, rotation=rot)
    return _finish(bpy.context.object, m, smooth=True, parent=parent)


def empty(loc=(0, 0, 0), parent=None, rot=(0, 0, 0)):
    o = bpy.data.objects.new("e", None)
    bpy.context.collection.objects.link(o)
    o.location, o.rotation_euler = loc, rot
    if parent:
        o.parent = parent
    return o


def plane(loc, size, m=None):
    bpy.ops.mesh.primitive_plane_add(size=size, location=loc)
    return _finish(bpy.context.object, m)


# ---------------------------------------------------------------- animation helpers
def key(o, path, frame, value, index=-1):
    if index >= 0:
        getattr(o, path)[index] = value
    else:
        setattr(o, path, value)
    o.keyframe_insert(path, frame=frame, index=index)


def flicker(owner, path, base, amount, scale=3.0, index=-1):
    """Random flicker on a property (fire light, flame size) with an F-curve noise modifier."""
    if index >= 0:
        getattr(owner, path)[index] = base
    else:
        setattr(owner, path, base)
    owner.keyframe_insert(path, frame=1, index=index)
    ad = owner.animation_data
    for fc in _fcurves(ad):
        if fc.data_path == path and (index < 0 or fc.array_index == index):
            n = fc.modifiers.new("NOISE")
            n.scale, n.strength, n.phase = scale, amount, rng.uniform(0, 100)


def _fcurves(ad):
    """F-curves of an animation (Blender 5 keeps them in slotted actions / channelbags)."""
    act = ad.action if ad else None
    if act is None:
        return []
    if hasattr(act, "fcurves") and len(getattr(act, "fcurves", [])):
        return list(act.fcurves)
    out = []
    for layer in getattr(act, "layers", []):
        for strip in layer.strips:
            for bag in getattr(strip, "channelbags", []):
                out.extend(bag.fcurves)
    return out


def cycle(o):
    """Make an object's keyframed motion repeat forever."""
    for fc in _fcurves(o.animation_data):
        fc.modifiers.new("CYCLES")


# ---------------------------------------------------------------- world, light, camera
def sky(top, horizon, strength=1.0, ground=None, fog=0.0, fog_color=(0.7, 0.75, 0.85)):
    w = bpy.data.worlds.new("sky")
    bpy.context.scene.world = w
    w.use_nodes = True
    nt = w.node_tree
    bg = nt.nodes["Background"]
    tc = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    nt.links.new(sep.outputs["Z"], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], bg.inputs["Color"])
    els = ramp.color_ramp.elements
    els[0].position, els[0].color = 0.48, (*(ground or horizon), 1)
    els[1].position, els[1].color = 0.85, (*top, 1)
    mid = els.new(0.52)
    mid.color = (*horizon, 1)
    bg.inputs["Strength"].default_value = strength
    if fog:
        vol = nt.nodes.new("ShaderNodeVolumePrincipled")
        vol.inputs["Density"].default_value = fog
        vol.inputs["Color"].default_value = (*fog_color, 1)
        nt.links.new(vol.outputs[0], nt.nodes["World Output"].inputs["Volume"])


def sun(rot_deg=(50, 0, 30), energy=3.0, color=(1, 0.95, 0.85), angle=3.0):
    bpy.ops.object.light_add(type="SUN", rotation=tuple(math.radians(a) for a in rot_deg))
    L = bpy.context.object.data
    L.energy, L.color, L.angle = energy, color, math.radians(angle)
    return bpy.context.object


def point(loc, energy, color=(1, 0.6, 0.3), radius=0.2):
    bpy.ops.object.light_add(type="POINT", location=loc)
    L = bpy.context.object.data
    L.energy, L.color, L.shadow_soft_size = energy, color, radius
    return bpy.context.object


def area(loc, energy, size=5, color=(1, 1, 1), rot=(0, 0, 0)):
    bpy.ops.object.light_add(type="AREA", location=loc, rotation=tuple(math.radians(a) for a in rot))
    L = bpy.context.object.data
    L.energy, L.size, L.color = energy, size, color
    return bpy.context.object


def camera(frames, lens=28):
    """frames: [(frame, (x,y,z) position, (x,y,z) look-at point)], eased between keys."""
    bpy.ops.object.camera_add()
    cam = bpy.context.object
    cam.data.lens = lens
    cam.data.clip_end = 2000
    tgt = empty()
    c = cam.constraints.new("TRACK_TO")
    c.target, c.track_axis, c.up_axis = tgt, "TRACK_NEGATIVE_Z", "UP_Y"
    for f, pos, look in frames:
        key(cam, "location", f, pos)
        key(tgt, "location", f, look)
    bpy.context.scene.camera = cam
    return cam


def shake(cam, f0, f1, amount=0.08):
    """Camera shake (explosions)."""
    for f in range(f0, f1 + 1, 2):
        k = 1 - (f - f0) / max(1, f1 - f0)
        base = cam.location.copy()
        key(cam, "rotation_euler", f, (rng.uniform(-1, 1) * amount * k, rng.uniform(-1, 1) * amount * k, 0))


# ---------------------------------------------------------------- nature + places
def ocean(f0, f1, color=(0.02, 0.09, 0.16), size=200, choppy=1.2, scale=1.2, speed=1.0):
    bpy.ops.mesh.primitive_plane_add(size=2, location=(0, 0, 0))
    o = bpy.context.object
    md = o.modifiers.new("ocean", "OCEAN")
    md.spatial_size, md.resolution, md.choppiness, md.wave_scale = 60, 10, choppy, scale
    md.repeat_x = md.repeat_y = max(1, int(size / 60))
    o.location = (-md.repeat_x * 30, -40, 0)
    md.time = f0 / FPS * speed
    md.keyframe_insert("time", frame=f0)
    md.time = f1 / FPS * speed
    md.keyframe_insert("time", frame=f1)
    for fc in _fcurves(o.animation_data):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"
    bpy.ops.object.shade_smooth()
    o.data.materials.append(mat(color, rough=0.12, name="ocean"))
    return o


def ground(color, size=400, z=0.0, rough=0.9, loc=(0, 0)):
    return plane((loc[0], loc[1], z), size, mat(color, rough=rough))


def sand_shore(y0=8, color=(0.55, 0.42, 0.25)):
    """Beach strip rising out of the water (behind the camera's look direction: +y is far)."""
    o = cube((0, y0 + 30, -0.3), (300, 60, 1.0), mat(color, 0.95))
    return o


def palm(loc, h=6.0, lean=0.15):
    trunk_m, leaf_m = mat(hexc("#6b4a2e"), 0.9), mat(hexc("#2f6b2a"), 0.7)
    root = empty(loc)
    n = 6
    for i in range(n):
        z = h * (i + 0.5) / n
        cyl((lean * z * z / h, 0, z), 0.22 - 0.012 * i, h / n * 1.05, trunk_m, parent=root, verts=10)
    top = (lean * h, 0, h)
    for k in range(7):
        a = 2 * math.pi * k / 7
        leaf = cone((top[0] + 1.3 * math.cos(a), top[1] + 1.3 * math.sin(a), top[2] - 0.3), 0.5, 3.0, leaf_m,
                    rot=(math.radians(100) * math.sin(a) * 0 + math.radians(75), 0, a + math.pi / 2), parent=root, verts=4)
        leaf.scale = (0.35, 1.0, 1.0)
    return root


def house(loc, w=3.0, d=3.0, h=2.6, wall="#c9a173", roof="#7a3b1f", rot=0.0, lit=False):
    root = empty(loc, rot=(0, 0, rot))
    cube((0, 0, h / 2), (w, d, h), mat(hexc(wall), 0.85), parent=root, bevel=0.05)
    r = cone((0, 0, h + 0.9), max(w, d) * 0.8, 1.8, mat(hexc(roof), 0.9), parent=root, verts=4, smooth=False)
    r.rotation_euler[2] = math.pi / 4
    cube((0, -d / 2 - 0.01, 0.85), (0.8, 0.05, 1.5), mat(hexc("#3b2414"), 0.8), parent=root)
    if lit:
        for x in (-w / 3, w / 3):
            cube((x, -d / 2 - 0.02, 1.6), (0.55, 0.05, 0.55),
                 mat((0.1, 0.05, 0.02), emit=(1.0, 0.55, 0.2), strength=8, name="window"), parent=root)
    return root


def fort_wall(x0, x1, y, h=4.0, color="#a08a6a", z=0.0):
    m = mat(hexc(color), 0.9)
    cube(((x0 + x1) / 2, y, z + h / 2), (x1 - x0, 2.0, h), m, bevel=0.05)
    x = x0 + 0.5
    while x < x1:
        cube((x, y, z + h + 0.4), (0.9, 2.0, 0.8), m, bevel=0.03)
        x += 1.8
    return m


def tower(loc, r=2.0, h=7.0, color="#9c8565"):
    m = mat(hexc(color), 0.9)
    cyl((loc[0], loc[1], h / 2), r, h, m, verts=24)
    for k in range(10):
        a = 2 * math.pi * k / 10
        cube((loc[0] + r * math.cos(a), loc[1] + r * math.sin(a), h + 0.4), (0.7, 0.7, 0.8), m)


def flag(loc, color="#e8a020", h=4.0, f0=1, f1=200):
    pole = cyl((loc[0], loc[1], loc[2] + h / 2), 0.06, h, mat(hexc("#5a4632"), 0.8), verts=8)
    bpy.ops.mesh.primitive_plane_add(size=1, location=(loc[0] + 0.75, loc[1], loc[2] + h - 0.45))
    f = bpy.context.object
    f.scale = (0.75, 0.45, 1)
    f.rotation_euler = (math.radians(90), 0, 0)
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    sub = f.modifiers.new("s", "SUBSURF")
    sub.levels = sub.render_levels = 4
    sub.subdivision_type = "SIMPLE"
    wave = f.modifiers.new("w", "WAVE")
    wave.use_normal, wave.use_y, wave.height, wave.width, wave.speed = False, False, 0.12, 0.6, 0.3
    f.data.materials.append(mat(hexc(color), 0.7))
    return pole


# ---------------------------------------------------------------- ships + boats
def ship(loc, s=1.0, rot=0.0, hull="#4a2c18", sail="#e9dfc6", cross=True):
    """A galleon: hull, three masts with square sails, a red cross on the main sail, flags."""
    root = empty(loc, rot=(0, 0, rot))
    root.scale = (s, s, s)
    hm = mat(hexc(hull), 0.8)
    cube((0, 0, 1.0), (9, 2.8, 2.0), hm, parent=root, bevel=0.3)
    cube((3.6, 0, 2.4), (2.4, 2.6, 1.2), hm, parent=root, bevel=0.15)            # stern castle
    bow = cone((-5.6, 0, 1.3), 1.4, 2.6, hm, rot=(0, math.radians(-90), 0), parent=root, verts=4)
    bow.scale = (0.8, 1.0, 1.0)
    cube((0, 0, 2.05), (9.2, 3.0, 0.15), mat(hexc("#c9a24a"), 0.5, 0.6), parent=root)  # gold rail
    for x in (-2.8, -1.2, 0.4, 2.0):                                             # gun ports
        for side in (-1, 1):
            cube((x, side * 1.41, 1.2), (0.5, 0.05, 0.4), mat((0.02, 0.02, 0.02)), parent=root)
    sm, mm = mat(hexc(sail), 0.9), mat(hexc("#3a2414"), 0.8)
    for x, h in ((-2.6, 7.5), (0.2, 9.0), (3.0, 7.0)):
        cyl((x, 0, h / 2 + 1), 0.1, h, mm, parent=root, verts=8)
        for k, (sw, sh) in enumerate(((3.2, 2.0), (2.6, 1.6))):
            sz = 1 + h * (0.45 + 0.3 * k)
            sl = cube((x + 0.15, 0, sz), (0.08, sw, sh), sm, parent=root)
            sl.modifiers.new("bend", "SIMPLE_DEFORM").deform_method = "BEND"
            sl.modifiers["bend"].angle, sl.modifiers["bend"].deform_axis = math.radians(30), "Z"
            if cross and x == 0.2 and k == 0:
                rm = mat(hexc("#b3241c"), 0.8)
                cube((x + 0.06, 0, sz), (0.1, 0.25, 1.4), rm, parent=root)
                cube((x + 0.06, 0, sz + 0.15), (0.1, 1.2, 0.25), rm, parent=root)
        cube((x + 0.4, 0, h + 1.2), (0.6, 0.02, 0.35), mat(hexc("#b3241c"), 0.8), parent=root)
    return root


def boat(loc, s=1.0, rot=0.0, color="#5a3a22"):
    root = empty(loc, rot=(0, 0, rot))
    root.scale = (s, s, s)
    b = cyl((0, 0, 0.25), 0.6, 3.2, mat(hexc(color), 0.85), rot=(0, math.radians(90), 0), parent=root, verts=16)
    b.scale = (1, 1.0, 1)
    cube((0, 0, 0.55), (3.3, 1.3, 0.5), mat((0, 0, 0), alpha=0.0, name="cut"), parent=root)  # flat top (hidden)
    return root


def bob(o, f0, f1, amp=0.12, period=60, roll=3.0):
    """Gentle rocking on the waves."""
    z0 = o.location.z
    for f in range(f0, f1 + period, period // 2):
        up = ((f - f0) // (period // 2)) % 2
        key(o, "location", f, z0 + (amp if up else -amp), 2)
        key(o, "rotation_euler", f, math.radians(roll if up else -roll), 0)


def move(o, f0, f1, to, ease=True):
    key(o, "location", f0, tuple(o.location))
    key(o, "location", f1, to)


# ---------------------------------------------------------------- people
SKIN = "#b07a52"


def person(loc, kind="queen", rot=0.0, s=1.0, cloth="#b3241c", trim="#e0b040"):
    """Stylised toy-like person. Returns {'root', 'arm_l', 'arm_r', 'head'} (empties to animate)."""
    root = empty(loc, rot=(0, 0, rot))
    root.scale = (s, s, s)
    skin, cm, tm = mat(hexc(SKIN), 0.6), mat(hexc(cloth), 0.75), mat(hexc(trim), 0.35, 0.7)
    dark = mat(hexc("#1b1410"), 0.6)
    if kind in ("queen", "fisher_w"):
        cyl((0, 0, 0.75), 0.55, 1.5, cm, parent=root, r2=0.24)                  # saree skirt
        torus((0, 0, 0.1), 0.53, 0.05, tm, parent=root)
    else:
        for x in (-0.15, 0.15):
            cyl((x, 0, 0.45), 0.11, 0.9, mat(hexc("#2b2622"), 0.8), parent=root)
        cyl((0, 0, 1.15), 0.33, 0.6, cm, parent=root, r2=0.28)
    cyl((0, 0, 1.75), 0.26, 0.7, cm, parent=root, r2=0.2)                       # torso
    if kind == "queen":
        cyl((0.05, -0.05, 1.7), 0.27, 0.75, tm, parent=root, r2=0.21).scale = (0.5, 1.02, 1)  # pallu
    head = empty((0, 0, 2.35), parent=root)
    sphere((0, 0, 0), 0.27, skin, parent=head)
    for x in (-0.09, 0.09):                                                       # eyes
        sphere((x, -0.235, 0.03), 0.04, dark, parent=head, seg=12)
    if kind == "queen":
        sphere((0, 0.12, 0.08), 0.26, dark, parent=head, scale=(1.05, 1, 0.9))   # hair
        sphere((0, 0.27, 0.05), 0.15, dark, parent=head)                           # bun
        torus((0, 0, 0.22), 0.2, 0.04, tm, parent=head)                            # crown band
        for k in range(5):
            a = math.pi * (0.15 + 0.7 * k / 4) + math.pi
            cone((0.2 * math.cos(a), 0.2 * math.sin(a), 0.34), 0.05, 0.2, tm, parent=head, verts=6)
    elif kind == "soldier":
        sphere((0, 0, 0.08), 0.29, mat(hexc("#8a8f98"), 0.3, 0.9), parent=head, scale=(1, 1, 0.75))
        cone((0, 0, 0.38), 0.05, 0.25, mat(hexc("#8a8f98"), 0.3, 0.9), parent=head)
    elif kind == "messenger":                                                        # foreign envoy: hat, beard
        cyl((0, 0, 0.25), 0.45, 0.04, dark, parent=head, verts=24)
        cyl((0, 0, 0.36), 0.22, 0.22, dark, parent=head, verts=24)
        sphere((0, -0.16, -0.16), 0.15, mat(hexc("#4a3020"), 0.8), parent=head, scale=(1.1, 0.7, 1.1))
    elif kind in ("fisher", "fisher_w"):
        sphere((0, 0.05, 0.12), 0.27, mat(hexc("#e6dcc4"), 0.8), parent=head, scale=(1, 1, 0.6))  # cloth wrap
    arms = {}
    for side, name in ((-1, "arm_l"), (1, "arm_r")):
        sh = empty((side * 0.32, 0, 2.02), parent=root)
        cyl((0, 0, -0.32), 0.075, 0.64, cm if kind != "queen" else skin, parent=sh, verts=12)
        sphere((0, 0, -0.66), 0.085, skin, parent=sh, seg=12)
        sh.rotation_euler = (0, side * math.radians(8), 0)
        arms[name] = sh
    return {"root": root, "head": head, **arms}


def sword(arm, color="#d8dde6"):
    hilt = empty((0, 0, -0.68), parent=arm)
    cube((0, 0, -0.55), (0.05, 0.12, 1.1), mat(hexc(color), 0.2, 1.0), parent=hilt)
    cube((0, 0, 0.0), (0.06, 0.32, 0.06), mat(hexc("#c9a24a"), 0.4, 0.8), parent=hilt)
    hilt.rotation_euler = (math.radians(180), 0, 0)
    return hilt


def raise_arm(p, side, f0, f1, angle=150, hold=None):
    arm = p[side]
    sgn = -1 if side == "arm_l" else 1
    key(arm, "rotation_euler", f0, (0, sgn * math.radians(8), 0))
    key(arm, "rotation_euler", f1, (math.radians(-angle) * 0.25, sgn * math.radians(angle), 0))
    if hold:
        key(arm, "rotation_euler", hold, (math.radians(-angle) * 0.25, sgn * math.radians(angle), 0))


def point_at(p, side, f0, f1):
    arm = p[side]
    sgn = -1 if side == "arm_l" else 1
    key(arm, "rotation_euler", f0, (0, sgn * math.radians(8), 0))
    key(arm, "rotation_euler", f1, (math.radians(80), sgn * math.radians(20), 0))


def idle(p, f0, f1, period=48):
    """Breathing / weight shift so nobody stands frozen."""
    r = p["root"]
    for f in range(f0, f1 + period, period // 2):
        up = ((f - f0) // (period // 2)) % 2
        key(r, "scale", f, r.scale[2] * (1.015 if up else 1.0), 2)
        key(p["head"], "rotation_euler", f, math.radians(4 if up else -3), 2)


def walk(p, f0, f1, to):
    r = p["root"]
    move(r, f0, f1, to)
    for f in range(f0, f1 + 1, 6):
        up = ((f - f0) // 6) % 2
        key(r, "rotation_euler", f, math.radians(4 if up else -4), 1)
        for side, sgn in (("arm_l", 1), ("arm_r", -1)):
            key(p[side], "rotation_euler", f, math.radians(25 if up else -25) * sgn, 0)


# ---------------------------------------------------------------- fire, smoke, arrows, cannons
FIRE = (1.0, 0.45, 0.1)


def flame(loc, s=1.0, light=200):
    root = empty(loc)
    for i, (c, k) in enumerate((((1.0, 0.25, 0.03), 1.0), ((1.0, 0.6, 0.12), 0.7), ((1.0, 0.9, 0.5), 0.4))):
        f = cone((rng.uniform(-0.05, 0.05) * s, 0, 0.5 * s * k), 0.3 * s * k, 1.1 * s * k,
                 mat(c, emit=c, strength=4.5 - 1.2 * i, name=f"flame{i}"), parent=root, verts=10)
        flicker(f, "scale", 1.0, 0.25, scale=2.0 + i, index=2)
        flicker(f, "scale", 1.0, 0.12, scale=2.5 + i, index=0)
    if light:
        L = point((loc[0], loc[1], loc[2] + 0.8 * s), light, FIRE, 0.4)
        flicker(L.data, "energy", light, light * 0.35, scale=1.5)
    return root


def torch(loc, h=1.6):
    cyl((loc[0], loc[1], loc[2] + h / 2), 0.05, h, mat(hexc("#4a3020"), 0.9), verts=8)
    return flame((loc[0], loc[1], loc[2] + h), 0.35, light=300)


def smoke(loc, f0, f1, n=6, s=1.0, color=(0.08, 0.08, 0.09)):
    m = mat(color, 1.0, alpha=0.55, name="smoke")
    for i in range(n):
        st = f0 + i * max(1, (f1 - f0) // (n + 2))
        o = sphere((loc[0] + rng.uniform(-1, 1) * s, loc[1] + rng.uniform(-1, 1) * s, loc[2]), 0.6 * s, m, seg=16)
        key(o, "scale", f0 - 1, (0.001, 0.001, 0.001))
        key(o, "scale", st, (0.3, 0.3, 0.3))
        key(o, "scale", min(f1, st + 60), (2.2, 2.2, 1.8))
        key(o, "location", st, tuple(o.location))
        key(o, "location", min(f1, st + 60), (o.location.x + rng.uniform(-1, 1), o.location.y, o.location.z + 4 * s))


def cannon_flash(loc, f, s=1.0):
    o = sphere(loc, 0.7 * s, mat((1, 0.7, 0.3), emit=(1, 0.7, 0.3), strength=30, name="flash"), seg=16)
    key(o, "scale", f - 1, (0.001,) * 3)
    key(o, "scale", f, (1.4,) * 3)
    key(o, "scale", f + 5, (0.001,) * 3)
    L = point(loc, 0, (1, 0.7, 0.3), 1)
    key(L.data, "energy", f - 1, 0)
    key(L.data, "energy", f, 8000 * s)
    key(L.data, "energy", f + 6, 0)


def arrow(start, end, f0, f1, arc=8.0):
    """Burning arrow flying on an arc (keyframed every 3 frames)."""
    root = empty(start)
    cyl((0, 0, 0), 0.03, 1.0, mat(hexc("#3a2a1a")), rot=(0, math.radians(90), 0), parent=root, verts=6)
    head = sphere((0.55, 0, 0), 0.12, mat(FIRE, emit=FIRE, strength=25, name="arrowfire"), parent=root, seg=12)
    head.scale = (2.2, 1, 1)
    key(root, "scale", f0 - 1, (0.001,) * 3)
    key(root, "scale", f0, (1, 1, 1))
    sv, ev = Vector(start), Vector(end)
    steps = max(2, (f1 - f0) // 3)
    prev = sv
    for i in range(steps + 1):
        t = i / steps
        p = sv.lerp(ev, t) + Vector((0, 0, arc * 4 * t * (1 - t)))
        f = f0 + round(t * (f1 - f0))
        key(root, "location", f, tuple(p))
        d = (p - prev) if i else (sv.lerp(ev, 0.05) + Vector((0, 0, arc * 0.19)) - sv)
        yaw = math.atan2(d.y, d.x)
        pitch = -math.atan2(d.z, math.hypot(d.x, d.y))
        key(root, "rotation_euler", f, (0, pitch, yaw))
        prev = p
    key(root, "scale", f1 + 1, (0.001,) * 3)
    return root


# ---------------------------------------------------------------- text
def text(body, loc, size=1.0, color=(1, 1, 1), emit=0.0, font="Montserrat-ExtraBold.ttf", extrude=0.08,
         rot=(90, 0, 0), align="CENTER"):
    bpy.ops.object.text_add(location=loc, rotation=tuple(math.radians(a) for a in rot))
    t = bpy.context.object
    t.data.body = body
    t.data.font = bpy.data.fonts.load(str(FONTS / font), check_existing=True)
    t.data.size, t.data.extrude, t.data.bevel_depth = size, extrude, 0.01
    t.data.align_x, t.data.align_y = align, "CENTER"
    t.data.materials.append(mat(color, 0.4, emit=color if emit else None, strength=emit))
    return t


def pop_in(o, f, dur=8, s=1.0):
    key(o, "scale", f - 1, (0.001,) * 3)
    key(o, "scale", f + dur, (s * 1.15,) * 3)
    key(o, "scale", f + dur + 4, (s,) * 3)


def hide_after(o, f):
    key(o, "scale", f, tuple(o.scale))
    key(o, "scale", f + 6, (0.001,) * 3)


# ---------------------------------------------------------------- tech props (learning videos)
NEON = {"cyan": (0.1, 0.8, 1.0), "green": (0.2, 1.0, 0.45), "red": (1.0, 0.2, 0.2), "amber": (1.0, 0.65, 0.1),
        "violet": (0.6, 0.35, 1.0)}


def tech_floor(color=(0.015, 0.02, 0.035), line=(0.1, 0.6, 1.0)):
    o = plane((0, 0, 0), 400)
    m = bpy.data.materials.new("grid")
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*color, 1)
    b.inputs["Roughness"].default_value = 0.25
    br = nt.nodes.new("ShaderNodeTexBrick")
    br.inputs["Scale"].default_value = 180
    br.inputs["Mortar Size"].default_value = 0.012
    br.inputs["Brick Width"].default_value = 1.0
    br.inputs["Row Height"].default_value = 1.0
    br.offset = 0
    br.inputs["Color1"].default_value = (0, 0, 0, 1)
    br.inputs["Color2"].default_value = (0, 0, 0, 1)
    br.inputs["Mortar"].default_value = (*line, 1)
    nt.links.new(br.outputs["Color"], b.inputs["Emission Color"])
    b.inputs["Emission Strength"].default_value = 0.5
    o.data.materials.append(m)
    return o


def phone(loc, s=1.0, rot=0.0, screen="cyan"):
    root = empty(loc, rot=(0, 0, rot))
    root.scale = (s, s, s)
    cube((0, 0, 1.6), (1.6, 0.18, 3.2), mat(hexc("#15171c"), 0.3, 0.5), parent=root, bevel=0.2)
    c = NEON[screen]
    cube((0, -0.1, 1.6), (1.4, 0.02, 2.9), mat(tuple(v * 0.2 for v in c), emit=c, strength=3, name=f"scr{screen}"),
         parent=root, bevel=0.1)
    return root


def server(loc, s=1.0, rot=0.0, n=4):
    root = empty(loc, rot=(0, 0, rot))
    root.scale = (s, s, s)
    for i in range(n):
        cube((0, 0, 0.45 + i * 0.85), (2.2, 1.6, 0.75), mat(hexc("#232833"), 0.35, 0.6), parent=root, bevel=0.05)
        for k in range(3):
            cube((-0.7 + k * 0.25, -0.81, 0.45 + i * 0.85), (0.12, 0.02, 0.12),
                 mat(NEON["green" if (i + k) % 3 else "amber"], emit=NEON["green" if (i + k) % 3 else "amber"],
                     strength=6, name=f"led{(i + k) % 3 > 0}"), parent=root)
    return root


def database(loc, s=1.0, color="violet"):
    root = empty(loc)
    root.scale = (s, s, s)
    c = NEON[color]
    for i in range(3):
        cyl((0, 0, 0.55 + i * 1.05), 1.1, 0.9, mat(hexc("#2a2f3d"), 0.35, 0.6), parent=root)
        torus((0, 0, 0.98 + i * 1.05), 1.1, 0.04, mat(c, emit=c, strength=6, name=f"band{color}"), parent=root)
    return root


def chip(loc, label="CACHE", s=1.0, color="amber"):
    root = empty(loc)
    root.scale = (s, s, s)
    c = NEON[color]
    cube((0, 0, 0.5), (2.6, 2.6, 0.6), mat(hexc("#1c2029"), 0.3, 0.6), parent=root, bevel=0.08)
    cube((0, 0, 0.82), (2.0, 2.0, 0.06), mat(tuple(v * 0.3 for v in c), emit=c, strength=4, name=f"chip{color}"),
         parent=root, bevel=0.05)
    for k in range(6):
        for side in (-1, 1):
            cube((-1.0 + k * 0.4, side * 1.4, 0.4), (0.12, 0.3, 0.1), mat(hexc("#c9a24a"), 0.3, 1.0), parent=root)
            cube((side * 1.4, -1.0 + k * 0.4, 0.4), (0.3, 0.12, 0.1), mat(hexc("#c9a24a"), 0.3, 1.0), parent=root)
    t = text(label, (0, 0, 0.86), 0.42, (0.05, 0.05, 0.05), rot=(0, 0, 0), extrude=0.02)
    t.parent = root
    return root


def packet(path, f0, f1, color="cyan", r=0.22, trail=True):
    """A glowing data packet travelling along a list of points."""
    c = NEON[color]
    o = sphere(path[0], r, mat(c, emit=c, strength=20, name=f"pk{color}"), seg=16)
    key(o, "scale", f0 - 1, (0.001,) * 3)
    key(o, "scale", f0, (1, 1, 1))
    n = len(path) - 1
    for i, p in enumerate(path):
        key(o, "location", f0 + round((f1 - f0) * i / n), p)
    key(o, "scale", f1, (1, 1, 1))
    key(o, "scale", f1 + 2, (0.001,) * 3)
    return o


def beam(a, b, color="cyan", r=0.04, strength=4):
    """A glowing line between two points (a cable / connection)."""
    a, b = Vector(a), Vector(b)
    mid, d = (a + b) / 2, b - a
    o = cyl(tuple(mid), r, d.length, mat(NEON[color], emit=NEON[color], strength=strength, name=f"beam{color}"), verts=8)
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = d.to_track_quat("Z", "Y")
    return o


def clock(loc, s=1.0, f0=1, f1=100, spin=6):
    root = empty(loc, rot=(math.radians(90), 0, 0))
    root.scale = (s, s, s)
    cyl((0, 0, 0), 1.0, 0.15, mat(hexc("#f2efe6"), 0.5), parent=root)
    torus((0, 0, 0.08), 1.0, 0.07, mat(NEON["red"], emit=NEON["red"], strength=4, name="clockring"), parent=root)
    hand = empty((0, 0, 0.1), parent=root)
    cube((0, 0.35, 0), (0.08, 0.7, 0.04), mat((0.05, 0.05, 0.05)), parent=hand)
    key(hand, "rotation_euler", f0, (0, 0, 0))
    key(hand, "rotation_euler", f1, (0, 0, -spin * math.pi))
    return root
