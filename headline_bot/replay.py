"""Replay one weekend's Gemini readings under the re-read rules (GeminiInterpreter.plan), to see what the rules change.

On Sun 13 Dec 2026 the stronger models' daily allowance ran out at 15:27 UTC, and the batches whose calls needed a re-read
after that were dropped until the window closed. Run from a copy of the headline-state branch's headline/ folder:

    python -m headline_bot.replay gating     offline: the re-reads the rules would have spent, against those spent live
    python -m headline_bot.replay reread     needs GEMINI_API_KEY (workflow mode `replay`): reads every batch that was not
                                             re-read again now, the screen model first, then the stronger model when a
                                             screen call would pass the bot's first checks (as the bot did before the rules);
                                             writes checks/replay/rereads.jsonl
    python -m headline_bot.replay simulate   the weekend's trades on Hyperliquid candles (backtest.Sim): as read live, with
                                             the dropped batches re-read (no daily limit) and under the rules

A reading made now is not the one the bot would have had then: the models answer differently from one request to the
next, the prompt lacks the feed summaries (decisions.jsonl keeps titles only), and it shows the positions the bot really
held. Treat the result as one sample.
"""
from __future__ import annotations
import argparse, copy, csv, json, os, time
from collections import Counter
from datetime import datetime
from .backtest import GDELT_LAG, Bars, Sim, weekend_of
from .clock import weekend_for
from .config import CONFIG
from .gemini import PACIFIC, GeminiInterpreter, Unavailable
from .hl import HL
from .llm import Batch, market_block, user_message

DIR = CONFIG["state_dir"]
OUT = os.path.join(DIR, "checks", "replay")


def load(d: str = DIR) -> tuple[list[dict], list[dict], dict]:
    """(readings of the latest weekend in decisions.jsonl, trades.csv rows, the weekend's market list) from a state folder."""
    recs = []
    with open(os.path.join(d, "decisions.jsonl"), encoding="utf-8") as f:
        for line in f:
            try:
                recs.append(json.loads(line))
            except ValueError:
                continue  # a torn last line
    key = weekend_for(datetime.fromisoformat(recs[-1]["t"]), CONFIG["window"]).key
    recs = [r for r in recs if weekend_for(datetime.fromisoformat(r["t"]), CONFIG["window"]).key == key]
    p = os.path.join(d, "trades.csv")
    trades = list(csv.DictReader(open(p, encoding="utf-8"))) if os.path.exists(p) else []
    state = json.load(open(os.path.join(d, "state.json"), encoding="utf-8"))
    return recs, trades, state["weekend"]["universe"]


def kind(rec: dict) -> str:
    m = rec.get("model", "")
    if "gemini" not in m:
        return "other"      # a Claude reading
    if "(not re-read)" in m:
        return "dropped"    # calls needed a re-read and none was left
    return "reread" if "re-read after" in m else "screen"


def by_id(rec: dict) -> list[dict]:
    """The reading's assessments with 1-based batch ids (Claude session readings name headlines by uid)."""
    idx = {h["uid"]: i for i, h in enumerate(rec["headlines"], 1)}
    out = []
    for a in rec.get("assessments") or []:
        i = a.get("id") or idx.get(a.get("uid"))
        if i:
            out.append({"id": i, "reason": a.get("reason", ""), "calls": a.get("calls") or []})
    return out


def positions_at(trades: list[dict], t: datetime) -> dict:
    """The bot's live paper positions just before its reading at t (a trade the reading opened has the reading's time)."""
    return {r["market"]: {"side": int(r["side"]), "opened": r["opened"], "headline": r["headline"]} for r in trades
            if datetime.fromisoformat(r["opened"]) < t <= datetime.fromisoformat(r["closed"] or "9999-12-31T00:00:00+00:00")}


