"""The podcast studio in 3D: one set and two hosts (Arjun, Meera), reused by every episode.

An episode is a list of cues, one per spoken line: {"host": "A"|"B", "view": "wide"|"close", "react": "laugh|think|shock",
"words": [[start, end], ...] in frames of that line}. SCENE_DATA (environment) may name a JSON file with
{"show": "...", "screen": "screen.mp4", "cues": [...]} (podcast_job.py makes it); without it the demo cues below are used.
screen: the video on the wall TV, one picture per frame of the whole reel."""
import json
import math
import os
import random

import bpy
import dressing as D
import kit as K
from actors import Actor, join, pot
from kit import hexc
from mathutils import Matrix, Vector

R = math.radians
CAST = ["arjun", "meera"]
WEIGHTS = [1, 1, 1, 1]
DEMO = {"show": "AI CHAI", "cues": [{"host": "B", "view": "wide", "react": "think"}, {"host": "A", "view": "close"},
                                    {"host": "B", "view": "close"}, {"host": "A", "view": "wide", "react": "laugh"}]}
DATA = json.load(open(os.environ["SCENE_DATA"], encoding="utf-8")) if os.environ.get("SCENE_DATA") else DEMO
SCREEN = os.path.join(os.path.dirname(os.path.abspath(os.environ["SCENE_DATA"])), DATA["screen"]) if DATA.get("screen") else None
DESK_Z = 1.74
SEAT = {"A": (-0.98, 0.12, 24), "B": (0.98, 0.12, -24)}      # x, y, facing
GLOW = {"A": "#3fa0ff", "B": "#ff5fa8"}


def glow(name, color, strength=6.0):
    return K.mat(hexc(color), emit=hexc(color), strength=strength, name=name)


# ---------------------------------------------------------------- the set
def tv(center, w, h):
    """The TV picture: SCREEN, frame by frame, or a plain dark blue."""
    x, y, z = center
    me = bpy.data.meshes.new("tv")
    me.from_pydata([(x - w / 2, y, z - h / 2), (x + w / 2, y, z - h / 2), (x + w / 2, y, z + h / 2), (x - w / 2, y, z + h / 2)], [], [(0, 1, 2, 3)])
    uv = me.uv_layers.new(name="UVMap")
    for loop, at in zip(uv.data, ((0, 0), (1, 0), (1, 1), (0, 1))):
        loop.uv = at
    o = bpy.data.objects.new("tv", me)
    o["screen"] = True
    bpy.context.scene.collection.objects.link(o)
    m = bpy.data.materials.new("tv")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    em, out = nt.nodes.new("ShaderNodeEmission"), nt.nodes.new("ShaderNodeOutputMaterial")
    em.inputs["Color"].default_value = (0.01, 0.02, 0.05, 1)
    nt.links.new(em.outputs[0], out.inputs[0])
    if SCREEN:
        t = nt.nodes.new("ShaderNodeTexImage")
        t.image = bpy.data.images.load(SCREEN)
        t.image.source = "MOVIE"
        t.image_user.frame_duration = max(1, t.image.frame_duration)
        t.image_user.frame_start, t.image_user.frame_offset, t.image_user.use_auto_refresh = 1, 0, True
        t.extension = "EXTEND"
        nt.links.new(t.outputs["Color"], em.inputs["Color"])
        em.inputs["Strength"].default_value = 2.4
    me.materials.append(m)


def tube(points, r, m, name="tube"):
    cu = bpy.data.curves.new(name, "CURVE")
    cu.dimensions, cu.bevel_depth, cu.bevel_resolution = "3D", r, 4
    sp = cu.splines.new("POLY")
    sp.points.add(len(points) - 1)
    for p, q in zip(sp.points, points):
        p.co = (*q, 1)
    o = bpy.data.objects.new(name, cu)
    bpy.context.scene.collection.objects.link(o)
    cu.materials.append(m)
    for s in sp.id_data.splines:
        s.use_smooth = True
    return o


