"""Headline bot entry point.

    python -m headline_bot.run --once            # one pass
    python -m headline_bot.run --loop 55         # poll every 60 s for 55 minutes (what the GitHub workflow runs)
    python -m headline_bot.run --status          # rewrite STATUS.md and print it
    python -m headline_bot.run --check           # fetch every feed, dry-run the pipeline with fake rules, write checks/
    python -m headline_bot.run --check --smoke   # ... and make one real Claude call (needs ANTHROPIC_API_KEY)
    python -m headline_bot.run --apply-env CALLS # session mode: one pass, then apply the Claude session's answer in $CALLS

Who reads the headlines (environment variable HEADLINE_INTERPRETER):
    api      Claude through the Anthropic API (needs ANTHROPIC_API_KEY with credit). Without a key nothing is read.
    session  an hourly scheduled Claude session on the Claude plan reads the queue (see session.py); runs only queue.
"""
from __future__ import annotations
import argparse, copy, json, os, shutil, subprocess, sys, time
from datetime import datetime, timedelta
from .clock import Weekend, fmt, utcnow, weekend_for
from .config import CONFIG
from .llm import FakeInterpreter, Interpreter, SessionReader, api_key, market_block, user_message
from .news import SOURCES, Poller, fetch


def interpreter():
    if os.environ.get("HEADLINE_INTERPRETER", "api").strip().lower() == "session":
        return SessionReader()
    if not api_key():
        return None
    return Interpreter(CONFIG)


def save_hook(cmd: str | None):
    if cmd:
        subprocess.run(cmd, shell=True, check=False)


def loop(minutes: float, every: float, save_cmd: str | None, save_every_min: float):
    from .trader import Trader
    bot = Trader(CONFIG, interpreter())
    end = time.time() + minutes * 60
    last_save = time.time()
    while True:
        try:
            phase = bot.tick()
        except Exception as e:  # keep going through API hiccups; state is saved at the end of every tick
            bot.log(f"tick error: {type(e).__name__}: {e}")
            phase = "error"
        if bot.changed or time.time() - last_save >= save_every_min * 60:
            save_hook(save_cmd)
            bot.changed, last_save = False, time.time()
        if phase in ("off", "pre") and not bot.s["positions"]:
            wk = weekend_for(utcnow(), CONFIG["window"])
            wait = (wk.open - utcnow()).total_seconds()
            if phase == "off" or wait > end - time.time():
                bot.log(f"outside the weekend window ({phase}); exiting")
                break
            time.sleep(max(wait, 1))
            continue
        if time.time() + every >= end:
            break
        time.sleep(every)
    save_hook(save_cmd)


