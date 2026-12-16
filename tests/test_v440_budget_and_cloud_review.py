"""v4.4.0 Pass A Stage 1 — Gemini API Budget Governor, API Code Review & /web/api/budget."""
from __future__ import annotations

from datetime import datetime, timezone
import io
import json
import os
from pathlib import Path
import stat
import subprocess
import sys
import time
import urllib.error

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import agy_nexus.config as cfg  # noqa: E402
from agy_nexus import api_digest  # noqa: E402
from agy_nexus import bg_api_runner  # noqa: E402
from agy_nexus import cloud_http  # noqa: E402
from agy_nexus import cloud_plan as cp  # noqa: E402
from agy_nexus import cloud_review as cr  # noqa: E402
from agy_nexus import cloud_visual_audit as cva  # noqa: E402
from agy_nexus import gemini_budget as gb  # noqa: E402
from agy_nexus import gemini_spend_latch as gsl  # noqa: E402
from agy_nexus import launcher_capability as lc  # noqa: E402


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


def _make_http_429(message: str, status: str = "RESOURCE_EXHAUSTED", code: int = 429) -> urllib.error.HTTPError:
    payload = json.dumps({"error": {"code": code, "status": status, "message": message}}).encode("utf-8")
    return urllib.error.HTTPError("https://generativelanguage.googleapis.com/v1beta/models/x:generateContent", code, "Too Many Requests", {}, io.BytesIO(payload))


def _init_clean_git_repo(repo: Path) -> None:
    repo.mkdir(parents=True, exist_ok=True)
    for args in (["init", "-q"], ["config", "user.email", "t@t"], ["config", "user.name", "t"]):
        subprocess.run(["git", "-C", str(repo), *args], check=True)
    (repo / "app.py").write_text("def greet():\n    return 'hi'\n", encoding="utf-8")
    subprocess.run(["git", "-C", str(repo), "add", "app.py"], check=True)
    subprocess.run(["git", "-C", str(repo), "commit", "-qm", "init"], check=True)


def test_spend_latch_reset_classifier_and_body_cache():
    dec15 = datetime(2026, 12, 15, 23, 0, 0, tzinfo=timezone.utc).timestamp()
    assert gsl.next_monthly_pst_reset_epoch(dec15)[1] == "2027-01-01T08:00:00Z"
    pre_pst = datetime(2026, 12, 1, 7, 59, 59, tzinfo=timezone.utc).timestamp()
    at_pst = datetime(2026, 12, 1, 8, 0, 0, tzinfo=timezone.utc).timestamp()
    assert gsl.next_monthly_pst_reset_epoch(pre_pst)[1] == "2026-12-01T08:00:00Z"
    assert gsl.next_monthly_pst_reset_epoch(at_pst)[1] == "2027-01-01T08:00:00Z"
    jul15 = datetime(2026, 7, 15, 12, 0, 0, tzinfo=timezone.utc).timestamp()
    assert gsl.next_monthly_pst_reset_epoch(jul15)[1] == "2026-08-01T07:00:00Z"

    assert gsl.is_spend_cap_429(429, "Monthly spending cap exceeded for project") is True
    assert gsl.is_spend_cap_429("429", "Billing hard limit reached") is True
    assert gsl.is_spend_cap_429(429, "Quota exceeded for billing spend limit") is True
    assert gsl.is_spend_cap_429(429, "Too many requests per minute (RPM limit)") is False
    assert gsl.is_spend_cap_429("429", "Tokens per minute TPM exceeded") is False
    assert gsl.is_spend_cap_429(500, "Monthly spending cap exceeded") is False

    exc = _make_http_429("Monthly spending cap exceeded")
    c1, d1 = gsl.extract_http_error_detail(exc)
    c2, d2 = gsl.extract_http_error_detail(exc)
    assert c1 == "429" and c2 == "429" and d1 == d2
    assert "Monthly spending cap exceeded" in d1 and hasattr(exc, "_agy_cached_body")