def prompts(recs: list[dict], trades: list[dict]):
    """(reading, its time, the user message the bot would have sent) for every reading, rebuilt from the readings before
    it: the same earlier relevant headlines (recent_context) and positions. Feed summaries are not kept, so none are shown."""
    recent = []
    for rec in recs:
        now = datetime.fromisoformat(rec["t"])
        ctx = [r for r in recent if r["relevant"]][-CONFIG["recent_context"]:]
        yield rec, now, user_message(now, weekend_for(now, CONFIG["window"]), positions_at(trades, now), ctx, rec["headlines"])
        ids = {a["id"] for a in by_id(rec)}
        recent += [{"seen": h["seen"], "source": h["source"], "title": h["title"], "relevant": i in ids}
                   for i, h in enumerate(rec["headlines"], 1)]


def read_jsonl(p: str) -> list[dict]:
    return [json.loads(x) for x in open(p, encoding="utf-8") if x.strip()] if os.path.exists(p) else []


# ---- the rules over a weekend ---------------------------------------------------------------------------------------
class Gate:
    """GeminiInterpreter.plan over a weekend's readings in time order (what a re-read turned down carries over), with the
    stronger models' daily allowance (resets at midnight Pacific): a batch that wants a re-read when none is left drops
    its calls, as live."""

    def __init__(self, markets: str, cfg: dict = CONFIG):
        self.it = GeminiInterpreter(copy.deepcopy(cfg), key="replay")  # makes no requests
        self.it.bind({})
        self.markets = markets
        self.cap = sum(self.it.cap(m, "confirm") for m in self.it.models("confirm"))
        self.used, self.held, self.log = Counter(), Counter(), []

    def final(self, now: datetime, positions: dict, screen: list[dict], confirm: list[dict] | None) -> list[dict]:
        """The assessments the bot acts on for one batch. confirm: the stronger model's reading if one is known."""
        self.it.state = {"positions": positions}
        b = Batch.model_validate({"relevant": screen})
        flagged, flags, held = self.it.plan(b, self.markets, now)
        self.held.update(h["why"] for h in held)
        day = now.astimezone(PACIFIC).date().isoformat()
        if flagged and confirm is not None and self.used[day] < self.cap:
            self.used[day] += 1
            self.it._remember(flags, Batch.model_validate({"relevant": confirm}), self.markets, now)
            self.log.append({"t": now.isoformat(), "reread": True, "flags": flags})
            return confirm
        if flagged:
            self.log.append({"t": now.isoformat(), "reread": False, "flags": flags,
                             "why": "no re-read left today" if confirm is not None else "no re-read known"})
        return [a.model_dump() for a in self.it._screen_only(b, self.markets, set()).relevant]


def screen_and_confirm(rec: dict, rr: dict | None) -> tuple[list[dict] | None, list[dict] | None]:
    """(the screen's reading, the stronger model's) of one Gemini reading, live or from the replay; None if unknown."""
    k = kind(rec)
    if k == "reread":
        return rec["detail"]["first_reading"]["assessments"], by_id(rec)
    if k == "screen":
        return by_id(rec), None
    if k == "dropped" and rr:
        return rr["screen"]["assessments"], (rr["confirm"] or {}).get("assessments")
    return None, None


def gating(recs, trades, universe, rereads=None, log=print) -> Gate:
    """Re-reads under the rules against the live ones, on the positions the bot really held."""
    g = Gate(market_block(universe))
    rr = {r["t"]: r for r in rereads or []}
    live = Counter()
    for rec in recs:
        now, k = datetime.fromisoformat(rec["t"]), kind(rec)
        live[k] += 1
        screen, confirm = screen_and_confirm(rec, rr.get(rec["t"]))
        if screen is not None:
            g.final(now, positions_at(trades, now), screen, confirm)
    rules = sum(1 for x in g.log if x["reread"])
    wanted = [x for x in g.log if not x["reread"]]
    log(f"Gemini readings: {live['screen'] + live['reread'] + live['dropped']} ({live['reread']} re-read live, "
        f"{live['dropped']} dropped for want of a re-read); Claude readings: {live['other']}")
    log(f"Under the rules: {rules} re-reads; {len(wanted)} batches wanted one that is not known "
        f"({Counter(x['why'] for x in wanted)})")
    log(f"Screen calls held back: {dict(g.held)}")
    for day, n in sorted(g.used.items()):
        log(f"  Pacific day {day}: {n} re-reads of {g.cap}")
    return g


