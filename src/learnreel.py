"""Learning / system-design reels (tech style): the LLM writes a small *spec* (boxes on a grid + per-scene actions
tied to spoken cue words); this module lays it out into the diagram-item script that render.py draws.

Spec shape (what the LLM returns):
{
  "topic": "Caching", "title": "...", "hook_text": "...", "caption": "...", "hashtags": [...],
  "nodes": [{"id": "db", "label": "Database", "icon": "db", "color": "purple", "row": 3, "col": 0,
             "kind": "card" | "stack"}],
  "scenes": [{"say": "...", "sub": "...", "actions": [
      {"do": "show", "node": "db", "cue": "database"},
      {"do": "connect", "from": "app", "to": "db", "cue": "database", "dashed": false},
      {"do": "glow", "node": "user", "cue": "request"},
      {"do": "note", "text": "bahut slow…", "near": "db", "cue": "इंतज़ार", "color": "red"},
      {"do": "pill", "text": "200 ms", "near": "db", "cue": "धीमा", "color": "red"},
      {"do": "fill", "node": "mem", "cue": "save"},
      {"do": "expire", "node": "mem", "cue": "पुराना", "text": "expired"}]}]
}
"""
from __future__ import annotations

import re

from . import config

ICONS = ["user", "people", "browser", "phone", "lb", "server", "api", "db", "cache", "queue", "cloud", "bucket",
         "lock", "gear", "chart", "mail", "globe", "bulb", "heart", "book", "clock", "leaf", "sun", "drop", "fire",
         "star", "house", "check", "cross", "money", "percent", "question", "brain", "robot"]
COLORS = ["blue", "orange", "purple", "red", "teal", "green", "pink", "yellow"]
COLS = [20, 50, 80]            # x (% of width) for grid columns 0..2
ROWS = [0, 1, 2, 3]            # grid rows; used rows are spread evenly over SPREAD[n] (y, % of diagram height)
SPREAD = {1: [50], 2: [22, 75], 3: [15, 50, 85], 4: [11, 37, 63, 89]}
TEACHER = ("Aman explains a technical topic in a clear, calm and friendly voice at a moderate pace, like a good "
           "teacher. The recording is of very high quality, with the speaker's voice sounding clear and very close up.")
EN_VOICE = "en-US-ChristopherNeural"
CTA = {"hi": "रोज़ एक system design concept के लिए follow करो!",
       "en": "Follow for one system design concept every day!"}
CTA_ANY = {"hi": "रोज़ कुछ नया सीखने के लिए follow करो!", "en": "Follow to learn something new every day!"}
AUTO_AREA = config.env("LEARN_AUTO_AREA", "system design")   # what "auto" picks topics from


def cta(label: str, lang: str) -> str:
    return (CTA if "SYSTEM" in (label or "").upper() else CTA_ANY)[lang]


def _cue(cue, say: str):
    """Keep a cue only if its first word is actually spoken in the line (else the item appears in sequence)."""
    if not isinstance(cue, str) or not cue.strip():
        return None
    first = re.sub(r"[^\wऀ-ॿ]", "", cue.split()[0].lower())
    words = [re.sub(r"[^\wऀ-ॿ]", "", w.lower()) for w in say.split()]
    return cue.split()[0] if first and any(w.startswith(first) for w in words) else None


def _place(nodes: list[dict]) -> dict:
    """Grid cell -> unique (x, y); clashing / missing cells move to the nearest free one."""
    used, pos = set(), {}
    free = [(r, c) for r in range(len(ROWS)) for c in range(len(COLS))]
    for n in nodes:
        try:
            want = (min(3, max(0, int(n.get("row", 0)))), min(2, max(0, int(n.get("col", 1)))))
        except (TypeError, ValueError):
            want = (0, 1)
        cell = min((f for f in free if f not in used), key=lambda f: abs(f[0] - want[0]) * 2 + abs(f[1] - want[1]))
        used.add(cell)
        pos[n["id"]] = cell
    rows = sorted({r for r, _ in pos.values()})          # only the rows actually used, evenly spread
    ys = SPREAD[len(rows)]
    return {k: (COLS[c], ys[rows.index(r)]) for k, (r, c) in pos.items()}, len(rows)


