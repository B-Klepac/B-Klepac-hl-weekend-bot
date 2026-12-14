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
weekend headlines by Monday 10:00 New York, against the naive reading, simple baselines and the same rules on labels
rotated in time, by day so one busy day does not count as hundreds of results.

Gemma 4's knowledge ends in January 2025, before the 2026 Iran war, so it knows only what the prompts show it. Each sheet uses
only headlines and prices from before it was written. Headlines count as seen when their 15-minute GDELT window ended. The
judge reads them in 3-hour blocks (UTC, from midnight; busy blocks are cut into parts of at most 40), and every headline of
a part is acted on 5 minutes after the part's last headline, at the next hourly bar's open: the judge never sees a headline
from after the moment of acting.

## Test fixed before the judge's answers exist

Written 2026-12-14, before any judge answer was seen, so the result can't be fitted after the fact.

- Primary rule: "judge: new or update, significant or major" (trade the judge's tighter / looser call on headlines it rates
  new or an update and significant or major).
- Primary test: that rule against the same rule with its labels rotated in time among the same day's (weekend's) headlines
  (200 rotations). This keeps each day's mix of calls, so oil's trend and the filters can't pass as skill.
- Go (build the live weekend bot, paper first): the primary rule beats the rotations with p at most 0.025 on weekdays at
  +4h or at +24h (0.05 split over the two horizons), and in the weekend window its move to Monday 10:00 New York is above
  the rotations' average and above the naive rule's.
- Worth a second look, not a build: p at most 0.10 on weekdays, or a clear weekend result without the weekday one (the
  weekend sample is about 23 weekends, too few to stand on its own).
- Stop: anything else. Every other rule and table in the report is secondary: with this many comparisons some will look
  good by luck.

The Gemma stages run on GitHub (where the GEMINI_API_KEY secret is) through the temporary workflow
`.github/workflows/oil-model-bt.yml`, started by pushing `bt_inputs/run.txt`; answers go to the `oil-model-state` branch.
They stay out of the weekend entry window, when the price-aware bot needs Gemma's per-minute allowance.
