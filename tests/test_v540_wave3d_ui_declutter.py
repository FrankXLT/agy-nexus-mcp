#!/usr/bin/env python3
"""tests/test_v540_wave3d_ui_declutter.py — v5.4.0 Wave 3D UI Declutter & Handoff Reader Regression Suite."""
from __future__ import annotations

import asyncio, json, re, subprocess, sys
from pathlib import Path
from typing import Any
import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR, WEB_DIR, V9_DIR = REPO_ROOT / "src", REPO_ROOT / "web", REPO_ROOT / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import config as cfg, handoff_queue, handoff_queue_store, handoff_reader, passkey_auth, relay_web_api, web_routes  # noqa: E402

VM_SCRIPTS = (
    "v9_ui_shared.js", "v9_state.js", "v9_workspaces_state.js", "v9_demo_docs.js", "v9_demo_quota.js", "v9_demo_recent.js",
    "v9_demo_git.js", "v9_demo_adapter.js", "v9_projects_modal.js", "v9_pool_popover.js", "v9_cockpit_nav.js", "v9_table_sort.js",
    "v9_spark_bars.js", "v9_caliper_bars.js", "v9_pacer_math.js", "v9_burndown.js", "v9_quota_cards.js", "v9_live_quota.js",
    "v9_project_view.js", "v9_relay_drawer.js", "v9_workspace_notes.js", "v9_handoff_drawer.js", "v9_handoffs_view.js",
    "v9_git_data.js", "v9_git_graph.js", "v9_git_inspector.js", "v9_git_rail.js", "v9_git_view.js",
)

