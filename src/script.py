"""Turn a news story into a short-form video script (JSON). Providers are tried in order."""
from __future__ import annotations

import json
import re

import httpx

from . import config
from .news import Story, tokens

WORDS_PER_SEC = {"en": 2.3, "hi": 2.3}  # measured: en-IN voices are slower than US ones

LANG_RULES = {
    "en": (
        "Narration and on-screen text in simple, natural Indian English — the way a popular Indian tech "
        "YouTuber talks to friends. Short sentences, everyday words, no American slang."
    ),
    "hi": (
        "Narration and on-screen text in conversational Hindi written in Devanagari — the way a popular "
        "Indian YouTube news creator speaks (बोलचाल वाली हिंदी, not formal/शुद्ध हिंदी). Keep company, product "
        "and tech names in English (Latin script): AI, Google, OpenAI, chip, model, app, startup, data. "
        "Use the Hindi danda । to end sentences."
    ),
}

CTA = {"en": "Follow for daily AI news.", "hi": "ऐसी ही AI news के लिए follow करो।"}


def user_parts(instructions: str | None = None, user_script: str | None = None) -> str:
    """Extra prompt text for the 'instructions' and 'script' input modes (shared by the news writers)."""
    out = ""
    if user_script:
        out += ("\nUSER SCRIPT — the user wrote the narration below. Split it into the scenes, keeping their words and "
                "order (fix only obvious typos; if it is in another language than asked, translate it faithfully). "
                "Fill in all the other fields yourself.\n" + user_script[:6000] + "\n")
    if instructions:
        out += ("\nUSER INSTRUCTIONS — follow them (angle, tone, points to cover, length), as long as every fact comes "
                "from the article(s) and the JSON format is kept:\n" + instructions[:3000] + "\n")
    return out


def build_prompt(s: Story, instructions: str | None = None, user_script: str | None = None) -> str:
    lang = config.LANG
    words = int(config.TARGET_SECONDS * WORDS_PER_SEC[lang])
    facts = s.body or s.summary or "(only the headline is available)"
    also = f"Also covered by: {', '.join(s.also_in)}\n" if s.also_in else ""
    photos = "\n".join(f"  {k}: {im['alt'] or '(no description)'}" for k, im in enumerate(s.images)) or "  (none)"
    return f"""You write viral 9:16 short videos (Instagram Reels / YouTube Shorts) for an Indian {config.NICHE} channel.
LANGUAGE: {LANG_RULES[lang]}{config.numbers_rule(lang)}

STORY
Headline: {s.title}
Source: {s.source}
{also}Article:
{facts[:5000]}

Write a {config.TARGET_SECONDS}-second script: about {words} spoken words total (hard max {words + 15}), 5–7 scenes.

THE HOOK (scene 1) decides everything. Viewers swipe in 1.5 seconds.
- Lead with the single most surprising, specific or high-stakes fact in the article — a number, a conflict, a reversal, a consequence for the viewer.
- Max 14 words. Spoken like you're telling a friend something shocking.
- Good patterns: "X just did Y — and nobody's talking about it." / "This could change how you Z." / "X says Y. The evidence says otherwise." / a direct question with stakes.
- Banned: "In today's video", "Hey guys", "Did you know", "Welcome back", repeating the headline word-for-word.
- "hook_text": 2–5 word ON-SCREEN version of the hook — huge, punchy, ALL CAPS for English. Different wording from the narration. Wrap the ONE key word in *stars* (it gets a yellow box), e.g. "AI NOW *CONTROLS* YOUR MAC".
- "cover_text": THUMBNAIL text, 3–6 words, clickbait but TRUE (a shocking claim, a big number, a "nobody tells you" angle). Hindi videos: Hinglish in Roman letters. Wrap the ONE most clickable word in *stars*, e.g. "Redis *100x* fast kaise?".

BODY (scenes 2…n-1): what happened → the key detail → why it matters to the viewer → what happens next.
- EVERY scene must add NEW information. Never restate the hook, headline or a previous scene.
- Use ONLY facts from the article. No invented numbers, quotes, dates, names. If unsure, stay general.
- Write numbers the way they're spoken ("2 billion dollars", not "$2B").

LAST SCENE: one sharp takeaway or question for the viewer, then exactly: "{CTA[lang]}"
{user_parts(instructions, user_script)}
SHOW THE REAL ARTICLE AND REAL PHOTOS (viewers trust what they can see):
- "quote": on 2–3 key scenes (never the hook, never the last scene), ONE sentence copied EXACTLY, character for
  character, from the Article above that proves what this scene says. The video shows the article page there and
  highlights it. Other scenes: null.
- "highlight": 2–6 words copied exactly from that quote, the part to mark with a yellow highlighter.
- "photo": the number of the ARTICLE PHOTO that fits this scene, or null. Prefer real photos for the hook.
- "wiki": for scenes about a real company, product or person: its exact English Wikipedia article title
  ("WhatsApp", "Sundar Pichai", "Nvidia"), shown as a real photo/logo. Otherwise null.
ARTICLE PHOTOS:
{photos}

For EVERY scene also give:
- "image": a 2–4 word ENGLISH stock-photo search, concrete and visual ("server room", "person coding at night", "courtroom gavel").
- "image_prompt": an ENGLISH prompt for an AI image that illustrates the scene: photorealistic, cinematic, vertical composition, dramatic lighting. Symbolic scenes and objects only — NO real people's faces, NO logos, NO text in the image.
- "emphasis": 1–2 words copied exactly from "say" that deserve a highlight (numbers, names, strong words).

Return ONLY this JSON:
{{
  "title": "YouTube Shorts title, max 70 chars, curiosity-driven but accurate",
  "hook_text": "...",
  "cover_text": "...",
  "scenes": [{{"say": "...", "image": "...", "image_prompt": "...", "emphasis": ["..."], "quote": null, "highlight": null, "photo": null, "wiki": null}}],
  "caption": "Instagram caption (if Hindi: Hinglish in Roman letters, NOT Devanagari): 2–3 short lines, 1–2 emojis, end with a question to drive comments",
  "hashtags": ["#ai", "... 8–12 relevant hashtags total"]
}}"""


