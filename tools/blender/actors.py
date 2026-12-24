"""Pose and move the dressed characters of cast_india.py inside a shot. One class for both rigs (Rain and Snow).

    a = Actor("obavva", (0, 0), 0)             # place, facing (0 = toward the camera at -y, degrees)
    a.arms_down(f); a.grip(f, "R", (-.24, -.3, 1.0)); a.idle(f0, f1); a.walk(f0, f1, (x0, y0), (x1, y1)); a.talk(f0, f1)

Hand positions are in the character's own space: metres before scaling, x = its left (+) / right (-), -y = in front of it."""
import math
import random
from pathlib import Path

import bpy
import kit as K
from kit import hexc
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[2]
R = math.radians
SCALE = 1.8                                   # kit.py / dressing.py props are built for ~3 m people
NAMES = {
    "rain": {"hand": "IK-Hand.", "foot": "IK-Foot.", "hips": "MSTR-Hips", "chest": "MSTR-Chest", "head": "FK-Head",
             "palm": "DEF-Hand.", "finger": "FK-{}.", "jaw": "MSTR-Jaw", "lid": "ACT-Eyelid_Upper."},
    "snow": {"hand": "IK-Wrist.", "foot": "IK-Foot.", "hips": "Hips", "chest": "FK-Chest", "head": "FK-Head",
             "palm": "DEF-Wrist.", "finger": "FK-Finger_{}.", "jaw": "Jaw", "lid": "MSTR-Eyelid_Upper."},
}

LID = {"rain": -0.02, "snow": -0.024}              # how far the upper eyelid control goes down to close the eye


def simplify():
    r = bpy.context.scene.render
    r.use_simplify, r.simplify_subdivision_render = True, 1


def plain_skin(a):
    """No light scattering inside Snow's skin: up close, EEVEE left red blocks on his lips."""
    todo = [s.material.node_tree for o in a.objs for s in getattr(o, "material_slots", ()) if s.material and s.material.node_tree]
    seen = set()
    while todo:
        t = todo.pop()
        if t.name_full in seen:
            continue
        seen.add(t.name_full)
        for n in t.nodes:
            if n.type == "GROUP" and n.node_tree:
                todo.append(n.node_tree)
            elif n.type == "BSDF_PRINCIPLED":
                w = n.inputs["Subsurface Weight"]
                for link in list(w.links):
                    t.links.remove(link)
                w.default_value = 0.0


SHARED = {}                                         # role -> its materials and pictures, from the first actor of that role


def share(role, lib):
    """The second guard uses the first guard's materials and pictures: with four copies a 16 GB machine ran out of memory."""
    first = SHARED.setdefault(role, lib)
    if first is lib:
        return
    for kind in ("materials", "images"):
        for new, old in zip(lib[kind], first[kind]):
            if new and old and new != old:
                new.user_remap(old)
                getattr(bpy.data, kind).remove(new)


