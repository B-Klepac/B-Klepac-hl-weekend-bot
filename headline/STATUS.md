# Headline bot status

Updated 2026-12-19 13:13Z (Sat 08:13 NY) = Sun 20 Dec 00:13 Sydney. Paper trading only: no keys, no real orders.

Window for weekend of Fri 2026-12-18: reading headlines and opening trades 2026-12-18 21:00Z (Fri 16:00 NY) to 2026-12-20 23:00Z (Sun 18:00 NY) (Sat 19 Dec 08:00 Sydney to Mon 21 Dec 10:00 Sydney). Crypto closed by 2026-12-20 23:00Z (Sun 18:00 NY); stock/index/commodity trades held to 2026-12-21 15:00Z (Mon 10:00 NY). Now: **entry**.

Realized P&L: **$+39.23** on a $10,000 simulated account (since 2026-12-12T08:25 UTC).

This weekend: 3189 new headlines queued, 0 waiting to be read, 340 readings, 91 markets tradable. Headlines are read by Google Gemini on its free tier: gemini-3.5-flash-lite reads each new batch within minutes, and when its reading would trade, gemini-4-hydrogen re-reads the batch and the bot acts on that.

Gemini requests used today, of the free daily allowance (resets Sun 20 Dec 19:00 Sydney, midnight Pacific): gemini-3.5-flash-lite 89/450, gemini-3.1-flash-lite 7/450, gemini-4-hydrogen 1/18, gemini-3.8-flash 2/18, gemini-3.6-flash 0/18; screen calls not re-read: 42 already holding this direction, 26 screen confidence below 0.70.

## P&L by weekend (Friday date)

| weekend | P&L |
|---|---|
| 2026-12-11 | $+5.91 |
| 2026-12-18 | $+33.32 |

## Open positions

| market | side | notional | entry | now | unrealized | stop | exit by | headline |
|---|---|---|---|---|---|---|---|---|
| xyz:NVDA | SHORT | $356 | 140.93 | 141.295 | $-0.92 | 143.044 | 2026-12-21T15:00Z | US Adds 47 Entities to Export Controls to Block Chip Diversions to China |
| xyz:SMH | SHORT | $300 | 469.715 | 472.605 | $-1.85 | 476.761 | 2026-12-21T15:00Z | US Adds 47 Entities to Export Controls to Block Chip Diversions to China |
| xyz:RKLB | LONG | $580 | 59.837 | 60.2395 | $+3.90 | 58.0419 | 2026-12-21T15:00Z | Rocket Lab completes Iridium acquisition |
| xyz:BRENTOIL | LONG | $356 | 88.036 | 88.0485 | $+0.05 | 85.8351 | 2026-12-21T15:00Z | Iran says 2nd tanker caught fire in Hormuz |
| xyz:CL | LONG | $356 | 80.958 | 80.963 | $+0.02 | 78.934 | 2026-12-21T15:00Z | Iran says 2nd tanker caught fire in Hormuz |
| xyz:ORCL | SHORT | $440 | 121.212 | 121.18 | $+0.12 | 123.637 | 2026-12-21T15:00Z | Oracle's New Mexico Power Timeline Slips Three Months as Analysts Rework Their Models |
| xyz:ANT | LONG | $440 | 154.9 | 152.965 | $-5.50 | 148.704 | 2026-12-21T15:00Z | Anthropic Takes 2.4% of Nasdaq-100 as Funds Must Buy $18.7B |
| GALA | SHORT | $720 | 0.000992555 | 0.000991 | $+1.13 | 0.00106203 | 2026-12-19T13:16Z | GALA Token Hit by Second Gala Games Hack in Four Months After 3.5B Tokens Minted |

## Latest calls

| time (UTC) | headline | market | dir | conf | exp move | result | read by |
|---|---|---|---|---|---|---|---|
| 12-19T13:03 | Tether's $6 billion loss on gold, bitcoin bets renew USDT reserve concerns | ETH | short | 0.55 | 3.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-19T13:03 | Tether's $6 billion loss on gold, bitcoin bets renew USDT reserve concerns | BTC | short | 0.55 | 2.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-19T12:21 | Fed’s Beth Hammack signals more rate hikes in 2027: What it could mean for job m | xyz:XYZ100 | short | 0.55 | 1.2% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-19T12:21 | Fed’s Beth Hammack signals more rate hikes in 2027: What it could mean for job m | xyz:SP500 | short | 0.55 | 1.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-19T12:21 | Iran says 2 oil tankers explode in Strait of Hormuz | xyz:CL | long | 0.60 | 2.5% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T12:21 | Iran says 2 oil tankers explode in Strait of Hormuz | xyz:BRENTOIL | long | 0.60 | 2.5% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T12:05 | A fire at an oil refinery has been reported in the Krasnodar Region | xyz:BRENTOIL | long | 0.60 | 1.5% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T12:00 | A Gala Games bridge exploit minted 3.5 billion GALA, and the attacker moved 2,97 | GALA | short | 0.70 | 5.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T11:45 | Gala Games Suffers $5.8 Million Hack, 3.5 Billion Tokens Illegally Minted | GALA | short | 0.75 | 10.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T11:39 | Gala Hacker Mints 3.5B Tokens and Sends $4.6M to Tornado Cash | GALA | short | 0.70 | 5.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T11:30 | Ilsky Refinery in Southern Russia May Be on Fire, NASA Data Show | xyz:CL | long | 0.60 | 2.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T11:30 | Ilsky Refinery in Southern Russia May Be on Fire, NASA Data Show | xyz:BRENTOIL | long | 0.60 | 2.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T11:28 | US Sanctions Two Indian Firms, Global Companies Over Iranian Oil Trade | xyz:CL | long | 0.60 | 2.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T11:28 | US Sanctions Two Indian Firms, Global Companies Over Iranian Oil Trade | xyz:BRENTOIL | long | 0.60 | 2.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T11:18 | Ethereum price jumps 10%: why ETH is leaving Bitcoin behind | ETH | long | 0.50 | 3.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |

Feeds: 41 of 43 have worked. Failing: CoinDesk (HTTPError: 429 Client Error: Too Many Requests for); Guardian Business (HTTPError: 403 Client Error: Forbidden for url: ht).

Liquid trade.xyz markets left out (not described in markets.py): xyz:SKHX ($266M/day), xyz:JPY ($6M/day), xyz:EUR ($5M/day), xyz:SMSN ($49M/day), xyz:SOFTBANK ($3M/day), xyz:JP225 ($1M/day), xyz:HYUNDAI ($2M/day), xyz:KIOXIA ($11M/day), xyz:PURRDAT ($4M/day), xyz:DRAM ($55M/day), xyz:CBRS ($10M/day), xyz:MINIMAX ($5M/day), xyz:BB ($9M/day), xyz:QNT ($2M/day), xyz:ZHIPU ($8M/day), xyz:STRC ($3M/day), xyz:BOT ($2M/day), xyz:GIGADEV ($2M/day), xyz:SHAZ ($3M/day), xyz:SKHY ($62M/day), xyz:CXMT ($11M/day), xyz:KORU ($33M/day), xyz:UNITREE ($12M/day), xyz:SOXL ($215M/day), xyz:BMNR ($1M/day), xyz:SNXX ($10M/day), xyz:MUU ($5M/day), xyz:PANW ($7M/day), xyz:SOXS ($14M/day), xyz:TQQQ ($2M/day).

Files: `trades.csv` (closed trades), `decisions.jsonl` (every reading with its headlines, the calls and the bot's actions), `events.log`.
