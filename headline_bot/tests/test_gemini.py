"""Offline tests of the Gemini reader against a local fake of the Gemini API. No network, no key."""
from __future__ import annotations
import copy, json, threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from headline_bot import gemini as gm
from headline_bot.clock import weekend_for
from headline_bot.config import CONFIG
from headline_bot.gemini import GEMINI_SCHEMA, GeminiError, GeminiInterpreter, parse_batch
from headline_bot.llm import INSTRUCTIONS, market_block, user_message
from headline_bot.trader import Trader
from headline_bot.tests.test_bot import T0, FakeHL, headline

UTC = timezone.utc
MARKETS = market_block({"BTC": {"cls": "crypto", "desc": "", "adv_usd": 2e9}, "xyz:SP500": {"cls": "index", "desc": "S&P 500", "adv_usd": 5e8}})
USER = "Now: test.\n\nNew headlines to assess:\n[1] published Sat 10:00 NY, seen Sat 10:01 NY | Test | Hackers drain $400 million in bitcoin"


def ok(answer: dict, model: str) -> tuple[int, dict]:
    return 200, {"candidates": [{"content": {"role": "model", "parts": [{"text": json.dumps(answer)}]}, "finishReason": "STOP"}],
                 "usageMetadata": {"promptTokenCount": 900, "candidatesTokenCount": 60, "thoughtsTokenCount": 30}, "modelVersion": model}


def call(market="BTC", direction="short", move=2.0, conf=0.7, hours=6):
    return {"market": market, "direction": direction, "expected_move_pct": move, "confidence": conf, "horizon_hours": hours}