class Actor:
    def __init__(self, role, loc=(0, 0), rot=0.0, z=0.0, scale=SCALE):
        path = str(ROOT / f"assets/characters/costumed/cast_{role}.blend")
        with bpy.data.libraries.load(path, link=False) as (src, dst):
            dst.objects = [o for o in src.objects if not o.startswith(("WGT", "META"))]
            dst.materials, dst.images = list(src.materials), list(src.images)
        share(role, {"materials": dst.materials, "images": dst.images})
        self.objs = [o for o in dst.objects if o is not None]
        for o in self.objs:
            bpy.context.scene.collection.objects.link(o)
            o.hide_render = not o.get("cast_show", False)
            o.hide_viewport = False
        self.rig = next(o for o in self.objs if o.type == "ARMATURE" and o.name.startswith("RIG"))
        bpy.context.view_layer.update()
        for o in self.objs:                          # clothes bend with the bones, but must also move and grow with the rig
            if o.type == "MESH" and o.parent is None and any(m.type == "ARMATURE" and m.object == self.rig for m in o.modifiers):
                w = o.matrix_world.copy()
                o.parent = self.rig
                o.matrix_parent_inverse = self.rig.matrix_world.inverted()
                o.matrix_world = w
        self.role = role
        CAST.append(self)
        self.kind = "snow" if "Snow" in self.rig.name else "rain"
        self.n = NAMES[self.kind]
        if self.kind == "snow":
            plain_skin(self)
        self.pb = self.rig.pose.bones
        self.scale, self.z = scale, z
        self.rig.scale = (scale,) * 3
        self.rig.location = (loc[0], loc[1], z)
        self.rig.rotation_euler = (0, 0, R(rot))
        simplify()
        bpy.context.view_layer.update()
        self.rest = {b: self.pb[b].matrix.copy() for b in
                     [self.n["hand"] + s for s in "LR"] + [self.n["foot"] + s for s in "LR"] + [self.n["hips"]]}
        for b in (self.n["chest"], self.n["head"]):
            self.pb[b].rotation_mode = "XYZ"
        for s in "LR":
            self.pb[self.n["hand"] + s].rotation_mode = "QUATERNION"
        self.last_q = {}

    # ---- body placement
    def place(self, f, loc=None, rot=None):
        if loc is not None:
            self.rig.location = (loc[0], loc[1], loc[2] if len(loc) > 2 else self.z)
            self.rig.keyframe_insert("location", frame=f)
        if rot is not None:
            self.rig.rotation_euler = tuple(R(a) for a in rot) if isinstance(rot, tuple) else (0, 0, R(rot))
            self.rig.keyframe_insert("rotation_euler", frame=f)

    def _set(self, bone, m, f, rot=True):
        b = self.pb[bone]
        b.matrix = m
        bpy.context.view_layer.update()
        if rot and b.rotation_mode == "QUATERNION":      # stay on the short way round between keys
            q = b.rotation_quaternion.copy()
            if bone in self.last_q and q.dot(self.last_q[bone]) < 0:
                q.negate()
                b.rotation_quaternion = q
            self.last_q[bone] = q
            b.keyframe_insert("rotation_quaternion", frame=f)
        b.keyframe_insert("location", frame=f)

    # ---- arms
    def hand(self, f, side, pos, turn):
        """turn: rotation (3x3) applied to the T-pose hand (fingers sideways, palm down)."""
        bone = self.n["hand"] + side
        m = (turn @ self.rest[bone].to_3x3()).to_4x4()
        m.translation = Vector(pos)
        self._set(bone, m, f)

    def curl(self, f, side, deg, thumb=None):
        for name in ("Index", "Middle", "Ring", "Pinky", "Thumb"):
            for j in (1, 2, 3):
                b = self.pb.get(self.n["finger"].format(f"{name}{j}") + side)
                if b:
                    b.rotation_mode = "XYZ"
                    d = (thumb if thumb is not None else deg * 0.35) if name == "Thumb" else deg * (0.7 if j == 1 else 1.0)
                    b.rotation_euler = (R(d), 0, 0)
                    b.keyframe_insert("rotation_euler", frame=f)

    def arm_down(self, f, side, fwd=0.0, out=0.0):
        s = 1 if side == "L" else -1
        x = {"rain": 0.255, "snow": 0.30}[self.kind] + out
        z = {"rain": 0.74, "snow": 0.80}[self.kind] + abs(fwd) * 0.12
        self.hand(f, side, (s * x, -0.05 - fwd, z), Matrix.Rotation(R(s * 78), 3, "Y"))
        self.curl(f, side, 22)

    def arms_down(self, f):
        self.arm_down(f, "L")
        self.arm_down(f, "R")

    def grip(self, f, side, pos, pitch=0.0):
        """Fist around something upright: fingers forward, palm inward. pitch lifts the knuckles (degrees)."""
        s = 1 if side == "L" else -1
        turn = Matrix.Rotation(R(-pitch), 3, "X") @ Matrix.Rotation(R(-90 * s), 3, "Z") @ Matrix.Rotation(R(-90), 3, "X")
        self.hand(f, side, pos, turn)
        self.curl(f, side, 74, 30)

    # ---- small life
    def rot(self, part, f, x=0.0, y=0.0, z=0.0):
        b = self.pb[self.n[part]]
        b.rotation_euler = (R(x), R(y), R(z))
        b.keyframe_insert("rotation_euler", frame=f)

    def idle(self, f0, f1, seed=0, lean=0.0, look=0.0, nod=0.0, step=12):
        """Breathing and small head moves. look turns the head (degrees, + = its left)."""
        for f in list(range(f0, f1, step)) + [f1]:
            p = (f - f0) / 80 * 2 * math.pi + seed
            self.rot("chest", f, lean + 1.3 * math.sin(p), 0, 0.8 * math.sin(p * 0.5))
            self.rot("head", f, nod + 1.2 * math.sin(p + 1), look + 2.5 * math.sin(p * 0.4 + seed), 0)

    # ---- face. Always the face bones: the shape keys of both rigs only correct what the bones do, alone they show nothing.
    def _slide(self, bone, f, y):
        b = self.pb[bone]
        b.location = (0, y, 0)
        b.keyframe_insert("location", frame=f)

    def mouth(self, keys):
        """keys: [(frame, 0 closed .. 1 wide open)]"""
        b = self.pb[self.n["jaw"]]
        b.rotation_mode = "XYZ"
        for f, v in keys:
            b.rotation_euler = (R(13 * v), 0, 0)
            b.keyframe_insert("rotation_euler", frame=f)

    def talk(self, f0, f1, amount=0.6, seed=5):
        rnd = random.Random(seed)
        self.mouth([(f0 - 1, 0.0)] + [
            (f, amount * (0.15 + 0.85 * abs(math.sin((f - f0) * 0.55 + rnd.random()))) * rnd.choice((1, 1, 0.5, 0.15)))
            for f in range(f0, f1, 2)] + [(f1, 0.0)])

    def smile(self, f, v=0.6):
        for s in "LR":
            self._slide(f"ACT-Lips_Corner.{s}", f, 0.012 * v)

    def brows(self, f, v):
        """1 = raised, -1 = frowning."""
        for s in "LR":
            self._slide(f"MSTR-Eyebrow.{s}", f, 0.007 * v)

    def lids(self, f, v):
        """0 = open, 1 = closed."""
        for s in "LR":
            self._slide(self.n["lid"] + s, f, LID[self.kind] * v)

    def blink(self, f0, f1, seed=1, rest=0.0):
        rnd, f = random.Random(seed), f0 + 10 + seed * 7 % 20
        self.lids(f0, rest)
        while f < f1 - 4:
            for g, v in ((f - 2, rest), (f, 1.0), (f + 3, rest)):
                self.lids(g, v)
            f += rnd.randint(45, 85)

    def angry(self, f, v=0.8):
        self.brows(f, -v)

    def walk(self, f0, f1, a, b, period=24, swing=("L", "R"), stop=10):
        """Walk from a to b (x, y), facing the way it goes."""
        self.place(f0, a, math.degrees(math.atan2(b[0] - a[0], -(b[1] - a[1]))))
        dist = math.hypot(b[0] - a[0], b[1] - a[1])
        stride = min(0.24, dist / ((f1 - f0) / period) / self.scale / 4 * 1.15)
        for f in list(range(f0, f1, 3)) + [f1]:
            p = 2 * math.pi * (f - f0) / period
            k = 1.0 if f < f1 - stop else max(0.0, (f1 - f) / stop)
            for side, off in (("L", 0.0), ("R", math.pi)):
                bone = self.n["foot"] + side
                m = self.rest[bone].copy()
                m.translation += Vector((0, -stride * math.cos(p + off) * k, 0.09 * max(0.0, math.sin(p + off)) * k))
                self._set(bone, m, f, rot=False)
                if side in swing:
                    self.arm_down(f, side, fwd=-0.13 * math.cos(p + off) * k)
            m = self.rest[self.n["hips"]].copy()
            m.translation.z -= 0.0125 * (1 - math.cos(2 * p)) * k + 0.012
            self._set(self.n["hips"], m, f, rot=False)
        self.place(f1, b)
        for fc in K._fcurves(self.rig.animation_data):
            if fc.data_path == "location":
                for kp in fc.keyframe_points:
                    kp.interpolation = "LINEAR"

    # ---- things carried
    def wear(self, o, part="DEF-Head"):
        """Attach a mesh built in the character's rest-pose coordinates to one bone."""
        vg = o.vertex_groups.new(name=part)
        vg.add(list(range(len(o.data.vertices))), 1.0, "REPLACE")
        o.parent = self.rig
        o.modifiers.new("Armature", "ARMATURE").object = self.rig

    def hold(self, o, side="R"):
        """The object's origin stays in the fist; its own rotation is keyed separately (see tilt)."""
        c = o.constraints.new("COPY_LOCATION")
        c.target, c.subtarget, c.head_tail = self.rig, self.n["palm"] + side, 1.0

    def paint(self, mat):
        """Everything in one material (a statue)."""
        for o in self.objs:
            if o.type == "MESH" and not o.hide_render:
                if not o.material_slots:
                    o.data.materials.append(mat)
                for s in o.material_slots:
                    s.material = mat


