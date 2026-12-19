# Price-aware headline bot (paper trading only)

A variant of the headline bot (`headline_bot/`) that looks at current prices before trading a headline, to judge whether the
news is already priced in. The headline bot keeps running unchanged; this bot runs next to it with its own workflow
(`headline-priced`), its own paper account and its own state branch (`headline-priced-state`). No file of the headline bot
or of the first bot is changed.

**It cannot trade real money.** Public market data only: no Hyperliquid key, no signing, no order code.

## Why

The headline bot's reader sees headlines but no prices, and its only priced-in rule is plain code: skip a call if the market
already moved half of the expected move since the headline. That misses the common case where the story behind a headline
has been in the price for days or weeks. In the eight-weekend stand-in backtest, oil escalation headlines (tankers hit,
strikes, Hormuz threats) were bought and were right only 22% of the time, while Brent slid from about $110 to $90: the war
was already priced, and one more tanker hit did not change that.

## How a call becomes a trade

1. **Same readings.** The bot does not read headlines itself. Every minute it picks up the headline bot's new readings
   (`headline/decisions.jsonl` on `headline-state`, read-only; `ci/pull_readings.sh`), so both bots act on exactly the same
   calls. The headline bot saves its state about every 10 minutes, so this bot acts 1 to 11 minutes after the headline bot.
2. **Same first filters.** Calls with confidence >= 0.60 and an expected move >= 1% on a listed market (the headline bot's own
   bar), not already held, no cooldown, loss limit, position or exposure limit hit. Readings that are more than 30 minutes old
   when this bot first sees them are not acted on, and neither are Gemini first readings that no stronger model re-read (the
   headline bot keeps those only on markets it already holds).
3. **Has the price really moved?** (`checker.shut_market_gate`, added December 2026). Stock, index and commodity perps trade
   on thin books over the weekend while their home markets are shut, so a flat price there says nothing about whether the
   news is priced in. On these markets the bot asks the price check only once the price has moved at least half of the
   expected move the call's way, since the headline or since Friday 16:00 New York, whichever is more. Until then it trades
   the call the way the headline bot does: on the first reading's move and confidence, skipping it only if the price already
   moved half the expected move the other way since the headline. Crypto, which trades normally all weekend, is always
   checked. Why: see the results below.
4. **Price check** (`checker.py`). A second model sees the call, its headline and the first reader's reasoning, together with
   the market's prices (`context.py`, from Hyperliquid candles):
   - the move since the headline, and in the 6 hours before it;
   - the move since Friday 16:00 New York and how much has traded since then compared with an average day (stock, index and
     commodity perps barely trade on weekends, so a flat price there may only mean nobody has repriced yet);
   - the last 24 hours, 5 days and 20 days, the 20-day range, the typical daily move and a price every 24 hours for 15 days;
   - a related market (the other oil benchmark, the Nasdaq-100 for stocks, BTC for other coins) and BTC / S&P 500 this weekend;
   - the bot's earlier calls on the same market this weekend and how the price moved after each.

   It answers with a verdict (`not_priced`, `partly_priced`, `priced_in`, `overshot`), where it expects the price to go from
   now to the exit time (up, down or flat) and by how much, a confidence and a sentence or two of reasoning. Code turns the
   direction and size into the move left for the call. (Asked for a move signed "in the call's direction", Gemma mixed up the
   sign on short calls, so it is asked for the price's direction instead.) When Gemma is busy (the free tier often answers
   503 "high demand"), the bot waits and asks again, then tries the other Gemma model, and calls whose check failed are
   tried again every 3 minutes while their reading is less than 30 minutes old.
5. **Decide** (code). Trade only `not_priced` or `partly_priced` calls with at least 1% left and confidence >= 0.60, sized on
   the check's confidence ($300 at 0.60 up to $1,000 at 0.85) with the stop at the remaining move (1.5% to 8%). The remaining
   move must still cover 3x the round-trip cost. `overshot` is not traded by default; with `fade_overshoot` on, the bot would
   bet on part of the move reversing.
