"""Headline bot entry point.

    python -m headline_bot.run --once            # one pass
    python -m headline_bot.run --loop 55         # poll every 60 s for 55 minutes (what the GitHub workflow runs)
    python -m headline_bot.run --status          # rewrite STATUS.md and print it
    python -m headline_bot.run --check           # fetch every feed, dry-run the pipeline with fake rules, write checks/
    python -m headline_bot.run --check --smoke   # ... and make one real Claude call (needs ANTHROPIC_API_KEY)
    python -m headline_bot.run --check --gemini  # ... and test every Gemini model in config.py (needs GEMINI_API_KEY)
    python -m headline_bot.run --apply-env CALLS # session mode: one pass, then apply the Claude session's answer in $CALLS
    python -m headline_bot.run --set-reader gemini   # switch who reads the headlines (saved in the state folder)
    python -m headline_bot.run --reader          # print who reads the headlines now

Who reads the headlines: the environment variable HEADLINE_INTERPRETER if set (the GitHub repository variable of that
name), else the choice saved by --set-reader (file reader.txt in the state folder), else session:
    session  an hourly scheduled Claude session on the Claude plan reads the queue (see session.py); runs only queue.
    gemini   Google Gemini's free tier reads new headlines within minutes (needs GEMINI_API_KEY; see gemini.py).
             Without the key the bot falls back to session.
    api      Claude through the Anthropic API (needs ANTHROPIC_API_KEY with credit). Without a key nothing is read.
"""
from __future__ import annotations
import argparse, copy, json, os, shutil, subprocess, sys, time
from datetime import datetime, timedelta
from .clock import Weekend, fmt, utcnow, weekend_for
from .config import CONFIG
from .gemini import GeminiInterpreter, gemini_key
from .llm import FakeInterpreter, Interpreter, SessionReader, api_key, market_block, user_message
from .news import SOURCES, Poller, fetch

READERS = ("session", "gemini", "api")
READER_FILE = "reader.txt"


def reader_choice() -> str:
    """Who should read: HEADLINE_INTERPRETER, else the saved choice (reader.txt), else session."""
    env = os.environ.get("HEADLINE_INTERPRETER", "").strip().lower()
    if env:
        return env
    try:
        saved = open(os.path.join(CONFIG["state_dir"], READER_FILE)).read().strip().lower()
    except OSError:
        saved = ""
    return saved if saved in READERS else "session"


def effective_reader() -> str:
    """The reader the bot really uses: gemini without its key falls back to session."""
    r = reader_choice()
    return "session" if r == "gemini" and not gemini_key() else r


def interpreter():
    r = effective_reader()
    if r == "session":
        if reader_choice() == "gemini":
            print("Gemini is chosen but there is no GEMINI_API_KEY secret: headlines wait for a Claude session instead", flush=True)
        return SessionReader()
    if r == "gemini":
        return GeminiInterpreter(CONFIG)
    if not api_key():
        return None
    return Interpreter(CONFIG)


def set_reader(name: str) -> int:
    """Save who reads the headlines (the GitHub workflow keeps reader.txt on the state branch). Switching to gemini first
    makes sure the key works, so a typo can't leave the bot without a reader."""
    name = name.strip().lower()
    if name not in READERS:
        print(f"unknown reader {name!r}: use one of {', '.join(READERS)}")
        return 2
    if name == "gemini":
        if not gemini_key():
            print("Not switched: there is no GEMINI_API_KEY secret yet.")
            return 1
        ok, msg = gemini_ping()
        print(msg)
        if not ok:
            print("Not switched: Gemini did not answer (see above).")
            return 1
    os.makedirs(CONFIG["state_dir"], exist_ok=True)
    with open(os.path.join(CONFIG["state_dir"], READER_FILE), "w") as f:
        f.write(name + "\n")
    env = os.environ.get("HEADLINE_INTERPRETER", "").strip()
    print(f"Saved: headlines are read by {name} from the next bot run on."
          + (f" Note: the repository variable HEADLINE_INTERPRETER={env} overrides this choice." if env else ""))
    return 0


