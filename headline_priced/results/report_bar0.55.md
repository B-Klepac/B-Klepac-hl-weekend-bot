# Price check backtest (2026-12-19 00:16 UTC)

Same calls, replayed on Hyperliquid candles: the headline bot, the price-aware bot with today's rules, and the price-aware bot as it decided before the rule for shut markets (stock, index and commodity perps are checked only once the price has moved 50% of the expected move the call's way). Price-aware bot: calls from confidence 0.55, not fading overshoots. Only weekends whose Monday exit has passed.

| weekend (Fri) | headline bot trades | P&L | price-aware trades | P&L | before the rule: trades | P&L |
|---|---|---|---|---|---|---|
| 2026-10-16 | 3 | $-12.17 | 3 | $-6.31 | 2 | $+0.57 |
| 2026-10-23 | 1 | $-1.72 | 1 | $-3.72 | 1 | $-5.12 |
| 2026-10-30 | 3 | $+27.13 | 6 | $+31.76 | 6 | $+32.04 |
| 2026-11-06 | 3 | $-2.97 | 3 | $+0.95 | 3 | $-2.14 |
| 2026-11-13 | 2 | $-1.51 | 5 | $-24.12 | 5 | $-17.10 |
| 2026-11-20 | 2 | $+10.44 | 7 | $+10.13 | 6 | $+13.69 |
| 2026-11-27 | 1 | $+3.07 | 5 | $+70.73 | 4 | $+58.04 |
| 2026-12-04 | 2 | $-12.17 | 2 | $-9.17 | 2 | $-8.74 |
| 2026-12-11 | 2 | $+6.22 | 7 | $-3.15 | 5 | $+10.69 |

**Headline bot: 19 trades, $+16.32, average +21 bps net, 9 winners; 4 of 9 weekends up.**

**Price-aware: 39 trades, $+67.10, average +74 bps net, 17 winners; 4 of 9 weekends up.**

**Price-aware before the rule: 34 trades, $+81.93, average +105 bps net, 16 winners; 5 of 9 weekends up.**

## Does the verdict sort the calls?

Every price-checked call: the market's move in the first reading's direction from the entry bar, in bps: mean (share right).

Calls on the same market, side and weekend move together, so the last column counts each such group once (the mean of its calls).

| verdict | calls | +1h | +4h | to exit | groups | to exit, per group |
|---|---|---|---|---|---|---|
| not_priced | 88 | +1 (48%) | -1 (41%) | +40 (53%) | 43 | +131 (58%) |
| partly_priced | 4 | +174 (25%) | +131 (50%) | +745 (75%) | 4 | +745 (75%) |
| priced_in | 40 | +6 (55%) | -22 (50%) | -117 (50%) | 21 | -200 (38%) |
| overshot | 0 | - | - | - | 0 | - |

First reading confidence 0.60-1.00: not_priced 35 -> +73 (66%), partly_priced 3 -> +1009 (100%), priced_in 4 -> -64 (50%), overshot 0 -> -

First reading confidence 0.00-0.60: not_priced 53 -> +18 (45%), partly_priced 1 -> -48 (0%), priced_in 36 -> -123 (50%), overshot 0 -> -

