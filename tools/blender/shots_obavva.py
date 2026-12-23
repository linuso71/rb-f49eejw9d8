"""Onake Obavva of Chitradurga (Gumnaam Kahaniyan) in 3D: one function per scene of scripts/gumnaam/onake-obavva.json.
Each shot gets (f0, n): its first global frame and its length in frames. +y is away from the camera, people are ~3 m tall.
Every scene is dressed with dressing.py; people come from cast_india.py (CAST) through actors.py."""
import math
import random

import bpy
import dressing as D
import kit as K
from actors import Actor, join, pestle, pot, shield, tilt
from kit import hexc
from mathutils import Matrix, Vector, noise

R = math.radians
CAST = ["obavva", "guard", "soldier"]                        # built by cast_india.py before the render
WEIGHTS = [2.5, 1, 2, 2, 1.6, 2.5, 2, 1.2, 2]                # rough seconds per frame of each shot, relative

SUNSET = dict(horizon=(1.0, 0.62, 0.34), sky_top=(0.30, 0.34, 0.62))
DAY = dict(horizon=(0.86, 0.86, 0.80), sky_top=(0.22, 0.46, 0.82))


# ---------------------------------------------------------------- the place: granite hills of Chitradurga
def stone(name="granite", a="#8d7763", b="#5d4c40", scale=1.3):
    m = bpy.data.materials.get(name)
    if m:
        return m
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    bs = nt.nodes["Principled BSDF"]
    bs.inputs["Roughness"].default_value = 0.92
    tc, nz, rp = (nt.nodes.new(t) for t in ("ShaderNodeTexCoord", "ShaderNodeTexNoise", "ShaderNodeValToRGB"))
    nz.inputs["Scale"].default_value, nz.inputs["Detail"].default_value = scale, 6
    rp.color_ramp.elements[0].position, rp.color_ramp.elements[1].position = 0.35, 0.68
    rp.color_ramp.elements[0].color, rp.color_ramp.elements[1].color = (*hexc(b), 1), (*hexc(a), 1)
    nt.links.new(tc.outputs["Object"], nz.inputs["Vector"])
    nt.links.new(nz.outputs[0], rp.inputs[0])
    nt.links.new(rp.outputs[0], bs.inputs["Base Color"])
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.35
    nt.links.new(nz.outputs[0], bump.inputs["Height"])
    nt.links.new(bump.outputs[0], bs.inputs["Normal"])
    return m


def rock_mesh(i):
    """A big rounded granite boulder, radius about 1 (four shapes)."""
    name = f"boulder{i % 4}"
    me = bpy.data.meshes.get(name)
    if me:
        return me
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=4, radius=1)
    o = bpy.context.object
    off = Vector((7.3 * (i % 4), 3.1, 1.7))
    for v in o.data.vertices:
        v.co *= 1 + 0.30 * noise.noise(v.co * 0.9 + off) + 0.09 * noise.noise(v.co * 2.6 + off)
    o.data.materials.append(stone())
    bpy.ops.object.shade_smooth()
    me = o.data
    me.name = name
    bpy.data.objects.remove(o, do_unlink=True)
    return me


def boulder(i, loc, size, turn=0.0):
    return D._put(rock_mesh(i), loc, (0, 0, R(turn)), size)


def rocky_hill(seed, x, y, w, h, n=16):
    """A pile of boulders: large at the bottom, smaller on top."""
    rnd = random.Random(seed)
    for k in range(n):
        t = k / n
        s = (1 - 0.6 * t) * w * 0.26
        boulder(k + seed, (x + rnd.uniform(-w, w) * 0.5 * (1 - t), y + rnd.uniform(-1, 1) * w * 0.15, h * t),
                (s * rnd.uniform(0.9, 1.4), s, s * rnd.uniform(0.7, 1.0)), rnd.uniform(0, 360))


