"""Offline tests for the oil model backtest: no network, no key."""
from datetime import datetime, timedelta, timezone
import json
import pytest
from oil_model import backtest, gemma, headlines, market, prompts

UTC = timezone.utc


# ---- pacing ---------------------------------------------------------------------------------------------------------
class FakeClock:
    def __init__(self):
        self.t = 0.0

    def __call__(self):
        return self.t

    def sleep(self, s):
        self.t += s


def test_pacer_keeps_tokens_per_minute():
    c = FakeClock()
    pc = gemma.Pacer(rpm=100, tpm=10000, clock=c, sleep=c.sleep)
    for _ in range(5):
        pc.take(4000)   # 2 fit in the first minute, then one more each time a minute has passed since an earlier one
    assert c.t >= 120


def test_pacer_keeps_requests_per_minute_and_holds():
    c = FakeClock()
    pc = gemma.Pacer(rpm=2, tpm=10**9, clock=c, sleep=c.sleep)
    pc.take(1)
    pc.take(1)
    assert c.t == 0
    pc.take(1)
    assert c.t >= 60
    pc.hold(30)
    t0 = c.t
    pc.take(1)
    assert c.t >= t0 + 30


def test_parse_json_tolerates_fences_and_text():
    assert gemma.parse_json('```json\n{"items": [{"i": 1}]}\n```', "items") == {"items": [{"i": 1}]}
    assert gemma.parse_json('Sure. {"x": 1} then {"items": []}', "items") == {"items": []}
    assert gemma.parse_json("no json", "items") is None


# ---- Gemma client against a fake HTTP session -------------------------------------------------------------------------
class Resp:
    def __init__(self, code, body):
        self.status_code, self._b = code, body
        self.text = json.dumps(body)

    def json(self):
        return self._b


def ok(text):
    return Resp(200, {"candidates": [{"content": {"parts": [{"text": text}]}, "finishReason": "STOP"}],
                      "usageMetadata": {"promptTokenCount": 10}, "modelVersion": "gemma-4-31b-it"})


class FakeHTTP:
    def __init__(self, seq):
        self.seq, self.bodies, self.urls = list(seq), [], []

    def post(self, url, json=None, timeout=None, headers=None):
        self.urls.append(url)
        self.bodies.append(json)
        assert "key=" not in url and headers["x-goog-api-key"] == "k"
        return self.seq.pop(0)


def client(seq, models=("gemma-4-31b-it", "gemma-4-26b-a4b-it")):
    c = FakeClock()
    g = gemma.Gemma(list(models), gemma.Pacer(30, 10**9, clock=c, sleep=c.sleep), key="k", sleep=c.sleep)
    g.http = FakeHTTP(seq)
    return g


def test_busy_then_answer():
    g = client([Resp(503, {"error": {"status": "UNAVAILABLE", "message": "high demand"}}), ok('{"items": [{"i": 1}]}')])
    res = g.ask("sys", "user", {"type": "object"}, "items")
    assert res["data"] == {"items": [{"i": 1}]} and len(g.http.urls) == 2


def test_falls_back_to_next_model_when_busy_too_long():
    busy = Resp(503, {"error": {"status": "UNAVAILABLE", "message": "high demand"}})
    g = client([busy] * 4 + [ok('{"items": []}')])
    res = g.ask("sys", "user", None, "items")
    assert "gemma-4-26b-a4b-it" in g.http.urls[-1] and res["data"] == {"items": []}


def test_schema_dropped_after_internal_error():
    g = client([Resp(500, {"error": {"status": "INTERNAL", "message": "Internal error"}}), ok('{"items": []}')])
    g.ask("sys", "user", {"type": "object"}, "items")
    assert "responseJsonSchema" in g.http.bodies[0]["generationConfig"]
    assert "responseJsonSchema" not in g.http.bodies[1]["generationConfig"]


def test_daily_limit_moves_on():
    day = Resp(429, {"error": {"status": "RESOURCE_EXHAUSTED", "message": "quota",
                               "details": [{"violations": [{"quotaId": "GenerateRequestsPerDayPerProjectPerModel-FreeTier"}]}]}})
    g = client([day, ok('{"items": []}')])
    g.ask("sys", "user", None, "items")
    assert "gemma-4-31b-it" in g.spent and "26b" in g.http.urls[1]


