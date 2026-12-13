"""Does the crypto fade's news check help? Backtest on the crypto_shock trades from July 2026 on.

The crypto_shock fade bets that a sharp weekend move snaps back. The news check (hlwb/news_check.py) skips the fade
when the headline bot made a call in the move's direction (same coin or BTC, confidence >= 0.60)
on a headline published from 2 hours before the shock bar opened and read before the decision. There is no history of
live headline-bot readings yet (it started on 12 Dec 2026), so this test needs a stand-in reading of past headlines:

  python research_news_check.py headlines   # GDELT page titles around every shock trade since July 2026 (Google Cloud Storage)
  python research_news_check.py sheets      # reading sheets: each shock's crypto and macro headlines, shuffled, no dates
  (a reader fills in results/news_check/calls.csv from the sheets, blind to dates, coins and outcomes)
  python research_news_check.py evaluate    # the calls through the same news check as paper.py -> report.md

Headlines: GDELT's raw 15-minute GKG files, the same outlets and filters as the headline bot's backtest
(headline_bot/backtest.py); a headline counts as seen and read at the end of the 15-minute window it appeared in, and
only windows that ended by the shock bar's close count (the paper trader decides 7 minutes after it), from the weekend
window's open on, because the headline bot reads only from Friday 16:00 New York. Only trades from July 2026 on:
the stand-in reader (Claude Opus 5.5) knows nothing after June 2026.
"""
from __future__ import annotations
import argparse, csv, os, random, re, sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import numpy as np
import pandas as pd
import requests
from config import CONFIG
from hlwb.news_check import Readings, news_behind
from hlwb.windows import weekend_windows

OUT = "results/news_check"
FROM = pd.Timestamp("2026-07-01", tz="UTC")
DECIDE_DELAY = pd.Timedelta(minutes=7)    # the paper trader decides 7 minutes after the shock bar closes
GDELT_STEP = pd.Timedelta(minutes=15)
# Words that can lead to a call on a crypto coin or a broad index perp (the only calls the news check uses).
CRYPTO_RE = re.compile(r"\b(?:bitcoin|btc|crypto\w*|ether|ethereum|eth|solana|xrp|ripple|doge\w*|hyperliquid|hype|stablecoin\w*|"
                       r"tether|usdt|usdc|circle|binance|coinbase|kraken|okx|bybit|bitfinex|blockchain|defi|token\w*|altcoin\w*|"
                       r"memecoin\w*|saylor|microstrategy|digital asset\w*|exchange hack\w*|hack\w*|exploit\w*|etf\w*|sec)\b", re.I)
MACRO_RE = re.compile(r"\b(?:tariff\w*|trade war|trade deal|fed|federal reserve|powell|interest rate\w*|rate cut\w*|rate hike\w*|"
                      r"inflation|treasury|recession|default|shutdown|war|invasion|invade\w*|missile\w*|strike\w*|airstrike\w*|"
                      r"attack\w*|nuclear|ceasefire|truce|sanction\w*|emergency|martial law|coup|stocks|wall street|futures|"
                      r"s&p|nasdaq|dow|sell-?off|crash\w*|plunge\w*|surge\w*|soar\w*|tumble\w*|rall(?:y|ies))\b", re.I)


def shock_trades() -> pd.DataFrame:
    t = pd.read_csv("results/trades_crypto_shock.csv", parse_dates=["entry_time", "exit_time"])
    t = t[t.entry_time >= FROM].reset_index(drop=True)
    t["bar_open"] = t.entry_time - pd.Timedelta(hours=1)
    t["shock_side"] = -t.side                                   # the fade trades against the shock
    t["decide_at"] = t.entry_time + DECIDE_DELAY
    lb = pd.Timedelta(hours=CONFIG["crypto_shock"]["news_check"]["lookback_h"])
    opens = []
    for b in t.bar_open:
        w = [a for a, z in weekend_windows(b - pd.Timedelta(days=3), b + pd.Timedelta(days=3), CONFIG["window_mode"]) if a <= b < z]
        opens.append(w[0])
    t["window_open"] = opens
    t["from"] = [max(b - lb, a) for b, a in zip(t.bar_open, t.window_open)]
    return t


