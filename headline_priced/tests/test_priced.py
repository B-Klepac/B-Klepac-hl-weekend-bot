"""Offline tests of the price-aware headline bot: no network, no key. Run with `python -m pytest headline_priced/tests -q`."""
from __future__ import annotations
import copy, json
from datetime import datetime, timedelta, timezone

import pytest

from headline_bot.clock import weekend_for
from headline_bot.config import CONFIG as ORIGINAL
from headline_bot.tests.test_gemini import FakeGemini, ok, quota_429
from headline_priced.checker import FakeChecker, PriceChecker, decide, in_call_terms, parse_checks, shut_market_gate
from headline_priced.config import CONFIG
from headline_priced.context import Series, oriented, price_context
from headline_priced.prompt import user_text
from headline_priced.readings import calls_of, read_new
from headline_priced.trader import PricedTrader

UTC = timezone.utc
T0 = datetime(2026, 12, 12, 15, 0, tzinfo=UTC)  # Saturday 10:00 New York
WK = weekend_for(T0, CONFIG["window"])
H, M5 = 3_600_000, 300_000


def ms(t):
    return int(t.timestamp() * 1000)


class PathHL:
    """Hyperliquid stand-in: each market follows price(t) (a function of epoch ms); candles, mids and deep books from it."""

    def __init__(self, paths: dict, now: datetime):
        self.paths, self.now = paths, now

    def px(self, coin, t_ms):
        return self.paths[coin](t_ms)

    def mids(self, dex=""):
        return {k: self.px(k, ms(self.now)) for k in self.paths if (k.startswith(dex + ":") if dex else ":" not in k)}

    def asset_ctxs(self, dex=""):
        return [{"name": k, "adv_usd": 50e6, "mid": v} for k, v in self.mids(dex).items()]

    def book(self, coin):
        m = self.px(coin, ms(self.now))
        return [(m * (1 - 1e-4 * (i + 1)), 1e6 / m) for i in range(5)], [(m * (1 + 1e-4 * (i + 1)), 1e6 / m) for i in range(5)]

    def candles(self, coin, interval, start_ms, end_ms=None):
        w = {"5m": M5, "1h": H}[interval]
        end_ms = min(end_ms or ms(self.now), ms(self.now))
        out, t = [], start_ms // w * w
        while t <= end_ms:
            o, c = self.px(coin, t), self.px(coin, min(t + w, ms(self.now)))
            out.append({"t": t, "o": o, "h": max(o, c), "l": min(o, c), "c": c, "v": 1.0})
            t += w
        return out


def flat(p):
    return lambda t: p


def oil_path(t):
    """Brent fell 20% over the 20 days to the weekend, then sat still: the war is in the price and the market looks past it."""
    days = (ms(T0) - t) / 86_400_000
    return 90.0 if days < 2 else 90.0 * (1 + 0.01 * min(days - 2, 20))


def reading(t, title, calls, model="gemini-4-hydrogen (re-read after gemini-3.5-flash-lite)", actions=None):
    h = {"uid": title[:16], "source": "Test", "title": title, "published": (t - timedelta(minutes=3)).isoformat(), "seen": t.isoformat()}
    return {"t": t.isoformat(), "model": model, "headlines": [h], "assessments": [{"id": 1, "reason": "test reason", "calls": calls}],
            "actions": actions if actions is not None else [{"market": c["market"], "action": "skip", "why": "test"} for c in calls]}


def call(market="xyz:BRENTOIL", direction="long", move=3.0, conf=0.65, hours=48):
    return {"market": market, "direction": direction, "expected_move_pct": move, "confidence": conf, "horizon_hours": hours}


def make(tmp_path, paths, checker, now=T0):
    cfg = copy.deepcopy(CONFIG)
    cfg["state_dir"] = str(tmp_path / "state")
    cfg["source"] = cfg["source"] | {"decisions": str(tmp_path / "src.jsonl"), "state": str(tmp_path / "src_state.json")}
    hl = PathHL(paths, now)
    return PricedTrader(cfg, checker, hl=hl, log_print=False), hl, cfg


