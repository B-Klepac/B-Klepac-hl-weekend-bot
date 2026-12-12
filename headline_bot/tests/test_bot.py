"""Offline tests: no network. Run with `python -m pytest headline_bot/tests -q`."""
from __future__ import annotations
import copy, json, threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

from headline_bot.clock import weekend_for
from headline_bot.config import CONFIG
from headline_bot.llm import Call, FakeInterpreter, Interpreter, market_block, user_message
from headline_bot.news import parse_feed, similar, tokens
from headline_bot.trader import Trader

UTC = timezone.utc
T0 = datetime(2026, 12, 12, 15, 0, tzinfo=UTC)  # Saturday 10:00 New York


class FakeHL:
    """Stands in for the Hyperliquid client: fixed mids, deep books, flat candles at `ref` prices."""

    def __init__(self, mids, ref=None):
        self.m, self.ref = dict(mids), dict(ref or mids)

    def mids(self, dex=""):
        return {k: v for k, v in self.m.items() if (k.startswith(dex + ":") if dex else ":" not in k)}

    def asset_ctxs(self, dex=""):
        return [{"name": k, "adv_usd": 50e6, "mid": v} for k, v in self.mids(dex).items()]

    def book(self, coin):
        m = self.m[coin]
        return [(m * (1 - 1e-4 * (i + 1)), 1e6 / m) for i in range(5)], [(m * (1 + 1e-4 * (i + 1)), 1e6 / m) for i in range(5)]

    def candles(self, coin, interval, start_ms, end_ms=None):
        t = start_ms // 300_000 * 300_000
        p = self.ref[coin]
        return [{"t": t + 300_000 * i, "o": p, "h": p, "l": p, "c": p, "v": 1.0} for i in range(4)]


def make_bot(tmp_path, mids, ref=None, **trading):
    cfg = copy.deepcopy(CONFIG)
    cfg["state_dir"] = str(tmp_path / "state")
    cfg["llm_min_interval_s"] = 0
    cfg["trading"].update(trading)
    hl = FakeHL(mids, ref)
    bot = Trader(cfg, FakeInterpreter(), hl=hl, sources=[], log_print=False)
    return bot, hl


def headline(title, t=T0):
    return {"uid": title[:16], "title": title, "source": "Test", "link": "", "published": t.isoformat(), "seen": t.isoformat(), "summary": ""}


def test_weekend_clock_winter_and_summer():
    wk = weekend_for(datetime(2026, 12, 12, 7, 18, tzinfo=UTC), CONFIG["window"])
    assert wk.key == "2026-12-11"
    assert wk.open == datetime(2026, 12, 11, 21, 0, tzinfo=UTC)          # Fri 16:00 EST
    assert wk.entry_close == datetime(2026, 12, 13, 23, 0, tzinfo=UTC)   # Sun 18:00 EST
    assert wk.stock_exit == datetime(2026, 12, 14, 15, 0, tzinfo=UTC)    # Mon 10:00 EST
    assert wk.phase(datetime(2026, 12, 12, 7, 18, tzinfo=UTC)) == "entry"
    assert wk.phase(datetime(2026, 12, 14, 3, 0, tzinfo=UTC)) == "hold"
    summer = weekend_for(datetime(2026, 7, 11, 12, 0, tzinfo=UTC), CONFIG["window"])
    assert summer.open == datetime(2026, 7, 10, 20, 0, tzinfo=UTC)       # Fri 16:00 EDT
    tue = datetime(2026, 12, 15, 12, 0, tzinfo=UTC)
    assert weekend_for(tue, CONFIG["window"]).phase(tue) == "off"
    fri = datetime(2026, 12, 11, 18, 0, tzinfo=UTC)
    assert weekend_for(fri, CONFIG["window"]).phase(fri) == "pre"


def test_parse_google_news_and_dedupe():
    rss = b"""<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>
    <item><title>US to impose 25% tariffs on EU cars - Reuters</title><link>https://news.google.com/a</link>
    <pubDate>Sat, 12 Dec 2026 14:05:00 GMT</pubDate><source url="https://www.reuters.com">Reuters</source></item>
    <item><title>Short</title><pubDate>Sat, 12 Dec 2026 14:05:00 GMT</pubDate></item></channel></rss>"""
    items = parse_feed(rss, "Google: tariffs", "google")
    assert len(items) == 1
    assert items[0]["title"] == "US to impose 25% tariffs on EU cars"
    assert items[0]["source"] == "Reuters (Google News)"
    assert items[0]["published"].startswith("2026-12-12T14:05")
    a, b = tokens("US to impose 25% tariffs on EU cars"), tokens("U.S. to impose 25% tariffs on EU cars, officials say")
    assert similar(a, b) >= 0.6


