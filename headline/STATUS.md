# Headline bot status

Updated 2026-12-13 20:31Z (Sun 15:31 NY) = Mon 14 Dec 07:31 Sydney. Paper trading only: no keys, no real orders.

Window for weekend of Fri 2026-12-11: reading headlines and opening trades 2026-12-11 21:00Z (Fri 16:00 NY) to 2026-12-13 23:00Z (Sun 18:00 NY) (Sat 12 Dec 08:00 Sydney to Mon 14 Dec 10:00 Sydney). Crypto closed by 2026-12-13 23:00Z (Sun 18:00 NY); stock/index/commodity trades held to 2026-12-14 15:00Z (Mon 10:00 NY). Now: **entry**.

Realized P&L: **$+0.00** on a $10,000 simulated account (since 2026-12-12T08:25 UTC).

This weekend: 5550 new headlines queued, 0 waiting to be read, 414 readings, 85 markets tradable. Headlines are read by Google Gemini on its free tier: gemini-3.5-flash-lite reads each new batch within minutes, and when its reading would trade, gemini-4-hydrogen re-reads the batch and the bot acts on that.

Gemini requests used today, of the free daily allowance (resets Mon 14 Dec 19:00 Sydney, midnight Pacific): gemini-3.5-flash-lite 298/450, gemini-3.1-flash-lite 17/450, gemini-4-hydrogen 18/18, gemini-3.8-flash 18/18, gemini-3.6-flash 7/18 (daily limit reached).

## Open positions

| market | side | notional | entry | now | unrealized | stop | exit by | headline |
|---|---|---|---|---|---|---|---|---|
| xyz:BRENTOIL | LONG | $300 | 83.0241 | 83.1025 | $+0.28 | 80.5334 | 2026-12-14T15:00Z | Tanker struck by unknown projectile near Strait of Hormuz, UKMTO says |
| xyz:CL | LONG | $440 | 76.561 | 76.493 | $-0.39 | 74.647 | 2026-12-14T15:00Z | "Violating" supertanker explodes after hitting mines in Hormuz Strait: Iran's IRGC |

## Latest calls

| time (UTC) | headline | market | dir | conf | exp move | result | read by |
|---|---|---|---|---|---|---|---|
| 12-13T20:29 | ARK Invest sells another $6.9 million in Nvidia shares as stock slides | xyz:NVDA | short | 0.50 | 1.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T20:21 | Russia and Ukraine to Observe Holiday Ceasefire, Undertake Prisoner Exchange | xyz:BRENTOIL | short | 0.55 | 1.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T20:04 | U.S. Threatens to Raise Travel Alert for China to Win Prisoner Releases | xyz:SP500 | short | 0.55 | 0.8% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T19:39 | Xi Lands in Miami as the White House Lowers Expectations: What Can Trump and Chi | xyz:SP500 | long | 0.55 | 0.8% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T19:28 | Greer says a China trade truce isn’t a free pass on chips | xyz:NVDA | short | 0.55 | 1.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T19:28 | Biden-era commerce secretary accuses Lutnick of dereliction of duty on Nvidia | xyz:NVDA | short | 0.55 | 2.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T18:25 | Iraq says not planning to quit OPEC | xyz:BRENTOIL | long | 0.55 | 1.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T18:25 | Iraq Rules Out Leaving OPEC, Seeks Higher Oil Production Quota Amid War | xyz:CL | long | 0.55 | 1.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T17:55 | Fed Officials Signal More Rate Hikes as Inflation Persists | xyz:SP500 | short | 0.55 | 0.6% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T17:55 | Fed’s Kashkari reaffirms commitment to curbing inflation after rate hikes | xyz:SP500 | short | 0.55 | 0.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T17:29 | zkLend Attacker Says Phishing Site Took 2,930 Ether Through Tornado Cash | ETH | short | 0.55 | 1.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T17:06 | Code Clues Suggest Baidu Used Restricted Nvidia Chips to Train AI Model | xyz:NVDA | short | 0.55 | 2.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T16:35 | Defensive stock rally hinges on earnings outlook and AI sentiment: Goldman Sachs | xyz:SP500 | short | 0.50 | 0.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T16:22 | Nigeria Crude Oil Production Exceeds OPEC Quota in November 2026 | xyz:CL | short | 0.55 | 1.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T16:22 | Nigeria Crude Oil Production Exceeds OPEC Quota in November 2026 | xyz:BRENTOIL | short | 0.55 | 1.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |

Feeds: 41 of 43 have worked. Failing: CoinDesk (HTTPError: 429 Client Error: Too Many Requests for); Guardian Business (HTTPError: 403 Client Error: Forbidden for url: ht).

Liquid trade.xyz markets left out (not described in markets.py): xyz:SKHX ($109M/day), xyz:JPY ($2M/day), xyz:EUR ($3M/day), xyz:SMSN ($24M/day), xyz:SOFTBANK ($2M/day), xyz:KIOXIA ($5M/day), xyz:PURRDAT ($4M/day), xyz:DRAM ($39M/day), xyz:CBRS ($3M/day), xyz:MINIMAX ($7M/day), xyz:BB ($1M/day), xyz:ZHIPU ($1M/day), xyz:STRC ($3M/day), xyz:SKHY ($40M/day), xyz:CXMT ($4M/day), xyz:KORU ($21M/day), xyz:UNITREE ($2M/day), xyz:SOXL ($151M/day), xyz:SNXX ($6M/day), xyz:MUU ($4M/day), xyz:SOXS ($14M/day).

Files: `trades.csv` (closed trades), `decisions.jsonl` (every reading with its headlines, the calls and the bot's actions), `events.log`.
