"""tests/test_v491_polish_and_docs.py — v4.9.1 host quota poller, cookie boot gate, cache/SW isolation, About modal, CSS & docs parity."""
from __future__ import annotations

from datetime import datetime, timedelta, timezone
import importlib.util
import io
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from typing import Any

import pytest
from starlette.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import __version__, config as cfg, ls_quota_probe, passkey_store, web_boot, web_routes  # noqa: E402
from agy_nexus.server import build_nexus_http_app  # noqa: E402


def _load_script_module(name: str, rel_path: str) -> Any:
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / rel_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _run_node_vm(script: str) -> dict[str, Any]:
    node_bin = shutil.which("node")
    assert node_bin, "Node.js is required for v4.9.1 frontend VM tests"
    proc = subprocess.run([node_bin, "-e", script], capture_output=True, text=True, check=False, timeout=15)
    assert proc.returncode == 0, f"Node VM failed:\nSTDOUT: {proc.stdout}\nSTDERR: {proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _extract_elem_tag(html: str, elem_id: str) -> str:
    m = re.search(rf"<[A-Za-z][A-Za-z0-9:-]*\b[^>]*\bid\s*=\s*([\"']){re.escape(elem_id)}\1[^>]*>", html, re.I)
    assert m, f"Missing element #{elem_id}"
    return m.group(0)


def _elem_classes(tag: str) -> set[str]:
    m = re.search(r"""\bclass\s*=\s*(["'])(.*?)\1""", tag, re.I | re.S)
    return set(m.group(2).split()) if m else set()


def _parse_boot_auth(html: str) -> dict[str, Any]:
    m = re.search(r"window\.__AGY_BOOT_AUTH\s*=\s*(\{.*?\})\s*;", html)
    assert m, "Missing window.__AGY_BOOT_AUTH inline JSON"
    return json.loads(m.group(1))


