# Headline bot (v0.1, paper trading only)

A second, separate bot. Over the weekend it reads news headlines, asks Claude what each one means for the
Hyperliquid markets, and paper trades on that reading. It shares nothing with the first bot in the repo root:
own folder, own workflow (`headline-bot`), own state branch (`headline-state`).

**It cannot trade real money.** It reads public market data only: no Hyperliquid key, no signing, no order code.
Fills are simulated by walking the live Hyperliquid order book.

## Weekend window (New York time, so daylight saving is automatic)

| | New York | UTC (Nov to Mar) | Sydney (AEDT, Oct to Apr) |
|---|---|---|---|
| Reads headlines, opens trades | Fri 16:00 to Sun 18:00 | Fri 21:00 to Sun 23:00 | Sat 08:00 to Mon 10:00 |
| Crypto trades closed by | Sun 18:00 (or sooner, at Claude's horizon) | Sun 23:00 | Mon 10:00 |
| Stock, index, commodity trades closed | Mon 10:00 (30 min after the US open) | Mon 15:00 | Tue 02:00 |

## How a headline becomes a trade

1. **Collect** (`news.py`): about 40 free RSS feeds and Google News searches (crypto press, Bloomberg, CNBC, WSJ,
   FT, NYT, BBC, Al Jazeera, the Fed, the White House, Trump's posts via a mirror, Reuters and AP via Google News),
   polled on every pass. Only items published inside the window and seen within 3 hours of publication are kept;
   repeats and near-duplicate titles are dropped.
2. **Read** (`llm.py`): on each pass, the new headlines (up to 80) go to Claude (`claude-opus-5-5`, effort `medium`)
   together with the list of tradable markets, the last 25 relevant headlines (so it can tell new news from repeats)
   and the open positions. Claude returns, for each headline with new market-relevant information, up to 3 calls:
   market, long/short, expected move (%), confidence (probability the move happens) and horizon. The prompt tells
   it what the first bot found: big weekend moves in US stock perps partly reversed by Monday's open and crypto
   spikes reverted within hours, so a price move alone is no reason to trade; only new information is.
3. **Decide** (`trader.py`, plain code, not Claude):
   - needs confidence >= 0.60 and an expected move >= 1%;
   - looks up the price just before the headline (5-minute bars) and skips the trade if the market already moved
     half of Claude's expected move (priced in), or half of it the other way;
   - the remaining expected move must be at least 3x the round-trip cost (taker fee 4.5 bps native, 9 bps trade.xyz,
     plus the simulated slippage from the live order book; skipped above 40 bps of slippage);
   - size $300 at confidence 0.60 rising to $1,000 at 0.85+, at most 8 positions and $6,000 gross on a simulated
     $10,000 account, no new trades after a $500 weekend loss, one position per market, 1h cooldown after closing;
   - stop at the expected move (between 1.5% and 8%); an opposite call on a held market closes it.
4. **Exit**: crypto at Claude's horizon or Sun 18:00 NY; stocks, indices and commodities at Mon 10:00 NY.

Markets (`markets.py`): native perps with >= $2M daily volume (about 35) and trade.xyz perps with >= $1M that
the bot can name: US stocks, a few US-listed country ETFs, the S&P 500 and Nasdaq-100 perps, oil, gas and metals
(about 50). Left out on purpose: Asian stocks (their weekend moves reversed at the local open in the first bot's
research), leveraged and inverse ETFs, FX and rates (sign conventions), and tickers the bot can't name.
The status page lists liquid markets that were left out.

Every threshold above is a **guess**, set in `config.py`.

## Running it

It runs on GitHub Actions (`.github/workflows/headline-bot.yml`): one pass every 20 minutes from Friday 20:00 UTC to
the end of Sunday UTC, then hourly on Monday until the 10:00 New York exit. Each pass polls the feeds, queues the new
headlines and checks stops and exit times. The repository is public, so the runs cost no Actions minutes.

Who reads the queued headlines is set by the repository variable `HEADLINE_INTERPRETER` (Settings > Secrets and
variables > Actions > Variables); without the variable it is `session`:

- **`session` (default): an hourly scheduled Claude session, on the Claude plan, with no API cost.** Every hour of the
  weekend window a fresh Claude Code session starts a bot pass (`python -m headline_bot.session collect`), prints the
  bot's own instructions, market list and every queued headline (`pull`), writes its answer in the bot's JSON shape and
  sends it back (`push`), which starts a run with `mode=apply`. That run marks the headlines read and turns the calls
  into paper trades with the same rules as below. The session never commits: GitHub Actions stays the only writer of
  `headline-state`. Hourly reading means a headline is acted on up to about 80 minutes after it appears, so more news
  is already priced in by then (the priced-in check skips it).
- **`api`: Claude through the Anthropic API on every pass**, a headline acted on 10 to 30 minutes after it appears.
  Needs the repository secret `ANTHROPIC_API_KEY` (Settings > Secrets and variables > Actions) on an account with
  credit; create the key in the Claude Console under API keys (https://platform.claude.com/keys/api-keys). Spend is
  capped at $20 per weekend (`llm_budget_usd_per_weekend`); after that the bot stops reading headlines until the next
  weekend. Each call is logged with its cost.

- Results are on the `headline-state` branch, folder `headline/`: `STATUS.md` (open positions, P&L, Claude's latest
  calls, feed health), `trades.csv`, `decisions.jsonl` (every reading: headlines in, calls out, what the bot did and
  why) and `events.log`.
- Manual runs from the Actions tab: `once` (one normal pass), `apply` (a pass plus a session's answer in the `calls`
  input), `check` (fetch every feed and dry-run the pipeline with keyword rules in place of Claude, report in
  `headline/checks/check.md`), `smoke` (the same plus one real Claude API call).

Locally: `pip install -r headline_bot/requirements.txt`, then `python -m headline_bot.run --once` (or `--loop 55`,
`--status`, `--check`). Tests: `python -m pytest headline_bot/tests -q`.

## Backtest on past weekends (`backtest.py`)

Headlines from GDELT's raw 15-minute files (articles it saw, with source and page title) for the last 8 weekends
since July 2026, kept only from a list of established outlets, then read by the same Claude prompt through the
Message Batches API (half price), one request per 20 minutes of each weekend, then the same trading rules replayed
on Hyperliquid candles. GDELT does not carry Reuters, AP, Bloomberg, WSJ, FT or CoinDesk, but syndicated wire
stories appear on AOL, ABC Australia, LA Times and others within minutes. Steps, each a manual run of the workflow:

1. `bt-history`: fetch the headlines (GDELT files only, no Claude cost, about a minute).
2. `bt-pilot`: send the latest weekend only, to measure what a request really costs.
3. `bt-collect`: fetch the results (batches usually finish within an hour).
4. `bt-submit`: send the other weekends, newest first, as many as keep the total under $30; then `bt-collect` again.
5. `python -m headline_bot.backtest simulate` with the `backtest/` folder copied to `headline_bot/state/backtest/`:
   writes `report.md`, `trades.csv` and `calls.csv`.

`python -m headline_bot.backtest estimate` prints the requests and a rough cost per weekend without sending anything.
The report's key table is whether Claude's calls pointed the right way 1, 4 and 12 hours later, before any rules or
costs. Differences from live: other sources than the bot's feeds, titles only, batch requests can't see open
positions, and the market list is today's.

## Caveats

- Claude's knowledge ends in mid-2026; the prompt says so and asks it to judge each headline on its own text.
- Headlines are untrusted internet text. Claude's answer is forced into a fixed JSON shape, only markets from the
  list are accepted, and every size and risk limit is enforced in code.
- GitHub's scheduler can start runs late or skip them, feeds change or block bots, and RSS items can arrive minutes
  after a wire story. A professional news feed and an always-on machine would be much faster.
- Simulated fills use the live book at the moment of decision; funding payments are ignored; US market holidays are
  not handled (a holiday Monday still exits at 10:00 NY).
- Actions logs and the state branch contain headlines and paper trades, never the API key.
