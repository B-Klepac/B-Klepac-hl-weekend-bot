"""Headline sources (free RSS feeds, no keys) and de-duplication.

Reuters and AP have no public feeds, so they are read through Google News searches restricted to their sites.
Every source here is a GUESS at what moves markets on a weekend; `python -m headline_bot.run --check`
fetches all of them and reports which ones work and how many items each returns.
"""
from __future__ import annotations
import calendar, hashlib, html, re, time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from urllib.parse import quote_plus
import feedparser
import requests

UA = "Mozilla/5.0 (compatible; headline-reader/0.1)"  # generic on purpose: no account or repo details


def gnews(q: str) -> str:
    return f"https://news.google.com/rss/search?q={quote_plus(q)}&hl=en-US&gl=US&ceid=US:en"


# (name, url, group). group is only for reporting; "google" sources are polled less often.
SOURCES = [
    # crypto
    ("CoinDesk", "https://www.coindesk.com/arc/outboundfeeds/rss/", "crypto"),
    ("Cointelegraph", "https://cointelegraph.com/rss", "crypto"),
    ("The Block", "https://www.theblock.co/rss.xml", "crypto"),
    ("Decrypt", "https://decrypt.co/feed", "crypto"),
    ("CryptoSlate", "https://cryptoslate.com/feed/", "crypto"),
    ("Bitcoin Magazine", "https://bitcoinmagazine.com/.rss/full/", "crypto"),
    # markets and business
    ("Bloomberg Markets", "https://feeds.bloomberg.com/markets/news.rss", "markets"),
    ("Bloomberg Politics", "https://feeds.bloomberg.com/politics/news.rss", "markets"),
    ("Bloomberg Technology", "https://feeds.bloomberg.com/technology/news.rss", "markets"),
    ("Bloomberg Economics", "https://feeds.bloomberg.com/economics/news.rss", "markets"),
    ("CNBC Top News", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=100003114", "markets"),
    ("CNBC Business", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10001147", "markets"),
    ("CNBC Economy", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=20910258", "markets"),
    ("CNBC Finance", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=10000664", "markets"),
    ("CNBC Technology", "https://search.cnbc.com/rs/search/combinedcms/view.xml?partnerId=wrss01&id=19854910", "markets"),
    ("MarketWatch Top", "https://feeds.content.dowjones.io/public/rss/mw_topstories", "markets"),
    ("MarketWatch Bulletins", "https://feeds.content.dowjones.io/public/rss/mw_bulletins", "markets"),
    ("WSJ Markets", "https://feeds.content.dowjones.io/public/rss/RSSMarketsMain", "markets"),
    ("WSJ World", "https://feeds.content.dowjones.io/public/rss/RSSWorldNews", "markets"),
    ("WSJ Business", "https://feeds.content.dowjones.io/public/rss/WSJcomUSBusiness", "markets"),
    ("WSJ Tech", "https://feeds.content.dowjones.io/public/rss/RSSWSJD", "markets"),
    ("FT Home", "https://www.ft.com/rss/home", "markets"),
    ("Seeking Alpha Market Currents", "https://seekingalpha.com/market_currents.xml", "markets"),
    ("Investing.com Stocks", "https://www.investing.com/rss/news_25.rss", "markets"),
    ("Investing.com Commodities", "https://www.investing.com/rss/news_11.rss", "markets"),
    ("NYT Business", "https://rss.nytimes.com/services/xml/rss/nyt/Business.xml", "markets"),
    # world, policy and official
    ("NYT World", "https://rss.nytimes.com/services/xml/rss/nyt/World.xml", "world"),
    ("BBC Business", "https://feeds.bbci.co.uk/news/business/rss.xml", "world"),
    ("BBC World", "https://feeds.bbci.co.uk/news/world/rss.xml", "world"),
    ("Guardian Business", "https://www.theguardian.com/business/rss", "world"),
    ("Al Jazeera", "https://www.aljazeera.com/xml/rss/all.xml", "world"),
    ("Politico", "https://rss.politico.com/politics-news.xml", "world"),
    ("Federal Reserve", "https://www.federalreserve.gov/feeds/press_all.xml", "official"),
    ("White House", "https://www.whitehouse.gov/news/feed/", "official"),
    ("Trump Truth Social (mirror)", "https://trumpstruth.org/feed", "official"),
    # Google News: wire services and topic searches
    ("Reuters via Google", gnews("site:reuters.com when:2h"), "google"),
    ("AP via Google", gnews("site:apnews.com when:2h"), "google"),
    ("Google: tariffs/sanctions", gnews("(tariff OR tariffs OR sanctions OR embargo OR export controls) when:2h"), "google"),
    ("Google: oil/OPEC", gnews("(OPEC OR \"oil prices\" OR refinery OR pipeline OR \"Strait of Hormuz\") when:2h"), "google"),
    ("Google: conflict", gnews("(ceasefire OR invasion OR missile OR airstrike OR \"military strike\") when:2h"), "google"),
    ("Google: central banks", gnews("(\"Federal Reserve\" OR Powell OR \"Treasury Secretary\" OR \"interest rates\") when:2h"), "google"),
    ("Google: crypto", gnews("(bitcoin OR ethereum OR crypto) (hack OR exploit OR ETF OR SEC OR stablecoin OR treasury) when:2h"), "google"),
    ("Google: deals", gnews("(merger OR acquisition OR \"to acquire\" OR takeover OR buyout) when:2h"), "google"),
]

_TAG = re.compile(r"<[^>]+>")
_WS = re.compile(r"\s+")
_NON = re.compile(r"[^a-z0-9 ]+")
_STOP = {"the", "a", "an", "of", "to", "in", "on", "for", "and", "as", "at", "by", "is", "with", "from", "after", "its", "it", "be"}


def clean(s: str) -> str:
    return _WS.sub(" ", html.unescape(_TAG.sub(" ", s or ""))).strip()


def norm_title(t: str) -> str:
    return _WS.sub(" ", _NON.sub(" ", t.lower())).strip()


def uid(title: str) -> str:
    return hashlib.sha1(norm_title(title).encode()).hexdigest()[:16]


def tokens(title: str) -> frozenset:
    return frozenset(w for w in norm_title(title).split() if w not in _STOP and len(w) > 1)


def similar(a: frozenset, b: frozenset) -> float:
    return len(a & b) / len(a | b) if a and b else 0.0


def _when(entry) -> datetime | None:
    st = entry.get("published_parsed") or entry.get("updated_parsed")
    return datetime.fromtimestamp(calendar.timegm(st), timezone.utc) if st else None


def parse_feed(content: bytes, name: str, group: str) -> list[dict]:
    feed = feedparser.parse(content)
    out = []
    for e in feed.entries[:100]:
        title, source = clean(e.get("title", "")), name
        if group == "google":   # "Headline - Publisher"
            pub = clean((e.get("source") or {}).get("title", ""))
            if pub and title.endswith(" - " + pub):
                title = title[: -len(pub) - 3].strip()
            source = f"{pub or '?'} (Google News)"
        if len(title) < 12:
            continue
        pub_t = _when(e)
        out.append({"uid": uid(title), "title": title[:300], "source": source, "link": e.get("link", ""),
                    "published": pub_t.isoformat() if pub_t else None, "summary": clean(e.get("summary", ""))[:280]})
    return out


def fetch(name: str, url: str, group: str, meta: dict) -> list[dict]:
    """Fetch one feed. `meta` keeps ETag/Last-Modified between calls so unchanged feeds cost nothing."""
    h = {"User-Agent": UA, "Accept": "application/rss+xml, application/atom+xml, application/xml, text/xml, */*"}
    if meta.get("etag"):
        h["If-None-Match"] = meta["etag"]
    if meta.get("modified"):
        h["If-Modified-Since"] = meta["modified"]
    r = requests.get(url, headers=h, timeout=15)
    meta["last"] = time.time()
    if r.status_code == 304:
        return []
    r.raise_for_status()
    meta["etag"], meta["modified"] = r.headers.get("ETag"), r.headers.get("Last-Modified")
    return parse_feed(r.content, name, group)


class Poller:
    """Polls each source on its own interval and returns items not seen before (by normalized title)."""

    def __init__(self, state: dict, poll_s: dict, sources=SOURCES):
        self.sources = sources
        self.poll_s = poll_s
        self.meta = state.setdefault("feeds", {})

    def due(self, now: float) -> list[tuple[str, str, str]]:
        out = []
        for name, url, group in self.sources:
            m = self.meta.setdefault(name, {})
            every = self.poll_s["google" if group == "google" else "rss"]
            if m.get("errors", 0) >= 5:  # back off on a broken feed: retry every 30 min
                every = max(every, 1800)
            if now - m.get("last", 0) >= every and now >= m.get("skip_until", 0):
                out.append((name, url, group))
        return out

    def _one(self, src: tuple[str, str, str], now: float, log) -> list[dict]:
        name, url, group = src
        m = self.meta[name]
        try:
            got = fetch(name, url, group, m)
            m["errors"], m["ok"] = 0, m.get("ok", 0) + 1
            return got
        except Exception as e:  # one broken feed must not stop the others
            m["last"] = now
            m["errors"] = m.get("errors", 0) + 1
            if "429" in str(e):  # rate limited: leave this source alone for 10 minutes
                m["skip_until"] = now + 600
            m["last_error"] = f"{type(e).__name__}: {str(e)[:120]}"
            if m["errors"] in (1, 5):
                log(f"feed {name}: {m['last_error']}")
            return []

    def poll(self, now: float, log=print) -> list[dict]:
        """RSS feeds in parallel (different hosts); Google searches one at a time, since Google rate-limits bursts."""
        due = self.due(now)
        rss = [d for d in due if d[2] != "google"]
        items = []
        with ThreadPoolExecutor(max_workers=8) as ex:
            for got in ex.map(lambda d: self._one(d, now, log), rss):
                items += got
        for d in (d for d in due if d[2] == "google"):
            items += self._one(d, now, log)
            time.sleep(0.5)
        return items