def test_hack_headline_opens_short_then_stops_out(tmp_path):
    bot, hl = make_bot(tmp_path, {"BTC": 90_000.0, "ETH": 3_000.0, "xyz:SP500": 6_000.0})
    wk = weekend_for(T0, CONFIG["window"])
    bot.start_weekend(T0, wk)
    bot.llm = FakeInterpreter(bot.s["weekend"]["universe"])
    bot.s["pending"] = [headline("Hackers drain $400 million in bitcoin from a major exchange")]
    bot.decide(T0, wk, bot.mids())
    pos = bot.s["positions"]["BTC"]
    assert pos["side"] == -1 and pos["notional"] > 0
    assert datetime.fromisoformat(pos["exit_by"]) == T0 + timedelta(hours=6)  # fake horizon 6h, before crypto exit
    hl.m["BTC"] = pos["stop"] * 1.001                                           # price rallies through the stop
    bot.manage(T0 + timedelta(minutes=5), bot.mids())
    assert "BTC" not in bot.s["positions"]
    trades = open(bot.path("trades.csv")).read()
    assert ",stop," in trades and bot.s["realized_usd"] < 0


def test_priced_in_headline_is_skipped(tmp_path):
    # SP500 already fell 1.2% since the headline; the fake call expects 1.5%, so more than half is priced in
    bot, hl = make_bot(tmp_path, {"xyz:SP500": 6_000.0 * 0.988}, ref={"xyz:SP500": 6_000.0})
    wk = weekend_for(T0, CONFIG["window"])
    bot.start_weekend(T0, wk)
    bot.s["pending"] = [headline("White House announces new tariff on all imports")]
    bot.decide(T0, wk, bot.mids())
    assert not bot.s["positions"]
    assert bot.s["last_calls"][-1]["why"].startswith("priced in")


def test_stock_trade_held_to_monday_and_closed_on_time(tmp_path):
    bot, hl = make_bot(tmp_path, {"xyz:SP500": 6_000.0})
    wk = weekend_for(T0, CONFIG["window"])
    bot.start_weekend(T0, wk)
    bot.s["pending"] = [headline("President announces 50% tariff on European imports")]
    bot.decide(T0, wk, bot.mids())
    p = bot.s["positions"]["xyz:SP500"]
    assert p["exit_by"] == wk.stock_exit.isoformat()
    hl.m["xyz:SP500"] = 5_950.0
    bot.manage(wk.stock_exit, bot.mids())
    assert not bot.s["positions"] and bot.s["realized_usd"] > 0
    assert bot.s["weekend_pnl"][wk.key] == bot.s["realized_usd"]


def test_opposite_call_closes_position(tmp_path):
    bot, hl = make_bot(tmp_path, {"xyz:SP500": 6_000.0})
    wk = weekend_for(T0, CONFIG["window"])
    bot.start_weekend(T0, wk)
    bot.s["pending"] = [headline("New tariff announced on Chinese goods")]
    bot.decide(T0, wk, bot.mids())
    assert "xyz:SP500" in bot.s["positions"]
    act = bot.consider(Call(market="xyz:SP500", direction="long", expected_move_pct=2, confidence=0.8, horizon_hours=24),
                       headline("Tariff plan withdrawn"), T0 + timedelta(hours=1), wk, bot.mids())
    assert act["action"] == "close" and not bot.s["positions"]


def test_prompt_pieces():
    u = {"BTC": {"cls": "crypto", "desc": "", "adv_usd": 2.5e9}, "xyz:NVDA": {"cls": "us_stock", "desc": "NVIDIA", "adv_usd": 2e8}}
    mb = market_block(u)
    assert "- BTC: $2,500.0M" in mb and "- xyz:NVDA: NVIDIA, $200.0M" in mb
    wk = weekend_for(T0, CONFIG["window"])
    msg = user_message(T0, wk, {}, [], [headline("Nvidia to buy something")])
    assert "[1] published Sat 10:00 NY" in msg and "New headlines to assess:" in msg


def test_interpreter_request_shape(monkeypatch):
    """Runs the real SDK against a local fake API server and checks what would be sent to Anthropic."""
    seen = {}
    reply = {"id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5", "stop_reason": "end_turn",
             "stop_sequence": None, "usage": {"input_tokens": 1000, "output_tokens": 500, "cache_read_input_tokens": 3000,
                                               "cache_creation_input_tokens": 0},
             "content": [{"type": "text", "text": json.dumps({"relevant": [
                 {"id": 1, "reason": "r", "calls": [
                     {"market": "BTC", "direction": "short", "expected_move_pct": 2.0, "confidence": 0.7, "horizon_hours": 6}]}]})}]}

    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            seen["path"], seen["headers"] = self.path, dict(self.headers)
            seen["body"] = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            out = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

        def log_message(self, *a):
            pass

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        monkeypatch.setenv("ANTHROPIC_API_KEY", ' "test-key"\n')  # pasted with quotes and a line break: still works
        monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{srv.server_port}")
        it = Interpreter(CONFIG)
        res = it.assess("Markets you may name: BTC", "New headlines to assess:\n[1] x | y | z")
    finally:
        srv.shutdown()
    b = seen["body"]
    assert seen["path"].startswith("/v1/messages")
    hdr = {k.lower(): v for k, v in seen["headers"].items()}
    assert hdr.get("x-api-key", hdr.get("authorization", "").removeprefix("Bearer ")) == "test-key"
    assert b["model"] == "claude-opus-5-5"
    assert b["output_config"]["effort"] == "medium" and b["output_config"]["format"]["type"] == "json_schema"
    assert b["system"][1]["cache_control"] == {"type": "ephemeral", "ttl": "1h"}
    assert b["fallbacks"] == "default" and "server-side-fallback-2026-07-01" in seen["headers"].get("anthropic-beta", "")
    assert "thinking" not in b and "temperature" not in b
    call = res["batch"].relevant[0].calls[0]
    assert call.market == "BTC" and call.direction == "short"
    assert abs(res["cost_usd"] - (1000 * 4 + 500 * 20 + 3000 * 0.2) / 1e6) < 1e-9


