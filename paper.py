"""Paper trader: runs both strategies on live Hyperliquid prices and records simulated fills.
It reads public market data only. It has no private key, no signing code, and cannot place orders.

    python paper.py            # loop forever (checks every 60 s; idle outside its windows)
    python paper.py --once     # one pass (this is what the GitHub Actions schedule runs)
    python paper.py --status   # print open positions and P&L
"""
from __future__ import annotations
import argparse, csv, json, os, time
import numpy as np, pandas as pd
from config import CONFIG
from hlwb.hl_data import HL
from hlwb.strategy import ShockParams, shock_features, shock_signal
from collections import defaultdict
from hlwb.stock_lag import lag_signal, schedule, friday_close_utc, params_for, NY
from hlwb.universe import classify, slip_bps
from hlwb.windows import weekend_windows
from hlwb import news_check

P = CONFIG["paper"]
BAR = pd.Timedelta(hours=1)
STOP_BAR, STOP_TD = "1m", pd.Timedelta(minutes=1)   # stops are checked on 1-minute bars between runs
RUN_DELAY = pd.Timedelta(0)           # decisions are priced at the strategy's own times, like the backtest (runs come later)
LIVE_TOL = pd.Timedelta(minutes=3)    # a run this close to a decision time uses the live mid
CATCHUP_MAX = pd.Timedelta(hours=80)  # how far back a late run reconstructs missed decisions (1m history is ~83 h)
MAX_PRICE_JUMP = 0.5      # a >50% move inside one trade is treated as a split/corporate action and voided
MAX_WEEKEND_MOVE_BPS = 2500  # skip signals above 25%: almost always a corporate action or bad data


def now_utc() -> pd.Timestamp:
    return pd.Timestamp.now(tz="UTC")


def load_state() -> dict:
    if os.path.exists(P["state_file"]):
        return json.load(open(P["state_file"]))
    return {"positions": {}, "last_bar": {}, "lag_done": [], "realized_usd": 0.0, "weekend_pnl": {}, "sleeve_weekend_pnl": {},
            "started": str(now_utc())}


def save_state(s: dict):
    os.makedirs(os.path.dirname(P["state_file"]), exist_ok=True)
    tmp = P["state_file"] + ".tmp"
    json.dump(s, open(tmp, "w"), indent=2, default=str)
    os.replace(tmp, P["state_file"])


