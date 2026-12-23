"""Scene dressing: cheap, reusable fillers so a shot never feels empty.

Everything is low poly and instanced (many objects share ONE mesh datablock), animation is F-curve
noise / cycles (no simulations), shafts / haze / vignette are single transparent cards. EEVEE + CPU-runner friendly.

Conventions (same as kit.py): +y is away from the camera, +z up, 1 unit ~ 1 m (kit people are toy-sized).
Every helper takes a `seed` so the result is deterministic. Call `begin(f0, f1)` (the presets do it for you)
so animated things loop over the shot's frame range.

One call presets:   fill_shore, fill_fort_courtyard, fill_sea_battle_night, fill_village, fill_lab
Building blocks:    hills, coastline, gopuram, far_town, stars            (background silhouettes)
                    fg_leaves, fg_rope, fg_cannon, fg_pillar              (foreground framing, camera-parented)
                    scatter(kind, n, area, seed, ...)                     (rock grass bush palm crate barrel sack net
                                                                           boat stall hut diya lamp_post)
                    bird_flock, gulls, clouds, sway, motes, sparks, rain, crowd, banners
                    god_rays, haze, vignette, dof                         (atmosphere)
                    glb_prop(path, ...)                                   (optional CC0 prop packs, never required)
"""
from __future__ import annotations

import math
import random
from pathlib import Path

import bpy
from mathutils import Vector

import kit as K
from kit import hexc

R = math.radians
_range = [1, 240]
ROOT = Path(__file__).resolve().parents[2]
ASSET_DIR = ROOT / "out" / "_assets" / "characters"


# ================================================================== plumbing
def begin(f0=1, f1=240):
    """Set the frame range animated fillers loop over and drop stale cached materials (after kit.reset())."""
    _range[:] = [f0, f1]
    for k in [k for k, m in K._mats.items() if not _alive(m)]:
        del K._mats[k]


def _alive(m):
    try:
        return m.name in bpy.data.materials
    except ReferenceError:
        return False


def _mat(color, rough=0.9, name=None, **kw):
    return K.mat(color, rough, name=name or f"dr_{tuple(round(c, 2) for c in color)}_{rough}_{sorted(kw.items())}", **kw)


def _sil(color, strength=1.0):
    """Flat unlit silhouette material (distant layers must not depend on scene lights)."""
    return K.mat((0, 0, 0), 1.0, emit=color, strength=strength, name=f"dr_sil_{tuple(round(c, 3) for c in color)}_{strength}")


def _glow(color, strength=8.0):
    return K.mat(color, 0.5, emit=color, strength=strength, name=f"dr_glow_{tuple(round(c, 2) for c in color)}_{strength}")


def _join(parts, name):
    """Bake transforms, join into one mesh datablock, drop the temp object, return the mesh."""
    bpy.ops.object.select_all(action="DESELECT")
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bpy.ops.object.join()
    o = bpy.context.object
    me = o.data
    me.name = name
    bpy.data.objects.remove(o, do_unlink=True)
    return me


def _proto(name, builder):
    me = bpy.data.meshes.get(name)
    if me is None:
        me = _join(builder(), name)
    return me


def _put(me, loc=(0, 0, 0), rot=(0, 0, 0), scale=1.0, parent=None):
    o = bpy.data.objects.new(me.name, me)
    bpy.context.scene.collection.objects.link(o)
    o.location, o.rotation_euler = loc, rot
    o.scale = (scale,) * 3 if isinstance(scale, (int, float)) else scale
    if parent:
        o.parent = parent
    return o


def _linear(o):
    for fc in K._fcurves(o.animation_data):
        for kp in fc.keyframe_points:
            kp.interpolation = "LINEAR"


def _noise(o, path, index, strength, scale, rnd, base=None):
    """Add an F-curve NOISE modifier on a property (sway, drift, blink)."""
    cur = getattr(o, path)
    if base is not None:
        if index >= 0:
            cur[index] = base
        else:
            setattr(o, path, base)
    o.keyframe_insert(path, frame=1, index=index)
    for fc in K._fcurves(o.animation_data):
        if fc.data_path == path and (index < 0 or fc.array_index == index) and not any(
                m.type == "NOISE" for m in fc.modifiers):
            n = fc.modifiers.new("NOISE")
            n.scale, n.strength, n.phase = scale, strength, rnd.uniform(0, 200)


def _cam(cam):
    return cam or bpy.context.scene.camera


UNIT = 1.8   # prop size multiplier: kit people are toy-sized (~3 m tall), so 1 m props would look like dolls' furniture


def _views(cam):
    """Camera pose (position, flat forward, flat right, horizontal tan(half fov)) at the first and last frame."""
    sc = bpy.context.scene
    cur = sc.frame_current
    out = []
    for f in (_range[0], _range[1]):
        sc.frame_set(f)
        bpy.context.view_layer.update()
        mw = cam.matrix_world
        fwd = -(mw.to_3x3() @ Vector((0, 0, 1)))
        fwd.z = 0
        fwd.normalize()
        right = fwd.cross(Vector((0, 0, 1)))
        out.append((mw.translation.copy(), fwd, right, 18.0 / cam.data.lens * 1080 / 1920))
    sc.frame_set(cur)
    return out


def view_u(views, x, y, min_depth=2.0):
    """Normalised screen position of a ground point: |u|<1 is inside the frame (best over the shot's views); None if behind."""
    best = None
    for pos, fwd, right, th in views:
        d = Vector((x, y, 0)) - Vector((pos.x, pos.y, 0))
        depth = d.dot(fwd)
        if depth < min_depth:
            continue
        u = d.dot(right) / (depth * th)
        if best is None or abs(u) < abs(best):
            best = u
    return best


def _col(h):
    return hexc(h) if isinstance(h, str) else h


def _mix(a, b, t):
    return tuple(a[i] + (b[i] - a[i]) * t for i in range(3))


def _card_mat(name, color, strength, kind):
    """Transparent emissive gradient card. kind: ray | haze | vignette."""
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    N = nt.nodes.new
    out, mix, tr, em = (N("ShaderNodeOutputMaterial"), N("ShaderNodeMixShader"),
                        N("ShaderNodeBsdfTransparent"), N("ShaderNodeEmission"))
    em.inputs["Color"].default_value = (*color, 1)
    uv, sep = N("ShaderNodeTexCoord"), N("ShaderNodeSeparateXYZ")
    nt.links.new(uv.outputs["UV"], sep.inputs[0])

    def math_(op, a=None, b=None, clamp=False):
        n = N("ShaderNodeMath")
        n.operation, n.use_clamp = op, clamp
        for i, v in enumerate((a, b)):
            if v is None:
                continue
            if isinstance(v, (int, float)):
                n.inputs[i].default_value = v
            else:
                nt.links.new(v, n.inputs[i])
        return n.outputs[0]

    U, V = sep.outputs["X"], sep.outputs["Y"]
    if kind == "ray":
        edge = math_("POWER", math_("SUBTRACT", 1.0, math_("ABSOLUTE", math_("SUBTRACT", math_("MULTIPLY", U, 2.0), 1.0))), 1.5)
        along = math_("MULTIPLY", math_("SUBTRACT", 1.0, V), math_("MINIMUM", math_("MULTIPLY", V, 8.0), 1.0))
        a = math_("MULTIPLY", math_("MULTIPLY", edge, along), strength, clamp=True)
    elif kind == "haze":
        a = math_("MULTIPLY", math_("POWER", math_("SUBTRACT", 1.0, V), 1.6), strength, clamp=True)
    elif kind == "sky":
        mixc = N("ShaderNodeMix")
        mixc.data_type = "RGBA"
        mixc.inputs["Factor"].default_value = 0.0
        nt.links.new(math_("POWER", V, 1.8, clamp=True), mixc.inputs["Factor"])
        mixc.inputs["A"].default_value = (*color, 1)
        mixc.inputs["B"].default_value = (*strength, 1)
        em2 = N("ShaderNodeEmission")
        nt.links.new(mixc.outputs["Result"], em2.inputs["Color"])
        nt.links.new(em2.outputs[0], out.inputs[0])
        return m
    elif kind == "glow":
        vs = N("ShaderNodeVectorMath")
        vs.operation = "SUBTRACT"
        nt.links.new(uv.outputs["UV"], vs.inputs[0])
        vs.inputs[1].default_value = (0.5, 0.5, 0)
        ln = N("ShaderNodeVectorMath")
        ln.operation = "LENGTH"
        nt.links.new(vs.outputs[0], ln.inputs[0])
        a = math_("MULTIPLY", math_("POWER", math_("SUBTRACT", 1.0, math_("MULTIPLY", ln.outputs["Value"], 2.0, clamp=True)), 2.5),
                  strength, clamp=True)
    else:  # vignette
        vs = N("ShaderNodeVectorMath")
        vs.operation = "SUBTRACT"
        nt.links.new(uv.outputs["UV"], vs.inputs[0])
        vs.inputs[1].default_value = (0.5, 0.5, 0)
        ln = N("ShaderNodeVectorMath")
        ln.operation = "LENGTH"
        nt.links.new(vs.outputs[0], ln.inputs[0])
        mr = N("ShaderNodeMapRange")
        mr.inputs["From Min"].default_value, mr.inputs["From Max"].default_value = 0.30, 0.78
        mr.inputs["To Min"].default_value, mr.inputs["To Max"].default_value = 0.0, strength
        mr.clamp = True
        nt.links.new(ln.outputs["Value"], mr.inputs["Value"])
        a = mr.outputs["Result"]
    nt.links.new(a, mix.inputs[0])
    nt.links.new(tr.outputs[0], mix.inputs[1])
    nt.links.new(em.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs[0])
    try:
        m.surface_render_method = "BLENDED"
    except AttributeError:
        m.blend_method = "BLEND"
    m.use_backface_culling = False
    return m


