# Headline bot status

Updated 2026-12-12 21:26Z (Sat 16:26 NY) = Sun 13 Dec 08:26 Sydney. Paper trading only: no keys, no real orders.

Window for weekend of Fri 2026-12-11: reading headlines and opening trades 2026-12-11 21:00Z (Fri 16:00 NY) to 2026-12-13 23:00Z (Sun 18:00 NY) (Sat 12 Dec 08:00 Sydney to Mon 14 Dec 10:00 Sydney). Crypto closed by 2026-12-13 23:00Z (Sun 18:00 NY); stock/index/commodity trades held to 2026-12-14 15:00Z (Mon 10:00 NY). Now: **entry**.

Realized P&L: **$+0.00** on a $10,000 simulated account (since 2026-12-12T08:25 UTC).

This weekend: 2252 new headlines queued, 112 waiting to be read, 12 readings, 85 markets tradable. Headlines are read by an hourly scheduled Claude session on the Claude plan (session mode, no API cost).

## Open positions

| market | side | notional | entry | now | unrealized | stop | exit by | headline |
|---|---|---|---|---|---|---|---|---|
| xyz:BRENTOIL | LONG | $300 | 83.0241 | 83.0885 | $+0.23 | 80.5334 | 2026-12-14T15:00Z | Tanker struck by unknown projectile near Strait of Hormuz, UKMTO says |

## Claude's latest calls

| time (UTC) | headline | market | dir | conf | exp move | result |
|---|---|---|---|---|---|---|
| 12-12T09:23 | Tanker struck by unknown projectile near Strait of Hormuz, UKMTO says | xyz:BRENTOIL | long | 0.60 | 3.0% | open |

Feeds: 41 of 43 have worked. Failing: CoinDesk (HTTPError: 429 Client Error: Too Many Requests for); Guardian Business (HTTPError: 403 Client Error: Forbidden for url: ht).

Liquid trade.xyz markets left out (not described in markets.py): xyz:SKHX ($109M/day), xyz:JPY ($2M/day), xyz:EUR ($3M/day), xyz:SMSN ($24M/day), xyz:SOFTBANK ($2M/day), xyz:KIOXIA ($5M/day), xyz:PURRDAT ($4M/day), xyz:DRAM ($39M/day), xyz:CBRS ($3M/day), xyz:MINIMAX ($7M/day), xyz:BB ($1M/day), xyz:ZHIPU ($1M/day), xyz:STRC ($3M/day), xyz:SKHY ($40M/day), xyz:CXMT ($4M/day), xyz:KORU ($21M/day), xyz:UNITREE ($2M/day), xyz:SOXL ($151M/day), xyz:SNXX ($6M/day), xyz:MUU ($4M/day), xyz:SOXS ($14M/day).

Files: `trades.csv` (closed trades), `decisions.jsonl` (every Claude call with its headlines and the bot's actions), `events.log`.