_WAVE3D_NODE_HARNESS = r"""
const fs = require("fs"), vm = require("vm");
const elems = {}, docEv = {}, winEv = {}, store = {}, clipWrites = [];
const splitSel = (s) => String(s || "").split(",").map((x) => x.trim()).filter(Boolean);
function matchPart(n, part) {
  if (!n || !part || n.nodeType !== 1) return false;
  const tokens = part.match(/(?:^[a-z0-9_-]+|\.[a-z0-9_-]+|#[a-z0-9_-]+|\[[^\]]+\])/gi);
  if (!tokens || tokens.join("") !== part) return false;
  return tokens.every((tok) => {
    if (tok.startsWith("#")) return n.id === tok.slice(1);
    if (tok.startsWith(".")) return n.classList.contains(tok.slice(1));
    if (tok.startsWith("[")) {
      const m = /^\[([^\]=]+)(?:="([^"]*)")?\]$/i.exec(tok);
      return m ? (m[2] !== undefined ? n.getAttribute(m[1]) === m[2] : (m[1] === "open" ? Boolean(n.open || n.getAttribute("open") !== null) : (m[1] === "hidden" ? Boolean(n.hidden || n.getAttribute("hidden") !== null) : (m[1] === "inert" ? Boolean(n.inert || n.getAttribute("inert") !== null) : n.getAttribute(m[1]) !== null)))) : false;
    }
    return n.tagName === tok.toUpperCase();
  });
}
const matchesSel = (n, s) => splitSel(s).some((p) => {
  const parts = p.split(/\s+/).filter(Boolean);
  if (!parts.length || !matchPart(n, parts[parts.length - 1])) return false;
  let cur = n.parentElement;
  for (let i = parts.length - 2; i >= 0; i -= 1) { while (cur && !matchPart(cur, parts[i])) cur = cur.parentElement; if (!cur) return false; cur = cur.parentElement; }
  return true;
});
function walk(root, out = []) { for (const c of (root && root.children) || []) { out.push(c); walk(c, out); } return out; }
function mkEl(tag = "div", id = "") {
  const cls = new Set(), attrs = {}, ev = {};
  const styleObj = { gap: "", setProperty(k, v) { styleObj[k] = String(v); }, getPropertyValue(k) { return styleObj[k] || ""; } };
  const node = {
    nodeType: 1, tagName: String(tag).toUpperCase(), parentElement: null, children: [], _ev: ev,
    get id() { return attrs.id || ""; }, set id(v) { const s = String(v || ""); if (s) { attrs.id = s; elems[s] = node; } else delete attrs.id; },
    get parentNode() { return this.parentElement; },
    get isConnected() { let c = this; while (c) { if (c === body || c === docEl) return true; c = c.parentElement; } return false; },
    style: styleObj, dataset: {}, value: "", checked: false, open: false, hidden: false, inert: false, disabled: false, selected: false, clientWidth: 480, _text: "", _html: "",
    get firstChild() { return this.children[0] || null; },
    get className() { return Array.from(cls).join(" "); }, set className(v) { cls.clear(); String(v || "").split(/\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    get innerHTML() { return this._html || ""; }, set innerHTML(v) { this._html = String(v ?? ""); this.children = []; },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); }, set textContent(v) { this._text = String(v ?? ""); this.children = []; },
    classList: { add: (...a) => a.forEach((c) => cls.add(c)), remove: (...a) => a.forEach((c) => cls.delete(c)), contains: (c) => cls.has(c), toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))) },
    setAttribute(k, v) { const s = String(v); attrs[k] = s; if (k === "id") { node.id = s; elems[s] = node; } if (k === "class") node.className = s; if (k === "open") node.open = true; if (k === "hidden") node.hidden = true; if (k === "inert") node.inert = true; if (k === "disabled") node.disabled = true; if (k === "value") node.value = s; },
    getAttribute(k) { return k === "id" ? (node.id || null) : (k === "class" ? (node.className || null) : (k in attrs ? attrs[k] : null)); },
    hasAttribute(k) { return k === "open" ? Boolean(node.open || "open" in attrs) : (k === "hidden" ? Boolean(node.hidden || "hidden" in attrs) : (k === "inert" ? Boolean(node.inert || "inert" in attrs) : k in attrs)); },
    removeAttribute(k) { delete attrs[k]; if (k === "open") node.open = false; if (k === "hidden") node.hidden = false; if (k === "inert") node.inert = false; if (k === "disabled") node.disabled = false; },
    appendChild(c) { if (!c) return c; if (c.nodeType === 11) { const kids = c.children.slice(); c.children = []; kids.forEach((k) => node.appendChild(k)); return c; } if (typeof c === "string") c = { nodeType: 3, textContent: c, children: [] }; c.parentElement = node; node.children.push(c); return c; },
    append(...items) { items.forEach((c) => node.appendChild(c)); },
    removeChild(c) { node.children = node.children.filter((x) => x !== c); if (c) c.parentElement = null; return c; },
    remove() { if (node.parentElement) node.parentElement.removeChild(node); if (node.id && elems[node.id] === node) delete elems[node.id]; },
    replaceChildren(...a) { node.children.forEach((c) => { if (c) c.parentElement = null; }); node.children = []; node._text = ""; a.forEach((c) => node.appendChild(c)); },
    addEventListener(t, fn) { (ev[t] = ev[t] || []).push(fn); }, removeEventListener(t, fn) { ev[t] = (ev[t] || []).filter((f) => f !== fn); },
    dispatchEvent(e) { let stop = false, cur = node; const o = Object.assign({ target: node, bubbles: true, preventDefault() {}, stopPropagation() { stop = true; } }, e || {}); while (cur && !stop) { o.currentTarget = cur; ((cur._ev && cur._ev[o.type]) || []).forEach((f) => f(o)); cur = o.bubbles === false ? null : cur.parentElement; } },
    click() { node.dispatchEvent({ type: "click", target: node }); }, focus() { document.activeElement = node; }, blur() { if (document.activeElement === node) document.activeElement = body; }, scrollIntoView() {},
    closest(s) { let cur = node; while (cur) { if (matchesSel(cur, s)) return cur; cur = cur.parentElement; } return null; },
    contains(o) { let cur = o; while (cur) { if (cur === node) return true; cur = cur.parentElement; } return false; },
    querySelectorAll(s) { return walk(node).filter((c) => matchesSel(c, s)); }, querySelector(s) { return node.querySelectorAll(s)[0] || null; },
  };
  if (id) { attrs.id = id; elems[id] = node; }
  return node;
}
const body = mkEl("body", "v9Body"), docEl = mkEl("html", "");
const document = {
  documentElement: docEl, body, readyState: "complete", activeElement: body,
  getElementById: (id) => elems[id] || null, createElement: (t) => mkEl(t, ""), createElementNS: (_ns, t) => mkEl(t, ""),
  createDocumentFragment: () => ({ nodeType: 11, children: [], appendChild(c) { if (c) this.children.push(c); return c; } }),
  createTextNode: (t) => ({ nodeType: 3, textContent: String(t ?? ""), children: [] }),
  querySelectorAll: (s) => walk(body).filter((c) => matchesSel(c, s)), querySelector: (s) => document.querySelectorAll(s)[0] || null,
  addEventListener(t, fn) { (docEv[t] = docEv[t] || []).push(fn); }, removeEventListener(t, fn) { docEv[t] = (docEv[t] || []).filter((f) => f !== fn); },
  dispatchEvent(e) { const o = Object.assign({ target: document.activeElement || body, preventDefault() {}, stopPropagation() {} }, e || {}); (docEv[o.type] || []).forEach((f) => f(o)); },
};
const ctx = {
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URL, URLSearchParams, WeakSet, WeakMap, Promise, Error, encodeURIComponent,
  HTMLDialogElement: { prototype: {} }, Event: function(t, o) { return Object.assign({ type: t, bubbles: Boolean(o && o.bubbles) }, o || {}); },
  CustomEvent: function(t, o) { return { type: t, detail: o && o.detail }; }, getComputedStyle: () => ({ getPropertyValue: () => "" }),
  matchMedia: (q) => ({ matches: /819px/.test(String(q)) ? ctx.innerWidth < 820 : false }),
  localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); }, removeItem: (k) => { delete store[k]; } },
  sessionStorage: { getItem: () => null, setItem() {}, removeItem() {} },
  navigator: { clipboard: { writeText: async (t) => { clipWrites.push(String(t)); return true; } } },
  innerWidth: 1440, innerHeight: 900, location: { search: "?demo=1", hash: "#analytics", pathname: "/web/", hostname: "localhost", origin: "http://localhost" },
  history: { replaceState() {} }, document, addEventListener(t, fn) { (winEv[t] = winEv[t] || []).push(fn); },
  removeEventListener(t, fn) { winEv[t] = (winEv[t] || []).filter((f) => f !== fn); }, dispatchEvent(e) { (winEv[e.type] || []).forEach((f) => f(e)); },
  setTimeout, clearTimeout, requestAnimationFrame: (fn) => fn(), cancelAnimationFrame() {},
};
ctx.window = ctx.globalThis = ctx;
const seed = (tag, id, parent, cls) => { const n = mkEl(tag, id); if (cls) n.className = cls; (parent || body).appendChild(n); return n; };
seed("div", "v9RelaysHost"); seed("div", "v9HandoffsHost"); seed("div", "v9GitHost"); seed("div", "v9GitInspHost"); seed("div", "v9KpiGrid");
const spb = seed("div", "v9ScopedPacerBar", body, "v9-scoped-pacer-bar v9-card hidden");
seed("div", "v9ScopedPacerHost", spb); seed("button", "v9ScopedPacerToggleBtn", spb); seed("section", "v9LiveQuotaCard", body, "v9-card");
"""


