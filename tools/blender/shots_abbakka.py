"""Rani Abbakka (Gumnaam Kahaniyan) in 3D: one function per scene of the existing script.
Each shot gets (f0, n): its first global frame and its length in frames. +y is away from the camera."""
import math

import kit as K
from kit import hexc

R = math.radians
WEIGHTS = [1, 1, 1, 1, 2.9, 2, 1.2, 1.5, 5.5, 1.6, 1.6]      # seconds per frame of each shot (render farm balance)


def day_sea(f0, n, sunset=False):
    if sunset:
        K.sky(hexc("#2b2350"), hexc("#ff9a55"), 1.0, ground=hexc("#ffb070"))
        K.sun((82, 0, 180), 4.0, (1.0, 0.6, 0.35))
    else:
        K.sky(hexc("#1f5fb8"), hexc("#9cc8ec"), 0.8)
        K.sun((40, 0, 150), 4.0, (1.0, 0.95, 0.85))
    K.ocean(f0, f0 + n, color=hexc("#0b3a55") if not sunset else hexc("#2a2a40"))


def night_sea(f0, n):
    K.sky(hexc("#070c22"), hexc("#16244a"), 1.0, ground=hexc("#16244a"))
    K.sun((55, 0, -30), 1.2, (0.55, 0.65, 1.0))
    import bpy
    bpy.context.scene.view_settings.exposure = 1.2
    moon = K.sphere((-40, 220, 70), 6, K.mat((0.9, 0.9, 1.0), emit=(0.9, 0.92, 1.0), strength=6, name="moon"))
    K.ocean(f0, f0 + n, color=hexc("#03101c"), scale=0.8)
    return moon


def shore(y=40, houses=True, lit=False):
    K.cube((0, y + 40, 0.2), (400, 80, 1.2), K.mat(hexc("#b08a55"), 0.95))
    K.cube((0, y + 110, 6), (400, 60, 14), K.mat(hexc("#2f5a2a"), 0.95))        # green hills behind
    for i, x in enumerate(range(-30, 34, 9)):
        K.palm((x + (i % 3), y + 6 + (i % 2) * 4, 0.6), h=6 + (i % 3))
    if houses:
        for i, x in enumerate(range(-24, 26, 8)):
            K.house((x, y + 14 + (i % 2) * 3, 0.6), 3.4, 3, 2.6, rot=R(8 * (i % 3 - 1)), lit=lit)


def fort(y=0.0):
    K.fort_wall(-14, 14, y, h=4.0)
    K.tower((-15, y), 2.4, 7.5)
    K.tower((15, y), 2.4, 7.5)
    K.cube((0, y - 10, 0), (60, 24, 0.4), K.mat(hexc("#8f7b5e"), 0.95))           # courtyard floor


# ---------------------------------------------------------------- scenes
def s0(f0, n):   # "16th century... Portuguese ships ruled India's seas... except one queen"
    day_sea(f0, n)
    ships = [K.ship((-3, 22, 0), 1.6, R(25)), K.ship((14, 45, 0), 1.3, R(-10)), K.ship((-22, 60, 0), 1.2, R(15))]
    for s in ships:
        K.bob(s, f0, f0 + n, 0.25, 70, 2.5)
        K.move(s, f0, f0 + n, (s.location.x - 6, s.location.y, s.location.z))
    K.camera([(f0, (8, -4, 2.5), (-2, 22, 6)), (f0 + n, (4, 4, 3.5), (-3, 22, 7))], lens=24)


def s1(f0, n):   # "This was Rani Abbakka Chowta of Ullal... the fearless queen"
    K.sky(hexc("#2a64b8"), hexc("#f0c890"), 0.8)
    K.sun((50, 0, 140), 4.0)
    fort()
    q = K.person((0, 0.6, 4.0), "queen", R(0), 1.2)
    K.idle(q, f0, f0 + n)
    K.flag((-15, 0, 7.5), "#e8a020", f0=f0, f1=f0 + n)
    K.flag((15, 0, 7.5), "#e8a020", f0=f0, f1=f0 + n)
    for x in (-6, -3.5, 3.5, 6):
        g = K.person((x, -1.5, 0.2), "soldier", 0, 1.0, cloth="#6b3a1f")
        K.idle(g, f0, f0 + n, 60)
    K.camera([(f0, (0, -26, 3.0), (0, 0, 5.5)), (f0 + n, (0, -12, 4.5), (0, 0, 6.6))], lens=35)