def quota_429(quota_id: str, delay: str = "20s", value: str = "500") -> tuple[int, dict]:
    return 429, {"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": "You exceeded your current quota",
                           "details": [{"@type": "type.googleapis.com/google.rpc.QuotaFailure",
                                        "violations": [{"quotaId": quota_id, "quotaValue": value}]},
                                       {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": delay}]}}


class FakeGemini:
    """Answers POST /<version>/models/<model>:generateContent from per-model scripts and records every request."""

    def __init__(self):
        self.script: dict[str, list] = {}
        self.default: dict[str, tuple] = {}
        self.requests: list[dict] = []
        fake = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                model = self.path.split("/models/")[1].split(":")[0]
                fake.requests.append({"path": self.path, "model": model, "headers": dict(self.headers), "body": body})
                q = fake.script.get(model) or []
                status, data = q.pop(0) if q else fake.default.get(model, (404, {"error": {"code": 404, "status": "NOT_FOUND", "message": "no model"}}))
                out = json.dumps(data).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *a):
                pass

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_port}"

    def models(self):
        return [r["model"] for r in self.requests]


@pytest.fixture
def fake():
    f = FakeGemini()
    yield f
    f.srv.shutdown()


def reader(fake, sleeps=None, **gem):
    cfg = copy.deepcopy(CONFIG)
    cfg["gemini"].update(gem)
    it = GeminiInterpreter(cfg, key="gkey", base_url=fake.url, sleep=(sleeps.append if sleeps is not None else lambda s: None))
    it.bind({})
    return it


def test_schema_is_plain_json_schema():
    text = json.dumps(GEMINI_SCHEMA)
    assert "$ref" not in text and "$defs" not in text
    item = GEMINI_SCHEMA["properties"]["relevant"]["items"]
    assert item["properties"]["calls"]["items"]["properties"]["direction"]["enum"] == ["long", "short"]
    assert GEMINI_SCHEMA["required"] == ["relevant"]


def test_parse_keeps_good_entries():
    b, bad = parse_batch('```json\n{"relevant": [{"id": 1, "reason": "r", "calls": []}, {"id": "x"}]}\n```')
    assert [a.id for a in b.relevant] == [1] and bad == 1
    assert parse_batch("not json") == (None, 0)


def test_request_shape_and_one_reading_when_nothing_would_trade(fake, monkeypatch):
    fake.script["gemini-3.5-flash-lite"] = [ok({"relevant": [{"id": 1, "reason": "price move only", "calls": []}]}, "gemini-3.5-flash-lite")]
    monkeypatch.setenv("GEMINI_API_KEY", ' "gkey"\n')  # pasted with quotes and a line break: still works
    cfg = copy.deepcopy(CONFIG)
    it = GeminiInterpreter(cfg, base_url=fake.url)
    it.bind({})
    res = it.assess(MARKETS, USER)
    assert fake.models() == ["gemini-3.5-flash-lite"]  # no call worth trading: no second reading
    r = fake.requests[0]
    assert r["path"] == "/v1/models/gemini-3.5-flash-lite:generateContent"
    hdr = {k.lower(): v for k, v in r["headers"].items()}
    assert hdr["x-goog-api-key"] == "gkey" and "key=" not in r["path"]
    b = r["body"]
    assert b["systemInstruction"]["parts"][0]["text"] == INSTRUCTIONS and b["systemInstruction"]["parts"][1]["text"] == MARKETS
    assert b["contents"] == [{"role": "user", "parts": [{"text": USER}]}]
    g = b["generationConfig"]
    assert g["responseMimeType"] == "application/json" and g["responseJsonSchema"] == GEMINI_SCHEMA
    assert g["thinkingConfig"] == {"thinkingLevel": "LOW"} and g["maxOutputTokens"] == CONFIG["gemini"]["screen_max_output_tokens"]
    assert {s["threshold"] for s in b["safetySettings"]} == {"BLOCK_NONE"} and len(b["safetySettings"]) == 4
    assert "temperature" not in g
    assert res["model"] == "gemini-3.5-flash-lite" and res["cost_usd"] == 0 and res["stop_reason"] == "end_turn"
    assert res["batch"].relevant[0].reason == "price move only" and res["usage"]["input_tokens"] == 900
    assert it.u["used"] == {"gemini-3.5-flash-lite": 1}


def test_stronger_model_rereads_a_batch_that_would_trade(fake):
    fake.script["gemini-3.5-flash-lite"] = [ok({"relevant": [{"id": 1, "reason": "hack", "calls": [call(conf=0.7)]}]}, "gemini-3.5-flash-lite")]
    fake.script["gemini-4-hydrogen"] = [ok({"relevant": [{"id": 1, "reason": "confirmed hack", "calls": [call(conf=0.8, move=3)]}]},
                                           "gemini-4-hydrogen")]
    it = reader(fake)
    res = it.assess(MARKETS, USER)
    assert fake.models() == ["gemini-3.5-flash-lite", "gemini-4-hydrogen"]
    assert fake.requests[1]["body"]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "HIGH"}
    assert fake.requests[1]["body"]["contents"] == fake.requests[0]["body"]["contents"]  # same batch, read independently
    assert res["model"] == "gemini-4-hydrogen (re-read after gemini-3.5-flash-lite)"
    c = res["batch"].relevant[0].calls[0]
    assert c.confidence == 0.8 and c.expected_move_pct == 3  # the bot acts on the stronger reading
    assert res["detail"]["flagged_ids"] == [1] and res["detail"]["first_reading"]["assessments"][0]["reason"] == "hack"
    # calls below the bar, or on markets that are not in the list, are not worth a re-read
    fake.script["gemini-3.5-flash-lite"] = [ok({"relevant": [{"id": 1, "reason": "x", "calls": [call(conf=0.5), call(market="DOGE", conf=0.9)]}]},
                                               "gemini-3.5-flash-lite")]
    res = it.assess(MARKETS, USER)
    assert fake.models()[-1] == "gemini-3.5-flash-lite" and len(fake.requests) == 3 and res["detail"]["flagged_ids"] == []


