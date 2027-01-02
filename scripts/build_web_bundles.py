#!/usr/bin/env python3
"""Build, minify, hash, and verify /web/v9 static asset bundles with zero external dependencies."""
from __future__ import annotations

import argparse, hashlib, json, re, subprocess, sys, tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = REPO_ROOT / "web"
V9_DIR = WEB_DIR / "v9"
DIST_DIR = V9_DIR / "dist"
MANIFEST_PATH = DIST_DIR / "bundle_manifest.json"
APP_VERSION = "5.6.7"

BUNDLE_SPECS: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("v9_auth_boot", "js", ("web/v9/v9_auth_boot.js",)),
    ("v9_vendor", "js", (
        "web/v9/vendor/echarts.min.js", "web/v9/vendor/quiet-evidence-bundle.js",
        "web/v9/vendor/echarts-layout-defaults.js", "web/v9/vendor/echarts-quiet-adapter.js",
    )),
    ("v9_gallery_tools", "js", ("web/gallery_select.js", "web/sheet_builder.js")),
    ("v9_studio_css", "css", (
        "web/v9/v9_layers.css", "web/v9/vendor/quiet-ui-tokens.css", "web/v9/vendor/quiet-evidence-bundle.css",
        "web/v9/v9_palettes.css", "web/v9/v9_shell.css", "web/v9/v9_cockpit.css", "web/v9/v9_profile_drawer.css", "web/v9/v9_profile_drawer_ext.css", "web/v9/v9_rail.css", "web/v9/v9_analytics.css", "web/v9/v9_wire_card.css", "web/v9/v9_cidr_radar.css", "web/v9/v9_workload_unified.css", "web/v9/v9_plot_help.css", "web/v9/v9_period_grid.css",
        "web/v9/v9_quota_cards.css", "web/v9/v9_billing_client.css", "web/v9/v9_billing_unified.css", "web/v9/v9_efficiency_card.css", "web/v9/v9_speed_card.css", "web/v9/v9_speed_difficulty.css", "web/v9/v9_task_size.css", "web/v9/v9_billing_scatter.css", "web/v9/v9_live_quota.css", "web/v9/v9_workspace.css",
        "web/v9/v9_tables_and_rail.css", "web/v9/v9_tables_singleline.css", "web/v9/v9_errors_drawer.css",
        "web/v9/v9_catalog_banner.css", "web/v9/v9_settings.css", "web/v9/v9_passkeys.css",
        "web/v9/v9_notifications.css", "web/v9/v9_overlay_shell.css", "web/v9/v9_workspace_notes.css", "web/v9/v9_git.css", "web/v9/v9_git_rail.css", "web/v9/v9_workbench_chrome.css", "web/v9/v9_corners.css", "web/v9/v9_bidirectional.css", "web/v9/v9_cadence_rhythm.css", "web/v9/v9_widescreen_plots.css",
    )),
    ("v9_studio_js", "js", (
        "web/v9/v9_ui_shared.js", "web/v9/v9_project_palette.js", "web/v9/v9_state.js", "web/v9/v9_bucket_rollup.js", "web/v9/v9_smart_loader.js", "web/v9/v9_analytics_state.js", "web/v9/v9_period_grid.js", "web/v9/v9_workspaces_state.js",
        "web/v9/v9_projects_modal.js", "web/v9/v9_pool_popover.js", "web/v9/v9_cockpit_nav.js",
        "web/v9/v9_table_sort.js", "web/v9/v9_spark_bars.js",
        "web/v9/v9_caliper_bars.js", "web/v9/v9_plot_trend_svgs.js", "web/v9/v9_plot_guide_data.js", "web/v9/v9_plot_guide_modal.js", "web/v9/v9_plot_help.js", "web/v9/v9_demo_loader.js", "web/v9/v9_demo_docs.js", "web/v9/v9_demo_quota.js",
        "web/v9/v9_demo_speed.js", "web/v9/v9_demo_recent.js", "web/v9/v9_demo_git.js", "web/v9/v9_demo_cadence.js", "web/v9/v9_demo_adapter.js", "web/v9/v9_catalog_banner.js",
        "web/v9/v9_billing_math.js", "web/v9/v9_bidirectional_plot.js", "web/v9/v9_opposing_caliper.js", "web/v9/v9_cadence_rhythm.js", "web/v9/v9_cadence_linear.js", "web/v9/v9_billing.js",
        "web/v9/v9_billing_pool_chart.js", "web/v9/v9_billing_project_chart.js", "web/v9/v9_billing_client.js", "web/v9/v9_billing_unified.js", "web/v9/v9_pacer_math.js",
        "web/v9/v9_burndown.js", "web/v9/v9_quota_caret.js", "web/v9/v9_wire_time.js", "web/v9/v9_wire_card.js", "web/v9/v9_cidr_radar.js", "web/v9/v9_charts.js",
        "web/v9/v9_heatmap.js", "web/v9/v9_quota_cards.js", "web/v9/v9_launch_modal.js", "web/v9/v9_budget_limits.js",
        "web/v9/v9_issue_markup.js", "web/v9/v9_github_auth.js", "web/v9/v9_issue_tracker.js",
        "web/v9/v9_overlay_helpers.js", "web/v9/v9_profile_drawer.js", "web/v9/v9_settings.js", "web/v9/v9_about_modal.js", "web/v9/v9_errors_drawer.js",
        "web/v9/v9_errors_card.js", "web/v9/v9_live_quota.js", "web/v9/v9_efficiency_card.js", "web/v9/v9_subagent_shared.js", "web/v9/v9_speed_log.js", "web/v9/v9_speed_difficulty.js", "web/v9/v9_speed_trends.js", "web/v9/v9_speed_runs.js", "web/v9/v9_speed_plot.js", "web/v9/v9_speed_actions.js", "web/v9/v9_speed_card.js", "web/v9/v9_task_size_buckets.js", "web/v9/v9_task_size_data.js", "web/v9/v9_task_size_lanes.js", "web/v9/v9_task_size_zones.js", "web/v9/v9_task_size_typical.js", "web/v9/v9_task_size_table.js", "web/v9/v9_task_size_card.js", "web/v9/v9_billing_scatter_plot.js", "web/v9/v9_billing_scatter.js",
        "web/v9/v9_project_view.js", "web/v9/v9_workload_tables.js", "web/v9/v9_analytics.js", "web/v9/v9_workload_diff.js", "web/v9/v9_workload_unified.js",
        "web/v9/v9_hierarchy.js", "web/v9/v9_markdown.js",
        "web/v9/v9_handoff_drawer.js", "web/v9/v9_handoffs_view.js", "web/v9/v9_relay_drawer.js", "web/v9/v9_workspace_notes.js", "web/v9/v9_upload.js", "web/v9/v9_workspace.js",
        "web/v9/v9_gallery.js", "web/v9/v9_lightbox_pins.js", "web/v9/v9_lightbox.js",
        "web/v9/v9_lease_ui.js", "web/v9/v9_passkeys.js", "web/v9/v9_toast.js", "web/v9/v9_notifications.js",
        "web/v9/v9_git_data.js", "web/v9/v9_git_graph.js", "web/v9/v9_git_inspector.js", "web/v9/v9_git_rail.js",
        "web/v9/v9_git_view.js", "web/v9/v9_app.js",
    )),
)

