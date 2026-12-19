"""The original headline bot's readings (headline/decisions.jsonl on its state branch), turned into one record per call.

Each line of decisions.jsonl is one reading: the headlines it covered, the assessments (with calls) and what the original
bot did with each call, in order. Assessments point at headlines by position (`id`, Gemini and API readings) or by `uid`
(readings by a scheduled Claude session)."""
from __future__ import annotations
import json, os
from datetime import datetime


def unconfirmed(model: str) -> bool:
    """True for a Gemini first reading that no stronger model re-read. Since Dec 2026 the headline bot drops such calls when
    they could trade, but keeps the ones on markets it already holds that way (for the first bot's crypto news check); they
    are first readings only, so this bot does not act on them."""
    return "gemini" in model.lower() and "re-read after" not in model


def calls_of(rec: dict) -> list[dict]:
    """Every call of one reading, with its headline, the reader's reason and what the original bot did with it."""
    heads = rec.get("headlines") or []
    by_id, by_uid = {}, {}
    for a in rec.get("assessments") or []:
        if "id" in a:
            by_id[a["id"]] = a
        if "uid" in a:
            by_uid[a["uid"]] = a
    acts = rec.get("actions") or []
    out, k = [], 0
    for i, h in enumerate(heads, 1):
        a = by_id.get(i) or by_uid.get(h.get("uid"))
        if not a:
            continue
        for c in a.get("calls") or []:
            act = acts[k] if k < len(acts) else {}
            k += 1
            try:
                call = {"market": str(act.get("market") or c["market"]).strip(), "direction": c["direction"],
                        "expected_move_pct": float(c["expected_move_pct"]), "confidence": float(c["confidence"]),
                        "horizon_hours": float(c["horizon_hours"])}
            except (KeyError, TypeError, ValueError):
                continue
            if call["direction"] not in ("long", "short"):
                continue
            out.append({"reading_t": rec["t"], "model": str(rec.get("model", ""))[:80],
                        "headline": {x: str(h.get(x, "")) for x in ("uid", "title", "source", "published", "seen")},
                        "reason": str(a.get("reason", ""))[:300], **call,
                        "orig_action": act.get("action", ""), "orig_why": act.get("why", "")})
    return out


def read_new(path: str, offset: int, after_t: str | None) -> tuple[list[dict], int]:
    """Readings appended to `path` since byte `offset` (from the start if the file was replaced by a shorter one), newer than
    after_t. Returns (records oldest first, new offset). Only complete lines are taken."""
    if not os.path.exists(path):
        return [], offset
    size = os.path.getsize(path)
    if size < offset:
        offset = 0
    with open(path, "rb") as f:
        f.seek(offset)
        data = f.read()
    end = data.rfind(b"\n") + 1
    recs = []
    cut = datetime.fromisoformat(after_t) if after_t else None
    for line in data[:end].splitlines():
        try:
            r = json.loads(line)
            t = datetime.fromisoformat(r["t"])
        except (ValueError, KeyError, TypeError):
            continue
        if cut is None or t > cut:
            recs.append(r)
    recs.sort(key=lambda r: datetime.fromisoformat(r["t"]))
    return recs, offset + end
