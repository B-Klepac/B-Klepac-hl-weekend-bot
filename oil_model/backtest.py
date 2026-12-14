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
from .prompts import (JUDGE, JUDGE_SCHEMA, SCREEN, SCREEN_SCHEMA, SHEET, SHEET_SCHEMA, judge_user, screen_user, sheet_ok,
                      sheet_text, sheet_user)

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
JUDGE_CONTEXT = 20        # earlier relevant headlines shown for context (last 24 hours)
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
    """Usable answers by request id (a garbled sheet is left out, so the next run asks for it again)."""
    fn = p("answers", f"{stage}.jsonl")
    out = {}
    if os.path.exists(fn):
        for line in open(fn):
            if line.strip():
                a = json.loads(line)
                if stage != "sheet" or sheet_ok(a["data"]):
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
    user = judge_user(f"{t:%a %Y-%m-%d} 00:00 UTC", sheet_text(sh[day]), context(s, t, days_shown=5), ctx, chunk)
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
        tpm: list[int] | None = None, models: list[str] | None = None, spread: bool = False, alternate: bool = False,
        timeout_s: int = 300):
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
    if stage == "judge":   # random order: whatever is answered when a run stops is a fair sample of the whole period
        random.Random(7).shuffle(reqs)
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
    g = Gemma(models, {m: Pacer(rpm=20, tpm=t) for m, t in per_model.items()}, thinking=thinking, timeout_s=timeout_s,
              alternate=alternate, busy_retry_s=(10, 20, 40, 60) if alternate else (15, 45, 90))
    log(f"models {per_model} (input tokens a minute), thinking {thinking}, {workers} workers, {'spread' if spread else 'first model preferred'}")
    t0 = time.time()
    progress = p("answers", f"{stage}.progress.txt")    # saved with the answers, so a run can be watched while it works

    def plog(msg):
        log(msg)
        with open(progress, "a") as f:
            f.write(f"{datetime.now(UTC):%Y-%m-%d %H:%M:%S} {msg}\n")

    plog(f"start: {len(reqs) - len(done & {r['id'] for r in reqs})} to ask; models {per_model}, {workers} workers")
    c = run_all(g, reqs, done, write, budget_min * 60, workers=workers, log=plog, on_progress=save, spread=spread,
                progress_every=10)
    plog(g.stats_line())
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
    out = {}
    for rq in read_inputs("judge"):
        a = ans.get(rq["id"])
        if not a:
            continue
        for it in a["data"].get("items", []):
            try:
                i = int(it["i"]) - 1
            except (TypeError, ValueError, KeyError):
                continue
            if not 0 <= i < len(rq["uids"]) or rq["uids"][i] in out:   # out of range, or a repeated item: first answer counts
                continue
            u = rq["uids"][i]
            out[u] = by_uid[u] | scr.get(u, {}) | {"asof": rq["asof"], "sheet_day": rq["day"], "model": a.get("model", ""),
                                                   "new": it.get("new"), "src": it.get("src"), "vs": it.get("vs"), "size": it.get("size")}
    return sorted(out.values(), key=lambda r: (r["asof"], r["seen"]))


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
HEAD = {"r_4h": "+4h", "r_24h": "+24h", "r_mon": "to Mon 10:00 NY"}
JUDGE_FIELDS = ("new", "src", "vs", "size")
PLACEBO_RUNS = 200


def stat(vals: list[float]) -> str:
    if not vals:
        return "-"
    m = statistics.mean(vals)
    hit = sum(v > 0 for v in vals) / len(vals)
    return f"{m:+.0f} bps, {hit:.0%} right (n={len(vals)})"


def cluster(r: dict) -> str:
    """Headlines that share an outcome: the same UTC day on weekdays, the same weekend (Monday exit) in the weekend window."""
    return "wk" + monday_exit(acted(r)).date().isoformat() if r["weekend"] else acted(r).date().isoformat()


