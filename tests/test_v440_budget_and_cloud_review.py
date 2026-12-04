"""v4.4.0 Pass A Stage 1 — Gemini API Budget Governor, API Code Review & /web/api/budget."""
from __future__ import annotations

import json
import os
from pathlib import Path
import stat
import sys
import time

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import agy_nexus.config as cfg  # noqa: E402
from agy_nexus import cloud_review as cr  # noqa: E402
from agy_nexus import gemini_budget as gb  # noqa: E402


@pytest.fixture()
def bg(tmp_path, monkeypatch):
    monkeypatch.setattr(cfg, "AGY_BG_DIR", tmp_path)
    monkeypatch.setenv("GEMINI_API_KEY", "test-key-not-real")
    return tmp_path


def test_defaults_and_not_configured(bg, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    st = gb.get_budget_status()
    assert st["state"] == "Not Configured" and st["configured"] is False
    assert [st["windows"][k]["limit_usd"] for k in ("5h", "7d")] == [5.0, 20.0]
    assert "28d" not in st["windows"]
    assert gb.api_budget_ok() is False
    assert json.loads(cr.run_cloud_review())["status"] == "UNCONFIGURED"


def test_gate_hold_and_headroom(bg):
    g = gb.acquire_start_gate()
    assert g["ok"] and g["status"] == "CLEARED"
    assert gb.get_budget_status()["windows"]["5h"]["spent_usd"] == 0.25
    gb.release_hold(g["hold_id"])
    assert gb.get_budget_status()["windows"]["5h"]["spent_usd"] == 0.0
    gb.set_limits({"5h": 1.2})
    assert gb.acquire_start_gate()["ok"]  # 1.20 headroom >= 1.00, takes 0.25 hold
    blocked = gb.acquire_start_gate()  # headroom now 0.95 < 1.00
    assert blocked["status"] == "BUDGET_LOW" and "5h" in blocked["low_windows"]


def test_settle_spend_uses_price_book_and_isolated_file(bg):
    g = gb.acquire_start_gate()
    micros = gb.settle_spend(g["hold_id"], model_key="hydrogen", usage={
        "prompt_tokens": 100_000, "cached_tokens": 20_000, "output_tokens": 2_000, "thinking_tokens": 3_000})
    assert micros > 0
    st = gb.get_budget_status()
    assert st["windows"]["7d"]["spent_usd"] == pytest.approx(micros / 1e6, abs=0.01)
    p = bg / gb.LEDGER_NAME
    assert stat.S_IMODE(p.stat().st_mode) == 0o600
    assert json.loads(p.read_text())["holds"] == []


def test_old_entries_fall_out_of_window(bg):
    p = bg / gb.LEDGER_NAME
    now = time.time()
    p.write_text(json.dumps({"limits_micros": {}, "holds": [], "entries": [
        {"ts": now - 6 * 3600, "micros": 3_000_000}, {"ts": now - 60, "micros": 1_000_000}]}))
    w = gb.get_budget_status()["windows"]
    assert w["5h"]["spent_usd"] == 1.0 and w["7d"]["spent_usd"] == 4.0


@pytest.mark.parametrize("bad", [{"1h": 1}, {"5h": -1}, {"5h": "abc"}, {"5h": True}, {"5h": 1e9}, {}, {"28d": 70.0}])
def test_set_limits_rejects_invalid(bg, bad):
    with pytest.raises(ValueError):
        gb.set_limits(bad)


def test_set_limits_ignores_legacy_28d(bg):
    gb.set_limits({"5h": 5.0, "7d": 20.0, "28d": 70.0})
    st = gb.get_budget_status()
    assert set(st["windows"]) == {"5h", "7d"}
    assert [st["windows"][k]["limit_usd"] for k in ("5h", "7d")] == [5.0, 20.0]


def test_model_escalation_and_prompt_cap():
    assert cr.select_review_model(["src/agy_nexus/stats.py"])[0] == "hydrogen"
    assert cr.select_review_model(["src/agy_nexus/config.py", "src/agy_nexus/auth_util.py"])[0] == "carbon"
    assert cr.select_review_model(["README.md"], release_closeout=True)[0] == "carbon"
    prompt, truncated = cr.build_review_prompt("x" * (cr.MAX_PROMPT_CHARS + 10), [])
    assert truncated and len(prompt) <= cr.MAX_PROMPT_CHARS + 64


def test_verdict_parse_and_wire_cap():
    resp = {"candidates": [{"content": {"parts": [{"text": json.dumps({
        "verdict": "request_changes", "summary": "s" * 900,
        "findings": [{"severity": "high", "file": "a.py", "lines": "L1-L2", "issue": "i" * 900, "fix": "f"}] * 40})}]}}]}
    v = cr.parse_verdict(resp)
    assert v["verdict"] == "REQUEST_CHANGES" and len(v["summary"]) == 300 and len(v["findings"]) == 12
    out = {"ok": True, **v}
    assert len(cr._shrink_to_wire(out).encode()) <= cr.VERDICT_WIRE_BYTES
    assert cr.parse_verdict({"candidates": [{"content": {"parts": [{"text": "not json"}]}}]})["verdict"] == "APPROVE_WITH_NOTES"


def test_cloud_review_end_to_end_mocked(bg, monkeypatch, tmp_path):
    import subprocess
    repo = tmp_path / "repo"
    repo.mkdir()
    for args in (["init", "-q"], ["config", "user.email", "t@t"], ["config", "user.name", "t"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True)
    (repo / "m.py").write_text("def a():\n    return 1\n")
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "i"], check=True)
    (repo / "m.py").write_text("def a():\n    return 2\n")
    monkeypatch.setattr(cr, "_resolve_praxis_ws", lambda ws="": repo)
    seen = {}

    def fake_post(model_id, prompt):
        seen["model"], seen["prompt"] = model_id, prompt
        return {"candidates": [{"content": {"parts": [{"text": json.dumps({"verdict": "APPROVE", "summary": "ok", "findings": []})}]}}],
                "usageMetadata": {"promptTokenCount": 5000, "candidatesTokenCount": 100, "thoughtsTokenCount": 50}}

    monkeypatch.setattr(cr, "_post_generate", fake_post)
    out = json.loads(cr.run_cloud_review(workspace=str(repo)))
    assert out["status"] == "REVIEWED" and out["verdict"] == "APPROVE" and out["model"] == "hydrogen"
    assert "return 2" in seen["prompt"] and out["cost_usd"] >= 0
    st = gb.get_budget_status()
    assert st["windows"]["5h"]["spent_usd"] == pytest.approx(out["cost_usd"], abs=0.01)


