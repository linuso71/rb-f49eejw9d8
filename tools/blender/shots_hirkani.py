"""Hirkani of Raigad (Gumnaam Kahaniyan) in 3D: one function per scene of scripts/gumnaam/hirkani.json.
Each shot gets (f0, n): its first global frame and its length in frames. +y is away from the camera, people are ~3 m tall.
The rocks, fort walls and daylight come from shots_obavva.py; night, gate, cliff and cradle are made here."""
import math
import random

import bpy
import dressing as D
import kit as K
from actors import Actor, join, pot, tilt
from kit import hexc
from mathutils import Matrix
from shots_obavva import DAY, SUNSET, boulder, dress, fort_back, garland, light_day, light_sunset, rocky_hill, soil, stone

R = math.radians
CAST = ["hirkani", "gatekeeper"]                             # built by cast_india.py before the render
WEIGHTS = [1.6, 2, 2.4, 1.8, 2, 1.6, 1.8, 2.6, 2]            # rough seconds per frame of each shot, relative
NIGHT = ((0.10, 0.15, 0.30), (0.03, 0.05, 0.12))             # far haze, near hills


# ---------------------------------------------------------------- places
def night(f0, f1, cam, seed=1, moon=(-34, 210, 92), exposure=0.9, stars=170):
    """Moonlit sky with stars, thin clouds and dark hills. Call after the camera."""
    K.sky(hexc("#0b1536"), hexc("#33457a"), 1.0, ground=hexc("#1c2440"))
    K.sun((50, 0, -35), 1.9, (0.62, 0.74, 1.0))
    bpy.context.scene.view_settings.exposure = exposure
    D.begin(f0, f1)
    K.sphere(moon, 9, K.mat((0.95, 0.95, 1.0), emit=(0.92, 0.94, 1.0), strength=5, name="moon"))
    D.stars(seed, stars)
    D.clouds(seed + 3, 5, cam=cam, y=(230, 330), el=(12, 38), color=(0.32, 0.38, 0.58), strength=0.7)
    D._layer_hills(seed, D._views(cam), *NIGHT, (240, 170, 120), ((34, 52), (24, 38), (14, 26)))


def lamp_light(x, y, z, energy=90):
    L = K.point((x, y, z), energy, (1.0, 0.62, 0.28), 0.4)
    K.flicker(L.data, "energy", energy, energy * 0.22, scale=4)


def night_yard(cam, seed, avoid, area=(-14, 14, 2, 15)):
    """The fort yard after dark: lamps, stores, fireflies."""
    kw = dict(cam=cam, avoid=avoid)
    D.scatter("crate", 5, area, seed, 0, scale=(0.8, 1.1), min_gap=2.5, keep=0.4, **kw)
    D.scatter("barrel", 5, area, seed + 1, 0, scale=(0.8, 1.0), min_gap=2.5, keep=0.4, **kw)
    D.scatter("sack", 6, area, seed + 2, 0, scale=(0.8, 1.1), min_gap=2, keep=0.35, **kw)
    D.scatter("lamp_post", 3, area, seed + 3, 0, scale=(0.9, 1.1), min_gap=6, keep=0.5, **kw)
    D.scatter("diya", 14, area, seed + 4, 0, scale=(1.2, 1.7), min_gap=1.2, keep=0.3, **kw)
    D.scatter("grass", 22, area, seed + 5, 0, scale=(0.4, 0.8), sway_deg=4, keep=0.3, **kw)
    D.motes("firefly", seed, (-9, 9, 0, 10, 0.6, 5), 20, 0.04)
    D.motes("ember", seed + 1, (-6, 6, 0, 6, 0.3, 1.5), 12, 0.035, 4.0, 1.0)


