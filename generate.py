"""Make a 9:16 Reel/Short in out/<job_id>/.

  uv run generate.py                         # news mode: newest hot AI story not posted yet
  uv run generate.py --lang hi               # …in Hindi
  uv run generate.py --topic "consistent hashing"     # explainer (LLM writes the script)
  uv run generate.py --script scripts/x.json          # explainer from a hand-written script
  uv run generate.py --skip 2 | --dry | --rerender JOB_ID
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import re
import shutil
import time
from datetime import datetime, timezone
from pathlib import Path

from src import config, news, render, script, tts


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "reel"


STORIES = config.DATA / "stories.json"
SERIES_LOG = {"gumnaam": STORIES, "otherside": config.DATA / "otherside.json"}   # made topics, per story series
# Hindi AI news narrator (Indic Parler): Aman, the stories' male narrator, read like a news anchor
NEWS_PARLER_HI = ("Aman's voice is clear and confident, reading the news at a moderate pace with a slightly expressive "
                  "tone. The recording is of very high quality, with the speaker's voice sounding clear and very close up.")
LEARN_DONE = config.DATA / "learn_topics.json"


def _text_arg(v: str | None) -> str | None:
    """A CLI value may be literal text or a path to a text file."""
    if not v:
        return None
    p = Path(v)
    return p.read_text() if len(v) < 300 and p.exists() and p.is_file() else v


def write_story(topic: str | None = None, content: str | None = None, script_text: str | None = None,
                instructions: str | None = None, series: str = "gumnaam") -> dict:
    """Ask the LLM for a story (spec format of src/storyreel.py): auto-picked, about a topic, from content, or
    from the user's own script."""
    from src import storyreel
    log = SERIES_LOG.get(series, STORIES)
    done = json.loads(log.read_text()) if log.exists() else []
    styles = [config.STORY_STYLE] + (["scrapbook"] if config.STORY_STYLE == "world" else [])
    for style in styles:   # world style first; the old scrapbook style only if no usable world story came back
        prompt = storyreel.story_prompt([d["topic"] for d in done], topic, content, script_text, config.LANG,
                                        instructions, style=style, series=series)
        for name in [p for p in config.LLM_ORDER if p in script.PROVIDERS]:
            for attempt in range(3):
                try:
                    raw = script.PROVIDERS[name](prompt)
                    raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M)
                    if style == "world":
                        story = storyreel.normalize_world(json.loads(raw))
                        assert 6 <= len(story["scenes"]) <= 16
                        check_world(storyreel.build_world(story))   # lay out + draw one frame per scene now
                        if series == "otherside":   # a second pass grades the story; weak ones are rewritten
                            v = storyreel.judge_story(story)
                            print(f"  story grade: {v.get('overall')}/10 (hook {v.get('hook')}, twist {v.get('twist')}, "
                                  f"feeling {v.get('feeling')}){'' if v['ok'] else ' - rewriting: ' + str(v.get('fix'))[:160]}")
                            if not v["ok"] and attempt < 2:
                                prompt += (f"\n\nAN EDITOR REJECTED YOUR LAST VERSION ({v.get('overall')}/10): "
                                           f"{v.get('fix')}\nWrite a better story (a new one if the twist was weak).")
                                raise ValueError("story too weak")
                    else:
                        story = storyreel.normalize(json.loads(raw))   # coerce odd shapes, raise if unusable
                        assert 6 <= len(story["scenes"]) <= 16 and story.get("characters") and story.get("photos")
                        storyreel.build(story)                            # dry-run the layout: catch problems now
                    story["_provider"], story["_series"] = name, series
                    print(f"  {style} story by {name}: {story.get('topic')} ({len(story['scenes'])} scenes)")
                    return story
                except Exception as e:
                    print(f"  ! {style} story, {name} attempt {attempt + 1}: {str(e)[:200]}")
                    if "not set" in str(e):
                        break
        if style == "world" and len(styles) > 1:
            print("  ! no usable world-style story: falling back to the scrapbook style")
    raise RuntimeError("no LLM could write a story (set GEMINI_API_KEY or GROQ_API_KEY)")


