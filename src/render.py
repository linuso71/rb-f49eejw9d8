"""Composition: Ken Burns scene segments (Python → ffmpeg) → concat → captions, overlay, audio mix."""
from __future__ import annotations

import math
import os
import zlib
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image

from . import config, cover, diagram, music, visuals

W, H, FPS = config.W, config.H, config.FPS
GAP = 0.15        # breath between scenes
TAIL = 0.8        # hold after the last word
EMPH = (57, 255, 136)   # colour for emphasis words when not being spoken
# per-scene voice effects ("fx" on a scene): villain = deeper, bassier, a touch of menacing echo
VOICE_FX = {
    "villain": "bass=g=6:f=140,aecho=0.8:0.6:55|90:0.22|0.12,volume=1.1,",
    "hero": "treble=g=2,",
    "radio": "highpass=f=300,lowpass=f=3400,",
}


def run(cmd: list[str], cwd: Path | None = None) -> None:
    p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg failed:\n{' '.join(map(str, cmd))[:600]}\n{p.stderr[-3000:]}")


def frames(sec: float) -> float:
    """Round up to whole frames so audio and video never drift."""
    return math.ceil(sec * FPS) / FPS


def hexrgb(c) -> str:
    return "0x%02X%02X%02X" % c


def ass_color(c) -> str:
    return "&H00%02X%02X%02X&" % (c[2], c[1], c[0])


def smooth(x: float) -> float:
    x = min(max(x, 0.0), 1.0)
    return x * x * (3 - 2 * x)


# ---- captions ----------------------------------------------------------------------

def _clean(w: str) -> str:
    return re.sub(r"[^\wऀ-ॿ]", "", w.lower())


def build_ass(words: list[dict], emphasis: set[str], accent, path: Path, y: int = 1385,
              tags: list[tuple[float, float, str, str]] = (), by_script: bool = False) -> None:
    """Big karaoke captions: 1–3 words at a time, spoken word in accent, key words in EMPH.
    by_script: choose the Hindi or English caption look from the text itself (caption language option)."""
    hindi = config.LANG == "hi"
    if by_script:
        hindi = any(re.search(r"[ऀ-ॿ]", w["w"]) for w in words)
    max_chars = 15 if hindi else 12
    chunks, cur = [], []
    for w in words:
        if cur and sum(len(x["w"]) + 1 for x in cur) + len(w["w"]) > max_chars:
            chunks.append(cur)
            cur = []
        cur.append(w)
        if len(cur) >= 3 or re.search(r"[.,!?;:।]$", w["w"]):
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)

    def ts(t: float) -> str:
        t = max(0.0, t)
        return f"{int(t // 3600)}:{int(t % 3600 // 60):02d}:{t % 60:05.2f}"

    acc, emph, white = ass_color(accent), ass_color(EMPH), "&H00FFFFFF&"
    lines = []
    for ci, ch in enumerate(chunks):
        nxt = chunks[ci + 1][0]["start"] if ci + 1 < len(chunks) else ch[-1]["end"] + 0.5
        chunk_end = nxt if nxt - ch[-1]["end"] < 0.5 else ch[-1]["end"] + 0.25
        for j, w in enumerate(ch):
            end = ch[j + 1]["start"] if j + 1 < len(ch) else chunk_end
            parts = []
            for k, x in enumerate(ch):
                word = re.sub(r"[{}\\]", "", x["w"])
                word = word if hindi else word.upper()
                word = word.rstrip(",;:।") if k == len(ch) - 1 else word
                col = acc if k == j else (emph if _clean(x["w"]) in emphasis else white)
                parts.append(f"{{\\c{col}}}{word}")
            pop = r"\fscx80\fscy80\t(0,100,\fscx100\fscy100)" if j == 0 else ""
            lines.append(f"Dialogue: 0,{ts(w['start'])},{ts(end)},Cap,,0,0,0,,{{\\pos(540,{y}){pop}}}"
                         + " ".join(parts))

    for t0, t1, chip, src in tags:   # roundup: story number (top right, shown, never spoken) + its source
        if chip:
            lines.append(f"Dialogue: 1,{ts(t0)},{ts(t1)},Chip,,0,0,0,,{{\\an9\\pos(1020,146)\\fad(150,0)}}{chip}")
        if src:
            lines.append(f"Dialogue: 1,{ts(t0)},{ts(t1)},Src,,0,0,0,,{{\\an7\\pos(60,232)}}Source: {re.sub(r'[{}\\]', '', src)}")
    fontname, size = ("Mukta ExtraBold", 128) if hindi else ("Montserrat ExtraBold", 118)
    path.write_text(
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1080\nPlayResY: 1920\nWrapStyle: 0\n"
        "ScaledBorderAndShadow: yes\n\n[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        # letter spacing must be 0 for Devanagari: libass skips complex shaping otherwise (matras break)
        f"Style: Cap,{fontname},{size},&H00FFFFFF,&H00FFFFFF,&H00000000,&H90000000,"
        f"0,0,0,0,100,100,{0 if hindi else 1},0,1,9,4,5,60,60,0,1\n"
        f"Style: Chip,Montserrat ExtraBold,46,&H00101010,&H00101010,{acc.rstrip('&')},&H00000000,"
        f"0,0,0,0,100,100,0,0,3,14,0,9,0,0,0,1\n"
        "Style: Src,Montserrat SemiBold,30,&H30FFFFFF,&H30FFFFFF,&H00000000,&H80000000,"
        "0,0,0,0,100,100,0,0,1,0,2,7,0,0,0,1\n\n[Events]\n"
        "Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        + "\n".join(lines) + "\n",
        encoding="utf-8",
    )