def gate(y, shut=None, f0=1, f1=240, color="#94795c"):
    """The great fort gate between two towers; its doors swing shut between the frames in `shut` (None = already shut)."""
    K.fort_wall(-32, -4.4, y, h=5.6, color="#8a7055")
    K.fort_wall(4.4, 32, y, h=5.6, color="#8a7055")
    for x in (-4.6, 4.6):
        K.tower((x, y), 1.9, 8.4, color=color)
        K.flag((x, y, 8.4), "#e8862a", h=3.6, f0=f0, f1=f1)
    m = K.mat(hexc(color), 0.9)
    K.cube((0, y + 0.2, 7.0), (7.6, 1.6, 1.9), m, bevel=0.05)
    for x in (-2.4, -0.8, 0.8, 2.4):
        K.cube((x, y + 0.2, 8.3), (0.9, 1.6, 0.8), m, bevel=0.03)
    wood, iron = K.mat(hexc("#5b371d"), 0.7, name="gate_wood"), K.mat(hexc("#2e2e33"), 0.45, 0.8, name="gate_iron")
    for s in (-1, 1):
        parts = [K.cube((-s * 1.42, 0, 3.0), (2.8, 0.22, 6.0), wood, bevel=0.02)]
        parts += [K.cube((-s * 1.42, -0.14, z), (2.8, 0.08, 0.26), iron) for z in (0.7, 2.2, 3.7, 5.2)]
        parts += [K.cone((-s * (0.35 + 0.7 * i), -0.26, z), 0.10, 0.26, iron, rot=(R(90), 0, 0), verts=8)
                  for i in range(4) for z in (1.45, 2.95, 4.45)]
        door = join(parts, f"door{s}")
        bpy.context.scene.cursor.location = (0, 0, 0)
        bpy.ops.object.origin_set(type="ORIGIN_CURSOR")
        door.location = (s * 2.84, y - 0.3, 0)
        if shut:
            tilt(door, shut[0], 0, 0, s * 82)
            tilt(door, shut[1], 0, 0, 0)


def village_below(z, y, n=9, seed=3, x=(-26, 40)):
    """Hirkani's village far down in the valley: small huts with lit windows."""
    rnd = random.Random(seed)
    K.plane((0, 200, z), 700, stone("valley", "#2f4030", "#1b271f", 0.12))
    for k in range(n):
        px = x[0] + (x[1] - x[0]) * (k + rnd.random() * 0.7) / n
        py = y + rnd.uniform(-9, 9)
        K.house((px, py, z), 4.4, 4.0, 3.4, wall="#8a6a4c", rot=R(rnd.uniform(-20, 20)), lit=True)
        K.point((px, py - 5, z + 2.5), 500, (1.0, 0.6, 0.28), 0.5)


def cliff_top(edge_x=1.7, edge_y=3.0, z=-22.0):
    """The rock Hirkani stands on: it drops away to her left side and behind her."""
    g = stone("cliff", "#7d6a5b", "#4b3f39", 0.5)
    K.cube((edge_x - 25, edge_y - 20, z / 2), (50, 40, -z), g, bevel=0.5)
    rnd = random.Random(5)
    for k in range(11):
        t = k / 10
        boulder(k, (edge_x - 0.2 + rnd.uniform(-0.2, 0.3), edge_y - 0.4 - 13 * t, -0.5), rnd.uniform(0.6, 1.0), k * 50)
        boulder(k + 1, (edge_x - 1.4 - 13 * t, edge_y - 0.2 + rnd.uniform(-0.2, 0.3), -0.55), rnd.uniform(0.6, 1.0), k * 70)


def cradle(loc, f0, f1):
    """A hanging cloth cradle on a bamboo frame, the baby asleep under a blanket. Its rim is ~1.75 m up."""
    x, y = loc
    bam = K.mat(hexc("#a9824a"), 0.7, name="bamboo")
    for s in (-1, 1):
        for d in (-0.55, 0.55):
            K.cyl((x + s * 1.25, y + d * 0.5, 1.75), 0.045, 3.6, bam, rot=(R(d * 16), 0, 0), verts=10)
    K.cyl((x, y, 3.42), 0.055, 3.0, bam, rot=(0, R(90), 0), verts=10)
    cloth, white = K.mat(hexc("#b3392c"), 0.9, name="cradle_cloth"), K.mat(hexc("#efe3cc"), 0.95, name="blanket")
    rope = K.mat(hexc("#c9ad78"), 0.9, name="rope")
    parts = [K.sphere((0, 0, -1.95), 0.62, cloth, (1.0, 0.52, 0.5)), K.torus((0, 0, -1.80), 0.60, 0.035, rope)]
    parts[1].scale = (1.0, 0.54, 1.0)
    parts += [K.sphere((0.10, 0, -1.72), 0.40, white, (1.05, 0.62, 0.44)),
              K.sphere((-0.36, 0, -1.66), 0.155, K.mat(hexc("#8a5a3c"), 0.7, name="baby_skin")),
              K.sphere((-0.40, 0.02, -1.635), 0.158, K.mat(hexc("#1a120e"), 0.8, name="baby_hair"), (1, 1, 0.98))]
    for s in (-1, 1):
        for d in (-1, 1):
            r = K.cyl((s * 0.42, d * 0.12, -0.92), 0.018, 1.86, rope, verts=6)
            r.rotation_euler = (R(d * 7), R(-s * 10), 0)
    o = join(parts + [ob for ob in bpy.context.scene.objects if ob.type == "MESH" and ob.data.materials
                      and ob.data.materials[0] == rope and ob not in parts], "cradle")
    bpy.context.scene.cursor.location = (0, 0, 0)
    bpy.ops.object.origin_set(type="ORIGIN_CURSOR")
    o.location = (x, y, 3.42)
    for f in list(range(f0, f1, 8)) + [f1]:
        tilt(o, f, 4 * math.sin((f - f0) / 60 * 2 * math.pi), 0, 0)
    return o