def test_cloud_review_api_error_releases_hold(bg, monkeypatch, tmp_path):
    import subprocess
    repo = tmp_path / "r2"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    (repo / "n.py").write_text("x = 1\n")
    monkeypatch.setattr(cr, "_resolve_praxis_ws", lambda ws="": repo)

    def boom(model_id, prompt):
        raise OSError("net down")

    monkeypatch.setattr(cr, "_post_generate", boom)
    out = json.loads(cr.run_cloud_review(workspace=str(repo)))
    assert out["status"] == "API_ERROR"
    assert gb.get_budget_status()["windows"]["5h"]["spent_usd"] == 0.0


def test_budget_web_api_locked_and_unlocked(bg, monkeypatch):
    import asyncio
    from agy_nexus import budget_web_api as bwa

    sent: list[dict] = []

    async def send(m):
        sent.append(m)

    async def run(method, headers, body=b"", client=("127.0.0.1", 50000)):
        sent.clear()
        scope = {"type": "http", "method": method, "headers": headers, "client": client}

        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}

        await bwa.handle_budget_api_request(headers, method, receive, send, scope=scope)
        return sent[0]["status"], json.loads(sent[1]["body"] or b"{}")

    monkeypatch.delenv("AGY_TRUSTED_PROXIES", raising=False)
    monkeypatch.delenv("AGY_RECOVERY_PASSWORD_HASH", raising=False)
    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", "good")
    monkeypatch.setenv("AGY_RECOVERY_ALLOWED_IPS", "127.0.0.1")

    ok_h = [(b"x-nexus-passphrase", b"good")]
    st, body = asyncio.run(run("GET", []))
    assert st == 200 and body == {"ok": True, "locked": True}
    assert asyncio.run(run("POST", [], b"{}"))[0] == 401
    assert asyncio.run(run("POST", [(b"x-nexus-passphrase", b"wrong")], b"{}"))[0] == 401

    st, body = asyncio.run(run("GET", ok_h, client=("203.0.113.10", 50000)))
    assert st == 403 and body["ok"] is False and body["code"] == "RECOVERY_IP_NOT_ALLOWED"
    st, body = asyncio.run(run("POST", ok_h, json.dumps({"limits_usd": {"7d": 30}}).encode(), client=("203.0.113.10", 50000)))
    assert st == 403 and body["ok"] is False and body["code"] == "RECOVERY_IP_NOT_ALLOWED"

    st, body = asyncio.run(run("GET", ok_h))
    assert st == 200 and body["locked"] is False and body["windows"]["7d"]["limit_usd"] == 20.0
    st, body = asyncio.run(run("POST", ok_h, json.dumps({"limits_usd": {"7d": 30}}).encode()))
    assert st == 200 and body["windows"]["7d"]["limit_usd"] == 30.0
    assert asyncio.run(run("POST", ok_h, b'{"limits_usd": {"7d": -5}}'))[0] == 400
    assert asyncio.run(run("POST", ok_h, b"not json"))[0] == 400