def normalize(spec: dict) -> dict:
    nodes = [n for n in spec.get("nodes") or [] if isinstance(n, dict) and n.get("id")]
    if not 2 <= len(nodes) <= 12:
        raise ValueError(f"need 2-12 nodes, got {len(nodes)}")
    for k, n in enumerate(nodes):
        n["id"] = str(n["id"])
        ic = str(n.get("icon") or "")
        n["icon"] = ic if ic in ICONS or 0 < len(ic) <= 3 else "bulb"
        n["color"] = n.get("color") if n.get("color") in COLORS else COLORS[k % len(COLORS)]
        n["kind"] = "stack" if n.get("kind") == "stack" else "card"
        n["label"] = str(n.get("label") or n["id"])[:18]
    spec["nodes"] = nodes
    scenes = [s for s in spec.get("scenes") or [] if isinstance(s, dict) and (s.get("say") or "").strip()]
    if not 5 <= len(scenes) <= 14:
        raise ValueError(f"need 5-14 scenes, got {len(scenes)}")
    spec["scenes"] = scenes
    return spec


def build(spec: dict, lang: str | None = None, y_range: tuple[float, float] | None = None) -> dict:
    """Spec -> render script (style "tech"). y_range: squeeze the diagram into this band (podcast: above the studio)."""
    lang = lang or config.LANG
    spec = normalize(spec)
    label = str(spec.get("label") or "SYSTEM DESIGN").upper()[:22]
    ids = {n["id"]: n for n in spec["nodes"]}
    pos, nrows = _place(spec["nodes"])
    y_lo, y_hi = y_range or (5, 97)
    if y_range:
        pos = {k: (x, y_lo + 4 + (y - 11) * (y_hi - y_lo - 8) / 78) for k, (x, y) in pos.items()}
    size = "s" if nrows == 4 or y_range else "m"
    shown, edges, ann = set(), set(), {}
    out_scenes = []

    def show_item(nid, cue):
        n, (x, y) = ids[nid], pos[nid]
        shown.add(nid)
        if n["kind"] == "stack":
            return {"id": nid, "type": "stack", "x": x, "y": y, "label": n["label"], "blocks": 4,
                    "color": n["color"], "on": cue}
        return {"id": nid, "type": "card", "x": x, "y": y, "label": n["label"], "icon": n["icon"],
                "color": n["color"], "on": cue, "size": size}

    for si, sc in enumerate(spec["scenes"]):
        say = sc["say"].strip()
        if si == len(spec["scenes"]) - 1 and "follow" not in say.lower() and not spec.get("_no_cta"):
            say = f"{say} {cta(label, lang)}"
        items = []
        for a in sc.get("actions") or []:
            if not isinstance(a, dict):
                continue
            do, cue = a.get("do"), _cue(a.get("cue"), say)
            node = a.get("node") or a.get("near")
            if do == "show" and node in ids and node not in shown:
                items.append(show_item(node, cue if cue is not None else (0.0 if si == 0 and not shown else None)))
            elif do == "connect" and a.get("from") in ids and a.get("to") in ids:
                for end in (a["from"], a["to"]):
                    if end not in shown:
                        items.append(show_item(end, cue))
                key = (a["from"], a["to"])
                if key in edges:
                    items.append({"id": f"c_{key[0]}_{key[1]}", "glow_on": cue or 0.3})
                    continue
                edges.add(key)
                it = {"id": f"c_{key[0]}_{key[1]}", "type": "curve", "from": key[0], "to": key[1], "on": cue,
                      "dot": ids[key[1]]["color"]}
                if a.get("dashed"):
                    it["dashed"] = True
                items.append(it)
            elif do == "glow" and node in shown:
                items.append({"id": node, "glow_on": cue or 0.3})
            elif do == "fill" and node in ids and ids[node]["kind"] == "stack":
                if node not in shown:
                    items.append(show_item(node, cue))
                items.append({"id": node, "fill_on": cue or 0.3})
            elif do == "expire" and node in shown and ids[node]["kind"] == "stack":
                items.append({"id": node, "seal_on": cue or 0.5, "seal_text": str(a.get("text") or "expired")[:12]})
            elif do in ("note", "pill") and a.get("text"):
                x, y = pos.get(node, (50, y_hi - 6) if y_range else (50, 50))   # free spot when not near a box
                k = ann.get(node, 0)
                ann[node] = k + 1
                gap = (15 if nrows == 4 else 17) * (0.6 if y_range else 1)
                side = -1 if x >= 50 else 1                      # free side: toward the screen edge / outside
                spots = [(side * 0, -gap), (side * 0, gap), (side * 22, -gap * 0.6), (-side * 22, -gap * 0.6)]
                if x == 50:                                       # centre column: connectors run up/down, go beside
                    spots = [(-28, -gap * 0.5), (28, -gap * 0.5), (-28, gap * 0.5), (28, gap * 0.5)]
                if y_range:   # squeezed (podcast): just under / over the card, or beside it, never on a connector
                    spots = [(0, 13), (0, 19.5), (0, 26), (0, -12)]   # columns are close: stack tags under the box
                dx, dy = spots[k % 4]
                if y < 20 and dy < 0:
                    dy = -dy
                ax = min(88, max(12, x + dx))
                ay = min(y_hi, max(y_lo, y + dy))
                color = a.get("color") if a.get("color") in COLORS + ["white"] else ("teal" if do == "note" else "orange")
                it = {"type": do, "text": str(a["text"])[:22], "x": ax, "y": ay, "on": cue, "color": color}
                if do == "note":
                    it["size"] = 36
                items.append(it)
        # merge updates for the same id within one scene (e.g. show + fill)
        merged, seen = [], {}
        for it in items:
            if "id" in it and it["id"] in seen:
                merged[seen[it["id"]]].update({k: v for k, v in it.items() if k != "id"})
            else:
                if "id" in it:
                    seen[it["id"]] = len(merged)
                merged.append(it)
        scene = {"say": say, "sub": (sc.get("sub") or say).strip(), "emphasis": [], "image": "tech",
                 "image_prompt": "tech", "diagram": {"keep": si > 0, "items": merged}}
        if lang == "hi":
            scene["parler"] = TEACHER
        else:
            scene["voice"], scene["pitch"] = EN_VOICE, "-4Hz"
        out_scenes.append(scene)
    if not shown:
        raise ValueError("no node was ever shown")
    tags = [t if str(t).startswith("#") else f"#{t}" for t in spec.get("hashtags") or [] if isinstance(t, str)]
    return {"topic": spec.get("topic") or spec.get("title"), "style": "tech", "label": label,
            "mood": "learn", "title": (spec.get("title") or spec.get("topic") or label.title())[:95],
            "hook_text": spec.get("hook_text") or "", "target_seconds": 80, "scenes": out_scenes,
            "cover_text": spec.get("cover_text") or "", "cover": spec.get("cover") or {},
            "caption": spec.get("caption") or spec.get("title") or "", "hashtags": tags[:12]}