def passage(x, y, gap=1.7, turn=0.0, h=1.0):
    """The narrow opening between two rocks that later carried her name."""
    c, s = math.cos(R(turn)), math.sin(R(turn))
    def at(dx, dy, z):
        return (x + dx * c - dy * s, y + dx * s + dy * c, z)
    r = 2.7
    boulder(0, at(-(gap / 2 + r * 0.98), 0, 2.0 * h), (r, 2.6, 3.7 * h), turn + 12)
    boulder(1, at(gap / 2 + r * 0.98, 0.2, 1.9 * h), (r, 2.6, 3.5 * h), turn + 140)
    boulder(2, at(0.2, 0.5, 5.4 * h), (3.3, 2.3, 1.35 * h), turn + 70)
    boulder(3, at(-4.6, 1.0, 0.7), (2.6, 2.2, 2.2), turn + 200)
    boulder(1, at(4.9, 0.8, 0.6), (2.4, 2.2, 2.0), turn + 20)


def soil(color="#9b7650", dark="#6f5237"):
    K.plane((0, 60, 0), 420, stone("soil", color, dark, 0.35))


def fort_back(y=24, h=5.5, f0=1, f1=240):
    """Two rings of fort wall with towers and flags climbing the hill behind the scene."""
    K.fort_wall(-40, 40, y, h=h, color="#93795c")
    for x in (-22, -8, 9, 23):
        K.tower((x, y), 2.4, h + 2.2, color="#8a7055")
    K.fort_wall(-40, 40, y + 15, h=h + 5.5, color="#a0866a")
    for x in (-14, 1, 16):
        K.tower((x, y + 15), 2.6, h + 8, color="#977d60")
        K.flag((x, y + 15, h + 8), "#e8862a", h=4, f0=f0, f1=f1)
    rocky_hill(3, -24, y + 30, 26, 17)
    rocky_hill(8, 20, y + 32, 30, 22)


def light_sunset():
    K.sky(hexc("#3c4a8c"), hexc("#ffb070"), 0.85, ground=hexc("#8a5a3c"))
    K.sun((58, 0, 38), 4.6, (1.0, 0.72, 0.45))
    K.area((-5, -9, 7), 900, 8, (1.0, 0.86, 0.72), (52, 0, -28))
    K.area((6, 9, 6), 700, 5, (1.0, 0.55, 0.3), (-60, 0, 150))          # warm edge from behind


def light_day():
    K.sky(hexc("#3f7fd0"), hexc("#dfe6e6"), 0.9, ground=hexc("#8a7458"))
    K.sun((46, 0, 32), 4.6, (1.0, 0.94, 0.84))
    K.area((-5, -9, 7), 700, 8, (1.0, 0.95, 0.88), (52, 0, -28))


def dress(kind, f0, f1, cam, seed, avoid, light, fstop=3.2, **kw):
    """Scene filler presets with this story's sky."""
    if kind == "fort":
        D.fill_fort_courtyard(seed=seed, cam=cam, f0=f0, f1=f1, wall_y=21, ground=(-24, 24, 1.5, 19), z=0.0, back_y=110,
                              avoid=avoid, fstop=fstop, **{**light, **kw})
    else:
        D.fill_village(seed=seed, cam=cam, f0=f0, f1=f1, area=(-34, 34, 4, 46), z=0.0, back_y=120, avoid=avoid, fstop=fstop,
                       **{**light, **kw})


def staff_pose(a, stick, f, side="R", lean=0.0):
    """Standing guard: the pestle upright beside her, the other arm down."""
    x = -0.30 if side == "R" else 0.30
    a.grip(f, side, (x, -0.22, 1.0))
    a.arm_down(f, "L" if side == "R" else "R")
    tilt(stick, f, 0, lean, 0)


# ---------------------------------------------------------------- shots
def s0(f0, n):   # "An ordinary woman... only a pestle in her hand... and Hyder Ali's soldiers in front of her!"
    f1 = f0 + n - 1
    light_sunset()
    soil()
    cam = K.camera([(f0, (4.2, -10.5, 1.5), (0.4, 0, 2.3)), (f1, (1.7, -7.2, 1.9), (0.1, 0, 2.35))], 31)
    fort_back(f0=f0, f1=f1)
    passage(5.4, 9.5, turn=-14)
    dress("fort", f0, f1, cam, 4, ((0, 0, 4.5), (5, 8, 5)), SUNSET)
    ob = Actor("obavva", (0, 0), 12)
    stick = pestle(2.7, 0.66)
    ob.hold(stick)
    staff_pose(ob, stick, f0)
    ob.angry(f0, 0.5)
    ob.idle(f0, f1, 1, look=-8)
    ob.blink(f0, f1)
    en = Actor("soldier", (5.0, 8.2), -28)
    en.arms_down(f0)
    en.walk(f0, f0 + int(n * 0.6), (5.6, 9.6), (3.5, 5.4))
    en.idle(f0, f1, 3)


