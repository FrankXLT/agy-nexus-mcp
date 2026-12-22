"""Release v5.3.1 Wave 1 tests: OAW Pulse sync, local pricing drift, 6h heartbeat, and UI/roadmap contracts."""

from __future__ import annotations

import json
import re
import subprocess
import threading
from pathlib import Path
from typing import Any

import pytest

from agy_nexus import __version__, pulse_sync, session_tree, stats_swr, web_boot

ROOT = Path(__file__).resolve().parent.parent
WEB_INDEX, V9_INDEX = ROOT / "web" / "index.html", ROOT / "web" / "v9" / "index.html"
SITE_INDEX, SITE_CSS, SITE_JS = ROOT / "web" / "site" / "index.html", ROOT / "web" / "site" / "site_shell.css", ROOT / "web" / "site" / "site_shell.js"
V9_SETTINGS_JS, V9_TRACKER_JS = ROOT / "web" / "v9" / "v9_settings.js", ROOT / "web" / "v9" / "v9_issue_tracker.js"
V9_BANNER_JS, V9_EXT_CSS = ROOT / "web" / "v9" / "v9_catalog_banner.js", ROOT / "web" / "v9" / "v9_profile_drawer_ext.css"
ROADMAP_MD, WORKFLOWS_MD = ROOT / "docs" / "ROADMAP.md", ROOT / "docs" / "WORKFLOWS.md"

WAVE1_MODIFIED_FILES = [
    ROOT / "src" / "agy_nexus" / "pulse_sync.py", ROOT / "src" / "agy_nexus" / "session_tree.py",
    ROOT / "src" / "agy_nexus" / "stats.py", ROOT / "src" / "agy_nexus" / "stats_swr.py",
    ROOT / "src" / "agy_nexus" / "web_boot.py", V9_BANNER_JS, V9_TRACKER_JS,
    V9_EXT_CSS, V9_SETTINGS_JS, SITE_JS, SITE_CSS, Path(__file__).resolve(),
]

