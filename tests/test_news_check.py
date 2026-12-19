"""Offline tests for the crypto fade's news check: no network. Run with `python -m pytest tests -q`."""
from __future__ import annotations
import copy, json
import numpy as np
import pandas as pd
import pytest

import paper
from config import CONFIG
from hlwb import news_check

NC = CONFIG["crypto_shock"]["news_check"]
UTC = "UTC"
BAR_OPEN = pd.Timestamp("2026-12-12 12:00", tz=UTC)   # Saturday, inside the Dec 11-13 crypto window
DECIDE = BAR_OPEN + pd.Timedelta(minutes=67)           # a decision time after the bar closes at 13:00 (given explicitly)
RUN_AT = pd.Timestamp("2026-12-12 15:00", tz=UTC)     # when the simulated paper-trader run happens (late, so it catches up)


def gemini_reading(t, calls, published, title="Hackers drain $400 million from a major exchange"):
    """A reading as the headline bot writes it with Gemini or the API: assessments point at headlines by position."""
    heads = [{"uid": "aa", "source": "Some Feed", "title": "Unrelated story", "published": published, "seen": t},
             {"uid": "bb", "source": "CoinDesk", "title": title, "published": published, "seen": t}]
    return {"t": t, "model": "gemini-4-hydrogen (re-read after gemini-3.5-flash-lite)", "stop_reason": "end_turn", "cost_usd": 0.0,
            "usage": {}, "headlines": heads, "assessments": [{"id": 2, "reason": "exchange hack", "calls": calls}], "actions": []}


def session_reading(t, calls, published):
    """A reading from a scheduled Claude session: assessments point at headlines by uid."""
    heads = [{"uid": "cc", "source": "Reuters", "title": "US announces new tariffs on all Chinese imports", "published": published, "seen": t}]
    return {"t": t, "model": "Claude Opus 5.5 (scheduled session)", "via": "scheduled Claude session", "stop_reason": "end_turn",
            "cost_usd": 0.0, "usage": {}, "headlines": heads, "assessments": [{"uid": "cc", "reason": "tariffs", "calls": calls}], "actions": []}


def call(market, direction, conf=0.65):
    return {"market": market, "direction": direction, "expected_move_pct": 3.0, "confidence": conf, "horizon_hours": 6.0}


def write(path, recs, torn=False):
    with open(path, "w") as f:
        for r in recs:
            f.write(json.dumps(r) + "\n")
        if torn:
            f.write('{"t": "2026-12-12T12:30:00+00:00", "model": "gem')   # a push caught mid-write


def readings(tmp_path, recs, torn=False, since=None):
    p = tmp_path / "decisions.jsonl"
    write(p, recs, torn)
    return news_check.load(str(p), since)


def test_load_both_reading_shapes(tmp_path):
    rd = readings(tmp_path, [
        gemini_reading("2026-12-12T11:55:00+00:00", [call("BTC", "short")], published="2026-12-12T11:50:00+00:00"),
        session_reading("2026-12-12T12:20:00+00:00", [call("xyz:SP500", "short", 0.7)], published="2026-12-12T12:25:00+00:00"),
    ], torn=True)
    assert len(rd.reads) == 2 and len(rd.calls) == 2
    a, b = rd.calls
    assert (a["market"], a["side"], a["title"], a["source"]) == ("BTC", -1, "Hackers drain $400 million from a major exchange", "CoinDesk")
    assert a["published"] == pd.Timestamp("2026-12-12 11:50", tz=UTC)
    assert b["market"] == "xyz:SP500" and b["title"].startswith("US announces new tariffs")
    assert b["published"] == pd.Timestamp("2026-12-12 12:20", tz=UTC)  # published after it was seen: the earlier time counts


def test_missing_file_means_no_check():
    assert news_check.load("does/not/exist.jsonl") is None
    assert news_check.news_behind(None, "BTC", -1, BAR_OPEN, DECIDE, NC) is None


