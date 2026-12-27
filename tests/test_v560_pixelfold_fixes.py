#!/usr/bin/env python3
"""tests/test_v560_pixelfold_fixes.py — Regression suite for Pixel Fold coarse-pointer rail & approve 401 flows."""
from __future__ import annotations

import json
from pathlib import Path
import re
import shutil
import subprocess
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
WEB_DIR, V9_DIR = ROOT_DIR / "web", ROOT_DIR / "web" / "v9"


def _run_node(tmp_path: Path, name: str, script: str) -> dict[str, Any]:
    node_bin = shutil.which("node")
    assert node_bin, "node executable is required for frontend VM checks"
    p = tmp_path / name
    p.write_text(script, encoding="utf-8")
    proc = subprocess.run([node_bin, str(p)], cwd=str(ROOT_DIR), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_coarse_pointer_pseudo_elements_contained_and_rail_stacked() -> None:
    """Ensure coarse-pointer ::after hit-expanders are anchored on their own button and rail sits above mounts."""
    pk_css = (V9_DIR / "v9_passkeys.css").read_text(encoding="utf-8")
    ov_css = (V9_DIR / "v9_overlay_shell.css").read_text(encoding="utf-8")

    assert len(pk_css.splitlines()) <= 500
    assert len(ov_css.splitlines()) <= 500
    assert "!important" not in pk_css
    assert "!important" not in ov_css

    coarse_idx = pk_css.index("@media (pointer: coarse)")
    coarse_block = pk_css[coarse_idx:]
    for mount_id in ("#v9ProfilePasskeysMount", "#v9ActiveLeasesMount", "#v9SecurityTimeoutsMount"):
        assert mount_id in coarse_block, f"{mount_id} missing from @media (pointer: coarse) block"
        assert mount_id in pk_css[:coarse_idx], f"{mount_id} missing from touch/mobile blocks"

    rel_match = re.search(r"([^{}]*\.v9-pk-actions\s+\.v9-nav-btn[^{]*)\{([^}]*)\}", coarse_block)
    assert rel_match is not None and re.search(r"\bposition\s*:\s*relative\b", rel_match.group(2))
    for sel in (
        ".v9-lease-controls .v9-nav-btn",
        ".v9-pk-register-row .v9-nav-btn",
        ".v9-pk-lease-hdr .v9-nav-btn",
        ".v9-lease-quick-grant :is(.v9-nav-btn, button)",
    ):
        assert sel in rel_match.group(1)

    pill_match = re.search(r"\.v9-lease-pill,\s*\.v9-lease-default-pill-row\s+\.v9-approval-pill\s*\{([^}]*)\}", coarse_block)
    assert pill_match is not None and re.search(r"\bposition\s*:\s*relative\b", pill_match.group(1))

    rail_match = re.search(r"dialog#v9ProfileDrawer\s*:is\(#v9DrawerNavTabs,\s*\.v9-overlay-rail\)\s*\{([^}]*)\}", ov_css)
    assert rail_match is not None
    assert re.search(r"\bposition\s*:\s*relative\b", rail_match.group(1))
    assert re.search(r"\bz-index\s*:\s*2\b", rail_match.group(1))


def test_rail_switching_never_triggers_passkey_confirm_revoke(tmp_path: Path) -> None:
    """Clicking every rail tab switches sections cleanly without mutating passkey revoke confirmation state."""
    script = f"""
const assert = require("node:assert/strict"), fs = require("node:fs"), vm = require("node:vm");
const byId = {{}};
function mkEl(tag, id = "") {{
  const attrs = {{}}, cls = new Set(), evs = {{}}, kids = [];
  if (id) attrs.id = id;
  const node = {{
    tagName: tag.toUpperCase(), style: {{}}, dataset: {{}}, hidden: false, value: "", open: true, children: kids,
    _text: "",
    get textContent() {{ return this._text + kids.map((k) => k.textContent || "").join(""); }},
    set textContent(v) {{ this._text = String(v ?? ""); kids.length = 0; }},
    get id() {{ return attrs.id || ""; }}, set id(v) {{ attrs.id = String(v); byId[attrs.id] = node; }},
    get className() {{ return [...cls].join(" "); }}, set className(v) {{ cls.clear(); String(v || "").split(/\\s+/).filter(Boolean).forEach((c) => cls.add(c)); }},
    classList: {{
      add: (...c) => c.forEach((x) => cls.add(x)),
      remove: (...c) => c.forEach((x) => cls.delete(x)),
      toggle: (c, f) => (f === undefined ? (cls.has(c) ? cls.delete(c) : cls.add(c)) : (f ? cls.add(c) : cls.delete(c))),
      contains: (c) => cls.has(c),
    }},
    setAttribute: (k, v) => {{ attrs[k] = String(v); if (k === "id") node.id = v; if (k === "class") node.className = v; }},
    getAttribute: (k) => (k in attrs ? attrs[k] : null),
    removeAttribute: (k) => {{ delete attrs[k]; }},
    appendChild: (c) => {{ c.parentNode = c.parentElement = node; kids.push(c); return c; }},
    append: (...xs) => xs.forEach((x) => x && typeof x === "object" && node.appendChild(x)),
    addEventListener: (e, fn) => {{ (evs[e] = evs[e] || []).push(fn); }},
    click: () => {{ (evs.click || []).forEach((fn) => fn({{ target: node, currentTarget: node, preventDefault() {{}}, stopPropagation() {{}} }})); }},
    focus() {{}},
    closest: () => null,
    querySelector: () => null,
    querySelectorAll: (sel) => {{
      const all = [];
      const walk = (n) => {{ n.children.forEach((c) => {{ all.push(c); walk(c); }}); }};
      walk(node);
      if (sel === "[data-drawer-tab]") return all.filter((n) => n.getAttribute("data-drawer-tab") !== null);
      if (sel === "[data-drawer-panel]") return all.filter((n) => n.getAttribute("data-drawer-panel") !== null);
      return [];
    }},
  }};
  if (id) byId[id] = node;
  return node;
}}
const dlg = mkEl("dialog", "v9ProfileDrawer");
const nav = mkEl("div", "v9DrawerNavTabs");
dlg.appendChild(nav);
const secs = ["profile", "leases", "appearance", "security", "budget", "notifications", "updates", "newsfeed", "support"];
const tabs = secs.map((s) => {{
  const b = mkEl("button"); b.setAttribute("data-drawer-tab", s); b.setAttribute("role", "tab"); nav.appendChild(b); return b;
}});
const panels = secs.map((s) => {{
  const p = mkEl("section"); p.setAttribute("data-drawer-panel", s); p.hidden = s !== "profile"; dlg.appendChild(p); return p;
}});
const pkMount = mkEl("div", "v9ProfilePasskeysMount");
panels[0].appendChild(pkMount);
panels[1].appendChild(mkEl("div", "v9ActiveLeasesMount"));
panels[3].appendChild(mkEl("div", "v9SecurityTimeoutsMount"));
dlg.appendChild(mkEl("select", "v9OverlaySectionPicker"));

const ctx = {{
  window: null, globalThis: null, Math, Number, String, Array, Object, Boolean, Set, Map, WeakMap, JSON, RegExp, Date, Promise, console,
  URLSearchParams, encodeURIComponent,
  setTimeout, clearTimeout, setInterval: () => 1, clearInterval() {{}},
  navigator: {{}},
  document: {{
    createElement: (t) => mkEl(t),
    getElementById: (id) => byId[id] || null,
    querySelector: () => null,
    querySelectorAll: () => [],
    addEventListener() {{}},
  }},
  localStorage: {{ getItem: () => null, setItem() {{}}, removeItem() {{}} }},
  fetch: async () => ({{ ok: true, status: 200, json: async () => ({{ ok: true, passkeys: [{{ id: "cred_1", label: "Pixel Fold" }}], leases: [], requests: [] }}) }}),
  __AGY_BOOT_AUTH: {{ unlocked: true, has_passkeys: true, passkey_count: 1, password_allowed: false }},
  V9: {{ state: {{ sessionUnlocked: true, authMethod: "passkey", demoMode: false }}, isLiveAuthenticated: () => true, showToast() {{}} }},
}};
ctx.AgyV9 = ctx.V9; ctx.window = ctx.globalThis = ctx;
for (const fp of {json.dumps([str(V9_DIR / f) for f in ("v9_passkeys.js", "v9_profile_drawer.js")])}) {{
  vm.runInNewContext(fs.readFileSync(fp, "utf-8"), ctx);
}}
(async () => {{
  await ctx.AgyV9.Passkeys.syncSettingsSection();
  const pkHost = byId.v9PasskeysList || pkMount;
  const getLabels = () => {{
    const out = [];
    const walk = (n) => {{ if (n.tagName === "BUTTON") out.push(n.textContent); (n.children || []).forEach(walk); }};
    walk(pkHost);
    return out;
  }};
  assert.ok(getLabels().includes("Revoke"), "Expected Revoke button in passkeys list: " + JSON.stringify(getLabels()));
  assert.ok(!getLabels().includes("Confirm Revoke"));
  for (let i = 0; i < secs.length; i++) {{
    const sw = ctx.AgyV9.ProfileDrawer.switchSection(secs[i]);
    await new Promise((r) => setTimeout(r, 10));
    assert.strictEqual(sw, secs[i]);
    assert.strictEqual(tabs[i].getAttribute("aria-selected"), "true");
    assert.strictEqual(panels[i].hidden, false);
    assert.ok(getLabels().includes("Revoke") && !getLabels().includes("Confirm Revoke"));
  }}
  ctx.AgyV9.ProfileDrawer.switchSection("profile");
  await new Promise((r) => setTimeout(r, 10));
  const findRevokeBtn = (n) => (n.tagName === "BUTTON" && n.textContent === "Revoke" ? n : n.children.map(findRevokeBtn).find(Boolean));
  findRevokeBtn(pkHost).click();
  assert.ok(getLabels().includes("Confirm Revoke") && getLabels().includes("Cancel"));
  console.log(JSON.stringify({{ ok: true }}));
}})();
"""
    assert _run_node(tmp_path, "test_v560_rail_passkeys.cjs", script)["ok"] is True


def test_approve_html_401_reprompt_and_superseded_fallback_vm(tmp_path: Path) -> None:
    """Verify /web/approve raw budget, 401 re-auth (load & submit), stale boot refresh, and superseded fallback."""
    raw = (WEB_DIR / "approve.html").read_bytes()
    assert len(raw) < 14800, f"approve.html raw size {len(raw)} >= 14800 B"
    scripts = re.findall(r"<script>([\s\S]*?)</script>", raw.decode("utf-8"))
    assert len(scripts) == 2
    approve_js = scripts[-1]

    script = f"""
const assert = require("node:assert/strict"), vm = require("node:vm");
const IDS = ["v9AuthOverlay","v9AuthDesc","v9PasskeyUnlockRow","v9PasskeyUnlockBtn","v9PasskeySupportNote","v9RecoveryUnavailableNote","v9PasswordUnlockRow","v9UnlockForm","v9PassInput","v9UnlockBtn","v9AuthStatus","v9AppShell","reqP","codeV","dl","scopeS","coRow","coChk","durR","idlR","reqSt","denyB","appB","doneP","doneT","doneS","doneB","altB"];
async function boot(search, bootAuth, handler) {{
  const elems = {{}}, calls = [];
  const mkEl = (tag) => {{
    const s = new Set();
    return {{
      tagName: tag.toUpperCase(), textContent: "", value: "", attrs: {{}}, dataset: {{}}, children: [], disabled: false, checked: false, hidden: false, _ev: {{}},
      classList: {{
        add: (c) => s.add(c), remove: (c) => s.delete(c),
        toggle: (c, f) => (f === undefined ? (s.has(c) ? s.delete(c) : s.add(c)) : (f ? s.add(c) : s.delete(c))),
        contains: (c) => s.has(c),
      }},
      get lastChild() {{ return this.children[this.children.length - 1] || null; }},
      appendChild(c) {{ this.children.push(c); return c; }},
      append(...xs) {{ xs.forEach((x) => typeof x === "object" && this.appendChild(x)); }},
      setAttribute(k, v) {{ this.attrs[k] = String(v); }}, getAttribute(k) {{ return this.attrs[k] ?? null; }},
      addEventListener(t, fn) {{ (this._ev[t] = this._ev[t] || []).push(fn); }},
      click() {{ (this._ev.click || []).forEach((fn) => fn({{ target: this, preventDefault() {{}} }})); }},
      querySelectorAll: () => [], closest: () => null,
    }};
  }};
  for (const id of IDS) {{
    elems[id] = mkEl(id === "scopeS" ? "select" : "div");
    if (id === "durR" || id === "idlR") elems[id].appendChild(mkEl("div"));
  }}
  elems.v9AppShell.classList.add("hidden");
  elems.v9PasskeyUnlockRow.classList.add("hidden");
  elems.v9PasskeyUnlockBtn.classList.add("hidden");
  elems.v9PasswordUnlockRow.classList.add("hidden");
  elems.v9RecoveryUnavailableNote.classList.add("hidden");
  elems.altB.classList.add("hidden");
  const ctx = {{
    window: null, globalThis: null, Date, URLSearchParams, console, Math, Number, String, Boolean, Array, Object, Set, Map, Promise, JSON, RegExp, Uint8Array,
    atob: (s) => Buffer.from(s, "base64").toString("binary"), btoa: (s) => Buffer.from(s, "base64").toString("base64"),
    location: {{ pathname: "/web/approve", search, hash: "" }}, setInterval: () => 1, clearInterval() {{}}, close() {{}},
    PublicKeyCredential: {{ parseRequestOptionsFromJSON: (o) => o }},
    navigator: {{ credentials: {{ get: async () => ({{ id: "cred_1", rawId: new Uint8Array([1]).buffer, type: "public-key", response: {{ clientDataJSON: new Uint8Array([2]).buffer, authenticatorData: new Uint8Array([3]).buffer, signature: new Uint8Array([4]).buffer }} }}) }} }},
    document: {{ createElement: (t) => mkEl(t), getElementById: (id) => elems[id] || null, querySelectorAll: () => [] }},
    fetch: async (url, opts) => {{ calls.push({{ url, opts }}); return handler(url, opts, calls); }},
    __AGY_BOOT_AUTH: bootAuth,
  }};
  ctx.window = ctx.globalThis = ctx;
  vm.runInNewContext({json.dumps(approve_js)}, ctx);
  await new Promise((r) => setTimeout(r, 20));
  return {{ elems, calls }};
}}
const mkResp = (status, body) => ({{ ok: status >= 200 && status < 300, status, json: async () => body }});

(async () => {{
  // Scenario A: 401 on initial GET /web/api/leases/requests with stale unlocked boot auth
  let authedA = false;
  const reqA = {{ request_id: "lreq_a", match_code: "AA41", scope: "read_only", remaining_s: 600 }};
  const a = await boot("?lease_request=lreq_a", {{ unlocked: true }}, (url) => {{
    if (url.endsWith("/auth/status")) return mkResp(200, {{ ok: true, passkeys_registered: true, registered_count: 1, password_allowed: false }});
    if (url.endsWith("/passkey/login/options")) return mkResp(200, {{ challenge_id: "ch1", options: {{}} }});
    if (url.endsWith("/passkey/login/verify")) {{ authedA = true; return mkResp(200, {{ ok: true }}); }}
    if (url.endsWith("/leases/requests")) return authedA ? mkResp(200, {{ ok: true, requests: [reqA] }}) : mkResp(401, {{ error: "Auth required" }});
    return mkResp(404, {{ error: "nope" }});
  }});
  assert.strictEqual(a.elems.v9AuthOverlay.classList.contains("hidden"), false);
  assert.strictEqual(a.elems.v9AppShell.classList.contains("hidden"), true);
  assert.strictEqual(a.elems.v9PasskeyUnlockRow.classList.contains("hidden"), false);
  assert.strictEqual(a.elems.v9PasskeyUnlockBtn.classList.contains("hidden"), false);
  assert.strictEqual(a.elems.v9PasswordUnlockRow.classList.contains("hidden"), true);
  assert.strictEqual(a.elems.v9RecoveryUnavailableNote.classList.contains("hidden"), true);
  assert.ok(a.elems.v9AuthStatus.textContent.includes("Session expired"));
  a.elems.v9PasskeyUnlockBtn.click();
  await new Promise((r) => setTimeout(r, 25));
  assert.strictEqual(a.elems.v9AppShell.classList.contains("hidden"), false);
  assert.strictEqual(a.elems.reqP.classList.contains("hidden"), false);
  assert.strictEqual(a.elems.codeV.textContent, "AA41");

  // Scenario B: 401 on POST /respond mid-view resets state & re-prompts passkey
  let authedB = false;
  const reqB = {{ request_id: "lreq_b", match_code: "BB42", scope: "read_only", remaining_s: 600 }};
  const b = await boot("?lease_request=lreq_b", {{ unlocked: true, pending_lease_requests: [reqB] }}, (url) => {{
    if (url.endsWith("/respond")) return mkResp(401, {{ error: "Expired" }});
    if (url.endsWith("/auth/status")) return mkResp(200, {{ ok: true, passkeys_registered: true, registered_count: 1, password_allowed: false }});
    if (url.endsWith("/passkey/login/options")) return mkResp(200, {{ challenge_id: "ch2", options: {{}} }});
    if (url.endsWith("/passkey/login/verify")) {{ authedB = true; return mkResp(200, {{ ok: true }}); }}
    if (url.endsWith("/leases/requests")) return mkResp(200, {{ ok: true, requests: authedB ? [reqB] : [] }});
    return mkResp(404, {{ error: "nope" }});
  }});
  assert.strictEqual(b.elems.codeV.textContent, "BB42");
  b.elems.appB.click();
  await new Promise((r) => setTimeout(r, 20));
  assert.strictEqual(b.elems.v9AuthOverlay.classList.contains("hidden"), false);
  assert.strictEqual(b.elems.v9PasskeyUnlockBtn.classList.contains("hidden"), false);
  assert.strictEqual(Boolean(b.elems.appB.disabled), false);
  assert.strictEqual(Boolean(b.elems.denyB.disabled), false);
  assert.strictEqual(Boolean(b.elems.scopeS.disabled), false);
  b.elems.v9PasskeyUnlockBtn.click();
  await new Promise((r) => setTimeout(r, 25));
  assert.strictEqual(b.elems.reqP.classList.contains("hidden"), false);
  assert.strictEqual(b.elems.codeV.textContent, "BB42");

  // Scenario C: Superseded ?lease_request=lreq_old offers Review Active for lreq_new
  const reqNew = {{ request_id: "lreq_new", match_code: "NW99", scope: "read_only", remaining_s: 600 }};
  const c = await boot("?lease_request=lreq_old", {{ unlocked: true }}, (url) => {{
    if (url.endsWith("/leases/requests")) return mkResp(200, {{ ok: true, requests: [reqNew] }});
    if (url.includes("/lreq_new/respond")) return mkResp(200, {{ ok: true }});
    return mkResp(400, {{ error: "wrong_id:" + url }});
  }});
  assert.strictEqual(c.elems.reqP.classList.contains("hidden"), true);
  assert.strictEqual(c.elems.doneP.classList.contains("hidden"), false);
  assert.strictEqual(c.elems.doneT.textContent, "Request no longer active");
  assert.ok(c.elems.doneS.textContent.includes("NW99"));
  assert.strictEqual(c.elems.altB.classList.contains("hidden"), false);
  c.elems.altB.click();
  assert.strictEqual(c.elems.reqP.classList.contains("hidden"), false);
  assert.strictEqual(c.elems.altB.classList.contains("hidden"), true);
  assert.strictEqual(c.elems.codeV.textContent, "NW99");
  c.elems.appB.click();
  await new Promise((r) => setTimeout(r, 20));
  assert.ok(c.calls.some((x) => x.url.includes("/lreq_new/respond")));
  assert.ok(!c.calls.some((x) => x.url.includes("/lreq_old/respond")));

  // Scenario D: Stale boot_auth flags refreshed unconditionally on 401
  const d = await boot("?lease_request=lreq_d", {{ unlocked: true, has_passkeys: true, password_allowed: true }}, (url) => {{
    if (url.endsWith("/leases/requests")) return mkResp(401, {{ error: "Auth required" }});
    if (url.endsWith("/auth/status")) return mkResp(200, {{ ok: true, passkeys_registered: false, registered_count: 0, password_allowed: false }});
    return mkResp(404, {{ error: "nope" }});
  }});
  assert.strictEqual(d.elems.v9PasskeyUnlockRow.classList.contains("hidden"), true);
  assert.strictEqual(d.elems.v9PasswordUnlockRow.classList.contains("hidden"), true);
  assert.strictEqual(d.elems.v9RecoveryUnavailableNote.classList.contains("hidden"), false);
  console.log(JSON.stringify({{ ok: true }}));
}})();
"""
    assert _run_node(tmp_path, "test_v560_approve_401.cjs", script)["ok"] is True
