"""Price-aware headline bot entry point.

    python -m headline_priced.run --once              # one pass
    python -m headline_priced.run --loop 330          # a pass every 60 s for up to 330 minutes (what the workflow runs)
    python -m headline_priced.run --status            # rewrite STATUS.md and print it
    python -m headline_priced.run --check             # price-check the latest calls with today's prices (1-2 requests)
    python -m headline_priced.run --models            # list the models the GEMINI_API_KEY can use (no requests counted)

The original headline bot's readings are read from config source.decisions; the GitHub workflow refreshes that copy from
the headline-state branch with ci/pull_readings.sh (--source-cmd)."""
from __future__ import annotations
import argparse, copy, json, os, shutil, subprocess, sys, time
from datetime import timedelta
import requests
from headline_bot.clock import Weekend, fmt, utcnow, weekend_for
from headline_bot.gemini import BASE_URL, gemini_key
from .checker import FakeChecker, PriceChecker
from .config import CONFIG
from .readings import calls_of


def checker():
    return PriceChecker(CONFIG) if gemini_key() else None


def hook(cmd: str | None):
    if cmd:
        subprocess.run(cmd, shell=True, check=False)


def loop(minutes: float, every: float, save_cmd: str | None, save_every_min: float, source_cmd: str | None):
    from .trader import PricedTrader
    bot = PricedTrader(CONFIG, checker())
    end = time.time() + minutes * 60
    last_save, last_pull = time.time(), 0.0
    while True:
        if source_cmd and time.time() - last_pull >= CONFIG["source"]["pull_every_s"]:
            hook(source_cmd)
            last_pull = time.time()
        try:
            phase = bot.tick()
        except Exception as e:  # keep going through API hiccups; state is saved at the end of every tick
            bot.log(f"tick error: {type(e).__name__}: {e}")
            phase = "error"
        if bot.changed or time.time() - last_save >= save_every_min * 60:
            hook(save_cmd)
            bot.changed, last_save = False, time.time()
        if phase == "hold" and not bot.s["positions"]:
            break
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
    hook(save_cmd)


def models(out_dir: str) -> int:
    """Models this key can call (ListModels costs no generate requests)."""
    os.makedirs(out_dir, exist_ok=True)
    if not gemini_key():
        print("no GEMINI_API_KEY")
        return 1
    r = requests.get(f"{BASE_URL}/v1beta/models", params={"pageSize": 1000}, headers={"x-goog-api-key": gemini_key()}, timeout=60)
    if r.status_code != 200:
        print(f"ListModels failed: {r.status_code} {r.text[:300]}")
        return 1
    rows = [(m["name"].split("/")[-1], m.get("displayName", ""), m.get("inputTokenLimit"), m.get("outputTokenLimit"),
             ",".join(m.get("supportedGenerationMethods", [])), m.get("thinking", "")) for m in r.json().get("models", [])]
    rep = [f"# Models for this key, {fmt(utcnow())}", "", "| model | name | input tokens | output tokens | methods | thinking |",
           "|---|---|---|---|---|---|"] + [f"| {a} | {b} | {c} | {d} | {e} | {f} |" for a, b, c, d, e, f in sorted(rows)]
    open(os.path.join(out_dir, "models.md"), "w").write("\n".join(rep) + "\n")
    print("\n".join(rep))
    return 0