def task_text(done_topics: list[str], topic: str | None, content: str | None, script_text: str | None,
              instructions: str | None, auto_hint: str) -> str:
    """The 'what to make' part shared by the learning and podcast writers."""
    if script_text:
        task = ("Turn the user's own script into the reel. Keep their words and order (fix only obvious typos; if it is "
                f"in a different language than asked below, translate it faithfully):\n{script_text[:6000]}")
    elif content:
        task = f"Teach the core idea from this material (use only its facts):\n{content[:8000]}"
    elif topic:
        task = f"Topic: {topic}"
    elif instructions:
        task = "Pick the topic from the user's instructions below."
    else:
        recent = "; ".join(done_topics[-60:]) or "none"
        task = f"{auto_hint} NOT one of these already done: {recent}"
    if instructions:
        task += ("\n\nUSER INSTRUCTIONS — follow them (topic, angle, tone, points to cover, length), as long as the "
                 f"facts stay accurate and the JSON format below is kept:\n{instructions[:3000]}")
    return task


def prompt(done_topics: list[str], topic: str | None = None, content: str | None = None,
           script_text: str | None = None, lang: str = "hi", instructions: str | None = None) -> str:
    auto = AUTO_AREA.lower()
    hint = ("Pick ONE classic system design / backend concept that beginners search for (e.g. load balancer, "
            "rate limiting, CDN, database sharding, message queue, consistent hashing, API gateway, "
            "replication, idempotency, websockets…)." if "system" in auto else
            f"Pick ONE {AUTO_AREA} concept that people search for and that a diagram explains well.")
    task = task_text(done_topics, topic, content, script_text, instructions, hint)
    language = ("Hinglish teaching voice: write `say` in Devanagari Hindi, but keep technical/English terms in English "
                "letters (cache, server, interest, vaccine, Redis…). Simple spoken Hindi, like explaining to a "
                "friend. `sub` = the same line transliterated to Roman letters (NOT translated)."
                if lang == "hi" else "Write `say` in simple spoken Indian English; `sub` = same text.")
    return f"""You write 45-70 second vertical explainer reels that teach ONE concept with an animated box-and-arrow
diagram (dark canvas, glowing icon cards, curved connectors with flowing data dots). The concept can be from ANY
subject: technology, system design, science, health, money and finance, history, psychology, business, everyday life…

{task}

{language}{config.numbers_rule(lang)}

Rules:
- 9 to 11 scenes, each `say` is one or two spoken sentences (14-26 words); whole reel 55-75 seconds. Hook in scene 1 (a relatable
  everyday problem or surprising fact), build the diagram step by step, a real-world example near the end.
- Accurate facts only; for health / money topics stay general and safe (no personal medical or investment advice).
- Acronyms in CAPS; the first time one is used say its full form, e.g. "TTL यानी Time To Live".
- `label`: the subject in 1-2 words, ALL CAPS, shown as the top pill: "SYSTEM DESIGN" for system design / backend
  topics, else e.g. "SCIENCE", "MONEY", "HEALTH", "AI", "HISTORY", "PSYCHOLOGY".
- The last scene ends with a follow line: system design topics exactly "{CTA[lang]}", other subjects exactly "{CTA_ANY[lang]}".
- `nodes`: 3-8 boxes on a grid with rows 0-3 (top to bottom) and cols 0-2 (left to right); one box per cell.
  Prefer 3 rows; use row 3 only if really needed. Usual flow goes top to bottom.
  `icon` one of: {", ".join(ICONS)} — or any 1-3 character symbol (e.g. "₹", "%", "CO2", "1", "?").
  `color` one of: {", ".join(COLORS)}. `kind` "stack" = something that can fill up / run out / expire (memory,
  savings, battery, stock), otherwise "card". Labels max 14 chars, English.
- Each scene has `actions` that happen on a spoken `cue` word — the cue MUST be a single word copied exactly
  from that scene's `say`. Actions: show (node appears), connect (from,to; optional dashed), glow (highlight),
  note (short handwritten remark near a node, max 16 chars, Hinglish ok), pill (a number/metric tag like
  "200 ms", "8% a year"), fill (stack fills), expire (stack turns stale; text). 1-4 actions per scene.
  Every node must be shown (or connected) before it is glowed or annotated.
- title: catchy title with one emoji, max 70 chars. hook_text: 2-4 word big hook.
  cover_text: THUMBNAIL text, 3–6 words, clickbait but TRUE (a shocking claim, a big number, a "nobody tells you" angle). Hindi videos: Hinglish in Roman letters. Wrap the ONE most clickable word in *stars*, e.g. "Redis *100x* fast kaise?".
  caption: 2-3 lines {"in Hinglish (Hindi in Roman/English letters, NOT Devanagari)" if lang == "hi" else "in English"},
  ending in a question to the viewer. hashtags: 8-10 (the subject's main tag first). No @handles.

Return ONLY JSON:
{{"topic": "...", "label": "SYSTEM DESIGN", "title": "...", "hook_text": "...", "cover_text": "...", "caption": "...", "hashtags": ["#...", ...],
 "nodes": [{{"id": "user", "label": "User", "icon": "user", "color": "blue", "row": 0, "col": 1, "kind": "card"}}],
 "scenes": [{{"say": "...", "sub": "...", "actions": [{{"do": "show", "node": "user", "cue": "..."}}]}}]}}
"""
