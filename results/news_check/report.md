# News check backtest (stand-in reading), 2026-12-13

crypto_shock trades from 01 Jul 2026 (results/trades_crypto_shock.csv): 72 trades on 17 weekends, 45 fades of a drop and 27 of a jump. News check settings from config.py: calls at confidence >= 0.6 on the same coin or BTC, in the shock's direction, on headlines from 2 h before the shock bar opened, read before the decision.

Stand-in reading: 29 sheets (overlapping shock windows read once), 2,408 headlines; 13 calls on 10 sheets, 0 of them at >= 0.6.

## At the configured bar (0.6)

| trades | n | avg net bps | win rate | total bps | t |
|---|---|---|---|---|---|
| all | 72 | +42 | 58% | +3,059 | 1.15 |
| kept (no news) | 72 | +42 | 58% | +3,059 | 1.15 |
| skipped (news behind the move) | 0 | | | | |

Weekends: 17 traded; up 13 without the check, 13 with it (weekend sums: +3,059 bps -> +3,059 bps).

Skipped trades: none.

## Sensitivity: the same calls with the bar at 0.55

What the check would have done with a bolder reader or a lower bar. The headline bot's quick screening model
makes most calls at this level, unconfirmed by the stronger model, so a lower bar also lets weaker calls stop fades.

| trades | n | avg net bps | win rate | total bps | t |
|---|---|---|---|---|---|
| all | 72 | +42 | 58% | +3,059 | 1.15 |
| kept (no news) | 63 | +79 | 63% | +5,008 | 2.05 |
| skipped (news behind the move) | 9 | -217 | 22% | -1,950 | -2.96 |

Weekends: 17 traded; up 13 without the check, 12 with it (weekend sums: +3,059 bps -> +5,008 bps).

The skipped trades come from 4 news calls (trades on the same news are not independent; the largest group is 5 trades, -1,696 bps).

| shock bar (UTC) | coin | fade | net bps | exit | call |
|---|---|---|---|---|---|
| 2026-12-04 22:00 | BTC | long | -376 | stop | BTC short 0.55: China was behind hacks on U.S. agencies using AI – report |
| 2026-12-05 00:00 | BTC | long | -400 | stop | BTC short 0.55: Arab News | Google, Mozilla move to ditch widely used cryptographic standard after NSA warning |
| 2026-10-17 21:00 | ETH | long | +169 | time | BTC short 0.55: MSCI Adopts Rules That Could Exclude Strategy |
| 2026-12-04 22:00 | ETH | long | -334 | stop | BTC short 0.55: China was behind hacks on U.S. agencies using AI – report |
| 2026-08-08 03:00 | SOL | short | -151 | stop | BTC long 0.55: Putin Signs Russia's First Crypto Law: Trading Is Legal, Payments Stay Banned |
| 2026-12-04 21:00 | SOL | long | -356 | stop | BTC short 0.55: China was behind hacks on U.S. agencies using AI – report |
| 2026-12-04 22:00 | XRP | long | -297 | stop | BTC short 0.55: China was behind hacks on U.S. agencies using AI – report |
| 2026-10-17 21:00 | DOGE | long | +128 | time | BTC short 0.55: MSCI Adopts Rules That Could Exclude Strategy |
| 2026-12-04 22:00 | DOGE | long | -333 | stop | BTC short 0.55: China was behind hacks on U.S. agencies using AI – report |

## Index calls too (the first version of the check), bar at 0.55

Counting calls on xyz:SP500 and xyz:XYZ100 (war, tariff and other macro news) as news behind a crypto move.

| trades | n | avg net bps | win rate | total bps | t |
|---|---|---|---|---|---|
| all | 72 | +42 | 58% | +3,059 | 1.15 |
| kept (no news) | 55 | +44 | 62% | +2,395 | 1.20 |
| skipped (news behind the move) | 17 | +39 | 47% | +664 | 0.37 |