def per_day(rows: list[dict], sig: list, key: str) -> list[float]:
    """Mean signed move of each day's (weekend's) signals."""
    by = defaultdict(list)
    for r, sg in zip(rows, sig):
        if sg and key in r:
            by[r["cl"]].append(sg * r[key])
    return [statistics.mean(v) for v in by.values()]


def tstat(d: list[float]) -> str:
    if len(d) < 3:
        return f"{len(d)} days" if d else "-"
    m, sd = statistics.mean(d), statistics.stdev(d)
    return f"{m:+.0f} bps, t {m / (sd / len(d) ** 0.5):.1f} ({len(d)})" if sd else f"{m:+.0f} bps ({len(d)})"


def prepare(s: Series, rows: list[dict]) -> list[dict]:
    """Facts per headline that the rules use and that do not depend on Gemma's labels."""
    typ = {}
    for r in rows:
        t = acted(r)
        a, b = s.last_before(t), s.last_before(t - timedelta(hours=24))
        r["mom"] = None if not a or not b or a == b else (1 if a > b else -1)
        d = r["sheet_day"]
        if d not in typ:
            t0 = datetime.fromisoformat(d).replace(tzinfo=UTC)
            typ[d] = (s.last_before(t0), typical_move(s, t0))
        b0, tm = typ[d]
        r["moved"] = (a / b0 - 1) / tm if a and b0 and tm else None   # move since the sheet, in typical days
        r["cl"] = cluster(r)
    return rows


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


def not_moved(r):
    """The judged call, unless Brent already moved at least a typical day's move that way since the sheet (00:00 UTC)."""
    sg = SIDE.get(r.get("vs"))
    if not sg or not judged(r):
        return None
    return None if r.get("moved") is not None and sg * r["moved"] >= 1 else sg


def rule_set():
    return {
        "naive: screen direction": lambda r: SIDE.get(r.get("dir")),
        "judge: tighter/looser, any": lambda r: SIDE.get(r.get("vs")),
        "judge: new or update, significant or major": lambda r: SIDE.get(r.get("vs")) if judged(r) else None,
        "judge + premium asymmetry": asym,
        "judge, unless Brent already moved a typical day that way": not_moved,
        "judge: major only": lambda r: SIDE.get(r.get("vs")) if r.get("size") == "major" else None,
        "baseline: always short": lambda r: -1,
        "baseline: last 24h momentum": lambda r: r.get("mom"),
    }


def fields_of(name: str) -> tuple:
    return ("dir",) if name.startswith("naive") else JUDGE_FIELDS if name.startswith("judge") else ()


def shuffles(rows: list[dict], k: int, seed: int = 7):
    """k ways to move every headline's labels to another headline of the same day (weekend): the day's labels, in time order,
    are rotated by a random offset. Unlike a plain shuffle this keeps runs of similar labels together (news comes in bursts),
    so the test is not fooled by bursts that happen to line up with a move."""
    rng = random.Random(seed)
    by = defaultdict(list)
    for i, r in enumerate(rows):
        by[r["cl"]].append(i)
    for idx in by.values():
        idx.sort(key=lambda i: (rows[i]["asof"], rows[i]["seen"]))
    for _ in range(k):
        perm = list(range(len(rows)))
        for idx in by.values():
            n = len(idx)
            if n < 2:
                continue
            off = rng.randrange(1, n)
            for j, a in enumerate(idx):
                perm[a] = idx[(j + off) % n]
        yield perm


def placebo(rows: list[dict], fn, fields: tuple, metric, k: int = PLACEBO_RUNS) -> list:
    """metric(signals) for the same rule on shuffled labels: what the rule earns from each day's mix of labels and from its
    filters alone, without Gemma matching labels to the right headlines."""
    lab = [{f: r.get(f) for f in fields} for r in rows]
    return [metric([fn(r | lab[perm[i]]) for i, r in enumerate(rows)]) for perm in shuffles(rows, k)]