def test_daily_limit_moves_to_next_model_and_is_remembered(fake):
    fake.script["gemini-3.5-flash-lite"] = [quota_429("GenerateRequestsPerDayPerProjectPerModel-FreeTier")]
    fake.default["gemini-3.1-flash-lite"] = ok({"relevant": []}, "gemini-3.1-flash-lite")
    it = reader(fake)
    res = it.assess(MARKETS, USER)
    assert res["model"] == "gemini-3.1-flash-lite"
    assert it.u["spent"]["gemini-3.5-flash-lite"] == "daily limit reached"
    assert any("daily limit" in n for n in res["notes"])
    it.assess(MARKETS, USER)
    assert fake.models() == ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite", "gemini-3.1-flash-lite"]
    assert "gemini-3.5-flash-lite 0/450 (daily limit reached)" in it.summary()
    # "limit: 0" (a model with no free allowance for this project) counts as used up too
    assert gm._quota_kind("Quota exceeded for metric: x, limit: 0, model: y", []) == "day"


def test_per_minute_limit_waits_then_retries(fake):
    sleeps = []
    fake.script["gemini-3.5-flash-lite"] = [quota_429("GenerateRequestsPerMinutePerProjectPerModel-FreeTier", "2.5s"),
                                            ok({"relevant": []}, "gemini-3.5-flash-lite")]
    it = reader(fake, sleeps)
    res = it.assess(MARKETS, USER)
    assert sleeps == [2.5] and res["model"] == "gemini-3.5-flash-lite" and not it.u["spent"]


def test_passing_failure_uses_next_model_and_says_why_once(fake):
    fake.default["gemini-3.5-flash-lite"] = (503, {"error": {"code": 503, "status": "UNAVAILABLE", "message": "The model is overloaded."}})
    fake.default["gemini-3.1-flash-lite"] = ok({"relevant": []}, "gemini-3.1-flash-lite")
    it = reader(fake)
    first, second = it.assess(MARKETS, USER), it.assess(MARKETS, USER)
    assert first["model"] == second["model"] == "gemini-3.1-flash-lite" and not it.u["spent"]  # tried again next time
    assert first["notes"] == ["Gemini gemini-3.5-flash-lite: 503 UNAVAILABLE The model is overloaded.; used the next model"]
    assert second["notes"] == []  # not repeated in the log within 30 minutes


def test_unknown_model_tries_v1beta_then_is_skipped(fake):
    fake.default["gemini-3.1-flash-lite"] = ok({"relevant": []}, "gemini-3.1-flash-lite")
    it = reader(fake)
    res = it.assess(MARKETS, USER)  # gemini-3.5-flash-lite: 404 on v1 and on v1beta
    paths = [r["path"] for r in fake.requests]
    assert paths[:2] == ["/v1/models/gemini-3.5-flash-lite:generateContent", "/v1beta/models/gemini-3.5-flash-lite:generateContent"]
    assert it.u["spent"]["gemini-3.5-flash-lite"] == "model not found" and res["model"] == "gemini-3.1-flash-lite"