def check_world(sc: dict) -> None:
    """Draw the first frame of every scene of a world script (catches anything the renderer can't draw)."""
    from src import world
    for i, scene in enumerate(sc["scenes"]):
        try:
            next(iter(world.frames(scene["world"], [], 0.5, scene_index=i)))
        except Exception as e:
            raise ValueError(f"scene {i + 1} can't be drawn: {e}") from e


def write_learn(topic: str | None = None, content: str | None = None, script_text: str | None = None,
                instructions: str | None = None, podcast: bool = False) -> dict:
    """Ask the LLM for a lesson spec (src/learnreel.py format) or, with podcast=True, a two-host podcast spec."""
    from src import learnreel, podcast as pod
    done = json.loads(LEARN_DONE.read_text()) if LEARN_DONE.exists() else []
    writer = pod.prompt if podcast else learnreel.prompt
    prompt = writer([d["topic"] for d in done], topic, content, script_text, config.LANG, instructions)
    for name in [p for p in config.LLM_ORDER if p in script.PROVIDERS]:
        for attempt in range(3):
            try:
                raw = script.PROVIDERS[name](prompt)
                raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M)
                spec = json.loads(raw)
                script.validate(pod.build_spec(spec, config.LANG) if podcast else learnreel.build(spec))   # dry-run
                spec["_kind"], spec["_provider"] = ("podcast" if podcast else "learn"), name
                print(f"  lesson by {name}: {spec.get('topic')} ({len(spec['scenes'])} scenes)")
                return spec
            except Exception as e:
                print(f"  ! {name} attempt {attempt + 1}: {str(e)[:200]}")
                if "not set" in str(e):
                    break
    raise RuntimeError("no LLM could write a lesson (set GEMINI_API_KEY or GROQ_API_KEY)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", choices=["en", "hi", "both"],
                    help="narration language (default from LANG_MODE); both = a Hindi and an English video")
    ap.add_argument("--kind", choices=["story", "learn", "news", "podcast"],
                    help="video type (with --mode/--text: one way to ask for every type)")
    ap.add_argument("--mode", choices=["auto", "topic", "content", "script", "instructions"], default="auto",
                    help="auto = AI picks · topic · content = your notes/article · script = your own lines · "
                         "instructions = tell the AI what to make, in your words")
    ap.add_argument("--text", default="", help="the topic / content / script / instructions (text or a .txt file)")
    ap.add_argument("--caption", choices=["default", "hindi", "hinglish", "english"], default="default",
                    help="caption language: on-screen subtitles and the post caption")
    ap.add_argument("--instructions", help="extra instructions for the writer (any video type)")
    ap.add_argument("--news-content", help="news video from this article text (pasted) instead of a link")
    ap.add_argument("--news-script", help="news video from your own narration (text or a .txt file)")
    ap.add_argument("--podcast", action="store_true", help="two-host podcast reel; the LLM writes it")
    ap.add_argument("--podcast-topic", help="--podcast about this topic")
    ap.add_argument("--podcast-content", help="--podcast from these notes/article")
    ap.add_argument("--podcast-script", help="--podcast from your own lines")
    ap.add_argument("--podcast-file", type=Path, help="podcast reel from a saved podcast spec JSON (bundle)")
    ap.add_argument("--urls", nargs="*", help=argparse.SUPPRESS)   # roundup stories (second language of --lang both)
    ap.add_argument("--topic", help="explainer topic instead of news, e.g. 'rate limiting'")
    ap.add_argument("--script", type=Path, help="use a ready script JSON (same schema the LLM returns)")
    ap.add_argument("--label", help="top-left pill text (default: AI NEWS / SYSTEM DESIGN)")
    ap.add_argument("--url", help="news video from this article link instead of the feeds")
    ap.add_argument("--news", metavar="TEXT", help="news request in plain words: an article link, a topic "
                    "('Gemini'), or a roundup ('roundup', 'latest 3-4 news', 'roundup: OpenAI')")
    ap.add_argument("--roundup", type=int, metavar="N", help="news roundup: N stories (2-5) in one video")
    ap.add_argument("--news-topic", help="news: only stories about this (feeds + a week of Hacker News)")
    ap.add_argument("--skip", type=int, default=0, help="news mode: skip the N top-ranked stories")
    ap.add_argument("--dry", action="store_true", help="don't record the job in posted.db")
    ap.add_argument("--rerender", metavar="JOB_ID", help="re-render out/JOB_ID from its meta.json")
    ap.add_argument("--song-spec", type=Path, help="music-video reel from a finished song + choreography spec")
    ap.add_argument("--story", action="store_true", help="history story reel; Gemini/Groq picks a new topic")
    ap.add_argument("--story-file", type=Path, help="history story reel from a story spec JSON")
    ap.add_argument("--plan-only", type=Path, metavar="DIR",
                    help="write the story and save the plan (story + voice lines) to DIR, then stop (GitHub split run)")
    ap.add_argument("--series", choices=list(SERIES_LOG), default="gumnaam",
                    help="story series: gumnaam = forgotten true history (Gumnaam Kahaniyan); otherside = a famous "
                         "tale retold funny from a side character's point of view (Ulti Kahani)")
    ap.add_argument("--story-topic", help="--story about this topic")
    ap.add_argument("--story-content", help="--story using only these notes/article (text or a .txt file)")
    ap.add_argument("--story-script", help="--story from your own script (text or a .txt file), wording kept")
    ap.add_argument("--bubble-style", choices=["side", "top"], help="dialogue bubbles beside or above the speaker")
    ap.add_argument("--learn", action="store_true", help="system-design learning reel; the LLM picks a topic")
    ap.add_argument("--learn-topic", help="--learn about this topic")
    ap.add_argument("--learn-content", help="--learn from these notes/article (text or a .txt file)")
    ap.add_argument("--learn-script", help="--learn from your own script (text or a .txt file)")
    ap.add_argument("--learn-file", type=Path, help="learning reel from a lesson spec JSON")
    ap.add_argument("--from-job", type=Path, help="re-render a story from a saved job folder (uses its bundle/: "
                                                  "story + images + voices; only changed parts are regenerated)")
    args = ap.parse_args()
    _from_kind(args)
    # Hinglish / English captions: Hindi narration says numbers in English ("forty-eight hours", not अड़तालीस)
    config.NUM_EN = args.caption in ("hinglish", "english")
    (config.OUT / "jobs.txt").unlink(missing_ok=True)
    if args.lang != "both":
        make(args)
        return
    # both languages: Hindi first, then English about the very same subject. Any error stops the run.
    import copy
    from concurrent.futures import ThreadPoolExecutor
    a_hi, a_en = copy.deepcopy(args), copy.deepcopy(args)
    a_hi.lang, a_en.lang = "hi", "en"
    job_hi = write(a_hi)
    _same_subject(a_en, (job_hi[1], job_hi[2]))

    def write_en():   # its own thread (and its own config.LANG): the Hindi video is voiced and rendered meanwhile
        config.thread_lang("en")
        return write(a_en)
    pool = ThreadPoolExecutor(max_workers=1)
    fut_en = pool.submit(write_en)
    try:
        produce(a_hi, *job_hi)
        produce(a_en, *fut_en.result())
    finally:
        pool.shutdown(wait=False, cancel_futures=True)


