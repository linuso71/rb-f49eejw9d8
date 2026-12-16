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
LEARN_DONE = config.DATA / "learn_topics.json"


def _text_arg(v: str | None) -> str | None:
    """A CLI value may be literal text or a path to a text file."""
    if not v:
        return None
    p = Path(v)
    return p.read_text() if len(v) < 300 and p.exists() and p.is_file() else v


def write_story(topic: str | None = None, content: str | None = None, script_text: str | None = None) -> dict:
    """Ask the LLM for a story (spec format of src/storyreel.py): auto-picked, about a topic, from content, or
    from the user's own script."""
    from src import storyreel
    done = json.loads(STORIES.read_text()) if STORIES.exists() else []
    prompt = storyreel.story_prompt([d["topic"] for d in done], topic, content, script_text)
    for name in [p for p in config.LLM_ORDER if p in script.PROVIDERS]:
        for attempt in range(3):
            try:
                raw = script.PROVIDERS[name](prompt)
                raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M)
                story = storyreel.normalize(json.loads(raw))   # coerce odd shapes, raise if unusable
                assert 6 <= len(story["scenes"]) <= 16 and story.get("characters") and story.get("photos")
                storyreel.build(story)                            # dry-run the layout: catch problems now
                story["_provider"] = name
                print(f"  story by {name}: {story.get('topic')} ({len(story['scenes'])} scenes)")
                return story
            except Exception as e:
                print(f"  ! {name} attempt {attempt + 1}: {str(e)[:200]}")
                if "not set" in str(e):
                    break
    raise RuntimeError("no LLM could write a story (set GEMINI_API_KEY or GROQ_API_KEY)")


def write_learn(topic: str | None = None, content: str | None = None, script_text: str | None = None) -> dict:
    """Ask the LLM for a system-design lesson spec (src/learnreel.py format)."""
    from src import learnreel
    done = json.loads(LEARN_DONE.read_text()) if LEARN_DONE.exists() else []
    prompt = learnreel.prompt([d["topic"] for d in done], topic, content, script_text, config.LANG)
    for name in [p for p in config.LLM_ORDER if p in script.PROVIDERS]:
        for attempt in range(3):
            try:
                raw = script.PROVIDERS[name](prompt)
                raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M)
                spec = json.loads(raw)
                script.validate(learnreel.build(spec))          # dry-run the layout: catch problems now
                spec["_kind"], spec["_provider"] = "learn", name
                print(f"  lesson by {name}: {spec.get('topic')} ({len(spec['scenes'])} scenes)")
                return spec
            except Exception as e:
                print(f"  ! {name} attempt {attempt + 1}: {str(e)[:200]}")
                if "not set" in str(e):
                    break
    raise RuntimeError("no LLM could write a lesson (set GEMINI_API_KEY or GROQ_API_KEY)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--lang", choices=["en", "hi"], help="narration language (default from LANG_MODE)")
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
        return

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
            if json.loads(spec_file.read_text()).get("_kind") == "learn":
                args.learn_file = spec_file
            else:
                args.story_file = spec_file
            print(f"Re-rendering from {b} (reusing saved images and voices)")
        if args.learn or args.learn_topic or args.learn_content or args.learn_script or args.learn_file:
            from src import learnreel
            if args.learn_file:
                spec = json.loads(args.learn_file.read_text())
            else:
                spec = write_learn(args.learn_topic, _text_arg(args.learn_content), _text_arg(args.learn_script))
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
                story = write_story(args.story_topic, _text_arg(args.story_content), _text_arg(args.story_script))
            done = json.loads(STORIES.read_text()) if STORIES.exists() else []
            recent = {t for d in done[-3:] for t in d.get("music", [])}   # don't reuse the last 3 videos' music
            sc = script.validate(storyreel.build(story, recent, args.bubble_style))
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
            n_round = args.roundup or (req.get("n", 4) if req.get("roundup") else 0)
            from src import article
            if n_round and not url:
                stories = news.pick_stories(con, n=max(2, min(5, n_round)), topic=topic)
                if len(stories) < 2:
                    sys.exit("No video made: fewer than 2 readable fresh stories" + (f" about '{topic}'" if topic else ""))
                print("\nRoundup:\n" + "\n".join(f"  {k + 1}. {s.title}  [{s.source}]" for k, s in enumerate(stories)))
                print("\nWriting script…")
                sc = script.write_roundup(stories)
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
                sc = script.write_script(story)
                article.attach(sc, story)
            sc.setdefault("track", config.env("NEWS_TRACK", "Voxel Revolution"))   # the AI-news sound
            if config.LANG == "en" and config.env("NEWS_VOICE", "chatterbox") == "chatterbox":
                for scn in sc["scenes"]:   # human-sounding narrator: Chatterbox cloned from Sadachbia
                    scn.setdefault("chatterbox", {"ref": "assets/voices/host_m.wav"})
            roundup = len(stories) > 1
            meta = {"mode": "news",
                    "story": {"title": sc["title"] if roundup else story.title, "url": story.url,
                              "source": "" if roundup else story.source,
                              "also_in": story.also_in, "image": story.image, "images": story.images,
                              "info": story.info},
                    "stories": [{"title": s.title, "url": s.url, "source": s.source} for s in stories],
                    "label": args.label or config.BRAND_LABEL}
        job_id = f"{stamp}-{config.LANG}-{slug(meta['story']['title'])}"
        wd = config.OUT / job_id
        wd.mkdir(parents=True, exist_ok=True)
        meta |= {"job_id": job_id, "lang": config.LANG, "script": sc,
                 "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        (wd / "meta.json").write_text(json.dumps(meta, indent=2, ensure_ascii=False))

    sc = meta["script"]
    if sc.get("style") == "podcast":
        from src import podcast
        podcast.prepare(sc)
    print(f"\nVoicing ({config.VOICES[config.LANG]})…")
    if sc.get("song"):
        from src import sing
        voice = sing.make(sc, wd)
    else:
        voice = tts.synth_scenes(sc["scenes"], wd)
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

    fallback, report = tts.voice_report(voice, sc["scenes"]) if not sc.get("song") else (False, "")
    from src import visuals as _v
    if report and _v.BACKUP:  # images from the backup generator are lower quality: say so loudly
        fallback = True
        report = report.replace("VOICE REPORT\n", "VOICE REPORT\nIMAGES: %d new image(s) came from the BACKUP generator "
                                "(Cloudflare unavailable or out of daily allowance) - check characters\n" % len(_v.BACKUP), 1)
    if report:
        (wd / "VOICE_REPORT.txt").write_text(report)
        (config.OUT / "voice_status.txt").write_text("fallback\n" if fallback else "ok\n")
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
    if meta.get("story_spec") and not args.rerender and not args.from_job:
        log = LEARN_DONE if meta["story_spec"].get("_kind") == "learn" else STORIES
        done = json.loads(log.read_text()) if log.exists() else []
        done.append({"topic": meta["story"]["title"], "job_id": job_id,
                     "date": datetime.now(timezone.utc).date().isoformat(),
                     "music": [c["track"] for c in sc.get("soundtrack", [])]})
        config.DATA.mkdir(exist_ok=True)
        log.write_text(json.dumps(done, indent=2, ensure_ascii=False))
    print(f"\n✅ {video}  ({meta['duration']}s, built in {time.time() - t0:.0f}s)")
    print(f"Title: {sc['title']}\n\n{caption}")


if __name__ == "__main__":
    main()
