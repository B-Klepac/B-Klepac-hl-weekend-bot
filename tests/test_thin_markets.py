"""Offline tests: the paper trader copes with a stock perp that has not traded for a while. No network.
Run with `python -m pytest tests -q`.

Replays the first live Sunday night (13 Dec 2026). The Korea/Japan Asia fade was due at 22:00 UTC; GitHub started the
run at 22:16, so it decided at the 22:07 price and opened five shorts. xyz:HYUNDAI had not traded since 21:40. Until
8b2de6e an empty candle table had no time index: HYUNDAI's 22:07 price fell back to the live mid ("'>=' not supported
between instances of 'numpy.ndarray' and 'Timestamp'"), then its stop check raised "Concatenation operation is not
implemented for NumPy arrays". The 22:16 and 22:30 runs logged "asia_fade error", and SOFTBANK, listed after HYUNDAI,
went unchecked in both. These tests fail on the code before 8b2de6e with those same messages.
Since then a late run prices a decision at its due time, like the backtest: 22:00 here, not 22:07.
"""
from __future__ import annotations
import pandas as pd
import pytest

import paper
from config import CONFIG
from hlwb.hl_data import HL

UTC = "UTC"
KR_JP = ["xyz:SKHX", "xyz:SMSN", "xyz:KIOXIA", "xyz:HYUNDAI", "xyz:SOFTBANK"]   # Asia fade names due Sun 22:00 UTC
FRI_CLOSE = pd.Timestamp("2026-12-11 06:30", tz=UTC)    # Seoul/Tokyo Friday close (15:30 local)
ENTRY = pd.Timestamp("2026-12-13 22:00", tz=UTC)        # due 22:00 and priced then, like the backtest
EXIT = pd.Timestamp("2026-12-14 01:30", tz=UTC)         # Monday 10:30 Seoul/Tokyo
FRIDAY_PX, WEEKEND_PX = 100.0, 103.0                    # +300 bps over the weekend: the fade goes short
STOP = WEEKEND_PX * 1.04                                # 400 bps above the entry
HYUNDAI_LAST = pd.Timestamp("2026-12-13 21:40", tz=UTC) # its last trade: none after this
HYUNDAI_MID = 104.0                                     # its live mid, away from the last trade
SPIKE = pd.Timestamp("2026-12-13 22:20", tz=UTC)        # SOFTBANK trades through its stop in this minute, then drops back
AFTER_SPIKE = 106.0


def candle(t, o, h=None, c=None, v=10.0):
    """One bar as Hyperliquid's candleSnapshot sends it."""
    c = o if c is None else c
    return {"t": int(t.timestamp() * 1000), "o": str(o), "h": str(h or max(o, c)), "l": str(min(o, c)), "c": str(c),
            "v": str(v), "n": 3}


class Book(HL):
    """Answers the paper trader's /info requests from made-up bars known at time `now`. Only the network is replaced:
    HL.candles() pages and builds its tables as it does live, including the empty table for a market with no trades."""

    def __init__(self, now):
        super().__init__(min_gap=0)
        self.bars, self.live = {}, {}
        for coin in KR_JP:
            hours = pd.date_range(pd.Timestamp("2026-11-08", tz=UTC), now, freq="1h", inclusive="left")
            last = HYUNDAI_LAST + pd.Timedelta(minutes=1) if coin == "xyz:HYUNDAI" else now
            m1 = []
            for t in pd.date_range(pd.Timestamp("2026-12-13 21:00", tz=UTC), last, freq="1min", inclusive="left"):
                if coin == "xyz:SOFTBANK" and t >= SPIKE:
                    m1.append(candle(t, WEEKEND_PX, h=STOP + 1, c=AFTER_SPIKE) if t == SPIKE else candle(t, AFTER_SPIKE))
                else:
                    m1.append(candle(t, WEEKEND_PX))
            self.bars[coin] = {"1h": [candle(t, FRIDAY_PX if t + pd.Timedelta(hours=1) <= FRI_CLOSE else WEEKEND_PX, v=1000.0)
                                      for t in hours], "1m": m1}
            self.live[coin] = float(m1[-1]["c"])
        self.live["xyz:HYUNDAI"] = HYUNDAI_MID

    def post(self, body):
        if body["type"] == "allMids":
            return {c: str(p) for c, p in self.live.items()} if body.get("dex") == "xyz" else {"BTC": "90000"}
        r = body["req"]
        return [b for b in self.bars.get(r["coin"], {}).get(r["interval"], []) if r["startTime"] <= b["t"] <= r["endTime"]]