def spear(length=4.0, grip=0.38):
    wood, iron = K.mat(hexc("#5a3a20"), 0.6, name="spear_wood"), K.mat(hexc("#b9bec6"), 0.3, 0.9, name="spear_iron")
    lo, hi = -length * grip, length * (1 - grip)
    return join([K.cyl((0, 0, (lo + hi) / 2), 0.035, length, wood, verts=12), K.cone((0, 0, hi + 0.2), 0.10, 0.5, iron, verts=4),
                 K.sphere((0, 0, hi - 0.06), 0.07, K.mat(hexc("#c8641e"), 0.9, name="tassel"), (1, 1, 1.5))], "spear")


# ---------------------------------------------------------------- poses
def fold_hands(a, f, z=1.24, y=-0.27):
    """Palms together in front of the chest."""
    for side, s in (("L", 1), ("R", -1)):
        turn = Matrix.Rotation(R(-72), 3, "X") @ Matrix.Rotation(R(-90 * s), 3, "Z") @ Matrix.Rotation(R(-90), 3, "X")
        a.hand(f, side, (s * 0.030, y, z), turn)
        a.curl(f, side, 4, 4)


def guard_pose(a, pole, f, side="R"):
    a.grip(f, side, (-0.36 if side == "R" else 0.36, -0.20, 1.02))
    a.arm_down(f, "L" if side == "R" else "R")
    tilt(pole, f, 0, 0, 0)


def climb(a, f0, f1, x, y, z0, z1, period=44):
    """Climb down a rock face in front of her: hands and feet take turns, the body sinks from z0 to z1."""
    steps = list(range(f0, f1, 4)) + [f1]
    for f in steps:
        p = 2 * math.pi * (f - f0) / period
        t = (f - f0) / max(1, f1 - f0)
        a.place(f, (x + 0.05 * math.sin(p), y, z0 + (z1 - z0) * t))
        for side, s, off in (("L", 1, 0.0), ("R", -1, math.pi)):
            q = math.sin(p + off)
            turn = Matrix.Rotation(R(-78), 3, "X") @ Matrix.Rotation(R(-90 * s), 3, "Z")
            a.hand(f, side, (s * 0.25, -0.33 + 0.03 * max(0.0, math.cos(p + off)), 1.55 + 0.13 * q), turn)
            m = a.rest[a.n["foot"] + side].copy()
            m.translation.z += 0.13 + 0.11 * math.sin(p + off + math.pi)
            m.translation.y -= 0.07
            a._set(a.n["foot"] + side, m, f, rot=False)
    for side in "LR":
        a.curl(f0, side, 34, 12)


# ---------------------------------------------------------------- shots
def cliff_scene(f0, f1, cam, seed):
    night(f0, f1, cam, seed, moon=(26, 210, 78))
    cliff_top()
    village_below(-20, 84)
    kw = dict(cam=cam, avoid=((0, 0, 1.6),))
    D.scatter("grass", 26, (-9, 1.2, -3, 2.6), seed, 0, scale=(0.35, 0.7), sway_deg=6, keep=0.2, **kw)
    D.scatter("bush", 4, (-9, -2.5, 0, 2.6), seed + 1, 0, scale=(0.7, 1.0), keep=0.2, **kw)
    D.motes("firefly", seed, (-7, 7, 0, 12, 0.4, 5), 22, 0.04)
    K.area((-4, -7, 6), 520, 5, (0.72, 0.82, 1.0), (50, 0, -30))
    K.area((5, 6, 5), 420, 4, (0.6, 0.75, 1.0), (-60, 0, 140))


