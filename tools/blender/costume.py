"""Dynamic costume system: dress ONE base character (Blender Studio "Rain") into any story role from a recipe.

Run inside Blender (bpy). Rig file must be opened with --disable-autoexec.

    from costume import dress
    dress(rig, body_mesh, recipe)

RECIPE (plain JSON-able dict)
    {"role": "queen",
     "skin": "fair" | "light" | "wheatish" | "brown" | "dark" | "#c98f6b",
     "garments": [{"type": "saree",  "fabric": "red silk with gold zari border"},
                  {"type": "blouse", "fabric": "green silk"}],
     "jewellery": ["crown", "necklace", "earrings", "bangles", "nose_ring", "maang_tikka"],
     "hair": "bun" | "messy" | "loose",
     "wear": 0.0,                 # 0 pristine .. 1 filthy / faded / torn
     "posture": "proud" | "tired" | "neutral",
     "arms": "down" | "T"}        # optional, default down
Garment types: saree (skirt + pallu sash + back fall), blouse, dhoti, kurta, shawl (head+shoulders drape),
"torn": true on a garment (or wear > 0.4) gives a ragged hem. "bangles" may be "glass_bangles".

HOW GEMINI WILL PRODUCE RECIPES (not wired yet)
    For each character in a story script the Gemini text call is given the story beat and this schema and asked for ONE
    JSON object per named character: role (queen/beggar/soldier/merchant...), skin (from the character's ethnicity:
    Portuguese/British -> fair, North Indian noble -> fair/light, village -> wheatish/brown), garments with a short
    fabric phrase (colour + material + decoration, 3-8 words, which becomes the FLUX swatch prompt and cache key),
    jewellery from the allowed list, hair, wear (0 for royalty, 0.6-0.9 for poverty) and posture (power -> proud,
    grief/poverty -> tired). The JSON is validated against the allowed values (unknown -> dropped, missing -> defaults)
    and handed to dress(); the dressed .blend is cached under assets/characters/costumed/<role>_<hash>.blend, and fabric
    swatches under assets/library/fabrics/<slug>.png, so a repeated role/fabric costs nothing.

Credit: Rain Rig (c) Blender Foundation | cloud.blender.org (CC-BY 4.0)
"""
import bpy, bmesh, math, os, re, json, hashlib, random, sys
from mathutils import Vector, Matrix, Euler
from mathutils.kdtree import KDTree

ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
FABRIC_DIR = os.path.join(ROOT, "assets", "library", "fabrics")
COSTUME_DIR = os.path.join(ROOT, "assets", "characters", "costumed")

SKIN = {  # linear-ish RGB multipliers' target colours (average skin base colour)
    "fair": (0.95, 0.70, 0.58), "light": (0.66, 0.43, 0.31), "wheatish": (0.50, 0.31, 0.19),
    "brown": (0.34, 0.19, 0.10), "dark": (0.17, 0.08, 0.045),
}
SKIN_REF = (0.45, 0.27, 0.19)   # approx average of Rain's own skin texture (tuned by eye)
GOLD = (0.8, 0.5, 0.1, 1)


# ------------------------------------------------------------------ FLUX fabric swatches
def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]


def fabric_swatch(text):
    """Seamless flat fabric swatch from Cloudflare FLUX, cached in assets/library/fabrics/<slug>.png."""
    os.makedirs(FABRIC_DIR, exist_ok=True)
    path = os.path.join(FABRIC_DIR, slug(text) + ".png")
    if os.path.exists(path):
        return path
    prompt = (f"seamless tileable fabric texture swatch, flat top-down macro photo of {text}, uniform weave, "
              "no folds, no shadows, no border, no objects, fills the whole frame, even lighting")
    # Blender's python has no httpx/PIL: call the project's FLUX helper (src.visuals, keys from src/config.py) via uv
    import subprocess
    code = ("import sys; from src import visuals; im = visuals.cloudflare_image(sys.argv[1], 7); "
            "im and im.convert('RGB').resize((512, 512)).save(sys.argv[2])")
    subprocess.run(["uv", "run", "--project", ROOT, "python", "-c", code, prompt, path], cwd=ROOT,
                   stdout=subprocess.DEVNULL, check=False)
    if not os.path.exists(path):
        return None
    return path


# ------------------------------------------------------------------ materials
def _color_from_text(text):
    names = {"red": (0.55, 0.02, 0.04), "green": (0.04, 0.3, 0.1), "brown": (0.28, 0.15, 0.07),
             "blue": (0.05, 0.1, 0.45), "yellow": (0.8, 0.55, 0.05), "saffron": (0.9, 0.35, 0.03),
             "white": (0.8, 0.78, 0.72), "purple": (0.25, 0.05, 0.35), "black": (0.03, 0.03, 0.03),
             "pink": (0.7, 0.2, 0.35), "orange": (0.8, 0.3, 0.03)}
    for k, v in names.items():
        if k in text.lower():
            return v + (1,)
    return (0.5, 0.4, 0.3, 1)


