"""Session mode: an hourly scheduled Claude session (on the Claude plan) reads the headlines instead of the Anthropic API.

The scheduled session runs, in a checkout of this repository:
    pip install -q -r headline_bot/requirements.txt
    python -m headline_bot.session collect     # one normal bot pass on GitHub now, so the queue holds fresh headlines
    python -m headline_bot.session pull        # writes the bot's instructions, market list and every queued headline
                                               # to /tmp/headline_session/prompt.txt
    ... Claude writes its answer, in the bot's JSON shape, to /tmp/headline_session/answer.json ...
    python -m headline_bot.session push        # checks the answer, hands it to the bot (mode=apply), shows what it did

The session never commits anything: GitHub Actions stays the only writer of the state branch, and the answer travels as
a workflow_dispatch input. The bot's own code still decides every trade (priced-in check, costs, sizing, stops, exits).
Paper trading only.
"""
from __future__ import annotations
import argparse, json, os, re, subprocess, sys, time, uuid
from datetime import datetime
from .clock import fmt, utcnow, weekend_for
from .config import CONFIG
from .llm import INSTRUCTIONS, Batch, market_block, user_message

WORKFLOW = "headline-bot.yml"
WORK = "/tmp/headline_session"
ANSWER_FILE = os.path.join(WORK, "answer.json")
PROMPT_FILE = os.path.join(WORK, "prompt.txt")
MAX_INPUT = 60_000  # GitHub caps workflow_dispatch inputs at 65,535 characters in total
VIA = "scheduled Claude session"
REF = os.environ.get("HEADLINE_SESSION_REF", "main")  # branch whose workflow runs; another branch only for testing

HOW_TO_ANSWER = f"""
---
How to answer: you are the analyst described above. Write your answer as JSON in exactly this shape to {ANSWER_FILE}:
{{"relevant": [{{"id": 12, "reason": "one short sentence", "calls": [{{"market": "BTC", "direction": "short", "expected_move_pct": 2.5, "confidence": 0.7, "horizon_hours": 6}}]}}]}}
"id" is the number in brackets in front of a new headline. List only new headlines that carry information relevant to a
listed market ("calls" may be an empty list). If nothing qualifies, write {{"relevant": []}}. Then run:
python -m headline_bot.session push
"""


def repo() -> str:
    if os.environ.get("GITHUB_REPOSITORY"):
        return os.environ["GITHUB_REPOSITORY"]
    url = subprocess.run(["git", "remote", "get-url", "origin"], capture_output=True, text=True).stdout.strip()
    m = re.search(r"([\w.-]+)/([\w.-]+?)(?:\.git)?/?$", url)
    return f"{m.group(1)}/{m.group(2)}" if m else "B-Klepac/B-Klepac-hl-weekend-bot"


def gh(args: list[str], body: dict | None = None):
    r = subprocess.run(["gh", "api", *args] + (["--input", "-"] if body is not None else []), capture_output=True, text=True,
                       input=json.dumps(body) if body is not None else None)
    if r.returncode != 0:
        raise RuntimeError(f"gh api {args[-1]}: {(r.stderr or r.stdout).strip()[:300]}")
    return json.loads(r.stdout) if r.stdout.strip() else None


def dispatch(mode: str, calls: str = "") -> int | None:
    """Start the workflow (on main by default); return its run id, found by a one-off tag in the run's name."""
    tag = uuid.uuid4().hex[:10]
    gh(["-X", "POST", f"repos/{repo()}/actions/workflows/{WORKFLOW}/dispatches"],
       {"ref": REF, "inputs": {"mode": mode, "calls": calls, "tag": tag}})
    for _ in range(36):
        time.sleep(5)
        runs = gh([f"repos/{repo()}/actions/workflows/{WORKFLOW}/runs?event=workflow_dispatch&per_page=20"])["workflow_runs"]
        for r in runs:
            if tag in (r.get("display_title") or ""):
                return r["id"]
    return None


def wait(run_id: int, minutes: float) -> str:
    end = time.time() + minutes * 60
    while time.time() < end:
        r = gh([f"repos/{repo()}/actions/runs/{run_id}"])
        if r["status"] == "completed":
            return r["conclusion"] or "unknown"
        time.sleep(10)
    return "still running"


def fetch_state() -> dict:
    subprocess.run(["git", "fetch", "-q", "origin", "headline-state"], check=True)
    return json.loads(state_file("state.json") or "{}")


def state_file(name: str) -> str:
    r = subprocess.run(["git", "show", f"FETCH_HEAD:headline/{name}"], capture_output=True, text=True)
    return r.stdout if r.returncode == 0 else ""


def prompt(state: dict, now: datetime) -> tuple[str, list[dict]]:
    """What the API path sends (instructions, market list, user message), with every queued headline."""
    wk = weekend_for(now, CONFIG["window"])
    pend = sorted(state["pending"], key=lambda h: h["seen"])
    ctx = [r for r in state["recent"] if r.get("relevant")][-CONFIG["recent_context"]:]
    parts = [INSTRUCTIONS, market_block(state["weekend"]["universe"]), user_message(now, wk, state["positions"], ctx, pend)]
    return "\n\n".join(parts) + "\n" + HOW_TO_ANSWER, pend