ROUNDUP_CTA = {"en": "Follow for your daily AI news in one minute.", "hi": "रोज़ की AI news एक minute में — follow करो।"}
# fallback openers (template script only); the LLM writes its own flowing transitions
TRANSITIONS = {"en": ["First up,", "Meanwhile,", "And then,", "And finally,", "One more:"],
               "hi": ["सबसे पहले,", "उधर,", "इसके अलावा,", "और आखिर में,", "एक और खबर,"]}
TRANSITION_EXAMPLES = {
    "en": '"First up, …", "Meanwhile, over at Google, …", "But here\'s the twist — …", "That\'s not the only privacy '
          'scare today: …", "And while we\'re talking music, …", "And finally, …"',
    "hi": '"सबसे पहले बात …की", "उधर Google ने …", "और ये तो कुछ भी नहीं — …", "अब बात करते हैं …की", "और आखिर में …"',
}


def roundup_seconds(n: int) -> int:
    return 12 + 13 * n


def build_roundup_prompt(stories: list[Story], instructions: str | None = None) -> str:
    lang = config.LANG
    n = len(stories)
    secs = roundup_seconds(n)
    words = int(secs * WORDS_PER_SEC[lang])
    blocks = []
    for k, s in enumerate(stories):
        photos = "\n".join(f"    {j}: {im['alt'] or '(no description)'}" for j, im in enumerate(s.images)) or "    (none)"
        blocks.append(f"""STORY {k}
Headline: {s.title}
Source: {s.source}
Article:
{(s.body or s.summary)[:2200]}
Article photos:
{photos}""")
    return f"""You write viral 9:16 short videos (Instagram Reels / YouTube Shorts) for an Indian {config.NICHE} channel.
This video is a ROUNDUP: today's {n} biggest AI news stories in one video.
LANGUAGE: {LANG_RULES[lang]}{config.numbers_rule(lang)}

{chr(10).join(blocks)}

Write a {secs}-second script: about {words} spoken words total (hard max {words + 20}).
Scenes in this order:
1. HOOK (1 scene, "story": null): tease the most shocking of the {n} stories in max 14 words and promise the rest,
   e.g. "OpenAI just did something wild — and that's not even today's craziest AI news."
   No "In today's video", "Hey guys", "Welcome back".
2. Then EVERY story in the order given, 2 scenes each ("story": its number 0…{n - 1}):
   - first scene opens with a FLOWING TRANSITION that links it to the story before (a shared theme, a contrast, a
     "meanwhile"), then says what happened, with the most concrete detail. Like a news anchor moving between stories,
     e.g. {TRANSITION_EXAMPLES[lang]}. Every transition different.
     NEVER number the stories out loud ("Number one", "Story two", "News number three") — the screen shows the count.
   - second scene: why it matters to the viewer / what happens next.
   Each scene adds NEW information. Use ONLY facts from that story's article. No invented numbers, quotes, names.
   Write numbers the way they're spoken ("2 billion dollars", not "$2B").
3. LAST scene ("story": null): ask which story surprised them most, then exactly: "{ROUNDUP_CTA[lang]}"
{user_parts(instructions)}
- "hook_text": 2–5 word ON-SCREEN hook, huge, ALL CAPS for English, e.g. "{n} AI SHOCKS *TODAY*". Wrap the ONE key word in *stars*.
- "cover_text": THUMBNAIL text, 3–6 words, clickbait but TRUE. Hindi videos: Hinglish in Roman letters. ONE word in *stars*.

SHOW THE REAL ARTICLES AND PHOTOS:
- "quote": on at most ONE scene per story (never the hook or last scene), ONE sentence copied EXACTLY from that
  story's Article that proves the scene. Other scenes: null.
- "highlight": 2–6 words copied exactly from that quote.
- "photo": number of that story's ARTICLE PHOTO for this scene, or null. Give each story's first scene a photo if any fits.
- "wiki": for a scene about a real company, product or person: its exact English Wikipedia title, else null.

For EVERY scene also give "image" (2–4 word ENGLISH stock-photo search), "image_prompt" (ENGLISH AI-image prompt:
photorealistic, cinematic, vertical, NO real faces, NO logos, NO text) and "emphasis" (1–2 words copied exactly from "say").

Return ONLY this JSON:
{{
  "title": "YouTube Shorts title, max 70 chars, curiosity-driven but accurate",
  "hook_text": "...",
  "cover_text": "...",
  "scenes": [{{"story": null, "say": "...", "image": "...", "image_prompt": "...", "emphasis": ["..."], "quote": null, "highlight": null, "photo": null, "wiki": null}}],
  "caption": "Instagram caption (if Hindi: Hinglish in Roman letters, NOT Devanagari): one line per story with an emoji, end with a question",
  "hashtags": ["#ainews", "... 8–12 relevant hashtags total"]
}}"""


