"""Google Gemini reads the headlines, on the free tier of the Gemini API (Google AI Studio key, no billing).

Same instructions, market list, user message and answer shape as the Claude path (llm.py); the bot's code still makes
every trading decision. The free tier allows a fixed number of requests per day for each model (per Google project,
reset at midnight Pacific time), so reading happens in two stages:

    screen    a fast model with a large daily allowance (gemini-3.5-flash-lite, about 500 requests a day) reads every new
              batch of headlines, so news is read within minutes of the bot seeing it;
    re-read   when the screen makes a call that is confident enough (0.70 by default) on a market the bot does not hold
              that way already, and that is not a repeat of a call a re-read turned down in the last few hours, a
              stronger model with a small allowance (gemini-4-hydrogen, about 20 a day) reads the same batch again, and
              the bot acts on that second reading. Only a re-read can trade: screen calls that would pass the bot's
              checks are never traded on their own (see plan()).

Each stage falls back to the next model in its list when a model hits its daily limit or is unavailable. Screen calls are
spaced out so the day's allowance lasts until the reading window closes or the Pacific day ends. Requests and their
counts are kept in the bot's state (state["gemini"]); Google's own count wins when they differ (a 429 marks the model
used up for the day).

On the free tier Google may use prompts and answers to improve its products. The bot sends only public headlines, its
own instructions, the market list and its paper positions. The key travels in a request header, never in a URL or log.
"""
from __future__ import annotations
import copy, json, os, re, time
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
import requests
from pydantic import ValidationError
from .clock import utcnow
from .llm import BATCH_SCHEMA, INSTRUCTIONS, Assessment, Batch

PACIFIC = ZoneInfo("America/Los_Angeles")  # Gemini's daily limits reset at midnight Pacific time
BASE_URL = "https://generativelanguage.googleapis.com"
KEY_PROBLEMS = {"API_KEY_SERVICE_BLOCKED", "API_KEY_HTTP_REFERRER_BLOCKED", "API_KEY_IP_ADDRESS_BLOCKED", "API_KEY_EXPIRED",
                "SERVICE_DISABLED", "CONSUMER_INVALID", "CONSUMER_SUSPENDED", "BILLING_DISABLED"}  # whole key or project, not one model
SAFETY_OFF = [{"category": c, "threshold": "BLOCK_NONE"} for c in
              ("HARM_CATEGORY_HARASSMENT", "HARM_CATEGORY_HATE_SPEECH", "HARM_CATEGORY_SEXUALLY_EXPLICIT", "HARM_CATEGORY_DANGEROUS_CONTENT")]


def gemini_key() -> str:
    """GEMINI_API_KEY without the line break, spaces or quotes a pasted secret can carry."""
    return os.environ.get("GEMINI_API_KEY", "").strip().strip("\"'").strip()


def inline_schema(schema: dict) -> dict:
    """BATCH_SCHEMA with its $refs written out: Gemini's structured output takes plain nested JSON Schema."""
    defs = schema.get("$defs", {})

    def walk(x):
        if isinstance(x, dict):
            if "$ref" in x:
                return walk(copy.deepcopy(defs[x["$ref"].split("/")[-1]]))
            return {k: walk(v) for k, v in x.items() if k != "$defs"}
        if isinstance(x, list):
            return [walk(v) for v in x]
        return x

    return walk(schema)


GEMINI_SCHEMA = inline_schema(BATCH_SCHEMA)


class GeminiError(Exception):
    """A problem that no other model can fix (bad key, no access): reading pauses and the batch waits."""


class Unavailable(Exception):
    """This model (or every model of a stage) is used up for the day, missing, or failing right now."""

    def __init__(self, msg: str, noted: bool = False):
        super().__init__(msg)
        self.noted = noted  # the reason is already in the notes for the bot's log