def test_run_all_skips_done_and_writes():
    g = client([ok('{"items": [1]}'), ok('{"items": [2]}')], models=("m",))
    reqs = [{"id": i, "system": "s", "user": "u", "key": "items"} for i in ("a", "b", "c")]
    got = []
    c = gemma.run_all(g, reqs, {"b"}, got.append, budget_s=60, workers=1, log=lambda *a, **k: None)
    assert c["ok"] == 2 and sorted(r["id"] for r in got) == ["a", "c"]


# ---- headlines, prompts, market ----------------------------------------------------------------------------------------
def test_oil_filter():
    assert headlines.is_oil("Brent jumps as tanker hit near Hormuz")
    assert headlines.is_oil("House votes on war powers resolution")
    assert not headlines.is_oil("Taylor Swift announces tour dates")
    assert not headlines.is_oil("Soil health matters for farmers")   # whole words only


def test_prompt_builders_number_headlines():
    rows = [{"title": "A", "seen": "2026-12-05T10:15:00+00:00", "kind": "event"}, {"title": "B", "seen": "2026-12-05T11:00:00+00:00", "kind": "claim"}]
    assert "1. A" in prompts.screen_user(rows) and "2. B" in prompts.screen_user(rows)
    su = prompts.sheet_user("now", "price", rows)
    assert "12-05 10:15 E A" in su and "C B" in su
    ju = prompts.judge_user("Sat", "sheet", "price", rows[:1], rows[1:])
    assert "context only" in ju and "1. [12-05 11:00 UTC] B" in ju
    st = prompts.sheet_text({"situation": ["x"], "premium": "high", "premium_why": "y"})
    assert "- x" in st and "high" in st


def bars(start, closes):
    out = []
    for k, c in enumerate(closes):
        t = int((start + timedelta(hours=k)).timestamp() * 1000)
        out.append({"t": t, "o": c - 0.5, "h": c + 1, "l": c - 1, "c": c, "v": 1})
    return out


def test_series_point_in_time():
    t0 = datetime(2026, 12, 1, tzinfo=UTC)
    s = market.Series(bars(t0, [100 + k for k in range(48)]))
    assert s.last_before(t0 + timedelta(hours=1)) == 100        # first bar closed at +1h
    assert s.last_before(t0 + timedelta(minutes=59)) is None
    et, px = s.entry_at(t0 + timedelta(minutes=5))
    assert et == t0 + timedelta(hours=1) and px == 100.5
    txt = market.context(s, t0 + timedelta(hours=30))
    assert "$129.00" in txt and "Before the crisis" in txt


def test_weekend_window_and_monday_exit():
    fri = datetime(2026, 12, 11, 21, 30, tzinfo=UTC)      # Fri 16:30 New York
    assert backtest.in_weekend(fri)
    assert not backtest.in_weekend(datetime(2026, 12, 11, 20, 30, tzinfo=UTC))
    assert backtest.in_weekend(datetime(2026, 12, 13, 22, 0, tzinfo=UTC))    # Sun 17:00 NY
    assert not backtest.in_weekend(datetime(2026, 12, 13, 23, 30, tzinfo=UTC))
    assert backtest.monday_exit(fri) == datetime(2026, 12, 14, 15, 0, tzinfo=UTC)


def test_weekend_guard():
    assert backtest.weekday_minutes_left(datetime(2026, 12, 12, 10, tzinfo=UTC)) == 0       # Saturday
    assert backtest.weekday_minutes_left(datetime(2026, 12, 14, 0, 10, tzinfo=UTC)) == 0    # Monday 00:10 UTC
    assert backtest.weekday_minutes_left(datetime(2026, 12, 18, 18, 0, tzinfo=UTC)) == 60   # Friday 18:00 UTC
    assert backtest.weekday_minutes_left(datetime(2026, 12, 14, 19, 0, tzinfo=UTC)) == 4 * 24 * 60


def test_feature_dropped_by_another_worker_still_retries():
    bad = Resp(400, {"error": {"status": "INVALID_ARGUMENT", "message": "Thinking level is not supported for this model."}})
    g = client([bad, ok('{"items": []}')], models=("m",))
    g.thinking = "LOW"
    g.off["thinking"].add("m")   # another worker dropped it while this request was in flight
    res = g.ask("sys", "user", None, "items")
    assert res.get("data") == {"items": []}