def fabric_material(name, text, wear, border=False, uv_scale=0.35):
    """Principled cloth material: FLUX swatch via box projection, optional gold zari hem border, wear overlay."""
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    nt.links.new(bsdf.outputs[0], out.inputs[0])
    tc = nt.nodes.new("ShaderNodeTexCoord")
    mp = nt.nodes.new("ShaderNodeMapping")
    mp.inputs["Scale"].default_value = (1 / uv_scale,) * 3
    nt.links.new(tc.outputs["Object"], mp.inputs[0])
    col = None
    path = fabric_swatch(text)
    if path:
        img = bpy.data.images.load(path, check_existing=True)
        tx = nt.nodes.new("ShaderNodeTexImage")
        tx.image = img
        tx.projection = "BOX"
        tx.projection_blend = 0.25
        tx.extension = "REPEAT"
        nt.links.new(mp.outputs[0], tx.inputs[0])
        col = tx.outputs["Color"]
    else:
        rgb = nt.nodes.new("ShaderNodeRGB")
        rgb.outputs[0].default_value = _color_from_text(text)
        col = rgb.outputs[0]

    silk = "silk" in text.lower() or "satin" in text.lower()
    bsdf.inputs["Roughness"].default_value = 0.62 if silk else 0.85
    try:
        bsdf.inputs["Sheen Weight"].default_value = 0.2 if silk else 0.1
    except KeyError:
        pass

    # gold zari border band by object-space height (hem is the lowest part of the skirt)
    if border:
        sep = nt.nodes.new("ShaderNodeSeparateXYZ")
        nt.links.new(tc.outputs["Object"], sep.inputs[0])
        ramp = nt.nodes.new("ShaderNodeMapRange")
        ramp.inputs["From Min"].default_value = 0.20
        ramp.inputs["From Max"].default_value = 0.205
        ramp.inputs["To Min"].default_value = 1.0
        ramp.inputs["To Max"].default_value = 0.0
        ramp.clamp = True
        nt.links.new(sep.outputs["Z"], ramp.inputs["Value"])
        # fine pattern inside the band
        wave = nt.nodes.new("ShaderNodeTexWave")
        wave.inputs["Scale"].default_value = 40
        wave.wave_type = "BANDS"
        wave.bands_direction = "Z"
        nt.links.new(tc.outputs["Object"], wave.inputs[0])
        gold = nt.nodes.new("ShaderNodeMix")
        gold.data_type = "RGBA"
        gold.inputs[6].default_value = GOLD
        gold.inputs[7].default_value = (0.55, 0.3, 0.04, 1)
        nt.links.new(wave.outputs["Fac"], gold.inputs[0])
        mix = nt.nodes.new("ShaderNodeMix")
        mix.data_type = "RGBA"
        nt.links.new(ramp.outputs[0], mix.inputs[0])
        nt.links.new(col, mix.inputs[6])
        nt.links.new(gold.outputs[2], mix.inputs[7])
        col = mix.outputs[2]
        # metallic hem
        mm = nt.nodes.new("ShaderNodeMath")
        mm.operation = "MULTIPLY"
        mm.inputs[1].default_value = 0.55
        nt.links.new(ramp.outputs[0], mm.inputs[0])
        nt.links.new(mm.outputs[0], bsdf.inputs["Metallic"])
        rr = nt.nodes.new("ShaderNodeMath")
        rr.operation = "MULTIPLY_ADD"
        rr.inputs[1].default_value = -0.17
        rr.inputs[2].default_value = 0.62 if silk else 0.85
        nt.links.new(ramp.outputs[0], rr.inputs[0])
        nt.links.new(rr.outputs[0], bsdf.inputs["Roughness"])      # border roughness ~0.45

    # wear: noisy dirt / fade / rough patches
    if wear > 0.01:
        n1 = nt.nodes.new("ShaderNodeTexNoise")
        n1.inputs["Scale"].default_value = 7
        n1.inputs["Detail"].default_value = 8
        nt.links.new(mp.outputs[0], n1.inputs[0])
        cr = nt.nodes.new("ShaderNodeMapRange")
        cr.inputs["From Min"].default_value = 0.35
        cr.inputs["From Max"].default_value = 0.65
        cr.inputs["To Max"].default_value = min(1.0, wear * 1.1)
        nt.links.new(n1.outputs["Fac"], cr.inputs["Value"])
        fade = nt.nodes.new("ShaderNodeHueSaturation")      # desaturate + lighten
        fade.inputs["Saturation"].default_value = 1.0 - 0.55 * wear
        fade.inputs["Value"].default_value = 1.0 + 0.12 * wear
        nt.links.new(col, fade.inputs["Color"])
        dirt = nt.nodes.new("ShaderNodeMix")
        dirt.data_type = "RGBA"
        dirt.blend_type = "MULTIPLY"
        dirt.inputs[7].default_value = (0.32, 0.24, 0.17, 1)
        nt.links.new(cr.outputs[0], dirt.inputs[0])
        nt.links.new(fade.outputs[0], dirt.inputs[6])
        col = dirt.outputs[2]
        r = nt.nodes.new("ShaderNodeMath")
        r.operation = "MULTIPLY_ADD"
        r.inputs[1].default_value = 0.15
        r.inputs[2].default_value = 0.8
        nt.links.new(cr.outputs[0], r.inputs[0])
        nt.links.new(r.outputs[0], bsdf.inputs["Roughness"])
        # torn holes near the hem only (z low), small patches
        if wear >= 0.5:
            n2 = nt.nodes.new("ShaderNodeTexNoise")
            n2.inputs["Scale"].default_value = 11
            n2.inputs["Detail"].default_value = 4
            nt.links.new(tc.outputs["Object"], n2.inputs[0])
            sep2 = nt.nodes.new("ShaderNodeSeparateXYZ")
            nt.links.new(tc.outputs["Object"], sep2.inputs[0])
            low = nt.nodes.new("ShaderNodeMapRange")
            low.inputs["From Min"].default_value = 0.15
            low.inputs["From Max"].default_value = 0.45
            low.inputs["To Min"].default_value = 1.0
            low.inputs["To Max"].default_value = 0.0
            nt.links.new(sep2.outputs["Z"], low.inputs["Value"])
            mul = nt.nodes.new("ShaderNodeMath")
            mul.operation = "MULTIPLY"
            nt.links.new(n2.outputs["Fac"], mul.inputs[0])
            nt.links.new(low.outputs[0], mul.inputs[1])
            thr = nt.nodes.new("ShaderNodeMath")
            thr.operation = "GREATER_THAN"
            thr.inputs[1].default_value = 0.95 - 0.5 * wear
            nt.links.new(mul.outputs[0], thr.inputs[0])
            inv = nt.nodes.new("ShaderNodeMath")
            inv.operation = "SUBTRACT"
            inv.inputs[0].default_value = 1.0
            nt.links.new(thr.outputs[0], inv.inputs[1])
            nt.links.new(inv.outputs[0], bsdf.inputs["Alpha"])
    if "brown" in text.lower() or "ochre" in text.lower():
        bt = nt.nodes.new("ShaderNodeMix")
        bt.data_type = "RGBA"
        bt.blend_type = "MULTIPLY"
        bt.inputs[0].default_value = 1.0
        bt.inputs[7].default_value = (0.72, 0.58, 0.48, 1) if "brown" in text.lower() else (0.9, 0.7, 0.3, 1)
        nt.links.new(col, bt.inputs[6])
        col = bt.outputs[2]
    tone = nt.nodes.new("ShaderNodeHueSaturation")      # tame over-bright swatches
    tone.inputs["Value"].default_value = 0.55
    tone.inputs["Saturation"].default_value = 1.15
    nt.links.new(col, tone.inputs["Color"])
    nt.links.new(tone.outputs[0], bsdf.inputs["Base Color"])
    return m