def test_option_a_model_refuses_is_dropped_and_retried(fake):
    bad = (400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": 'Invalid JSON payload received. Unknown name "thinkingLevel"'}})
    fake.script["gemini-3.5-flash-lite"] = [bad, ok({"relevant": []}, "gemini-3.5-flash-lite")]
    it = reader(fake)
    it.assess(MARKETS, USER)
    assert "thinkingConfig" in fake.requests[0]["body"]["generationConfig"]
    assert "thinkingConfig" not in fake.requests[1]["body"]["generationConfig"]


def test_no_reread_left_drops_the_calls(fake):
    fake.script["gemini-3.5-flash-lite"] = [ok({"relevant": [{"id": 1, "reason": "hack", "calls": [call(conf=0.8)]}]}, "gemini-3.5-flash-lite")]
    it = reader(fake)  # every re-read model answers 404 (not available to this project)
    res = it.assess(MARKETS, USER)
    assert res["model"] == "gemini-3.5-flash-lite (not re-read)"
    assert res["batch"].relevant[0].reason == "hack" and res["batch"].relevant[0].calls == []
    assert any("its calls are dropped" in n for n in res["notes"])
    assert res["detail"]["flagged_ids"] == [1] and res["detail"]["first_reading"]["assessments"][0]["calls"][0]["confidence"] == 0.8
    assert {m for m, why in it.u["spent"].items() if why == "model not found"} == set(CONFIG["gemini"]["confirm_models"])
    fake.script["gemini-3.5-flash-lite"] = [ok({"relevant": [{"id": 1, "reason": "hack", "calls": [call(conf=0.8), call(direction="long", conf=0.65)]}]},
                                               "gemini-3.5-flash-lite")]
    it.g["trade_unconfirmed"] = True
    res = it.assess(MARKETS, USER)
    assert any("acting on the first reading" in n for n in res["notes"])
    assert [c.confidence for c in res["batch"].relevant[0].calls] == [0.8]  # a call below the re-read bar never trades


def test_screen_calls_below_the_reread_bar_are_not_reread_or_traded(fake):
    first = {"relevant": [{"id": 1, "reason": "hack", "calls": [call(conf=0.65), call(market="SP500", direction="long", conf=0.5)]}]}
    fake.script["gemini-3.5-flash-lite"] = [ok(first, "gemini-3.5-flash-lite")]
    it = reader(fake)
    res = it.assess(MARKETS, USER)
    assert fake.models() == ["gemini-3.5-flash-lite"]  # 0.65 passes the bot's 0.60 bar but not the 0.70 re-read bar
    assert res["model"] == "gemini-3.5-flash-lite"
    calls = res["batch"].relevant[0].calls  # the 0.65 call is dropped; the 0.50 call stays (the bot skips it anyway)
    assert [(c.market, c.confidence) for c in calls] == [("SP500", 0.5)]
    d = res["detail"]
    assert d["flagged_ids"] == [] and d["first_reading"]["assessments"] == first["relevant"]  # what the screen said is kept
    assert d["held_back"] == [{"id": 1, "market": "BTC", "direction": "short", "confidence": 0.65, "why": "screen confidence below 0.70"}]
    assert it.u["held_back"] == {"screen confidence below 0.70": 1}
    assert it.summary().endswith("; screen calls not re-read: 1 screen confidence below 0.70")
    # a reading with nothing held back or dropped saves no first reading
    fake.script["gemini-3.5-flash-lite"] = [ok({"relevant": [{"id": 1, "reason": "x", "calls": [call(conf=0.5)]}]}, "gemini-3.5-flash-lite")]
    res = it.assess(MARKETS, USER)
    assert res["detail"]["first_reading"] is None and res["detail"]["held_back"] == [] and res["batch"].relevant[0].calls[0].confidence == 0.5


def test_no_reread_for_a_market_already_held_that_way(fake):
    it = reader(fake)
    it.bind({"positions": {"BTC": {"side": -1}}})  # the bot holds a BTC short
    fake.script["gemini-3.5-flash-lite"] = [ok({"relevant": [{"id": 1, "reason": "hack", "calls": [call(conf=0.8)]}]}, "gemini-3.5-flash-lite")]
    res = it.assess(MARKETS, USER)
    assert fake.models() == ["gemini-3.5-flash-lite"]  # could not trade: the bot would skip it as already held
    assert res["batch"].relevant[0].calls[0].confidence == 0.8  # kept in the record (the first bot's news check reads it)
    assert res["detail"]["held_back"][0]["why"] == "already holding this direction"
    # the opposite direction could close the position: that is re-read
    fake.script["gemini-3.5-flash-lite"] = [ok({"relevant": [{"id": 1, "reason": "x", "calls": [call(direction="long", conf=0.8)]}]},
                                               "gemini-3.5-flash-lite")]
    fake.script["gemini-4-hydrogen"] = [ok({"relevant": []}, "gemini-4-hydrogen")]
    res = it.assess(MARKETS, USER)
    assert fake.models()[-1] == "gemini-4-hydrogen" and res["detail"]["flagged_ids"] == [1]
    # trade.xyz markets named without their prefix count as the listed market
    it.bind({"positions": {"xyz:SP500": {"side": 1}}})
    fake.script["gemini-3.5-flash-lite"] = [ok({"relevant": [{"id": 1, "reason": "x", "calls": [call(market="SP500", direction="long", conf=0.9)]}]},
                                               "gemini-3.5-flash-lite")]
    res = it.assess(MARKETS, USER)
    assert fake.models()[-1] == "gemini-3.5-flash-lite" and res["detail"]["held_back"][0]["market"] == "xyz:SP500"


def test_a_story_turned_down_is_not_reread_again_for_a_while(fake, monkeypatch):
    now = [datetime(2026, 12, 13, 15, 0, tzinfo=UTC)]
    monkeypatch.setattr(gm, "utcnow", lambda: now[0])
    it = reader(fake)

    def screen(conf):
        fake.script["gemini-3.5-flash-lite"] = [ok({"relevant": [{"id": 1, "reason": "tanker", "calls": [call(conf=conf)]}]},
                                                   "gemini-3.5-flash-lite")]

    screen(0.72)
    fake.script["gemini-4-hydrogen"] = [ok({"relevant": [{"id": 1, "reason": "old news", "calls": []}]}, "gemini-4-hydrogen")]
    it.assess(MARKETS, USER)
    assert fake.models() == ["gemini-3.5-flash-lite", "gemini-4-hydrogen"]
    assert it.u["turned_down"] == {"BTC|short": {"t": now[0].isoformat(), "conf": 0.72}}
    now[0] += timedelta(hours=1)  # another copy of the story, no more confident: not re-read, not traded
    screen(0.72)
    res = it.assess(MARKETS, USER)
    assert fake.models()[-1] == "gemini-3.5-flash-lite" and res["batch"].relevant[0].calls == []
    assert res["detail"]["held_back"][0]["why"] == "turned down by a re-read in the last 3 h"
    screen(0.8)  # the screen is now more confident: re-read, and this time the stronger model backs the call
    fake.script["gemini-4-hydrogen"] = [ok({"relevant": [{"id": 1, "reason": "new detail", "calls": [call(conf=0.7)]}]}, "gemini-4-hydrogen")]
    res = it.assess(MARKETS, USER)
    assert fake.models()[-1] == "gemini-4-hydrogen" and res["batch"].relevant[0].calls[0].confidence == 0.7
    assert it.u["turned_down"] == {}
    # turned down again; after 3 hours the same call is worth a re-read again
    screen(0.72)
    fake.script["gemini-4-hydrogen"] = [ok({"relevant": []}, "gemini-4-hydrogen")]
    it.assess(MARKETS, USER)
    now[0] += timedelta(hours=3, minutes=1)
    screen(0.72)
    fake.script["gemini-4-hydrogen"] = [ok({"relevant": []}, "gemini-4-hydrogen")]
    it.assess(MARKETS, USER)
    assert fake.models().count("gemini-4-hydrogen") == 4


def test_project_wide_refusal_stops_at_once(fake):
    fake.default["gemini-3.5-flash-lite"] = (403, {"error": {"code": 403, "status": "PERMISSION_DENIED", "message": "API not enabled",
                                                             "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo",
                                                                          "reason": "SERVICE_DISABLED"}]}})
    it = reader(fake)
    with pytest.raises(GeminiError, match="SERVICE_DISABLED"):
        it.assess(MARKETS, USER)
    assert len(fake.requests) == 1


