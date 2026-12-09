"""tests/test_v422_oaw_nav_and_search.py — Unified OAW Nav, Search Index & Lazy Modal Suite."""
from __future__ import annotations

import importlib.util
import json
import re
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
SITE_DIR = REPO_ROOT / "web" / "site"


def _load_script_mod(name: str):
    path = SCRIPTS_DIR / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_v422_search_index_coverage_and_privacy_gate(tmp_path: Path, monkeypatch) -> None:
    """Verify build_showcase() emits complete search-index.json with 0 leaks while catching synthetic leaks."""
    bgs = _load_script_mod("build_github_showcase")
    out_dir = tmp_path / "gh-pages"
    res = bgs.build_showcase(out_dir, refresh=False)
    assert res["ok"] is True and res["privacy_findings"] == 0
    assert bgs.scan_showcase_privacy(out_dir) == []

    idx_path = out_dir / "search-index.json"
    assert idx_path.is_file(), "Missing search-index.json in built showcase"
    payload = json.loads(idx_path.read_text(encoding="utf-8"))
    assert payload["version"] == "1"
    assert payload["project"] == "agy-nexus-mcp"
    assert payload["projectTitle"] == "Antigravity Nexus"
    assert payload["mcpPackage"] == bgs.__version__

    items = payload["items"]
    assert isinstance(items, list) and len(items) >= 20
    by_id = {item["id"]: item for item in items}

    overview_items = [item for item in items if item["section"] == "Overview"]
    assert len(overview_items) >= 4
    assert all(item["path"].startswith("./") for item in overview_items)

    demo_items = [item for item in items if item["section"] == "Demo"]
    assert {item["id"] for item in demo_items} >= {"demo-analytics", "demo-workspace", "demo-heatmap", "demo-hierarchy"}
    assert "Analytics" in by_id["demo-analytics"]["title"] and by_id["demo-analytics"]["path"] == "./demo/"
    assert "Workspace" in by_id["demo-workspace"]["title"] and by_id["demo-workspace"]["path"] == "./demo/#workspace"

    docs_raw = (out_dir / "docs" / "docs_data.js").read_text(encoding="utf-8")
    docs_data = json.loads(docs_raw.split("window.AGY_DOCS_DATA = ", 1)[1].rstrip(";\n"))
    assert docs_data["groups"] == ["Why & First Run", "Workflows", "Architecture", "Reference"]
    chapters = docs_data["chapters"]
    assert [ch["id"] for ch in chapters] == [
        "doc-overview", "doc-concepts", "doc-quickstart", "doc-everyday-workflows",
        "doc-studio-tour", "doc-architecture", "doc-deployment", "doc-reference", "doc-changelog",
        "doc-roadmap",
    ]
    sub_heading_re = re.compile(r'<h([2-4])\s+id="([^"]+)">([\s\S]*?)</h\1>')
    for ch in chapters:
        ch_entry = by_id.get(f"docs-{ch['id']}")
        assert ch_entry and ch_entry["section"] == "Docs" and ch_entry["path"] == f"./docs/#{ch['id']}"
        for lvl, sub_id, _raw_title in sub_heading_re.findall(ch.get("html") or ""):
            if ch["id"] == "doc-changelog" and lvl != "2":
                continue
            sub_entry = by_id.get(f"docs-{sub_id}")
            assert sub_entry and sub_entry["section"] == "Docs" and sub_entry["path"] == f"./docs/#{sub_id}"
    assert "docs-two-doorway-isolation-lease-only-mcp" in by_id
    assert "docs-dual-pool-quota-model-routing-check" in by_id

    ref_html = next(ch["html"] for ch in chapters if ch["id"] == "doc-reference")
    tool_names = re.findall(r'data-tool-name="([^"]+)"', ref_html)
    assert len(tool_names) == 28 and len(set(tool_names)) == 28
    tools_idx_blob = json.dumps([by_id["docs-28-mcp-tools"], by_id["docs-doc-reference"]], ensure_ascii=False).lower()
    missing_tools = [t for t in tool_names if t.lower() not in tools_idx_blob]
    assert not missing_tools, f"MCP tools missing from search-index.json: {missing_tools}"

    fake_home = tmp_path / "devon"
    sec_dir = fake_home / ".config" / "ag-bridge-mcp"
    sec_dir.mkdir(parents=True)
    (sec_dir / "secrets.env").write_text("BRIDGE_SECRET=SyntheticSecretToken9876\n", encoding="utf-8")
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))

    bad_dir = tmp_path / "bad_privacy"
    bad_dir.mkdir()
    (bad_dir / "search-index.json").write_text(
        json.dumps({"url": "https://internal.oaworkbench.org/admin", "note": "SyntheticSecretToken9876"}),
        encoding="utf-8",
    )
    findings = bgs.scan_showcase_privacy(bad_dir)
    assert any("hashed private identifier" in f for f in findings)
    assert any("banned host/secret literal" in f for f in findings)

    lan_pat = re.compile(r"\b[a-z0-9-]+\.lan\b", re.IGNORECASE)
    ip_pat = re.compile(r"\b(?:192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+)\b")
    extra_lits = bgs._load_extra_banned_literals()
    for idx, sample in enumerate(
        ("https://oaworkbench.org.lan/", "https://internal.projects.oaworkbench.org/", "/home/devon/secret.env")
    ):
        fp = bad_dir / f"leak_{idx}.json"
        fp.write_text(json.dumps({"leak": sample}), encoding="utf-8")
        assert bgs._scan_text_file_privacy(fp, fp.name, extra_lits, set(), lan_pat, ip_pat), (
            f"_scan_text_file_privacy failed to flag {sample}"
        )