def s2(f0, n):   # Portuguese envoy: "Pay tax to Portugal... or Ullal will burn!"
    K.sky(hexc("#2a64b8"), hexc("#f0c890"), 0.8)
    K.sun((45, 0, 120), 4.0)
    fort(y=7)
    q = K.person((2.5, 0, 0.2), "queen", R(100), 1.2)
    m = K.person((-2.5, -0.3, 0.2), "messenger", R(-80), 1.15, cloth="#1d2a4a", trim="#c9a24a")
    K.idle(q, f0, f0 + n)
    K.point_at(m, "arm_r", f0 + 6, f0 + 20)
    K.idle(m, f0, f0 + n, 40)
    K.camera([(f0, (-7, -9, 2.6), (-1.5, 0, 2.6)), (f0 + n, (-5.5, -6.5, 2.7), (-1.5, 0, 2.7))], lens=30)


def s3(f0, n):   # Queen: "Not one grain of Ullal for you. Go... tell your king!"
    K.sky(hexc("#2a5aa8"), hexc("#f0b070"), 0.8)
    K.sun((35, 0, 200), 4.5, (1.0, 0.85, 0.65))
    fort(y=7)
    q = K.person((0, 0, 0.2), "queen", R(0), 1.25)
    K.sword(q["arm_r"])
    K.raise_arm(q, "arm_r", f0 + 8, f0 + 22, 160)
    K.idle(q, f0, f0 + n)
    K.camera([(f0, (1.6, -7.5, 1.6), (0, 0, 2.7)), (f0 + n, (1.2, -6.2, 1.5), (0, 0, 2.8))], lens=28)


def s4(f0, n):   # Portuguese attack: cannons roar, the shore fills with smoke
    day_sea(f0, n)
    shore(30)
    ships = [K.ship((-6, 12, 0), 1.2, R(90)), K.ship((10, 18, 0), 1.0, R(80))]
    for s in ships:
        K.bob(s, f0, f0 + n, 0.2, 60, 2)
    for i, f in enumerate(range(f0 + 6, f0 + n - 10, 14)):
        x = (-6 if i % 2 else 10) + (i % 3) - 1
        K.cannon_flash((x + 1.6, 9 + (i % 2) * 5, 1.4), f, 0.8)
        K.smoke((x + 2, 10 + (i % 2) * 5, 1.4), f, f0 + n, 2, 0.7, (0.6, 0.6, 0.62))
    for x in (-12, 0, 9):
        K.flame((x, 44, 0.8), 1.6, 500)
        K.smoke((x, 44, 2), f0, f0 + n, 5, 1.6)
    cam = K.camera([(f0, (-16, -16, 5), (0, 25, 3)), (f0 + n, (-8, -18, 4), (2, 25, 3))], lens=28)
    K.shake(cam, f0 + 6, f0 + 30, 0.03)


def s5(f0, n):   # That night the queen gathered her soldiers and fishermen
    night_sea(f0, n)
    K.cube((0, 20, 0.3), (300, 50, 1.2), K.mat(hexc("#4a3a26"), 0.95))
    q = K.person((0, 2, 0.9), "queen", R(180), 1.2)
    K.idle(q, f0, f0 + n)
    K.raise_arm(q, "arm_r", f0 + 20, f0 + 40, 120)
    for i in range(9):
        a = R(200 + i * 18)
        kind = "soldier" if i % 2 else ("fisher" if i % 3 else "fisher_w")
        p = K.person((7 * math.cos(a), 2 + 4.5 * math.sin(a) * -1 + 3, 0.9), kind, a + R(90), 1.0,
                     cloth=["#6b3a1f", "#2f4f6f", "#7a5a2a"][i % 3])
        K.idle(p, f0 + i * 3, f0 + n, 50)
    for x, y in ((-3, 0), (3, 0), (-5.5, 5), (5.5, 5)):
        K.torch((x, y, 0.9))
    K.flame((0, 6, 0.9), 1.2, 1500)                                                # bonfire
    K.camera([(f0, (0, -12, 5), (0, 3, 1.8)), (f0 + n, (3, -8, 3.5), (0, 3, 2.0))], lens=30)