def s0(f0, n):   # "A dark night... a sheer rock... and her child alone in the village below."
    f1 = f0 + n - 1
    cam = K.camera([(f0, (-2.6, -10.2, 4.4), (0.5, 1, 1.9)), (f1, (-1.2, -7.4, 3.9), (0.5, 1, 2.0))], 30)
    cliff_scene(f0, f1, cam, 4)
    h = Actor("hirkani", (0.1, 0.4), 42)
    h.arms_down(f0)
    h.idle(f0, f1, 1, lean=4, look=20, nod=8)
    h.blink(f0, f1)


def s1(f0, n):   # "17th century. Raigad, capital of Chhatrapati Shivaji Maharaj. At sunset its gates were shut."
    f1 = f0 + n - 1
    light_sunset()
    soil()
    cam = K.camera([(f0, (-6, -17, 7.0), (0, 14, 7.5)), (f1, (0.5, -8.5, 3.4), (0, 14, 5.6))], 27)
    fort_back(24, 7, f0, f1)
    gate(12, (f0 + int(n * 0.45), f0 + int(n * 0.9)), f0, f1)
    for x, y, i, s in ((-10, 4, 0, 2.4), (10.5, 5, 1, 2.8), (5.6, 0, 2, 1.0), (-5.2, -1, 1, 0.8)):
        boulder(i, (x, y, s * 0.35), (s * 1.2, s, s), i * 70)
    dress("fort", f0, f1, cam, 9, ((0, 3, 3.5), (0, 12, 5)), SUNSET, fstop=6)
    for x in (-3.0, 3.0):
        K.torch((x, 9.4, 0), 2.4)
        g = Actor("gatekeeper", (x * 1.25, 8.6), 0)
        pole = spear()
        g.hold(pole)
        guard_pose(g, pole, f0)
        g.idle(f0, f1, x)


def s2(f0, n):   # "Hirkani came to the fort to sell milk. One day she was late... and the sun went down."
    f1 = f0 + n - 1
    light_sunset()
    soil("#a98457", "#7c5d3c")
    cam = K.camera([(f0, (-2.0, -10.2, 2.0), (-1.2, 0, 2.2)), (f1, (1.5, -7.2, 2.0), (0.9, 0, 2.35))], 31)
    fort_back(25, 6, f0, f1)
    dress("fort", f0, f1, cam, 12, ((0, 0, 3.6),), SUNSET)
    D.crowd(6, 9, (-11, 11, 7, 16), [(0, 0, 4)])
    for x, y, r in ((-4.4, 2.8, 0.5), (-5.3, 3.3, 0.42), (-3.7, 3.7, 0.38), (4.2, 3.0, 0.46), (5.0, 3.6, 0.4)):
        pot((x, y, r * 0.8), r)
    h = Actor("hirkani", (-3, 0), 0)
    ring = K.torus((0, -0.01, 1.655), 0.062, 0.02, K.mat(hexc("#b3241c"), 0.9, name="headring"))
    h.wear(join([pot((0, -0.01, 1.775), 0.125), ring], "headpot"))
    stop = f0 + int(n * 0.6)
    h.arms_down(f0)
    h.walk(f0, stop, (-3.4, 0.4), (0.8, -0.3), period=26)
    h.place(stop, None, 84)
    h.place(stop + 14, None, 30)
    h.idle(f0, stop, 0)
    h.idle(stop + 1, f1, 0, look=-22, nod=-6, step=10)
    h.blink(f0, f1)