def payload(answer_text: str, pend: list[dict], universe: set, model: str) -> tuple[dict | None, list[str]]:
    """Check the session's answer and turn it into the bot's apply input: (payload, errors)."""
    try:
        ans = Batch.model_validate_json(answer_text)
    except Exception as e:
        return None, [f"the answer is not JSON in the bot's shape: {str(e)[:400]}"]
    errs, rel = [], []
    for a in ans.relevant:
        if not 1 <= a.id <= len(pend):
            errs.append(f"id {a.id}: no such headline (ids run from 1 to {len(pend)})")
            continue
        for c in a.calls:
            m = c.market.strip()
            if m not in universe and f"xyz:{m}" not in universe:
                errs.append(f"id {a.id}: {m!r} is not in the market list")
            if not 0 <= c.confidence <= 1 or c.expected_move_pct <= 0 or c.horizon_hours <= 0:
                errs.append(f"id {a.id}, {m}: confidence must be 0 to 1; expected_move_pct and horizon_hours above 0")
        h = pend[a.id - 1]
        rel.append({"headline": {k: h[k] for k in ("uid", "title", "source", "published", "seen")}, "reason": a.reason[:300],
                    "calls": [c.model_dump() for c in a.calls]})
    if errs:
        return None, errs
    p = {"read_through": max(h["seen"] for h in pend) if pend else "", "relevant": rel, "model": model}
    if len(json.dumps(p)) > MAX_INPUT:  # keep every call: drop relevant-without-call entries, then shorten titles
        p["relevant"] = [r for r in rel if r["calls"]]
        for r in p["relevant"]:
            r["headline"]["title"] = r["headline"]["title"][:200]
    if len(json.dumps(p)) > MAX_INPUT:
        return None, [f"the answer is too long for a workflow input ({len(json.dumps(p)):,} characters): shorten the reasons"]
    return p, []


def in_window(now: datetime) -> bool:
    wk = weekend_for(now, CONFIG["window"])
    if wk.phase(now) == "entry":
        return True
    print(f"Outside the weekend reading window ({fmt(wk.open)} to {fmt(wk.entry_close)}). Nothing to do: stop here.")
    return False


def gemini_reads(state: dict) -> bool:
    if state.get("reader") != "gemini":
        return False
    print("The bot now reads headlines with Google Gemini, so this Claude reading has nothing to do. "
          "Nothing to read: stop here.")
    return True


def cmd_collect():
    if not in_window(utcnow()) or gemini_reads(fetch_state()):
        return
    rid = dispatch("once")
    if rid is None:
        print("Started a bot pass but could not find its run; carry on with pull.")
        return
    print(f"Bot pass started (run {rid}); waiting for it ...", flush=True)
    print(f"Bot pass: {wait(rid, 8)}. Now run: python -m headline_bot.session pull")


def cmd_pull():
    now = utcnow()
    if not in_window(now):
        return
    st = fetch_state()
    if gemini_reads(st):
        return
    if st.get("weekend", {}).get("key") != weekend_for(now, CONFIG["window"]).key:
        print("The bot has not started this weekend's window yet: run collect first. If it still says this, stop here.")
        return
    text, pend = prompt(st, now)
    if not pend:
        print("No new headlines since the last reading. Nothing to do: stop here.")
        return
    os.makedirs(WORK, exist_ok=True)
    json.dump({"pulled": now.isoformat(), "pending": pend, "universe": sorted(st["weekend"]["universe"])},
              open(os.path.join(WORK, "batch.json"), "w"))
    open(PROMPT_FILE, "w").write(text)
    print(f"{len(pend)} new headlines to read. The bot's instructions, market list and the headlines are in {PROMPT_FILE} "
          f"({len(text.splitlines())} lines, {len(text):,} characters): read all of it, then answer as its last section says.")


def cmd_push(path: str, model: str):
    b = json.load(open(os.path.join(WORK, "batch.json")))
    p, errs = payload(open(path).read(), b["pending"], set(b["universe"]), model)
    if errs:
        print("Not sent. Fix these in the answer file and push again:\n- " + "\n- ".join(errs))
        sys.exit(1)
    data = json.dumps(p, separators=(",", ":"))
    res = "not started"
    for _ in range(3):  # a queued run can be cancelled by a newer one in the same concurrency group: send again
        rid = dispatch("apply", data)
        if rid is None:
            break
        res = wait(rid, 10)
        print(f"Apply run {rid}: {res}", flush=True)
        if res != "cancelled":
            break
    fetch_state()
    since = datetime.fromisoformat(b["pulled"]).strftime("%Y-%m-%d %H:%M:%S")
    print("\nBot log since this reading:")
    print("\n".join(ln for ln in state_file("events.log").splitlines() if ln[:19] >= since) or "(nothing)")
    if res != "success":
        print("\nThe answer was not applied. Push again once; if it fails again, stop and report it.")
        sys.exit(1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("step", choices=["collect", "pull", "push"])
    ap.add_argument("file", nargs="?", default=ANSWER_FILE, help="push: the answer file")
    ap.add_argument("--model", default="Claude (scheduled session)", help="push: recorded in decisions.jsonl")
    a = ap.parse_args()
    {"collect": cmd_collect, "pull": cmd_pull, "push": lambda: cmd_push(a.file, a.model)}[a.step]()