def test_budget_spend_cap_latch_gate_and_clear(bg):
    _, _, rpm_latched = gb.handle_api_http_error(_make_http_429("Rate limit RPM exceeded"), source="t")
    assert rpm_latched is False and gb.api_budget_ok() is True

    code, detail, latched = gb.handle_api_http_error(
        _make_http_429("Monthly spending cap exceeded"), source="t", model_key="hydrogen", kind="api_code_review",
    )
    assert code == "429" and "Monthly spending cap exceeded" in detail and latched is True
    st = gb.get_budget_status()
    assert st["state"] == "Cap Reached" and st["spend_cap_reached"] is True and st["api_budget_ok"] is False
    assert gb.api_budget_ok() is False

    gate = gb.acquire_start_gate()
    assert gate["ok"] is False and gate["status"] == "BUDGET_LOW" and gate["reason"] == "SPEND_CAP_REACHED"
    assert gate["budget_state"] == "Cap Reached" and gate["spend_cap_reached"] is True
    assert gb.get_ledger_entries_and_limits()["holds"] == []

    reset_ep = st["spend_cap_latch"]["reset_epoch"]
    rolled = gb.get_budget_status(now_ts=reset_ep + 1.0)
    assert rolled["state"] == "OK" and rolled["spend_cap_reached"] is False and rolled["api_budget_ok"] is True

    gb.record_spend_cap_latch(reason="Billing cap reached", source="test")
    assert gb.get_budget_status()["state"] == "Cap Reached"
    cleared = gb.set_limits({"5h": 6.0})
    assert cleared["state"] == "OK" and cleared["spend_cap_reached"] is False and gb.api_budget_ok() is True


def test_cloud_review_spend_cap_latches_and_short_circuits(bg, monkeypatch, tmp_path):
    repo = tmp_path / "r_cap"
    _init_clean_git_repo(repo)
    (repo / "app.py").write_text("def greet():\n    return 'bye'\n", encoding="utf-8")
    monkeypatch.setattr(cr, "_resolve_praxis_ws", lambda ws="": repo)
    calls: list[str] = []

    def boom_429(model_id: str, prompt: str):
        calls.append(model_id)
        raise _make_http_429("Monthly spending cap exceeded")

    monkeypatch.setattr(cr, "_post_generate", boom_429)
    out1 = json.loads(cr.run_cloud_review(workspace=str(repo)))
    assert out1["status"] == "API_ERROR" and out1["spend_cap_reached"] is True and out1["budget_state"] == "Cap Reached"
    assert gb.get_budget_status()["windows"]["5h"]["spent_usd"] == 0.0

    out2 = json.loads(cr.run_cloud_review(workspace=str(repo)))
    assert out2["status"] == "BUDGET_LOW" and out2["reason"] == "SPEND_CAP_REACHED" and out2["spend_cap_reached"] is True
    assert len(calls) == 1


def test_cloud_plan_visual_audit_and_bg_runner_spend_cap(bg, monkeypatch, tmp_path):
    repo = tmp_path / "r_all"
    _init_clean_git_repo(repo)
    shot = repo / "shot.png"
    shot.write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + b"\x00" * 32)
    cp_calls, va_calls, bg_calls, bridge_calls = [], [], [], []

    monkeypatch.setattr(cp, "_resolve_praxis_ws", lambda ws="": repo)
    monkeypatch.setattr(cp, "_post_generate", lambda m, _p: (cp_calls.append(m), (_ for _ in ()).throw(_make_http_429("Monthly spending cap exceeded"))))
    p1 = json.loads(cp.run_cloud_plan("Plan app", workspace=str(repo), target_files=["app.py"]))
    p2 = json.loads(cp.run_cloud_plan("Plan app", workspace=str(repo), target_files=["app.py"]))
    assert p1["status"] == "API_ERROR" and p1["spend_cap_reached"] is True and p1["budget_state"] == "Cap Reached"
    assert p2["status"] == "BUDGET_LOW" and p2["reason"] == "SPEND_CAP_REACHED" and len(cp_calls) == 1

    gb.set_limits({"5h": 5.0})
    monkeypatch.setattr(cva, "_resolve_praxis_ws", lambda ws="": repo)
    monkeypatch.setattr(cva, "_post_generate", lambda m, _p: (va_calls.append(m), (_ for _ in ()).throw(_make_http_429("Billing cap exceeded"))))
    v1 = json.loads(cva.run_visual_audit(["shot.png"], workspace=str(repo)))
    v2 = json.loads(cva.run_visual_audit(["shot.png"], workspace=str(repo)))
    assert v1["status"] == "API_ERROR" and v1["spend_cap_reached"] is True and v1["budget_state"] == "Cap Reached"
    assert v2["status"] == "BUDGET_LOW" and v2["reason"] == "SPEND_CAP_REACHED" and len(va_calls) == 1

    gb.set_limits({"5h": 5.0})
    req = {"task_kind": "verify", "workspace_path": str(repo), "prompt": "verify app.py", "target_files": ["app.py"], "allow_dirty": True}
    b1 = bg_api_runner.execute_background_api_run(req, post_fn=lambda m, _p: (bg_calls.append(m), (_ for _ in ()).throw(_make_http_429("Monthly spend cap reached")))[1], bg_dir=bg)
    b2 = bg_api_runner.execute_background_api_run(req, post_fn=lambda m, _p: (bg_calls.append(m), {})[1], bg_dir=bg)
    assert b1["status"] == "API_ERROR" and b1["spend_cap_reached"] is True
    assert b2["status"] == "BUDGET_LOW" and b2["reason"] == "SPEND_CAP_REACHED" and b2["spend_cap_reached"] is True and len(bg_calls) == 1

    monkeypatch.setattr(lc, "launcher_api_capable", lambda: True)
    d1 = bg_api_runner.dispatch_background_api_run(req, bg_dir=bg, post_bridge_fn=lambda body: (bridge_calls.append(body), {"ok": True})[1])
    assert d1["status"] == "BUDGET_LOW" and d1["reason"] == "SPEND_CAP_REACHED" and d1["spend_cap_reached"] is True and bridge_calls == []