def _from_kind(args) -> None:
    """--kind/--mode/--text -> the older per-type flags."""
    k, m, t = args.kind, args.mode, _text_arg(args.text.strip()) if args.text.strip() else ""
    if not k:
        return
    if m == "auto" and t:     # text given without a mode: treat it as the topic (news: link / topic / roundup)
        m = args.mode = "topic"
    if m == "instructions":
        args.instructions = t
    if k == "story":
        args.story = True
        args.story_topic, args.story_content, args.story_script = (t if m == x else None for x in ("topic", "content", "script"))
    elif k == "learn":
        args.learn = True
        args.learn_topic, args.learn_content, args.learn_script = (t if m == x else None for x in ("topic", "content", "script"))
    elif k == "podcast":
        if t.lstrip().startswith("{") or t.strip().endswith(".json"):   # a ready podcast script (file or pasted)
            if t.lstrip().startswith("{"):          # pasted script JSON
                f = config.OUT / "_podcast_input.json"
                f.parent.mkdir(parents=True, exist_ok=True)
                f.write_text(t)
                t = str(f)
            args.script = Path(t.strip())
            return
        args.podcast = True
        args.podcast_topic, args.podcast_content, args.podcast_script = (t if m == x else None for x in ("topic", "content", "script"))
    elif k == "news":
        if m in ("topic", "instructions"):
            args.news = t              # link / topic / roundup words (instructions: roundup + link detection)
        elif m == "content":
            args.news_content = t
        elif m == "script":
            args.news_script = t


