# Paper trader status

Updated 2026-12-13 23:33 UTC. Simulated only: no keys, no real orders. One $10,000 paper account shared by 3 active strategies, each with its own budget and weekend loss limit. Running since 2026-12-12 07:15 UTC.

**Total realized P&L: $+0.00**, unrealized $+9.19

Crypto weekend window: closed

News check on crypto fades: on (headline bot's latest reading 2026-12-13 22:59 UTC). A shock is not faded when the headline bot called real news the same way (same coin or BTC, confidence >= 0.60). Skipped this weekend: 0.


## By strategy

| strategy | trades | win rate | avg per trade | realized P&L | open | unrealized | weekend loss limit |
|---|---|---|---|---|---|---|---|
| crypto_shock | 0 | 0% | +0 bps | $+0.00 | 0 | $+0.00 | $500 |
| us_weekend | 0 | 0% | +0 bps | $+0.00 | 1 | $+2.83 | $500 |
| us_follow (off) | 0 | 0% | +0 bps | $+0.00 | 0 | $+0.00 | $500 |
| asia_fade | 0 | 0% | +0 bps | $+0.00 | 8 | $+6.36 | $300 |

## Open positions

| market | strategy | side | notional | entry | now | unrealized | exit by (UTC) |
|---|---|---|---|---|---|---|---|
| xyz:SKHX | asia_fade | SHORT | $500 | 918.214 | 912.415 | $+3.16 | 2026-12-14 01:30 |
| xyz:SMSN | asia_fade | SHORT | $500 | 137.969 | 137.08 | $+3.22 | 2026-12-14 01:30 |
| xyz:KIOXIA | asia_fade | SHORT | $500 | 56.8416 | 56.282 | $+4.92 | 2026-12-14 01:30 |
| xyz:HYUNDAI | asia_fade | SHORT | $500 | 208.511 | 208.48 | $+0.08 | 2026-12-14 01:30 |
| xyz:SOFTBANK | asia_fade | SHORT | $500 | 21.2524 | 21.423 | $-4.01 | 2026-12-14 01:30 |
| xyz:PURRDAT | us_weekend | SHORT | $1,000 | 7.42422 | 7.4032 | $+2.83 | 2026-12-14 15:00 |
| xyz:ZHIPU | asia_fade | SHORT | $500 | 54.5177 | 54.545 | $-0.25 | 2026-12-14 03:00 |
| xyz:MINIMAX | asia_fade | SHORT | $500 | 31.3623 | 31.378 | $-0.25 | 2026-12-14 03:00 |
| xyz:GIGADEV | asia_fade | SHORT | $500 | 33.3876 | 33.421 | $-0.50 | 2026-12-14 03:00 |

Closed trades: `trades.csv`. Decisions and fills: `events.log`.
