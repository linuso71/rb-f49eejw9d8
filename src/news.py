"""Fetch trending stories from RSS feeds, rank them, and dedupe against posted.db."""
from __future__ import annotations

import calendar
import hashlib
import html
import re
import sqlite3
import time
from dataclasses import dataclass, field

import feedparser
import httpx

from . import config

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36"
STOP = set(
    "a an the and or of to in on for with at by from is are was were be been it its this that "
    "as into over after new says say said will can could how why what who you your our their "
    "about up out more than just now vs".split()
)


@dataclass
class Story:
    title: str
    url: str
    source: str
    published: float
    summary: str = ""
    also_in: list[str] = field(default_factory=list)  # other sources covering it
    body: str = ""
    image: str = ""  # og:image of the article
    images: list[dict] = field(default_factory=list)   # real photos in the article: [{"url", "alt"}]
    info: dict = field(default_factory=dict)            # author, date, site, excerpt

    @property
    def key(self) -> str:
        return title_key(self.title)


def tokens(text: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in STOP and len(w) > 2}


def title_key(title: str) -> str:
    return hashlib.sha1(" ".join(sorted(tokens(title))).encode()).hexdigest()[:16]


def clean(text: str) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", " ", text or ""))
    return re.sub(r"\s+", " ", text).strip()


# ---- database --------------------------------------------------------------

def db() -> sqlite3.Connection:
    config.DATA.mkdir(exist_ok=True)
    con = sqlite3.connect(config.DB_PATH)
    con.execute(
        """CREATE TABLE IF NOT EXISTS jobs (
            job_id TEXT PRIMARY KEY, created_at TEXT, title TEXT, url TEXT,
            title_key TEXT, source TEXT, status TEXT, video TEXT,
            ig_id TEXT, yt_id TEXT, note TEXT)"""
    )
    con.execute("CREATE INDEX IF NOT EXISTS jobs_key ON jobs(title_key)")
    return con


def seen(con: sqlite3.Connection, story: Story) -> bool:
    row = con.execute(
        "SELECT 1 FROM jobs WHERE (url = ? OR title_key = ?) AND status != 'failed' LIMIT 1",
        (story.url, story.key),
    ).fetchone()
    if row:
        return True
    # fuzzy: high token overlap with something posted in the last week
    t = tokens(story.title)
    for (title,) in con.execute(
        "SELECT title FROM jobs WHERE created_at > datetime('now','-7 days') AND status != 'failed'"
    ):
        o = tokens(title)
        if t and o and len(t & o) / len(t | o) >= 0.5:
            return True
    return False


# ---- fetching ----------------------------------------------------------------

def fetch_feed(name: str, url: str, client: httpx.Client) -> list[Story]:
    try:
        r = client.get(url, timeout=20)
        r.raise_for_status()
    except Exception as e:  # one dead feed shouldn't kill the run
        print(f"  ! {name}: {e}")
        return []
    feed = feedparser.parse(r.content)
    out = []
    now = time.time()
    for e in feed.entries[:40]:
        ts = e.get("published_parsed") or e.get("updated_parsed")
        published = calendar.timegm(ts) if ts else now
        if now - published > config.MAX_AGE_HOURS * 3600:
            continue
        title = clean(e.get("title", ""))
        source = name
        if "news.google.com" in url and " - " in title:  # "Headline - Publisher"
            title, pub = title.rsplit(" - ", 1)
            source = f"{pub} (via Google News)"
        link = e.get("link", "")
        if "hnrss.org" in url:
            # hnrss puts the real article in link; skip Ask/Show HN without a link
            if "news.ycombinator.com/item" in link:
                continue
        out.append(Story(title, link, source, published, clean(e.get("summary", ""))[:1500]))
    print(f"  {name}: {len(out)} fresh")
    return out


def cluster(stories: list[Story]) -> list[Story]:
    """Merge near-duplicate headlines across sources; the more outlets, the hotter the story."""
    groups: list[list[Story]] = []
    for s in sorted(stories, key=lambda s: -s.published):
        t = tokens(s.title)
        for g in groups:
            o = tokens(g[0].title)
            if t and o and len(t & o) / min(len(t), len(o)) >= 0.6:
                g.append(s)
                break
        else:
            groups.append([s])
    merged = []
    for g in groups:
        # prefer a direct publisher link over Google News redirects
        lead = next((s for s in g if "news.google.com" not in s.url), g[0])
        lead.also_in = sorted({s.source for s in g if s is not lead})
        merged.append(lead)
    return merged


JUNK = re.compile(
    r"stocks? (to|i'd|i would) buy|buy (now|instead|and hold)|price prediction|millionaire|"
    r"\bdeals?\b|discount|% off|coupon|black friday|cyber monday|best .* for 20\d\d|"
    r"motley fool|sponsored|webinar|podcast|newsletter",
    re.I,
)


