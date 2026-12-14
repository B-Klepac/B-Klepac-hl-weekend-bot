"""Oil headlines from GDELT's raw 15-minute Global Knowledge Graph files, for any date range (weekdays and weekends).

Uses the headline bot's GDELT reader (same outlet list, same page-title extraction). Every article from a listed outlet is
kept per UTC day in state/gdelt/<day>.csv.gz, so the oil filter can change without downloading again; the oil subset,
without repeats and near-duplicate titles, goes to state/headlines/<day>.csv.

  python -m oil_model.headlines fetch --start 2026-07-01 --end 2026-12-14   # end exclusive, UTC days
  python -m oil_model.headlines filter
"""
from __future__ import annotations
import argparse, csv, gzip, os, re, sys, time
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
import requests
from headline_bot.backtest import gkg_window
from headline_bot.news import norm_title, similar, tokens, uid

UTC = timezone.utc
STATE = os.path.join(os.path.dirname(__file__), "state")
FIELDS = ["seen", "domain", "title", "url", "group"]

# Words that make a headline possibly about oil supply, demand or the Iran war. Broad on purpose: the model drops what is
# not relevant. Matched on whole words, case-insensitive.
OIL_WORDS = r"""oil crude brent wti petroleum barrel barrels opec opec+ hormuz tanker tankers refinery refineries aramco adnoc
iran iranian iranians tehran irgc khamenei araghchi pezeshkian houthi houthis yemen blockade ceasefire truce strait
pipeline pipelines iea eia fujairah kharg qeshm bahrain gasoline diesel lng qatar kuwait iraq iraqi saudi saudis uae
netanyahu eisenkot shale stockpile stockpiles inventories""".split()
OIL_PHRASES = ["red sea", "bab el-mandeb", "bab al-mandab", "strategic petroleum", "persian gulf", "gulf of oman", "war powers",
               "fuel price", "fuel prices", "energy price", "energy prices", "abu dhabi", "russian oil", "price cap", "rig count"]
OIL_RE = re.compile(r"\b(" + "|".join(re.escape(w) for w in sorted(OIL_WORDS + OIL_PHRASES, key=len, reverse=True)) + r")\b", re.I)


def is_oil(title: str) -> bool:
    return bool(OIL_RE.search(title or ""))


def day_path(kind: str, d: date, ext: str) -> str:
    return os.path.join(STATE, kind, f"{d.isoformat()}.{ext}")


def fetch_day(sess: requests.Session, d: date, threads: int = 12) -> tuple[int, int]:
    """All listed-outlet articles of one UTC day (96 GDELT windows ending 00:15 .. 24:00). Returns (rows, missing windows)."""
    start = datetime(d.year, d.month, d.day, tzinfo=UTC)
    slots = [start + timedelta(minutes=15 * (i + 1)) for i in range(96)]
    with ThreadPoolExecutor(threads) as ex:
        got = list(ex.map(lambda t: gkg_window(sess, t), slots))
    rows = [r for g in got if g for r in g]
    os.makedirs(os.path.join(STATE, "gdelt"), exist_ok=True)
    tmp = day_path("gdelt", d, "csv.gz.tmp")
    with gzip.open(tmp, "wt", newline="") as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows(rows)
    os.replace(tmp, day_path("gdelt", d, "csv.gz"))
    return len(rows), sum(g is None for g in got)


def fetch(start: date, end: date, log=print):
    sess = requests.Session()
    sess.mount("https://", requests.adapters.HTTPAdapter(pool_connections=16, pool_maxsize=16))
    d = start
    while d < end:
        if os.path.exists(day_path("gdelt", d, "csv.gz")):
            d += timedelta(days=1)
            continue
        t0 = time.time()
        n, miss = fetch_day(sess, d)
        log(f"{d}: {n} articles, {miss} of 96 windows missing, {time.time() - t0:.0f}s", flush=True)
        d += timedelta(days=1)


def read_day(d: date) -> list[dict]:
    with gzip.open(day_path("gdelt", d, "csv.gz"), "rt", newline="") as f:
        return list(csv.DictReader(f))


def filter_days(log=print):
    """Oil headlines per day, in time order, without exact repeats or near-duplicates seen in the previous 3 days."""
    days = sorted(fn[:10] for fn in os.listdir(os.path.join(STATE, "gdelt")) if fn.endswith(".csv.gz"))
    os.makedirs(os.path.join(STATE, "headlines"), exist_ok=True)
    seen_ids, recent = set(), []   # recent: (time, tokens)
    total = 0
    for ds in days:
        d = date.fromisoformat(ds)
        rows = sorted((r for r in read_day(d) if is_oil(r["title"])), key=lambda r: r["seen"])
        out = []
        for r in rows:
            t = datetime.fromisoformat(r["seen"])
            u, tk = uid(r["title"]), tokens(r["title"])
            recent = [(rt, rtk) for rt, rtk in recent if t - rt <= timedelta(days=3)]
            if u in seen_ids or len(norm_title(r["title"])) < 12 or any(similar(tk, x) >= 0.75 for _, x in recent):
                continue
            seen_ids.add(u)
            recent.append((t, tk))
            out.append({"uid": u, "seen": r["seen"], "domain": r["domain"], "title": r["title"]})
        with open(day_path("headlines", d, "csv"), "w", newline="") as f:
            w = csv.DictWriter(f, fieldnames=["uid", "seen", "domain", "title"])
            w.writeheader()
            w.writerows(out)
        total += len(out)
        log(f"{ds}: {len(rows)} oil-word articles -> {len(out)} distinct headlines")
    log(f"total {total} headlines over {len(days)} days")


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch")
    f.add_argument("--start", required=True)
    f.add_argument("--end", required=True)
    sub.add_parser("filter")
    a = ap.parse_args(argv)
    if a.cmd == "fetch":
        fetch(date.fromisoformat(a.start), date.fromisoformat(a.end))
    else:
        filter_days()


if __name__ == "__main__":
    main()
