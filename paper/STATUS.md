# Paper trader status

Updated 2026-12-14 02:15 UTC. Simulated only: no keys, no real orders. One $10,000 paper account shared by 3 active strategies, each with its own budget and weekend loss limit. Running since 2026-12-12 07:15 UTC.

**Total realized P&L: $+11.52**, unrealized $+72.71

Crypto weekend window: closed

News check on crypto fades: on (headline bot's latest reading 2026-12-13 22:59 UTC). A shock is not faded when the headline bot called real news the same way (same coin or BTC, confidence >= 0.60). Skipped this weekend: 0.


## By strategy

| strategy | trades | win rate | avg per trade | realized P&L | open | unrealized | weekend loss limit |
|---|---|---|---|---|---|---|---|
| crypto_shock | 0 | 0% | +0 bps | $+0.00 | 0 | $+0.00 | $500 |
| us_weekend | 0 | 0% | +0 bps | $+0.00 | 1 | $+17.24 | $500 |
| us_follow (off) | 0 | 0% | +0 bps | $+0.00 | 0 | $+0.00 | $500 |
| asia_fade | 5 | 60% | +46 bps | $+11.53 | 3 | $+55.47 | $300 |

## By weekend (Friday date, New York)

| weekend | asia_fade | total |
|---|---|---|
| 2026-12-11 | $+11.53 | $+11.53 |

## Open positions

| market | strategy | side | notional | entry | now | unrealized | exit by (UTC) |
|---|---|---|---|---|---|---|---|
| xyz:PURRDAT | us_weekend | SHORT | $1,000 | 7.42422 | 7.29625 | $+17.24 | 2026-12-14 15:00 |
| xyz:ZHIPU | asia_fade | SHORT | $500 | 54.5177 | 53.994 | $+4.80 | 2026-12-14 03:00 |
| xyz:MINIMAX | asia_fade | SHORT | $500 | 31.3623 | 28.937 | $+38.67 | 2026-12-14 03:00 |
| xyz:GIGADEV | asia_fade | SHORT | $500 | 33.3876 | 32.586 | $+12.00 | 2026-12-14 03:00 |

Closed trades: `trades.csv`. Decisions and fills: `events.log`.