def test_thinking_dropped_after_400():
    bad = Resp(400, {"error": {"status": "INVALID_ARGUMENT", "message": "Thinking level is not supported for this model."}})
    g = client([bad, ok('{"items": []}')], models=("m",))
    g.thinking = "LOW"
    g.ask("sys", "user", None, "items")
    assert "thinkingConfig" in g.http.bodies[0]["generationConfig"]
    assert "thinkingConfig" not in g.http.bodies[1]["generationConfig"]


def test_busy_answers_do_not_use_the_budget():
    c = FakeClock()
    pc = gemma.Pacer(rpm=100, tpm=5000, clock=c, sleep=c.sleep)
    ev = pc.take(4000)
    pc.release(ev)
    pc.take(4000)          # fits again without waiting
    assert c.t == 0


def test_spread_alternates_first_model():
    g = client([ok('{"items": []}') for _ in range(4)], models=("a", "b"))
    reqs = [{"id": str(i), "system": "s", "user": "u", "key": "items"} for i in range(4)]
    gemma.run_all(g, reqs, set(), lambda r: None, budget_s=60, workers=1, log=lambda *a, **k: None, spread=True)
    firsts = [u.split("/models/")[1].split(":")[0] for u in g.http.urls]
    assert sorted(firsts) == ["a", "a", "b", "b"]
    assert g.stats["a"]["ok"] == 2 and g.stats["b"]["ok"] == 2


def test_unlabelled_items_are_asked_again(tmp_path, monkeypatch):
    monkeypatch.setattr(backtest, "BT", str(tmp_path / "bt"))
    monkeypatch.setattr(backtest, "INPUTS", str(tmp_path / "in"))
    monkeypatch.setattr(backtest, "STATE", str(tmp_path))
    (tmp_path / "headlines").mkdir()
    rows = [{"uid": f"u{k}", "seen": f"2026-11-0{1 + k // 3}T0{k % 3}:00:00+00:00", "domain": "x", "title": f"Oil news {k}"} for k in range(6)]
    with open(tmp_path / "headlines" / "2026-11-01.csv", "w") as f:
        f.write("uid,seen,domain,title\n" + "".join(f"{r['uid']},{r['seen']},{r['domain']},{r['title']}\n" for r in rows))
    reqs = [{"id": "a", "uids": ["u0", "u1", "u2"], "user": "x"}, {"id": "b", "uids": ["u3", "u4", "u5"], "user": "y"}]
    backtest.write_inputs("screen", reqs, log=lambda *a: None)
    (tmp_path / "bt" / "answers").mkdir(parents=True)
    with open(tmp_path / "bt" / "answers" / "screen.jsonl", "w") as f:   # u1 skipped, u0 twice; request b unanswered
        f.write(json.dumps({"id": "a", "data": {"items": [{"i": 1, "rel": 1}, {"i": 1, "rel": 1}, {"i": 3, "rel": 0}, {"i": 7, "rel": 1}]}}) + "\n")
    assert backtest.unlabelled("screen") == ["u1"]
    backtest.fill_screen(log=lambda *a: None)
    backtest.fill_screen(log=lambda *a: None)          # idempotent
    after = backtest.read_inputs("screen")
    assert len(after) == 3 and after[-1]["uids"] == ["u1"] and "1. Oil news 1" in after[-1]["user"]


def test_judge_groups_stay_in_blocks_and_split_busy_hours(monkeypatch):
    monkeypatch.setattr(backtest, "JUDGE_BATCH", 4)
    def r(k, ts):
        return {"uid": f"u{k}", "seen": f"2026-11-02T{ts}:00+00:00", "title": f"h{k}"}
    todo = [r(0, "00:15"), r(1, "01:30"), r(2, "02:45"),                     # one 3-hour block
            r(3, "03:00"), r(4, "03:15"), r(5, "04:00"), r(6, "04:30"), r(7, "05:00"),   # 5 > 4: cut before 05:00
            r(8, "06:00"), r(9, "06:00"), r(10, "06:15"), r(11, "06:30"), r(12, "06:45")]  # one hour with 5: split
    g = [[x["uid"] for x in grp] for grp in backtest.judge_groups(todo)]
    assert g == [["u0", "u1", "u2"], ["u3", "u4", "u5", "u6"], ["u7"], ["u8", "u9", "u10", "u11"], ["u12"]]