def s3(f0, n):   # Hirkani: "Open the gate! My little child is alone at home!"
    f1 = f0 + n - 1
    cam = K.camera([(f0, (0.9, -5.8, 2.55), (0, 0, 2.4)), (f1, (0.6, -4.5, 2.6), (0, 0, 2.45))], 42)
    night(f0, f1, cam, 6)
    soil("#6b5a4a", "#43372e")
    fort_back(24, 6, f0, f1)
    K.house((-8, 13, 0), 5, 4.2, 4.0, wall="#9a7350", rot=R(12), lit=True)
    K.house((8.5, 15, 0), 5, 4.2, 4.0, wall="#8f6a4a", rot=R(-10), lit=True)
    night_yard(cam, 14, ((0, 0, 2.6),))
    K.torch((-2.5, 2.6, 0), 2.3)
    K.torch((2.9, 3.4, 0), 2.3)
    K.area((-3, -5, 4), 420, 3, (1.0, 0.74, 0.48), (55, 0, -30))
    D.dof(cam, fstop=2.6)
    D.vignette(cam, 0.5)
    h = Actor("hirkani", (0, 0), 10)
    fold_hands(h, f0)
    fold_hands(h, f0 + n // 2, 1.28, -0.31)
    fold_hands(h, f1, 1.25, -0.28)
    h.idle(f0, f1, 2, lean=5, look=6, nod=-3)
    h.talk(f0 + 4, f1 - 6, 0.75)
    h.blink(f0, f1, 3)


def s4(f0, n):   # Gatekeeper: "Forgive me, sister... this gate will not open before morning."
    f1 = f0 + n - 1
    cam = K.camera([(f0, (0.4, -8.8, 2.2), (0, 0, 2.3)), (f1, (0.1, -7.4, 2.3), (-0.1, 0, 2.4))], 32)
    night(f0, f1, cam, 8)
    soil("#6b5a4a", "#43372e")
    gate(7, None, f0, f1)
    night_yard(cam, 24, ((0, 0, 3.0), (0, 7, 3.5)), (-12, 12, 1, 5))
    for x in (-3.3, 3.3):
        K.torch((x, 4.6, 0), 2.6)
    K.area((-4, -6, 5), 560, 4, (1.0, 0.76, 0.5), (52, 0, -32))
    D.dof(cam, fstop=4)
    D.vignette(cam, 0.5)
    g = Actor("gatekeeper", (-1.3, 0.4), 34)
    pole = spear()
    g.hold(pole)
    guard_pose(g, pole, f0)
    g.idle(f0, f1, 1, look=8, nod=4)
    g.talk(f0 + 3, f1 - 4, 0.65)
    k = f0 + int(n * 0.4)                                     # an open hand: "I cannot"
    g.arm_down(k, "L")
    g.hand(k + 12, "L", (0.30, -0.36, 1.12), Matrix.Rotation(R(-60), 3, "Z"))
    g.curl(k + 12, "L", 12)
    h = Actor("hirkani", (1.45, 0), -48)
    fold_hands(h, f0)
    h.idle(f0, f1, 3, lean=4, nod=2)
    h.blink(f0, f1, 4)


def s5(f0, n):   # "She came to the edge no one could climb down. Below was only darkness... and she began to go down."
    f1 = f0 + n - 1
    cam = K.camera([(f0, (6.0, -7.4, 7.6), (0.2, 0.6, 6.7)), (f1, (6.6, -7.0, 4.4), (0.2, 0.6, 4.2))], 32)
    night(f0, f1, cam, 5, moon=(-120, 230, 120))
    g = stone("cliff", "#7d6a5b", "#4b3f39", 0.5)
    K.cube((-4, 13.2, -4), (26, 24, 27), g, bevel=0.6)                # the face is at y = 1.2, its top at z = 9.5
    rnd = random.Random(7)
    for k in range(34):                                               # broken rock on the face, a clean lane where she climbs
        x = rnd.uniform(-10, 8.5)
        if abs(x) < 1.7:
            continue
        s = rnd.uniform(0.6, 1.6)
        boulder(k, (x, 1.5, rnd.uniform(-5, 9)), (s * 1.2, s * 0.7, s), k * 47)
    for k in range(12):                                               # small holds in the lane
        boulder(k, (rnd.uniform(-1.2, 1.2), 1.2, -1.5 + k * 0.95), (0.34, 0.16, 0.2), k * 31)
    K.fort_wall(-16, 9, 6, h=3.6, color="#6f5c48", z=9.5)
    village_below(-24, 70, 8, 6, (8, 60))
    for k in range(9):                                                # thorny bushes growing out of the rock
        x = rnd.choice((-1, 1)) * rnd.uniform(1.8, 5.5)
        D._put(D.proto("bush"), (x, 0.9, rnd.uniform(0, 8.6)), (R(50), 0, k), rnd.uniform(0.4, 0.7))
    D.motes("firefly", 5, (-6, 8, -4, 4, 0, 9), 16, 0.04)
    K.area((7, -7, 9), 900, 5, (0.72, 0.82, 1.0), (52, 0, 44))
    K.area((-6, -4, 7), 300, 4, (0.6, 0.72, 1.0), (60, 0, -55))
    D.vignette(cam, 0.55)
    h = Actor("hirkani", (0, 0.35), 180, z=5.2)
    climb(h, f0, f1, 0, 0.35, 5.2, 2.6)
    h.idle(f0, f1, 2, lean=2, look=-38, nod=16)
    h.blink(f0, f1)


def s6(f0, n):   # "Thorns pricked, hands were scraped, but she did not stop. At last she reached her child."
    f1 = f0 + n - 1
    cam = K.camera([(f0, (-1.6, -9.6, 2.3), (0, 0, 2.0)), (f1, (0.2, -6.6, 2.4), (0.2, 0, 2.05))], 32)
    night(f0, f1, cam, 9, moon=(-30, 210, 88))
    soil("#6f5a44", "#46382c")
    K.house((0.8, 6.6, 0), 7.6, 4.6, 4.4, wall="#a97c54", rot=R(4), lit=True)
    K.house((-10, 13, 0), 5, 4.2, 4.0, wall="#8f6a4a", rot=R(16), lit=True)
    K.house((11, 15, 0), 5, 4.2, 4.0, wall="#8f6a4a", rot=R(-14), lit=True)
    rocky_hill(3, 16, 60, 40, 34)
    night_yard(cam, 34, ((0, 0, 2.8), (0.8, 6.6, 4.6)))
    kw = dict(cam=cam, avoid=((0, 0, 4), (0.8, 6.6, 5)))
    D.scatter("palm", 4, (-18, 18, 8, 24), 3, 0, scale=(0.5, 0.75), sway_deg=2.5, min_gap=6, keep=0.4, **kw)
    for x, y, r in ((-3.4, 2.9, 0.44), (-4.1, 3.3, 0.36)):
        pot((x, y, r * 0.8), r, clay=True)
    for x, y in ((2.5, 0.9), (-2.3, 1.4)):
        D._put(D.proto("diya"), (x, y, 0), (0, 0, 0), 2.0)
        lamp_light(x, y - 0.3, 0.9)
    K.area((3, -5, 4), 480, 3, (1.0, 0.74, 0.48), (55, 0, 30))
    D.dof(cam, fstop=4)
    D.vignette(cam, 0.5)
    cradle((1.05, 0.0), f0, f1)
    h = Actor("hirkani", (-4, 1.2), 60)
    stop = f0 + int(n * 0.5)
    h.arms_down(f0)
    h.walk(f0, stop, (-4.2, 1.2), (-0.35, 0.1), period=22)
    h.place(stop + 8, None, 74)
    k = min(f1 - 6, stop + 20)
    for f in (k, f1):                                          # both hands on the edge of the cradle
        for side, s in (("L", 1), ("R", -1)):
            h.hand(f, side, (s * 0.13, -0.40, 1.03), Matrix.Rotation(R(-90 * s), 3, "Z"))
            h.curl(f, side, 26, 10)
    h.idle(f0, stop, 1)
    h.idle(stop + 10, f1, 1, lean=10, nod=16)
    h.blink(f0, f1)


def s7(f0, n):   # "They say Shivaji Maharaj honoured Hirkani... and had a bastion built on that very rock."
    f1 = f0 + n - 1
    light_day()
    soil()
    cam = K.camera([(f0, (-1.4, -7.4, 2.3), (0, 0, 2.3)), (f1, (0.8, -11.0, 3.4), (0, 2, 3.4))], 31)
    fort_back(25, 7, f0, f1)
    dress("fort", f0, f1, cam, 27, ((0, 0, 5),), DAY)
    D.crowd(8, 14, (-11, 11, 6, 15), [(0, 3, 3.5)])
    carpet = K.mat(hexc("#9c2320"), 0.95, name="carpet")
    K.cube((0, 1.5, 0.02), (3.0, 11, 0.04), carpet)
    for x in (-1.6, 1.6):
        K.cube((x, 1.5, 0.03), (0.2, 11, 0.05), K.mat(hexc("#d9a441"), 0.7, name="carpet_edge"))
    for x, y in ((-2.7, 1.4), (2.7, 1.4), (-3.0, 4.6), (3.0, 4.6)):
        g = Actor("gatekeeper", (x, y), -x * 7)
        pole = spear()
        g.hold(pole, "R" if x < 0 else "L")
        guard_pose(g, pole, f0, "R" if x < 0 else "L")
        g.idle(f0, f1, x + y)
    h = Actor("hirkani", (0, 0), 4)
    fold_hands(h, f0)
    h.wear(join(garland((0, -0.19, 1.07), 0.13, 30, 0.022), "garland"), "DEF-Spine3")
    h.idle(f0, f1, 1, lean=2, nod=5)
    h.blink(f0, f1)
    rnd = random.Random(3)                                     # marigold petals thrown over her
    cols = [K.mat(hexc(c), 0.9, name=f"petal{i}") for i, c in enumerate(("#f08a12", "#f7b91c", "#d8402a"))]
    for k in range(60):
        o = K.sphere((0, 0, 0), 0.045, cols[k % 3], (1, 1, 0.3), seg=8)
        x, y, t = rnd.uniform(-3.2, 3.2), rnd.uniform(-1.5, 4), rnd.uniform(-0.6, 0.8)
        a = f0 + int(t * n)
        o.location = (x, y, 7.5)
        o.keyframe_insert("location", frame=a)
        o.location = (x + rnd.uniform(-0.6, 0.6), y, 0.06)
        o.keyframe_insert("location", frame=a + rnd.randint(55, 85))


def s8(f0, n):   # "This is a folk tale... but Hirkani Buruj still stands on Raigad. ... follow!"
    f1 = f0 + n - 1
    light_sunset()
    cam = K.camera([(f0, (15, -34, 5), (0, 2, 11.5)), (f1, (-9, -30, 10), (0, 2, 12.0))], 30)
    soil("#5f6b3c", "#3e4a2b")
    g = stone("cliff", "#8a7462", "#57493f", 0.35)
    K.cube((0, 14, 3.0), (30, 26, 12), g, bevel=0.8)
    rnd = random.Random(11)
    for k in range(44):                                               # the cliff under the bastion
        a = rnd.uniform(-1, 1)
        s = rnd.uniform(1.4, 3.2)
        boulder(k, (a * 15, 1.6 + 2.5 * abs(a), rnd.uniform(0, 8.0)), (s * 1.1, s * 0.8, s), k * 47)
    K.tower((0, 5, 0), 4.6, 14.5, color="#8a7055")
    for z in (10.2, 12.4):
        K.torus((0, 5, z), 4.62, 0.16, K.mat(hexc("#75604a"), 0.9))
    K.flag((0, 5, 14.5), "#e8862a", h=5.5, f0=f0, f1=f1)
    K.fort_wall(-26, -4, 9, h=3.0, color="#93795c", z=9)
    K.fort_wall(4, 26, 9, h=3.0, color="#93795c", z=9)
    dress("village", f0, f1, cam, 31, ((0, 6, 17), (0, -12, 6)), SUNSET, fstop=8, leaves=True)
    D.crowd(5, 12, (-9, 9, -14, -7), [])
    D.bird_flock(6, (-22, 22, 20), (24, 26, 24), n=7, size=1.0)


def cover(f0, n):   # the thumbnail: she stands at the edge of the rock, the moon and the far village behind her
    cam = K.camera([(f0, (-0.5, -5.2, 2.6), (0.15, 0.4, 2.55))], 32)
    cliff_scene(f0, f0 + 1, cam, 4)
    K.sphere((46, 205, 62), 15, K.mat((0.95, 0.95, 1.0), emit=(0.92, 0.94, 1.0), strength=5, name="moon"))
    K.area((-3, -4, 3.5), 300, 2, (1.0, 0.86, 0.7), (60, 0, -35))
    h = Actor("hirkani", (-0.1, 0.4), 16)
    h.arm_down(f0, "L", out=0.05)
    h.hand(f0, "R", (-0.05, -0.20, 1.16), Matrix.Rotation(R(-50), 3, "X") @ Matrix.Rotation(R(50), 3, "Z"))
    h.curl(f0, "R", 14)
    h.angry(f0, 0.45)
    h.rot("chest", f0, 4)
    h.rot("head", f0, 4, -6)


COVER = cover
SHOTS = [s0, s1, s2, s3, s4, s5, s6, s7, s8]