def _card(loc, size, mat_, rot=(0, 0, 0), name="card"):
    bpy.ops.mesh.primitive_plane_add(size=1, location=loc, rotation=rot)
    o = bpy.context.object
    o.name = name
    o.scale = (size[0], size[1], 1)
    o.data.materials.append(mat_)
    for attr in ("visible_shadow", "visible_glossy", "visible_transmission", "visible_diffuse", "visible_volume_scatter"):
        if hasattr(o, attr):
            setattr(o, attr, False)
    return o


# ================================================================== prototypes (one mesh each, instanced)
def _rock():
    rnd = random.Random(5)
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=1)
    o = bpy.context.object
    for v in o.data.vertices:
        v.co *= rnd.uniform(0.75, 1.15)
    o.scale = (1.2, 1.0, 0.65)
    o.data.materials.append(_mat(hexc("#6f6657"), 0.95, name="dr_rock"))
    bpy.ops.object.shade_flat()
    return [o]


def _grass():
    m = _mat(hexc("#4f7a2c"), 0.9, name="dr_grass")
    m2 = _mat(hexc("#7d9a3a"), 0.9, name="dr_grass2")
    parts = []
    for i in range(7):
        a = i / 7 * 2 * math.pi
        lean = 0.22 + 0.05 * (i % 3)
        h = 0.55 + 0.18 * (i % 3)
        c = K.cone((math.cos(a) * 0.08, math.sin(a) * 0.08, h / 2), 0.045, h, m if i % 2 else m2,
                   rot=(math.sin(a) * lean, -math.cos(a) * lean, 0), verts=4, smooth=False)
        parts.append(c)
    return parts


def _bush():
    m = _mat(hexc("#2f5f27"), 0.95, name="dr_bush")
    m2 = _mat(hexc("#437a30"), 0.95, name="dr_bush2")
    return [K.sphere((0, 0, 0.5), 0.7, m, (1.2, 1, 0.8), seg=8),
            K.sphere((0.6, 0.2, 0.4), 0.5, m2, seg=8), K.sphere((-0.55, -0.1, 0.38), 0.45, m2, seg=8)]


def _palm():
    tm, lm = _mat(hexc("#6b4a2e"), 0.9, name="dr_trunk"), _mat(hexc("#2f6b2a"), 0.75, name="dr_palmleaf")
    lm2 = _mat(hexc("#3f7d30"), 0.75, name="dr_palmleaf2")
    parts, h, n = [], 7.0, 12
    lean = 0.16

    def cx(z):
        return lean * z * z / h

    for i in range(n):                      # tapered, curved, overlapping trunk segments tilted along the curve
        z0, z1 = h * i / n, h * (i + 1) / n
        x0, x1 = cx(z0), cx(z1)
        r0, r1 = 0.27 - 0.1 * z0 / h, 0.27 - 0.1 * z1 / h
        L = math.hypot(x1 - x0, z1 - z0)
        tilt = math.atan2(x1 - x0, z1 - z0)
        parts.append(K.cyl(((x0 + x1) / 2, 0, (z0 + z1) / 2), r0, L * 1.15, tm, rot=(0, tilt, 0), verts=8, r2=r1))
    tx, tz = cx(h), h
    for k in range(8):
        a = 2 * math.pi * k / 8
        leaf = K.cone((tx + 1.35 * math.cos(a), 1.35 * math.sin(a), tz - 0.35), 0.5, 3.0, lm if k % 2 else lm2,
                      rot=(0, 0, 0), verts=4, smooth=False)
        leaf.scale = (0.35, 1.0, 1.0)
        leaf.rotation_euler = (R(75), 0, a + math.pi / 2)
        parts.append(leaf)
    return parts


def _crate():
    m, d = _mat(hexc("#8a6236"), 0.85, name="dr_crate"), _mat(hexc("#5a3d20"), 0.9, name="dr_crate_d")
    parts = [K.cube((0, 0, 0.4), (0.8, 0.8, 0.8), m)]
    for s in (-1, 1):
        parts.append(K.cube((0.41 * s, 0, 0.4), (0.06, 0.84, 0.84), d))
        parts.append(K.cube((0, 0.41 * s, 0.4), (0.84, 0.06, 0.84), d))
    return parts


def _barrel():
    m, d = _mat(hexc("#7a4f2a"), 0.8, name="dr_barrel"), _mat(hexc("#2a2a2a"), 0.5, metal=0.6, name="dr_hoop")
    parts = [K.cyl((0, 0, 0.45), 0.36, 0.9, m, verts=10, smooth=False)]
    for z in (0.18, 0.72):
        parts.append(K.cyl((0, 0, z), 0.375, 0.06, d, verts=10, smooth=False))
    return parts


def _sack():
    m = _mat(hexc("#b99d6c"), 0.95, name="dr_sack")
    return [K.sphere((0, 0, 0.3), 0.4, m, (1, 0.8, 0.8), seg=8), K.cone((0, 0, 0.72), 0.14, 0.2, m, verts=6, smooth=False)]


def _net():
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=9, y_subdivisions=6, size=1)
    o = bpy.context.object
    o.scale = (1.8, 1.2, 1)
    rnd = random.Random(2)
    for v in o.data.vertices:
        v.co.z = rnd.uniform(0, 0.07)
    wf = o.modifiers.new("wf", "WIREFRAME")
    wf.thickness = 0.025
    bpy.ops.object.modifier_apply(modifier="wf")
    o.data.materials.append(_mat(hexc("#7a6a45"), 0.95, name="dr_net"))
    return [o]


def _boat():
    hm = _mat(hexc("#5a3a22"), 0.85, name="dr_boat")
    trim = _mat(hexc("#c2552b"), 0.8, name="dr_boat_trim")
    hull = K.sphere((0, 0, 0.1), 1.0, hm, (2.4, 0.62, 0.4), seg=10)
    return [hull, K.cube((0, 0, 0.42), (4.4, 0.16, 0.08), trim),
            K.cyl((0.4, 0, 1.4), 0.05, 2.2, _mat(hexc("#3a2414"), 0.8, name="dr_mast"), verts=6, smooth=False)]


def _stall():
    cm = [_mat(hexc(c), 0.9, name=f"dr_cloth{c}") for c in ("#b3241c", "#e0a82a", "#2f6fa8", "#e8e0c8")]
    wood = _mat(hexc("#6b4a2e"), 0.9, name="dr_stallwood")
    parts = []
    for x in (-1.1, 1.1):
        for y in (-0.7, 0.7):
            parts.append(K.cyl((x, y, 1.2), 0.05, 2.4, wood, verts=6, smooth=False))
    for i in range(4):
        c = K.cube((-0.825 + i * 0.55, 0, 2.5), (0.55, 1.9, 0.07), cm[i % 2], rot=(R(12), 0, 0))
        parts.append(c)
    parts.append(K.cube((0, -0.2, 0.8), (2.0, 0.8, 0.12), wood))
    goods = [hexc(c) for c in ("#d4392a", "#e8a32a", "#7da83a", "#c9622a")]
    for i in range(5):
        parts.append(K.sphere((-0.8 + i * 0.4, -0.2, 0.98), 0.17, _mat(goods[i % 4], 0.7, name=f"dr_good{i % 4}"), seg=6))
    return parts


def _hut():
    wm, tm = _mat(hexc("#a98a5c"), 0.95, name="dr_hutwall"), _mat(hexc("#8a7a3a"), 1.0, name="dr_thatch")
    dm = _mat(hexc("#2b1b10"), 0.9, name="dr_hutdoor")
    return [K.cyl((0, 0, 0.8), 1.35, 1.6, wm, verts=8, smooth=False),
            K.cone((0, 0, 2.2), 1.9, 1.9, tm, verts=8, smooth=False),
            K.cube((0, -1.3, 0.65), (0.6, 0.12, 1.1), dm)]


def _diya():
    return [K.cyl((0, 0, 0.05), 0.12, 0.1, _mat(hexc("#a8552a"), 0.7, name="dr_diya"), verts=8, smooth=False),
            K.sphere((0, 0, 0.17), 0.07, _glow((1.0, 0.6, 0.15), 14), (1, 1, 1.6), seg=6)]


