# Headline bot status

Updated 2026-12-13 02:01Z (Sat 21:01 NY) = Sun 13 Dec 13:01 Sydney. Paper trading only: no keys, no real orders.

Window for weekend of Fri dry-run: reading headlines and opening trades 2026-12-12 02:01Z (Fri 21:01 NY) to 2026-12-13 12:01Z (Sun 07:01 NY) (Sat 12 Dec 13:01 Sydney to Sun 13 Dec 23:01 Sydney). Crypto closed by 2026-12-13 12:01Z (Sun 07:01 NY); stock/index/commodity trades held to 2026-12-14 08:01Z (Mon 03:01 NY). Now: **entry**.

Realized P&L: **$-0.53** on a $10,000 simulated account (since 2026-12-13T02:01 UTC).

This weekend: 0 new headlines queued, 1 Claude calls, $0.00 of $20 budget, 59 markets tradable. Model: claude-opus-5-5 (effort medium).

## P&L by weekend (Friday date)

| weekend | P&L |
|---|---|
| dry-run | $-0.53 |

## Open positions

None.

## Latest calls

| time (UTC) | headline | market | dir | conf | exp move | result | read by |
|---|---|---|---|---|---|---|---|
| 12-13T02:01 | Hackers drain $400 million in bitcoin and ether from a major exchange in weekend | BTC | short | 0.70 | 2.0% | open | fake |

Feeds: 0 of 0 have worked.

Liquid trade.xyz markets left out (not described in markets.py): xyz:SKHX ($9M/day), xyz:SMSN ($5M/day), xyz:DRAM ($5M/day), xyz:MINIMAX ($1M/day), xyz:SKHY ($4M/day), xyz:KORU ($9M/day), xyz:SOXL ($12M/day).

Files: `trades.csv` (closed trades), `decisions.jsonl` (every reading with its headlines, the calls and the bot's actions), `events.log`.