CAST = []                                     # every Actor made in this shot, for check_clothes
WORN = {"rain": ("blouse", "saree_skirt", "saree_fall", "saree_pallu", "kurta", "dhoti"),
        "snow": ("GEO-snow-shirt", "GEO-snow-pants", "kurta_skirt", "waist_sash")}
ZONES = {"chest": (0.14, 1.08, 1.22), "hips and legs": (0.24, 0.30, 0.92)}      # rest pose: |x| below, z from, z to (metres)


def check_clothes(frames, need=0.9):
    """Stop before rendering unless cloth covers the body in these frames: a line straight out of the skin must meet a garment.
    Rain has a full body under her clothes; Snow's shirt and trousers are his body, so there the added pieces must sit on them."""
    from mathutils.bvhtree import BVHTree
    sc, bad, low = bpy.context.scene, [], 1.0
    for f in frames:
        sc.frame_set(f)
        dg = bpy.context.evaluated_depsgraph_get()

        def mesh(o):
            ev = o.evaluated_get(dg)
            me, w = ev.to_mesh(), ev.matrix_world.copy()
            out = [w @ v.co for v in me.vertices], [(w.to_3x3() @ v.normal).normalized() for v in me.vertices], \
                [tuple(p.vertices) for p in me.polygons]
            ev.to_mesh_clear()
            return out
        for a in CAST:
            worn = [o for o in a.objs if o.type == "MESH" and not o.hide_render and o.name.startswith(WORN[a.kind])]
            who = f"frame {f} {a.role}"
            if a.kind == "snow":
                by = {o.name.split(".")[0]: o for o in worn}
                if not {"GEO-snow-shirt", "GEO-snow-pants"} <= set(by):
                    bad.append(f"{who}: shirt or trousers missing")
                    continue
                v, faces = [], []
                for n in ("GEO-snow-shirt", "GEO-snow-pants"):
                    pts, _, fs = mesh(by.pop(n))
                    faces += [tuple(k + len(v) for k in q) for q in fs]
                    v += pts
                tree = BVHTree.FromPolygons(v, faces)
                for n, o in by.items():
                    d = sorted(tree.find_nearest(p)[3] / a.scale for p in mesh(o)[0][::9])
                    if d[len(d) // 2] > 0.12:
                        bad.append(f"{who}: {n} is {d[len(d) // 2]:.2f} m off the body")
                continue
            v, faces = [], []
            for o in worn:
                pts, _, fs = mesh(o)
                faces += [tuple(k + len(v) for k in q) for q in fs]
                v += pts
            if not faces:
                bad.append(f"{who}: no clothes")
                continue
            tree = BVHTree.FromPolygons(v, faces)
            body = next(o for o in a.objs if o.name.startswith("GEO-rain-body"))
            pts, nor, _ = mesh(body)                        # subdivision keeps the original points first, in order
            for zone, (xm, z0, z1) in ZONES.items():
                ids = [q.index for q in body.data.vertices if abs(q.co.x) < xm and z0 < q.co.z < z1]
                hit = sum(tree.ray_cast(pts[k] - nor[k] * 0.02 * a.scale, nor[k], 0.35 * a.scale)[0] is not None for k in ids)
                part = hit / max(1, len(ids))
                low = min(low, part)
                if part < need:
                    bad.append(f"{who}: {zone} only {part:.0%} covered")
    if bad:
        raise SystemExit("CLOTHES CHECK FAILED\n" + "\n".join(bad[:12]))
    print(f"CLOTHES OK: {len(CAST)} characters, frames {list(frames)}, least covered {low:.0%}", flush=True)


def tilt(o, f, x=0.0, y=0.0, z=0.0):
    o.rotation_euler = (R(x), R(y), R(z))
    o.keyframe_insert("rotation_euler", frame=f)


# ---------------------------------------------------------------- props
def join(parts, name):
    bpy.ops.object.select_all(action="DESELECT")
    for p in parts:
        p.select_set(True)
    bpy.context.view_layer.objects.active = parts[0]
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)
    bpy.ops.object.join()
    parts[0].name = name
    return parts[0]


