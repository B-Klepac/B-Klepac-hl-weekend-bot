"""Paper trader: polls headlines over the weekend, asks Claude what they mean, and records simulated trades
filled against live Hyperliquid order books. Public market data only: no private key, no signing, no orders."""
from __future__ import annotations
import csv, json, os, re, time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from .clock import NY, UTC, Weekend, fmt, utcnow, weekend_for
from .hl import HL
from .llm import Assessment, Call, market_block, user_message
from .markets import build_universe, fee_bps, fill, price_at, unknown_hip3
from .news import Poller, similar, tokens

SYD = ZoneInfo("Australia/Sydney")
PACIFIC = ZoneInfo("America/Los_Angeles")
MAX_PRICE_JUMP = 0.5  # a >50% move during a trade is treated as a split or bad print and voided


def clamp(x, lo, hi):
    return max(lo, min(hi, x))


class Trader:
    def __init__(self, cfg: dict, interpreter=None, hl: HL | None = None, sources=None, log_print=True):
        self.cfg, self.T = cfg, cfg["trading"]
        self.dir = cfg["state_dir"]
        os.makedirs(self.dir, exist_ok=True)
        self.path = lambda f: os.path.join(self.dir, f)
        self.hl = hl or HL()
        self.llm = interpreter
        self.log_print = log_print
        self.s = self._load()
        if hasattr(self.llm, "bind"):  # Gemini keeps its daily request counts in the bot's state
            self.llm.bind(self.s)
        self.poller = Poller(self.s, cfg["poll_s"], **({"sources": sources} if sources is not None else {}))
        self.changed = False  # a trade opened or closed since the last save

    @property
    def external(self) -> bool:
        """Session mode: headlines are queued for a scheduled Claude session instead of being sent to the API."""
        return bool(getattr(self.llm, "external", False))

    # ---- persistence --------------------------------------------------------------------------------
    def _load(self) -> dict:
        p = self.path("state.json")
        s = json.load(open(p)) if os.path.exists(p) else {}
        for k, v in {"started": utcnow().isoformat(), "realized_usd": 0.0, "weekend": {}, "weekend_pnl": {}, "positions": {},
                     "cooldown": {}, "seen": {}, "recent": [], "pending": [], "last_llm": 0.0, "last_calls": []}.items():
            s.setdefault(k, v)
        return s

    def save(self):
        cut = (utcnow() - timedelta(days=7)).isoformat()
        self.s["seen"] = {k: v for k, v in self.s["seen"].items() if v >= cut}
        self.s["recent"] = self.s["recent"][-400:]
        self.s["last_calls"] = self.s["last_calls"][-30:]
        tmp = self.path("state.json.tmp")
        json.dump(self.s, open(tmp, "w"), indent=1, default=str)
        os.replace(tmp, self.path("state.json"))

    def log(self, msg: str):
        line = f"{utcnow():%Y-%m-%d %H:%M:%S}Z {msg}"
        if self.log_print:
            print(line, flush=True)
        with open(self.path("events.log"), "a") as f:
            f.write(line + "\n")

    def _append_jsonl(self, name: str, rec: dict):
        with open(self.path(name), "a") as f:
            f.write(json.dumps(rec, default=str) + "\n")

    def _log_trade(self, row: dict):
        p = self.path("trades.csv")
        new = not os.path.exists(p)
        with open(p, "a", newline="") as f:
            w = csv.DictWriter(f, fieldnames=list(row))
            if new:
                w.writeheader()
            w.writerow(row)

    # ---- market data --------------------------------------------------------------------------------
    def mids(self) -> dict[str, float]:
        m = self.hl.mids()
        for d in self.cfg["universe"]["dexes"]:
            m.update(self.hl.mids(d))
        return m

    # ---- the weekend loop ---------------------------------------------------------------------------
    def tick(self, now: datetime | None = None):
        now = now or utcnow()
        wk = weekend_for(now, self.cfg["window"])
        phase = wk.phase(now)
        mids = self.mids() if (self.s["positions"] or phase in ("entry", "hold")) else {}
        self.manage(now, mids)
        if self.llm is not None:
            self.s["reader"] = getattr(self.llm, "kind", "api")  # lets a scheduled Claude session see who reads now
        if phase == "entry" and self.llm is not None:  # without a reader there is nothing to do with headlines
            self.start_weekend(now, wk)
            self.collect(now, wk)
            if self.s["pending"] and not self.external:  # in session mode a scheduled Claude session reads them later
                self.decide(now, wk, mids)
        elif self.s["pending"]:
            self.s["pending"] = []  # window closed: unread headlines are dropped
        self.save()
        self.write_status(now, wk, mids)
        return phase

    def start_weekend(self, now: datetime, wk: Weekend):
        if self.s["weekend"].get("key") == wk.key:
            return
        u = self.cfg["universe"]
        self.s["weekend"] = {"key": wk.key, "universe": build_universe(self.hl, u), "unknown_hip3": unknown_hip3(self.hl, u),
                             "llm_usd": 0.0, "llm_calls": 0, "headlines": 0, "started": now.isoformat()}
        self.s["pending"] = []
        self.log(f"weekend {wk.key}: {len(self.s['weekend']['universe'])} markets; window {fmt(wk.open)} -> {fmt(wk.entry_close)}")

    def collect(self, now: datetime, wk: Weekend):
        """Poll feeds; queue headlines that are new, published this weekend, fresh and not near-duplicates."""
        items = self.poller.poll(time.time(), log=self.log)
        recent = [tokens(r["title"]) for r in self.s["recent"][-600:]] + [tokens(p["title"]) for p in self.s["pending"]]
        max_age = timedelta(minutes=self.cfg["max_headline_age_min"])
        n_new = 0
        for it in items:
            if it["uid"] in self.s["seen"]:
                continue
            self.s["seen"][it["uid"]] = now.isoformat()
            pub = datetime.fromisoformat(it["published"]) if it["published"] else now
            pub = min(pub, now)
            if pub < wk.open or now - pub > max_age:
                continue  # from before the weekend, or stale by the time we saw it
            tk = tokens(it["title"])
            if any(similar(tk, r) >= 0.75 for r in recent):
                continue
            recent.append(tk)
            self.s["pending"].append(it | {"published": pub.isoformat(), "seen": now.isoformat()})
            n_new += 1
        cap = self.cfg["session_pending_cap"] if self.external else 3 * self.cfg["llm_max_batch"]
        if len(self.s["pending"]) > cap:
            self.log(f"{len(self.s['pending']) - cap} queued headlines dropped (backlog)")
            self.s["pending"] = self.s["pending"][-cap:]
        self.s["weekend"]["headlines"] = self.s["weekend"].get("headlines", 0) + n_new

    def decide(self, now: datetime, wk: Weekend, mids: dict):
        if self.llm is None:
            if not self.s["weekend"].get("no_llm_logged"):
                self.log("no ANTHROPIC_API_KEY: headlines are collected but not read, so no new trades")
                self.s["weekend"]["no_llm_logged"] = True
            self.s["pending"] = []
            return
        w = self.s["weekend"]
        if w["llm_usd"] >= self.cfg["llm_budget_usd_per_weekend"]:
            if not w.get("budget_logged"):
                self.log(f"Claude budget for this weekend used (${w['llm_usd']:.2f}); no more headline reading")
                w["budget_logged"] = True
            self.s["pending"] = []
            return
        gap = self.llm.min_gap_s(now, wk) if hasattr(self.llm, "min_gap_s") else self.cfg["llm_min_interval_s"]
        if time.time() - self.s["last_llm"] < gap:
            return
        n = self.cfg["llm_max_batch"]
        batch, self.s["pending"] = self.s["pending"][:n], self.s["pending"][n:]
        ctx = [r for r in self.s["recent"] if r.get("relevant")][-self.cfg["recent_context"]:]
        text = user_message(now, wk, self.s["positions"], ctx, batch)
        who = getattr(self.llm, "name", "Claude")
        try:
            res = self.llm.assess(market_block(w["universe"]), text)
        except Exception as e:
            cause = f" ({type(e.__cause__).__name__})" if e.__cause__ else ""  # the cause's text could quote the key
            self.log(f"{who} call failed: {type(e).__name__}: {str(e)[:300]}{cause}")
            self.s["pending"] = batch + self.s["pending"]  # retry these on the next call
            return
        finally:
            self.s["last_llm"] = time.time()  # a slow call (Gemini's re-read can take a minute) starts the next wait now
        w["llm_usd"] += res["cost_usd"]
        w["llm_calls"] += 1
        for note in res.get("notes", []):
            self.log(note)
        views = {a.id: a for a in res["batch"].relevant} if res["batch"] else {}
        actions = self._act(now, wk, mids, [(h, views.get(i)) for i, h in enumerate(batch, 1)], by=res["model"])
        if res["stop_reason"] != "end_turn":
            self.log(f"{who} stopped with {res['stop_reason']}; {len(batch)} headlines not assessed")
        rec = {"t": now.isoformat(), "model": res["model"], "stop_reason": res["stop_reason"], "cost_usd": round(res["cost_usd"], 5),
               "usage": res["usage"], "headlines": [{k: h[k] for k in ("uid", "source", "title", "published", "seen")} for h in batch],
               "assessments": [a.model_dump() for a in views.values()], "actions": actions}
        if res.get("detail"):
            rec["detail"] = res["detail"]
        self._append_jsonl("decisions.jsonl", rec)
        n_calls = sum(len(a.calls) for a in views.values())
        opened = sum(1 for a in actions if a["action"] == "open")
        if getattr(self.llm, "free", False):
            self.log(f"{res['model']} read {len(batch)} headlines: {len(views)} relevant, {n_calls} calls, {opened} opened")
        else:
            self.log(f"Claude read {len(batch)} headlines (${res['cost_usd']:.3f}, weekend ${w['llm_usd']:.2f}): {n_calls} calls, "
                     f"{opened} opened")

    def _act(self, now: datetime, wk: Weekend, mids: dict, pairs: list, by: str = "") -> list[dict]:
        """Remember each read headline (context for later readings) and turn its calls into paper trades."""
        actions = []
        for h, a in pairs:
            self.s["recent"].append({"seen": h["seen"], "source": h["source"], "title": h["title"], "uid": h["uid"],
                                     "relevant": a is not None, "reason": a.reason if a else ""})
            for c in (a.calls if a else []):
                act = self.consider(c, h, now, wk, mids)
                actions.append(act)
                self.s["last_calls"].append({"t": now.isoformat(), "title": h["title"][:120], "source": h["source"], "by": by[:60], **act})
        return actions

    def apply_external(self, payload: dict, now: datetime | None = None):
        """Session mode: the answer of a scheduled Claude session that read the queued headlines (see session.py).
        Everything queued up to payload['read_through'] (a 'seen' time) counts as read, whether or not it got a call.
        Calls carry their headline, so they still act if a bot run dropped that headline from the queue meanwhile."""
        now = now or utcnow()
        wk = weekend_for(now, self.cfg["window"])
        try:
            upto = datetime.fromisoformat(str(payload.get("read_through")))
        except ValueError:
            upto = None
        read = [h for h in self.s["pending"] if upto and datetime.fromisoformat(h["seen"]) <= upto]
        self.s["pending"] = [h for h in self.s["pending"] if h not in read]
        views, bad = {}, 0
        for a in payload.get("relevant", []) or []:
            try:
                h = {k: str(a["headline"][k]) for k in ("uid", "title", "source", "published", "seen")}
                datetime.fromisoformat(h["published"]), datetime.fromisoformat(h["seen"])
                views[h["uid"]] = (h, Assessment(id=0, reason=str(a.get("reason", ""))[:300],
                                                 calls=[Call.model_validate(c) for c in (a.get("calls") or [])][:5]))
            except Exception:
                bad += 1
        if wk.phase(now) != "entry" or self.s["weekend"].get("key") != wk.key:
            self.log(f"Claude session answer arrived outside the entry window: {len(read)} headlines dropped, no trades")
            self.save()
            return
        mids = self.mids()
        uids = {h["uid"] for h in read}
        pairs = [(h, views[h["uid"]][1] if h["uid"] in views else None) for h in read]
        pairs += [v for u, v in views.items() if u not in uids]  # headline left the queue before the answer arrived
        actions = self._act(now, wk, mids, pairs, by=str(payload.get("model") or "Claude session"))
        w = self.s["weekend"]
        w["llm_calls"] = w.get("llm_calls", 0) + 1
        self._append_jsonl("decisions.jsonl", {
            "t": now.isoformat(), "model": str(payload.get("model") or "Claude session")[:60], "via": "scheduled Claude session",
            "stop_reason": "end_turn", "cost_usd": 0.0, "usage": {},
            "headlines": [{k: h[k] for k in ("uid", "source", "title", "published", "seen")} for h, _ in pairs],
            "assessments": [{"uid": u, **a.model_dump(exclude={"id"})} for u, (_, a) in views.items()], "actions": actions})
        n_calls = sum(len(a.calls) for _, a in views.values())
        self.log(f"Claude session read {len(read)} queued headlines{f' through {upto:%H:%M}Z' if upto else ''}: "
                 f"{len(views)} relevant, {n_calls} calls, {sum(1 for x in actions if x['action'] == 'open')} opened"
                 + (f"; {bad} malformed entries ignored" if bad else ""))
        self.save()
        self.write_status(now, wk, mids)

    # ---- turning a call into a paper trade ----------------------------------------------------------
    def consider(self, c, h: dict, now: datetime, wk: Weekend, mids: dict) -> dict:
        T, u = self.T, self.s["weekend"]["universe"]
        sym = c.market.strip()
        if sym not in u and f"xyz:{sym}" in u:
            sym = f"xyz:{sym}"
        side = 1 if c.direction == "long" else -1
        conf, exp = clamp(c.confidence, 0.0, 1.0), clamp(c.expected_move_pct, 0.0, 50.0)
        act = {"market": sym, "direction": c.direction, "confidence": round(conf, 2), "expected_move_pct": round(exp, 2),
               "horizon_h": c.horizon_hours, "action": "skip"}
        skip = lambda why: act | {"why": why}
        if sym not in u:
            return skip("not in the market list")
        if conf < T["min_confidence"]:
            return skip(f"confidence below {T['min_confidence']}")
        if exp < T["min_expected_move_pct"]:
            return skip(f"expected move below {T['min_expected_move_pct']}%")
        cls = u[sym]["cls"]
        if sym in self.s["positions"]:
            p = self.s["positions"][sym]
            if p["side"] == side:
                return skip("already holding this direction")
            if sym in mids:
                self.close(sym, mids[sym], "reversed_by_headline", now)
                return act | {"action": "close", "why": "opposite call on an open position"}
            return skip("opposite call but no live price")
        if cls == "crypto":
            left_h = (wk.crypto_exit - now).total_seconds() / 3600
            if left_h < T["crypto_min_hours_left"]:
                return skip("too close to the crypto exit time")
            exit_by = min(now + timedelta(hours=clamp(c.horizon_hours, 1.0, 48.0)), wk.crypto_exit)
        else:
            exit_by = wk.stock_exit
        cd = self.s["cooldown"].get(sym)
        if cd and now.isoformat() < cd:
            return skip("cooldown after a recent trade in this market")
        if self.s["weekend_pnl"].get(wk.key, 0.0) <= -T["weekend_loss_limit_usd"]:
            return skip("weekend loss limit hit")
        if len(self.s["positions"]) >= T["max_positions"]:
            return skip("max positions open")
        size = T["min_notional_usd"] + (T["max_notional_usd"] - T["min_notional_usd"]) * clamp((conf - T["min_confidence"]) / 0.25, 0, 1)
        gross = sum(p["notional"] for p in self.s["positions"].values())
        size = min(size, T["max_gross_usd"] - gross)
        if size < T["min_notional_usd"]:
            return skip("max gross exposure reached")
        if sym not in mids:
            return skip("no live price")
        t_ref = min(datetime.fromisoformat(h["published"]), datetime.fromisoformat(h["seen"]))
        try:
            px_ref = price_at(self.hl, sym, t_ref)
            f = fill(self.hl, sym, side, size)
        except Exception as e:
            return skip(f"market data error: {str(e)[:80]}")
        if not px_ref or not f:
            return skip("no price history or order book too thin")
        px, mid, slip = f
        already = side * (mid / px_ref - 1) * 100
        act |= {"price_at_headline": px_ref, "mid": mid, "already_moved_pct": round(already, 2), "slippage_bps": round(slip, 1)}
        if already >= T["max_priced_in_frac"] * exp:
            return skip(f"priced in: already moved {already:.2f}% of {exp:.2f}%")
        if already <= -T["max_priced_in_frac"] * exp:
            return skip(f"market moved {already:.2f}% the other way since the headline")
        if slip > T["max_slippage_bps"]:
            return skip(f"order book too thin: {slip:.0f} bps slippage")
        cost_pct = 2 * (fee_bps(sym, T) + slip) / 100
        remaining = exp - max(already, 0.0)
        if remaining < T["min_edge_cost_mult"] * cost_pct:
            return skip(f"remaining move {remaining:.2f}% too small for costs ({cost_pct:.2f}% round trip)")
        stop_pct = clamp(exp * T["stop_mult"], T["stop_min_pct"], T["stop_max_pct"])
        tp = px * (1 + side * exp * T["take_profit_mult"] / 100) if T["take_profit_mult"] else None
        self.s["positions"][sym] = {
            "cls": cls, "side": side, "notional": round(size, 2), "entry": px, "entry_mid": mid, "slip_bps": round(slip, 1),
            "fee_bps": fee_bps(sym, T), "stop": px * (1 - side * stop_pct / 100), "tp": tp, "exit_by": exit_by.isoformat(),
            "opened": now.isoformat(), "weekend": wk.key, "headline": h["title"], "source": h["source"], "published": h["published"],
            "confidence": round(conf, 2), "expected_move_pct": round(exp, 2), "already_moved_pct": round(already, 2)}
        self.changed = True
        self.log(f"OPEN  {sym} {'LONG' if side > 0 else 'SHORT'} ${size:,.0f} @ {px:.6g} (slip {slip:.1f} bps, conf {conf:.2f}, "
                 f"exp {exp:.1f}%, moved {already:+.2f}% since headline, stop {stop_pct:.1f}%, exit {fmt(exit_by)}) on: {h['title'][:120]}")
        return act | {"action": "open", "notional": round(size, 2), "entry": px, "stop_pct": round(stop_pct, 2), "exit_by": exit_by.isoformat()}

    # ---- exits --------------------------------------------------------------------------------------
    def manage(self, now: datetime, mids: dict):
        for sym, p in list(self.s["positions"].items()):
            m = mids.get(sym)
            if m is None:
                continue
            if p["side"] * (m - p["stop"]) <= 0:
                self.close(sym, m, "stop", now)
            elif p.get("tp") and p["side"] * (m - p["tp"]) >= 0:
                self.close(sym, m, "take_profit", now)
            elif now >= datetime.fromisoformat(p["exit_by"]):
                self.close(sym, m, "time", now)

    def close(self, sym: str, mid: float, reason: str, now: datetime):
        p = self.s["positions"].pop(sym)
        qty = p["notional"] / p["entry"]
        try:
            f = fill(self.hl, sym, -p["side"], qty * mid)
            px = f[0] if f else mid * (1 - p["side"] * 0.002)
        except Exception:
            px = mid * (1 - p["side"] * 0.002)  # no book: assume 20 bps slippage
        pnl = p["side"] * qty * (px - p["entry"]) - p["fee_bps"] / 1e4 * (p["notional"] + qty * px)
        if abs(px / p["entry"] - 1) > MAX_PRICE_JUMP:
            self.log(f"{sym}: price moved {px / p['entry'] - 1:+.0%} during the trade; voided as a likely split or bad print")
            pnl, reason = 0.0, "void_price_jump"
        self.s["realized_usd"] += pnl
        self.s["weekend_pnl"][p["weekend"]] = self.s["weekend_pnl"].get(p["weekend"], 0.0) + pnl
        self.s["cooldown"][sym] = (now + timedelta(minutes=self.T["reentry_cooldown_min"])).isoformat()
        self.changed = True
        self._log_trade({"market": sym, "class": p["cls"], "side": p["side"], "notional": p["notional"], "opened": p["opened"],
                         "closed": now.isoformat(), "entry": p["entry"], "exit": px, "reason": reason, "pnl_usd": round(pnl, 2),
                         "net_bps": round(pnl / p["notional"] * 1e4, 1), "confidence": p["confidence"],
                         "expected_move_pct": p["expected_move_pct"], "already_moved_pct": p["already_moved_pct"],
                         "source": p["source"], "headline": p["headline"]})
        self.log(f"CLOSE {sym} @ {px:.6g} {reason}: P&L ${pnl:+.2f}")

    # ---- status page --------------------------------------------------------------------------------
    def write_status(self, now: datetime, wk: Weekend, mids: dict):
        w, s = self.s["weekend"], self.s
        syd = lambda t: f"{t.astimezone(SYD):%a %d %b %H:%M} Sydney"
        L = ["# Headline bot status", "",
             f"Updated {fmt(now)} = {syd(now)}. Paper trading only: no keys, no real orders.", "",
             f"Window for weekend of Fri {wk.key}: reading headlines and opening trades {fmt(wk.open)} to {fmt(wk.entry_close)} "
             f"({syd(wk.open)} to {syd(wk.entry_close)}). Crypto closed by {fmt(wk.crypto_exit)}; stock/index/commodity trades "
             f"held to {fmt(wk.stock_exit)}. Now: **{wk.phase(now)}**.", "",
             f"Realized P&L: **${s['realized_usd']:+,.2f}** on a ${self.T['equity_usd']:,} simulated account (since {s['started'][:16]} UTC).", ""]
        if w.get("key"):
            if getattr(self.llm, "kind", "") == "gemini":
                g = self.cfg["gemini"]
                L.append(f"This weekend: {w.get('headlines', 0)} new headlines queued, {len(s['pending'])} waiting to be read, "
                         f"{w.get('llm_calls', 0)} readings, {len(w.get('universe', {}))} markets tradable. Headlines are read by "
                         f"Google Gemini on its free tier: {g['screen_models'][0]} reads each new batch within minutes, and when "
                         f"its reading would trade, {g['confirm_models'][0]} re-reads the batch and the bot acts on that.")
                reset = (now.astimezone(PACIFIC) + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
                L.append(f"\nGemini requests used today, of the free daily allowance (resets {syd(reset)}, midnight Pacific): "
                         f"{self.llm.summary()}.")
                if s.get("gemini", {}).get("last_error"):
                    L.append(f"\n**Gemini problem: {s['gemini']['last_error']}**")
            elif self.external:
                L.append(f"This weekend: {w.get('headlines', 0)} new headlines queued, {len(s['pending'])} waiting to be read, "
                         f"{w.get('llm_calls', 0)} readings, {len(w.get('universe', {}))} markets tradable. Headlines are read by an "
                         "hourly scheduled Claude session on the Claude plan (session mode, no API cost).")
            else:
                L.append(f"This weekend: {w.get('headlines', 0)} new headlines queued, {w.get('llm_calls', 0)} Claude calls, "
                         f"${w.get('llm_usd', 0):.2f} of ${self.cfg['llm_budget_usd_per_weekend']:.0f} budget, "
                         f"{len(w.get('universe', {}))} markets tradable. Model: {self.cfg['model']} (effort {self.cfg['effort']}).")
        if self.llm is None:
            L.append("**No ANTHROPIC_API_KEY secret, so headlines are not being read and no trades open.**")
        if s["weekend_pnl"]:
            L += ["", "## P&L by weekend (Friday date)", "", "| weekend | P&L |", "|---|---|"]
            L += [f"| {k} | ${v:+,.2f} |" for k, v in sorted(s["weekend_pnl"].items())]
        L += ["", "## Open positions", ""]
        if not s["positions"]:
            L.append("None.")
        else:
            L += ["| market | side | notional | entry | now | unrealized | stop | exit by | headline |", "|---|---|---|---|---|---|---|---|---|"]
            for sym, p in s["positions"].items():
                m = mids.get(sym, p["entry"])
                ur = p["notional"] * p["side"] * (m / p["entry"] - 1)
                L.append(f"| {sym} | {'LONG' if p['side'] > 0 else 'SHORT'} | ${p['notional']:,.0f} | {p['entry']:.6g} | {m:.6g} | "
                         f"${ur:+,.2f} | {p['stop']:.6g} | {p['exit_by'][:16]}Z | {p['headline'][:90]} |")
        if s["last_calls"]:
            L += ["", "## Latest calls", "", "| time (UTC) | headline | market | dir | conf | exp move | result | read by |",
                  "|---|---|---|---|---|---|---|---|"]
            for c in reversed(s["last_calls"][-15:]):
                L.append(f"| {c['t'][5:16]} | {c['title'][:80]} | {c['market']} | {c['direction']} | {c['confidence']:.2f} | "
                         f"{c['expected_move_pct']:.1f}% | {c['action']}{': ' + c['why'] if c.get('why') else ''} | "
                         f"{re.sub(r' [(]re-read after .*', ' (re-read)', c.get('by', ''))[:40]} |")
        feeds = s.get("feeds", {})
        bad = [f"{k} ({v.get('last_error', '?')[:50]})" for k, v in feeds.items() if v.get("errors", 0) >= 3]
        L += ["", f"Feeds: {sum(1 for v in feeds.values() if v.get('ok'))} of {len(feeds)} have worked."
              + (f" Failing: {'; '.join(bad)}." if bad else "")]
        if w.get("unknown_hip3"):
            L.append(f"\nLiquid trade.xyz markets left out (not described in markets.py): {', '.join(w['unknown_hip3'])}.")
        L.append("\nFiles: `trades.csv` (closed trades), `decisions.jsonl` (every reading with its headlines, the calls and the bot's actions), `events.log`.")
        with open(self.path("STATUS.md"), "w") as f:
            f.write("\n".join(L) + "\n")