def _same_subject(a, first: tuple[str, dict]) -> None:
    """Second language of --lang both: make it about exactly what the first video was about."""
    _, meta = first
    a._second = True
    if meta["mode"] == "news":
        urls = [s["url"] for s in meta.get("stories") or [] if s.get("url")]
        if len(urls) > 1:
            a.urls = urls
        elif urls:
            a.url = urls[0]
        a.news = None
        return
    topic = meta["story"]["title"]
    kind = (meta.get("story_spec") or {}).get("_kind")
    if a.story_file or a.learn_file or a.script:
        return
    if kind == "learn" and not (a.learn_content or a.learn_script):
        a.learn_topic = a.learn_topic or topic
    elif kind == "podcast" and not (a.podcast_content or a.podcast_script):
        a.podcast_topic = a.podcast_topic or topic
    elif kind is None and a.story and not (a.story_content or a.story_script):
        a.story_topic = a.story_topic or topic


def make(args):
    """Make one video. Returns (job_id, meta), or None for song reels."""
    job = write(args)
    if job and args.plan_only:
        return save_plan(args.plan_only, *job)
    return produce(args, *job) if job else None


def save_plan(plan: Path, wd, job_id, meta, t0):
    """--plan-only: write the story and stop. Saves what the other GitHub jobs need: story.json (the final job renders
    it with --story-file) and voice_jobs.json (the Indic Parler lines; voice jobs each make a share of them)."""
    plan.mkdir(parents=True, exist_ok=True)
    config.LANG = meta.get("lang", config.LANG)
    (plan / "story.json").write_text(json.dumps(meta["story_spec"], indent=2, ensure_ascii=False))
    _, jobs = tts.parler_lines(meta["script"]["scenes"])
    for j in jobs:
        j["out"] = Path(j["out"]).name                  # each machine writes into its own out/_cache/voice/
    (plan / "voice_jobs.json").write_text(json.dumps(jobs, indent=1, ensure_ascii=False))
    (plan / "lang.txt").write_text(config.LANG + "\n")
    shutil.rmtree(wd, ignore_errors=True)                 # nothing rendered in this job
    print(f"  plan saved to {plan}: {len(jobs)} voice lines")
    return None