def check(out_dir: str, smoke: bool):
    """Fetch every feed and dry-run the whole pipeline on real headlines with keyword rules instead of Claude."""
    from .trader import Trader
    os.makedirs(out_dir, exist_ok=True)
    now = utcnow()
    rows, items = [], []
    for name, url, group in SOURCES:
        t0 = time.time()
        try:
            got = fetch(name, url, group, {})
            ages = [(now - datetime.fromisoformat(i["published"])).total_seconds() / 3600 for i in got if i["published"]]
            rows.append((name, group, "ok", len(got), f"{min(ages):.1f}h" if ages else "no dates", got[0]["title"][:90] if got else ""))
            items += got
        except Exception as e:
            rows.append((name, group, f"FAIL {type(e).__name__}: {str(e)[:70]}", 0, "", ""))
        rows[-1] += (f"{time.time() - t0:.1f}s",)
    rep = [f"# Headline bot check, {fmt(now)}", "", "## Feeds", "",
           "| source | group | status | items | newest | took | sample |", "|---|---|---|---|---|---|---|"]
    rep += [f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} | {r[6]} | {r[5].replace('|', '/')} |" for r in rows]
    ok = sum(1 for r in rows if r[2] == "ok")
    fresh = [i for i in items if i["published"] and (now - datetime.fromisoformat(i["published"])) < timedelta(hours=24)]
    rep += ["", f"{ok} of {len(rows)} feeds work; {len(items)} items, {len(fresh)} published in the last 24 hours, "
            f"{len({i['uid'] for i in fresh})} unique titles.", ""]

    # dry run on a throwaway state with a window forced open around now
    cfg = copy.deepcopy(CONFIG)
    cfg["state_dir"] = os.path.join(out_dir, "dryrun_state")
    shutil.rmtree(cfg["state_dir"], ignore_errors=True)
    cfg["llm_min_interval_s"] = 0
    cfg["max_headline_age_min"] = 24 * 60
    bot = Trader(cfg, None, sources=[], log_print=False)
    wk = Weekend("dry-run", now - timedelta(hours=24), now + timedelta(hours=10), now + timedelta(hours=10), now + timedelta(hours=30))
    bot.start_weekend(now, wk)
    universe = bot.s["weekend"]["universe"]
    bot.llm = FakeInterpreter(universe)
    fresh_sorted = sorted({i["uid"]: i for i in fresh}.values(), key=lambda i: i["published"])[-20:]
    synthetic = [{"uid": "synthetic-1", "title": "Hackers drain $400 million in bitcoin and ether from a major exchange in weekend exploit",
                  "source": "SYNTHETIC TEST", "link": "", "published": now.isoformat(), "summary": ""}]
    bot.s["pending"] = [i | {"seen": now.isoformat()} for i in fresh_sorted + synthetic]
    mids = bot.mids()
    text = user_message(now, wk, bot.s["positions"], [], bot.s["pending"][: cfg["llm_max_batch"]])
    bot.decide(now, wk, mids)
    opened = list(bot.s["positions"])
    for sym in opened:
        bot.close(sym, mids[sym], "dry_run_close", now)
    bot.save()
    bot.write_status(now, wk, mids)
    acts = bot.s["last_calls"]
    rep += ["## Dry run (keyword rules stand in for Claude)", "",
            f"{len(universe)} markets in the list: " + ", ".join(sorted(universe)), "",
            f"Unknown liquid trade.xyz markets left out: {', '.join(bot.s['weekend']['unknown_hip3']) or 'none'}", "",
            f"Calls: {len(acts)}; opened then closed at once: {opened or 'none'}", ""]
    rep += [f"- {a['market']} {a['direction']}: {a['action']} {a.get('why', '')} (moved since headline {a.get('already_moved_pct')}%, "
            f"slippage {a.get('slippage_bps')} bps)" for a in acts]
    rep += ["", "### Prompt sizes", "", f"Market list block: {len(market_block(universe))} characters; "
            f"first user message: {len(text)} characters.", "", "### First user message (as Claude would see it)", "", "```", text[:6000], "```"]
    if smoke:
        rep += ["", "## Claude smoke test", ""]
        if not api_key():
            rep.append("Skipped: no ANTHROPIC_API_KEY.")
        else:
            try:
                res = Interpreter(CONFIG).assess(market_block(universe), text)
                b = res["batch"]
                rep += [f"Model {res['model']}, stop {res['stop_reason']}, cost ${res['cost_usd']:.4f}, usage {res['usage']}", "", "```json",
                        json.dumps(b.model_dump() if b else None, indent=1)[:8000], "```"]
            except Exception as e:
                rep.append(f"FAILED: {type(e).__name__}: {str(e)[:500]}")
    with open(os.path.join(out_dir, "check.md"), "w") as f:
        f.write("\n".join(rep) + "\n")
    print("\n".join(rep[:12 + len(rows)]))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--loop", type=float, metavar="MINUTES")
    ap.add_argument("--every", type=float, default=60.0)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--check-dir", default=os.path.join(CONFIG["state_dir"], "checks"))
    ap.add_argument("--save-cmd", default=os.environ.get("HEADLINE_SAVE_CMD"))
    ap.add_argument("--save-every", type=float, default=10.0, help="minutes between state pushes in --loop")
    ap.add_argument("--apply-env", metavar="VAR", help="session mode: environment variable holding the session's answer (JSON)")
    a = ap.parse_args()
    if a.apply_env:
        from .trader import Trader
        try:
            payload = json.loads(os.environ.get(a.apply_env) or "{}")
        except json.JSONDecodeError as e:
            sys.exit(f"--apply-env {a.apply_env}: not JSON ({e})")
        bot = Trader(CONFIG, interpreter())
        bot.tick()                      # stops and exits first, and queue anything new
        bot.apply_external(payload)
    elif a.check:
        check(a.check_dir, a.smoke)
    elif a.loop:
        loop(a.loop, a.every, a.save_cmd, a.save_every)
    elif a.status:
        from .trader import Trader
        bot = Trader(CONFIG, None)
        now = utcnow()
        wk = weekend_for(now, CONFIG["window"])
        bot.write_status(now, wk, bot.mids() if bot.s["positions"] else {})
        print(open(bot.path("STATUS.md")).read())
    else:
        from .trader import Trader
        Trader(CONFIG, interpreter()).tick()
    sys.exit(0)