def s1(f0, n):   # "18th century, Chitradurga fort of Karnataka, built on rocks..."
    f1 = f0 + n - 1
    light_day()
    soil()
    cam = K.camera([(f0, (-7, -16, 2.6), (1, 14, 5.5)), (f1, (3, -12, 9.0), (0, 24, 9.5))], 27)
    fort_back(20, 6, f0, f1)
    for x, y, i, s in ((-9, 5, 0, 2.6), (9.5, 6, 1, 3.2), (-13, 12, 2, 4.2), (14, 13, 3, 4.4), (5, 1, 2, 1.2), (-4.5, 0, 1, 0.9)):
        boulder(i, (x, y, s * 0.35), (s * 1.2, s, s), i * 70)
    K.fort_wall(-30, -3.5, 11, h=4.2, color="#8a7055")
    K.fort_wall(3.5, 30, 11, h=4.2, color="#8a7055")
    for x in (-3.6, 3.6):
        K.tower((x, 11), 1.9, 7.2, color="#94795c")
        K.flag((x, 11, 7.2), "#e8862a", h=3.6, f0=f0, f1=f1)
    K.cube((0, 11.4, 6.2), (6, 1.4, 1.6), K.mat(hexc("#94795c"), 0.9), bevel=0.05)
    dress("fort", f0, f1, cam, 9, ((0, 3, 3.5),), DAY, fstop=6)
    D.crowd(5, 12, (-9, 9, 3, 10), [(0, 0, 2.5)])


def s2(f0, n):   # "Then his soldiers found a narrow way between the rocks... one man at a time"
    f1 = f0 + n - 1
    light_sunset()
    soil()
    cam = K.camera([(f0, (-3.4, -9.4, 1.5), (0.2, 3, 2.4)), (f1, (-1.8, -7.0, 1.7), (0.0, 2, 2.4))], 30)
    passage(0, 4.6)
    for x, y, i, s in ((-9, 7, 2, 3.4), (9.5, 8, 0, 3.8), (-3.8, 0.6, 3, 0.8), (4.4, 1.0, 1, 1.0)):
        boulder(i, (x, y, s * 0.3), s, i * 80)
    rocky_hill(5, -13, 26, 22, 16)
    rocky_hill(6, 13, 28, 24, 19)
    K.fort_wall(-40, 40, 20, h=8, color="#93795c")
    dress("fort", f0, f1, cam, 6, ((0, 3, 4),), SUNSET, leaves=True)
    a = Actor("soldier", (0, 10), 0)
    a.arms_down(f0)
    a.walk(f0, f0 + int(n * 0.72), (0.1, 8.6), (-0.1, 1.4), period=26)
    a.idle(f0 + int(n * 0.72) + 1, f1, 2, look=12, step=10)
    K.torch((-3.0, 1.6, 0), 2.2)


def s3(f0, n):   # "Obavva, the guard's wife, was out to fetch water... then she heard voices behind the rock"
    f1 = f0 + n - 1
    light_day()
    soil("#a98457", "#7c5d3c")
    cam = K.camera([(f0, (-2.2, -10.2, 2.0), (-1.4, 0, 2.2)), (f1, (1.6, -7.4, 2.0), (1.0, 0, 2.35))], 31)
    K.house((-7.5, 7.5, 0), 5.2, 4.2, 4.2, wall="#c99a6a", rot=R(14))
    K.house((-13, 14, 0), 5.2, 4.2, 4.2, wall="#b98a5c", rot=R(-8))
    passage(7.6, 5.4, turn=-20)
    K.fort_wall(-40, 40, 34, h=9, color="#a0866a")
    rocky_hill(3, 12, 44, 30, 20)
    dress("village", f0, f1, cam, 12, ((0, 0, 4), (-7.5, 7.5, 5), (7, 5, 5)), DAY)
    for x, y, r in ((-4.6, 2.6, 0.5), (-5.5, 3.1, 0.42), (-3.9, 3.4, 0.38)):
        pot((x, y, r * 0.8), r, clay=True)
    ob = Actor("obavva", (-3, 0), 0)
    p = pot((0, -0.01, 1.775), 0.125)
    ring = K.torus((0, -0.01, 1.655), 0.062, 0.02, K.mat(hexc("#b3241c"), 0.9, name="headring"))
    ob.wear(join([p, ring], "headpot"))
    stop = f0 + int(n * 0.62)
    ob.arms_down(f0)
    ob.walk(f0, stop, (-3.4, 0.4), (0.8, -0.3), period=26)
    ob.place(stop, None, 84)
    ob.place(stop + 14, None, 38)
    ob.idle(f0, stop, 0)
    ob.idle(stop + 1, f1, 0, look=24, step=10)
    ob.blink(f0, f1)