def append(cfg, rec):
    with open(cfg["source"]["decisions"], "a") as f:
        f.write(json.dumps(rec) + "\n")


# ---- the original is untouched -------------------------------------------------------------------------------
def test_original_config_untouched():
    assert ORIGINAL["state_dir"] == "headline_bot/state" and "price_check" not in ORIGINAL
    assert CONFIG["trading"] == ORIGINAL["trading"] and CONFIG["window"] == ORIGINAL["window"]


# ---- readings ------------------------------------------------------------------------------------------------
def test_calls_follow_headline_order_and_actions():
    heads = [{"uid": f"u{i}", "title": f"h{i}", "source": "s", "published": T0.isoformat(), "seen": T0.isoformat()} for i in range(1, 4)]
    rec = {"t": T0.isoformat(), "model": "m", "headlines": heads,
           "assessments": [{"id": 3, "reason": "r3", "calls": [call("BTC", "short")]}, {"id": 1, "reason": "r1", "calls": [call(), call("xyz:CL")]}],
           "actions": [{"market": "xyz:BRENTOIL", "action": "open"}, {"market": "xyz:CL", "action": "skip", "why": "already holding"},
                       {"market": "BTC", "action": "skip", "why": "confidence"}]}
    cs = calls_of(rec)
    assert [(c["market"], c["headline"]["title"], c["orig_action"]) for c in cs] == [
        ("xyz:BRENTOIL", "h1", "open"), ("xyz:CL", "h1", "skip"), ("BTC", "h3", "skip")]
    assert cs[1]["orig_why"] == "already holding"
    session = {"t": T0.isoformat(), "model": "Claude session", "headlines": heads[:2],
               "assessments": [{"uid": "u2", "reason": "r", "calls": [call("ETH", "short")]}], "actions": [{"market": "ETH", "action": "skip"}]}
    assert [(c["market"], c["headline"]["uid"]) for c in calls_of(session)] == [("ETH", "u2")]


def test_read_new_takes_complete_lines_after_the_bookmark(tmp_path):
    p = tmp_path / "d.jsonl"
    r1, r2 = reading(T0, "a", [call()]), reading(T0 + timedelta(minutes=5), "b", [call()])
    p.write_text(json.dumps(r1) + "\n" + json.dumps(r2)[:40])
    recs, off = read_new(str(p), 0, None)
    assert [r["t"] for r in recs] == [r1["t"]]
    p.write_text(json.dumps(r1) + "\n" + json.dumps(r2) + "\n")
    recs, off2 = read_new(str(p), off, r1["t"])
    assert [r["t"] for r in recs] == [r2["t"]] and off2 > off
    assert read_new(str(p), off2, r2["t"])[0] == []
    p.write_text(json.dumps(r2) + "\n")  # file replaced by a shorter one: start over, the time filter still holds
    assert read_new(str(p), off2, r1["t"])[0][0]["t"] == r2["t"]


# ---- price context -------------------------------------------------------------------------------------------
def test_series_prices_and_no_lookahead():
    bars = [{"t": 0, "o": 100, "h": 105, "l": 99, "c": 104}, {"t": H, "o": 104, "h": 110, "l": 103, "c": 109}]
    s = Series([(bars, H)])
    assert s.px_at(30 * 60_000) == 100 and s.px_at(H + 1) == 104
    assert s.px_at(3 * H) == 109                                  # gap after the last bar: its close
    assert s.px_at(-1) is None and s.px_at(H + 30 * H) is None    # before any bar / a day stale
    cut = Series([(bars, H)], until_ms=H + 10 * 60_000)           # at 1:10 only the open of the 1:00 bar is known
    assert cut.hourly(0, 2 * H)[-1] == {"t": H, "o": 104, "h": 104, "l": 104, "c": 104, "v": 0.0}
    vol = [b | {"v": 2.0} for b in bars]
    assert Series([(vol, H)]).traded_usd(0, 2 * H) == pytest.approx(2 * 104 + 2 * 109)
    assert Series([(vol, H)], until_ms=H + 1).traded_usd(0, 2 * H) == pytest.approx(2 * 104)  # nothing from the open bar
    fine = [{"t": H + 5 * 60_000 * k, "o": 104 + k, "h": 104 + k, "l": 104 + k, "c": 105 + k} for k in range(6)]
    assert Series([(fine, 300_000), (bars, H)]).px_at(H + 21 * 60_000) == 108   # the finer, fresher bar wins