def test_v491_host_bridge_quota_poller_and_stdlib_isolation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify stdlib-only ls_quota_probe import, host-bridge probe_quota + idempotent poller, and :8098 fallback."""
    sys_py = "/usr/bin/python3" if Path("/usr/bin/python3").exists() else sys.executable
    iso_bg = tmp_path / "iso_bg"
    iso_bg.mkdir()
    iso_script = (
        "import sys; from pathlib import Path\n"
        "class _BlockFastMcp:\n"
        "    def find_spec(self, name, path=None, target=None):\n"
        "        if name == 'fastmcp' or name.startswith('fastmcp.'):\n"
        "            raise ImportError('fastmcp blocked')\n"
        "sys.meta_path.insert(0, _BlockFastMcp())\n"
        "from agy_nexus.ls_quota_probe import write_quota_snapshot\n"
        f"res = write_quota_snapshot(Path({json.dumps(str(iso_bg))}), "
        "{'schema_version': 1, 'ls_alive': True, 'pools': {'google': {'bucket_5h': {'remaining_pct': 88.0}}}, 'client_model_configs': []})\n"
        "assert res['ls_alive'] is True and 'fastmcp' not in sys.modules\n"
    )
    iso_env = {"PYTHONPATH": str(SRC_DIR), "PATH": os.environ.get("PATH", "")}
    proc = subprocess.run([sys_py, "-c", iso_script], env=iso_env, capture_output=True, text=True, check=False, timeout=15)
    assert proc.returncode == 0, f"Stdlib isolation failed:\n{proc.stderr}"
    assert (iso_bg / "live_quota_snapshot.json").is_file()

    import host_bridge.agy_host_bridge as hb

    bg_dir = tmp_path / "hb_bg"
    bg_dir.mkdir()
    future_iso = (datetime.now(timezone.utc) + timedelta(hours=3)).isoformat()
    now_ep = time.time()
    monkeypatch.setenv("AGY_BG_DIR", str(bg_dir))
    monkeypatch.setattr(hb, "MOCK_ACTION_HANDLER", None)
    monkeypatch.setattr(hb, "_QUOTA_POLLER_STARTED", False)

    probe_calls: list[int] = []
    live_payload = {
        "schema_version": 1, "ls_alive": True, "source": "antigravity_ls", "captured_epoch": now_ep,
        "pools": {"google": {"bucket_5h": {"remaining_pct": 77.0, "reset_time": future_iso}}, "claude": {"bucket_5h": {"remaining_pct": 91.0, "reset_time": future_iso}}},
        "client_model_configs": [],
    }
    monkeypatch.setattr(ls_quota_probe, "probe_local_language_server", lambda *a, **kw: (probe_calls.append(1), live_payload)[1])

    res_probe = hb.handle_agentapi_request({"action": "probe_quota"})
    assert res_probe["ok"] is True and res_probe["ls_alive"] is True and len(probe_calls) == 1
    persisted_hb = json.loads((bg_dir / "live_quota_snapshot.json").read_text(encoding="utf-8"))
    assert persisted_hb["pools"]["google"]["bucket_5h"]["remaining_pct"] == 77.0

    started_threads: list[Any] = []

    class _FakeThread:
        def __init__(self, target: Any, name: str = "", daemon: bool = False) -> None:
            self.target, self.name, self.daemon, self.started = target, name, daemon, False

        def start(self) -> None:
            self.started = True
            started_threads.append(self)

    monkeypatch.setattr(hb.threading, "Thread", _FakeThread)
    assert hb.start_quota_poller_thread(30) is True
    assert hb.start_quota_poller_thread(30) is False
    assert len(started_threads) == 1 and started_threads[0].daemon is True and started_threads[0].name == "agy-quota-poller"

    stale_snap = {
        "schema_version": 1, "ls_alive": True, "source": "antigravity_ls", "captured_epoch": now_ep - 180.0,
        "pools": {"google": {"bucket_5h": {"remaining_pct": 50.0, "reset_time": future_iso}}}, "client_model_configs": [],
    }
    (bg_dir / "live_quota_snapshot.json").write_text(json.dumps(stale_snap), encoding="utf-8")
    monkeypatch.setattr(cfg, "get_host_bridge_token", lambda: "")
    monkeypatch.setattr(ls_quota_probe.urllib.request, "build_opener", lambda *a, **kw: (_ for _ in ()).throw(AssertionError("unexpected build_opener")))
    res_empty = ls_quota_probe.probe_or_read_quota_snapshot(bg_dir, allow_subprocess=False, now_epoch=now_ep)
    assert res_empty["source"] == "host_snapshot" and res_empty["snapshot_age_seconds"] == 180

    seen_reqs: list[dict[str, Any]] = []

    class _FakeResp(io.BytesIO):
        def __enter__(self) -> _FakeResp:
            return self

        def __exit__(self, *args: Any) -> bool:
            return False

    class _FakeOpener:
        def __init__(self, payload_fn: Any) -> None:
            self._payload_fn = payload_fn

        def open(self, req: Any, timeout: float = 2.0) -> _FakeResp:
            body = json.loads(req.data.decode("utf-8"))
            seen_reqs.append({"url": req.full_url, "action": body.get("action"), "timeout": timeout})
            return _FakeResp(json.dumps(self._payload_fn()).encode("utf-8"))

    monkeypatch.setattr(cfg, "get_host_bridge_token", lambda: "hb-tok-491")
    monkeypatch.setattr(cfg, "get_host_bridge_headers", lambda: {"Content-Type": "application/json", "X-Bridge-Token": "hb-tok-491"})
    monkeypatch.setattr(ls_quota_probe.urllib.request, "build_opener", lambda *a, **kw: _FakeOpener(lambda: {"ok": True, "ls_alive": True, "snapshot": {**live_payload, "pools": {"google": {"bucket_5h": {"remaining_pct": 64.0, "reset_time": future_iso}}}}}))
    res_bridged = ls_quota_probe.probe_or_read_quota_snapshot(bg_dir, allow_subprocess=False, write_if_live=True, now_epoch=now_ep)
    assert seen_reqs and seen_reqs[0]["action"] == "probe_quota" and seen_reqs[0]["url"] == cfg.AGY_HOST_BRIDGE_URL
    assert res_bridged["source"] == "host_bridge" and res_bridged["state"] == "LIVE" and res_bridged["is_fresh"] is True
    disk_snap = json.loads((bg_dir / "live_quota_snapshot.json").read_text(encoding="utf-8"))
    assert disk_snap["ls_alive"] is True and disk_snap["pools"]["google"]["bucket_5h"]["remaining_pct"] == 64.0

    # P1-1 offline LS transition must mark ls_alive=False on disk while preserving pools
    monkeypatch.setattr(ls_quota_probe, "probe_local_language_server", lambda *a, **kw: None)
    res_off = hb.handle_agentapi_request({"action": "probe_quota"})
    assert res_off["ok"] is True and res_off["ls_alive"] is False and res_off["snapshot"]["ls_alive"] is False
    assert json.loads((bg_dir / "live_quota_snapshot.json").read_text(encoding="utf-8"))["ls_alive"] is False
    # P1-1/P1-2: stale bridge response & invalid URL fail closed cleanly
    (bg_dir / "live_quota_snapshot.json").write_text(json.dumps(stale_snap), encoding="utf-8")
    monkeypatch.setattr(ls_quota_probe.urllib.request, "build_opener", lambda *a, **kw: _FakeOpener(lambda: {"ok": True, "ls_alive": True, "snapshot": {**stale_snap, "state": "STALE", "is_fresh": False}}))
    assert ls_quota_probe.probe_or_read_quota_snapshot(bg_dir, allow_subprocess=False, now_epoch=now_ep)["state"] == "LIVE"
    monkeypatch.setattr(ls_quota_probe.urllib.request, "build_opener", lambda *a, **kw: _FakeOpener(lambda: {"ok": True, "ls_alive": True, "snapshot": {**stale_snap, "captured_epoch": now_ep - 1200.0}}))
    assert ls_quota_probe.probe_or_read_quota_snapshot(bg_dir, allow_subprocess=False, now_epoch=now_ep)["source"] == "host_snapshot"
    monkeypatch.setattr(cfg, "AGY_HOST_BRIDGE_URL", "")
    assert ls_quota_probe._probe_host_bridge_quota(bg_dir, now_epoch=now_ep) is None


def test_v491_first_frame_cookie_gate_and_vary_header(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify SSR first-frame cookie gate, passkey CTA reveal, Cache-Control, and Vary: Cookie on /web and /web/v9."""
    bg_dir = tmp_path / "bg"
    bg_dir.mkdir()
    secret = "v491_boot_gate_test_secret_32_chars"
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    monkeypatch.setattr(web_routes, "AGY_BG_DIR", bg_dir)
    monkeypatch.setattr(cfg, "PATH_SECRET", secret)

    app = build_nexus_http_app(secret, cfg.get_polyglot_mcp_token(secret), cfg.get_praxis_mcp_token(secret))
    with TestClient(app) as client:
        for path in ("/web", "/web/v9"):
            r_out = client.get(path)
            assert r_out.status_code == 200
            assert "no-store" in r_out.headers["cache-control"]
            assert "cookie" in [tok.strip().lower() for tok in r_out.headers.get("vary", "").split(",")]
            boot_out = _parse_boot_auth(r_out.text)
            assert boot_out["unlocked"] is False and boot_out["has_passkeys"] is False
            assert "hidden" not in _elem_classes(_extract_elem_tag(r_out.text, "v9AuthOverlay"))
            assert "hidden" in _elem_classes(_extract_elem_tag(r_out.text, "v9AppShell"))
            assert "hidden" in _elem_classes(_extract_elem_tag(r_out.text, "v9PasskeyUnlockRow"))

        (bg_dir / "passkeys.json").write_text(json.dumps({
            "version": 1, "user_id": "u1", "user_name": "nexus-operator", "user_display_name": "Nexus Operator",
            "credentials": [{"id": "cred-491", "credential_id": "cred-491", "label": "Test Key", "sign_count": 0}],
        }), encoding="utf-8")
        assert passkey_store.has_registered_passkeys(bg_dir) is True

        for path in ("/web", "/web/v9"):
            r_pk = client.get(path)
            assert r_pk.status_code == 200
            assert _parse_boot_auth(r_pk.text)["has_passkeys"] is True
            assert "hidden" not in _elem_classes(_extract_elem_tag(r_pk.text, "v9PasskeyUnlockRow"))
            assert "hidden" not in _elem_classes(_extract_elem_tag(r_pk.text, "v9PasskeyUnlockBtn"))

        sess = passkey_store.issue_web_session(bg_dir=bg_dir)
        assert passkey_store.verify_web_session_cookie(bg_dir=bg_dir, headers={"cookie": f"{sess['cookie_name']}={sess['cookie_value']}"}) is not None

        client.cookies.set(sess["cookie_name"], sess["cookie_value"])
        for path in ("/web", "/web/v9"):
            r_in = client.get(path)
            assert r_in.status_code == 200
            boot_in = _parse_boot_auth(r_in.text)
            assert boot_in["unlocked"] is True and boot_in["cookie_valid"] is True
            overlay_tag = _extract_elem_tag(r_in.text, "v9AuthOverlay")
            assert "hidden" in _elem_classes(overlay_tag) and 'aria-hidden="true"' in overlay_tag
            assert "hidden" not in _elem_classes(_extract_elem_tag(r_in.text, "v9AppShell"))


