"""Regression and Node-VM behavioral checks for Release v5.3/v5.4.0 Wave 3C (slide-out RelayDrawer, dense inbox rows, single top-bar scope, Handoffs audit, and 390px Docs table containment)."""
from __future__ import annotations

import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
WEB_V9 = REPO_ROOT / "web" / "v9"
WEB_SITE = REPO_ROOT / "web" / "site"
FORBIDDEN_OP = "oper" + "ator"


def test_v530_wave3_module_budgets_and_css_hygiene() -> None:
    """Enforce <= 500L module caps, zero !important, Wave 3C RelayDrawer CSS, quiet 28px pills, and 390px Docs table polish."""
    for rel in (
        "web/v9/v9_workspace_notes.js",
        "web/v9/v9_relay_drawer.js",
        "web/v9/v9_workspace_notes.css",
        "web/v9/v9_handoff_drawer.js",
        "web/v9/v9_handoffs_view.js",
        "web/site/docs.css",
    ):
        txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert len(txt.splitlines()) <= 500, f"{rel} exceeded 500-line budget ({len(txt.splitlines())} lines)"
        assert "!important" not in txt, f"{rel} must not contain !important"
        assert not re.search(rf"\b{FORBIDDEN_OP}\b", txt, re.I), f"{rel} contains banned term"

    notes_js = (WEB_V9 / "v9_workspace_notes.js").read_text(encoding="utf-8")
    drawer_js = (WEB_V9 / "v9_relay_drawer.js").read_text(encoding="utf-8")
    notes_css = (WEB_V9 / "v9_workspace_notes.css").read_text(encoding="utf-8")
    assert "innerHTML" not in notes_js
    assert "innerHTML" not in drawer_js
    action_builders = drawer_js.split("function buildDrawerActionBar", 1)[1].split("function buildDrawerBody", 1)[0]
    assert "v9-btn-primary" not in action_builders, "Relay drawer actions must use quiet 28px outline pills instead of solid primary button"
    for forbidden_cls in (
        "v9-ws-notes-split",
        "v9-ws-notes-reader",
        "v9-ws-notes-card-body",
        "v9-ws-notes-card-actions-bar",
        "v9WsNotesProjSelect",
    ):
        assert forbidden_cls not in notes_js and forbidden_cls not in drawer_js and forbidden_cls not in notes_css

    for marker in (
        ".v9-ws-relays-shell",
        ".v9-ws-relays-main",
        ".v9-ws-relay-scrim",
        ".v9-ws-relay-drawer",
        ".v9-ws-relay-drawer-hdr",
        ".v9-ws-relay-actions",
        ".v9-ws-relay-drawer-body",
        ".v9-ws-notes-list",
        ".v9-ws-notes-row",
        '.v9-ws-notes-row:is(.is-selected, [aria-current="true"], [aria-selected="true"])',
        ".v9-ws-notes-unread-dot",
        ".v9-ws-notes-receipts-disc",
        "summary.v9-ws-notes-receipts-summary",
        ".v9-ws-notes-receipt-chip",
        ".v9-ws-relay-drawer .v9-card-action-btn",
        "@media (min-width: 820px)",
        "@media (max-width: 819px)",
        "@media (forced-colors: active)",
        "@media (prefers-reduced-motion: no-preference)",
        "inset: -8px -2px;",
        '[data-form-factor="touch"] :is(.v9-ws-relay-drawer, .v9-ws-notes-sec-hdr) .v9-card-action-btn::after',
    ):
        assert marker in notes_css, f"Missing Wave 3C CSS rule marker in v9_workspace_notes.css: {marker}"

    drawer_btn_rule = re.search(
        r'\.v9-ws-relay-drawer \.v9-card-action-btn[^{]*\{([^}]*)\}',
        notes_css,
    )
    assert drawer_btn_rule
    for token in ("border: 1px solid var(--border-subtle);", "background: var(--bg-surface);", "color: var(--text-primary);", "block-size: 28px;"):
        assert token in drawer_btn_rule.group(1)
    assert "accent-primary" not in drawer_btn_rule.group(1)

    receipt_rules = "\n".join(re.findall(r'\.v9-ws-notes-receipt-chip[^{]*\{[^}]*\}', notes_css))
    assert receipt_rules and all(
        tok not in receipt_rules for tok in ("accent-primary", "status-ok", "status-warn", "status-danger", "tint-")
    ), f"Receipt chips must remain calm monochrome: {receipt_rules}"

    mq_639 = notes_css.split("@media (max-width: 639px)", 1)[1].split("@media (max-width: 520px)", 1)[0]
    assert ".v9-ws-notes-toolbar .v9-switch-pill" in mq_639 and "block-size: 28px;" in mq_639

    docs_css = (WEB_SITE / "docs.css").read_text(encoding="utf-8")
    for marker in (
        ":root { scroll-padding-top: 0; }",
        "scroll-margin-block-start: 100px;",
        '.doc-chapter-article[tabindex="-1"]:focus',
        "overscroll-behavior-x: contain;",
        "scrollbar-width: thin;",
        "@media (max-width: 639px)",
        "scrollbar-gutter: stable;",
    ):
        assert marker in docs_css, f"Missing Docs table/scroll polish marker: {marker}"
    assert "html:has(" not in docs_css