def template_roundup(stories: list[Story]) -> dict:
    scenes = [{"say": f"{len(stories)} AI stories you need to know today.", "story": None}]
    for k, s in enumerate(stories):
        opener = TRANSITIONS["en"][-2] if k == len(stories) - 1 and k > 0 else TRANSITIONS["en"][min(k, 2)]
        scenes.append({"say": f"{opener} {s.title.rstrip('.')}.", "story": k,
                       "photo": 0 if s.images else None})
    scenes.append({"say": ROUNDUP_CTA["en"], "story": None})
    for sc in scenes:
        sc.update(image="technology news", image_prompt="futuristic technology concept, cinematic", emphasis=[])
    return {"title": f"{len(stories)} AI stories today", "hook_text": f"{len(stories)} AI STORIES *TODAY*",
            "scenes": scenes, "caption": "\n".join(s.title for s in stories), "hashtags": ["#ai", "#ainews"]}


def write_roundup(stories: list[Story], instructions: str | None = None) -> dict:
    secs = roundup_seconds(len(stories))
    d = _generate(build_roundup_prompt(stories, instructions), template=lambda: template_roundup(stories),
                  extra={"target_seconds": secs})
    n = len(stories)
    for sc in d["scenes"]:     # keep "story" a valid index or None
        k = sc.get("story")
        sc["story"] = k if isinstance(k, int) and 0 <= k < n else None
        # if the writer still numbers a story out loud, swap it for a plain transition (no "Story two," reading)
        if config.LANG == "en" and sc["story"] is not None:
            last = sc["story"] == n - 1
            sc["say"] = re.sub(r"^(?:(?:News\s+)?Number|No\.|Story)\s+\w+[.!:,]?\s+",
                               "And finally, " if last else "First up, " if sc["story"] == 0 else "Meanwhile, ", sc["say"])
    d["roundup"] = n
    return d


