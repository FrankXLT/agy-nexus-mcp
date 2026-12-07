"""tests/test_v500_api_digest.py — Category 4 Scheduled API Digest, GEMINI_API_KEY Loader & Frontend Contracts."""
from __future__ import annotations

import asyncio
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import threading
import time
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCRIPTS_DIR = REPO_ROOT / "scripts"
V9_DIR = REPO_ROOT / "web" / "v9"
for p in (SRC_DIR, SCRIPTS_DIR):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from agy_nexus import api_digest, cloud_http, config as cfg, gemini_budget, gemini_key, model_pricing, wire_schemas  # noqa: E402
import check_model_drift  # noqa: E402
import export_depersonalized_showcase as eds  # noqa: E402


def _run_node_v9(tmp_path: Path, name: str, files: list[str], body: str) -> dict[str, Any]:
    script_path = tmp_path / name
    prelude = f"""
const fs = require("fs"), vm = require("vm");
const elems = {{}}, listeners = {{}};
const makeClassList = (el) => ({{
  _set: new Set(),
  add(...xs) {{ xs.forEach((x) => this._set.add(x)); el.className = Array.from(this._set).join(" "); }},
  remove(...xs) {{ xs.forEach((x) => this._set.delete(x)); el.className = Array.from(this._set).join(" "); }},
  toggle(x, f) {{ f === undefined ? (this._set.has(x) ? this._set.delete(x) : this._set.add(x)) : (f ? this._set.add(x) : this._set.delete(x)); el.className = Array.from(this._set).join(" "); return this._set.has(x); }},
  contains(x) {{ return this._set.has(x); }},
}});
function mkEl(id, tag = "div") {{
  if (id && elems[id]) return elems[id];
  const el = {{
    id: id || "", tagName: String(tag).toUpperCase(), _html: "", textContent: "", value: "",
    className: "", style: {{}}, dataset: {{}}, hidden: false, disabled: false, checked: false,
    children: [], parentNode: null, attrs: {{}}, _ev: {{}},
    get firstChild() {{ return this.children[0] || null; }},
    get nextSibling() {{
      if (!this.parentNode) return null;
      const idx = this.parentNode.children.indexOf(this);
      return idx >= 0 ? (this.parentNode.children[idx + 1] || null) : null;
    }},
    setAttribute(k, v) {{ this.attrs[k] = String(v); if (k === "id") {{ this.id = String(v); elems[this.id] = this; }} }},
    getAttribute(k) {{ return k in this.attrs ? this.attrs[k] : (k === "id" ? this.id : null); }},
    removeAttribute(k) {{ delete this.attrs[k]; }},
    appendChild(child) {{ if (child) {{ child.parentNode = this; this.children.push(child); }} return child; }},
    append(...kids) {{ kids.forEach((k) => this.appendChild(k)); }},
    insertBefore(n, ref) {{ if (!n) return n; n.parentNode = this; const i = ref ? this.children.indexOf(ref) : -1; if (i >= 0) this.children.splice(i, 0, n); else this.children.push(n); return n; }},
    removeChild(child) {{ const i = this.children.indexOf(child); if (i >= 0) {{ this.children.splice(i, 1); child.parentNode = null; }} return child; }},
    contains(other) {{ return Boolean(other && (other === this || this.children.some((c) => c === other || c.contains?.(other)))); }},
    closest(sel) {{
      let cur = this;
      while (cur) {{
        if ((sel.startsWith("#") && cur.id === sel.slice(1)) || (sel.startsWith(".") && cur.classList?.contains(sel.slice(1)))) return cur;
        cur = cur.parentNode;
      }}
      return null;
    }},
    addEventListener(ev, fn) {{ (this._ev[ev] = this._ev[ev] || []).push(fn); }},
    dispatchEvent(ev) {{ if (ev && !ev.target) ev.target = this; (this._ev[ev.type] || []).forEach((fn) => fn(ev)); }},
    focus() {{}},
    querySelector(sel) {{ return this.querySelectorAll(sel)[0] || null; }},
    querySelectorAll(sel) {{
      const out = [];
      const walk = (n) => (n.children || []).forEach((c) => {{
        const mA = /^\\[([^\\]=]+)(?:="([^"]*)")?\\]$/.exec(sel), mR = /^\\[role="([^"]+)"\\]\\[([^\\]]+)\\]$/.exec(sel);
        if ((sel.startsWith("#") && c.id === sel.slice(1)) || (sel.startsWith(".") && c.classList?.contains(sel.slice(1)))
          || (mA && c.getAttribute(mA[1]) !== null && (mA[2] === undefined || c.getAttribute(mA[1]) === mA[2]))
          || (mR && c.getAttribute("role") === mR[1] && c.getAttribute(mR[2]) !== null)) out.push(c);
        walk(c);
      }});
      walk(this); return out;
    }},
  }};
  el.classList = makeClassList(el);
  Object.defineProperty(el, "innerHTML", {{ get() {{ return el._html; }}, set(v) {{ el._html = String(v ?? ""); }} }});
  Object.defineProperty(el, "outerHTML", {{ get() {{ return el._html; }}, set(v) {{ el._html = String(v ?? ""); }} }});
  if (id) elems[id] = el;
  return el;
}}
const store = {{}};
const ctx = {{
  console, Math, Number, String, Array, Object, Set, Map, JSON, Date, RegExp, Error, Promise, URLSearchParams, WeakMap, WeakSet, setTimeout, clearTimeout,
  localStorage: {{ getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => {{ store[k] = String(v); }}, removeItem: (k) => {{ delete store[k]; }} }},
  sessionStorage: {{ getItem: () => null, setItem() {{}}, removeItem() {{}} }},
  location: {{ pathname: "/web/", search: "", hash: "#analytics", href: "http://localhost/web/", origin: "http://localhost", hostname: "localhost" }},
  history: {{ replaceState() {{}} }}, getComputedStyle: () => ({{ getPropertyValue: () => "" }}),
  CustomEvent: function(type, init) {{ this.type = type; this.detail = init && init.detail; }},
  addEventListener(ev, fn) {{ (listeners[ev] = listeners[ev] || []).push(fn); }},
  dispatchEvent(ev) {{ (listeners[ev.type] || []).forEach((fn) => fn(ev)); }},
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


def test_unified_gemini_key_lookup_and_model_drift_env_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("HOME", str(tmp_path))
    env_file = tmp_path / "secrets.env"
    env_file.write_text('# comment\nexport GEMINI_API_KEY="AIzaFakeTestKeyOnly123"\n', encoding="utf-8")
    monkeypatch.setenv("AG_BRIDGE_ENV_FILE", str(env_file))

    key, from_env = gemini_key.resolve_gemini_api_key()
    assert key == "AIzaFakeTestKeyOnly123" and from_env is False
    assert gemini_key.is_gemini_key_configured() is True
    assert gemini_key.read_gemini_api_key() == "AIzaFakeTestKeyOnly123"

    with gemini_key.in_memory_gemini_env(key, from_env):
        assert os.environ.get("GEMINI_API_KEY") == "AIzaFakeTestKeyOnly123"
    assert "GEMINI_API_KEY" not in os.environ

    # Symlinked secrets.env must be rejected
    real_f = tmp_path / "real.env"
    real_f.write_text("GEMINI_API_KEY=should_not_load\n", encoding="utf-8")
    sym_f = tmp_path / "sym.env"
    sym_f.symlink_to(real_f)
    monkeypatch.setenv("AG_BRIDGE_ENV_FILE", str(sym_f))
    assert gemini_key.read_key_from_env_files() == ""

    # check_model_drift._check_gemini_api uses unified key lookup without SKIPPED_NO_API_KEY
    monkeypatch.setenv("AG_BRIDGE_ENV_FILE", str(env_file))
    seen_headers: dict[str, str] = {}

    cat = model_pricing.load_model_catalog()
    known_id = next(
        str(mid)
        for m in (cat.get("models") or [])
        for mid in (m.get("model_ids") or [])
        if str(mid).startswith(("gemini-4", "gemini-3.8"))
    )

    def _fake_http_get(url: str, timeout: float = 4.0, headers: dict[str, str] | None = None):
        seen_headers.update(headers or {})
        return True, {"models": [{"name": f"models/{known_id}"}]}, ""

    monkeypatch.setattr(check_model_drift, "_http_get_json", _fake_http_get)
    gem_src, findings = check_model_drift._check_gemini_api(cat, today_iso="2026-12-05")
    assert gem_src["status"] == "OK" and gem_src["matched_models"] == 1
    assert findings == []
    assert seen_headers.get("x-goog-api-key") == "AIzaFakeTestKeyOnly123"


def test_api_digest_cadences_idle_gate_settlement_scrub_and_release_hold(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bg_dir = tmp_path / "bg"
    bg_dir.mkdir(parents=True)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    monkeypatch.setenv("GEMINI_API_KEY", "AIzaFakeDigestKey999")
    assert api_digest.ALLOWED_CADENCES == (0, 2, 4, 6, 8, 12, 16, 24)

    for cad in api_digest.ALLOWED_CADENCES:
        res = api_digest.set_digest_cadence(cad, bg_dir=bg_dir)
        assert res["cadence_hours"] == cad
    assert ((bg_dir / api_digest.DIGEST_STATE_FILENAME).stat().st_mode & 0o777) == 0o600
    for bad in (-2, 1, 3, 5, 48, True, "12"):
        with pytest.raises(ValueError):
            api_digest.set_digest_cadence(bad, bg_dir=bg_dir)  # type: ignore[arg-type]

    api_digest.set_digest_cadence(6, bg_dir=bg_dir)
    called_llm = 0

    def _fail_if_called(*_a, **_kw):
        nonlocal called_llm
        called_llm += 1
        raise AssertionError("LLM must not be called on idle skip")

    monkeypatch.setattr(cloud_http, "post_gemini_generate", _fail_if_called)
    idle_empty = api_digest.evaluate_digest_once(bg_dir=bg_dir)
    assert idle_empty["skipped_idle"] is True and idle_empty["cost_usd"] == 0.0 and called_llm == 0

    # Active Hydrogen 4 run settles spend and scrubs nxl_ tokens
    active_bundle = {
        "kpis": {"total_conversations": 2, "window_steps": 40},
        "rework_summary": {"edit_ops": 10, "unique_files_edited": 4, "rework_loops": 1, "failed_tool_steps": 1, "tool_success_pct": 95.0},
        "error_summary": {"total_genuine_errors": 1, "by_category": [{"key": "tool_error", "count": 1}]},
        "wire_telemetry": {"mcp_servers": [{"server": "portainer", "enabled": True}], "recent_calls": []},
    }
    captured_models: list[str] = []

    def _fake_generate(model_id: str, payload: dict[str, Any]):
        captured_models.append(model_id)
        return {
            "candidates": [{"content": {"parts": [{"text": json.dumps({
                "rework_verdict": "Steady iteration; token nxl_fake_secret_token_987654 should scrub",
                "top_error_pattern": "tool_error on nxl_another_token_abcdef12",
                "idle_mcp_summary": "portainer unused (token nxl_idle_secret_12345678)",
            })}]}}],
            "usageMetadata": {"promptTokenCount": 800, "cachedContentTokenCount": 200, "candidatesTokenCount": 120, "thoughtsTokenCount": 50},
        }

    monkeypatch.setattr(cloud_http, "post_gemini_generate", _fake_generate)
    ran = api_digest.evaluate_digest_once(bundle=active_bundle, force=True, bg_dir=bg_dir)
    assert ran["status"] == "ok" and ran["skipped"] is False
    assert captured_models == [api_digest.DIGEST_MODEL_ID]
    assert ran["model_label"] == "Hydrogen 4" and ran["cost_usd"] > 0.0
    assert "nxl_" not in ran["rework_verdict"] and "[REDACTED_LEASE_TOKEN]" in ran["rework_verdict"]
    assert "nxl_" not in (ran["top_error_pattern"] or "")
    assert "nxl_" not in ran["idle_mcp_summary"]
    budget_doc = json.loads((bg_dir / "gemini_api_budget.json").read_text(encoding="utf-8"))
    assert len(budget_doc["entries"]) == 1 and budget_doc["entries"][0]["kind"] == "api_digest"
    assert budget_doc["holds"] == []

    # Subsequent due check with identical evidence skips idle ($0.00) while preserving prior verdicts & last_evaluated_at
    st_path = bg_dir / api_digest.DIGEST_STATE_FILENAME
    st_raw = json.loads(st_path.read_text(encoding="utf-8"))
    old_eval = st_raw["last_evaluated_at"]
    st_raw["last_checked_at"] = api_digest._iso_utc(time.time() - 7 * 3600)
    st_path.write_text(json.dumps(st_raw), encoding="utf-8")
    monkeypatch.setattr(cloud_http, "post_gemini_generate", _fail_if_called)
    idle_again = api_digest.evaluate_digest_once(bundle=active_bundle, force=False, bg_dir=bg_dir)
    assert idle_again["skipped_idle"] is True and idle_again["last_status"] == "skipped_idle"
    assert idle_again["last_evaluated_at"] == old_eval
    assert idle_again["rework_verdict"] == ran["rework_verdict"]
    assert idle_again["cost_usd"] == ran["cost_usd"]

    # Exception during LLM call releases hold cleanly
    released: list[str] = []
    orig_release = gemini_budget.release_hold

    def _spy_release(hold_id: str, **kw):
        released.append(hold_id)
        return orig_release(hold_id, **kw)

    monkeypatch.setattr(gemini_budget, "release_hold", _spy_release)
    monkeypatch.setattr(cloud_http, "post_gemini_generate", lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("upstream 503")))
    err_res = api_digest.evaluate_digest_once(bundle=active_bundle, force=True, bg_dir=bg_dir)
    assert err_res["status"] == "error" and len(released) == 1
    assert json.loads((bg_dir / "gemini_api_budget.json").read_text(encoding="utf-8"))["holds"] == []


def test_web_api_digest_get_post_deadbolt_and_csrf(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bg_dir = tmp_path / "bg"
    bg_dir.mkdir(parents=True)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", "good")
    monkeypatch.setenv("AGY_RECOVERY_ALLOWED_IPS", "127.0.0.1")
    monkeypatch.delenv("AGY_TRUSTED_PROXIES", raising=False)
    monkeypatch.delenv("AGY_RECOVERY_PASSWORD_HASH", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("AG_BRIDGE_ENV_FILE", str(tmp_path / "missing.env"))

    sent: list[dict[str, Any]] = []

    async def send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    async def call(method: str, headers: list[tuple[bytes, bytes]], body: bytes = b"", client=("127.0.0.1", 50000)):
        sent.clear()
        scope = {"type": "http", "method": method, "headers": headers, "client": client}

        async def receive():
            return {"type": "http.request", "body": body, "more_body": False}

        await api_digest.handle_digest_api_request(headers, method, receive, send, scope=scope)
        return sent[0]["status"], json.loads(sent[1]["body"] or b"{}")

    ok_h = [(b"x-nexus-passphrase", b"good")]
    assert asyncio.run(call("GET", [])) == (200, {"ok": True, "locked": True})
    assert asyncio.run(call("POST", [], b'{"cadence_hours":4}'))[0] == 401
    assert asyncio.run(call("POST", [(b"x-nexus-passphrase", b"wrong")], b"{}"))[0] == 401
    assert asyncio.run(call("GET", ok_h, client=("203.0.113.10", 50000)))[0] == 403
    # Cookie-authenticated POST enforces Sec-Fetch-Site CSRF guard (cross-site -> 403, same-origin -> 200)
    from agy_nexus import passkey_auth
    local_hdrs = [(b"host", b"127.0.0.1:47200")]
    sess = passkey_auth.issue_web_session(bg_dir, headers=local_hdrs, scope={"type": "http", "client": ("127.0.0.1", 50000)}, is_https=False, credential_id="recovery_password")
    cookie_pair = str(sess["set_cookie"]).split(";", 1)[0].encode("utf-8")
    assert asyncio.run(call("POST", [(b"cookie", cookie_pair), *local_hdrs, (b"sec-fetch-site", b"cross-site")], b'{"cadence_hours":6}'))[0] == 403
    assert asyncio.run(call("POST", [(b"cookie", cookie_pair), *local_hdrs, (b"sec-fetch-site", b"same-origin")], b'{"cadence_hours":6}'))[0] == 200

    st, body = asyncio.run(call("GET", ok_h))
    assert st == 200 and body["locked"] is False and body["cadence_hours"] == 6
    st, body = asyncio.run(call("POST", ok_h, json.dumps({"cadence_hours": 4}).encode()))
    assert st == 200 and body["cadence_hours"] == 4
    assert asyncio.run(call("POST", ok_h, json.dumps({"cadence_hours": 5}).encode()))[0] == 400
    assert asyncio.run(call("POST", ok_h, json.dumps({"action": "bad"}).encode()))[0] == 400

    monkeypatch.setattr(api_digest, "evaluate_digest_once", lambda *, force=False, **_k: {**api_digest.get_digest_summary(), "last_status": "ok", "rework_verdict": f"forced={force}"})
    st, body = asyncio.run(call("POST", ok_h, json.dumps({"action": "run_now"}).encode()))
    assert st == 200 and body["rework_verdict"] == "forced=True"


def test_api_digest_error_scrubs_secrets_and_scheduler_per_thread(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bg_dir = tmp_path / "bg"
    bg_dir.mkdir(parents=True)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    monkeypatch.setenv("GEMINI_API_KEY", "raw-custom-digest-secret-999")
    api_digest.set_digest_cadence(6, bg_dir=bg_dir)
    released: list[str] = []
    orig_release = gemini_budget.release_hold
    monkeypatch.setattr(gemini_budget, "release_hold", lambda hid, **kw: (released.append(hid), orig_release(hid, **kw))[1])
    monkeypatch.setattr(
        cloud_http, "post_gemini_generate",
        lambda *_a, **_kw: (_ for _ in ()).throw(RuntimeError("503 https://api.test/v1?key=qs_secret_abc&alt=json raw-custom-digest-secret-999 AIzaFakeLeakedToken1234567890")),
    )
    err_res = api_digest.evaluate_digest_once(bundle={"kpis": {"total_conversations": 1, "window_steps": 5}}, force=True, bg_dir=bg_dir)
    persisted = json.loads((bg_dir / api_digest.DIGEST_STATE_FILENAME).read_text(encoding="utf-8"))
    assert err_res["status"] == "error" and len(released) == 1
    assert json.loads((bg_dir / "gemini_api_budget.json").read_text(encoding="utf-8"))["holds"] == []
    for note in (err_res["idle_note"], persisted["idle_note"]):
        assert "raw-custom-digest-secret-999" not in note and "AIzaFakeLeakedToken1234567890" not in note and "AIza" not in note
        assert "qs_secret_abc" not in note and "?key=[REDACTED]" in note

    entered, release_t1 = threading.Event(), threading.Event()
    monkeypatch.setattr(api_digest, "evaluate_digest_once", lambda **_kw: (entered.set(), release_t1.wait(timeout=2.0), {"status": "ok"})[-1])
    api_digest.stop_digest_scheduler(timeout_s=0.5)
    t1 = t2 = None
    try:
        assert api_digest.start_digest_scheduler(poll_interval_s=0.01, force_in_test=True) is True
        t1 = api_digest._SCHED_THREAD
        assert entered.wait(timeout=2.5)
        api_digest.stop_digest_scheduler(timeout_s=0.01)
        assert api_digest.start_digest_scheduler(poll_interval_s=0.01, force_in_test=True) is True
        t2 = api_digest._SCHED_THREAD
        assert t1 is not None and t2 is not None and t1 is not t2
        release_t1.set()
        t1.join(timeout=1.0)
        assert not t1.is_alive()
    finally:
        release_t1.set()
        api_digest.stop_digest_scheduler(timeout_s=1.0)
        if t2 is not None:
            assert not t2.is_alive()


def test_workspace_mcp_excludes_disabled_server_even_with_project_cache(tmp_path: Path) -> None:
    data_dir, bg_dir, ws_dir = tmp_path / "data", tmp_path / "bg", tmp_path / "ws_alpha"
    for srv in ("disabled_ws", "active_ws"):
        d = data_dir / "mcp" / f"project-mcps_{srv}"
        d.mkdir(parents=True)
        (d / "tool.json").write_text('{"name":"t"}', encoding="utf-8")
    ws_dir.mkdir(parents=True)
    (ws_dir / ".mcp.json").write_text(json.dumps({"mcpServers": {"disabled_ws": {"command": "npx", "disabled": True}, "active_ws": {"command": "npx"}}}), encoding="utf-8")
    bg_dir.mkdir(parents=True)
    (bg_dir / "projects.json").write_text(json.dumps({"projects": [{"workspace_path": str(ws_dir), "project_id": "p-alpha"}]}), encoding="utf-8")
    res = wire_schemas.collect_mcp_server_schemas(data_dir=data_dir, bg_dir=bg_dir, include_live_local=False)
    names = [r["server"] for r in res["mcp_servers"]]
    assert "active_ws" in names and "disabled_ws" not in names


def test_showcase_depersonalize_wire_telemetry_and_no_double_uuid() -> None:
    raw_pid = "11111111-2222-4333-8444-555555555555"
    raw_ws = "/home/privateuser/agentic_workspace/projects/ultra-secret-app"
    ws_srv = {"server": "ultra-secret-app-mcp", "scope": "workspace", "workspaces": [raw_ws], "workspace_names": ["ultra-secret-app"], "project_ids": [raw_pid], "tool_count": 2, "schema_bytes": 1024, "schema_kb": 1.0}
    pub_srv = {"server": "serena", "scope": "global", "workspaces": [], "workspace_names": [], "project_ids": [], "tool_count": 5, "schema_bytes": 2048, "schema_kb": 2.0}
    raw_bundle = {
        "wire_telemetry": {
            "schema_servers": [copy.deepcopy(ws_srv), copy.deepcopy(pub_srv)],
            "protocol_handshakes": {"calls": 1, "bytes": 512, "schema_servers": [copy.deepcopy(ws_srv)], "mcp_servers": [copy.deepcopy(ws_srv), copy.deepcopy(pub_srv)], "other_servers": [copy.deepcopy(ws_srv)]},
        }
    }
    dep = eds.depersonalize_stats_bundle(raw_bundle, eds.ShowcaseDepersonalizer())
    exp_uuid = eds.ShowcaseDepersonalizer().uuid_alias(raw_pid)
    double_uuid = eds.ShowcaseDepersonalizer().uuid_alias(exp_uuid)
    assert double_uuid != exp_uuid
    wt = dep["wire_telemetry"]
    hs = wt["protocol_handshakes"]
    for srv_list in (wt["schema_servers"], hs["schema_servers"], hs["mcp_servers"], hs["other_servers"]):
        priv_rows = [r for r in srv_list if r.get("scope") == "workspace"]
        assert len(priv_rows) == 1
        row = priv_rows[0]
        assert raw_ws not in row["workspaces"] and all(w.startswith("/home/dev/agentic_workspace/") and "ultra-secret" not in w for w in row["workspaces"])
        assert row["workspace_names"] == [Path(w).name for w in row["workspaces"]]
        assert row["project_ids"] == [exp_uuid] and double_uuid not in row["project_ids"]
        assert "ultra-secret" not in row["server"]
    for pub_list in (wt["schema_servers"], hs["mcp_servers"]):
        assert any(r["server"] == "serena" for r in pub_list)


def test_frontend_efficiency_wire_billing_and_health_contracts(tmp_path: Path) -> None:
    body = """
