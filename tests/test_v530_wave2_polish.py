"""Wave 2 visual polish, Release 5-4 Pulse alignment, and live viewport diagnostics tests."""

from __future__ import annotations

import io
import json
import subprocess
from pathlib import Path
from unittest.mock import patch

from agy_nexus import github_issues

ROOT = Path(__file__).resolve().parent.parent
EXT_CSS = ROOT / "web" / "v9" / "v9_profile_drawer_ext.css"
DRAWER_CSS = ROOT / "web" / "v9" / "v9_profile_drawer.css"
TRACKER_JS = ROOT / "web" / "v9" / "v9_issue_tracker.js"
MARKUP_JS = ROOT / "web" / "v9" / "v9_issue_markup.js"
DEMO_JS = ROOT / "web" / "v9" / "v9_demo_adapter.js"
DRAWER_JS = ROOT / "web" / "v9" / "v9_profile_drawer.js"
GH_ISSUES_PY = ROOT / "src" / "agy_nexus" / "github_issues.py"

FORBIDDEN_ROLE = "oper" + "ator"
TOUCHED_WAVE2_FILES = [
    EXT_CSS, DRAWER_CSS, TRACKER_JS, MARKUP_JS, DEMO_JS, DRAWER_JS, GH_ISSUES_PY, Path(__file__).resolve(),
]


def _extract_block(text: str, needle: str) -> str:
    pos = text.find(needle)
    assert pos != -1, f"Missing needle: {needle}"
    start = text.find("{", pos)
    depth, cur = 1, start + 1
    while cur < len(text) and depth > 0:
        depth += (text[cur] == "{") - (text[cur] == "}")
        cur += 1
    return text[pos:cur]


def _node_bin() -> str:
    for cand in ("node", "/usr/bin/node", "/usr/local/bin/node"):
        p = Path(cand) if cand.startswith("/") else None
        if (p and p.exists()) or subprocess.run(["which", cand], capture_output=True).returncode == 0:
            return cand
    raise RuntimeError("node binary required for Wave 2 UI tests")


def test_wave2_390px_circular_avatar_and_28px_touch_locks() -> None:
    """Enforce 1:1 390px avatar ring, 28px touch/drawer locks, and file ceilings."""
    ext_css = EXT_CSS.read_text(encoding="utf-8")
    drawer_css = DRAWER_CSS.read_text(encoding="utf-8")
    markup_js = MARKUP_JS.read_text(encoding="utf-8")

    util_block = _extract_block(ext_css, "@layer utilities {")
    mobile_block = _extract_block(util_block, "@media (max-width: 639px)")
    assert "inline-size: 30px" in mobile_block and "border-radius: 50%" in mobile_block
    assert "padding: 0" in mobile_block and "overflow: hidden" not in mobile_block.split("hidden")[0]
    assert "inline-size: 22px" in mobile_block and "block-size: 22px" in mobile_block
    assert "aspect-ratio: 1 / 1" in mobile_block and "flex: 0 0 22px" in mobile_block
    assert "object-fit: cover" in mobile_block
    assert "@media (min-width: 640px)" in util_block
    assert "#v9ProfileBtn .hidden, #v9ProfileAvatarImg.hidden { display: none; }" in mobile_block

    for sel in (
        "#v9ProfileDrawerCloseBtn", "#v9GhHeaderSignInBtn", "#v9GhHeaderDisconnectBtn",
        "#v9GhProfileDisconnectBtn", ".v9-gh-btn", "#v9MarkupCloseBtn", "#v9MarkupUndoBtn",
        "#v9MarkupClearBtn", "#v9IssueCopyDiagBtn", "#v9IssueSubmitBtn", "#v9IssueEditMarkupBtn", "#v9IssueRemoveImageBtn",
    ):
        assert sel in util_block, f"{sel} missing from @layer utilities"
    assert '[data-form-factor="touch"]' in util_block
    assert "[data-form-factor='touch']" in markup_js or '[data-form-factor="touch"]' in markup_js
    assert "#v9ProfileDrawerCloseBtn::after" in util_block
    assert "inset: -10px -2px" in util_block
    assert "#v9ProfileDrawerCloseBtn" in _extract_block(drawer_css, "@layer utilities {")

    for theme_sel in ('[data-theme="dark"]', '[data-theme="dark-paper"]', '[data-theme="hc-light"]', '[data-theme="hc-dark"]'):
        assert f"{theme_sel} .v9-capture-mode-bar" in ext_css

    for fp in TOUCHED_WAVE2_FILES:
        txt = fp.read_text(encoding="utf-8")
        lines = txt.splitlines()
        assert len(lines) <= 500, f"{fp.name} exceeded 500L target ({len(lines)}L)"
        if fp != DRAWER_CSS:
            assert FORBIDDEN_ROLE not in txt.lower(), f"Forbidden role string in {fp.name}"
        if fp.suffix in (".css", ".js"):
            assert txt.isascii(), f"Non-ASCII character in {fp.name}"
        if fp.suffix == ".css" or fp in (MARKUP_JS, TRACKER_JS):
            assert "!important" not in txt