def test_price_context_numbers():
    hl = PathHL({"xyz:BRENTOIL": oil_path}, T0)
    t_ref = T0 - timedelta(minutes=10)
    s = Series([(hl.candles("xyz:BRENTOIL", "5m", ms(T0 - timedelta(days=3)), ms(T0)), M5),
                (hl.candles("xyz:BRENTOIL", "1h", ms(T0 - timedelta(days=21)), ms(T0)), H)])
    c = price_context(s, t_ref, T0, WK.open)
    assert c["now"] == pytest.approx(90.0) and c["since_headline"] == pytest.approx(0.0)
    assert c["change_20d"] == pytest.approx((90 / (90 * 1.18) - 1) * 100, abs=0.2)
    assert c["range_pos"] == pytest.approx(0.0, abs=0.01)
    o = oriented(c, -1)
    assert o["change_20d"] > 15  # for a short call the 20-day fall is a move in its direction
    txt = user_text(T0, WK, [{"id": 1, "market": "xyz:BRENTOIL", "desc": "Brent crude oil", "cls": "commodity", "direction": "long",
                              "expected_move_pct": 3.0, "confidence": 0.65, "horizon_hours": 48, "reason": "tanker hit",
                              "headline": {"title": "Tanker hit in Hormuz", "source": "Test", "published": t_ref.isoformat()},
                              "ctx": c, "related": [], "earlier": [{"t": (T0 - timedelta(hours=5)).isoformat(), "direction": "long",
                                                                    "title": "Earlier tanker hit", "price": 90.9}]}], {})
    assert "Call 1: xyz:BRENTOIL LONG" in txt and "20 days: -15.3%" in txt and "expects the price to rise 3.0%" in txt
    assert "Earlier tanker hit" in txt and "price since then -1.0%" in txt
    assert "of an average day before the weekend" in txt


# ---- the check's answer --------------------------------------------------------------------------------------
def test_parse_checks_tolerates_wrapping_and_bad_entries():
    text = ('Thinking... {"draft": 1}\n```json\n{"checks": [{"id": 1, "reason": "r", "verdict": "Priced In", "price_direction": "flat", '
            '"move_pct": 0.3, "confidence": 0.4}, {"id": 2, "verdict": "maybe", "price_direction": "up", "move_pct": 1, "confidence": 0.5}, '
            '{"id": 4, "verdict": "not_priced", "price_direction": "sideways", "move_pct": 1, "confidence": 0.5}, '
            '{"id": "3", "verdict": "not_priced", "price_direction": "Down", "move_pct": "-2.5", "confidence": 0.7, "reason": "fresh"}]}\n```')
    got, bad = parse_checks(text)
    assert set(got) == {1, 3} and bad == 2 and got[1]["verdict"] == "priced_in" and got[1]["move_pct"] == 0.0
    assert got[3]["price_direction"] == "down" and got[3]["move_pct"] == 2.5
    assert parse_checks("no json here") == (None, 0)