def studio(show, f0, f1):
    wall = K.mat(hexc("#2a2140"), 0.95, name="wall")
    K.cube((0, 4.2, 6), (16, 0.3, 13), wall)
    for s in (-1, 1):
        K.cube((s * 5.2, 0, 4), (0.3, 9, 9), wall)
    K.plane((0, 0, 0), 20, K.mat(hexc("#3b2a22"), 0.6, name="floor"))
    foam = [K.mat(hexc(c), 0.98, name=f"foam{i}") for i, c in enumerate(("#3a2c5e", "#2b2350"))]
    for i in range(-5, 6):                                     # acoustic foam: ridged tiles, turned in a chequer
        for j in range(11):
            x, z = i * 0.92, 0.6 + j * 0.92
            for k in range(4):
                d = -0.33 + k * 0.22
                turn = (i + j) % 2
                o = K.cyl((x + (0 if turn else d), 4.0, z + (d if turn else 0)), 0.15, 0.86, foam[turn],
                          rot=(0, R(90) if turn else 0, 0), verts=4, smooth=False)
                o.scale.y = 0.8
    slat = K.mat(hexc("#8a5a34"), 0.55, name="slat")
    for s in (-1, 1):                                          # warm wooden slats at both sides, a light strip behind them
        for k in range(7):
            K.cube((s * (2.55 + k * 0.2), 3.72, 3.6), (0.10, 0.16, 11), slat, bevel=0.02)
        K.cube((s * 2.42, 3.8, 3.6), (0.05, 0.05, 9.0), glow(f"strip{s}", "#ff9a4a", 7))
    # the big TV, where diagrams and photos go
    K.cube((0, 3.55, 5.86), (5.86, 0.16, 3.94), K.mat(hexc("#0b0d12"), 0.3, name="bezel"), bevel=0.05)
    tv((0, 3.45, 5.86), 5.70, 3.78)
    lines = K.text(show, (0, 3.1, 3.52), 0.40, hexc("#ff7ac2"), emit=7.0, extrude=0.02)
    bpy.context.view_layer.update()
    lines.scale *= min(1.0, 2.5 / max(0.1, lines.dimensions.x))           # long names stay between the shelves
    K.point((0, 2.9, 3.52), 70, hexc("#ff5fb0"), 0.4)
    K.cube((0, 3.5, 3.08), (0.95, 0.14, 0.32), K.mat(hexc("#c41f2b"), 0.4, emit=hexc("#ff2436"), strength=2.2, name="onair"), bevel=0.05)
    K.text("ON AIR", (0, 3.4, 3.08), 0.18, (1, 1, 1), emit=4.0, extrude=0.01)
    wood = K.mat(hexc("#6b4327"), 0.5, name="shelf")
    rnd = random.Random(4)
    cols = ("#c4502e", "#2f6f8f", "#d9a441", "#4c7a4a", "#8f3a5a", "#e0d3b8")
    for s in (-1, 1):                                          # shelves with books, a plant and a small brass pot
        for z in (2.15, 3.05):
            K.cube((s * 2.35, 3.35, z), (1.3, 0.5, 0.07), wood, bevel=0.01)
            x = s * 2.35 - 0.55
            for k in range(6):
                w, h = rnd.uniform(0.08, 0.13), rnd.uniform(0.42, 0.62)
                K.cube((x + w / 2, 3.35, z + 0.035 + h / 2), (w, 0.36, h), K.mat(hexc(rnd.choice(cols)), 0.8), bevel=0.008)
                x += w + 0.015
            if z < 3:
                pot((s * 2.35 + 0.42, 3.3, z + 0.22), 0.17)
            else:
                K.cyl((s * 2.35 + 0.4, 3.3, z + 0.16), 0.13, 0.26, K.mat(hexc("#c9693a"), 0.8), r2=0.17)
                leaf = K.mat(hexc("#3f8a45"), 0.7, name="leaf")
                for k in range(9):
                    a = k * 0.7
                    o = K.sphere((s * 2.35 + 0.4 + 0.15 * math.cos(a), 3.3 + 0.12 * math.sin(a), z + 0.48 + 0.03 * (k % 3)), 0.17, leaf,
                                 (0.35, 0.12, 1.0), seg=12)
                    o.rotation_euler = (R(28 * math.sin(a)), R(34 * math.cos(a)), 0)


