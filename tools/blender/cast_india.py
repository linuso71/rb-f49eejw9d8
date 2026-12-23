"""Make the dressed story characters from the free Blender Studio rigs, ready for a scene to load (actors.py).

    blender -b --factory-startup --disable-autoexec RIG.blend -P tools/blender/cast_india.py -- ROLE

Writes assets/characters/costumed/cast_<ROLE>.blend (T-pose, textures <= 1024, packed). Women are made from Rain with
costume.py. Men are made from Snow: his shirt and trousers become a kurta, churidar, skirt and waist sash; his bun becomes
Jay's short hair, or a helmet. On GitHub, render-farm.yml runs this for every role in a shots module's CAST.

Characters (c) Blender Foundation | cloud.blender.org (CC-BY 4.0): Rain, Snow, Jay."""
import sys
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).resolve().parent))
import costume as C  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
RIGS = ROOT / "out/_assets/blender_studio"
OUT = ROOT / "assets/characters/costumed"
SKIN = {"wheatish": (0.40, 0.22, 0.12), "brown": (0.25, 0.12, 0.06), "dark": (0.10, 0.045, 0.025)}

ROLES = {
    "obavva": {"rig": "rain", "recipe": {
        "role": "obavva", "skin": "brown", "hair": "bun", "posture": "neutral", "arms": "T",
        "garments": [{"type": "saree", "fabric": "maroon red handloom cotton with mustard border"},
                     {"type": "blouse", "fabric": "mustard yellow cotton"}],
        "jewellery": ["earrings", "glass_bangles"]}, "bindi": True},
    "guard": {"rig": "snow", "skin": "brown", "kurta": "plain cream cotton", "churidar": "faded brown cotton",
              "sash": "deep crimson cotton", "hair": True},
    "soldier": {"rig": "snow", "skin": "wheatish", "kurta": "dark green cotton", "churidar": "plain cream cotton",
                "sash": "faded ochre cotton", "helmet": True},
    "hirkani": {"rig": "rain", "recipe": {
        "role": "hirkani", "skin": "brown", "hair": "bun", "posture": "neutral", "arms": "T",
        "garments": [{"type": "saree", "fabric": "mustard yellow cotton"}, {"type": "blouse", "fabric": "deep crimson cotton"}],
        "jewellery": ["earrings", "glass_bangles"]}, "bindi": True},
    # podcast hosts (shots_podcast.py), modern clothes
    "arjun": {"rig": "snow", "skin": "wheatish", "kurta": "indigo blue cotton", "churidar": "faded brown cotton", "sash": None,
              "hair": True},
    "meera": {"rig": "rain", "recipe": {
        "role": "meera", "skin": "wheatish", "hair": "loose", "posture": "neutral", "arms": "T",
        "garments": [{"type": "kurta", "fabric": "mustard yellow cotton"}, {"type": "dhoti", "fabric": "plain cream cotton"}],
        "jewellery": ["earrings"]}},
    "gatekeeper": {"rig": "snow", "skin": "brown", "kurta": "deep crimson cotton", "churidar": "plain cream cotton",
                   "sash": "faded ochre cotton", "helmet": True},
}


def shrink(limit=1024):
    for im in bpy.data.images:
        if im.size[0] > limit or im.size[1] > limit:
            im.scale(min(im.size[0], limit), min(im.size[1], limit))


def mark_visible():
    """Remember on every object whether the rig file itself renders it: a scene appends objects without their collections."""
    shown = set()

    def walk(lc, ok):
        ok = ok and not lc.exclude and not lc.collection.hide_render
        if ok:
            shown.update(o.name for o in lc.collection.objects)
        for c in lc.children:
            walk(c, ok)
    walk(bpy.context.view_layer.layer_collection, True)
    for o in bpy.data.objects:
        if o.animation_data:
            for d in list(o.animation_data.drivers):
                if d.data_path in ("hide_render", "hide_viewport"):
                    o.animation_data.drivers.remove(d)
        o["cast_show"] = bool(o.type == "MESH" and o.name in shown and not o.hide_render
                              and not o.name.startswith(("WGT", "HLP")) and "helper" not in o.name and "deformer" not in o.name)


