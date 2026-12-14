"""Does judging oil headlines against what the price already assumes predict where oil goes? Tested on weekday and weekend
headlines alike (the bot would trade weekends only; weekdays add data).

Stages (files under oil_model/state/bt/ here; on GitHub the answers live on the oil-model-state branch, folder oil/):

  python -m oil_model.backtest candles                 # Hyperliquid hourly candles -> state/bt/candles.json
  python -m oil_model.backtest build screen            # headlines -> bt_inputs/screen.jsonl.gz
  python -m oil_model.backtest ask screen              # GitHub only (GEMINI_API_KEY): -> state/bt/answers/screen.jsonl
  python -m oil_model.backtest build sheet             # needs screen answers -> bt_inputs/sheet.jsonl.gz
  python -m oil_model.backtest ask sheet
  python -m oil_model.backtest build judge             # needs sheet answers -> bt_inputs/judge.jsonl.gz
  python -m oil_model.backtest ask judge
  python -m oil_model.backtest score                   # -> state/bt/report.md, labels.csv

Point in time: each day's sheet is written at 00:00 UTC from headlines seen before then and prices of bars closed before
then; a headline counts as seen when its 15-minute GDELT window ended and is acted on READ_DELAY later, at the open of
the next hourly bar. The judge reads headlines in groups of up to JUDGE_SPAN hours, so every headline of a group is acted
on only after the group's last one ("asof"): the judge never sees news from after the moment of acting.
"""
from __future__ import annotations
import argparse, csv, glob, gzip, hashlib, json, os, random, statistics, subprocess, sys, time
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta, timezone
from .market import Series, context, fetch_candles, load_candles, typical_move
from .prompts import (JUDGE, JUDGE_SCHEMA, SCREEN, SCREEN_SCHEMA, SHEET, SHEET_SCHEMA, judge_user, screen_user, sheet_text,
                      sheet_user)

UTC = timezone.utc
HERE = os.path.dirname(__file__)
STATE = os.path.join(HERE, "state")
BT = os.path.join(STATE, "bt")
INPUTS = os.path.join(HERE, "bt_inputs")
STAGES = {"screen": (SCREEN, SCREEN_SCHEMA, "items"), "sheet": (SHEET, SHEET_SCHEMA, "situation"), "judge": (JUDGE, JUDGE_SCHEMA, "items")}
PROMPT_VERSION = 1
SCREEN_BATCH = 100        # headlines per screen request (about 3k input tokens)
SHEET_DAYS = 3            # days of headlines behind each sheet
SHEET_MAX = 240           # headlines per sheet request at most (Gemma's free tier caps a request at about 16k tokens)
JUDGE_BATCH = 40          # headlines per judge request at most
JUDGE_SPAN = 3            # hours of headlines per judge request at most; all of them are acted on after the last one
JUDGE_CONTEXT = 30        # earlier relevant headlines shown for context (last 24 hours)
READ_DELAY = timedelta(minutes=5)


def p(*parts):
    return os.path.join(BT, *parts)


def rhash(stage: str, text: str) -> str:
    return hashlib.sha1(f"v{PROMPT_VERSION}\n{stage}\n{text}".encode()).hexdigest()[:16]


# ---- inputs ---------------------------------------------------------------------------------------------------------
def load_headlines() -> list[dict]:
    rows = []
    for fn in sorted(glob.glob(os.path.join(STATE, "headlines", "*.csv"))):
        rows += list(csv.DictReader(open(fn)))
    rows.sort(key=lambda r: r["seen"])
    return rows


def write_inputs(stage: str, reqs: list[dict], log=print):
    os.makedirs(INPUTS, exist_ok=True)
    fn = os.path.join(INPUTS, f"{stage}.jsonl.gz")
    with gzip.open(fn, "wt") as f:
        for r in reqs:
            f.write(json.dumps(r, separators=(",", ":")) + "\n")
    toks = sum(len(r["user"]) for r in reqs) / 3.6 + len(reqs) * len(STAGES[stage][0]) / 3.6
    log(f"{stage}: {len(reqs)} requests, about {toks / 1e6:.2f}M input tokens -> {fn} ({os.path.getsize(fn) / 1e6:.1f} MB)")