def _err(resp) -> tuple[str, str, list]:
    try:
        e = resp.json().get("error", {})
    except ValueError:
        return "", resp.text[:200], []
    return str(e.get("status", "")), str(e.get("message", ""))[:300], e.get("details") or []


def _retry_delay(details: list) -> float | None:
    for d in details:
        if str(d.get("@type", "")).endswith("RetryInfo"):
            m = re.match(r"([\d.]+)s", str(d.get("retryDelay", "")))
            if m:
                return float(m.group(1))
    return None


def _quota_kind(message: str, details: list) -> str:
    """'day' when the daily allowance (or no allowance at all: 'limit: 0') was hit, else 'minute'."""
    for d in details:
        for v in d.get("violations") or []:
            if "PerDay" in str(v.get("quotaId", "")) or str(v.get("quotaValue", "")) == "0":
                return "day"
    return "day" if re.search(r"limit: ?0\b", message) else "minute"


def _text(data: dict) -> tuple[str, str]:
    """(answer text, finish reason) of a generateContent response."""
    cands = data.get("candidates") or []
    if not cands:
        return "", "BLOCKED: " + str((data.get("promptFeedback") or {}).get("blockReason", "no answer"))
    c = cands[0]
    parts = (c.get("content") or {}).get("parts") or []
    return "".join(p.get("text", "") for p in parts if not p.get("thought")), str(c.get("finishReason", ""))


def parse_batch(text: str) -> tuple[Batch | None, int]:
    """The answer as a Batch, keeping every well-formed assessment: (batch or None if not JSON, malformed entries)."""
    t = text.strip()
    t = re.sub(r"^```(?:json)?\s*|\s*```$", "", t)
    try:
        raw = json.loads(t)
    except ValueError:
        return None, 0
    items = raw.get("relevant") if isinstance(raw, dict) else None
    if not isinstance(items, list):
        return None, 0
    good, bad = [], 0
    for it in items:
        try:
            good.append(Assessment.model_validate(it))
        except ValidationError:
            bad += 1
    return Batch(relevant=good), bad