# ---- scene segments ------------------------------------------------------------------

def encode(seg: Path, frame_iter) -> Path:
    proc = subprocess.Popen(
        ["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
         "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast", "-crf", "18",
         "-pix_fmt", "yuv420p", str(seg)],
        stdin=subprocess.PIPE, stderr=subprocess.PIPE,
    )
    try:
        last, last_bytes = None, b""
        for frame in frame_iter:
            if frame is not last:  # diagram scenes repeat identical frames; skip re-serialising
                last, last_bytes = frame, (frame if frame.mode == "RGB" else frame.convert("RGB")).tobytes()
            proc.stdin.write(last_bytes)
        proc.stdin.close()
        if proc.wait() != 0:
            raise RuntimeError(proc.stderr.read().decode()[-2000:])
    finally:
        if proc.poll() is None:
            proc.kill()
    return seg


def kenburns_frames(i: int, dur: float, plate: Image.Image):
    """Slow zoom/pan over the plate with a punch-in right after the cut."""
    n = round(dur * FPS)
    pw, ph = plate.size
    zoom_in = i % 2 == 0
    pan = (1 if i % 4 < 2 else -1) * 0.25
    max_s = pw / W
    for f in range(n):
        t = f / FPS
        k = smooth(f / max(1, n - 1))
        s = 1 + (max_s - 1) * (k if zoom_in else 1 - k)
        if i > 0:
            s *= 1 + 0.08 * max(0.0, 1 - t / 0.22) ** 2
        s = min(s, max_s * 1.08)
        cw, ch = pw / s, ph / s
        cx = pw / 2 + pan * (pw - cw) / 2 * (2 * k - 1)
        cy = ph / 2 + 0.15 * (ph - ch) / 2 * (1 - 2 * k)
        yield plate.resize((W, H), Image.BILINEAR, box=(cx - cw / 2, cy - ch / 2, cx + cw / 2, cy + ch / 2))


