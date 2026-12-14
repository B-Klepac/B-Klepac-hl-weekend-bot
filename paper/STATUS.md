# Paper trader status

Updated 2026-12-14 12:46 UTC. Simulated only: no keys, no real orders. One $10,000 paper account shared by 3 active strategies, each with its own budget and weekend loss limit. Running since 2026-12-12 07:15 UTC.

**Total realized P&L: $+72.47**, unrealized $+25.56

Crypto weekend window: closed

News check on crypto fades: on (headline bot's latest reading 2026-12-13 22:59 UTC). A shock is not faded when the headline bot called real news the same way (same coin or BTC, confidence >= 0.60). Skipped this weekend: 0.


## By strategy

| strategy | trades | win rate | avg per trade | realized P&L | open | unrealized | weekend loss limit |
|---|---|---|---|---|---|---|---|
| crypto_shock | 0 | 0% | +0 bps | $+0.00 | 0 | $+0.00 | $500 |
| us_weekend | 0 | 0% | +0 bps | $+0.00 | 1 | $+25.56 | $500 |
| us_follow (off) | 0 | 0% | +0 bps | $+0.00 | 0 | $+0.00 | $500 |
| asia_fade | 8 | 75% | +181 bps | $+72.48 | 0 | $+0.00 | $300 |

## By weekend (Friday date, New York)

| weekend | asia_fade | total |
|---|---|---|
| 2026-12-11 | $+72.48 | $+72.48 |

## Open positions

| market | strategy | side | notional | entry | now | unrealized | exit by (UTC) |
|---|---|---|---|---|---|---|---|
| xyz:PURRDAT | us_weekend | SHORT | $1,000 | 7.42422 | 7.23445 | $+25.56 | 2026-12-14 15:00 |

Closed trades: `trades.csv`. Decisions and fills: `events.log`.
