"""Settings for the price-aware headline bot. Everything not set here is the original headline bot's (headline_bot/config.py):
same weekend window, market list rules, sizes, stops, exits and loss limit, so the two bots differ only in the price check.
Values marked GUESS are starting points, not tested results."""
import copy
from headline_bot.config import CONFIG as ORIGINAL

CONFIG = copy.deepcopy(ORIGINAL)
CONFIG["state_dir"] = "headline_priced/state"

CONFIG["source"] = {
    # The original bot's readings (its workflow keeps them on the headline-state branch; ci/pull_readings.sh copies them here)
    "decisions": "headline_priced/state/source/decisions.jsonl",
    "state": "headline_priced/state/source/state.json",
    "max_reading_age_min": 30,       # readings older than this when this bot first sees them are not acted on (stale prices)
    "pull_every_s": 60,              # how often a loop run refreshes the copy of the original's readings
}

CONFIG["price_check"] = {
    # Calls from the original's readings that get a price check. The original trades from 0.60 on.
    "candidate_min_confidence": 0.60,   # the headline bot's bar; 0.55 did about as well in the backtest, but live those are
                                        # unconfirmed Flash-Lite calls (README, backtest)
    "context_min_confidence": 0.55,     # calls from here on are shown to later checks as earlier calls on the market
    "candidate_min_move_pct": 1.0,
    "max_calls_per_request": 8,
    "recheck_after_min": 10,         # the same market and direction is checked again at most this often
    # After the check (code, not the model): trade only these verdicts, with the model's remaining move and confidence
    "follow_verdicts": ["not_priced", "partly_priced"],
    "min_confidence": 0.60,          # GUESS: same bar as the original
    "fade_overshoot": False,         # True = trade against moves the check calls an overshoot (never answered in the backtest)
    # Stock, index and commodity perps (home market shut for the weekend, thin books): the check decides only once the
    # price has moved at least this share of the first reading's expected move the call's way (since the headline or since
    # Friday 16:00 New York); before that the call is traded like the original bot's (checker.shut_market_gate). Added
    # Dec 2026: every "priced in" verdict in the backtest was a flat price read as "the market does not care", and those
    # calls went the call's way as often as the rest (e.g. 6 of the 13 oil longs of 12-14 Dec, which all won).
    "shut_markets_need_move": True,
    "shut_market_min_moved_frac": 0.5,  # the original bot's own "already moved half the expected move" line
    # Who checks: Gemma 4 on the Gemini API's free tier. Its daily allowance (about 14,400 requests a day per Google
    # project in late 2026) is separate from the Gemini models the original bot reads with, so checks never use up
    # the original's quota. Gemini models can be added here, but they share the original bot's daily allowance.
    "models": ["gemma-4-31b-it", "gemma-4-26b-a4b-it"],
    "daily_requests": {"gemma-4-31b-it": 5000, "gemma-4-26b-a4b-it": 5000},
    "default_daily_requests": 15,
    "thinking": "HIGH",
    "max_output_tokens": 16000,
    "timeout_s": 150,                # Gemma answered within 105 s every time it answered (Dec 2026); longer waits were hangs
    "max_retry_wait_s": 60,
    "busy_retry_s": [15, 45],        # waits before asking a busy model again (503 "high demand"), then the next model
    "retry_failed_every_min": 3,     # calls whose check failed are tried again this often while their reading is fresh
    "api_version": "v1beta",
    # Price context (from Hyperliquid candles)
    "daily_points": 15,              # daily prices shown, one per 24 hours ending now
    "earlier_calls_shown": 5,
}