def gold_material():
    m = bpy.data.materials.get("COS-gold")
    if m:
        return m
    m = bpy.data.materials.new("COS-gold")
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = GOLD
    b.inputs["Metallic"].default_value = 1.0
    b.inputs["Roughness"].default_value = 0.22
    return m


def glass_bangle_material(i):
    cols = [(0.7, 0.05, 0.1), (0.05, 0.4, 0.15), (0.1, 0.15, 0.6), (0.8, 0.5, 0.05)]
    m = bpy.data.materials.new(f"COS-glassbangle{i}")
    m.use_nodes = True
    b = m.node_tree.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = cols[i % 4] + (1,)
    b.inputs["Roughness"].default_value = 0.1
    b.inputs["Metallic"].default_value = 0.0
    return m


def set_skin(skin):
    """Re-tint body/face/hand skin keeping texture detail: multiply the existing base colour by target/ref."""
    if skin is None:
        return
    if isinstance(skin, str) and skin.startswith("#"):
        h = skin.lstrip("#")
        srgb = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
        tgt = tuple(c ** 2.2 for c in srgb)
        tgt = tuple(c * 0.85 for c in tgt)
    else:
        tgt = SKIN.get(skin, SKIN["wheatish"])
    mult = tuple(min(3.0, t / r) for t, r in zip(tgt, SKIN_REF))
    for mn in ("MAT-rain.body", "MAT-rain.hands"):
        m = bpy.data.materials.get(mn)
        if not m or not m.node_tree:
            continue
        nt = m.node_tree
        bsdf = next((n for n in nt.nodes if n.type == "BSDF_PRINCIPLED"), None)
        if bsdf is None or not bsdf.inputs["Base Color"].is_linked:
            continue
        old = next((n for n in nt.nodes if n.name == "COS-skin"), None)
        if old:
            old.inputs[7].default_value = mult + (1,)
            continue
        src = bsdf.inputs["Base Color"].links[0].from_socket
        mix = nt.nodes.new("ShaderNodeMix")
        mix.name = "COS-skin"
        mix.data_type = "RGBA"
        mix.blend_type = "MULTIPLY"
        mix.inputs[0].default_value = 1.0
        mix.inputs[7].default_value = mult + (1,)
        nt.links.new(src, mix.inputs[6])
        nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])


