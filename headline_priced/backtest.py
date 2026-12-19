"""Backtest the price check against the original headline bot on the same calls.

    python -m headline_priced.backtest build --readings DIR_OR_FILE... --universe FILE...   # price context per call -> requests.jsonl
    python -m headline_priced.backtest ask                                                  # needs GEMINI_API_KEY -> answers.jsonl
    python -m headline_priced.backtest simulate --readings ... --universe ...               # both bots' rules -> report.md

Readings are the original's: backtest files (headline_bot/backtest.py's llm/<friday>.jsonl, including the stand-in reading of
eight weekends) or a live decisions.jsonl. Every call at confidence >= 0.55 with an expected move >= 1% is price-checked at
its reading time plus 2 minutes (the backtest's entry delay), with candles cut off there so nothing later is seen; the model's
knowledge ends before these weekends. `simulate` then replays the original's rules (headline_bot.backtest.Sim) and this bot's
rules on the same Hyperliquid candles. Files live in headline_priced/state/backtest/.
"""
from __future__ import annotations
import argparse, csv, glob, hashlib, json, os, shutil, subprocess, sys, time
from collections import Counter, defaultdict
from datetime import datetime, timedelta, timezone
from headline_bot.backtest import LATENCY, Sim, first_bar_from, mean, slip_bps
from headline_bot.clock import Weekend, utcnow, weekend_for
from headline_bot.hl import HL
from headline_bot.markets import fee_bps
from .checker import PROMPT_VERSION, PriceChecker, decide, in_call_terms, shut_market_gate
from .config import CONFIG
from .context import Series, oriented, price_context, related
from .prompt import user_text
from .readings import calls_of, unconfirmed

UTC = timezone.utc
DIR = os.path.join(CONFIG["state_dir"], "backtest")
INPUTS = "headline_priced/bt_inputs/requests.jsonl"  # a committed copy, for a run on GitHub
GDELT_LAG = timedelta(minutes=15)
BT_MIN_CONF, BT_MIN_MOVE = 0.55, 1.0
WIDTH = {"5m": 300_000, "15m": 900_000, "1h": 3_600_000}


def path(*p):
    return os.path.join(DIR, *p)


# ---- inputs -----------------------------------------------------------------------------------------------
def load_readings(paths: list[str]) -> list[dict]:
    """Readings from backtest files (llm/<friday>.jsonl: 'relevant', no actions) or live decisions.jsonl, oldest first.
    Each gets 'src' and a stable 'key'."""
    files = []
    for p in paths:
        files += sorted(glob.glob(os.path.join(p, "*.jsonl"))) if os.path.isdir(p) else [p]
    out = []
    for fn in files:
        for i, line in enumerate(open(fn)):
            r = json.loads(line)
            if "relevant" in r and "assessments" not in r:
                r = r | {"assessments": r["relevant"], "actions": [], "model": r.get("via", "stand-in reader"), "src": "backtest"}
            else:
                r = r | {"src": "live"}
            r["key"] = r.get("custom_id") or f"live_{r['t'][:19]}_{i}"
            out.append(r)
    return sorted(out, key=lambda r: r["t"])


def load_universe(paths: list[str]) -> dict:
    u = {}
    for p in paths:
        d = json.load(open(p))
        u |= d.get("weekend", {}).get("universe", d) if "weekend" in d else d  # a universe file or a bot's state.json
    return u


def norm(sym: str, u: dict) -> str:
    return f"xyz:{sym}" if sym not in u and f"xyz:{sym}" in u else sym


def t_ref_of(rec: dict, h: dict) -> datetime:
    if rec["src"] == "backtest":  # GDELT: published up to 15 minutes before the window it was seen in
        return datetime.fromisoformat(h["seen"]) - GDELT_LAG
    return min(datetime.fromisoformat(h["published"]), datetime.fromisoformat(h["seen"]))