def test_wave2_community_pulse_release_54_alignment(tmp_path: Path) -> None:
    """Verify Release 5-4 Live Git Tree Pulse copy across Python, demo, and tracker."""
    expected_title = "v5.4 Roadmap: Live Git Tree Integration Inside Overwatch Workspaces"
    for fp in (DEMO_JS, TRACKER_JS, GH_ISSUES_PY):
        txt = fp.read_text(encoding="utf-8")
        assert expected_title in txt
        for kw in ("worktree", "lineage", "untracked", "diffs"):
            assert kw in txt.lower(), f"Missing '{kw}' in {fp.name}"
        for stale in ("Multi-Workspace Telemetry Rollups", "budget alerts", "scheduled digest exports"):
            assert stale.lower() not in txt.lower(), f"Stale Wave 1 Pulse copy '{stale}' in {fp.name}"

    class _FakeResp(io.BytesIO):
        status = 200
        headers = {"etag": '"e1"'}
        def __enter__(self): return self
        def __exit__(self, *_a): return False

    with (
        patch.object(github_issues, "_data_dir", return_value=tmp_path),
        patch.object(github_issues, "_cache_op", return_value={}),
        patch.object(github_issues.release_poller, "poll_release_metadata", return_value={"installed_version": "5.2.1", "remote_version": "5.2.1", "release_notes": "Shipped v5.2.1"}),
    ):
        res = github_issues.fetch_community_pulse(current_version="5.2.1", repo="FrankXLT/agy-nexus-mcp", force=True, opener_fn=lambda *_a, **_kw: _FakeResp(b"[]"))
    titles = [it["title"] for it in res["items"]]
    assert expected_title in titles