# ------------------------------------------------------------------ geometry helpers
def _kd(body):
    me = body.data
    kd = KDTree(len(me.vertices))
    for v in me.vertices:
        kd.insert(body.matrix_world @ v.co, v.index)
    kd.balance()
    return kd


def _transfer_weights(obj, body, kd, n=6):
    """Copy skin weights from the n nearest body vertices (inverse-distance blend) so the cloth moves with the rig."""
    names = {g.index: g.name for g in body.vertex_groups if g.name.startswith("DEF-")}
    for gname in names.values():
        if gname not in obj.vertex_groups:
            obj.vertex_groups.new(name=gname)
    bme = body.data
    for v in obj.data.vertices:
        p = obj.matrix_world @ v.co
        acc = {}
        tot = 0.0
        for co, idx, d in kd.find_n(p, n):
            w = 1.0 / (d + 0.01)
            tot += w
            for g in bme.vertices[idx].groups:
                if g.group in names:
                    acc[names[g.group]] = acc.get(names[g.group], 0.0) + g.weight * w
        s = sum(acc.values()) or 1.0
        for gn, w in acc.items():
            if w / s > 0.01:
                obj.vertex_groups[gn].add([v.index], w / s, "REPLACE")


def _finish(obj, rig, mat, thickness=0.006, subsurf=1):
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    for p in obj.data.polygons:
        p.use_smooth = True
    am = obj.modifiers.new("Armature", "ARMATURE")
    am.object = rig
    if thickness:
        so = obj.modifiers.new("Solidify", "SOLIDIFY")
        so.thickness = thickness
        so.offset = 1
    if subsurf:
        ss = obj.modifiers.new("Subsurf", "SUBSURF")
        ss.levels = subsurf
        ss.render_levels = subsurf
    return obj


def _new_obj(name, me):
    o = bpy.data.objects.new(name, me)
    bpy.context.scene.collection.objects.link(o)
    return o


def body_shell(body, pred, margin, name):
    """Duplicate the body faces satisfying pred(face_center) and push them out along the normal by margin.
    Keeps the body's vertex groups, so the shell skins to the rig exactly like the body."""
    me = body.data.copy()
    o = _new_obj(name, me)
    o.matrix_world = body.matrix_world.copy()
    o.shape_key_clear()
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    kill = [f for f in bm.faces if not pred(body.matrix_world @ f.calc_center_median())]
    bmesh.ops.delete(bm, geom=kill, context="FACES")
    bm.verts.ensure_lookup_table()
    bm.normal_update()
    for v in bm.verts:
        mg = margin(v.co) if callable(margin) else margin
        v.co += v.normal * mg
    bm.to_mesh(me)
    bm.free()
    return o


def _slice_stats(body):
    """Per-height extents of the body (rest pose) for fitting skirts / falls: dict z-bin -> (xmax, ymin, ymax)."""
    pts = [body.matrix_world @ v.co for v in body.data.vertices]
    def at(z, xlim):
        band = [p for p in pts if abs(p.z - z) < 0.025 and abs(p.x) < xlim]
        if not band:
            return 0.15, -0.1, 0.06
        return max(abs(p.x) for p in band), min(p.y for p in band), max(p.y for p in band)
    return at


def _ring_pt(st, z, t, margin, p=2.8):
    xmax, ymin, ymax = st
    cx, cy = 0.0, (ymin + ymax) / 2
    rx, ry = xmax + margin, (ymax - ymin) / 2 + margin
    c, s = math.cos(t), math.sin(t)
    return Vector((cx + rx * math.copysign(abs(c) ** (2 / p), c), cy + ry * math.copysign(abs(s) ** (2 / p), s), z))


def cy_(st):
    return (st[1] + st[2]) / 2


def make_skirt(body, rig, kd, z_top, z_hem, flare, torn, rng, name, mat, wear=0.0, pleats=True, baggy=0.0):
    at = _slice_stats(body)
    NZ, NT = 30, 56
    verts, faces = [], []
    for i in range(NZ + 1):
        u = i / NZ                       # 0 top .. 1 hem
        z = z_top - (z_top - z_hem) * u
        zz = max(0.06, min(z, 0.95))
        st = at(zz, 0.3)
        m = 0.022 + flare * u ** 1.5 + baggy * math.sin(u * math.pi)
        if i == 0:
            m = 0.012                     # tucked waistband
        for j in range(NT):
            t = 2 * math.pi * j / NT
            pt = _ring_pt(st, z, t, m)
            if pleats:                    # soft, deep vertical saree pleats (gathered in front) plus gentle folds all round
                front = max(0.0, -math.sin(t)) ** 2
                k = 1.0 + 0.03 * math.sin(14 * t) * u ** 0.6 + 0.012 * math.sin(5 * t + z * 4.0) * u
                pt.x *= k
                pt.y = (pt.y - cy_(st)) * k + cy_(st)
                pt.y -= 0.035 * front * (0.5 + 0.5 * math.sin(18 * t)) * u ** 0.6
            if i == NZ and torn:
                pt.z += rng.uniform(-0.01, 0.09) * (0.4 + 0.6 * ((j * 7) % 5) / 4)
            elif i == NZ - 1 and torn:
                pt.z += rng.uniform(0.0, 0.03)
            verts.append(pt)
    for i in range(NZ):
        for j in range(NT):
            a, b = i * NT + j, i * NT + (j + 1) % NT
            faces.append((a, b, b + NT, a + NT))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    o = _new_obj(name, me)
    _transfer_weights(o, body, kd, 8)
    _finish(o, rig, mat, 0.006, 1)
    return o


