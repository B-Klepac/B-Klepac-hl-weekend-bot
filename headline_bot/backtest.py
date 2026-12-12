"""Backtest the headline bot on past weekends.

Headlines come from GDELT, which records when it first saw each article (15-minute steps, about 3 months back).
Claude reads them through the Message Batches API (half price, and no runner time spent waiting), one request per
20 minutes of each weekend, like the live schedule. The bot's trading rules are then replayed on Hyperliquid candles.

  python -m headline_bot.backtest history --weekends 8   # needs open internet (GitHub Actions): GDELT -> headlines/
  python -m headline_bot.backtest estimate               # requests and rough Claude cost per weekend, sends nothing
  python -m headline_bot.backtest submit --pilot         # needs ANTHROPIC_API_KEY: the latest weekend only, to measure cost
  python -m headline_bot.backtest collect                # needs ANTHROPIC_API_KEY: batch results -> llm/<friday>.jsonl
  python -m headline_bot.backtest submit [--max-usd 30]  # the other weekends, newest first, as many as fit under the cap
  python -m headline_bot.backtest simulate               # Hyperliquid candles -> trades.csv, calls.csv, report.md

Files live in headline_bot/state/backtest/ (the workflow keeps them on the headline-state branch).

Differences from live, on purpose or unavoidable:
- GDELT sees articles some minutes after publication, so entries come later than a live bot reading RSS would get.
  GDELT also returns every section of a site; sections with no market news (sport, culture, opinion...) are dropped.
- Each request shows Claude the previous 30 raw headlines as context (live shows the previous relevant ones), and
  no open positions, because batch requests can't depend on each other. No RSS summaries, only titles.
- The market list is today's, so it holds markets that are liquid now (survivorship).
- Fills use candle opens plus slippage by daily volume instead of the live order book.
Claude Opus 5.5's knowledge ends in June 2026, so these Sep to Dec 2026 headlines carry no hindsight.
"""
from __future__ import annotations
import argparse, csv, json, os, re, sys, time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse
import requests
from .clock import NY, Weekend, utcnow, weekend_for
from .config import CONFIG
from .hl import HL
from .llm import BATCH_SCHEMA, INSTRUCTIONS, Batch, api_key, market_block, usage_cost, user_message
from .markets import build_universe, fee_bps
from .news import clean, norm_title, similar, tokens, uid

UTC = timezone.utc
DIR = os.path.join(CONFIG["state_dir"], "backtest")
GDELT = "https://api.gdeltproject.org/api/v2/doc/doc"
GDELT_GAP_S = 5.5      # GDELT asks for at most one request every 5 seconds
GDELT_MAX_PAGES = 80   # per weekend and source group (20,000 articles): a guard on Actions minutes
DOMAINS = {
    "news": ["reuters.com", "apnews.com", "bloomberg.com", "cnbc.com", "wsj.com", "ft.com", "marketwatch.com", "barrons.com",
             "nytimes.com", "bbc.com", "bbc.co.uk", "theguardian.com", "aljazeera.com", "politico.com", "axios.com",
             "investing.com", "seekingalpha.com"],
    "crypto": ["coindesk.com", "cointelegraph.com", "theblock.co", "decrypt.co", "cryptoslate.com", "bitcoinmagazine.com"],
}
# URL path segments of sections without market news. The live bot reads markets/business/world/crypto feeds only.
NOISE = {"sport", "sports", "football", "soccer", "cricket", "tennis", "golf", "rugby-union", "rugby-league", "boxing",
         "nfl", "nba", "mlb", "nhl", "f1", "formula1", "formulaone", "olympics", "lifestyle", "lifeandstyle", "style",
         "fashion", "food", "dining", "recipes", "travel", "culture", "arts", "artanddesign", "stage", "theater", "books",
         "music", "film", "movies", "tv", "tv-and-radio", "television", "entertainment", "celebrity", "games", "puzzles",
         "crosswords", "crossword", "obituaries", "well", "wellness", "t-magazine", "commentisfree", "opinion", "opinions",
         "letters", "horoscopes", "podcasts", "podcast", "video", "videos", "gallery", "in-pictures", "pictures"}
STEP = timedelta(minutes=20)       # one Claude request per 20 minutes of headlines, like the live schedule
CONTEXT = 30                       # earlier headlines shown with each request
LATENCY = timedelta(minutes=2)     # decision to entry
GDELT_LAG = timedelta(minutes=15)  # GDELT first-seen times trail publication; the pre-headline price is taken this much earlier
BATCH_DISCOUNT = 0.5               # Message Batches API: half of list price
CHARS_PER_TOKEN = 3.2              # rough, on the safe side
OUT_TOKENS_GUESS = 2500            # thinking plus answer per request, until the pilot measures it


