# Headline bot status

Updated 2026-12-19 10:10Z (Sat 05:10 NY) = Sat 19 Dec 21:10 Sydney. Paper trading only: no keys, no real orders.

Window for weekend of Fri 2026-12-18: reading headlines and opening trades 2026-12-18 21:00Z (Fri 16:00 NY) to 2026-12-20 23:00Z (Sun 18:00 NY) (Sat 19 Dec 08:00 Sydney to Mon 21 Dec 10:00 Sydney). Crypto closed by 2026-12-20 23:00Z (Sun 18:00 NY); stock/index/commodity trades held to 2026-12-21 15:00Z (Mon 10:00 NY). Now: **entry**.

Realized P&L: **$+39.23** on a $10,000 simulated account (since 2026-12-12T08:25 UTC).

This weekend: 2552 new headlines queued, 0 waiting to be read, 284 readings, 91 markets tradable. Headlines are read by Google Gemini on its free tier: gemini-3.5-flash-lite reads each new batch within minutes, and when its reading would trade, gemini-4-hydrogen re-reads the batch and the bot acts on that.

Gemini requests used today, of the free daily allowance (resets Sun 20 Dec 19:00 Sydney, midnight Pacific): gemini-3.5-flash-lite 36/450, gemini-3.1-flash-lite 4/450, gemini-4-hydrogen 0/18, gemini-3.8-flash 1/18, gemini-3.6-flash 0/18; screen calls not re-read: 18 already holding this direction, 12 screen confidence below 0.70.

## P&L by weekend (Friday date)

| weekend | P&L |
|---|---|
| 2026-12-11 | $+5.91 |
| 2026-12-18 | $+33.32 |

## Open positions

| market | side | notional | entry | now | unrealized | stop | exit by | headline |
|---|---|---|---|---|---|---|---|---|
| xyz:NVDA | SHORT | $356 | 140.93 | 141.405 | $-1.20 | 143.044 | 2026-12-21T15:00Z | US Adds 47 Entities to Export Controls to Block Chip Diversions to China |
| xyz:SMH | SHORT | $300 | 469.715 | 472.57 | $-1.82 | 476.761 | 2026-12-21T15:00Z | US Adds 47 Entities to Export Controls to Block Chip Diversions to China |
| xyz:RKLB | LONG | $580 | 59.837 | 60.0565 | $+2.13 | 58.0419 | 2026-12-21T15:00Z | Rocket Lab completes Iridium acquisition |
| xyz:BRENTOIL | LONG | $356 | 88.036 | 88.031 | $-0.02 | 85.8351 | 2026-12-21T15:00Z | Iran says 2nd tanker caught fire in Hormuz |
| xyz:CL | LONG | $356 | 80.958 | 80.981 | $+0.10 | 78.934 | 2026-12-21T15:00Z | Iran says 2nd tanker caught fire in Hormuz |
| xyz:ORCL | SHORT | $440 | 121.212 | 121.265 | $-0.19 | 123.637 | 2026-12-21T15:00Z | Oracle's New Mexico Power Timeline Slips Three Months as Analysts Rework Their Models |
| xyz:ANT | LONG | $440 | 154.9 | 153.805 | $-3.11 | 148.704 | 2026-12-21T15:00Z | Anthropic Takes 2.4% of Nasdaq-100 as Funds Must Buy $18.7B |
| GALA | SHORT | $720 | 0.000992555 | 0.000998 | $-3.95 | 0.00106203 | 2026-12-19T13:16Z | GALA Token Hit by Second Gala Games Hack in Four Months After 3.5B Tokens Minted |

## Latest calls