def with_hook(frame_iter, hook: Image.Image, hold: float | None = None):
    """Hook text slams in (scale 1.5 → 1); if `hold` is set it fades out then (diagram scenes)."""
    if callable(hook):   # animated hook (visuals.hook_anim): composite its frame, fade out after hold
        for f, frame in enumerate(frame_iter):
            t = f / FPS
            alpha = 1.0 if hold is None or t < hold else 1 - (t - hold) / 0.3
            out = frame.convert("RGBA")
            if alpha > 0:
                ov = hook(t)
                if alpha < 1:
                    ov.putalpha(ov.getchannel("A").point(lambda v, a=alpha: int(v * a)))
                out.alpha_composite(ov)
            yield out
        return
    bbox = hook.getbbox() or (0, 0, W, H)
    hook_c = hook.crop(bbox)
    hcx, hcy = (bbox[0] + bbox[2]) / 2, (bbox[1] + bbox[3]) / 2
    for f, frame in enumerate(frame_iter):
        t = f / FPS
        alpha = 1.0
        if hold is not None and t >= hold:
            alpha = 1 - (t - hold) / 0.3
            if alpha <= 0:
                yield frame
                continue
        p = min(1.0, t / 0.2)
        if p < 1:
            sc = 1 + 0.5 * (1 - p) ** 3
            hc = hook_c.resize((int(hook_c.width * sc), int(hook_c.height * sc)), Image.BILINEAR)
            alpha *= min(1.0, p * 2)
            pos = (int(hcx - hc.width / 2), int(hcy - hc.height / 2))
        else:
            hc, pos = hook_c, (bbox[0], bbox[1])
        if alpha < 1:
            hc = hc.copy()
            hc.putalpha(hc.getchannel("A").point(lambda v, a=alpha: int(v * a)))
        out = frame.convert("RGBA")
        out.alpha_composite(hc, (max(0, pos[0]), max(0, pos[1])), (max(0, -pos[0]), max(0, -pos[1])))
        yield out


def prefetch(script: dict, wd: Path, seed: str, article_img: str = "") -> None:
    """Fetch / generate everything render() needs that does not depend on the voice (real photos, stock and AI
    scene images, story photos, characters, stickers, music), several at a time. Run it in a background thread
    while the lines are voiced: results land in the on-disk caches that render() then reads instantly."""
    import time as _t
    t0 = _t.time()
    scenes = script["scenes"]
    if script.get("song"):
        return
    num_seed = zlib.crc32(seed.encode()) % 100000
    diag_idx = {i for i, sc in enumerate(scenes) if sc.get("diagram") or sc.get("world")}
    from . import article
    arts = article.articles(script)
    art_at = lambda i: arts[min(article.art_of(script, i), len(arts) - 1)] if arts else {}
    art_idx = {i for i, sc in enumerate(scenes) if sc.get("_quote") and art_at(i).get("paragraphs")} - diag_idx

    def photos_for_scenes():
        if arts:
            for i, im in article.real_images(script, wd, diag_idx | art_idx).items():
                if not (wd / f"image_{i}.jpg").exists():
                    im.save(wd / f"image_{i}.jpg", quality=92)
            for a in arts:
                article.hero_path(a, wd)
        if len(diag_idx | art_idx) < len(scenes):
            visuals.scene_images(scenes, article_img, num_seed, wd, skip=diag_idx | art_idx)

    jobs = [photos_for_scenes]
    for k, prompt in enumerate((script.get("photos") or {}).values()):
        jobs.append(lambda k=k, prompt=prompt: visuals.ai_image(
            prompt, num_seed + 700 + k, size=(1024, 1024), suffix=script.get("photo_style", "vintage illustration, no text")))
    for k, desc in enumerate((script.get("characters") or {}).values()):
        jobs.append(lambda k=k, desc=desc: visuals.ai_image(
            visuals.pose_prompt(desc, script.get("pose_style"), script.get("pose_action", "dance")),
            num_seed + 300 + k, size=(1024, 1024), suffix=visuals.POSE_SUFFIX))
    for k, prompt in enumerate((script.get("stickers") or {}).values()):
        jobs.append(lambda k=k, prompt=prompt: visuals.ai_image(
            prompt, num_seed + 100 + k, size=(1024, 1024), suffix=script.get("sticker_suffix") or visuals.STICKER_SUFFIX))
    tracks = [c["track"] for c in script.get("soundtrack") or []] + ([script["track"]] if script.get("track") else [])
    for t in tracks:
        jobs.append(lambda t=t: music.fetch_track(t))

    errors = []

    def safe(fn):
        try:
            fn()
        except Exception as e:
            errors.append(e)
            print(f"  ! image/music: {str(e)[:200]}")
    with ThreadPoolExecutor(max_workers=3) as ex:
        list(ex.map(safe, jobs))
    if errors:
        raise errors[0]
    print(f"  (images and music ready in {_t.time() - t0:.0f}s, while the voice was being made)")