def test_answers_are_turned_into_the_calls_direction():
    # the model says where the price goes; the code turns that into the move left for the call (Gemma mixed up signs
    # when asked for a move "in the call's direction")
    down = {"verdict": "not_priced", "price_direction": "down", "move_pct": 2.0, "confidence": 0.7, "reason": ""}
    assert in_call_terms(down, "short")["remaining_move_pct"] == 2.0
    assert in_call_terms(down, "long")["remaining_move_pct"] == -2.0
    assert in_call_terms(down | {"price_direction": "flat", "move_pct": 0.0}, "long")["remaining_move_pct"] == 0.0
    pc = CONFIG["price_check"]
    assert decide(in_call_terms(down, "short"), pc, 1.0) == ("follow", "not_priced")
    assert decide(in_call_terms(down, "long"), pc, 1.0) == ("skip", "not_priced, but expects 2.0% against the call")
    over = {"verdict": "overshot", "price_direction": "up", "move_pct": 2.0, "confidence": 0.65, "reason": ""}
    assert decide(in_call_terms(over, "short"), pc | {"fade_overshoot": True}, 1.0) == ("fade", "overshot")
    assert decide(in_call_terms(over, "long"), pc | {"fade_overshoot": True}, 1.0)[0] == "skip"


def test_decide():
    pc = CONFIG["price_check"]
    assert decide({"verdict": "not_priced", "remaining_move_pct": 2.0, "confidence": 0.65}, pc, 1.0) == ("follow", "not_priced")
    assert decide({"verdict": "partly_priced", "remaining_move_pct": 0.6, "confidence": 0.7}, pc, 1.0)[0] == "skip"
    assert decide({"verdict": "partly_priced", "remaining_move_pct": 2.0, "confidence": 0.55}, pc, 1.0)[0] == "skip"
    assert decide({"verdict": "priced_in", "remaining_move_pct": 2.0, "confidence": 0.9}, pc, 1.0) == ("skip", "priced in")
    over = {"verdict": "overshot", "remaining_move_pct": -2.0, "confidence": 0.65}
    assert decide(over, pc, 1.0)[0] == "skip"
    assert decide(over, pc | {"fade_overshoot": True}, 1.0) == ("fade", "overshot")


ANSWER = {"checks": [{"id": 1, "reason": "r", "verdict": "partly_priced", "price_direction": "up", "move_pct": 1.5, "confidence": 0.62}]}


def checker(fake, **pc):
    cfg = copy.deepcopy(CONFIG)
    cfg["price_check"].update(pc)
    return PriceChecker(cfg, key="test-key", base_url=fake.url, sleep=lambda s: None)


def test_shut_markets_need_a_real_move_before_the_check_decides():
    pc = CONFIG["price_check"]
    it = lambda cls="commodity", d="long", since=0.0, weekend=0.0: {
        "cls": cls, "direction": d, "confidence": 0.65, "expected_move_pct": 3.0, "ctx": {"since_headline": since, "weekend": weekend}}
    # flat oil (12-14 Dec): no check, traded on the first reading's numbers
    action, why, chk = shut_market_gate(it(), pc)
    assert action == "follow" and chk["verdict"] == "no_move_yet" and chk["remaining_move_pct"] == 3.0 and chk["confidence"] == 0.65
    assert in_call_terms(chk, "long")["remaining_move_pct"] == 3.0 and "traded like the original bot" in why
    # part of the move has happened since the headline: the rest is traded; a short works the same way with the signs flipped
    assert shut_market_gate(it(since=1.0), pc)[2]["remaining_move_pct"] == 2.0
    _, _, chk = shut_market_gate(it(d="short", since=-1.0), pc)
    assert chk["remaining_move_pct"] == 2.0 and chk["price_direction"] == "down"
    assert in_call_terms(chk, "short")["remaining_move_pct"] == 2.0
    # half the expected move since the headline, or over the weekend: the check decides
    assert shut_market_gate(it(since=1.5), pc) is None
    assert shut_market_gate(it(weekend=1.6), pc) is None
    assert shut_market_gate(it(d="short", weekend=-2.0), pc) is None
    # half the move the other way since the headline: skipped, as the original bot does
    action, why, _ = shut_market_gate(it(since=-1.5), pc)
    assert action == "skip" and "other way" in why
    # a weekend move against the call is no reason to skip it
    assert shut_market_gate(it(weekend=-3.0), pc)[0] == "follow"
    # crypto trades normally all weekend: the check always decides; and the rule can be switched off
    assert shut_market_gate(it(cls="crypto"), pc) is None
    assert shut_market_gate(it(), pc | {"shut_markets_need_move": False}) is None