# ---- providers -------------------------------------------------------------------

def call_gemini(prompt: str, image: bytes | None = None, json_mode: bool = True) -> str:
    """Gemini; when Google is overloaded (5xx / timeout) wait and retry, then try the lighter model.
    image: PNG bytes to look at along with the prompt. json_mode=False for plain text (e.g. code)."""
    import base64
    import time
    parts = [{"text": prompt}]
    if image is not None:
        parts.append({"inline_data": {"mime_type": "image/png", "data": base64.b64encode(image).decode()}})
    gen = {"temperature": 0.9}
    if json_mode:
        gen["responseMimeType"] = "application/json"
    if not config.GEMINI_KEYS:
        raise RuntimeError("GEMINI_API_KEY not set")
    last = None
    plan = [(model, wait, key) for key in config.GEMINI_KEYS
            for model, wait in [(config.GEMINI_MODEL, 0), (config.GEMINI_FALLBACK_MODEL, 0), (config.GEMINI_MODEL, 10),
                                (config.GEMINI_FALLBACK_MODEL, 20)]]
    dead = set()
    for model, wait, key in plan:
        if key in dead:
            continue
        time.sleep(wait)
        try:
            r = httpx.post(
                f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                headers={"x-goog-api-key": key},
                json={"contents": [{"parts": parts}], "generationConfig": gen},
                timeout=180,
            )
            if r.status_code == 429 and "quota" in r.text.lower() and len(config.GEMINI_KEYS) > 1:
                dead.add(key)   # this key's daily quota is used up: move on to the other key
                last = RuntimeError(f"Gemini key #{config.GEMINI_KEYS.index(key) + 1} out of quota")
                print(f"  ! {last}, switching key…")
                continue
            if r.status_code >= 500 or r.status_code == 429:
                last = RuntimeError(f"{model}: HTTP {r.status_code} (overloaded)")
                print(f"  ! {last}, retrying…")
                continue
            r.raise_for_status()
            return r.json()["candidates"][0]["content"]["parts"][0]["text"]
        except httpx.TimeoutException as e:
            last = e
            print(f"  ! {model}: timed out, retrying…")
    raise last or RuntimeError("gemini failed")


def call_groq(prompt: str) -> str:
    if not config.GROQ_API_KEY:
        raise RuntimeError("GROQ_API_KEY not set")
    r = httpx.post(
        "https://api.groq.com/openai/v1/chat/completions",
        headers={"Authorization": f"Bearer {config.GROQ_API_KEY}"},
        json={
            "model": config.GROQ_MODEL,
            "messages": [{"role": "user", "content": prompt}],
            "response_format": {"type": "json_object"},
            "temperature": 0.9,
        },
        timeout=120,
    )
    r.raise_for_status()
    return r.json()["choices"][0]["message"]["content"]


def template_script(s: Story) -> dict:
    """No-LLM fallback (English only): plain but factual, built from the article's own sentences."""
    text = s.body or s.summary
    title_t = tokens(s.title)
    sents, seen_t = [], [title_t]
    for x in re.split(r"(?<=[.!?])\s+", text):
        x = x.strip()
        t = tokens(x)
        if not (40 < len(x) < 200) or not t:
            continue
        if any(len(t & o) / max(1, min(len(t), len(o))) > 0.5 for o in seen_t):
            continue  # skip sentences that restate the title or each other
        sents.append(x)
        seen_t.append(t)
        if len(sents) == 4:
            break
    scenes = [{"say": s.title.rstrip(".") + ".", "photo": 0 if s.images else None}] + \
             [{"say": x, "quote": x if k < 2 else None} for k, x in enumerate(sents)] + [{"say": CTA["en"]}]
    for sc in scenes:
        sc.update(image="technology news", image_prompt="futuristic technology concept, cinematic", emphasis=[])
    return {"title": s.title[:70], "hook_text": " ".join(s.title.upper().split()[:4]), "scenes": scenes,
            "caption": f"{s.title}\n\nSource: {s.source}", "hashtags": ["#ai", "#technews", "#tech"]}