def _dirty_429_secrets(api_key: str, home_path: str) -> list[str]:
    return [api_key, "AIzaSyFakeKey1234567890", "SecretParam999", "Tok999", "Bear999", "nxl_FakeLeaseToken", home_path]


def _make_dirty_429(api_key: str, home_path: str) -> urllib.error.HTTPError:
    core = (
        f"Monthly spending cap exceeded {api_key} AIzaSyFakeKey1234567890 "
        f"?key=SecretParam999&token=Tok999 Authorization: Bearer Bear999 "
        f"nxl_FakeLeaseToken1234567890 {home_path}/secret/file.py"
    )
    pad = "x" * max(0, 295 - len("RESOURCE_EXHAUSTED | ") - len(core) - len(home_path) // 2)
    msg = f"{core} {pad} {home_path}/secret/file.py"
    payload = json.dumps({"error": {"code": 429, "status": "RESOURCE_EXHAUSTED", "message": msg}}).encode("utf-8")
    url = "https://generativelanguage.googleapis.com/v1beta/models/x:generateContent?key=SecretParam999&token=Tok999"
    exc_msg = f"Too Many Requests Monthly spending cap exceeded ?key=SecretParam999&token=Tok999 {home_path}/secret/file.py"
    return urllib.error.HTTPError(url, 429, exc_msg, {}, io.BytesIO(payload))


def _assert_no_secrets(text: str, secrets: list[str]) -> None:
    for secret in secrets:
        assert secret not in text, f"secret {secret!r} leaked in: {text!r}"


def _read_err_cats(bg: Path) -> list[str]:
    p = bg / "error_events.jsonl"
    if not p.is_file():
        return []
    return [json.loads(ln)["category"] for ln in p.read_text(encoding="utf-8").splitlines() if ln.strip()]


def test_spend_cap_redaction_and_single_telemetry(bg, monkeypatch, tmp_path):
    api_key, home_path = "configured-gemini-secret-777", str(Path.home())
    monkeypatch.setenv("GEMINI_API_KEY", api_key)
    secrets = _dirty_429_secrets(api_key, home_path)

    _, detail, latched = gb.handle_api_http_error(
        _make_dirty_429(api_key, home_path), source="direct", bg_dir=bg, api_key=api_key,
    )
    assert latched is True
    _assert_no_secrets(detail, secrets)
    budget_path, err_path = bg / "gemini_api_budget.json", bg / "error_events.jsonl"
    _assert_no_secrets(budget_path.read_text(encoding="utf-8"), secrets)
    _assert_no_secrets(err_path.read_text(encoding="utf-8"), secrets)
    latch_read = gsl.active_spend_cap_latch(json.loads(budget_path.read_text(encoding="utf-8")), time.time())
    assert latch_read is not None
    _assert_no_secrets(json.dumps(latch_read), secrets)

    dirty_raw = (
        f"Monthly spending cap exceeded {api_key} AIzaSyFakeKey1234567890 "
        f"?key=SecretParam999&token=Tok999 Authorization: Bearer Bear999 "
        f"nxl_FakeLeaseToken1234567890 {home_path}/secret/file.py"
    )
    doc = json.loads(budget_path.read_text(encoding="utf-8"))
    doc["spend_cap_latch"]["reason"] = doc["spend_cap_latch"]["detail"] = dirty_raw
    budget_path.write_text(json.dumps(doc), encoding="utf-8")
    _assert_no_secrets(json.dumps(gsl.active_spend_cap_latch(json.loads(budget_path.read_text(encoding="utf-8")), time.time())), secrets)
    _assert_no_secrets(json.dumps(gb.get_budget_status()), secrets)

    repo = tmp_path / "r_redact"
    _init_clean_git_repo(repo)
    (repo / "shot.png").write_bytes(b"\x89PNG\r\n\x1a\n" + b"\x00\x00\x00\rIHDR" + b"\x00" * 32)
    monkeypatch.setattr(cr, "_resolve_praxis_ws", lambda ws="": repo)
    monkeypatch.setattr(cp, "_resolve_praxis_ws", lambda ws="": repo)
    monkeypatch.setattr(cva, "_resolve_praxis_ws", lambda ws="": repo)
    boom = lambda *_a: (_ for _ in ()).throw(_make_dirty_429(api_key, home_path))

    for fn in (
        lambda: cr.run_cloud_review(workspace=str(repo)),
        lambda: cp.run_cloud_plan("Plan app", workspace=str(repo), target_files=["app.py"]),
        lambda: cva.run_visual_audit(["shot.png"], workspace=str(repo)),
    ):
        err_path.unlink(missing_ok=True)
        gb.set_limits({"5h": 5.0})
        monkeypatch.setattr(cr, "_post_generate", boom)
        monkeypatch.setattr(cp, "_post_generate", boom)
        monkeypatch.setattr(cva, "_post_generate", boom)
        _assert_no_secrets(fn(), secrets)
        assert _read_err_cats(bg) == ["auth_budget_offline"]

    err_path.unlink(missing_ok=True)
    gb.set_limits({"5h": 5.0})
    req = {"task_kind": "verify", "workspace_path": str(repo), "prompt": "verify app.py", "target_files": ["app.py"], "allow_dirty": True}
    res_bg = bg_api_runner.execute_background_api_run(req, post_fn=boom, bg_dir=bg)
    _assert_no_secrets(json.dumps(res_bg), secrets)
    _assert_no_secrets(Path(res_bg["metadata_path"]).read_text(encoding="utf-8"), secrets)
    _assert_no_secrets(budget_path.read_text(encoding="utf-8"), secrets)
    _assert_no_secrets(err_path.read_text(encoding="utf-8"), secrets)
    assert _read_err_cats(bg) == ["auth_budget_offline"]

    err_path.unlink(missing_ok=True)
    gb.set_limits({"5h": 5.0})
    monkeypatch.setattr(cr, "_post_generate", lambda *_a: (_ for _ in ()).throw(_make_http_429("Too many requests per minute (RPM limit)")))
    out_rpm = json.loads(cr.run_cloud_review(workspace=str(repo)))
    assert out_rpm["status"] == "API_ERROR" and not out_rpm.get("spend_cap_reached")
    assert _read_err_cats(bg) == ["rate_limit_429"]


def test_api_digest_spend_cap_latches_redacts_and_short_circuits(bg, monkeypatch, tmp_path):
    api_key, home_path = "configured-digest-secret-888", str(Path.home())
    monkeypatch.setenv("GEMINI_API_KEY", api_key)
    monkeypatch.setenv("AG_BRIDGE_ENV_FILE", str(tmp_path / "missing.env"))
    secrets = _dirty_429_secrets(api_key, home_path)
    active_bundle = {
        "kpis": {"total_conversations": 2, "window_steps": 40},
        "rework_summary": {"edit_ops": 10, "unique_files_edited": 4, "rework_loops": 1, "failed_tool_steps": 1, "tool_success_pct": 95.0},
        "error_summary": {"total_genuine_errors": 1, "by_category": [{"key": "tool_error", "count": 1}]},
        "wire_telemetry": {"mcp_servers": [], "recent_calls": []},
    }
    calls: list[str] = []
    monkeypatch.setattr(
        cloud_http, "post_gemini_generate",
        lambda m, _p: (calls.append(m), (_ for _ in ()).throw(_make_dirty_429(api_key, home_path)))[1],
    )
    r1 = api_digest.evaluate_digest_once(bundle=active_bundle, force=True, bg_dir=bg)
    assert r1["status"] == "error" and len(calls) == 1
    _assert_no_secrets(r1["idle_note"], secrets)
    budget_txt = (bg / "gemini_api_budget.json").read_text(encoding="utf-8")
    _assert_no_secrets(budget_txt, secrets)
    assert json.loads(budget_txt)["spend_cap_latch"]["active"] is True

    r2 = api_digest.evaluate_digest_once(bundle=active_bundle, force=True, bg_dir=bg)
    assert r2["status"] == "skipped_budget" and len(calls) == 1