def s4(f0, n):   # Obavva: "The enemy is coming in! No time to call anyone... I will stop them!"
    f1 = f0 + n - 1
    light_day()
    soil()
    cam = K.camera([(f0, (1.0, -5.6, 2.55), (0, 0, 2.45)), (f1, (0.7, -4.3, 2.6), (0, 0, 2.5))], 42)
    passage(3.8, 8.0, turn=-12)
    boulder(2, (-5.5, 6, 1.0), 3.0, 30)
    fort_back(26, 6, f0, f1)
    dress("fort", f0, f1, cam, 15, ((0, 0, 4), (4, 7, 4)), DAY, fstop=2.4, leaves=False)
    ob = Actor("obavva", (0, 0), 8)
    ob.arms_down(f0)
    ob.idle(f0, f1, 2, lean=4, look=6)
    ob.angry(f0, 0.9)
    ob.talk(f0 + 4, f1 - 6, 0.75)
    ob.blink(f0, f1, 3)
    k = f0 + n // 2                                         # makes a fist on "I will stop them"
    ob.arm_down(k, "R")
    ob.grip(k + 12, "R", (-0.17, -0.27, 1.20), 45)
    ob.grip(f1, "R", (-0.17, -0.28, 1.22), 45)


def s5(f0, n):   # "She picked up the onake and hid beside the way in. Whoever came in... fell right there."
    f1 = f0 + n - 1
    light_sunset()
    soil()
    cam = K.camera([(f0, (3.6, -10.0, 1.7), (-0.2, 1.5, 2.4)), (f1, (1.6, -8.6, 1.9), (-0.2, 1.5, 2.3))], 30)
    passage(0.9, 5.2)
    for x, y, i, s in ((-9, 7, 1, 3.2), (9.5, 8, 0, 3.8), (5.2, 1.0, 3, 0.9)):
        boulder(i, (x, y, s * 0.3), s, i * 80)
    fort_back(25, 7, f0, f1)
    dress("fort", f0, f1, cam, 18, ((0, 1.5, 5),), SUNSET)
    K.torch((4.4, 2.6, 0), 2.2)
    ob = Actor("obavva", (-2.1, 1.0), 62)
    stick = pestle(2.7, 0.36)
    ob.hold(stick)
    hit = f0 + int(n * 0.66)
    ob.angry(f0, 0.9)

    def raised(f, dz=0.0):
        ob.grip(f, "R", (-0.10, -0.16, 1.60 + dz), 60)
        ob.grip(f, "L", (0.10, -0.24, 1.46 + dz), 50)
        tilt(stick, f, -28, 14, 62)

    def low(f):
        ob.grip(f, "R", (-0.12, -0.36, 1.12), 10)
        ob.grip(f, "L", (0.10, -0.42, 1.04), 10)
        tilt(stick, f, 74, 0, 62)
    raised(f0)
    raised(hit - 8, 0.05)
    low(hit)
    low(hit + 8)
    raised(min(f1, hit + 34))
    ob.idle(f0, f1, 1, lean=5, look=-4)
    ob.blink(f0, f1, 2)
    en = Actor("soldier", (0.9, 9), 0)
    en.arms_down(f0)
    en.walk(f0, hit - 2, (0.9, 9.6), (0.6, 2.7), period=26, stop=6)
    en.place(hit, (0.6, 2.7), (0, 0, en.rig.rotation_euler.z * 57.2958))
    en.place(hit + 13, (0.9, 3.6, 0.32), (-86, 0, 0))       # drops back between the rocks
    K.smoke((0.8, 3.2, 0.3), hit + 8, hit + 40, 2, 0.5, (0.45, 0.36, 0.26))