def test_bad_key_pauses_reading(fake):
    fake.default["gemini-3.5-flash-lite"] = (400, {"error": {"code": 400, "status": "INVALID_ARGUMENT", "message": "API key not valid.",
                                                             "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo",
                                                                          "reason": "API_KEY_INVALID"}]}})
    it = reader(fake)
    with pytest.raises(GeminiError, match="not a valid key"):
        it.assess(MARKETS, USER)
    now = datetime.now(UTC)
    wk = weekend_for(T0, CONFIG["window"])
    wk = wk.__class__(wk.key, now - timedelta(hours=1), now + timedelta(hours=20), now + timedelta(hours=20), now + timedelta(hours=40))
    assert it.min_gap_s(now, wk) > 25 * 60 and "not a valid key" in it.u["last_error"]
    assert len(fake.requests) == 1  # no other model is tried with a bad key


def test_pacing_spreads_the_daily_allowance():
    cfg = copy.deepcopy(CONFIG)
    it = GeminiInterpreter(cfg, key="k")
    it.bind({})
    wk = weekend_for(T0, CONFIG["window"])                   # entry closes Sun 23:00 UTC = 15:00 Pacific
    sat_noon_pt = datetime(2026, 12, 12, 20, 0, tzinfo=UTC)  # 12 h to midnight Pacific, 900 screen requests left
    assert it.min_gap_s(sat_noon_pt, wk) == 60               # 48 s, but at most one call a minute
    it.u["used"] = {"gemini-3.5-flash-lite": 445}
    it.u["spent"] = {"gemini-3.1-flash-lite": "daily limit reached"}
    assert it.min_gap_s(sat_noon_pt, wk) == 900              # 5 left for 12 h: at least one every 15 minutes
    it.u["used"] = {"gemini-3.5-flash-lite": 330}             # 120 left for 12 h
    assert it.min_gap_s(sat_noon_pt, wk) == 360
    sun_2pm_pt = datetime(2026, 12, 13, 22, 0, tzinfo=UTC)   # a new Pacific day: counts reset; window closes in 1 h
    assert it.min_gap_s(sun_2pm_pt, wk) == 60 and it.u["used"] == {}