def read_inputs(stage: str) -> list[dict]:
    fn = os.path.join(INPUTS, f"{stage}.jsonl.gz")
    with gzip.open(fn, "rt") as f:
        return [json.loads(x) for x in f if x.strip()]


def answers(stage: str) -> dict[str, dict]:
    fn = p("answers", f"{stage}.jsonl")
    out = {}
    if os.path.exists(fn):
        for line in open(fn):
            if line.strip():
                a = json.loads(line)
                out[a["id"]] = a
    return out


def build_screen(log=print):
    rows = load_headlines()
    reqs = []
    for k in range(0, len(rows), SCREEN_BATCH):
        chunk = rows[k:k + SCREEN_BATCH]
        user = screen_user(chunk)
        reqs.append({"id": rhash("screen", user), "uids": [r["uid"] for r in chunk], "user": user})
    write_inputs("screen", reqs, log)


def unlabelled(stage: str) -> list[str]:
    """Items of answered requests that came back without a label: Gemma sometimes stops early or skips numbers in a long
    list. (Unanswered requests are simply asked again.)"""
    ans = answers(stage)
    got, todo = set(), []
    for rq in read_inputs(stage):
        a = ans.get(rq["id"])
        if not a:
            continue
        idx = set()
        for it in a["data"].get("items", []):
            try:
                idx.add(int(it["i"]))
            except (TypeError, ValueError, KeyError):
                continue
        for i, u in enumerate(rq["uids"], 1):
            (got.add(u) if i in idx else todo.append(u))
    return list(dict.fromkeys(u for u in todo if u not in got))


def fill_screen(log=print):
    """Ask again, in new requests appended to the screen inputs, for headlines that came back without a label."""
    reqs = read_inputs("screen")
    by_uid = {r["uid"]: r for r in load_headlines()}
    rows = sorted((by_uid[u] for u in unlabelled("screen")), key=lambda r: r["seen"])
    known = {rq["id"] for rq in reqs}
    new = []
    for k in range(0, len(rows), SCREEN_BATCH):
        chunk = rows[k:k + SCREEN_BATCH]
        user = screen_user(chunk)
        if rhash("screen", user) not in known:
            new.append({"id": rhash("screen", user), "uids": [r["uid"] for r in chunk], "user": user})
    log(f"screen: {len(rows)} headlines came back without a label; {len(new)} new requests appended")
    write_inputs("screen", reqs + new, log)


def screened(rows: list[dict]) -> dict[str, dict]:
    """uid -> {rel, kind, dir} from the screen answers."""
    out = {}
    ans = answers("screen")
    for rq in read_inputs("screen"):
        a = ans.get(rq["id"])
        if not a:
            continue
        for it in a["data"].get("items", []):
            try:
                i = int(it["i"]) - 1
                if 0 <= i < len(rq["uids"]):
                    out[rq["uids"][i]] = {"rel": int(it.get("rel", 0)), "kind": str(it.get("kind", "other")), "dir": str(it.get("dir", "none"))}
            except (TypeError, ValueError, KeyError):
                continue
    return out


def relevant(rows, scr) -> list[dict]:
    out = []
    for r in rows:
        s = scr.get(r["uid"])
        if s and s["rel"] == 1:
            out.append(r | s)
    return out


def days_between(a: date, b: date):
    d = a
    while d < b:
        yield d
        d += timedelta(days=1)