def test_old_readings_are_skipped(tmp_path):
    rd = readings(tmp_path, [gemini_reading("2026-12-05T12:00:00+00:00", [call("BTC", "short")], "2026-12-05T11:50:00+00:00"),
                             gemini_reading("2026-12-12T12:10:00+00:00", [call("BTC", "short")], "2026-12-12T12:05:00+00:00")],
                  since=pd.Timestamp("2026-12-10", tz=UTC))
    assert [c["t"].day for c in rd.calls] == [12]


@pytest.mark.parametrize("market,direction,conf,published,read,coin,shock,blocked", [
    ("BTC", "short", 0.65, "11:50", "12:10", "BTC", -1, True),          # news behind a drop
    ("BTC", "long", 0.65, "11:50", "12:10", "BTC", -1, False),          # news points the other way: the fade stands
    ("BTC", "short", 0.55, "11:50", "12:10", "BTC", -1, False),         # below the headline bot's trading bar
    ("BTC", "short", 0.60, "10:00", "12:10", "BTC", -1, True),          # published exactly 2 h before the bar opened
    ("BTC", "short", 0.65, "09:59", "12:10", "BTC", -1, False),         # older news
    ("BTC", "short", 0.65, "12:50", "13:10", "BTC", -1, False),         # read after the decision (13:07)
    ("BTC", "short", 0.65, "12:50", "13:05", "ETH", -1, True),          # BTC news moves all crypto
    ("ETH", "short", 0.65, "12:50", "13:05", "SOL", -1, False),         # ETH news alone doesn't explain a SOL drop
    ("HYPE", "long", 0.70, "12:30", "12:40", "HYPE", 1, True),          # news behind a spike up
    ("xyz:SP500", "short", 0.65, "11:00", "11:20", "DOGE", -1, False),  # macro news: weekend crypto drops on it still snap back
    ("XYZ100", "short", 0.80, "11:00", "11:20", "BTC", -1, False),      # the same without the venue prefix
    ("xyz:BTC", "short", 0.65, "11:00", "11:20", "XRP", -1, True),      # a symbol written with a venue prefix still matches
    ("xyz:NVDA", "short", 0.80, "11:00", "11:20", "BTC", -1, False),    # a single stock is not crypto news
])
def test_news_behind(tmp_path, market, direction, conf, published, read, coin, shock, blocked):
    rd = readings(tmp_path, [gemini_reading(f"2026-12-12T{read}:00+00:00", [call(market, direction, conf)], f"2026-12-12T{published}:00+00:00")])
    hit = news_check.news_behind(rd, coin, shock, BAR_OPEN, DECIDE, NC)
    assert (hit is not None) == blocked


def test_strongest_call_is_reported(tmp_path):
    rd = readings(tmp_path, [gemini_reading("2026-12-12T12:10:00+00:00", [call("BTC", "short", 0.62)], "2026-12-12T12:05:00+00:00"),
                             session_reading("2026-12-12T12:40:00+00:00", [call("SOL", "short", 0.75), call("xyz:SP500", "short", 0.9)],
                                             "2026-12-12T12:30:00+00:00")])
    assert news_check.news_behind(rd, "SOL", -1, BAR_OPEN, DECIDE, NC)["market"] == "SOL"
    assert news_check.last_read(rd, DECIDE) == pd.Timestamp("2026-12-12 12:40", tz=UTC)
    assert news_check.last_read(rd, pd.Timestamp("2026-12-12 12:00", tz=UTC)) is None


# ---- the paper trader end to end, on made-up candles -----------------------------------------------------------------
class FakeHL:
    """Hourly candles with one 2% drop in the 12:00 bar on Saturday 12 Dec; flat 1-minute bars at the last close."""

    def __init__(self):
        idx = pd.date_range("2026-12-01", "2026-12-12 14:00", freq="1h", tz=UTC)
        r = np.where(np.arange(len(idx)) % 2, 0.002, -0.002)
        r[idx.get_loc(BAR_OPEN)] = -0.02
        close = 100 * np.cumprod(1 + r)
        vol = np.where(idx == BAR_OPEN, 3000.0, 1000.0)
        self.h1 = pd.DataFrame({"open": np.r_[100, close[:-1]], "high": close * 1.001, "low": close * 0.999, "close": close,
                                "volume": vol, "trades": 10}, index=idx)
        self.px = float(close[-1])

    def candles(self, coin, interval, start_ms=0, end_ms=None):
        start = pd.Timestamp(start_ms, unit="ms", tz=UTC)
        if interval == "1h":
            return self.h1[self.h1.index >= start]
        idx = pd.date_range(start.ceil("1min"), pd.Timestamp("2026-12-12 15:00", tz=UTC), freq="1min")
        return pd.DataFrame({"open": self.px, "high": self.px, "low": self.px, "close": self.px, "volume": 1.0, "trades": 1}, index=idx)

    def mids(self, dex=""):
        return {} if dex else {"BTC": self.px}