# ---- reading the dropped batches again ------------------------------------------------------------------------------
def reread(recs, trades, universe, out: str = OUT, max_batches: int = 80, minutes: float = 45, retry_wait_s: float = 60,
           log=print):
    """Read every dropped batch again: screen model, then the stronger model when a screen call would pass the bot's first
    checks. Calls at 0.70+ are re-read first (they decide the rules' result), then the rest. The stronger models are
    often busy (503): wait and try again until `minutes` have passed. rereads.jsonl is rewritten after every reading,
    and a later run continues with what is missing."""
    os.makedirs(out, exist_ok=True)
    p = os.path.join(out, "rereads.jsonl")
    rows = {r["t"]: r for r in read_jsonl(p)}
    it = GeminiInterpreter(copy.deepcopy(CONFIG))
    if not it.key:
        raise SystemExit("no GEMINI_API_KEY")
    it.bind({})
    markets = market_block(universe)
    deadline = time.time() + minutes * 60
    brief = lambda r: {"model": r["model"], "assessments": [a.model_dump() for a in r["batch"].relevant]}

    def save():
        with open(p, "w", encoding="utf-8") as f:
            f.writelines(json.dumps(rows[t]) + "\n" for t in sorted(rows))

    texts = {rec["t"]: text for rec, now, text in prompts(recs, trades) if kind(rec) == "dropped"}
    todo = [t for t in texts if t not in rows][:max_batches]
    log(f"{len(texts)} dropped batches: {len(todo)} to screen, "
        f"{sum(1 for r in rows.values() if r['screen_top'] > 0 and not r['confirm'])} screened but not re-read")
    for t in todo:
        notes = []
        try:
            s = it.read("screen", markets, texts[t], notes)
        except Unavailable as e:
            log(f"{t[:16]}: no screen model: {str(e)[:200]}")
            break
        calls = [c for a in s["batch"].relevant for c in a.calls if it._passes(c, markets)]
        top = max((c.confidence for c in calls), default=0.0)
        rows[t] = {"t": t, "screen": brief(s), "screen_top": top, "confirm": None, "notes": notes}
        save()
        log(f"{t[:16]} screen {s['model']}: {len(calls)} calls pass the first checks, top {top:.2f}")
        time.sleep(4)  # free limit: 15 requests a minute
    bar = CONFIG["gemini"]["confirm_min_screen_confidence"]
    want = sorted((t for t, r in rows.items() if t in texts and r["screen_top"] > 0 and not r["confirm"]),
                  key=lambda t: (rows[t]["screen_top"] < bar, t))  # 0.70+ first, then in time order
    for t in want:
        while True:
            try:
                c = it.read("confirm", markets, texts[t], rows[t]["notes"])
                rows[t]["confirm"] = brief(c)
                save()
                log(f"{t[:16]} re-read {c['model']}: {sum(len(a.calls) for a in c['batch'].relevant)} calls")
                break
            except Unavailable as e:
                spent = all(it.left(m, "confirm") <= 0 for m in it.models("confirm"))
                if spent or time.time() + retry_wait_s > deadline:
                    log(f"{t[:16]}: stopped, {'every stronger model is used up today' if spent else 'out of time'}: {str(e)[:200]}")
                    return log(f"requests: {it.summary()}")
                log(f"{t[:16]}: stronger models busy, waiting {retry_wait_s:.0f} s ({str(e)[:120]})")
                time.sleep(retry_wait_s)
        time.sleep(3)
    log(f"done; requests: {it.summary()}")


# ---- trades on candles ----------------------------------------------------------------------------------------------
def to_sim(rec: dict, relevant: list[dict]) -> dict:
    """A live reading in backtest.Sim's shape. Sim prices a headline GDELT_LAG before it was seen (backtest headlines come
    from 15-minute files); the live bot prices it when published or seen, whichever is first."""
    heads = [{"title": h["title"], "source": h["source"], "seen": (min(datetime.fromisoformat(h["published"]),
              datetime.fromisoformat(h["seen"])) + GDELT_LAG).isoformat()} for h in rec["headlines"]]
    return {"t": rec["t"], "headlines": heads, "relevant": relevant}