def gdelt_slots(t: pd.DataFrame) -> list[pd.Timestamp]:
    slots = set()
    for s, c in zip(t["from"], t.entry_time):
        x = s + GDELT_STEP
        while x <= c:
            slots.add(x)
            x += GDELT_STEP
    return sorted(slots)


def cmd_headlines():
    from headline_bot.backtest import gkg_window
    from headline_bot.news import norm_title
    os.makedirs(OUT, exist_ok=True)
    t = shock_trades()
    slots = gdelt_slots(t)
    print(f"{len(t)} trades, {t.bar_open.nunique()} shock bars, {len(slots)} GDELT 15-minute files", flush=True)
    sess = requests.Session()
    with ThreadPoolExecutor(6) as ex:
        got = list(ex.map(lambda s: gkg_window(sess, s.to_pydatetime()), slots))
    rows, seen = [], set()
    for s, g in zip(slots, got):
        for r in g or []:
            k = norm_title(r["title"])
            if (k, s) in seen or len(k) < 12:
                continue
            seen.add((k, s))
            rows.append(r)
    pd.DataFrame(rows, columns=["seen", "domain", "title", "url", "group"]).to_csv(f"{OUT}/gdelt_titles.csv", index=False)
    print(f"{len(rows)} titles from listed outlets; {sum(g is None for g in got)} GDELT files missing", flush=True)


def window_headlines(titles: pd.DataFrame, a: pd.Timestamp, b: pd.Timestamp) -> pd.DataFrame:
    w = titles[(titles.seen > a) & (titles.seen <= b)]
    keep = w.title.str.contains(CRYPTO_RE) | w.title.str.contains(MACRO_RE) | (w.group == "crypto")
    w = w[keep].copy()
    w["k"] = w.title.str.lower().str.replace(r"\W+", " ", regex=True).str.strip()
    return w.sort_values("seen").drop_duplicates("k").drop(columns="k")


def clusters(t: pd.DataFrame) -> list[tuple[pd.Timestamp, pd.Timestamp, list[int]]]:
    """Shock windows that overlap are read together, once."""
    spans = sorted(((f, c, i) for i, (f, c) in enumerate(zip(t["from"], t.entry_time))), key=lambda x: x[0])
    out = []
    for f, c, i in spans:
        if out and f <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], c), out[-1][2] + [i])
        else:
            out.append((f, c, [i]))
    return out


def cmd_sheets(seed: int):
    t = shock_trades()
    titles = pd.read_csv(f"{OUT}/gdelt_titles.csv", parse_dates=["seen"])
    cl = clusters(t)
    rnd = random.Random(seed)
    ids = rnd.sample(range(100, 1000), len(cl))
    order = list(range(len(cl)))
    rnd.shuffle(order)
    os.makedirs(f"{OUT}/reading", exist_ok=True)
    key, lines = [], ["# Reading sheets: headlines around weekend moments, shuffled, dates removed", "",
                      "For each sheet: which headlines carry new information that should move a crypto coin or a broad US index",
                      "perp (xyz:SP500, xyz:XYZ100), which way, and how sure (the headline bot's scale and rules). Minutes are",
                      "counted back from the end of the sheet. Write calls to calls.csv: sheet, no, market, direction, confidence, reason.", ""]
    for j in order:
        a, b, members = cl[j]
        w = window_headlines(titles, a, b)
        sid = ids[j]
        key.append({"sheet": sid, "from": a, "to": b, "trades": " ".join(map(str, members))})
        lines += [f"## Sheet {sid} ({len(w)} headlines over {(b - a).total_seconds() / 3600:.1f} h)", ""]
        for n, (_, r) in enumerate(w.iterrows(), 1):
            lines.append(f"{n}. [-{int((b - r.seen).total_seconds() // 60)} min] {r.domain}: {r.title}")
        lines.append("")
        w.assign(sheet=sid, no=range(1, len(w) + 1))[["sheet", "no", "seen", "domain", "title"]].to_csv(
            f"{OUT}/reading/sheet_{sid}.csv", index=False)
    open(f"{OUT}/reading/sheets.md", "w").write("\n".join(lines) + "\n")
    pd.DataFrame(key).to_csv(f"{OUT}/reading/key.csv", index=False)
    print(f"{len(cl)} sheets, {sum(1 for l in lines if re.match(r'^\d+\. ', l))} headlines -> {OUT}/reading/sheets.md")