def path(*p):
    return os.path.join(DIR, *p)


def weekend_of(fri: str) -> Weekend:
    d = datetime.fromisoformat(fri)
    return weekend_for(datetime(d.year, d.month, d.day, 17, 0, tzinfo=NY), CONFIG["window"])


def past_weekends(n: int, now: datetime) -> list[Weekend]:
    """The n most recent weekends whose trading window is over and that GDELT still covers (about 90 days)."""
    out, t = [], now
    while len(out) < n:
        wk = weekend_for(t, CONFIG["window"])
        if wk.open < now - timedelta(days=88):
            break
        if wk.entry_close <= now:
            out.append(wk)
        t = wk.open - timedelta(days=1)
    return out


def load_meta() -> dict:
    return json.load(open(path("batch.json"))) if os.path.exists(path("batch.json")) else {}


def save_meta(meta: dict):
    json.dump(meta, open(path("batch.json"), "w"))


# ---- step 1: headlines from GDELT ---------------------------------------------------------------------------
def _seen(art: dict) -> datetime:
    return datetime.strptime(art["seendate"], "%Y%m%dT%H%M%SZ").replace(tzinfo=UTC)


def _loads(text: str) -> dict:
    try:
        return json.loads(text, strict=False)
    except ValueError:  # GDELT sometimes leaves stray backslashes in titles
        return json.loads(re.sub(r'\\(?!["\\/bfnrtu])', r"\\\\", text), strict=False)


class Rejected(Exception):
    """GDELT refused the query itself (it answers "too short or too long" to long OR lists)."""


def gdelt(sess: requests.Session, query: str, a: datetime, b: datetime, log=print) -> list[dict]:
    params = {"query": query, "mode": "artlist", "maxrecords": "250", "format": "json", "sort": "DateAsc",
              "startdatetime": a.strftime("%Y%m%d%H%M%S"), "enddatetime": b.strftime("%Y%m%d%H%M%S")}
    for attempt in range(5):
        time.sleep(GDELT_GAP_S)
        t0 = time.time()
        try:
            r = sess.get(GDELT, params=params, timeout=60)
        except requests.RequestException as e:
            log(f"  GDELT {type(e).__name__} after {time.time() - t0:.0f}s; retrying")
            time.sleep(15 * (attempt + 1))
            continue
        text = r.text.strip()
        if r.status_code == 429 or r.status_code >= 500 or "limit requests" in text[:300].lower():
            log(f"  GDELT {r.status_code} after {time.time() - t0:.0f}s: {text[:120]!r}; waiting")
            time.sleep(20 * (attempt + 1))
            continue
        if not text or text == "{}":
            return []
        if not text.startswith("{"):
            raise Rejected(f"{r.status_code}: {text[:200]}")
        return _loads(text).get("articles", [])
    raise RuntimeError("GDELT kept refusing (rate limit or timeouts); try again later")


def domain_query(doms: list[str]) -> str:
    q = " OR ".join(f"domain:{d}" for d in doms)
    return f"({q})" if len(doms) > 1 else q