PROVIDERS = {"gemini": call_gemini, "groq": call_groq}


def validate(d: dict) -> dict:
    scenes = d.get("scenes") or []
    if not (3 <= len(scenes) <= 16):
        raise ValueError(f"bad scene count {len(scenes)}")
    for sc in scenes:
        sc["say"] = (sc.get("say") or "").strip()
        if not sc["say"]:
            raise ValueError("scene missing 'say'")
        sc["image"] = (sc.get("image") or "technology").strip()
        sc["image_prompt"] = (sc.get("image_prompt") or sc["image"]).strip()
        emph = sc.get("emphasis") or []
        sc["emphasis"] = [e for e in emph if isinstance(e, str)][:3]
    # repetition check: no two scenes saying basically the same thing
    toks = [tokens(sc["say"]) for sc in scenes]
    for i in range(len(toks)):
        for j in range(i + 1, len(toks)):
            a, b = toks[i], toks[j]
            if len(a) >= 4 and len(b) >= 4 and len(a & b) / min(len(a), len(b)) > 0.6:
                raise ValueError(f"scenes {i + 1} and {j + 1} repeat each other")
    words = sum(len(sc["say"].split()) for sc in scenes)
    max_words = int(d.get("target_seconds", config.TARGET_SECONDS) * WORDS_PER_SEC[config.LANG] * 1.5)
    if words > max_words:
        raise ValueError(f"script too long ({words} words)")
    d["hook_text"] = (d.get("hook_text") or "").strip()
    if config.LANG == "en":
        d["hook_text"] = d["hook_text"].upper()
    d["title"] = (d.get("title") or d["hook_text"]).strip()[:95]
    tags = d.get("hashtags") or []
    d["hashtags"] = [t if t.startswith("#") else f"#{t}" for t in tags if isinstance(t, str)][:15]
    d.setdefault("caption", d["title"])
    return d


TOPIC_CTA = {"en": "Follow for one system design concept every day.",
             "hi": "रोज़ एक system design concept सीखने के लिए follow करो।"}


