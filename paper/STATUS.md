# Paper trader status

Updated 2026-12-19 04:44 UTC. Simulated only: no keys, no real orders. One $10,000 paper account shared by 3 active strategies, each with its own budget and weekend loss limit. Running since 2026-12-12 07:15 UTC.

**Total realized P&L: $+44.00**, unrealized $-3.95

Crypto weekend window: OPEN until 2026-12-20 23:00 UTC

News check on crypto fades: on (headline bot's latest reading 2026-12-19 04:36 UTC). A shock is not faded when the headline bot called real news the same way (same coin or BTC, confidence >= 0.60). Skipped this weekend: 0.


## By strategy

| strategy | trades | win rate | avg per trade | realized P&L | open | unrealized | weekend loss limit |
|---|---|---|---|---|---|---|---|
| crypto_shock | 0 | 0% | +0 bps | $+0.00 | 2 | $-3.95 | $500 |
| us_weekend | 1 | 0% | -285 bps | $-28.47 | 0 | $+0.00 | $500 |
| us_follow (off) | 0 | 0% | +0 bps | $+0.00 | 0 | $+0.00 | $500 |
| asia_fade | 8 | 75% | +181 bps | $+72.48 | 0 | $+0.00 | $300 |

## By weekend (Friday date, New York)

| weekend | asia_fade | us_weekend | total |
|---|---|---|---|
| 2026-12-11 | $+72.48 | $-28.47 | $+44.01 |

## Open positions

| market | strategy | side | notional | entry | now | unrealized | exit by (UTC) |
|---|---|---|---|---|---|---|---|
| SOL | crypto_shock | SHORT | $1,000 | 59.0373 | 59.7065 | $-11.34 | 2026-12-19 13:00 |
| DOGE | crypto_shock | SHORT | $1,000 | 0.0497181 | 0.049351 | $+7.38 | 2026-12-19 14:00 |

Closed trades: `trades.csv`. Decisions and fills: `events.log`.
