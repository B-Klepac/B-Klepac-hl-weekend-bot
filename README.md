# Hyperliquid weekend bot (v0.1: research, backtest, paper trading)

Trades Hyperliquid perps only around the weekend, when TradFi is shut and books are thinner.
**This version cannot trade real money.** It reads public market data only: no private key, no signing,
no order code. Going live is a separate step that needs the owner's explicit go-ahead.

## Weekend windows (all stored in UTC; anchored to New York so DST is automatic)

| Window | New York | UTC (Nov to Mar) | UTC (Mar to Nov) | Sydney (AEDT, Oct to Apr) |
|---|---|---|---|---|
| Crypto sleeve trades | Fri 16:00 to Sun 18:00 | Fri 21:00 to Sun 23:00 | Fri 20:00 to Sun 22:00 | Sat 08:00 to Mon 10:00 |
| Stock sleeve entry | Sun 22:00 | Mon 03:00 | Mon 02:00 | Mon 14:00 |
| Stock sleeve exit | Mon 11:00 | Mon 16:00 | Mon 15:00 | Tue 03:00 |

## Strategies (from research on ~30 weekends of Hyperliquid 1h data, May to Dec 2026)

1. **crypto_shock (fade)**: BTC, ETH, SOL, HYPE, XRP, DOGE. Within the window, a closed 1h bar with
   |return| >= 3x its one-week hourly sigma is faded (bet it snaps back), held up to 12h, stop at 4 sigma,
   forced flat before the window ends. Weekend volume is ~60% of weekday on BTC/ETH/HYPE.
   Backtest: 88 trades, +68 bps avg net, 66% winners, t = 2.2, 16 of 20 weekends positive. Same rule on
   weekdays loses (-31 bps, t = -2.7). Following the shock instead (the under-reaction idea) lost badly.
   Fragile: z = 2.5 is weak and z = 4 is negative, and signals cluster on a few volatile weekends.
2. **stock_lag (follow)**: trade.xyz HIP-3 stock perps (NVDA, TSLA, GOOGL, META, AAPL, MU). These
   price off Hyperliquid's own book while Nasdaq is shut. If a stock perp has moved >= 100 bps from
   Friday's close by Sunday 22:00 NY, go with the move and exit Monday 11:00 NY.
   Backtest: 53 trades, +203 bps avg net (median +189), 74% winners, t = 3.1, 17 of 22 weekends positive.
   The same rule on weekdays (prior close to 08:00, then 08:00 to 11:00) shows nothing. The edge appears
   once entry is after about Sun 20:00 NY and holds for every later entry time tested, which is less
   likely to be a cherry-picked hour. Index/commodity perps (SP500, gold, oil) showed no edge.

Costs assumed: native perps 4.5 bps taker + 3 bps slippage per side; HIP-3 9 bps taker (standard
HIP-3 fee, 2x native) + 5 bps slippage per side. Crypto funding is applied from real funding history.

## Caveats

- Only ~30 weekends of hourly data exist via the API (5000-bar limit). Stocks are correlated, so the
  real sample is closer to 22 weekends than 53 trades. Treat these as hypotheses for paper trading.
- No order-book depth model: fills assume mid +/- fixed slippage. Weekend p99 fill cost is much worse.
- HIP-3 discovery bounds (+-1/max leverage around Friday close) can cap weekend moves.
- The stock trade is held past the weekend into Monday's US open.

## Use

```
pip install pandas numpy requests
python fetch_data.py          # download/refresh history into data/ (grows the local cache each run)
python backtest.py            # summary -> results/summary.json, trades -> results/trades_*.csv
python research_crypto.py     # parameter grid + weekday control
python research_hip3.py       # stock/index/commodity weekend-to-reopen study
python paper.py               # paper trader loop (or --once from cron, --status to inspect)
```
Settings are in `config.py`. Paper state and trade log go to `paper/`.

## Path to live (not built; needs the owner's approval)
1. Run the paper trader for several weekends and compare with the backtest.
2. Testnet with a Hyperliquid API ("agent") wallet, which can trade but cannot withdraw. The key would
   live only on the owner's machine in an env var, never in code or chat.
3. Small live size with hard caps, maker-first entries, and a kill switch.