def placebo_table(rows: list[dict], rules: dict, keys: list[str], k: int = PLACEBO_RUNS, keep: list | None = None,
                  window: str = "") -> list[str]:
    out = ["| rule | " + " | ".join(HEAD[x] for x in keys) + " |", "|---" * (len(keys) + 1) + "|"]
    for name, fn in rules.items():
        fl = fields_of(name)
        if not fl:
            continue
        metric = lambda sig: {x: statistics.mean(d) if (d := per_day(rows, sig, x)) else 0.0 for x in keys}
        act = metric([fn(r) for r in rows])
        sims = placebo(rows, fn, fl, metric, k)
        cells = []
        for x in keys:
            v = sorted(m[x] for m in sims)
            pval = sum(m >= act[x] for m in v) / len(v)
            cells.append(f"{act[x]:+.0f} bps vs {statistics.mean(v):+.0f} (95th pct {v[int(0.95 * (len(v) - 1))]:+.0f}), p {pval:.2f}")
            if keep is not None:
                keep.append({"window": window, "rule": name, "horizon": HEAD[x], "actual": round(act[x], 1),
                             "rotated_mean": round(statistics.mean(v), 1), "rotated_p2_5": round(v[int(0.025 * (len(v) - 1))], 1),
                             "rotated_p5": round(v[int(0.05 * (len(v) - 1))], 1),
                             "rotated_p95": round(v[int(0.95 * (len(v) - 1))], 1),
                             "rotated_p97_5": round(v[int(0.975 * (len(v) - 1))], 1), "p": round(pval, 3)})
        out.append(f"| {name} | " + " | ".join(cells) + " |")
    return out


def table(rows, rules, keys, tkey) -> list[str]:
    out = ["| rule | " + " | ".join(HEAD[k] for k in keys) + f" | per {'weekend' if tkey == 'r_mon' else 'day'} ({HEAD[tkey]}) |",
           "|---" * (len(keys) + 2) + "|"]
    for name, fn in rules.items():
        sig = [fn(r) for r in rows]
        out.append(f"| {name} | " + " | ".join(stat([sg * r[k] for r, sg in zip(rows, sig) if sg and k in r]) for k in keys)
                   + f" | {tstat(per_day(rows, sig, tkey))} |")
    return out


def spread(rows, sig, key) -> str:
    """Drift-neutral: on each day (weekend), Brent's move after the rule's up signals minus its move after its down signals;
    mean and t across the days that have both. Oil's trend over the period cancels out."""
    by = defaultdict(lambda: ([], []))
    for r, sg in zip(rows, sig):
        if sg and key in r:
            by[r["cl"]][0 if sg > 0 else 1].append(r[key])
    return tstat([statistics.mean(u) - statistics.mean(dn) for u, dn in by.values() if u and dn])


def spread_table(rows, rules, keys) -> list[str]:
    out = ["| rule | short share | " + " | ".join(HEAD[k] for k in keys) + " |", "|---" * (len(keys) + 2) + "|"]
    for name, fn in rules.items():
        if name.startswith("baseline: always"):
            continue
        sig = [fn(r) for r in rows]
        n = [x for x in sig if x]
        share = f"{sum(x < 0 for x in n) / len(n):.0%}" if n else "-"
        out.append(f"| {name} | {share} | " + " | ".join(spread(rows, sig, k) for k in keys) + " |")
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


