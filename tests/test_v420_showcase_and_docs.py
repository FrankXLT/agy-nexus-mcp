"""tests/test_v420_showcase_and_docs.py — AGY-Nexus v5.0.0 Three-Route Site, Docs & Discoverability Suite."""
from __future__ import annotations

import hashlib
import importlib.util
import json
import re
import struct
import subprocess
import sys
import tomllib
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
WEB_DIR = REPO_ROOT / "web"
SITE_DIR = WEB_DIR / "site"
V9_DIR = WEB_DIR / "v9"

OAW_URLS = (
    "https://oaworkbench.org/",
    "https://projects.oaworkbench.org/",
    "https://learn.oaworkbench.org/",
    "https://research.oaworkbench.org/",
)
QUIET_THEMES = ("white", "paper", "dark-paper", "dark")
DOCS_GROUPS_4 = ["Why & First Run", "Workflows", "Architecture", "Reference"]
CHAPTER_SPECS_10 = (
    ("doc-overview", "docs/OVERVIEW.md"),
    ("doc-concepts", "docs/CONCEPTS.md"),
    ("doc-quickstart", "docs/QUICKSTART.md"),
    ("doc-everyday-workflows", "docs/EVERYDAY_WORKFLOWS.md"),
    ("doc-studio-tour", "docs/STUDIO_TOUR.md"),
    ("doc-architecture", "docs/ARCHITECTURE.md"),
    ("doc-deployment", "docs/DEPLOYMENT.md"),
    ("doc-reference", "docs/REFERENCE.md"),
    ("doc-changelog", ["CHANGELOG.md", "docs/CHANGELOG_ARCHIVE.md"]),
    ("doc-roadmap", "docs/ROADMAP.md"),
)
EMPTY_STATE_JUMP_IDS = ("doc-overview", "doc-concepts", "doc-quickstart", "doc-everyday-workflows", "doc-architecture", "doc-reference")
LAYER13_DOCS = ("docs/OVERVIEW.md", "docs/CONCEPTS.md", "docs/QUICKSTART.md", "docs/EVERYDAY_WORKFLOWS.md", "docs/STUDIO_TOUR.md")
LAYER13_CHAPTER_IDS = ("doc-overview", "doc-concepts", "doc-quickstart", "doc-everyday-workflows", "doc-studio-tour")
EXCLUDED_PUBLIC_DOCS = ("docs/WORKFLOWS.md", "docs/DISCOVERABILITY.md", "docs/QUIET_UI_V9_FIELD_REPORT.md")
TOOL_CATEGORY_COUNTS = {
    "Session & Access": 4,
    "Workspace & Media": 4,
    "Handoffs & Notes": 11,
    "Telemetry & Cloud": 6,
    "Praxis Code Index": 3,
}
BANNED_PACING_TERMS = (
    "quota pacing", "quota-pacing", "weekly pacing", "partner_weekly_pacing", "ON PACE", ">WARM<", ">HOT<",
)


def _load_script_mod(name: str):
    path = SCRIPTS_DIR / f"{name}.py"
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _png_dimensions(png_path: Path) -> tuple[int, int]:
    raw = png_path.read_bytes()
    assert raw.startswith(b"\x89PNG\r\n\x1a\n") and raw[12:16] == b"IHDR"
    return struct.unpack(">II", raw[16:24])


def _iter_non_vendor_files(root: Path, *, exclude_vendor: bool = True):
    for fp in sorted(root.rglob("*")):
        if not fp.is_file():
            continue
        if exclude_vendor and "vendor" in fp.relative_to(root).parts:
            continue
        if fp.suffix.lower() in {".md", ".html", ".js", ".css", ".json", ".toml", ".svg", ".webmanifest"}:
            yield fp


def test_v420_three_route_build_and_relative_links(tmp_path: Path) -> None:
    """Verify build_showcase emits ./, ./demo/, ./docs/ with 0 privacy findings and subpath-safe links."""
    bgs = _load_script_mod("build_github_showcase")
    assert bgs.__version__ == "5.5.0"
    out_dir = tmp_path / "gh-pages"
    res = bgs.build_showcase(out_dir, refresh=False)
    assert res["ok"] is True and res["privacy_findings"] == 0 and res.get("copy_findings", 0) == 0
    assert res["chapters"] == 10 and res.get("tool_cards") == 28
    assert bgs.scan_showcase_privacy(out_dir) == []
    assert bgs.check_public_copy_hygiene(out_dir, REPO_ROOT) == []

    landing_html = (out_dir / "index.html").read_text(encoding="utf-8")
    demo_html = (out_dir / "demo" / "index.html").read_text(encoding="utf-8")
    docs_html = (out_dir / "docs" / "index.html").read_text(encoding="utf-8")
    assert (out_dir / "docs" / "docs_data.js").is_file()
    for asset_name in ("oaw_topbar.css", "site_shell.css", "site_shell.js", "docs.css", "docs_app.js", "social-preview.png"):
        assert (out_dir / "assets" / asset_name).is_file()

    assert 'href="./demo/"' in landing_html and 'href="./docs/"' in landing_html
    assert 'href="./assets/oaw_topbar.css?v=5.5.0"' in landing_html and 'href="./assets/site_shell.css?v=5.5.0"' in landing_html and 'src="./assets/site_shell.js?v=5.5.0"' in landing_html
    assert 'href="../"' in demo_html and 'href="../docs/"' in demo_html
    assert re.search(r'href="\.\./v9/dist/v9_studio_css\.[0-9a-f]{8}\.min\.css\?v=5\.5\.0"', demo_html)
    assert 'href="../assets/oaw_topbar.css?v=5.5.0"' in demo_html and 'href="../manifest.webmanifest"' in demo_html
    assert 'href="../"' in docs_html and 'href="../demo/"' in docs_html and 'href="./"' in docs_html
    assert 'src="./docs_data.js?v=5.5.0"' in docs_html and 'src="../assets/docs_app.js?v=5.5.0"' in docs_html

    for route_name, html_text in (("index.html", landing_html), ("demo/index.html", demo_html), ("docs/index.html", docs_html)):
        bad_roots = re.findall(r'(?:href|src|content)="/(?:web|demo|docs|assets)/', html_text)
        assert not bad_roots, f"Non-subpath root-relative URLs in {route_name}: {bad_roots}"


