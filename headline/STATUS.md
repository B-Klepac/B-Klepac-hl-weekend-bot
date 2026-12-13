# Headline bot status

Updated 2026-12-13 15:43Z (Sun 10:43 NY) = Mon 14 Dec 02:43 Sydney. Paper trading only: no keys, no real orders.

Window for weekend of Fri 2026-12-11: reading headlines and opening trades 2026-12-11 21:00Z (Fri 16:00 NY) to 2026-12-13 23:00Z (Sun 18:00 NY) (Sat 12 Dec 08:00 Sydney to Mon 14 Dec 10:00 Sydney). Crypto closed by 2026-12-13 23:00Z (Sun 18:00 NY); stock/index/commodity trades held to 2026-12-14 15:00Z (Mon 10:00 NY). Now: **entry**.

Realized P&L: **$+0.00** on a $10,000 simulated account (since 2026-12-12T08:25 UTC).

This weekend: 4854 new headlines queued, 0 waiting to be read, 277 readings, 85 markets tradable. Headlines are read by Google Gemini on its free tier: gemini-3.5-flash-lite reads each new batch within minutes, and when its reading would trade, gemini-4-hydrogen re-reads the batch and the bot acts on that.

Gemini requests used today, of the free daily allowance (resets Mon 14 Dec 19:00 Sydney, midnight Pacific): gemini-3.5-flash-lite 165/450, gemini-3.1-flash-lite 13/450, gemini-4-hydrogen 18/18, gemini-3.8-flash 18/18, gemini-3.6-flash 6/18.

## Open positions

| market | side | notional | entry | now | unrealized | stop | exit by | headline |
|---|---|---|---|---|---|---|---|---|
| xyz:BRENTOIL | LONG | $300 | 83.0241 | 83.0505 | $+0.10 | 80.5334 | 2026-12-14T15:00Z | Tanker struck by unknown projectile near Strait of Hormuz, UKMTO says |
| xyz:CL | LONG | $440 | 76.561 | 76.521 | $-0.23 | 74.647 | 2026-12-14T15:00Z | "Violating" supertanker explodes after hitting mines in Hormuz Strait: Iran's IRGC |

## Latest calls

| time (UTC) | headline | market | dir | conf | exp move | result | read by |
|---|---|---|---|---|---|---|---|
| 12-13T15:37 | IRGC Navy reports explosion at fifth tanker in Hormuz Sunday | xyz:CL | long | 0.75 | 2.5% | skip: already holding this direction | gemini-3.6-flash (re-read) |
| 12-13T15:37 | IRGC Navy reports explosion at fifth tanker in Hormuz Sunday | xyz:BRENTOIL | long | 0.75 | 2.5% | skip: already holding this direction | gemini-3.6-flash (re-read) |
| 12-13T15:26 | Indications that Fed interest-rate policy is already choking off economic growth | xyz:SP500 | short | 0.50 | 1.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T15:13 | Micron may be set to supplant Nvidia as top profit grower among S&P 500 | xyz:NVDA | short | 0.52 | 1.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T15:13 | Micron may be set to supplant Nvidia as top profit grower among S&P 500 | xyz:MU | long | 0.55 | 2.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T15:07 | Senate May Call Rubio and Bessent to Testify on Nvidia Scandal as Lutnick Faces  | xyz:XYZ100 | short | 0.52 | 1.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T15:07 | Senate May Call Rubio and Bessent to Testify on Nvidia Scandal as Lutnick Faces  | xyz:NVDA | short | 0.55 | 2.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T15:04 | Microsoft Director Sean McKenna Accepts Voluntary Exit Offer and Retires After 2 | xyz:MSFT | short | 0.50 | 1.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T14:19 | Video | Tesla-SpaceX Merger Called Off, Mahindra XEV 9e Stiluxe & Beats 360 Revi | xyz:SPCX | long | 0.50 | 1.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T14:19 | Video | Tesla-SpaceX Merger Called Off, Mahindra XEV 9e Stiluxe & Beats 360 Revi | xyz:TSLA | long | 0.50 | 1.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T14:19 | Deleted GitHub posts suggest Baidu trained AI on restricted Nvidia chips | xyz:BIDU | short | 0.55 | 2.0% | skip: not in the market list | gemini-3.5-flash-lite |
| 12-13T14:19 | Deleted GitHub posts suggest Baidu trained AI on restricted Nvidia chips | xyz:NVDA | short | 0.55 | 1.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T14:13 | Crude oil prices may remain under pressure as supply surplus concerns outweigh g | xyz:BRENTOIL | short | 0.50 | 2.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T14:09 | Burns Warns Chip Curbs Could Trigger China Retaliation | xyz:NVDA | short | 0.55 | 2.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T13:35 | Strategy’s Bitcoin tracker post may point to a future purchase, but does not con | xyz:MSTR | short | 0.50 | 1.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |

Feeds: 41 of 43 have worked. Failing: CoinDesk (HTTPError: 429 Client Error: Too Many Requests for); Decrypt (ReadTimeout: HTTPSConnectionPool(host='decrypt.co'); Guardian Business (HTTPError: 403 Client Error: Forbidden for url: ht).

Liquid trade.xyz markets left out (not described in markets.py): xyz:SKHX ($109M/day), xyz:JPY ($2M/day), xyz:EUR ($3M/day), xyz:SMSN ($24M/day), xyz:SOFTBANK ($2M/day), xyz:KIOXIA ($5M/day), xyz:PURRDAT ($4M/day), xyz:DRAM ($39M/day), xyz:CBRS ($3M/day), xyz:MINIMAX ($7M/day), xyz:BB ($1M/day), xyz:ZHIPU ($1M/day), xyz:STRC ($3M/day), xyz:SKHY ($40M/day), xyz:CXMT ($4M/day), xyz:KORU ($21M/day), xyz:UNITREE ($2M/day), xyz:SOXL ($151M/day), xyz:SNXX ($6M/day), xyz:MUU ($4M/day), xyz:SOXS ($14M/day).

Files: `trades.csv` (closed trades), `decisions.jsonl` (every reading with its headlines, the calls and the bot's actions), `events.log`.