def test_v422_nav_and_search_css_js_hygiene() -> None:
    """Verify oaw_topbar.css, docs.css, oaw_search.css, and oaw_search.js line budgets and accessibility hygiene."""
    topbar_css = (SITE_DIR / "oaw_topbar.css").read_text(encoding="utf-8")
    assert len(topbar_css.splitlines()) <= 500
    assert "!important" not in topbar_css
    assert "@layer shell" in topbar_css
    assert "@layer tokens, reset, base, layout, components;" not in topbar_css
    assert "btnViewSwitcher" not in topbar_css
    assert ".oaw-context-tabs" in topbar_css and ".oaw-context-tab" in topbar_css
    assert "@media (max-width: 679px)" in topbar_css and ".oaw-pop-mobile-tabs { display: flex; }" in topbar_css
    assert "@media (min-width: 960px)" in topbar_css
    assert ".oaw-search-kbd { display: none; }" in topbar_css and ".oaw-search-kbd { display: inline-flex; }" in topbar_css
    assert ".oaw-search-trigger {" in topbar_css

    docs_css = (SITE_DIR / "docs.css").read_text(encoding="utf-8")
    assert len(docs_css.splitlines()) <= 500
    assert "!important" not in docs_css
    assert ".docs-mobile-subbar {" in docs_css and "block-size: 38px;" in docs_css
    assert "@media (min-width: 960px)" in docs_css
    assert ".docs-rail {" in docs_css
    assert ".docs-mobile-subbar { display: none; }" not in docs_css
    assert "#docsTocToggle, .docs-toc-toggle, .docs-subbar-btn, .docs-subbar-sep { display: none; }" in docs_css

    search_css = (SITE_DIR / "oaw_search.css").read_text(encoding="utf-8")
    assert len(search_css.splitlines()) <= 400
    assert "!important" not in search_css
    assert "dialog.oaw-search-dialog:modal { overscroll-behavior: contain; }" in search_css
    backdrop_block = search_css.split("dialog.oaw-search-dialog::backdrop", 1)[1].split("}", 1)[0]
    assert "overscroll-behavior: contain;" in backdrop_block

    search_js = (SITE_DIR / "oaw_search.js").read_text(encoding="utf-8")
    assert len(search_js.splitlines()) <= 450
    assert "innerHTML" not in search_js
    assert "aria-modal" not in search_js
    assert not re.search(r'role["\']?\s*[:=]\s*["\']dialog["\']', search_js)