class Candles:
    """Finest candles still kept by the API, cached on disk: 5m (~17 days back), 15m (~52 days), 1h (~208 days)."""

    def __init__(self, hl: HL | None, cache: str):
        self.hl, self.cache, self.mem = hl, cache, {}
        os.makedirs(cache, exist_ok=True)

    def get(self, sym: str, iv: str) -> list[dict]:
        if (sym, iv) not in self.mem:
            fn = os.path.join(self.cache, f"{sym.replace(':', '_')}_{iv}.json")
            if os.path.exists(fn):
                bars = json.load(open(fn))
            elif self.hl is None:
                bars = []
            else:
                try:
                    bars = self.hl.candles(sym, iv, int((utcnow() - timedelta(days=120)).timestamp() * 1000))
                except Exception:
                    bars = []
                json.dump(bars, open(fn, "w"))
            self.mem[(sym, iv)] = bars
        return self.mem[(sym, iv)]

    def series(self, sym: str, until: datetime) -> Series:
        return Series([(self.get(sym, iv), WIDTH[iv]) for iv in ("5m", "15m", "1h")], until.timestamp() * 1000)


def build(readings: list[str], universes: list[str], log=print, hl=None):
    os.makedirs(DIR, exist_ok=True)
    u = load_universe(universes)
    recs = load_readings(readings)
    cd = Candles(hl if hl is not None else HL(), path("candles"))
    pc = CONFIG["price_check"]
    out, earlier = [], defaultdict(list)  # earlier calls per (weekend, market)
    for rec in recs:
        t = datetime.fromisoformat(rec["t"])
        wk = weekend_for(t, CONFIG["window"])
        t_dec = t + LATENCY
        items, keys = [], set()
        for c in calls_of(rec):
            sym = c["market"] = norm(c["market"], u)
            if c["confidence"] < BT_MIN_CONF or c["expected_move_pct"] < BT_MIN_MOVE or sym not in u:
                continue
            s = cd.series(sym, t_dec)
            px = s.px_at(t_dec.timestamp() * 1000)
            ek = (wk.key, sym)
            if (sym, c["direction"]) not in keys:
                ctx = price_context(s, t_ref_of(rec, c["headline"]), t_dec, wk.open, None, pc["daily_points"])
                if ctx:
                    rel = []
                    for r in related(sym, u[sym]["cls"], u):
                        x = price_context(cd.series(r, t_dec), t_ref_of(rec, c["headline"]), t_dec, wk.open, None, pc["daily_points"])
                        if x:
                            rel.append((r, x))
                    prev = [e for e in earlier[ek] if datetime.fromisoformat(e["t"]) < t_dec - timedelta(minutes=1)]
                    items.append(c | {"id": len(items) + 1, "cls": u[sym]["cls"], "desc": u[sym]["desc"], "ctx": ctx,
                                      "related": rel, "earlier": prev[-pc["earlier_calls_shown"]:]})
                    keys.add((sym, c["direction"]))
            if px:
                earlier[ek].append({"t": t_dec.isoformat(), "direction": c["direction"], "title": c["headline"]["title"][:140], "price": px})
        if not items:
            continue
        backdrop = {}
        for b in ("BTC", "xyz:SP500"):
            x = price_context(cd.series(b, t_dec), t_dec, t_dec, wk.open, None, 2)
            if x:
                backdrop[b] = x
        n = pc["max_calls_per_request"]
        for i in range(0, len(items), n):
            chunk = [it | {"id": j + 1} for j, it in enumerate(items[i:i + n])]
            out.append({"key": f"{rec['key']}#{i // n}", "reading": rec["key"], "weekend": wk.key, "t": rec["t"], "t_dec": t_dec.isoformat(),
                        "src": rec["src"], "text": user_text(t_dec, wk, chunk, backdrop),
                        "items": [{k: it[k] for k in ("id", "market", "direction", "confidence", "expected_move_pct", "horizon_hours",
                                                       "cls", "reason", "model")} | {"title": it["headline"]["title"],
                                  "ctx": {k: v for k, v in it["ctx"].items() if k != "daily"}} for it in chunk]})
    with open(path("requests.jsonl"), "w") as f:
        for r in out:
            f.write(json.dumps(r) + "\n")
    per = Counter(r["weekend"] for r in out)
    log(f"{len(out)} price-check requests, {sum(len(r['items']) for r in out)} calls: " + ", ".join(f"{k} {v}" for k, v in sorted(per.items())))


# ---- ask the model (GitHub Actions, where the key is) ------------------------------------------------------
def rhash(text: str) -> str:
    """Identifies a request: its text and the answer format, so answers in an older format are asked again."""
    return hashlib.sha1(f"v{PROMPT_VERSION}\n{text}".encode()).hexdigest()[:12]