def s6(f0, n):   # "Tonight... we burn their ships. With fire arrows!"
    night_sea(f0, n)
    K.cube((0, 20, 0.3), (300, 50, 1.2), K.mat(hexc("#4a3a26"), 0.95))
    q = K.person((0, 0, 0.9), "queen", R(10), 1.25)
    K.raise_arm(q, "arm_r", f0 + 4, f0 + 18, 165)
    K.idle(q, f0, f0 + n)
    K.torch((1.6, -0.6, 0.9), 2.4)
    K.flame((-4, 4, 0.9), 0.9, 500)
    K.camera([(f0, (-1.5, -5.2, 1.7), (0, 0, 3.0)), (f0 + n, (-1.0, -4.2, 1.5), (0, 0, 3.2))], lens=26)


def s7(f0, n):   # small boats glide in the dark... then hundreds of burning arrows fly
    night_sea(f0, n)
    for i in range(7):
        b = K.boat((-12 + i * 4, -2 + (i % 2) * 3, 0.15), 1.0, R(90))
        K.move(b, f0, f0 + n, (b.location.x, b.location.y + 14, b.location.z))
        K.bob(b, f0, f0 + n, 0.08, 40 + i * 3, 3)
    for s in (K.ship((-7, 38, 0), 1.4, R(80)), K.ship((10, 46, 0), 1.3, R(100))):
        K.bob(s, f0, f0 + n, 0.2, 70, 2)
    mid = f0 + n // 2
    for i in range(40):
        st = mid + (i * 3) % max(4, n // 2 - 18)
        K.arrow((-14 + (i * 7) % 28, 4 + (i % 4), 1.2), (-12 + (i * 11) % 26, 36 + (i % 5) * 3, 5),
                st, min(f0 + n - 1, st + 26), arc=10)
    K.camera([(f0, (0, -12, 1.6), (0, 20, 3)), (f0 + n, (0, -8, 2.6), (0, 30, 8))], lens=22)


def s8(f0, n):   # Portuguese ships burn... the survivors flee
    night_sea(f0, n)
    burning = [K.ship((-5, 20, 0), 1.4, R(80)), K.ship((9, 30, 0), 1.3, R(100))]
    for s in burning:
        K.bob(s, f0, f0 + n, 0.2, 60, 3)
        x, y = s.location.x, s.location.y
        for dx in (-3, 0, 3):
            K.flame((x + dx, y, 2.0), 2.6, 2500)
        K.smoke((x, y, 4), f0, f0 + n, 6, 1.8)
    fleeing = K.ship((-25, 70, 0), 1.0, R(80))
    K.move(fleeing, f0, f0 + n, (-45, 95, 0))
    K.camera([(f0, (-3, -8, 2.5), (2, 24, 5)), (f0 + n, (-6, -5, 3.5), (2, 24, 6))], lens=24)


def s9(f0, n):   # for years Abbakka defeated the mightiest navy of the age
    day_sea(f0, n)
    fort(y=-6)
    q = K.person((0, -5.4, 4.0), "queen", R(180), 1.2)
    K.idle(q, f0, f0 + n)
    K.sword(q["arm_r"])
    K.raise_arm(q, "arm_r", f0 + 10, f0 + 30, 150)
    for x, y in ((-20, 80), (5, 100), (30, 90)):
        s = K.ship((x, y, 0), 1.0, R(95))
        K.move(s, f0, f0 + n, (x + 6, y + 25, 0))
    K.flag((14, -6, 7.5), "#e8a020", f0=f0, f1=f0 + n)
    K.camera([(f0, (3, -15, 6.5), (0, -5, 6)), (f0 + n, (6, -13, 8.5), (0, 20, 5))], lens=30)


def s10(f0, n):  # her songs are still sung in Tulu Nadu (follow CTA)
    day_sea(f0, n, sunset=True)
    K.cube((0, 6, 0.3), (300, 30, 1.2), K.mat(hexc("#6a5038"), 0.95))
    q = K.person((0, 6, 0.9), "queen", R(180), 1.5)
    K.sword(q["arm_r"])
    K.raise_arm(q, "arm_r", f0, f0 + 1, 150)
    for i in range(10):
        p = K.person((-9 + i * 2, 0 + (i % 2), 0.9), ["fisher", "fisher_w", "soldier"][i % 3], R(0), 0.9,
                     cloth=["#7a5a2a", "#a0306a", "#2f4f6f"][i % 3])
        K.idle(p, f0 + i * 2, f0 + n, 50)
    for x in (-10, 10):
        K.torch((x, 4, 0.9), 2.0)
    K.camera([(f0, (0, -14, 2.0), (0, 6, 4.0)), (f0 + n, (0, -9, 1.6), (0, 6, 4.6))], lens=30)


SHOTS = [s0, s1, s2, s3, s4, s5, s6, s7, s8, s9, s10]