def accepted_chunks(sess, doms: list[str], at: datetime, log) -> list[list[str]]:
    """Split the domain list until GDELT accepts each query; leave out single domains it refuses."""
    out, todo = [], [list(doms)]
    while todo:
        d = todo.pop(0)
        try:
            gdelt(sess, domain_query(d), at, at + timedelta(hours=1), log)
            out.append(d)
        except Rejected as e:
            if len(d) == 1:
                log(f"  GDELT refuses {d[0]} ({e}); left out")
            else:
                todo += [d[: len(d) // 2], d[len(d) // 2:]]
    log(f"  query groups: {[len(d) for d in out]} domains")
    return out


def gdelt_window(sess, query: str, a: datetime, b: datetime, log) -> list[dict]:
    """Every article first seen in [a, b). GDELT returns at most 250 per request, oldest first, so page on that time."""
    out, urls, start = [], set(), a
    for _ in range(GDELT_MAX_PAGES):
        arts = gdelt(sess, query, start, b, log)
        for x in arts:
            if x.get("url") not in urls:
                urls.add(x.get("url"))
                out.append(x)
        if len(arts) < 250:
            return out
        nxt = max(_seen(x) for x in arts) - timedelta(minutes=1)  # re-read the last 15-minute step; repeats drop by URL
        if nxt <= start:
            log(f"  {start:%m-%d %H:%M}: over 250 articles in one 15-minute step; some missed")
            nxt = start + timedelta(minutes=15)
        start = nxt
    log(f"  stopped after {GDELT_MAX_PAGES} pages at {start:%m-%d %H:%M}")
    return out


def keep(art: dict) -> bool:
    if art.get("language", "English") != "English" or not art.get("title"):
        return False
    return not set(urlparse(art.get("url", "")).path.lower().split("/")) & NOISE


def history(n_weekends: int, budget_min: float, log=print):
    os.makedirs(path("headlines"), exist_ok=True)
    sess = requests.Session()
    sess.headers["User-Agent"] = "Mozilla/5.0 (compatible; headline-reader/0.1)"
    stop_at = time.time() + budget_min * 60
    weekends = [wk for wk in past_weekends(n_weekends, utcnow()) if not os.path.exists(path("headlines", f"{wk.key}.csv"))]
    log(f"{len(weekends)} weekends to fetch: {', '.join(wk.key for wk in weekends) or 'none'}")
    if not weekends:
        return
    groups = {g: accepted_chunks(sess, doms, weekends[0].open, log) for g, doms in DOMAINS.items()}
    for wk in weekends:
        if time.time() > stop_at:
            log(f"time budget of {budget_min:.0f} minutes used; run again for the remaining weekends")
            break
        rows, dropped, t0 = [], 0, time.time()
        for group, chunks in groups.items():
            for doms in chunks:
                for art in gdelt_window(sess, domain_query(doms), wk.open, wk.entry_close, log):
                    if not keep(art):
                        dropped += 1
                        continue
                    rows.append({"seen": _seen(art).isoformat(), "domain": art.get("domain", ""), "title": clean(art["title"]),
                                 "url": art.get("url", ""), "group": group})
        rows.sort(key=lambda r: r["seen"])
        with open(path("headlines", f"{wk.key}.csv"), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["seen", "domain", "title", "url", "group"])
            w.writeheader()
            w.writerows(rows)
        top = ", ".join(f"{d} {n}" for d, n in Counter(r["domain"] for r in rows).most_common(12))
        log(f"{wk.key}: {len(rows)} headlines kept, {dropped} from other sections dropped, {time.time() - t0:.0f}s. {top}")


def load_headlines(fri: str) -> list[dict]:
    """A weekend's GDELT headlines, without repeats or near-duplicate titles."""
    rows = list(csv.DictReader(open(path("headlines", f"{fri}.csv"))))
    seen_ids, recent, out = set(), [], []
    for r in rows:
        u = uid(r["title"])
        tk = tokens(r["title"])
        if u in seen_ids or len(norm_title(r["title"])) < 12 or any(similar(tk, x) >= 0.75 for x in recent[-600:]):
            continue
        seen_ids.add(u)
        recent.append(tk)
        out.append({"uid": u, "title": r["title"], "source": r["domain"], "published": r["seen"], "seen": r["seen"], "summary": ""})
    return out


# ---- step 2: Claude reads them (Message Batches API) ----------------------------------------------------------
def build_requests(cfg: dict, universe: dict, fris: list[str]) -> tuple[list[dict], dict]:
    system = [{"type": "text", "text": INSTRUCTIONS},
              {"type": "text", "text": market_block(universe), "cache_control": {"type": "ephemeral", "ttl": "1h"}}]
    reqs, index = [], {}
    for fri in fris:
        wk, rows = weekend_of(fri), load_headlines(fri)
        t, i, k = wk.open + STEP, 0, 0
        while t <= wk.entry_close + timedelta(seconds=1):
            j = i
            while j < len(rows) and datetime.fromisoformat(rows[j]["seen"]) <= t:
                j += 1
            for c0 in range(i, j, cfg["llm_max_batch"]):
                chunk = rows[c0: min(j, c0 + cfg["llm_max_batch"])]
                cid = f"{fri}_{k:04d}"
                reqs.append({"custom_id": cid, "params": {
                    "model": cfg["model"], "max_tokens": cfg["max_tokens"], "system": system,
                    "messages": [{"role": "user", "content": user_message(t, wk, {}, rows[max(0, c0 - CONTEXT): c0], chunk)}],
                    "output_config": {"effort": cfg["effort"], "format": {"type": "json_schema", "schema": BATCH_SCHEMA}}}})
                index[cid] = {"fri": fri, "t": t.isoformat(), "uids": [h["uid"] for h in chunk]}
                k += 1
            i = j
            t += STEP
    return reqs, index


def estimate_usd(reqs: list[dict], prices: dict, out_tokens: float) -> float:
    """Batch cost: input from the text length, the cached system prompt read on each request, out_tokens per request."""
    if not reqs:
        return 0.0
    static = sum(len(b["text"]) for b in reqs[0]["params"]["system"]) / CHARS_PER_TOKEN
    dyn = sum(len(r["params"]["messages"][0]["content"]) for r in reqs) / CHARS_PER_TOKEN
    return BATCH_DISCOUNT * (dyn * prices["input"] + len(reqs) * (static * prices["cache_read"] + out_tokens * prices["output"])) / 1e6


def submit(pilot: bool, max_usd: float, force: bool, log=print):
    import anthropic
    meta = load_meta()
    batches = meta.setdefault("batches", [])
    done = {f for b in batches for f in b["fris"]}
    todo = sorted(fn[:-4] for fn in os.listdir(path("headlines")) if fn.endswith(".csv") and fn[:-4] not in done)
    if pilot:
        if batches and not force:
            log("the pilot was already submitted; run collect, then submit")
            return
        todo = todo[-1:]  # the latest weekend
    elif any("collected" not in b for b in batches) and not force:
        log("a batch is still out; run collect first (its measured cost sets the estimate for the rest)")
        return
    if not todo:
        log("nothing left to submit")
        return
    if "universe" not in meta:  # frozen with the first batch, so every request sees the same market list
        meta["universe"] = build_universe(HL(), CONFIG["universe"])
    measured = [b["collected"] for b in batches if b.get("collected", {}).get("succeeded")]
    n_ok = sum(c["succeeded"] for c in measured)
    out_tok = 1.15 * sum(c["output_tokens"] for c in measured) / n_ok if n_ok else OUT_TOKENS_GUESS
    spent = sum(c.get("cost_usd", 0) for c in measured)
    log(f"{out_tok:,.0f} output tokens per request {'(measured, +15%)' if n_ok else '(guess)'}; "
        f"already spent ${spent:.2f}; cap ${max_usd:.2f}")
    reqs, index, chosen, est = [], {}, [], 0.0
    for fri in sorted(todo, reverse=True):  # newest first: they have the finest candles
        r, ix = build_requests(CONFIG, meta["universe"], [fri])
        e = estimate_usd(r, CONFIG["usd_per_mtok"], out_tok)
        fits = spent + est + e <= max_usd
        log(f"{fri}: {len(r)} requests, {sum(len(v['uids']) for v in ix.values())} headlines, estimated ${e:.2f}"
            f"{'' if fits else ' - left out, over the cap'}")
        if fits:
            reqs, chosen, est = reqs + r, chosen + [fri], est + e
            index |= ix
    if not reqs:
        log("nothing fits under the cap; not submitting")
        return
    todo = sorted(chosen)
    b = anthropic.Anthropic(api_key=api_key()).messages.batches.create(requests=reqs)
    batches.append({"id": b.id, "fris": todo, "n": len(reqs), "estimate_usd": round(est, 2), "submitted": utcnow().isoformat()})
    meta.setdefault("index", {}).update(index)
    save_meta(meta)
    log(f"submitted batch {b.id}; results usually within an hour (at most 24h)")


def estimate(log=print):
    """Requests and rough cost per fetched weekend, without sending anything (no API key needed)."""
    meta = load_meta()
    universe = meta.get("universe") or build_universe(HL(), CONFIG["universe"])
    tot = 0.0
    for fn in sorted(f for f in os.listdir(path("headlines")) if f.endswith(".csv")):
        r, ix = build_requests(CONFIG, universe, [fn[:-4]])
        e = estimate_usd(r, CONFIG["usd_per_mtok"], OUT_TOKENS_GUESS)
        tot += e
        log(f"{fn[:-4]}: {len(r)} requests, {sum(len(v['uids']) for v in ix.values())} headlines, estimated ${e:.2f}")
    log(f"total estimated ${tot:.2f} at {OUT_TOKENS_GUESS:,} output tokens per request (a guess until the pilot measures it)")


def collect(log=print):
    import anthropic
    meta = load_meta()
    client = anthropic.Anthropic(api_key=api_key())
    os.makedirs(path("llm"), exist_ok=True)
    heads = {}
    for b in meta.get("batches", []):
        if "collected" in b:
            continue
        st = client.messages.batches.retrieve(b["id"])
        if st.processing_status != "ended":
            log(f"batch {b['id']} ({', '.join(b['fris'])}): {st.processing_status}, {st.request_counts}")
            continue
        per, counts, toks, cost = defaultdict(list), Counter(), Counter(), 0.0
        for res in client.messages.batches.results(b["id"]):
            rec = meta["index"][res.custom_id]
            if rec["fri"] not in heads:
                heads[rec["fri"]] = {h["uid"]: h for h in load_headlines(rec["fri"])}
            out = {"t": rec["t"], "custom_id": res.custom_id, "headlines": [heads[rec["fri"]][u] for u in rec["uids"]],
                   "relevant": [], "result": res.result.type}
            counts[res.result.type] += 1
            if res.result.type == "succeeded":
                msg = res.result.message
                u = msg.usage
                toks.update({k: getattr(u, k, 0) or 0 for k in ("input_tokens", "output_tokens", "cache_read_input_tokens",
                                                                 "cache_creation_input_tokens")})
                c = usage_cost(u, CONFIG["usd_per_mtok"]) * BATCH_DISCOUNT
                cost += c
                out |= {"stop_reason": msg.stop_reason, "cost_usd": round(c, 5), "output_tokens": u.output_tokens}
                text = next((x.text for x in msg.content if x.type == "text"), "")
                if msg.stop_reason == "end_turn" and text:
                    try:
                        out["relevant"] = [a.model_dump() for a in Batch.model_validate_json(text).relevant]
                    except Exception as e:
                        out["parse_error"] = str(e)[:200]
            elif res.result.type == "errored":
                out["error"] = str(res.result.error)[:300]
            per[rec["fri"]].append(out)
        for fri, recs in per.items():
            with open(path("llm", f"{fri}.jsonl"), "w") as f:
                for r in sorted(recs, key=lambda r: r["custom_id"]):
                    f.write(json.dumps(r) + "\n")
        b["collected"] = {"at": utcnow().isoformat(), "cost_usd": round(cost, 2), **counts, **toks}
        save_meta(meta)
        n = max(counts["succeeded"], 1)
        log(f"batch {b['id']} ({', '.join(b['fris'])}): {dict(counts)}; cost ${cost:.2f} (${cost / n:.4f} per request, "
            f"{toks['output_tokens'] / n:,.0f} output tokens, {toks['cache_read_input_tokens'] / n:,.0f} cache-read tokens per request)")


# ---- step 3: replay the trading rules on candles ----------------------------------------------------------------
def slip_bps(adv_usd: float) -> float:
    """Assumed slippage per side from daily volume (same table as the first bot's research)."""
    for lim, s in ((20e6, 3.0), (5e6, 5.0), (1e6, 10.0), (0.25e6, 20.0)):
        if adv_usd >= lim:
            return s
    return 40.0


class Bars:
    """Candles per (market, weekend), as fine as the API still keeps them: 5m (~17 days), 15m (~52 days), else 1h."""

    def __init__(self, hl: HL):
        self.hl, self.cache = hl, {}

    def get(self, sym: str, wk: Weekend) -> tuple[list[dict], int]:
        key = (sym, wk.key)
        if key not in self.cache:
            a, b = wk.open - timedelta(hours=6), wk.stock_exit + timedelta(hours=3)
            age = utcnow() - a
            iv, ms = ("5m", 300_000) if age < timedelta(days=16) else ("15m", 900_000) if age < timedelta(days=50) else ("1h", 3_600_000)
            try:
                bars = self.hl.candles(sym, iv, int(a.timestamp() * 1000), int(b.timestamp() * 1000))
            except Exception:
                bars = []
            self.cache[key] = (bars, ms)
        return self.cache[key]


def bar_at(bars: list[dict], t: datetime) -> int | None:
    """Index of the bar containing t (or the last one before it)."""
    t_ms, idx = t.timestamp() * 1000, None
    for i, b in enumerate(bars):
        if b["t"] > t_ms:
            break
        idx = i
    return idx


def first_bar_from(bars: list[dict], t: datetime) -> int | None:
    t_ms = t.timestamp() * 1000
    return next((i for i, b in enumerate(bars) if b["t"] >= t_ms), None)


class Sim:
    def __init__(self, cfg: dict, universe: dict, hl: HL):
        self.cfg, self.T, self.u = cfg, cfg["trading"], universe
        self.bars = Bars(hl)
        self.trades, self.calls = [], []

    def run_weekend(self, fri: str, recs: list[dict]):
        wk = weekend_of(fri)
        self.pos, self.cool, self.pnl = {}, {}, 0.0
        for rec in sorted(recs, key=lambda r: r["t"]):
            t = datetime.fromisoformat(rec["t"])
            self.advance(t.timestamp() * 1000)
            for a in rec["relevant"]:
                if not 1 <= a["id"] <= len(rec["headlines"]):
                    continue
                h = rec["headlines"][a["id"] - 1]
                for c in a["calls"]:
                    self.calls.append(self.consider(wk, t, h, c, a["reason"]))
        self.advance(float("inf"))

    def consider(self, wk: Weekend, t: datetime, h: dict, c: dict, reason: str) -> dict:
        T = self.T
        sym = c["market"].strip()
        if sym not in self.u and f"xyz:{sym}" in self.u:
            sym = f"xyz:{sym}"
        side = 1 if c["direction"] == "long" else -1
        conf = max(0.0, min(1.0, c["confidence"]))
        exp = max(0.0, min(50.0, c["expected_move_pct"]))
        row = {"weekend": wk.key, "t": t.isoformat(), "headline": h["title"], "source": h["source"], "reason": reason,
               "market": sym, "class": self.u.get(sym, {}).get("cls", ""), "direction": c["direction"], "confidence": conf,
               "expected_move_pct": exp, "horizon_h": c["horizon_hours"], "action": "skip", "why": ""}
        if sym not in self.u:
            return row | {"why": "not in the market list"}
        cls = self.u[sym]["cls"]
        bars, ms = self.bars.get(sym, wk)
        i_ref = bar_at(bars, datetime.fromisoformat(h["seen"]) - GDELT_LAG)
        i_in = first_bar_from(bars, t + LATENCY)
        if i_ref is None or i_in is None:
            return row | {"why": "no candles"}
        px_ref, px_in = bars[i_ref]["o"], bars[i_in]["o"]
        entry_t = datetime.fromtimestamp(bars[i_in]["t"] / 1000, UTC)
        exit_by = wk.stock_exit if cls != "crypto" else min(entry_t + timedelta(hours=max(1.0, min(48.0, c["horizon_hours"]))), wk.crypto_exit)
        already = side * (px_in / px_ref - 1) * 100
        row |= {"already_moved_pct": round(already, 3), **self.forward(bars, i_in, side, exit_by)}
        if conf < T["min_confidence"]:
            return row | {"why": "confidence"}
        if exp < T["min_expected_move_pct"]:
            return row | {"why": "expected move"}
        if sym in self.pos:
            if self.pos[sym]["side"] == side:
                return row | {"why": "already holding"}
            self.walk(sym, bars[i_in]["t"])  # a stop may come first
            if sym not in self.pos:
                return row | {"why": "position already stopped"}
            self.close(sym, i_in, px_in, "reversed_by_headline")
            return row | {"action": "close", "why": "opposite call"}
        if cls == "crypto" and (wk.crypto_exit - entry_t).total_seconds() / 3600 < T["crypto_min_hours_left"]:
            return row | {"why": "too close to crypto exit"}
        if self.cool.get(sym) and entry_t < self.cool[sym]:
            return row | {"why": "cooldown"}
        if self.pnl <= -T["weekend_loss_limit_usd"]:
            return row | {"why": "weekend loss limit"}
        if len(self.pos) >= T["max_positions"]:
            return row | {"why": "max positions"}
        size = T["min_notional_usd"] + (T["max_notional_usd"] - T["min_notional_usd"]) * max(0.0, min(1.0, (conf - T["min_confidence"]) / 0.25))
        size = min(size, T["max_gross_usd"] - sum(p["notional"] for p in self.pos.values()))
        if size < T["min_notional_usd"]:
            return row | {"why": "max gross"}
        if already >= T["max_priced_in_frac"] * exp:
            return row | {"why": "priced in"}
        if already <= -T["max_priced_in_frac"] * exp:
            return row | {"why": "moved the other way"}
        slip, fee = slip_bps(self.u[sym]["adv_usd"]), fee_bps(sym, T)
        if exp - max(already, 0.0) < T["min_edge_cost_mult"] * 2 * (fee + slip) / 100:
            return row | {"why": "too small for costs"}
        entry = px_in * (1 + side * slip / 1e4)
        stop_pct = max(T["stop_min_pct"], min(T["stop_max_pct"], exp * T["stop_mult"]))
        self.pos[sym] = {"wk": wk, "cls": cls, "side": side, "notional": size, "entry": entry, "slip": slip, "fee": fee,
                         "stop": entry * (1 - side * stop_pct / 100), "exit_by": exit_by, "i": i_in, "bars": bars, "ms": ms,
                         "opened": entry_t, "headline": h["title"], "conf": conf, "exp": exp, "already": already}
        return row | {"action": "open", "notional": round(size, 2)}

    @staticmethod
    def forward(bars, i, side, exit_by) -> dict:
        """Return in the call's direction from the entry bar's open: the call's information value, before any rules."""
        out, t0 = {}, bars[i]["t"]
        for name, ahead in (("fwd_1h_bps", 3_600_000), ("fwd_4h_bps", 14_400_000), ("fwd_12h_bps", 43_200_000),
                            ("fwd_exit_bps", exit_by.timestamp() * 1000 - t0)):
            j = next((k for k in range(i, len(bars)) if bars[k]["t"] >= t0 + ahead), None)
            out[name] = round(side * (bars[j]["o"] / bars[i]["o"] - 1) * 1e4, 1) if j is not None else None
        return out

    def walk(self, sym: str, until_ms: float):
        """Move one position through the bars that finished by until_ms: the exit time or a stop closes it."""
        p = self.pos[sym]
        bars, ms, exit_ms = p["bars"], p["ms"], p["exit_by"].timestamp() * 1000
        while p["i"] < len(bars) and bars[p["i"]]["t"] + ms <= until_ms:
            b = bars[p["i"]]
            if b["t"] >= exit_ms:
                return self.close(sym, p["i"], b["o"], "time")
            gap = p["side"] * (b["o"] - p["stop"]) <= 0
            touched = b["l"] <= p["stop"] if p["side"] > 0 else b["h"] >= p["stop"]
            if gap or touched:
                return self.close(sym, p["i"], b["o"] if gap else p["stop"], "stop")
            p["i"] += 1
        if p["i"] >= len(bars) and until_ms == float("inf"):
            self.close(sym, len(bars) - 1, bars[-1]["c"], "end_of_data")

    def advance(self, until_ms: float):
        for sym in list(self.pos):
            self.walk(sym, until_ms)

    def close(self, sym: str, i: int, px: float, reason: str):
        p = self.pos.pop(sym)
        exit_px = px * (1 - p["side"] * p["slip"] / 1e4)
        qty = p["notional"] / p["entry"]
        pnl = p["side"] * qty * (exit_px - p["entry"]) - p["fee"] / 1e4 * (p["notional"] + qty * exit_px)
        self.pnl += pnl
        closed = datetime.fromtimestamp(p["bars"][i]["t"] / 1000, UTC)
        self.cool[sym] = closed + timedelta(minutes=self.T["reentry_cooldown_min"])
        self.trades.append({"weekend": p["wk"].key, "market": sym, "class": p["cls"], "side": p["side"], "notional": round(p["notional"], 2),
                            "opened": p["opened"].isoformat(), "closed": closed.isoformat(), "entry": p["entry"], "exit": exit_px,
                            "reason": reason, "pnl_usd": round(pnl, 2), "net_bps": round(pnl / p["notional"] * 1e4, 1),
                            "confidence": p["conf"], "expected_move_pct": p["exp"], "already_moved_pct": round(p["already"], 3),
                            "headline": p["headline"]})


def write_csv(name: str, rows: list[dict]):
    if not rows:
        return
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(path(name), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def mean(xs):
    xs = [x for x in xs if x is not None]
    return sum(xs) / len(xs) if xs else float("nan")


def simulate(log=print, hl=None):
    meta = load_meta()
    hl = hl or HL()
    universe = meta.get("universe") or build_universe(hl, CONFIG["universe"])
    sim = Sim(CONFIG, universe, hl)
    per_wk = {}
    for fn in sorted(f for f in os.listdir(path("llm")) if f.endswith(".jsonl")):
        fri = fn[:-6]
        recs = [json.loads(x) for x in open(path("llm", fn))]
        n0 = len(sim.trades)
        sim.run_weekend(fri, recs)
        wt = sim.trades[n0:]
        per_wk[fri] = {"requests": len(recs), "headlines": sum(len(r["headlines"]) for r in recs),
                       "relevant": sum(len(r["relevant"]) for r in recs), "calls": sum(len(a["calls"]) for r in recs for a in r["relevant"]),
                       "trades": len(wt), "pnl": sum(t["pnl_usd"] for t in wt), "claude_usd": sum(r.get("cost_usd", 0) for r in recs)}
        log(f"{fri}: {per_wk[fri]}")
    write_csv("trades.csv", sim.trades)
    write_csv("calls.csv", sim.calls)
    report(meta, per_wk, sim, log)


def report(meta: dict, per_wk: dict, sim: Sim, log=print):
    tr, calls = sim.trades, sim.calls
    cost = sum(b.get("collected", {}).get("cost_usd", 0) for b in meta.get("batches", []))
    L = [f"# Headline bot backtest ({utcnow():%Y-%m-%d %H:%M} UTC)", "",
         f"Claude {CONFIG['model']} (effort {CONFIG['effort']}) read GDELT headlines from {len(per_wk)} weekend{'s' if len(per_wk) != 1 else ''} through the "
         f"Message Batches API (cost ${cost:.2f}). Trading rules from config.py, replayed on Hyperliquid candles "
         "(5-minute bars for the last two weekends, 15-minute back to about 50 days, hourly before). Simulated $10k account.", "",
         "## By weekend", "", "| weekend (Fri) | headlines | relevant | calls | trades | P&L | Claude $ |", "|---|---|---|---|---|---|---|"]
    for k, v in per_wk.items():
        L.append(f"| {k} | {v['headlines']} | {v['relevant']} | {v['calls']} | {v['trades']} | ${v['pnl']:+,.2f} | {v['claude_usd']:.2f} |")
    tot = sum(t["pnl_usd"] for t in tr)
    up = sum(1 for v in per_wk.values() if v["pnl"] > 0)
    L += ["", f"**Trades: {len(tr)}, total ${tot:+,.2f}, average {mean([t['net_bps'] for t in tr]):+.0f} bps net, "
          f"{sum(1 for t in tr if t['pnl_usd'] > 0)} winners; {up} of {len(per_wk)} weekends up.**", ""]
    for key, title in (("class", "By market type"), ("reason", "By exit reason")):
        g = defaultdict(list)
        for t in tr:
            g[t[key]].append(t)
        L += [f"## {title}", "", "| | trades | P&L | avg net bps | winners |", "|---|---|---|---|---|"]
        L += [f"| {k} | {len(v)} | ${sum(t['pnl_usd'] for t in v):+,.2f} | {mean([t['net_bps'] for t in v]):+.0f} | "
              f"{sum(1 for t in v if t['pnl_usd'] > 0)} |" for k, v in sorted(g.items())]
        L.append("")
    ok = [c for c in calls if c.get("fwd_1h_bps") is not None]
    L += ["## Do Claude's calls point the right way? (every call with candles, before rules and costs)", "",
          "Move in the call's direction from the entry bar's open, in basis points: mean (share of calls that were right).", "",
          "| calls | n | +1h | +4h | +12h | to exit time |", "|---|---|---|---|---|---|"]

    def stat(rows, k):
        xs = [r[k] for r in rows if r.get(k) is not None]
        return f"{mean(xs):+.0f} ({sum(1 for x in xs if x > 0) / len(xs):.0%})" if xs else "-"
    groups = [("all", ok), ("confidence >= 0.6", [c for c in ok if c["confidence"] >= 0.6]),
              ("confidence >= 0.75", [c for c in ok if c["confidence"] >= 0.75]),
              ("crypto", [c for c in ok if c["class"] == "crypto"]), ("not crypto", [c for c in ok if c["class"] != "crypto"]),
              ("not priced in at entry", [c for c in ok if c["already_moved_pct"] < 0.5 * c["expected_move_pct"]]),
              ("opened a trade", [c for c in ok if c["action"] == "open"])]
    for name, rows in groups:
        L.append(f"| {name} | {len(rows)} | {stat(rows, 'fwd_1h_bps')} | {stat(rows, 'fwd_4h_bps')} | {stat(rows, 'fwd_12h_bps')} | {stat(rows, 'fwd_exit_bps')} |")
    why = Counter(c["why"] or c["action"] for c in calls)
    L += ["", "Negative numbers mean the market went against Claude's reading on average, which would favour fading it.", "",
          "## What happened to the calls", "", ", ".join(f"{k}: {v}" for k, v in why.most_common()), "",
          "Files: `trades.csv` (simulated trades), `calls.csv` (every call with the rule outcome and forward returns), "
          "`llm/` (Claude's answers per weekend), `headlines/` (GDELT input).", "",
          "Caveats: a handful of weekends is a small sample and trades in one weekend move together; the same story can "
          "produce calls in several requests; GDELT sees articles late; candle-open fills and volume-based slippage are "
          "approximations; the market list is today's."]
    open(path("report.md"), "w").write("\n".join(L) + "\n")
    log("\n".join(L))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["history", "estimate", "submit", "collect", "simulate"])
    ap.add_argument("--weekends", type=int, default=8)
    ap.add_argument("--budget-min", type=float, default=30.0, help="history: stop starting new weekends after this long")
    ap.add_argument("--pilot", action="store_true", help="submit: only the latest weekend, to measure the real cost")
    ap.add_argument("--max-usd", type=float, default=30.0, help="submit: cap on total Claude spend for the backtest")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    os.makedirs(DIR, exist_ok=True)
    {"history": lambda: history(a.weekends, a.budget_min), "estimate": estimate, "submit": lambda: submit(a.pilot, a.max_usd, a.force),
     "collect": collect, "simulate": simulate}[a.step]()
    sys.exit(0)