def test_v491_versioned_cache_and_sw_isolation(tmp_path: Path) -> None:
    """Verify v5.0.0 sessionStorage cache lifecycle, reload bypass, stale prefix purge, and sw.js network-only rules."""
    auth_boot_path = str(REPO_ROOT / "web" / "v9" / "v9_auth_boot.js")
    sw_path = str(REPO_ROOT / "web" / "sw.js")
    node_script = f"""
const fs = require("fs"), vm = require("vm");
let fakeNow = 1700000000000;
let navType = "navigate";
const store = new Map([
  ["nexus_stats_cache_v1:old", "{{\\"ts\\":1}}"],
  ["nexus_stats_cache_v4.9.0:prev", "{{\\"ts\\":1}}"],
  ["unrelated_pref", "keep_me"],
]);
const sessionStorage = {{
  get length() {{ return store.size; }},
  key: (i) => Array.from(store.keys())[i] ?? null,
  getItem: (k) => (store.has(k) ? store.get(k) : null),
  setItem: (k, v) => store.set(k, String(v)),
  removeItem: (k) => store.delete(k),
}};
const localStorage = {{ getItem: () => null, setItem: () => {{}}, removeItem: () => {{}} }};
class FakeDate extends Date {{ static now() {{ return fakeNow; }} }}
const ctx = {{
  console, Math, Number, String, Object, Array, JSON, Set, WeakSet, URLSearchParams, Date: FakeDate,
  sessionStorage, localStorage,
  performance: {{ getEntriesByType: (t) => (t === "navigation" ? [{{ type: navType }}] : []) }},
  document: {{ getElementById: () => null }},
  location: {{ pathname: "/web/v9" }},
}};
ctx.window = ctx; ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync({json.dumps(auth_boot_path)}, "utf8"), ctx);

const boot = ctx.window.V9AuthBoot;
const staleV1After = store.has("nexus_stats_cache_v1:old");
const staleV490After = store.has("nexus_stats_cache_v4.9.0:prev");
const unrelatedKept = store.get("unrelated_pref") === "keep_me";
const key = boot.buildStatsKey({{ project_id: "p1", timeframe: "month", horizon_mode: "to_date", offset: 0 }});
boot.writeWarmStats(key, {{ kpis: {{ steps: 42 }} }});
const warmHit = boot.readWarmStats(key);

navType = "reload";
const reloadBypass = boot.readWarmStats(key);
const reloadAllowed = boot.readWarmStats(key, {{ allowReloadCache: true }});

navType = "navigate";
fakeNow += 61000;
const expiredRead = boot.readWarmStats(key);
const deletedOnExpire = !store.has(key);

const swCtx = {{
  console, Set, URL,
  self: {{ location: {{ origin: "https://nexus.local", pathname: "/web/sw.js" }}, addEventListener: () => {{}}, skipWaiting: () => {{}}, clients: {{ claim: () => {{}} }} }},
  caches: {{ open: async () => ({{}}), keys: async () => [], delete: async () => true }},
  fetch: async () => ({{}}),
}};
vm.createContext(swCtx);
const swExports = vm.runInContext(fs.readFileSync({json.dumps(sw_path)}, "utf8") + "; ({{ CACHE_NAME, isNetworkOnlyRequest }});", swCtx);
const mkReq = (urlStr, opts = {{}}) => ({{
  method: opts.method || "GET", mode: opts.mode || "cors", destination: opts.destination || "",
  headers: {{ get: (h) => (String(h).toLowerCase() === "accept" ? (opts.accept || "") : null), has: () => false }},
}});
const swChecks = {{
  cacheName: swExports.CACHE_NAME,
  webRoot: swExports.isNetworkOnlyRequest(mkReq("https://nexus.local/web"), new URL("https://nexus.local/web")),
  webSlash: swExports.isNetworkOnlyRequest(mkReq("https://nexus.local/web/"), new URL("https://nexus.local/web/")),
  webIdx: swExports.isNetworkOnlyRequest(mkReq("https://nexus.local/web/index.html"), new URL("https://nexus.local/web/index.html")),
  webV9: swExports.isNetworkOnlyRequest(mkReq("https://nexus.local/web/v9"), new URL("https://nexus.local/web/v9")),
  apiStats: swExports.isNetworkOnlyRequest(mkReq("https://nexus.local/web/api/stats"), new URL("https://nexus.local/web/api/stats")),
  navMode: swExports.isNetworkOnlyRequest(mkReq("https://nexus.local/web/icon.svg", {{ mode: "navigate" }}), new URL("https://nexus.local/web/icon.svg")),
  docDest: swExports.isNetworkOnlyRequest(mkReq("https://nexus.local/web/icon.svg", {{ destination: "document" }}), new URL("https://nexus.local/web/icon.svg")),
  htmlAccept: swExports.isNetworkOnlyRequest(mkReq("https://nexus.local/web/icon.svg", {{ accept: "text/html,application/xhtml+xml" }}), new URL("https://nexus.local/web/icon.svg")),
  staticAsset: swExports.isNetworkOnlyRequest(mkReq("https://nexus.local/web/icon.svg", {{ accept: "image/svg+xml" }}), new URL("https://nexus.local/web/icon.svg")),
}};
console.log(JSON.stringify({{
  prefix: boot.CACHE_PREFIX, staleV1After, staleV490After, unrelatedKept,
  warmSteps: warmHit?.kpis?.steps, reloadBypass, reloadAllowedSteps: reloadAllowed?.kpis?.steps,
  expiredRead, deletedOnExpire, swChecks,
}}));
"""
    out = _run_node_vm(node_script)
    assert out["prefix"] == "nexus_stats_cache_v5.3.0:"
    assert out["staleV1After"] is False and out["staleV490After"] is False and out["unrelatedKept"] is True
    assert out["warmSteps"] == 42
    assert out["reloadBypass"] is None and out["reloadAllowedSteps"] == 42
    assert out["expiredRead"] is None and out["deletedOnExpire"] is True
    sw = out["swChecks"]
    assert sw["cacheName"] == "agy-nexus-v5.3.0"
    assert all(sw[k] is True for k in ("webRoot", "webSlash", "webIdx", "webV9", "apiStats", "navMode", "docDest", "htmlAccept"))
    assert sw["staticAsset"] is False


