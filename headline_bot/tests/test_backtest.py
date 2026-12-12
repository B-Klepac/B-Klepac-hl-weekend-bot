"""Offline tests for the backtest: fake GDELT, fake Claude batch server, fake candles. No network."""
from __future__ import annotations
import copy, csv, json, os, re, threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer
from types import SimpleNamespace

import pytest

from headline_bot import backtest as bt
from headline_bot.config import CONFIG
from headline_bot.llm import BATCH_SCHEMA, Batch

UTC = timezone.utc
FRI = "2026-12-04"
WK = bt.weekend_of(FRI)  # opens Fri 2026-12-04 21:00 UTC


def test_batch_schema_matches_sdk():
    tr = pytest.importorskip("anthropic.lib._parse._transform")
    assert BATCH_SCHEMA == tr.to_json_output_format(Batch)["schema"]


def test_past_weekends():
    keys = lambda now, n: [w.key for w in bt.past_weekends(n, now)]
    assert keys(datetime(2026, 12, 12, 8, tzinfo=UTC), 3) == ["2026-12-04", "2026-11-27", "2026-11-20"]
    assert keys(datetime(2026, 12, 14, 1, tzinfo=UTC), 1) == ["2026-12-11"]  # Monday: the weekend's entries are over
    assert len(bt.past_weekends(30, datetime(2026, 12, 12, tzinfo=UTC))) == 12  # GDELT only keeps about 3 months


class FakeGdelt:
    """Articles in 15-minute steps: 100, 200, 300 (more than one page holds), 10."""

    def __init__(self, a):
        self.arts, self.calls = [], 0
        for slot, n in enumerate((100, 200, 300, 10)):
            t = a + timedelta(minutes=15 * slot)
            self.arts += [{"url": f"https://www.reuters.com/business/{slot}-{i}", "title": f"Headline {slot} {i}", "domain": "reuters.com",
                           "language": "English", "seendate": t.strftime("%Y%m%dT%H%M%SZ")} for i in range(n)]

    def get(self, url, params, timeout):
        self.calls += 1
        a, b = (datetime.strptime(params[k], "%Y%m%d%H%M%S").replace(tzinfo=UTC) for k in ("startdatetime", "enddatetime"))
        page = [x for x in self.arts if a <= bt._seen(x) < b][:250]
        return SimpleNamespace(status_code=200, text=json.dumps({"articles": page}) if page else "{}")


def test_gdelt_pages_on_first_seen_time(monkeypatch):
    monkeypatch.setattr(bt, "GDELT_GAP_S", 0)
    g, logs = FakeGdelt(WK.open), []
    got = bt.gdelt_window(g, "q", WK.open, WK.open + timedelta(hours=3), logs.append)
    assert len(got) == len({x["url"] for x in got}) == 560  # 50 of the 300 in one step can't be reached
    assert g.calls == 4 and any("some missed" in m for m in logs)
    assert bt.keep({"title": "x", "url": "https://www.bbc.com/sport/football/1"}) is False
    assert bt.keep({"title": "x", "url": "https://www.reuters.com/business/energy/opec-1"}) is True


class FakeGdeltDomains:
    """Refuses OR lists longer than 4 domains, and ft.com; otherwise one story per domain every 3 hours (the first in /sport/)."""

    def __init__(self):
        self.calls = 0

    def get(self, url, params, timeout):
        self.calls += 1
        doms = re.findall(r"domain:([\w.]+)", params["query"])
        if len(doms) > 4 or "ft.com" in doms:
            return SimpleNamespace(status_code=200, text="Your query was too short or too long.")
        a, b = (datetime.strptime(params[k], "%Y%m%d%H%M%S").replace(tzinfo=UTC) for k in ("startdatetime", "enddatetime"))
        arts = []
        for d in doms:
            for k in range(int((b - a) / timedelta(hours=3)) + 1):
                t = a + timedelta(hours=3 * k)
                if t < b:
                    arts.append({"url": f"https://www.{d}/{'sport' if k == 0 else 'business'}/{t:%d%H%M}", "domain": d, "language": "English",
                                 "title": f"{d} reports market story number {t:%d%H%M}", "seendate": t.strftime("%Y%m%dT%H%M%SZ")})
        arts.sort(key=lambda x: x["seendate"])
        return SimpleNamespace(status_code=200, text=json.dumps({"articles": arts[:250]}) if arts else "{}")


def test_history_splits_refused_queries_and_drops_sections(tmp_path, monkeypatch):
    monkeypatch.setattr(bt, "DIR", str(tmp_path))
    monkeypatch.setattr(bt, "GDELT_GAP_S", 0)
    monkeypatch.setattr(bt, "utcnow", lambda: datetime(2026, 12, 12, 8, tzinfo=UTC))
    fake = FakeGdeltDomains()
    monkeypatch.setattr(bt.requests, "Session", lambda: SimpleNamespace(get=fake.get, headers={}))
    logs = []
    bt.history(2, 5, log=logs.append)
    assert sorted(os.listdir(tmp_path / "headlines")) == ["2026-11-27.csv", "2026-12-04.csv"]
    rows = list(csv.DictReader(open(tmp_path / "headlines" / "2026-12-04.csv")))
    doms = {r["domain"] for r in rows}
    assert "ft.com" not in doms and {"reuters.com", "coindesk.com", "investing.com"} <= doms
    assert not any("/sport/" in r["url"] for r in rows) and len(rows) == len(doms) * 16  # 17 slots of 3h in 50h, first dropped
    assert any("GDELT refuses ft.com" in m for m in logs) and any(m.startswith("2026-12-04: ") for m in logs)
    bt.history(2, 5, log=logs.append)
    assert logs[-1].startswith("0 weekends to fetch")