def make_sash(body, rig, kd, mat, name, slope=1.45, z0=1.10, half=0.07, nk=6, margin=0.03):
    """Pallu sash: a tilted ring around the torso running from the left shoulder to the right hip (front and back)."""
    at = _slice_stats(body)
    NT = 64
    verts, faces = [], []
    for k in range(nk + 1):
        off = -half + 2 * half * k / nk
        for j in range(NT):
            t = 2 * math.pi * j / NT
            x = 0.15 * math.cos(t)
            z = max(0.95, min(1.33, z0 + slope * x + off))
            st = at(z if z < 1.05 else max(1.05, z), 0.165)
            verts.append(_ring_pt(st, z, t, margin + 0.004 * math.sin(3 * t + k)))
    for k in range(nk):
        for j in range(NT):
            a_, b = k * NT + j, k * NT + (j + 1) % NT
            faces.append((a_, b, b + NT, a_ + NT))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    o = _new_obj(name, me)
    _transfer_weights(o, body, kd, 8)
    _finish(o, rig, mat, 0.006, 1)
    return o


def make_back_fall(body, rig, kd, z_top, z_hem, mat, rng, name, torn):
    """Pallu tail hanging down the back from the left shoulder."""
    at = _slice_stats(body)
    NZ, NT = 24, 10
    verts, faces = [], []
    for i in range(NZ + 1):
        u = i / NZ
        z = z_top - (z_top - z_hem) * u
        st = at(max(0.2, min(z, 0.95)) if z < 1.1 else 1.15, 0.2)
        for j in range(NT):
            tt = math.radians(15 + 105 * j / (NT - 1))     # back half, biased to the left (+x)
            pt = _ring_pt(st, z, tt, 0.05 + 0.02 * math.sin(j * 1.3 + u * 6))
            pt.y += 0.02 * u
            if torn and i >= NZ - 1:
                pt.z += rng.uniform(0.0, 0.09)
            verts.append(pt)
    for i in range(NZ):
        for j in range(NT - 1):
            a, b = i * NT + j, i * NT + j + 1
            faces.append((a, b, b + NT, a + NT))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], faces)
    o = _new_obj(name, me)
    _transfer_weights(o, body, kd, 8)
    _finish(o, rig, mat, 0.006, 1)
    return o


def make_hood_shawl(body, rig, kd, mat, rng, name):
    mat.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 0.95
    """Shawl: dome over the head, falling around the neck and shoulders to the chest, open face."""
    NZ, NT = 26, 40
    verts, faces = [], []
    hc = Vector((0.0, -0.02, 1.50))
    zs = []
    for i in range(NZ + 1):
        u = i / NZ
        z = 1.68 - u * (1.68 - 1.10)
        zs.append(z)
        for j in range(NT):
            t = 2 * math.pi * j / NT
            if z > 1.55:                                   # dome
                k = math.sqrt(max(0.0, 1 - ((z - 1.55) / 0.13) ** 2))
                rx, ry = 0.15 * k + 0.01, 0.16 * k + 0.01
                cy = 0.0
            elif z > 1.36:                                 # around the head
                rx, ry, cy = 0.15, 0.16, -0.005
            else:                                          # flares out over the shoulders and falls
                f = (1.36 - z) / (1.36 - 1.04)
                rx = 0.155 + 0.075 * math.sin(min(1.0, f * 1.6) * math.pi / 2) - 0.03 * f
                ry = 0.17 + 0.03 * min(1, f * 2) - 0.02 * f
                cy = 0.0 - 0.01 * f
            r = 1 + 0.02 * math.sin(6 * t + z * 14)
            x = rx * r * math.cos(t)
            y = cy + ry * r * math.sin(t) - 0.02
            # keep the front panels hugging the chest: pull the lower-front back in
            if z < 1.36 and math.sin(t) < 0:
                y = -0.115 - 0.05 * ((1.36 - z) / 0.26)
                y = max(y, -0.17)
            verts.append(Vector((x, y, z)))
    for i in range(NZ):
        for j in range(NT):
            a, b = i * NT + j, i * NT + (j + 1) % NT
            faces.append((a, b, b + NT, a + NT))
    # open the face: delete quads in the front arc (t around -90deg) between z 1.36..1.64
    keep = []
    for fi, f in enumerate(faces):
        c = sum((verts[k] for k in f), Vector()) / 4
        ang = math.degrees(math.atan2(c.y + 0.02, c.x))
        if 1.34 < c.z < 1.67 and -145 < ang < -35:
            continue
        if c.z < 1.36 and -150 < ang < -30:      # cape open at the chest, drapes over shoulders and back
            continue
        keep.append(f)
    apex = len(verts)
    verts.append(Vector((0.0, -0.005, 1.685)))
    for j in range(NT):
        keep.append((j, (j + 1) % NT, apex))
    me = bpy.data.meshes.new(name)
    me.from_pydata(verts, [], keep)
    o = _new_obj(name, me)
    _transfer_weights(o, body, kd, 8)
    # weight the whole hood above the neck to the head bone for a stiff drape
    for v in o.data.vertices:
        if v.co.z > 1.38:
            for g in list(o.vertex_groups):
                g.remove([v.index])
            (o.vertex_groups.get("DEF-Head") or o.vertex_groups.new(name="DEF-Head")).add([v.index], 1.0, "REPLACE")
    _finish(o, rig, mat, 0.008, 1)
    return o