def ask(budget_min: float, log=print, checker=None, pause_s: float = 2.0, save_cmd: str | None = None, save_every: int = 15):
    os.makedirs(DIR, exist_ok=True)
    if os.path.exists(INPUTS):  # a committed set of requests (a run on GitHub) replaces the saved one
        shutil.copy(INPUTS, path("requests.jsonl"))
    reqs = [json.loads(x) for x in open(path("requests.jsonl"))]
    done = {}
    if os.path.exists(path("answers.jsonl")):
        for x in open(path("answers.jsonl")):
            a = json.loads(x)
            if a.get("checks") is not None:
                done[(a["key"], a.get("hash"))] = a
    ck = checker or PriceChecker(CONFIG)
    state = {}
    if os.path.exists(path("allowance.json")):
        state = json.load(open(path("allowance.json")))
    ck.bind(state)
    stop_at = time.time() + budget_min * 60
    for r in reqs:
        r["hash"] = rhash(r["text"])
    todo = [r for r in reqs if (r["key"], r["hash"]) not in done]
    log(f"{len(reqs)} requests, {len(done)} answered before, {len(todo)} to ask")
    n_ok, asked, failed, again = 0, 0, [], False
    queue = list(todo)
    while queue:
        r = queue.pop(0)
        if time.time() > stop_at:
            log("time budget used; run again to continue")
            break
        asked += 1
        try:
            res = ck.check(r["text"])
            rec = {"key": r["key"], "hash": r["hash"], "model": res["model"], "seconds": res["seconds"], "usage": res["usage"], "notes": res.get("notes", []),
                   "checks": {str(k): v for k, v in res["checks"].items()}, "text": res.get("text", "")[:3000]}
            n_ok += 1
        except Exception as e:
            rec = {"key": r["key"], "hash": r["hash"], "error": f"{type(e).__name__}: {str(e)[:300]}", "checks": None}
            log(f"{r['key']}: {rec['error']}")
            failed.append(r)
            if "GeminiError" in rec["error"]:
                break
        with open(path("answers.jsonl"), "a") as f:
            f.write(json.dumps(rec) + "\n")
        json.dump(state, open(path("allowance.json"), "w"))
        if asked % save_every == 0:
            log(f"{asked} asked, {n_ok} answered")
            if save_cmd:
                subprocess.run(save_cmd, shell=True, check=False)  # partial results reach the state branch during a long run
        time.sleep(pause_s)  # stay well inside the per-minute allowance
        if not queue and failed and not again:  # the free tier is often busy: ask the failed ones once more
            again, queue, failed = True, failed, []
            log(f"{len(queue)} failed; asking them once more in a minute")
            time.sleep(60)
    log(f"answered {n_ok} now; allowance today: {ck.summary()}")


# ---- replay both bots --------------------------------------------------------------------------------------
def answers() -> dict[tuple[str, str, str], dict]:
    """(reading key, market, direction) -> check, from answers.jsonl and requests.jsonl (the latest answer to each request)."""
    reqs = {}
    for x in open(path("requests.jsonl")):
        r = json.loads(x)
        reqs[r["key"]] = r | {"hash": rhash(r["text"])}
    out = {}
    for x in open(path("answers.jsonl")):
        a = json.loads(x)
        if not a.get("checks") or a["key"] not in reqs or a.get("hash") != reqs[a["key"]]["hash"]:
            continue
        r = reqs[a["key"]]
        for it in r["items"]:
            chk = a["checks"].get(str(it["id"]))
            if chk:
                out[(r["reading"], it["market"], it["direction"])] = in_call_terms(chk, it["direction"]) | {
                    "model": a["model"], "item": it, "t": r["t"], "weekend": r["weekend"]}
    return out


def request_items() -> dict[tuple[str, str, str], dict]:
    """(reading key, market, direction) -> the call as built for the check (with its price context), answered or not."""
    out = {}
    for x in open(path("requests.jsonl")):
        r = json.loads(x)
        for it in r["items"]:
            out[(r["reading"], it["market"], it["direction"])] = it | {"t": r["t"], "weekend": r["weekend"]}
    return out