_VM_DOM_SHIM = r"""const assert = require("assert"), fs = require("fs"), vm = require("vm");
function matchOne(el, sel) {
  for (const part of sel.split(",").map((s) => s.trim()).filter(Boolean)) {
    let rem = part, ok = true, m;
    const tm = rem.match(/^([a-zA-Z0-9*]+)/);
    if (tm) { if (tm[1] !== "*" && el.tagName !== tm[1].toUpperCase()) ok = false; rem = rem.slice(tm[0].length); }
    while (ok && rem) {
      if (rem[0] === "." && (m = rem.match(/^\.([\w-]+)/))) { ok = el.classList.contains(m[1]); rem = rem.slice(m[0].length); }
      else if (rem[0] === "#" && (m = rem.match(/^#([\w-]+)/))) { ok = el.id === m[1]; rem = rem.slice(m[0].length); }
      else if (rem[0] === "[" && (m = rem.match(/^\[([^=\]^]+)(?:(\^?=)"([^"]*)")?\]/))) {
        const v = el.getAttribute(m[1]);
        ok = m[2] === "=" ? v === m[3] : m[2] === "^=" ? (typeof v === "string" && v.startsWith(m[3])) : v !== null;
        rem = rem.slice(m[0].length);
      } else { ok = false; break; }
    }
    if (ok) return true;
  }
  return false;
}
class Element {
  constructor(tag) {
    this.tagName = String(tag || "DIV").toUpperCase(); this.children = []; this.parentNode = null;
    this._attrs = new Map(); this.dataset = {}; this._text = ""; this.value = "";
    this.hidden = false; this.open = false; this.isContentEditable = false; this._ev = new Map();
    this.classList = {
      add: (...cs) => { const s = new Set(this.className.split(/\s+/).filter(Boolean)); cs.forEach((c) => s.add(c)); this.className = [...s].join(" "); },
      remove: (...cs) => { const s = new Set(this.className.split(/\s+/).filter(Boolean)); cs.forEach((c) => s.delete(c)); this.className = [...s].join(" "); },
      toggle: (c, f) => { const on = f === undefined ? !this.classList.contains(c) : Boolean(f); on ? this.classList.add(c) : this.classList.remove(c); return on; },
      contains: (c) => this.className.split(/\s+/).filter(Boolean).includes(c),
    };
  }
  get id() { return this._attrs.get("id") || ""; } set id(v) { this.setAttribute("id", v); }
  get className() { return this._attrs.get("class") || ""; } set className(v) { this.setAttribute("class", v); }
  get parentElement() { return this.parentNode && this.parentNode.tagName !== "#FRAG" ? this.parentNode : null; }
  get textContent() { return this.children.length ? this.children.map((c) => c.textContent).join("") : this._text; } set textContent(v) { this.children = []; this._text = String(v ?? ""); }
  setAttribute(k, v) { const key = String(k); this._attrs.set(key, String(v)); if (key === "hidden") this.hidden = true; } getAttribute(k) { return this._attrs.has(String(k)) ? this._attrs.get(String(k)) : null; }
  hasAttribute(k) { return this._attrs.has(String(k)); } removeAttribute(k) { this._attrs.delete(String(k)); if (k === "hidden") this.hidden = false; }
  appendChild(n) { if (!n) return n; if (n.tagName === "#FRAG") { n.children.slice().forEach((c) => this.appendChild(c)); return n; } n.parentNode = this; this.children.push(n); return n; }
  append(...ns) { ns.forEach((n) => this.appendChild(typeof n === "string" ? Object.assign(new Element("#TEXT"), { _text: n }) : n)); } replaceChildren(...ns) { this.children = []; this.append(...ns); }
  closest(s) { for (let c = this; c && c.tagName !== "#FRAG"; c = c.parentNode) if (matchOne(c, s)) return c; return null; }
  querySelectorAll(s) { const out = []; const w = (n) => { for (const c of n.children) if (c.tagName !== "#TEXT") { if (matchOne(c, s)) out.push(c); w(c); } }; w(this); return out; }
  querySelector(s) { return this.querySelectorAll(s)[0] || null; } addEventListener(t, fn) { if (!this._ev.has(t)) this._ev.set(t, []); this._ev.get(t).push(fn); }
  dispatchEvent(ev) { const e = Object.assign({ defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } }, ev); if (!e.target) e.target = this; (this._ev.get(e.type) || []).forEach((fn) => fn(e)); return e; }
  focus() { doc.activeElement = this; } select() {} scrollIntoView() {}
}
const root = new Element("BODY"), docEv = new Map(), fetchCalls = [], localIndex = JSON.parse(fs.readFileSync(process.argv[2], "utf-8"));
const searchBtn = Object.assign(new Element("BUTTON"), { id: "btnGlobalSearch" }), pageBtn = Object.assign(new Element("BUTTON"), { id: "pageActionBtn" }), dummyInput = Object.assign(new Element("INPUT"), { id: "dummyInput" });
searchBtn.setAttribute("data-search-index", "./search-index.json"); searchBtn.setAttribute("aria-expanded", "false"); root.append(searchBtn, pageBtn, dummyInput);
const doc = {
  readyState: "complete", body: root, activeElement: root,
  getElementById: (id) => root.querySelector(`#${id}`), querySelector: (s) => root.querySelector(s), querySelectorAll: (s) => root.querySelectorAll(s),
  createElementNS: (_ns, tag) => new Element(tag), createDocumentFragment: () => new Element("#FRAG"), createTextNode: (t) => Object.assign(new Element("#TEXT"), { _text: String(t) }),
  addEventListener: (t, fn) => { if (!docEv.has(t)) docEv.set(t, []); docEv.get(t).push(fn); },
  createElement: (tag) => {
    const el = new Element(tag);
    if (String(tag).toLowerCase() === "dialog") {
      el.returnValue = ""; el.showModal = () => { el.open = true; el.setAttribute("open", ""); };
      el.close = (rv) => { if (rv !== undefined) el.returnValue = String(rv); el.open = false; el.removeAttribute("open"); el.dispatchEvent({ type: "close" }); };
    }
    return el;
  },
};
const fireDocKey = (opts) => { const ev = { defaultPrevented: false, preventDefault() { this.defaultPrevented = true; }, target: doc.activeElement, ...opts }; (docEv.get("keydown") || []).forEach((fn) => fn(ev)); return ev; };
const loc = { href: "https://projects.oaworkbench.org/agy-nexus-mcp/", origin: "https://projects.oaworkbench.org", protocol: "https:", pathname: "/agy-nexus-mcp/", search: "", hash: "", assign: (u) => { loc.href = u; } };
const ctx = {
  window: { location: loc, history: { replaceState: () => {} }, matchMedia: () => ({ matches: false }) },
  location: loc, document: doc, Element, URL, requestAnimationFrame: (fn) => fn(), setTimeout: () => 1, clearTimeout: () => {},
  fetch: (url) => {
    fetchCalls.push(url);
    if (url === "https://projects.oaworkbench.org/agy-nexus-mcp/search-index.json") return Promise.resolve({ ok: true, json: async () => localIndex });
    if (url === "https://oaworkbench.org/search-index.json") return Promise.resolve({ ok: true, json: async () => ({ projectTitle: "OAW Home", items: [
      { title: "OAW Portal Home", summary: "Main hub", url: "https://oaworkbench.org/", section: "Home" }, { title: "Bad Backslash Host", summary: "Evil", url: "/\\evil.com", section: "Bad" },
      { title: "Bad Phish Host", summary: "Evil", url: "https://evil.example/phish", section: "Bad" }, { title: "Malformed Hash Edge", summary: "Hash test", url: "https://projects.oaworkbench.org/agy-nexus-mcp/#%ZZ", section: "Edge" },
    ] }) });
    return Promise.reject(new Error("Simulated offline sibling"));
  },
};
ctx.window.document = doc; vm.runInNewContext(fs.readFileSync(process.argv[3], "utf-8"), ctx);
"""