def _build_about_modal_vm_script(about_js: str) -> str:
    return f"""
const fs = require("fs"), vm = require("vm");
function mkEl(tag) {{
  const attrs = {{}}, children = [];
  return {{
    tagName: String(tag || "div").toUpperCase(), className: "", _text: "", style: {{}}, dataset: {{}}, open: false, children,
    get textContent() {{ return this._text + this.children.map((c) => c.textContent).join(""); }},
    set textContent(v) {{ this._text = String(v ?? ""); this.children.length = 0; }},
    get firstChild() {{ return this.children[0] || null; }},
    appendChild(c) {{ c.parentNode = this; this.children.push(c); return c; }},
    removeChild(c) {{ const i = this.children.indexOf(c); if (i >= 0) this.children.splice(i, 1); }},
    replaceChildren() {{ this.children.length = 0; this._text = ""; }},
    setAttribute(k, v) {{ attrs[k] = String(v); }}, getAttribute(k) {{ return attrs[k] ?? null; }},
    removeAttribute(k) {{ delete attrs[k]; }}, addEventListener() {{}}, querySelectorAll() {{ return []; }},
    showModal() {{ this.open = true; }}, close() {{ this.open = false; }}, focus() {{}}, classList: {{ toggle() {{}} }},
  }};
}}
const els = {{ v9AboutDialog: mkEl("dialog"), v9AboutNotes: mkEl("div"), v9AboutNotesSource: mkEl("span"), v9AboutLinks: mkEl("div"), v9MetricGlossary: mkEl("div"), v9AboutBtn: mkEl("button") }};
const apiCalls = [];
const ctx = {{
  console, Math, Number, String, Object, Array, JSON, Set, WeakSet, URL, RegExp, setTimeout, clearTimeout,
  document: {{
    getElementById: (id) => els[id] || null, createElement: (t) => mkEl(t), createElementNS: (_ns, t) => mkEl(t),
    createTextNode: (t) => ({{ tagName: "#TEXT", textContent: String(t ?? ""), children: [] }}),
  }},
  AgyV9: {{
    state: {{
      demoMode: false,
      releaseInfo: {{
        installed_version: "4.9.3", latest_version: "4.9.3", _fromBootSummary: true,
        release_notes: "- Level 1\\n  - Level 2 with `ok` and **bold `code`**\\n    - Level 3\\n- Dangling `tick **bold [a](b",
      }},
    }},
    apiFetch: async (url) => {{ apiCalls.push(url); return {{ installed_version: "4.9.3", latest_version: "4.9.3", release_notes: "- Fresh full notes", _fromBootSummary: false }}; }},
  }},
}};
ctx.window = ctx; ctx.globalThis = ctx;
vm.createContext(ctx);
vm.runInContext(fs.readFileSync({json.dumps(about_js)}, "utf8"), ctx);
(async () => {{
  ctx.AgyV9.AboutModal.openDialog(els.v9AboutBtn);
  const rootUl = els.v9AboutNotes.children.find((c) => c.tagName === "UL");
  const li1 = rootUl?.children[0], ul2 = li1?.children.find((c) => c.tagName === "UL");
  const li2 = ul2?.children[0], ul3 = li2?.children.find((c) => c.tagName === "UL");
  const danglingText = rootUl?.children[1] ? rootUl.children[1].textContent : "";
  await new Promise((r) => setTimeout(r, 10));
  console.log(JSON.stringify({{
    hasUl2: Boolean(ul2), hasUl3: Boolean(ul3),
    li2HasCode: Boolean(li2?.children.some((c) => c.tagName === "CODE")),
    li2HasStrong: Boolean(li2?.children.some((c) => c.tagName === "STRONG")),
    danglingText, apiCalls, fromBootAfterRefresh: ctx.AgyV9.state.releaseInfo._fromBootSummary,
  }}));
}})();
"""


