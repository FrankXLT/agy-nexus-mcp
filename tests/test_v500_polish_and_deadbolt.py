"""tests/test_v500_polish_and_deadbolt.py — Wave E Polish (1-3), Web UI Rules & Deadbolt Auth regressions."""
from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import subprocess
import sys
import threading
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
V9_DIR = REPO_ROOT / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import visual_matrix, visual_matrix_auth  # noqa: E402
from agy_nexus.visual_matrix_auth import DeadboltAuthError  # noqa: E402


def _run_node_v9(tmp_path: Path, name: str, files: list[str], body: str) -> dict[str, Any]:
    script_path = tmp_path / name
    prelude = f"""
const fs = require("fs"), vm = require("vm");
const elems = {{}};
const makeClassList = (el) => ({{
  _set: new Set(),
  add(...xs) {{ xs.forEach((x) => this._set.add(x)); el.className = Array.from(this._set).join(" "); }},
  remove(...xs) {{ xs.forEach((x) => this._set.delete(x)); el.className = Array.from(this._set).join(" "); }},
  contains(x) {{ return this._set.has(x); }},
}});
function mkEl(id, tag = "div") {{
  if (id && elems[id]) return elems[id];
  const el = {{
    id: id || "", tagName: String(tag).toUpperCase(), _html: "", textContent: "",
    className: "", style: {{}}, dataset: {{}}, hidden: false, open: false,
    children: [], parentNode: null, attrs: {{}},
    setAttribute(k, v) {{ this.attrs[k] = String(v); }},
    removeAttribute(k) {{ delete this.attrs[k]; }},
    querySelectorAll() {{ return []; }},
    querySelector() {{ return null; }},
  }};
  el.classList = makeClassList(el);
  Object.defineProperty(el, "innerHTML", {{ get() {{ return el._html; }}, set(v) {{ el._html = String(v ?? ""); }} }});
  if (id) elems[id] = el;
  return el;
}}
const store = {{}};
const ctx = {{
  console, Math, Number, String, Array, Object, Set, Map, JSON, Date, RegExp, Error, Promise,
  URLSearchParams, WeakMap, WeakSet, Intl, setTimeout, clearTimeout,
  localStorage: {{ getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => {{ store[k] = String(v); }}, removeItem: (k) => {{ delete store[k]; }} }},
  sessionStorage: {{ getItem: () => null, setItem() {{}}, removeItem() {{}} }},
  location: {{ pathname: "/web/", search: "", hash: "#analytics", href: "http://localhost/web/", origin: "http://localhost", hostname: "localhost" }},
  history: {{ replaceState() {{}} }}, getComputedStyle: () => ({{ getPropertyValue: () => "" }}),
  addEventListener() {{}}, dispatchEvent() {{}},
  document: {{
    readyState: "complete", documentElement: {{ dataset: {{ theme: "white" }}, setAttribute() {{}}, getAttribute: () => "white" }},
    createElement: (tag) => mkEl("", tag), getElementById: (id) => elems[id] || null, querySelector: () => null, querySelectorAll: () => [], addEventListener() {{}},
  }},
}};
ctx.window = ctx.globalThis = ctx;
for (const rel of {json.dumps(files)}) vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR))} + "/" + rel, "utf8"), ctx);
const V9 = ctx.AgyV9;
{body}
"""
    script_path.write_text(prelude, encoding="utf-8")
    proc = subprocess.run(["node", str(script_path)], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node script failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_polish1_wire_by_product_renders_measured_bytes(tmp_path: Path) -> None:
    body = """
const wireSub = mkEl("v9WireSub", "div"), wireClient = mkEl("v9WireClientHost", "div");
V9.Analytics.renderWireSection({
  wire_telemetry: {
    total_recorded_calls: 22, avg_kb: 7.0, max_kb: 12.5, budget_compliance_pct: 100,
    by_product: {
      "Antigravity IDE": { calls: 18, bytes: 135168, tokens: 99999 },
      "Gemini Web": { calls: 4, kb: 20.5 },
    },
    recent_calls: [],
  },
});
console.log(JSON.stringify({ wireHtml: wireClient.innerHTML, wireSub: wireSub.textContent }));
"""
    out = _run_node_v9(tmp_path, "v500_polish1_wire.cjs", ["v9_state.js", "v9_analytics_state.js", "v9_analytics.js"], body)
    html = out["wireHtml"]
    assert "Antigravity IDE: 18 (132.0 KB)" in html
    assert "Gemini Web &amp; Cloud: 4 (20.5 KB)" in html
    assert "tok)" not in html and "99,999" not in html and "99999" not in html


def test_polish2a_errors_card_collapses_zero_error_strip(tmp_path: Path) -> None:
    body = """
const host = mkEl("v9ErrorsCard", "section");
V9.ErrorsCard.render({
  error_summary: { total_errors: 0, total_calls: 42, success_rate_pct: 100, stream_drops: { total: 0 }, demo: true, daily_stacked: [] },
});
const calmHtml = host.innerHTML, calmClass = host.className;
V9.ErrorsCard.render({
  error_summary: {
    total_errors: 0, total_calls: 50, success_rate_pct: 100,
    stream_drops: { total: 2 },
    daily_stacked: [{ date: "2026-12-01", total: 0 }],
    by_category: [{ key: "timeout_stream_drop", count: 0, pct_of_calls: 0 }],
  },
});
const dropsOnlyHtml = host.innerHTML;
V9.ErrorsCard.render({
  error_summary: {
    total_errors: 2, total_calls: 50, success_rate_pct: 96,
    stream_drops: { total: 1 },
    daily_stacked: [{ date: "2026-12-01", timeout_stream_drop: 2, total: 2 }],
    by_category: [{ key: "timeout_stream_drop", count: 2, pct_of_calls: 4.0 }],
  },
});
const activeHtml = host.innerHTML;
console.log(JSON.stringify({ calmHtml, calmClass, dropsOnlyHtml, activeHtml }));
"""
    out = _run_node_v9(tmp_path, "v500_polish2a_err.cjs", ["v9_state.js", "v9_errors_card.js"], body)
    assert "v9-err-calm" in out["calmHtml"] and "hidden" not in out["calmClass"]
    assert "<svg" not in out["calmHtml"] and "v9-err-strip" not in out["calmHtml"]
    assert "<table" in out["dropsOnlyHtml"] and "Timeout or Stream Drop" in out["dropsOnlyHtml"]
    assert "<svg" not in out["dropsOnlyHtml"] and "v9-err-strip" not in out["dropsOnlyHtml"]
    assert '<svg class="v9-err-strip"' in out["activeHtml"]


def test_polish2b_3_css_budgets_and_webui_rules() -> None:
    analytics_css = (V9_DIR / "v9_analytics.css").read_text(encoding="utf-8")
    ws_css = (V9_DIR / "v9_workspace.css").read_text(encoding="utf-8")
    ws_notes_css = (V9_DIR / "v9_workspace_notes.css").read_text(encoding="utf-8")
    rules_md = (REPO_ROOT / ".agents" / "rules" / "web-ui.md").read_text(encoding="utf-8")

    m_mobile = re.search(r"@media \(max-width: 639px\) \{(.*?)\n  @media", analytics_css, re.S)
    assert m_mobile is not None, "Missing @media (max-width: 639px) block in v9_analytics.css"
    mobile_blk = m_mobile.group(1)
    for col in (3, 4):
        assert f".v9-billing-table th:nth-child({col})" in mobile_blk
        assert f".v9-billing-table td:nth-child({col})" in mobile_blk
    assert re.search(
        r"\.v9-billing-table th:nth-child\(3\).*?\.v9-billing-table td:nth-child\(4\)\s*\{\s*padding-inline:\s*6px;",
        mobile_blk,
        re.S,
    )
    assert re.search(r"\.v9-ws-context\s+\.v9-ws-notes-proj-signal\s*\{[^}]*align-self:\s*center", ws_css)
    assert re.search(r"\.v9-ws-notes-proj-signal\s*\{[^}]*align-self:\s*center", ws_notes_css)

    touched_files = [
        V9_DIR / "v9_analytics.js",
        V9_DIR / "v9_errors_card.js",
        V9_DIR / "v9_analytics.css",
        V9_DIR / "v9_workspace.css",
        V9_DIR / "v9_workspace_notes.css",
        SRC_DIR / "agy_nexus" / "visual_matrix_auth.py",
        SRC_DIR / "agy_nexus" / "visual_matrix.py",
        REPO_ROOT / ".agents" / "rules" / "web-ui.md",
    ]
    for path in touched_files:
        text = path.read_text(encoding="utf-8")
        assert len(text.splitlines()) <= 500, f"{path} exceeds 500 lines"
        if path.suffix == ".css":
            assert "!important" not in text, f"!important found in {path}"

    assert "Two-Tier Screenshot Separation" in rules_md
    assert "deadbolt_auth" in rules_md and "?demo=1" in rules_md


def test_resolve_deadbolt_password_env_file_and_symlink_safety(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(visual_matrix_auth, "_DOCKER_SECRETS", tmp_path / "missing_docker_secrets.env")
    monkeypatch.setattr(visual_matrix_auth, "_read_container_recovery_password", lambda *_a, **_kw: "")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("AGY_RECOVERY_PASSWORD", raising=False)
    monkeypatch.delenv("AG_BRIDGE_ENV_FILE", raising=False)

    env_file = tmp_path / "secrets.env"
    env_file.write_text('# header\nexport AGY_RECOVERY_PASSWORD="quoted-pw-123"\n', encoding="utf-8")
    monkeypatch.setenv("AG_BRIDGE_ENV_FILE", str(env_file))
    assert visual_matrix_auth.resolve_deadbolt_password() == "quoted-pw-123"

    env_file.write_text("AGY_RECOVERY_PASSWORD=plain-pw-456\n", encoding="utf-8")
    assert visual_matrix_auth.resolve_deadbolt_password() == "plain-pw-456"

    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", "env-override-789")
    assert visual_matrix_auth.resolve_deadbolt_password() == "env-override-789"
    monkeypatch.delenv("AGY_RECOVERY_PASSWORD", raising=False)

    real_file = tmp_path / "real.env"
    real_file.write_text("AGY_RECOVERY_PASSWORD=should-not-read\n", encoding="utf-8")
    sym_file = tmp_path / "sym.env"
    sym_file.symlink_to(real_file)
    monkeypatch.setenv("AG_BRIDGE_ENV_FILE", str(sym_file))
    assert visual_matrix_auth.resolve_deadbolt_password() == ""

    bad_utf8 = tmp_path / "bad_utf8.env"
    bad_utf8.write_bytes(b"\xff\xfeAGY_RECOVERY_PASSWORD=bad\n")
    monkeypatch.setenv("AG_BRIDGE_ENV_FILE", str(bad_utf8))
    assert visual_matrix_auth.resolve_deadbolt_password() == ""
    monkeypatch.setenv("AG_BRIDGE_ENV_FILE", str(tmp_path))
    assert visual_matrix_auth.resolve_deadbolt_password() == ""
    huge_file = tmp_path / "huge.env"
    huge_file.write_text("#" * 65_600 + "\nAGY_RECOVERY_PASSWORD=past-cap\n", encoding="utf-8")
    monkeypatch.setenv("AG_BRIDGE_ENV_FILE", str(huge_file))
    assert visual_matrix_auth.resolve_deadbolt_password() == ""


def test_read_container_recovery_password_cases(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[list[str], dict[str, Any]]] = []
    monkeypatch.delenv("AGY_BRIDGE_CONTAINER_NAME", raising=False)

    def _fake_run(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        calls.append((cmd, kwargs))
        return subprocess.CompletedProcess(
            cmd, 0, stdout=json.dumps(["PATH=/usr/bin", "AGY_RECOVERY_PASSWORD= ctr=pw-42 \n"]), stderr=""
        )

    monkeypatch.setattr(visual_matrix_auth.shutil, "which", lambda name: "/usr/bin/docker" if name == "docker" else None)
    monkeypatch.setattr(visual_matrix_auth.subprocess, "run", _fake_run)
    assert visual_matrix_auth._read_container_recovery_password() == "ctr=pw-42"
    assert calls[-1][0] == ["/usr/bin/docker", "inspect", "--format", "{{json .Config.Env}}", "ag-bridge-mcp"]
    assert calls[-1][1]["shell"] is False and calls[-1][1]["timeout"] == 3.0

    monkeypatch.setenv("AGY_BRIDGE_CONTAINER_NAME", "custom_bridge-1.0")
    assert visual_matrix_auth._read_container_recovery_password() == "ctr=pw-42"
    assert calls[-1][0][-1] == "custom_bridge-1.0"

    # Invalid container names must return "" without invoking docker.
    calls.clear()
    for bad_name in ("-leading-dash", ".leading-dot", "bad space", "bad;id", "ag-bridge\n"):
        monkeypatch.setenv("AGY_BRIDGE_CONTAINER_NAME", bad_name)
        assert visual_matrix_auth._read_container_recovery_password() == ""
        assert visual_matrix_auth._read_container_recovery_password(bad_name) == ""
    assert calls == []
    monkeypatch.delenv("AGY_BRIDGE_CONTAINER_NAME", raising=False)

    # Missing docker binary returns "" without invoking subprocess.run.
    monkeypatch.setattr(visual_matrix_auth.shutil, "which", lambda _name: None)
    assert visual_matrix_auth._read_container_recovery_password() == ""
    assert calls == []

    # Nonzero return code, invalid/non-list JSON, timeout, and OSError all return "".
    monkeypatch.setattr(visual_matrix_auth.shutil, "which", lambda _name: "/usr/bin/docker")
    monkeypatch.setattr(
        visual_matrix_auth.subprocess, "run",
        lambda cmd, **_kw: subprocess.CompletedProcess(cmd, 1, stdout="", stderr="No such object"),
    )
    assert visual_matrix_auth._read_container_recovery_password() == ""
    for bad_stdout in ("not-json", "null", '{"a": 1}', json.dumps(["AGY_RECOVERY_PASSWORD=   "])):
        monkeypatch.setattr(
            visual_matrix_auth.subprocess, "run",
            lambda cmd, out=bad_stdout, **_kw: subprocess.CompletedProcess(cmd, 0, stdout=out, stderr=""),
        )
        assert visual_matrix_auth._read_container_recovery_password() == ""
    for exc in (subprocess.TimeoutExpired(["docker"], 3.0), OSError("boom")):
        def _raise(*_a: Any, err: Exception = exc, **_kw: Any) -> Any:
            raise err
        monkeypatch.setattr(visual_matrix_auth.subprocess, "run", _raise)
        assert visual_matrix_auth._read_container_recovery_password() == ""


def test_resolve_deadbolt_password_container_fallback_and_precedence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(visual_matrix_auth, "_DOCKER_SECRETS", tmp_path / "missing_docker_secrets.env")
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.delenv("AGY_RECOVERY_PASSWORD", raising=False)
    monkeypatch.delenv("AG_BRIDGE_ENV_FILE", raising=False)
    monkeypatch.setattr(visual_matrix_auth, "_read_container_recovery_password", lambda: "container-pw-999")

    assert visual_matrix_auth.resolve_deadbolt_password() == "container-pw-999"

    env_file = tmp_path / "secrets.env"
    env_file.write_text("AGY_RECOVERY_PASSWORD=file-pw-555\n", encoding="utf-8")
    monkeypatch.setenv("AG_BRIDGE_ENV_FILE", str(env_file))
    assert visual_matrix_auth.resolve_deadbolt_password() == "file-pw-555"

    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", "env-pw-111")
    assert visual_matrix_auth.resolve_deadbolt_password() == "env-pw-111"


def test_authenticate_deadbolt_session_loopback_and_errors(monkeypatch: pytest.MonkeyPatch) -> None:
    secret = "SuperSecretTestPw_9981!"
    state: dict[str, Any] = {"mode": "200", "seen_pw": None, "path": None}

    class _Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            state["path"] = self.path
            length = int(self.headers.get("Content-Length") or 0)
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
            state["seen_pw"] = payload.get("password")
            mode = state["mode"]
            if mode == "200":
                body = json.dumps({"authenticated": True}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.send_header("Set-Cookie", "agy_deadbolt=sess_tok_42; Path=/; HttpOnly; SameSite=Strict")
                self.end_headers()
                self.wfile.write(body)
            elif mode == "403":
                body = json.dumps({"code": "RECOVERY_IP_NOT_ALLOWED", "error": "IP blocked"}).encode("utf-8")
                self.send_response(403)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            else:
                body = json.dumps({"error": "Invalid credentials"}).encode("utf-8")
                self.send_response(401)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base_url = f"http://127.0.0.1:{server.server_port}"
    try:
        cookies = visual_matrix_auth.authenticate_deadbolt_session(base_url, password=secret)
        assert state["path"] == "/web/api/auth/verify" and state["seen_pw"] == secret
        assert cookies == [{
            "name": "agy_deadbolt",
            "value": "sess_tok_42",
            "url": base_url,
            "path": "/",
            "httpOnly": True,
            "secure": False,
            "sameSite": "Strict",
        }]

        state["mode"] = "403"
        with pytest.raises(DeadboltAuthError) as exc_403:
            visual_matrix_auth.authenticate_deadbolt_session(base_url, password=secret)
        msg_403 = str(exc_403.value)
        assert "RECOVERY_IP_NOT_ALLOWED" in msg_403 and "172.18.0.1" in msg_403
        assert secret not in msg_403

        state["mode"] = "401"
        with pytest.raises(DeadboltAuthError) as exc_401:
            visual_matrix_auth.authenticate_deadbolt_session(base_url, password=secret)
        msg_401 = str(exc_401.value)
        assert "401" in msg_401 and secret not in msg_401

        monkeypatch.setattr(visual_matrix_auth, "resolve_deadbolt_password", lambda: "")
        with pytest.raises(DeadboltAuthError) as exc_missing:
            visual_matrix_auth.authenticate_deadbolt_session(base_url)
        assert "172.18.0.1" in str(exc_missing.value)
    finally:
        server.shutdown()
        server.server_close()


def test_run_visual_matrix_deadbolt_auth_and_watch_sha(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    watched = tmp_path / "app.js"
    watched.write_text("console.log('v1');\n", encoding="utf-8")
    spec_base = {"base_url": "http://127.0.0.1:8765", "deadbolt_auth": True, "entries": [{"name": "home", "path": "/web"}]}

    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", "SecretAlpha!")
    sha_a = visual_matrix.compute_watch_sha(str(tmp_path), [str(watched)], spec_base)
    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", "SecretBeta!")
    sha_b = visual_matrix.compute_watch_sha(str(tmp_path), [str(watched)], {**spec_base, "recovery_password": "Leak"})
    assert sha_a == sha_b
    sha_no_auth = visual_matrix.compute_watch_sha(str(tmp_path), [str(watched)], {**spec_base, "deadbolt_auth": False})
    assert sha_no_auth != sha_a

    spec_file = tmp_path / "matrix.json"
    spec_file.write_text(json.dumps({
        "base_url": "http://127.0.0.1:8765",
        "deadbolt_auth": True,
        "themes": ["light"],
        "viewports": ["1440"],
        "entries": [{"name": "home", "path": "/web"}],
    }), encoding="utf-8")

    cdp_calls: list[tuple[str, Any]] = []

    class _FakeCDP:
        def call(self, method: str, params: Any = None) -> dict[str, Any]:
            cdp_calls.append((method, params))
            return {"success": True}

    class _FakeBrowser:
        def __init__(self, binary: str) -> None:
            self.binary = binary

        def __enter__(self) -> _FakeCDP:
            return _FakeCDP()

        def __exit__(self, *args: Any) -> None:
            return None

    monkeypatch.setattr(visual_matrix, "discover_browser_binary", lambda _bp=None: "/usr/bin/fake-chrome")
    monkeypatch.setattr(visual_matrix, "HeadlessBrowser", _FakeBrowser)
    monkeypatch.setattr(visual_matrix, "_render_case", lambda cdp, c, sp: {"ok": True, "failures": [], "png": b"PNGDATA"})

    auth_bases: list[str] = []
    fake_cookie = {"name": "agy_deadbolt", "value": "tok", "url": "http://127.0.0.1:8765", "path": "/", "httpOnly": True, "secure": False, "sameSite": "Strict"}

    def _fake_auth(base: str, **_kw: Any) -> list[dict[str, Any]]:
        auth_bases.append(base)
        return [fake_cookie]

    monkeypatch.setattr(visual_matrix, "authenticate_deadbolt_session", _fake_auth)
    res_ok = visual_matrix.run_visual_matrix(str(spec_file), out_dir=str(tmp_path / "out1"), cache_dir=str(tmp_path / "cache1"), no_cache=True)
    assert res_ok["ok"] is True and res_ok["rendered_count"] == 1
    assert auth_bases == ["http://127.0.0.1:8765"]
    assert ("Network.enable", None) in cdp_calls
    assert ("Network.setCookie", fake_cookie) in cdp_calls

    def _fail_auth(_base: str, **_kw: Any) -> list[dict[str, Any]]:
        raise DeadboltAuthError("Deadbolt auth rejected client IP (403 RECOVERY_IP_NOT_ALLOWED). Include 172.18.0.1.")

    monkeypatch.setattr(visual_matrix, "authenticate_deadbolt_session", _fail_auth)
    res_err = visual_matrix.run_visual_matrix(str(spec_file), out_dir=str(tmp_path / "out2"), cache_dir=str(tmp_path / "cache2"), no_cache=True)
    assert res_err["ok"] is False
    assert res_err["failures"][0]["check"] == "matrix_error"
    assert "RECOVERY_IP_NOT_ALLOWED" in res_err["failures"][0]["measured"]


def test_run_visual_matrix_deadbolt_auth_e2e_loopback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    secret, state = "LoopbackE2E_Pw!", {"mode": "200", "seen_pw": None, "path": None}

    class _Handler(BaseHTTPRequestHandler):
        def do_POST(self) -> None:  # noqa: N802
            state["path"] = self.path
            state["seen_pw"] = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8")).get("password")
            if state["mode"] == "302":
                self.send_response(302)
                self.send_header("Location", "http://127.0.0.1:1/steal")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            body = json.dumps({"authenticated": True}).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Set-Cookie", "agy_deadbolt=e2e_tok_77; Path=/; HttpOnly; SameSite=Strict")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    base_url = f"http://127.0.0.1:{server.server_port}"
    try:
        monkeypatch.setattr(visual_matrix_auth, "_DOCKER_SECRETS", tmp_path / "missing.env")
        monkeypatch.setenv("HOME", str(tmp_path))
        for k in ("AGY_RECOVERY_PASSWORD", "AG_BRIDGE_ENV_FILE", "AGY_BRIDGE_CONTAINER_NAME"):
            monkeypatch.delenv(k, raising=False)
        for pvar in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
            monkeypatch.setenv(pvar, "http://127.0.0.1:9")
        monkeypatch.setattr(visual_matrix_auth.shutil, "which", lambda n: "/usr/bin/docker" if n == "docker" else None)
        monkeypatch.setattr(visual_matrix_auth.subprocess, "run", lambda cmd, **_kw: subprocess.CompletedProcess(cmd, 0, stdout=json.dumps([f"AGY_RECOVERY_PASSWORD={secret}"]), stderr=""))
        cdp_calls: list[tuple[str, Any]] = []

        class _FakeCDP:
            def call(self, method: str, params: Any = None) -> dict[str, Any]:
                cdp_calls.append((method, params))
                return {"success": True}

        class _FakeBrowser:
            def __init__(self, binary: str) -> None: self.binary = binary
            def __enter__(self) -> _FakeCDP: return _FakeCDP()
            def __exit__(self, *args: Any) -> None: return None

        monkeypatch.setattr(visual_matrix, "discover_browser_binary", lambda _bp=None: "/usr/bin/fake-chrome")
        monkeypatch.setattr(visual_matrix, "HeadlessBrowser", _FakeBrowser)
        monkeypatch.setattr(visual_matrix, "_render_case", lambda cdp, c, sp: {"ok": True, "failures": [], "png": b"PNGDATA"})
        spec_file = tmp_path / "e2e_matrix.json"
        spec_file.write_text(json.dumps({"base_url": base_url, "deadbolt_auth": True, "themes": ["light"], "viewports": ["1440"], "entries": [{"name": "home", "path": "/web"}]}), encoding="utf-8")

        res_ok = visual_matrix.run_visual_matrix(str(spec_file), out_dir=str(tmp_path / "out_ok"), cache_dir=str(tmp_path / "c_ok"), no_cache=True)
        assert res_ok["ok"] is True and state["path"] == "/web/api/auth/verify" and state["seen_pw"] == secret
        assert ("Network.enable", None) in cdp_calls and any(m == "Network.setCookie" and p["name"] == "agy_deadbolt" and p["value"] == "e2e_tok_77" for m, p in cdp_calls)

        state["mode"] = "302"
        res_redir = visual_matrix.run_visual_matrix(str(spec_file), out_dir=str(tmp_path / "out_302"), cache_dir=str(tmp_path / "c_302"), no_cache=True)
        assert res_redir["ok"] is False and "redirect" in res_redir["failures"][0]["measured"].lower() and secret not in res_redir["failures"][0]["measured"]

        with pytest.raises(DeadboltAuthError) as exc_ui:
            visual_matrix_auth.authenticate_deadbolt_session(f"http://admin:secret_pw@127.0.0.1:{server.server_port}", password=secret)
        assert "userinfo" in str(exc_ui.value).lower() and "secret_pw" not in str(exc_ui.value)
    finally:
        server.shutdown()
        server.server_close()
