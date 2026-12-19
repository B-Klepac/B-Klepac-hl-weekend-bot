# Headline bot status

Updated 2026-12-19 06:05Z (Sat 01:05 NY) = Sat 19 Dec 17:05 Sydney. Paper trading only: no keys, no real orders.

Window for weekend of Fri 2026-12-18: reading headlines and opening trades 2026-12-18 21:00Z (Fri 16:00 NY) to 2026-12-20 23:00Z (Sun 18:00 NY) (Sat 19 Dec 08:00 Sydney to Mon 21 Dec 10:00 Sydney). Crypto closed by 2026-12-20 23:00Z (Sun 18:00 NY); stock/index/commodity trades held to 2026-12-21 15:00Z (Mon 10:00 NY). Now: **entry**.

Realized P&L: **$+39.23** on a $10,000 simulated account (since 2026-12-12T08:25 UTC).

This weekend: 1864 new headlines queued, 0 waiting to be read, 190 readings, 91 markets tradable. Headlines are read by Google Gemini on its free tier: gemini-3.5-flash-lite reads each new batch within minutes, and when its reading would trade, gemini-4-hydrogen re-reads the batch and the bot acts on that.

Gemini requests used today, of the free daily allowance (resets Sat 19 Dec 19:00 Sydney, midnight Pacific): gemini-3.5-flash-lite 177/450, gemini-3.1-flash-lite 13/450, gemini-4-hydrogen 6/18, gemini-3.8-flash 3/18, gemini-3.6-flash 2/18; screen calls not re-read: 89 screen confidence below 0.70, 85 already holding this direction.

## P&L by weekend (Friday date)

| weekend | P&L |
|---|---|
| 2026-12-11 | $+5.91 |
| 2026-12-18 | $+33.32 |

## Open positions

| market | side | notional | entry | now | unrealized | stop | exit by | headline |
|---|---|---|---|---|---|---|---|---|
| xyz:NVDA | SHORT | $356 | 140.93 | 140.975 | $-0.11 | 143.044 | 2026-12-21T15:00Z | US Adds 47 Entities to Export Controls to Block Chip Diversions to China |
| xyz:SMH | SHORT | $300 | 469.715 | 472.23 | $-1.61 | 476.761 | 2026-12-21T15:00Z | US Adds 47 Entities to Export Controls to Block Chip Diversions to China |
| xyz:RKLB | LONG | $580 | 59.837 | 60.104 | $+2.59 | 58.0419 | 2026-12-21T15:00Z | Rocket Lab completes Iridium acquisition |
| xyz:BRENTOIL | LONG | $356 | 88.036 | 88.094 | $+0.23 | 85.8351 | 2026-12-21T15:00Z | Iran says 2nd tanker caught fire in Hormuz |
| xyz:CL | LONG | $356 | 80.958 | 81.03 | $+0.32 | 78.934 | 2026-12-21T15:00Z | Iran says 2nd tanker caught fire in Hormuz |
| xyz:ORCL | SHORT | $440 | 121.212 | 121.525 | $-1.13 | 123.637 | 2026-12-21T15:00Z | Oracle's New Mexico Power Timeline Slips Three Months as Analysts Rework Their Models |
| xyz:ANT | LONG | $440 | 154.9 | 154.995 | $+0.27 | 148.704 | 2026-12-21T15:00Z | Anthropic Takes 2.4% of Nasdaq-100 as Funds Must Buy $18.7B |

## Latest calls

| time (UTC) | headline | market | dir | conf | exp move | result | read by |
|---|---|---|---|---|---|---|---|
| 12-19T06:02 | DOJ tried to question Commerce official on role in Nvidia chip smuggling probe,  | xyz:NVDA | short | 0.60 | 1.5% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T06:01 | Drone attacks on Krasnodar and Rostov: fire at an oil refinery, 350 people evacu | xyz:CL | long | 0.65 | 2.5% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T06:01 | Drone attacks on Krasnodar and Rostov: fire at an oil refinery, 350 people evacu | xyz:BRENTOIL | long | 0.65 | 2.5% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T05:57 | Investigations deepen around Nvidia and Jensen Huang | xyz:NVDA | short | 0.60 | 2.5% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T05:56 | Two tankers catch fire in Hormuz after ignoring Iran’s warnings | xyz:BRENTOIL | long | 0.75 | 2.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T05:56 | OpenAI, Oracle’s Natural Gas Pipeline For Project Jupiter Data Center In New Mex | xyz:ORCL | short | 0.70 | 2.5% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T05:51 | Power station attacked in Saudi Arabia; Houthis claim wider strikes on Saudi ene | xyz:CL | long | 0.60 | 3.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T05:51 | Power station attacked in Saudi Arabia; Houthis claim wider strikes on Saudi ene | xyz:BRENTOIL | long | 0.60 | 3.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T05:40 | Anthropic Takes 2.4% of Nasdaq-100 as Funds Must Buy $18.7B | xyz:ANT | long | 0.65 | 4.0% | open | gemini-3.8-flash (re-read) |
| 12-19T05:35 | Nvidia makes GPU renters police chip use after Nov. 19 China rule | xyz:NVDA | short | 0.60 | 1.5% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T05:30 | Strait of Hormuz attacks drive oil tanker insurance premiums higher | xyz:CL | long | 0.60 | 2.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T05:30 | Oil prices rise in global markets | xyz:BRENTOIL | long | 0.60 | 2.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T05:30 | Senators Press Lutnick Over Nvidia Export Control Scandal | xyz:NVDA | short | 0.60 | 1.5% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T05:20 | US blacklists Megaspeed’s Indonesian unit and 46 others amid Nvidia chip crackdo | xyz:SMH | short | 0.70 | 1.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T05:20 | US blacklists Megaspeed’s Indonesian unit and 46 others amid Nvidia chip crackdo | xyz:NVDA | short | 0.70 | 1.5% | skip: already holding this direction | gemini-3.5-flash-lite |

Feeds: 41 of 43 have worked. Failing: CoinDesk (HTTPError: 429 Client Error: Too Many Requests for); Guardian Business (HTTPError: 403 Client Error: Forbidden for url: ht).

Liquid trade.xyz markets left out (not described in markets.py): xyz:SKHX ($266M/day), xyz:JPY ($6M/day), xyz:EUR ($5M/day), xyz:SMSN ($49M/day), xyz:SOFTBANK ($3M/day), xyz:JP225 ($1M/day), xyz:HYUNDAI ($2M/day), xyz:KIOXIA ($11M/day), xyz:PURRDAT ($4M/day), xyz:DRAM ($55M/day), xyz:CBRS ($10M/day), xyz:MINIMAX ($5M/day), xyz:BB ($9M/day), xyz:QNT ($2M/day), xyz:ZHIPU ($8M/day), xyz:STRC ($3M/day), xyz:BOT ($2M/day), xyz:GIGADEV ($2M/day), xyz:SHAZ ($3M/day), xyz:SKHY ($62M/day), xyz:CXMT ($11M/day), xyz:KORU ($33M/day), xyz:UNITREE ($12M/day), xyz:SOXL ($215M/day), xyz:BMNR ($1M/day), xyz:SNXX ($10M/day), xyz:MUU ($5M/day), xyz:PANW ($7M/day), xyz:SOXS ($14M/day), xyz:TQQQ ($2M/day).

Files: `trades.csv` (closed trades), `decisions.jsonl` (every reading with its headlines, the calls and the bot's actions), `events.log`.