def test_checker_drops_schema_on_server_error_and_falls_back_on_daily_limit():
    fake = FakeGemini()
    try:
        fake.script["gemma-4-31b-it"] = [(500, {"error": {"code": 500, "status": "INTERNAL", "message": "Internal error"}}),
                                         quota_429("GenerateRequestsPerDayPerProjectPerModel-FreeTier")]
        fake.script["gemma-4-26b-a4b-it"] = [ok(ANSWER, "gemma-4-26b-a4b-it")]
        ck = checker(fake)
        ck.bind({})
        res = ck.check("Call 1: xyz:BRENTOIL LONG")
        assert res["model"] == "gemma-4-26b-a4b-it" and res["checks"][1]["verdict"] == "partly_priced"
        first, second = fake.requests[0]["body"], fake.requests[1]["body"]
        assert "responseJsonSchema" in first["generationConfig"] and "responseJsonSchema" not in second["generationConfig"]
        assert '"checks"' in second["systemInstruction"]["parts"][0]["text"]           # shape spelled out without a schema
        assert fake.requests[0]["headers"].get("x-goog-api-key") == "test-key" and "key=" not in fake.requests[0]["path"]
        assert ck.left("gemma-4-31b-it") == 0 and "daily limit" in ck.summary()
    finally:
        fake.srv.shutdown()


def test_checker_moves_instructions_into_the_message_when_refused():
    fake = FakeGemini()
    try:
        fake.script["gemma-4-31b-it"] = [(400, {"error": {"code": 400, "status": "INVALID_ARGUMENT",
                                                          "message": "Developer instruction is not enabled for models/gemma-4-31b-it"}}),
                                         ok(ANSWER, "gemma-4-31b-it")]
        ck = checker(fake)
        ck.bind({})
        assert ck.check("Call 1: xyz:CL LONG")["checks"][1]["move_pct"] == 1.5
        b = fake.requests[1]["body"]
        assert "systemInstruction" not in b and b["contents"][0]["parts"][0]["text"].startswith("You are the second analyst")
    finally:
        fake.srv.shutdown()


BUSY = (503, {"error": {"code": 503, "status": "UNAVAILABLE",
                        "message": "This model is currently experiencing high demand. Spikes in demand are usually temporary."}})


def test_checker_waits_for_a_busy_model_then_tries_the_next():
    fake = FakeGemini()
    try:
        fake.script["gemma-4-31b-it"] = [BUSY, ok(ANSWER, "gemma-4-31b-it"), BUSY, BUSY, BUSY]
        fake.script["gemma-4-26b-a4b-it"] = [ok(ANSWER, "gemma-4-26b-a4b-it")]
        waits = []
        cfg = copy.deepcopy(CONFIG)
        ck = PriceChecker(cfg, key="test-key", base_url=fake.url, sleep=waits.append)
        ck.bind({})
        res = ck.check("Call 1: xyz:BRENTOIL LONG")                  # busy once: same model again after a wait
        assert res["model"] == "gemma-4-31b-it" and waits == [15]
        assert all("responseJsonSchema" in r["body"]["generationConfig"] for r in fake.requests)  # busy is not a schema problem
        res = ck.check("Call 1: xyz:BRENTOIL LONG")                  # busy three times: next model
        assert res["model"] == "gemma-4-26b-a4b-it" and waits == [15, 15, 45]
        assert fake.models() == ["gemma-4-31b-it"] * 5 + ["gemma-4-26b-a4b-it"]
    finally:
        fake.srv.shutdown()