# ------------------------------------------------------------------ jewellery
def _parent_to_bone(obj, rig, bone):
    desired = obj.matrix_world.copy()
    obj.parent = rig
    obj.parent_type = "BONE"
    obj.parent_bone = bone
    obj.matrix_parent_inverse = Matrix.Identity(4)
    obj.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()
    P = obj.matrix_world.copy()
    obj.matrix_parent_inverse = P.inverted()
    obj.matrix_basis = desired


def _torus(name, loc, major, minor, rot=(0, 0, 0), mat=None, scale=(1, 1, 1), segs=(40, 10)):
    bpy.ops.mesh.primitive_torus_add(major_radius=major, minor_radius=minor, major_segments=segs[0],
                                     minor_segments=segs[1], location=loc, rotation=rot)
    o = bpy.context.object
    o.name = name
    o.scale = scale
    for p in o.data.polygons:
        p.use_smooth = True
    if mat:
        o.data.materials.append(mat)
    return o


def _sphere(name, loc, r, mat, scale=(1, 1, 1)):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=loc, segments=16, ring_count=10)
    o = bpy.context.object
    o.name = name
    o.scale = scale
    for p in o.data.polygons:
        p.use_smooth = True
    o.data.materials.append(mat)
    return o


def _cone(name, loc, r1, r2, h, mat):
    bpy.ops.mesh.primitive_cone_add(radius1=r1, radius2=r2, depth=h, location=loc, vertices=12)
    o = bpy.context.object
    o.name = name
    o.data.materials.append(mat)
    return o


_WRIST = {}


def wrist_at(x):
    """(centre y, centre z, radius) of the arm cross-section at |x| from the body mesh (rest pose)."""
    return _WRIST[round(abs(x), 3)] if round(abs(x), 3) in _WRIST else _wrist_measure(abs(x))


def _wrist_measure(ax):
    body = _WRIST["body"]
    pts = [v.co for v in body.data.vertices if abs(abs(v.co.x) - ax) < 0.005 and v.co.z > 1.1 and abs(v.co.y) < 0.2]
    if not pts:
        return (-0.011, 1.232, 0.02)
    cy = (min(p.y for p in pts) + max(p.y for p in pts)) / 2
    cz = (min(p.z for p in pts) + max(p.z for p in pts)) / 2
    rad = max(math.hypot(p.y - cy, p.z - cz) for p in pts)
    return (cy, cz, rad)