def stand_in_readings() -> Readings:
    """The stand-in calls as headline-bot readings: read at the end of the GDELT window the headline appeared in."""
    c = pd.read_csv(f"{OUT}/calls.csv")
    calls = []
    for sid, g in c.groupby("sheet"):
        sh = pd.read_csv(f"{OUT}/reading/sheet_{sid}.csv", parse_dates=["seen"]).set_index("no")
        for _, r in g.iterrows():
            h = sh.loc[int(r["no"])]
            calls.append({"t": h.seen, "published": h.seen, "market": r.market.strip(), "side": 1 if r.direction.strip() == "long" else -1,
                          "confidence": float(r.confidence), "title": h.title, "source": h.domain, "reason": r.reason, "model": "stand-in"})
    calls.sort(key=lambda x: x["t"])
    return Readings(reads=sorted({x["t"] for x in calls}), calls=calls)


def stats(x: pd.Series) -> str:
    if not len(x):
        return "| 0 | | | | |"
    sd = x.std(ddof=1) if len(x) > 1 else np.nan
    return f"| {len(x)} | {x.mean():+.0f} | {(x > 0).mean():.0%} | {x.sum():+,.0f} | {x.mean() / sd * np.sqrt(len(x)) if sd else float('nan'):.2f} |"


def score(t: pd.DataFrame, rd: Readings, nc: dict) -> tuple[pd.DataFrame, list[str]]:
    """Run every trade through the news check at these settings; the trades marked, and a results table."""
    hits = [news_behind(rd, r.coin, r.shock_side, r.bar_open, r.decide_at, nc) for r in t.itertuples()]
    t = t.assign(news=[h is not None for h in hits],
                 news_call=[f"{h['market']} {'long' if h['side'] > 0 else 'short'} {h['confidence']:.2f}: {h['title']}" if h else "" for h in hits])
    kept = t[~t.news]
    wk_all = t.groupby("weekend").net_bps.sum()
    wk_kept = kept.groupby("weekend").net_bps.sum().reindex(wk_all.index, fill_value=0.0)
    L = ["| trades | n | avg net bps | win rate | total bps | t |", "|---|---|---|---|---|---|",
         "| all " + stats(t.net_bps), "| kept (no news) " + stats(kept.net_bps), "| skipped (news behind the move) " + stats(t[t.news].net_bps), "",
         f"Weekends: {len(wk_all)} traded; up {(wk_all > 0).sum()} without the check, {(wk_kept > 0).sum()} with it "
         f"(weekend sums: {wk_all.sum():+,.0f} bps -> {wk_kept.sum():+,.0f} bps).", ""]
    if t.news.any():
        ev = t[t.news].groupby("news_call").net_bps.agg(["size", "sum"])
        L += [f"The skipped trades come from {len(ev)} news calls (trades on the same news are not independent; the largest "
              f"group is {ev['size'].max()} trades, {ev.loc[ev['size'].idxmax(), 'sum']:+,.0f} bps).", "",
              "| shock bar (UTC) | coin | fade | net bps | exit | call |", "|---|---|---|---|---|---|"]
        L += [f"| {r.bar_open:%Y-%m-%d %H:%M} | {r.coin} | {'long' if r.side > 0 else 'short'} | {r.net_bps:+.0f} | {r.reason} | {r.news_call[:120]} |"
              for r in t[t.news].itertuples()]
    else:
        L.append("Skipped trades: none.")
    return t, L