def test_session_mode_queues_then_applies_answer(tmp_path):
    from headline_bot.llm import SessionReader
    bot, hl = make_bot(tmp_path, {"BTC": 90_000.0, "xyz:SP500": 6_000.0})
    bot.llm = SessionReader()
    wk = weekend_for(T0, CONFIG["window"])
    bot.start_weekend(T0, wk)
    h1 = headline("Hackers drain $400 million in bitcoin from a major exchange")
    h2 = headline("Local football club wins the cup", T0 + timedelta(minutes=1))
    h3 = headline("Later headline the session has not read", T0 + timedelta(minutes=40))
    bot.s["pending"] = [h1, h2]
    bot.tick(T0 + timedelta(minutes=2))  # session mode: a run keeps the queue for the session, no API call
    assert [h["uid"] for h in bot.s["pending"]] == [h1["uid"], h2["uid"]] and not bot.s["positions"]
    bot.s["pending"].append(h3)
    call = {"market": "BTC", "direction": "short", "expected_move_pct": 2.0, "confidence": 0.75, "horizon_hours": 6}
    payload = {"read_through": h2["seen"], "model": "test",
               "relevant": [{"headline": h1, "reason": "exchange hack", "calls": [call]}, {"headline": {"uid": "x"}, "calls": []}]}
    bot.apply_external(payload, now=T0 + timedelta(minutes=30))
    assert [h["uid"] for h in bot.s["pending"]] == [h3["uid"]]   # read ones leave the queue, unread ones stay
    assert bot.s["positions"]["BTC"]["side"] == -1
    rec = json.loads(open(bot.path("decisions.jsonl")).read().splitlines()[-1])
    assert rec["via"] == "scheduled Claude session" and rec["actions"][0]["action"] == "open" and len(rec["headlines"]) == 2
    assert "1 malformed entries ignored" in open(bot.path("events.log")).read()
    assert "hourly scheduled Claude session" in open(bot.path("STATUS.md")).read()
    # an answer that arrives after the window closed trades nothing and still clears what it read
    bot.apply_external({"read_through": h3["seen"], "relevant": [{"headline": h3, "reason": "x", "calls": [call | {"market": "xyz:SP500"}]}]},
                       now=wk.entry_close + timedelta(minutes=5))
    assert not bot.s["pending"] and "xyz:SP500" not in bot.s["positions"]


def test_session_prompt_and_answer_checks():
    from headline_bot import session
    wk = weekend_for(T0, CONFIG["window"])
    universe = {"BTC": {"cls": "crypto", "desc": "", "adv_usd": 1e9}, "xyz:NVDA": {"cls": "us_stock", "desc": "NVIDIA", "adv_usd": 2e8}}
    pend = [headline("Nvidia wins export licence for China chips"), headline("Bitcoin ETF approved", T0 + timedelta(minutes=5))]
    state = {"pending": list(reversed(pend)), "recent": [], "positions": {}, "weekend": {"key": wk.key, "universe": universe}}
    text, got = session.prompt(state, T0 + timedelta(minutes=10))
    assert [h["uid"] for h in got] == [h["uid"] for h in pend]                 # oldest first, numbered from 1
    assert "[1] published" in text and "xyz:NVDA: NVIDIA" in text and "session push" in text and text.startswith("You are the analyst")
    ok = json.dumps({"relevant": [{"id": 1, "reason": "licence", "calls": [{"market": "NVDA", "direction": "long", "expected_move_pct": 3,
                                                                              "confidence": 0.7, "horizon_hours": 40}]}]})
    p, errs = session.payload(ok, got, set(universe), "test")
    assert not errs and p["read_through"] == pend[1]["seen"] and p["relevant"][0]["headline"]["uid"] == pend[0]["uid"]
    bad = json.dumps({"relevant": [{"id": 3, "reason": "x", "calls": []}, {"id": 2, "reason": "x", "calls": [
        {"market": "DOGE", "direction": "long", "expected_move_pct": 3, "confidence": 1.4, "horizon_hours": 4}]}]})
    p, errs = session.payload(bad, got, set(universe), "test")
    assert p is None and len(errs) == 3 and "no such headline" in errs[0] and "not in the market list" in errs[1]
    assert session.payload("not json", got, set(universe), "test")[0] is None