def test_acting_time_is_after_the_groups_last_headline():
    r = {"seen": "2026-11-02T00:15:00+00:00", "asof": "2026-11-02T02:45:00+00:00"}
    assert backtest.acted(r) == datetime(2026, 11, 2, 2, 50, tzinfo=UTC)
    assert backtest.acted({"seen": "2026-11-02T00:15:00+00:00"}) == datetime(2026, 11, 2, 0, 20, tzinfo=UTC)


def test_pacer_learns_real_token_counts():
    big = Resp(200, {"candidates": [{"content": {"parts": [{"text": '{"items": []}'}]}, "finishReason": "STOP"}],
                     "usageMetadata": {"promptTokenCount": 1000}, "modelVersion": "gemma-4-31b-it"})
    c = FakeClock()
    pc = gemma.Pacer(30, 10**9, clock=c, sleep=c.sleep)
    g = gemma.Gemma(["gemma-4-31b-it"], pc, key="k", sleep=c.sleep)
    g.http = FakeHTTP([big, big])
    g.ask("s" * 200, "u" * 1800, None, "items")         # estimated 550 tokens, counted 1000
    assert pc.events[-1][1] == 1000 and g.ratio > 1.1
    g.ask("s" * 200, "u" * 1800, None, "items")
    assert pc.events[-1][1] == 1000 and "counted/estimated" in g.stats_line()


def test_garbled_sheets_are_asked_again():
    good = {"situation": ["Hormuz open", ""], "routine": [], "expected": ["talks"], "premium": "high", "premium_why": "x",
            "tighter_than_assumed": ["closure"], "looser_than_assumed": ["deal", ", "]}
    assert prompts.sheet_ok(good) and "- , " not in prompts.sheet_text(good) and "- \n" not in prompts.sheet_text(good) + "\n"
    garbled = dict(good, situation=["Hormuz open", ']', 'routine": ['])
    assert not prompts.sheet_ok(garbled)
    assert not prompts.sheet_ok(dict(good, premium="extreme"))
    assert not prompts.sheet_ok(dict(good, looser_than_assumed=["", " , "]))


def test_alternate_hands_busy_requests_to_the_other_model():
    busy = Resp(503, {"error": {"status": "UNAVAILABLE", "message": "high demand"}})
    c = FakeClock()
    g = gemma.Gemma(["gemma-4-31b-it", "gemma-4-26b-a4b-it"], gemma.Pacer(30, 10**9, clock=c, sleep=c.sleep), key="k",
                    sleep=c.sleep, alternate=True, busy_retry_s=(10, 20))
    g.http = FakeHTTP([busy, busy, busy, ok('{"items": []}')])
    res = g.ask("sys", "user", None, "items")
    assert res["data"] == {"items": []}
    assert ["31b" in u for u in g.http.urls] == [True, False, True, False]   # 31b, 26b, pause, 31b, 26b
    assert c.t == 10                                                          # one pause after both were busy
    g.http = FakeHTTP([busy] * 6)
    assert "error" in g.ask("sys", "user", None, "items")                     # 3 rounds of both models, then give up


def test_busy_requests_count_against_the_allowance():
    busy = Resp(503, {"error": {"status": "UNAVAILABLE", "message": "high demand"}})
    c = FakeClock()
    pc = gemma.Pacer(30, 10**9, clock=c, sleep=c.sleep)
    g = gemma.Gemma(["gemma-4-31b-it"], pc, key="k", sleep=c.sleep)
    g.http = FakeHTTP([busy, ok('{"items": []}')])
    g.ask("s", "u", None, "items")
    assert len(pc.events) == 2


def test_unavailable_model_is_skipped():
    gone = Resp(404, {"error": {"status": "NOT_FOUND", "message": "models/gemma-3-27b-it is not found"}})
    g = client([gone, ok('{"items": []}')])
    res = g.ask("sys", "user", None, "items")
    assert "gemma-4-31b-it" in g.spent and res["data"] == {"items": []}


def test_runaway_sheets_are_asked_again():
    good = {"situation": ["Hormuz open"], "routine": [], "expected": ["talks"], "premium": "high", "premium_why": "x",
            "tighter_than_assumed": ["closure"], "looser_than_assumed": ["deal"]}
    assert prompts.sheet_ok(good)
    assert not prompts.sheet_ok(dict(good, situation=["Brent near $110", "*ta* Brent near", "*ta* Brent near"]))
    assert not prompts.sheet_ok(dict(good, situation=["Brent " + "-" * 400]))
