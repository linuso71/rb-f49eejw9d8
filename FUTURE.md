# Future features

Ideas and planned work that are not built yet. Move an item to "Done" (or delete it) when it ships.

## Scheduling and reliability

- **Cloudflare Worker trigger for the daily run.** GitHub's free `schedule` is best effort: around 00:00 UTC
  (our 05:47 IST slot) it starts jobs hours late (Dec 7: 1:34 PM IST, Dec 8: 4:25 PM IST). A free Cloudflare
  Worker with a cron trigger can call the GitHub API (`workflow_dispatch`) at the exact time instead; those
  runs start within about a minute.
  - Needs: a GitHub fine-grained token (this repo only, "Actions: Read and write"), stored as a Worker secret.
  - Deploy either by pasting the Worker code in the Cloudflare dashboard, or with a Cloudflare API token that
    has "Edit Cloudflare Workers" (the current image token cannot deploy Workers).
  - After it works, remove the `schedule:` block from `daily-story.yml` so no second, late run happens.
- **Own rclone OAuth client** for Google Drive before rclone's shared client stops working.
- **Separate Google Cloud projects for the two Gemini keys.** Gemini limits are per project, not per key, so
  a backup key in the same project adds no quota.

## Channels

- **Education channel daily schedule** (system-design-learning is manual only for now).
- **English learning videos** (deep English voice, e.g. edge Christopher).
- **AI / tech news channel upgrade:** Parler voice, Hinglish captions, a meme/screenshot visual style
  (big bold text, article headlines, reaction images).
- **Done (Dec 20): "Ulti Kahani" series** (`--series otherside`, workflow type `ulti-kahani`): famous tales
  (Panchatantra, Akbar–Birbal, Tenali Raman, epic side characters) retold funny from a side character's view, in a
  moody storybook look (`tone: "moody"`), Hindi-script captions, own topic log `data/otherside.json`.
- Ulti Kahani on a daily schedule (manual only for now).

## Podcast reels (two hosts, Chatterbox voices)

- **Built:** `style: "podcast"` (studio, two code-drawn hosts with headphones and mics, tech diagrams above,
  listener reactions) and the Chatterbox engine (Turbo, voice cloned from `assets/voices/host_m.wav` / `host_f.wav`).
  Example: `scripts/podcast/redis-persistence.en.json`.
- Gemini writer for podcast scripts (host A explains, host B asks the viewer's questions) and a
  `podcast-learning` option in the GitHub workflow (install `.chatterbox` with `tools/setup_chatterbox.sh`, cache
  `~/.cache/huggingface`; about 1–2 min per line on the free 4-core runner).
- Exact word timings for Chatterbox lines (faster-whisper alignment) so diagram cues land on the exact word.
- Hindi/Hinglish podcast: Chatterbox multilingual model or Parler voices.

## Covers

- **Built:** clickbait cover for every video (`src/cover.py`): big outlined text with a *highlighted* word,
  shocked character, circled snapshot of the video, red arrow. Gemini writes `cover_text`.
- **Done (Dec 20):** the cover character's look comes from each world story (its main human character).
- **Done (Dec 20):** Gemini picks the circled scene (`cover_scene`); the snapshot is taken from it.

## Animated world style (code-drawn, no AI images)

- **Done (Dec 20):** Gemini writes world-style stories (cast looks, places, actions and cue words; layout is done
  in code by `storyreel.build_world`) and the daily Gumnaam Kahaniyan run uses them (`STORY_STYLE=world`, falls
  back to the scrapbook style if no usable world story comes back). Framed AI pictures pop up in the sky for what
  code can't draw; they come from the shared picture library `assets/library/` (reused across videos, new ones
  committed by the workflow).
- **Done (Dec 20):** code-drawn lab, clinic, study, workshop, classroom, farm and shipyard plus 19 props
  (`src/sets.py`); AI backdrops (library kind "backdrop") for places code can't draw; richer look for every scene
  (`src/look.py`: light rays/beams, cast shadows, depth haze and blur, paper grain, glow, outlined and shaded
  characters, varied camera moves).
- **Done (Dec 20):** Gemini draws missing places in code (`src/codegen.py`): checked code only (no imports, files,
  text or hidden names), run in a separate process with no keys, no network, CPU/memory limits; Gemini scores the
  picture and good ones are saved with their code (`assets/library/code/`); otherwise an AI image as before.
- **Done (Dec 20):** missing-places list (`tools/missing_places.py`, in the GitHub run summary every Monday); the
  library counts reuses.
- **Done (Dec 20):** animal characters (`src/animals.py`): lion, tiger, dog, jackal, cow, goat, monkey, crow, ant, crocodile, hare,
  tortoise, deer and a wild elephant, with the same actions as people (talk, roar, hop, lie down…). Gemini casts them with `"animal"`.
- **Done (Dec 20):** fuller sky: a pale distant range, soft high clouds, flocks of birds, kites over villages.

## Other

- GitHub Pages website (a simple form to queue topics / scripts) and a `queue/` folder for planned videos.
- Gemini Live native-audio voices test.
- Green-screen cut-outs (`STICKER_BG=green`) as an option for white clothing.
- Instagram / YouTube auto-posting (skipped for now).
