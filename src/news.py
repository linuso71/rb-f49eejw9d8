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


def pick_story(con: sqlite3.Connection, skip: int = 0) -> Story | None:
    print("Fetching news…")
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True) as client:
        stories: list[Story] = []
        for name, url in config.FEEDS:
            stories += fetch_feed(name.strip(), url.strip(), client)
        ranked = sorted(cluster(stories), key=score, reverse=True)
        fresh = [s for s in ranked if not seen(con, s)]
        print(f"{len(stories)} items → {len(ranked)} stories → {len(fresh)} not yet posted")
        for s in fresh[:5]:
            print(f"  {score(s):5.1f}  {s.title[:90]}  [{s.source}]")
        # take the best story we can actually read (a headline alone invites made-up facts)
        for story in fresh[skip:skip + 8]:
            story.body = fetch_body(story, client)
            if len(story.body) >= 600 or len(story.summary) >= 400:
                return story
            print(f"  ~ skipping (no article text): {story.title[:70]}")
        return None