_SW_STATIC_ASSETS: tuple[str, ...] = (
    "gallery_page.css", "gallery_page.js", "manifest.webmanifest",
    "icon.svg", "icon-192.png", "icon-512.png", "demo_thumb_desktop.png",
    "demo_thumb_workspace.png", "demo_thumb_foldable.png", "demo_thumb_mobile.png", "demo_thumb_health.png",
)

_JS_REGEX_KEYWORDS = frozenset({
    "return", "throw", "case", "default", "delete", "void", "typeof",
    "in", "instanceof", "new", "else", "do", "await", "yield", "of",
})


def _scan_quoted(text: str, start: int, quote: str) -> int:
    i, n = start + 1, len(text)
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == quote:
            return i + 1
        i += 1
    return n


def minify_css(text: str) -> str:
    """Strip CSS comments and collapse excess whitespace outside quotes and url() while keeping calc/media intact."""
    out: list[str] = []
    i, n, paren_depth, in_at_rule = 0, len(text), 0, False
    while i < n:
        ch = text[i]
        if ch in ("'", '"'):
            end = _scan_quoted(text, i, ch)
            out.append(text[i:end])
            i = end
        elif text[i:i + 4].lower() == "url(" and (i == 0 or not (text[i - 1].isalnum() or text[i - 1] in "_-")):
            j = i + 4
            while j < n and text[j] != ")":
                j = _scan_quoted(text, j, text[j]) if text[j] in ("'", '"') else (j + 1)
            j = min(n, j + 1)
            out.append(text[i:j])
            i = j
        elif ch == "/" and i + 1 < n and text[i + 1] == "*":
            end = text.find("*/", i + 2)
            i = n if end == -1 else end + 2
            if out and out[-1] not in " \t\n{};:,([" and not (out[-1] == ":" and paren_depth == 0 and not in_at_rule):
                out.append(" ")
        elif ch in " \t\r\n\f":
            while i < n and text[i] in " \t\r\n\f":
                i += 1
            if out and out[-1] not in " {};," and not (out[-1] == ":" and paren_depth == 0 and not in_at_rule):
                out.append(" ")
        elif ch in "{};,":
            if out and out[-1] == " ":
                out.pop()
            if ch in "{;":
                in_at_rule = False
            out.append(ch)
            i += 1
        else:
            if ch == "@":
                in_at_rule = True
            elif ch == "(":
                paren_depth += 1
            elif ch == ")":
                paren_depth = max(0, paren_depth - 1)
            out.append(ch)
            i += 1
    if out and out[-1] == " ":
        out.pop()
    return "".join(out)