def tint(mat, rgb, f):
    nt = mat.node_tree
    for n in [n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"]:
        inp = n.inputs["Base Color"]
        if inp.is_linked:
            src = inp.links[0].from_socket
            mix = nt.nodes.new("ShaderNodeMix")
            mix.data_type = "RGBA"
            mix.inputs[0].default_value = f
            mix.inputs[7].default_value = (*rgb, 1)
            nt.links.new(src, mix.inputs[6])
            nt.links.new(mix.outputs[2], inp)
        else:
            inp.default_value = (*(c * (1 - f) + r * f for c, r in zip(inp.default_value, rgb)), 1)


def plain(name, rgb, rough=0.6, metal=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = (*rgb, 1)
    b.inputs["Roughness"].default_value = rough
    b.inputs["Metallic"].default_value = metal
    return m


def set_material(o, mat):
    for s in o.material_slots:
        s.material = mat


def attach(o, rig, bone):
    """Mesh in rest-pose coordinates, moved by one bone."""
    vg = o.vertex_groups.new(name=bone)
    vg.add(list(range(len(o.data.vertices))), 1.0, "REPLACE")
    o.parent = rig
    o.modifiers.new("Armature", "ARMATURE").object = rig


def brown_eyes():
    """Rain's eyes are blue: turn only the hue (white stays white)."""
    m = bpy.data.materials["MAT-rain.eyes"]
    nt = m.node_tree
    inp = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"]
    if inp.is_linked:
        src = inp.links[0].from_socket
        hs = nt.nodes.new("ShaderNodeHueSaturation")
        hs.inputs["Hue"].default_value = 0.02            # 0.5 = unchanged; blue -> brown is about half a turn
        hs.inputs["Saturation"].default_value = 1.25
        nt.links.new(src, hs.inputs["Color"])
        nt.links.new(hs.outputs[0], inp)


def bindi(rig):
    head = bpy.data.objects["GEO-rain-head"]
    for z in (1.545, 1.535, 1.525):
        hit, loc, _, _ = head.ray_cast(Vector((0, -1, z)), Vector((0, 1, 0)))
        if hit:
            bpy.ops.mesh.primitive_uv_sphere_add(radius=0.0085, location=loc)
            o = bpy.context.object
            o.name = "bindi"
            bpy.ops.object.transform_apply(location=True)
            o.data.materials.append(plain("bindi", (0.5, 0.01, 0.02), 0.4))
            attach(o, rig, "DEF-Head")
            return


def jay_hair(rig, head):
    """Jay's short hair on Snow's head (fit worked out in cast_tile.py: 'jayshort')."""
    with bpy.data.libraries.load(str(RIGS / "jay/jay.blend"), link=False) as (_, dst):
        dst.meshes = ["Data_GEO-jay_head", "Data_GEO-jay_hair"]
    shm, hm = dst.meshes
    V, S, H = (np.array([v.co[:] for v in m.vertices]) for m in (head.data, shm, hm))

    def crown(P):
        t = P[:, 2].max()
        Q = P[P[:, 2] > t - 0.15]
        return (np.array([(Q[:, 0].min() + Q[:, 0].max()) / 2, (Q[:, 1].min() + Q[:, 1].max()) / 2, t]),
                np.array([np.ptp(Q[:, 0]), np.ptp(Q[:, 1]), 1.0]))
    cs, ws = crown(S)
    cd, wd = crown(V)
    k = wd / ws
    k[2] = float(np.mean(k[:2])) * 0.48
    k[:2] *= 0.8
    for v, co in zip(hm.vertices, (H - cs) * k + cd + np.array([0, 0, -0.005])):
        v.co = co
    hm.materials.clear()
    hm.materials.append(plain("cast_hair", (0.012, 0.01, 0.01), 0.55))
    for p in hm.polygons:
        p.use_smooth = True
    o = bpy.data.objects.new("hair_jay", hm)
    bpy.context.scene.collection.objects.link(o)
    attach(o, rig, "DEF-Head")


def helmet_object(name="helmet"):
    """Simple steel dome with a brass rim and point, in Snow's rest-pose place on the head."""
    c, r = Vector((0, -0.045, 1.655)), Vector((0.142, 0.155, 0.165))
    bm = bmesh.new()
    bmesh.ops.create_uvsphere(bm, u_segments=48, v_segments=24, radius=1.0)
    for v in bm.verts:
        v.co = Vector((v.co.x * r.x, v.co.y * r.y, v.co.z * r.z)) + c
    bmesh.ops.delete(bm, geom=[v for v in bm.verts if v.co.z < c.z + 0.012], context="VERTS")
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    steel, brass = plain("helm_steel", (0.42, 0.44, 0.47), 0.32, 0.9), plain("helm_brass", (0.62, 0.40, 0.12), 0.35, 0.9)
    me.materials.append(steel)
    parts = [o]
    bpy.ops.mesh.primitive_torus_add(major_radius=1, minor_radius=0.075, major_segments=48, location=c + Vector((0, 0, 0.014)))
    t = bpy.context.object
    t.scale = (r.x, r.y, 0.17)
    t.data.materials.append(brass)
    parts.append(t)
    bpy.ops.mesh.primitive_cone_add(radius1=0.02, radius2=0.002, depth=0.085, location=c + Vector((0, 0, r.z + 0.03)))
    bpy.context.object.data.materials.append(brass)
    parts.append(bpy.context.object)
    bpy.ops.object.select_all(action="DESELECT")
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = o
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bpy.ops.object.join()
    for p in o.data.polygons:
        p.use_smooth = True
    return o


def make_woman(cfg):
    rig, body = bpy.data.objects["RIG-rain"], bpy.data.objects["GEO-rain-body"]
    for o in bpy.data.objects:
        if "cornea" in o.name:                      # renders opaque white without the rig's own scripts
            o.hide_render = True
    C.dress(rig, body, cfg["recipe"], save=False)
    brown_eyes()
    if cfg.get("bindi"):
        bindi(rig)
    for n in ("MAT-rain.body", "MAT-rain.hands"):   # skin scatter turns into speckles in EEVEE at few samples
        for nd in bpy.data.materials[n].node_tree.nodes:
            if nd.type == "BSDF_PRINCIPLED":
                nd.inputs["Subsurface Weight"].default_value = 0.0
    return rig


def make_man(cfg):
    rig = bpy.data.objects["RIG-Snow"]
    get = bpy.data.objects.__getitem__
    pants, shirt, head = get("GEO-snow-pants"), get("GEO-snow-shirt"), get("GEO-snow-head")
    for m in bpy.data.materials:
        if m.name.startswith("snow.skin") and m.node_tree:
            tint(m, SKIN[cfg["skin"]], 0.8)
            for nd in m.node_tree.nodes:
                if nd.type == "BSDF_PRINCIPLED":
                    nd.inputs["Subsurface Weight"].default_value = 0.0
    kurta = C.fabric_material("cast_kurta", cfg["kurta"], 0.1)
    set_material(shirt, kurta)
    set_material(pants, C.fabric_material("cast_churidar", cfg["churidar"], 0.1))
    for n in ("GEO-snow-shoes_base", "GEO-snow-shoes_parts", "GEO-snow-shoes_bottom"):
        set_material(get(n), plain("cast_leather", (0.12, 0.055, 0.025), 0.6))
    if cfg.get("sash"):                              # none = a plain modern shirt
        kd, rng = C._kd(pants), C.random.Random(4)
        C.make_skirt(pants, rig, kd, 1.0, 0.52, 0.07, False, rng, "kurta_skirt", kurta, pleats=False, baggy=0.02)
        C.make_skirt(pants, rig, kd, 1.035, 0.925, 0.012, False, rng, "waist_sash",
                     C.fabric_material("cast_sash", cfg["sash"], 0.1), pleats=False, baggy=0.032)
    get("GEO-snow-hair_base").hide_render = True
    if cfg.get("hair"):
        jay_hair(rig, head)
    if cfg.get("helmet"):
        attach(helmet_object(), rig, "DEF-Head")
    return rig


def main(role):
    cfg = ROLES[role]
    shrink()
    make_woman(cfg) if cfg["rig"] == "rain" else make_man(cfg)
    mark_visible()
    OUT.mkdir(parents=True, exist_ok=True)
    bpy.ops.file.pack_all()
    bpy.ops.wm.save_as_mainfile(filepath=str(OUT / f"cast_{role}.blend"), copy=True, compress=True)
    print("CAST", role, [o.name for o in bpy.data.objects if o["cast_show"]], flush=True)


if __name__ == "__main__":
    main(sys.argv[sys.argv.index("--") + 1])