_NODE_VM_MOCK_JS = r"""
const vm = require("vm"), fs = require("fs");
const byId = new Map();
function makeCanvas(w = 120, h = 90) {
  const c = mkEl("canvas", ""); c.width = w; c.height = h; c.rects = [];
  c.getContext = () => ({
    save() {}, restore() {}, clearRect() {}, drawImage() {}, beginPath() {}, closePath() {}, arc() {}, fill() {}, stroke() {}, fillText() {}, strokeRect() {},
    measureText: (t) => ({ width: String(t || "").length * 7 }),
    set fillStyle(v) { this._f = v; }, get fillStyle() { return this._f || "#0B0D12"; },
    fillRect(x, y, rw, rh) { c.rects.push({ x, y, rw, rh, f: this._f }); },
  });
  c.toDataURL = () => "data:image/png;base64," + Buffer.from(`PNG-${c.width}x${c.height}-r${c.rects.length}`).toString("base64");
  return c;
}
function registerIds(html, container) {
  container.children = [];
  const tags = [...String(html).matchAll(/<(div|span|button|input|textarea|canvas|dd|dt|p|a|ul|li|article)([^>]*)>([^<]*)/gi)];
  for (const m of tags) {
    const tag = m[1].toLowerCase(), attrs = m[2];
    const idM = attrs.match(/id="([^"]+)"/), dkM = attrs.match(/data-diag-key="([^"]+)"/), mtM = attrs.match(/data-markup-tool="([^"]+)"/), apM = attrs.match(/aria-pressed="([^"]+)"/), clsM = attrs.match(/class="([^"]+)"/);
    if (!idM && !dkM && !mtM) continue;
    const node = tag === "canvas" ? makeCanvas() : mkEl(tag, idM ? idM[1] : "");
    if (clsM) node._cls = clsM[1];
    if (apM) node.attrs["aria-pressed"] = apM[1];
    if (dkM) node.attrs["data-diag-key"] = dkM[1];
    if (mtM) node.attrs["data-markup-tool"] = mtM[1];
    node.textContent = String(m[3] || "").trim();
    if (idM) byId.set(idM[1], node);
    container.appendChild(node);
  }
}
function mkEl(tag, id) {
  const el = {
    tagName: String(tag || "div").toUpperCase(), id: id || "", _cls: "", attrs: {}, style: {}, dataset: {},
    children: [], _ls: {}, _val: "", _html: "", textContent: "", parentNode: null, open: false,
    classList: {
      add: (...xs) => { const s = new Set(el._cls.split(/\s+/).filter(Boolean)); xs.forEach((x) => x && s.add(x)); el._cls = [...s].join(" "); },
      remove: (...xs) => { const s = new Set(el._cls.split(/\s+/).filter(Boolean)); xs.forEach((x) => s.delete(x)); el._cls = [...s].join(" "); },
      contains: (x) => el._cls.split(/\s+/).includes(x),
    },
    setAttribute: (k, v) => { el.attrs[k] = String(v); if (k === "id") { el.id = String(v); byId.set(el.id, el); } if (k === "class") el._cls = String(v); },
    getAttribute: (k) => (k === "class" ? el._cls : (el.attrs[k] ?? null)),
    appendChild: (c) => { c.parentNode = el; if (c.id) byId.set(c.id, c); el.children.push(c); return c; },
    addEventListener: (t, fn) => { (el._ls[t] = el._ls[t] || []).push(fn); },
    dispatchEvent: (ev) => { (el._ls[ev.type] || []).forEach((fn) => fn(ev)); },
    click: () => el.dispatchEvent({ type: "click", currentTarget: el, target: el }),
    focus() {}, querySelector: (sel) => { const m = sel.match(/^#(.+)$/); return m ? byId.get(m[1]) || null : null; },
    querySelectorAll: () => [], showModal() { el.open = true; }, close() { el.open = false; },
  };
  Object.defineProperty(el, "value", { get: () => el._val, set: (v) => { el._val = String(v); } });
  Object.defineProperty(el, "innerHTML", { get: () => el._html, set: (v) => { el._html = String(v); registerIds(el._html, el); } });
  return el;
}
const head = mkEl("head", ""), body = mkEl("body", ""), docEl = mkEl("html", "");
docEl.attrs["data-theme"] = "white"; docEl.attrs["data-density"] = "studio";
const issueSlot = mkEl("div", "v9DrawerIssueSlot"); byId.set("v9DrawerIssueSlot", issueSlot);
const wLs = {}; let copied = "", loadedImgs = [];
const ctx = {
  window: null, innerWidth: 1440, innerHeight: 900, setTimeout, clearTimeout, URL,
  Image: class { set src(v) { loadedImgs.push(v); this.naturalWidth = 120; this.naturalHeight = 90; queueMicrotask(() => this.onload && this.onload()); } },
  navigator: { clipboard: { writeText: async (t) => { copied = t; } } },
  V9: { state: { demoMode: true, version: "5.2.1" }, showToast() {} }, AgyV9: null,
  document: {
    documentElement: docEl, head, body, readyState: "complete",
    getElementById: (id) => byId.get(id) || null,
    createElement: (t) => t === "canvas" ? makeCanvas() : mkEl(t, ""),
    querySelectorAll: (sel) => {
      const dk = sel.match(/^\[data-diag-key="([^"]+)"\]$/);
      if (dk) return issueSlot.children.filter((c) => c.attrs["data-diag-key"] === dk[1]);
      if (sel.includes("[data-markup-tool]")) return (byId.get("v9IssueMarkupDialog")?.children || []).filter((c) => c.attrs["data-markup-tool"]);
      return [];
    },
    addEventListener() {}, dispatchEvent() {},
  },
  getComputedStyle: () => ({ getPropertyValue: () => "" }),
  addEventListener: (t, fn) => { (wLs[t] = wLs[t] || []).push(fn); },
  location: { href: "http://127.0.0.1:8765/web/v9/?demo=1", search: "?demo=1", origin: "http://127.0.0.1:8765", hash: "" },
};
ctx.window = ctx; ctx.AgyV9 = ctx.V9;
ctx.V9.ProfileDrawer = { setIssueSlot: (h) => { issueSlot.innerHTML = h; } };
vm.createContext(ctx);
"""


