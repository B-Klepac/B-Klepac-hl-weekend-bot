# Paper trader status

Updated 2026-12-13 23:53 UTC. Simulated only: no keys, no real orders. One $10,000 paper account shared by 3 active strategies, each with its own budget and weekend loss limit. Running since 2026-12-12 07:15 UTC.

**Total realized P&L: $+0.00**, unrealized $+4.04

Crypto weekend window: closed

News check on crypto fades: on (headline bot's latest reading 2026-12-13 22:59 UTC). A shock is not faded when the headline bot called real news the same way (same coin or BTC, confidence >= 0.60). Skipped this weekend: 0.


## By strategy

| strategy | trades | win rate | avg per trade | realized P&L | open | unrealized | weekend loss limit |
|---|---|---|---|---|---|---|---|
| crypto_shock | 0 | 0% | +0 bps | $+0.00 | 0 | $+0.00 | $500 |
| us_weekend | 0 | 0% | +0 bps | $+0.00 | 1 | $+1.42 | $500 |
| us_follow (off) | 0 | 0% | +0 bps | $+0.00 | 0 | $+0.00 | $500 |
| asia_fade | 0 | 0% | +0 bps | $+0.00 | 8 | $+2.62 | $300 |

## Open positions

| market | strategy | side | notional | entry | now | unrealized | exit by (UTC) |
|---|---|---|---|---|---|---|---|
| xyz:SKHX | asia_fade | SHORT | $500 | 918.214 | 915.14 | $+1.67 | 2026-12-14 01:30 |
| xyz:SMSN | asia_fade | SHORT | $500 | 137.969 | 136.485 | $+5.38 | 2026-12-14 01:30 |
| xyz:KIOXIA | asia_fade | SHORT | $500 | 56.8416 | 55.894 | $+8.34 | 2026-12-14 01:30 |
| xyz:HYUNDAI | asia_fade | SHORT | $500 | 208.511 | 207.77 | $+1.78 | 2026-12-14 01:30 |
| xyz:SOFTBANK | asia_fade | SHORT | $500 | 21.2524 | 21.915 | $-15.59 | 2026-12-14 01:30 |
| xyz:PURRDAT | us_weekend | SHORT | $1,000 | 7.42422 | 7.41365 | $+1.42 | 2026-12-14 15:00 |
| xyz:ZHIPU | asia_fade | SHORT | $500 | 54.5177 | 54.508 | $+0.09 | 2026-12-14 03:00 |
| xyz:MINIMAX | asia_fade | SHORT | $500 | 31.3623 | 31.267 | $+1.52 | 2026-12-14 03:00 |
| xyz:GIGADEV | asia_fade | SHORT | $500 | 33.3876 | 33.4255 | $-0.57 | 2026-12-14 03:00 |

Closed trades: `trades.csv`. Decisions and fills: `events.log`.