def weekends(s: Series, rows: list[dict]) -> list[dict]:
    """Per weekend in the sample: the decision moment (Sunday 17:00 New York, an hour before the futures reopen), Brent's move
    from then to Monday 10:00 New York, its move over the weekend before (from Friday 17:00), and the headlines by then."""
    from headline_bot.clock import NY
    end = datetime.fromtimestamp(s.end[-1] / 1000, UTC)
    by = defaultdict(list)
    for i, r in enumerate(rows):
        if r["weekend"]:
            by[r["cl"]].append(i)
    out = []
    for cl in sorted(by):
        mon = date.fromisoformat(cl[2:])
        sun, fri = mon - timedelta(days=1), mon - timedelta(days=3)
        exit_t = datetime(mon.year, mon.month, mon.day, 10, 0, tzinfo=NY).astimezone(UTC)
        dec = datetime(sun.year, sun.month, sun.day, 17, 0, tzinfo=NY).astimezone(UTC)
        fri_close = datetime(fri.year, fri.month, fri.day, 17, 0, tzinfo=NY).astimezone(UTC)
        e = s.entry_at(dec)
        if exit_t > end or not e:
            continue
        out.append({"mon": mon, "reopen": (s.last_before(exit_t) / e[1] - 1) * 1e4,
                    "wkmove": (s.last_before(dec) / s.last_before(fri_close) - 1) * 1e4,
                    "by_dec": [i for i in by[cl] if acted(rows[i]) <= dec], "all": by[cl]})
    return out


def first_bets(rows, sig, wks) -> list[float]:
    """One bet per weekend: the first signal of the weekend, held from its moment to Monday 10:00 NY."""
    out = []
    for w in wks:
        first = min((i for i in w["all"] if sig[i]), key=lambda i: acted(rows[i]), default=None)
        if first is not None and "r_mon" in rows[first]:
            out.append(sig[first] * rows[first]["r_mon"])
    return out


def net_dirs(sig, wks) -> list[tuple[int, float]]:
    out = []
    for w in wks:
        net = sum(sig[i] or 0 for i in w["by_dec"])
        if net:
            out.append((1 if net > 0 else -1, w["reopen"]))
    return out


def bets_line(name: str, v: list[float], sims: list[float] | None = None) -> str:
    if len(v) < 2:
        return f"| {name} | {len(v)} | - | - | - | - |"
    m, sd = statistics.mean(v), statistics.stdev(v)
    t = f"{m / (sd / len(v) ** 0.5):.1f}" if sd else "-"
    pl = "-"
    if sims:
        q = sorted(sims)
        pl = f"{statistics.mean(q):+.0f} (95th pct {q[int(0.95 * (len(q) - 1))]:+.0f}), p {sum(x >= m for x in q) / len(q):.2f}"
    return f"| {name} | {len(v)} | {m:+.0f} bps | {sum(x > 0 for x in v)}/{len(v)} | {t} | {pl} |"


def weekend_section(s: Series, wk: list[dict], rules: dict, k: int = PLACEBO_RUNS) -> list[str]:
    """Net bets are tested by dealing the same longs and shorts to random weekends (does the direction match the weekend?);
    first-headline bets by rotating labels within each weekend, as above."""
    wks = weekends(s, wk)
    rng = random.Random(11)
    out = ["| rule | weekends | per weekend | right | t | random placement |", "|---|---|---|---|---|---|"]
    for name, fn in rules.items():
        fl = fields_of(name)
        if not fl:
            continue
        sig = [fn(r) for r in wk]
        nd = net_dirs(sig, wks)
        sims = []
        for _ in range(k):
            dirs = [d for d, _ in nd]
            rng.shuffle(dirs)
            sims.append(statistics.mean(d * m for d, (_, m) in zip(dirs, nd)) if nd else 0.0)
        out.append(bets_line(f"{name} (net at Sun 17:00 NY)", [d * m for d, m in nd], sims if len({d for d, _ in nd}) > 1 else None))
        fsims = []
        for perm in shuffles(wk, k):
            sg = [fn(r | {x: wk[perm[i]].get(x) for x in fl}) for i, r in enumerate(wk)]
            v = first_bets(wk, sg, wks)
            fsims.append(statistics.mean(v) if v else 0.0)
        out.append(bets_line(f"{name} (first headline)", first_bets(wk, sig, wks), fsims))
    out.append(bets_line("baseline: always short (Sun 17:00 NY)", [-w["reopen"] for w in wks]))
    out.append(bets_line("baseline: fade the weekend move (Sun 17:00 NY)", [(-1 if w["wkmove"] > 0 else 1) * w["reopen"] for w in wks if w["wkmove"]]))
    names = list(rules)[:6]
    out += ["", "Per weekend: Brent's weekend move (Fri 17:00 to Sun 17:00 NY), its move from Sun 17:00 to Mon 10:00 NY, and each "
            "rule's net count of signals by Sun 17:00 NY (+ = up).", "",
            "| Monday | weekend bps | reopen bps | naive | judge any | judge sig+ | judge + premium | judge not moved | judge major |",
            "|---" * 9 + "|"]
    for w in wks:
        cells = [f"{sum(rules[n](wk[i]) or 0 for i in w['by_dec']):+d}" for n in names]
        out.append(f"| {w['mon']:%b %d} | {w['wkmove']:+.0f} | {w['reopen']:+.0f} | " + " | ".join(cells) + " |")
    return out