@pytest.mark.parametrize("days_later", [0, 3])  # the bot's clock is T0; the wall clock may be days later
def test_trader_reads_with_gemini(fake, tmp_path, monkeypatch, days_later):
    monkeypatch.setattr(gm, "utcnow", lambda: T0 + timedelta(days=days_later, minutes=1))
    fake.script["gemini-3.5-flash-lite"] = [ok({"relevant": [{"id": 1, "reason": "exchange hack", "calls": [call(conf=0.7)]}]},
                                               "gemini-3.5-flash-lite")]
    fake.script["gemini-4-hydrogen"] = [ok({"relevant": [{"id": 1, "reason": "exchange hack confirmed", "calls": [call(conf=0.75)]}]},
                                           "gemini-4-hydrogen")]
    cfg = copy.deepcopy(CONFIG)
    cfg["state_dir"] = str(tmp_path / "state")
    it = GeminiInterpreter(cfg, key="gkey", base_url=fake.url)
    bot = Trader(cfg, it, hl=FakeHL({"BTC": 90_000.0, "xyz:SP500": 6_000.0}), sources=[], log_print=False)
    wk = weekend_for(T0, CONFIG["window"])
    bot.start_weekend(T0, wk)
    bot.s["pending"] = [headline("Hackers drain $400 million in bitcoin from a major exchange"), headline("Local team wins")]
    bot.decide(T0, wk, bot.mids())
    assert bot.s["positions"]["BTC"]["side"] == -1 and not bot.s["pending"]
    rec = json.loads(open(bot.path("decisions.jsonl")).read().splitlines()[-1])
    assert rec["model"] == "gemini-4-hydrogen (re-read after gemini-3.5-flash-lite)" and rec["cost_usd"] == 0
    assert rec["detail"]["first_reading"]["model"] == "gemini-3.5-flash-lite" and rec["actions"][0]["action"] == "open"
    assert bot.s["last_calls"][-1]["by"].startswith("gemini-4-hydrogen")
    assert bot.s["gemini"]["used"] == {"gemini-3.5-flash-lite": 1, "gemini-4-hydrogen": 1}  # kept in the bot's state
    assert "gemini-4-hydrogen (re-read after gemini-3.5-flash-lite) read 2 headlines: 1 relevant, 1 calls, 1 opened" in open(bot.path("events.log")).read()
    # another copy of the story: the bot already holds BTC short, so no re-read is spent on it
    fake.script["gemini-3.5-flash-lite"] = [ok({"relevant": [{"id": 1, "reason": "hack follow-up", "calls": [call(conf=0.8)]}]},
                                               "gemini-3.5-flash-lite")]
    bot.s["pending"], bot.s["last_llm"] = [headline("Exchange confirms $400 million bitcoin theft")], 0
    bot.decide(T0, wk, bot.mids())
    rec = json.loads(open(bot.path("decisions.jsonl")).read().splitlines()[-1])
    assert fake.models() == ["gemini-3.5-flash-lite", "gemini-4-hydrogen", "gemini-3.5-flash-lite"]
    assert rec["actions"][0]["why"] == "already holding this direction" and rec["detail"]["held_back"][0]["market"] == "BTC"
    bot.tick(T0 + timedelta(seconds=5))  # too soon for another reading; writes the status page
    assert bot.s["reader"] == "gemini"
    status = open(bot.path("STATUS.md")).read()
    assert "Google Gemini on its free tier" in status and "gemini-3.5-flash-lite 2/450" in status and "| gemini-4-hydrogen (re-read) |" in status
    assert "screen calls not re-read: 1 already holding this direction" in status


