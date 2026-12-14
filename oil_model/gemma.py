"""Gemma 4 on the Gemini API's free tier, for the oil model's backtest.

Free-tier limits for Gemma (per Google project and model, reported mid-to-late 2026; Google publishes no table): about 30
requests a minute, about 16,000 input tokens a minute (which also caps a single request), about 14,400 requests a day.
The token limit is the binding one, so requests are paced by an estimate of their input tokens. Gemma's daily allowance is
separate from the Gemini models the headline bot reads with, so this never uses the live bots' Gemini quota; it does share
Gemma's per-minute allowance with the price-aware headline bot, so run it on weekdays, when that bot is idle.

The key (GEMINI_API_KEY) travels in a request header, never in a URL or log.
"""
from __future__ import annotations
import json, os, re, threading, time
from collections import deque
from concurrent.futures import ThreadPoolExecutor, as_completed
import requests
from headline_bot.gemini import BASE_URL, KEY_PROBLEMS, SAFETY_OFF, GeminiError, _err, _quota_kind, _retry_delay, _text, gemini_key

CHARS_PER_TOKEN = 4.0   # measured about 4.3 on the screen prompts; a little on the safe side


def est_tokens(*texts: str) -> int:
    return int(sum(len(t) for t in texts) / CHARS_PER_TOKEN) + 50


class Pacer:
    """Keeps requests and estimated input tokens inside per-minute budgets (sliding 60-second window), thread-safe."""

    def __init__(self, rpm: int, tpm: int, clock=time.monotonic, sleep=time.sleep):
        self.rpm, self.tpm, self.clock, self.sleep = rpm, tpm, clock, sleep
        self.events: deque = deque()   # (time, tokens)
        self.lock = threading.Lock()
        self.hold_until = 0.0

    def hold(self, seconds: float):
        """After a per-minute 429: nobody sends for this long."""
        with self.lock:
            self.hold_until = max(self.hold_until, self.clock() + seconds)

    def take(self, tokens: int):
        """Wait until a request of this size fits, record it, and return its handle (for release())."""
        tokens = min(tokens, self.tpm)
        while True:
            with self.lock:
                now = self.clock()
                while self.events and now - self.events[0][0] >= 60:
                    self.events.popleft()
                used = sum(e[1] for e in self.events)
                wait = self.hold_until - now
                if wait <= 0 and len(self.events) < self.rpm and used + tokens <= self.tpm:
                    ev = [now, tokens]
                    self.events.append(ev)
                    return ev
                if wait <= 0:
                    wait = 60 - (now - self.events[0][0]) + 0.05 if self.events else 1.0
            self.sleep(max(0.2, min(wait, 30)))

    def adjust(self, ev, tokens: int):
        """Replace a request's estimated size with what the server counted."""
        with self.lock:
            ev[1] = tokens

    def release(self, ev):
        """A request the server turned away unprocessed (busy, network error) does not count against the budget."""
        with self.lock:
            try:
                self.events.remove(ev)
            except ValueError:
                pass


def parse_json(text: str, key: str) -> dict | None:
    """The first JSON object in the answer that has `key` (tolerates code fences and text around it)."""
    t = re.sub(r"```(?:json)?", "", text or "")
    dec = json.JSONDecoder()
    for m in re.finditer(r"\{", t):
        try:
            obj, _ = dec.raw_decode(t[m.start():])
        except ValueError:
            continue
        if isinstance(obj, dict) and key in obj:
            return obj
    return None