def gemini_ping() -> tuple[bool, str]:
    """One small real Gemini reading with the first screen model that answers."""
    it = GeminiInterpreter(CONFIG)
    it.bind({})
    notes: list[str] = []
    u = {"BTC": {"cls": "crypto", "desc": "", "adv_usd": 2e9}}
    text = ("Now: test.\n\nNew headlines to assess:\n[1] published Sat 10:00 NY, seen Sat 10:01 NY | Test | "
            "Hackers drain $400 million in bitcoin from a major exchange in a weekend exploit")
    try:
        res = it.read("screen", market_block(u), text, notes)
    except Exception as e:
        return False, f"Gemini test failed: {type(e).__name__}: {str(e)[:300]}" + (f" ({'; '.join(notes)})" if notes else "")
    n = sum(len(a.calls) for a in res["batch"].relevant)
    return True, f"Gemini works: {res['model']} answered in {res['seconds']} s with {n} call(s) on a test headline."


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
        if phase == "hold" and not bot.s["positions"]:
            break  # reading window closed and nothing left to manage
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


def check(out_dir: str, smoke: bool, gemini: bool = False):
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
    if gemini:
        g = gemini_test(market_block(universe), text)
        rep += g
        print("\n".join(g), flush=True)
    with open(os.path.join(out_dir, "check.md"), "w") as f:
        f.write("\n".join(rep) + "\n")
    print("\n".join(rep[:12 + len(rows)]))


def gemini_test(markets_text: str, text: str) -> list[str]:
    """Every Gemini model in config.py reads the dry run's headlines once, then one full two-stage reading.
    About 7 requests of the day's free allowance."""
    out = ["", "## Gemini test", ""]
    if not gemini_key():
        return out + ["Skipped: no GEMINI_API_KEY secret."]
    it = GeminiInterpreter(CONFIG)
    it.bind({})
    out += ["| model | stage | result | seconds | tokens in / out / thinking | relevant | calls |", "|---|---|---|---|---|---|---|"]
    for stage in ("screen", "confirm"):
        for m in it.models(stage):
            notes: list[str] = []
            try:
                r = it.call(m, stage, markets_text, text, notes)
                b = r["batch"]
                u = r["usage"]
                out.append(f"| {m} | {stage} | {'ok' if b else r['finish']} ({r['model']}) | {r['seconds']} | "
                           f"{u.get('input_tokens')} / {u.get('output_tokens')} / {u.get('thinking_tokens')} | "
                           f"{len(b.relevant) if b else ''} | {sum(len(a.calls) for a in b.relevant) if b else ''} |")
            except Exception as e:
                out.append(f"| {m} | {stage} | FAILED {type(e).__name__}: {str(e)[:150].replace('|', '/')} | | | | |")
            if notes:
                out[-1] = out[-1][:-1] + " " + "; ".join(notes)[:200].replace("|", "/") + " |"
    out += ["", "### Two-stage reading, as the live bot does it", ""]
    try:
        res = it.assess(markets_text, text)
        b = res["batch"]
        out += [f"Read by {res['model']}; first-reading calls on ids {res['detail']['flagged_ids'] or 'none'}.",
                *[f"- {n}" for n in res["notes"]], "", "```json", json.dumps(b.model_dump() if b else None, indent=1)[:8000], "```"]
    except Exception as e:
        out.append(f"FAILED: {type(e).__name__}: {str(e)[:500]}")
    out += ["", f"Requests used by this test: {it.summary()}."]
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--loop", type=float, metavar="MINUTES")
    ap.add_argument("--every", type=float, default=60.0)
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--gemini", action="store_true", help="with --check: test every Gemini model (needs GEMINI_API_KEY)")
    ap.add_argument("--set-reader", metavar="NAME", help="save who reads the headlines: session, gemini or api")
    ap.add_argument("--reader", action="store_true", help="print who reads the headlines now")
    ap.add_argument("--check-dir", default=os.path.join(CONFIG["state_dir"], "checks"))
    ap.add_argument("--save-cmd", default=os.environ.get("HEADLINE_SAVE_CMD"))
    ap.add_argument("--save-every", type=float, default=10.0, help="minutes between state pushes in --loop")
    ap.add_argument("--apply-env", metavar="VAR", help="session mode: environment variable holding the session's answer (JSON)")
    a = ap.parse_args()
    if a.set_reader:
        sys.exit(set_reader(a.set_reader))
    if a.reader:
        print(effective_reader())
        sys.exit(0)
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
        check(a.check_dir, a.smoke, a.gemini)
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
