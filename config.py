"""All tunables in one place. Times are defined in New York time so US daylight saving is handled;
every timestamp the bot stores or prints is UTC.

Weekend window (crypto sleeve, window_mode="tradfi_closed"):
    Fri 16:00 NY -> Sun 18:00 NY
    = Fri 21:00 UTC -> Sun 23:00 UTC (Nov-Mar)  /  Fri 20:00 UTC -> Sun 22:00 UTC (Mar-Nov)
    = Sat 08:00 -> Mon 10:00 Sydney (AEDT, Oct-Apr)
Stock sleeve: decide + enter Sun 22:00 NY (= Mon 03:00 UTC / Mon 14:00 Sydney in Dec),
              exit Mon 11:00 NY (= Mon 16:00 UTC / Tue 03:00 Sydney in Dec).
"""
CONFIG = {
    "network": "mainnet",            # market data source; the bot never sends orders
    "window_mode": "tradfi_closed",
    "paper": {
        "equity_usd": 10_000,          # simulated account
        "notional_per_trade_usd": 1_000,
        "max_open_positions": 6,
        "max_gross_exposure_usd": 6_000,
        "weekend_loss_limit_usd": 400, # stop opening new trades for the rest of the weekend past this loss
        "state_file": "paper/state.json",
        "trade_log": "paper/trades.csv",
    },
    "crypto_shock": {
        "enabled": True,
        "coins": ["BTC", "ETH", "SOL", "HYPE", "XRP", "DOGE"],
        "params": {"z_entry": 3.0, "vol_ratio": 1.0, "hold_bars": 12, "stop_sigma": 4.0, "mode": "fade", "lookback": 168},
        "costs": {"taker_bps": 4.5, "slip_bps": 3.0},
    },
    "stock_lag": {
        "enabled": True,
        "coins": ["xyz:NVDA", "xyz:TSLA", "xyz:GOOGL", "xyz:META", "xyz:AAPL", "xyz:MU"],
        "params": {"min_move_bps": 100.0, "entry_ny": (6, 22, 0), "exit_ny": (0, 11, 0), "stop_bps": 400.0},
        "taker_bps": 9.0,              # HIP-3 standard taker is 2x native (0.09%); lower if the market is in growth mode
        "slip_bps": 5.0,
    },
}