def _write_oaw_search_vm_probe(probe_path: Path) -> None:
    """Write a Node VM harness exercising lazy fetch, shortcuts, dedup retention, href safety, and dialog close."""
    probe_body = r"""(async () => {
  assert.strictEqual(fetchCalls.length, 0, "Zero fetch() calls allowed before opening modal");
  dummyInput.focus(); fireDocKey({ key: "/" });
  assert.strictEqual(doc.getElementById("oawSearchDialog"), null, "/ must be ignored inside <input>");
  assert.strictEqual(fetchCalls.length, 0);

  pageBtn.focus(); fireDocKey({ key: "/" });
  const dialog = doc.getElementById("oawSearchDialog");
  assert(dialog && dialog.open === true, "/ should open search dialog even when focus is on a page <button>");
  assert.strictEqual(searchBtn.getAttribute("aria-expanded"), "true");
  await new Promise((r) => setImmediate(r));
  assert(fetchCalls.includes("https://projects.oaworkbench.org/agy-nexus-mcp/search-index.json"));
  assert(!fetchCalls.some((u) => u.startsWith("https://oaworkbench.org/") || u.startsWith("https://learn.oaworkbench.org/") || u.startsWith("https://research.oaworkbench.org/")));

  const resultsEl = doc.getElementById("oawSearchResults"), links = resultsEl.querySelectorAll("a.oaw-search-item");
  assert(links.length >= 10 && links[0].getAttribute("aria-selected") === "true" && links[1].getAttribute("aria-selected") === "false");
  const input = doc.getElementById("oawSearchInput");
  input.dispatchEvent({ type: "keydown", key: "ArrowDown" });
  assert.strictEqual(links[0].getAttribute("aria-selected"), "false");
  assert.strictEqual(links[1].getAttribute("aria-selected"), "true");

  for (const expected of [
    ...localIndex.items.filter((i) => i.section === "Overview" && i.path === "./"),
    ...localIndex.items.filter((i) => i.section === "Demo" && i.path === "./demo/"),
  ]) {
    input.value = expected.title; input.dispatchEvent({ type: "input" });
    assert(resultsEl.textContent.includes(expected.title), `Dropped distinct item sharing ${expected.path}: ${expected.title}`);
  }
  for (const toolName of ["unlock_sessions", "praxis_review_bundle", "send_handoff_and_resume", "praxis_cloud_review", "polyglot_outline"]) {
    input.value = toolName; input.dispatchEvent({ type: "input" });
    const hits = resultsEl.querySelectorAll("a.oaw-search-item").map((a) => a.getAttribute("href") || "");
    assert(hits.some((h) => h.includes("/docs/#28-mcp-tools") || h.includes("/docs/#doc-reference")), `Tool not searchable in modal: ${toolName}`);
  }
  input.value = ""; input.dispatchEvent({ type: "input" });

  dialog.close("stale-return");
  assert.strictEqual(dialog.open, false);
  assert.strictEqual(dialog.returnValue, "", "close event must reset dialog.returnValue");
  assert.strictEqual(searchBtn.getAttribute("aria-expanded"), "false");

  fireDocKey({ key: "k", ctrlKey: true }); assert.strictEqual(dialog.open, true, "Ctrl+K should open search dialog");
  fireDocKey({ key: "k", ctrlKey: true }); assert.strictEqual(dialog.open, false, "Ctrl+K while open should close dialog");
  fireDocKey({ key: "k", ctrlKey: true }); assert.strictEqual(dialog.open, true);

  const allBtn = dialog.querySelector('[data-search-scope="all"]');
  allBtn.dispatchEvent({ type: "click" });
  await new Promise((r) => setImmediate(r));
  assert.strictEqual(allBtn.getAttribute("aria-pressed"), "true");
  for (const u of ["https://oaworkbench.org/search-index.json", "https://learn.oaworkbench.org/search-index.json", "https://research.oaworkbench.org/search-index.json"]) {
    assert(fetchCalls.includes(u), `Missing lazy All OAW fetch: ${u}`);
  }
  input.value = "Portal"; input.dispatchEvent({ type: "input" });
  assert(resultsEl.textContent.includes("OAW Portal Home"), "Resolved pillar manifest item should render despite sibling rejections");

  for (const badQuery of ["Bad Backslash Host", "Bad Phish Host"]) {
    input.value = badQuery; input.dispatchEvent({ type: "input" });
    assert.strictEqual(resultsEl.querySelectorAll("a.oaw-search-item").length, 0, `Unsafe href must be dropped: ${badQuery}`);
  }
  for (const badHref of ["/\\evil.com", "https://evil.example/phish"]) {
    const badLink = new Element("A"); badLink.className = "oaw-search-item"; badLink.setAttribute("href", badHref);
    resultsEl.appendChild(badLink);
    const ev = resultsEl.dispatchEvent({ type: "click", button: 0, target: badLink });
    assert.strictEqual(ev.defaultPrevented, true, `Click must preventDefault unsafe href: ${badHref}`);
    assert.strictEqual(loc.href, "https://projects.oaworkbench.org/agy-nexus-mcp/");
  }

  input.value = "Malformed Hash Edge"; input.dispatchEvent({ type: "input" });
  assert(resultsEl.textContent.includes("Malformed Hash Edge"));
  input.dispatchEvent({ type: "keydown", key: "Enter" });
  assert.strictEqual(dialog.open, false, "Malformed #%ZZ hash navigation must close cleanly without throwing");
  console.log("OAW_SEARCH_VM_OK");
})().catch((err) => { console.error(err); process.exit(1); });
"""
    probe_path.write_text(_VM_DOM_SHIM + probe_body, encoding="utf-8")