def test_v530_wave3_relays_and_handoffs_node_vm(tmp_path: Path) -> None:
    """Execute v9_relay_drawer.js, v9_workspace_notes.js, and v9_handoffs_view.js in Node VM for Wave 3C Relays + Handoffs."""
    probe = tmp_path / "wave3_relays_handoffs_probe.cjs"
    probe.write_text(
        """
const fs = require("fs");
const vm = require("vm");
const assert = require("assert");

const docListeners = {}, winListeners = {}, clipWrites = [];
const ctx = {
  console, setTimeout, clearTimeout, Date, Math, Set, Map, JSON, Promise, URLSearchParams,
  innerWidth: 1280,
  navigator: { clipboard: { writeText: async (t) => { clipWrites.push(String(t)); } } },
  addEventListener: (ev, fn) => { (winListeners[ev] = winListeners[ev] || []).push(fn); },
  removeEventListener: (ev, fn) => { winListeners[ev] = (winListeners[ev] || []).filter((x) => x !== fn); },
  dispatchEvent: (e) => { (winListeners[e.type] || []).forEach((fn) => fn(e)); },
  matchMedia: (q) => ({ matches: String(q || "").includes("819") && Number(ctx.innerWidth || 0) < 820, addEventListener() {}, removeEventListener() {} }),
};

function makeNode(tag) {
  const cls = new Set();
  const n = {
    nodeType: 1,
    tagName: String(tag || "DIV").toUpperCase(),
    id: "",
    hidden: false,
    disabled: false,
    open: false,
    inert: false,
    _text: "",
    attributes: {},
    children: [],
    listeners: {},
    parentNode: null,
    parentElement: null,
    get firstChild() { return this.children[0] || null; },
    get className() { return Array.from(cls).join(" "); },
    set className(v) { cls.clear(); String(v || "").split(/\\s+/).filter(Boolean).forEach((c) => cls.add(c)); },
    classList: {
      add: (...a) => a.forEach((c) => cls.add(c)),
      remove: (...a) => a.forEach((c) => cls.delete(c)),
      contains: (c) => cls.has(c),
      toggle: (c, f) => (f === undefined ? (cls.has(c) ? (cls.delete(c), false) : (cls.add(c), true)) : (f ? (cls.add(c), true) : (cls.delete(c), false))),
    },
    get textContent() { return this._text || this.children.map((c) => c.textContent || "").join(""); },
    set textContent(v) { this._text = String(v ?? ""); if (this._text === "") this.children = []; },
    removeChild(c) { this.children = this.children.filter((x) => x !== c); if (c) { c.parentNode = null; c.parentElement = null; } return c; },
    appendChild(c) { if (c && c.nodeType === 11) { (c.children || []).forEach((k) => this.appendChild(k)); return c; } if (c) { c.parentNode = this; c.parentElement = this; this.children.push(c); } return c; },
    append(...kids) { kids.forEach((k) => this.appendChild(k)); },
    setAttribute(k, v) {
      this.attributes[k] = String(v);
      if (k === "hidden") this.hidden = true;
      if (k === "disabled") this.disabled = true;
      if (k === "open") this.open = true;
      if (k === "id") this.id = String(v);
      if (k === "class") this.className = String(v);
    },
    getAttribute(k) { return k === "class" ? (this.className || null) : (Object.prototype.hasOwnProperty.call(this.attributes, k) ? this.attributes[k] : null); },
    removeAttribute(k) { delete this.attributes[k]; if (k === "hidden") this.hidden = false; if (k === "disabled") this.disabled = false; if (k === "open") this.open = false; },
    hasAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attributes, k); },
    addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); },
    dispatchEvent(e) {
      let stopped = false, cur = this;
      const ev = Object.assign({ target: this, preventDefault() {}, stopPropagation() { stopped = true; } }, e || {});
      while (cur && !stopped) {
        ev.currentTarget = cur;
        ((cur.listeners && cur.listeners[ev.type]) || []).forEach((fn) => fn(ev));
        cur = cur.parentNode;
      }
    },
    click() { this.dispatchEvent({ type: "click" }); },
    focus() { ctx.document.activeElement = this; },
    contains(o) { let cur = o; while (cur) { if (cur === this) return true; cur = cur.parentNode; } return false; },
    _walk(out = []) { out.push(this); (this.children || []).forEach((c) => c && typeof c._walk === "function" && c._walk(out)); return out; },
    _matchOne(sel) {
      const s = sel.trim();
      if (!s) return false;
      if (s.startsWith("#")) return this.id === s.slice(1);
      if (s.startsWith(".")) return cls.has(s.slice(1));
      const m = /^([a-z0-9_-]+)?\\[([^\\]=]+)(?:="([^"]*)")?\\]$/i.exec(s);
      if (m) {
        if (m[1] && this.tagName !== m[1].toUpperCase()) return false;
        return m[3] !== undefined ? this.getAttribute(m[2]) === m[3] : this.hasAttribute(m[2]);
      }
      return this.tagName === s.toUpperCase();
    },
    _matchDesc(sel) {
      const tokens = sel.trim().split(/\\s+/).filter(Boolean);
      if (!tokens.length || !this._matchOne(tokens[tokens.length - 1])) return false;
      let cur = this.parentNode;
      for (let i = tokens.length - 2; i >= 0; i -= 1) {
        while (cur && !cur._matchOne(tokens[i])) cur = cur.parentNode;
        if (!cur) return false;
        cur = cur.parentNode;
      }
      return true;
    },
    querySelectorAll(selector) {
      const parts = String(selector).split(",").map((x) => x.trim()).filter(Boolean);
      return this._walk().filter((el) => parts.some((p) => el._matchDesc(p)));
    },
    querySelector(selector) { return this.querySelectorAll(selector)[0] || null; },
  };
  return n;
}

const relaysHost = makeNode("div"); relaysHost.id = "v9RelaysHost";
const handoffsHost = makeNode("div"); handoffsHost.id = "v9HandoffsHost";
const toasts = [], fetches = [];

ctx.document = {
  documentElement: { clientWidth: 1280 },
  activeElement: null,
  createElement: (t) => makeNode(t),
  createDocumentFragment: () => ({ nodeType: 11, children: [], appendChild(c) { if (c) this.children.push(c); return c; } }),
  createTextNode: (t) => ({ nodeType: 3, textContent: String(t || ""), _walk() {} }),
  getElementById: (id) => (id === "v9RelaysHost" ? relaysHost : id === "v9HandoffsHost" ? handoffsHost : null),
  querySelector: (sel) => relaysHost.querySelector(sel) || handoffsHost.querySelector(sel),
  addEventListener: (ev, fn) => { (docListeners[ev] = docListeners[ev] || []).push(fn); },
  removeEventListener: (ev, fn) => { docListeners[ev] = (docListeners[ev] || []).filter((x) => x !== fn); },
  dispatchEvent: (e) => { const ev = Object.assign({ target: ctx.document.activeElement, preventDefault() {}, stopPropagation() {} }, e || {}); (docListeners[ev.type] || []).forEach((fn) => fn(ev)); },
};
ctx.AgyV9 = {
  state: { demoMode: false, sessionUnlocked: true, soloProject: "" },
  isLiveAuthenticated: () => true,
  showToast: (m) => toasts.push(m),
  CockpitNav: { syncChrome() {} },
  WorkspacesState: { setNotesSelectedId() {}, getSubView() { return "relays"; } },
  apiFetch: async (url, init) => { fetches.push({ url, body: JSON.parse((init && init.body) || "{}") }); return { ok: true }; },
};
ctx.window = ctx;
ctx.globalThis = ctx;

vm.runInNewContext(fs.readFileSync(process.argv[2], "utf8"), ctx);
vm.runInNewContext(fs.readFileSync(process.argv[3], "utf8"), ctx);
vm.runInNewContext(fs.readFileSync(process.argv[4], "utf8"), ctx);
vm.runInNewContext(fs.readFileSync(process.argv[5], "utf8"), ctx);

const bundle = {
  counts: { unread_count: 2, gemini_count: 1, total_messages: 3 },
  project_statuses: [
    { project_id: "ws:p1", project_name: "AGY Nexus", working_on_now: "Wave 3C", up_next: "Verify" },
    { project_id: "ws:p2", project_name: "Quiet UI", working_on_now: "Tokens", up_next: "Audit" },
  ],
  messages: [
    {
      id: "rly-1", kind: "HANDOFF", area: "relays", summary: "First unread relay note",
      sender_project_id: "ws:p1", sender_tag: "@agy-nexus", target_tags: ["@all"], scope: "all", recipient_count: 2,
      my_status: "unseen", age: "2m ago", what_and_why: "Slide out drawer cleanly.",
      technical_nugget: "const slideOutDrawer = true;",
      counts: { unseen: 1, read: 0, skipped: 0, total: 2 },
      receipt_details: { unseen: [{ project_id: "ws:p1", project_name: "AGY Nexus" }], read: [{ project_id: "ws:p2", project_name: "Quiet UI" }] },
      references: [{ repo_commit: "agy-nexus-mcp@abc1234", path_span: "web/v9/v9_workspace_notes.js#L1-L50" }],
    },
    {
      id: "rly-2", kind: "FYI", area: "docs", summary: "Second unread relay note",
      sender_project_id: "ws:p2", sender_tag: "@quiet-ui", target_tags: ["@agy-nexus"], scope: "directed",
      my_status: "unseen", age: "10m ago", what_and_why: "Second drawer body.",
      counts: { unseen: 1, read: 0, skipped: 0, total: 1 },
      receipts: { "ws:p1": { status: "unseen" } },
      references: [],
    },
    {
      id: "rly-3", kind: "STYLE", area: "ui", summary: "Third read relay note",
      sender_project_id: "ws:p1", sender_tag: "@agy-nexus", target_tags: ["@quiet-ui"], scope: "directed",
      my_status: "read", age: "1h ago", what_and_why: "Read body.",
      counts: { unseen: 0, read: 1, skipped: 0, total: 1 },
      references: [],
    },
  ],
};

(async () => {
  const V9 = ctx.window.AgyV9;
  // 1. Single top-bar project scope (scoped vs unscoped, zero #v9WsNotesProjSelect)
  V9.state.soloProject = "ws:p1";
  V9.WorkspaceNotes.render(relaysHost, bundle);
  assert.strictEqual(relaysHost.querySelector("#v9WsNotesProjSelect"), null);
  assert.strictEqual(relaysHost.querySelector(".v9-ws-notes-title").textContent, "AGY Nexus · Relays");
  assert.strictEqual(relaysHost.querySelectorAll(".v9-ws-notes-status-card").length, 1);

  V9.state.soloProject = "";
  V9.WorkspaceNotes.render(relaysHost, bundle);
  assert.strictEqual(relaysHost.querySelector("#v9WsNotesProjSelect"), null);
  assert.strictEqual(relaysHost.querySelector(".v9-ws-notes-title").textContent, "Relays");
  assert.strictEqual(relaysHost.querySelectorAll(".v9-ws-notes-split, .v9-ws-notes-reader, .v9-ws-notes-card-body, .v9-ws-notes-card-actions-bar").length, 0);

  // 2. Collapsed-by-default flush Project Status & dense .v9-ws-notes-row inbox list
  const statusBoard = relaysHost.querySelector(".v9-ws-notes-status-board");
  assert.ok(statusBoard && statusBoard.tagName === "DETAILS");
  assert.strictEqual(statusBoard.open, false);
  const rows = relaysHost.querySelectorAll(".v9-ws-notes-row");
  assert.strictEqual(rows.length, 3);
  assert.ok(rows[0].querySelector(".v9-ws-notes-unread-dot"));
  assert.strictEqual(rows[0].querySelector(".sr-only")?.textContent, "Unread");
  assert.ok(rows[1].querySelector(".v9-ws-notes-unread-dot"));
  assert.strictEqual(rows[2].querySelector(".v9-ws-notes-unread-dot"), null);
  assert.strictEqual(V9.RelayDrawer.isOpen(), false);

  // 3. Click row 0 -> opens #v9RelayDrawer with What & Why, Technical Note, References, collapsed Project Receipts
  rows[0].click();
  assert.strictEqual(V9.RelayDrawer.isOpen(), true);
  assert.strictEqual(rows[0].classList.contains("is-selected"), true);
  assert.strictEqual(rows[0].getAttribute("aria-current"), "true");
  const drawer = relaysHost.querySelector("#v9RelayDrawer");
  assert.ok(drawer && drawer.hidden === false);
  assert.strictEqual(drawer.getAttribute("aria-modal"), "false");
  assert.strictEqual(relaysHost.querySelector(".v9-ws-relays-main").inert, false);
  assert.strictEqual(drawer.querySelector("#v9RelayDrawerTitle").textContent, "First unread relay note");
  assert.ok(drawer.textContent.includes("What & Why") && drawer.textContent.includes("Slide out drawer cleanly."));
  assert.ok(drawer.textContent.includes("Technical Note") && drawer.textContent.includes("const slideOutDrawer = true;"));
  assert.ok(drawer.textContent.includes("References") && drawer.textContent.includes("agy-nexus-mcp@abc1234") && drawer.textContent.includes("web/v9/v9_workspace_notes.js#L1-L50"));
  const receiptsDisc = drawer.querySelector(".v9-ws-notes-receipts-disc");
  assert.ok(receiptsDisc && receiptsDisc.tagName === "DETAILS" && receiptsDisc.open === false);
  assert.strictEqual(receiptsDisc.querySelector(".v9-ws-notes-receipts-summary").textContent, "Project Receipts (2): 1 read · 0 skipped · 1 unseen");
  assert.ok(receiptsDisc.querySelectorAll(".v9-ws-notes-receipt-chip").length >= 2);

  const actionBtns0 = drawer.querySelectorAll(".v9-ws-relay-actions button");
  assert.deepStrictEqual(actionBtns0.map((b) => b.textContent), ["Mark Read", "Skip", "Copy Note"]);
  actionBtns0.forEach((b) => assert.strictEqual(b.className, "v9-card-action-btn"));

  // 4. Previous / Next stepping updates drawer and left inbox selection
  assert.strictEqual(drawer.querySelector("[data-relay-prev]").disabled, true);
  assert.strictEqual(drawer.querySelector("[data-relay-next]").disabled, false);
  drawer.querySelector("[data-relay-next]").click();
  assert.strictEqual(drawer.querySelector("#v9RelayDrawerTitle").textContent, "Second unread relay note");
  assert.strictEqual(rows[1].classList.contains("is-selected"), true);
  assert.strictEqual(rows[0].hasAttribute("aria-current"), false);
  drawer.querySelector("[data-relay-next]").click();
  assert.strictEqual(drawer.querySelector("#v9RelayDrawerTitle").textContent, "Third read relay note");
  assert.strictEqual(drawer.querySelector("[data-relay-next]").disabled, true);
  assert.deepStrictEqual(drawer.querySelectorAll(".v9-ws-relay-actions button").map((b) => b.textContent), ["Mark Unread", "Skip", "Copy Note"]);
  drawer.querySelector("[data-relay-prev]").click();
  assert.strictEqual(drawer.querySelector("#v9RelayDrawerTitle").textContent, "Second unread relay note");

  // 5. Copy Note, Mark Read, Mark Unread, and Skip
  drawer.querySelector('[data-relay-action="copy-note"]').click();
  await new Promise((r) => setTimeout(r, 5));
  assert.ok(clipWrites[0].includes("Second unread relay note") && clipWrites[0].includes("Second drawer body."));
  assert.strictEqual(toasts[0], "Note copied");

  drawer.querySelector('[data-relay-action="mark-read"]').click();
  await new Promise((r) => setTimeout(r, 15));
  assert.strictEqual(fetches[0].url, "/web/api/workspace-notes/read");
  assert.deepStrictEqual(fetches[0].body, { note_id: "rly-2", status: "read" });
  assert.strictEqual(toasts[1], "Marked read");
  assert.deepStrictEqual(drawer.querySelectorAll(".v9-ws-relay-actions button").map((b) => b.textContent), ["Mark Unread", "Skip", "Copy Note"]);

  drawer.querySelector('[data-relay-action="mark-unread"]').click();
  await new Promise((r) => setTimeout(r, 15));
  assert.strictEqual(fetches[1].url, "/web/api/workspace-notes/mark-status");
  assert.deepStrictEqual(fetches[1].body, { note_id: "rly-2", status: "unseen" });
  assert.strictEqual(toasts[2], "Marked unread");
  assert.deepStrictEqual(drawer.querySelectorAll(".v9-ws-relay-actions button").map((b) => b.textContent), ["Mark Read", "Skip", "Copy Note"]);

  drawer.querySelector('[data-relay-action="skip"]').click();
  await new Promise((r) => setTimeout(r, 15));
  assert.strictEqual(fetches[2].url, "/web/api/workspace-notes/mark-status");
  assert.deepStrictEqual(fetches[2].body, { note_id: "rly-2", status: "skipped" });
  assert.strictEqual(toasts[3], "Note skipped");
  assert.deepStrictEqual(drawer.querySelectorAll(".v9-ws-relay-actions button").map((b) => b.textContent), ["Mark Unread", "Copy Note"]);

  // 6. Escape closes drawer and returns focus to selected inbox row
  drawer.dispatchEvent({ type: "keydown", key: "Escape" });
  assert.strictEqual(V9.RelayDrawer.isOpen(), false);
  assert.strictEqual(drawer.hidden, true);
  assert.strictEqual(ctx.document.activeElement, relaysHost.querySelectorAll(".v9-ws-notes-row")[1]);

  // 7. Click rendered .v9-ho-row inside handoffsHost -> opens #v9HandoffDrawer cleanly without .v9-ws-notes-split or .v9-ws-notes-reader
  V9.state.wsTree = {
    queue: {
      tickets: [{ id: "t-1", ticket_id: "agy-nexus-mcp-156", status: "IN_WORK", title: "Wave 3D Handoffs", project_name: "AGY-Nexus MCP", summary: "Flat rows", prompt_text: "Run step", session_id: "conv-156" }],
    },
  };
  V9.HandoffsView.render(handoffsHost);
  assert.strictEqual(handoffsHost.querySelectorAll(".v9-ws-notes-split, .v9-ws-notes-reader").length, 0);
  const hoRow = handoffsHost.querySelector(".v9-ho-row");
  assert.ok(hoRow);
  hoRow.click();
  assert.strictEqual(V9.HandoffDrawer.isOpen(), true);
  const hDrawer = handoffsHost.querySelector("#v9HandoffDrawer");
  assert.ok(hDrawer && hDrawer.hidden === false);
  assert.strictEqual(handoffsHost.querySelectorAll(".v9-ws-notes-split, .v9-ws-notes-reader").length, 0);
  const hBtns = hDrawer.querySelectorAll(".v9-ws-relay-actions button");
  assert.deepStrictEqual(hBtns.map((b) => b.textContent), ["Copy Run Prompt", "Copy Brief", "Open Docs"]);
  hBtns.forEach((b) => assert.strictEqual(b.className, "v9-card-action-btn"));
  hDrawer.querySelector("[data-handoff-close]").click();
  assert.strictEqual(V9.HandoffDrawer.isOpen(), false);
  assert.strictEqual(hDrawer.hidden, true);
  assert.strictEqual(ctx.document.activeElement, hoRow);
  console.log("WAVE3_RELAYS_AND_HANDOFFS_VM_OK");
})().catch((err) => { console.error(err); process.exit(1); });
        """.strip(),
        encoding="utf-8",
    )
    proc = subprocess.run(
        ["node", str(probe), str(WEB_V9 / "v9_relay_drawer.js"), str(WEB_V9 / "v9_workspace_notes.js"), str(WEB_V9 / "v9_handoff_drawer.js"), str(WEB_V9 / "v9_handoffs_view.js")],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"
    assert "WAVE3_RELAYS_AND_HANDOFFS_VM_OK" in proc.stdout


def test_v530_wave3_workflows_and_site_sync() -> None:
    """Confirm docs/WORKFLOWS.md reflects Wave 3 across WF-03, WF-06, WF-09, and WF-10 without banned terms."""
    wf_txt = (REPO_ROOT / "docs" / "WORKFLOWS.md").read_text(encoding="utf-8")
    assert not re.search(rf"\b{FORBIDDEN_OP}\b", wf_txt, re.I)
    for wf_marker, expected in (
        ("## Workflow 3: WF-03", "Wave 3 Inline `Relays` Accordion"),
        ("## Workflow 6: WF-06", "Wave 3 Inline `Relays` Card Expansion"),
        ("## Workflow 9: WF-09", "Wave 3 `390x844` Public Docs Wide-Table Scroll Containment"),
        ("## Workflow 10: WF-10", "Release `v5.3` Wave 3 — Inline `Relays` Card Accordion"),
    ):
        assert expected in wf_txt.split(wf_marker, 1)[1].split("\n## Workflow ", 1)[0]
