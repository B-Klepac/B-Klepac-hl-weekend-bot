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
| Stock, index, commodity trades closed | Mon 11:00 (held into the US open) | Mon 16:00 | Tue 03:00 |

## How a headline becomes a trade

1. **Collect** (`news.py`): about 40 free RSS feeds and Google News searches (crypto press, Bloomberg, CNBC, WSJ,
   FT, NYT, BBC, Al Jazeera, the Fed, the White House, Trump's posts via a mirror, Reuters and AP via Google News),
   polled every 2 to 5 minutes. Only items published inside the window and seen within 3 hours of publication are
   kept; repeats and near-duplicate titles are dropped.
2. **Read** (`llm.py`): at most every 5 minutes, the new headlines go to Claude (`claude-opus-5-5`, effort `medium`)
   together with the list of tradable markets, the last 25 relevant headlines (so it can tell new news from repeats)
   and the open positions. Claude returns, for each headline with new market-relevant information, up to 3 calls:
   market, long/short, expected move (%), confidence (probability the move happens) and horizon. The prompt tells
   it what the first bot found: US stock perps' weekend moves carried into Monday's open, crypto spikes reverted.
3. **Decide** (`trader.py`, plain code, not Claude):
   - needs confidence >= 0.60 and an expected move >= 1%;
   - looks up the price just before the headline (5-minute bars) and skips the trade if the market already moved
     half of Claude's expected move (priced in), or half of it the other way;
   - the remaining expected move must be at least 3x the round-trip cost (taker fee 4.5 bps native, 9 bps trade.xyz,
     plus the simulated slippage from the live order book; skipped above 40 bps of slippage);
   - size $300 at confidence 0.60 rising to $1,000 at 0.85+, at most 8 positions and $6,000 gross on a simulated
     $10,000 account, no new trades after a $500 weekend loss, one position per market, 1h cooldown after closing;
   - stop at the expected move (between 1.5% and 8%); an opposite call on a held market closes it.
4. **Exit**: crypto at Claude's horizon or Sun 18:00 NY; stocks, indices and commodities at Mon 11:00 NY.

Markets (`markets.py`): native perps with >= $2M daily volume (about 35) and trade.xyz perps with >= $1M that
the bot can name: US stocks, a few US-listed country ETFs, the S&P 500 and Nasdaq-100 perps, oil, gas and metals
(about 50). Left out on purpose: Asian stocks (their weekend moves reversed at the local open in the first bot's
research), leveraged and inverse ETFs, FX and rates (sign conventions), and tickers the bot can't name.
The status page lists liquid markets that were left out.

Every threshold above is a **guess**, set in `config.py`.

## Running it

It runs on GitHub Actions (`.github/workflows/headline-bot.yml`) every 30 minutes from Friday to Monday UTC; each
run polls once a minute for 55 minutes and runs queue back to back. Outside the window a run exits within a minute.

- **Claude needs an API key.** Add a repository secret named `ANTHROPIC_API_KEY` (Settings > Secrets and variables >
  Actions). Without it the bot collects headlines but reads none, so it opens no trades. Create the key in the Claude
  Console under API keys (https://platform.claude.com/keys/api-keys).
- **Claude spend** is capped at $20 per weekend (`llm_budget_usd_per_weekend`); after that the bot stops reading
  headlines until the next weekend. Each call is logged with its cost.
- Results are on the `headline-state` branch, folder `headline/`: `STATUS.md` (open positions, P&L, Claude's latest
  calls, feed health, spend), `trades.csv`, `decisions.jsonl` (every Claude call: headlines in, calls out, what the
  bot did and why) and `events.log`.
- Manual runs from the Actions tab: `loop` (normal), `check` (fetch every feed and dry-run the pipeline with keyword
  rules in place of Claude, report in `headline/checks/check.md`), `smoke` (the same plus one real Claude call).

Locally: `pip install -r headline_bot/requirements.txt`, then `python -m headline_bot.run --once` (or `--loop 55`,
`--status`, `--check`). Tests: `python -m pytest headline_bot/tests -q`.

## Caveats

- Claude's knowledge ends in mid-2026; the prompt says so and asks it to judge each headline on its own text.
- Headlines are untrusted internet text. Claude's answer is forced into a fixed JSON shape, only markets from the
  list are accepted, and every size and risk limit is enforced in code.
- GitHub's scheduler can start runs late, feeds change or block bots, and RSS items can arrive minutes after a wire
  story. A professional news feed would be faster.
- Simulated fills use the live book at the moment of decision; funding payments are ignored; US market holidays are
  not handled (a holiday Monday still exits at 11:00 NY).
- Actions logs and the state branch are public, like the rest of this repository. They contain headlines and paper
  trades, never the API key.