def build_topic_prompt(topic: str) -> str:
    lang = config.LANG
    words = int(config.TARGET_SECONDS * WORDS_PER_SEC[lang])
    return f"""You make viral 9:16 educational shorts (Instagram Reels / YouTube Shorts) that teach software engineering and system design to Indian developers and students.
LANGUAGE: {LANG_RULES[lang]}{config.numbers_rule(lang)}

TOPIC: {topic}

Write a {config.TARGET_SECONDS}-second explainer: about {words} spoken words total (hard max {words + 15}), 6–8 scenes.

HOOK (scene 1): open with a concrete, relatable problem or a surprising fact — e.g. how a famous app survives a huge spike, what breaks at scale, a classic interview trap. Max 14 words. No "In today's video", "Hey guys", "Did you know".
"hook_text": 2–5 word ON-SCREEN hook, huge and punchy (ALL CAPS for English), different wording from the narration. Wrap the ONE key word in *stars* (it gets a yellow box).
"cover_text": THUMBNAIL text, 3–6 words, clickbait but TRUE (a shocking claim, a big number, a "nobody tells you" angle). Hindi videos: Hinglish in Roman letters. Wrap the ONE most clickable word in *stars*, e.g. "Redis *100x* fast kaise?".

BODY: the naive approach and why it fails → the idea, with one everyday analogy → how it works, step by step → one real-world example (only well-known, accurate facts) → the trade-off or interview tip.
- EVERY scene adds something new. Never repeat a previous scene.
- Technically accurate. Simple words. One idea per scene.

LAST SCENE: one-line takeaway, then exactly: "{TOPIC_CTA[lang]}"

For EVERY scene also give "image" (2–4 word English stock-photo search), "image_prompt" (English AI-image prompt, used only if the scene has no diagram: clean 3D render, cinematic, vertical, NO text, NO logos, NO real faces) and "emphasis" (1–2 key words copied exactly from "say").

DIAGRAMS — give most scenes an animated "diagram" that SHOWS the idea (this is what makes the video teach):
"diagram": {{"keep": false, "items": [ ... ]}}
- Area is 100×100 (x across, y down). Keep things inside 8–92. y≈5 is a good title row.
- Item types: box(label), server(label), db(label), user(label), cloud(label), dot(label, small), ring(x,y,r — r≈30),
  arrow(from,to,label?,style:"dashed"?), text(text,size:s|m|l|xl), cross(target), check(x,y or target).
- Every item may have "id", "color" (blue, green, red, yellow, purple, orange, gray, white, cyan, pink).
- Put items on a ring with "ring":"<ring id>","angle":<deg clockwise from 12 o'clock> instead of x,y.
- TIMING: "on": a word from this scene's "say" → the item pops in when that word is spoken.
  "move_on" + "move_to":[x,y] (or "move_angle" on a ring) moves it; "color_on" + "color_to" recolours it; "hide_on" removes it.
- "keep": true starts from the previous scene's finished diagram; to change an item already on screen,
  repeat its "id" with only the new fields (e.g. {{"id":"k1","color_on":"moves","color_to":"red"}}).
- 3–10 items per scene, big and simple. Labels max 2 words. In Hindi videos keep tech terms in English and never use the → symbol (the Hindi font lacks it).
Example: {{"items":[{{"id":"c","type":"user","label":"Client","x":15,"y":50,"on":"user"}},{{"id":"lb","type":"box","label":"Load Balancer","x":50,"y":50,"color":"purple","on":"balancer"}},{{"type":"arrow","from":"c","to":"lb","on":"sends"}}]}}

Return ONLY this JSON:
{{
  "title": "YouTube Shorts title, max 70 chars",
  "hook_text": "...",
  "cover_text": "...",
  "scenes": [{{"say": "...", "image": "...", "image_prompt": "...", "emphasis": ["..."], "diagram": {{...}}}}],
  "caption": "Instagram caption (if Hindi: Hinglish in Roman letters, NOT Devanagari): 2–3 short lines, 1–2 emojis, end with a question",
  "hashtags": ["#systemdesign", "... 8–12 total"]
}}"""


def write_topic_script(topic: str) -> dict:
    return _generate(build_topic_prompt(topic), template=None)


def write_script(s: Story, instructions: str | None = None, user_script: str | None = None) -> dict:
    extra = {"target_seconds": max(config.TARGET_SECONDS, int(len(user_script.split()) / WORDS_PER_SEC[config.LANG]) + 5)} \
        if user_script else None
    return _generate(build_prompt(s, instructions, user_script),
                     template=None if (instructions or user_script) else (lambda: template_script(s)), extra=extra)


def _generate(prompt: str, template, extra: dict | None = None) -> dict:
    for name in config.LLM_ORDER:
        if name == "template":
            if config.LANG != "en" or template is None:
                break
            print("  using offline template script")
            return validate(template() | (extra or {})) | {"provider": "template"}
        fn = PROVIDERS.get(name)
        if not fn:
            continue
        for attempt in range(3):
            try:
                raw = fn(prompt)
                raw = re.sub(r"^```(?:json)?|```$", "", raw.strip(), flags=re.M)
                d = validate(json.loads(raw) | (extra or {}))
                if config.LANG == "hi":     # a Hindi video must be narrated in Hindi, not in English
                    said = " ".join(sc["say"] for sc in d["scenes"])
                    deva = len(re.findall(r"[\u0900-\u097F]", said))
                    if deva < 0.4 * len(re.findall(r"[A-Za-z\u0900-\u097F]", said)):
                        raise ValueError("script came back in English, not Hindi")
                print(f"  script by {name}: {len(d['scenes'])} scenes")
                return d | {"provider": name, "lang": config.LANG}
            except Exception as e:
                print(f"  ! {name} attempt {attempt + 1}: {str(e)[:200]}")
                if "not set" in str(e):
                    break
    raise RuntimeError("all script providers failed (Hindi needs GEMINI_API_KEY or GROQ_API_KEY)")