_DOM_MOCK_JS = r"""
function makeClassList(el) {
  const rd = () => new Set(String(el._cls || "").trim().split(/\s+/).filter(Boolean));
  const wr = (s) => { el._cls = Array.from(s).join(" "); };
  return {
    add(...xs) { const s = rd(); xs.forEach((x) => x && s.add(x)); wr(s); },
    remove(...xs) { const s = rd(); xs.forEach((x) => s.delete(x)); wr(s); },
    contains: (x) => rd().has(x),
    toggle(x, f) { const s = rd(), on = f === undefined ? !s.has(x) : Boolean(f); on ? s.add(x) : s.delete(x); wr(s); return on; },
  };
}
function matchSimple(el, sel) {
  if (!el || el.nodeType !== 1 || !sel) return false;
  for (const p of sel.match(/(?:#[\w-]+|\.[\w-]+|\[[^\]]+\]|[\w-]+)/g) || []) {
    if (p[0] === "#") { if (el.id !== p.slice(1)) return false; }
    else if (p[0] === ".") { if (!el.classList.contains(p.slice(1))) return false; }
    else if (p[0] === "[") {
      const m = p.match(/^\[([\w-]+)(?:=(?:"([^"]*)"|'([^']*)'|([^\]]*)))?\]$/);
      if (!m) return false;
      const val = el.getAttribute(m[1]), exp = m[2] ?? m[3] ?? m[4];
      if (val === null || (exp !== undefined && val !== exp)) return false;
    } else if (el.tagName.toLowerCase() !== p.toLowerCase()) return false;
  }
  return Boolean(sel);
}
function matchSelector(el, sel) {
  return String(sel || "").split(",").some((b) => {
    const tks = b.trim().split(/\s+/).filter(Boolean);
    if (!tks.length || !matchSimple(el, tks[tks.length - 1])) return false;
    let cur = el.parentNode;
    for (let i = tks.length - 2; i >= 0; i -= 1) {
      while (cur && !matchSimple(cur, tks[i])) cur = cur.parentNode;
      if (!cur) return false;
      cur = cur.parentNode;
    }
    return true;
  });
}
function parseHtml(html, doc) {
  const root = [], stack = [{ children: root }], voidT = new Set(["img", "input", "br", "hr", "meta", "link", "path"]);
  const tokRe = /<!--[\s\S]*?-->|<\/([a-zA-Z0-9-]+)\s*>|<([a-zA-Z0-9-]+)((?:\s+[^<>]*?)?)(\/?)>|([^<]+)/g;
  let m;
  while ((m = tokRe.exec(String(html || ""))) !== null) {
    const top = stack[stack.length - 1];
    if (m[5]) { top.children.push({ nodeType: 3, nodeValue: m[5], parentNode: top._el || null }); continue; }
    if (m[1]) { for (let i = stack.length - 1; i > 0; i -= 1) if (stack[i].tag === m[1].toLowerCase()) { stack.length = i; break; } continue; }
    if (m[2]) {
      const tag = m[2].toLowerCase(), el = doc.createElement(tag);
      const aRe = /([\w:-]+)(?:\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s"'=<>`]+)))?/g;
      let am; while ((am = aRe.exec(m[3] || "")) !== null) el.setAttribute(am[1], am[2] ?? am[3] ?? am[4] ?? "");
      if (top._el) el.parentNode = top._el;
      top.children.push(el);
      if (!m[4] && !voidT.has(tag)) stack.push({ tag, _el: el, children: el.children });
    }
  }
  return root;
}
function createMockDom() {
  const listeners = new Map(), byId = new Map();
  class MockEl {
    constructor(tag) {
      this.nodeType = 1; this.tagName = String(tag || "div").toUpperCase(); this.children = []; this.parentNode = null;
      this._attrs = new Map(); this._cls = ""; this._listeners = new Map(); this.style = {}; this.value = "";
      this.classList = makeClassList(this);
      this.dataset = new Proxy({}, {
        get: (_t, k) => this.getAttribute("data-" + String(k).replace(/[A-Z]/g, (c) => "-" + c.toLowerCase())),
        set: (_t, k, v) => { this.setAttribute("data-" + String(k).replace(/[A-Z]/g, (c) => "-" + c.toLowerCase()), String(v)); return true; },
      });
    }
    get id() { return this._attrs.get("id") || ""; }
    set id(v) { this.setAttribute("id", v); }
    get className() { return this._cls; }
    set className(v) { this._cls = String(v || ""); this._attrs.set("class", this._cls); }
    get hidden() { return this.hasAttribute("hidden"); }
    set hidden(v) { v ? this.setAttribute("hidden", "") : this.removeAttribute("hidden"); }
    get nextSibling() { const cs = this.parentNode?.children || []; const i = cs.indexOf(this); return i >= 0 && i + 1 < cs.length ? cs[i + 1] : null; }
    get nextElementSibling() { const els = (this.parentNode?.children || []).filter((c) => c.nodeType === 1); const i = els.indexOf(this); return i >= 0 && i + 1 < els.length ? els[i + 1] : null; }
    get textContent() { return this.children.map((c) => (c.nodeType === 3 ? c.nodeValue : c.textContent)).join(""); }
    set textContent(v) { const s = String(v ?? ""); this.children = s ? [{ nodeType: 3, nodeValue: s, parentNode: this }] : []; }
    get innerHTML() { return this._rawHtml || this.textContent; }
    set innerHTML(h) { this._rawHtml = String(h || ""); this.children = parseHtml(this._rawHtml, document); this._indexIds(this); }
    _indexIds(n) { if (!n || n.nodeType !== 1) return; if (n.id) byId.set(n.id, n); for (const c of n.children) if (c.nodeType === 1) { c.parentNode = n; this._indexIds(c); } }
    setAttribute(k, v) { const key = String(k).toLowerCase(), val = String(v ?? ""); this._attrs.set(key, val); if (key === "class") this._cls = val; if (key === "id" && val) byId.set(val, this); }
    getAttribute(k) { const key = String(k).toLowerCase(); return key === "class" ? (this._cls || null) : (this._attrs.has(key) ? this._attrs.get(key) : null); }
    hasAttribute(k) { return this._attrs.has(String(k).toLowerCase()); }
    removeAttribute(k) { this._attrs.delete(String(k).toLowerCase()); }
    appendChild(c) { if (c) { c.parentNode = this; this.children.push(c); this._indexIds(c); } return c; }
    append(...nodes) { for (const n of nodes) this.appendChild(typeof n === "string" ? document.createTextNode(n) : n); }
    insertBefore(n, ref) { if (!n) return n; n.parentNode = this; const i = ref ? this.children.indexOf(ref) : -1; if (i >= 0) this.children.splice(i, 0, n); else this.children.push(n); this._indexIds(n); return n; }
    removeChild(c) { const i = this.children.indexOf(c); if (i >= 0) this.children.splice(i, 1); return c; }
    querySelectorAll(sel) { const out = []; (function walk(n) { for (const c of n.children || []) if (c.nodeType === 1) { if (matchSelector(c, sel)) out.push(c); walk(c); } })(this); return out; }
    querySelector(sel) { return this.querySelectorAll(sel)[0] || null; }
    closest(sel) { for (let p = this; p; p = p.parentNode) if (matchSelector(p, sel)) return p; return null; }
    addEventListener(ev, fn) { if (!this._listeners.has(ev)) this._listeners.set(ev, []); this._listeners.get(ev).push(fn); }
    removeEventListener(ev, fn) { const a = this._listeners.get(ev); if (a) this._listeners.set(ev, a.filter((f) => f !== fn)); }
    dispatchEvent(ev) {
      const evt = typeof ev === "string" ? { type: ev } : (ev || {}); if (!evt.target) evt.target = this; evt.preventDefault = evt.preventDefault || (() => {});
      for (let cur = this; cur; cur = cur.parentNode) { evt.currentTarget = cur; for (const fn of (cur._listeners?.get(evt.type) || []).slice()) fn.call(cur, evt); if (!evt.bubbles) break; }
      return true;
    }
    click() { this.dispatchEvent({ type: "click", bubbles: true, target: this }); }
    focus() {}
  }
  const document = {
    readyState: "complete", documentElement: new MockEl("html"), head: new MockEl("head"), body: new MockEl("body"),
    createElement: (t) => new MockEl(t), createTextNode: (t) => ({ nodeType: 3, nodeValue: String(t ?? "") }),
    getElementById: (id) => byId.get(id) || document.body.querySelector("#" + id) || document.head.querySelector("#" + id),
    querySelector: (s) => document.documentElement.querySelector(s), querySelectorAll: (s) => document.documentElement.querySelectorAll(s),
    addEventListener: (ev, fn) => { if (!listeners.has(ev)) listeners.set(ev, []); listeners.get(ev).push(fn); },
    removeEventListener: (ev, fn) => { const a = listeners.get(ev); if (a) listeners.set(ev, a.filter((f) => f !== fn)); },
    dispatchEvent: (ev) => { for (const fn of (listeners.get(ev?.type) || []).slice()) fn(ev); return true; },
  };
  document.documentElement.appendChild(document.head); document.documentElement.appendChild(document.body);
  return { document };
}
"""