def score(s: Story) -> float:
    age_h = max(0.0, (time.time() - s.published) / 3600)
    keywords = tokens(config.NICHE) | {"ai", "openai", "google", "gemini", "anthropic", "claude",
                                       "nvidia", "apple", "meta", "chatgpt", "model", "robot", "chip"}
    relevance = len(tokens(s.title) & keywords)
    direct = "news.google.com" not in s.url  # article text is fetchable → factual script
    junk = bool(JUNK.search(s.title) or JUNK.search(s.source))
    return (2 * len(s.also_in) + 1.5 * relevance + 3 * direct - 0.15 * age_h
            - 10 * junk)


SKIP_IMG = re.compile(r"\.svg|\.gif|logo|avatar|icon|sprite|gravatar|[?&]w=(?:[1-3]\d\d|\d\d)\b|1x1|pixel|badge|"
                      r"branding|headshot|author|profile|\d+dp\b|-(?:\d{2,3})x(?:\d{2,3})(?:-\d)?\.|"
                      r"banner-ad|/ads?/|sponsor|promo", re.I)
SKIP_ALT = re.compile(r"download|report|sponsor|advert|subscribe|newsletter|webinar|register|sign up|free trial|"
                      r"headshot|logo", re.I)


def article_images(page: str, base: str, og: str) -> list[dict]:
    """Photos inside the article body (not sidebars / related stories), og:image first, with alt text so the
    writer can pick one per scene."""
    import trafilatura
    from urllib.parse import urljoin
    out, seen_u = [], set()
    if og:
        out.append({"url": og, "alt": "main photo of the article"})
        seen_u.add(og.split("?")[0])
    xml = trafilatura.extract(page, output_format="xml", include_images=True, include_comments=False) or ""
    for tag in re.findall(r"<graphic\b[^>]*>", xml):
        src = re.search(r'\ssrc="([^"]+)"', tag)
        if not src:
            continue
        u = urljoin(base, html.unescape(src.group(1)))
        alt = re.search(r'\salt="([^"]*)"', tag)
        alt = html.unescape(alt.group(1)).strip() if alt else ""
        if not u.startswith("http") or SKIP_IMG.search(u) or SKIP_ALT.search(alt) or u.split("?")[0] in seen_u:
            continue
        if alt and len(alt.split()) <= 3 and alt.istitle() and "-" not in alt:   # an author's name -> headshot
            continue
        seen_u.add(u.split("?")[0])
        out.append({"url": u, "alt": alt[:120]})
    return out[:8]