def price_paths():
    """BTC falls 4% from 3h to 5h after the open; ETH rises 5% from 1h to 2h; NVDA is flat."""
    o = WK.open.timestamp() * 1000

    def ramp(p0, move, t0_h, t1_h):
        return lambda t: p0 * (1 + move * min(1.0, max(0.0, (t - o - t0_h * 3.6e6) / ((t1_h - t0_h) * 3.6e6))))
    return {"BTC": ramp(100_000, -0.04, 3, 5), "ETH": ramp(3_000, 0.05, 1, 2), "xyz:NVDA": lambda t: 180.0}


class PathHL:
    IV = {"5m": 300_000, "15m": 900_000, "1h": 3_600_000}

    def __init__(self):
        self.paths = price_paths()

    def asset_ctxs(self, dex=""):
        return [{"name": s, "adv_usd": 50e6, "mid": f(0)} for s, f in self.paths.items() if (s.startswith(dex + ":") if dex else ":" not in s)]

    def candles(self, coin, interval, start_ms, end_ms=None):
        ms, f = self.IV[interval], self.paths[coin]
        out, t = [], start_ms // ms * ms
        while t < end_ms:
            o_, c_ = f(t), f(t + ms - 1)
            out.append({"t": t, "o": o_, "h": max(o_, c_), "l": min(o_, c_), "c": c_, "v": 1.0})
            t += ms
        return out


def write_headlines(d, rows, fri=FRI):
    wk = bt.weekend_of(fri)
    os.makedirs(os.path.join(d, "headlines"), exist_ok=True)
    with open(os.path.join(d, "headlines", f"{fri}.csv"), "w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["seen", "domain", "title", "url", "group"])
        w.writeheader()
        for mins, title in rows:
            w.writerow({"seen": (wk.open + timedelta(minutes=mins)).isoformat(), "domain": "reuters.com", "title": title, "url": "", "group": "news"})


HEADLINES = [(5, "Hackers drain $400 million from major Ethereum bridge"),
             (6, "Hackers drain $400 million from major Ethereum bridge, report says"),  # near duplicate: dropped
             (50, "US to impose sweeping new export controls on AI chips to China"),
             (55, "Exchange insolvency rumours swirl as bitcoin withdrawals halted"),
             (170, "Nvidia wins approval to resume China chip sales, officials say"),
             (175, "Local bakery wins regional bread award")]


def test_build_requests_steps_chunks_and_context(tmp_path, monkeypatch):
    monkeypatch.setattr(bt, "DIR", str(tmp_path))
    write_headlines(str(tmp_path), HEADLINES)
    cfg = copy.deepcopy(CONFIG)
    cfg["llm_max_batch"] = 1
    u = bt.build_universe(PathHL(), CONFIG["universe"])
    reqs, index = bt.build_requests(cfg, u, [FRI])
    assert [len(v["uids"]) for v in index.values()] == [1, 1, 1, 1, 1]  # the near duplicate is gone; 1 headline per request
    assert [v["t"][11:16] for v in index.values()] == ["21:20", "22:00", "22:00", "00:00", "00:00"]
    assert all(re.fullmatch(r"[A-Za-z0-9_-]{1,64}", r["custom_id"]) for r in reqs)
    p = reqs[2]["params"]
    assert p["model"] == "claude-opus-5-5" and p["output_config"]["format"]["schema"] == BATCH_SCHEMA
    assert p["system"][-1]["cache_control"] == {"type": "ephemeral", "ttl": "1h"} and "thinking" not in p
    msg = p["messages"][0]["content"]
    assert "Earlier headlines" in msg and "export controls" in msg and "[1]" in msg and "Exchange insolvency" in msg.split("New headlines")[1]
    assert 0 < bt.estimate_usd(reqs, CONFIG["usd_per_mtok"], 2500) < 0.5


class BatchServer(BaseHTTPRequestHandler):
    """Just enough of the Message Batches API: create, retrieve, results."""
    created, answers = [], {}

    def _send(self, code, body, ctype="application/json"):
        data = body.encode() if isinstance(body, str) else json.dumps(body).encode()
        self.send_response(code)
        self.send_header("content-type", ctype)
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def _batch(self, status):
        return {"id": "msgbatch_test", "type": "message_batch", "processing_status": status, "created_at": "2026-12-12T00:00:00Z",
                "expires_at": "2026-12-13T00:00:00Z", "ended_at": None, "archived_at": None, "cancel_initiated_at": None,
                "request_counts": {"processing": 0, "succeeded": len(self.created[-1]), "errored": 0, "canceled": 0, "expired": 0},
                "results_url": f"http://127.0.0.1:{self.server.server_port}/results"}

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["content-length"])))
        BatchServer.created.append(body["requests"])
        self._send(200, self._batch("in_progress"))

    def do_GET(self):
        if self.path.startswith("/results"):
            lines = []
            for r in self.created[-1]:
                ans = self.answers.get(r["custom_id"], {"relevant": []})
                lines.append(json.dumps({"custom_id": r["custom_id"], "result": {"type": "succeeded", "message": {
                    "id": "msg_1", "type": "message", "role": "assistant", "model": "claude-opus-5-5",
                    "content": [{"type": "thinking", "thinking": "", "signature": "x"}, {"type": "text", "text": json.dumps(ans)}],
                    "stop_reason": "end_turn", "stop_sequence": None,
                    "usage": {"input_tokens": 1000, "output_tokens": 2000, "cache_read_input_tokens": 3000, "cache_creation_input_tokens": 0}}}}))
            return self._send(200, "\n".join(lines) + "\n", "application/binary")
        self._send(200, self._batch("ended"))

    def log_message(self, *a):
        pass