def build_sheet(log=print):
    rows = load_headlines()
    rel = relevant(rows, screened(rows))
    s = Series(load_candles(p("candles.json"))["xyz:BRENTOIL"])
    first = datetime.fromisoformat(rows[0]["seen"]).date() + timedelta(days=SHEET_DAYS)
    last = datetime.fromisoformat(rows[-1]["seen"]).date() + timedelta(days=1)
    seen = [datetime.fromisoformat(r["seen"]) for r in rel]
    reqs = []
    for d in days_between(first, last):
        t = datetime(d.year, d.month, d.day, tzinfo=UTC)
        window = [r for r, ts in zip(rel, seen) if t - timedelta(days=SHEET_DAYS) <= ts < t]
        if len(window) > SHEET_MAX:   # keep every event and market report first, then the latest claims
            keep = [r for r in window if r["kind"] in ("event", "market")]
            if len(keep) > SHEET_MAX:
                keep = keep[-SHEET_MAX:]
            rest = [r for r in window if r not in keep]
            keep += rest[-(SHEET_MAX - len(keep)):] if len(keep) < SHEET_MAX else []
            window = sorted(keep, key=lambda r: r["seen"])
        user = sheet_user(f"{t:%a %Y-%m-%d %H:%M} UTC", context(s, t), window)
        reqs.append({"id": rhash("sheet", user), "day": d.isoformat(), "user": user})
    write_inputs("sheet", reqs, log)


def sheets() -> dict[str, dict]:
    ans = answers("sheet")
    return {rq["day"]: ans[rq["id"]]["data"] for rq in read_inputs("sheet") if rq["id"] in ans}


def hour_of(r: dict) -> datetime:
    return datetime.fromisoformat(r["seen"]).replace(minute=0, second=0, microsecond=0)