def _lamp_post():
    wood = _mat(hexc("#4a3020"), 0.9, name="dr_lampwood")
    return [K.cyl((0, 0, 1.1), 0.05, 2.2, wood, verts=6, smooth=False),
            K.cube((0, 0, 2.35), (0.32, 0.32, 0.4), _glow((1.0, 0.62, 0.22), 10)),
            K.cone((0, 0, 2.65), 0.3, 0.22, wood, verts=4, smooth=False)]


PROTOS = {"rock": _rock, "grass": _grass, "bush": _bush, "palm": _palm, "crate": _crate, "barrel": _barrel,
          "sack": _sack, "net": _net, "boat": _boat, "stall": _stall, "hut": _hut, "diya": _diya,
          "lamp_post": _lamp_post}


def proto(kind):
    return _proto("dr_" + kind, PROTOS[kind])


# ================================================================== scatter
def scatter(kind, n, area, seed, z=0.0, avoid=(), scale=(0.8, 1.25), tilt=0.0, face=None, sway_deg=0.0,
            min_gap=0.0, z_fn=None, cam=None, keep=0.0, margin=1.1, min_depth=7.0):
    """Instance `n` copies of a prototype inside area=(x0,x1,y0,y1). avoid=[(x,y,radius)] keeps the subject clear.
    face: fixed yaw in radians (else random). sway_deg: rotation-noise swaying (palms, grass). Returns objects."""
    rnd = random.Random(seed)
    me = proto(kind)
    out, placed = [], []
    tries = 0
    views = _views(cam) if cam else None
    while len(out) < n and tries < n * 150:
        tries += 1
        x, y = rnd.uniform(area[0], area[1]), rnd.uniform(area[2], area[3])
        if views:
            u = view_u(views, x, y, min_depth)
            if u is None or abs(u) > margin or abs(u) < keep:
                continue
        if any((x - ax) ** 2 + (y - ay) ** 2 < r * r for ax, ay, r in avoid):
            continue
        if min_gap and any((x - px) ** 2 + (y - py) ** 2 < min_gap ** 2 for px, py in placed):
            continue
        placed.append((x, y))
        s = rnd.uniform(*scale) * UNIT
        zz = z_fn(x, y) if z_fn else z
        yaw = face if face is not None else rnd.uniform(0, 2 * math.pi)
        o = _put(me, (x, y, zz), (rnd.uniform(-tilt, tilt), rnd.uniform(-tilt, tilt), yaw), s)
        if sway_deg:
            sway(o, sway_deg, rnd=rnd)
        out.append(o)
    return out


def sway(o, deg=2.5, scale=40.0, rnd=None):
    """Wind sway: noise modifier on rotation x and y."""
    rnd = rnd or random.Random(1)
    for i in (0, 1):
        _noise(o, "rotation_euler", i, R(deg), scale * rnd.uniform(0.8, 1.3), rnd)


def glb_prop(path, loc=(0, 0, 0), scale=1.0, rot_z=0.0):
    """Optional: import a CC0 .glb/.gltf (e.g. from out/_assets/characters). Returns the imported root objects,
    or [] if the file or the importer is missing. Nothing in this module depends on it."""
    p = Path(path)
    if not p.exists():
        return []
    before = set(bpy.data.objects)
    try:
        bpy.ops.import_scene.gltf(filepath=str(p))
    except Exception:
        return []
    new = [o for o in bpy.data.objects if o not in before]
    roots = [o for o in new if o.parent is None]
    for r in roots:
        r.location, r.scale, r.rotation_euler[2] = loc, (scale,) * 3, rot_z
    return roots


def glb_props(folder=None):
    folder = Path(folder or ASSET_DIR)
    return sorted(folder.glob("**/*.glb")) + sorted(folder.glob("**/*.gltf")) if folder.exists() else []


# ================================================================== background silhouettes
def hills(seed, y, color, x_span=(-260, 260), h=(18, 40), w=(40, 90), n=8, strength=1.0):
    """A ridge of overlapping low hills as one flat unlit mesh. Distance layers: call 2-3 times with
    increasing y and colours that move toward the horizon colour."""
    rnd = random.Random(seed)
    m = _sil(color, strength)
    parts = []
    for i in range(n):
        x = x_span[0] + (x_span[1] - x_span[0]) * (i + rnd.uniform(-0.3, 0.3)) / max(1, n - 1)
        hh = rnd.uniform(*h)
        parts.append(K.sphere((x, y + rnd.uniform(-8, 8), -hh * 0.25), 1.0, m, (rnd.uniform(*w), w[0] * 0.5, hh), seg=10))
    me = _join(parts, f"dr_hills_{seed}_{y}")
    return _put(me)


def coastline(seed, y, color, x_span=(-300, 300), height=5.0, strength=1.0):
    """Long low far coast strip with a few bumps."""
    rnd = random.Random(seed)
    m = _sil(color, strength)
    parts = [K.cube(((x_span[0] + x_span[1]) / 2, y, height / 4), (x_span[1] - x_span[0], 12, height / 2), m)]
    for _ in range(12):
        parts.append(K.sphere((rnd.uniform(*x_span), y, 0), 1.0, m, (rnd.uniform(10, 26), 8, rnd.uniform(0.5, 1.0) * height), seg=8))
    return _put(_join(parts, f"dr_coast_{seed}_{y}"))


def gopuram(loc, h=22.0, color=(0.1, 0.1, 0.14), strength=1.0, tiers=6, lit=False):
    """Temple tower silhouette (stacked tapering tiers + finial)."""
    m = _sil(color, strength)
    parts, w = [], h * 0.55
    z = 0.0
    th = h / (tiers + 1.5)
    for i in range(tiers):
        ww = w * (1 - i * 0.14)
        parts.append(K.cube((0, 0, z + th / 2), (ww, ww * 0.55, th), m))
        parts.append(K.cube((0, 0, z + th), (ww * 1.06, ww * 0.6, th * 0.12), m))
        z += th
    parts.append(K.cyl((0, 0, z + th * 0.4), w * 0.16, th * 0.8, m, verts=8, smooth=False))
    parts.append(K.cone((0, 0, z + th * 1.1), w * 0.1, th * 0.8, m, verts=6, smooth=False))
    if lit:
        gm = _glow((1.0, 0.6, 0.2), 6)
        for i in range(3):
            parts.append(K.cube((0, -w * 0.28 * (1 - i * 0.14) - 0.2, th * (i + 0.5)), (w * 0.12, 0.2, th * 0.4), gm))
    return _put(_join(parts, f"dr_gopuram_{h}_{tiers}_{lit}"), loc)


def far_town(seed, y, x0, x1, color=(0.08, 0.09, 0.13), n=30, lit=False, strength=1.0, h=(2.5, 7.0)):
    """A distant town: a strip of boxes and a few domes; `lit` adds a handful of glowing windows."""
    rnd = random.Random(seed)
    m = _sil(color, strength)
    gm = _glow((1.0, 0.72, 0.3), 6)
    parts = []
    for i in range(n):
        x = x0 + (x1 - x0) * i / n + rnd.uniform(-1, 1)
        w, hh = rnd.uniform(3, 6), rnd.uniform(*h)
        parts.append(K.cube((x, y + rnd.uniform(-4, 4), hh / 2), (w, rnd.uniform(3, 5), hh), m))
        if rnd.random() < 0.25:
            parts.append(K.sphere((x, y, hh), w * 0.4, m, seg=8))
        if lit and rnd.random() < 0.55:
            parts.append(K.cube((x + rnd.uniform(-1, 1), y - 5, hh * rnd.uniform(0.3, 0.7)), (0.5, 0.1, 0.7), gm))
    return _put(_join(parts, f"dr_town_{seed}_{y}_{lit}"))


def stars(seed, n=140, dist=700, az=(-70, 70), el=(8, 65), strength=6.0):
    """Cheap instanced stars (tiny emissive blobs) in the camera's half of the sky."""
    rnd = random.Random(seed)
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=1)
    o = bpy.context.object
    o.data.materials.append(_glow((0.85, 0.9, 1.0), strength))
    me = _join([o], "dr_star")
    out = []
    for _ in range(n):
        a, e = R(rnd.uniform(*az)), R(rnd.uniform(*el))
        p = (dist * math.sin(a) * math.cos(e), dist * math.cos(a) * math.cos(e), dist * math.sin(e))
        s = rnd.uniform(0.5, 1.8) * dist / 700
        out.append(_put(me, p, scale=s))
    return out


# ================================================================== foreground framing (parented to the camera)
def _frame_half(cam, d):
    hh = 18.0 / cam.data.lens * d          # sensor 36 mm applies to the long (vertical) side in portrait
    return hh * 1080 / 1920, hh


def _to_cam(cam, o, x, y, d):
    o.parent = cam
    o.location = (x, y, -d)
    return o


def _leaf_proto():
    return _proto("dr_fgleaf", lambda: [
        K.sphere((0, 0.5, 0), 0.5, _mat(hexc("#1f4a1c"), 0.8, emit=hexc("#1f4a1c"), strength=0.25, name="dr_fgleafm"),
                 (0.28, 1.0, 0.04), seg=8)])