class Gemma:
    """generateContent with fallbacks for features a model refuses, retries when the free tier is busy, and pacing."""

    def __init__(self, models: list[str], pacer: "Pacer | dict[str, Pacer]", thinking: str | None = "HIGH", max_output_tokens: int = 16000,
                 timeout_s: int = 300, busy_retry_s=(15, 45, 90), key: str | None = None, base_url: str | None = None,
                 sleep=time.sleep, alternate: bool = False):
        # alternate: when a model is busy, limited or hangs, try the next model at once and pause only after all were tried
        # (Gemma's free tier answers "high demand" to about half the requests; each model has its own allowance)
        self.alternate = alternate
        # one pacer per model: Google's per-minute limits are per model
        self.models, self.thinking = models, thinking
        self.pacers = pacer if isinstance(pacer, dict) else {m: pacer for m in models}
        self.max_out, self.timeout, self.busy_retry_s = max_output_tokens, timeout_s, list(busy_retry_s)
        self.key = key if key is not None else gemini_key()
        self.base = (base_url or os.environ.get("GEMINI_BASE_URL") or BASE_URL).rstrip("/")
        self.http = requests.Session()
        self.http.mount("https://", requests.adapters.HTTPAdapter(pool_connections=8, pool_maxsize=16))
        self.sleep = sleep
        self.off: dict[str, set] = {"schema": set(), "thinking": set(), "system": set(), "safety": set()}
        self.spent: set[str] = set()   # models out of daily allowance (or missing)
        self.lock = threading.Lock()
        self.stats: dict[str, dict[str, int]] = {m: {"sent": 0, "ok": 0, "busy": 0, "limit": 0, "other": 0} for m in models}
        self.ratio = 1.0   # tokens Google counted / our estimate, learned from answers (prompts with numbers run about 1.3)

    def count(self, model: str, what: str):
        with self.lock:
            self.stats.setdefault(model, {}).setdefault(what, 0)
            self.stats[model][what] += 1

    def stats_line(self) -> str:
        return "; ".join(f"{m}: " + ", ".join(f"{k} {v}" for k, v in st.items()) for m, st in self.stats.items()) + \
            f"; tokens counted/estimated {self.ratio:.2f}"

    def body(self, model: str, system: str, user: str, schema: dict | None) -> dict:
        gen = {"maxOutputTokens": self.max_out, "responseMimeType": "application/json"}
        if schema and model not in self.off["schema"]:
            gen["responseJsonSchema"] = schema
        if self.thinking and model not in self.off["thinking"]:
            gen["thinkingConfig"] = {"thinkingLevel": self.thinking}
        b = {"contents": [{"role": "user", "parts": [{"text": user}]}], "generationConfig": gen}
        if model in self.off["system"]:
            b["contents"][0]["parts"][0]["text"] = system + "\n\n---\n\n" + user
        else:
            b["systemInstruction"] = {"parts": [{"text": system}]}
        if model not in self.off["safety"]:
            b["safetySettings"] = SAFETY_OFF
        return b

    def call(self, model: str, system: str, user: str, schema: dict | None, key: str, notes: list, once: bool = False) -> dict | None:
        """One answer from one model: {model, data, finish, usage, seconds}; None if this model can't answer now. once: give up
        on the first busy answer, per-minute limit, timeout or unusable answer instead of waiting and retrying here."""
        busy, sent_without = 0, set()
        pacer = self.pacers[model]
        raw = est_tokens(system, user)
        for _ in range(12):
            ev = pacer.take(int(raw * self.ratio))
            self.count(model, "sent")
            t0 = time.time()
            try:
                r = self.http.post(f"{self.base}/v1beta/models/{model}:generateContent", json=self.body(model, system, user, schema),
                                   timeout=self.timeout, headers={"x-goog-api-key": self.key, "Content-Type": "application/json"})
            except requests.RequestException as e:
                self.count(model, "other")
                notes.append(f"{model}: {type(e).__name__}")
                if once or busy >= len(self.busy_retry_s):
                    return None
                self.sleep(self.busy_retry_s[busy])
                busy += 1
                continue
            secs = round(time.time() - t0, 1)
            if r.status_code == 200:
                self.count(model, "ok")
                try:
                    data = r.json()
                except ValueError:
                    notes.append(f"{model}: answer not JSON")
                    return None
                text, finish = _text(data)
                um = data.get("usageMetadata") or {}
                usage = {"in": um.get("promptTokenCount"), "out": um.get("candidatesTokenCount"), "think": um.get("thoughtsTokenCount")}
                if usage["in"]:
                    pacer.adjust(ev, int(usage["in"]))
                    with self.lock:
                        self.ratio = 0.8 * self.ratio + 0.2 * usage["in"] / raw
                obj = parse_json(text, key) if finish in ("STOP", "MAX_TOKENS") else None
                if obj is None:
                    notes.append(f"{model}: finish {finish}, no usable JSON ({len(text)} chars)")
                    if once or busy >= len(self.busy_retry_s):
                        return None
                    busy += 1
                    continue
                return {"model": str(data.get("modelVersion") or model), "data": obj, "finish": finish, "usage": usage, "seconds": secs}
            status, msg, details = _err(r)
            low, reasons = msg.lower(), {str(d.get("reason", "")) for d in details}
            if r.status_code == 429:
                if _quota_kind(msg, details) == "day":
                    with self.lock:
                        self.spent.add(model)
                    notes.append(f"{model}: daily limit reached")
                    return None
                delay = _retry_delay(details) or 30.0
                self.count(model, "limit")
                pacer.hold(min(delay, 90))
                quota = ",".join(f"{v.get('quotaId', '?')}={v.get('quotaValue', '?')}" for d in details for v in d.get("violations") or [])
                notes.append(f"{model}: per-minute limit ({quota or msg[:80]}), waiting {delay:.0f}s")
                if once:
                    return None
                continue
            if r.status_code == 400 and "API_KEY_INVALID" in reasons:
                raise GeminiError("the GEMINI_API_KEY secret is not a valid key")
            if r.status_code in (400, 403) and reasons & KEY_PROBLEMS:
                raise GeminiError(f"the key was refused ({', '.join(sorted(reasons & KEY_PROBLEMS))})")
            if r.status_code in (500, 503, 504) or status in ("UNAVAILABLE", "DEADLINE_EXCEEDED") or "high demand" in low or "overloaded" in low:
                if r.status_code == 500 and schema and model not in self.off["schema"]:
                    self.off["schema"].add(model)   # Gemma's free tier was reported to fail with answer schemas ("Internal error")
                    notes.append(f"{model}: 500 with the answer schema, retrying without it")
                    continue
                self.count(model, "busy")
                # no pacer.release(ev): Google counts a busy request's input tokens against the per-minute allowance too
                # (refunding them led to "GenerateContentInputTokensPerModelPerMinute" 429s on 2026-12-14)
                if once:
                    notes.append(f"{model}: busy ({r.status_code})")
                    return None
                if busy >= len(self.busy_retry_s):
                    notes.append(f"{model}: busy ({r.status_code}), giving up on this model for this request")
                    return None
                notes.append(f"{model}: busy ({r.status_code}), retry {busy + 1}")
                self.sleep(self.busy_retry_s[busy])
                busy += 1
                continue
            dropped = None
            if r.status_code == 400:
                for feat, words in (("thinking", ("thinking",)), ("system", ("instruction",)), ("schema", ("schema",)), ("safety", ("safety", "harm"))):
                    if any(w in low for w in words) and feat not in sent_without:
                        dropped = feat
                        break
            if dropped:
                # another worker may have dropped it already while this request was in flight: retry either way
                with self.lock:
                    self.off[dropped].add(model)
                sent_without.add(dropped)
                notes.append(f"{model}: 400 with the {dropped} setting, retrying without it")
                continue
            if r.status_code == 404 or (r.status_code == 400 and ("not found" in low or "not supported" in low)):
                with self.lock:
                    self.spent.add(model)
                notes.append(f"{model}: not available ({r.status_code} {msg[:80]})")
                return None
            if r.status_code in (401, 403):
                raise GeminiError(f"refused: {r.status_code} {status} {msg[:200]}")
            notes.append(f"{model}: {r.status_code} {status} {msg[:160]}")
            return None
        return None

    def ask(self, system: str, user: str, schema: dict | None, key: str, order: list[str] | None = None) -> dict:
        """The first model's usable answer (models tried in `order`, default self.models), or {'error': ...}."""
        if not self.key:
            raise GeminiError("no GEMINI_API_KEY secret")
        notes = []
        if self.alternate:
            for pause in [0] + self.busy_retry_s:
                if pause:
                    self.sleep(pause)
                for m in order or self.models:
                    if m in self.spent:
                        continue
                    res = self.call(m, system, user, schema, key, notes, once=True)
                    if res:
                        return res | {"notes": notes}
                if all(m in self.spent for m in order or self.models):
                    break
            return {"error": "; ".join(notes)[-500:] or "no model left today"}
        for m in order or self.models:
            if m in self.spent:
                continue
            res = self.call(m, system, user, schema, key, notes)
            if res:
                return res | {"notes": notes}
        return {"error": "; ".join(notes)[-500:] or "no model left today"}