def fetch_body(s: Story, client: httpx.Client) -> str:
    """Best-effort article text (paragraphs kept) + photos + byline, so the script has real facts
    and the video can show the real article."""
    if "news.google.com" in s.url:
        return ""
    try:
        import json as _json
        import trafilatura

        r = client.get(s.url, timeout=20, follow_redirects=True)
        m = re.search(r'<meta[^>]+property=["\']og:image["\'][^>]+content=["\']([^"\']+)', r.text) or \
            re.search(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+property=["\']og:image', r.text)
        s.image = html.unescape(m.group(1)) if m else ""
        j = _json.loads(trafilatura.extract(r.text, output_format="json", with_metadata=True,
                                            include_comments=False, include_tables=False) or "{}")
        s.images = article_images(r.text, str(r.url), s.image)
        s.info = {"author": j.get("author") or "", "date": j.get("date") or "",
                  "site": j.get("source-hostname") or j.get("sitename") or s.source, "excerpt": j.get("excerpt") or ""}
        return (j.get("text") or "")[:6000]
    except Exception as e:
        print(f"  ! article fetch failed: {e}")
        return ""


def story_from_url(url: str) -> Story | None:
    """A news story from one article link (instead of the feeds)."""
    import time
    from urllib.parse import urlparse
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True) as client:
        s = Story(title="", url=url, source=urlparse(url).netloc.removeprefix("www."), published=time.time())
        s.body = fetch_body(s, client)
        if len(s.body) < 400:
            print(f"  ! could not read the article at {url}")
            return None
        try:
            import trafilatura
            meta = trafilatura.extract_metadata(client.get(url, timeout=20).text)
            s.title = (meta.title if meta else "") or s.body.split(".")[0][:90]
        except Exception:
            s.title = s.body.split(".")[0][:90]
        s.source = s.info.get("site") or s.source
        return s


# ---- what the person asked for ------------------------------------------------------------------

FILLER = set("""create make video reel short news story stories latest today todays today's top best good great
hook about on of the a an and with for from in please new recent some give me my do 
banao bana banado karo kar ek par pe ki ka ke aaj kal khabar khabre khabrein wali ai tech artificial intelligence""".split())
ROUNDUP = re.compile(
    r"\b(round[\s-]?up|recap|digest|multiple|several|few|many|top\s*\d|latest\s*\d|\d+\s*(?:-|to)\s*\d+"
    r"|\d+\s+(?:(?:latest|top|ai|tech|new|big|biggest|important|hot|trending|recent|today'?s?|aaj\s+ki)\s+){0,3}"
    r"(?:news|stories|story|updates|khabar\w*|khabr\w*|headlines|videos?)\b)", re.I)


def parse_request(text: str) -> dict:
    """Free text from the GitHub form -> {"url"} | {"topic", "roundup", "n"}.
    "https://…" = that article · "Gemini" = top story about Gemini · "roundup" / "latest 3-4 news" = 3–4 stories
    in one video ("roundup: OpenAI" = only OpenAI stories). Anything else is ignored (today's top story)."""
    t = (text or "").strip()
    if t.lower().startswith(("http://", "https://")):
        return {"url": t.split()[0]}
    roundup = bool(ROUNDUP.search(t))
    nums = [int(x) for x in re.findall(r"\d+", t) if 2 <= int(x) <= 5]
    n = max(nums) if roundup and nums else 4
    rest = ROUNDUP.sub(" ", t) if roundup else t
    words = [w for w in re.findall(r"[\w.+#-]+", rest) if w.lower().strip(".") not in FILLER and not w.isdigit()]
    words = [w.strip(".-") for w in words if re.search(r"[A-Za-z0-9]", w)]
    topic = " ".join(words) if 0 < len(words) <= 4 else ""
    if len(words) > 4:
        print(f"  ~ could not tell a topic from {t[:60]!r}; using today's top stories")
    return {"topic": topic, "roundup": roundup, "n": n}


def _stems(text: str) -> set[str]:
    return {w[:-1] if len(w) > 4 and w.endswith("s") else w for w in tokens(text)}


def about(s: Story, topic: str) -> bool:
    """Most of the topic's words appear in the headline or summary ("Nvidia chips" matches "Nvidia's new chip")."""
    want = _stems(topic)
    have = _stems(s.title + " " + s.summary[:400])
    return bool(want) and len(want & have) >= (len(want) + 1) // 2 and (len(want) == 1 or len(want & have) > 0)


def hn_search(topic: str, days: int = 7) -> list[Story]:
    """Recent tech stories about a topic (Hacker News search: direct article links, free, no key)."""
    try:
        r = httpx.get("https://hn.algolia.com/api/v1/search",
                      params={"query": topic, "tags": "story", "hitsPerPage": 30,
                              "numericFilters": f"created_at_i>{int(time.time()) - days * 86400},points>15"},
                      timeout=20)
        r.raise_for_status()
        hits = r.json().get("hits", [])
    except Exception as e:
        print(f"  ! topic search: {e}")
        return []
    from urllib.parse import urlparse
    out = []
    for h in hits:
        u = h.get("url") or ""
        if not u.startswith("http") or not h.get("title"):
            continue
        s = Story(clean(h["title"]), u, urlparse(u).netloc.removeprefix("www."), float(h.get("created_at_i") or 0))
        if about(s, topic):
            out.append(s)
    print(f"  topic search '{topic}': {len(out)} stories")
    return out


def _candidates(con: sqlite3.Connection, client: httpx.Client, topic: str = "") -> list[Story]:
    print("Fetching news…" + (f" (topic: {topic})" if topic else ""))
    from concurrent.futures import ThreadPoolExecutor
    stories: list[Story] = []
    with ThreadPoolExecutor(max_workers=8) as ex:   # all feeds (and the topic search) at once
        hn = ex.submit(hn_search, topic) if topic else None
        for got in ex.map(lambda f: fetch_feed(f[0].strip(), f[1].strip(), client), config.FEEDS):
            stories += got
        hn = hn.result() if hn else []
    if topic:
        stories = [s for s in stories if about(s, topic)]
        print(f"  {len(stories)} feed items about '{topic}'")
        stories += hn
    ranked = sorted(cluster(stories), key=score, reverse=True)
    fresh = [s for s in ranked if not seen(con, s)]
    print(f"{len(stories)} items → {len(ranked)} stories → {len(fresh)} not yet posted")
    for s in fresh[:6]:
        print(f"  {score(s):5.1f}  {s.title[:90]}  [{s.source}]")
    return fresh


def _readable(story: Story, client: httpx.Client) -> bool:
    story.body = fetch_body(story, client)
    if len(story.body) >= 600 or len(story.summary) >= 400:
        return True
    print(f"  ~ skipping (no article text): {story.title[:70]}")
    return False


def pick_story(con: sqlite3.Connection, skip: int = 0, topic: str = "") -> Story | None:
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True) as client:
        fresh = _candidates(con, client, topic)
        # take the best story we can actually read (a headline alone invites made-up facts)
        for story in fresh[skip:skip + 8]:
            if _readable(story, client):
                return story
        return None


def pick_stories(con: sqlite3.Connection, n: int = 4, topic: str = "") -> list[Story]:
    """Several different readable stories for a roundup video (best first)."""
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True) as client:
        out: list[Story] = []
        cands = []
        for story in _candidates(con, client, topic):   # distinct stories (not the same news from two outlets)
            t = tokens(story.title)
            if not any(len(t & tokens(o.title)) / max(1, min(len(t), len(tokens(o.title)))) >= 0.5 for o in cands):
                cands.append(story)
            if len(cands) == n + 8:
                break
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=6) as ex:    # read the articles at once, keep the best order
            ok = list(ex.map(lambda st: _readable(st, client), cands[:n + 4]))
        out = [st for st, good in zip(cands[:n + 4], ok) if good][:n]
        for st in cands[n + 4:]:                         # rarely needed: more unreadable ones than expected
            if len(out) == n:
                break
            if _readable(st, client):
                out.append(st)
        return out