| time (UTC) | headline | market | dir | conf | exp move | result | read by |
|---|---|---|---|---|---|---|---|
| 12-19T10:06 | Trump gives Iran a 10-day timeline in Board of Peace meeting on whether he'll co | xyz:CL | long | 0.60 | 3.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T10:06 | Trump gives Iran a 10-day timeline in Board of Peace meeting on whether he'll co | xyz:BRENTOIL | long | 0.60 | 3.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T10:06 | Trump says he settled cabinet dispute over Nvidia chips | xyz:NVDA | long | 0.55 | 2.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-19T09:57 | Iran warns of strict monitoring of oil transfers in Strait of Hormuz | xyz:BRENTOIL | long | 0.65 | 3.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T09:57 | Trump labels Taiwan chips ‘made in China’ amid Nvidia row | xyz:NVDA | short | 0.60 | 2.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T09:50 | Oil Tanker Strikes Naval Mine in Strait of Hormuz, Catches Fire After Powerful E | xyz:CL | long | 0.65 | 2.5% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T09:50 | Oil Tanker Strikes Naval Mine in Strait of Hormuz, Catches Fire After Powerful E | xyz:BRENTOIL | long | 0.65 | 2.5% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T09:45 | IRGC: Two 'violating' oil tankers exploded in Hormuz | xyz:BRENTOIL | long | 0.60 | 2.0% | skip: already holding this direction | gemini-3.1-flash-lite |
| 12-19T09:45 | Shafaq News..IRGC: Two tankers hit mines in Hormuz | xyz:CL | long | 0.70 | 3.5% | skip: already holding this direction | gemini-3.1-flash-lite |
| 12-19T09:45 | Shafaq News..IRGC: Two tankers hit mines in Hormuz | xyz:BRENTOIL | long | 0.70 | 3.5% | skip: already holding this direction | gemini-3.1-flash-lite |
| 12-19T09:45 | Taiwan looks into 12 entities listed for US export restrictions | xyz:SMH | short | 0.60 | 2.0% | skip: already holding this direction | gemini-3.1-flash-lite |
| 12-19T09:23 | Nearly 100 Nvidia AI chips were stolen from a Foxconn factory. | xyz:NVDA | short | 0.55 | 1.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-19T09:18 | Iran touts AI drone upgrade as it renews threats over Strait of Hormuz | xyz:CL | long | 0.60 | 2.0% | skip: already holding this direction | gemini-3.1-flash-lite |
| 12-19T09:18 | Iran touts AI drone upgrade as it renews threats over Strait of Hormuz | xyz:BRENTOIL | long | 0.60 | 2.0% | skip: already holding this direction | gemini-3.1-flash-lite |
| 12-19T09:14 | As tensions escalate in the Strait of Hormuz, US and Iran both fire at ships | xyz:CL | long | 0.70 | 3.0% | skip: already holding this direction | gemini-3.5-flash-lite |

Feeds: 41 of 43 have worked. Failing: CoinDesk (HTTPError: 429 Client Error: Too Many Requests for); Guardian Business (HTTPError: 403 Client Error: Forbidden for url: ht).

Liquid trade.xyz markets left out (not described in markets.py): xyz:SKHX ($266M/day), xyz:JPY ($6M/day), xyz:EUR ($5M/day), xyz:SMSN ($49M/day), xyz:SOFTBANK ($3M/day), xyz:JP225 ($1M/day), xyz:HYUNDAI ($2M/day), xyz:KIOXIA ($11M/day), xyz:PURRDAT ($4M/day), xyz:DRAM ($55M/day), xyz:CBRS ($10M/day), xyz:MINIMAX ($5M/day), xyz:BB ($9M/day), xyz:QNT ($2M/day), xyz:ZHIPU ($8M/day), xyz:STRC ($3M/day), xyz:BOT ($2M/day), xyz:GIGADEV ($2M/day), xyz:SHAZ ($3M/day), xyz:SKHY ($62M/day), xyz:CXMT ($11M/day), xyz:KORU ($33M/day), xyz:UNITREE ($12M/day), xyz:SOXL ($215M/day), xyz:BMNR ($1M/day), xyz:SNXX ($10M/day), xyz:MUU ($5M/day), xyz:PANW ($7M/day), xyz:SOXS ($14M/day), xyz:TQQQ ($2M/day).

Files: `trades.csv` (closed trades), `decisions.jsonl` (every reading with its headlines, the calls and the bot's actions), `events.log`.
