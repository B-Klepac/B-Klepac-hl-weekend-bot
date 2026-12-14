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
   when this bot first sees them are not acted on.
3. **Price check** (`checker.py`). A second model sees the call, its headline and the first reader's reasoning, together with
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
4. **Decide** (code). Trade only `not_priced` or `partly_priced` calls with at least 1% left and confidence >= 0.60, sized on
   the check's confidence ($300 at 0.60 up to $1,000 at 0.85) with the stop at the remaining move (1.5% to 8%). The remaining
   move must still cover 3x the round-trip cost. `overshot` is not traded by default; with `fade_overshoot` on, the bot would
   bet on part of the move reversing.
5. **Exits**: as the headline bot: crypto at the call's horizon or Sunday 18:00 New York, everything else Monday 10:00 New York;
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

### Results (8 past weekends, 16 Oct to 4 Dec 2026)

The headline bot's own readings only exist from 12 December, so both bots replay the same stand-in reading of those weekends'
headlines (the one the headline bot was tested on): same calls, candles, sizes, stops and exits. 112 price checks, almost all
by `gemma-4-31b-it`, each seeing only candles up to the call's time (Gemma 4 came out in April 2026, before these events).

| default settings (calls from 0.60) | trades | P&L | per trade | weekends up | without its best and worst trade |
|---|---|---|---|---|---|
| headline bot | 17 | +$10 | +14 bps | 3 of 8 | +$6 |
| price-aware | 17 | +$83 | +150 bps | 3 of 8 | +$34 |

- The price-aware bot did better on 5 of the 8 weekends, but most of the gap is one trade: a WLFI short after the USD1
  stablecoin run (+$70), which the headline bot skipped because WLFI had bounced after the headline. Of the other 5 calls
  where the two bots disagreed, the check was right once and wrong twice, and two were the same Nvidia short taken on
  different headlines.
- The check's verdicts do carry information. Over all 88 checked calls whose outcome is known (from confidence 0.55), calls it
  judged priced in went the call's way 17% of the time (12 market-weekend groups, -400 bps per group to the exit); calls it
  judged not or partly priced went the call's way 64% of the time (33 groups, +247 bps per group).
- Oil dominates (73% of these calls), and there the split is only relative: the 47 oil calls Gemma called "not priced"
  still lost (-77 bps per call, 40% right), just less than the 15 it called priced in (-179 bps, 13% right). It does not
  fix the oil escalation longs.
  Outside oil the split was sharp but small: not or partly priced +462 bps per call (20 calls, 80% right), priced in
  -862 bps (4 calls, 1 right).
- 17 of the 19 "priced in" verdicts were on calls below the 0.60 bar, which neither bot trades by default, so at the default
  the check changed only 6 of 33 candidate calls.
- Checking calls from 0.55: 29 trades, +$71, 4 of 8 weekends up. Not the default: live, calls between 0.55 and 0.60 are
  Flash-Lite screening calls that Gemini 4 Hydrogen never re-read, unlike the stand-in reading.
- Gemma never answered "overshot", so `fade_overshoot` made no difference; it stays off.

Read it as evidence that the check knows something, not as proof that it makes money: eight weekends, one story, and a P&L
gap that rests on one trade. Running both bots on paper side by side will tell more. Full report, trade lists and every
checked call with its verdict and outcome: `priced/backtest/` on the state branch (`report.md`, `calls_checked.csv`).

## Caveats

- It can only trade what the headline bot reads: when the headline bot's Gemini allowance runs out and calls are dropped,
  this bot sees no calls either.
- One to eleven minutes later than the headline bot, and a model call of 10 to 105 seconds on top; minutes when Gemma is busy.
- Gemma's free tier was busy for about a third of requests on 14 December. Calls whose check is still unavailable 30 minutes
  after their reading are not traded (the status page counts them).
- Small samples: a handful of weekends, dominated by one story (oil and the Iran war). Every threshold is a guess.
- Simulated fills against the live order book; funding ignored; US holidays not handled, as in the headline bot.
