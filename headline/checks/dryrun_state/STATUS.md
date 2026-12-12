# Headline bot status

Updated 2026-12-12 08:28Z (Sat 03:28 NY) = Sat 12 Dec 19:28 Sydney. Paper trading only: no keys, no real orders.

Window for weekend of Fri dry-run: reading headlines and opening trades 2026-12-11 08:28Z (Fri 03:28 NY) to 2026-12-12 18:28Z (Sat 13:28 NY) (Fri 11 Dec 19:28 Sydney to Sun 13 Dec 05:28 Sydney). Crypto closed by 2026-12-12 18:28Z (Sat 13:28 NY); stock/index/commodity trades held to 2026-12-13 14:28Z (Sun 09:28 NY). Now: **entry**.

Realized P&L: **$-0.53** on a $10,000 simulated account (since 2026-12-12T08:28 UTC).

This weekend: 0 new headlines queued, 1 Claude calls, $0.00 of $20 budget, 85 markets tradable. Model: claude-opus-5-5 (effort medium).

## P&L by weekend (Friday date)

| weekend | P&L |
|---|---|
| dry-run | $-0.53 |

## Open positions

None.

## Claude's latest calls

| time (UTC) | headline | market | dir | conf | exp move | result |
|---|---|---|---|---|---|---|
| 12-12T08:28 | Hackers drain $400 million in bitcoin and ether from a major exchange in weekend | BTC | short | 0.70 | 2.0% | open |

Feeds: 0 of 0 have worked.

Liquid trade.xyz markets left out (not described in markets.py): xyz:SKHX ($109M/day), xyz:JPY ($2M/day), xyz:EUR ($3M/day), xyz:SMSN ($24M/day), xyz:SOFTBANK ($2M/day), xyz:KIOXIA ($5M/day), xyz:PURRDAT ($4M/day), xyz:DRAM ($39M/day), xyz:CBRS ($3M/day), xyz:MINIMAX ($7M/day), xyz:BB ($1M/day), xyz:ZHIPU ($1M/day), xyz:STRC ($3M/day), xyz:SKHY ($40M/day), xyz:CXMT ($4M/day), xyz:KORU ($21M/day), xyz:UNITREE ($2M/day), xyz:SOXL ($151M/day), xyz:SNXX ($6M/day), xyz:MUU ($4M/day), xyz:SOXS ($14M/day).

Files: `trades.csv` (closed trades), `decisions.jsonl` (every Claude call with its headlines and the bot's actions), `events.log`.