def test_request_uses_base_model_ids_and_thinking_config(bg, monkeypatch):
    import io

    captured: dict = {}

    class _Resp(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake_urlopen(req, timeout=0):
        captured["url"] = req.full_url
        captured["body"] = json.loads(req.data.decode())
        captured["key"] = req.get_header("X-goog-api-key")
        return _Resp(b'{"candidates": []}')

    monkeypatch.setattr(cr.urllib.request, "urlopen", fake_urlopen)
    monkeypatch.delenv("AGY_CLOUD_REVIEW_MODEL_HYDROGEN", raising=False)
    monkeypatch.delenv("AGY_CLOUD_REVIEW_MODEL_CARBON", raising=False)

    _, hid = cr.select_review_model(["README.md"])
    _, cid = cr.select_review_model(["src/agy_nexus/middleware.py"])
    assert (hid, cid) == ("gemini-4-hydrogen", "gemini-4-carbon")

    cr._post_generate(hid, "p")
    assert captured["url"].endswith("/models/gemini-4-hydrogen:generateContent")
    gc = captured["body"]["generationConfig"]
    assert "temperature" not in gc and gc["responseMimeType"] == "application/json"
    assert gc["thinkingConfig"] == {"thinkingLevel": "MEDIUM"}
    assert captured["key"] == "test-key-not-real"

    cr._post_generate(cid, "p")
    assert captured["url"].endswith("/models/gemini-4-carbon:generateContent")
    assert captured["body"]["generationConfig"]["thinkingConfig"] == {"thinkingLevel": "HIGH"}


def test_http_exception_releases_hold(bg, monkeypatch, tmp_path):
    """Review finding: http.client.HTTPException (e.g. IncompleteRead) must not leak the $0.25 hold."""
    import http.client
    import subprocess

    repo = tmp_path / "r3"
    repo.mkdir()
    subprocess.run(["git", "-C", str(repo), "init", "-q"], check=True)
    (repo / "k.py").write_text("y = 2\n")
    monkeypatch.setattr(cr, "_resolve_praxis_ws", lambda ws="": repo)

    def boom(model_id, prompt):
        raise http.client.IncompleteRead(b"partial")

    monkeypatch.setattr(cr, "_post_generate", boom)
    out = json.loads(cr.run_cloud_review(workspace=str(repo)))
    assert out["status"] == "API_ERROR"
    assert gb.get_budget_status()["windows"]["5h"]["spent_usd"] == 0.0