def desk(f0, f1):
    top, front = K.mat(hexc("#8a5a34"), 0.35, name="desk_top"), K.mat(hexc("#2a2230"), 0.7, name="desk_front")
    K.cube((0, -0.98, DESK_Z - 0.06), (4.9, 1.24, 0.12), top, bevel=0.04)
    K.cube((0, -1.42, (DESK_Z - 0.12) / 2), (4.7, 0.12, DESK_Z - 0.12), front)
    for k in range(24):
        K.cube((-2.25 + k * 0.196, -1.50, (DESK_Z - 0.12) / 2), (0.10, 0.06, DESK_Z - 0.2), K.mat(hexc("#7a4e2d"), 0.5, name="desk_slat"))
    K.cube((0, -1.60, DESK_Z - 0.15), (4.8, 0.03, 0.03), glow("deskled", "#ff9a4a", 6))
    clay = K.mat(hexc("#b4623a"), 0.85, name="kulhad")
    for x in (-0.30, 0.34):                                    # chai in clay cups
        K.cyl((x, -1.12, DESK_Z + 0.13), 0.085, 0.26, clay, r2=0.12, verts=24)
        K.cyl((x, -1.12, DESK_Z + 0.262), 0.105, 0.01, K.mat(hexc("#a8713f"), 0.3, name="chai"), verts=24)
    K.cube((-1.72, -1.05, DESK_Z + 0.02), (0.46, 0.34, 0.03), K.mat(hexc("#e9e2d2"), 0.9), rot=(0, 0, R(14)))   # notes


def mic(k):
    """Boom arm from the desk to just beside the mouth."""
    s = -1 if k == "A" else 1
    dark, metal = K.mat(hexc("#17181d"), 0.5, name="mic_body"), K.mat(hexc("#777d88"), 0.35, 0.9, name="mic_metal")
    base, elbow, head = Vector((s * 2.05, -0.95, DESK_Z)), Vector((s * 2.02, -1.0, 2.75)), Vector((s * 0.62, -0.78, 2.22))
    K.cyl((base.x, base.y, DESK_Z + 0.03), 0.15, 0.06, dark)
    tube([base, elbow], 0.028, metal, "arm")
    tube([elbow, head + Vector((s * 0.12, 0, 0.0))], 0.024, metal, "arm")
    K.sphere(elbow, 0.05, dark, seg=16)
    to = Vector((SEAT[k][0], SEAT[k][1] - 0.3, 2.42)) - head
    q = to.to_track_quat("Z", "Y").to_euler()
    K.cyl(head, 0.085, 0.24, dark, rot=q)
    tip = head + to.normalized() * 0.17
    K.sphere(tip, 0.115, K.mat(hexc("#2b2d34"), 0.95, name="mic_foam"), seg=24)
    K.torus(head, 0.088, 0.012, glow(f"ring{k}", GLOW[k], 4), rot=q)


def headphones(a, color):
    """Over the hair: band in the head's own rest-pose coordinates, so it turns with the head."""
    pts = [v.co for o in a.objs if o.type == "MESH" and not o.hide_render and "head" in o.name.lower() for v in o.data.vertices]
    top = max(p.z for p in pts)
    ear = max((p for p in pts if top - 0.17 < p.z < top - 0.07), key=lambda p: abs(p.x))      # the head only, not neck and shoulders
    hx, hz, hy = abs(ear.x) * 0.97, ear.z, ear.y - 0.004
    hair = [v.co for o in a.objs if o.type == "MESH" and not o.hide_render and "hair" in o.name.lower() for v in o.data.vertices]
    crown = max([top] + [p.z for p in hair if abs(p.x) < 0.05 and abs(p.y - hy) < 0.05])
    m, pad = K.mat(hexc(color), 0.4, name=f"phones_{color}"), K.mat(hexc("#1b1c22"), 0.8, name="phones_pad")
    band = tube([((hx + 0.020) * math.cos(math.pi * k / 26), hy, hz + (crown - hz + 0.016) * math.sin(math.pi * k / 26))
                 for k in range(27)], 0.011, m, "band")
    bpy.ops.object.select_all(action="DESELECT")
    band.select_set(True)
    bpy.context.view_layer.objects.active = band
    bpy.ops.object.convert(target="MESH")
    parts = [band]
    for s in (-1, 1):
        parts.append(K.cyl((s * (hx + 0.008), hy, hz), 0.040, 0.026, pad, rot=(0, R(90), 0), verts=24))
        parts.append(K.cyl((s * (hx + 0.028), hy, hz), 0.036, 0.022, m, rot=(0, R(90), 0), verts=24))
    a.wear(join(parts, "headphones"))


