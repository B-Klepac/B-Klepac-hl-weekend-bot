# Oil model (research stage)

An oil-only variant of the headline bot, tested before it is built. Instead of trading the direction a headline points to,
it asks whether the headline is bigger or smaller than what the oil price already assumes, and trades only the difference.
The original headline bot and the price-aware variant are not changed by anything here.

What is tested (`backtest.py`): oil headlines from GDELT since July 2026, weekdays and weekends, read by Gemma 4 on the
Gemini API's free tier in three stages:

1. **screen**: each headline on its own: could it move oil, is it an event, a claim or a market report, and which way would
   oil move if it were a complete surprise (the "naive" reading).
2. **sheet**: once a day at 00:00 UTC, from the last three days' relevant headlines and the Brent price: what the price
   already assumes (situation, routine headlines, expectations, size of the risk premium, what would be tighter or looser).
3. **judge**: each relevant event or claim against that day's sheet: new or repeat, confirmed or claim, tighter / looser /
   as assumed, and how big.

`score` then checks each label against what Brent (Hyperliquid's xyz:BRENTOIL, hourly) did 4 and 24 hours later, and for
weekend headlines by Monday 10:00 New York, against the naive reading and simple baselines, by day so one busy day does
not count as hundreds of results.

Gemma 4's knowledge ends in January 2025, before the 2026 Iran war, so it knows only what the prompts show it. Each sheet uses
only headlines and prices from before it was written. Headlines count as seen when their 15-minute GDELT window ended and
are acted on 5 minutes later, at the next hourly bar's open.

The Gemma stages run on GitHub (where the GEMINI_API_KEY secret is) through the temporary workflow
`.github/workflows/oil-model-bt.yml`, started by pushing `bt_inputs/run.txt`; answers go to the `oil-model-state` branch.
They stay out of the weekend entry window, when the price-aware bot needs Gemma's per-minute allowance.