Weekends: 17 traded; up 13 without the check, 10 with it (weekend sums: +3,059 bps -> +2,395 bps).

The skipped trades come from 7 news calls (trades on the same news are not independent; the largest group is 5 trades, -1,696 bps).

| shock bar (UTC) | coin | fade | net bps | exit | call |
|---|---|---|---|---|---|
| 2026-11-21 03:00 | BTC | long | +548 | time | xyz:SP500 short 0.55: Ukraine war briefing: European leaders react with anger and alarm after Russian missiles crash in  |
| 2026-12-04 22:00 | BTC | long | -376 | stop | BTC short 0.55: China was behind hacks on U.S. agencies using AI – report |
| 2026-12-05 00:00 | BTC | long | -400 | stop | BTC short 0.55: Arab News | Google, Mozilla move to ditch widely used cryptographic standard after NSA warning |
| 2026-07-11 23:00 | ETH | long | +76 | time | xyz:SP500 short 0.55: Iran and US to continue talks, but ceasefire is 'OVER,' Trump says |
| 2026-10-17 21:00 | ETH | long | +169 | time | BTC short 0.55: MSCI Adopts Rules That Could Exclude Strategy |
| 2026-11-21 03:00 | ETH | long | +703 | time | xyz:SP500 short 0.55: Ukraine war briefing: European leaders react with anger and alarm after Russian missiles crash in  |
| 2026-12-04 22:00 | ETH | long | -334 | stop | BTC short 0.55: China was behind hacks on U.S. agencies using AI – report |
| 2026-08-08 03:00 | SOL | short | -151 | stop | BTC long 0.55: Putin Signs Russia's First Crypto Law: Trading Is Legal, Payments Stay Banned |
| 2026-11-21 03:00 | SOL | long | +611 | time | xyz:SP500 short 0.55: Ukraine war briefing: European leaders react with anger and alarm after Russian missiles crash in  |
| 2026-12-04 21:00 | SOL | long | -356 | stop | BTC short 0.55: China was behind hacks on U.S. agencies using AI – report |
| 2026-11-21 03:00 | HYPE | long | +653 | time | xyz:SP500 short 0.55: Ukraine war briefing: European leaders react with anger and alarm after Russian missiles crash in  |
| 2026-08-22 05:00 | XRP | long | -544 | stop | xyz:SP500 short 0.55: US is set to impose 50% tariffs on $20 billion worth of Canadian products |
| 2026-12-04 22:00 | XRP | long | -297 | stop | BTC short 0.55: China was behind hacks on U.S. agencies using AI – report |
| 2026-07-11 23:00 | DOGE | long | -3 | time | xyz:SP500 short 0.55: Iran and US to continue talks, but ceasefire is 'OVER,' Trump says |
| 2026-10-17 21:00 | DOGE | long | +128 | time | BTC short 0.55: MSCI Adopts Rules That Could Exclude Strategy |
| 2026-11-21 03:00 | DOGE | long | +570 | time | xyz:SP500 short 0.55: Ukraine war briefing: European leaders react with anger and alarm after Russian missiles crash in  |
| 2026-12-04 22:00 | DOGE | long | -333 | stop | BTC short 0.55: China was behind hacks on U.S. agencies using AI – report |

## Caveats

- Few cases: no crypto call reached the 0.60 bar, and below it the result rests on a handful of news events.
- Stand-in reader, not the live bot: Claude Opus 5.5 read the sheets with the headline bot's rules; the live bot
  reads with Gemini, whose confidence differs. The sheets hid dates, coins and outcomes, but some headlines name a
  date or a price move, and the reader knew the earlier research (crypto shocks snap back; war news was priced in).
- GDELT's crawl misses Reuters, AP and Bloomberg and dates a headline by when it was crawled, which can be later than
  the live bot would see it, so some news may count as late or be missing.
- Crypto calls only count since this version; the first version also counted index calls, shown above for comparison.