# ---------------------------------------------------------------- the hosts
def rest_hand(a, f, side, lift=0.0, out=0.0):
    s = 1 if side == "L" else -1
    turn = Matrix.Rotation(R(-34 * min(1.0, lift / 0.12)), 3, "X") @ Matrix.Rotation(R(-(90 - 26 * s * s) * s), 3, "Z")
    a.hand(f, side, (s * (0.17 + out), -0.36 - lift * 0.2, DESK_Z / a.scale + 0.030 + lift), turn)
    a.curl(f, side, 16 if lift else 10, 8)


def speak(a, f0, f1, words):
    """The mouth opens on every spoken word (long words: once per syllable) and closes in the pauses."""
    keys = {f0: 0.0, f1: 0.0}
    for n, (s, e) in enumerate(words):
        s, e = f0 + s, min(f1, f0 + e)
        beats = max(1, round((e - s) / 5))
        for b in range(beats):
            g = s + (e - s) * b / beats
            keys.setdefault(round(g), 0.10)
            keys[round(g + (e - s) / beats * 0.45)] = (0.62, 0.42, 0.55, 0.34)[(n + b) % 4]
        if n + 1 == len(words) or f0 + words[n + 1][0] - e > 2:
            keys[e] = 0.0
    a.mouth(sorted((f, v) for f, v in keys.items() if f0 <= f <= f1))


def friendly(a, f0, speaking):
    a.smile(f0, 0.35 if speaking else 0.7)
    a.brows(f0, 0.7)


def host(k, speaking, react, f0, f1, words=()):
    x, y, turn = SEAT[k]
    a = Actor("arjun" if k == "A" else "meera", (x, y), turn)
    headphones(a, "#e8e8ee" if k == "B" else "#2f7fd0")
    toward = 1 if k == "A" else -1                             # which way the other host sits
    rnd = random.Random(f0 + ord(k))
    for s in "LR":
        rest_hand(a, f0, s)
    if speaking:
        if words:
            speak(a, f0, f1, words)
        else:
            speak(a, f0, f1, [(f, f + 8) for f in range(4, f1 - f0 - 12, 10)])
        a.idle(f0, f1, 1, lean=4, look=-4 * toward)
        f, side = f0 + 14, "R"
        while f < f1 - 34:                                     # one hand at a time lifts off the desk while talking
            for g, up in ((f, 0.0), (f + 8, 0.13), (f + 20, 0.10), (f + 30, 0.0)):
                rest_hand(a, g, side, up, up * 0.4)
            f += rnd.randint(44, 66)
            side = "L" if side == "R" else "R"
    else:
        mid = (f0 + f1) // 2
        a.idle(f0, f1, 3, lean=2, look=16 * toward, nod=2)     # listens to the other, nodding
        if react == "laugh":
            a.mouth([(mid, 0.0), (mid + 6, 0.5), (min(f1, mid + 30), 0.2)])
        elif react == "shock":
            a.mouth([(mid, 0.0), (mid + 5, 0.75), (f1, 0.4)])
        elif react == "think":                                 # a hand comes up to the chin
            a.hand(mid + 12, "R", (-0.07, -0.24, 1.30), Matrix.Rotation(R(-60), 3, "X") @ Matrix.Rotation(R(62), 3, "Z"))
            a.curl(mid + 12, "R", 40, 10)
    friendly(a, f0, speaking)
    a.blink(f0, f1, 2 if k == "A" else 5, 0.2 if k == "A" else 0.0)      # Snow stares with fully open eyes
    return a


