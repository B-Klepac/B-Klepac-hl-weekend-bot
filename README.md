# Hyperliquid weekend bot (v0.1: research, backtest, paper trading)

Trades Hyperliquid perps only around the weekend, when TradFi is shut and books are thinner.
**This version cannot trade real money.** It reads public market data only: no private key, no signing,
no order code. Going live is a separate step that needs the owner's explicit go-ahead.

## Weekend windows (all stored in UTC; anchored to New York so DST is automatic)

| Window | New York | UTC (Nov to Mar) | UTC (Mar to Nov) | Sydney (AEDT, Oct to Apr) |
|---|---|---|---|---|
| Crypto sleeve trades | Fri 16:00 to Sun 18:00 | Fri 21:00 to Sun 23:00 | Fri 20:00 to Sun 22:00 | Sat 08:00 to Mon 10:00 |
| US stock entry (us_weekend) | Sun 18:00 | Sun 23:00 | Sun 22:00 | Mon 10:00 |
| US 24-hour market opens (real prices back) | Sun 20:00 | Mon 01:00 | Mon 00:00 | Mon 12:00 |
| US stock exit (us_weekend) | Sun 21:00 | Mon 02:00 | Mon 01:00 | Mon 13:00 |

## Strategies (research on 1h Hyperliquid data, May to Dec 2026, about 29 weekends)

1. **crypto_shock (fade)**: BTC, ETH, SOL, HYPE, XRP, DOGE. Within the window, a closed 1h bar with
   |return| >= 3x its one-week hourly sigma is faded (bet it snaps back), held up to 12h, stop at 4 sigma,
   forced flat before the window ends. Weekend volume is ~60% of weekday on BTC/ETH/HYPE.
   Backtest: 88 trades, +68 bps avg net, 66% winners, 16 of 20 weekends positive. Same rule on weekdays
   loses (-31 bps). Following the shock instead lost badly. Fragile: z = 2.5 is weak and z = 4 is negative.
   **News check** (`hlwb/news_check.py`): a shock is not faded when real news is behind it. The paper trader reads the
   headline bot's readings (`headline/decisions.jsonl` on its `headline-state` branch) and skips the fade if the
   headline bot made a call in the shock's direction on the same coin or on BTC, at confidence >= 0.60 (its own
   trading bar), about a headline published from 2 hours before the shock bar opened and read before the decision.
   Calls on index perps (macro news) don't count. Without readings the fade goes ahead, marked unchecked.
   Backtest with a stand-in reading of past headlines (`research_news_check.py`, `results/news_check/report.md`):
   no crypto call reached 0.60 around the 72 shocks since July, so the check would not have changed a trade; at 0.55
   it would have skipped 9 trades that lost 1,950 bps in all, 6 of them on one news story. Too few cases to prove it.
2. **us_weekend (main stock strategy)**: open during the weekend, close once the US 24-hour market opens.
   trade.xyz US stock perps price off Hyperliquid's own book from Fri 20:00 to Sun 20:00 NY, when they get real
   prices again from the overnight venue (Blue Ocean ATS). At Sun 18:00 NY, any of the 53 liquid US stock/ETF
   perps that trade 24/5 (>= $1M/day volume, a fixed rule) that has moved >= 2% since Fri 20:00 NY (its last real
   price) is traded until Sun 21:00 NY, one hour after the 24-hour market opens. Until 2026-12-15 it was held to
   Mon 10:00 NY (30 min after the cash open); the follow and fade results below are for that exit.
   `mode` picks the direction:
   - **follow** (the original idea: the weekend under-reacts) lost in all 48 timing/threshold variations tested,
     e.g. -0.27% per trade, 8 of 29 weekends up, -25% over the period (`results/weekend_entry_open_exit_grid.csv`).
   - **fade** (bet the weekend move partly reverses when real prices return) made +1.0% per trade net,
     16 of 27 traded weekends up, +54% over the period, Sharpe 2.4, max drawdown -8.5%, weekend-level t = 1.8.
     Not proven: the first half of the sample was flat. Paper trading uses fade unless changed in `config.py`.
   - **Exit test** (`research_24h_exit.py`, `results/us_24h_exit*.csv`; 30 weekends, the paper trader's sizing,
     measured on the $5k sleeve): closing at Sun 21:00 NY made +0.39% a weekend (SD 1.5%, 18 of 28 traded weekends
     up, max drawdown -3.3%, +$583 in all, Sharpe 1.9) against +0.69% (SD 3.0%, 17 of 28, -8.5%, +$1,032,
     Sharpe 1.7) for the Mon 10:00 NY exit. Closing at Sun 20:00, just before real prices return, made nothing
     (-30 bps a trade after costs): the gain comes from the reopen. On the 8 weekends with 15-minute bars, closing
     15 or 30 minutes after the reopen did no better than 21:00. BB and SHAZ were dropped: they only get real
     prices 09:30-16:00 NY, so they have no 24-hour market (with them the result is the same).
   Trades that open and close entirely inside the weekend (drift, lead-lag vs BTC or the index) all lose after
   costs: weekend moves are too small (`results/weekend_stocks_grid.csv`).
   **us_follow (off)**: the earlier version entered Sun 22:00 NY, after real overnight prices are back, and
   exited Mon 11:00 NY. +1.0% per trade but weekend-level t = 1.1, driven by one weekend.