def to_sim(rec: dict, u: dict) -> dict:
    """A reading in the shape headline_bot.backtest.Sim replays: id-based assessments, headline seen = its reference time + lag."""
    heads = []
    for h in rec["headlines"]:
        if rec["src"] == "live":  # Sim takes the price at seen - 15 min (GDELT); live headlines carry their real time
            h = h | {"seen": (t_ref_of(rec, h) + GDELT_LAG).isoformat()}
        heads.append(h)
    rel = []
    for i, h in enumerate(rec["headlines"], 1):
        a = next((a for a in rec["assessments"] if a.get("id") == i or (a.get("uid") and a.get("uid") == h.get("uid"))), None)
        if a:
            rel.append({"id": i, "reason": a.get("reason", ""), "calls": a.get("calls") or []})
    return {"t": rec["t"], "key": rec["key"], "model": str(rec.get("model", "")), "headlines": heads, "relevant": rel}


class PricedSim(Sim):
    """The original's backtest replay with this bot's rule: a call is traded only on the price check's verdict, with its
    remaining move and confidence; no other priced-in rule."""

    def __init__(self, cfg, universe, hl, checks, fade=False, items=None, shut_rule=True):
        super().__init__(cfg, universe, hl)
        self.checks, self.fade, self.items, self.shut_rule = checks, fade, items or {}, shut_rule
        self.key, self.model = None, ""

    def run_weekend(self, fri, recs):
        """Sim.run_weekend, remembering which reading each call came from (the checks are keyed by reading)."""
        wk = weekend_for(datetime.fromisoformat(recs[0]["t"]), CONFIG["window"]) if recs else None
        self.pos, self.cool, self.pnl = {}, {}, 0.0
        for rec in sorted(recs, key=lambda r: r["t"]):
            t = datetime.fromisoformat(rec["t"])
            self.advance(t.timestamp() * 1000)
            self.key, self.model = rec.get("key", ""), rec.get("model", "")
            for a in rec["relevant"]:
                if not 1 <= a["id"] <= len(rec["headlines"]):
                    continue
                h = rec["headlines"][a["id"] - 1]
                for c in a["calls"]:
                    self.calls.append(self.consider(wk, t, h, c, a["reason"]))
        self.advance(float("inf"))

    def consider(self, wk, t, h, c, reason):
        T, pc = self.T, CONFIG["price_check"]
        sym = norm(c["market"].strip(), self.u)
        side0 = 1 if c["direction"] == "long" else -1
        conf, exp = max(0.0, min(1.0, c["confidence"])), max(0.0, min(50.0, c["expected_move_pct"]))
        row = {"weekend": wk.key, "t": t.isoformat(), "headline": h["title"], "market": sym, "class": self.u.get(sym, {}).get("cls", ""),
               "direction": c["direction"], "confidence": conf, "expected_move_pct": exp, "action": "skip", "why": ""}
        if sym not in self.u:
            return row | {"why": "not in the market list"}
        if conf < pc["candidate_min_confidence"] or exp < pc["candidate_min_move_pct"]:
            return row | {"why": "below the bar"}
        if unconfirmed(self.model):
            return row | {"why": "first reading only"}
        cls = self.u[sym]["cls"]
        bars, ms = self.bars.get(sym, wk)
        i_in = first_bar_from(bars, t + LATENCY)
        if i_in is None:
            return row | {"why": "no candles"}
        px_in = bars[i_in]["o"]
        entry_t = datetime.fromtimestamp(bars[i_in]["t"] / 1000, UTC)
        chk = self.checks.get((self.key, sym, c["direction"]))
        if chk:
            row |= {"verdict": chk["verdict"], "remaining_move_pct": chk["remaining_move_pct"], "check_confidence": chk["confidence"],
                    "check_reason": chk["reason"]}
        if sym in self.pos:
            if self.pos[sym]["side"] == side0:
                return row | {"why": "already holding"}
            if conf < T["min_confidence"]:
                return row | {"why": "opposite call below the bar"}
            self.walk(sym, bars[i_in]["t"])
            if sym not in self.pos:
                return row | {"why": "position already stopped"}
            self.close(sym, i_in, px_in, "reversed_by_headline")
            return row | {"action": "close", "why": "opposite call"}
        it = self.items.get((self.key, sym, c["direction"]))
        gate = shut_market_gate(it, pc | {"shut_markets_need_move": self.shut_rule}) if it else None
        if gate:  # shut market that has not really moved: decided without the check, like the live bot
            action, why, chk = gate
            row["decided_by"] = "rule"
        elif chk is None:
            return row | {"why": "no price check"}
        else:
            action, why = decide(chk, pc | {"fade_overshoot": self.fade}, T["min_expected_move_pct"])
            row["decided_by"] = "check"
        if action == "skip":
            return row | {"why": why}
        side = side0 if action == "follow" else -side0
        exp2, conf2 = abs(chk["remaining_move_pct"]), chk["confidence"]
        exit_by = wk.stock_exit if cls != "crypto" else min(entry_t + timedelta(hours=max(1.0, min(48.0, c["horizon_hours"]))), wk.crypto_exit)
        if cls == "crypto" and (wk.crypto_exit - entry_t).total_seconds() / 3600 < T["crypto_min_hours_left"]:
            return row | {"why": "too close to crypto exit"}
        if self.cool.get(sym) and entry_t < self.cool[sym]:
            return row | {"why": "cooldown"}
        if self.pnl <= -T["weekend_loss_limit_usd"]:
            return row | {"why": "weekend loss limit"}
        if len(self.pos) >= T["max_positions"]:
            return row | {"why": "max positions"}
        size = T["min_notional_usd"] + (T["max_notional_usd"] - T["min_notional_usd"]) * max(0.0, min(1.0, (conf2 - T["min_confidence"]) / 0.25))
        size = min(size, T["max_gross_usd"] - sum(p["notional"] for p in self.pos.values()))
        if size < T["min_notional_usd"]:
            return row | {"why": "max gross"}
        slip, fee = slip_bps(self.u[sym]["adv_usd"]), fee_bps(sym, T)
        if exp2 < T["min_edge_cost_mult"] * 2 * (fee + slip) / 100:
            return row | {"why": "too small for costs"}
        entry = px_in * (1 + side * slip / 1e4)
        stop_pct = max(T["stop_min_pct"], min(T["stop_max_pct"], exp2 * T["stop_mult"]))
        self.pos[sym] = {"wk": wk, "cls": cls, "side": side, "notional": size, "entry": entry, "slip": slip, "fee": fee,
                         "stop": entry * (1 - side * stop_pct / 100), "exit_by": exit_by, "i": i_in, "bars": bars, "ms": ms,
                         "opened": entry_t, "headline": h["title"], "conf": conf2, "exp": exp2, "already": 0.0}
        return row | {"action": "open" if action == "follow" else "open_fade", "notional": round(size, 2)}