def test_pilot_collect_simulate_end_to_end(tmp_path, monkeypatch):
    monkeypatch.setattr(bt, "DIR", str(tmp_path))
    monkeypatch.setattr(bt, "HL", PathHL)
    write_headlines(str(tmp_path), HEADLINES)
    srv = HTTPServer(("127.0.0.1", 0), BatchServer)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test")
    monkeypatch.setenv("ANTHROPIC_BASE_URL", f"http://127.0.0.1:{srv.server_port}")
    BatchServer.created.clear()
    logs = []
    bt.submit(pilot=True, max_usd=30, force=False, log=logs.append)
    sent = BatchServer.created[-1]
    assert len(sent) == 3 and sent[0]["params"]["output_config"]["effort"] == "medium"  # 21:20, 22:00 and 00:00 steps
    cid = {r["custom_id"]: r for r in sent}
    first, second, third = sorted(cid)
    call = lambda m, d, e, c, h: {"market": m, "direction": d, "expected_move_pct": e, "confidence": c, "horizon_hours": h}
    BatchServer.answers = {
        first: {"relevant": [{"id": 1, "reason": "bridge hack", "calls": [call("ETH", "short", 3.0, 0.8, 12)]}]},
        second: {"relevant": [{"id": 1, "reason": "export controls", "calls": [call("NVDA", "short", 3.0, 0.7, 48)]},
                              {"id": 2, "reason": "exchange risk", "calls": [call("BTC", "short", 3.0, 0.9, 6)]}]},
        third: {"relevant": [{"id": 1, "reason": "China sales resume", "calls": [call("xyz:NVDA", "long", 3.0, 0.75, 48)]}]},
    }
    bt.submit(pilot=False, max_usd=30, force=False, log=logs.append)
    assert any("still out" in m for m in logs)  # the pilot has to be collected first
    bt.collect(log=logs.append)
    meta = bt.load_meta()
    assert meta["batches"][0]["collected"]["succeeded"] == 3 and meta["batches"][0]["collected"]["output_tokens"] == 6000
    assert abs(meta["batches"][0]["collected"]["cost_usd"] - round(3 * 0.5 * (1000 * 4 + 2000 * 20 + 3000 * 0.2) / 1e6, 2)) < 0.006
    write_headlines(str(tmp_path), HEADLINES, "2026-11-27")  # a second, older weekend
    logs.clear()
    bt.submit(pilot=False, max_usd=0.08, force=False, log=logs.append)
    assert "nothing fits under the cap" in logs[-1] and len(BatchServer.created) == 1
    bt.estimate(log=logs.append)
    assert logs[-1].startswith("total estimated $")
    bt.submit(pilot=False, max_usd=30, force=False, log=logs.append)
    assert len(BatchServer.created) == 2 and all(r["custom_id"].startswith("2026-11-27_") for r in BatchServer.created[-1])
    bt.collect(log=logs.append)
    assert sorted(os.listdir(tmp_path / "llm")) == ["2026-11-27.jsonl", "2026-12-04.jsonl"]
    bt.simulate(log=logs.append, hl=PathHL())
    trades = {t["market"]: t for t in csv.DictReader(open(tmp_path / "trades.csv"))}
    assert trades["ETH"]["reason"] == "stop" and -40 < float(trades["ETH"]["pnl_usd"]) < -25  # 3% stop on $860
    assert trades["BTC"]["reason"] == "time" and float(trades["BTC"]["pnl_usd"]) > 0
    assert trades["xyz:NVDA"]["reason"] == "reversed_by_headline" and float(trades["xyz:NVDA"]["pnl_usd"]) < 0  # costs only
    calls = list(csv.DictReader(open(tmp_path / "calls.csv")))
    assert [c["action"] for c in calls] == ["open", "open", "open", "close"]
    assert "Do Claude's calls point the right way?" in open(tmp_path / "report.md").read()
    srv.shutdown()
