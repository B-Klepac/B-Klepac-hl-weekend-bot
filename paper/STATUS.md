# Paper trader status

Updated 2026-12-14 00:05 UTC. Simulated only: no keys, no real orders. One $10,000 paper account shared by 3 active strategies, each with its own budget and weekend loss limit. Running since 2026-12-12 07:15 UTC.

**Total realized P&L: $-22.98**, unrealized $+43.65

Crypto weekend window: closed

News check on crypto fades: on (headline bot's latest reading 2026-12-13 22:59 UTC). A shock is not faded when the headline bot called real news the same way (same coin or BTC, confidence >= 0.60). Skipped this weekend: 0.


## By strategy

| strategy | trades | win rate | avg per trade | realized P&L | open | unrealized | weekend loss limit |
|---|---|---|---|---|---|---|---|
| crypto_shock | 0 | 0% | +0 bps | $+0.00 | 0 | $+0.00 | $500 |
| us_weekend | 0 | 0% | +0 bps | $+0.00 | 1 | $+0.98 | $500 |
| us_follow (off) | 0 | 0% | +0 bps | $+0.00 | 0 | $+0.00 | $500 |
| asia_fade | 1 | 0% | -460 bps | $-22.98 | 7 | $+42.67 | $300 |

## By weekend (Friday date, New York)

| weekend | asia_fade | total |
|---|---|---|
| 2026-12-11 | $-22.98 | $-22.98 |

## Open positions

| market | strategy | side | notional | entry | now | unrealized | exit by (UTC) |
|---|---|---|---|---|---|---|---|
| xyz:SKHX | asia_fade | SHORT | $500 | 918.214 | 911.09 | $+3.88 | 2026-12-14 01:30 |
| xyz:SMSN | asia_fade | SHORT | $500 | 137.969 | 134.995 | $+10.78 | 2026-12-14 01:30 |
| xyz:KIOXIA | asia_fade | SHORT | $500 | 56.8416 | 54.941 | $+16.72 | 2026-12-14 01:30 |
| xyz:HYUNDAI | asia_fade | SHORT | $500 | 208.511 | 207.67 | $+2.02 | 2026-12-14 01:30 |
| xyz:PURRDAT | us_weekend | SHORT | $1,000 | 7.42422 | 7.41695 | $+0.98 | 2026-12-14 15:00 |
| xyz:ZHIPU | asia_fade | SHORT | $500 | 54.5177 | 54.447 | $+0.65 | 2026-12-14 03:00 |
| xyz:MINIMAX | asia_fade | SHORT | $500 | 31.3623 | 30.796 | $+9.03 | 2026-12-14 03:00 |
| xyz:GIGADEV | asia_fade | SHORT | $500 | 33.3876 | 33.414 | $-0.40 | 2026-12-14 03:00 |

Closed trades: `trades.csv`. Decisions and fills: `events.log`.
