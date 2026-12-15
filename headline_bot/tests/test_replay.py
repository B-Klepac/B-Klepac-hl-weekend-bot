"""Offline test of the weekend replay (headline_bot/replay.py) against the fake Gemini API. No network, no key."""
from __future__ import annotations
import json

from headline_bot import replay as R
from headline_bot.tests.test_gemini import FakeGemini, call, ok

UNIVERSE = {"BTC": {"cls": "crypto", "desc": "", "adv_usd": 2e9}, "xyz:CL": {"cls": "commodity", "desc": "WTI crude oil", "adv_usd": 5e7}}


def head(i, t):
    return {"uid": f"u{i}", "source": "Wire", "title": f"Tanker story {i}", "published": t, "seen": t}


def test_gating_and_reread(tmp_path, monkeypatch):
    t1, t2, t3 = "2026-12-13T10:00:00+00:00", "2026-12-13T16:00:00+00:00", "2026-12-13T16:05:00+00:00"
    screen = [{"id": 1, "reason": "mines", "calls": [call(market="CL", direction="long", conf=0.65)]}]
    recs = [  # re-read live although the screen was only 0.65 sure; dropped later; nothing to re-read
        {"t": t1, "model": "gemini-4-hydrogen (re-read after gemini-3.5-flash-lite)", "headlines": [head(1, t1)],
         "assessments": [{"id": 1, "reason": "old news", "calls": []}],
         "detail": {"first_reading": {"model": "gemini-3.5-flash-lite", "assessments": screen}, "flagged_ids": [1]}},
        {"t": t2, "model": "gemini-3.5-flash-lite (not re-read)", "headlines": [head(2, t2)],
         "assessments": [{"id": 1, "reason": "denial", "calls": []}], "detail": {"flagged_ids": [1]}},
        {"t": t3, "model": "gemini-3.5-flash-lite", "headlines": [head(3, t3)], "assessments": []},
    ]
    (tmp_path / "decisions.jsonl").write_text("".join(json.dumps(r) + "\n" for r in recs))
    (tmp_path / "state.json").write_text(json.dumps({"weekend": {"universe": UNIVERSE}}))
    recs, trades, universe = R.load(str(tmp_path))
    assert [R.kind(r) for r in recs] == ["reread", "dropped", "screen"] and trades == []
    out = []
    g = R.gating(recs, trades, universe, log=out.append)
    assert sum(x["reread"] for x in g.log) == 0 and dict(g.held) == {"screen confidence below 0.70": 1}

    fake = FakeGemini()
    try:
        fake.script["gemini-3.5-flash-lite"] = [ok({"relevant": [{"id": 1, "reason": "US denies mines", "calls": [
            call(market="CL", direction="short", conf=0.8)]}]}, "gemini-3.5-flash-lite")]
        busy = (503, {"error": {"code": 503, "status": "UNAVAILABLE", "message": "This model is currently experiencing high demand."}})
        fake.script["gemini-4-hydrogen"] = [busy, ok({"relevant": [{"id": 1, "reason": "denial", "calls": [
            call(market="CL", direction="short", conf=0.7)]}]}, "gemini-4-hydrogen")]
        monkeypatch.setenv("GEMINI_API_KEY", "k")
        monkeypatch.setenv("GEMINI_BASE_URL", fake.url)
        monkeypatch.setattr(R.time, "sleep", lambda s: None)
        R.reread(recs, trades, universe, str(tmp_path / "replay"), minutes=0, log=out.append)  # every stronger model busy: stop
        assert R.read_jsonl(str(tmp_path / "replay" / "rereads.jsonl"))[0]["confirm"] is None
        assert any("out of time" in x for x in out)
        R.reread(recs, trades, universe, str(tmp_path / "replay"), log=out.append)  # continues with the missing re-read
        R.reread(recs, trades, universe, str(tmp_path / "replay"), log=out.append)  # nothing left to read
    finally:
        fake.srv.shutdown()
    assert fake.models()[0] == "gemini-3.5-flash-lite" and fake.models().count("gemini-3.5-flash-lite") == 1
    assert fake.models()[-1] == "gemini-4-hydrogen" and fake.models().count("gemini-4-hydrogen") == 2
    prompt = fake.requests[0]["body"]["contents"][0]["parts"][0]["text"]
    assert "Earlier headlines" in prompt and "Tanker story 1" in prompt and "[1] published" in prompt and "Tanker story 2" in prompt
    rows = R.read_jsonl(str(tmp_path / "replay" / "rereads.jsonl"))
    assert len(rows) == 1 and rows[0]["t"] == t2 and rows[0]["confirm"]["assessments"][0]["calls"][0]["direction"] == "short"
    g = R.gating(recs, trades, universe, rows, log=out.append)
    assert [x["flags"][0]["market"] for x in g.log if x["reread"]] == ["xyz:CL"]
    assert R.screen_and_confirm(recs[1], rows[0])[1][0]["reason"] == "denial"
