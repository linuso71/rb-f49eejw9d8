# reels-bot

Trending AI/tech news → 30–45 s vertical video (1080×1920) for Instagram Reels / YouTube Shorts. ₹0 to run.

```
news (RSS) → script (Gemini → Groq → offline template) → voice (edge-tts, word timings)
          → visuals (gradient or Pexels B-roll + headline cards) → ffmpeg → out/<job>/final.mp4
```

## Run locally

Needs `ffmpeg` and [`uv`](https://docs.astral.sh/uv/).

```bash
cp .env.example .env          # add GEMINI_API_KEY / GROQ_API_KEY, HANDLE
uv run generate.py --dry      # make a reel without marking the story as used
uv run generate.py            # make a reel and log it in data/posted.db
uv run generate.py --skip 1   # use the 2nd-best story
uv run generate.py --rerender <job_id>   # re-voice + re-render after tweaking the look
uv run generate.py --lang hi                              # Hindi narration + Devanagari captions
uv run generate.py --topic "rate limiting"                # explainer instead of news (needs an LLM key)
uv run generate.py --script scripts/consistent-hashing.en.json   # explainer from a hand-written script
```

Output per job in `out/<job_id>/`: `final.mp4`, `cover.jpg`, `caption.txt` (caption + hashtags), `meta.json` (story, script, title), `captions.ass`.

## Landscape slide videos (YouTube long-form)

A separate pipeline for 16:9 videos made of narrated PPT-style screens (items build in on cue words):

```bash
uv run deck.py scripts/deck/goal-system.en.json            # full video
uv run deck.py scripts/deck/goal-system.en.json --stills   # each slide's finished look as PNG (no voice, fast)
uv run deck.py scripts/deck/goal-system.en.json --only 5-9 # just slides 5..9
```

English decks are voiced by Chatterbox (`"chatterbox": {"ref": "assets/voices/host_m.wav"}`; word timings from
faster-whisper), other languages by edge-tts. Output in `out/<date>-deck-.../`: `final.mp4` (1920×1080),
`thumbnail.jpg`, `subtitles.srt`, `description.txt` (with YouTube chapters + music credit), `meta.json`.
Slide and block format: top of `src/deck.py`.

## Tuning

Everything is in `.env` (see `.env.example`): niche, language (Hinglish works), voice, speed, length,
handle, brand label, music level, visual style. Drop your own `.mp3` tracks into `assets/music/` —
otherwise a generated royalty-free synth bed is used.

| File | What |
|---|---|
| `src/news.py` | feeds, ranking (multi-source + relevance − age − junk), dedupe in SQLite |
| `src/script.py` | LLM prompt + JSON validation; provider order via `LLM_ORDER` |
| `src/tts.py` | edge-tts with per-word timestamps |
| `src/visuals.py` | scene images (article / Pexels / AI via Pollinations, cached), plates, hook card, overlay |
| `src/render.py` | Ken Burns + punch-in segments, hook slam, big karaoke captions (ASS), whoosh/impact SFX, ducked music, −14 LUFS |
| `src/music.py` | generated music bed + SFX (royalty-free) |

## GitHub Actions

`.github/workflows/generate.yml` runs 3×/day (08:00, 14:00, 20:00 IST), uploads the reel as a workflow
artifact and commits `data/posted.db`. Set repo **secrets** `GEMINI_API_KEY`, `GROQ_API_KEY`,
(optional) `PEXELS_API_KEY`, and repo **variables** `HANDLE`, `BRAND_LABEL`.

Not built yet: R2 upload, Telegram approval, Instagram + YouTube publishing.

Fonts: Anton and Montserrat (SIL OFL, licenses in `assets/fonts/`).
