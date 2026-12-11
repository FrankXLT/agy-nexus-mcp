"""Wave 1 UI lock, CSS/HTML geometry, and Node VM functional contract tests."""

from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB_INDEX, V9_INDEX = ROOT / "web" / "index.html", ROOT / "web" / "v9" / "index.html"
EXT_CSS = ROOT / "web" / "v9" / "v9_profile_drawer_ext.css"
MARKUP_JS = ROOT / "web" / "v9" / "v9_issue_markup.js"
AUTH_JS = ROOT / "web" / "v9" / "v9_github_auth.js"
TRACKER_JS = ROOT / "web" / "v9" / "v9_issue_tracker.js"
DRAWER_JS = ROOT / "web" / "v9" / "v9_profile_drawer.js"
DEMO_JS = ROOT / "web" / "v9" / "v9_demo_adapter.js"
APP_JS = ROOT / "web" / "v9" / "v9_app.js"
WORKFLOWS_MD = ROOT / "docs" / "WORKFLOWS.md"
UI_LOCK_JSON = ROOT / "tests" / "ui_lock_5_2_1.json"

WAVE1_NEW_CODE_FILES = [
    ROOT / "src" / "agy_nexus" / "github_auth.py",
    ROOT / "src" / "agy_nexus" / "github_issues.py",
    ROOT / "src" / "agy_nexus" / "github_web_routes.py",
    ROOT / "tests" / "test_v530_wave1_github_issues.py",
    Path(__file__).resolve(),
    AUTH_JS, MARKUP_JS, TRACKER_JS, EXT_CSS, APP_JS,
]
WAVE1_HYGIENE_ASSETS = [EXT_CSS, MARKUP_JS, AUTH_JS, TRACKER_JS, DRAWER_JS, WORKFLOWS_MD]
FORBIDDEN_ROLE = "oper" + "ator"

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
  const parts = sel.match(/(?:#[\w-]+|\.[\w-]+|\[[^\]]+\]|[\w-]+)/g) || [];
  for (const p of parts) {
    if (p[0] === "#") { if (el.id !== p.slice(1)) return false; }
    else if (p[0] === ".") { if (!el.classList.contains(p.slice(1))) return false; }
    else if (p[0] === "[") {
      const m = p.match(/^\[([\w-]+)(?:=(?:"([^"]*)"|'([^']*)'|([^\]]*)))?\]$/);
      if (!m) return false;
      const val = el.getAttribute(m[1]), exp = m[2] ?? m[3] ?? m[4];
      if (val === null || (exp !== undefined && val !== exp)) return false;
    } else if (el.tagName.toLowerCase() !== p.toLowerCase()) return false;
  }
  return parts.length > 0;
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
  const root = [], stack = [{ children: root }], voidT = new Set(["img", "input", "br", "hr", "meta", "link", "path", "circle", "rect"]);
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
      this._attrs = new Map(); this._cls = ""; this._listeners = new Map(); this.style = {}; this.value = ""; this.open = false;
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
    get disabled() { return this.hasAttribute("disabled"); }
    set disabled(v) { v ? this.setAttribute("disabled", "") : this.removeAttribute("disabled"); }
    get previousElementSibling() { const els = (this.parentNode?.children || []).filter((c) => c.nodeType === 1); const i = els.indexOf(this); return i > 0 ? els[i - 1] : null; }
    get textContent() { return this.children.map((c) => (c.nodeType === 3 ? c.nodeValue : c.textContent)).join(""); }
    set textContent(v) { this.children = [{ nodeType: 3, nodeValue: String(v ?? ""), parentNode: this }]; }
    get innerHTML() { return this._rawHtml || this.textContent; }
    set innerHTML(h) { this._rawHtml = String(h || ""); this.children = parseHtml(this._rawHtml, document); this._indexIds(this); }
    _indexIds(n) { if (!n || n.nodeType !== 1) return; if (n.id) byId.set(n.id, n); for (const c of n.children) if (c.nodeType === 1) { c.parentNode = n; this._indexIds(c); } }
    setAttribute(k, v) { const key = String(k).toLowerCase(), val = String(v ?? ""); this._attrs.set(key, val); if (key === "class") this._cls = val; if (key === "id" && val) byId.set(val, this); }
    getAttribute(k) { const key = String(k).toLowerCase(); return key === "class" ? (this._cls || null) : (this._attrs.has(key) ? this._attrs.get(key) : null); }
    hasAttribute(k) { return this._attrs.has(String(k).toLowerCase()); }
    removeAttribute(k) { this._attrs.delete(String(k).toLowerCase()); }
    appendChild(c) { if (c) { c.parentNode = this; this.children.push(c); this._indexIds(c); } return c; }
    prepend(c) { if (c) { c.parentNode = this; this.children.unshift(c); this._indexIds(c); } return c; }
    removeChild(c) { const i = this.children.indexOf(c); if (i >= 0) this.children.splice(i, 1); return c; }
    remove() { this.parentNode?.removeChild?.(this); }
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
    showModal() { this.open = true; this.setAttribute("open", ""); }
    close() { this.open = false; this.removeAttribute("open"); }
    getBoundingClientRect() { return { left: 0, top: 0, width: this.width || 100, height: this.height || 80, right: this.width || 100, bottom: this.height || 80 }; }
  }
  const document = {
    readyState: "complete", documentElement: new MockEl("html"), head: new MockEl("head"), body: new MockEl("body"),
    createElement: (t) => new MockEl(t), createElementNS: (_ns, t) => new MockEl(t), createTextNode: (t) => ({ nodeType: 3, nodeValue: String(t ?? "") }),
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


def _run_node_vm(script: str) -> dict:
    proc = subprocess.run(["node", "-e", script], capture_output=True, text=True, check=False, timeout=20)
    assert proc.returncode == 0, f"Node VM failed:\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def test_wave1_file_sync_hygiene_and_ceilings() -> None:
    """Verify HTML byte-sync, zero forbidden tokens/non-ASCII, and <=500L modular ceilings."""
    assert WEB_INDEX.read_bytes() == V9_INDEX.read_bytes(), "web/index.html != web/v9/index.html"
    for path in WAVE1_HYGIENE_ASSETS:
        text = path.read_text(encoding="utf-8")
        assert "!important" not in text.lower(), f"!important found in {path}"
        assert FORBIDDEN_ROLE not in text.lower(), f"Forbidden role string found in {path}"
        if path != WORKFLOWS_MD:
            assert text.isascii(), f"Non-ASCII character found in {path}"
        else:
            wave1_lines = [ln for ln in text.splitlines() if any(k in ln for k in ("v5.3", "OAW GitHub", "Community Pulse", "Issue Sub-Switcher", "Visual Screen Tagging"))]
            assert wave1_lines
            for ln in wave1_lines:
                assert not any(0x1F000 <= ord(c) <= 0x1FAFF for c in ln), f"Emoji in Wave 1 docs line: {ln}"

    for mod in WAVE1_NEW_CODE_FILES:
        line_count = len(mod.read_text(encoding="utf-8").splitlines())
        assert line_count <= 500, f"Modular ceiling exceeded ({line_count} > 500L): {mod}"


def test_ui_lock_topbar_and_github_header_geometry() -> None:
    """Enforce topbar #v9ProfileBtn, responsive 30px ring collapse, and 28px header pills."""
    lock = json.loads(UI_LOCK_JSON.read_text(encoding="utf-8"))
    html, css, auth_js = V9_INDEX.read_text(encoding="utf-8"), EXT_CSS.read_text(encoding="utf-8"), AUTH_JS.read_text(encoding="utf-8")

    topbar_html = re.search(r'<header id="v9Topbar"[\s\S]*?</header>', html).group(0)
    for req_id in lock["chrome"]["topbar_required_ids"]:
        assert f'id="{req_id}"' in topbar_html
    for bad_id in lock["chrome"]["topbar_forbidden_ids"]:
        assert f'id="{bad_id}"' not in topbar_html

    prof_btn = re.search(r'<button[^>]*id="v9ProfileBtn"[^>]*>[\s\S]*?</button>', topbar_html).group(0)
    assert "va-tb-btn" in prof_btn and 'id="v9ProfileAvatarImg"' in prof_btn and 'id="v9ProfileHandle"' in prof_btn
    assert re.search(r'<img[^>]*id="v9ProfileAvatarImg"[^>]*src="data:image/png;base64,', prof_btn)

    drawer_html = re.search(r'<dialog id="v9ProfileDrawer"[\s\S]*?</dialog>', html).group(0)
    for req_id in lock["chrome"]["profile_drawer_required_ids"]:
        assert f'id="{req_id}"' in drawer_html
    assert re.search(r'<img[^>]*id="v9DrawerAvatarImg"[^>]*src="data:image/png;base64,', drawer_html)

    header_html = re.search(r'<header class="v9-profile-header">[\s\S]*?</header>', drawer_html).group(0)
    assert 'id="v9GhHeaderSignInBtn" class="v9-gh-signin-pill"' in header_html
    assert 'width="15" height="15"' in header_html and 'width="15" height="15"' in auth_js
    assert 'id="v9GhHeaderDisconnectBtn"' in header_html

    assert re.search(r"@media \(max-width:\s*639px\)\s*\{[^}]*#v9ProfileHandle[^}]*display:\s*none", css, re.S)
    assert re.search(r"@media \(max-width:\s*639px\)\s*\{[\s\S]*?#v9ProfileBtn\.v9-profile-btn--signed\s*\{[^}]*inline-size:\s*30px[^}]*border-radius:\s*50%", css)
    assert re.search(r"html\.v9-gh-signed-in #v9ProfileBtn\.v9-profile-btn--signed\s*\{[^}]*block-size:\s*30px", css, re.S)
    assert re.search(r"#v9GhHeaderSignInBtn,\s*\.v9-gh-signin-pill[^{]*\{[^}]*block-size:\s*28px", css, re.S)
    assert re.search(r"#v9GhHeaderSignInBtn svg,\s*\.v9-gh-signin-pill svg[^{]*\{[^}]*inline-size:\s*15px;\s*block-size:\s*15px", css, re.S)
    assert re.search(r"\.v9-profile-header\s*\{[^}]*flex-wrap:\s*nowrap", css, re.S)
    assert re.search(r"#v9GhHeaderDisconnectBtn\s*\{[^}]*block-size:\s*28px[^}]*white-space:\s*nowrap", css, re.S)


def _extract_media_blocks(text: str, needle: str) -> str:
    out, idx = [], 0
    while (pos := text.find(needle, idx)) != -1:
        start = text.find("{", pos)
        if start == -1:
            break
        depth, cur = 1, start + 1
        while cur < len(text) and depth > 0:
            depth += (text[cur] == "{") - (text[cur] == "}")
            cur += 1
        out.append(text[pos:cur])
        idx = cur
    return "\n".join(out)


def test_ui_lock_issue_subnav_markup_dialog_and_card_actions() -> None:
    """Enforce Issue Sub-Switcher (28/24px), Markup Dialog, and right-tucked 28px actions."""
    html, css = V9_INDEX.read_text(encoding="utf-8"), EXT_CSS.read_text(encoding="utf-8")
    markup_js, tracker_js = MARKUP_JS.read_text(encoding="utf-8"), TRACKER_JS.read_text(encoding="utf-8")

    assert 'id="v9IssueSubnav"' in tracker_js and "v9-issue-subnav" in tracker_js
    subnav_tpl = re.search(r'id="v9IssueSubnav"[\s\S]*?</div>', tracker_js).group(0)
    assert "v9-caret-seg-btn" in subnav_tpl and "va-tb-btn" not in subnav_tpl
    for label in ("Known on This Version", "My Issues", "Report New"):
        assert label in tracker_js
    assert re.search(r"\.v9-issue-subnav\s*\{[^}]*block-size:\s*28px", css, re.S)
    assert re.search(r"\.v9-issue-subnav \.v9-caret-seg-btn[^{]*\{[^}]*block-size:\s*24px", css, re.S)
    assert re.search(r'\.v9-issue-subnav \.v9-caret-seg-btn:is\(\[aria-selected="true"\][^{]*\{[^}]*border-color:[^}]*font-weight:\s*600;\s*box-shadow:', css, re.S)
    input_rules = re.findall(r"[^{}\n]*\.v9-input\b[^{]*\{([^}]*)\}", css, re.S)
    assert any(re.search(r"(?:height|block-size):\s*32px", b) and re.search(r"(?:max-height|max-block-size):\s*36px", b) for b in input_rules)

    assert '<dialog id="v9IssueMarkupDialog" class="v9-dialog v9-markup-dialog" closedby="any"' in html
    assert 'dlg.setAttribute("closedby", "any")' in markup_js
    assert re.search(r"dialog#v9IssueMarkupDialog:modal[^{]*\{[^}]*overscroll-behavior:\s*contain", css, re.S)
    assert re.search(r"dialog#v9IssueMarkupDialog::backdrop[^{]*\{[^}]*overscroll-behavior:\s*contain", css, re.S)
    assert re.search(r"\.v9-markup-stage\s*\{[^}]*touch-action:\s*none", css, re.S)
    assert re.search(r"#v9MarkupCanvas[^{]*\{[^}]*touch-action:\s*none", css, re.S)
    assert "touch-action:none" in markup_js
    assert re.search(r"\.v9-markup-tools\s*\{[^}]*block-size:\s*28px[^}]*border-radius:", css, re.S)
    assert re.search(r"\.v9-markup-tools \.v9-markup-btn[^{]*\{[^}]*block-size:\s*24px", css, re.S)
    assert "height:28px" in markup_js and "height:24px" in markup_js and "border-radius:var(--r-pill" in markup_js
    for label, src in (("ext.css", css), ("markup.js", markup_js)):
        coarse = _extract_media_blocks(src, "pointer: coarse") or _extract_media_blocks(src, "pointer:coarse")
        assert coarse and re.search(r"min-(?:block-size|height)\s*:\s*24px", coarse) and re.search(r"min-(?:block-size|height)\s*:\s*28px", coarse), label

    assert re.search(r"\.v9-issue-card-foot \.v9-card-action-btn,\s*#v9DrawerNewsfeedSlot \.v9-card-action-btn\s*\{[^}]*margin-inline-start:\s*auto;\s*block-size:\s*28px", css, re.S)
    assert 'id="v9PulseRefreshBtn" class="v9-card-action-btn"' in tracker_js
    assert 'id="v9KnownRefreshBtn" class="v9-card-action-btn"' in tracker_js


def test_node_vm_issue_markup_redaction_and_pin_order() -> None:
    """Verify flattenCanvasBuffer permanently masks #0B0D12 pixels and preserves 1..N order."""
    script = f"""
const vm = require("vm"), fs = require("fs");
{_DOM_MOCK_JS}
const {{ document }} = createMockDom(), fillTextCalls = [], origCreate = document.createElement.bind(document);
const hexRgba = (c) => {{ const m = String(c || "").match(/^#([0-9a-f]{{6}})$/i); return m ? [parseInt(m[1].slice(0,2),16), parseInt(m[1].slice(2,4),16), parseInt(m[1].slice(4,6),16), 255] : null; }};
function makePixelCanvas(w, h, fill) {{
  const el = origCreate("canvas"), pixels = new Uint8ClampedArray(w * h * 4);
  if (fill) for (let i = 0; i < pixels.length; i += 4) {{ pixels[i]=fill[0]; pixels[i+1]=fill[1]; pixels[i+2]=fill[2]; pixels[i+3]=fill[3]; }}
  const paintRect = (x, y, rw, rh, rgba) => {{
    const x0 = Math.max(0, Math.floor(x)), y0 = Math.max(0, Math.floor(y)), x1 = Math.min(w, Math.ceil(x + rw)), y1 = Math.min(h, Math.ceil(y + rh));
    for (let py = y0; py < y1; py += 1) for (let px = x0; px < x1; px += 1) {{ const o = (py * w + px) * 4; pixels[o]=rgba[0]; pixels[o+1]=rgba[1]; pixels[o+2]=rgba[2]; pixels[o+3]=rgba[3]; }}
  }};
  const ctx = {{
    fillStyle: "#000000", strokeStyle: "#000000", globalAlpha: 1, globalCompositeOperation: "source-over", lineWidth: 1, font: "",
    save() {{}}, restore() {{}}, beginPath() {{}}, closePath() {{}}, moveTo() {{}}, arcTo() {{}}, arc() {{}}, rect() {{}}, roundRect() {{}},
    fill() {{}}, stroke() {{}}, strokeRect() {{}}, setLineDash() {{}}, measureText: (t) => ({{ width: String(t || "").length * 8 }}),
    fillText(t) {{ fillTextCalls.push(String(t)); }}, clearRect(x, y, rw, rh) {{ paintRect(x, y, rw, rh, [0,0,0,0]); }},
    drawImage(src) {{ if (src?._pixels) pixels.set(src._pixels); }},
    fillRect(x, y, rw, rh) {{ const c = hexRgba(this.fillStyle); if (c && this.globalAlpha === 1 && this.globalCompositeOperation === "source-over") paintRect(x, y, rw, rh, c); }},
  }};
  el.width = w; el.height = h; el._pixels = pixels; el.ownerDocument = document; el.getContext = () => ctx; el.toDataURL = () => "data:image/png;base64,AA==";
  el.getPixel = (px, py) => Array.from(pixels.slice((py * w + px) * 4, (py * w + px) * 4 + 4)); return el;
}}
document.createElement = (t) => t.toLowerCase() === "canvas" ? makePixelCanvas(100, 80, [0,0,0,0]) : origCreate(t);
const ctxObj = {{ window: null, document, setTimeout, clearTimeout, URL: {{ createObjectURL: () => "", revokeObjectURL() {{}} }}, getComputedStyle: () => ({{ getPropertyValue: () => "" }}) }};
ctxObj.window = ctxObj; vm.createContext(ctxObj);
vm.runInContext(fs.readFileSync({json.dumps(str(MARKUP_JS))}, "utf8"), ctxObj);
const src = makePixelCanvas(100, 80, [200, 210, 220, 255]);
const out = ctxObj.V9.IssueMarkup.flattenCanvasBuffer(src, [
  {{ type: "redact", x: 0.1, y: 0.2, w: 0.3, h: 0.25 }}, {{ type: "pin", x: 0.7, y: 0.3, note: "1" }},
  {{ type: "box", x: 0.55, y: 0.5, w: 0.2, h: 0.2, note: "2" }}, {{ type: "pin", x: 0.85, y: 0.8, note: "3" }},
]);
(async () => {{
  const src2 = makePixelCanvas(100, 80, [200, 210, 220, 255]); let exported = null;
  ctxObj.V9.IssueMarkup.openWithCanvas(src2, (p) => {{ exported = p; }});
  const cEl = document.getElementById("v9MarkupCanvas");
  const drag = (pid, x0, y0, x1, y1) => {{ cEl.dispatchEvent({{ type: "pointerdown", button: 0, pointerId: pid, clientX: x0, clientY: y0 }}); cEl.dispatchEvent({{ type: "pointerup", button: 0, pointerId: pid, clientX: x1, clientY: y1 }}); }};
  drag(1, 10, 16, 40, 36);
  document.querySelector('[data-markup-tool="pin"]').click(); drag(2, 70, 24, 70, 24);
  document.querySelector('[data-markup-tool="box"]').click(); drag(3, 55, 40, 75, 56);
  document.getElementById("v9MarkupAddPinBtn").click();
  document.querySelectorAll(".v9-markup-note-input").forEach((inp, i) => {{ inp.value = ["Check header", "Check card", "Check footer"][i]; inp.dispatchEvent({{ type: "input", bubbles: true, target: inp }}); }});
  await ctxObj.V9.IssueMarkup.flattenAndExport();
  console.log(JSON.stringify({{
    inRect: [out.getPixel(10, 16), out.getPixel(25, 25), out.getPixel(39, 35)], outRect: [out.getPixel(5, 5), out.getPixel(9, 16), out.getPixel(40, 36)],
    srcPixel: src.getPixel(25, 25), labels: fillTextCalls, redacts: exported?.redactionCount, pins: exported?.pins?.map((p) => [p.number, p.label, p.note]),
  }}));
}})();
"""
    res = _run_node_vm(script)
    assert res["inRect"] == [[11, 13, 18, 255]] * 3
    assert res["outRect"] == [[200, 210, 220, 255]] * 3
    assert res["srcPixel"] == [200, 210, 220, 255]
    assert res["labels"][:3] == ["1", "#2", "3"] and res["redacts"] == 1
    assert res["pins"] == [[1, "Pin #1", "Check header"], [2, "Box #2", "Check card"], [3, "Pin #3", "Check footer"]]


def test_node_vm_github_auth_issue_tracker_and_pulse() -> None:
    """Verify signed-out, @octo-demo signed-in toggle, My Issues, and Community Pulse."""
    script = f"""
const vm = require("vm"), fs = require("fs");
{_DOM_MOCK_JS}
const {{ document }} = createMockDom();
document.body.innerHTML = `<button id="v9ProfileBtn" class="va-tb-btn v9-profile-btn"><svg class="v9-profile-avatar"></svg><img id="v9ProfileAvatarImg" class="hidden" /><span id="v9ProfileHandle" class="hidden"></span></button><dialog id="v9ProfileDrawer" class="v9-profile-drawer"><header class="v9-profile-header"><div class="v9-profile-ident"><svg class="v9-profile-avatar-lg"></svg><img id="v9DrawerAvatarImg" class="v9-drawer-avatar-img hidden" /><span id="v9ProfileAuthStatus"></span><span id="v9ProfileReadinessPill">Local</span></div><div class="v9-profile-header-actions"><button id="v9GhHeaderSignInBtn" class="v9-gh-signin-pill"></button><button id="v9GhHeaderDisconnectBtn" class="v9-card-action-btn hidden"></button><button id="v9ProfileDrawerCloseBtn"></button></div></header><div id="v9DrawerNavTabs"><button data-drawer-tab="profile"></button><button data-drawer-tab="newsfeed"></button><button data-drawer-tab="issue"></button></div><section id="v9DrawerPanelProfile" data-drawer-panel="profile"><div id="v9GhProfileCard"></div></section><section id="v9DrawerPanelNewsfeed" data-drawer-panel="newsfeed"><div id="v9DrawerNewsfeedSlot"></div></section><section id="v9DrawerPanelIssue" data-drawer-panel="issue"><div id="v9DrawerIssueSlot"></div></section></dialog>`;
const store = new Map(), v9 = {{ state: {{ demoMode: true, version: "5.3.0" }} }};
const ctxObj = {{
  window: null, document, setTimeout, clearTimeout, URL, V9: v9, AgyV9: v9,
  CustomEvent: class CustomEvent {{ constructor(t, o) {{ this.type = t; this.detail = o?.detail; }} }},
  localStorage: {{ getItem: (k) => store.get(k) ?? null, setItem: (k, v) => store.set(k, String(v)), removeItem: (k) => store.delete(k) }},
  location: {{ href: "http://127.0.0.1:8765/web/v9/?demo=1", origin: "http://127.0.0.1:8765", search: "?demo=1", hash: "" }},
  matchMedia: () => ({{ matches: false, addEventListener() {{}} }}), fetch: async () => ({{ ok: false, status: 404, json: async () => ({{}}) }}),
  addEventListener: (ev, fn) => document.addEventListener(ev, fn), removeEventListener: (ev, fn) => document.removeEventListener(ev, fn), dispatchEvent: (ev) => document.dispatchEvent(ev),
}};
ctxObj.window = ctxObj; vm.createContext(ctxObj);
for (const fp of {json.dumps([str(DEMO_JS), str(DRAWER_JS), str(AUTH_JS), str(TRACKER_JS)])}) vm.runInContext(fs.readFileSync(fp, "utf8"), ctxObj);
const flush = (ms = 35) => new Promise((r) => setTimeout(r, ms));
(async () => {{
  ctxObj.V9.GitHubAuth.init(); ctxObj.V9.IssueTracker.init(); await flush();
  const signedOutHeader = document.getElementById("v9GhHeaderSignInBtn").textContent, knownHtml = document.getElementById("v9DrawerIssueSlot").innerHTML;
  const subnavLabels = document.querySelectorAll("#v9IssueSubnav [data-issue-tab]").map((b) => b.textContent);
  const subnavClasses = document.querySelectorAll("#v9IssueSubnav [data-issue-tab]").map((b) => b.className);
  ctxObj.V9.IssueTracker.switchIssueTab("mine"); await flush();
  const mineSignedOutHtml = document.getElementById("v9DrawerIssueSlot").innerHTML;
  ctxObj.V9.GitHubAuth.openSignInPrompt(); await flush();
  document.getElementById("v9GhDemoPreviewBtn").click(); await flush();
  console.log(JSON.stringify({{
    signedOutHeader, knownHtml, subnavLabels, subnavClasses, mineSignedOutHtml,
    handleText: document.getElementById("v9ProfileHandle").textContent, handleHidden: document.getElementById("v9ProfileHandle").classList.contains("hidden"),
    discText: document.getElementById("v9GhHeaderDisconnectBtn").textContent, discHidden: document.getElementById("v9GhHeaderDisconnectBtn").classList.contains("hidden"),
    signInHidden: document.getElementById("v9GhHeaderSignInBtn").classList.contains("hidden"),
    mineSignedInHtml: document.getElementById("v9DrawerIssueSlot").innerHTML, newsfeedHtml: document.getElementById("v9DrawerNewsfeedSlot").innerHTML,
  }}));
}})();
"""
    res = _run_node_vm(script)
    assert "Sign in with GitHub" in res["signedOutHeader"]
    assert res["subnavLabels"] == ["Known on This Version", "My Issues", "Report New"]
    assert all("v9-caret-seg-btn" in c and "va-tb-btn" not in c for c in res["subnavClasses"])
    assert "v9-drawer-feed-card" in res["knownHtml"] and "No open known issues" not in res["knownHtml"]
    assert "Signed Out" in res["mineSignedOutHtml"] and "Sign in with GitHub" in res["mineSignedOutHtml"]
    assert res["handleText"] == "@octo-demo" and not res["handleHidden"]
    assert res["discText"] == "Disconnect" and not res["discHidden"] and res["signInHidden"]
    assert ("Triaged" in res["mineSignedInHtml"] or "Fixed" in res["mineSignedInHtml"]) and re.search(r"\d+\s+comments", res["mineSignedInHtml"])
    pulse_html = res["newsfeedHtml"]
    assert "Community Pulse" in pulse_html and ("GitHub Live" in pulse_html or "Cached" in pulse_html)
    assert "v[object Object]" not in pulse_html and re.search(r"Live Release\s*<span[^>]*>v5\.3\.0</span>", pulse_html)
    assert ">v5.3<" not in pulse_html.lower() and "connects in v5.3" not in pulse_html.lower()
    assert FORBIDDEN_ROLE not in pulse_html.lower()


def test_node_vm_strike1_contracts() -> None:
    """Verify epochSeconds, async invokeMarkup, submitted:true, 1ms dedupe, expired_token, OAuth err, lockAndReset."""
    script = f"""
const vm = require("vm"), fs = require("fs");
{_DOM_MOCK_JS}
const {{ document }} = createMockDom();
document.body.innerHTML = `<button id="v9ProfileBtn" class="va-tb-btn v9-profile-btn"><img id="v9ProfileAvatarImg" class="hidden" /><span id="v9ProfileHandle" class="hidden"></span></button><dialog id="v9ProfileDrawer"><header class="v9-profile-header"><span id="v9ProfileAuthStatus"></span><span id="v9ProfileReadinessPill">Local</span><button id="v9GhHeaderSignInBtn" class="v9-gh-signin-pill"></button><button id="v9GhHeaderDisconnectBtn" class="hidden"></button></header><div id="v9GhProfileCard"></div><div id="v9DrawerNewsfeedSlot"></div><div id="v9DrawerIssueSlot"></div></dialog>`;
const pollQueue = [], nowSec = Math.floor(Date.now() / 1000);
let statusHits = 0, pollHits = 0;
const v9 = {{ state: {{ demoMode: false, sessionUnlocked: true, version: "5.3.0" }} }};
const ctxObj = {{
  window: null, document, URL, URLSearchParams, V9: v9, AgyV9: v9,
  setTimeout: (fn, ms) => (ms >= 4000 ? (pollQueue.push(fn), pollQueue.length) : setTimeout(fn, ms)),
  clearTimeout, CustomEvent: class CustomEvent {{ constructor(t, o) {{ this.type = t; this.detail = o?.detail; }} }},
  localStorage: {{ getItem: () => null, setItem() {{}}, removeItem() {{}} }},
  location: {{ href: "http://127.0.0.1:8765/web/v9/", origin: "http://127.0.0.1:8765", search: "", hash: "" }},
  matchMedia: () => ({{ matches: false, addEventListener() {{}} }}),
  addEventListener: (ev, fn) => document.addEventListener(ev, fn), removeEventListener: (ev, fn) => document.removeEventListener(ev, fn), dispatchEvent: (ev) => document.dispatchEvent(ev),
  fetch: async (url) => {{
    if (String(url).includes("/github/status")) {{ statusHits += 1; return {{ ok: true, status: 200, json: async () => ({{ connected: false, mode: "local", device_flow_configured: true }}) }}; }}
    if (String(url).includes("/github/pulse")) return {{ ok: true, status: 200, json: async () => ({{ live: false, source: "cached", fetched_at: nowSec - 5, release: {{ version: "5.3.0" }}, items: [{{ title: "Epoch", summary: "Test", updated_at: nowSec - 7260 }}] }}) }};
    if (String(url).includes("/github/issues/submit")) return {{ ok: true, status: 200, json: async () => ({{ submitted: true, number: 77, html_url: "https://github.com/org/repo/issues/77" }}) }};
    if (String(url).includes("/github/device/start")) return {{ ok: true, status: 200, json: async () => ({{ device_code: "dc", user_code: "UC-1", verification_uri: "https://github.com/login/device", interval: 5, expires_in: 900 }}) }};
    if (String(url).includes("/github/device/poll")) {{ pollHits += 1; return {{ ok: true, status: 200, json: async () => ({{ status: "expired_token" }}) }}; }}
    return {{ ok: true, status: 200, json: async () => ({{ items: [] }}) }};
  }},
}};
ctxObj.window = ctxObj; vm.createContext(ctxObj);
for (const fp of {json.dumps([str(DRAWER_JS), str(AUTH_JS), str(TRACKER_JS)])}) vm.runInContext(fs.readFileSync(fp, "utf8"), ctxObj);
const flush = (ms = 25) => new Promise((r) => setTimeout(r, ms));
(async () => {{
  ctxObj.V9.GitHubAuth.init(); ctxObj.V9.IssueTracker.init(); await flush();
  await ctxObj.V9.IssueTracker.refreshPulse();
  const epochHtml = document.getElementById("v9DrawerNewsfeedSlot").innerHTML;
  const baseHits = statusHits;
  ctxObj.dispatchEvent(new ctxObj.CustomEvent("agy:github-status-changed", {{ detail: {{ connected: true }} }}));
  ctxObj.dispatchEvent(new ctxObj.CustomEvent("agy:github-status-changed", {{ detail: {{ connected: true }} }}));
  await flush();
  const rapidStatusHits = statusHits - baseHits;
  ctxObj.V9.IssueMarkup = {{ captureAndTagScreen: (opts) => {{ setTimeout(() => opts.onComplete({{ pngDataUrl: "data:image/png;base64,AA==", pngBase64: "AA==", redactionCount: 1, pins: [{{ number: 1, label: "Pin #1", note: "H" }}, {{ number: 2, label: "Box #2", note: "C" }}] }}), 8); return true; }} }};
  ctxObj.V9.IssueTracker.switchIssueTab("report"); await flush();
  document.getElementById("v9CaptureScreenBtn").click(); await flush(30);
  const stagedHtml = document.getElementById("v9DrawerIssueSlot").innerHTML;
  const stagedPins = ctxObj.V9.IssueTracker.getState().stagedMarkup?.pins || [];
  document.getElementById("v9IssueTitleInput").value = "Strike 1 bug";
  document.getElementById("v9IssueSubmitBtn").click(); await flush();
  const submitHtml = document.getElementById("v9DrawerIssueSlot").innerHTML;
  ctxObj.V9.GitHubAuth.openSignInPrompt();
  document.getElementById("v9GhDeviceStartBtn").click(); await flush();
  if (pollQueue.length) await pollQueue.shift()();
  await flush();
  const expiredHtml = document.getElementById("v9GhProfileCard").innerHTML, pollsAfterExpire = pollQueue.length;
  document.dispatchEvent({{ type: "message", origin: ctxObj.location.origin, data: {{ type: "agy:github-auth", ok: false, status: {{ error: "OAuth denied" }} }} }});
  const oauthErrHtml = document.getElementById("v9GhProfileCard").innerHTML;
  const appDom = createMockDom(), lockCalls = {{ close: 0, authReset: 0, trackerReset: 0 }};
  const appV9 = {{ state: {{ openProjects: new Set(), showAllSessionsForProject: new Set(), projectCapturesLoaded: new Set(), projectCapturesPending: new Set() }}, urlParams: new URLSearchParams(""), applyTheme() {{}}, applyDensity() {{}}, bindDialogLightDismiss() {{}}, getBasePath: () => "", IssueMarkup: {{ close: () => {{ lockCalls.close += 1; }} }}, GitHubAuth: {{ reset: () => {{ lockCalls.authReset += 1; }} }}, IssueTracker: {{ reset: () => {{ lockCalls.trackerReset += 1; }} }} }};
  const appCtx = {{ window: null, document: appDom.document, URL, URLSearchParams, V9: appV9, AgyV9: appV9, requestAnimationFrame: () => 0, localStorage: {{ getItem: () => null, setItem() {{}}, removeItem() {{}} }}, sessionStorage: {{ getItem: () => null, setItem() {{}}, removeItem() {{}} }}, location: {{ hostname: "127.0.0.1", hash: "", search: "", href: "http://127.0.0.1/" }}, innerWidth: 1280, addEventListener: (ev, fn) => appDom.document.addEventListener(ev, fn) }};
  appCtx.window = appCtx; vm.createContext(appCtx);
  vm.runInContext(fs.readFileSync({json.dumps(str(APP_JS))}, "utf8"), appCtx);
  appCtx.V9.lockDashboard("locked");
  console.log(JSON.stringify({{ epochHtml, rapidStatusHits, stagedHtml, stagedPins, submitHtml, expiredHtml, pollHits, pollsAfterExpire, oauthErrHtml, lockCalls }}));
}})();
"""
    res = _run_node_vm(script)
    assert "Updated just now" in res["epochHtml"] and "2h ago" in res["epochHtml"] and "693mo ago" not in res["epochHtml"]
    assert res["rapidStatusHits"] == 2
    assert (
        "v9-issue-thumb-preview" in res["stagedHtml"]
        and "1 region redacted" in res["stagedHtml"]
        and "2 pin notes" in res["stagedHtml"]
        and "Pin 1" in res["stagedHtml"]
        and "Box 2" in res["stagedHtml"]
        and "v9IssueEditMarkupBtn" in res["stagedHtml"]
        and "v9IssueRemoveImageBtn" in res["stagedHtml"]
    )
    assert res["stagedPins"] == [{"kind": "Pin", "note": "H"}, {"kind": "Box", "note": "C"}]
    assert "Issue #77" in res["submitHtml"] and "Submitted" in res["submitHtml"] and "Fallback Transfer" not in res["submitHtml"]
    assert res["pollHits"] == 1 and res["pollsAfterExpire"] == 0 and "expired" in res["expiredHtml"].lower()
    assert "OAuth denied" in res["oauthErrHtml"]
    assert res["lockCalls"] == {"close": 1, "authReset": 1, "trackerReset": 1}