def lights():
    K.sky(hexc("#1a1730"), hexc("#4a4070"), 1.0)
    K.area((-3.2, -5.2, 5.6), 1150, 3, (1.0, 0.88, 0.76), (52, 0, -32))
    K.area((3.4, -5.0, 5.0), 700, 3, (0.86, 0.88, 1.0), (55, 0, 36))
    for k, s in (("A", -1), ("B", 1)):                         # a coloured edge light for each host
        K.area((s * 3.6, 2.2, 4.0), 260, 1.4, hexc(GLOW[k]), (-62, 0, s * -58 + 180))
    for s in (-1, 1):
        K.point((s * 2.3, 3.0, 4.2), 60, (1.0, 0.62, 0.32), 0.3)
    main_shadow_only()


def main_shadow_only():
    """Shadows were two thirds of the time per frame on GitHub; only the strongest light's can be seen."""
    lamps = [o for o in bpy.context.scene.objects if o.type == "LIGHT"]
    for o in lamps:
        o.data.use_shadow = o.data.energy == max(x.data.energy for x in lamps)


def tag(name, before):
    for o in bpy.context.scene.objects:
        if o not in before and o.type != "LIGHT":            # the neon lamp also lights the desk and the hosts
            o[name] = True


def view(cue, f0, f1):
    if cue.get("view") == "close":
        s = -1 if cue["host"] == "A" else 1
        return K.camera([(f0, (s * 0.24, -5.35, 2.61), (s * 0.91, 0, 2.19))], 50)
    return K.camera([(f0, (0, -7.6, 3.0), (0, 0, 2.95))], 32)


def BOX(i):
    """Where the hosts move, as parts of the picture: left, right, top, bottom. The camera stands still, so everything
    else is drawn once per line (run_shot.py, layers.py): on GitHub a whole picture took over a minute."""
    cue = DATA["cues"][i]
    if cue.get("view") != "close":
        return 0.11, 0.91, 0.435, 0.70
    return (0.20, 0.96, 0.20, 0.70) if cue["host"] == "A" else (0.04, 0.80, 0.24, 0.70)


ZOOM = {"wide": 1.03, "close": 1.07}                           # the slow push-in, made afterwards


def scene(cue, show, f0, n):
    f1 = f0 + n - 1
    lights()
    view(cue, f0, f1)
    D.begin(f0, f1)
    before = set(bpy.context.scene.objects)
    studio(show, f0, f1)
    main_shadow_only()
    tag("still", before)                                       # behind the hosts: only in the once-drawn picture
    desk(f0, f1)
    for k in "AB":
        mic(k)
    before = set(bpy.context.scene.objects)
    for k in "AB":
        host(k, k == cue["host"], cue.get("react"), f0, f1, cue.get("words") or ())
    tag("moves", before)                                       # the hosts: never in the once-drawn picture


def shot(i):
    return lambda f0, n: scene(DATA["cues"][i], DATA.get("show", "PODCAST"), f0, n)


SHOTS = [shot(i) for i in range(len(DATA["cues"]))]


def cover(f0, n):
    """Both hosts from nearby, mid-conversation; the dark TV above them is the place for the title."""
    lights()
    K.camera([(f0, (0, -6.3, 2.55), (0, 0, 3.05))], 39)
    D.begin(f0, f0 + n - 1)
    studio(DATA.get("show", "PODCAST"), f0, f0)
    main_shadow_only()
    desk(f0, f0)
    for k in "AB":
        mic(k)
    host("A", True, None, f0 - 60, f0).mouth([(f0, 0.6)])
    b = host("B", False, "shock", f0 - 60, f0)
    b.mouth([(f0, 0.8)])
    b.smile(f0, 0.0)
    b.brows(f0, 1.0)


COVER = cover