6. **Exits**: as the headline bot: crypto at the call's horizon or Sunday 18:00 New York, everything else Monday 10:00 New York;
   stops checked every minute; an opposite call closes a position.

Settings are in `config.py`; everything not set there is the headline bot's (`headline_bot/config.py`).

## Who checks, and the free allowance

Gemma 4 (`gemma-4-31b-it`, falling back to `gemma-4-26b-a4b-it`) through the Gemini API, with the same `GEMINI_API_KEY`
secret. On the free tier Google counts requests per model, and Gemma's allowance (about 14,400 a day in late 2026) is
separate from the Gemini models the headline bot reads with (Flash-Lite and Gemini 4 Hydrogen, about 20 a day, which ran out
on Sunday 13 December). So the price checks never take requests from the headline bot. Gemma is a smaller model than
Hydrogen; Gemini models can be added to `price_check.models`, but they would share the headline bot's daily allowance.
On the free tier Google may use what is sent to improve its products; the bot sends only public headlines, prices and its
instructions.

## Running it

GitHub Actions, `.github/workflows/headline-priced.yml`, on the headline bot's weekend schedule. GitHub starts scheduled runs
only every 1 to 2 hours, so each run keeps going for up to 5.5 hours and the next one takes over. Manual runs (Actions >
headline-priced > Run workflow): `loop` (what the schedule runs), `once`, `check` (price-check the latest calls with today's
prices, no trades, report in `priced/checks/check.md`), `models` (models the key can use), `bt-ask` (backtest step).

Results on the `headline-priced-state` branch, folder `priced/`: `STATUS.md` (open positions, P&L by weekend next to the
headline bot's, the latest calls with the check's verdict and what each bot did), `trades.csv`, `checks.jsonl` (every call
looked at, with the prices the check saw and its answer) and `events.log`.

Locally: `python -m headline_priced.run --once` (or `--loop 55`, `--status`, `--check`, `--models`). Tests:
`python -m pytest headline_priced/tests -q`.

## Backtest (`backtest.py`)

The same calls through both rule sets on Hyperliquid candles (the headline bot's `backtest.Sim` for the original, a subclass
for this bot). Every call at confidence >= 0.55 is price-checked at its reading time with candles cut off there, so the check
sees nothing later; Gemma's knowledge ends before these weekends.

```
python -m headline_priced.backtest build --readings DIR_OR_FILE... --universe FILE...   # price context -> requests.jsonl
python -m headline_priced.backtest ask                                                  # needs GEMINI_API_KEY (workflow mode bt-ask)
python -m headline_priced.backtest simulate --readings ... --universe ...               # -> report.md, trades_*.csv, calls_checked.csv
```

### Results (8 past weekends plus 12-14 December)

The headline bot's own readings only exist from 12 December, so for the 8 weekends from 16 October to 4 December the bots
replay the same stand-in reading of the headlines (the one the headline bot was tested on); for 12-14 December they replay
the headline bot's own live readings. Same calls, candles, sizes, stops and exits for all. 112 price checks on 132 calls,
almost all by `gemma-4-31b-it`, each seeing only candles up to the call's time (Gemma 4 came out in April 2026, before
these events). Re-run on 19 December; "before the rule" is the bot without step 3, as it was until then.

