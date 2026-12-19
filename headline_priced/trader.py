"""Paper trader of the price-aware variant. It reads the original headline bot's readings instead of reading headlines itself,
so both bots act on the same calls; before opening a trade it shows the call and the market's recent prices to the price check
(checker.py) and trades only what the check says is not yet in the price, sized on the check's remaining move and confidence.

Everything else is the original's code and settings: market list, fills against the live order book, sizes, stops, exits at
the horizon or Monday 10:00 New York, loss limit. Public market data only: no keys for trading, no orders."""
from __future__ import annotations
import json, re
from collections import Counter
from datetime import datetime, timedelta
from headline_bot.clock import Weekend, fmt, utcnow, weekend_for
from headline_bot.hl import HL
from headline_bot.markets import fee_bps, fill
from headline_bot.trader import SYD, Trader, clamp
from .checker import decide, in_call_terms, shut_market_gate
from .context import Series, oriented, price_context, related
from .prompt import user_text
from .readings import calls_of, read_new, unconfirmed

HOUR_MS = 3_600_000


class PricedTrader(Trader):
    def __init__(self, cfg: dict, checker=None, hl: HL | None = None, log_print: bool = True):
        super().__init__(cfg, interpreter=None, hl=hl, sources=[], log_print=log_print)
        self.checker = checker
        self.pc, self.src = cfg["price_check"], cfg["source"]
        for k, v in {"src_t": None, "src_offset": 0, "checks": [], "checked": {}, "retry": []}.items():
            self.s.setdefault(k, v)
        if checker is not None and hasattr(checker, "bind"):
            checker.bind(self.s)
        self._closing = None
        self._bars: dict = {}

    # ---- the weekend loop ---------------------------------------------------------------------------
    def tick(self, now: datetime | None = None):
        now = now or utcnow()
        wk = weekend_for(now, self.cfg["window"])
        phase = wk.phase(now)
        mids = self.mids() if (self.s["positions"] or phase in ("entry", "hold")) else {}
        self.manage(now, mids)
        if phase == "entry":
            self.start_weekend(now, wk)
            self.follow(now, wk, mids)
        else:
            self.follow(now, wk, mids, act=False)  # outside the window: just move past the readings
        self.save()
        self.write_status(now, wk, mids)
        return phase

    def follow(self, now: datetime, wk: Weekend, mids: dict, act: bool = True):
        """New readings of the original bot -> price checks for the calls that could trade -> paper trades."""
        recs, self.s["src_offset"] = read_new(self.src["decisions"], self.s["src_offset"], self.s["src_t"])
        if recs:
            self.s["src_t"] = recs[-1]["t"]
        if not act:
            self.s["retry"] = []
            return
        w = self.s["weekend"]
        max_age = timedelta(minutes=self.src["max_reading_age_min"])
        cands, stale, seen = [], 0, set()
        for c in self.due_retries(now, max_age):  # calls whose price check failed earlier (model busy), oldest first
            why = self.prefilter(c, now, wk, mids)
            key = (c["market"], c["direction"])
            if why is None and key not in seen:
                seen.add(key)
                cands.append(c)
            elif why:
                self.record(now, c, None, "skip", why)
        for rec in recs:
            t = datetime.fromisoformat(rec["t"])
            if t < wk.open:
                continue
            w["readings"] = w.get("readings", 0) + 1
            for c in calls_of(rec):
                if now - t > max_age:
                    stale += 1
                    continue
                if c["confidence"] < self.pc["context_min_confidence"] or c["expected_move_pct"] < self.pc["candidate_min_move_pct"]:
                    continue
                u = self.s["weekend"]["universe"]
                if c["market"] not in u and f"xyz:{c['market']}" in u:
                    c["market"] = f"xyz:{c['market']}"
                self.remember(c, now, mids)  # shown to later checks, even when below the trading bar
                why = self.prefilter(c, now, wk, mids)
                if why == "":
                    continue  # below the bar: not this bot's business
                key = (c["market"], c["direction"])
                if why is None and key in seen:
                    why = "same call already being checked"
                if why is None:
                    seen.add(key)
                    cands.append(c)
                else:
                    self.record(now, c, None, "skip", why)
        if stale:
            self.log(f"{stale} calls in readings older than {self.src['max_reading_age_min']} min were not acted on (stale)")
        if cands:
            self.check_and_trade(now, wk, mids, cands)

    def due_retries(self, now: datetime, max_age: timedelta) -> list[dict]:
        """Calls to price-check again: their last check failed at least retry_failed_every_min ago and their reading is
        still fresh. Calls whose reading went stale are dropped."""
        keep, due, gone = [], [], 0
        every = timedelta(minutes=self.pc["retry_failed_every_min"])
        for c in self.s["retry"]:
            if now - datetime.fromisoformat(c["reading_t"]) > max_age:
                gone += 1
            elif now - datetime.fromisoformat(c["failed_t"]) >= every:
                due.append(c)
            else:
                keep.append(c)
        if gone:
            self.s["weekend"]["unchecked"] = self.s["weekend"].get("unchecked", 0) + gone
            self.log(f"gave up on {gone} call(s) whose price check kept failing until their reading was "
                     f"{self.src['max_reading_age_min']} min old")
        self.s["retry"] = keep
        return due

    def prefilter(self, c: dict, now: datetime, wk: Weekend, mids: dict) -> str | None:
        """None = worth a price check; '' = below the bar (ignored); else why not. Checked before asking, to save requests."""
        T, pc, u = self.T, self.pc, self.s["weekend"]["universe"]
        sym = c["market"]
        if sym not in u and f"xyz:{sym}" in u:
            sym = c["market"] = f"xyz:{sym}"
        if c["confidence"] < pc["candidate_min_confidence"] or c["expected_move_pct"] < pc["candidate_min_move_pct"]:
            return ""
        if unconfirmed(c["model"]):
            return "first reading only (the headline bot already held this market, so no stronger model re-read it)"
        if sym not in u:
            return "not in the market list"
        side = 1 if c["direction"] == "long" else -1
        if sym in self.s["positions"]:
            p = self.s["positions"][sym]
            if p["side"] == side:
                return "already holding this direction"
            if c["confidence"] < T["min_confidence"]:
                return "opposite call below the bar"
            if sym in mids:  # news against an open position closes it, as in the original bot
                self.close(sym, mids[sym], "reversed_by_headline", now)
                return "closed the opposite position"
            return "opposite call but no live price"
        if u[sym]["cls"] == "crypto" and (wk.crypto_exit - now).total_seconds() / 3600 < T["crypto_min_hours_left"]:
            return "too close to the crypto exit time"
        cd = self.s["cooldown"].get(sym)
        if cd and now.isoformat() < cd:
            return "cooldown after a recent trade in this market"
        if self.s["weekend_pnl"].get(wk.key, 0.0) <= -T["weekend_loss_limit_usd"]:
            return "weekend loss limit hit"
        if len(self.s["positions"]) >= T["max_positions"]:
            return "max positions open"
        if T["max_gross_usd"] - sum(p["notional"] for p in self.s["positions"].values()) < T["min_notional_usd"]:
            return "max gross exposure reached"
        last = self.s["checked"].get(f"{sym}|{c['direction']}")
        if last and now - datetime.fromisoformat(last["t"]) < timedelta(minutes=pc["recheck_after_min"]):
            return f"checked {int((now - datetime.fromisoformat(last['t'])).total_seconds() // 60)} min ago: {last['verdict']}"
        if sym not in mids:
            return "no live price"
        return None

    def remember(self, c: dict, now: datetime, mids: dict):
        """Calls on each market this weekend, so later checks can see how the market moved after earlier headlines."""
        calls = self.s["weekend"].setdefault("calls", [])
        px = mids.get(c["market"])
        if px:
            calls.append({"t": now.isoformat(), "market": c["market"], "direction": c["direction"],
                          "title": c["headline"]["title"][:140], "price": px})
            del calls[:-200]

    # ---- price data ---------------------------------------------------------------------------------
    def series(self, sym: str, now: datetime, since: datetime) -> Series:
        if sym not in self._bars:
            n = int(now.timestamp() * 1000)
            h1 = self.hl.candles(sym, "1h", n - 21 * 24 * HOUR_MS, n)
            m5 = self.hl.candles(sym, "5m", int(since.timestamp() * 1000), n)
            self._bars[sym] = Series([(m5, 300_000), (h1, HOUR_MS)])
        return self._bars[sym]

    def context(self, sym: str, t_ref: datetime, now: datetime, wk: Weekend, px_now: float | None) -> dict | None:
        since = min(t_ref, wk.open) - timedelta(hours=7)
        return price_context(self.series(sym, now, since), t_ref, now, wk.open, px_now, self.pc["daily_points"])

    # ---- checks and trades --------------------------------------------------------------------------
    def check_and_trade(self, now: datetime, wk: Weekend, mids: dict, cands: list[dict]):
        self._bars = {}
        u = self.s["weekend"]["universe"]
        items = []
        for c in cands:
            sym = c["market"]
            t_ref = min(datetime.fromisoformat(c["headline"]["published"]), datetime.fromisoformat(c["headline"]["seen"]))
            try:
                ctx = self.context(sym, t_ref, now, wk, mids.get(sym))
                rel = [(r, self.context(r, t_ref, now, wk, mids.get(r))) for r in related(sym, u[sym]["cls"], u)]
            except Exception as e:
                self.record(now, c, None, "skip", f"market data error: {str(e)[:80]}")
                continue
            if not ctx:
                self.record(now, c, None, "skip", "no price history")
                continue
            earlier = [e for e in self.s["weekend"].get("calls", []) if e["market"] == sym
                       and datetime.fromisoformat(e["t"]) < now - timedelta(minutes=1)][-self.pc["earlier_calls_shown"]:]
            it = c | {"id": len(items) + 1, "cls": u[sym]["cls"], "desc": u[sym]["desc"], "ctx": ctx,
                      "related": [(r, x) for r, x in rel if x], "earlier": earlier}
            gate = shut_market_gate(it, self.pc) if self.checker is not None else None
            if gate:  # stock, index or commodity perp that has not really moved yet: no check needed
                self.act_on_rule(now, wk, mids, it, *gate)
                continue
            items.append(it)
        if not items:
            return
        backdrop = {}
        for b in ("BTC", "xyz:SP500"):
            try:
                x = self.context(b, now, now, wk, mids.get(b))
                if x:
                    backdrop[b] = x
            except Exception:
                pass
        n = self.pc["max_calls_per_request"]
        for i in range(0, len(items), n):
            chunk = [it | {"id": j + 1} for j, it in enumerate(items[i:i + n])]
            self.ask(now, wk, mids, chunk, backdrop)

    def ask(self, now: datetime, wk: Weekend, mids: dict, chunk: list[dict], backdrop: dict):
        if self.checker is None:
            for it in chunk:
                self.record(now, it, None, "skip", "no price check (no GEMINI_API_KEY)")
            return
        text = user_text(now, wk, chunk, backdrop)
        try:
            res = self.checker.check(text)
        except Exception as e:
            self.log(f"price check failed: {type(e).__name__}: {str(e)[:300]}")
            for it in chunk:
                self.record(now, it, None, "skip", "price check unavailable; trying again in a few minutes")
                self.s["retry"].append({k: v for k, v in it.items() if k not in ("id", "cls", "desc", "ctx", "related", "earlier")}
                                       | {"failed_t": now.isoformat()})
            return
        for note in res.get("notes", []):
            self.log(note)
        min_move = self.T["min_expected_move_pct"]
        opened = 0
        for it in chunk:
            chk = res["checks"].get(it["id"])
            if chk is None:
                self.record(now, it, None, "skip", "price check gave no answer for this call", res)
                continue
            chk = in_call_terms(chk, it["direction"])
            self.s["checked"][f"{it['market']}|{it['direction']}"] = {"t": now.isoformat(), "verdict": chk["verdict"]}
            action, why = decide(chk, self.pc, min_move)
            if action != "skip":
                action, why = self.open_checked(it, chk, action, now, wk, mids)
                opened += action in ("follow", "fade")
            self.record(now, it, chk, action, why, res)
        self.log(f"{res['model']} checked {len(chunk)} call(s) in {res['seconds']} s: "
                 + "; ".join(f"{it['market']} {it['direction']} -> {res['checks'].get(it['id'], {}).get('verdict', 'no answer')}"
                             for it in chunk) + f"; {opened} opened")

    def act_on_rule(self, now: datetime, wk: Weekend, mids: dict, it: dict, action: str, why: str, chk: dict):
        """A call decided without the check (checker.shut_market_gate): opened on the first reading's numbers, or skipped."""
        self.s["checked"][f"{it['market']}|{it['direction']}"] = {"t": now.isoformat(), "verdict": chk["verdict"]}
        if action != "skip":
            action, why_open = self.open_checked(it, chk, action, now, wk, mids)
            if action == "skip":
                why = why_open
        self.record(now, it, chk, action, why, {"model": "rule: no real move yet"})

    def open_checked(self, it: dict, chk: dict, action: str, now: datetime, wk: Weekend, mids: dict) -> tuple[str, str]:
        """Open a paper trade on the check's numbers. Returns (action, why); ('skip', why) if a trading rule says no."""
        T, sym = self.T, it["market"]
        side0 = 1 if it["direction"] == "long" else -1
        side = side0 if action == "follow" else -side0
        exp, conf = abs(chk["remaining_move_pct"]), chk["confidence"]
        if sym in self.s["positions"]:  # e.g. a long and a short call on one market in the same batch: the first one stands
            return "skip", "a position in this market was opened on another call just before"
        if len(self.s["positions"]) >= T["max_positions"]:
            return "skip", "max positions open"
        size = T["min_notional_usd"] + (T["max_notional_usd"] - T["min_notional_usd"]) * clamp((conf - T["min_confidence"]) / 0.25, 0, 1)
        size = min(size, T["max_gross_usd"] - sum(p["notional"] for p in self.s["positions"].values()))
        if size < T["min_notional_usd"]:
            return "skip", "max gross exposure reached"
        try:
            f = fill(self.hl, sym, side, size)
        except Exception as e:
            return "skip", f"market data error: {str(e)[:80]}"
        if not f:
            return "skip", "order book too thin"
        px, mid, slip = f
        if slip > T["max_slippage_bps"]:
            return "skip", f"order book too thin: {slip:.0f} bps slippage"
        cost_pct = 2 * (fee_bps(sym, T) + slip) / 100
        if exp < T["min_edge_cost_mult"] * cost_pct:
            return "skip", f"remaining move {exp:.2f}% too small for costs ({cost_pct:.2f}% round trip)"
        if it["cls"] == "crypto":
            exit_by = min(now + timedelta(hours=clamp(it["horizon_hours"], 1.0, 48.0)), wk.crypto_exit)
        else:
            exit_by = wk.stock_exit
        stop_pct = clamp(exp * T["stop_mult"], T["stop_min_pct"], T["stop_max_pct"])
        moved = oriented(it["ctx"], side0)["since_headline"]
        h = it["headline"]
        self.s["positions"][sym] = {
            "cls": it["cls"], "side": side, "notional": round(size, 2), "entry": px, "entry_mid": mid, "slip_bps": round(slip, 1),
            "fee_bps": fee_bps(sym, T), "stop": px * (1 - side * stop_pct / 100), "tp": None, "exit_by": exit_by.isoformat(),
            "opened": now.isoformat(), "weekend": wk.key, "headline": h["title"], "source": h["source"], "published": h["published"],
            "confidence": round(conf, 2), "expected_move_pct": round(exp, 2), "already_moved_pct": round(moved or 0.0, 2),
            "kind": action, "verdict": chk["verdict"], "orig_conf": it["confidence"], "orig_exp": it["expected_move_pct"],
            "check_reason": chk["reason"]}
        self.changed = True
        self.log(f"OPEN  {sym} {'LONG' if side > 0 else 'SHORT'} ${size:,.0f} @ {px:.6g} ({action}, {chk['verdict']}: "
                 f"{chk['remaining_move_pct']:+.1f}% left, conf {conf:.2f}; first reading {it['expected_move_pct']:.1f}% at "
                 f"{it['confidence']:.2f}; moved {moved or 0:+.2f}% since headline; stop {stop_pct:.1f}%, exit {fmt(exit_by)}) "
                 f"on: {h['title'][:100]}")
        return action, chk["verdict"]

    def record(self, now: datetime, c: dict, chk: dict | None, action: str, why: str, res: dict | None = None):
        """One line per call this bot looked at: the status page shows the latest, checks.jsonl keeps all."""
        o = oriented(c["ctx"], 1 if c["direction"] == "long" else -1) if c.get("ctx") else {}
        row = {"t": now.isoformat(), "reading_t": c["reading_t"], "read_by": c["model"][:60], "title": c["headline"]["title"][:140],
               "source": c["headline"]["source"], "published": c["headline"]["published"], "market": c["market"],
               "direction": c["direction"], "confidence": c["confidence"], "expected_move_pct": c["expected_move_pct"],
               "moved_since_headline_pct": None if o.get("since_headline") is None else round(o["since_headline"], 2),
               "action": action, "why": why, "original": c.get("orig_action", "") + (f": {c['orig_why']}" if c.get("orig_why") else "")}
        if chk:
            row |= {"verdict": chk["verdict"], "price_direction": chk["price_direction"], "move_pct": chk["move_pct"],
                    "remaining_move_pct": chk["remaining_move_pct"], "check_confidence": chk["confidence"],
                    "check_reason": chk["reason"], "checked_by": (res or {}).get("model", "")}
        self.s["checks"].append(row)
        del self.s["checks"][:-80]
        full = row | ({"context": {k: v for k, v in c["ctx"].items() if k != "daily"}} if c.get("ctx") else {})
        if res and res.get("usage"):
            full["usage"] = res["usage"]
        self._append_jsonl("checks.jsonl", full)

    # ---- trade log ----------------------------------------------------------------------------------
    def close(self, sym: str, mid: float, reason: str, now: datetime):
        self._closing = self.s["positions"].get(sym)
        try:
            super().close(sym, mid, reason, now)
        finally:
            self._closing = None

    def _log_trade(self, row: dict):
        p = self._closing or {}
        super()._log_trade(row | {"kind": p.get("kind", ""), "verdict": p.get("verdict", ""),
                                  "first_reading_confidence": p.get("orig_conf", ""), "first_reading_move_pct": p.get("orig_exp", "")})

    # ---- status page --------------------------------------------------------------------------------
    def original_state(self) -> dict:
        try:
            return json.load(open(self.src["state"]))
        except (OSError, ValueError):
            return {}

    def write_status(self, now: datetime, wk: Weekend, mids: dict):
        w, s, o = self.s["weekend"], self.s, self.original_state()
        syd = lambda t: f"{t.astimezone(SYD):%a %d %b %H:%M} Sydney"
        L = ["# Price-aware headline bot status", "",
             f"Updated {fmt(now)} = {syd(now)}. Paper trading only: no keys for trading, no real orders.", "",
             "Acts on the same headline readings as the headline bot, but before each trade a second model (the price check) "
             "sees the market's recent prices and judges how much of the news is already in the price; the bot trades only the "
             "move it says is left. On stock, index and commodity perps, whose home markets are shut for the weekend, the check "
             "decides only once the price has moved at least half the expected way; until then calls trade like the headline "
             "bot's. Same markets, sizes, stops and exit times as the headline bot.", "",
             f"Weekend of Fri {wk.key}: calls taken {fmt(wk.open)} to {fmt(wk.entry_close)}; crypto closed by {fmt(wk.crypto_exit)}, "
             f"stock/index/commodity trades held to {fmt(wk.stock_exit)}. Now: **{wk.phase(now)}**.", ""]
        L.append(f"Realized P&L: **${s['realized_usd']:+,.2f}** on a ${self.T['equity_usd']:,} simulated account (since {s['started'][:16]} UTC).")
        if self.s.get("src_t"):
            lag = (now - datetime.fromisoformat(self.s["src_t"])).total_seconds() / 60
            L.append(f"\nLatest reading of the headline bot seen: {fmt(datetime.fromisoformat(self.s['src_t']))} ({lag:.0f} min ago).")
        if w.get("key"):
            n_chk = sum(1 for c in s["checks"] if c.get("verdict") not in (None, "no_move_yet") and c["t"] >= w.get("started", ""))
            n_rule = sum(1 for c in s["checks"] if c.get("verdict") == "no_move_yet" and c["t"] >= w.get("started", ""))
            L.append(f"This weekend: {w.get('readings', 0)} readings followed, {n_chk} calls price-checked and {n_rule} decided "
                     f"without a check because the price had not really moved yet (counts from the last 80 calls)"
                     + (f", {w['unchecked']} calls not traded because the price check stayed unavailable (Gemma busy) for "
                        f"{self.src['max_reading_age_min']} minutes" if w.get("unchecked") else "") + ".")
        if self.checker is not None:
            L.append(f"Price checks today (free daily allowance, separate from the headline bot's Gemini models): {self.checker.summary()}.")
        else:
            L.append("**No GEMINI_API_KEY secret, so calls are not price-checked and no trades open.**")
        wk_keys = sorted(set(s["weekend_pnl"]) | set(o.get("weekend_pnl", {})))
        if wk_keys:
            L += ["", "## P&L by weekend (Friday date)", "", "| weekend | this bot | headline bot |", "|---|---|---|"]
            for k in wk_keys:
                mine, theirs = s["weekend_pnl"].get(k), o.get("weekend_pnl", {}).get(k)
                L.append(f"| {k} | {'-' if mine is None else f'${mine:+,.2f}'} | {'-' if theirs is None else f'${theirs:+,.2f}'} |")
            L.append("\nThe headline bot's column counts from its own start (2026-12-12); this bot started later.")
        L += ["", "## Open positions", ""]
        if not s["positions"]:
            L.append("None.")
        else:
            L += ["| market | side | kind | notional | entry | now | unrealized | stop | exit by | check | headline |",
                  "|---|---|---|---|---|---|---|---|---|---|---|"]
            for sym, p in s["positions"].items():
                m = mids.get(sym, p["entry"])
                ur = p["notional"] * p["side"] * (m / p["entry"] - 1)
                L.append(f"| {sym} | {'LONG' if p['side'] > 0 else 'SHORT'} | {p.get('kind', '')} | ${p['notional']:,.0f} | {p['entry']:.6g} | "
                         f"{m:.6g} | ${ur:+,.2f} | {p['stop']:.6g} | {p['exit_by'][:16]}Z | {p.get('verdict', '')}: "
                         f"{p.get('check_reason', '')[:80].replace('|', '/')} | {p['headline'][:80].replace('|', '/')} |")
        if o.get("positions"):
            L.append("\nHeadline bot's open positions: " + ", ".join(f"{k} {'LONG' if p['side'] > 0 else 'SHORT'}" for k, p in o["positions"].items()) + ".")
        if s["checks"]:
            L += ["", "## Latest calls looked at", "",
                  "| time (UTC) | headline | call | first reading | moved since headline | price check | left | conf | this bot | headline bot |",
                  "|---|---|---|---|---|---|---|---|---|---|"]
            for c in reversed(s["checks"][-20:]):
                mv, rem, cc = c.get("moved_since_headline_pct"), c.get("remaining_move_pct"), c.get("check_confidence")
                check = c.get("verdict", "") + (": " + c["check_reason"][:90] if c.get("check_reason") else "")
                mine = c["action"] + (": " + c["why"] if c["action"] == "skip" and c.get("why") else "")
                cell = lambda x: str(x).replace("|", "/").replace("\n", " ")
                L.append(f"| {c['t'][5:16]} | {cell(c['title'][:70])} | {c['market']} {c['direction']} | "
                         f"{c['expected_move_pct']:.1f}% at {c['confidence']:.2f} | {'' if mv is None else f'{mv:+.2f}%'} | "
                         f"{cell(check)} | {'' if rem is None else f'{rem:+.1f}%'} | {'' if cc is None else f'{cc:.2f}'} | "
                         f"{cell(mine)} | {cell(c.get('original', '')[:60])} |")
        L.append("\nFiles: `trades.csv` (closed trades, with the check's verdict), `checks.jsonl` (every call looked at: the prices it "
                 "saw, the check's answer and what each bot did), `events.log`.")
        with open(self.path("STATUS.md"), "w") as f:
            f.write("\n".join(L) + "\n")