def replay(sim_cls, readings, u, hl, done_before: datetime, bars=None, **kw):
    """Replay every weekend whose Monday exit has passed; returns (sim, {friday: trades, pnl, winners})."""
    sim = sim_cls(CONFIG, u, hl, **kw)
    if bars is not None:
        sim.bars = bars  # share fetched candles between the two replays
    by_wk = defaultdict(list)
    for r in readings:
        wk = weekend_for(datetime.fromisoformat(r["t"]), CONFIG["window"])
        if wk.stock_exit <= done_before:
            by_wk[wk.key].append(to_sim(r, u))
    per = {}
    for fri, recs in sorted(by_wk.items()):
        n0 = len(sim.trades)
        sim.run_weekend(fri, recs)
        wt = sim.trades[n0:]
        per[fri] = {"trades": len(wt), "pnl": sum(t["pnl_usd"] for t in wt), "winners": sum(1 for t in wt if t["pnl_usd"] > 0)}
    return sim, per


def simulate(readings: list[str], universes: list[str], log=print, hl=None, fade=False, candidate_bar: float | None = None):
    """Replays the original bot and this bot twice: with the current rules and with the rule for shut markets switched off
    (how the bot decided before Dec 2026), all on the same candles."""
    u = load_universe(universes)
    recs = load_readings(readings)
    hl = hl or HL()
    checks, items = answers(), request_items()
    now = utcnow()
    pc = CONFIG["price_check"]
    keep = pc["candidate_min_confidence"]
    if candidate_bar is not None:
        pc["candidate_min_confidence"] = candidate_bar
    try:
        base, per_b = replay(Sim, recs, u, hl, now)
        kw = {"bars": base.bars, "checks": checks, "fade": fade, "items": items}
        mine, per_m = replay(PricedSim, recs, u, hl, now, shut_rule=pc["shut_markets_need_move"], **kw)
        old, per_o = replay(PricedSim, recs, u, hl, now, shut_rule=False, **kw)
    finally:
        pc["candidate_min_confidence"] = keep
    k = lambda t, m, d, title: (t, m, d, title)
    fwd = {k(c["t"], c["market"], c["direction"], c["headline"]): c for c in base.calls}
    did = {k(c["t"], c["market"], c["direction"], c["headline"]): c for c in mine.calls}
    did_old = {k(c["t"], c["market"], c["direction"], c["headline"]): c for c in old.calls}
    act = lambda c: (c.get("action") or "") + (f": {c['why']}" if c.get("why") else "")
    rows = []
    for (rk, sym, d), it in items.items():
        chk = checks.get((rk, sym, d), {})
        t = datetime.fromisoformat(it["t"]).isoformat()
        key = k(t, sym, d, it["title"])
        b, m, o = fwd.get(key, {}), did.get(key, {}), did_old.get(key, {})
        rows.append({"weekend": it["weekend"], "t": t, "market": sym, "class": it["cls"], "direction": d, "headline": it["title"],
                     "confidence": it["confidence"], "expected_move_pct": it["expected_move_pct"],
                     "moved_since_headline_pct": oriented(it["ctx"], 1 if d == "long" else -1)["since_headline"],
                     "moved_weekend_pct": oriented(it["ctx"], 1 if d == "long" else -1)["weekend"],
                     "verdict": chk.get("verdict", ""), "price_direction": chk.get("price_direction", ""), "move_pct": chk.get("move_pct"),
                     "remaining_move_pct": chk.get("remaining_move_pct"), "check_confidence": chk.get("confidence"),
                     "check_reason": chk.get("reason", ""), "checked_by": chk.get("model", ""),
                     "rule_decides": shut_market_gate(it, pc) is not None,
                     **{x: b.get(x) for x in ("fwd_1h_bps", "fwd_4h_bps", "fwd_12h_bps", "fwd_exit_bps")},
                     "original": act(b), "priced_aware": act(m), "priced_aware_before": act(o)})
    rows.sort(key=lambda r: r["t"])
    sfx = ("_fade" if fade else "") + (f"_bar{candidate_bar:.2f}" if candidate_bar is not None else "")
    write(path(f"trades_original{sfx}.csv"), base.trades)
    write(path(f"trades_priced{sfx}.csv"), mine.trades)
    write(path(f"trades_priced_before{sfx}.csv"), old.trades)
    write(path(f"calls_checked{sfx}.csv"), rows)
    report(per_b, per_m, per_o, base, mine, old, rows, fade, candidate_bar, sfx, log)