def _run_wave3d_vm(tmp_path: Path, name: str, body: str) -> dict[str, Any]:
    load_paths = [str(WEB_DIR / "demo_snapshot.js"), *[str(V9_DIR / f) for f in VM_SCRIPTS]]
    probe_js = (
        _WAVE3D_NODE_HARNESS
        + f"\n{json.dumps(load_paths)}.forEach((p) => vm.runInNewContext(fs.readFileSync(p, 'utf8'), ctx));\n"
        + "const V9 = ctx.AgyV9;\n"
        + "(async () => {\n" + body + "\n})().catch((e) => { console.error(e && e.stack ? e.stack : e); process.exit(1); });\n"
    )
    probe = tmp_path / (name if name.endswith(".cjs") else f"{name}.cjs")
    probe.write_text(probe_js, encoding="utf-8")
    proc = subprocess.run(["node", str(probe)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _asgi_call(
    path: str, method: str = "GET", raw_qs: str = "",
    headers: list[tuple[bytes, bytes]] | None = None, client_ip: str = "127.0.0.1",
) -> tuple[bool, int, dict[str, str], Any]:
    sent: list[dict[str, Any]] = []
    done = False

    async def _receive() -> dict[str, Any]:
        nonlocal done
        if not done:
            done = True
            return {"type": "http.request", "body": b"", "more_body": False}
        return {"type": "http.disconnect"}

    async def _send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    scope = {"type": "http", "method": method, "path": path, "headers": headers or [], "client": (client_ip, 50540)}
    handled = asyncio.run(web_routes.handle_web_request(scope, _receive, _send, WEB_DIR, path, method, headers or [], raw_qs=raw_qs))
    start = next((m for m in sent if m.get("type") == "http.response.start"), {})
    hdr_map = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in start.get("headers", [])}
    raw_out = b"".join(m.get("body", b"") for m in sent if m.get("type") == "http.response.body")
    return handled, int(start.get("status", 0)), hdr_map, (json.loads(raw_out.decode("utf-8")) if raw_out else {})


def test_wave3d_handoff_detail_api_security_and_parsing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify handoff detail API auth/method/ID/symlink security, path stripping, nxl_ scrubbing, and section parsing."""
    data_dir, bg_dir, cfg_dir, ws_dir = tmp_path / "antigravity", tmp_path / "antigravity" / "bg", tmp_path / "cfg", tmp_path / "ws"
    for d in (data_dir / "brain", bg_dir / "staged_handoffs", cfg_dir / "projects", ws_dir / "projects"):
        d.mkdir(parents=True, exist_ok=True)
    for env_k in ("AGY_RECOVERY_PASSWORD", "AGY_RECOVERY_PASSWORD_HASH", "AGY_RECOVERY_ALLOWED_IPS", "AGY_TRUSTED_PROXIES", "PATH_SECRET"):
        monkeypatch.delenv(env_k, raising=False)
    for mod in (cfg, handoff_queue, handoff_queue_store, handoff_reader, passkey_auth, web_routes, relay_web_api):
        for k, v in (
            ("AGY_DATA_DIR", data_dir), ("AGY_BRAIN_DIR", data_dir / "brain"), ("AGY_BG_DIR", bg_dir),
            ("AGY_CONFIG_DIR", cfg_dir), ("AGY_WORKSPACE_DIR", ws_dir), ("AGY_PROJECTS_DIR", ws_dir / "projects"),
            ("AGY_DB_FILE", data_dir / "missing.db"), ("STATE_FILE", bg_dir / "session_state.json"),
        ):
            if hasattr(mod, k):
                monkeypatch.setattr(mod, k, v)
    monkeypatch.setattr(cfg, "PATH_SECRET", "")
    monkeypatch.setattr(cfg, "PASS_HASH", "")

    staged_dir = bg_dir / "staged_handoffs"
    md_path = staged_dir / "agy-nexus-mcp-99__wave3d.md"
    md_path.write_text(
        "---\nhandoff_id: agy-nexus-mcp-99\n---\n<!-- BEGIN_USER_HANDOFF_BODY -->\n"
        "## User Goal & Why\n\nShip Wave 3D safely without `/home/alice/secret/repo` or token `nxl_fakeSecretTokenValue1234567890`.\n\n"
        "## What the User Sees, Taps & Expects\n\nClean drawer reader replacing `file:///home/alice/ws/file.py` and `/Users/bob/notes.md`.\n"
        "<!-- END_USER_HANDOFF_BODY -->\n",
        encoding="utf-8",
    )
    outside_md = tmp_path / "outside_secret.md"
    outside_md.write_text("# Outside\nTOP_SECRET_OUTSIDE_DATA\n", encoding="utf-8")
    sym_md = staged_dir / "agy-nexus-mcp-88__sym.md"
    sym_md.symlink_to(outside_md)
    (staged_dir / "index.json").write_text(json.dumps({"tickets": [
        {
            "handoff_id": "agy-nexus-mcp-99", "title": "Wave 3D Security Check", "status": "STAGED",
            "project_id": "proj-1", "project_name": "Agy Nexus", "repo_slug": "agy-nexus-mcp",
            "execution_mode": "fast", "handoff_mode": "feature_update", "effort": "medium",
            "workflow_ids": ["WF-02", "WF-03"], "workspace_path": "/home/alice/agentic_workspace/projects/agy-nexus-mcp",
            "claimed_by_conversation_id": "sid-12345678", "handoff_file": str(md_path), "wave_label": "Wave 3D",
        },
        {
            "handoff_id": "agy-nexus-mcp-88", "title": "Symlink Escape", "status": "STAGED",
            "project_id": "proj-1", "project_name": "Agy Nexus", "repo_slug": "agy-nexus-mcp", "handoff_file": str(sym_md),
        },
    ]}), encoding="utf-8")

    st_bad, d_bad = handoff_reader.get_handoff_detail("../escape", bg_dir=bg_dir)
    assert st_bad == 400 and d_bad["status"] == "INVALID_HANDOFF_ID"
    st_miss, d_miss = handoff_reader.get_handoff_detail("agy-nexus-mcp-404", bg_dir=bg_dir)
    assert st_miss == 404 and d_miss["status"] == "NOT_FOUND"
    st_sym, d_sym = handoff_reader.get_handoff_detail("agy-nexus-mcp-88", bg_dir=bg_dir)
    assert st_sym == 200 and d_sym["detail"]["has_docs"] is False and "TOP_SECRET_OUTSIDE_DATA" not in json.dumps(d_sym)

    handled, st_lock, _, body_lock = _asgi_call("/web/api/handoffs/detail", raw_qs="handoff_id=agy-nexus-mcp-99")
    assert handled and st_lock == 401 and body_lock["locked"] is True and body_lock["status"] == "LOCKED"
    assert all(s not in json.dumps(body_lock) for s in ("agy-nexus-mcp-99", "Wave 3D Security Check", "User Goal", "nxl_"))

    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", "wave3d-canary-pass")
    monkeypatch.setenv("AGY_RECOVERY_ALLOWED_IPS", "127.0.0.1/32")
    _, st_unapp, _, body_unapp = _asgi_call(
        "/web/api/handoffs/detail", raw_qs="handoff_id=agy-nexus-mcp-99",
        headers=[(b"x-nexus-passphrase", b"wave3d-canary-pass")], client_ip="203.0.113.10",
    )
    assert st_unapp == 403 and body_unapp["code"] == "RECOVERY_IP_NOT_ALLOWED"

    pk_sess = passkey_auth.issue_web_session(bg_dir)
    pk_hdr = [(b"cookie", f"{passkey_auth.SESSION_COOKIE_NAME}={pk_sess['cookie_value']}".encode("utf-8"))]
    assert _asgi_call("/web/api/handoffs/detail", method="POST", raw_qs="handoff_id=agy-nexus-mcp-99", headers=pk_hdr)[1] == 405
    assert _asgi_call("/web/api/handoffs/detail", raw_qs="handoff_id=../bad", headers=pk_hdr)[1] == 400
    assert _asgi_call("/web/api/handoffs/detail", raw_qs="handoff_id=agy-nexus-mcp-404", headers=pk_hdr)[1] == 404

    rec_sess = passkey_auth.issue_web_session(bg_dir, credential_id="recovery_password")
    rec_hdr = [(b"cookie", f"{passkey_auth.SESSION_COOKIE_NAME}={rec_sess['cookie_value']}".encode("utf-8"))]
    for auth_hdr in (pk_hdr, rec_hdr):
        _, st_ok, _, body_ok = _asgi_call("/web/api/handoffs/detail", raw_qs="handoff_id=agy-nexus-mcp-99", headers=auth_hdr)
        assert st_ok == 200 and body_ok["ok"] is True and body_ok["locked"] is False
        det = body_ok["detail"]
        assert det["has_docs"] is True and det["workflow_ids"] == ["WF-02", "WF-03"]
        assert all(k in det["launch_card"] for k in ("model", "effort", "execution_mode", "pool"))
        assert "Ship Wave 3D safely" in det["user_goal_and_why"] and "Clean drawer reader" in det["what_user_sees"]
        assert "User Goal & Why" in det["brief_markdown"] and "Run handoff agy-nexus-mcp-99" in det["run_prompt"]
        assert all(k not in body_ok["ticket"] for k in ("workspace_path", "claimed_workspace_path", "handoff_file", "workspace"))
        no_path_json = json.dumps(body_ok)
        assert "/home/" not in no_path_json and "/Users/" not in no_path_json
        assert "nxl_fakeSecretTokenValue" not in no_path_json


def test_wave3d_color_only_pacer_legends_home_and_scoped(tmp_path: Path) -> None:
    """Verify All Projects footer and Scoped pacer bar show color-only 3-pool keys without $, %, Cap Reached, or reset text."""
    body = r"""
V9.state.demoMode = false; V9.state.sessionUnlocked = true;
const fut5h = new Date(Date.now() + 2 * 3600000).toISOString(), fut7d = new Date(Date.now() + 3 * 86400000).toISOString();
const base = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0);
const mkBundle = (scoped) => Object.assign({}, base, {
  quota_and_pools: {
    active_tier_profile: "ultra-20x", live_quota: { state: "LIVE", ls_alive: true, is_fresh: true },
    pools: {
      google: { bucket_5h: { remaining_pct: 84, has_active_reset: true, reset_time: fut5h }, bucket_weekly: { remaining_pct: 77, has_active_reset: true, reset_time: fut7d } },
      claude: { bucket_5h: { remaining_pct: 91, has_active_reset: true, reset_time: fut5h }, bucket_weekly: { remaining_pct: 88, has_active_reset: true, reset_time: fut7d } },
    },
  },
  gemini_api_budget: { configured: true, state: "CAP REACHED", spend_cap_reached: true, spend_cap_latch: { is_capped: true, reset_time: fut5h }, windows: { "5h": { limit_usd: 10, spent_usd: 10, headroom_usd: 0 } } },
  project_scope: scoped ? { project_id: "alpha", project_name: "Alpha" } : null,
});
const snapHtml = (el) => { const h = el?.innerHTML || ""; return { html: h, text: h.replace(/<[^>]+>/g, " "), dots: (h.match(/class="v9-pool-dot\b/g) || []).length }; };
const snapFooter = () => {
  const el = document.getElementById("v9LiveQuotaFooter");
  if (el) return snapHtml(el);
  const m = /<div id="v9LiveQuotaFooter"[^>]*>([\s\S]*?)<\/div>/.exec(document.getElementById("v9LiveQuotaCard")?.innerHTML || "");
  const h = m ? m[1] : "";
  return { html: h, text: h.replace(/<[^>]+>/g, " "), dots: (h.match(/class="v9-pool-dot\b/g) || []).length };
};
V9.LiveQuota.render(mkBundle(false));
const homeSnap = snapFooter();

V9.LiveQuota.render(mkBundle(true));
const bar = document.getElementById("v9ScopedPacerBar"), spHost = document.getElementById("v9ScopedPacerHost"), btn = document.getElementById("v9ScopedPacerToggleBtn"), card = document.getElementById("v9LiveQuotaCard");
const beforeToggle = { btnText: btn.textContent, cardHidden: card.classList.contains("hidden"), sp: snapHtml(spHost), barApiChip: bar.innerHTML.includes("v9-pacer-api-chip") };
btn.click();
const afterToggle = { btnText: btn.textContent, cardHidden: card.classList.contains("hidden"), expanded: btn.getAttribute("aria-expanded"), foot: snapFooter(), cardApiChip: card.innerHTML.includes("v9-pacer-api-chip") };
console.log(JSON.stringify({ homeSnap, beforeToggle, afterToggle }));
"""
    out = _run_wave3d_vm(tmp_path, "wave3d_pacer_probe.cjs", body)
    for snap in (out["homeSnap"], out["beforeToggle"]["sp"], out["afterToggle"]["foot"]):
        assert snap["dots"] == 3
        assert all(lbl in snap["text"] for lbl in ("Gemini Pool", "Partner Pool", "Metered API"))
        assert all(bad not in snap["text"] for bad in ("$", "Cap Reached", "reset in"))
        assert "v9-pacer-api-chip" not in snap["html"]
    for foot_snap in (out["homeSnap"], out["afterToggle"]["foot"]):
        assert "77%" in foot_snap["text"] and "88%" in foot_snap["text"] and "0% \u00b7 Cap" in foot_snap["text"]
    assert "%" not in out["beforeToggle"]["sp"]["text"]
    bt, at = out["beforeToggle"], out["afterToggle"]
    assert bt["btnText"] == "5h & 7d Pacers" and bt["cardHidden"] is True and bt["barApiChip"] is False
    assert at["btnText"] == "Hide Pacers" and at["cardHidden"] is False and at["expanded"] == "true" and at["cardApiChip"] is False


def test_wave3d_handoffs_inbox_drawer_demo_and_navigation(tmp_path: Path) -> None:
    """Verify Handoffs 2-line rows, History toggle, responsive Reader drawer, live XSS-safe detail, nav, actions, Demo, and reset."""
    body = r"""
V9.state.demoMode = false; V9.state.sessionUnlocked = true; V9.state.soloProject = "";
const host = document.getElementById("v9HandoffsHost");
const tickets = [
  { handoff_id: "alpha-01", title: "First Active Ticket", status: "STAGED", project_id: "alpha", project_name: "Alpha", relative_age: "5m ago", workflow_ids: ["WF-01"] },
  { handoff_id: "alpha-02", title: "Second In Work Ticket", status: "IN_WORK", project_id: "alpha", project_name: "Alpha", relative_age: "12m ago", workflow_ids: ["WF-02"] },
  { handoff_id: "alpha-03", title: "Completed Archive Ticket", status: "COMPLETED", project_id: "alpha", project_name: "Alpha", relative_age: "2d ago" },
];
V9.state.notesData = { ok: true, locked: false, counts: { staged_count: 1, in_work_count: 1 }, handoff_tickets: tickets };
V9.apiFetch = async (url) => ({
  ok: true,
  detail: {
    handoff_id: url.includes("alpha-02") ? "alpha-02" : "alpha-01",
    title: url.includes("alpha-02") ? "Second In Work Ticket" : "First Active Ticket",
    status: url.includes("alpha-02") ? "IN_WORK" : "STAGED",
    project_id: "alpha", project_name: "Alpha", conversation_id: "cid-88776655",
    launch_card: { model: "Gemini 4 Hydrogen", effort: "medium", execution_mode: "fast", handoff_mode: "feature_update", pool: "Gemini IDE Pool", session_mode: "New IDE Chat" },
    user_goal_and_why: "Keep UI clean <script>alert(1)</script> and **safe**.",
    what_user_sees: "- Inert tag <script>alert(2)</script> rendered as text.",
    brief_markdown: "## User Goal & Why\n\nSafe brief body.", run_prompt: "Run handoff alpha-01 safe prompt", workflow_ids: ["WF-02", "WF-05"],
  },
});
ctx.innerWidth = 1200;
V9.HandoffsView.render(host);
const rows0 = host.querySelectorAll(".v9-ho-row");
const row0Check = {
  count: rows0.length, hasDot: Boolean(rows0[0]?.querySelector(".v9-ho-status-dot")),
  title: rows0[0]?.querySelector(".v9-ws-notes-summary")?.textContent || "", age: rows0[0]?.querySelector(".v9-ws-notes-age")?.textContent || "",
  badges: rows0.map((r) => r.querySelectorAll(".v9-ws-notes-badge").length), tags: rows0.map((r) => r.querySelector(".v9-ho-status-tag")?.textContent || ""),
  meta: rows0[0]?.querySelector(".v9-ws-notes-route")?.textContent || "", innerBtns: rows0[0]?.querySelectorAll("button").length || 0,
  hasWfText: (rows0[0]?.textContent || "").includes("WF-"),
};
const histChk = document.getElementById("v9HandoffsHistoryChk");
histChk.checked = true; histChk.dispatchEvent({ type: "change" });
const histTags = host.querySelectorAll(".v9-ho-row").map((r) => r.querySelector(".v9-ho-status-tag")?.textContent || "");

const rows = host.querySelectorAll(".v9-ho-row"), mainEl = host.querySelector(".v9-ws-relays-main");
rows[0].dispatchEvent({ type: "keydown", key: "Enter" });
await new Promise((r) => setTimeout(r, 0));
const drawer = document.getElementById("v9HandoffDrawer"), scrim = host.querySelector(".v9-ws-relay-scrim");
const deskDrawer = {
  open: V9.HandoffDrawer.isOpen(), ariaModal: drawer.getAttribute("aria-modal"), mainInert: Boolean(mainEl.inert || mainEl.hasAttribute("inert")),
  hasLaunch: Boolean(drawer.querySelector(".v9-ho-launch-card")?.textContent?.includes("Gemini 4 Hydrogen")),
  scriptTags: drawer.querySelectorAll("script").length, goalText: drawer.textContent.includes("<script>alert(1)</script>"),
  wfFooter: drawer.querySelectorAll(".v9-ho-wf-footer .v9-ws-notes-badge").map((n) => n.textContent),
};
ctx.innerWidth = 390; ctx.dispatchEvent(new ctx.Event("resize"));
const mobDrawer = { ariaModal: drawer.getAttribute("aria-modal"), mainInert: Boolean(mainEl.inert && mainEl.hasAttribute("inert")), scrimOpen: !scrim.hidden && scrim.classList.contains("is-open") };
ctx.innerWidth = 1200; ctx.dispatchEvent(new ctx.Event("resize"));

drawer.querySelector("[data-handoff-next]").click();
await new Promise((r) => setTimeout(r, 0));
const afterNext = { selected1: rows[1].classList.contains("is-selected") && rows[1].getAttribute("aria-current") === "true", title: drawer.querySelector("#v9HandoffDrawerTitle")?.textContent || "" };
drawer.querySelector("[data-handoff-prev]").click();
await new Promise((r) => setTimeout(r, 0));
const afterPrev = { selected0: rows[0].classList.contains("is-selected") && rows[0].getAttribute("aria-current") === "true" };

drawer.querySelector('[data-handoff-action="copy-prompt"]').click();
drawer.querySelector('[data-handoff-action="copy-brief"]').click();
let docsTarget = null;
V9.CockpitNav = { selectProjectScope: (p) => { V9.state.soloProject = p; }, selectView: (v) => { docsTarget = { view: v, sid: V9.state.selectedSession }; } };
drawer.querySelector('[data-handoff-action="open-docs"]').click();

document.dispatchEvent({ type: "keydown", key: "Escape" });
const afterEsc = { open: V9.HandoffDrawer.isOpen(), focusReturned: document.activeElement === rows[0] };
rows[0].click();
drawer.querySelector("[data-handoff-close]").click();
const afterCloseBtn = { open: V9.HandoffDrawer.isOpen(), focusReturned: document.activeElement === rows[0] };

V9.state.demoMode = true;
const demoDet = V9.DemoDocs.getDemoHandoffDetail(tickets[0]);
rows[0].click();
const demoOpen = V9.HandoffDrawer.isOpen() && (drawer.querySelector(".v9-ho-launch-card")?.textContent || "").includes("Gemini 4");
V9.HandoffsView.reset();
console.log(JSON.stringify({ row0Check, histTags, deskDrawer, mobDrawer, afterNext, afterPrev, clipWrites, docsTarget, afterEsc, afterCloseBtn, demoDetOk: Boolean(demoDet?.launch_card?.model && demoDet?.brief_markdown), demoOpen, closedAfterReset: !V9.HandoffDrawer.isOpen() }));
"""
    out = _run_wave3d_vm(tmp_path, "wave3d_handoffs_probe.cjs", body)
    rc = out["row0Check"]
    assert rc["count"] == 2 and rc["hasDot"] is True and rc["title"] == "First Active Ticket" and rc["age"] == "5m ago"
    assert rc["badges"] == [1, 1] and rc["tags"] == ["STAGED", "IN WORK"]
    assert "Alpha" in rc["meta"] and "alpha-01" in rc["meta"] and rc["innerBtns"] == 0 and rc["hasWfText"] is False
    assert out["histTags"] == ["STAGED", "IN WORK", "COMPLETED"]
    dd = out["deskDrawer"]
    assert dd["open"] is True and dd["ariaModal"] == "false" and dd["mainInert"] is False and dd["hasLaunch"] is True
    assert dd["scriptTags"] == 0 and dd["goalText"] is True and dd["wfFooter"] == ["WF-02", "WF-05"]
    assert out["mobDrawer"] == {"ariaModal": "true", "mainInert": True, "scrimOpen": True}
    assert out["afterNext"]["selected1"] is True and out["afterNext"]["title"] == "Second In Work Ticket"
    assert out["afterPrev"]["selected0"] is True
    assert "Run handoff alpha-01 safe prompt" in out["clipWrites"][0] and "Safe brief body." in out["clipWrites"][1]
    assert out["docsTarget"] == {"view": "docs", "sid": "cid-88776655"}
    assert out["afterEsc"] == {"open": False, "focusReturned": True}
    assert out["afterCloseBtn"] == {"open": False, "focusReturned": True}
    assert out["demoDetOk"] is True and out["demoOpen"] is True and out["closedAfterReset"] is True


def test_wave3d_relays_860px_toolbar_and_flat_references_css() -> None:
    """Verify 860px Relays single-row toolbar, flat reference chips, dark drawer scope, 0 !important, and <=500L across 16 modules."""
    notes_css = (V9_DIR / "v9_workspace_notes.css").read_text(encoding="utf-8")
    chrome_css = (V9_DIR / "v9_workbench_chrome.css").read_text(encoding="utf-8")

    m_cq = re.search(r"@container\s+relays-main\s*\(min-width:\s*540px\)\s*\{(.*?)\n\s*\}", notes_css, re.DOTALL)
    assert m_cq is not None, "Missing @container relays-main (min-width: 540px) block"
    cq_block = m_cq.group(1)
    assert re.search(r"\.v9-ws-notes-toolbar-controls\s*\{[^}]*flex-wrap:\s*nowrap", cq_block)
    assert re.search(r"\.va-tb-group\s*\{[^}]*flex-wrap:\s*nowrap", cq_block)

    assert re.search(r"\.v9-ws-notes-ref-main\s*:is\(\.v9-ws-notes-code-chip,\s*\.v9-ws-notes-badge:not\(\[data-tone=\"warn\"\]\)\)\s*\{[^}]*border:\s*0;\s*background:\s*transparent;\s*padding:\s*0;", notes_css)
    assert re.search(r"\.v9-ws-notes-ref-main\s+\.v9-ws-notes-badge\[data-tone=\"warn\"\]\s*\{[^}]*border:\s*0;\s*background:\s*transparent;\s*padding:\s*0;", notes_css)
    assert ".v9-ws-relay-drawer-hdr .v9-ws-notes-code-chip" in notes_css and ".v9-ws-relay-drawer-hdr .v9-ws-notes-code-chip" in chrome_css
    assert ".v9-ws-notes-ref-main" not in chrome_css

    wave3d_modules = (
        "src/agy_nexus/handoff_reader.py", "src/agy_nexus/relay_web_api.py", "src/agy_nexus/web_routes.py", "src/agy_nexus/selftest_runner.py",
        "web/v9/v9_app.js", "web/v9/v9_demo_docs.js", "web/v9/v9_git_inspector.js", "web/v9/v9_git_rail.js",
        "web/v9/v9_git_view.js", "web/v9/v9_handoff_drawer.js", "web/v9/v9_handoffs_view.js", "web/v9/v9_live_quota.js",
        "web/v9/v9_git.css", "web/v9/v9_git_rail.css", "web/v9/v9_workbench_chrome.css", "web/v9/v9_workspace_notes.css",
    )
    assert len(wave3d_modules) == 16
    for rel in wave3d_modules:
        text = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert "!important" not in text, f"{rel} contains !important"
        assert len(text.splitlines()) <= 500, f"{rel} exceeded 500 lines ({len(text.splitlines())}L)"


def test_wave3d_git_declutter_home_scoped_metrics_files_and_footer(tmp_path: Path) -> None:
    """Verify Git home single-row sorting/filtering, scoped header/timeline focus, collapsed Metrics, untracked deltas, and diff footer order."""
    body = r"""
V9.state.demoMode = false; V9.state.sessionUnlocked = true; V9.state.soloProject = "";
const gitHost = document.getElementById("v9GitHost");
let reposList = [
  { repo_id: "r-clean", project_id: "p-clean", project_name: "Zeta Clean", summary: { dirty_count: 0, active_sessions_count: 0, worktree_count: 1, active_branch: "main" } },
  { repo_id: "r-hot", project_id: "p-hot", project_name: "Alpha Hot", summary: { dirty_count: 4, active_sessions_count: 2, worktree_count: 3, active_branch: "develop" } },
];
V9.GitData.fetchRepos = async () => ({ ok: true, repos: reposList });
await V9.GitView.init(gitHost);
const homeRows = gitHost.querySelectorAll(".v9-git-repo-row");
const homeSnap = {
  ids: homeRows.map((r) => r.getAttribute("data-repo-id")), wtCounts: homeRows.map((r) => r.querySelectorAll(".v9-git-repo-wt").length),
  row0Dirty: homeRows[0].querySelector(".v9-git-pill.is-dirty")?.textContent || "", row0SessDot: homeRows[0].querySelectorAll(".v9-git-sess-dot").length,
  row1Clean: homeRows[1].querySelector(".v9-git-clean-lbl")?.textContent || "", inspectBtns: gitHost.querySelectorAll(".v9-git-inspect-btn").length,
  hasRawSha: /\b[0-9a-f]{7,40}\b/.test(gitHost.querySelector(".v9-git-repo-list")?.textContent || ""),
};
gitHost.querySelector('[data-git-home-filter="changes"]').click();
const filteredCount = gitHost.querySelectorAll(".v9-git-repo-row").length;
reposList = [reposList[0]];
await V9.GitView.init(gitHost);
const emptyChangesMsg = gitHost.querySelector(".v9-git-diff-empty")?.textContent || "";
gitHost.querySelector('[data-git-home-filter="all"]').click();

V9.state.soloProject = "p-hot";
const model = {
  repo_id: "r-hot", head_branch: "develop", rollover_seam_steps: 700,
  branches: [{ name: "develop", lane: 0, session_count: 1, commit_count: 2, steps: 120, tokens: 8500, sessions: [{ conversation_id: "sid-abc12345" }] }],
  uncommitted_nodes: [{ node_id: "wt_tip:wt1", worktree_id: "wt1", branch: "develop", is_working_tip: true, is_dirty: true, subject: "Working Tip", attribution: { conversation_id: "sid-abc12345", wave_label: "Wave 3D", effort: { steps: 120, tool_calls: 9, tokens: 8500, context_budget: { pct: 18 } } } }],
  commits: [{ sha: "11223344", short_sha: "11223344", branch: "develop", subject: "Earlier Commit", parents: [] }],
  status: { worktree_id: "wt1", counts: { total: 2, modified: 1, untracked: 1 }, staged: [], modified: [{ path: "src/mod.py", status: "modified", added: 9, deleted: 2 }], untracked: [{ path: "src/new_file.py", status: "untracked", added: 0, deleted: 0 }], conflicted: [] },
};
V9.GitData.fetchProjectCockpit = async () => model;
V9.GitData.fetchDiff = async ({ path }) => ({ ok: true, path, truncated: true, returned_lines: 40, total_lines: 120, next_offset_lines: 40, diff_text: "@@ -1,2 +1,2 @@\n-old line\n+new line\n" });
await V9.GitView.init(gitHost);
await new Promise((r) => setTimeout(r, 0));

const grid0 = document.getElementById("v9GitKpiGrid");
const scopedInit = {
  railHostCnt: gitHost.querySelectorAll(".v9-git-rail-host").length, mobHostCnt: gitHost.querySelectorAll(".v9-git-mobile-trigger-host").length,
  metricsToggleCnt: gitHost.querySelectorAll(".v9-git-metrics-toggle").length, metricsStripCnt: gitHost.querySelectorAll(".v9-git-metrics-strip").length,
  hasCopyId: Boolean(gitHost.querySelector("[data-git-copy-sid]")), hasDocs: Boolean(gitHost.querySelector("[data-git-open-docs]")),
  timelineTxt: gitHost.querySelector("[data-git-toggle-timeline]")?.textContent || "", plainTitle: gitHost.querySelector(".v9-git-insp-title")?.textContent || "",
  wavePills: gitHost.querySelectorAll(".v9-git-pill.is-wave").length, kpiOpen0: Boolean(grid0 && !grid0.hidden && !grid0.classList.contains("hidden")),
};
const railBtn = gitHost.querySelector(".v9-git-rail-header-btn");
railBtn.focus();
railBtn.click();
const drawerOpen = gitHost.querySelector(".v9-git-drawer")?.getAttribute("data-open") === "true";
document.dispatchEvent({ type: "keydown", key: "Escape" });
const afterEsc = { drawerOpen: gitHost.querySelector(".v9-git-drawer")?.getAttribute("data-open"), focusReturned: document.activeElement === gitHost.querySelector(".v9-git-rail-header-btn") };
const railBtn2 = gitHost.querySelector(".v9-git-rail-header-btn");
railBtn2.focus();
railBtn2.click();
gitHost.querySelector(".v9-git-drawer-close").click();
const afterCloseBtn = { drawerOpen: gitHost.querySelector(".v9-git-drawer")?.getAttribute("data-open"), focusReturned: document.activeElement === gitHost.querySelector(".v9-git-rail-header-btn") };

gitHost.querySelector('[data-file-path="src/new_file.py"]').click();
await new Promise((r) => setTimeout(r, 0));
const kpiPersisted = !document.getElementById("v9GitKpiGrid")?.hidden && !document.getElementById("v9GitKpiGrid")?.classList.contains("hidden");

const modBtn = gitHost.querySelector('[data-file-path="src/mod.py"]'), untrBtn = gitHost.querySelector('[data-file-path="src/new_file.py"]');
const reader = gitHost.querySelector(".v9-git-diff-reader"), bodyIdx = reader.children.indexOf(reader.querySelector(".v9-git-diff-body")), footIdx = reader.children.indexOf(reader.querySelector(".v9-git-diff-footer.is-truncated"));
console.log(JSON.stringify({
  homeSnap, filteredCount, emptyChangesMsg, scopedInit, drawerOpen, afterEsc, afterCloseBtn, kpiPersisted,
  modCode: modBtn.querySelector(".v9-git-status-letter")?.getAttribute("data-code"), modDelta: modBtn.querySelector(".v9-git-file-delta")?.textContent || "",
  untrCode: untrBtn.querySelector(".v9-git-status-letter")?.getAttribute("data-code"), untrDeltaCnt: untrBtn.querySelectorAll(".v9-git-file-delta").length,
  bodyIdx, footIdx,
}));
"""
    out = _run_wave3d_vm(tmp_path, "wave3d_git_probe.cjs", body)
    hs = out["homeSnap"]
    assert hs["ids"] == ["r-hot", "r-clean"] and hs["wtCounts"] == [1, 0]
    assert hs["row0Dirty"] == "4 uncommitted" and hs["row0SessDot"] == 1 and hs["row1Clean"] == "Clean"
    assert hs["inspectBtns"] == 0 and hs["hasRawSha"] is False
    assert out["filteredCount"] == 1 and out["emptyChangesMsg"] == "No repositories with uncommitted changes or active sessions."
    si = out["scopedInit"]
    assert si["railHostCnt"] == 1 and si["mobHostCnt"] == 0
    assert si["metricsToggleCnt"] == 0 and si["metricsStripCnt"] == 0
    assert si["hasCopyId"] is True and si["hasDocs"] is True
    assert si["timelineTxt"] == "Timeline (2)" and si["plainTitle"] == "Working Tip" and si["wavePills"] == 0 and si["kpiOpen0"] is True
    assert out["drawerOpen"] is True and out["afterEsc"] == {"drawerOpen": "false", "focusReturned": True}
    assert out["afterCloseBtn"] == {"drawerOpen": "false", "focusReturned": True}
    assert out["kpiPersisted"] is True
    assert out["modCode"] == "M" and out["modDelta"] == "+9/-2"
    assert out["untrCode"] == "U" and out["untrDeltaCnt"] == 0
    assert out["bodyIdx"] >= 0 and out["footIdx"] > out["bodyIdx"]