# ---- the bot -------------------------------------------------------------------------------------------------
def oil_rallied(t):
    """Brent 2.3% up since Friday 16:00 New York: the weekend book has moved, so there is a price to judge the news by."""
    return 88.0 if t < ms(WK.open) + 6 * H else 90.0


def test_priced_in_call_is_skipped_and_fresh_one_traded(tmp_path):
    fc = FakeChecker({"xyz:BRENTOIL": {"verdict": "priced_in", "price_direction": "up", "move_pct": 0.2, "confidence": 0.4,
                                       "reason": "rally already took it in"},
                      "ETH": {"verdict": "not_priced", "price_direction": "up", "move_pct": 2.0, "confidence": 0.65, "reason": "fresh"}})
    bot, hl, cfg = make(tmp_path, {"xyz:BRENTOIL": oil_rallied, "xyz:CL": oil_rallied, "BTC": flat(90_000.0), "ETH": flat(3000.0),
                                   "xyz:SP500": flat(6000.0), "xyz:XYZ100": flat(25_000.0), "xyz:NVDA": flat(180.0)}, fc)
    append(cfg, reading(T0 - timedelta(hours=2), "old news", [call()]))  # before this bot's first look: stale, ignored
    append(cfg, reading(T0, "Tanker hit near Hormuz", [call()]))
    append(cfg, reading(T0, "Ether ETF inflows jump", [call("ETH", "long", 3.0, 0.6, 12)]))
    append(cfg, reading(T0, "Nvidia guidance cut", [call("xyz:NVDA", "short", 3.0, 0.6)]))
    bot.tick(T0)
    assert "xyz:BRENTOIL" not in bot.s["positions"]
    p = bot.s["positions"]["ETH"]
    assert p["side"] == 1 and p["kind"] == "follow" and p["expected_move_pct"] == 2.0 and p["confidence"] == 0.65
    # NVDA has not moved and its home market is shut: traded like the original bot, on the first reading's numbers, unchecked
    p = bot.s["positions"]["xyz:NVDA"]
    assert p["side"] == -1 and p["kind"] == "follow" and p["verdict"] == "no_move_yet"
    assert p["expected_move_pct"] == 3.0 and p["confidence"] == 0.6
    assert p["exit_by"] == WK.stock_exit.isoformat() and p["stop"] == pytest.approx(p["entry"] * 1.03)
    acts = {c["market"]: c for c in bot.s["checks"]}
    assert acts["xyz:BRENTOIL"]["verdict"] == "priced_in" and acts["xyz:BRENTOIL"]["action"] == "skip"
    assert acts["xyz:NVDA"]["checked_by"] == "rule: no real move yet" and "traded like the original bot" in acts["xyz:NVDA"]["why"]
    assert len(fc.texts) == 1
    text = fc.texts[0]
    assert "Call 1: xyz:BRENTOIL LONG" in text and "Call 2: ETH LONG" in text and "Related: xyz:CL" in text
    assert "NVDA SHORT" not in text
    assert "1 calls in readings older than 30 min" in open(bot.path("events.log")).read()
    assert "old news" not in text
    # the same call again a minute later: already holding, no second check
    append(cfg, reading(T0 + timedelta(minutes=1), "Nvidia guidance cut, more", [call("xyz:NVDA", "short", 3.0, 0.6)]))
    hl.now = T0 + timedelta(minutes=1)
    bot.tick(T0 + timedelta(minutes=1))
    assert len(fc.texts) == 1 and bot.s["checks"][-1]["why"] == "already holding this direction"
    # Monday 10:00 New York: closed on time, trades.csv carries the check's verdict
    hl.now = WK.stock_exit
    bot.tick(WK.stock_exit)
    assert not bot.s["positions"]
    row = open(bot.path("trades.csv")).read().splitlines()
    assert row[0].endswith("kind,verdict,first_reading_confidence,first_reading_move_pct") and ",time," in row[1] and "follow,no_move_yet" in row[1]
    status = open(bot.path("STATUS.md")).read()
    assert "Price-aware headline bot status" in status and "Latest calls looked at" in status
    assert "2 calls price-checked and 1 decided without a check" in status


