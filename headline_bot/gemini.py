"""Google Gemini reads the headlines, on the free tier of the Gemini API (Google AI Studio key, no billing).

Same instructions, market list, user message and answer shape as the Claude path (llm.py); the bot's code still makes
every trading decision. The free tier allows a fixed number of requests per day for each model (per Google project,
reset at midnight Pacific time), so reading happens in two stages:

    screen    a fast model with a large daily allowance (gemini-3.5-flash-lite, about 500 requests a day) reads every new
              batch of headlines, so news is read within minutes of the bot seeing it;
    re-read   when the screen's reading would open a trade, a stronger model with a small allowance (gemini-4-hydrogen,
              about 20 a day) reads the same batch again, and the bot acts on that second reading.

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
        self.u: dict = {}
        self.no_thinking: set[str] = set()   # models that refused the thinking setting
        self.no_schema: set[str] = set()     # models that refused the answer schema (plain JSON mode instead)
        self.version: dict[str, str] = {}    # models only found on v1beta
        self.skip_logged: dict[str, float] = {}  # when a passing problem with a model was last put in the log

    # ---- daily allowances ---------------------------------------------------------------------------
    def bind(self, state: dict):
        """Keep the request counts in the bot's state, so they survive from one GitHub run to the next."""
        self.u = state.setdefault("gemini", {})

    def _roll(self, now: datetime | None = None):
        day = (now or utcnow()).astimezone(PACIFIC).date().isoformat()
        if day > self.u.get("day", ""):  # a new Pacific day: Google's daily counts start again
            self.u.update(day=day, used={}, spent={})
        self.u.setdefault("used", {})
        self.u.setdefault("spent", {})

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
        return ", ".join(parts)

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

    # ---- the bot's entry point ----------------------------------------------------------------------
    def flagged(self, batch: Batch, markets_text: str) -> list[int]:
        """Headline ids whose screen calls would pass the bot's first checks, so the stronger model should re-read."""
        T = self.cfg["trading"]
        bar = T["min_confidence"] - self.g["confirm_margin"]
        out = []
        for a in batch.relevant:
            for c in a.calls:
                m = c.market.strip()
                listed = f"- {m}:" in markets_text or f"- xyz:{m}:" in markets_text
                if listed and c.confidence >= bar and c.expected_move_pct >= T["min_expected_move_pct"]:
                    out.append(a.id)
                    break
        return out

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
        flagged = self.flagged(screen["batch"], markets_text) if screen else []
        final, confirm = screen, None
        if screen is None or flagged:
            try:
                confirm = final = self.read("confirm", markets_text, user_text, notes)
            except (Unavailable, GeminiError) as e:
                if screen is None:
                    raise Unavailable(f"no Gemini model can read now: {str(e)[:300]}")
                keep = self.g["trade_unconfirmed"]
                notes.append(f"no Gemini re-read available ({str(e)[:160]}); "
                             + ("acting on the first reading" if keep else "its calls are dropped"))
                if not keep:
                    final = screen | {"batch": Batch(relevant=[a.model_copy(update={"calls": []}) for a in screen["batch"].relevant])}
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
        return {"model": label, "stop_reason": "end_turn", "cost_usd": 0.0, "usage": final["usage"], "batch": final["batch"],
                "notes": notes, "detail": {"first_reading": brief(screen) if (screen and confirm) else None,
                                           "flagged_ids": flagged, "seconds": final["seconds"], "allowance": self.summary()}}