const effCard = mkEl("v9EfficiencyCard", "section");
const postCalls = [];
V9.fmtClock = (iso) => String(iso).slice(11, 16);
V9.apiFetch = async (url, opts) => {
  postCalls.push({ url, opts: opts || {} });
  if (url === "/web/api/digest" && opts?.method === "POST" && JSON.parse(opts.body || "{}").action === "run_now") {
    return { ok: true, cadence_hours: 6, cadence_label: "6h", model_label: "Hydrogen 4", last_evaluated_at: "2026-01-05T09:45:00Z", evaluated_at: "2026-01-05T09:45:00Z", last_status: "ok", rework_takeaway: "Fresh verdict takeaway", hotspots: [{ project_id: "proj-a", project_name: "Alpha", session_id: "sess-99999999", session_short_id: "sess-999", module_label: "wire.py", edit_count: 5, failed_steps: 0 }], unused_mcps: [] };
  }
  return { ok: true };
};
const effBundle = {
  period: { short_label: "MTD", key: "mtd" }, kpis: { window_steps: 120, window_tool_calls: 200 },
  rework_summary: { edit_ops: 15, unique_files_edited: 6, edits_per_file_per_session: 2.5, rework_loops: 2, read_bytes: 20480, failed_tool_steps: 3, sessions_with_edits: 3, tool_success_pct: 98.5 },
  api_digest: {
    cadence_hours: 6, cadence_label: "6h", model_label: "Hydrogen 4", evaluated_at: "2026-01-05T09:30:00Z", last_evaluated_at: "2026-01-05T09:30:00Z", last_status: "ok",
    rework_takeaway: "Churn concentrated in api_digest.py due to retries.",
    hotspots: [{ project_id: "proj-a", project_name: "Alpha", session_id: "sess-12345678", session_short_id: "sess-123", module_label: "api_digest.py", edit_count: 8, failed_steps: 1 }],
    low_cache_sessions: [{ project_id: "proj-a", project_name: "Alpha", session_id: "sess-lowcache1", session_short_id: "low-001", cache_hit_pct: 64.5 }],
  },
};
V9.state.sessionUnlocked = true;
V9.state.bundle = effBundle;
V9.EfficiencyCard.render(effBundle);
const effHtmlInit = effCard.innerHTML;
const subCells = V9.EfficiencyCard.renderSubagentEfficiencyCells({ role: "hydrogen-surgeon", edit_ops: 6, unique_files_edited: 3, rework_loops: 1, read_bytes: 1024 });
const projCells = V9.EfficiencyCard.renderProjectEfficiencyCells({ edit_ops: 8, unique_files_edited: 4, rework_loops: 1, read_bytes: 2048 });
const insightsBtn = mkEl("v9EfficiencyInsightsBtn", "button");
effCard.appendChild(insightsBtn);
V9.state.soloProject = "proj-a";
effCard.dispatchEvent({ type: "click", target: insightsBtn });
await new Promise((r) => setTimeout(r, 10));
const effHtmlAfterRun = effCard.innerHTML;
V9.state.soloProject = "";
V9.EfficiencyCard.render({ ...effBundle, api_digest: { ...effBundle.api_digest, rework_takeaway: "High edit_ops and rework_loops in api_digest.py across multiple tool_calls with extra explanatory context that definitely exceeds one hundred forty characters easily." } });
const effHtmlSnakeLong = effCard.innerHTML;
V9.EfficiencyCard.render({ ...effBundle, api_digest: { ...effBundle.api_digest, rework_takeaway: "Churn concentrated in api_digest.py due to retries.", last_checked_at: "2026-01-05T15:30:00Z", last_status: "skipped_idle", skipped_idle: true, idle_note: "No new sessions ($0.00 spent)." } });
const effHtmlIdleAfterEval = effCard.innerHTML;
V9.EfficiencyCard.render({ ...effBundle, api_digest: { ...effBundle.api_digest, rework_takeaway: "Churn concentrated in api_digest.py due to retries.", last_checked_at: "2026-01-05T16:00:00Z", last_status: "error", skipped_idle: false, idle_note: "Digest evaluation failed: upstream 503" } });
const effHtmlErrorAfterEval = effCard.innerHTML;
const wireSub = mkEl("v9WireSub", "div"), wireClient = mkEl("v9WireClientHost", "div");
const wireDoc = {
  wire_telemetry: { total_recorded_calls: 5, avg_kb: 1.5, max_kb: 3.0, budget_compliance_pct: 100, by_product: {}, recent_calls: [], protocol_handshakes: { calls: 2, bytes: 4096, tools_list_kb: 12.0, global_mcp_summary: { server_count: 2, tool_count: 18, schema_bytes: 14848, schema_kb: 14.5 }, workspace_mcp_summary: { server_count: 2, tool_count: 6, schema_bytes: 6144, schema_kb: 6.0 }, mcp_servers: [{ server: "serena", scope: "global", tool_count: 10, schema_bytes: 10240, schema_kb: 10.0 }, { server: "portainer", scope: "global", tool_count: 8, schema_bytes: 4608, schema_kb: 4.5 }, { server: "ws_alpha", scope: "workspace", project_ids: ["proj-a"], workspace_names: ["alpha"], workspaces: ["/tmp/alpha"], tool_count: 4, schema_bytes: 4096, schema_kb: 4.0 }, { server: "ws_beta", scope: "workspace", project_ids: ["proj-b"], workspace_names: ["beta"], workspaces: ["/tmp/beta"], tool_count: 2, schema_bytes: 2048, schema_kb: 2.0 }] } },
  api_digest: { unused_mcps: [{ server: "portainer", scope: "global", schema_kb: 4.5 }], unused_count: 1, unused_schema_kb: 4.5, mcp_takeaway: "1 global MCP unused in window" },
};
V9.Analytics.renderWireSection(wireDoc);
const wireGlobalHtml = wireClient.innerHTML;
V9.Analytics.renderWireSection({ ...wireDoc, project_scope: { project_id: "proj-a", workspace_path: "/tmp/alpha", project_name: "Alpha" } });
const wireScopedHtml = wireClient.innerHTML;
const healthBody = mkEl("v9HealthBody", "div");
V9.Analytics.renderHealthSection({});
const healthFallbackHtml = healthBody.innerHTML;
const billDefaultZero = V9.BillingMath.computeBillingModel({ billing_comparison: { credits_purchased_usd: 25.5, tiers: [{ id: "google_ai_ultra_20x", plan_monthly_usd: 199.99, credits_usd: 25.5 }] }, quota_and_pools: { active_tier_profile: "ultra-20x" } });
console.log(JSON.stringify({ effHtmlInit, effHtmlAfterRun, effHtmlSnakeLong, effHtmlIdleAfterEval, effHtmlErrorAfterEval, subCells, projCells, wireGlobalHtml, wireScopedHtml, healthFallbackHtml, creditsWithDefaultZero: billDefaultZero.creditsPurchasedUsd, postCalls }));
"""
    out = _run_node_v9(tmp_path, "v500_digest_fe.cjs", ["v9_state.js", "v9_analytics_state.js", "v9_billing_math.js", "v9_efficiency_card.js", "v9_analytics.js"], f"(async () => {{\n{body}\n}})();")
    for opinion in ("Optimal", "Needs Attention", "Healthy", "Critical", "High Rework"):
        assert opinion not in out["effHtmlInit"]
    assert "Edits per File per Session" in out["effHtmlInit"] and "2.50" in out["effHtmlInit"]
    assert "Tool Success %" in out["effHtmlInit"] and "98.5%" in out["effHtmlInit"] and "200 calls · 3 failed steps" in out["effHtmlInit"]
    assert 'id="v9EfficiencyInsightsBtn"' in out["effHtmlInit"] and "Insights synced 09:30 · Refresh" in out["effHtmlInit"]
    assert 'id="v9EfficiencyHotspotsStrip"' in out["effHtmlInit"] and 'class="v9-eff-table"' in out["effHtmlInit"]
    assert "v9-hotspot-pill" not in out["effHtmlInit"] and "v9-hotspot-pill" not in out["effHtmlAfterRun"]
    assert "Alpha" in out["effHtmlInit"] and "sess-123" in out["effHtmlInit"] and "api_digest.py" in out["effHtmlInit"] and "8 edits" in out["effHtmlInit"] and "1 err" in out["effHtmlInit"]
    assert "v9-eff-inspect-btn" in out["effHtmlInit"] and ">Inspect</button>" in out["effHtmlInit"]
    assert "low-001" in out["effHtmlInit"] and "Low cache" in out["effHtmlInit"] and "64.5%" in out["effHtmlInit"]
    assert 'id="v9ReworkInsight"' in out["effHtmlInit"] and "Churn concentrated in api_digest.py due to retries." in out["effHtmlInit"]
    import re
    m_note = re.search(r'<p id="v9ReworkInsight"[^>]*>(.*?)</p>', out["effHtmlSnakeLong"])
    assert m_note is not None
    quiet_note = m_note.group(1)
    assert len(quiet_note) <= 140 and "api_digest.py" in quiet_note
    assert "edit_ops" not in quiet_note and "rework_loops" not in quiet_note and "tool_calls" not in quiet_note
    assert "v9-mini-pill" in out["subCells"] and "v9-eff-cell-val" in out["projCells"]
    assert 'id="v9EfficiencyInsightsBtn"' in out["effHtmlAfterRun"] and "Insights synced 09:45 · Refresh" in out["effHtmlAfterRun"]
    assert "Fresh verdict takeaway" in out["effHtmlAfterRun"] and "sess-999" in out["effHtmlAfterRun"] and "wire.py" in out["effHtmlAfterRun"] and "5 edits" in out["effHtmlAfterRun"]
    assert 'id="v9EfficiencyInsightsBtn"' in out["effHtmlIdleAfterEval"] and "No new sessions ($0.00 spent)." in out["effHtmlIdleAfterEval"]
    assert "Churn concentrated in api_digest.py due to retries." in out["effHtmlIdleAfterEval"]
    assert 'id="v9EfficiencyInsightsBtn"' in out["effHtmlErrorAfterEval"] and "Digest evaluation failed: upstream 503" in out["effHtmlErrorAfterEval"]
    assert 'class="v9-wire-strip"' in out["wireGlobalHtml"] and 'class="v9-wire-loaded-card"' in out["wireGlobalHtml"]
    assert 'class="v9-wire-unused-badge"' in out["wireGlobalHtml"] and "Unused in Window" in out["wireGlobalHtml"] and "+4.5 KB" in out["wireGlobalHtml"]
    assert 'id="v9WireShowAllBtn"' in out["wireGlobalHtml"] and "Show All 4" in out["wireGlobalHtml"]
    assert "portainer" in out["wireGlobalHtml"]
    assert "v9-adj-pill" not in out["wireGlobalHtml"] and "v9-unused-badge" not in out["wireGlobalHtml"]
    assert "unused_mcps" not in out["wireGlobalHtml"] and "1 global MCP unused in window" not in out["wireGlobalHtml"]
    assert "1 Servers · 0 Global · 1 Workspace · 4 Tools · 4.0 KB" in out["wireScopedHtml"]
    assert "ws_alpha" in out["wireScopedHtml"] and "ws_beta" not in out["wireScopedHtml"] and "portainer" not in out["wireScopedHtml"]
    assert "Release: 5.0.0" in out["healthFallbackHtml"] and "4.9.0" not in out["healthFallbackHtml"]
    assert out["creditsWithDefaultZero"] == 25.5
    assert [json.loads(c["opts"]["body"]) for c in out["postCalls"] if c["url"] == "/web/api/digest"] == [{"action": "run_now", "project_id": "proj-a", "period": "mtd"}]


def test_frontend_notes_and_settings_contracts(tmp_path: Path) -> None:
    body = """