def test_v491_release_notes_line_trim_and_about_modal(tmp_path: Path) -> None:
    """Verify full release_notes retention, line-safe markdown trimming, and About modal nested list/sanitization/refresh."""
    long_notes = "## Release 4.9.3\n" + ("- Detailed telemetry note covering quota pacer & cookie gate. " * 6) + "FINAL_TOKEN_493"
    assert len(long_notes) > 240
    info = web_boot._read_local_release_info(tmp_path, warm_bundle={"code_health": {"version": {
        "installed_version": "4.9.3", "latest_version": "4.9.3", "behind_by": 0,
        "update_available": False, "opt_out": False, "notes_source": "github_release",
        "release_notes": long_notes, "contributors": [],
    }}})
    assert info["notes_truncated"] is False
    assert info["release_notes"].endswith("FINAL_TOKEN_493")

    tricky_md = (
        "## Highlights\n"
        "- Valid item with `code_ok` and **bold_ok** and [Docs](https://example.com)\n"
        "```bash\necho hello\necho world\n```\n"
        "- Tail line with `unclosed_tick and **unclosed_bold and [broken](url"
    )
    trimmed, was_trimmed = web_boot._trim_markdown_lines(tricky_md, 145)
    assert was_trimmed is True and len(trimmed) <= 145
    assert trimmed.count("```") % 2 == 0
    prose = "\n".join(ln for ln in trimmed.splitlines() if not ln.lstrip().startswith("```"))
    assert prose.count("`") % 2 == 0 and prose.count("**") % 2 == 0
    assert not re.search(r"\[[^\]]*\]\([^)]*$", prose)

    big_md = "\n".join(f"- Line {i} with `tok{i}` and **bold{i}**" for i in range(400))
    payload = web_boot.build_boot_summary_payload(
        data_dir=tmp_path, bg_dir=tmp_path,
        warm_bundle={"code_health": {"version": {"installed_version": "4.9.3", "latest_version": "4.9.3", "release_notes": big_md, "contributors": []}}},
    )
    assert len(json.dumps(payload, separators=(",", ":")).encode("utf-8")) < web_boot._MAX_BOOT_JSON_BYTES
    assert payload["version_info"]["notes_truncated"] is True

    res = _run_node_vm(_build_about_modal_vm_script(str(REPO_ROOT / "web" / "v9" / "v9_about_modal.js")))
    assert res["hasUl2"] is True and res["hasUl3"] is True
    assert res["li2HasCode"] is True and res["li2HasStrong"] is True
    assert "`" not in res["danglingText"] and "**" not in res["danglingText"] and "](" not in res["danglingText"]
    assert res["apiCalls"] == ["/web/api/release/metadata"] and res["fromBootAfterRefresh"] is False