def test_wave2_node_vm_live_viewport_and_markup_reopen() -> None:
    """Verify dynamic Resize diagnostics, active mode pills, grammar, and reopen flow."""
    script = _NODE_VM_MOCK_JS + f"""
for (const fp of {json.dumps([str(DEMO_JS), str(MARKUP_JS), str(TRACKER_JS)])}) vm.runInContext(fs.readFileSync(fp, "utf8"), ctx);
const flush = (ms = 30) => new Promise((r) => setTimeout(r, ms));
(async () => {{
  ctx.V9.IssueTracker.init(); ctx.V9.IssueTracker.switchIssueTab("report"); await flush();
  const vpInit = ctx.document.querySelectorAll('[data-diag-key="viewport"]')[0]?.textContent;
  const textBtnInit = [byId.get("v9TextOnlyBtn").getAttribute("aria-pressed"), byId.get("v9TextOnlyBtn").classList.contains("is-active")];
  ctx.innerWidth = 860; ctx.innerHeight = 1080; (wLs.resize || []).forEach((fn) => fn());
  const vpFold = ctx.document.querySelectorAll('[data-diag-key="viewport"]')[0]?.textContent;
  ctx.innerWidth = 390; ctx.innerHeight = 844; (wLs.resize || []).forEach((fn) => fn());
  const vpMob = ctx.document.querySelectorAll('[data-diag-key="viewport"]')[0]?.textContent;
  byId.get("v9IssueCopyDiagBtn").click(); await flush();
  const copiedDiag = copied;

  ctx.V9.IssueMarkup.openWithCanvas(makeCanvas(120, 90), null, {{ annotations: [{{ type: "redact", x: 0.1, y: 0.1, w: 0.2, h: 0.2 }}, {{ type: "pin", x: 0.5, y: 0.5, note: "Fix align" }}], baseRedactionCount: 0 }});
  const exported1 = await ctx.V9.IssueMarkup.flattenAndExport();
  await ctx.V9.IssueMarkup.reopenMarkup({{ dataUrl: exported1.pngDataUrl, baseDataUrl: exported1.baseDataUrl, annotations: exported1.annotations, redactedCount: exported1.redactionCount }});
  const reopenSum = byId.get("v9MarkupSummary")?.textContent || "";
  const exported2 = await ctx.V9.IssueMarkup.flattenAndExport();

  const origAttach = ctx.V9.IssueMarkup.attachAndTagFile;
  ctx.V9.IssueMarkup.attachAndTagFile = async (_f, opts) => {{ opts.onComplete({{ pngDataUrl: exported2.pngDataUrl, baseDataUrl: exported2.baseDataUrl, annotations: exported2.annotations, redactionCount: 1, pins: [{{ kind: "Pin", note: "One note" }}] }}); return true; }};
  const fi = byId.get("v9IssueFileInput"); fi._files = [{{ name: "shot.png", size: 120 }}];
  fi.dispatchEvent({{ type: "change", target: {{ files: fi._files }} }}); await flush();
  const attachActive = [byId.get("v9AttachImageBtn").getAttribute("aria-pressed"), byId.get("v9AttachImageBtn").classList.contains("is-active"), byId.get("v9TextOnlyBtn").getAttribute("aria-pressed")];
  const singularHtml = issueSlot.innerHTML;
  byId.get("v9IssueRemoveImageBtn").click(); await flush();
  const afterRemove = [byId.get("v9TextOnlyBtn").getAttribute("aria-pressed"), Boolean(ctx.V9.IssueTracker.getState().stagedMarkup)];
  ctx.V9.IssueMarkup.attachAndTagFile = origAttach;

  console.log(JSON.stringify({{
    vpInit, textBtnInit, vpFold, vpMob, copiedDiag, reopenSum, attachActive, singularHtml, afterRemove,
    red1: exported1.redactionCount, baseLoaded: loadedImgs[0] === exported1.baseDataUrl,
    red2: exported2.redactionCount, pinsAfterReopen: exported2.pins.length,
  }}));
}})();
"""
    proc = subprocess.run([_node_bin(), "-e", script], capture_output=True, text=True)
    assert proc.returncode == 0, f"Node VM error:\n{proc.stderr}"
    res = json.loads(proc.stdout)
    assert res["vpInit"] == "1440x900" and res["textBtnInit"] == ["true", True]
    assert res["vpFold"] == "860x1080" and res["vpMob"] == "390x844"
    assert "Viewport: 390x844" in res["copiedDiag"] and "1440x900" not in res["copiedDiag"]
    assert res["reopenSum"] == "1 redaction, 1 note"
    assert res["red1"] == 1 and res["baseLoaded"] is True and res["red2"] == 1 and res["pinsAfterReopen"] == 1
    assert res["attachActive"] == ["true", True, "false"]
    assert "1 region redacted" in res["singularHtml"] and "1 pin note" in res["singularHtml"] and "Pin 1" in res["singularHtml"]
    assert res["afterRemove"] == ["true", False]
