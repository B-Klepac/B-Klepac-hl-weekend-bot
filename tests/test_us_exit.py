"""us_weekend closes an hour after the US 24-hour market opens (Sun 20:00 New York), not after Monday's cash open,
and only trades stocks that have that market."""
import pandas as pd
from config import CONFIG
from hlwb.stock_lag import params_for, schedule
from hlwb.universe import US_CASH_ONLY

CFG = CONFIG["lag_sleeves"]["us_weekend"]


def params():
    return params_for("US", CFG["lead_h"], CFG["lag_h"], CFG["min_move_bps"], CFG["stop_bps"], CFG["mode"], CFG.get("ref_close"))


def test_enter_sun_18_exit_sun_21_new_york_in_winter_and_summer():
    for friday, ref, entry, exit_ in (
        ("2026-12-18", "2026-12-19 01:00", "2026-12-20 23:00", "2026-12-21 02:00"),   # New York on EST (UTC-5)
        ("2027-03-19", "2027-03-20 00:00", "2027-03-21 22:00", "2027-03-22 01:00"),   # New York on EDT (UTC-4)
    ):
        f, e, x = schedule(friday, params())
        assert (f, e, x) == tuple(pd.Timestamp(s, tz="UTC") for s in (ref, entry, exit_))


def test_only_stocks_with_a_24_hour_market():
    assert not {c.split(":")[1] for c in CFG["coins"]} & US_CASH_ONLY