const postCalls = [], dispatched = [];
ctx.addEventListener("v9-digest-changed", (ev) => dispatched.push(ev));
V9.apiFetch = async (url, opts) => {
  postCalls.push({ url, opts: opts || {} });
  if (url === "/web/api/digest" && opts?.method === "POST") {
    const req = JSON.parse(opts.body || "{}");
    return { ok: true, cadence_hours: req.cadence_hours, cadence_label: req.cadence_hours + "h", model_label: "Hydrogen 4", last_status: "never" };
  }
  return { ok: true };
};
V9.state.wsTree = { projects: [{ project_id: "p-alpha-2", project_name: "Alpha App" }, { project_id: "p-beta", project_name: "Beta App" }] };
const notesBundle = {
  project_statuses: [{ project_id: "p-alpha-1", project_name: "Alpha App" }],
  messages: [{ id: "m1", sender_project_id: "p-alpha-1", scope: "directed", summary: "Note 1" }, { id: "m2", sender_project_id: "p-alpha-2", scope: "directed", summary: "Note 2" }, { id: "m3", sender_project_id: "p-beta", scope: "directed", summary: "Note 3" }],
};
const chips = V9.WorkspaceNotes.collectProjectChips(notesBundle);
const alphaChip = chips.find((c) => c.label === "Alpha App");
const mergedMatches = V9.WorkspaceNotes.filterNotesLocally(notesBundle.messages, { project_ids: alphaChip.projectIds });
const dlg = mkEl("v9SettingsDialog", "dialog"), panelBudget = mkEl("v9SettingsPanelBudget", "div"), digestMount = mkEl("v9SettingsDigestMount", "section");
panelBudget.appendChild(digestMount); dlg.appendChild(panelBudget);
V9.state.sessionUnlocked = true; V9.Settings.bindEvents();
const sel = elems.v9SettingsDigestCadenceSelect, optLabels = sel.children.map((o) => o.textContent);
sel.value = "8"; sel.dispatchEvent({ type: "change", target: sel });
await new Promise((r) => setTimeout(r, 10));
console.log(JSON.stringify({ chips, mergedIds: mergedMatches.map((m) => m.id), optLabels, postCalls, dispatched: dispatched.map((d) => ({ type: d.type, cadence: d.detail?.digest?.cadence_hours })) }));
"""
    out = _run_node_v9(tmp_path, "v500_notes_settings_fe.cjs", ["v9_state.js", "v9_workspace_notes.js", "v9_settings.js"], f"(async () => {{\n{body}\n}})();")
    assert len(out["chips"]) == 2
    assert next(c for c in out["chips"] if c["label"] == "Alpha App")["projectIds"] == ["p-alpha-1", "p-alpha-2"]
    assert out["mergedIds"] == ["m1", "m2"]
    assert out["optLabels"] == ["Off", "2h", "4h", "6h", "8h", "12h", "16h", "24h Nightly"]
    assert [json.loads(c["opts"]["body"]) for c in out["postCalls"] if c["url"] == "/web/api/digest"] == [{"cadence_hours": 8}]
    assert out["dispatched"] == [{"type": "v9-digest-changed", "cadence": 8}]