def test_v494_no_ytd_trim_and_foldable_topbar_clean() -> None:
    """Verify .v9-ytd-trim-btn and v9YtdTrimBtn are removed and foldable topbar period controls stay unclipped."""
    css_text = (REPO_ROOT / "web" / "v9" / "v9_shell.css").read_text(encoding="utf-8")
    html_text = (REPO_ROOT / "web" / "v9" / "index.html").read_text(encoding="utf-8")
    assert ".v9-ytd-trim-btn" not in css_text
    assert ".v9-ytd-trim-btn" not in html_text and "v9YtdTrimBtn" not in html_text

    min820_match = re.search(r"@media\s*\(min-width:\s*820px\)\s*\{([\s\S]*?)\n\s*\}", css_text)
    assert min820_match, "Missing @media (min-width: 820px) block"
    assert "overflow: visible" in min820_match.group(1)
    assert ".v9-topbar .va-tb-group .va-tb-btn:not(.v9-period-trigger) { flex-shrink: 0; }" in min820_match.group(1)

    fold_match = re.search(r"@media\s*\(min-width:\s*820px\)\s*and\s*\(max-width:\s*960px\)\s*\{([\s\S]*?)\n\s*\}", css_text)
    assert fold_match, "Missing @media (min-width: 820px) and (max-width: 960px) block"
    fold_block = fold_match.group(1)
    assert ".v9-ytd-trim-btn" not in fold_block
    for sel in (r"\.v9-period-trigger", r"\.v9-step-btn", r"\.va-tb-btn"):
        rules = [m.group(0) for m in re.finditer(rf"[^\n}}]*{sel}[^\n{{]*\{{[^}}]*\}}", fold_block)]
        assert rules, f"Missing {sel} rule in foldable media query"
        for rule in rules:
            assert "overflow: hidden" not in rule and "clip-path" not in rule