def score(log=print, k: int = PLACEBO_RUNS):
    s = Series(load_candles(p("candles.json"))["xyz:BRENTOIL"])
    prem = {d: sh.get("premium") for d, sh in sheets().items()}
    rows = prepare(s, [r | {"premium": prem.get(r["sheet_day"])} for r in returns(s, labels())])
    os.makedirs(BT, exist_ok=True)
    cols = ["seen", "asof", "domain", "title", "kind", "dir", "new", "src", "vs", "size", "premium", "weekend", "entry", "px",
            "moved", "r_4h", "r_24h", "r_mon"]
    with open(p("labels.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction="ignore")
        w.writeheader()
        w.writerows(rows)
    rules = rule_set()
    wd = [r for r in rows if not r["weekend"]]
    wk = [r for r in rows if r["weekend"]]
    keep = []
    lines = [f"# Oil priced-in judgment, backtest ({datetime.now(UTC):%Y-%m-%d %H:%M} UTC)", "",
             f"{len(rows)} judged headlines (events and claims the screen found relevant) with prices, {len(wk)} in the weekend window "
             f"(Fri 16:00 to Sun 18:00 New York). Moves are Brent (xyz:BRENTOIL) in the rule's direction, from the first hourly open "
             f"after the last headline of the headline's judge group (groups span up to {JUDGE_SPAN} hours), before costs (about "
             f"20-30 bps a round trip). Headlines of one day (one weekend) share one outcome, so results are averaged per day "
             f"(weekend) first and t is across days.", "",
             "## Do the labels know more than chance?", "",
             f"Each rule against the same rule with its labels moved to other headlines of the same day (weekend): the day's labels, "
             f"in time order, rotated by a random offset, {k} times. That keeps the day's mix of up and down calls, its bursts and the "
             "rule's filters, so the rotated version earns whatever oil's trend and the filters give. p is the share of rotations "
             "that did at least as well (about 0.5 for labels that carry no information; many rules are tested, so expect an "
             "occasional p under 0.05 by luck). Average move per day (weekend).", "",
             "Weekdays:", ""] + placebo_table(wd, rules, ["r_4h", "r_24h"], k, keep, "weekdays") + [
             "", "Weekend window:", ""] + placebo_table(wk, rules, ["r_4h", "r_mon"], k, keep, "weekend") + [""]
    for part, sub, keys, tkey in (("All headlines", rows, ["r_4h", "r_24h"], "r_24h"), ("Weekdays", wd, ["r_4h", "r_24h"], "r_24h"),
                                  ("Weekend window", wk, ["r_4h", "r_24h", "r_mon"], "r_mon")):
        lines += [f"## {part}", ""] + table(sub, rules, keys, tkey) + [""]
    lines += ["## Drift-neutral check: move after up signals minus move after down signals, same day (weekend)", "",
              "Oil rose from July to mid-October and fell after, so a rule that leans short looks good late in the sample. This "
              "compares the rule's up and down calls on the same day, so the trend cancels; 'short share' is how often the rule "
              "says down.", "", "Weekdays:", ""] + spread_table(wd, rules, ["r_4h", "r_24h"])
    lines += ["", "Weekend window:", ""] + spread_table(wk, rules, ["r_4h", "r_mon"]) + [""]
    lines += ["## One bet per weekend (to Monday 10:00 NY, before costs)", ""] + weekend_section(s, wk, rules, k) + [""]
    prim = rules["judge: new or update, significant or major"]
    lines += ["## Primary rule by Gemma model (requests took turns on the models)", "", "| model | headlines | weekdays +4h | weekdays +24h | weekend to Mon |",
              "|---|---|---|---|---|"]
    for m in sorted({r.get("model", "") for r in rows}):
        a, b = [r for r in wd if r.get("model") == m], [r for r in wk if r.get("model") == m]
        lines.append(f"| {m or '?'} | {len(a) + len(b)} | {tstat(per_day(a, [prim(r) for r in a], 'r_4h'))} | "
                     f"{tstat(per_day(a, [prim(r) for r in a], 'r_24h'))} | {tstat(per_day(b, [prim(r) for r in b], 'r_mon'))} |")
    lines.append("")
    lines += ["## Naive direction against the judge (+24h, move in the naive direction)", ""] + crosstab(rows, "r_24h") + [""]
    lines += ["## Same, weekend window (to Monday 10:00 NY)", ""] + crosstab(wk, "r_mon") + [""]
    lines += ["## By month (+24h, per day)", "", "| month | Brent | naive | judge: new or update, significant+ | judge + premium asymmetry | always short |",
              "|---|---|---|---|---|---|"]
    for m in sorted({r["seen"][:7] for r in rows}):
        sub = [r for r in rows if r["seen"].startswith(m)]
        t0 = datetime.fromisoformat(m + "-01T00:00:00+00:00")
        a, b = s.last_before(t0), s.last_before(min(t0 + timedelta(days=31), datetime.fromtimestamp(s.end[-1] / 1000, UTC)))
        cells = [tstat(per_day(sub, [rules[n](r) for r in sub], "r_24h")) for n in
                 ("naive: screen direction", "judge: new or update, significant or major", "judge + premium asymmetry", "baseline: always short")]
        lines.append(f"| {m} | {a:.0f} to {b:.0f} | " + " | ".join(cells) + " |")
    lines.append("")
    with open(p("placebo.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(keep[0]) if keep else ["rule"])
        w.writeheader()
        w.writerows(keep)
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
    a.add_argument("--spread", default="first", help="'spread': requests take turns on which model goes first; "
                   "'alternate': spread, and a busy model hands the request straight to the next one")
    a.add_argument("--timeout", type=int, default=300, help="seconds to wait for one answer")
    sc = sub.add_parser("score")
    sc.add_argument("--shuffles", type=int, default=PLACEBO_RUNS)
    x = ap.parse_args(argv)
    if x.cmd == "candles":
        fetch_candles(p("candles.json"))
    elif x.cmd == "build":
        {"screen": build_screen, "sheet": build_sheet, "judge": build_judge, "screen-fill": fill_screen, "judge-fill": fill_judge}[x.stage]()
    elif x.cmd == "ask":
        ask(x.stage, x.budget_min, x.workers, x.save_cmd, None if x.thinking in ("", "none") else x.thinking,
            tpm=[int(v) for v in x.tpm.split(",") if v], models=[m for m in x.models.split(",") if m] or None,
            spread=x.spread in ("spread", "alternate"), alternate=x.spread == "alternate", timeout_s=x.timeout)
    else:
        score(k=x.shuffles)


if __name__ == "__main__":
    main()