def _scan_js_regex(text: str, start: int) -> int:
    i, n, in_class = start + 1, len(text), False
    while i < n:
        ch = text[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "[":
            in_class = True
        elif ch == "]" and in_class:
            in_class = False
        elif ch == "/" and not in_class:
            i += 1
            while i < n and text[i].isalpha():
                i += 1
            return i
        elif ch in "\r\n":
            return i
        i += 1
    return n


def _scan_js_template(text: str, pos: int, brace_depth: int, template_stack: list[int], out: list[str]) -> tuple[int, bool]:
    n = len(text)
    while pos < n:
        c = text[pos]
        if c == "\\":
            out.append(text[pos:pos + 2])
            pos += 2
        elif c == "`":
            out.append("`")
            return pos + 1, False
        elif c == "$" and pos + 1 < n and text[pos + 1] == "{":
            out.append("${")
            template_stack.append(brace_depth)
            return pos + 2, True
        else:
            out.append(c)
            pos += 1
    return n, False


def _flush_js_ws(out: list[str], pending_space: bool, pending_nl: bool) -> tuple[bool, bool]:
    if pending_nl:
        if out and out[-1] != "\n":
            out.append("\n")
    elif pending_space and out and out[-1] != "\n":
        out.append(" ")
    return False, False


def _scan_js_num(text: str, start: int) -> int:
    j, n = start + 1, len(text)
    while j < n and (text[j].isalnum() or text[j] in "._"):
        if text[j] in "eE" and j + 1 < n and text[j + 1] in "+-":
            j += 2
            continue
        j += 1
    return j


def minify_js(text: str, *, keep_intact: bool = False) -> str:
    """Strip JS comments and blank lines/trailing spaces safely outside strings, template literals, and regexes."""
    if keep_intact:
        return text
    out: list[str] = []
    template_stack: list[int] = []
    i, n, brace_depth = 0, len(text), 0
    can_regex, pending_space, pending_nl = True, False, False

    while i < n:
        ch, nxt = text[i], (text[i + 1] if i + 1 < n else "")
        if ch in " \t\r":
            pending_space, i = True, i + 1
        elif ch == "\n":
            pending_nl, pending_space, i = True, False, i + 1
        elif ch == "/" and nxt == "/":
            end = text.find("\n", i + 2)
            i = n if end == -1 else end
        elif ch == "/" and nxt == "*":
            end = text.find("*/", i + 2)
            chunk = text[i + 2:] if end == -1 else text[i + 2:end]
            i = n if end == -1 else end + 2
            pending_nl, pending_space = (True, False) if "\n" in chunk else (pending_nl, True)
        elif ch in ("'", '"'):
            pending_space, pending_nl = _flush_js_ws(out, pending_space, pending_nl)
            end = _scan_quoted(text, i, ch)
            out.append(text[i:end])
            i, can_regex = end, False
        elif ch == "`":
            pending_space, pending_nl = _flush_js_ws(out, pending_space, pending_nl)
            out.append("`")
            i, can_regex = _scan_js_template(text, i + 1, brace_depth, template_stack, out)
        elif ch == "/" and can_regex:
            pending_space, pending_nl = _flush_js_ws(out, pending_space, pending_nl)
            end = _scan_js_regex(text, i)
            out.append(text[i:end])
            i, can_regex = end, False
        elif ch.isalpha() or ch in "_$":
            pending_space, pending_nl = _flush_js_ws(out, pending_space, pending_nl)
            j = i + 1
            while j < n and (text[j].isalnum() or text[j] in "_$"):
                j += 1
            ident = text[i:j]
            out.append(ident)
            i, can_regex = j, ident in _JS_REGEX_KEYWORDS
        elif ch.isdigit() or (ch == "." and nxt.isdigit()):
            pending_space, pending_nl = _flush_js_ws(out, pending_space, pending_nl)
            j = _scan_js_num(text, i)
            out.append(text[i:j])
            i, can_regex = j, False
        else:
            pending_space, pending_nl = _flush_js_ws(out, pending_space, pending_nl)
            if ch == "{":
                brace_depth += 1
            elif ch == "}":
                if template_stack and brace_depth == template_stack[-1]:
                    template_stack.pop()
                    out.append("}")
                    i, can_regex = _scan_js_template(text, i + 1, brace_depth, template_stack, out)
                    continue
                brace_depth = max(0, brace_depth - 1)
            if (ch == "+" and nxt == "+") or (ch == "-" and nxt == "-"):
                out.append(ch + nxt)
                i, can_regex = i + 2, False
            elif ch == "=" and nxt == ">":
                out.append("=>")
                i, can_regex = i + 2, True
            else:
                out.append(ch)
                i, can_regex = i + 1, ch not in ")]"
    return "".join(out).strip()


def build_bundle_contents(allow_partial: bool = False) -> dict[str, dict[str, Any]]:
    """Read, minify, and hash all configured BUNDLE_SPECS."""
    built: dict[str, dict[str, Any]] = {}
    for key, ext, rel_sources in BUNDLE_SPECS:
        chunks, used_sources, missing = [], [], []
        for rel in rel_sources:
            src_path = REPO_ROOT / rel
            if not src_path.is_file():
                missing.append(rel)
                continue
            raw = src_path.read_text(encoding="utf-8")
            if ext == "css":
                part = minify_css(raw)
            else:
                part = minify_js(raw, keep_intact=(src_path.name == "echarts.min.js")).rstrip()
                if part and not part.endswith(";"):
                    part += ";"
            if part:
                chunks.append(part)
            used_sources.append(rel)
        if missing and not allow_partial:
            raise FileNotFoundError(f"Missing bundle source(s) for {key}: {', '.join(missing)}")
        if missing and allow_partial:
            print(f"[build_web_bundles] partial: skipped missing {key} sources: {', '.join(missing)}", file=sys.stderr)
        raw_bytes = (("\n".join(chunks).strip() + "\n") if chunks else "").encode("utf-8")
        full_sha = hashlib.sha256(raw_bytes).hexdigest()
        short_hash = full_sha[:8]
        filename = f"{key}.{short_hash}.min.{ext}"
        built[key] = {
            "filename": filename, "rel_path": f"v9/dist/{filename}", "web_path": f"/web/v9/dist/{filename}",
            "ext": ext, "sha256": full_sha, "hash": short_hash, "bytes": len(raw_bytes),
            "sources": used_sources, "_content_bytes": raw_bytes,
        }
    return built


def _manifest_payload(built: dict[str, dict[str, Any]], allow_partial: bool) -> str:
    bundles_meta = {k: {fk: fv for fk, fv in info.items() if fk != "_content_bytes"} for k, info in built.items()}
    is_partial = allow_partial and any(len(built[k]["sources"]) < len(srcs) for k, _, srcs in BUNDLE_SPECS)
    return json.dumps({"version": APP_VERSION, "partial": is_partial, "bundles": bundles_meta}, indent=2, sort_keys=True) + "\n"


def _validate_js_syntax(js_bytes: bytes, label: str) -> None:
    with tempfile.NamedTemporaryFile("wb", suffix=".min.js", delete=True) as tmp:
        tmp.write(js_bytes)
        tmp.flush()
        proc = subprocess.run(["node", "--check", tmp.name], capture_output=True, text=True)
        if proc.returncode != 0:
            raise RuntimeError(f"node --check failed for {label}:\n{proc.stderr or proc.stdout}")


def _replace_marker_block(text: str, start_marker: str, end_marker: str, body_lines: list[str]) -> str:
    pattern = re.compile(rf"(?P<indent>[ \t]*){re.escape(start_marker)}.*?{re.escape(end_marker)}", re.S)

    def _sub(match: re.Match[str]) -> str:
        indent = match.group("indent")
        inner = "\n".join(f"{indent}{line}" for line in body_lines)
        return f"{indent}{start_marker}\n{inner}\n{indent}{end_marker}" if inner else f"{indent}{start_marker}\n{indent}{end_marker}"

    return pattern.sub(_sub, text)


def rewrite_html_markers(html_text: str, built: dict[str, dict[str, Any]]) -> str:
    """Rewrite AGY_BUNDLE_{CSS,AUTH,DEFER} marker blocks when present."""
    html_text = _replace_marker_block(
        html_text, "<!-- AGY_BUNDLE_CSS -->", "<!-- /AGY_BUNDLE_CSS -->",
        [f'<link rel="stylesheet" href="/web/v9/dist/{built["v9_studio_css"]["filename"]}?v={APP_VERSION}" />'],
    )
    html_text = _replace_marker_block(
        html_text, "<!-- AGY_BUNDLE_AUTH -->", "<!-- /AGY_BUNDLE_AUTH -->",
        [f'<script src="/web/v9/dist/{built["v9_auth_boot"]["filename"]}?v={APP_VERSION}"></script>'],
    )
    return _replace_marker_block(
        html_text, "<!-- AGY_BUNDLE_DEFER -->", "<!-- /AGY_BUNDLE_DEFER -->",
        [
            f'<script src="/web/v9/dist/{built["v9_vendor"]["filename"]}?v={APP_VERSION}" defer></script>',
            f'<script src="/web/v9/dist/{built["v9_gallery_tools"]["filename"]}?v={APP_VERSION}" defer></script>',
            f'<script src="/web/v9/dist/{built["v9_studio_js"]["filename"]}?v={APP_VERSION}" defer></script>',
        ],
    )


def rewrite_sw_markers(sw_text: str, built: dict[str, dict[str, Any]]) -> str:
    """Rewrite CACHE_NAME and AGY_SW_ASSETS / AGY_SW_NAMES marker blocks in web/sw.js when present."""
    bundle_order = ("v9_studio_css", "v9_auth_boot", "v9_vendor", "v9_gallery_tools", "v9_studio_js")
    asset_lines = [f'"/web/v9/dist/{built[k]["filename"]}?v={APP_VERSION}",' for k in bundle_order]
    name_lines = [f'"v9/dist/{built[k]["filename"]}",' for k in bundle_order]
    for rel in _SW_STATIC_ASSETS:
        q = f"?v={APP_VERSION}" if rel.endswith((".js", ".css")) else ""
        asset_lines.append(f'"/web/{rel}{q}",')
        name_lines.append(f'"{rel}",')
    sw_text = re.sub(
        r'^const\s+CACHE_NAME\s*=\s*["\']agy-nexus-v[^"\']*["\'];',
        f'const CACHE_NAME = "agy-nexus-v{APP_VERSION}";',
        sw_text,
        count=1,
        flags=re.M,
    )
    sw_text = _replace_marker_block(sw_text, "/* AGY_SW_ASSETS_START */", "/* AGY_SW_ASSETS_END */", asset_lines)
    return _replace_marker_block(sw_text, "/* AGY_SW_NAMES_START */", "/* AGY_SW_NAMES_END */", name_lines)


def check_bundles(built: dict[str, dict[str, Any]], allow_partial: bool) -> int:
    """Verify web/v9/dist, bundle_manifest.json, node --check, and any active HTML/SW markers."""
    errors: list[str] = []
    if not MANIFEST_PATH.is_file():
        errors.append(f"Missing manifest: {MANIFEST_PATH}")
    elif MANIFEST_PATH.read_text(encoding="utf-8") != _manifest_payload(built, allow_partial):
        errors.append("bundle_manifest.json does not match current source files")

    expected_names = {info["filename"] for info in built.values()}
    if not DIST_DIR.is_dir():
        errors.append(f"Missing dist directory: {DIST_DIR}")
    elif (on_disk := {p.name for p in DIST_DIR.glob("v9_*.min.*") if p.is_file()}) != expected_names:
        errors.append(f"Stale or missing dist bundles: expected={sorted(expected_names)} actual={sorted(on_disk)}")

    for info in built.values():
        path = DIST_DIR / info["filename"]
        if not path.is_file():
            errors.append(f"Missing bundle file: {path}")
        elif (raw := path.read_bytes()) != info["_content_bytes"]:
            errors.append(f"Stale bundle content: {path.name}")
        elif info["ext"] == "js":
            try:
                _validate_js_syntax(raw, path.name)
            except RuntimeError as exc:
                errors.append(str(exc))

    v9_html, web_html, sw_path = V9_DIR / "index.html", WEB_DIR / "index.html", WEB_DIR / "sw.js"
    for target, rewriter in ((v9_html, rewrite_html_markers), (web_html, rewrite_html_markers), (sw_path, rewrite_sw_markers)):
        if target.is_file() and rewriter(orig := target.read_text(encoding="utf-8"), built) != orig:
            errors.append(f"Out-of-date bundle markers in {target.relative_to(REPO_ROOT)}")
    if sw_path.is_file():
        m_cache = re.search(r'^const\s+CACHE_NAME\s*=\s*["\']([^"\']+)["\'];', sw_path.read_text(encoding="utf-8"), flags=re.M)
        if not m_cache or m_cache.group(1) != f"agy-nexus-v{APP_VERSION}":
            errors.append(f"Stale CACHE_NAME in {sw_path.relative_to(REPO_ROOT)}: expected=agy-nexus-v{APP_VERSION} actual={m_cache.group(1) if m_cache else '<missing>'}")
    if v9_html.is_file() and web_html.is_file() and v9_html.read_text(encoding="utf-8") != web_html.read_text(encoding="utf-8"):
        errors.append("web/index.html does not match web/v9/index.html")

    if errors:
        for err in errors:
            print(f"[build_web_bundles] CHECK FAILED: {err}", file=sys.stderr)
        return 1
    print(f"[build_web_bundles] CHECK OK ({len(built)} bundles verified)")
    return 0


def write_bundles(built: dict[str, dict[str, Any]], allow_partial: bool) -> int:
    """Validate JS syntax, write bundles + manifest, clean stale hashes, and rewrite any present markers."""
    for info in built.values():
        if info["ext"] == "js":
            _validate_js_syntax(info["_content_bytes"], info["filename"])

    DIST_DIR.mkdir(parents=True, exist_ok=True)
    expected_names = {info["filename"] for info in built.values()}
    for old_file in DIST_DIR.glob("v9_*.min.*"):
        if old_file.is_file() and old_file.name not in expected_names:
            old_file.unlink()

    for info in built.values():
        (DIST_DIR / info["filename"]).write_bytes(info["_content_bytes"])
        print(f"[build_web_bundles] wrote {info['rel_path']} ({info['bytes']} B, {len(info['sources'])} sources)")

    MANIFEST_PATH.write_text(_manifest_payload(built, allow_partial), encoding="utf-8")
    v9_html, web_html, sw_path = V9_DIR / "index.html", WEB_DIR / "index.html", WEB_DIR / "sw.js"
    if v9_html.is_file():
        orig_v9 = v9_html.read_text(encoding="utf-8")
        updated_v9 = rewrite_html_markers(orig_v9, built)
        if updated_v9 != orig_v9:
            v9_html.write_text(updated_v9, encoding="utf-8")
            print(f"[build_web_bundles] updated markers in {v9_html.relative_to(REPO_ROOT)}")
        if not web_html.is_file() or web_html.read_text(encoding="utf-8") != updated_v9:
            web_html.write_text(updated_v9, encoding="utf-8")
            print(f"[build_web_bundles] synced {web_html.relative_to(REPO_ROOT)} from {v9_html.relative_to(REPO_ROOT)}")
    if sw_path.is_file() and (updated_sw := rewrite_sw_markers(orig_sw := sw_path.read_text(encoding="utf-8"), built)) != orig_sw:
        sw_path.write_text(updated_sw, encoding="utf-8")
        print(f"[build_web_bundles] updated markers in {sw_path.relative_to(REPO_ROOT)}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build minified hashed /web/v9 asset bundles.")
    parser.add_argument("--allow-partial", action="store_true", help="Skip missing optional source files.")
    parser.add_argument("--check", action="store_true", help="Verify dist bundles and markers without writing.")
    args = parser.parse_args(argv)
    built = build_bundle_contents(allow_partial=args.allow_partial)
    return check_bundles(built, args.allow_partial) if args.check else write_bundles(built, args.allow_partial)


if __name__ == "__main__":
    raise SystemExit(main())