def check(out_dir: str):
    """Price-check the latest calls in the original's readings (or a made-up one) against today's prices, without trading:
    shows exactly what the model sees and answers. One or two requests."""
    from .trader import PricedTrader
    os.makedirs(out_dir, exist_ok=True)
    now = utcnow()
    cfg = copy.deepcopy(CONFIG)
    cfg["state_dir"] = os.path.join(out_dir, "dryrun_state")
    shutil.rmtree(cfg["state_dir"], ignore_errors=True)
    real = checker()
    bot = PricedTrader(cfg, real or FakeChecker(), log_print=False)
    wk = Weekend("dry-run", now - timedelta(hours=24), now + timedelta(hours=10), now + timedelta(hours=10), now + timedelta(hours=30))
    bot.start_weekend(now, wk)
    u = bot.s["weekend"]["universe"]
    calls = []
    try:
        for line in open(CONFIG["source"]["decisions"]).read().splitlines()[-400:]:
            calls += [c for c in calls_of(json.loads(line)) if c["confidence"] >= 0.55 and c["expected_move_pct"] >= 1.0]
    except OSError:
        pass
    seen, pick = set(), []
    for c in reversed(calls):
        if (c["market"], c["direction"]) not in seen and c["market"] in u:
            seen.add((c["market"], c["direction"]))
            pick.append(c)
        if len(pick) == 3:
            break
    t = (now - timedelta(minutes=20)).isoformat()
    pick.append({"reading_t": now.isoformat(), "model": "made-up test call", "reason": "test: a large exchange hack would hit bitcoin",
                 "headline": {"uid": "test", "title": "TEST HEADLINE: hackers drain $400 million in bitcoin from a major exchange",
                              "source": "test", "published": t, "seen": t},
                 "market": "BTC", "direction": "short", "expected_move_pct": 2.5, "confidence": 0.65, "horizon_hours": 6,
                 "orig_action": "", "orig_why": ""})
    for c in pick:  # the check sees the call as if it had just been read
        c["headline"] = c["headline"] | {"published": min(c["headline"]["published"], now.isoformat())}
    mids = bot.mids()
    bot.s["positions"] = {}
    asked = []
    orig_ask = bot.ask

    def ask(now_, wk_, mids_, chunk, backdrop):
        from .prompt import user_text
        asked.append(user_text(now_, wk_, chunk, backdrop))
        orig_ask(now_, wk_, mids_, chunk, backdrop)
    bot.ask = ask
    bot.check_and_trade(now, wk, mids, [c for c in pick if c["market"] in mids])
    for sym in list(bot.s["positions"]):
        bot.close(sym, mids[sym], "dry_run_close", now)
    rep = [f"# Price check test, {fmt(now)}", "", f"Checked by: {'the real price check (' + ', '.join(CONFIG['price_check']['models']) + ')' if real else 'fake rules (no GEMINI_API_KEY)'}.",
           "", "## Answers", ""]
    for c in bot.s["checks"]:
        rep.append(f"- {c['market']} {c['direction']} on \"{c['title'][:90]}\": {c.get('verdict', '-')}, left {c.get('remaining_move_pct')}, "
                   f"conf {c.get('check_confidence')}, -> {c['action']} ({c['why']}). {c.get('check_reason', '')}")
    rep += ["", "Log:", "", "```", open(bot.path("events.log")).read()[-3000:] if os.path.exists(bot.path("events.log")) else "", "```",
            "", "## What the model was shown", ""]
    for a in asked:
        rep += ["```", a, "```"]
    open(os.path.join(out_dir, "check.md"), "w").write("\n".join(rep) + "\n")
    print("\n".join(rep))


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--loop", type=float, metavar="MINUTES")
    ap.add_argument("--every", type=float, default=60.0)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--models", action="store_true")
    ap.add_argument("--check-dir", default=os.path.join(CONFIG["state_dir"], "checks"))
    ap.add_argument("--save-cmd", default=os.environ.get("PRICED_SAVE_CMD"))
    ap.add_argument("--source-cmd", default=os.environ.get("PRICED_SOURCE_CMD"))
    ap.add_argument("--save-every", type=float, default=10.0, help="minutes between state pushes in --loop")
    a = ap.parse_args()
    if a.models:
        sys.exit(models(a.check_dir))
    if a.check:
        check(a.check_dir)
    elif a.loop:
        loop(a.loop, a.every, a.save_cmd, a.save_every, a.source_cmd)
    elif a.status:
        from .trader import PricedTrader
        bot = PricedTrader(CONFIG, None)
        now = utcnow()
        bot.write_status(now, weekend_for(now, CONFIG["window"]), bot.mids() if bot.s["positions"] else {})
        print(open(bot.path("STATUS.md")).read())
    else:
        from .trader import PricedTrader
        PricedTrader(CONFIG, checker()).tick()
    sys.exit(0)