def s6(f0, n):   # Husband: "Obavva! All this... you did it alone?"
    f1 = f0 + n - 1
    light_sunset()
    soil()
    cam = K.camera([(f0, (-0.2, -8.6, 2.1), (0.2, 0, 2.25)), (f1, (0.1, -7.2, 2.2), (0.2, 0, 2.35))], 33)
    passage(2.8, 7.0, turn=-8)
    fort_back(26, 6, f0, f1)
    dress("fort", f0, f1, cam, 21, ((0, 0, 4.5), (3, 6, 4)), SUNSET)
    shield((3.0, 2.4, 0.34), (68, 0, 30))
    shield((-2.6, 2.8, 0.1), (6, 0, 0))
    shield((1.0, 3.4, 0.1), (0, 5, 0), 0.5)
    ob = Actor("obavva", (1.5, 0.2), -34)
    stick = pestle(2.7, 0.66)
    ob.hold(stick, "L")
    staff_pose(ob, stick, f0, "L")
    ob.idle(f0, f1, 2, look=-6)
    ob.blink(f0, f1, 4)
    g = Actor("guard", (-1.4, 0), 40)
    g.arms_down(f0)
    g.idle(f0, f1, 1, lean=3, look=8)
    g.talk(f0 + 3, f1 - 4, 0.7)
    k = f0 + int(n * 0.35)
    g.arm_down(k, "R")
    g.hand(k + 12, "R", (-0.30, -0.36, 1.18), Matrix.Rotation(R(60), 3, "Z"))
    g.curl(k + 12, "R", 12)


def garland(center, r, n=26, size=0.085):
    out = []
    cols = [K.mat(hexc(c), 0.8, name=f"marigold{i}") for i, c in enumerate(("#f08a12", "#f7b91c"))]
    for k in range(n):
        a = 2 * math.pi * k / n
        out.append(K.sphere((center[0] + r * math.sin(a), center[1], center[2] - r * 1.25 * math.cos(a)), size, cols[k % 2], seg=10))
    return out


def s7(f0, n):   # "They say Obavva too passed away that day. The fort fell in 1779, but her name never lost."
    f1 = f0 + n - 1
    K.sky(hexc("#0a1230"), hexc("#2c3a66"), 1.0, ground=hexc("#1c2440"))
    K.sun((50, 0, -35), 1.5, (0.62, 0.72, 1.0))
    bpy.context.scene.view_settings.exposure = 0.8
    soil("#6b5a4a", "#43372e")
    cam = K.camera([(f0, (1.8, -5.4, 1.5), (0, 0.6, 1.5)), (f1, (-0.6, -9.6, 2.6), (0, 2, 2.7))], 30)
    passage(0, 4.4)
    for x, y, i, s in ((-8, 6, 2, 3.0), (8.5, 7, 1, 3.4)):
        boulder(i, (x, y, s * 0.3), s, i * 60)
    fort_back(26, 6, f0, f1)
    D.begin(f0, f1)
    K.sphere((-34, 210, 92), 7, K.mat((0.95, 0.95, 1.0), emit=(0.92, 0.94, 1.0), strength=5, name="moon"))
    D.stars(7, 170)
    D.clouds(4, 5, cam=cam, y=(170, 320), el=(14, 40), color=(0.32, 0.38, 0.58), strength=0.7)
    boulder(3, (0, 1.5, 0.1), (1.5, 1.0, 0.75), 20)
    stick = pestle(2.7, 0.5)
    stick.location, stick.rotation_euler = (0, 1.15, 1.75), (R(-9), R(4), 0)
    garland((0.06, 0.95, 2.05), 0.42)
    rnd = random.Random(2)
    for k in range(17):
        a = math.pi * (k / 16) + math.pi
        r = 2.0 if k % 2 else 2.7
        D._put(D.proto("diya"), (r * math.cos(a), 0.9 + r * 0.8 * math.sin(a), 0), (0, 0, k), rnd.uniform(1.5, 2.0))
    for x, y in ((-1.7, -0.5), (1.7, -0.5), (0, -1.0)):
        L = K.point((x, y, 0.7), 60, (1.0, 0.6, 0.25), 0.3)
        K.flicker(L.data, "energy", 60, 16, scale=4)
    for x in (-4.0, 4.0):
        K.torch((x, 1.8, 0), 2.2)
    kw = dict(cam=cam, avoid=((0, 0, 3.4),))
    D.scatter("grass", 26, (-14, 14, 1, 14), 3, 0, scale=(0.4, 0.8), sway_deg=4, keep=0.3, **kw)
    D.scatter("bush", 6, (-16, 16, 4, 16), 4, 0, scale=(0.8, 1.2), keep=0.4, **kw)
    D.motes("firefly", 5, (-9, 9, 0, 10, 0.6, 5), 26, 0.045)
    D.motes("ember", 6, (-5, 5, 0, 3, 0.3, 1.5), 12, 0.035, 4.0, 1.0)
    D.vignette(cam, 0.5)
    D.dof(cam, fstop=4)