def run_all(gemma: Gemma, reqs: list[dict], done: set[str], write, budget_s: float, workers: int = 4, log=print,
            on_progress=None, progress_every: int = 20, spread: bool = False) -> dict:
    """Send every request whose id is not in done, in parallel, until the time budget runs out. write(record) is called (under a
    lock) for each answer; on_progress() every progress_every answers. spread: requests take turns on which model goes
    first (each model has its own per-minute allowance). Returns counts."""
    todo = [r for r in reqs if r["id"] not in done]
    stop_at = time.time() + budget_s
    lock = threading.Lock()
    counts = {"todo": len(todo), "ok": 0, "failed": 0, "skipped_time": 0}

    def one(rq, k):
        if time.time() > stop_at or (gemma.models and all(m in gemma.spent for m in gemma.models)):
            return rq, None
        order = gemma.models[k % len(gemma.models):] + gemma.models[:k % len(gemma.models)] if spread else None
        return rq, gemma.ask(rq["system"], rq["user"], rq.get("schema"), rq["key"], order=order)

    with ThreadPoolExecutor(workers) as ex:
        futs = [ex.submit(one, rq, k) for k, rq in enumerate(todo)]
        for f in as_completed(futs):
            rq, res = f.result()
            with lock:
                if res is None:
                    counts["skipped_time"] += 1
                    continue
                if "error" in res:
                    counts["failed"] += 1
                    log(f"{rq['id']}: failed: {res['error'][:200]}")
                    continue
                counts["ok"] += 1
                write({"id": rq["id"], "model": res["model"], "data": res["data"], "finish": res["finish"],
                       "usage": res["usage"], "seconds": res["seconds"], "notes": res.get("notes", [])[-5:]})
                if counts["ok"] % progress_every == 0:
                    log(f"{counts['ok']} answered, {counts['failed']} failed, {len(todo) - counts['ok'] - counts['failed']} left. "
                        f"{gemma.stats_line()}")
                    if on_progress:
                        on_progress()
    return counts