@pytest.fixture
def run(tmp_path, monkeypatch):
    """run("2026-12-13 22:16") = one scheduled paper-trader run at that time, starting from the state the previous run
    saved, as the GitHub workflow does. Only the Asia fade is switched on. Returns the bot and the events log."""
    for k, f in [("state_file", "state.json"), ("trade_log", "trades.csv"), ("event_log", "events.log"), ("status_file", "STATUS.md")]:
        monkeypatch.setitem(paper.P, k, str(tmp_path / f))
    monkeypatch.setitem(CONFIG["crypto_shock"], "enabled", False)
    monkeypatch.setitem(CONFIG["lag_sleeves"]["us_weekend"], "enabled", False)

    def go(when):
        t = pd.Timestamp(when, tz=UTC)
        monkeypatch.setattr(paper, "now_utc", lambda: t)
        bot = paper.Paper()
        bot.hl = Book(t)
        bot.tick()
        return bot, (tmp_path / "events.log").read_text()
    return go


def entry_px(pos):
    """The price a short was decided at (the fill less its slippage)."""
    return pos["entry"] / (1 - pos["slip_bps"] / 1e4)


def test_no_trades_gives_an_empty_table_with_a_time_index():
    df = Book(ENTRY).candles("xyz:HYUNDAI", "1m", int(ENTRY.timestamp() * 1000))
    assert df.empty and isinstance(df.index, pd.DatetimeIndex) and str(df.index.tz) == UTC
    assert list(df.columns) == ["open", "high", "low", "close", "volume", "trades"]
    assert not (df.index >= ENTRY).any() and not (df.index + pd.Timedelta(minutes=1) > ENTRY).any()   # both raised


def test_late_run_opens_all_five_shorts_and_checks_their_stops(run):
    bot, log = run("2026-12-13 22:16")
    assert "error" not in log and "failed" not in log, log
    assert list(bot.s["positions"]) == KR_JP
    for pos in bot.s["positions"].values():
        assert (pos["side"], pos["opened"], pos["checked"]) == (-1, str(ENTRY), "2026-12-13 22:16:00+00:00")
        assert pos["stop"] == pytest.approx(STOP)
    # HYUNDAI is priced at its last trade before 22:00, not at the live mid sixteen minutes later
    assert entry_px(bot.s["positions"]["xyz:HYUNDAI"]) == pytest.approx(WEEKEND_PX)


def test_next_run_still_checks_the_markets_listed_after_it(run, tmp_path):
    run("2026-12-13 22:16")
    bot, log = run("2026-12-13 22:30")
    assert "error" not in log and "failed" not in log, log
    assert "xyz:SOFTBANK" not in bot.s["positions"]                    # its stop was crossed at 22:20 on 1-minute bars
    (tr,) = pd.read_csv(tmp_path / "trades.csv").itertuples()
    assert (tr.coin, tr.reason, tr.closed) == ("xyz:SOFTBANK", "stop", str(SPIKE))
    assert tr.exit == pytest.approx(STOP * (1 + 10 / 1e4))             # at the stop, plus 10 bps slippage
    assert bot.s["positions"]["xyz:HYUNDAI"]["checked"] == "2026-12-13 22:30:00+00:00"


def test_one_market_failing_its_exit_check_does_not_block_the_others(run, monkeypatch):
    run("2026-12-13 22:16")
    stop_hit = paper.Paper.stop_hit

    def broken(self, coin, pos, t):
        if coin == "xyz:HYUNDAI":
            raise ValueError("bad data")
        return stop_hit(self, coin, pos, t)
    monkeypatch.setattr(paper.Paper, "stop_hit", broken)
    bot, log = run("2026-12-13 22:30")
    assert "2026-12-13 22:30Z asia_fade xyz:HYUNDAI: exit check failed: ValueError('bad data')" in log
    assert "asia_fade error" not in log
    assert "xyz:SOFTBANK" not in bot.s["positions"] and "xyz:HYUNDAI" in bot.s["positions"]


def test_planned_exit_goes_through_for_a_market_that_has_not_traded(run, tmp_path):
    run("2026-12-13 22:16")
    bot, log = run("2026-12-14 01:52")                                 # first run after the 01:30 exit, and a late one
    assert "error" not in log and "failed" not in log, log
    assert bot.s["positions"] == {}
    tr = pd.read_csv(tmp_path / "trades.csv").set_index("coin")
    assert tr.loc["xyz:SOFTBANK", "reason"] == "stop"
    timed = tr.drop("xyz:SOFTBANK")
    assert (timed.reason == "time").all() and (timed.closed == str(EXIT)).all()
    # no HYUNDAI trade in the hour before 01:30: it closes at the live mid and says so
    assert "xyz:HYUNDAI: no 1m trade within an hour of 2026-12-14 01:30Z, using the live mid" in log
    assert tr.loc["xyz:HYUNDAI", "exit"] == pytest.approx(HYUNDAI_MID * (1 + 10 / 1e4))
