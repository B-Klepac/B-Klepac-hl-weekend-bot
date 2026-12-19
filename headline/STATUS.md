# Headline bot status

Updated 2026-12-19 03:16Z (Fri 22:16 NY) = Sat 19 Dec 14:16 Sydney. Paper trading only: no keys, no real orders.

Window for weekend of Fri 2026-12-18: reading headlines and opening trades 2026-12-18 21:00Z (Fri 16:00 NY) to 2026-12-20 23:00Z (Sun 18:00 NY) (Sat 19 Dec 08:00 Sydney to Mon 21 Dec 10:00 Sydney). Crypto closed by 2026-12-20 23:00Z (Sun 18:00 NY); stock/index/commodity trades held to 2026-12-21 15:00Z (Mon 10:00 NY). Now: **entry**.

Realized P&L: **$+5.91** on a $10,000 simulated account (since 2026-12-12T08:25 UTC).

This weekend: 1285 new headlines queued, 0 waiting to be read, 144 readings, 91 markets tradable. Headlines are read by Google Gemini on its free tier: gemini-3.5-flash-lite reads each new batch within minutes, and when its reading would trade, gemini-4-hydrogen re-reads the batch and the bot acts on that.

Gemini requests used today, of the free daily allowance (resets Sat 19 Dec 19:00 Sydney, midnight Pacific): gemini-3.5-flash-lite 133/450, gemini-3.1-flash-lite 11/450, gemini-4-hydrogen 6/18, gemini-3.8-flash 1/18, gemini-3.6-flash 1/18; screen calls not re-read: 68 screen confidence below 0.70, 52 already holding this direction.

## P&L by weekend (Friday date)

| weekend | P&L |
|---|---|
| 2026-12-11 | $+5.91 |

## Open positions

| market | side | notional | entry | now | unrealized | stop | exit by | headline |
|---|---|---|---|---|---|---|---|---|
| xyz:NVDA | SHORT | $356 | 140.93 | 141.175 | $-0.62 | 143.044 | 2026-12-21T15:00Z | US Adds 47 Entities to Export Controls to Block Chip Diversions to China |
| xyz:SMH | SHORT | $300 | 469.715 | 472.865 | $-2.01 | 476.761 | 2026-12-21T15:00Z | US Adds 47 Entities to Export Controls to Block Chip Diversions to China |
| TAO | LONG | $300 | 163.526 | 170.03 | $+11.93 | 159.438 | 2026-12-19T05:36Z | Bittensor upgrades to quantum-resistant signatures with emergency ‘kill switch’ |
| xyz:RKLB | LONG | $580 | 59.837 | 60.0275 | $+1.85 | 58.0419 | 2026-12-21T15:00Z | Rocket Lab completes Iridium acquisition |
| GALA | SHORT | $440 | 0.00100191 | 0.000963 | $+17.09 | 0.00104199 | 2026-12-19T03:58Z | GALA Exploit Alert: Uniswap, Aave and Curve Tokens Reportedly Stolen |
| xyz:BRENTOIL | LONG | $356 | 88.036 | 88.0195 | $-0.07 | 85.8351 | 2026-12-21T15:00Z | Iran says 2nd tanker caught fire in Hormuz |
| xyz:CL | LONG | $356 | 80.958 | 80.95 | $-0.04 | 78.934 | 2026-12-21T15:00Z | Iran says 2nd tanker caught fire in Hormuz |

## Latest calls

| time (UTC) | headline | market | dir | conf | exp move | result | read by |
|---|---|---|---|---|---|---|---|
| 12-19T03:12 | Washington Moves to Wire an Off Switch Into Nvidia's AI Chips as Senate Pressure | xyz:SMH | short | 0.60 | 1.5% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T03:12 | Washington Moves to Wire an Off Switch Into Nvidia's AI Chips as Senate Pressure | xyz:NVDA | short | 0.60 | 2.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T03:07 | Nvidia 10-Q Reveals Federal Probes, Warns Export Fines Could Be Material | xyz:SMH | short | 0.60 | 1.5% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T03:07 | Nvidia 10-Q Reveals Federal Probes, Warns Export Fines Could Be Material | xyz:NVDA | short | 0.65 | 2.5% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T03:07 | US Adds Megaspeed International Indonesia to Entity List: 5 outlets compared | xyz:SMH | short | 0.60 | 1.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T03:07 | US Adds Megaspeed International Indonesia to Entity List: 5 outlets compared | xyz:NVDA | short | 0.60 | 1.5% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T02:56 | Trump again says he wants to fire Fed Governor Lisa Cook, Bloomberg reports | xyz:SP500 | short | 0.52 | 0.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-19T02:56 | Nigeria’s Crude Oil Production Drops to 1.542m bpd in October – OPEC | xyz:CL | long | 0.55 | 1.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-19T02:56 | Nigeria’s Crude Oil Production Drops to 1.542m bpd in October – OPEC | xyz:BRENTOIL | long | 0.55 | 1.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-19T02:47 | Widening Cracks Threaten AI-Driven Fundraising Boom in Taiwan | xyz:SMH | short | 0.60 | 1.5% | skip: already holding this direction | gemini-3.1-flash-lite |
| 12-19T02:35 | Iran reports another oil tanker striking sea mine in Strait of Hormuz | xyz:BRENTOIL | long | 0.60 | 1.5% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T02:35 | Iranian Attacks on Tankers Raise Global Oil Price Concerns | xyz:CL | long | 0.60 | 2.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T02:35 | Iranian Attacks on Tankers Raise Global Oil Price Concerns | xyz:BRENTOIL | long | 0.60 | 2.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T02:30 | RKLB, IRDM Stocks Edge Higher After FCC Clears Rocket Lab's $8B Iridium Takeover | xyz:RKLB | long | 0.70 | 2.0% | skip: already holding this direction | gemini-3.5-flash-lite |
| 12-19T02:25 | Iran says two oil tankers hit naval mines in Strait of Hormuz | xyz:CL | long | 0.65 | 2.5% | skip: already holding this direction | gemini-3.5-flash-lite |

Feeds: 41 of 43 have worked. Failing: CoinDesk (HTTPError: 429 Client Error: Too Many Requests for); Guardian Business (HTTPError: 403 Client Error: Forbidden for url: ht).

Liquid trade.xyz markets left out (not described in markets.py): xyz:SKHX ($266M/day), xyz:JPY ($6M/day), xyz:EUR ($5M/day), xyz:SMSN ($49M/day), xyz:SOFTBANK ($3M/day), xyz:JP225 ($1M/day), xyz:HYUNDAI ($2M/day), xyz:KIOXIA ($11M/day), xyz:PURRDAT ($4M/day), xyz:DRAM ($55M/day), xyz:CBRS ($10M/day), xyz:MINIMAX ($5M/day), xyz:BB ($9M/day), xyz:QNT ($2M/day), xyz:ZHIPU ($8M/day), xyz:STRC ($3M/day), xyz:BOT ($2M/day), xyz:GIGADEV ($2M/day), xyz:SHAZ ($3M/day), xyz:SKHY ($62M/day), xyz:CXMT ($11M/day), xyz:KORU ($33M/day), xyz:UNITREE ($12M/day), xyz:SOXL ($215M/day), xyz:BMNR ($1M/day), xyz:SNXX ($10M/day), xyz:MUU ($5M/day), xyz:PANW ($7M/day), xyz:SOXS ($14M/day), xyz:TQQQ ($2M/day).

Files: `trades.csv` (closed trades), `decisions.jsonl` (every reading with its headlines, the calls and the bot's actions), `events.log`.