def test_shut_market_call_that_moved_the_other_way_is_skipped_unchecked(tmp_path):
    fc = FakeChecker()
    dropped = lambda t: 180.0 if t < ms(T0) - 2 * 60_000 else 176.0  # -2.2% just after the headline (T0 - 3 min), against a long
    bot, hl, cfg = make(tmp_path, {"xyz:NVDA": dropped, "xyz:XYZ100": flat(25_000.0), "BTC": flat(90_000.0),
                                   "xyz:SP500": flat(6000.0)}, fc)
    append(cfg, reading(T0, "Nvidia wins huge order", [call("xyz:NVDA", "long", 3.0, 0.7)]))
    bot.tick(T0)
    assert not bot.s["positions"] and not fc.texts
    assert bot.s["checks"][-1]["action"] == "skip" and "the other way since the headline" in bot.s["checks"][-1]["why"]


def test_first_reading_calls_the_headline_bot_did_not_re_read_are_not_traded(tmp_path):
    # since Dec 2026 the headline bot keeps first-reading calls on markets it already holds (no re-read): not confirmed
    fc = FakeChecker()
    bot, hl, cfg = make(tmp_path, {"ETH": flat(3000.0), "BTC": flat(90_000.0), "xyz:SP500": flat(6000.0)}, fc)
    append(cfg, reading(T0, "Ether ETF inflows jump", [call("ETH", "long", 3.0, 0.7, 12)], model="gemini-3.5-flash-lite",
                        actions=[{"market": "ETH", "action": "skip", "why": "already holding this direction"}]))
    bot.tick(T0)
    assert not bot.s["positions"] and not fc.texts and "first reading only" in bot.s["checks"][-1]["why"]


def test_below_bar_calls_are_ignored_and_no_key_means_no_trades(tmp_path):
    bot, hl, cfg = make(tmp_path, {"xyz:BRENTOIL": oil_path, "BTC": flat(90_000.0), "xyz:SP500": flat(6000.0)}, None)
    append(cfg, reading(T0, "weak", [call(conf=0.55)]))
    append(cfg, reading(T0, "strong", [call(conf=0.7)]))
    bot.tick(T0)
    assert not bot.s["positions"]
    assert [c["why"] for c in bot.s["checks"]] == ["no price check (no GEMINI_API_KEY)"]


def test_overshoot_is_faded_only_when_switched_on(tmp_path):
    over = {"xyz:NVDA": {"verdict": "overshot", "price_direction": "up", "move_pct": 2.5, "confidence": 0.66, "reason": "thin book ran too far"}}
    for fade, expect in ((False, None), (True, 1)):
        fell = lambda t: 186.0 if t < ms(WK.open) + 6 * H else 180.0
        bot, hl, cfg = make(tmp_path / str(fade), {"xyz:NVDA": fell, "xyz:XYZ100": flat(25_000.0), "BTC": flat(90_000.0),
                                                   "xyz:SP500": flat(6000.0)}, FakeChecker(over))
        bot.pc["fade_overshoot"] = fade
        append(cfg, reading(T0, "Nvidia hit by probe", [call("xyz:NVDA", "short", 3.0, 0.65)]))
        bot.tick(T0)
        got = bot.s["positions"].get("xyz:NVDA")
        assert (got["side"] if got else None) == expect
        if got:
            assert got["kind"] == "fade"