def pestle(length=2.5, grip=0.45):
    """Onake: the long wooden rice pestle with iron rings. Origin where it is held (grip = share of the length from the bottom)."""
    wood, iron = K.mat(hexc("#6b3f1d"), 0.55, name="onake_wood"), K.mat(hexc("#3a3a3e"), 0.4, 0.8, name="onake_iron")
    lo, hi = -length * grip, length * (1 - grip)
    parts = [K.cyl((0, 0, (lo + hi) / 2), 0.055, length, wood, verts=20),
             K.cyl((0, 0, lo + 0.32), 0.085, 0.64, wood, verts=20), K.cyl((0, 0, hi - 0.32), 0.085, 0.64, wood, verts=20)]
    for z in (lo + 0.03, lo + 0.62, hi - 0.03, hi - 0.62):
        parts.append(K.cyl((0, 0, z), 0.093, 0.06, iron, verts=20))
    return join(parts, "onake")


def pot(center=(0, 0, 0), r=0.15, clay=False):
    """Brass (or clay) water pot."""
    m = K.mat(hexc("#9a4f2c"), 0.8, name="pot_clay") if clay else K.mat(hexc("#c98a35"), 0.28, 0.9, name="pot_brass")
    x, y, z = center
    return join([K.sphere((x, y, z), r, m, (1, 1, 0.85)), K.cyl((x, y, z + r * 0.92), r * 0.5, r * 0.35, m),
                 K.torus((x, y, z + r * 1.08), r * 0.56, r * 0.09, m)], "pot")


def shield(loc, rot=(0, 0, 0), r=0.55):
    m, b = K.mat(hexc("#5a2a1a"), 0.6, name="shield_hide"), K.mat(hexc("#c9a24a"), 0.35, 0.9, name="shield_brass")
    o = join([K.sphere((0, 0, 0), r, m, (1, 1, 0.22)), K.torus((0, 0, 0), r * 0.97, r * 0.06, b),
              K.sphere((0, 0, r * 0.2), r * 0.18, b, (1, 1, 0.6))]
             + [K.sphere((r * 0.5 * math.cos(a), r * 0.5 * math.sin(a), r * 0.17), r * 0.08, b) for a in (0.8, 2.36, 3.93, 5.5)],
             "shield")
    o.location, o.rotation_euler = loc, tuple(R(a) for a in rot)
    return o