def fg_leaves(cam=None, seed=1, dist=2.4, sides=("l", "r"), n=3, top=True, color="#2a5a22"):
    """Out-of-focus leaves in the frame corners (camera-parented, so they stay put). Pair with dof()."""
    cam = _cam(cam)
    rnd = random.Random(seed)
    me = _leaf_proto()
    mm = _mat(hexc(color), 0.8, emit=hexc(color), strength=0.25, name=f"dr_fgleaf_{color}")
    out = []
    hw, hh = _frame_half(cam, dist)
    corners = []
    for s in sides:
        sx = -1 if s == "l" else 1
        corners.append((sx * hw * 1.12, -hh * 0.55, sx))
        if top:
            corners.append((sx * hw * 1.0, hh * 1.08, sx))
    for cx, cy, sx in corners:
        for _ in range(n):
            o = _put(me)
            ang = R(rnd.uniform(-60, 60)) + (R(90) if cy < 0 else R(-90))
            o.rotation_euler = (0, 0, ang + R(90) * sx)
            sc = rnd.uniform(0.36, 0.72) * dist / 2.4
            o.scale = (sc * 0.8, sc, 1)
            o.material_slots[0].link = "OBJECT"
            o.material_slots[0].material = mm
            _to_cam(cam, o, cx + rnd.uniform(-0.08, 0.08) * hw, cy + rnd.uniform(-0.2, 0.2) * hh, dist + rnd.uniform(-0.3, 0.3))
            sway(o, 1.5, 25, rnd)
            out.append(o)
    return out


def fg_rope(cam=None, dist=2.0, color="#a8864f", corner="tr"):
    """A sagging rope across a top corner of the frame (camera-parented curve)."""
    cam = _cam(cam)
    hw, hh = _frame_half(cam, dist)
    sx = 1 if "r" in corner else -1
    cu = bpy.data.curves.new("dr_rope", "CURVE")
    cu.dimensions, cu.bevel_depth, cu.bevel_resolution = "3D", 0.035 * dist / 2, 2
    sp = cu.splines.new("BEZIER")
    sp.bezier_points.add(2)
    pts = [(-sx * hw * 0.2, hh * 1.05), (sx * hw * 0.35, hh * 0.8), (sx * hw * 1.1, hh * 0.72)]
    for bp, (x, y) in zip(sp.bezier_points, pts):
        bp.co = (x, y, 0)
        bp.handle_left_type = bp.handle_right_type = "AUTO"
    o = bpy.data.objects.new("dr_rope", cu)
    bpy.context.scene.collection.objects.link(o)
    cu.materials.append(_mat(hexc(color), 0.95, name="dr_ropem"))
    return _to_cam(cam, o, 0, 0, dist)


def fg_cannon(cam=None, dist=2.6, side="r", color="#1d1f24"):
    """A cannon barrel poking into a lower corner, pointing past the camera."""
    cam = _cam(cam)
    hw, hh = _frame_half(cam, dist)
    sx = 1 if side == "r" else -1
    mm = _mat(hexc(color), 0.45, metal=0.8, name="dr_cannon")
    ring = _mat(hexc("#8a6a2a"), 0.4, metal=0.8, name="dr_cannonring")
    bpy.ops.mesh.primitive_cone_add(radius1=0.3 * dist / 2.6, radius2=0.22 * dist / 2.6, depth=3.2, vertices=16,
                                    rotation=(R(90), 0, 0))
    b = bpy.context.object
    b.data.materials.append(mm)
    bpy.ops.object.shade_smooth()
    r2 = K.torus((0, 0.6, 0), 0.3 * dist / 2.6, 0.04, ring, rot=(R(90), 0, 0))
    r2.parent = b
    b.rotation_euler = (R(90) + R(-12), R(sx * -8), R(sx * -20))
    return _to_cam(cam, b, sx * hw * 1.0, -hh * 0.98, dist)


def fg_pillar(cam=None, dist=3.0, side="l", color="#8f7b5e"):
    """A stone pillar at one edge of the frame (courtyard / fort framing)."""
    cam = _cam(cam)
    hw, hh = _frame_half(cam, dist)
    sx = -1 if side == "l" else 1
    sm = _mat(hexc(color), 0.9, name="dr_pillar")
    w = 0.5 * dist / 3
    parts = [K.cube((0, 0, 0), (w, hh * 2.6, w), sm), K.cube((0, -hh * 1.0, 0), (w * 1.35, 0.35, w * 1.35), sm)]
    me = _join(parts, f"dr_pillar_{dist}")
    o = _put(me)
    return _to_cam(cam, o, sx * hw * 1.05, 0, dist)


# ================================================================== life + motion
def _bird_proto(color, name):
    def build():
        m = _mat(color, 0.9, emit=color, strength=0.4, name=f"dr_bird_{name}")
        bpy.ops.mesh.primitive_plane_add(size=1)
        w = bpy.context.object
        w.data.vertices.foreach_set("co", [0.2, 0.0, 0.0, -0.2, 0.0, 0.0, -0.5, 1.0, 0.0, -0.2, 1.0, 0.0])
        w.data.materials.append(m)
        return [w]
    return _proto(f"dr_wing_{name}", build)


def _body_proto(color, name):
    return _proto(f"dr_birdbody_{name}", lambda: [K.sphere((0, 0, 0), 0.2, _mat(color, 0.9, emit=color, strength=0.4,
                                                                                  name=f"dr_bird_{name}"), (1.4, 0.5, 0.5), seg=6)])