@pytest.fixture
def bot(tmp_path, monkeypatch):
    for k, f in [("state_file", "state.json"), ("trade_log", "trades.csv"), ("event_log", "events.log"), ("status_file", "STATUS.md")]:
        monkeypatch.setitem(paper.P, k, str(tmp_path / f))
    # the bot's clock reads the run time, not today's date: the status page counts "Skipped this weekend" by the clock
    monkeypatch.setattr(paper, "now_utc", lambda: RUN_AT)
    cs = copy.deepcopy(CONFIG["crypto_shock"])
    cs["coins"] = ["BTC"]
    cs["news_check"]["readings_file"] = str(tmp_path / "decisions.jsonl")
    monkeypatch.setitem(CONFIG, "crypto_shock", cs)
    b = paper.Paper()
    b.hl = FakeHL()
    b.s["last_bar"]["BTC"] = str(BAR_OPEN - pd.Timedelta(hours=1))   # the run is late: it catches up on the 12:00 bar
    return b


def run(bot, t=RUN_AT):
    bot._m1 = {}
    bot.load_news(t)
    bot.crypto(t, bot.hl.mids())


def test_paper_skips_the_fade_on_news(bot, tmp_path):
    write(tmp_path / "decisions.jsonl", [gemini_reading("2026-12-12T12:20:00+00:00", [call("BTC", "short", 0.7)], "2026-12-12T12:12:00+00:00")])
    run(bot)
    assert bot.s["positions"] == {}
    (skip,) = bot.s["news_skips"]
    assert (skip["coin"], skip["fade"], skip["call"]) == ("BTC", "LONG", "BTC short 0.70")
    assert "news behind the move" in open(tmp_path / "events.log").read()
    bot.write_status(bot.hl.mids())
    page = open(tmp_path / "STATUS.md").read()
    assert "Skipped this weekend: 1" in page and "Hackers drain" in page


def test_paper_fades_when_the_news_is_clear(bot, tmp_path):
    write(tmp_path / "decisions.jsonl", [gemini_reading("2026-12-12T12:20:00+00:00", [call("BTC", "long", 0.7)], "2026-12-12T12:12:00+00:00")])
    run(bot)
    pos = bot.s["positions"]["BTC"]
    assert pos["side"] == 1 and pos["news"] == "clear" and pos["opened"].startswith("2026-12-12 13:00")   # at the bar close


def test_paper_fades_unchecked_without_readings(bot, tmp_path):
    run(bot)
    assert bot.s["positions"]["BTC"]["news"] == "unchecked: no headline-bot readings this run"
    bot.write_status(bot.hl.mids())
    assert "not available this run" in open(tmp_path / "STATUS.md").read()


def test_paper_notes_a_quiet_headline_bot(bot, tmp_path):
    write(tmp_path / "decisions.jsonl", [gemini_reading("2026-12-12T10:30:00+00:00", [], "2026-12-12T10:20:00+00:00")])
    run(bot)
    assert bot.s["positions"]["BTC"]["news"] == "unchecked: headline bot not reading since Sat 10:30Z"


def test_news_check_off(bot, tmp_path, monkeypatch):
    monkeypatch.setitem(CONFIG["crypto_shock"]["news_check"], "enabled", False)
    write(tmp_path / "decisions.jsonl", [gemini_reading("2026-12-12T12:20:00+00:00", [call("BTC", "short", 0.7)], "2026-12-12T12:12:00+00:00")])
    run(bot)
    assert "news" not in bot.s["positions"]["BTC"] and "news_skips" not in bot.s