def s8(f0, n):   # "Even today that place in Chitradurga is known by her name. ... follow!"
    f1 = f0 + n - 1
    light_day()
    soil()
    cam = K.camera([(f0, (4.6, -11.5, 1.7), (0, 0, 3.7)), (f0 + n // 2, (1.2, -10.2, 2.1), (0, 0, 3.6)),
                    (f1, (-2.6, -11.0, 2.6), (0, 0, 3.6))], 30)
    fort_back(25, 7, f0, f1)
    boulder(2, (-8.5, 7, 1), 3.2, 40)
    boulder(0, (9, 8, 1), 3.6, 90)
    base = stone("pedestal", "#b9a98f", "#93846c", 2.5)
    K.cube((0, 0, 0.25), (4.6, 4.6, 0.5), base, bevel=0.05)
    K.cube((0, 0, 0.95), (3.2, 3.2, 1.0), base, bevel=0.05)
    K.cube((0, 0, 1.53), (3.6, 3.6, 0.18), base, bevel=0.04)
    dress("fort", f0, f1, cam, 27, ((0, 0, 5),), DAY)
    D.crowd(6, 12, (-11, 11, 5, 15), [(0, 4, 3.5)])
    bronze = K.mat(hexc("#a8763a"), 0.38, 0.85, name="bronze")
    st = Actor("obavva", (0, 0), 6, z=1.62)
    stick = pestle(2.7, 0.36)
    st.hold(stick)
    st.grip(f0, "R", (-0.20, -0.12, 1.66), 60)
    st.grip(f0, "L", (0.13, -0.27, 1.30), 30)
    tilt(stick, f0, -6, 40, 0)
    st.paint(bronze)
    stick.data.materials.clear()
    stick.data.materials.append(bronze)
    st.wear(join(garland((0, -0.19, 1.07), 0.13, 30, 0.022), "garland"), "DEF-Spine3")
    for x in (-1.9, 1.9):
        D._put(D.proto("diya"), (x, -1.9, 0.5), (0, 0, 0), 2.0)


def cover(f0, n):   # the thumbnail: she blocks the way, pestle across; the title goes over the sky
    light_sunset()
    soil()
    cam = K.camera([(f0, (0.9, -4.9, 1.35), (0, 0, 2.75))], 33)
    fort_back(26, 6, f0, f0 + 1)
    passage(3.6, 9, turn=-10)
    dress("fort", f0, f0 + 1, cam, 31, ((0, 0, 4), (0, 6, 5)), SUNSET, fstop=2.2, leaves=False)
    K.area((2.5, -4, 2.2), 260, 2, (1.0, 0.8, 0.6), (70, 0, 32))
    ob = Actor("obavva", (0, 0), 10)
    stick = pestle(2.7, 0.52)
    ob.hold(stick)
    ob.grip(f0, "R", (-0.21, -0.30, 1.02), 10)
    ob.grip(f0, "L", (0.16, -0.32, 1.26), 25)
    tilt(stick, f0, 0, 56, 0)
    ob.angry(f0, 1.0)
    ob.rot("chest", f0, 5)
    ob.rot("head", f0, -2, 4)
    for x, y, r in ((-2.6, 6.0, 22), (2.7, 6.6, -20)):
        Actor("soldier", (x, y), r).arms_down(f0)


COVER = cover
SHOTS = [s0, s1, s2, s3, s4, s5, s6, s7, s8]
