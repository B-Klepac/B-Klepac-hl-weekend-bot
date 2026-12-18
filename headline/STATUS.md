# Headline bot status

Updated 2026-12-18 21:10Z (Fri 16:10 NY) = Sat 19 Dec 08:10 Sydney. Paper trading only: no keys, no real orders.

Window for weekend of Fri 2026-12-18: reading headlines and opening trades 2026-12-18 21:00Z (Fri 16:00 NY) to 2026-12-20 23:00Z (Sun 18:00 NY) (Sat 19 Dec 08:00 Sydney to Mon 21 Dec 10:00 Sydney). Crypto closed by 2026-12-20 23:00Z (Sun 18:00 NY); stock/index/commodity trades held to 2026-12-21 15:00Z (Mon 10:00 NY). Now: **entry**.

Realized P&L: **$+5.91** on a $10,000 simulated account (since 2026-12-12T08:25 UTC).

This weekend: 18 new headlines queued, 0 waiting to be read, 5 readings, 91 markets tradable. Headlines are read by Google Gemini on its free tier: gemini-3.5-flash-lite reads each new batch within minutes, and when its reading would trade, gemini-4-hydrogen re-reads the batch and the bot acts on that.

Gemini requests used today, of the free daily allowance (resets Sat 19 Dec 19:00 Sydney, midnight Pacific): gemini-3.5-flash-lite 4/450, gemini-3.1-flash-lite 1/450, gemini-4-hydrogen 0/18, gemini-3.8-flash 0/18, gemini-3.6-flash 0/18; screen calls not re-read: 2 screen confidence below 0.70.

## P&L by weekend (Friday date)

| weekend | P&L |
|---|---|
| 2026-12-11 | $+5.91 |

## Open positions

None.

## Latest calls

| time (UTC) | headline | market | dir | conf | exp move | result | read by |
|---|---|---|---|---|---|---|---|
| 12-18T21:10 | CBO sees higher inflation, more rate hikes and almost jobless growth in 2027 | xyz:TLT | short | 0.55 | 0.8% | skip: confidence below 0.6 | gemini-3.1-flash-lite |
| 12-18T21:10 | CBO sees higher inflation, more rate hikes and almost jobless growth in 2027 | xyz:XYZ100 | short | 0.55 | 1.2% | skip: confidence below 0.6 | gemini-3.1-flash-lite |
| 12-18T21:10 | CBO sees higher inflation, more rate hikes and almost jobless growth in 2027 | xyz:SP500 | short | 0.55 | 1.0% | skip: confidence below 0.6 | gemini-3.1-flash-lite |
| 12-13T22:55 | US Fed’s Neel Kashkari denies signs that AI industry is a ‘complete bubble’ | xyz:XYZ100 | long | 0.52 | 0.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T22:53 | Mexico Echoes US in Playing Down Prospects for Trade Deal at G20 | xyz:SP500 | short | 0.55 | 0.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T22:38 | Chip-backed AI debt deals surpass $200bn | xyz:NVDA | short | 0.50 | 2.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T22:37 | US-China tech war expands to humanoid robots as Chinese companies dominate globa | xyz:XYZ100 | short | 0.55 | 0.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T22:37 | G20 Doral: Trump and Xi to Dine on Dec. 15; US Expected to Sign Trade Deal with  | xyz:SP500 | long | 0.60 | 0.5% | skip: expected move below 1.0% | gemini-3.5-flash-lite |
| 12-13T22:15 | Albanese Turns to AI Giants as Cyberattacks Batter Australia | xyz:NET | long | 0.55 | 1.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T21:50 | Why Is Cardano Worth Billions With Just $37 Million in DeFi? | ADA | short | 0.55 | 1.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T21:50 | Korea Crypto Trading Volume Halves Again as Legislation Stalls | xyz:EWY | short | 0.50 | 0.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T21:50 | Fed President Kashkari: ‘There’s No Use Case for Crypto’ | BTC | short | 0.55 | 1.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T21:34 | President Donald Trump says the Federal Reserve is ‘doing everything possible to | xyz:SP500 | short | 0.51 | 0.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T20:54 | Putin Announces Deployment of New ICBM Sarmat, Calls It World's Most Powerful | xyz:SP500 | short | 0.55 | 1.0% | skip: confidence below 0.6 | gemini-3.5-flash-lite |
| 12-13T20:32 | Iran says it downed US drone south of Qeshm Island | xyz:CL | long | 0.55 | 2.5% | skip: confidence below 0.6 | gemini-3.5-flash-lite |

Feeds: 41 of 43 have worked. Failing: CoinDesk (HTTPError: 429 Client Error: Too Many Requests for); Guardian Business (HTTPError: 403 Client Error: Forbidden for url: ht).

Liquid trade.xyz markets left out (not described in markets.py): xyz:SKHX ($266M/day), xyz:JPY ($6M/day), xyz:EUR ($5M/day), xyz:SMSN ($49M/day), xyz:SOFTBANK ($3M/day), xyz:JP225 ($1M/day), xyz:HYUNDAI ($2M/day), xyz:KIOXIA ($11M/day), xyz:PURRDAT ($4M/day), xyz:DRAM ($55M/day), xyz:CBRS ($10M/day), xyz:MINIMAX ($5M/day), xyz:BB ($9M/day), xyz:QNT ($2M/day), xyz:ZHIPU ($8M/day), xyz:STRC ($3M/day), xyz:BOT ($2M/day), xyz:GIGADEV ($2M/day), xyz:SHAZ ($3M/day), xyz:SKHY ($62M/day), xyz:CXMT ($11M/day), xyz:KORU ($33M/day), xyz:UNITREE ($12M/day), xyz:SOXL ($215M/day), xyz:BMNR ($1M/day), xyz:SNXX ($10M/day), xyz:MUU ($5M/day), xyz:PANW ($7M/day), xyz:SOXS ($14M/day), xyz:TQQQ ($2M/day).

Files: `trades.csv` (closed trades), `decisions.jsonl` (every reading with its headlines, the calls and the bot's actions), `events.log`.