def write(fn, rows):
    if not rows:
        return
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with open(fn, "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def report(per_b, per_m, per_o, base, mine, old, rows, fade, candidate_bar, sfx, log=print):
    stat = lambda xs: f"{mean(xs):+.0f} ({sum(1 for x in xs if x > 0) / len(xs):.0%})" if xs else "-"
    pc = CONFIG["price_check"]
    L = [f"# Price check backtest ({utcnow():%Y-%m-%d %H:%M} UTC)", "",
         f"Same calls, replayed on Hyperliquid candles: the headline bot, the price-aware bot with today's rules, and the "
         f"price-aware bot as it decided before the rule for shut markets (stock, index and commodity perps are checked only "
         f"once the price has moved {pc['shut_market_min_moved_frac']:.0%} of the expected move the call's way"
         f"{'' if pc['shut_markets_need_move'] else '; switched off in this run'}). Price-aware bot: calls from confidence "
         f"{pc['candidate_min_confidence'] if candidate_bar is None else candidate_bar:.2f}, "
         f"{'fading' if fade else 'not fading'} overshoots. Only weekends whose Monday exit has passed.", "",
         "| weekend (Fri) | headline bot trades | P&L | price-aware trades | P&L | before the rule: trades | P&L |",
         "|---|---|---|---|---|---|---|"]
    for k in sorted(set(per_b) | set(per_m) | set(per_o)):
        b, m, o = (x.get(k, {"trades": 0, "pnl": 0}) for x in (per_b, per_m, per_o))
        L.append(f"| {k} | {b['trades']} | ${b['pnl']:+,.2f} | {m['trades']} | ${m['pnl']:+,.2f} | {o['trades']} | ${o['pnl']:+,.2f} |")
    for name, s, per in (("Headline bot", base, per_b), ("Price-aware", mine, per_m), ("Price-aware before the rule", old, per_o)):
        tr = s.trades
        L.append(f"\n**{name}: {len(tr)} trades, ${sum(t['pnl_usd'] for t in tr):+,.2f}, average {mean([t['net_bps'] for t in tr]):+.0f} bps net, "
                 f"{sum(1 for t in tr if t['pnl_usd'] > 0)} winners; {sum(1 for v in per.values() if v['pnl'] > 0)} of {len(per)} weekends up.**")
    L += ["", "## Does the verdict sort the calls?", "",
          "Every price-checked call: the market's move in the first reading's direction from the entry bar, in bps: mean (share right).", "",
          "Calls on the same market, side and weekend move together, so the last column counts each such group once (the mean of "
          "its calls).", "",
          "| verdict | calls | +1h | +4h | to exit | groups | to exit, per group |", "|---|---|---|---|---|---|---|"]
    by = defaultdict(list)
    pending = [r for r in rows if r.get("fwd_exit_bps") is None]
    for r in rows:
        if r.get("fwd_exit_bps") is not None and r["verdict"]:
            by[r["verdict"]].append(r)

    def groups(rs):
        g = defaultdict(list)
        for r in rs:
            if r.get("fwd_exit_bps") is not None:
                g[(r["weekend"], r["market"], r["direction"])].append(r["fwd_exit_bps"])
        return [mean(x) for x in g.values()]
    for v in ("not_priced", "partly_priced", "priced_in", "overshot"):
        rs = by.get(v, [])
        gs = groups(rs)
        L.append(f"| {v} | {len(rs)} | {stat([r['fwd_1h_bps'] for r in rs if r.get('fwd_1h_bps') is not None])} | "
                 f"{stat([r['fwd_4h_bps'] for r in rs if r.get('fwd_4h_bps') is not None])} | "
                 f"{stat([r['fwd_exit_bps'] for r in rs if r.get('fwd_exit_bps') is not None])} | {len(gs)} | {stat(gs)} |")
    if pending:
        L.append(f"\n{len(pending)} checked calls are not counted: their weekend's exit has not passed yet, or there were no candles.")
    for lo, hi in ((0.60, 1.01), (0.0, 0.60)):
        rs = [r for r in rows if lo <= r["confidence"] < hi and r.get("fwd_exit_bps") is not None]
        L.append(f"\nFirst reading confidence {lo:.2f}-{min(hi, 1):.2f}: " + ", ".join(
            f"{v} {len([r for r in rs if r['verdict'] == v])} -> {stat([r['fwd_exit_bps'] for r in rs if r['verdict'] == v and r.get('fwd_exit_bps') is not None])}"
            for v in ("not_priced", "partly_priced", "priced_in", "overshot")))
    bar = CONFIG["price_check"]["candidate_min_confidence"] if candidate_bar is None else candidate_bar
    cand = [r for r in rows if r["confidence"] >= bar and r.get("fwd_exit_bps") is not None]
    L += ["", f"Where the two bots disagree (calls from confidence {bar:.2f}; move to exit in the call's direction, bps: mean (share right)):", "",
          "| headline bot | price-aware | calls | to exit |", "|---|---|---|---|"]
    for o in (True, False):
        for m in (True, False):
            rs = [r["fwd_exit_bps"] for r in cand if r["original"].startswith("open") == o and r["priced_aware"].startswith("open") == m]
            L.append(f"| {'opened' if o else 'skipped'} | {'opened' if m else 'skipped'} | {len(rs)} | {stat(rs)} |")
    tradable = [r for r in rows if r["verdict"] in CONFIG["price_check"]["follow_verdicts"]]
    rest = [r for r in rows if r not in tradable and r["verdict"]]
    L += ["", "Trade-worthy by the check (not or partly priced, any confidence): " + stat([r["fwd_exit_bps"] for r in tradable if r.get("fwd_exit_bps") is not None])
          + f" ({stat(groups(tradable))} per group); the rest: " + stat([r["fwd_exit_bps"] for r in rest if r.get("fwd_exit_bps") is not None])
          + f" ({stat(groups(rest))} per group).", ""]
    for name, s_ in (("Headline bot", base), ("Price-aware", mine)):
        tr = sorted(t["pnl_usd"] for t in s_.trades)
        if len(tr) > 2:
            L.append(f"{name} without its best and worst trade: ${sum(tr[1:-1]):+,.2f} on {len(tr) - 2} trades.")
    L.append("")
    L += ["## Price-aware trades", "", "| weekend | market | side | P&L | net bps | exit | headline |", "|---|---|---|---|---|---|---|"]
    L += [f"| {t['weekend']} | {t['market']} | {'L' if t['side'] > 0 else 'S'} | ${t['pnl_usd']:+.2f} | {t['net_bps']:+.0f} | {t['reason']} | "
          f"{t['headline'][:80].replace('|', '/')} |" for t in mine.trades]
    L += ["", "## Headline bot trades", "", "| weekend | market | side | P&L | net bps | exit | headline |", "|---|---|---|---|---|---|---|"]
    L += [f"| {t['weekend']} | {t['market']} | {'L' if t['side'] > 0 else 'S'} | ${t['pnl_usd']:+.2f} | {t['net_bps']:+.0f} | {t['reason']} | "
          f"{t['headline'][:80].replace('|', '/')} |" for t in base.trades]
    ruled = [r for r in rows if r["rule_decides"] and r.get("fwd_exit_bps") is not None]
    L += ["## The rule for shut markets", "",
          f"{len(ruled)} calls on stock, index and commodity perps had not moved {pc['shut_market_min_moved_frac']:.0%} of the "
          f"expected move the call's way when checked, so today's bot decides them without the check. Move to exit in the call's "
          f"direction, bps: mean (share right), by what the check had said:", "",
          "| check's verdict | calls | to exit | groups | to exit, per group |", "|---|---|---|---|---|"]
    for v in ("not_priced", "partly_priced", "priced_in", "overshot"):
        rs = [r for r in ruled if r["verdict"] == v]
        if rs:
            L.append(f"| {v} | {len(rs)} | {stat([r['fwd_exit_bps'] for r in rs])} | {len(groups(rs))} | {stat(groups(rs))} |")
    moved = [r for r in rows if r["class"] != "crypto" and not r["rule_decides"] and r.get("fwd_exit_bps") is not None]
    L.append(f"\nShut-market calls that had moved, so the check still decides: {len(moved)}, " + ", ".join(
        f"{v} {len([r for r in moved if r['verdict'] == v])}" for v in ("not_priced", "partly_priced", "priced_in", "overshot")) + ".")
    changed = [r for r in rows if r["priced_aware"] != r["priced_aware_before"]]
    L += ["", f"Calls the rule changed ({len(changed)}):", "",
          "| time | call | first reading | check said | before the rule | now | to exit, bps |", "|---|---|---|---|---|---|---|"]
    for r in changed:
        fx = "" if r.get("fwd_exit_bps") is None else f"{r['fwd_exit_bps']:+.0f}"
        L.append(f"| {r['t'][:16]} | {r['market']} {r['direction']} | {r['expected_move_pct']:.1f}% at {r['confidence']:.2f} | "
                 f"{r['verdict']} | {r['priced_aware_before'][:60]} | {r['priced_aware'][:60]} | {fx} |")
    L.append("")
    why = Counter(c["why"] or c["action"] for c in mine.calls if c.get("why") != "below the bar")
    L += ["", "What happened to the price-aware bot's candidate calls: " + ", ".join(f"{k}: {v}" for k, v in why.most_common(15)), ""]
    open(path(f"report{sfx}.md"), "w").write("\n".join(L) + "\n")
    log("\n".join(L))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("step", choices=["build", "ask", "simulate"])
    ap.add_argument("--readings", nargs="*", default=[])
    ap.add_argument("--universe", nargs="*", default=[])
    ap.add_argument("--budget-min", type=float, default=60.0)
    ap.add_argument("--save-cmd", help="ask: command that saves partial results every 15 requests")
    ap.add_argument("--fade", action="store_true")
    ap.add_argument("--candidate-bar", type=float, help="simulate: price-check calls from this first-reading confidence")
    a = ap.parse_args()
    os.makedirs(DIR, exist_ok=True)
    if a.step == "build":
        build(a.readings, a.universe)
    elif a.step == "ask":
        ask(a.budget_min, save_cmd=a.save_cmd)
    else:
        simulate(a.readings, a.universe, fade=a.fade, candidate_bar=a.candidate_bar)
    sys.exit(0)