class GatedSim(Sim):
    """Sim whose readings may depend on the simulated positions (the rules skip markets already held that way)."""

    def run(self, key: str, recs: list[dict], choose) -> None:
        wk = weekend_of(key)
        self.pos, self.cool, self.pnl = {}, {}, 0.0
        for rec in recs:
            t = datetime.fromisoformat(rec["t"])
            self.advance(t.timestamp() * 1000)
            r = to_sim(rec, choose(rec, t, self.pos))
            for a in r["relevant"]:
                if 1 <= a["id"] <= len(r["headlines"]):
                    for c in a["calls"]:
                        self.calls.append(self.consider(wk, t, r["headlines"][a["id"] - 1], c, a["reason"]))
        self.advance(float("inf"))


def simulate(recs, trades, universe, rereads, hl=None, out: str = OUT, log=print) -> dict:
    key = weekend_for(datetime.fromisoformat(recs[-1]["t"]), CONFIG["window"]).key
    rr = {r["t"]: r for r in rereads}
    bars = Bars(hl or HL())
    gate = Gate(market_block(universe))

    def live(rec, t, pos):
        return by_id(rec)

    def no_limit(rec, t, pos):  # the dropped batches as the stronger model reads them now (the screen's if not re-read)
        r = rr.get(rec["t"]) if kind(rec) == "dropped" else None
        if r is None:
            return by_id(rec)
        if r["confirm"]:
            return r["confirm"]["assessments"]
        gate.it.state = {"positions": pos}
        return gate.it._screen_only(Batch.model_validate({"relevant": r["screen"]["assessments"]}), gate.markets, set()).model_dump()["relevant"]

    def rules(rec, t, pos):
        screen, confirm = screen_and_confirm(rec, rr.get(rec["t"]))
        return by_id(rec) if screen is None else gate.final(t, pos, screen, confirm)

    res = {}
    for name, choose in (("live", live), ("dropped batches re-read, no limit", no_limit), ("re-read rules", rules)):
        sim = GatedSim(CONFIG, universe, hl or HL())
        sim.bars = bars
        sim.run(key, recs, choose)
        res[name] = sim
        log(f"{name}: {len(sim.trades)} trades, {sum(t['pnl_usd'] for t in sim.trades):+.2f} USD")
        for t in sim.trades:
            log(f"   {t['market']:<16} {'long ' if t['side'] > 0 else 'short'} ${t['notional']:>5.0f} {t['opened'][5:16]} -> "
                f"{t['closed'][5:16]} {t['reason']:<20} {t['pnl_usd']:+7.2f}  {t['headline'][:80]}")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "trades.csv"), "w", newline="") as f:
        rows = [{"world": n, **t} for n, s in res.items() for t in s.trades]
        if rows:
            w = csv.DictWriter(f, fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
            w.writeheader()
            w.writerows(rows)
    log(f"rules: {sum(1 for x in gate.log if x['reread'])} re-reads; held back {dict(gate.held)}")
    return res


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["gating", "reread", "simulate"])
    ap.add_argument("--dir", default=DIR, help="a copy of the headline-state branch's headline/ folder")
    ap.add_argument("--rereads", default=None, help="rereads.jsonl (default: <dir>/checks/replay/rereads.jsonl)")
    ap.add_argument("--max-batches", type=int, default=80)
    ap.add_argument("--minutes", type=float, default=45, help="reread: give up on busy models after this long")
    a = ap.parse_args(argv)
    recs, trades, universe = load(a.dir)
    out = os.path.join(a.dir, "checks", "replay")
    rereads = read_jsonl(a.rereads or os.path.join(out, "rereads.jsonl"))
    if a.step == "reread":
        return reread(recs, trades, universe, out, a.max_batches, a.minutes)
    lines = []

    def log(s=""):
        print(s)
        lines.append(s)

    gating(recs, trades, universe, rereads, log=log)
    if a.step == "simulate":
        log(f"\nTrades on Hyperliquid candles ({len(rereads)} dropped batches read again):")
        simulate(recs, trades, universe, rereads, out=out, log=log)
        os.makedirs(out, exist_ok=True)
        with open(os.path.join(out, "report.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")


if __name__ == "__main__":
    main()