| default settings (calls from 0.60) | trades | P&L | per trade | weekends up | without its best and worst trade |
|---|---|---|---|---|---|
| headline bot, 8 past weekends | 17 | +$10 | +14 bps | 3 of 8 | +$6 |
| price-aware, 8 past weekends | 18 | +$85 | +139 bps | 3 of 8 | +$36 |
| price-aware before the rule, 8 past weekends | 17 | +$83 | +150 bps | 3 of 8 | +$34 |
| headline bot, 12-14 Dec | 2 | +$6.22 | +84 bps | 1 of 1 | |
| price-aware, 12-14 Dec | 2 | +$6.22 | +84 bps | 1 of 1 | |
| price-aware before the rule, 12-14 Dec | 2 | +$7.42 | +84 bps | 1 of 1 | |
| headline bot, all 9 | 19 | +$16 | +21 bps | 4 of 9 | +$12 |
| price-aware, all 9 | 20 | +$91 | +133 bps | 4 of 9 | +$42 |
| price-aware before the rule, all 9 | 19 | +$90 | +143 bps | 4 of 9 | +$41 |

- Most of the gap to the headline bot is one trade: a WLFI short after the USD1 stablecoin run (+$70), which the headline
  bot skipped because WLFI had bounced after the headline. Crypto is still always price-checked.
- **Why the rule (step 3).** Every one of the 40 "priced in" verdicts Gemma gave was on a flat price ("the market has
  ignored similar headlines"), never on a price that had already moved; on 12-14 December it called 6 of the 13 oil-long
  calls priced in, and all 13 won. Calls on the same market, side and weekend share their Monday exit, and there the calls
  Gemma judged priced in ended within 53 bps of the ones it judged not priced (11 such groups, average difference -4 bps):
  the verdict changed with how many similar headlines had come before, not with how the trade went. Over all 9 weekends
  calls judged priced in went the call's way 50% of the time, the rest 54%. Only 13 of the 119 stock, index and commodity
  calls had moved half the expected way when checked, so with the rule the bot trades nearly all of these like the
  headline bot, and the check matters for crypto and for markets that have already moved.
- **What the rule changed** at the default: 3 calls in 9 weekends. An Oct 17 Brent long now taken (-196 bps to the exit),
  a Nov 21 Brent short now taken (+230 bps), and with that short open, a Nov 21 Brent long that lost 270 bps became a close
  instead. +$91 instead of +$90. On 12-14 December the same two trades: they now trade on the headline bot's numbers, so
  they are sized like its trades (+$6.22 instead of +$7.42). None of last weekend's 6 "priced in" oil calls had cost a
  trade: the bot already held Brent and WTI for two of them, and the other four were below 0.60.
- Checking calls from 0.55 instead: 39 trades, +$67 with the rule, against 34 trades, +$82 before it. There the rule let
  through six more of the calls Gemma had blocked, and five of them lost (Brent longs on Oct 17 and 23, a Nov 21 Nvidia
  short, a Dec 13 Tesla short and a Dec 13 S&P 500 short; a Nov 29 EWY long won). Not the default: live, calls between 0.55
  and 0.60 are Flash-Lite screening calls that no stronger model re-read.
- Gemma never answered "overshot", so `fade_overshoot` made no difference; it stays off.

Read it as a hint at most: nine weekends, one dominant story (oil and the Iran war, 63% of the calls), and a P&L gap that
rests on one trade. Running the bots on paper side by side is the way to find out. Full report (with every call the rule
changed), trade lists and every checked call with its verdict, reason and outcome: `results/` (`report.md`,
`report_bar0.55.md`, `calls_checked.csv`, `trades_*.csv`); the prompts and Gemma's answers are in `priced/backtest/` on the
state branch.

## Caveats

- It can only trade what the headline bot reads: when the headline bot's Gemini allowance runs out and calls are dropped,
  this bot sees no calls either.
- One to eleven minutes later than the headline bot, and a model call of 10 to 105 seconds on top; minutes when Gemma is busy.
- Gemma's free tier was busy for about a third of requests on 14 December. Calls whose check is still unavailable 30 minutes
  after their reading are not traded (the status page counts them).
- Small samples: a handful of weekends, dominated by one story (oil and the Iran war). Every threshold is a guess.
- Simulated fills against the live order book; funding ignored; US holidays not handled, as in the headline bot.