def add_jewellery(rig, items, wear_glass=False):
    gold = gold_material()
    made = []

    def put(o, bone):
        _parent_to_bone(o, rig, bone)
        made.append(o)

    for it in items:
        if it == "crown":
            hc = (0.0, -0.02, 1.64)
            base = _torus("crown_band", (0, -0.02, 1.600), 0.112, 0.012, mat=gold, scale=(1, 1.05, 1))
            put(base, "DEF-Head")
            for k in range(9):                    # crown points
                a = math.radians(-90 + (k - 4) * 22)
                x, y = 0.115 * math.cos(a), -0.02 + 0.118 * math.sin(a)
                h = 0.07 if k % 2 == 0 else 0.05
                c = _cone(f"crown_pt{k}", (x, y, 1.600 + h / 2), 0.016, 0.003, h, gold)
                put(c, "DEF-Head")
                g = _sphere(f"crown_gem{k}", (x, y - 0.003 * math.copysign(1, y + 0.02), 1.615), 0.008,
                            _gem_mat(k), (1, 1, 1))
                put(g, "DEF-Head")
        elif it == "necklace":
            put(_torus("necklace", (0, -0.035, 1.255), 0.095, 0.007, mat=gold, scale=(1, 1.1, 0.6)), "DEF-Spine3")
            for k in range(5):
                a = math.radians(-90 + (k - 2) * 24)
                p = (0.095 * math.cos(a), -0.035 + 0.105 * math.sin(a) - 0.005, 1.24 - 0.02 * (1 - abs(k - 2) / 2))
                put(_sphere(f"neck_bead{k}", p, 0.014, gold), "DEF-Spine3")
            put(_torus("necklace2", (0, -0.04, 1.215), 0.115, 0.006, mat=gold, scale=(1, 1.15, 0.5)), "DEF-Spine3")
            put(_sphere("pendant", (0, -0.157, 1.178), 0.02, _gem_mat(0)), "DEF-Spine3")
        elif it == "earrings":
            for sx in (1, -1):
                put(_torus(f"ear_ring{sx}", (sx * 0.106, -0.03, 1.425), 0.016, 0.004, rot=(0, math.radians(90), 0),
                           mat=gold), "DEF-Head")
                put(_sphere(f"ear_drop{sx}", (sx * 0.108, -0.03, 1.395), 0.012, gold, (1, 1, 1.5)), "DEF-Head")
        elif it == "nose_ring":
            put(_torus("nose_ring", (0.025, -0.134, 1.445), 0.011, 0.0025, rot=(math.radians(90), 0, 0), mat=gold,
                       segs=(20, 6)), "DEF-Head")
        elif it == "maang_tikka":
            put(_sphere("tikka", (0, -0.118, 1.585), 0.011, _gem_mat(0)), "DEF-Head")
            put(_torus("tikka_ring", (0, -0.117, 1.585), 0.014, 0.003, rot=(math.radians(90), 0, 0), mat=gold,
                       segs=(20, 6)), "DEF-Head")
        elif it in ("bangles", "glass_bangles"):
            for sx, bone in ((1, "DEF-Forearm2.L"), (-1, "DEF-Forearm2.R")):
                n = 6 if it == "bangles" else 8
                for k in range(n):
                    x = sx * (0.512 - k * 0.0085)             # stacked along the forearm axis, hand end first
                    cy_, cz_, rad = wrist_at(x)
                    minor = 0.0042
                    mat = gold if it == "bangles" else glass_bangle_material(k)
                    put(_torus(f"bangle{sx}_{k}", (x, cy_, cz_), rad + 0.004 + minor,
                               minor, rot=(0, math.radians(90), 0), mat=mat, segs=(32, 8)), bone)
    return made


_GEM = {}


def _gem_mat(k):
    cols = [(0.7, 0.02, 0.05), (0.02, 0.45, 0.2), (0.05, 0.15, 0.7)]
    c = cols[k % 3]
    if c not in _GEM:
        m = bpy.data.materials.new(f"COS-gem{k % 3}")
        m.use_nodes = True
        b = m.node_tree.nodes["Principled BSDF"]
        b.inputs["Base Color"].default_value = c + (1,)
        b.inputs["Roughness"].default_value = 0.08
        _GEM[c] = m
    return _GEM[c]


# ------------------------------------------------------------------ hair
def style_hair(rig, kind, rng, wear):
    hide = lambda n, v=True: [setattr(o, "hide_render", v) or setattr(o, "hide_viewport", v)
                              for o in bpy.data.objects if n in o.name]
    mat = bpy.data.materials.get("MAT-rain.hair")
    made = []
    if kind in ("bun", "messy"):
        hide("hair_ponytail")
    if kind == "bun":
        o = _sphere("hair_bun", (0, 0.105, 1.575), 0.065, mat, (1, 0.9, 0.85))
        _parent_to_bone(o, rig, "DEF-Head")
        made.append(o)
    elif kind == "messy":                      # lumpy untidy bun low at the back, plus a couple of loose wisps
        for k, (dx, dy, dz, r) in enumerate([(0, 0.105, 1.54, 0.062), (0.035, 0.115, 1.56, 0.045),
                                             (-0.04, 0.11, 1.52, 0.048), (0.0, 0.125, 1.50, 0.04)]):
            o = _sphere(f"hair_bun{k}", (dx, dy, dz), r, mat, (1, 0.9, 0.85))
            _parent_to_bone(o, rig, "DEF-Head")
            made.append(o)
    return made


# ------------------------------------------------------------------ posture
def apply_posture(rig, posture, arms="down"):
    pb = rig.pose.bones

    def rot(bn, deg):
        b = pb.get(bn)
        if b:
            b.rotation_mode = "XYZ"
            b.rotation_euler = Euler([math.radians(a) for a in deg])

    def mv(bn, d):
        b = pb.get(bn)
        if b:
            m = b.matrix.copy()
            m.translation = m.translation + Vector(d)
            b.matrix = m

    pf = pb.get("Properties_Face")
    if pf is not None and "eye_target_parents" in pf.keys():
        pf["eye_target_parents"] = 3          # eye target follows the head, so a bowed head still looks forward
    bpy.context.view_layer.update()
    if arms == "down":
        mv("IK-Hand.L", (-0.27, -0.07, -0.52))
        bpy.context.view_layer.update()
        mv("IK-Hand.R", (0.27, -0.07, -0.52))
    if posture == "proud":
        rot("FK-Chest", (-6, 0, 0))
        rot("FK-Head", (-3, 0, 0))
    elif posture == "tired":
        rot("FK-Chest", (16, 0, 0))
        rot("FK-Neck", (8, 0, 0))
        rot("FK-Head", (8, 0, 0))
    bpy.context.view_layer.update()