def test_opposite_call_closes_and_crypto_exit_at_horizon(tmp_path):
    fc = FakeChecker()
    bot, hl, cfg = make(tmp_path, {"BTC": flat(90_000.0), "xyz:SP500": flat(6000.0)}, fc)
    append(cfg, reading(T0, "Exchange hacked", [call("BTC", "short", 2.5, 0.7, 6)]))
    bot.tick(T0)
    p = bot.s["positions"]["BTC"]
    assert datetime.fromisoformat(p["exit_by"]) == T0 + timedelta(hours=6)
    t1 = T0 + timedelta(minutes=30)
    hl.now = t1
    append(cfg, reading(t1, "Hack funds recovered", [call("BTC", "long", 2.0, 0.65, 6)]))
    bot.tick(t1)
    assert "BTC" not in bot.s["positions"] and bot.s["checks"][-1]["why"] == "closed the opposite position"
    assert ",reversed_by_headline," in open(bot.path("trades.csv")).read()


def test_two_calls_on_one_market_in_one_batch_open_one_position(tmp_path):
    # different headlines, opposite calls on the same market, read together: the first one opens, the second can't replace it
    bot, hl, cfg = make(tmp_path, {"xyz:NVDA": flat(180.0), "xyz:XYZ100": flat(25_000.0), "BTC": flat(90_000.0),
                                   "xyz:SP500": flat(6000.0)}, FakeChecker())
    append(cfg, reading(T0, "Nvidia wins huge order", [call("xyz:NVDA", "long", 3.0, 0.7)]))
    append(cfg, reading(T0, "Nvidia hit by export ban", [call("xyz:NVDA", "short", 3.0, 0.7)]))
    bot.tick(T0)
    assert bot.s["positions"]["xyz:NVDA"]["side"] == 1
    assert [c["action"] for c in bot.s["checks"]] == ["follow", "skip"]
    assert bot.s["checks"][-1]["why"] == "a position in this market was opened on another call just before"



class FlakyChecker(FakeChecker):
    """Fails while .down is True, like a free model that is busy for a while."""
    down = True

    def check(self, user_text):
        if self.down:
            self.texts.append(user_text)
            raise RuntimeError("gemma-4-31b-it: busy (503); gemma-4-26b-a4b-it: busy (503)")
        return super().check(user_text)


def test_failed_checks_are_tried_again_while_the_reading_is_fresh(tmp_path):
    fc = FlakyChecker()
    bot, hl, cfg = make(tmp_path, {"SOL": flat(150.0), "BTC": flat(90_000.0), "xyz:SP500": flat(6000.0), "ETH": flat(3000.0)}, fc)
    append(cfg, reading(T0, "Solana network halted", [call("SOL", "short", 3.0, 0.7, 12)]))
    bot.tick(T0)
    assert not bot.s["positions"] and len(bot.s["retry"]) == 1 and "trying again" in bot.s["checks"][-1]["why"]
    for minutes, asked in ((1, 1), (3, 2)):                            # not again after 1 minute; again after 3, still busy
        hl.now = T0 + timedelta(minutes=minutes)
        bot.tick(hl.now)
        assert len(fc.texts) == asked
    fc.down = False
    hl.now = T0 + timedelta(minutes=6)
    bot.tick(hl.now)
    assert bot.s["positions"]["SOL"]["side"] == -1 and not bot.s["retry"]
    # a call whose check keeps failing is dropped once its reading is older than 30 minutes
    fc.down = True
    t1 = T0 + timedelta(minutes=10)
    append(cfg, reading(t1, "Ether ETF approved", [call("ETH", "long", 3.0, 0.7, 12)]))
    hl.now = t1
    bot.tick(t1)
    assert len(bot.s["retry"]) == 1
    hl.now = t1 + timedelta(minutes=31)
    bot.tick(hl.now)
    assert not bot.s["retry"] and "gave up on 1 call" in open(bot.path("events.log")).read()
    assert "1 calls not traded because the price check stayed unavailable" in open(bot.path("STATUS.md")).read()