def log_trade(row: dict):
    os.makedirs(os.path.dirname(P["trade_log"]), exist_ok=True)
    new = not os.path.exists(P["trade_log"])
    with open(P["trade_log"], "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)


def log_line(msg: str):
    print(msg, flush=True)
    os.makedirs(os.path.dirname(P["event_log"]), exist_ok=True)
    with open(P["event_log"], "a") as f:
        f.write(msg + "\n")


def current_window(t: pd.Timestamp):
    for a, b in weekend_windows(t - pd.Timedelta(days=3), t + pd.Timedelta(days=3), CONFIG["window_mode"]):
        if a <= t < b:
            return a, b
    return None


def weekend_key(t: pd.Timestamp) -> str:
    return str(friday_close_utc(t).tz_convert(NY).date())


def sleeve_cfg(name: str) -> dict:
    return CONFIG["crypto_shock"] if name == "crypto_shock" else CONFIG["lag_sleeves"][name]


SLEEVES = ["crypto_shock"] + list(CONFIG["lag_sleeves"])


class Paper:
    def __init__(self):
        self.hl = HL(min_gap=1.0)
        self.s = load_state()
        self._m1 = {}
        self.news = None          # the headline bot's readings, for the crypto fade's news check (loaded each run)

    # ---- fills -------------------------------------------------------------------------------
    def open(self, coin, side, px, sleeve, notional, fee_bps, slip, meta, at=None):
        if coin in self.s["positions"]:
            return
        when = at if at is not None else now_utc()
        wk = weekend_key(when)
        limit = sleeve_cfg(sleeve).get("weekend_loss_limit_usd", 0)
        if limit and self.s.setdefault("sleeve_weekend_pnl", {}).get(f"{sleeve}|{wk}", 0.0) <= -limit:
            log_line(f"skip {coin}: {sleeve} hit its ${limit} weekend loss limit"); return
        fill = px * (1 + side * slip / 1e4)
        self.s["positions"][coin] = dict(sleeve=sleeve, side=side, entry=fill, notional=round(notional, 2), opened=str(when),
                                         checked=str(when.ceil(STOP_TD)), fee_bps=fee_bps, slip_bps=slip, weekend=wk, **meta)
        log_line(f"{when:%Y-%m-%d %H:%M}Z OPEN  {sleeve:12s} {coin:12s} {'LONG' if side > 0 else 'SHORT'} ${notional:,.0f} @ {fill:.6g}  {meta}")

    def close(self, coin, px, reason, at=None):
        when = at if at is not None else now_utc()
        p = self.s["positions"].pop(coin)
        fill = px * (1 - p["side"] * p["slip_bps"] / 1e4)
        ret = p["side"] * (fill / p["entry"] - 1)
        pnl = p["notional"] * ret - p["notional"] * 2 * p["fee_bps"] / 1e4
        if abs(fill / p["entry"] - 1) > MAX_PRICE_JUMP:   # split / corporate action / bad print, not a real P&L
            log_line(f"  {coin}: price moved {fill / p['entry'] - 1:+.0%} during the trade; voiding it as a likely corporate action")
            ret, pnl, reason = 0.0, 0.0, "void_price_jump"
        self.s["realized_usd"] += pnl
        self.s["weekend_pnl"][p["weekend"]] = self.s["weekend_pnl"].get(p["weekend"], 0.0) + pnl
        k = f"{p['sleeve']}|{p['weekend']}"
        swp = self.s.setdefault("sleeve_weekend_pnl", {})
        swp[k] = swp.get(k, 0.0) + pnl
        log_trade(dict(weekend=p["weekend"], coin=coin, sleeve=p["sleeve"], side=p["side"], notional=p["notional"], opened=p["opened"], closed=str(when),
                       entry=p["entry"], exit=fill, reason=reason, pnl_usd=round(pnl, 2), net_bps=round(pnl / p["notional"] * 1e4, 1)))
        log_line(f"{when:%Y-%m-%d %H:%M}Z CLOSE {p['sleeve']:12s} {coin:12s} @ {fill:.6g} {reason}  pnl ${pnl:+.2f}")

    # ---- prices --------------------------------------------------------------------------------------
    def m1(self, coin, start):
        """1-minute bars for coin from `start` to now, fetched once per run (stop checks and late pricing share them)."""
        c = self._m1.get(coin)
        if c is None or c[0] > start:
            c = self._m1[coin] = (start, self.hl.candles(coin, STOP_BAR, int((start - STOP_TD).timestamp() * 1000)))
        return c[1]

    def price_at(self, coin, ts, t, mids):
        """Price at time ts: the live mid if ts is now, else the last 1-minute close at or before ts, as the backtest
        prices with hourly closes (so a late or skipped run is priced as if it had run on time). Entries just before
        Sunday 18:00 New York matter: CME futures reopen then and stock perps can jump in the first minute."""
        if t - ts <= LIVE_TOL and coin in mids:
            return mids[coin]
        try:
            df = self.m1(coin, ts - pd.Timedelta(hours=1))
            a = df[df.index + STOP_TD <= ts]
            if len(a):                                       # last bar finished by ts (within the hour before it)
                return float(a["close"].iloc[-1])
            b = df[df.index >= ts.floor(STOP_TD)]
            if len(b) and b.index[0] - ts <= pd.Timedelta(minutes=10):
                return float(b["open"].iloc[0])              # thin market, nothing in the hour before: next trade
        except Exception as e:
            log_line(f"  {coin}: {STOP_BAR} candle fetch failed ({e!r})")
        log_line(f"  {coin}: no {STOP_BAR} trade within an hour of {ts:%Y-%m-%d %H:%M}Z, using the live mid")
        return mids.get(coin)

    # ---- exits ---------------------------------------------------------------------------------------
    def stop_hit(self, coin, pos, t):
        """First 1-minute bar since the last check whose range crossed the stop, before the planned exit.
        Runs can be an hour apart, so this is what keeps stops honest. A live bot would rest a stop order on the
        exchange: it fills at the stop, or at the bar's open if price gapped through (close() adds slippage)."""
        since = pd.Timestamp(pos.get("checked") or pd.Timestamp(pos["opened"]).ceil(STOP_TD))
        until = min(t, pd.Timestamp(pos["exit_by"]))
        if until <= since:
            return None
        try:
            df = self.m1(coin, since)
        except Exception as e:
            log_line(f"  {coin}: {STOP_BAR} candle fetch failed ({e!r}); checking the stop on the current price only")
            return None
        df = df[(df.index + STOP_TD > since) & (df.index < until)]
        hit = df[df["low"] <= pos["stop"]] if pos["side"] > 0 else df[df["high"] >= pos["stop"]]
        if not len(hit):
            return None
        o = float(hit["open"].iloc[0])
        return (min(pos["stop"], o) if pos["side"] > 0 else max(pos["stop"], o)), hit.index[0]

    def settle(self, coin, pos, T, t, mids) -> bool:
        """Exits up to time T (now, or an earlier moment a late run is catching up on): a stop hit on 1-minute bars
        since the last check, else the planned exit once it has passed, priced at that time. True if closed."""
        hit = self.stop_hit(coin, pos, T)
        if hit:
            self.close(coin, hit[0], "stop", at=hit[1])
            return True
        if t - T <= LIVE_TOL and coin in mids and pos["side"] * (mids[coin] - pos["stop"]) <= 0:
            self.close(coin, mids[coin], "stop")
            return True
        xb = pd.Timestamp(pos["exit_by"])
        if T >= xb:
            px = self.price_at(coin, xb, t, mids)
            if px is not None:
                self.close(coin, px, "time", at=xb if t - xb > LIVE_TOL else None)
                return True
        pos["checked"] = str(max(T, pd.Timestamp(pos.get("checked") or pos["opened"])))
        return False

    def settle_sleeve(self, sleeve, T, t, mids):
        for coin, pos in list(self.s["positions"].items()):
            if pos["sleeve"] == sleeve:
                try:
                    self.settle(coin, pos, T, t, mids)
                except Exception as e:                       # one market's bad data must not block the others' exits
                    log_line(f"{t:%Y-%m-%d %H:%M}Z {sleeve} {coin}: exit check failed: {e!r}")

    # ---- crypto weekend shock fade -------------------------------------------------------------
    def crypto(self, t, mids):
        """Every hourly bar that closed since the last run is decided in time order, at the moment a run on schedule
        would have, so a late or skipped run loses no trades (positions close in between as they would have)."""
        cs = CONFIG["crypto_shock"]
        p = ShockParams(**cs["params"])
        wins = [w for w in weekend_windows(t - CATCHUP_MAX - pd.Timedelta(days=3), t + pd.Timedelta(days=1), CONFIG["window_mode"])
                if w[1] > t - CATCHUP_MAX and w[0] <= t]
        events = []
        if not wins:                                         # nothing to decide; just move the bookmark forward
            for coin in cs["coins"]:
                self.s["last_bar"][coin] = str(t.floor(BAR) - BAR)
        for coin in cs["coins"] if wins else []:
            last = self.s["last_bar"].get(coin)
            first = max(pd.Timestamp(last) + BAR, (t - CATCHUP_MAX).floor(BAR)) if last else None
            back = p.lookback + 30 + (int((t - first) / BAR) + 1 if first is not None else 0)
            try:
                df = self.hl.candles(coin, "1h", int((t - back * BAR).timestamp() * 1000))
            except Exception as e:
                log_line(f"{coin}: candle fetch failed: {e}"); continue
            df = df[df.index + BAR <= t]                     # closed bars only
            if len(df) < p.lookback // 2:
                continue
            f = shock_features(df, p)
            self.s["last_bar"][coin] = str(df.index[-1])
            for b in (f.index[f.index >= first] if first is not None else f.index[-1:]):
                d = t if t - (b + BAR) <= RUN_DELAY + LIVE_TOL else b + BAR + RUN_DELAY
                win = current_window(d)
                if win is None or b < win[0] or d + BAR > win[1]:
                    continue                                 # outside the weekend, or the bar opened before it began
                side = shock_signal(f.loc[b], p)
                if side:
                    events.append((d, coin, side, float(f.loc[b, "z"]), float(f.loc[b, "sigma"]), win, b))
        nc = cs.get("news_check", {})
        for d, coin, side, z, sigma, win, b in sorted(events, key=lambda e: e[0]):
            self.settle_sleeve("crypto_shock", d, t, mids)    # exits that came before this decision
            n_open = sum(1 for q in self.s["positions"].values() if q["sleeve"] == "crypto_shock")
            if coin in self.s["positions"] or n_open >= cs["max_open"]:
                continue
            meta = {}
            if nc.get("enabled"):
                hit = news_check.news_behind(self.news, coin, -side, b, d, nc)   # the shock went against the fade
                if hit:
                    self.skip_on_news(d, coin, side, z, b, hit)
                    continue
                meta["news"] = self.news_note(d, nc)
            px = self.price_at(coin, d, t, mids)
            if px is None:
                continue
            exit_by = min(d + p.hold_bars * BAR, win[1] - pd.Timedelta(minutes=20))
            self.open(coin, side, px, "crypto_shock", cs["notional_per_trade_usd"], cs["costs"]["taker_bps"], cs["costs"]["slip_bps"],
                      dict(z=round(z, 2), stop=px * (1 - side * p.stop_sigma * sigma), exit_by=str(exit_by), **meta), at=d if d != t else None)
        self.settle_sleeve("crypto_shock", t, t, mids)

    # ---- news check for the crypto fade (hlwb/news_check.py) -----------------------------------------
    def load_news(self, t):
        nc = CONFIG["crypto_shock"].get("news_check", {})
        if CONFIG["crypto_shock"]["enabled"] and nc.get("enabled"):
            self.news = news_check.load(nc["readings_file"], t - CATCHUP_MAX - pd.Timedelta(hours=nc["lookback_h"] + 1))

    def news_note(self, d, nc) -> str:
        """How the news check went for a fade that goes ahead (shown in the log line of the trade)."""
        if self.news is None:
            return "unchecked: no headline-bot readings this run"
        last = news_check.last_read(self.news, d)
        if last is None or d - last > pd.Timedelta(minutes=nc["quiet_after_min"]):
            return "unchecked: headline bot not reading" + (f" since {last:%a %H:%M}Z" if last is not None else "")
        return "clear"

    def news_status(self, now) -> str:
        nc = CONFIG["crypto_shock"].get("news_check", {})
        if not nc.get("enabled"):
            return "News check on crypto fades: off.\n"
        n = sum(1 for r in self.s.get("news_skips", []) if r["weekend"] == weekend_key(now))
        if self.news is None:
            src = "the headline bot's readings were not available this run, so fades go ahead unchecked"
        else:
            last = news_check.last_read(self.news, now)
            src = f"headline bot's latest reading {last:%Y-%m-%d %H:%M} UTC" if last is not None else "no headline-bot readings in the last 3 days"
        return (f"News check on crypto fades: on ({src}). A shock is not faded when the headline bot called real news the same "
                f"way (same coin or BTC, confidence >= {nc['min_confidence']:.2f}). Skipped this weekend: {n}.\n")

    def skip_on_news(self, d, coin, side, z, b, hit):
        call = f"{hit['market']} {'long' if hit['side'] > 0 else 'short'} {hit['confidence']:.2f}"
        rec = dict(t=str(d), weekend=weekend_key(d), coin=coin, fade="LONG" if side > 0 else "SHORT", z=round(z, 2), shock_bar=str(b),
                   call=call, headline=hit["title"][:160], source=hit["source"], published=str(hit["published"]), read=str(hit["t"]),
                   by=hit["model"])
        self.s["news_skips"] = (self.s.get("news_skips", []) + [rec])[-50:]
        log_line(f"{d:%Y-%m-%d %H:%M}Z SKIP  crypto_shock {coin:12s} {rec['fade']} fade (z {z:+.1f}): news behind the move, "
                 f"headline bot called {call} ({hit['model']}) on \"{hit['title'][:120]}\" ({hit['source']}, "
                 f"published {hit['published']:%H:%M}Z)")

    # ---- HIP-3 stock weekend-lag sleeves (us_follow, asia_fade) -------------------------------------
    def lag_sleeve(self, name, cfg, t, mids):
        self.settle_sleeve(name, t, t, mids)
        # coins due for a decision, grouped by entry time (each home market has its own clock). GitHub's scheduler
        # can run late or skip runs, so a late run decides at the price when the entry was due.
        due = defaultdict(list)
        for coin in cfg["coins"]:
            cl = classify(coin)
            if cl is None:
                continue
            p = params_for(cl[1], cfg["lead_h"], cfg["lag_h"], cfg["min_move_bps"], cfg["stop_bps"], cfg["mode"], cfg.get("ref_close"))
            fri = friday_close_utc(t, p).tz_convert(p.tz).date()
            f_utc, e_utc, x_utc = schedule(fri, p)
            key = f"{name}|{coin}|{fri}"
            if e_utc <= t < e_utc + CATCHUP_MAX and key not in self.s["lag_done"]:
                due[e_utc].append((coin, p, f_utc, x_utc, key))
        for e_utc, items in sorted(due.items()):
            d = t if t - e_utc <= RUN_DELAY + LIVE_TOL else e_utc + RUN_DELAY
            log_line(f"{t:%Y-%m-%d %H:%M}Z {name}: deciding {len(items)} markets (scheduled {e_utc:%Y-%m-%d %H:%M}Z"
                     + (f", late: priced at {d:%Y-%m-%d %H:%M}Z)" if d != t else ")"))
            signals = []
            for coin, p, f_utc, x_utc, key in items:
                self.s["lag_done"].append(key)
                try:
                    df = self.hl.candles(coin, "1h", int((f_utc - pd.Timedelta(days=30)).timestamp() * 1000))
                except Exception as e:
                    log_line(f"  {coin}: candle fetch failed: {e}"); continue
                fc = df["close"][df.index + BAR <= f_utc]
                px = self.price_at(coin, d, t, mids)
                if not len(fc) or px is None:
                    log_line(f"  {coin}: no Friday close or no price, skipped"); continue
                h = df[df.index + BAR <= d]                  # only what was known at decision time
                adv = float((h["volume"] * h["close"]).resample("1D").sum().tail(30).mean())
                side, move = lag_signal(float(fc.iloc[-1]), px, p)
                if adv < cfg["min_adv_usd"] or abs(move) > MAX_WEEKEND_MOVE_BPS:
                    side = 0
                log_line(f"  {coin:14s} weekend move {move:+6.0f} bps  ADV ${adv / 1e6:7.1f}M -> {['SHORT', 'flat', 'LONG'][side + 1]}")
                if side:
                    signals.append((coin, side, move, slip_bps(adv) * cfg.get("slip_mult", 1.0), p, x_utc, px))
            if not signals:
                continue
            notional = min(cfg["max_per_trade_usd"], cfg["sleeve_gross_usd"] / len(signals))
            for coin, side, move, slip, p, x_utc, px in signals:
                self.open(coin, side, px, name, notional, cfg["taker_bps"], slip,
                          dict(weekend_move_bps=round(move), stop=px * (1 - side * p.stop_bps / 1e4), exit_by=str(x_utc)),
                          at=d if d != t else None)
        self.settle_sleeve(name, t, t, mids)                 # a trade decided late may be past its stop or exit already
        self.s["lag_done"] = self.s["lag_done"][-3000:]

    def write_status(self, mids):
        now = now_utc()
        tr = pd.read_csv(P["trade_log"]) if os.path.exists(P["trade_log"]) else pd.DataFrame(columns=["sleeve", "weekend", "pnl_usd", "net_bps"])
        unreal = {}
        for c, p in self.s["positions"].items():
            unreal[p["sleeve"]] = unreal.get(p["sleeve"], 0.0) + p["notional"] * p["side"] * (mids.get(c, p["entry"]) / p["entry"] - 1)
        w = current_window(now)
        lines = ["# Paper trader status\n",
                 f"Updated {now:%Y-%m-%d %H:%M} UTC. Simulated only: no keys, no real orders. One ${P['equity_usd']:,} paper account "
                 f"shared by {sum(sleeve_cfg(x).get('enabled', True) for x in SLEEVES)} active strategies, each with its own budget and weekend loss limit. Running since {self.s.get('started', '?')[:16]} UTC.\n",
                 f"**Total realized P&L: ${self.s['realized_usd']:+,.2f}**, unrealized ${sum(unreal.values()):+,.2f}\n",
                 f"Crypto weekend window: {'OPEN until ' + str(w[1])[:16] + ' UTC' if w else 'closed'}\n",
                 self.news_status(now),
                 "\n## By strategy\n",
                 "| strategy | trades | win rate | avg per trade | realized P&L | open | unrealized | weekend loss limit |",
                 "|---|---|---|---|---|---|---|---|"]
        for sl in SLEEVES:
            cfg = sleeve_cfg(sl)
            t = tr[tr.sleeve == sl]
            n_open = sum(1 for p in self.s["positions"].values() if p["sleeve"] == sl)
            on = "" if cfg.get("enabled", True) else " (off)"
            lines.append(f"| {sl}{on} | {len(t)} | {((t.pnl_usd > 0).mean() if len(t) else 0):.0%} | "
                         f"{(t.net_bps.mean() if len(t) else 0):+.0f} bps | ${t.pnl_usd.sum():+,.2f} | {n_open} | ${unreal.get(sl, 0.0):+,.2f} | "
                         f"${cfg.get('weekend_loss_limit_usd', 0):,} |")
        if len(tr):
            pv = tr.pivot_table(index="weekend", columns="sleeve", values="pnl_usd", aggfunc="sum").fillna(0.0)
            lines += ["\n## By weekend (Friday date, New York)\n", "| weekend | " + " | ".join(pv.columns) + " | total |",
                      "|---|" + "---|" * (len(pv.columns) + 1)]
            for wk, r in pv.iterrows():
                lines.append(f"| {wk} | " + " | ".join(f"${v:+,.2f}" for v in r.values) + f" | ${r.sum():+,.2f} |")
        lines.append("\n## Open positions\n")
        if not self.s["positions"]:
            lines.append("None.")
        else:
            lines.append("| market | strategy | side | notional | entry | now | unrealized | exit by (UTC) |\n|---|---|---|---|---|---|---|---|")
            for c, p in self.s["positions"].items():
                m = mids.get(c, p["entry"])
                u = p["notional"] * p["side"] * (m / p["entry"] - 1)
                lines.append(f"| {c} | {p['sleeve']} | {'LONG' if p['side'] > 0 else 'SHORT'} | ${p['notional']:,.0f} | {p['entry']:.6g} | {m:.6g} | ${u:+,.2f} | {p['exit_by'][:16]} |")
        skips = self.s.get("news_skips", [])
        if skips:
            lines += ["\n## Crypto fades skipped on news (latest 10)\n",
                      "| shock bar (UTC) | coin | fade skipped | headline bot's call | headline | source |", "|---|---|---|---|---|---|"]
            lines += [f"| {r['shock_bar'][:16]} | {r['coin']} | {r['fade']} (z {r['z']:+.1f}) | {r['call']} | {r['headline'][:100].replace('|', '/')} | "
                      f"{r['source']} |" for r in reversed(skips[-10:])]
        lines.append("\nClosed trades: `trades.csv`. Decisions and fills: `events.log`.\n")
        with open(P["status_file"], "w") as f:
            f.write("\n".join(lines))

    def mids(self):
        m = self.hl.mids()
        for d in CONFIG.get("dexes", ["xyz"]):
            m.update(self.hl.mids(d))
        return m

    def tick(self):
        t = now_utc()
        self._m1 = {}
        mids = self.mids()
        self.load_news(t)
        jobs = [("crypto_shock", lambda: self.crypto(t, mids))] if CONFIG["crypto_shock"]["enabled"] else []
        jobs += [(n, (lambda n=n, c=c: self.lag_sleeve(n, c, t, mids))) for n, c in CONFIG["lag_sleeves"].items() if c["enabled"]]
        for name, fn in jobs:
            try:
                fn()
            except Exception as e:  # one sleeve failing must not stop the others or lose state
                log_line(f"{t:%Y-%m-%d %H:%M}Z {name} error: {e!r}")
        save_state(self.s)
        self.write_status(mids)

    def status(self):
        mids = self.mids()
        self.load_news(now_utc())
        self.write_status(mids)
        print(open(P["status_file"]).read())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--every", type=int, default=60)
    a = ap.parse_args()
    bot = Paper()
    if a.status:
        bot.status()
    elif a.once:
        bot.tick()
    else:
        while True:
            try:
                bot.tick()
            except Exception as e:  # keep running through transient API errors
                print(f"{now_utc():%H:%M}Z error: {e}")
            time.sleep(a.every)