3. **asia_fade (experiment)**: trade.xyz Korean, Japanese, Hong Kong and Chinese stock perps (9 markets).
   Their weekend moves tended to reverse at the local Monday open, so fade a >= 1% move: enter 2h before
   the local open, exit 1.5h after. Backtest: 157 trades, +0.84% avg net, 19 of 29 weekends up, +26% over
   the period, Sharpe 3.6, max drawdown -3.6%, weekend-level t = 2.7, positive in both halves of the sample.

Full stock study (every stock perp on every live HIP-3 venue, 137 markets): `results/all_stocks_report.md`,
made by `fetch_all_hip3.py` + `research_all_stocks.py`. Thin venues (para, io) and US stocks that are priced
internally until Monday's open lose money on the follow rule.

Costs assumed: native perps 4.5 bps taker + 3 bps slippage per side; HIP-3 9 bps taker (standard HIP-3
fee) + slippage by daily volume (3 bps above $20M/day up to 40 bps below $0.25M/day) per side. Crypto
funding is applied from real funding history.

## Caveats

- Only ~29 weekends of hourly data exist via the API (5000-bar limit). Trades in the same weekend move
  together, so judge results per weekend, not per trade.
- Fills assume mid +/- fixed slippage. Backtest stops fill exactly at the stop price; on gaps (Monday open)
  real losses are bigger, as the paper replay shows.
- trade.xyz US stocks are externally priced 24/5 (Sun 20:00 to Fri 20:00 NY), so the us_follow entry sits
  in the overnight session; Asian stocks are internally priced from Friday evening to the Monday open.
- US market holidays are not handled: if Monday is a market holiday the 24-hour market most likely stays shut on
  Sunday night, so the us_weekend exit at Sun 21:00 would still be on Hyperliquid's own prices.
- Corporate actions (splits) distort prices: known ones are excluded in research, and the paper trader
  skips >25% weekend moves and voids trades with a >50% price jump.
- US stock trades close Sunday night New York time, an hour after the 24-hour market opens; Asian stock trades
  are held into the local Monday open.

## Paper trading (running on GitHub Actions)

`.github/workflows/paper.yml` runs `python paper.py --once` hourly from Friday 20:00 to Monday 16:00 UTC, and
every 15 minutes from Sunday 21:00 to Monday 04:00 UTC, when the stock trades open and close and the crypto window
ends. Between runs, stops are checked on 1-minute bars and fill at the stop (or the bar's open if price gapped through),
plus slippage. That is about 90 runs a weekend; in a private repo each run is billed as one minute of Actions time.
Every decision is priced at the strategy's own time (the last 1-minute close at or before it), the way the backtest
prices with hourly closes, so when GitHub actually runs does not change the trades. GitHub fires these schedules only
every 1-2 hours and drops many slots; a late run replays every decision it missed (up to 80 hours back). Replaying the
Dec 4-7 weekend with only every fourth run gives the same trades as running on schedule, and one run on Monday
rebuilt the Dec 11-14 weekend trade for trade as the backtest has it. Timing matters for the US entry: CME futures
reopen at Sunday 18:00 New York and stock perps can jump in the first minute (SNXX did on Dec 13), so the entry is
priced at the last trade before 18:00, as in the backtest.
State, the trade log and a status page are committed to the **`paper-state`** branch: see
`paper/STATUS.md` there (it lists crypto fades skipped by the news check). Before each run the workflow copies the headline
bot's readings from `headline-state` (read-only) for the news check. Run it by hand from the Actions tab ("paper-trader" > Run workflow).
Simulated account $10k: crypto $1k per trade (max 6 open); us_weekend $5k split across the weekend's
signals (max $1k each); asia_fade $3k split (max $500 each); each strategy stops opening trades for the weekend after its own loss limit ($500 crypto, $500 US weekend, $300 Asia). STATUS.md shows P&L per strategy and per weekend.

## Use

```
pip install -r requirements.txt
python fetch_data.py          # download/refresh history into data/ (not in git; grows the cache each run)
python backtest.py            # every sleeve in config.py -> results/summary.json, results/trades_*.csv
python fetch_all_hip3.py      # every live HIP-3 market (slow: ~20 min)
python research_all_stocks.py # full stock study -> results/all_stocks_*.csv, all_stocks_report.md
python research_crypto.py     # crypto parameter grid + weekday control
python research_24h_exit.py fetch && python research_24h_exit.py   # US exit test: 24-hour market open vs Monday
python research_news_check.py headlines|sheets|evaluate   # news check backtest (stand-in reading of GDELT headlines)
python -m pytest tests -q     # offline tests: news check; paper trader on markets with no recent trades
python paper.py               # paper trader loop (or --once, --status)
```
Settings are in `config.py`. Locally, paper state goes to `paper/`.

## Path to live (not built; needs the owner's approval)
1. Run the paper trader for several weekends and compare with the backtest.
2. Testnet with a Hyperliquid API ("agent") wallet, which can trade but cannot withdraw. The key would
   live only on the owner's machine in an env var, never in code or chat.
3. Small live size with hard caps, maker-first entries, and a kill switch.