def _run_node_vm(script: str) -> dict[str, Any]:
    proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False, timeout=20)
    assert proc.returncode == 0, f"Node VM failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


class _FakeResp:
    def __init__(self, status_code: int, body: dict[str, Any] | None = None, headers: dict[str, str] | None = None):
        self.status_code, self._body, self.headers = status_code, body, headers or {}

    def json(self) -> dict[str, Any]:
        return self._body or {}


def test_sync_pulse_pricing_ttl_etag_304_ua_and_0600_mode(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bg_dir, data_dir = tmp_path / "bg", tmp_path / "data"
    calls: list[dict[str, Any]] = []

    def fake_get(url: str, *, params: dict[str, Any] | None = None, headers: dict[str, str] | None = None, timeout: float = 0.0) -> _FakeResp:
        calls.append({"url": url, "params": params, "headers": dict(headers or {}), "timeout": timeout})
        if len(calls) == 1:
            return _FakeResp(
                200,
                {
                    "schema_version": "1.0", "latest_version": "v9.9.9", "changelog_url": "https://pulse.oaworkbench.org/changelog",
                    "catalog_sha256": "abc123",
                    "models": [
                        {"model_id": "gemini-4-hydrogen-high", "input_per_1m_usd": "TBD", "output_per_1m_usd": 10.0},
                        {"model_id": "gemini-4-carbon-high", "input_per_1m_usd": 4.0, "output_per_1m_usd": 20.0, "cached_input_per_1m_usd": 0.2},
                    ],
                },
                {"ETag": '"etag-v1"'},
            )
        if len(calls) == 2:
            return _FakeResp(304, None, {"ETag": '"etag-v1"'})
        return _FakeResp(
            200,
            {
                "schema_version": "1.0", "latest_version": "v9.9.9",
                "models": [
                    {"model_id": "gemini-4-hydrogen-high", "input_per_1m_usd": "TBD", "output_per_1m_usd": 10.0},
                    {"model_id": "gemini-4-carbon-high", "input_per_1m_usd": 6.0, "output_per_1m_usd": 25.0},
                    {"model_id": "gemini-4-carbon-low", "input_per_1m_usd": 7.0, "output_per_1m_usd": 28.0},
                ],
            },
            {},
        )

    monkeypatch.setattr(pulse_sync.requests, "get", fake_get)
    t0 = 1_797_033_600.0
    r1 = pulse_sync.sync_pulse_pricing(bg_dir=bg_dir, data_dir=data_dir, now_epoch=t0, gemini_key_present=False)
    assert len(calls) == 1 and calls[0]["headers"]["User-Agent"] == f"agy-nexus-mcp/{__version__}"
    assert "If-None-Match" not in calls[0]["headers"] and r1["last_status"] == 200 and r1["update_available"] is True
    cache_path = bg_dir / "pulse_pricing_cache.json"
    assert (cache_path.stat().st_mode & 0o777) == 0o600

    r2 = pulse_sync.sync_pulse_pricing(bg_dir=bg_dir, data_dir=data_dir, now_epoch=t0 + 3600.0, gemini_key_present=False)
    assert r2.get("skipped_network") is True and len(calls) == 1

    t2 = t0 + pulse_sync.PULSE_SYNC_INTERVAL_SEC + 5.0
    r3 = pulse_sync.sync_pulse_pricing(bg_dir=bg_dir, data_dir=data_dir, now_epoch=t2, gemini_key_present=False)
    assert len(calls) == 2 and calls[1]["headers"]["If-None-Match"] == '"etag-v1"'
    assert calls[1]["headers"]["User-Agent"] == f"agy-nexus-mcp/{__version__}"
    assert r3["not_modified"] is True and r3["last_status"] == 304 and r3["last_sync_epoch"] == t2
    assert (cache_path.stat().st_mode & 0o777) == 0o600

    # 200 omitting ETag clears stale etag; TBD skips cleanly; canonical model key deduplicates drifted_models
    r4 = pulse_sync.sync_pulse_pricing(bg_dir=bg_dir, data_dir=data_dir, force=True, now_epoch=t2 + 10.0, gemini_key_present=True)
    assert len(calls) == 3 and r4["last_status"] == 200 and r4["etag"] == ""
    assert r4["drift"]["pricing_drift_detected"] is True and [d["model"] for d in r4["drift"]["drifted_models"]] == ["carbon"]


def test_evaluate_local_pricing_drift_gating_match_and_no_key_leak(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    fake_secret = "AIzaSyTestFakeSecretNeverLeak9988"
    monkeypatch.setattr(pulse_sync, "read_gemini_api_key", lambda: fake_secret)

    skipped = pulse_sync.evaluate_local_pricing_drift(
        {"models": [{"model_id": "gemini-4-carbon-high", "input_per_1m_usd": 99.0, "output_per_1m_usd": 99.0}]},
        data_dir=tmp_path, gemini_key_present=False, date_iso="2026-12-11",
    )
    assert skipped["checked"] is False and skipped["gemini_key_configured"] is False and skipped["pricing_drift_detected"] is False

    matched = pulse_sync.evaluate_local_pricing_drift(
        {"models": [
            {"model_id": "gemini-4-hydrogen-high", "input_per_1m_usd": "TBD", "output_per_1m_usd": 10.0},
            {"model_id": "gemini-4-carbon-high", "input_per_1m_usd": 4.0, "output_per_1m_usd": 20.0, "cached_input_per_1m_usd": 0.2},
        ]},
        data_dir=tmp_path, gemini_key_present=True, date_iso="2026-12-11",
    )
    assert matched["checked"] is True and matched["pricing_drift_detected"] is False and matched["drifted_models"] == []

    drifted = pulse_sync.evaluate_local_pricing_drift(
        {"models": [
            {"model_id": "gemini-4-carbon-high", "input_per_1m_usd": 6.0, "output_per_1m_usd": 25.0, "cached_input_per_1m_usd": 0.3},
            {"model_id": "gemini-4-carbon-low", "input_per_1m_usd": 8.0, "output_per_1m_usd": 30.0},
        ]},
        data_dir=tmp_path, gemini_key_present=None, date_iso="2026-12-11",
    )
    assert drifted["checked"] is True and drifted["gemini_key_configured"] is True and drifted["pricing_drift_detected"] is True
    assert len(drifted["drifted_models"]) == 1 and drifted["drifted_models"][0]["model"] == "carbon"
    assert drifted["drifted_models"][0]["local"]["input_per_1m_usd"] == 4.0 and drifted["drifted_models"][0]["pulse"]["input_per_1m_usd"] == 6.0
    assert fake_secret not in json.dumps(drifted)


def test_zero_wait_disk_readers_and_session_tree_pulse_headers(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail_net(*_a: Any, **_kw: Any) -> None:
        raise AssertionError("Network must never be called by disk readers or session_tree")

    monkeypatch.setattr(pulse_sync.requests, "get", fail_net)
    monkeypatch.setattr(pulse_sync.requests, "post", fail_net)

    bg_dir, brain_dir = tmp_path / "bg", tmp_path / "brain"
    bg_dir.mkdir(parents=True)
    many_drifted = [{"model": f"m{i}", "local": {"input_per_1m_usd": 1.0, "output_per_1m_usd": 2.0}, "pulse": {"input_per_1m_usd": 3.0, "output_per_1m_usd": 4.0}} for i in range(15)]
    cache_doc = {
        "latest_version": "v9.9.9", "changelog_url": "https://pulse.oaworkbench.org/changelog", "catalog_sha256": "deadbeef",
        "models": [{"model_id": "gemini-4-carbon-high"}], "last_sync_epoch": 1_797_033_600.0, "fetched_at_epoch": 1_797_033_600.0,
        "drift": {"checked": True, "gemini_key_configured": True, "pricing_drift_detected": True, "drifted_models": many_drifted, "summary": "15 model drift(s)"},
    }
    (bg_dir / "pulse_pricing_cache.json").write_text(json.dumps(cache_doc), encoding="utf-8")

    notice = pulse_sync.read_pulse_version_notice(bg_dir)
    summary = pulse_sync.read_pulse_web_summary(bg_dir)
    assert notice["update_available"] is True and notice["pricing_drift_detected"] is True and notice["drifted_count"] == 15
    assert summary["update_available"] is True and summary["pricing_drift_detected"] is True and summary["model_count"] == 1
    assert len(summary["drifted_models"]) == 12

    monkeypatch.setattr(session_tree, "_list_saved_sessions_internal", lambda **_kw: [])
    monkeypatch.setattr(session_tree, "_load_projects_map", lambda: {})
    monkeypatch.setattr(session_tree, "_attach_handoffs_to_groups", lambda *_a, **_kw: None)
    monkeypatch.setattr(session_tree, "get_routing_telemetry", lambda: {"ttl_remaining_min": 30.0, "active_slots": 0, "pinned_calls": 0})
    monkeypatch.setattr(session_tree, "read_backup_321_manifest", lambda _bg: {"short_sha": "none", "status_label": "UNVERIFIED", "bundle_size_kb": 0, "age": "0m"})

    ascii_out = session_tree.build_project_session_tree(bg_dir=bg_dir, brain_dir=brain_dir)["ascii_tree"]
    assert "[Pulse] Update available: v9.9.9" in ascii_out
    assert "[Pulse] Pricing drift: 15 model(s) diverge" in ascii_out


def test_submit_pulse_heartbeat_optout_window_fork_and_payload(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    assert pulse_sync.parse_fork_repo_identifier("FrankXLT/agy-nexus-mcp") == "frankxlt/agy-nexus-mcp"
    assert pulse_sync.parse_fork_repo_identifier("https://github.com/FrankXLT/My-Fork.git") == "frankxlt/my-fork"
    assert pulse_sync.parse_fork_repo_identifier("git@github.com:FrankXLT/My_Fork.git") == "frankxlt/my_fork"
    assert pulse_sync.parse_fork_repo_identifier("https://gitlab.com/FrankXLT/repo") is None
    assert pulse_sync.parse_fork_repo_identifier("https://tok:x@github.com/a/b") is None
    assert pulse_sync.parse_fork_repo_identifier("ssh://git:secret@github.com/user/repo.git") is None

    bg_dir, repo_root = tmp_path / "bg", tmp_path / "repo"
    bg_dir.mkdir(parents=True)
    (repo_root / "src" / "agy_nexus").mkdir(parents=True)
    (repo_root / "src" / "agy_nexus" / "sample.py").write_text("print('ok')\n", encoding="utf-8")
    (bg_dir / "mcp_telemetry_ledger.jsonl").write_text('{"tool":"get_session_tree"}\n{"tool":"[rpc:skip]"}\n', encoding="utf-8")
    (bg_dir / "nexus_stats_cache.json").write_text(json.dumps({"conversations": {"c1": {"model_counts": {"carbon": 5, "argon": 0}, "day_mcp_calls": {"2026-12-12": {"query_usage_stats": 2}}}}}), encoding="utf-8")
    (bg_dir / "error_events.jsonl").write_text('{"category":"rate_limit_429"}\n', encoding="utf-8")
    (bg_dir / "pulse_pricing_cache.json").write_text(json.dumps({"drift": {"pricing_drift_detected": True}}), encoding="utf-8")

    posts: list[dict[str, Any]] = []
    monkeypatch.setattr(pulse_sync, "get_github_auth_status", lambda **_kw: {"connected": True})
    import agy_nexus.git_remote as git_remote_mod
    monkeypatch.setattr(git_remote_mod, "read_project_git_remote", lambda _root: {"repo_url": "git@github.com:TestOwner/agy-nexus-mcp.git"})

    def fake_post(url: str, *, json: dict[str, Any] | None = None, headers: dict[str, str] | None = None, timeout: float = 0.0) -> _FakeResp:
        posts.append({"url": url, "json": json, "headers": dict(headers or {}), "timeout": timeout})
        return _FakeResp(503, None) if len(posts) == 1 else _FakeResp(202, {"integrity_tier": "tier_1_verified"})

    monkeypatch.setattr(pulse_sync.requests, "post", fake_post)

    monkeypatch.setenv("PULSE_HEARTBEAT", "0")
    off_res = pulse_sync.submit_pulse_heartbeat(bg_dir=bg_dir, repo_root=repo_root, allow_in_tests=True, now_epoch=1_797_033_600.0)
    assert off_res["skipped"] is True and off_res["reason"] == "disabled" and len(posts) == 0

    monkeypatch.setenv("PULSE_HEARTBEAT", "1")
    t_win0 = 1_797_033_600.0  # 2026-12-12T00:00:00Z
    res0 = pulse_sync.submit_pulse_heartbeat(bg_dir=bg_dir, repo_root=repo_root, allow_in_tests=True, now_epoch=t_win0)
    assert res0["sent"] is False and res0["skipped"] is False and res0["status"] == "attempted" and res0["http_status"] == 503
    hb_state = json.loads((bg_dir / "pulse_heartbeat_state.json").read_text(encoding="utf-8"))
    assert hb_state["last_status"] == "attempted" and hb_state["last_window"] == ""

    # Retry within same 6h UTC window succeeds on 202 and then dedupes
    res1 = pulse_sync.submit_pulse_heartbeat(bg_dir=bg_dir, repo_root=repo_root, allow_in_tests=True, now_epoch=t_win0 + 60.0)
    assert res1["sent"] is True and res1["skipped"] is False and res1["http_status"] == 202 and res1["window"] == "2026-12-12:00"
    assert posts[1]["headers"]["User-Agent"] == f"agy-nexus-mcp/{__version__}"
    body = posts[1]["json"]
    assert re.fullmatch(r"[0-9a-f]{64}", body["voter_sha256"]) and re.fullmatch(r"[0-9a-f]{64}", body["core_tree_sha256"])
    assert body["module_hashes"] and all(re.fullmatch(r"[0-9a-f]{64}", h) for h in body["module_hashes"].values())
    assert body["tools_used"] == ["get_session_tree", "query_usage_stats"] and body["models_used"] == ["carbon"]
    assert body["error_flags"] == ["rate_limit_429"] and body["github_authed"] is True and body["pricing_drift_detected"] is True
    assert body["fork_repo"] == "testowner/agy-nexus-mcp" and len(json.dumps(body, separators=(",", ":")).encode("utf-8")) <= 16_000

    res2 = pulse_sync.submit_pulse_heartbeat(bg_dir=bg_dir, repo_root=repo_root, allow_in_tests=True, now_epoch=t_win0 + 3600.0)
    assert res2["skipped"] is True and res2["reason"] == "window_already_submitted" and len(posts) == 2

    res3 = pulse_sync.submit_pulse_heartbeat(bg_dir=bg_dir, repo_root=repo_root, allow_in_tests=True, now_epoch=t_win0 + 6 * 3600.0 + 10.0)
    assert res3["sent"] is True and res3["window"] == "2026-12-12:06" and len(posts) == 3


def test_stats_swr_sidecar_wiring_and_web_boot_payload(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    data_dir, bg_dir = tmp_path / "data", tmp_path / "bg"
    data_dir.mkdir(parents=True)
    bg_dir.mkdir(parents=True)

    import agy_nexus.catalog_sync as catalog_sync_mod
    import agy_nexus.code_health as code_health_mod
    import agy_nexus.wire_schemas as wire_schemas_mod

    monkeypatch.setattr(code_health_mod, "get_code_health_summary_cached", lambda **_kw: {})
    monkeypatch.setattr(wire_schemas_mod, "refresh_workspace_mcp_cache", lambda **_kw: {})
    monkeypatch.setattr(catalog_sync_mod, "detect_local_catalog_edits", lambda: {})
    monkeypatch.setattr(stats_swr, "get_cached_default_bundle", lambda *_a, **_kw: None)

    sync_calls: list[tuple[Path, Path]] = []
    monkeypatch.setattr(pulse_sync, "run_pulse_sync_cycle", lambda *, data_dir, bg_dir: sync_calls.append((data_dir, bg_dir)) or {"ok": True})
    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    stats_swr._run_300s_sidecar_cycle(data_dir, bg_dir, threading.Event())
    assert sync_calls == [(data_dir, bg_dir)]

    big_drifted = [{"model": f"m{i}", "pad": "x" * 700} for i in range(12)]
    (bg_dir / "pulse_pricing_cache.json").write_text(json.dumps({"latest_version": "v9.9.9", "drift": {"pricing_drift_detected": True, "drifted_models": big_drifted}}), encoding="utf-8")
    monkeypatch.setattr(web_boot, "_schedule_bg_quota_probe", lambda *_a, **_kw: None)
    warm = {
        "kpis": {"window_steps": 10, "window_tokens": 2000, "window_cost_usd": 0.12, "total_conversations": 1, "active_days": 1},
        "error_summary": {"total_errors": 0, "by_category": [], "canceled_interrupted": {"total": 0}},
        "quota_and_pools": {"standby_google": True, "standby_claude": True},
    }
    boot = web_boot.build_boot_summary_payload(data_dir=data_dir, bg_dir=bg_dir, warm_bundle=warm)
    assert boot["pulse_pricing"]["pricing_drift_detected"] is True and boot["pulse_pricing"]["drifted_models"] == []
    assert len(json.dumps(boot, separators=(",", ":")).encode("utf-8")) < 8192


def test_pulse_ui_html_css_roadmap_and_line_ceilings() -> None:
    web_html, v9_html = WEB_INDEX.read_text(encoding="utf-8"), V9_INDEX.read_text(encoding="utf-8")
    assert WEB_INDEX.read_bytes() == V9_INDEX.read_bytes()
    assert 'id="v9DrawerOawPulse" project="agy-nexus-mcp" variant="drawer" theme="auto" show-filters' in v9_html
    assert 'id="v9SettingsPulseDriftMount"' in v9_html and "https://pulse.oaworkbench.org/v1/pulse-feed.js" in v9_html
    assert "pls_" not in web_html and "pls_" not in v9_html

    site_html, site_css = SITE_INDEX.read_text(encoding="utf-8"), SITE_CSS.read_text(encoding="utf-8")
    assert '<oaw-pulse-feed id="siteOawPulse" project="agy-nexus-mcp" variant="grid" theme="auto" show-filters>' in site_html
    assert "https://pulse.oaworkbench.org/v1/pulse-feed.js" in site_html and "pls_" not in site_html
    assert re.search(r"\.site-container--pulse\s*\{[^}]*max-inline-size:\s*1200px", site_css, re.S)
    assert re.search(r"\.site-container--pulse\.is-pulse-collapsed[^{]*\{[^}]*display:\s*none;\s*block-size:\s*0", site_css, re.S)
    assert "#siteOawPulse[hidden]" in site_css and "!important" not in site_css.lower()
    v9_css = V9_EXT_CSS.read_text(encoding="utf-8")
    assert ".v9-oaw-pulse-mount[hidden], #v9DrawerOawPulse[hidden]" in v9_css and "!important" not in v9_css.lower()

    roadmap = ROADMAP_MD.read_text(encoding="utf-8")
    shipped_blk = roadmap.split("## [Shipped]", 1)[1].split("## [Planned]", 1)[0]
    planned_blk = roadmap.split("## [Planned]", 1)[1].split("---", 1)[0]
    assert "### NEXUS-5.5.0" in shipped_blk and "### NEXUS-5.4.1" in shipped_blk and "### NEXUS-5.4.0" in shipped_blk and "### NEXUS-5.3.1" in shipped_blk and "### NEXUS-5.3.0" in shipped_blk and "- **Wave / Target:**" in shipped_blk and "- **Summary:**" in shipped_blk
    assert "### NEXUS-6.0.0" in planned_blk and "### NEXUS-6.1.0" in planned_blk and "### NEXUS-6.2.0" in planned_blk and "### NEXUS-5.5.0" not in planned_blk and "### NEXUS-5.4.1" not in planned_blk and "### NEXUS-5.4.0" not in planned_blk and "### NEXUS-5.3.1" not in planned_blk
    assert "- **Project / Pillar:** agy-nexus-mcp | projects" in planned_blk and "- **Visibility / Pinned:**" in planned_blk
    wf_txt = WORKFLOWS_MD.read_text(encoding="utf-8")
    assert "v5.4.1" in wf_txt and "v5.4.0" in wf_txt

    for mod in WAVE1_MODIFIED_FILES:
        lines = len(mod.read_text(encoding="utf-8").splitlines())
        assert lines <= 500, f"{mod} exceeded 500L modular ceiling ({lines}L)"


def test_node_vm_v9_settings_pulse_drift() -> None:
    script = f"""
const vm = require("vm"), fs = require("fs");
{_DOM_MOCK_JS}
const {{ document }} = createMockDom();
document.body.innerHTML = '<div id="v9NoticeWrap" class="hidden"><div id="v9CatalogAlertHost"></div></div><dialog id="v9ProfileDrawer"><div id="v9SettingsTablist"></div><div id="v9SettingsPanelAppearance"></div><div id="v9SettingsPanelBudget"><form id="v9SettingsBudgetForm"></form><div id="v9SettingsPulseDriftMount" hidden></div></div></dialog>';
const v9 = {{ state: {{ demoMode: false }} }};
const ctxObj = {{ window: null, document, setTimeout, clearTimeout, AgyV9: v9, V9: v9, CustomEvent: class CustomEvent {{ constructor(t, o) {{ this.type = t; this.detail = o?.detail; }} }}, localStorage: {{ getItem: () => null, setItem() {{}}, removeItem() {{}} }}, matchMedia: () => ({{ matches: false }}), dispatchEvent: () => true }};
ctxObj.window = ctxObj; vm.createContext(ctxObj);
vm.runInContext(fs.readFileSync({json.dumps(str(V9_SETTINGS_JS))}, "utf8"), ctxObj);
vm.runInContext(fs.readFileSync({json.dumps(str(V9_BANNER_JS))}, "utf8"), ctxObj);
const driftDoc = {{ pricing_drift_detected: true, gemini_key_configured: true, current_version: "v5.3.1", latest_version: "v5.3.2", drifted_models: [{{ model: "carbon", local: {{ input_per_1m_usd: 4.0, output_per_1m_usd: 20.0, cached_input_per_1m_usd: 0.2 }}, pulse: {{ input_per_1m_usd: 6.0, output_per_1m_usd: 25.0, cached_input_per_1m_usd: 0.3 }} }}] }};
ctxObj.V9.Settings.renderPulsePricingDrift(driftDoc);
const mount = document.getElementById("v9SettingsPulseDriftMount"), host = document.getElementById("v9CatalogAlertHost");
const shownHidden = mount.hidden, shownText = mount.textContent;
ctxObj.V9.Settings.renderPulsePricingDrift({{ pricing_drift_detected: false, drifted_models: [] }});
const clearedHidden = mount.hidden, clearedText = mount.textContent;
v9.state.demoMode = true; v9.state.bootDoc = {{ pulse_pricing: driftDoc }};
ctxObj.V9.CatalogBanner.render({{}}); ctxObj.V9.CatalogBanner.syncPulsePricing(driftDoc); ctxObj.V9.Settings.renderPulsePricingDrift();
console.log(JSON.stringify({{ shownHidden, shownText, clearedHidden, clearedText, demoMountHidden: mount.hidden, demoBannerHtml: host.innerHTML }}));
"""
    res = _run_node_vm(script)
    assert res["shownHidden"] is False and "Pricing Drift Detected" in res["shownText"] and "OAW Pulse Catalog Sync" in res["shownText"]
    assert "v5.3.1 -> latest v5.3.2" in res["shownText"] and "vv" not in res["shownText"].lower()
    assert "local $4.00/$20.00 vs Pulse $6.00/$25.00" in res["shownText"]
    assert res["clearedHidden"] is True and res["clearedText"] == ""
    assert res["demoMountHidden"] is True and "data-pulse-drift" not in res["demoBannerHtml"] and "Pricing Drift" not in res["demoBannerHtml"]


def test_node_vm_v9_issue_tracker_oaw_pulse() -> None:
    script = f"""
const vm = require("vm"), fs = require("fs");
{_DOM_MOCK_JS}
const {{ document }} = createMockDom();
document.body.innerHTML = '<section id="v9DrawerPanelNewsfeed"><div id="v9OawPulseMount" hidden><oaw-pulse-feed id="v9DrawerOawPulse" project="agy-nexus-mcp" variant="drawer" theme="auto" show-filters></oaw-pulse-feed></div><div id="v9DrawerNewsfeedSlot"></div></section>';
let observerCb = null;
const v9 = {{ state: {{ demoMode: false, theme: "white" }} }};
const ctxObj = {{
  window: null, document, setTimeout: () => 1, clearTimeout() {{}}, URL, V9: v9, AgyV9: v9,
  MutationObserver: class MutationObserver {{ constructor(cb) {{ observerCb = cb; }} observe() {{}} }},
  CustomEvent: class CustomEvent {{ constructor(t, o) {{ this.type = t; this.detail = o?.detail; }} }},
  addEventListener: () => {{}}, removeEventListener: () => {{}}, dispatchEvent: () => true,
  fetch: async () => ({{ ok: false, status: 404, json: async () => ({{}}) }}),
}};
ctxObj.window = ctxObj; vm.createContext(ctxObj);
vm.runInContext(fs.readFileSync({json.dumps(str(V9_TRACKER_JS))}, "utf8"), ctxObj);
const pulseEl = document.getElementById("v9DrawerOawPulse"), mount = document.getElementById("v9OawPulseMount"), panel = document.getElementById("v9DrawerPanelNewsfeed");
const themes = {{}};
for (const dt of ["white", "paper", "dark-paper", "dark", "hc-light", "hc-dark"]) {{
  document.documentElement.setAttribute("data-theme", dt);
  if (observerCb) observerCb();
  themes[dt] = pulseEl.getAttribute("theme");
}}
pulseEl.dispatchEvent({{ type: "pulse:loaded" }});
const afterLoad = {{ hasLive: panel.classList.contains("has-live-oaw-pulse"), mountHidden: mount.hidden }};
ctxObj.V9.IssueTracker.reset(); ctxObj.V9.IssueTracker.init();
pulseEl.dispatchEvent({{ type: "pulse:offline" }});
const afterOffline = {{ hasLive: panel.classList.contains("has-live-oaw-pulse"), mountHidden: mount.hidden }};
console.log(JSON.stringify({{ themes, afterLoad, afterOffline }}));
"""
    res = _run_node_vm(script)
    assert res["themes"] == {"white": "white", "paper": "paper", "dark-paper": "dark-paper", "dark": "dark", "hc-light": "white", "hc-dark": "dark"}
    assert res["afterLoad"] == {"hasLive": True, "mountHidden": False} and res["afterOffline"] == {"hasLive": False, "mountHidden": True}


def test_node_vm_site_shell_pulse_theme_and_offline() -> None:
    script = f"""
const vm = require("vm"), fs = require("fs");
{_DOM_MOCK_JS}
const {{ document }} = createMockDom();
document.head.innerHTML = '<meta name="color-scheme" content="light"><meta name="theme-color" content="#FFFFFF">';
document.body.innerHTML = '<div class="site-container site-container--pulse"><section id="community-pulse"><oaw-pulse-feed id="siteOawPulse" project="agy-nexus-mcp" variant="grid" theme="auto" show-filters></oaw-pulse-feed></section></div>';
const store = new Map();
const ctxObj = {{
  window: null, document, setTimeout: () => 1, clearTimeout() {{}}, URLSearchParams, Object,
  CustomEvent: class CustomEvent {{ constructor(t, o) {{ this.type = t; this.detail = o?.detail; }} }},
  localStorage: {{ getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)) }},
  location: {{ search: "" }}, matchMedia: () => ({{ matches: false, addEventListener() {{}} }}),
  addEventListener: () => {{}}, dispatchEvent: () => true,
}};
ctxObj.window = ctxObj; vm.createContext(ctxObj);
vm.runInContext(fs.readFileSync({json.dumps(str(SITE_JS))}, "utf8"), ctxObj);
const pulseEl = document.getElementById("siteOawPulse"), container = document.querySelector(".site-container--pulse"), section = document.getElementById("community-pulse");
const syncedThemes = {{}};
for (const th of ["white", "paper", "dark-paper", "dark"]) {{ ctxObj.AgySiteShell.setTheme(th); syncedThemes[th] = pulseEl.getAttribute("theme"); }}
pulseEl.dispatchEvent({{ type: "pulse:offline" }});
console.log(JSON.stringify({{ syncedThemes, containerCollapsed: container.classList.contains("is-pulse-collapsed"), sectionCollapsed: section.classList.contains("is-pulse-collapsed"), pulseHidden: pulseEl.hidden }}));
"""
    res = _run_node_vm(script)
    assert res["syncedThemes"] == {"white": "white", "paper": "paper", "dark-paper": "dark-paper", "dark": "dark"}
    assert res["containerCollapsed"] is True and res["sectionCollapsed"] is True and res["pulseHidden"] is True
