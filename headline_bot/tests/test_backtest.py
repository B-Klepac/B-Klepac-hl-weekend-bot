"""Offline tests for the backtest: fake GDELT, fake Claude batch server, fake candles. No network."""
from __future__ import annotations
import copy, csv, io, json, os, re, threading, zipfile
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
    assert len(bt.past_weekends(30, datetime(2026, 12, 12, tzinfo=UTC))) == 23  # Jul 3 to Dec 4: after Claude's knowledge ends


def gkg_line(dom, url, title=None):
    f = [""] * 27
    f[0], f[1], f[3], f[4] = "1", "20261205000000", dom, url
    f[26] = f"<PAGE_LINKS>x</PAGE_LINKS><PAGE_TITLE>{title}</PAGE_TITLE>" if title else "<PAGE_LINKS>x</PAGE_LINKS>"
    return "\t".join(f)


class FakeGkg:
    """15-minute GKG files: the 03:00 UTC windows are missing; each other file holds 6 articles, 3 of them usable."""

    def get(self, url, timeout):
        ts = url.rsplit("/", 1)[1][:14]
        if ts[8:] == "030000":
            return SimpleNamespace(status_code=404, content=b"")
        lines = [gkg_line("aol.com", f"https://www.aol.com/finance/oil-{ts}", f"Oil jumps as Gulf tensions rise ({ts})"),
                 gkg_line("iheart.com", f"https://www.iheart.com/x/{ts}", "Not a listed outlet"),
                 gkg_line("indiatimes.com", f"https://timesofindia.indiatimes.com/city/{ts}", "General site: left out"),
                 gkg_line("indiatimes.com", f"https://economictimes.indiatimes.com/markets/{ts}", f"Sensex futures slip ({ts})"),
                 gkg_line("bbc.co.uk", f"https://www.bbc.co.uk/sport/football/{ts}", "A football result"),
                 gkg_line("cointelegraph.com", f"https://cointelegraph.com/news/a-{ts}"),  # no title
                 gkg_line("cointelegraph.com", f"https://cointelegraph.com/news/b-{ts}", f"Bitcoin ETF outflows grow ({ts})")]
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr(f"{ts}.gkg.csv", "\n".join(lines) + "\n")
        return SimpleNamespace(status_code=200, content=buf.getvalue())


def test_history_from_gkg_files(tmp_path, monkeypatch):
    monkeypatch.setattr(bt, "DIR", str(tmp_path))
    monkeypatch.setattr(bt, "utcnow", lambda: datetime(2026, 12, 12, 8, tzinfo=UTC))
    logs = []
    bt.history(1, 5, log=logs.append, sess=FakeGkg())
    rows = list(csv.DictReader(open(tmp_path / "headlines" / f"{FRI}.csv")))
    assert len(rows) == 198 * 3  # 200 windows from Fri 21:15 to Sun 23:00 UTC, two missing, 3 usable articles each
    assert {(r["domain"], r["group"]) for r in rows} == {("aol.com", "news"), ("indiatimes.com", "news"), ("cointelegraph.com", "crypto")}
    assert rows[0]["seen"] == "2026-12-04T21:15:00+00:00" and rows[-1]["seen"] == "2026-12-06T23:00:00+00:00"
    assert any("2 of 200 GDELT windows missing" in m for m in logs)
    bt.history(1, 5, log=logs.append, sess=FakeGkg())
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
