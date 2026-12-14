"""The price check's message: each call with its headline, the first reading and the price context. Shared by the live bot
and the backtest, so both ask exactly the same way."""
from __future__ import annotations
from datetime import datetime
from headline_bot.clock import Weekend, fmt
from .context import _p, brief, describe, earlier_line, ny


def horizon_text(item: dict, wk: Weekend) -> str:
    if item["cls"] == "crypto":
        return f"{item['horizon_hours']:.0f} hours (crypto trades close by {ny(wk.crypto_exit)} at the latest)"
    return f"until {ny(wk.stock_exit)}"


def user_text(now: datetime, wk: Weekend, items: list[dict], backdrop: dict[str, dict]) -> str:
    """items: {id, market, desc, cls, direction, expected_move_pct, confidence, horizon_hours, headline, reason, ctx,
    related: [(symbol, ctx)], earlier: [{t, direction, title, price, outcome?}]}."""
    hrs = lambda t: (t - now).total_seconds() / 3600
    out = [f"Now: {fmt(now)}. Stock, index and commodity trades close {fmt(wk.stock_exit)}, in {hrs(wk.stock_exit):.0f} hours; "
           f"crypto trades close {fmt(wk.crypto_exit)}, in {max(hrs(wk.crypto_exit), 0):.1f} hours."]
    if backdrop:
        out.append("Backdrop this weekend (since Fri 16:00 NY): "
                   + ", ".join(f"{s} {_p(c.get('weekend'))}" for s, c in backdrop.items()) + ".")
    for it in items:
        h, up = it["headline"], it["direction"] == "long"
        out += ["", f"Call {it['id']}: {it['market']} {it['direction'].upper()}",
                f"Headline (published {ny(h['published'])}, source {h['source']}): {h['title']}",
                f"First analyst (saw no prices): expects the price to {'rise' if up else 'fall'} {it['expected_move_pct']:.1f}% from just "
                f"before the headline, confidence {it['confidence']:.2f}, horizon {horizon_text(it, wk)}. Reason: {it['reason'] or 'n/a'}"]
        lines = describe(it["market"], it.get("desc", ""), it["ctx"])
        out += ["Prices: " + lines[0], *lines[1:]]
        if it.get("related"):
            out.append("Related: " + "; ".join(brief(s, c) for s, c in it["related"]) + ".")
        if it.get("earlier"):
            out.append(f"Earlier calls on {it['market']} this weekend:")
            out += [f"- {earlier_line(e, it['ctx']['now'])}" for e in it["earlier"]]
        else:
            out.append(f"Earlier calls on {it['market']} this weekend: none.")
    out += ["", "Answer for every call id."]
    return "\n".join(out)