def render(script: dict, voice: list[dict], source: str, wd: Path, seed: str,
           label: str, article_img: str = "", mood: str = "news") -> tuple[Path, str]:
    theme = visuals.pick_theme(seed)
    accent = theme[3]
    scenes = script["scenes"]

    song = script.get("song")
    if song:  # song scenes are exact bars; no breathing gaps
        durs = [frames(v["dur"]) for v in voice]
        diagram.BEAT = song.get("bpm", 120) / 60
    else:
        durs = [frames(v["dur"] + (TAIL if i == len(voice) - 1 else GAP)) for i, v in enumerate(voice)]
    offsets = [sum(durs[:i]) for i in range(len(durs))]
    total = sum(durs)
    hold = min(2.2, durs[0] * 0.45)  # how long the hook stays when scene 1 also has a diagram

    # 1. visuals: diagrams where the script has them, images elsewhere
    num_seed = zlib.crc32(seed.encode()) % 100000
    diag_idx = {i for i, sc in enumerate(scenes) if sc.get("diagram") or sc.get("world")}
    from . import article
    arts = article.articles(script)          # a roundup has one article per story
    art_at = lambda i: arts[min(article.art_of(script, i), len(arts) - 1)] if arts else {}
    art_idx = {i for i, sc in enumerate(scenes) if sc.get("_quote") and art_at(i).get("paragraphs")} - diag_idx
    print(f"  {len(diag_idx)} diagram scenes, {len(art_idx)} article scenes, "
          f"{len(scenes) - len(diag_idx) - len(art_idx)} image scenes")
    heroes = {}
    if arts:   # real photos first: the article's own (picked per scene by the writer), Wikipedia lead images
        for i, im in article.real_images(script, wd, diag_idx | art_idx).items():
            if not (wd / f"image_{i}.jpg").exists():
                im.save(wd / f"image_{i}.jpg", quality=92)
        heroes = {id(a): article.hero_path(a, wd) for a in arts}
    first_page = {}
    for i in sorted(art_idx):
        first_page.setdefault(id(art_at(i)), i)
    imgs = visuals.scene_images(scenes, article_img, num_seed, wd, skip=diag_idx | art_idx)
    hook_top = bool(script.get("hook_text")) and 0 not in diag_idx | art_idx   # hook over a photo: split the frame
    plates = [None if i in diag_idx | art_idx else
              visuals.make_plate(im, theme, num_seed + i, *((0.665, 0.29) if i == 0 and hook_top else ()))
              for i, im in enumerate(imgs)]
    bg = visuals.gradient_plate(theme, num_seed).crop(
        ((visuals.PW - W) // 2, (visuals.PH - H) // 2, (visuals.PW - W) // 2 + W, (visuals.PH - H) // 2 + H)
    ).convert("RGBA")
    carried, prev = [], []
    for i, sc in enumerate(scenes):  # what each diagram scene inherits with "keep": true
        carried.append(prev)
        if i in diag_idx and sc.get("diagram"):
            all_items, n_carried = diagram.compose(prev, diagram.validate(sc["diagram"]))
            items = diagram.resolve(all_items,
                                    diagram.Timeline(voice[i]["words"], durs[i], hold + 0.2 if i == 0 else 0.0),
                                    n_carried)
            prev = diagram.final_state(items)
        else:
            prev = []
    cartoon = script.get("style") in ("cartoon", "scrapbook", "tech", "podcast")
    world_style = script.get("style") == "world"
    podcast_style = script.get("style") == "podcast"
    if podcast_style:
        from . import podcast
    if world_style:
        from . import world
    scrapbook = script.get("style") == "scrapbook"
    tech = script.get("style") in ("tech", "podcast")
    for k, (name, prompt) in enumerate((script.get("photos") or {}).items()):
        print(f"    photo {k + 1}/{len(script['photos'])}: {name}")
        from . import library   # reuse a library picture when one fits; new ones are saved for later videos
        im = library.picture(prompt, num_seed + 700 + k, (script.get("photo_labels") or {}).get(name, ""),
                             suffix=script.get("photo_style", "vintage illustration, no text"))
        diagram.PHOTOS[name] = im          # raises if it can't be made (no backup)
    for k, (name, prompt) in enumerate((script.get("backdrops") or {}).items()):   # world style: AI places
        print(f"    backdrop {k + 1}/{len(script['backdrops'])}: {name}")
        from . import library
        diagram.PHOTOS[name] = library.picture(prompt, num_seed + 800 + k, "", kind="backdrop",
                                               suffix=script.get("backdrop_style", "flat 2D vector background"))
    if cartoon:  # dancing characters: one 4-pose sheet each
        for k, (name, desc) in enumerate((script.get("characters") or {}).items()):
            print(f"    character {k + 1}/{len(script['characters'])}: {name} (4 poses)")
            poses = visuals.pose_sheet(desc, num_seed + 300 + k, script.get("pose_style"),
                                       script.get("pose_action", "dance"))
            if not poses:
                raise visuals.ImageError(f"character '{name}' could not be drawn (no usable poses in the image)")
            diagram.STICKERS[name] = poses
    if cartoon:  # characters: AI-generated on white, cut out as stickers (cached by prompt)
        for k, (name, prompt) in enumerate((script.get("stickers") or {}).items()):
            print(f"    sticker {k + 1}/{len(script['stickers'])}: {name}")
            im = visuals.sticker(prompt, num_seed + 100 + k, script.get("sticker_suffix"))
            if im is None:
                raise visuals.ImageError(f"sticker '{name}' could not be cut out")
            diagram.STICKERS[name] = im
    backgrounds = {}
    if cartoon:  # illustrated scene backgrounds, referenced from a scene's diagram as "bg": name
        for k, (name, prompt) in enumerate((script.get("backgrounds") or {}).items()):
            print(f"    background {k + 1}/{len(script['backgrounds'])}: {name}")
            backgrounds[name] = prompt
    hook = None
    if script.get("hook_text"):
        hook = visuals.hook_anim(script["hook_text"], theme, *((610, 600) if hook_top else ()))
        hook(3.0).save(wd / "hook.png")

    def scene_frames(i):
        if world_style:
            it = world.frames(scenes[i]["world"], voice[i]["words"], durs[i], seed=num_seed % 1000,
                              scene_index=i)
            if i == 0 and hook is not None:
                it = with_hook(it, hook, hold)
            return encode(wd / f"seg_{i}.mp4", it)
        if i in art_idx:
            a = art_at(i)
            it = article.frames(a, scenes[i], durs[i], heroes.get(id(a)), accent, first=i == first_page[id(a)],
                                cache_dir=wd)
            if i == 0 and hook is not None:
                it = with_hook(it, hook, hold)
            return encode(wd / f"seg_{i}.mp4", it)
        if i in diag_idx:
            dg = scenes[i]["diagram"]
            scene_bg = bg
            fx = {"seed": num_seed + i}
            if song:
                fx["beat_shift"] = offsets[i] - song.get("beat0", 0.0)
            if podcast_style:   # studio + two hosts below, the diagram draws on top
                scene_bg = podcast.background(scenes[i], voice[i]["words"], durs[i], script.get("hosts") or {},
                                              script.get("show", "TECH TALK"), num_seed)
            elif tech:
                scene_bg = visuals.tech_bg(i)
            elif scrapbook:
                scene_bg = visuals.paper_bg(i, dark=bool(dg.get("dark")))
            elif cartoon:
                scene_bg = visuals.sunburst(i)
                if dg.get("bg") in backgrounds:
                    scene_bg = visuals.cartoon_bg(backgrounds[dg["bg"]], num_seed + 500, i) or scene_bg
                fx["wipe"] = None if tech else (((233, 222, 196) if scrapbook else (255, 255, 255)) if i > 0 else None)
                if tech:  # camera continues from where the previous scene ended
                    prev = next((scenes[j]["diagram"].get("camera") for j in range(i - 1, -1, -1)
                                 if scenes[j].get("diagram", {}).get("camera")), None)
                    fx["cam_from"] = float((prev or {}).get("y", 0.0))
                fx["ambient"] = dg.get("ambient", "notes" if song else None)
                fx["beat_zoom"] = bool(song)
            it = diagram.frames(scene_bg, dg, carried[i], voice[i]["words"], durs[i], accent,
                                start_after=hold + 0.2 if i == 0 else 0.0, fx=fx)
        else:
            it = kenburns_frames(i, durs[i], plates[i])
        if i == 0 and hook is not None:
            it = with_hook(it, hook, hold if i in diag_idx else None)
        return encode(wd / f"seg_{i}.mp4", it)

    print("  rendering scenes…")
    with ThreadPoolExecutor(max_workers=min(4, os.cpu_count() or 2)) as ex:
        segs = list(ex.map(scene_frames, range(len(scenes))))
    (wd / "segs.txt").write_text("".join(f"file '{s.name}'\n" for s in segs))
    run(["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", "segs.txt", "-c", "copy", "video.mp4"], cwd=wd)

    # 2. narration, each scene padded to exactly its segment length
    ins, filt = [], []
    for i, v in enumerate(voice):
        ins += ["-i", str(v["audio"])]
        fx = VOICE_FX.get(scenes[i].get("fx", ""), "")
        # every line at the same loudness, whichever engine voiced it (Parler is quieter than edge-tts)
        norm = "" if song else "loudnorm=I=-16:TP=-1.5:LRA=11,"
        filt.append(f"[{i}:a]aresample=44100,aformat=channel_layouts=mono,{norm}{fx}apad=whole_dur={durs[i]:.4f},"
                    f"atrim=0:{durs[i]:.4f}[a{i}]")
    filt.append("".join(f"[a{i}]" for i in range(len(voice))) + f"concat=n={len(voice)}:v=0:a=1[out]")
    run(["ffmpeg", "-y", *ins, "-filter_complex", ";".join(filt), "-map", "[out]", str(wd / "voice.wav")])
    music.sfx_track(offsets[1:], total, wd / "sfx.wav", enabled=config.SFX)

    # 3. captions
    all_words = []
    for i, v in enumerate(voice):
        sub = scenes[i].get("sub")  # Roman-script subtitle shown instead of the spoken (Devanagari) text
        if sub and v["words"]:
            s0, s1 = v["words"][0]["start"], v["words"][-1]["end"]
            toks = sub.split()
            weights = np.cumsum([0] + [len(x) + 2 for x in toks])
            for k, tok in enumerate(toks):
                a = s0 + (s1 - s0) * weights[k] / weights[-1]
                b = s0 + (s1 - s0) * weights[k + 1] / weights[-1]
                all_words.append({"w": tok, "start": a + offsets[i], "end": b + offsets[i]})
        else:
            all_words += [{"w": w["w"], "start": w["start"] + offsets[i], "end": w["end"] + offsets[i]}
                          for w in v["words"]]
    emphasis = {_clean(w) for sc in scenes for e in sc.get("emphasis", []) for w in e.split()}
    tags = []
    if script.get("roundup") and len(arts) > 1:   # "NEWS 2/4" + that story's source while it is on screen
        n = len(arts)
        for i, sc in enumerate(scenes):
            k = sc.get("story")
            if not isinstance(k, int):
                continue
            src = re.sub(r"\s*\(via Google News\)", "", arts[k].get("source") or arts[k].get("site") or "")
            tags.append((offsets[i], offsets[i] + durs[i], f"NEWS {k + 1}/{n}", src))
        source = ""
    build_ass(all_words, emphasis, accent, wd / "captions.ass", y=1640 if world_style else 1050 if podcast_style else 1385,
              tags=tags, by_script=bool(script.get("caption_mode")))
    visuals.frame_overlay(theme, source, label, wd / "frame.png", light=world_style or podcast_style)

    # 4. final composite + mix (music is loudness-normalised on its own so any track sits under the voice)
    duck = "[mus][sc]sidechaincompress=threshold=0.04:ratio=4:attack=20:release=400[duck];"
    if song:
        track, credit = Path(song.get("track") or wd / "backing.wav"), song.get("credit", "")
        music_norm = f"volume={song.get('backing_db', -4)}dB"
        duck = "[sc]anullsink;[mus]anull[duck];"
        print("  music: original backing track")
    elif script.get("soundtrack"):
        lufs = config.MUSIC_LUFS - (2 if script.get("style") == "scrapbook" else 0)  # stories: keep music well under speech
        track, credit = music.soundtrack(script["soundtrack"], offsets, total, wd / "music.wav", lufs)
        print(f"  music: {len(script['soundtrack'])}-section soundtrack")
        music_norm = "anull"  # sections are already levelled
    elif script.get("track") and music.fetch_track(script["track"]):   # one named track for the whole video
        track, credit = music.fetch_track(script["track"]), music.credit_for([script["track"]])
        print(f"  music: {track.name}")
        music_norm = f"loudnorm=I={config.MUSIC_LUFS}:TP=-8:LRA=11"
    else:
        track, credit = music.pick_track(seed, mood)
        print(f"  music: {track.name}")
        music_norm = f"loudnorm=I={config.MUSIC_LUFS}:TP=-8:LRA=11"
    fontsdir = os.path.relpath(config.FONTS, wd)
    filt = (
        f"[0:v][1:v]overlay=0:0[v1];"
        f"color=c={hexrgb(accent)}:s={W}x12:r={FPS}:d={total:.4f}[bar];"
        f"[v1][bar]overlay=x='-w+w*t/{total:.4f}':y=0:shortest=1[v2];"
        f"[v2]ass=captions.ass:fontsdir={fontsdir}:shaping=complex,format=yuv420p[v];"
        f"[2:a]asplit=2[vo][sc];"
        f"[3:a]aresample=44100,aformat=channel_layouts=mono,atrim=0:{total:.4f},"
        f"{music_norm}[mus];"
        f"{duck}"
        f"[duck]afade=t=in:d=0.4,afade=t=out:st={max(0.0, total - 1.5):.3f}:d=1.5[m];"
        f"[4:a]aresample=44100,atrim=0:{total:.4f},volume={config.SFX_DB}dB[fx];"
        f"[vo][m][fx]amix=inputs=3:duration=first:normalize=0,loudnorm=I=-14:TP=-1.5:LRA=11,"
        f"aresample=44100[a]"
    )
    loop = [] if (script.get("soundtrack") or song) else ["-stream_loop", "-1"]
    run(["ffmpeg", "-y", "-i", "video.mp4", "-loop", "1", "-framerate", str(FPS), "-i", "frame.png",
         "-i", "voice.wav", *loop, "-i", str(track), "-i", "sfx.wav",
         "-filter_complex", filt, "-map", "[v]", "-map", "[a]", "-t", f"{total:.4f}", "-r", str(FPS),
         "-c:v", "libx264", "-preset", "medium", "-crf", "20", "-profile:v", "high", "-pix_fmt", "yuv420p",
         "-c:a", "aac", "-b:a", "192k", "-ac", "2", "-movflags", "+faststart", "final.mp4"], cwd=wd)
    try:   # clickbait thumbnail: big text + shocked character + circled snapshot (src/cover.py)
        spec = dict(script.get("cover") or {})
        spec.setdefault("badge", label)
        k = spec.pop("scene", None)
        if k is not None and 0 <= k < len(scenes) and "snap_t" not in spec:   # the writer's pick for the circled moment
            spec["snap_t"] = offsets[k] + durs[k] * 0.6
        if script.get("roundup"):   # the cover text is about story 1: snapshot one of its scenes, not a later story
            first = [i for i, sc in enumerate(scenes) if sc.get("story") == 0]
            if first:
                pick = next((i for i in first if i in art_idx), first[0])
                spec.setdefault("snap_t", offsets[pick] + durs[pick] * 0.6)
        cover.make(wd / "final.mp4", wd / "cover.jpg", spec, accent=accent, kind="story" if world_style else "podcast" if podcast_style else "tech",
                   fallback_text=script.get("cover_text") or script.get("hook_text") or script.get("title", ""))
        print("  cover: clickbait thumbnail")
    except Exception as e:   # no plain-frame backup cover: stop and show why
        raise RuntimeError(f"cover image failed: {e}") from e
    return wd / "final.mp4", credit