def judge_groups(todo: list[dict]) -> list[list[dict]]:
    """Headlines in blocks of JUDGE_SPAN clock hours (UTC, from midnight). A block with more than JUDGE_BATCH headlines is cut
    at hour boundaries, and a single hour with more is cut into parts (all of them are acted on at the same hourly open)."""
    blocks = defaultdict(list)
    for r in todo:
        h = hour_of(r)
        blocks[(h.date(), h.hour // JUDGE_SPAN)].append(r)
    out = []
    for key in sorted(blocks):
        hours = defaultdict(list)
        for r in blocks[key]:
            hours[hour_of(r)].append(r)
        cur = []
        for h in sorted(hours):
            hr = hours[h]
            if cur and len(cur) + len(hr) > JUDGE_BATCH:
                out.append(cur)
                cur = []
            if len(hr) > JUDGE_BATCH:
                out += [hr[k:k + JUDGE_BATCH] for k in range(0, len(hr), JUDGE_BATCH)]
            else:
                cur += hr
        if cur:
            out.append(cur)
    return out


def judge_request(chunk: list[dict], rel: list[dict], sh: dict, s: Series, asof: str | None = None) -> dict:
    day = chunk[0]["seen"][:10]
    t = datetime.fromisoformat(day).replace(tzinfo=UTC)
    first = chunk[0]["seen"]
    lo = (datetime.fromisoformat(first) - timedelta(hours=24)).isoformat()
    ctx = [r for r in rel if lo <= r["seen"] < first][-JUDGE_CONTEXT:]
    user = judge_user(f"{t:%a %Y-%m-%d} 00:00 UTC", sheet_text(sh[day]), context(s, t), ctx, chunk)
    return {"id": rhash("judge", user), "day": day, "asof": asof or max(r["seen"] for r in chunk),
            "uids": [r["uid"] for r in chunk], "user": user}


def build_judge(log=print):
    rows = load_headlines()
    rel = relevant(rows, screened(rows))
    sh = sheets()
    s = Series(load_candles(p("candles.json"))["xyz:BRENTOIL"])
    todo = [r for r in rel if r["kind"] in ("event", "claim")]
    reqs, missing = [], set()
    for g in judge_groups(todo):
        if g[0]["seen"][:10] not in sh:
            missing.add(g[0]["seen"][:10])
            continue
        reqs.append(judge_request(g, rel, sh, s))
    log(f"{len(missing)} days without a sheet skipped")
    write_inputs("judge", reqs, log)


def fill_judge(log=print):
    """Ask again for headlines the judge skipped, in new requests that keep their group's moment of acting."""
    reqs = read_inputs("judge")
    rows = load_headlines()
    rel = relevant(rows, screened(rows))
    by_uid = {r["uid"]: r for r in rel}
    sh = sheets()
    s = Series(load_candles(p("candles.json"))["xyz:BRENTOIL"])
    miss = set(unlabelled("judge"))
    known = {rq["id"] for rq in reqs}
    new = []
    for rq in reqs:
        chunk = [by_uid[u] for u in rq["uids"] if u in miss and u in by_uid]
        if chunk:
            nr = judge_request(chunk, rel, sh, s, asof=rq["asof"])
            if nr["id"] not in known:
                new.append(nr)
                known.add(nr["id"])
    log(f"judge: {len(miss)} headlines came back without a label; {len(new)} new requests appended")
    write_inputs("judge", reqs + new, log)


# ---- ask (GitHub) ---------------------------------------------------------------------------------------------------
def weekday_minutes_left(now: datetime) -> float:
    """Minutes until Friday 19:00 UTC, or 0 from then until Monday 00:30 UTC: while the weekend entry window is open (Fri 16:00
    to Sun 18:00 New York) the price-aware headline bot uses Gemma's per-minute allowance for its live checks, so the
    backtest stays out of its way."""
    wd, hm = now.weekday(), now.hour * 60 + now.minute
    if (wd == 4 and hm >= 19 * 60) or wd in (5, 6) or (wd == 0 and hm < 30):
        return 0.0
    fri = (now + timedelta(days=(4 - wd) % 7)).replace(hour=19, minute=0, second=0, microsecond=0)
    return (fri - now).total_seconds() / 60


MODELS = ["gemma-4-31b-it", "gemma-4-26b-a4b-it"]


def ask(stage: str, budget_min: float, workers: int, save_cmd: str | None, thinking: str | None, log=print, now=None,
        tpm: list[int] | None = None, models: list[str] | None = None, spread: bool = False):
    from .gemma import Gemma, Pacer, run_all
    left_min = weekday_minutes_left(now or datetime.now(UTC))
    if left_min < budget_min:
        log(f"weekend guard: {left_min:.0f} minutes before Friday 19:00 UTC, budget cut from {budget_min:.0f}")
        budget_min = left_min
    if budget_min <= 1:
        log("weekend: not asking (the price-aware bot needs Gemma's per-minute allowance until Monday 00:30 UTC)")
        return
    system, schema, key = STAGES[stage]
    reqs = [rq | {"system": system, "schema": schema, "key": key} for rq in read_inputs(stage)]
    os.makedirs(p("answers"), exist_ok=True)
    fn = p("answers", f"{stage}.jsonl")
    done = set(answers(stage))
    log(f"{stage}: {len(reqs)} requests, {len(done & {r['id'] for r in reqs})} already answered")
    out = open(fn, "a")

    def write(rec):
        out.write(json.dumps(rec, separators=(",", ":")) + "\n")
        out.flush()

    def save():
        if save_cmd:
            subprocess.run(save_cmd, shell=True, check=False)

    models = models or MODELS
    tpm = tpm or [14000]
    per_model = {m: tpm[min(i, len(tpm) - 1)] for i, m in enumerate(models)}
    g = Gemma(models, {m: Pacer(rpm=20, tpm=t) for m, t in per_model.items()}, thinking=thinking)
    log(f"models {per_model} (input tokens a minute), thinking {thinking}, {workers} workers, {'spread' if spread else 'first model preferred'}")
    t0 = time.time()
    c = run_all(g, reqs, done, write, budget_min * 60, workers=workers, log=log, on_progress=save, spread=spread)
    log(g.stats_line())
    out.close()
    save()
    left = len(reqs) - len(answers(stage).keys() & {r["id"] for r in reqs})
    log(f"{stage}: {c['ok']} answered, {c['failed']} failed, {c['skipped_time']} not reached in {time.time() - t0:.0f}s; {left} left")


# ---- score ----------------------------------------------------------------------------------------------------------
def in_weekend(t: datetime) -> bool:
    """Inside the headline bot's window: Fri 16:00 to Sun 18:00 New York."""
    from headline_bot.clock import NY
    ny = t.astimezone(NY)
    wd, hm = ny.weekday(), ny.hour * 60 + ny.minute
    return (wd == 4 and hm >= 16 * 60) or wd == 5 or (wd == 6 and hm < 18 * 60)


def monday_exit(t: datetime) -> datetime:
    """Monday 10:00 New York after a weekend moment."""
    from headline_bot.clock import NY
    ny = t.astimezone(NY)
    d = ny.date() + timedelta(days=(7 - ny.weekday()) % 7 or 7)
    return datetime(d.year, d.month, d.day, 10, 0, tzinfo=NY).astimezone(UTC)


def labels(log=print) -> list[dict]:
    rows = load_headlines()
    scr = screened(rows)
    by_uid = {r["uid"]: r for r in rows}
    ans = answers("judge")
    out = []
    for rq in read_inputs("judge"):
        a = ans.get(rq["id"])
        if not a:
            continue
        for it in a["data"].get("items", []):
            try:
                i = int(it["i"]) - 1
                u = rq["uids"][i]
            except (TypeError, ValueError, KeyError, IndexError):
                continue
            r = by_uid[u]
            out.append(r | scr.get(u, {}) | {"asof": rq["asof"], "sheet_day": rq["day"], "new": it.get("new"), "src": it.get("src"),
                                              "vs": it.get("vs"), "size": it.get("size")})
    return out


def acted(r: dict) -> datetime:
    """When the bot would act on a headline: READ_DELAY after the last headline of its judge group was seen."""
    return datetime.fromisoformat(r.get("asof") or r["seen"]) + READ_DELAY


def returns(s: Series, rows: list[dict]) -> list[dict]:
    out = []
    for r in rows:
        t = acted(r)
        e = s.entry_at(t)
        if not e:
            continue
        et, px = e
        f = {}
        for name, h in (("4h", timedelta(hours=4)), ("24h", timedelta(hours=24))):
            q = s.last_before(et + h)
            if q and et + h <= datetime.fromtimestamp(s.end[-1] / 1000, UTC):
                f[name] = (q / px - 1) * 1e4
        wk = in_weekend(t)
        if wk:
            m = monday_exit(t)
            if m <= datetime.fromtimestamp(s.end[-1] / 1000, UTC):
                f["mon"] = (s.last_before(m) / px - 1) * 1e4
        out.append(r | {"entry": et.isoformat(), "px": px, "weekend": wk} | {f"r_{k}": v for k, v in f.items()})
    return out


SIDE = {"up": 1, "down": -1, "tighter": 1, "looser": -1}


def stat(vals: list[float]) -> str:
    if not vals:
        return "-"
    m = statistics.mean(vals)
    hit = sum(v > 0 for v in vals) / len(vals)
    return f"{m:+.0f} bps, {hit:.0%} right (n={len(vals)})"


def cluster(r: dict) -> str:
    """Headlines that share an outcome: the same UTC day on weekdays, the same weekend (Monday exit) in the weekend window."""
    return "wk" + monday_exit(acted(r)).date().isoformat() if r["weekend"] else acted(r).date().isoformat()


def day_t(rows: list[dict], key: str) -> str:
    """Average signed move per day (or weekend), then mean and t across them."""
    by = defaultdict(list)
    for r in rows:
        if key in r:
            by[cluster(r)].append(r["sig"] * r[key])
    d = [statistics.mean(v) for v in by.values()]
    if len(d) < 3:
        return f"{len(d)} days" if d else "-"
    m, sd = statistics.mean(d), statistics.stdev(d)
    return f"{m:+.0f} bps, t {m / (sd / len(d) ** 0.5):.1f} ({len(d)})" if sd else f"{m:+.0f} bps ({len(d)})"


def momentum(s: Series, r: dict) -> int | None:
    """Direction of Brent's last 24 hours before the headline was acted on."""
    t = acted(r)
    a, b = s.last_before(t), s.last_before(t - timedelta(hours=24))
    return None if not a or not b or a == b else (1 if a > b else -1)


def moved_already(s: Series, r: dict) -> bool:
    """Brent already moved at least a typical day's move in the judge's direction between the sheet (00:00 UTC) and the
    moment of acting: the news may be in the price already."""
    sg = SIDE.get(r.get("vs"))
    t0 = datetime.fromisoformat(r["sheet_day"]).replace(tzinfo=UTC)
    a, b, tm = s.last_before(acted(r)), s.last_before(t0), typical_move(s, t0)
    return bool(sg and a and b and tm and sg * (a / b - 1) >= tm)


def judged(r):
    return r.get("new") in ("new", "update") and r.get("size") in ("significant", "major")


def asym(r):
    """Asymmetry by the sheet's premium: with a high premium, escalation must be a confirmed major change while relief trades at
    the normal bar; with a low premium the other way round; moderate: the normal bar for both."""
    sg = SIDE.get(r.get("vs"))
    if not sg or not judged(r):
        return None
    prem = r.get("premium")
    strict = (sg == 1 and prem == "high") or (sg == -1 and prem == "low")
    if strict and not (r.get("size") == "major" and r.get("src") == "confirmed"):
        return None
    return sg


def rule_set(s: Series):
    return {
        "naive: screen direction": lambda r: SIDE.get(r.get("dir")),
        "judge: tighter/looser, any": lambda r: SIDE.get(r.get("vs")),
        "judge: new or update, significant or major": lambda r: SIDE.get(r["vs"]) if judged(r) else None,
        "judge + premium asymmetry": asym,
        "judge, unless Brent already moved a typical day that way": lambda r: SIDE.get(r["vs"]) if judged(r) and not moved_already(s, r) else None,
        "judge: major only": lambda r: SIDE.get(r["vs"]) if r.get("size") == "major" else None,
        "baseline: always short": lambda r: -1,
        "baseline: last 24h momentum": lambda r: momentum(s, r),
    }


def table(rows, rules, keys, tkey) -> list[str]:
    head = {"r_4h": "+4h", "r_24h": "+24h", "r_mon": "to Mon 10:00 NY"}
    out = ["| rule | " + " | ".join(head[k] for k in keys) + f" | per {'weekend' if tkey == 'r_mon' else 'day'} ({head[tkey]}) |",
           "|---" * (len(keys) + 2) + "|"]
    for name, fn in rules.items():
        sub = [r | {"sig": sg} for r in rows if (sg := fn(r))]
        out.append(f"| {name} | " + " | ".join(stat([x["sig"] * x[k] for x in sub if k in x]) for k in keys) + f" | {day_t(sub, tkey)} |")
    return out


def crosstab(rows, key) -> list[str]:
    """Naive direction against the judge's verdict: the move in the naive direction."""
    out = ["| naive \\ judge | tighter | as assumed | looser |", "|---|---|---|---|"]
    for nd in ("up", "down"):
        cells = []
        for v in ("tighter", "as_assumed", "looser"):
            vals = [SIDE[nd] * r[key] for r in rows if r.get("dir") == nd and r.get("vs") == v and key in r]
            cells.append(stat(vals))
        out.append(f"| {nd} | " + " | ".join(cells) + " |")
    return out


def score(log=print):
    s = Series(load_candles(p("candles.json"))["xyz:BRENTOIL"])
    prem = {d: sh.get("premium") for d, sh in sheets().items()}
    rows = [r | {"premium": prem.get(r["sheet_day"])} for r in returns(s, labels())]
    os.makedirs(BT, exist_ok=True)
    cols = ["seen", "asof", "domain", "title", "kind", "dir", "new", "src", "vs", "size", "premium", "weekend", "entry", "px", "r_4h", "r_24h", "r_mon"]
    with open(p("labels.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    rules = rule_set(s)
    wk = [r for r in rows if r["weekend"]]
    lines = [f"# Oil priced-in judgment, backtest ({datetime.now(UTC):%Y-%m-%d %H:%M} UTC)", "",
             f"{len(rows)} judged headlines (events and claims the screen found relevant) with prices, {len(wk)} in the weekend window "
             f"(Fri 16:00 to Sun 18:00 New York). Moves are Brent (xyz:BRENTOIL) in the rule's direction, from the first hourly open "
             f"after the last headline of the headline's judge group (groups span up to {JUDGE_SPAN} hours), before costs (about 20-30 bps a round trip). 'per day' averages the headlines of each day "
             f"(each weekend) first, since they share one outcome, and t is across days.", ""]
    for part, sub, keys, tkey in (("All headlines", rows, ["r_4h", "r_24h"], "r_24h"),
                                  ("Weekdays", [r for r in rows if not r["weekend"]], ["r_4h", "r_24h"], "r_24h"),
                                  ("Weekend window", wk, ["r_4h", "r_24h", "r_mon"], "r_mon")):
        lines += [f"## {part}", ""] + table(sub, rules, keys, tkey) + [""]
    lines += ["## Naive direction against the judge (+24h, move in the naive direction)", ""] + crosstab(rows, "r_24h") + [""]
    lines += ["## Same, weekend window (to Monday 10:00 NY)", ""] + crosstab(wk, "r_mon") + [""]
    months = sorted({r["seen"][:7] for r in rows})
    lines += ["## By month (+24h, per day)", "", "| month | Brent | naive | judge: new or update, significant+ | judge + premium asymmetry | always short |",
              "|---|---|---|---|---|---|"]
    for m in months:
        sub = [r for r in rows if r["seen"].startswith(m)]
        a, b = s.last_before(datetime.fromisoformat(m + "-01T00:00:00+00:00")), s.last_before(min(
            datetime.fromisoformat(m + "-01T00:00:00+00:00") + timedelta(days=31), datetime.fromtimestamp(s.end[-1] / 1000, UTC)))
        cells = []
        for name in ("naive: screen direction", "judge: new or update, significant or major", "judge + premium asymmetry", "baseline: always short"):
            fn = rules[name]
            cells.append(day_t([r | {"sig": sg} for r in sub if (sg := fn(r))], "r_24h"))
        lines.append(f"| {m} | {a:.0f} to {b:.0f} | " + " | ".join(cells) + " |")
    lines.append("")
    open(p("report.md"), "w").write("\n".join(lines))
    log("\n".join(lines))


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("candles")
    b = sub.add_parser("build")
    b.add_argument("stage", choices=list(STAGES) + ["screen-fill", "judge-fill"])
    a = sub.add_parser("ask")
    a.add_argument("stage", choices=list(STAGES))
    a.add_argument("--budget-min", type=float, default=300)
    a.add_argument("--workers", type=int, default=4)
    a.add_argument("--save-cmd")
    a.add_argument("--thinking", default="HIGH")
    a.add_argument("--tpm", default="14000", help="input tokens a minute, one value or one per model (comma-separated)")
    a.add_argument("--models", default="", help="comma-separated, first is preferred")
    a.add_argument("--spread", default="first", help="'spread': requests take turns on which model goes first")
    sub.add_parser("score")
    x = ap.parse_args(argv)
    if x.cmd == "candles":
        fetch_candles(p("candles.json"))
    elif x.cmd == "build":
        {"screen": build_screen, "sheet": build_sheet, "judge": build_judge, "screen-fill": fill_screen, "judge-fill": fill_judge}[x.stage]()
    elif x.cmd == "ask":
        ask(x.stage, x.budget_min, x.workers, x.save_cmd, None if x.thinking in ("", "none") else x.thinking,
            tpm=[int(v) for v in x.tpm.split(",") if v], models=[m for m in x.models.split(",") if m] or None,
            spread=x.spread == "spread")
    else:
        score()


if __name__ == "__main__":
    main()