class GeminiInterpreter:
    """Two-stage Gemini reading with per-model daily allowances. Drop-in for llm.Interpreter: assess() returns the same
    dict (model, stop_reason, cost_usd, usage, batch) plus notes (lines for the bot's log) and detail (for decisions.jsonl)."""
    kind, name, free = "gemini", "Gemini", True

    def __init__(self, cfg: dict, key: str | None = None, base_url: str | None = None, sleep=time.sleep):
        self.cfg, self.g = cfg, cfg["gemini"]
        self.key = key if key is not None else gemini_key()
        self.base = (base_url or os.environ.get("GEMINI_BASE_URL") or BASE_URL).rstrip("/")
        self.http = requests.Session()
        self.sleep = sleep
        self.state: dict = {}                # the bot's state (open positions), from bind()
        self.u: dict = {}
        self.no_thinking: set[str] = set()   # models that refused the thinking setting
        self.no_schema: set[str] = set()     # models that refused the answer schema (plain JSON mode instead)
        self.version: dict[str, str] = {}    # models only found on v1beta
        self.skip_logged: dict[str, float] = {}  # when a passing problem with a model was last put in the log

    # ---- daily allowances ---------------------------------------------------------------------------
    def bind(self, state: dict):
        """Keep the request counts in the bot's state, so they survive from one GitHub run to the next. The open
        positions there tell plan() which calls need no re-read."""
        self.state = state
        self.u = state.setdefault("gemini", {})

    def _roll(self, now: datetime | None = None):
        day = (now or utcnow()).astimezone(PACIFIC).date().isoformat()
        if day > self.u.get("day", ""):  # a new Pacific day: Google's daily counts start again
            self.u.update(day=day, used={}, spent={}, held_back={})
        self.u.setdefault("used", {})
        self.u.setdefault("spent", {})
        self.u.setdefault("held_back", {})

    def cap(self, model: str, stage: str) -> int:
        return int(self.g["daily_requests"].get(model, self.g["default_daily_requests"][stage]))

    def left(self, model: str, stage: str) -> int:
        if model in self.u["spent"]:
            return 0
        return max(self.cap(model, stage) - self.u["used"].get(model, 0), 0)

    def models(self, stage: str) -> list[str]:
        return list(self.g[f"{stage}_models"])

    def min_gap_s(self, now: datetime, wk) -> float:
        """Seconds to wait between screen calls so today's allowance lasts until the window closes or the day ends."""
        self._roll(now)
        until = (now.astimezone(PACIFIC) + timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        secs = (min(until, wk.entry_close) - now).total_seconds()
        left = sum(self.left(m, "screen") for m in self.models("screen"))
        gap = secs / left if left else self.g["max_gap_s"]
        gap = min(max(gap, self.g["min_gap_s"]), self.g["max_gap_s"])
        paused = self.u.get("paused_until")
        if paused and paused > now.isoformat():
            gap = max(gap, (datetime.fromisoformat(paused) - now).total_seconds())
        return gap

    def summary(self) -> str:
        self._roll()
        parts = []
        for stage in ("screen", "confirm"):
            for m in self.models(stage):
                s = self.u["spent"].get(m)
                parts.append(f"{m} {self.u['used'].get(m, 0)}/{self.cap(m, stage)}" + (f" ({s})" if s else ""))
        out = ", ".join(parts)
        hb = self.u["held_back"]
        if hb:  # screen calls that passed the bot's first checks but were not worth a re-read (see plan())
            out += "; screen calls not re-read: " + ", ".join(f"{n} {why}" for why, n in sorted(hb.items(), key=lambda x: -x[1]))
        return out

    # ---- one request ----------------------------------------------------------------------------------
    def request_body(self, model: str, stage: str, markets_text: str, user_text: str) -> dict:
        gen = {"maxOutputTokens": int(self.g[f"{stage}_max_output_tokens"]), "responseMimeType": "application/json"}
        if model not in self.no_schema:
            gen["responseJsonSchema"] = GEMINI_SCHEMA
        if model not in self.no_thinking and self.g.get(f"{stage}_thinking"):
            gen["thinkingConfig"] = {"thinkingLevel": self.g[f"{stage}_thinking"]}
        system = INSTRUCTIONS
        if model in self.no_schema:  # plain JSON mode: spell the shape out in words
            system += ('\n\nAnswer with JSON only, in this shape: {"relevant": [{"id": 12, "reason": "one short sentence", '
                       '"calls": [{"market": "BTC", "direction": "short", "expected_move_pct": 2.5, "confidence": 0.7, '
                       '"horizon_hours": 6}]}]}')
        return {"systemInstruction": {"parts": [{"text": system}, {"text": markets_text}]},
                "contents": [{"role": "user", "parts": [{"text": user_text}]}],
                "safetySettings": SAFETY_OFF, "generationConfig": gen}

    def _post(self, model: str, body: dict):
        ver = self.version.get(model, self.g.get("api_version", "v1"))
        return self.http.post(f"{self.base}/{ver}/models/{model}:generateContent", json=body, timeout=self.g["timeout_s"],
                              headers={"x-goog-api-key": self.key, "Content-Type": "application/json"})

    def call(self, model: str, stage: str, markets_text: str, user_text: str, notes: list) -> dict:
        """One reading by one model. Returns {model, batch (None if unusable), finish, usage, seconds, bad}.
        Raises Unavailable (try another model) or GeminiError (no model can help)."""
        self._roll()
        retried_minute = False
        for _ in range(5):
            t0 = time.time()
            try:
                r = self._post(model, self.request_body(model, stage, markets_text, user_text))
            except requests.RequestException as e:  # timeouts, connection resets: the message never holds the key
                raise Unavailable(f"{model}: {type(e).__name__}")
            secs = round(time.time() - t0, 1)
            if r.status_code == 200:
                self.u["used"][model] = self.u["used"].get(model, 0) + 1
                try:
                    data = r.json()
                except ValueError:
                    return {"model": model, "batch": None, "finish": "not JSON", "usage": {}, "seconds": secs, "bad": 0}
                text, finish = _text(data)
                um = data.get("usageMetadata") or {}
                usage = {"input_tokens": um.get("promptTokenCount"), "output_tokens": um.get("candidatesTokenCount"),
                         "thinking_tokens": um.get("thoughtsTokenCount")}
                batch, bad = parse_batch(text) if finish == "STOP" else (None, 0)
                if finish == "STOP" and batch is None:
                    finish = "answer not in the expected shape"
                return {"model": str(data.get("modelVersion") or model), "batch": batch, "finish": finish,
                        "usage": usage, "seconds": secs, "bad": bad}
            status, msg, details = _err(r)
            reasons = {str(d.get("reason", "")) for d in details}
            if r.status_code == 429:
                if _quota_kind(msg, details) == "day":
                    self.u["spent"][model] = "daily limit reached"
                    notes.append(f"Gemini {model}: free daily limit reached, using the next model until midnight Pacific")
                    raise Unavailable(f"{model}: daily limit", noted=True)
                delay = _retry_delay(details) or 20.0
                if retried_minute or delay > self.g["max_retry_wait_s"]:
                    raise Unavailable(f"{model}: per-minute limit")
                retried_minute = True
                self.sleep(delay)
                continue
            if r.status_code == 404 and self.version.get(model) != "v1beta":
                self.version[model] = "v1beta"  # newer or preview models can appear on v1beta first
                continue
            if r.status_code == 404:
                self.u["spent"][model] = "model not found"
                notes.append(f"Gemini {model}: model not found, skipped today ({msg[:120]})")
                raise Unavailable(f"{model}: not found", noted=True)
            if r.status_code == 400 and "API_KEY_INVALID" in reasons:
                raise GeminiError("Gemini says the GEMINI_API_KEY secret is not a valid key")
            if r.status_code in (400, 403) and reasons & KEY_PROBLEMS:
                raise GeminiError(f"Gemini refused the key ({', '.join(sorted(reasons & KEY_PROBLEMS))}): {msg[:200]}")
            if r.status_code == 400 and "thinking" in msg.lower() and model not in self.no_thinking:
                self.no_thinking.add(model)
                continue
            if r.status_code == 400 and "schema" in msg.lower() and model not in self.no_schema:
                self.no_schema.add(model)
                continue
            if r.status_code == 401 or (r.status_code == 400 and status == "FAILED_PRECONDITION"):
                raise GeminiError(f"Gemini refused the key: {r.status_code} {status} {msg[:200]}")
            if r.status_code == 403:  # can be one model only (e.g. needs verification): skip it for today
                self.u["spent"][model] = f"refused: {msg[:80]}"
                notes.append(f"Gemini {model}: refused ({msg[:160]}), skipped today")
                raise Unavailable(f"{model}: refused", noted=True)
            raise Unavailable(f"{model}: {r.status_code} {status} {msg[:160]}")
        raise Unavailable(f"{model}: gave up after retries")

    def read(self, stage: str, markets_text: str, user_text: str, notes: list) -> dict:
        """The first model of the stage that gives a usable reading; Unavailable if none does."""
        self._roll()
        problems = []
        for m in self.models(stage):
            if self.left(m, stage) <= 0:
                continue
            try:
                res = self.call(m, stage, markets_text, user_text, notes)
            except Unavailable as e:
                problems.append(str(e))
                if not e.noted and time.time() - self.skip_logged.get(m, 0) > 1800:  # at most every 30 min per model
                    self.skip_logged[m] = time.time()
                    notes.append(f"Gemini {str(e)[:200]}; used the next model")
                continue
            if res["batch"] is not None:
                return res
            problems.append(f"{m}: {res['finish']}")
            notes.append(f"Gemini {m} gave no usable answer ({res['finish']})")
        raise Unavailable("; ".join(problems) or f"every {stage} model is used up for today")

    # ---- which screen calls get a re-read ------------------------------------------------------------
    @staticmethod
    def _symbol(market: str, markets_text: str) -> str | None:
        """The call's market as listed (trade.xyz names can come without their 'xyz:' prefix), or None if not listed."""
        m = market.strip()
        for s in (m, f"xyz:{m}"):
            if f"- {s}:" in markets_text:
                return s
        return None

    def _passes(self, c, markets_text: str) -> str | None:
        """The listed symbol when this call would pass the bot's first checks (listed, confidence, expected move), else None."""
        T = self.cfg["trading"]
        sym = self._symbol(c.market, markets_text)
        if sym and c.confidence >= T["min_confidence"] and c.expected_move_pct >= T["min_expected_move_pct"]:
            return sym
        return None

    def _holds(self, sym: str, direction: str) -> bool:
        p = (self.state.get("positions") or {}).get(sym)
        return bool(p) and p.get("side") == (1 if direction == "long" else -1)

    def _turned_down(self, now: datetime) -> dict:
        """Markets and directions a re-read did not back within the last confirm_repeat_hours: {"SYM|long": {t, conf}}."""
        cut = (now - timedelta(hours=self.g["confirm_repeat_hours"])).isoformat()
        self.u["turned_down"] = {k: v for k, v in self.u.get("turned_down", {}).items() if v["t"] >= cut}
        return self.u["turned_down"]

    def plan(self, batch: Batch, markets_text: str, now: datetime | None = None) -> tuple[list[int], list[dict], list[dict]]:
        """Which headlines of the screen's reading the stronger model re-reads: (their ids, the screen calls that earned the
        re-read, the screen calls held back with the reason). Only calls that would pass the bot's first checks count, and
        such a call earns a re-read only when
        - the screen is confident enough (confirm_min_screen_confidence, above the bot's own bar): on Dec 11-14, none of
          the 93 screen calls at 0.60-0.69 held up when re-read,
        - the bot does not already hold that market in that direction (the call could not trade), and
        - a re-read in the last confirm_repeat_hours did not already turn down that market and direction, unless the
          screen is now more confident: repeat copies of one story (Dec 13: the same tanker story was flagged 30 times).
        A call held back is never traded (see _screen_only)."""
        now = now or utcnow()
        bar = self.g["confirm_min_screen_confidence"]
        down = self._turned_down(now)
        flagged, flags, held = [], [], []
        for a in batch.relevant:
            for c in a.calls:
                sym = self._passes(c, markets_text)
                if not sym:
                    continue
                call = {"id": a.id, "market": sym, "direction": c.direction, "confidence": round(c.confidence, 3)}
                prev = down.get(f"{sym}|{c.direction}")
                if self.g["confirm_skip_held"] and self._holds(sym, c.direction):
                    held.append(call | {"why": "already holding this direction"})
                elif c.confidence < bar:
                    held.append(call | {"why": f"screen confidence below {bar:.2f}"})
                elif prev and c.confidence <= prev["conf"]:
                    held.append(call | {"why": f"turned down by a re-read in the last {self.g['confirm_repeat_hours']:g} h"})
                else:
                    flags.append(call)
                    if a.id not in flagged:
                        flagged.append(a.id)
        return flagged, flags, held

    def _remember(self, flags: list[dict], confirm: Batch, markets_text: str, now: datetime):
        """After a re-read: note each flagged market and direction the stronger model did not back with a call of its own
        that passes the bot's first checks, so a repeat of the story within confirm_repeat_hours is not re-read again."""
        backed = {f"{sym}|{c.direction}" for a in confirm.relevant for c in a.calls if (sym := self._passes(c, markets_text))}
        down = self.u.setdefault("turned_down", {})
        for f in flags:
            k = f"{f['market']}|{f['direction']}"
            if k in backed:
                down.pop(k, None)
            else:
                down[k] = {"t": now.isoformat(), "conf": max(f["confidence"], down.get(k, {}).get("conf", 0.0))}

    def _screen_only(self, batch: Batch, markets_text: str, keep: set) -> Batch:
        """The screen's reading as the bot acts on it when nothing was re-read: a call that would pass the bot's first checks
        is removed, unless it is in keep (id, market, direction) or on a market the bot already holds that way (the bot
        skips those anyway: they stay in the record, where the first bot's crypto news check looks)."""
        out = []
        for a in batch.relevant:
            calls = [c for c in a.calls if (sym := self._passes(c, markets_text)) is None
                     or (a.id, sym, c.direction) in keep or self._holds(sym, c.direction)]
            out.append(a.model_copy(update={"calls": calls}))
        return Batch(relevant=out)

    # ---- the bot's entry point ----------------------------------------------------------------------
    def assess(self, markets_text: str, user_text: str) -> dict:
        if not self.key:
            raise GeminiError("no GEMINI_API_KEY secret")
        notes: list[str] = []
        self._roll()
        try:
            screen = self.read("screen", markets_text, user_text, notes)
        except GeminiError as e:
            self.u["paused_until"] = (utcnow() + timedelta(minutes=self.g["pause_after_error_min"])).isoformat()
            self.u["last_error"] = f"{utcnow():%Y-%m-%d %H:%M}Z {e}"
            raise
        except Unavailable as e:
            screen = None
            notes.append(f"no Gemini screen model available ({str(e)[:200]}); a stronger model reads this batch")
        now = utcnow()
        flagged, flags, held = self.plan(screen["batch"], markets_text, now) if screen else ([], [], [])
        for h in held:
            self.u["held_back"][h["why"]] = self.u["held_back"].get(h["why"], 0) + 1
        final, confirm = screen, None
        if screen is None or flagged:
            try:
                confirm = final = self.read("confirm", markets_text, user_text, notes)
                if screen:
                    self._remember(flags, confirm["batch"], markets_text, now)
            except (Unavailable, GeminiError) as e:
                if screen is None:
                    raise Unavailable(f"no Gemini model can read now: {str(e)[:300]}")
                keep = self.g["trade_unconfirmed"]
                notes.append(f"no Gemini re-read available ({str(e)[:160]}); "
                             + ("acting on the first reading" if keep else "its calls are dropped"))
        if confirm is None:  # the screen's reading stands, without the calls that needed a re-read
            keep = {(f["id"], f["market"], f["direction"]) for f in flags} if self.g["trade_unconfirmed"] else set()
            final = screen | {"batch": self._screen_only(screen["batch"], markets_text, keep)}
        self.u.pop("last_error", None)
        self.u.pop("paused_until", None)
        if final["bad"]:
            notes.append(f"Gemini {final['model']}: {final['bad']} malformed entries ignored")
        if confirm and screen:
            label = f"{confirm['model']} (re-read after {screen['model']})"
        elif screen and flagged:
            label = f"{screen['model']} (not re-read)"
        else:
            label = final["model"]
        brief = lambda r: {"model": r["model"], "seconds": r["seconds"], "usage": r["usage"],
                           "assessments": [a.model_dump() for a in r["batch"].relevant]}
        n_calls = lambda b: sum(len(a.calls) for a in b.relevant)
        changed = screen is not None and (confirm is not None or n_calls(final["batch"]) < n_calls(screen["batch"]))
        return {"model": label, "stop_reason": "end_turn", "cost_usd": 0.0, "usage": final["usage"], "batch": final["batch"],
                "notes": notes, "detail": {"first_reading": brief(screen) if changed else None, "flagged_ids": flagged,
                                           "held_back": held, "seconds": final["seconds"], "allowance": self.summary()}}
