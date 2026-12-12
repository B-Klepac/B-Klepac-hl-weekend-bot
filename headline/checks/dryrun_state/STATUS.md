# Headline bot status

Updated 2026-12-12 07:40Z (Sat 02:40 NY) = Sat 12 Dec 18:40 Sydney. Paper trading only: no keys, no real orders.

Window for weekend of Fri dry-run: reading headlines and opening trades 2026-12-11 07:40Z (Fri 02:40 NY) to 2026-12-12 17:40Z (Sat 12:40 NY) (Fri 11 Dec 18:40 Sydney to Sun 13 Dec 04:40 Sydney). Crypto closed by 2026-12-12 17:40Z (Sat 12:40 NY); stock/index/commodity trades held to 2026-12-13 13:40Z (Sun 08:40 NY). Now: **entry**.

Realized P&L: **$-0.53** on a $10,000 simulated account (since 2026-12-12T07:40 UTC).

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
| 12-12T07:40 | Hackers drain $400 million in bitcoin and ether from a major exchange in weekend | BTC | short | 0.70 | 2.0% | open |

Feeds: 0 of 0 have worked.

Liquid trade.xyz markets left out (not described in markets.py): xyz:SKHX ($117M/day), xyz:JPY ($3M/day), xyz:EUR ($4M/day), xyz:SMSN ($25M/day), xyz:SOFTBANK ($2M/day), xyz:KIOXIA ($5M/day), xyz:PURRDAT ($4M/day), xyz:DRAM ($39M/day), xyz:CBRS ($3M/day), xyz:MINIMAX ($8M/day), xyz:BB ($1M/day), xyz:ZHIPU ($2M/day), xyz:STRC ($3M/day), xyz:SKHY ($41M/day), xyz:CXMT ($4M/day), xyz:KORU ($21M/day), xyz:UNITREE ($2M/day), xyz:SOXL ($157M/day), xyz:SNXX ($6M/day), xyz:MUU ($4M/day), xyz:SOXS ($14M/day).

Files: `trades.csv` (closed trades), `decisions.jsonl` (every Claude call with its headlines and the bot's actions), `events.log`.
