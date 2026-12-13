# Paper trader status

Updated 2026-12-13 22:30 UTC. Simulated only: no keys, no real orders. One $10,000 paper account shared by 3 active strategies, each with its own budget and weekend loss limit. Running since 2026-12-12 07:15 UTC.

**Total realized P&L: $+0.00**, unrealized $-2.32

Crypto weekend window: OPEN until 2026-12-13 23:00 UTC

News check on crypto fades: on (headline bot's latest reading 2026-12-13 22:29 UTC). A shock is not faded when the headline bot called real news the same way (same coin or BTC, confidence >= 0.60). Skipped this weekend: 0.


## By strategy

| strategy | trades | win rate | avg per trade | realized P&L | open | unrealized | weekend loss limit |
|---|---|---|---|---|---|---|---|
| crypto_shock | 0 | 0% | +0 bps | $+0.00 | 0 | $+0.00 | $500 |
| us_weekend | 0 | 0% | +0 bps | $+0.00 | 0 | $+0.00 | $500 |
| us_follow (off) | 0 | 0% | +0 bps | $+0.00 | 0 | $+0.00 | $500 |
| asia_fade | 0 | 0% | +0 bps | $+0.00 | 5 | $-2.32 | $300 |

## Open positions

| market | strategy | side | notional | entry | now | unrealized | exit by (UTC) |
|---|---|---|---|---|---|---|---|
| xyz:SKHX | asia_fade | SHORT | $500 | 918.214 | 918.355 | $-0.08 | 2026-12-14 01:30 |
| xyz:SMSN | asia_fade | SHORT | $500 | 137.969 | 137.775 | $+0.70 | 2026-12-14 01:30 |
| xyz:KIOXIA | asia_fade | SHORT | $500 | 56.8416 | 56.808 | $+0.30 | 2026-12-14 01:30 |
| xyz:HYUNDAI | asia_fade | SHORT | $500 | 208.511 | 208.885 | $-0.90 | 2026-12-14 01:30 |
| xyz:SOFTBANK | asia_fade | SHORT | $500 | 21.2524 | 21.352 | $-2.34 | 2026-12-14 01:30 |

Closed trades: `trades.csv`. Decisions and fills: `events.log`.