def cmd_evaluate():
    t = shock_trades()
    t["weekend"] = t.entry_time.dt.tz_convert("America/New_York").dt.strftime("%G-W%V")
    rd = stand_in_readings()
    nc = CONFIG["crypto_shock"]["news_check"]
    c = pd.read_csv(f"{OUT}/calls.csv")
    sheets = pd.read_csv(f"{OUT}/reading/key.csv")
    marked, L0 = score(t, rd, nc)
    marked.drop(columns=["window_open"]).to_csv(f"{OUT}/trades_with_news.csv", index=False)
    L = [f"# News check backtest (stand-in reading), {datetime.now(timezone.utc):%Y-%m-%d}", "",
         f"crypto_shock trades from {FROM:%d %b %Y} (results/trades_crypto_shock.csv): {len(t)} trades on {t.weekend.nunique()} weekends, "
         f"{(t.shock_side < 0).sum()} fades of a drop and {(t.shock_side > 0).sum()} of a jump. News check settings from config.py: "
         f"calls at confidence >= {nc['min_confidence']} on the same coin or {', '.join(nc['also_markets'])}, in the shock's direction, "
         f"on headlines from {nc['lookback_h']:g} h before the shock bar opened, read before the decision.", "",
         f"Stand-in reading: {len(sheets)} sheets (overlapping shock windows read once), "
         f"{sum(len(pd.read_csv(f'{OUT}/reading/sheet_{s}.csv')) for s in sheets.sheet):,} headlines; "
         f"{len(c)} calls on {c.sheet.nunique()} sheets, {(c.confidence >= nc['min_confidence']).sum()} of them at >= {nc['min_confidence']}.", "",
         f"## At the configured bar ({nc['min_confidence']})", ""] + L0
    low = sorted({x for x in c.confidence if x < nc["min_confidence"]}, reverse=True)
    if low:
        bar = low[0]
        _, L1 = score(t, rd, nc | {"min_confidence": bar})
        L += ["", f"## Sensitivity: the same calls with the bar at {bar}", "",
              "What the check would have done with a bolder reader or a lower bar. The headline bot's quick screening model",
              "makes most calls at this level, unconfirmed by the stronger model, so a lower bar also lets weaker calls stop fades.", ""] + L1
        idx = ["xyz:SP500", "xyz:XYZ100"]
        if not set(idx) <= set(nc["also_markets"]):
            _, L2 = score(t, rd, nc | {"min_confidence": bar, "also_markets": nc["also_markets"] + idx})
            L += ["", f"## Index calls too (the first version of the check), bar at {bar}", "",
                  "Counting calls on xyz:SP500 and xyz:XYZ100 (war, tariff and other macro news) as news behind a crypto move.", ""] + L2
    L += ["", "## Caveats", "",
          "- Few cases: no crypto call reached the 0.60 bar, and below it the result rests on a handful of news events.",
          "- Stand-in reader, not the live bot: Claude Opus 5.5 read the sheets with the headline bot's rules; the live bot",
          "  reads with Gemini, whose confidence differs. The sheets hid dates, coins and outcomes, but some headlines name a",
          "  date or a price move, and the reader knew the earlier research (crypto shocks snap back; war news was priced in).",
          "- GDELT's crawl misses Reuters, AP and Bloomberg and dates a headline by when it was crawled, which can be later than",
          "  the live bot would see it, so some news may count as late or be missing.",
          "- Crypto calls only count since this version; the first version also counted index calls, shown above for comparison."]
    open(f"{OUT}/report.md", "w").write("\n".join(L) + "\n")
    print("\n".join(L))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["headlines", "sheets", "evaluate"])
    ap.add_argument("--seed", type=int, default=13)
    a = ap.parse_args()
    {"headlines": cmd_headlines, "sheets": lambda: cmd_sheets(a.seed), "evaluate": cmd_evaluate}[a.step]()