def _bird(rnd, color, name, size, flap=14):
    """Body + two wings (shared meshes); flapping = cycled rotation keys about the body axis."""
    root = bpy.data.objects.new("bird", None)
    bpy.context.scene.collection.objects.link(root)
    root.scale = (size,) * 3
    _put(_body_proto(color, name), parent=root)
    wing, ph = _bird_proto(color, name), rnd.randint(0, flap)
    for sx in (1, -1):
        w = _put(wing, scale=(1, sx, 1), parent=root)
        for i, ang in enumerate((R(35), R(-30), R(35))):
            w.rotation_euler = (-sx * ang, 0, 0)
            w.keyframe_insert("rotation_euler", frame=1 + ph + i * (flap // 2))
        K.cycle(w)
    return root


def bird_flock(seed, start=(-60, 90, 28), end=(60, 90, 34), n=9, spread=7.0, size=1.2, color="#1c1c22", flap=14):
    """V-shaped flock flying start -> end over the shot, wings flapping (cycled keyframes)."""
    rnd = random.Random(seed)
    f0, f1 = _range
    sv, ev = Vector(start), Vector(end)
    d = (ev - sv).normalized()
    yaw = math.atan2(d.y, d.x)
    out = []
    for i in range(n):
        k = (i + 1) // 2
        side = 1 if i % 2 else -1
        off = Vector((-k * spread * 0.5 * d.x - side * k * spread * 0.4 * d.y,
                      -k * spread * 0.5 * d.y + side * k * spread * 0.4 * d.x, rnd.uniform(-1.2, 1.2) + (i % 3)))
        b = _bird(rnd, _col(color), "flock", size * rnd.uniform(0.85, 1.15), flap + rnd.randint(-2, 2))
        b.rotation_euler = (0, 0, yaw)
        K.key(b, "location", f0, tuple(sv + off))
        K.key(b, "location", f1, tuple(ev + off))
        _linear(b)
        out.append(b)
    return out


def gulls(seed, center=(0, 40, 18), n=5, radius=20.0, size=1.0, color="#f2f2ee"):
    """Seagulls wheeling in lazy circles around a centre (looping keyframes)."""
    rnd = random.Random(seed)
    f0, f1 = _range
    out = []
    period = 160
    for i in range(n):
        b = _bird(rnd, _col(color), "gull", size * rnd.uniform(0.9, 1.4), 18)
        r, ph = radius * rnd.uniform(0.5, 1.2), rnd.uniform(0, 6.28)
        zc = center[2] + rnd.uniform(-5, 6)
        sq = rnd.uniform(0.5, 1.0)
        for j in range(0, period + 1, 8):
            a = ph + 2 * math.pi * j / period
            p = (center[0] + r * math.cos(a), center[1] + r * sq * math.sin(a), zc + 1.2 * math.sin(a * 2))
            b.location = p
            b.rotation_euler = (0, 0, a + math.pi / 2)
            b.keyframe_insert("location", frame=f0 + j)
            b.keyframe_insert("rotation_euler", frame=f0 + j)
        _linear(b)
        # one cycle only repeats exactly once per `period` frames, so a CYCLES modifier on the whole object
        for fc in K._fcurves(b.animation_data):
            if fc.data_path in ("location", "rotation_euler"):
                fc.modifiers.new("CYCLES")
        out.append(b)
    return out


def _cloud_proto(i, color=(1.0, 0.97, 0.92), strength=1.5):
    def build():
        m = _mat((0, 0, 0), 1.0, emit=color, strength=strength, name=f"dr_cloud_{color}_{strength}")
        rnd = random.Random(40 + i)
        parts = []
        for k in range(6):
            parts.append(K.sphere((k * 5 - 12.5 + rnd.uniform(-2, 2), rnd.uniform(-2, 2), rnd.uniform(0, 2)), rnd.uniform(4, 7), m,
                                  (1.4, 0.7, 0.55), seg=8))
        return parts
    return _proto(f"dr_cloud{i}_{color}_{strength}", build)


def clouds(seed, n=6, y=(160, 320), x=(-200, 200), z=(55, 110), drift=60.0, tint=None, cam=None, el=(9, 30), size=(1.0, 2.0), color=(1.0, 0.97, 0.92), strength=1.5):
    """Flat stretched cloud puffs drifting slowly sideways over the shot. With cam they are placed inside the view cone."""
    rnd = random.Random(seed)
    f0, f1 = _range
    views = _views(_cam(cam)) if cam else None
    out = []
    for i in range(n):
        cy = rnd.uniform(*y)
        if views:
            sp = span(views, cy)
            px = rnd.uniform(*sp)
            pz = views[0][0].z + (cy - views[0][0].y) * math.tan(R(rnd.uniform(*el)))
        else:
            px, pz = rnd.uniform(*x), rnd.uniform(*z)
        o = _put(_cloud_proto(i % 3, color, strength), (px, cy, pz), (0, 0, 0), rnd.uniform(*size))
        if tint:
            o.color = (*tint, 1)
        K.key(o, "location", f0, tuple(o.location))
        K.key(o, "location", f1, (o.location.x + drift * (f1 - f0) / 240, o.location.y, o.location.z))
        _linear(o)
        out.append(o)
    return out


def span(views, y, margin=1.25):
    """World x-range the camera sees at distance y (camera assumed to look roughly along +y)."""
    xs = []
    for pos, fwd, right, th in views:
        depth = max(1.0, y - pos.y)
        cx = pos.x + fwd.x / max(0.2, fwd.y) * depth
        hw = depth * th / max(0.2, fwd.y) * margin
        xs += [cx - hw, cx + hw]
    return (min(xs), max(xs))


def banners(points, seed=1, colors=("#e8a020", "#b3241c"), h=4.0):
    """Waving flags (kit.flag: pole + wave modifier) at the given (x, y, z) points."""
    f0, f1 = _range
    rnd = random.Random(seed)
    return [K.flag(p, colors[i % len(colors)], h * rnd.uniform(0.85, 1.15), f0, f1) for i, p in enumerate(points)]


def _mote_proto(kind):
    col = {"ember": (1.0, 0.45, 0.1), "firefly": (0.75, 1.0, 0.3), "dust": (1.0, 0.92, 0.75),
           "spark": (1.0, 0.8, 0.35), "magic": (0.3, 0.85, 1.0)}[kind]
    st = {"ember": 10, "firefly": 14, "dust": 1.2, "spark": 18, "magic": 10}[kind]

    def build():
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=1)
        o = bpy.context.object
        o.data.materials.append(_glow(col, st))
        return [o]
    return _proto(f"dr_mote_{kind}", build)


def motes(kind, seed, box, n=40, size=0.05, rise=6.0, drift=1.5, period=(90, 170)):
    """Particle-like instanced specks looping over time. kind: ember | firefly | dust | magic.
    box=(x0,x1,y0,y1,z0,z1). ember rises + fades, dust/magic drifts, firefly wanders and blinks."""
    rnd = random.Random(seed)
    me = _mote_proto(kind)
    out = []
    for _ in range(n):
        p = (rnd.uniform(box[0], box[1]), rnd.uniform(box[2], box[3]), rnd.uniform(box[4], box[5]))
        o = _put(me, p, scale=size * rnd.uniform(0.6, 1.5))
        s0 = o.scale.x
        if kind == "firefly":
            for i in range(3):
                _noise(o, "location", i, 2.2 if i < 2 else 1.2, rnd.uniform(22, 40), rnd, base=p[i])
            o.scale = (s0,) * 3
            o.keyframe_insert("scale", frame=1)
            for fc in K._fcurves(o.animation_data):
                if fc.data_path == "scale":
                    mm = fc.modifiers.new("NOISE")
                    mm.scale, mm.strength, mm.phase, mm.blend_type = rnd.uniform(8, 16), s0 * 1.4, rnd.uniform(0, 99), "REPLACE"
                    mm.use_restricted_range = False
        else:
            per = rnd.randint(*period)
            st = rnd.randint(0, per)
            up = rise * rnd.uniform(0.6, 1.2) if kind == "ember" else rise * 0.15
            dx, dy = rnd.uniform(-drift, drift), rnd.uniform(-drift, drift)
            for j, t in enumerate((0.0, 0.15, 0.8, 1.0)):
                f = 1 - st + int(per * t)
                o.location = (p[0] + dx * t, p[1] + dy * t, p[2] + up * t)
                o.scale = (s0 * (0.01 if j in (0, 3) else 1.0),) * 3
                o.keyframe_insert("location", frame=f)
                o.keyframe_insert("scale", frame=f)
            _linear(o)
            for fc in K._fcurves(o.animation_data):
                fc.modifiers.new("CYCLES")
        out.append(o)
    return out


def sparks(loc, f, n=14, power=7.0, seed=1, size=0.09):
    """A burst of sparks at frame f (ballistic arcs), e.g. on a cannon hit."""
    rnd = random.Random(seed)
    me = _mote_proto("spark")
    for _ in range(n):
        v = Vector((rnd.uniform(-1, 1), rnd.uniform(-1, 1), rnd.uniform(0.4, 1.6))) * power * rnd.uniform(0.4, 1)
        o = _put(me, loc, scale=size * rnd.uniform(0.6, 1.3))
        s0 = o.scale.x
        life = rnd.randint(10, 20)
        K.key(o, "scale", f - 1, (0.0001,) * 3)
        for i in range(0, life + 1, 2):
            t = i / 24
            K.key(o, "location", f + i, (loc[0] + v.x * t, loc[1] + v.y * t, loc[2] + v.z * t - 4.9 * t * t * 1.2))
            if i == 0:
                K.key(o, "scale", f, (s0,) * 3)
        K.key(o, "scale", f + life, (0.0001,) * 3)


def rain(box, n=160, seed=1, length=1.1, fall=14.0, color=(0.7, 0.8, 1.0), strength=1.5):
    """Optional rain: instanced streaks falling in a loop. box=(x0,x1,y0,y1,ztop). Keep it near the camera."""
    rnd = random.Random(seed)
    me = _proto("dr_streak", lambda: [K.cube((0, 0, 0), (0.012, 0.012, length), K.mat(color, 1.0, emit=color, strength=strength,
                                                                                         name="dr_rain"))])
    for _ in range(n):
        x, y = rnd.uniform(box[0], box[1]), rnd.uniform(box[2], box[3])
        o = _put(me, (x, y, box[4]), (R(rnd.uniform(4, 8)), 0, 0))
        per = rnd.randint(7, 10)
        st = rnd.randint(0, per)
        K.key(o, "location", 1 - st, (x, y, box[4]))
        K.key(o, "location", 1 - st + per, (x + 0.6, y, box[4] - fall))
        _linear(o)
        for fc in K._fcurves(o.animation_data):
            fc.modifiers.new("CYCLES")


def _person_proto(i, cloth, skin="#9a6a45"):
    def build():
        cm, sm = _mat(hexc(cloth), 0.9, name=f"dr_pc_{cloth}"), _mat(hexc(skin), 0.8, name=f"dr_ps_{skin}")
        return [K.cone((0, 0, 0.9), 0.38, 1.5, cm, verts=6, smooth=False), K.sphere((0, 0, 1.8), 0.24, sm, seg=6)]
    return _proto(f"dr_person{i}_{cloth}", build)


def crowd(seed, n, area, avoid=(), z=0.0, palette=("#b3241c", "#2f4f6f", "#7a5a2a", "#e0b040", "#6b3a1f", "#e8e0c8", "#3f6b3a"),
          scale=(0.8, 1.05), face=None, bob_amp=0.04):
    """Low-poly background figures (cone + head, 6/6 verts) with a tiny idle bob. Place far from the camera."""
    rnd = random.Random(seed)
    out = []
    tries = 0
    while len(out) < n and tries < n * 30:
        tries += 1
        x, y = rnd.uniform(area[0], area[1]), rnd.uniform(area[2], area[3])
        if any((x - ax) ** 2 + (y - ay) ** 2 < r * r for ax, ay, r in avoid):
            continue
        c = rnd.choice(palette)
        o = _put(_person_proto(palette.index(c), c), (x, y, z), (0, 0, face if face is not None else rnd.uniform(0, 6.28)),
                 rnd.uniform(*scale) * UNIT)
        if bob_amp:
            _noise(o, "location", 2, bob_amp, rnd.uniform(6, 14), rnd, base=z)
        out.append(o)
    return out


# ================================================================== atmosphere
def god_rays(origin, direction=(0.35, 0.55, -1.0), n=5, length=40.0, width=(3.0, 7.0), color=(1.0, 0.9, 0.65),
             strength=0.22, seed=1, spread=18.0, cam=None):
    """Light shafts: crossed, camera-facing soft transparent cards from `origin` along `direction`
    (cheap stand-in for volumetrics). Keep strength 0.1-0.3."""
    cam = _cam(cam)
    rnd = random.Random(seed)
    d = Vector(direction).normalized()
    mat_ = _card_mat(f"dr_ray_{tuple(round(c, 2) for c in color)}_{strength}", color, strength, "ray")
    out = []
    for i in range(n):
        off = Vector((rnd.uniform(-spread, spread), rnd.uniform(-spread * 0.3, spread * 0.3), 0))
        dd = (d + Vector((rnd.uniform(-0.06, 0.06), rnd.uniform(-0.06, 0.06), 0))).normalized()
        ln = length * rnd.uniform(0.7, 1.15)
        o = _card(Vector(origin) + off + dd * ln / 2, (rnd.uniform(*width), ln), mat_, name="dr_ray")
        o.rotation_mode = "QUATERNION"
        o.rotation_quaternion = dd.to_track_quat("Y", "Z")
        o.rotation_mode = "XYZ"
        # keep local Y along the ray, turn the face toward the camera
        c = o.constraints.new("LOCKED_TRACK")
        c.target, c.track_axis, c.lock_axis = cam, "TRACK_Z", "LOCK_Y"
        _noise(o, "scale", 0, 0.4, rnd.uniform(40, 90), rnd, base=o.scale.x)
        out.append(o)
    return out


def haze(y_list, color, height=14.0, strength=0.5, width=900.0, z=0.0):
    """Horizontal fog banks: camera-facing gradient planes at the given distances (strongest at the bottom).
    Several at increasing y give depth fog without a volume."""
    out = []
    for y in y_list:
        m = _card_mat(f"dr_haze_{tuple(round(c, 2) for c in color)}_{strength}", color, strength, "haze")
        out.append(_card((0, y, z + height / 2), (width, height), m, rot=(R(90), 0, 0), name="dr_haze"))
    return out


def sky_backdrop(horizon=(1.0, 0.72, 0.42), top=(0.4, 0.55, 0.8), y=520.0, cam=None, height=420.0, z0=-40.0):
    """Soft warm sky gradient on one big opaque unlit card behind everything (hills, clouds, gopuram sit in front).
    Replaces the flat world sky look without touching kit.sky."""
    cam = _cam(cam)
    m = _card_mat(f"dr_sky_{tuple(round(c, 2) for c in horizon)}_{tuple(round(c, 2) for c in top)}", horizon, top, "sky")
    try:
        m.surface_render_method = "DITHERED"
    except AttributeError:
        pass
    V = _views(cam)
    cx = span(V, y, 1.0)
    o = _card(((cx[0] + cx[1]) / 2, y, z0 + height / 2), ((cx[1] - cx[0]) * 1.6, height), m, rot=(R(90), 0, 0), name="dr_skycard")
    cap = _card(((cx[0] + cx[1]) / 2, y, z0 + height + 700), ((cx[1] - cx[0]) * 1.6, 1400), _sil(top, 1.0),
                rot=(R(90), 0, 0), name="dr_skycap")
    return o


def fire_glow(loc, size=14.0, color=(1.0, 0.4, 0.1), strength=0.9, cam=None):
    """Soft additive-looking halo card facing the camera, to make a fire / lamp bloom (EEVEE has no glare)."""
    cam = _cam(cam)
    o = _card(loc, (size, size), _card_mat(f"dr_glow_{tuple(round(c, 2) for c in color)}_{strength}", color, strength, "glow"),
              name="dr_fireglow")
    c = o.constraints.new("TRACK_TO")
    c.target, c.track_axis, c.up_axis = cam, "TRACK_Z", "UP_Y"
    return o


def vignette(cam=None, strength=0.55, color=(0, 0, 0)):
    """Soft darkening of the frame edges: one gradient plane glued in front of the camera."""
    cam = _cam(cam)
    d = 0.5
    hw, hh = _frame_half(cam, d)
    m = _card_mat(f"dr_vig_{strength}", color, strength, "vignette")
    o = _card((0, 0, 0), (hw * 2.1, hh * 2.1), m, name="dr_vignette")
    return _to_cam(cam, o, 0, 0, d)


def dof(cam=None, focus=None, fstop=1.2, distance=None):
    """Camera depth of field. focus = an object/empty to keep sharp (default: the camera's look-at target)."""
    cam = _cam(cam)
    d = cam.data.dof
    d.use_dof = True
    d.aperture_fstop = fstop
    if focus is None and distance is None:
        for c in cam.constraints:
            if getattr(c, "target", None) is not None:
                focus = c.target
    if focus is not None:
        d.focus_object = focus
    else:
        d.focus_distance = distance or 20.0


# ================================================================== presets
def _sunk(color, t):
    """Atmospheric perspective: blend a silhouette colour toward the horizon colour (t=0 near, 1 at the horizon)."""
    return _mix(color, _col((0.6, 0.7, 0.8)), 0) if t <= 0 else color


def _layer_hills(seed, views, horizon, near, ys, hts, strength=1.0):
    """Several hill ridges whose colour fades from `near` toward `horizon` with distance."""
    for k, (y, h) in enumerate(zip(ys, hts)):
        sp = span(views, y)
        wid = (sp[1] - sp[0])
        w = (wid / 6, wid / 3.2)
        t = 0.2 + 0.7 * (k / max(1, len(ys) - 1)) * 0.8 if len(ys) > 1 else 0.5
        hills(seed + k, y, _mix(near, horizon, t), x_span=sp, h=h, w=(w[0] * 0.5, w[1] * 0.5), n=max(5, int(wid / (w[0] * 0.5))),
              strength=strength)


def _atmos(cam, seed, rays_origin=None, rays=True, vig=0.5, fstop=1.2, leaves=True, haze_c=None, haze_y=(), haze_s=0.5,
           ray_color=(1.0, 0.9, 0.65), ray_strength=0.32):
    if rays and rays_origin:
        god_rays(rays_origin, n=5, color=ray_color, strength=ray_strength, seed=seed + 5, cam=cam)
    if haze_c is not None and haze_y:
        haze(haze_y, haze_c, strength=haze_s)
    if leaves:
        fg_leaves(cam, seed + 3)
    vignette(cam, vig)
    dof(cam, fstop=fstop)


def _rel(views, depth, lateral, z):
    pos, fwd, right, _ = views[0]
    p = pos + fwd * depth + right * lateral
    return (p.x, p.y, z)


def fill_shore(seed=1, cam=None, f0=1, f1=240, ground=(-60, 60, 10, 40), z=0.6, avoid=((0, 24, 9),),
               horizon=(1.0, 0.7, 0.4), near=(0.12, 0.3, 0.2), rays=True, leaves=True, fstop=1.2, back_y=120, sky_top=(0.4, 0.55, 0.8)):
    """Day beach / sea-front. Depth layers (leaves in front, fishing gear + palms on the sand, coast, hills, gopuram, clouds),
    life (birds, gulls, swaying palms and grass, dust) and atmosphere (rays, haze, vignette, DoF).
    ground = (x0,x1,y0,y1) sand rectangle; avoid = [(x,y,r)] subject keep-out; horizon = sky colour at the horizon;
    back_y = distance of the nearest backdrop ridge (put it behind your fort / skyline)."""
    begin(f0, f1)
    cam = _cam(cam)
    V = _views(cam)
    sky_backdrop(_mix(horizon, (1, 1, 1), 0.15), top=sky_top, cam=cam)
    _layer_hills(seed, V, horizon, near, (back_y + 130, back_y + 60, back_y), ((30, 50), (22, 38), (14, 28)))
    gopuram((_rel(V, back_y + 90, -22, 0)[0], back_y + 90, 0), 32, _mix(near, horizon, 0.45))
    gopuram((_rel(V, back_y + 70, 28, 0)[0], back_y + 70, 0), 22, _mix(near, horizon, 0.5), tiers=5)
    clouds(seed, 9, cam=cam, y=(180, 330), size=(1.0, 2.0))
    bird_flock(seed, _rel(V, 150, -90, 46), _rel(V, 150, 90, 52), n=9, size=2.2)
    gulls(seed + 1, _rel(V, 70, 10, 24), 4, 26, size=1.8)
    x0, x1, y0, y1 = ground
    kw = dict(cam=cam, avoid=avoid)
    scatter("palm", 9, (x0, x1, y0 + 6, y1 + 10), seed + 10, z, scale=(0.45, 0.7), sway_deg=2.5, min_gap=8, keep=0.45, **kw)
    scatter("bush", 6, (x0, x1, y0, y1), seed + 11, z, scale=(0.9, 1.5), min_gap=3, keep=0.4, **kw)
    scatter("grass", 34, (x0, x1, y0, y1), seed + 12, z, scale=(0.45, 0.9), sway_deg=4, tilt=0.1, keep=0.22, **kw)
    scatter("rock", 8, (x0, x1, y0, y1), seed + 13, z - 0.1, scale=(0.5, 1.4), tilt=0.2, keep=0.2, **kw)
    scatter("hut", 3, (x0, x1, y1 - 14, y1 + 2), seed + 20, z, scale=(0.8, 1.1), min_gap=9, keep=0.55, **kw)
    scatter("crate", 3, (x0, x1, y0, y0 + 18), seed + 30, z, scale=(0.7, 1.0), min_gap=3, keep=0.35, **kw)
    scatter("barrel", 3, (x0, x1, y0, y0 + 18), seed + 31, z, scale=(0.7, 0.95), min_gap=3, keep=0.35, **kw)
    scatter("sack", 5, (x0, x1, y0, y0 + 18), seed + 32, z, scale=(0.8, 1.2), min_gap=2, keep=0.3, **kw)
    scatter("net", 3, (x0, x1, y0, y0 + 14), seed + 33, z + 0.03, scale=(1.0, 1.5), keep=0.3, **kw)
    scatter("boat", 3, (x0, x1, y0 - 2, y0 + 6), seed + 34, z + 0.1, scale=(0.9, 1.3), min_gap=10, keep=0.3, **kw)
    motes("dust", seed, (-30, 30, 0, 40, 0.5, 8), 40, 0.035, 0.5, 1.0)
    _atmos(cam, seed, rays_origin=_rel(V, 40, -26, 48), rays=rays, vig=0.5, fstop=fstop, leaves=leaves,
           haze_c=_mix(horizon, (1, 1, 1), 0.35), haze_y=(back_y + 40, back_y + 160), haze_s=0.5)


def fill_fort_courtyard(seed=1, cam=None, f0=1, f1=240, wall_y=7.0, avoid=((0, 0, 7),), rays=True, leaves=True,
                        fstop=1.2, horizon=(1.0, 0.7, 0.4), near=(0.12, 0.26, 0.2), z=0.2, ground=(-40, 40, -14, 4), back_y=90, sky_top=(0.4, 0.55, 0.8)):
    """Fort courtyard: pillar + leaf framing, stalls, crates, diyas and lamp posts at the sides, crowd on the ramparts, birds,
    banners-friendly sky, rays, dust and drifting embers. `wall_y` is the rear wall (camera is at -y)."""
    begin(f0, f1)
    cam = _cam(cam)
    V = _views(cam)
    sky_backdrop(_mix(horizon, (1, 1, 1), 0.15), top=sky_top, cam=cam)
    _layer_hills(seed, V, horizon, near, (back_y + 120, back_y + 50, back_y), ((30, 50), (22, 38), (14, 28)))
    gopuram((_rel(V, back_y + 80, -20, 0)[0], back_y + 80, 0), 34, _mix(near, horizon, 0.45))
    gopuram((_rel(V, back_y + 60, 26, 0)[0], back_y + 60, 0), 24, _mix(near, horizon, 0.5), tiers=5)
    clouds(seed, 8, cam=cam, y=(170, 320), el=(12, 40))
    bird_flock(seed, _rel(V, 140, -80, 44), _rel(V, 140, 80, 50), n=7, size=2.2)
    x0, x1, y0, y1 = ground
    kw = dict(cam=cam, avoid=avoid)
    scatter("crate", 4, (x0, x1, y0, y1), seed + 1, z, scale=(0.8, 1.1), min_gap=3, keep=0.4, **kw)
    scatter("barrel", 4, (x0, x1, y0, y1), seed + 2, z, scale=(0.8, 1.0), min_gap=3, keep=0.4, **kw)
    scatter("sack", 5, (x0, x1, y0, y1), seed + 3, z, scale=(0.8, 1.1), min_gap=2, keep=0.35, **kw)
    scatter("bush", 3, (x0, x1, y0, y1), seed + 4, z, scale=(0.9, 1.4), min_gap=4, keep=0.5, **kw)
    scatter("stall", 2, (x0, x1, y0 + 4, wall_y - 2), seed + 5, z, scale=(0.9, 1.1), face=0.0, min_gap=12, keep=0.55, min_depth=14, **kw)
    scatter("diya", 10, (x0, x1, y0, y1), seed + 6, z, scale=(0.9, 1.3), min_gap=2, keep=0.3, **kw)
    scatter("lamp_post", 2, (x0, x1, y0 + 4, y1), seed + 7, z, scale=(0.9, 1.1), keep=0.5, min_gap=10, **kw)
    scatter("grass", 14, (x0, x1, y0, y1), seed + 9, z, scale=(0.8, 1.4), sway_deg=4, **kw)
    crowd(seed + 8, 14, (x0, x1, wall_y + 10, wall_y + 24), [(0, wall_y + 16, 5)], z=0.2, face=R(180))
    motes("dust", seed, (-16, 16, -10, 16, 0.5, 9), 50, 0.05, 0.5, 1.0)
    motes("ember", seed + 1, (-18, 18, -4, 8, 0.3, 1.5), 10, 0.06, 4.0, 1.0)
    _atmos(cam, seed, rays_origin=_rel(V, 20, -20, 40), rays=rays, vig=0.55, fstop=fstop, leaves=False,
           haze_c=_mix(horizon, (1, 1, 1), 0.3), haze_y=(back_y + 40, back_y + 150), haze_s=0.45,
           ray_color=(1.0, 0.85, 0.55), ray_strength=0.22)
    fg_pillar(cam, 3.4, "l")
    if leaves:
        fg_leaves(cam, seed + 3, sides=("r",), n=4)


def fill_sea_battle_night(seed=1, cam=None, f0=1, f1=240, fires=((-14, 58), (12, 74), (2, 98)), fstop=1.2, leaves=False,
                          coast_y=230, shore_z=0.8, boats=True, beach=(-60, 60, 2, 30), avoid=((0, 6, 8),)):
    """Night sea fight: stars, dark far coast with lit town + gopuram, moonlit clouds, embers + smoke on burning ships (`fires`
    = ship positions), spark bursts, lantern boats, fireflies, depth haze, foreground cannon + rope, vignette, DoF."""
    begin(f0, f1)
    cam = _cam(cam)
    V = _views(cam)
    sp = span(V, coast_y)
    stars(seed, 150)
    _layer_hills(seed, V, (0.07, 0.12, 0.25), (0.015, 0.03, 0.07), (coast_y + 120, coast_y + 40), ((40, 60), (24, 40)), 1.0)
    coastline(seed, coast_y, (0.02, 0.035, 0.07), x_span=sp, height=9)
    far_town(seed + 1, coast_y - 5, sp[0] * 0.9, sp[1] * 0.3, (0.012, 0.02, 0.05), n=26, lit=True, h=(4, 10))
    gopuram((sp[1] * 0.55, coast_y - 10, 0), 32, (0.015, 0.025, 0.055), lit=True)
    clouds(seed, 7, cam=cam, y=(260, 400), el=(14, 38), size=(1.5, 2.5), color=(0.16, 0.2, 0.36), strength=0.7)
    gulls(seed + 2, _rel(V, 70, 0, 26), 3, 25, color="#3a3a4c", size=1.6)
    for i, (fx, fy) in enumerate(fires):
        motes("ember", seed + 10 + i, (fx - 4, fx + 4, fy - 3, fy + 3, 3, 7), 16, 0.2, 14.0, 3.0, (60, 120))
        K.smoke((fx, fy, 8), f0, f1, 5, 2.2)
        g = fire_glow((fx, fy - 2, 7), 22, strength=0.8, cam=cam)
        _noise(g, "scale", 0, 0.15 * 22, 4, random.Random(i), base=22)
        L = K.point((fx, fy, 6), 9000, (1.0, 0.45, 0.12), 2.0)
        K.flicker(L.data, "energy", 9000, 3500, scale=1.5)
        for f in range(f0 + 6 + i * 5, f1 - 6, 30):
            sparks((fx + 1, fy, 5), f, 10, 7.0, seed + i * 7 + f, size=0.16)
    if boats:
        for i, bx in enumerate((-26, -9, 20, 32)):
            by = 30 + (i % 2) * 12
            bt = _put(proto("boat"), (bx, by, 0.1), (0, 0, R(20 * (i % 3 - 1))), 1.6)
            K.bob(bt, f0, f1, 0.15, 56, 2)
            K.point((bx + 0.5, by, 3.2), 200, (1.0, 0.6, 0.25), 0.2)
    bx0, bx1, by0, by1 = beach
    kw = dict(cam=cam, avoid=avoid)
    scatter("rock", 8, (bx0, bx1, by0, by1), seed + 40, shore_z - 0.1, scale=(0.5, 1.4), tilt=0.2, keep=0.2, **kw)
    scatter("grass", 30, (bx0, bx1, by0, by1), seed + 41, shore_z, scale=(0.45, 0.9), sway_deg=4, keep=0.22, **kw)
    scatter("bush", 4, (bx0, bx1, by0, by1), seed + 42, shore_z, scale=(0.9, 1.4), min_gap=4, keep=0.5, **kw)
    scatter("palm", 4, (bx0, bx1, by0 + 6, by1 + 10), seed + 43, shore_z, scale=(0.5, 0.75), sway_deg=2.5, min_gap=10, keep=0.55, **kw)
    scatter("crate", 3, (bx0, bx1, by0, by1), seed + 44, shore_z, scale=(0.7, 1.0), min_gap=3, keep=0.4, **kw)
    scatter("barrel", 3, (bx0, bx1, by0, by1), seed + 45, shore_z, scale=(0.7, 0.95), min_gap=3, keep=0.4, **kw)
    scatter("net", 2, (bx0, bx1, by0, by1), seed + 46, shore_z + 0.03, scale=(1.0, 1.5), keep=0.35, **kw)
    scatter("boat", 2, (bx0, bx1, by0, by0 + 8), seed + 47, shore_z + 0.1, scale=(0.9, 1.3), min_gap=12, keep=0.4, **kw)
    scatter("diya", 6, (bx0, bx1, by0, by1), seed + 48, shore_z, scale=(1.0, 1.4), min_gap=3, keep=0.3, **kw)
    motes("firefly", seed, (-30, 30, 2, 26, 0.8, 6), 26, 0.08)
    haze((coast_y - 60, coast_y + 60), (0.1, 0.15, 0.3), height=22, strength=0.55)
    haze((60,), (0.14, 0.2, 0.35), height=10, strength=0.3)
    vignette(cam, 0.65)
    dof(cam, fstop=fstop)
    fg_cannon(cam, 2.8, "r")
    fg_rope(cam, 2.0, corner="tl")
    if leaves:
        fg_leaves(cam, seed + 3, color="#10241a")


def fill_village(seed=1, cam=None, f0=1, f1=240, area=(-60, 60, 6, 60), avoid=((0, 8, 8),), z=0.0, rain_on=False, rays=True,
                 leaves=True, fstop=1.2, horizon=(0.7, 0.75, 0.8), near=(0.12, 0.3, 0.2), back_y=130, sky_top=(0.4, 0.55, 0.8)):
    """Coastal / market village: huts, stalls, palms, crowd, diyas, sacks and barrels, smoke, birds, rays (rain optional)."""
    begin(f0, f1)
    cam = _cam(cam)
    V = _views(cam)
    sky_backdrop(_mix(horizon, (1, 1, 1), 0.15), top=sky_top, cam=cam)
    _layer_hills(seed, V, horizon, near, (back_y + 120, back_y + 50, back_y), ((30, 50), (22, 38), (14, 28)))
    gopuram((_rel(V, back_y + 70, 24, 0)[0], back_y + 70, 0), 30, _mix(near, horizon, 0.45))
    clouds(seed, 8, cam=cam)
    bird_flock(seed, _rel(V, 140, -80, 44), _rel(V, 140, 80, 50), n=8, size=2.2)
    x0, x1, y0, y1 = area
    kw = dict(cam=cam, avoid=avoid)
    scatter("hut", 8, (x0, x1, y0 + 14, y1), seed + 1, z, scale=(0.8, 1.2), min_gap=9, keep=0.35, **kw)
    scatter("palm", 7, (x0, x1, y0 + 4, y1), seed + 2, z, scale=(0.55, 0.85), sway_deg=2.5, min_gap=8, keep=0.45, **kw)
    scatter("stall", 3, (x0, x1, y0 + 4, y0 + 22), seed + 3, z, scale=(0.9, 1.1), face=R(180), min_gap=10, keep=0.4, **kw)
    scatter("crate", 5, area, seed + 4, z, scale=(0.8, 1.2), min_gap=3, keep=0.3, **kw)
    scatter("barrel", 5, area, seed + 5, z, scale=(0.8, 1.1), min_gap=3, keep=0.3, **kw)
    scatter("sack", 6, area, seed + 6, z, scale=(0.8, 1.2), min_gap=2, keep=0.3, **kw)
    scatter("bush", 6, area, seed + 7, z, scale=(0.9, 1.4), min_gap=3, keep=0.4, **kw)
    scatter("grass", 34, area, seed + 8, z, scale=(0.45, 0.9), sway_deg=4, keep=0.22, **kw)
    scatter("rock", 6, area, seed + 9, z - 0.1, scale=(0.5, 1.2), tilt=0.2, keep=0.2, **kw)
    scatter("diya", 10, area, seed + 10, z, scale=(0.9, 1.3), min_gap=2, keep=0.3, **kw)
    crowd(seed + 11, 16, (x0 + 4, x1 - 4, y0 + 18, y1 - 6), avoid=[(0, 14, 10)], z=z)
    K.smoke(_rel(V, 45, -14, 6), f0, f1, 4, 1.4, (0.5, 0.5, 0.5))
    motes("dust", seed, (-30, 30, 0, 40, 0.5, 8), 40, 0.035, 0.5, 1.0)
    if rain_on:
        rain((-20, 20, -2, 30, 22), 180, seed)
    _atmos(cam, seed, rays_origin=_rel(V, 40, -26, 48), rays=rays and not rain_on, vig=0.5, fstop=fstop, leaves=leaves,
           haze_c=_mix(horizon, (1, 1, 1), 0.3), haze_y=(back_y + 40, back_y + 160), haze_s=0.45)


def fill_lab(seed=1, cam=None, f0=1, f1=240, wall_y=14.0, x_span=(-16, 16), avoid=((0, 4, 5),), fstop=1.4):
    """Education / science room: shelves of glowing flasks and books on the back wall, crates / barrels / plants at the sides,
    floating cyan motes and dust, soft window light shafts, vignette and DoF. Subject stays near (0, 4)."""
    begin(f0, f1)
    cam = _cam(cam)
    rnd = random.Random(seed)
    wood = _mat(hexc("#5a4632"), 0.8, name="dr_shelf")
    wall = _mat(hexc("#1c2230"), 0.9, name="dr_labwall")
    K.cube(((x_span[0] + x_span[1]) / 2, wall_y + 0.6, 6), (x_span[1] - x_span[0] + 10, 0.4, 14), wall)
    cols = [(0.2, 0.8, 1.0), (1.0, 0.45, 0.2), (0.6, 1.0, 0.4), (0.8, 0.4, 1.0)]
    glass = _mat((0.8, 0.9, 1), 0.1, alpha=0.5, name="dr_glass")
    flask = _proto("dr_flask", lambda: [K.sphere((0, 0, 0.3), 0.3, glass, seg=8), K.cyl((0, 0, 0.7), 0.1, 0.4, glass, verts=8)])
    liq = {i: _proto(f"dr_liq{i}", lambda c=c: [K.sphere((0, 0, 0.25), 0.22, _glow(c, 5), (1, 1, 0.7), seg=8)])
           for i, c in enumerate(cols)}
    book_m = [_mat(hexc(c), 0.8, name=f"dr_book{c}") for c in ("#7a2a2a", "#2a4a7a", "#3a6a3a", "#8a6a2a")]
    for sh_z in (1.6, 3.8, 6.0):
        K.cube(((x_span[0] + x_span[1]) / 2, wall_y - 0.7, sh_z), (x_span[1] - x_span[0], 1.4, 0.18), wood)
        x = x_span[0] + 1
        while x < x_span[1] - 1:
            r = rnd.random()
            if r < 0.4:
                i = rnd.randrange(4)
                sc = rnd.uniform(1.0, 1.5)
                _put(flask, (x, wall_y - 0.7, sh_z + 0.1), scale=sc)
                _put(liq[i], (x, wall_y - 0.7, sh_z + 0.1), scale=sc)
                x += 1.3
            elif r < 0.8:
                for _ in range(rnd.randint(3, 6)):
                    K.cube((x, wall_y - 0.7, sh_z + 0.65), (0.25, 0.8, rnd.uniform(0.9, 1.4)), rnd.choice(book_m))
                    x += 0.28
            else:
                x += 1.4
    kw = dict(cam=cam, avoid=avoid)
    scatter("crate", 3, (-18, 18, 0, 10), seed + 1, 0, scale=(0.8, 1.1), min_gap=2, keep=0.5, **kw)
    scatter("barrel", 2, (-18, 18, 0, 10), seed + 2, 0, scale=(0.8, 1.0), min_gap=2, keep=0.5, **kw)
    scatter("bush", 3, (-18, 18, 6, 12), seed + 3, 0, scale=(0.6, 1.0), min_gap=3, keep=0.5, **kw)
    box = (x_span[0], x_span[1], 0, wall_y - 2, 0.5, 9)
    motes("magic", seed, box, 60, 0.06, 2.0, 1.5)
    motes("dust", seed + 1, box, 30, 0.04, 0.5, 1.0)
    god_rays((x_span[1] + 4, wall_y - 3, 20), (-0.5, 0.2, -1.0), n=4, length=30, color=(0.8, 0.9, 1.0), strength=0.14,
             seed=seed, spread=6, cam=cam)
    vignette(cam, 0.55)
    dof(cam, fstop=fstop)
    fg_leaves(cam, seed + 3, sides=("l",), n=3, color="#1c4a2a")
