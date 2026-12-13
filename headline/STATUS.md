# Headline bot status

Updated 2026-12-13 06:50Z (Sun 01:50 NY) = Sun 13 Dec 17:50 Sydney. Paper trading only: no keys, no real orders.

Window for weekend of Fri 2026-12-11: reading headlines and opening trades 2026-12-11 21:00Z (Fri 16:00 NY) to 2026-12-13 23:00Z (Sun 18:00 NY) (Sat 12 Dec 08:00 Sydney to Mon 14 Dec 10:00 Sydney). Crypto closed by 2026-12-13 23:00Z (Sun 18:00 NY); stock/index/commodity trades held to 2026-12-14 15:00Z (Mon 10:00 NY). Now: **entry**.

Realized P&L: **$+0.00** on a $10,000 simulated account (since 2026-12-12T08:25 UTC).

This weekend: 3487 new headlines queued, 0 waiting to be read, 84 readings, 85 markets tradable. Headlines are read by Google Gemini on its free tier: gemini-3.5-flash-lite reads each new batch within minutes, and when its reading would trade, gemini-4-hydrogen re-reads the batch and the bot acts on that.

Gemini requests used today, of the free daily allowance (resets Sun 13 Dec 19:00 Sydney, midnight Pacific): gemini-3.5-flash-lite 61/450, gemini-3.1-flash-lite 6/450, gemini-4-hydrogen 18/18, gemini-3.8-flash 0/18, gemini-3.6-flash 0/18.

## Open positions

| market | side | notional | entry | now | unrealized | stop | exit by | headline |
|---|---|---|---|---|---|---|---|---|
| xyz:BRENTOIL | LONG | $300 | 83.0241 | 83.0795 | $+0.20 | 80.5334 | 2026-12-14T15:00Z | Tanker struck by unknown projectile near Strait of Hormuz, UKMTO says |
| xyz:CL | LONG | $440 | 76.561 | 76.572 | $+0.06 | 74.647 | 2026-12-14T15:00Z | "Violating" supertanker explodes after hitting mines in Hormuz Strait: Iran's IRGC |

## Latest calls

| time (UTC) | headline | market | dir | conf | exp move | result | read by |
|---|---|---|---|---|---|---|---|
| 12-13T06:33 | Live - Houthis claim Saudi pipeline attack, Iran extends strikes to UAE's Fujair | xyz:CL | long | 0.65 | 2.5% | skip: already holding this direction | gemini-4-hydrogen (re-read) |
| 12-13T06:33 | Live - Houthis claim Saudi pipeline attack, Iran extends strikes to UAE's Fujair | xyz:BRENTOIL | long | 0.65 | 2.5% | skip: already holding this direction | gemini-4-hydrogen (re-read) |
| 12-13T06:27 | AI boom drives record rise in computer prices | xyz:XYZ100 | long | 0.55 | 0.8% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T06:18 | Ethereum Stablecoin Share Hits Record-Low 46% as Tron Gains About $16.2B | ETH | short | 0.55 | 2.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T06:02 | AstraZeneca Nears Nearly $10 Billion Deal to Acquire Rhythm Pharmaceuticals, Fin | xyz:SP500 | long | 0.50 | 0.2% | skip: confidence below 0.6 | gemini-3.1-flash-lite |
| 12-13T04:48 | Iraq, Turkey sign deal to transport 750,000 bpd of oil through Ceyhan Port | xyz:CL | short | 0.58 | 1.5% | skip: confidence below 0.6 | gemini-4-hydrogen (re-read) |
| 12-13T04:48 | Iraq, Turkey sign deal to transport 750,000 bpd of oil through Ceyhan Port | xyz:BRENTOIL | short | 0.58 | 1.5% | skip: confidence below 0.6 | gemini-4-hydrogen (re-read) |
| 12-13T04:32 | Ukraine war briefing: Putin agrees to holiday ceasefire and prisoner swap in ‘co | xyz:SP500 | long | 0.60 | 0.8% | skip: expected move below 1.0% | gemini-3.5-flash-lite |
| 12-13T03:50 | "Violating" supertanker explodes after hitting mines in Hormuz Strait: Iran's IR | xyz:CL | long | 0.65 | 2.5% | open | gemini-4-hydrogen (re-read) |
| 12-13T03:50 | "Violating" supertanker explodes after hitting mines in Hormuz Strait: Iran's IR | xyz:BRENTOIL | long | 0.65 | 2.5% | skip: already holding this direction | gemini-4-hydrogen (re-read) |
| 12-13T03:18 | Eric Trump’s Estimated Net Worth Falls 80% to About $270 Million | TRUMP | short | 0.50 | 3.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T03:18 | Huawei's Ascend AI Chip Shipments Top 1 Million; Targets 10x Revenue Growth in F | xyz:NVDA | short | 0.55 | 1.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T03:13 | China Hits Historic $1.16 Trillion Trade Surplus as AI Boom Fuels Exports | xyz:XYZ100 | long | 0.55 | 0.7% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T03:13 | Inflation: Barkin Warns; Goolsbee Supports Rate Hike | 12 Dec 2026 | xyz:SP500 | short | 0.55 | 0.8% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T03:04 | Behind Xi’s Purge of Shanghai Boss: Clashes Over AI Policy | xyz:BABA | short | 0.55 | 2.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |

Feeds: 41 of 43 have worked. Failing: CoinDesk (HTTPError: 429 Client Error: Too Many Requests for); Guardian Business (HTTPError: 403 Client Error: Forbidden for url: ht).

Liquid trade.xyz markets left out (not described in markets.py): xyz:SKHX ($109M/day), xyz:JPY ($2M/day), xyz:EUR ($3M/day), xyz:SMSN ($24M/day), xyz:SOFTBANK ($2M/day), xyz:KIOXIA ($5M/day), xyz:PURRDAT ($4M/day), xyz:DRAM ($39M/day), xyz:CBRS ($3M/day), xyz:MINIMAX ($7M/day), xyz:BB ($1M/day), xyz:ZHIPU ($1M/day), xyz:STRC ($3M/day), xyz:SKHY ($40M/day), xyz:CXMT ($4M/day), xyz:KORU ($21M/day), xyz:UNITREE ($2M/day), xyz:SOXL ($151M/day), xyz:SNXX ($6M/day), xyz:MUU ($4M/day), xyz:SOXS ($14M/day).

Files: `trades.csv` (closed trades), `decisions.jsonl` (every reading with its headlines, the calls and the bot's actions), `events.log`.
