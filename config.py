"""All tunables in one place. Times are defined in New York time so US daylight saving is handled;
every timestamp the bot stores or prints is UTC.

Weekend window (crypto sleeve, window_mode="tradfi_closed"):
    Fri 16:00 NY -> Sun 18:00 NY
    = Fri 21:00 UTC -> Sun 23:00 UTC (Nov-Mar)  /  Fri 20:00 UTC -> Sun 22:00 UTC (Mar-Nov)
    = Sat 08:00 -> Mon 10:00 Sydney (AEDT, Oct-Apr)
us_weekend: decide + enter Sun 18:00 NY (= Sun 23:00 UTC / Mon 10:00 Sydney in Dec),
            exit Sun 21:00 NY, 1h after the US 24-hour market opens (= Mon 02:00 UTC / Mon 13:00 Sydney in Dec).
us_follow:  (off) enter Sun 22:00 NY, exit Mon 11:00 NY.
asia_fade:  Korea/Japan enter Mon 07:00 local (= Sun 22:00 UTC / Mon 09:00 Sydney), exit Mon 10:30 local;
            Hong Kong/China enter Mon 07:30 local (= Sun 23:30 UTC / Mon 10:30 Sydney), exit Mon 11:00 local.
"""
CONFIG = {
    "network": "mainnet",            # market data source; the bot never sends orders
    "window_mode": "tradfi_closed",
    "dexes": ["xyz"],                # HIP-3 venues to read prices from (besides native perps)
    "paper": {
        "equity_usd": 10_000,          # simulated account
        "state_file": "paper/state.json",
        "trade_log": "paper/trades.csv",
        "event_log": "paper/events.log",
        "status_file": "paper/STATUS.md",
    },
    "crypto_shock": {
        "enabled": True,
        "coins": ["BTC", "ETH", "SOL", "HYPE", "XRP", "DOGE"],
        "params": {"z_entry": 3.0, "vol_ratio": 1.0, "hold_bars": 12, "stop_sigma": 4.0, "mode": "fade", "lookback": 168},
        "costs": {"taker_bps": 4.5, "slip_bps": 3.0},
        "notional_per_trade_usd": 1_000,
        "max_open": 6,
        "weekend_loss_limit_usd": 500,  # no new trades in this strategy for the rest of the weekend past this loss
        # NEWS CHECK: shocks usually snap back, but not when real news is behind them, so a shock is not faded when the
        # headline bot (headline_bot/) read news pointing the same way: a call in the shock's direction on the same coin
        # or on BTC, at its own trading bar, on a headline published from 2 h before the shock bar opened and read before
        # the decision. Calls on index perps (macro news) don't count: in the backtest the crypto drops behind war and
        # tariff news were among the fade's best trades. See hlwb/news_check.py; backtest in research_news_check.py.
        "news_check": {
            "enabled": True,
            "readings_file": "news/decisions.jsonl",  # the workflow copies headline/decisions.jsonl from headline-state here
            "min_confidence": 0.60,                    # the confidence the headline bot needs to trade
            "lookback_h": 2.0,                         # headlines published from this long before the shock bar opened
            "also_markets": ["BTC"],                   # besides the coin itself: news that moves BTC moves all crypto
            "quiet_after_min": 60,                     # note it in the log when the headline bot read nothing for this long
        },
    },
    # Weekend-lag sleeves on HIP-3 stock perps. Times are relative to each stock's home-market Monday open
    # (US 09:30 New York; Korea/Japan 09:00, Hong Kong/China 09:30 local). Reference price = Friday close.
    "lag_sleeves": {
        # US WEEKEND (the main stock strategy): open during the weekend, close once the US 24-hour market opens.
        # At Sun 18:00 NY (perps still priced off Hyperliquid's own book) take any stock that has moved >= 2%
        # since Fri 20:00 NY (its last real price); close Sun 21:00 NY, 1h after trade.xyz gets real prices again
        # from the overnight venue (Sun 20:00 NY). lag_h is hours after Monday's 09:30 open: -12.5 = Sun 21:00.
        # (Until 2026-12-15 it closed Mon 10:00 NY, lag_h 0.5: see research_24h_exit.py.)
        # Only stocks that trade in the 24-hour market: BB and SHAZ (real prices 09:30-16:00 only) were dropped.
        # mode "fade" bets the weekend move partly reverses when real prices return (what the backtest found);
        # "follow" bets it under-reacted and keeps going. Weekend books are thin: slippage x2.
        "us_weekend": {
            "enabled": True, "mode": "fade", "ref_close": (20, 0), "lead_h": 15.5, "lag_h": -12.5,
            "min_move_bps": 200.0, "stop_bps": 400.0, "slip_mult": 2.0,
            "min_adv_usd": 1_000_000, "taker_bps": 9.0, "sleeve_gross_usd": 5_000, "max_per_trade_usd": 1_000,
            "weekend_loss_limit_usd": 500,
            "coins": [
                "xyz:NVDA", "xyz:SOXL", "xyz:SNDK", "xyz:MU", "xyz:DRAM", "xyz:GOOGL", "xyz:AMD", "xyz:NBIS",
                "xyz:TSLA", "xyz:KORU", "xyz:AAPL", "xyz:EWY", "xyz:CRCL", "xyz:INTC", "xyz:META", "xyz:MSTR",
                "xyz:AMZN", "xyz:MSFT", "xyz:SOXS", "xyz:CRWV", "xyz:SNXX", "xyz:MRVL", "xyz:COIN", "xyz:NET",
                "xyz:IREN", "xyz:BE", "xyz:ORCL", "xyz:MRNA", "xyz:TSM", "xyz:HOOD", "xyz:AVGO", "xyz:RKLB",
                "xyz:DELL", "xyz:ARM", "xyz:STRC", "xyz:PURRDAT", "xyz:LITE", "xyz:PLTR", "xyz:COST", "xyz:BABA",
                "xyz:USAR", "xyz:GME", "xyz:TTWO", "xyz:AAOI", "xyz:EWZ", "xyz:WDC",
                "xyz:CRWD", "xyz:MUU", "xyz:LLY", "xyz:NFLX", "xyz:IBM", "xyz:QCOM", "xyz:SMH",
            ],
        },
        # OFF: enters Sun 22:00 NY, after real (overnight-venue) prices are back, so it is not a weekend trade.
        # If a stock moved >= 1% from Friday close by Sun 22:00 NY, go with it; exit Mon 11:00 NY.
        # Universe = every trade.xyz US stock/ETF perp with >= $1M/day volume (a fixed rule, not past winners).
        "us_follow": {
            "enabled": False, "mode": "follow", "lead_h": 11.5, "lag_h": 1.5, "min_move_bps": 100.0, "stop_bps": 400.0,
            "min_adv_usd": 1_000_000, "taker_bps": 9.0, "sleeve_gross_usd": 5_000, "max_per_trade_usd": 1_000,
            "weekend_loss_limit_usd": 500,
            "coins": [
                "xyz:NVDA", "xyz:SOXL", "xyz:SNDK", "xyz:MU", "xyz:DRAM", "xyz:GOOGL", "xyz:AMD", "xyz:NBIS",
                "xyz:TSLA", "xyz:KORU", "xyz:AAPL", "xyz:EWY", "xyz:CRCL", "xyz:INTC", "xyz:META", "xyz:MSTR",
                "xyz:AMZN", "xyz:MSFT", "xyz:SOXS", "xyz:CRWV", "xyz:SNXX", "xyz:MRVL", "xyz:COIN", "xyz:NET",
                "xyz:IREN", "xyz:BE", "xyz:ORCL", "xyz:MRNA", "xyz:TSM", "xyz:HOOD", "xyz:AVGO", "xyz:RKLB",
                "xyz:DELL", "xyz:ARM", "xyz:STRC", "xyz:PURRDAT", "xyz:LITE", "xyz:PLTR", "xyz:COST", "xyz:BABA",
                "xyz:USAR", "xyz:BB", "xyz:GME", "xyz:TTWO", "xyz:AAOI", "xyz:EWZ", "xyz:WDC", "xyz:SHAZ",
                "xyz:CRWD", "xyz:MUU", "xyz:LLY", "xyz:NFLX", "xyz:IBM", "xyz:QCOM", "xyz:SMH",
            ],
        },
        # EXPERIMENT. Asia (Korea, Japan, Hong Kong, China): weekend moves tended to reverse at the local open,
        # so fade a >= 1% move: enter 2h before the local Monday open, exit 1.5h after.
        "asia_fade": {
            "enabled": True, "mode": "fade", "lead_h": 2.0, "lag_h": 1.5, "min_move_bps": 100.0, "stop_bps": 400.0,
            "min_adv_usd": 0, "taker_bps": 9.0, "sleeve_gross_usd": 3_000, "max_per_trade_usd": 500,
            "weekend_loss_limit_usd": 300,
            "coins": [
                "xyz:SKHX", "xyz:SMSN", "xyz:KIOXIA", "xyz:ZHIPU", "xyz:MINIMAX", "xyz:GIGADEV", "xyz:HYUNDAI",
                "xyz:SOFTBANK", "xyz:CAMBRICON",
            ],
        },
    },
}