def test_v491_book_style_docs_version_parity_and_copy_hygiene(tmp_path: Path) -> None:
    """Verify 5.0.0 version parity across package/web artifacts and Four-Layer docs + copy hygiene."""
    assert __version__ == "5.3.0"
    assert 'version = "5.3.0"' in (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")

    srv_json = json.loads((REPO_ROOT / "server.json").read_text(encoding="utf-8"))
    assert srv_json["version"] == "5.3.0" and srv_json["packages"][0]["identifier"].endswith(":5.3.0")
    assert (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()[6].startswith("## [5.3.0]")
    assert 'CACHE_NAME = "agy-nexus-v5.3.0"' in (REPO_ROOT / "web" / "sw.js").read_text(encoding="utf-8")
    for html_rel in ("web/index.html", "web/v9/index.html"):
        html_txt = (REPO_ROOT / html_rel).read_text(encoding="utf-8")
        assert "?v=5.3.0" in html_txt
        assert '<span id="v9AboutInstalled">5.3.0</span>' in html_txt and '<span id="v9AboutLatest">5.3.0</span>' in html_txt
    site_idx = (REPO_ROOT / "web" / "site" / "index.html").read_text(encoding="utf-8")
    assert "v5.3.0" in site_idx and "?v=5.3.0" in site_idx
    assert 'href="./docs/">Read the Docs</a>' in site_idx
    demo_txt = (REPO_ROOT / "web" / "demo_snapshot.js").read_text(encoding="utf-8")
    assert 'version: "5.3.0"' in demo_txt and '"installed":"5.3.0"' in demo_txt

    showcase_mod = _load_script_module("build_github_showcase_v494", "scripts/build_github_showcase.py")
    docs_mod = _load_script_module("site_docs_builder_v494", "scripts/site_docs_builder.py")
    for rel_doc in showcase_mod._PUBLIC_COPY_DOCS:
        assert (REPO_ROOT / rel_doc).is_file(), f"Missing public copy doc: {rel_doc}"
    assert showcase_mod.check_public_copy_hygiene(tmp_path, REPO_ROOT) == []

    syn_out, syn_repo = tmp_path / "syn_out", tmp_path / "syn_repo"
    syn_out.mkdir()
    (syn_repo / "web" / "site").mkdir(parents=True)
    for bad in ("Book-Style Documentation", "Fresh Studio Captures", "Flash 3-8", "Flash 3.8", "GPT-OSS 120B", "antigravity-chat-mcp"):
        (syn_out / "index.html").write_text(f"<p>{bad}</p>", encoding="utf-8")
        assert showcase_mod.check_public_copy_hygiene(syn_out, syn_repo), f"Expected rejection for {bad}"
    (syn_out / "index.html").write_text("<p>Clean studio summary</p>", encoding="utf-8")
    (syn_repo / "README.md").write_text("Uses Book-Style Documentation, Flash 3.8, GPT-OSS 120B, and antigravity-chat-bus.\n", encoding="utf-8")
    assert len(showcase_mod.check_public_copy_hygiene(syn_out, syn_repo)) >= 4

    docs_data = docs_mod.build_docs_data(REPO_ROOT, "5.0.0")
    assert docs_data["groups"] == ["Why & First Run", "Workflows", "Architecture", "Reference"]
    assert len(docs_data["chapters"]) == 10
    assert docs_data["aliases"]["doc-common-terms"] == "doc-concepts"
    assert docs_data["aliases"]["doc-guide"] == "doc-quickstart"
    assert docs_data["aliases"]["doc-how-it-is-built"] == "doc-architecture"
    chapters_by_id = {ch["id"]: ch for ch in docs_data["chapters"]}
    assert chapters_by_id["doc-overview"]["title"] == "01 · Overview"
    assert chapters_by_id["doc-concepts"]["title"] == "02 · Use Cases & Core Concepts"
    assert "Common Terms" in chapters_by_id["doc-concepts"]["html"]
    assert "Common Terms Translated" not in json.dumps(docs_data, ensure_ascii=False)
    combined_blob = ""
    for cid, ch in chapters_by_id.items():
        if cid == "doc-changelog":
            continue
        blob = json.dumps(ch, ensure_ascii=False)
        combined_blob += blob
        for bad in ("quota_and_resets", "127.0.0.1:8098/quota", "Flash 3.8", "GPT-OSS 120B"):
            assert bad not in blob, f"Unexpected {bad!r} in {cid}"
        assert not re.search(r"(?<!-)\bargon\b(?!-(?:architect|surgeon|sentinel))", blob, re.IGNORECASE)
    for req in ("probe_quota", "Carbon 4", "Neon 4", "Hydrogen 4", "Claude Opus", "Claude Sonnet"):
        assert req in combined_blob, f"Missing {req!r} across Four-Layer chapters"
    assert "probe_quota" in json.dumps(chapters_by_id["doc-architecture"], ensure_ascii=False)
    for req in ("Carbon 4", "Neon 4", "Hydrogen 4", "Claude Opus", "Claude Sonnet"):
        assert req in json.dumps(chapters_by_id["doc-concepts"], ensure_ascii=False)

    readme_txt = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "## Four-Layer Documentation Map" in readme_txt
    for chapter_rel in (
        "docs/OVERVIEW.md", "docs/CONCEPTS.md", "docs/QUICKSTART.md", "docs/EVERYDAY_WORKFLOWS.md",
        "docs/STUDIO_TOUR.md", "docs/ARCHITECTURE.md", "docs/DEPLOYMENT.md", "docs/REFERENCE.md", "CHANGELOG.md",
    ):
        assert chapter_rel in readme_txt and (REPO_ROOT / chapter_rel).is_file()
    for tok in ("PATH_SECRET", "PASS_HASH", "TTL_SECONDS", "AGY_QUOTA_POLL_SECONDS", "window.", "nexus_stats_cache"):
        assert tok not in readme_txt
    assert not re.search(r"#v9[A-Za-z0-9_-]*", readme_txt)

    assert not (REPO_ROOT / "docs" / "GUIDE.md").exists()
    assert not (REPO_ROOT / "docs" / "HOW_IT_IS_BUILT.md").exists()
    for layer12_rel in ("docs/OVERVIEW.md", "docs/CONCEPTS.md", "docs/QUICKSTART.md", "docs/EVERYDAY_WORKFLOWS.md", "docs/STUDIO_TOUR.md"):
        layer_txt = (REPO_ROOT / layer12_rel).read_text(encoding="utf-8")
        assert not re.search(r"#v9[A-Za-z0-9_-]*", layer_txt), f"Unexpected #v9 DOM ID in {layer12_rel}"
        for tok in ("PASS_HASH", "nexus_stats_cache"):
            assert tok not in layer_txt, f"Unexpected internal token {tok!r} in {layer12_rel}"