# ------------------------------------------------------------------ main entry
def recipe_hash(recipe):
    return hashlib.sha1(json.dumps(recipe, sort_keys=True).encode()).hexdigest()[:8]


def dress(char_rig, body_mesh, recipe, save=True):
    """Dress the character from `recipe`. Returns the list of created objects."""
    rig, body = char_rig, body_mesh
    rng = random.Random(recipe_hash(recipe))
    wear = float(recipe.get("wear", 0.0))
    # 1. strip the stock clothes; show the un-masked body so skin is there under / around the new clothes
    for o in list(bpy.data.objects):
        if o.parent == rig or True:
            if any(k in o.name for k in ("-top", "-jeans", "-scarf", "-shoes", "-hairband")):
                o.hide_render = o.hide_viewport = True
    prop = rig.pose.bones.get("Properties_Character_Rain")
    if prop is not None and "Scarf" in prop.keys():
        prop["Scarf"] = False                      # drives the stock scarf's visibility
    for m in body.modifiers:
        if m.type == "MASK":                       # the stock mask hides body parts under the stock clothes
            m.show_viewport = m.show_render = False
    body.hide_render = body.hide_viewport = False
    src = body
    set_skin(recipe.get("skin"))
    bpy.context.view_layer.update()
    kd = _kd(src)
    made = []
    # fit everything in the rest pose; posture is applied last
    for pbn in rig.pose.bones:
        pbn.location = (0, 0, 0)
        pbn.rotation_euler = (0, 0, 0)
        pbn.rotation_quaternion = (1, 0, 0, 0)

    def gmat(g, nm_, border=False):
        return fabric_material(f"COS-{nm_}", g.get("fabric", "cotton"), wear,
                               border=border and ("border" in g.get("fabric", "") or "zari" in g.get("fabric", "")))

    shell_lim = lambda c: abs(c.x) < 0.16
    for gi, g in enumerate(recipe.get("garments", [])):
        t = g["type"]
        torn = bool(g.get("torn", wear >= 0.4))
        if t == "saree":
            mat = gmat(g, "saree", border=True)
            # border sits just above the hem: place by object z = hem + 0.05..; ramp is tuned to z<0.205
            made.append(make_skirt(src, rig, kd, 0.99, 0.09, 0.15, torn, rng, "saree_skirt", mat, wear))
            # pallu: diagonal sash over the left shoulder to the right hip (front and back), body-hugging
            made.append(make_sash(src, rig, kd, mat, "saree_pallu"))
            made.append(make_back_fall(src, rig, kd, 1.27, 0.50, mat, rng, "saree_fall", torn))
        elif t == "blouse":
            mat = gmat(g, "blouse")
            sleeve_x = 0.30
            pred = lambda c: (1.04 < c.z < 1.33) and (abs(c.x) < sleeve_x) and not (abs(c.x) < 0.075 and c.z > 1.12 and c.y < -0.06 and False)
            o = body_shell(src, pred, 0.010, "blouse")
            made.append(_finish(o, rig, mat, 0.005, 1))
        elif t == "kurta":
            mat = gmat(g, "kurta")
            pred = lambda c: (1.0 < c.z < 1.33) and (abs(c.x) < 0.50)
            made.append(_finish(body_shell(src, pred, 0.014, "kurta_top"), rig, mat, 0.006, 1))
            made.append(make_skirt(src, rig, kd, 1.02, 0.50, 0.05, torn, rng, "kurta_skirt", mat, wear, pleats=False))
        elif t == "dhoti":
            mat = gmat(g, "dhoti", border=True)
            made.append(make_skirt(src, rig, kd, 1.0, 0.22, 0.03, torn, rng, "dhoti", mat, wear, pleats=True, baggy=0.04))
        elif t == "shawl":
            mat = gmat(g, "shawl")
            made.append(make_hood_shawl(src, rig, kd, mat, rng, "shawl"))
    # 2. hair + jewellery
    made += style_hair(rig, recipe.get("hair", "loose"), rng, wear)
    jew = list(recipe.get("jewellery", []))
    _WRIST.clear()
    _WRIST['body'] = src
    made += add_jewellery(rig, jew)
    # 3. posture
    apply_posture(rig, recipe.get("posture", "neutral"), recipe.get("arms", "down"))
    # 4. cache
    if save:
        os.makedirs(COSTUME_DIR, exist_ok=True)
        path = os.path.join(COSTUME_DIR, f"{slug(recipe.get('role', 'char'))}_{recipe_hash(recipe)}.blend")
        if not os.path.exists(path):
            bpy.ops.wm.save_as_mainfile(filepath=path, copy=True, compress=True)
    return made