Where the two bots disagree (calls from confidence 0.55; move to exit in the call's direction, bps: mean (share right)):

| headline bot | price-aware | calls | to exit |
|---|---|---|---|
| opened | opened | 10 | +22 (60%) |
| opened | skipped | 9 | +174 (67%) |
| skipped | opened | 29 | +151 (59%) |
| skipped | skipped | 84 | -52 (49%) |

Trade-worthy by the check (not or partly priced, any confidence): +71 (54%) (+185 (60%) per group); the rest: -117 (50%) (-200 (38%) per group).

Headline bot without its best and worst trade: $+11.74 on 17 trades.
Price-aware without its best and worst trade: $+18.32 on 37 trades.

## Price-aware trades

| weekend | market | side | P&L | net bps | exit | headline |
|---|---|---|---|---|---|---|
| 2026-10-16 | xyz:BRENTOIL | S | $-0.02 | -1 | reversed_by_headline | Trump suspends certain Russia sanctions, tariffs under Lindsey Graham Act; reser |
| 2026-10-16 | xyz:CL | S | $+0.31 | +10 | reversed_by_headline | Trump suspends certain Russia sanctions, tariffs under Lindsey Graham Act; reser |
| 2026-10-16 | xyz:BRENTOIL | L | $-6.60 | -220 | time | Interview: IMO chief urges ships to avoid Strait of Hormuz amid escalating attac |
| 2026-10-23 | xyz:BRENTOIL | L | $-3.72 | -124 | time | Iran's IRGC says 2 "violating" tankers caught fire after hitting mines in Hormuz |
| 2026-10-30 | xyz:BRENTOIL | L | $+0.29 | +10 | reversed_by_headline | Ships carrying 2M barrels of oil hit mines, explode in Strait of Hormuz: Iran |
| 2026-10-30 | HYPE | L | $-20.98 | -362 | stop | ICE and Trade[XYZ] Agree to Bring Hyperliquid Perpetuals Onshore |
| 2026-10-30 | xyz:BRENTOIL | S | $+16.62 | +554 | time | Primary internationally recognised transit routes in Strait of Hormuz successful |
| 2026-10-30 | xyz:CL | S | $+15.62 | +521 | time | Iran war live: Araghchi says talks under way on 2-day plan to reopen Hormuz / US |
| 2026-10-30 | xyz:EWY | L | $+7.98 | +266 | time | South Korea's October Exports Rise 93.7% as Chip Shipments Surge |
| 2026-10-30 | xyz:BABA | L | $+12.23 | +408 | time | Beijing To Convene Stock Market Rescue Meeting As Plunge Protection Goes Into Ov |
| 2026-11-06 | xyz:BRENTOIL | L | $-4.52 | -151 | reversed_by_headline | Two missiles strike Iran's Qeshm Island, Tasnim news agency says |
| 2026-11-06 | xyz:ORCL | S | $-7.58 | -252 | time | Microsoft is reportedly "winding down" a cloud AI deal with Oracle. |
| 2026-11-06 | xyz:NVDA | S | $+13.05 | +435 | time | US believes Nvidia's Huang had romantic relationship with alleged Chinese spy |
| 2026-11-13 | BNB | L | $-8.74 | -199 | stop | Binance targets full reopening of withdrawals by next week |
| 2026-11-13 | xyz:NVDA | S | $-5.14 | -171 | stop | Bessent Urges Nvidia to Seek Outside CEO, Calls for Export-Compliance Review |
| 2026-11-13 | xyz:BRENTOIL | L | $-8.32 | -278 | time | Yemen's Houthis claim fresh attacks on Saudi airport, oil pipeline-Xinhua |
| 2026-11-13 | xyz:SPCX | L | $+6.42 | +214 | time | SpaceX catches upper stage of Starship rocket in historic first |
| 2026-11-13 | xyz:CL | L | $-8.34 | -278 | time | Iran says it attacked US base as Bahrain issues first threat alerts since Septem |
| 2026-11-20 | xyz:BRENTOIL | L | $-1.34 | -44 | reversed_by_headline | Trump weighs fresh Iran strikes as Centcom warns of force strain - report |
| 2026-11-20 | xyz:ORCL | L | $-9.80 | -223 | stop | Oracle Says It Has Funding Secured for OpenAI Infrastructure Contract |
| 2026-11-20 | xyz:NVDA | S | $-9.64 | -321 | stop | Nvidia probed over criminal violations in California (NVDA). |
| 2026-11-20 | xyz:EWT | L | $+54.69 | +1823 | time | Taiwan bans short sales of stocks in new move to calm markets |
| 2026-11-20 | xyz:BRENTOIL | L | $-9.62 | -321 | stop | Two tankers hit in Strait of Hormuz as hawks press Trump to resume Iran strikes |
| 2026-11-20 | xyz:EWY | L | $-8.83 | -201 | stop | South Korea prepares market stabilisation funds after KOSPI hits 10-month low |
| 2026-11-20 | xyz:BABA | L | $-5.33 | -178 | stop | China lowers margin requirement to 80% to boost stock liquidity |
| 2026-11-27 | HYPE | L | $-7.12 | -162 | stop | Franklin Templeton Adds Hyperliquid's HYPE to Crypto Index ETF |
| 2026-11-27 | xyz:NVDA | S | $-6.64 | -221 | stop | Nvidia asks partners to hold server shipments to Southeast Asia |
| 2026-11-27 | WLFI | S | $+69.76 | +2325 | time | Jump Crypto Redeems More Than 43.26 Million USD1 After Token Falls to $0.94 |
| 2026-11-27 | xyz:BRENTOIL | L | $+2.04 | +68 | time | US disables ship trying to leave Iran, as Tehran vows to confront blockade |
| 2026-11-27 | xyz:EWY | L | $+12.69 | +423 | time | Korea's top financial groups weigh larger stock fund pledges |
| 2026-12-04 | xyz:NVDA | S | $-9.64 | -321 | stop | Nvidia delays 10-Q as it reevaluates 'shipments of controlled products' |
| 2026-12-04 | xyz:BRENTOIL | L | $+0.47 | +16 | time | Iran's Revolutionary Guard says oil tanker explodes east of Strait of Hormuz |
| 2026-12-11 | xyz:BRENTOIL | L | $+2.54 | +85 | time | Tanker struck by unknown projectile near Strait of Hormuz, UKMTO says |
| 2026-12-11 | xyz:NVDA | S | $+1.27 | +42 | time | US indicts Megaspeed-linked executive in US$2.5 billion Nvidia chip-smuggling ca |
| 2026-12-11 | xyz:BABA | S | $+4.87 | +162 | time | Behind Xi’s Purge of Shanghai Boss: Clashes Over AI Policy |
| 2026-12-11 | xyz:CL | L | $+3.68 | +84 | time | "Violating" supertanker explodes after hitting mines in Hormuz Strait: Iran's IR |
| 2026-12-11 | xyz:MU | S | $-6.46 | -215 | stop | 5 big analyst AI moves: Micron and Tesla downgraded, 2027 top picks unveiled |
| 2026-12-11 | xyz:TSLA | S | $-8.11 | -270 | stop | 5 big analyst AI moves: Micron and Tesla downgraded, 2027 top picks unveiled |
| 2026-12-11 | xyz:SP500 | S | $-0.94 | -31 | time | U.S. and Chinese Leaders Meet Again as Trade Truce Nears Expiry |

## Headline bot trades

| weekend | market | side | P&L | net bps | exit | headline |
|---|---|---|---|---|---|---|
| 2026-10-16 | xyz:BRENTOIL | S | $-0.02 | -1 | reversed_by_headline | Trump suspends certain Russia sanctions, tariffs under Lindsey Graham Act; reser |
| 2026-10-16 | xyz:CL | L | $-5.55 | -185 | time | Iran's IRGC warns Strait of Hormuz is closed after supertanker catches fire |
| 2026-10-16 | xyz:BRENTOIL | L | $-6.60 | -220 | time | Interview: IMO chief urges ships to avoid Strait of Hormuz amid escalating attac |
| 2026-10-23 | xyz:BRENTOIL | L | $-1.72 | -57 | time | Houthis deny targeting Mecca, Medina as Saudi Arabia reports missile debris, oil |
| 2026-10-30 | HYPE | L | $-5.71 | -190 | time | ICE and Trade[XYZ] Agree to Bring Hyperliquid Perpetuals Onshore |
| 2026-10-30 | xyz:BRENTOIL | S | $+17.22 | +574 | time | Iran-US draft proposes uranium transfer, Hormuz reopening within 7 days: Report |
| 2026-10-30 | xyz:CL | S | $+15.62 | +521 | time | Iran war live: Araghchi says talks under way on 2-day plan to reopen Hormuz / US |
| 2026-11-06 | xyz:BRENTOIL | L | $-4.52 | -151 | reversed_by_headline | Two missiles strike Iran's Qeshm Island, Tasnim news agency says |
| 2026-11-06 | xyz:ORCL | S | $-7.58 | -252 | time | Microsoft is reportedly "winding down" a cloud AI deal with Oracle. |
| 2026-11-06 | xyz:NVDA | S | $+9.13 | +207 | time | Nvidia board to probe spying case after Huang admits affair |
| 2026-11-13 | xyz:BRENTOIL | L | $-7.93 | -264 | time | Iran war live: Fifth tanker reported hit around Hormuz in past 24 hours / News |
| 2026-11-13 | xyz:SPCX | L | $+6.42 | +214 | time | SpaceX catches upper stage of Starship rocket in historic first |
| 2026-11-20 | xyz:BRENTOIL | S | $-1.95 | -65 | reversed_by_headline | From seven days to two hours: Iran offers shorter Hormuz plan, but sets conditio |
| 2026-11-20 | xyz:BABA | L | $+12.39 | +413 | time | China announces measures to stabilize stock market-Xinhua |
| 2026-11-27 | xyz:BRENTOIL | L | $+3.07 | +102 | time | Oil tanker catches fire after hitting mine in Strait of Hormuz: Iranian army |
| 2026-12-04 | xyz:NVDA | S | $-12.64 | -422 | stop | Nvidia delays 10-Q report, investigates ex-sales chief relationship |
| 2026-12-04 | xyz:BRENTOIL | L | $+0.47 | +16 | time | Iran's Revolutionary Guard says oil tanker explodes east of Strait of Hormuz |
| 2026-12-11 | xyz:BRENTOIL | L | $+2.54 | +85 | time | Tanker struck by unknown projectile near Strait of Hormuz, UKMTO says |
| 2026-12-11 | xyz:CL | L | $+3.68 | +84 | time | "Violating" supertanker explodes after hitting mines in Hormuz Strait: Iran's IR |
## The rule for shut markets

106 calls on stock, index and commodity perps had not moved 50% of the expected move the call's way when checked, so today's bot decides them without the check. Move to exit in the call's direction, bps: mean (share right), by what the check had said:

| check's verdict | calls | to exit | groups | to exit, per group |
|---|---|---|---|---|
| not_priced | 74 | -22 (50%) | 30 | +31 (53%) |
| partly_priced | 2 | +134 (50%) | 2 | +134 (50%) |
| priced_in | 30 | -150 (50%) | 13 | -300 (31%) |

Shut-market calls that had moved, so the check still decides: 13, not_priced 11, partly_priced 1, priced_in 1, overshot 0.

Calls the rule changed (9):

| time | call | first reading | check said | before the rule | now | to exit, bps |
|---|---|---|---|---|---|---|
| 2026-10-17T12:00 | xyz:BRENTOIL long | 4.0% at 0.60 | priced_in | skip: priced in | open | -196 |
| 2026-10-17T15:20 | xyz:BRENTOIL long | 3.0% at 0.55 | priced_in | skip: priced in | skip: already holding | -195 |
| 2026-10-23T22:20 | xyz:BRENTOIL long | 3.0% at 0.55 | priced_in | skip: priced in | open | -100 |
| 2026-10-24T19:00 | xyz:BRENTOIL long | 3.0% at 0.55 | not_priced | open | skip: already holding | -61 |
| 2026-11-21T21:20 | xyz:NVDA short | 3.0% at 0.55 | priced_in | skip: priced in | open | -2834 |
| 2026-11-29T06:40 | xyz:EWY long | 3.0% at 0.55 | not_priced | skip: not_priced, but only 0.8% left | open | +448 |
| 2026-12-13T09:18 | xyz:TSLA short | 2.5% at 0.55 | not_priced | skip: not_priced, confidence 0.55 below 0.6 | open | -295 |
| 2026-12-13T16:01 | xyz:SP500 short | 1.0% at 0.55 | priced_in | skip: priced in | open | -7 |
| 2026-12-13T20:54 | xyz:SP500 short | 1.0% at 0.55 | priced_in | skip: priced in | skip: already holding | +3 |


What happened to the price-aware bot's candidate calls: already holding: 65, open: 39, opposite call below the bar: 15, priced in: 9, opposite call: 5, partly_priced, confidence 0.55 below 0.6: 1, not in the market list: 1, not_priced, but only 0.3% left: 1