def write(args):
    """Stage 1: pick the subject and write the script (+ meta.json). Returns (wd, job_id, meta, t0), or None for
    song reels (made completely here)."""
    t0 = time.time()
    con = news.db()
    stamp = datetime.now().strftime("%Y%m%d-%H%M")

    if args.song_spec:
        from src import songreel
        spec = json.loads(args.song_spec.read_text())
        config.LANG = args.lang or spec.get("lang", config.LANG)
        job_id = f"{stamp}-{config.LANG}-{slug(spec.get('title', 'song'))}"
        wd = config.OUT / job_id
        wd.mkdir(parents=True, exist_ok=True)
        sc, voice = songreel.build(spec, wd)
        print("\nRendering…")
        video, credit = render.render(sc, voice, "", wd, seed=job_id, label=sc["label"], mood="fun")
        caption = f"{sc['caption'].strip()}\n\n{' '.join(sc['hashtags'])}"
        (wd / "caption.txt").write_text(caption + "\n")
        (wd / "meta.json").write_text(json.dumps({"job_id": job_id, "mode": "song", "spec": spec, "script": sc},
                                                 indent=2, ensure_ascii=False, default=str))
        for p in wd.iterdir():
            if p.name.startswith("seg_") or p.name in {"video.mp4", "segs.txt", "sfx.wav", "silence.wav"}:
                p.unlink()
        print(f"\n✅ {video}  (built in {time.time() - t0:.0f}s)")
        return None

    if args.rerender:
        wd = config.OUT / args.rerender
        meta = json.loads((wd / "meta.json").read_text())
        config.LANG = args.lang or meta.get("lang", config.LANG)
        job_id = args.rerender
    else:
        if args.lang:
            config.LANG = args.lang
        if args.from_job:  # restore the saved bundle into the caches, then render from its story outline
            b = args.from_job / "bundle" if (args.from_job / "bundle").exists() else args.from_job
            for sub in ("ai", "voice"):
                for f in (b / "cache" / sub).glob("*"):
                    dst = config.OUT / "_cache" / sub / f.name
                    dst.parent.mkdir(parents=True, exist_ok=True)
                    if not dst.exists():
                        shutil.copy2(f, dst)
            spec_file = b / "story.json"
            kind = json.loads(spec_file.read_text()).get("_kind")
            if kind == "learn":
                args.learn_file = spec_file
            elif kind == "podcast":
                args.podcast_file = spec_file
            else:
                args.story_file = spec_file
            print(f"Re-rendering from {b} (reusing saved images and voices)")
        if args.podcast or args.podcast_topic or args.podcast_content or args.podcast_script or args.podcast_file:
            from src import podcast as pod
            if args.podcast_file:
                spec = json.loads(args.podcast_file.read_text())
            else:
                spec = write_learn(args.podcast_topic, _text_arg(args.podcast_content), _text_arg(args.podcast_script),
                                   args.instructions, podcast=True)
            spec["_kind"] = "podcast"
            sc = script.validate(pod.build_spec(spec, config.LANG))
            sc["provider"] = spec.get("_provider", "file")
            meta = {"mode": "topic", "story": {"title": sc["topic"], "url": "", "source": "", "image": ""},
                    "label": args.label or sc["label"], "mood": "learn", "story_spec": spec}
        elif args.learn or args.learn_topic or args.learn_content or args.learn_script or args.learn_file:
            from src import learnreel
            if args.learn_file:
                spec = json.loads(args.learn_file.read_text())
            else:
                spec = write_learn(args.learn_topic, _text_arg(args.learn_content), _text_arg(args.learn_script),
                                   args.instructions)
            spec["_kind"] = "learn"
            sc = script.validate(learnreel.build(spec))
            sc["provider"] = spec.get("_provider", "file")
            meta = {"mode": "topic", "story": {"title": sc["topic"], "url": "", "source": "", "image": ""},
                    "label": args.label or sc["label"], "mood": "learn", "story_spec": spec}
        elif args.story or args.story_file:
            from src import storyreel
            if args.story_file:
                story = json.loads(args.story_file.read_text())
            else:
                story = write_story(args.story_topic, _text_arg(args.story_content), _text_arg(args.story_script),
                                    args.instructions, args.series)
            done = json.loads(STORIES.read_text()) if STORIES.exists() else []
            recent = {t for d in done[-3:] for t in d.get("music", [])}   # don't reuse the last 3 videos' music
            if story.get("style") == "world":   # code-drawn animated world (+ a few AI pictures)
                sc = script.validate(storyreel.build_world(story, recent, config.LANG))
            else:
                sc = script.validate(storyreel.build(story, recent, args.bubble_style, config.LANG))
            sc["provider"] = story.get("_provider", "file")
            meta = {"mode": "topic", "story": {"title": sc["topic"], "url": "", "source": "", "image": ""},
                    "label": args.label or sc["label"], "mood": "history", "story_spec": story}
        elif args.script or args.topic:
            if args.script:
                sc = json.loads(args.script.read_text())
                if "song" not in sc:
                    sc = script.validate(sc)
                sc.setdefault("hashtags", [])
                sc["provider"] = "file"
                topic = sc.get("topic") or sc["title"]
            else:
                print(f"Writing explainer: {args.topic}")
                sc = script.write_topic_script(args.topic)
                topic = args.topic
            meta = {"mode": "topic", "story": {"title": topic, "url": "", "source": "", "image": ""},
                    "label": args.label or sc.get("label") or config.env("TOPIC_LABEL", "SYSTEM DESIGN"),
                    "mood": sc.get("mood", "topic")}
        else:
            req = news.parse_request(args.news) if args.news else {}
            url = (args.url or req.get("url") or "").strip()
            if url and not url.lower().startswith(("http://", "https://")):
                print(f"  ! --url is not a link ({url[:60]!r}); using today's top story instead")
                url = ""
            topic = args.news_topic or req.get("topic", "")
            n_round = (args.roundup if (args.roundup or 0) > 1 else 0) or (req.get("n", 4) if req.get("roundup") else 0)
            from src import article
            user_text = _text_arg(args.news_content) or _text_arg(args.news_script)
            if user_text and not url:       # pasted article text or the user's own narration, no feed / link
                first = next((l.strip() for l in user_text.splitlines() if l.strip()), "News")
                story = news.Story(title=first[:90].rstrip(".") if args.news_content else "", url="", source="",
                                   published=time.time(), body=user_text if args.news_content else "")
                stories = [story]
                print("\nWriting script from your " + ("article text…" if args.news_content else "script…"))
                sc = script.write_script(story, args.instructions, None if args.news_content else user_text)
                if not story.title:
                    story.title = sc["title"]
                article.attach(sc, story)
            elif args.urls:                  # the same roundup in a second language
                stories = [s for s in (news.story_from_url(u) for u in args.urls) if s]
                if len(stories) < 2:
                    sys.exit("No video made: could not re-read the roundup's articles")
                print("\nWriting script…")
                sc = script.write_roundup(stories, args.instructions)
                article.attach_many(sc, stories)
                story = stories[0]
            elif n_round and not url:
                stories = news.pick_stories(con, n=max(2, min(5, n_round)), topic=topic)
                if len(stories) < 2:
                    sys.exit("No video made: fewer than 2 readable fresh stories" + (f" about '{topic}'" if topic else ""))
                print("\nRoundup:\n" + "\n".join(f"  {k + 1}. {s.title}  [{s.source}]" for k, s in enumerate(stories)))
                print("\nWriting script…")
                sc = script.write_roundup(stories, args.instructions)
                article.attach_many(sc, stories)
                story = stories[0]
            else:
                story = news.story_from_url(url) if url else news.pick_story(con, skip=args.skip, topic=topic)
                if not story:
                    sys.exit("No video made: " + ("could not read that article" if url else
                             f"no fresh readable story about '{topic}'" if topic else "no fresh readable news story"))
                stories = [story]
                print(f"\nStory: {story.title}\n  {story.source} — {story.url}\n  also in: {story.also_in}")
                print("\nWriting script…")
                sc = script.write_script(story, args.instructions)
                article.attach(sc, story)
            sc.setdefault("track", config.env("NEWS_TRACK", "Voxel Revolution"))   # the AI-news sound
            if config.LANG == "en" and config.env("NEWS_VOICE", "chatterbox") == "chatterbox":
                for scn in sc["scenes"]:   # human-sounding narrator: Chatterbox cloned from Sadachbia
                    scn.setdefault("chatterbox", {"ref": "assets/voices/host_m.wav"})
            if config.LANG == "hi" and config.env("NEWS_VOICE_HI", "parler") == "parler":
                for scn in sc["scenes"]:   # same Indic Parler voices as the stories (edge-tts Swara stays the fallback)
                    scn.setdefault("parler", NEWS_PARLER_HI)
            roundup = len(stories) > 1
            meta = {"mode": "news",
                    "story": {"title": sc["title"] if roundup else story.title, "url": story.url,
                              "source": "" if roundup else story.source,
                              "also_in": story.also_in, "image": story.image, "images": story.images,
                              "info": story.info},
                    "stories": [{"title": s.title, "url": s.url, "source": s.source} for s in stories],
                    "label": args.label or config.BRAND_LABEL}
        # caption language (subtitles + post caption) is applied in produce(), while the voice is being made
        job_id = f"{stamp}-{config.LANG}-{slug(meta['story']['title'])}"
        wd = config.OUT / job_id
        wd.mkdir(parents=True, exist_ok=True)
        meta |= {"job_id": job_id, "lang": config.LANG, "script": sc,
                 "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        (wd / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))
    return wd, job_id, meta, t0


def produce(args, wd, job_id, meta, t0):
    """Stage 2: voice, render, caption, bookkeeping. Images and music are fetched in the background while the
    lines are voiced (voicing is CPU-bound, fetching is network-bound)."""
    from concurrent.futures import ThreadPoolExecutor
    config.LANG = meta.get("lang", config.LANG)
    con = news.db()
    sc = meta["script"]
    if sc.get("style") == "podcast":
        from src import podcast
        podcast.prepare(sc)
    pool = ThreadPoolExecutor(max_workers=2)
    pre = pool.submit(render.prefetch, sc, wd, job_id, meta["story"].get("image", ""))
    cap_job = None
    if args.caption != "default" and sc.get("caption_mode") != args.caption:
        from src import captions        # only changes subtitles + post caption, never the spoken lines
        cap_job = pool.submit(captions.apply, sc, args.caption, config.LANG)
    print(f"\nVoicing ({config.VOICES[config.LANG]})…")
    if sc.get("song"):
        from src import sing
        voice = sing.make(sc, wd)
    else:
        voice = tts.synth_scenes(sc["scenes"], wd)
    pre.result()
    if cap_job:
        cap_job.result()
    pool.shutdown()
    print("\nRendering…")
    video, credit = render.render(sc, voice, meta["story"]["source"], wd, seed=job_id,
                                  label=args.label or meta["label"], article_img=meta["story"].get("image", ""),
                                  mood=meta.get("mood") or ("topic" if meta["mode"] == "topic" else "news"))

    # never publish an @handle the AI made up (the channel handle comes only from HANDLE in .env)
    cap = "\n".join(l for l in sc["caption"].strip().splitlines() if "@" not in l).strip()
    if config.HANDLE:
        cap += f"\n\nFollow {config.HANDLE}"
    caption = f"{cap}\n\n{' '.join(sc['hashtags'])}"
    if credit:
        caption += f"\n\n{credit}"
    (wd / "caption.txt").write_text(caption + "\n")
    meta["duration"] = round(sum(v["dur"] for v in voice), 2)
    meta["video"] = str(video.relative_to(config.ROOT))
    (wd / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))

    for p in wd.iterdir():  # tidy intermediates (keep image_N.jpg for re-renders)
        if p.name.startswith(("seg_", "scene_")) or p.name in {"video.mp4", "segs.txt", "sfx.wav"}:
            p.unlink()

    if meta["mode"] == "news" and not args.dry and not args.rerender:
        for k, st in enumerate(meta.get("stories") or [meta["story"]]):   # every story used is now "posted"
            con.execute(
                "INSERT OR REPLACE INTO jobs (job_id, created_at, title, url, title_key, source, status, video) "
                "VALUES (?, datetime('now'), ?, ?, ?, ?, 'rendered', ?)",
                (job_id if k == 0 else f"{job_id}#{k}", st["title"], st["url"], news.title_key(st["title"]),
                 st["source"], meta["video"]),
            )
        con.commit()

    if os.environ.get("FRAME_CHECK") == "1":      # off by default: Gemini looks for glitches, scene by scene (report only)
        from src import framecheck
        try:
            res = framecheck.check(wd / "final.mp4", scenes=framecheck.job_scenes(wd))
        except Exception as e:  # noqa: BLE001 - a failed check never stops a finished video
            res = {"ok": None, "error": str(e)[:300]}
        (wd / "framecheck.json").write_text(json.dumps(res, indent=2, ensure_ascii=False))
        print(f"  frame check: {'ok' if res['ok'] else res.get('error') or res['issues']}")

    fallback, report = tts.voice_report(voice, sc["scenes"]) if not sc.get("song") else (False, "")
    if report:
        (wd / "VOICE_REPORT.txt").write_text(report)
        (config.OUT / "voice_status.txt").write_text("fallback\n" if fallback else "ok\n")
        (wd / "voice_status.txt").write_text("fallback\n" if fallback else "ok\n")
        print("\n" + report.split("\n\n")[0])
    if meta.get("story_spec"):  # project bundle: everything needed to re-render this video later
        from src import visuals
        b = wd / "bundle"
        (b / "cache" / "ai").mkdir(parents=True, exist_ok=True)
        (b / "cache" / "voice").mkdir(parents=True, exist_ok=True)
        (b / "story.json").write_text(json.dumps(meta["story_spec"], indent=2, ensure_ascii=False))
        (b / "script.json").write_text(json.dumps(sc, indent=2, ensure_ascii=False, default=str))
        for f in visuals.USED:
            shutil.copy2(f, b / "cache" / "ai" / Path(f).name)
        for f in tts.USED:
            shutil.copy2(f, b / "cache" / "voice" / Path(f).name)
        print(f"  bundle saved: {len(visuals.USED)} images, {len(tts.USED)} voice lines")
    (config.OUT / "latest.txt").write_text(job_id + "\n")   # the GitHub upload step reads this (every video type)
    with (config.OUT / "jobs.txt").open("a") as f:            # every video made by this run (--lang both: two)
        f.write(job_id + "\n")
    if meta.get("story_spec") and not args.rerender and not args.from_job and not getattr(args, "_second", False):
        log = (LEARN_DONE if meta["story_spec"].get("_kind") in ("learn", "podcast")
               else SERIES_LOG.get(meta["story_spec"].get("_series"), STORIES))
        done = json.loads(log.read_text()) if log.exists() else []
        done.append({"topic": meta["story"]["title"], "job_id": job_id,
                     "date": datetime.now(timezone.utc).date().isoformat(),
                     "music": [c["track"] for c in sc.get("soundtrack", [])]})
        config.DATA.mkdir(exist_ok=True)
        log.write_text(json.dumps(done, indent=2, ensure_ascii=False))
    print(f"\n✅ {video}  ({meta['duration']}s, built in {time.time() - t0:.0f}s)")
    print(f"Title: {sc['title']}\n\n{caption}")
    return job_id, meta


if __name__ == "__main__":
    try:
        main()
    except SystemExit as e:
        import os
        if isinstance(e.code, str) and os.environ.get("GITHUB_ACTIONS"):
            print(f"::error title=Video not made::{e.code.strip()[:900]}")
        raise
    except KeyboardInterrupt:
        raise
    except Exception as e:   # stop with the real error (no backup voices / images); GitHub shows it at the top
        import os
        import traceback
        traceback.print_exc()
        msg = f"{type(e).__name__}: {e}".replace("\n", " ")[:900]
        if os.environ.get("GITHUB_ACTIONS"):
            print(f"::error title=Video not made::{msg}")
        sys.exit(f"\nFAILED: {msg}")