def test_v422_oaw_search_modal_node_vm(tmp_path: Path) -> None:
    """Verify web/site/oaw_search.js lazy fetch, Ctrl+K / /, 28-tool search, ArrowDown, and returnValue reset."""
    bgs = _load_script_mod("build_github_showcase")
    out_dir = tmp_path / "gh-pages"
    bgs.build_showcase(out_dir, refresh=False)

    probe_path = tmp_path / "oaw_search_vm_probe.cjs"
    _write_oaw_search_vm_probe(probe_path)
    proc = subprocess.run(
        ["node", str(probe_path), str(out_dir / "search-index.json"), str(SITE_DIR / "oaw_search.js")],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"
    assert "OAW_SEARCH_VM_OK" in proc.stdout


_DOCS_READER_PROBE_JS = r"""
const assert = require("assert"), fs = require("fs"), vm = require("vm");
const VOID = new Set(["area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr","path","circle","rect","line","polyline","polygon"]);
const dec = (s) => String(s || "").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
function matchOne(el, sel) {
  for (const part of sel.split(",").map((s) => s.trim()).filter(Boolean)) {
    let rem = part, ok = true, m;
    const tm = rem.match(/^([a-zA-Z0-9*]+)/);
    if (tm) { if (tm[1] !== "*" && el.tagName !== tm[1].toUpperCase()) ok = false; rem = rem.slice(tm[0].length); }
    while (ok && rem) {
      if (rem[0] === "." && (m = rem.match(/^\.([\w-]+)/))) { ok = el.classList.contains(m[1]); rem = rem.slice(m[0].length); }
      else if (rem[0] === "#" && (m = rem.match(/^#([\w-]+)/))) { ok = el.id === m[1]; rem = rem.slice(m[0].length); }
      else if (rem[0] === "[" && (m = rem.match(/^\[([^=\]^]+)(?:(\^?=)["']([^"']*)["'])?\]/))) {
        const v = el.getAttribute(m[1]);
        ok = m[2] === "=" ? v === m[3] : m[2] === "^=" ? (typeof v === "string" && v.startsWith(m[3])) : v !== null;
        rem = rem.slice(m[0].length);
      } else { ok = false; break; }
    }
    if (ok) return true;
  }
  return false;
}
class Element {
  constructor(tag) {
    this.tagName = String(tag || "DIV").toUpperCase(); this.children = []; this.parentNode = null;
    this._attrs = new Map(); this.dataset = {}; this._text = ""; this.value = ""; this.hidden = false; this.open = false; this._ev = new Map();
    this.classList = {
      add: (...cs) => { const s = new Set(this.className.split(/\s+/).filter(Boolean)); cs.forEach((c) => s.add(c)); this.className = [...s].join(" "); },
      remove: (...cs) => { const s = new Set(this.className.split(/\s+/).filter(Boolean)); cs.forEach((c) => s.delete(c)); this.className = [...s].join(" "); },
      toggle: (c, f) => { const on = f === undefined ? !this.classList.contains(c) : Boolean(f); on ? this.classList.add(c) : this.classList.remove(c); return on; },
      contains: (c) => this.className.split(/\s+/).filter(Boolean).includes(c),
    };
  }
  get id() { return this._attrs.get("id") || ""; } set id(v) { this.setAttribute("id", v); }
  get className() { return this._attrs.get("class") || ""; } set className(v) { this.setAttribute("class", v); }
  get firstElementChild() { return this.children[0] || null; }
  get nextElementSibling() { const k = this.parentNode?.children; const i = k ? k.indexOf(this) : -1; return i >= 0 ? (k[i + 1] || null) : null; }
  get parentElement() { return this.parentNode && this.parentNode.tagName !== "#FRAG" ? this.parentNode : null; }
  get attributes() { return [...this._attrs.entries()].map(([name, value]) => ({ name, value })); }
  get textContent() { return this.children.length ? this.children.map((c) => c.textContent).join("") : this._text; } set textContent(v) { this.children = []; this._text = String(v ?? ""); }
  setAttribute(k, v) { const key = String(k); this._attrs.set(key, String(v)); if (key === "hidden") this.hidden = true; } getAttribute(k) { return this._attrs.has(String(k)) ? this._attrs.get(String(k)) : null; }
  hasAttribute(k) { return this._attrs.has(String(k)); } removeAttribute(k) { this._attrs.delete(String(k)); if (k === "hidden") this.hidden = false; }
  appendChild(n) { if (!n) return n; if (n.tagName === "#FRAG") { n.children.slice().forEach((c) => this.appendChild(c)); return n; } n.parentNode = this; this.children.push(n); return n; }
  append(...ns) { ns.forEach((n) => this.appendChild(typeof n === "string" ? Object.assign(new Element("#TEXT"), { _text: n }) : n)); } replaceChildren(...ns) { this.children = []; this.append(...ns); }
  insertBefore(n, r) { const i = this.children.indexOf(r); if (i < 0) return this.appendChild(n); n.parentNode = this; this.children.splice(i, 0, n); return n; }
  insertAdjacentElement(p, n) { if (p === "afterend" && this.parentNode) { const i = this.parentNode.children.indexOf(this); n.parentNode = this.parentNode; this.parentNode.children.splice(i + 1, 0, n); } return n; }
  remove() { if (this.parentNode) this.parentNode.children = this.parentNode.children.filter((c) => c !== this); }
  closest(s) { for (let c = this; c && c.tagName !== "#FRAG"; c = c.parentNode) if (matchOne(c, s)) return c; return null; }
  querySelectorAll(s) { const out = []; const w = (n) => { for (const c of n.children) if (c.tagName !== "#TEXT") { if (matchOne(c, s)) out.push(c); w(c); } }; w(this); return out; }
  querySelector(s) { return this.querySelectorAll(s)[0] || null; } addEventListener(t, fn) { if (!this._ev.has(t)) this._ev.set(t, []); this._ev.get(t).push(fn); }
  dispatchEvent(ev) { const e = Object.assign({ defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } }, ev); if (!e.target) e.target = this; (this._ev.get(e.type) || []).forEach((fn) => fn(e)); return e; }
  focus() { doc.activeElement = this; } scrollIntoView() {}
}
function parseHtmlInto(frag, html) {
  const st = [frag], re = /<(\/?)([a-zA-Z0-9:-]+)([^>]*)>|([^<]+)/g;
  for (let m; (m = re.exec(String(html || ""))); ) {
    if (m[4] !== undefined) { st[st.length - 1].append(dec(m[4])); continue; }
    const tag = m[2].toLowerCase();
    if (m[1]) { while (st.length > 1 && st[st.length - 1].tagName !== tag.toUpperCase()) st.pop(); if (st.length > 1) st.pop(); continue; }
    const el = new Element(tag);
    for (const am of m[3].matchAll(/([a-zA-Z0-9:-]+)(?:="([^"]*)")?/g)) el.setAttribute(am[1], dec(am[2] ?? ""));
    st[st.length - 1].appendChild(el);
    if (!VOID.has(tag) && !m[3].trim().endsWith("/")) st.push(el);
  }
}
const root = new Element("BODY"), byIdMap = new Map(), docEv = new Map(), add = (t, id, p = root, a = {}) => { const el = new Element(t); el.id = id; Object.entries(a).forEach(([k, v]) => el.setAttribute(k, v)); p.appendChild(el); byIdMap.set(id, el); return el; };
const tocList = add("UL", "docsTocList", add("NAV", "docsTocNav")), host = add("ARTICLE", "docsArticleHost"), pager = add("NAV", "docsPager");
add("INPUT", "docsSearchInput"); add("BUTTON", "docsSearchClearBtn"); add("SPAN", "docsSearchStatus");
const empty = add("SECTION", "docsEmptyState", root, { hidden: "" }); add("SPAN", "docsEmptyQuery", empty); add("BUTTON", "docsResetSearchBtn", empty, { "data-docs-reset": "1" });
const subbar = add("DIV", "docsMobileSubbar"); add("BUTTON", "docsTocToggle", subbar);
const ol = add("OL", "docsBreadcrumbList", add("NAV", "docsBreadcrumbNav", subbar));
const curChap = add("A", "docsCurrentChapterTitle", add("LI", "docsChapterCrumb", ol)), secCrumb = add("LI", "docsSectionCrumb", ol, { hidden: "" }), curSec = add("A", "docsCurrentSectionTitle", secCrumb);
const dialog = add("DIALOG", "docsTocDialog", root, { class: "docs-toc-dialog", closedby: "any" }); add("UL", "docsTocModalList", dialog);
const loc = { hash: "", search: "", pathname: "/docs/", href: "https://example.test/docs/" }, hist = { replaceState: (_s, _t, u) => { loc.hash = u; } };
const doc = { readyState: "complete", documentElement: { dataset: {} }, body: root, activeElement: null, getElementById: (id) => byIdMap.get(id) || root.querySelector(`#${id}`), createElement: (t) => { const el = new Element(t); if (t.toLowerCase() === "template") { el.content = new Element("#FRAG"); Object.defineProperty(el, "innerHTML", { set(v) { el.content.children = []; parseHtmlInto(el.content, v); } }); } return el; }, createElementNS: (_ns, t) => new Element(t), createDocumentFragment: () => new Element("#FRAG"), querySelector: (s) => root.querySelector(s), querySelectorAll: (s) => root.querySelectorAll(s), addEventListener: (t, fn) => { if (!docEv.has(t)) docEv.set(t, []); docEv.get(t).push(fn); } };
const ctx = { window: { location: loc, history: hist, matchMedia: () => ({ matches: false, addEventListener: () => {} }), addEventListener: () => {} }, location: loc, history: hist, document: doc, Element, requestAnimationFrame: (fn) => fn(), setTimeout: () => 1, clearTimeout: () => {} };
ctx.window.document = doc; vm.runInNewContext(fs.readFileSync(process.argv[2], "utf-8"), ctx); vm.runInNewContext(fs.readFileSync(process.argv[3], "utf-8"), ctx);
const fireClick = (el) => { const ev = { type: "click", target: el, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } }; for (let n = el; n; n = n.parentNode) n.dispatchEvent?.(ev); (docEv.get("click") || []).forEach((fn) => fn(ev)); };
const chIds = ["doc-overview","doc-concepts","doc-quickstart","doc-everyday-workflows","doc-studio-tour","doc-architecture","doc-deployment","doc-reference","doc-changelog","doc-roadmap"];
assert.strictEqual(tocList.querySelectorAll(".docs-toc-item").length, 10);
assert.strictEqual(host.children.length, 1); assert.strictEqual(host.firstElementChild.id, "doc-overview");
assert.strictEqual(tocList.querySelector('[data-subs-for="doc-overview"]').hidden, false);
for (const cid of chIds.slice(1)) assert.strictEqual(tocList.querySelector(`[data-subs-for="${cid}"]`).hidden, true);
fireClick(pager.querySelector('[data-dir="next"]'));
assert.strictEqual(host.children.length, 1); assert.strictEqual(host.firstElementChild.id, "doc-concepts");
assert.strictEqual(tocList.querySelector('[data-subs-for="doc-overview"]').hidden, true);
assert.strictEqual(tocList.querySelector('[data-subs-for="doc-concepts"]').hidden, false);
fireClick(pager.querySelector('[data-dir="prev"]')); assert.strictEqual(host.firstElementChild.id, "doc-overview");
for (const [alias, expected] of [["#doc-common-terms","doc-concepts"],["#doc-overview","doc-overview"],["#doc-how-it-is-built","doc-architecture"],["#doc-pricing","doc-reference"]]) {
  assert(ctx.window.AgyDocsApp.navigateHash(alias, false, true)); assert.strictEqual(host.firstElementChild.id, expected);
}
const cards = host.querySelectorAll(".doc-tool-card"), status = host.querySelector("#docsToolFilterStatus");
assert.strictEqual(cards.length, 28);
for (const [grp, cnt] of [["Session & Access",4],["Workspace & Media",4],["Handoffs & Notes",11],["Telemetry & Cloud",6],["Praxis Code Index",3],["all",28]]) {
  const chip = host.querySelector(`[data-tool-filter="${grp}"]`); assert(chip); fireClick(chip);
  assert.strictEqual(chip.getAttribute("aria-pressed"), "true");
  assert.strictEqual(cards.filter((c) => !c.hidden).length, cnt);
  assert(status.textContent.includes(`Showing ${cnt} of 28 tools`));
}
assert(ctx.window.AgyDocsApp.navigateHash("#doc-changelog", false, true));
assert(curChap.textContent.includes("09 · Changelog"));
assert(ctx.window.AgyDocsApp.navigateHash("#doc-roadmap", false, true));
assert.strictEqual(pager.querySelector('[data-dir="next"]').getAttribute("aria-disabled"), "true");
assert(curChap.textContent.includes("10 ·")); console.log("DOCS_READER_VM_OK");
"""


def test_v422_docs_reader_accordion_pager_and_tool_filter_node_vm(tmp_path: Path) -> None:
    """Verify Accordion TOC collapse/expand, Single-Chapter mode, Prev/Next pager, aliases, and Ch 08 5-category filter chips."""
    bgs = _load_script_mod("build_github_showcase")
    out_dir = tmp_path / "gh-pages"
    bgs.build_showcase(out_dir, refresh=False)

    probe_path = tmp_path / "docs_reader_vm_probe.cjs"
    probe_path.write_text(_DOCS_READER_PROBE_JS, encoding="utf-8")
    proc = subprocess.run(
        ["node", str(probe_path), str(out_dir / "docs" / "docs_data.js"), str(SITE_DIR / "docs_app.js")],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"
    assert "DOCS_READER_VM_OK" in proc.stdout