def test_v420_showcase_bar_visibility_and_node_vm_toggle(tmp_path: Path) -> None:
    """Verify #v9ShowcaseBar is hidden in live HTML, shown in built demo/index.html, and toggled by V9.syncShowcaseBar."""
    bgs = _load_script_mod("build_github_showcase")
    out_dir = tmp_path / "gh-pages"
    bgs.build_showcase(out_dir, refresh=False)

    for live_path in (WEB_DIR / "index.html", V9_DIR / "index.html"):
        live_html = live_path.read_text(encoding="utf-8")
        assert '<nav id="v9ShowcaseBar" class="v9-showcase-bar hidden"' in live_html

    demo_html = (out_dir / "demo" / "index.html").read_text(encoding="utf-8")
    assert '<div id="v9ShowcaseBar" class="v9-showcase-bar oaw-topbar">' in demo_html
    assert '<nav id="v9ShowcaseBar" class="v9-showcase-bar hidden"' not in demo_html

    vm_script = tmp_path / "showcase_bar_probe.cjs"
    vm_script.write_text(
        """
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");

function runProbe(isStatic, hostname, pathname) {
  const classes = new Set(["v9-showcase-bar", "hidden"]);
  const barEl = {
    classList: {
      toggle: (name, force) => {
        if (force === undefined) {
          if (classes.has(name)) { classes.delete(name); return false; }
          classes.add(name); return true;
        }
        if (force) classes.add(name); else classes.delete(name);
        return Boolean(force);
      },
      contains: (name) => classes.has(name),
    },
  };
  const ctx = {
    window: {
      AGY_STATIC_SHOWCASE: isStatic,
      location: { hostname, pathname, search: "", hash: "", href: `https://${hostname}${pathname}`, origin: `https://${hostname}` },
      history: { replaceState: () => {} },
      innerWidth: 1440,
      AgyV9: {},
    },
    document: {
      readyState: "complete",
      documentElement: { setAttribute: () => {} },
      getElementById: (id) => (id === "v9ShowcaseBar" ? barEl : null),
      querySelectorAll: () => [],
    },
    localStorage: { getItem: () => null, setItem: () => {}, removeItem: () => {} },
    sessionStorage: { getItem: () => null, setItem: () => {} },
    URL,
    URLSearchParams,
  };
  vm.runInNewContext(fs.readFileSync("web/v9/v9_state.js", "utf-8"), ctx);
  return { V9: ctx.window.AgyV9, win: ctx.window, classes };
}

const staticRun = runProbe(true, "projects.oaworkbench.org", "/agy-nexus-mcp/demo/");
assert.strictEqual(staticRun.V9.isStaticShowcase(), true);
assert.strictEqual(staticRun.classes.has("hidden"), false);

const liveRun = runProbe(false, "localhost", "/web/");
assert.strictEqual(liveRun.V9.isStaticShowcase(), false);
assert.strictEqual(liveRun.classes.has("hidden"), true);
liveRun.win.AGY_STATIC_SHOWCASE = true;
liveRun.V9.syncShowcaseBar();
assert.strictEqual(liveRun.V9.isStaticShowcase(), true);
assert.strictEqual(liveRun.classes.has("hidden"), false);
liveRun.win.AGY_STATIC_SHOWCASE = false;
liveRun.V9.syncShowcaseBar();
assert.strictEqual(liveRun.classes.has("hidden"), true);
assert.strictEqual(liveRun.V9.toAbsUrl("javascript:alert(1)"), "");
assert.strictEqual(liveRun.V9.toAbsUrl("//evil.example/x"), "");
assert.strictEqual(staticRun.V9.toAbsUrl("../docs/"), "https://projects.oaworkbench.org/agy-nexus-mcp/docs/");
console.log("SHOWCASE_BAR_OK");
""",
        encoding="utf-8",
    )
    proc = subprocess.run(["node", str(vm_script)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"
    assert "SHOWCASE_BAR_OK" in proc.stdout


def test_v420_social_preview_metadata_topics_and_dry_run(tmp_path: Path, monkeypatch) -> None:
    """Verify 1280x640 clean social preview PNG, server.json, pyproject.toml, 14 topics, and dry-run."""
    bgs = _load_script_mod("build_github_showcase")
    ptg = _load_script_mod("publish_to_github")
    out_dir = tmp_path / "gh-pages"
    bgs.build_showcase(out_dir, refresh=False)

    for png_path in (REPO_ROOT / "docs" / "assets" / "social-preview.png", out_dir / "assets" / "social-preview.png"):
        assert png_path.is_file(), f"Missing {png_path}"
        assert _png_dimensions(png_path) == (1280, 640)
        assert bgs._inspect_png_privacy(png_path, set(), png_path.name) == []

    srv = json.loads((REPO_ROOT / "server.json").read_text(encoding="utf-8"))
    assert srv["version"] == "5.5.0"
    assert srv["websiteUrl"] == "https://projects.oaworkbench.org/agy-nexus-mcp/"
    assert len(srv["description"]) <= 100

    pyp = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    assert pyp["project"]["version"] == "5.5.0"
    assert pyp["project"]["urls"]["Homepage"] == "https://projects.oaworkbench.org/agy-nexus-mcp/"
    assert pyp["project"]["urls"]["Documentation"] == "https://projects.oaworkbench.org/agy-nexus-mcp/docs/"

    disc_path = REPO_ROOT / "docs" / "DISCOVERABILITY.md"
    assert disc_path.is_file(), "docs/DISCOVERABILITY.md must remain in repository"
    topics = re.findall(r"^\d+\.\s+`([a-z0-9-]+)`\s*$", disc_path.read_text(encoding="utf-8"), flags=re.MULTILINE)
    assert len(topics) == 14 and len(set(topics)) == 14

    monkeypatch.setattr(ptg, "_load_token_from_env_files", lambda: "")
    monkeypatch.setattr(sys, "argv", ["publish_to_github.py", "--dry-run"])
    assert ptg.main() == 0


def test_v420_zero_quota_pacing_terms(tmp_path: Path) -> None:
    """Verify zero quota-pacing or gauge-label terms exist across docs, site, UI, manifests, and built output."""
    bgs = _load_script_mod("build_github_showcase")
    out_dir = tmp_path / "gh-pages"
    bgs.build_showcase(out_dir, refresh=False)

    targets: list[Path] = [
        REPO_ROOT / "README.md",
        REPO_ROOT / "CHANGELOG.md",
        REPO_ROOT / "server.json",
        REPO_ROOT / "pyproject.toml",
    ]
    for folder in (REPO_ROOT / "docs", SITE_DIR, V9_DIR, out_dir):
        targets.extend(_iter_non_vendor_files(folder, exclude_vendor=True))

    hits: list[str] = []
    for fp in targets:
        txt = fp.read_text(encoding="utf-8", errors="ignore")
        low = txt.lower()
        for term in BANNED_PACING_TERMS:
            matched = term in txt if term in {"ON PACE", ">WARM<", ">HOT<"} else term in low
            if matched:
                hits.append(f"{fp}: `{term}`")
    assert not hits, "Found disallowed quota-pacing terms:\n" + "\n".join(hits)


def test_v420_docs_data_anchors_links_and_token_svgs(tmp_path: Path) -> None:
    """Verify 4-layer 10-chapter docs_data.js, Layer 1-3 cleanliness, 28-tool grid, excluded docs, and token SVGs."""
    bgs = _load_script_mod("build_github_showcase")
    out_dir = tmp_path / "gh-pages"
    bgs.build_showcase(out_dir, refresh=False)

    probe = tmp_path / "docs_data_probe.cjs"
    probe.write_text(
        'const fs=require("fs"),vm=require("vm"),c={window:{}};'
        'vm.runInNewContext(fs.readFileSync(process.argv[2],"utf-8"),c);'
        'process.stdout.write(JSON.stringify(c.window.AGY_DOCS_DATA));',
        encoding="utf-8",
    )
    proc = subprocess.run(["node", str(probe), str(out_dir / "docs" / "docs_data.js")], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    payload = json.loads(proc.stdout)
    assert payload["version"] == "5.5.0"
    assert payload["groups"] == DOCS_GROUPS_4
    for alias_k, alias_v in (("doc-common-terms", "doc-concepts"), ("doc-how-it-is-built", "doc-architecture"), ("doc-pricing", "doc-reference")):
        assert payload["aliases"].get(alias_k) == alias_v
    assert "doc-overview" not in payload["aliases"]

    chapters = payload["chapters"]
    assert [(ch["id"], ch["source"]) for ch in chapters] == list(CHAPTER_SPECS_10)
    by_id = {ch["id"]: ch for ch in chapters}
    compiled_sources = {s for ch in chapters for s in (ch["source"] if isinstance(ch["source"], list) else [ch["source"]])}
    for excl in EXCLUDED_PUBLIC_DOCS:
        assert excl not in compiled_sources, f"Internal doc leaked into public reader: {excl}"
    assert (REPO_ROOT / "docs" / "DISCOVERABILITY.md").is_file()

    ov = by_id["doc-overview"]
    assert ov["title"] == "01 · Overview"
    assert len(ov["subsections"]) == 3
    assert not re.search(r"<(?:ul|ol|table|pre)\b", ov["html"], re.IGNORECASE), "01 · Overview must stay pure narrative prose"

    readme_txt = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    assert "https://projects.oaworkbench.org/agy-nexus-mcp/" in readme_txt
    assert not any(
        hashlib.sha256(tok.encode("utf-8")).hexdigest()[:12] == "a88c0e9641a6"
        for tok in re.findall(r"[a-z0-9][a-z0-9_.-]{5,63}", readme_txt.lower())
    )

    for ch in chapters:
        for href in re.findall(r'href="([^"]+)"', ch["html"]):
            if not href.startswith(("http://", "https://", "mailto:", "#")):
                assert not re.search(r"\.md(?:$|[?#])", href, flags=re.IGNORECASE), f"Unrewritten .md link in {ch['id']}: {href}"

    assert by_id["doc-architecture"]["title"] == "06 · System Architecture & Security"
    arch_md = (REPO_ROOT / "docs" / "ARCHITECTURE.md").read_text(encoding="utf-8")
    assert "07 · Deployment & Reverse Proxy" in arch_md and "08 · Tools, Roles & Price Book" in arch_md
    arch_html = by_id["doc-architecture"]["html"]
    assert '<h2 id="two-doorway-isolation-lease-only-mcp">' in arch_html and '<h2 id="dual-pool-quota-model-routing-check">' in arch_html
    svgs = re.findall(r"<svg[\s\S]*?</svg>", arch_html)
    assert len(svgs) == 2
    for svg in svgs:
        assert "var(--" in svg
        assert not re.search(r"#[0-9a-fA-F]{3,8}\b", svg), f"Hardcoded hex color found in architecture SVG: {svg[:120]}"
        for attr_val in re.findall(r'(?:fill|stroke)="([^"]+)"', svg):
            assert attr_val == "none" or attr_val.startswith(("var(--", "url(#")), f"Non-token SVG paint: {attr_val}"

    ref_html = by_id["doc-reference"]["html"]
    for req_id in ("docsToolFilterBar", "docsToolFilterStatus", "docsToolGrid"):
        assert f'id="{req_id}"' in ref_html
    card_groups = [g.replace("&amp;", "&") for g in re.findall(r'class="doc-tool-card"[^>]*data-tool-group="([^"]+)"', ref_html)]
    assert len(card_groups) == 28
    assert {g: card_groups.count(g) for g in TOOL_CATEGORY_COUNTS} == TOOL_CATEGORY_COUNTS

    leak_pats = (
        ("CSS selector", re.compile(r"(?<![A-Za-z0-9_-])\.(?:v9|va)-[A-Za-z0-9_-]+")),
        ("SHA-256 hex digest", re.compile(r"\b[0-9a-f]{64}\b", re.IGNORECASE)),
        ("wire byte limit", re.compile(r"(?:18\.5|19\.8)\s*KB", re.IGNORECASE)),
        ("QA viewport/harness leak", re.compile(r"\b(?:verify_visual_contract|1904x971)\b", re.IGNORECASE)),
    )
    for rel_doc in LAYER13_DOCS:
        txt = (REPO_ROOT / rel_doc).read_text(encoding="utf-8")
        for lbl, pat in leak_pats:
            assert not pat.search(txt), f"Layer 1-3 {lbl} leak in {rel_doc}"
    for cid in LAYER13_CHAPTER_IDS:
        txt = by_id[cid]["searchText"] + " " + by_id[cid]["html"]
        for lbl, pat in leak_pats:
            assert not pat.search(txt), f"Layer 1-3 {lbl} leak in compiled #{cid}"
    assert bgs._find_copy_hygiene_hits(".v9-foo 18.5 KB verify_visual_contract 1904x971 " + "a" * 64, "docs/CONCEPTS.md", check_layer13=True)


def test_v420_oaw_switcher_themes_and_empty_state_targets(tmp_path: Path) -> None:
    """Verify OAW portfolio links, all 4 Quiet UI themes, Overview v5.0.0 hero CTA, and #docsEmptyState jump targets."""
    bgs = _load_script_mod("build_github_showcase")
    out_dir = tmp_path / "gh-pages"
    bgs.build_showcase(out_dir, refresh=False)

    for html_path in (WEB_DIR / "index.html", V9_DIR / "index.html"):
        txt = html_path.read_text(encoding="utf-8")
        for url in OAW_URLS[:3]:
            assert url in txt, f"Missing OAW URL {url} in {html_path}"

    for html_path in (SITE_DIR / "index.html", SITE_DIR / "docs.html", out_dir / "index.html", out_dir / "demo" / "index.html", out_dir / "docs" / "index.html"):
        txt = html_path.read_text(encoding="utf-8")
        for url in OAW_URLS:
            assert url in txt, f"Missing OAW URL {url} in {html_path}"
        assert "btnViewSwitcher" not in txt and "oawViewMenu" not in txt and "oaw-crumb-sep" not in txt
        for cls_marker in ("oaw-pop-stage1-back", "oaw-pop-mobile-tabs", "oaw-pop-tab-grid", '<nav class="oaw-context-tabs"'):
            assert cls_marker in txt, f"Missing {cls_marker} in {html_path}"
        res_m = re.search(r'<a\b[^>]*href="https://research\.oaworkbench\.org/"[\s\S]*?</a>', txt)
        assert res_m and "Preview" in res_m.group(0), f"Missing clickable Research Preview link in {html_path}"
        ctx_m = re.search(r'<div id="oawContextPopover"[\s\S]*?</ul>', txt)
        assert ctx_m, f"Missing #oawContextPopover in {html_path}"
        pre_ul, ul_block = ctx_m.group(0).split("<ul", 1)
        back_m = re.search(r'<a\b[^>]*class="[^"]*oaw-pop-stage1-back[^"]*"[\s\S]*?</a>', pre_ul)
        assert back_m and "All Projects" in back_m.group(0), f"Missing All Projects in .oaw-pop-stage1-back in {html_path}"
        ctx_items = re.findall(r"<li\b[\s\S]*?</li>", ul_block)
        assert "oaw-pop-check" in next((li for li in ctx_items if "Antigravity Nexus" in li), "")
        for eid in ("btnContextSwitcher", "btnGlobalSearch"):
            assert f'id="{eid}"' in txt, f"Missing #{eid} in {html_path}"

    demo_html = (out_dir / "demo" / "index.html").read_text(encoding="utf-8")
    assert 'class="v9-showcase-bar oaw-topbar"' in demo_html
    assert demo_html.count('aria-current="page" data-oaw-tab="demo"') == 2
    for route_path, active_tab in ((out_dir / "index.html", "overview"), (out_dir / "demo" / "index.html", "demo"), (out_dir / "docs" / "index.html", "docs")):
        rt_txt = route_path.read_text(encoding="utf-8")
        assert 'class="oaw-wordmark"' in rt_txt and "OAW Projects" in rt_txt
        assert "Antigravity Nexus" in rt_txt and "Quiet User Interface Skills" in rt_txt
        assert 'https://projects.oaworkbench.org/quiet-ui-skills/' in rt_txt
        assert f'data-oaw-tab="{active_tab}"' in rt_txt and f'aria-current="page" data-oaw-tab="{active_tab}"' in rt_txt
        assert "@FrankXLT" in rt_txt
        for theme in QUIET_THEMES:
            assert f'data-theme-opt="{theme}"' in rt_txt, f"Missing theme option {theme} in {route_path}"

    overview_html = (SITE_DIR / "index.html").read_text(encoding="utf-8")
    assert '<span class="bridge-term">Two-Doorway Setup</span>' in overview_html
    assert '<span class="bridge-term">ag-bridge-mcp</span>' not in overview_html
    assert '<h1 id="heroTitle" class="portal-hero-title">Antigravity Nexus</h1>' in overview_html
    kicker_m = re.search(r'<p class="portal-hero-kicker">[\s\S]*?</p>', overview_html)
    assert kicker_m and "v5.5.0" in kicker_m.group(0)
    cta_m = re.search(r'<div class="hero-cta-row">[\s\S]*?</div>', overview_html)
    assert cta_m
    for label in ("Explore Live Demo", "Read the Docs", "GitHub"):
        assert label in cta_m.group(0), f"Missing hero CTA button {label}"
    assert re.search(r'<a\b[^>]*href="\./docs/"[^>]*>Read the Docs</a>', cta_m.group(0))
    assert not re.search(r"<hr\b", overview_html, re.IGNORECASE), "Overview landing page must have zero <hr> dividers"
    for fpath in sorted(SITE_DIR.glob("*")):
        if fpath.is_file():
            assert len(fpath.read_text(encoding="utf-8").splitlines()) <= 500, f"{fpath.name} exceeds 500 lines"

    sdb = _load_script_mod("site_docs_builder")
    rendered_q = sdb._render_inline("[Query](https://projects.oaworkbench.org/?a=1&b=2)", "docs/QUICKSTART.md")
    assert "a=1&amp;b=2" in rendered_q and "&amp;amp;" not in rendered_q
    badge_md = "[![A](https://example.test/a.svg)](https://example.test/a) [![B](https://example.test/b.svg)](https://example.test/b)"
    assert 'class="docs-badge-strip"' in sdb.markdown_to_html(badge_md, source_rel="README.md", used_ids=set())

    bad_dir = tmp_path / "bad_privacy"
    bad_dir.mkdir()
    (bad_dir / "probe.html").write_text("http://172.17.0.10:8098 internal.oaworkbench.org", encoding="utf-8")
    bad_hits = bgs.scan_showcase_privacy(bad_dir)
    assert any("172.17.0.10" in h for h in bad_hits) and any("hashed private identifier" in h for h in bad_hits)

    docs_html = (SITE_DIR / "docs.html").read_text(encoding="utf-8")
    empty_match = re.search(r'<section id="docsEmptyState"[\s\S]*?</section>', docs_html)
    assert empty_match, "Missing #docsEmptyState in web/site/docs.html"
    empty_block = empty_match.group(0)
    assert 'data-docs-reset="1"' in empty_block
    for req_id in EMPTY_STATE_JUMP_IDS:
        assert f'href="#{req_id}"' in empty_block, f"Missing #{req_id} jump target in #docsEmptyState"

    docs_app_js = (SITE_DIR / "docs_app.js").read_text(encoding="utf-8")
    assert 'id="docsTocToggle"' in docs_html and 'byId("docsTocToggle")' in docs_app_js
    assert 'id="docsHeroMeta"' in docs_html and 'byId("docsHeroMeta")' in docs_app_js
    v9_shell_css = (V9_DIR / "v9_shell.css").read_text(encoding="utf-8")
    assert "#v9ShowcaseBar.oaw-topbar" in v9_shell_css and "z-index: 40" in v9_shell_css
    v9_state_js = (V9_DIR / "v9_state.js").read_text(encoding="utf-8")
    assert 's.includes("\\\\")' in v9_state_js
    for site_html_name in ("index.html", "docs.html"):
        site_txt = (SITE_DIR / site_html_name).read_text(encoding="utf-8")
        assert 'referrerpolicy="no-referrer"' in site_txt, f"Missing no-referrer on external font link in {site_html_name}"


def _write_docs_app_vm_probe(probe_path: Path) -> None:
    """Write a compact Node VM DOM harness exercising web/site/docs_app.js against 10-chapter docs_data.js."""
    probe_path.write_text(
        """
const assert = require("assert"), fs = require("fs"), vm = require("vm");
const VOID = new Set(["area","base","br","col","embed","hr","img","input","link","meta","param","source","track","wbr","path","circle","rect","line","polyline","polygon"]);
const toCamel = (s) => s.replace(/^data-/, "").replace(/-([a-z])/g, (_, c) => c.toUpperCase());
const decodeEnt = (s) => String(s || "").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
function matchOne(el, sel) {
  for (const part of sel.split(",").map((s) => s.trim()).filter(Boolean)) {
    let rem = part, ok = true, m;
    const tm = rem.match(/^([a-zA-Z0-9*]+)/);
    if (tm) { if (tm[1] !== "*" && el.tagName !== tm[1].toUpperCase()) ok = false; rem = rem.slice(tm[0].length); }
    while (ok && rem) {
      if (rem[0] === "." && (m = rem.match(/^\\.([\\w-]+)/))) { ok = el.classList.contains(m[1]); rem = rem.slice(m[0].length); }
      else if (rem[0] === "#" && (m = rem.match(/^#([\\w-]+)/))) { ok = el.id === m[1]; rem = rem.slice(m[0].length); }
      else if (rem[0] === "[" && (m = rem.match(/^\\[([^=\\]^]+)(?:(\\^?=)["']([^"']*)["'])?\\]/))) {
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
    this.tagName = String(tag || "DIV").toUpperCase(); this.children = []; this.parentNode = null; this._attrs = new Map();
    this.dataset = {}; this._text = ""; this.value = ""; this.hidden = false; this.open = false; this._ev = new Map();
    this.classList = {
      add: (...cs) => { const s = new Set(this.className.split(/\\s+/).filter(Boolean)); cs.forEach((c) => s.add(c)); this.className = [...s].join(" "); },
      remove: (...cs) => { const s = new Set(this.className.split(/\\s+/).filter(Boolean)); cs.forEach((c) => s.delete(c)); this.className = [...s].join(" "); },
      toggle: (c, f) => { const on = f === undefined ? !this.classList.contains(c) : Boolean(f); on ? this.classList.add(c) : this.classList.remove(c); return on; },
      contains: (c) => this.className.split(/\\s+/).filter(Boolean).includes(c),
    };
  }
  get id() { return this._attrs.get("id") || ""; } set id(v) { this.setAttribute("id", v); }
  get className() { return this._attrs.get("class") || ""; } set className(v) { this.setAttribute("class", v); }
  get firstElementChild() { return this.children[0] || null; }
  get nextElementSibling() { const k = this.parentNode?.children; const i = k ? k.indexOf(this) : -1; return i >= 0 ? (k[i + 1] || null) : null; }
  get parentElement() { return this.parentNode && this.parentNode.tagName !== "#FRAG" ? this.parentNode : null; }
  get attributes() { return [...this._attrs.entries()].map(([name, value]) => ({ name, value })); }
  get textContent() { return this.children.length ? this.children.map((c) => c.textContent).join("") : this._text; }
  set textContent(v) { this.children = []; this._text = String(v ?? ""); }
  setAttribute(k, v) { const key = String(k), val = String(v); this._attrs.set(key, val); if (key === "hidden") this.hidden = true; if (key.startsWith("data-")) this.dataset[toCamel(key)] = val; }
  getAttribute(k) { return this._attrs.has(String(k)) ? this._attrs.get(String(k)) : null; }
  hasAttribute(k) { return this._attrs.has(String(k)); } removeAttribute(k) { this._attrs.delete(String(k)); if (k === "hidden") this.hidden = false; }
  appendChild(n) { if (!n) return n; if (n.tagName === "#FRAG") { n.children.slice().forEach((c) => this.appendChild(c)); return n; } n.parentNode = this; this.children.push(n); return n; }
  append(...ns) { ns.forEach((n) => this.appendChild(typeof n === "string" ? Object.assign(new Element("#TEXT"), { _text: n }) : n)); }
  replaceChildren(...ns) { this.children = []; this.append(...ns); }
  insertBefore(n, r) { const i = this.children.indexOf(r); if (i < 0) return this.appendChild(n); n.parentNode = this; this.children.splice(i, 0, n); return n; }
  insertAdjacentElement(p, n) { if (p === "afterend" && this.parentNode) { const i = this.parentNode.children.indexOf(this); n.parentNode = this.parentNode; this.parentNode.children.splice(i + 1, 0, n); } return n; }
  remove() { if (this.parentNode) this.parentNode.children = this.parentNode.children.filter((c) => c !== this); }
  closest(s) { for (let c = this; c && c.tagName !== "#FRAG"; c = c.parentNode) if (matchOne(c, s)) return c; return null; }
  querySelectorAll(s) { const out = []; const w = (n) => { for (const c of n.children) if (c.tagName !== "#TEXT") { if (matchOne(c, s)) out.push(c); w(c); } }; w(this); return out; }
  querySelector(s) { return this.querySelectorAll(s)[0] || null; }
  addEventListener(t, fn) { if (!this._ev.has(t)) this._ev.set(t, []); this._ev.get(t).push(fn); }
  dispatchEvent(ev) { const e = Object.assign({ defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } }, ev); if (!e.target) e.target = this; (this._ev.get(e.type) || []).forEach((fn) => fn(e)); }
  focus() { doc.activeElement = this; } scrollIntoView() {}
}
function parseHtmlInto(frag, html) {
  const st = [frag], re = /<(\\/?)([a-zA-Z0-9:-]+)([^>]*)>|([^<]+)/g;
  for (let m; (m = re.exec(String(html || ""))); ) {
    if (m[4] !== undefined) { st[st.length - 1].append(decodeEnt(m[4])); continue; }
    const tag = m[2].toLowerCase();
    if (m[1]) { while (st.length > 1 && st[st.length - 1].tagName !== tag.toUpperCase()) st.pop(); if (st.length > 1) st.pop(); continue; }
    const el = new Element(tag);
    for (const am of m[3].matchAll(/([a-zA-Z0-9:-]+)(?:="([^"]*)")?/g)) el.setAttribute(am[1], decodeEnt(am[2] ?? ""));
    st[st.length - 1].appendChild(el);
    if (!VOID.has(tag) && !m[3].trim().endsWith("/")) st.push(el);
  }
}
const root = new Element("BODY"), byIdMap = new Map(), docEv = new Map(), mqlEv = [], add = (tag, id, p = root, a = {}) => { const el = new Element(tag); el.id = id; Object.entries(a).forEach(([k, v]) => el.setAttribute(k, v)); p.appendChild(el); byIdMap.set(id, el); return el; };
add("UL", "docsTocList", add("NAV", "docsTocNav")); add("INPUT", "docsSearchInput"); add("BUTTON", "docsSearchClearBtn"); add("SPAN", "docsSearchStatus");
const empty = add("SECTION", "docsEmptyState", root, { class: "hidden" }); empty.hidden = true; add("SPAN", "docsEmptyQuery", empty); add("BUTTON", "docsResetSearchBtn", empty, { "data-docs-reset": "1" });
add("DIV", "docsHeroMeta"); add("ARTICLE", "docsArticleHost"); add("NAV", "docsPager");
const subbar = add("DIV", "docsMobileSubbar"), toggleBtn = add("BUTTON", "docsTocToggle", subbar);
const ol = add("OL", "docsBreadcrumbList", add("NAV", "docsBreadcrumbNav", subbar));
const chapLi = add("LI", "docsChapterCrumb", ol), curChap = add("A", "docsCurrentChapterTitle", chapLi);
const secCrumb = add("LI", "docsSectionCrumb", ol, { hidden: "" }); secCrumb.hidden = true;
const curSec = add("A", "docsCurrentSectionTitle", secCrumb);
const dialog = add("DIALOG", "docsTocDialog", root, { class: "docs-toc-dialog", closedby: "any" });
dialog.showModal = () => { dialog.open = true; dialog.setAttribute("open", ""); dialog.dispatchEvent({ type: "open" }); }; dialog.close = () => { dialog.open = false; dialog.removeAttribute("open"); dialog.dispatchEvent({ type: "close" }); }; add("UL", "docsTocModalList", dialog);
const loc = { hash: "", search: "", pathname: "/docs/", href: "https://example.test/docs/" }, hist = { replaceState: (_s, _t, u) => { loc.hash = u; } };
const doc = { readyState: "complete", documentElement: { dataset: {} }, body: root, activeElement: null, getElementById: (id) => byIdMap.get(id) || root.querySelector(`#${id}`), createElement: (tag) => { const el = new Element(tag); if (tag.toLowerCase() === "template") { el.content = new Element("#FRAG"); Object.defineProperty(el, "innerHTML", { set(v) { el.content.children = []; parseHtmlInto(el.content, v); } }); } return el; }, createElementNS: (_ns, tag) => new Element(tag), createDocumentFragment: () => new Element("#FRAG"), createTreeWalker: (node) => { const flat = [], w = (n) => { for (const c of n.children) if (c.tagName !== "#TEXT") { flat.push(c); w(c); } }; w(node); let i = 0; return { nextNode: () => (i < flat.length ? flat[i++] : null) }; }, querySelector: (s) => root.querySelector(s), querySelectorAll: (s) => root.querySelectorAll(s), addEventListener: (t, fn) => { if (!docEv.has(t)) docEv.set(t, []); docEv.get(t).push(fn); } };
const ctx = { window: { location: loc, history: hist, matchMedia: (q) => ({ matches: false, addEventListener: (_t, fn) => { if (q.includes("960px")) mqlEv.push(fn); } }), addEventListener: () => {} }, location: loc, history: hist, document: doc, Element, NodeFilter: { SHOW_ELEMENT: 1 }, requestAnimationFrame: (fn) => fn(), setTimeout: () => 1, clearTimeout: () => {} };
ctx.window.document = doc; vm.runInNewContext(fs.readFileSync(process.argv[2], "utf-8"), ctx); vm.runInNewContext(fs.readFileSync(process.argv[3], "utf-8"), ctx);
const fireClick = (el) => { const ev = { type: "click", target: el, defaultPrevented: false, preventDefault() { this.defaultPrevented = true; } }; for (let n = el; n; n = n.parentNode) n.dispatchEvent?.(ev); (docEv.get("click") || []).forEach((fn) => fn(ev)); };
const tocList = byIdMap.get("docsTocList"), statusEl = byIdMap.get("docsSearchStatus"), host = byIdMap.get("docsArticleHost"), pager = byIdMap.get("docsPager");
const tocTxt = tocList.children.map((g) => g.textContent).join("|");
assert(!tocTxt.includes("QUICK JUMPS") && ["Why & First Run", "Workflows", "Architecture", "Reference"].every((g) => tocTxt.includes(g)));
assert.strictEqual(statusEl.textContent, "10 chapters");
assert.strictEqual(byIdMap.get("docsSearchClearBtn").hidden, false);
assert.strictEqual(host.children.length, 1); assert.strictEqual(host.firstElementChild.id, "doc-overview");
assert(curChap.textContent.includes("01 · Overview"));
assert.strictEqual(tocList.querySelector('[data-subs-for="doc-overview"]').hidden, false);
assert.strictEqual(tocList.querySelector('[data-subs-for="doc-architecture"]').hidden, true);
assert.strictEqual(pager.querySelector('[data-dir="prev"]').getAttribute("aria-disabled"), "true");
fireClick(pager.querySelector('[data-dir="next"]'));
assert.strictEqual(host.firstElementChild.id, "doc-concepts");
assert.strictEqual(tocList.querySelector('[data-subs-for="doc-overview"]').hidden, true);
assert.strictEqual(tocList.querySelector('[data-subs-for="doc-concepts"]').hidden, false);
ctx.window.AgyDocsApp.applyFilter("dual-pool");
const fSt = ctx.window.AgyDocsApp.getState(); assert(fSt.visible > 0 && fSt.visible < 10);
assert.strictEqual(statusEl.textContent, `${fSt.visible} of 10 chapters`);
assert.strictEqual(tocList.querySelector('[data-subs-for="doc-architecture"]').hidden, false);
ctx.window.AgyDocsApp.applyFilter("zzzz_unmatched_query_999");
assert.strictEqual(ctx.window.AgyDocsApp.getState().visible, 0); assert.strictEqual(empty.hidden, false); assert.strictEqual(curChap.textContent, "No matching chapters"); assert.strictEqual(pager.hidden, true);
fireClick(byIdMap.get("docsResetSearchBtn"));
assert.strictEqual(ctx.window.AgyDocsApp.getState().visible, 10); assert.strictEqual(statusEl.textContent, "10 chapters"); assert.strictEqual(empty.hidden, true);
const clSub = tocList.querySelector('[data-doc-jump="4-9-7-2026-12-05"]'); assert(clSub); fireClick(clSub);
assert.strictEqual(ctx.window.AgyDocsApp.getState().activeId, "doc-changelog"); assert.strictEqual(ctx.window.AgyDocsApp.getState().activeSubId, "4-9-7-2026-12-05");
assert.strictEqual(secCrumb.hidden, false); assert.strictEqual(curSec.getAttribute("aria-current"), "location"); assert(curChap.textContent.includes("Changelog"));
for (const [alias, target] of [["#doc-common-terms", "doc-concepts"], ["#doc-overview", "doc-overview"], ["#doc-how-it-is-built", "doc-architecture"], ["#doc-pricing", "doc-reference"]]) {
  assert(ctx.window.AgyDocsApp.navigateHash(alias, false, true)); assert.strictEqual(host.firstElementChild.id, target);
}
const toolStatus = host.querySelector("#docsToolFilterStatus"), toolCards = host.querySelectorAll(".doc-tool-card");
assert.strictEqual(toolCards.length, 28); assert.strictEqual(toolStatus.textContent, "Showing 28 of 28 tools");
fireClick(host.querySelector('[data-tool-filter="Session & Access"]'));
assert.strictEqual(toolCards.filter((c) => !c.hidden).length, 4); assert.strictEqual(toolStatus.textContent, "Showing 4 of 28 tools · Session & Access");
toggleBtn.focus(); toggleBtn.dispatchEvent({ type: "click" }); assert.strictEqual(dialog.open, true); assert.strictEqual(toggleBtn.getAttribute("aria-expanded"), "true");
fireClick(byIdMap.get("docsTocModalList").querySelector('a[data-doc-jump="doc-architecture"]'));
assert.strictEqual(dialog.open, false); assert.strictEqual(host.firstElementChild.id, "doc-architecture");
toggleBtn.dispatchEvent({ type: "click" }); assert.strictEqual(dialog.open, true); mqlEv.forEach((fn) => fn({ matches: true }));
assert.strictEqual(dialog.open, false); assert.strictEqual(toggleBtn.getAttribute("aria-expanded"), "false"); console.log("DOCS_APP_VM_OK");
""",
        encoding="utf-8",
    )


def test_v420_docs_quiet_ui_960px_layout_inline_search_and_cache_bust(tmp_path: Path) -> None:
    """Verify Quiet UI 960px accordion TOC layout, 38px mobile subbar, Single-Chapter reader, cache-bust, and VM runtime."""
    bgs = _load_script_mod("build_github_showcase")
    out_dir = tmp_path / "gh-pages"
    bgs.build_showcase(out_dir, refresh=False)

    raw_docs_html = (SITE_DIR / "docs.html").read_text(encoding="utf-8")
    built_docs_html = (out_dir / "docs" / "index.html").read_text(encoding="utf-8")
    expected_assets = (
        "../v9/v9_layers.css", "../v9/vendor/quiet-ui-tokens.css", "../assets/oaw_topbar.css", "../assets/oaw_search.css",
        "../assets/site_shell.css", "../assets/docs.css", "./docs_data.js", "../assets/oaw_search.js", "../assets/site_shell.js", "../assets/docs_app.js",
    )
    for label, html_txt, v_pat in (("raw", raw_docs_html, r"5\.\d+\.\d+(?:\.\d+)?"), ("built", built_docs_html, re.escape(bgs.__version__))):
        for asset in expected_assets:
            assert re.search(rf"{re.escape(asset)}\?v={v_pat}", html_txt), f"Missing cache-busted {asset} in {label} docs.html"
        assert "QUICK JUMPS" not in html_txt
        assert 'id="docsMobileSubbar"' in html_txt and 'id="docsCurrentChapterTitle"' in html_txt
        assert 'id="docsSectionCrumb"' in html_txt and 'id="docsCurrentSectionTitle"' in html_txt
        assert 'id="docsTocToggle"' in html_txt and 'aria-controls="docsTocDialog"' in html_txt
        assert 'id="docsSearchStatus"' in html_txt and "10 chapters" in html_txt and 'id="docsPager"' in html_txt
        assert '<dialog id="docsTocDialog" class="docs-toc-dialog" aria-labelledby="docsTocDialogTitle" closedby="any"' in html_txt
        dialog_open = html_txt.split('<dialog id="docsTocDialog"', 1)[1].split(">", 1)[0]
        assert 'role="dialog"' not in dialog_open and "aria-modal" not in dialog_open
        assert html_txt.index('id="docsMobileSubbar"') < html_txt.index('class="docs-rail"') < html_txt.index('class="docs-main"') < html_txt.index('class="docs-hero"') < html_txt.index('<search class="docs-searchbar"')

    docs_css = (SITE_DIR / "docs.css").read_text(encoding="utf-8")
    assert len(docs_css.splitlines()) <= 500 and "!important" not in docs_css
    assert "@media (min-width: 960px)" in docs_css and "@media (min-width: 760px)" not in docs_css
    assert "clamp(264px, 23vw, 288px) minmax(0, 1fr)" in docs_css and "border-inline-end:" in docs_css
    assert ".docs-rail { display: none;" in docs_css
    mq_960 = docs_css.split("@media (min-width: 960px)", 1)[1].split("/* Grouped Accordion TOC", 1)[0]
    assert "#docsTocToggle, .docs-toc-toggle, .docs-subbar-btn, .docs-subbar-sep { display: none; }" in mq_960
    for marker in ("inset-block-start: 100px", "scroll-margin-block-start: 100px", ".docs-badge-strip", "block-size: 38px;", ".docs-rail-subs:not([hidden])", ".doc-tool-filter-bar", ".doc-tool-grid", ".docs-pager:not([hidden])", "dialog.va-modal-sheet:modal { overscroll-behavior: contain; }", "dialog.docs-toc-dialog:modal { overscroll-behavior: contain; }"):
        assert marker in docs_css, f"Missing docs.css marker: {marker}"
    assert "#docsTocList" not in docs_css and "html:has(" not in docs_css

    docs_app_js = (SITE_DIR / "docs_app.js").read_text(encoding="utf-8")
    assert len(docs_app_js.splitlines()) <= 500
    assert "QUICK JUMPS" not in docs_app_js and "GUIDES" not in docs_app_js
    for marker in ("docs-toc-group", "docs-rail-subs", "docs-rail-sub", "docsTocModalList", "initToolsFilterBar", "renderPagerDom", "docsPager", 'ev.key !== "/"', "dom.clearBtn.hidden = false", "(min-width: 960px)", "docsCurrentChapterTitle", "resolveSectionHeading", "syncFromScroll"):
        assert marker in docs_app_js

    wf09 = (REPO_ROOT / "docs" / "WORKFLOWS.md").read_text(encoding="utf-8").split("## Workflow 9: WF-09", 1)[1]
    for marker in ("960px", "860px", "Four-Layer 10-Chapter", "Active-Chapter Accordion TOC", "Single-Chapter Reader Mode"):
        assert marker in wf09, f"Missing WF-09 docs layout marker: {marker}"

    probe_path = tmp_path / "docs_app_vm_probe.cjs"
    _write_docs_app_vm_probe(probe_path)
    proc = subprocess.run(["node", str(probe_path), str(out_dir / "docs" / "docs_data.js"), str(SITE_DIR / "docs_app.js")], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"
    assert "DOCS_APP_VM_OK" in proc.stdout

