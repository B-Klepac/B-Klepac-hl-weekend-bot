"""Settings for the headline bot. Values marked GUESS are starting points, not tested results.

Times are New York local (so US daylight saving is automatic); everything the bot stores is UTC.

Window (same weekend definition as the first bot's crypto sleeve):
    read headlines and open trades   Fri 16:00 NY -> Sun 18:00 NY
                                     = Fri 21:00 -> Sun 23:00 UTC (Nov-Mar) / Fri 20:00 -> Sun 22:00 UTC (Mar-Nov)
                                     = Sat 08:00 -> Mon 10:00 Sydney (AEDT, Oct-Apr)
    crypto trades closed by          Sun 18:00 NY (or sooner, at the horizon Claude gives)
    stock/index/commodity trades     held into the Monday open, closed Mon 10:00 NY (= Mon 15:00 UTC / Tue 02:00 Sydney in Dec)
"""

CONFIG = {
    # ---- Claude -------------------------------------------------------------------------------------
    "model": "claude-opus-5-5",
    "effort": "medium",                 # GUESS: low | medium | high. Higher = more thinking, slower, dearer
    "max_tokens": 16000,
    "llm_min_interval_s": 300,          # GUESS: at most one Claude call per 5 min (GitHub runs come every 20 min anyway)
    "llm_max_batch": 80,                # headlines per call; overflow waits for the next call
    "llm_budget_usd_per_weekend": 20.0, # GUESS: stop reading headlines (no new trades) past this spend
    "usd_per_mtok": {"input": 4.0, "output": 20.0, "cache_read": 0.20, "cache_write_5m": 5.0, "cache_write_1h": 8.0},
    "recent_context": 25,               # earlier headlines shown to Claude so it can tell new news from repeats
    "session_pending_cap": 600,         # session mode: headlines kept for the hourly Claude reading (oldest drop first)
    "max_headline_age_min": 180,        # ignore items first seen more than 3h after their publish time (stale)

    # ---- Gemini (free tier of the Gemini API; see gemini.py) ----------------------------------------
    # Free daily requests per model, per Google project, reset at midnight Pacific. Google publishes no table; these are
    # the limits reported for free projects in Oct-Nov 2026 (Flash-Lite 500/day at 15/min, Flash and Hydrogen 20/day at
    # 5/min), minus a margin for test runs. A 429 from Google marks a model used up for the day whatever we counted.
    "gemini": {
        "screen_models": ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"],    # read every new batch
        "confirm_models": ["gemini-4-hydrogen", "gemini-3.8-flash", "gemini-3.6-flash"],  # re-read batches that would trade
        "daily_requests": {"gemini-3.5-flash-lite": 450, "gemini-3.1-flash-lite": 450,
                           "gemini-4-hydrogen": 18, "gemini-3.8-flash": 18, "gemini-3.6-flash": 18},
        "default_daily_requests": {"screen": 450, "confirm": 18},
        "screen_thinking": "LOW",           # GUESS: MINIMAL | LOW | MEDIUM | HIGH
        "confirm_thinking": "HIGH",
        "screen_max_output_tokens": 16000,  # includes thinking
        "confirm_max_output_tokens": 32000,
        "min_gap_s": 60,                    # at most one screen call a minute (free limit is 15 a minute)
        "max_gap_s": 900,                   # ... and at least one every 15 minutes while headlines wait
        # A screen call that would pass the trading checks gets a re-read only when (see GeminiInterpreter.plan):
        "confirm_min_screen_confidence": 0.70,  # GUESS: the screen is at least this sure. Dec 11-14: of 93 screen calls at
                                                # 0.60-0.69 none held up on a re-read; 8 of 29 at 0.70-0.74 did. Below it: never traded
        "confirm_skip_held": True,          # ... the bot does not hold that market in that direction already (it would skip it)
        "confirm_repeat_hours": 3.0,        # GUESS: ... and no re-read turned that market and direction down this recently,
                                            # unless the screen is now more confident (repeat copies of one story)
        "trade_unconfirmed": False,         # when no stronger model is left today: True = act on the first reading alone
        "max_retry_wait_s": 30,             # wait this long at most for a per-minute limit, else try the next model
        "pause_after_error_min": 30,        # after a key or access error, wait this long before trying again
        "timeout_s": 150,
        "api_version": "v1",
    },

    # ---- weekend clock (New York time; weekday 4 = Friday) --------------------------------------------
    "window": {
        "open": (4, 16, 0),             # Fri 16:00: US cash close
        "entry_close": (6, 18, 0),      # Sun 18:00: CME futures reopen; no new trades after this
        "crypto_exit": (6, 18, 0),      # crypto positions closed by then
        "stock_exit": (0, 10, 0),       # Mon 10:00: stock/index/commodity positions closed, 30 min after the US open
    },

    # ---- what Claude may trade ----------------------------------------------------------------------
    "universe": {
        "crypto_min_adv_usd": 2_000_000,   # native Hyperliquid perps with at least this 24h volume
        "hip3_min_adv_usd": 1_000_000,     # trade.xyz stock/index/commodity perps (known names only, see markets.py)
        "dexes": ["xyz"],
    },

    # ---- paper trading rules (applied by code, not by Claude) ---------------------------------------
    "trading": {
        "equity_usd": 10_000,              # simulated account
        "max_notional_usd": 1_000,         # GUESS: size at confidence >= 0.85
        "min_notional_usd": 300,           # GUESS: size at the minimum confidence
        "max_gross_usd": 6_000,
        "max_positions": 8,
        "weekend_loss_limit_usd": 500,     # no new trades for the rest of the weekend past this realized loss
        "min_confidence": 0.60,            # GUESS: Claude's probability that the move happens
        "min_expected_move_pct": 1.0,      # GUESS: smaller expected moves don't cover costs reliably
        "max_priced_in_frac": 0.5,         # skip if the market already moved half of Claude's expected move since the headline
        "min_edge_cost_mult": 3.0,         # remaining expected move must be >= 3x the round-trip cost
        "max_slippage_bps": 40,            # skip if the simulated fill walks the book further than this from mid
        "stop_mult": 1.0,                  # GUESS: stop distance = expected move x this, clamped below
        "stop_min_pct": 1.5,
        "stop_max_pct": 8.0,
        "take_profit_mult": None,          # GUESS: None = hold to the exit time (Monday-open drift); 1.5 = take profit at 1.5x
        "crypto_min_hours_left": 1.0,      # don't open crypto with less than this left before crypto_exit
        "reentry_cooldown_min": 60,        # after closing a market, wait this long before trading it again
        "taker_bps": {"native": 4.5, "hip3": 9.0},
    },

    # ---- news polling -------------------------------------------------------------------------------
    "poll_s": {"rss": 120, "google": 300},  # seconds between fetches of the same feed

    # ---- files (git-ignored here; the GitHub workflow keeps them on the `headline-state` branch) -------
    "state_dir": "headline_bot/state",
}