def test_reader_choice_and_switch(tmp_path, monkeypatch):
    from headline_bot import run
    monkeypatch.setitem(run.CONFIG, "state_dir", str(tmp_path))
    monkeypatch.delenv("HEADLINE_INTERPRETER", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    assert run.reader_choice() == "session" and run.effective_reader() == "session"
    assert run.set_reader("gemini") == 1 and not (tmp_path / "reader.txt").exists()  # no key: not switched
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setattr(run, "gemini_ping", lambda: (False, "Gemini test failed: 403"))
    assert run.set_reader("gemini") == 1 and not (tmp_path / "reader.txt").exists()  # key doesn't work: not switched
    monkeypatch.setattr(run, "gemini_ping", lambda: (True, "Gemini works"))
    assert run.set_reader("gemini") == 0 and (tmp_path / "reader.txt").read_text().strip() == "gemini"
    assert run.effective_reader() == "gemini" and isinstance(run.interpreter(), GeminiInterpreter)
    monkeypatch.delenv("GEMINI_API_KEY")
    assert run.reader_choice() == "gemini" and run.effective_reader() == "session"  # key removed: back to the Claude session
    monkeypatch.setenv("HEADLINE_INTERPRETER", "api")                              # the repository variable wins
    assert run.reader_choice() == "api"
    monkeypatch.delenv("HEADLINE_INTERPRETER")
    assert run.set_reader("session") == 0 and run.reader_choice() == "session"
    assert run.set_reader("nonsense") == 2


def test_hourly_claude_session_stands_down_when_gemini_reads(monkeypatch, tmp_path, capsys):
    from headline_bot import session
    monkeypatch.setattr(session, "WORK", str(tmp_path / "work"))
    monkeypatch.setattr(session, "PROMPT_FILE", str(tmp_path / "work" / "prompt.txt"))
    monkeypatch.setattr(session, "in_window", lambda now: True)
    monkeypatch.setattr(session, "fetch_state", lambda: {"reader": "gemini", "pending": [headline("x")], "weekend": {}})
    monkeypatch.setattr(session, "dispatch", lambda *a: pytest.fail("must not start a bot run"))
    session.cmd_collect()
    session.cmd_pull()
    out = capsys.readouterr().out
    assert out.count("Nothing to read: stop here.") == 2 and not (tmp_path / "work" / "prompt.txt").exists()
