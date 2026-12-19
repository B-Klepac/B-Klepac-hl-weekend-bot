# Price check backtest (2026-12-19 00:20 UTC)

Same calls, replayed on Hyperliquid candles: the headline bot, the price-aware bot with today's rules, and the price-aware bot as it decided before the rule for shut markets (stock, index and commodity perps are checked only once the price has moved 50% of the expected move the call's way). Price-aware bot: calls from confidence 0.60, not fading overshoots. Only weekends whose Monday exit has passed.

| weekend (Fri) | headline bot trades | P&L | price-aware trades | P&L | before the rule: trades | P&L |
|---|---|---|---|---|---|---|
| 2026-10-16 | 3 | $-12.17 | 3 | $-12.17 | 2 | $-5.59 |
| 2026-10-23 | 1 | $-1.72 | 1 | $-1.72 | 1 | $-2.52 |
| 2026-10-30 | 3 | $+27.13 | 3 | $+11.86 | 3 | $+19.90 |
| 2026-11-06 | 3 | $-2.97 | 3 | $-2.97 | 3 | $-9.25 |
| 2026-11-13 | 2 | $-1.51 | 2 | $-1.51 | 2 | $-0.73 |
| 2026-11-20 | 2 | $+10.44 | 2 | $+27.78 | 2 | $+14.03 |
| 2026-11-27 | 1 | $+3.07 | 2 | $+72.83 | 2 | $+75.69 |
| 2026-12-04 | 2 | $-12.17 | 2 | $-9.17 | 2 | $-8.74 |
| 2026-12-11 | 2 | $+6.22 | 2 | $+6.22 | 2 | $+7.42 |

**Headline bot: 19 trades, $+16.32, average +21 bps net, 9 winners; 4 of 9 weekends up.**

**Price-aware: 20 trades, $+91.15, average +133 bps net, 10 winners; 4 of 9 weekends up.**

**Price-aware before the rule: 19 trades, $+90.21, average +143 bps net, 10 winners; 4 of 9 weekends up.**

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

Where the two bots disagree (calls from confidence 0.60; move to exit in the call's direction, bps: mean (share right)):

| headline bot | price-aware | calls | to exit |
|---|---|---|---|
| opened | opened | 18 | +79 (61%) |
| opened | skipped | 1 | +363 (100%) |
| skipped | opened | 2 | +1357 (100%) |
| skipped | skipped | 21 | +40 (67%) |

Trade-worthy by the check (not or partly priced, any confidence): +71 (54%) (+185 (60%) per group); the rest: -117 (50%) (-200 (38%) per group).

Headline bot without its best and worst trade: $+11.74 on 17 trades.
Price-aware without its best and worst trade: $+42.37 on 18 trades.

## Price-aware trades

| weekend | market | side | P&L | net bps | exit | headline |
|---|---|---|---|---|---|---|
| 2026-10-16 | xyz:BRENTOIL | S | $-0.02 | -1 | reversed_by_headline | Trump suspends certain Russia sanctions, tariffs under Lindsey Graham Act; reser |
| 2026-10-16 | xyz:CL | L | $-5.55 | -185 | time | Iran's IRGC warns Strait of Hormuz is closed after supertanker catches fire |
| 2026-10-16 | xyz:BRENTOIL | L | $-6.60 | -220 | time | Interview: IMO chief urges ships to avoid Strait of Hormuz amid escalating attac |
| 2026-10-23 | xyz:BRENTOIL | L | $-1.72 | -57 | time | Houthis deny targeting Mecca, Medina as Saudi Arabia reports missile debris, oil |
| 2026-10-30 | HYPE | L | $-20.98 | -362 | stop | ICE and Trade[XYZ] Agree to Bring Hyperliquid Perpetuals Onshore |
| 2026-10-30 | xyz:BRENTOIL | S | $+17.22 | +574 | time | Iran-US draft proposes uranium transfer, Hormuz reopening within 7 days: Report |
| 2026-10-30 | xyz:CL | S | $+15.62 | +521 | time | Iran war live: Araghchi says talks under way on 2-day plan to reopen Hormuz / US |
| 2026-11-06 | xyz:BRENTOIL | L | $-4.52 | -151 | reversed_by_headline | Two missiles strike Iran's Qeshm Island, Tasnim news agency says |
| 2026-11-06 | xyz:ORCL | S | $-7.58 | -252 | time | Microsoft is reportedly "winding down" a cloud AI deal with Oracle. |
| 2026-11-06 | xyz:NVDA | S | $+9.13 | +207 | time | Nvidia board to probe spying case after Huang admits affair |
| 2026-11-13 | xyz:BRENTOIL | L | $-7.93 | -264 | time | Iran war live: Fifth tanker reported hit around Hormuz in past 24 hours / News |
| 2026-11-13 | xyz:SPCX | L | $+6.42 | +214 | time | SpaceX catches upper stage of Starship rocket in historic first |
| 2026-11-20 | xyz:BRENTOIL | S | $-1.95 | -65 | reversed_by_headline | From seven days to two hours: Iran offers shorter Hormuz plan, but sets conditio |
| 2026-11-20 | xyz:BABA | L | $+29.73 | +413 | time | China announces measures to stabilize stock market-Xinhua |
| 2026-11-27 | WLFI | S | $+69.76 | +2325 | time | Jump Crypto Redeems More Than 43.26 Million USD1 After Token Falls to $0.94 |
| 2026-11-27 | xyz:BRENTOIL | L | $+3.07 | +102 | time | Oil tanker catches fire after hitting mine in Strait of Hormuz: Iranian army |
| 2026-12-04 | xyz:NVDA | S | $-9.64 | -321 | stop | Nvidia delays 10-Q as it reevaluates 'shipments of controlled products' |
| 2026-12-04 | xyz:BRENTOIL | L | $+0.47 | +16 | time | Iran's Revolutionary Guard says oil tanker explodes east of Strait of Hormuz |
| 2026-12-11 | xyz:BRENTOIL | L | $+2.54 | +85 | time | Tanker struck by unknown projectile near Strait of Hormuz, UKMTO says |
| 2026-12-11 | xyz:CL | L | $+3.68 | +84 | time | "Violating" supertanker explodes after hitting mines in Hormuz Strait: Iran's IR |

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

Calls the rule changed (3):

| time | call | first reading | check said | before the rule | now | to exit, bps |
|---|---|---|---|---|---|---|
| 2026-10-17T12:00 | xyz:BRENTOIL long | 4.0% at 0.60 | priced_in | skip: priced in | open | -196 |
| 2026-11-21T04:20 | xyz:BRENTOIL short | 3.0% at 0.60 | not_priced | skip: not_priced, confidence 0.55 below 0.6 | open | +230 |
| 2026-11-21T21:20 | xyz:BRENTOIL long | 3.0% at 0.60 | not_priced | open | close: opposite call | -270 |


What happened to the price-aware bot's candidate calls: open: 20, already holding: 18, opposite call: 3, partly_priced, confidence 0.55 below 0.6: 1, not in the market list: 1

