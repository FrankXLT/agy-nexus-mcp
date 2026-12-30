#!/usr/bin/env python3
"""
scripts/site_docs_builder.py — Pure-Stdlib Markdown Compiler & Public Docs Site Builder.

Compiles the Four-Layer 10-Chapter documentation (`OVERVIEW.md`, `CONCEPTS.md`, `QUICKSTART.md`,
`EVERYDAY_WORKFLOWS.md`, `STUDIO_TOUR.md`, `ARCHITECTURE.md`, `DEPLOYMENT.md`,
`REFERENCE.md`, `CHANGELOG.md` + `CHANGELOG_ARCHIVE.md`, and `ROADMAP.md`) into `build/gh-pages/`
for the Three-Route Public Project Site (`./`, `./demo/`, `./docs/`).
"""
from __future__ import annotations

from datetime import datetime, timezone
import html
import json
from pathlib import Path
import posixpath
import re
import shutil
from typing import Any

GITHUB_BLOB_BASE = "https://github.com/FrankXLT/agy-nexus-mcp/blob/main/"
GROUPS: tuple[str, ...] = ("Why & First Run", "Workflows", "Architecture", "Reference")
_ALIASES: dict[str, str] = {
    "doc-common-terms": "doc-concepts",
    "doc-guide": "doc-quickstart",
    "doc-workflows": "doc-everyday-workflows",
    "doc-how-it-is-built": "doc-architecture",
    "doc-pricing": "doc-reference",
}
_DOC_SLUG_MAP: dict[str, str] = {
    "OVERVIEW.md": "overview",
    "CONCEPTS.md": "concepts",
    "QUICKSTART.md": "quickstart",
    "EVERYDAY_WORKFLOWS.md": "everyday-workflows",
    "STUDIO_TOUR.md": "studio-tour",
    "ARCHITECTURE.md": "architecture",
    "DEPLOYMENT.md": "deployment",
    "REFERENCE.md": "reference",
    "CHANGELOG.md": "changelog",
    "CHANGELOG_ARCHIVE.md": "changelog",
    "ROADMAP.md": "roadmap",
    "GUIDE.md": "quickstart",
    "HOW_IT_IS_BUILT.md": "architecture",
    "WORKFLOWS.md": "everyday-workflows",
}
_CALLOUT_TONES: dict[str, tuple[str, str]] = {
    "NOTE": ("note", "Note"), "TIP": ("tip", "Tip"), "IMPORTANT": ("important", "Important"),
    "WARNING": ("warn", "Warning"), "CAUTION": ("danger", "Caution"),
}
_HEADING_RE = re.compile(r"^(#{1,4})\s+(.*?)\s*#*\s*$")
_FENCE_RE = re.compile(r"^```([A-Za-z0-9_+-]*)\s*$")
_UL_RE = re.compile(r"^(\s*)[-*+]\s+(.*)$")
_OL_RE = re.compile(r"^(\s*)\d+\.\s+(.*)$")
_TASK_RE = re.compile(r"^\[([ xX])\]\s+(.*)$")
_CALLOUT_RE = re.compile(r"^\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*(.*)$", re.I)

_CHAPTER_SPECS: tuple[tuple[str, int, str, str, str, str, str | tuple[str, ...], list[str], str], ...] = (
    (
        "doc-overview", 1, GROUPS[0], "Overview", "01 · Overview", "01 · Why & First Run",
        "docs/OVERVIEW.md", ["overview", "introduction", "mental-model", "two-doorway", "leases", "passkeys", "waves", "principles"],
        "Why remote coding needs a calm observation gallery, how Gemini, Overwatch Studio, and the local IDE connect, and the four core principles.",
    ),
    (
        "doc-concepts", 2, GROUPS[0], "Use Cases & Core Concepts", "02 · Use Cases & Core Concepts", "01 · Why & First Run",
        "docs/CONCEPTS.md", ["concepts", "use-cases", "two-doorway", "nxl_", "passkeys", "common-terms", "use-in-ide", "billing"],
        "Everyday use cases, two-doorway isolation, 1:1:1 nxl_ leases, Background API Runs, additive billing, and common terms.",
    ),
    (
        "doc-quickstart", 3, GROUPS[0], "Quickstart & IDE Setup", "03 · Quickstart & IDE Setup", "01 · Why & First Run",
        "docs/QUICKSTART.md", ["quickstart", "install", "stdio", "ide", "gemini", "lease", "worktrees"],
        "Five-minute terminal quickstart, Overwatch Studio & Host Companion startup, IDE settings, and parallel worktrees.",
    ),
    (
        "doc-everyday-workflows", 4, GROUPS[1], "Everyday Workflows", "04 · Everyday Workflows", "02 · Workflows",
        "docs/EVERYDAY_WORKFLOWS.md", ["workflows", "lease", "launch-card", "handoff", "workspaces", "pins", "gallery", "lock"],
        "Approving per-chat leases, delta check-ins, Background API Runs, Project Notes, screenshot pins, and batch galleries.",
    ),
    (
        "doc-studio-tour", 5, GROUPS[1], "Reading Overwatch Studio", "05 · Reading Overwatch Studio", "02 · Workflows",
        "docs/STUDIO_TOUR.md", ["studio", "overwatch", "pacer", "caliper", "whiskers", "heatmap", "Efficiency Map", "Workload Over Time", "Daily Cost", "User Profile overlay", "Plot Types Guide", "plot-help", "0-100", "workspace", "themes"],
        "Top bar controls, User Profile overlay, Plot Types Guide and plot-help popovers, 5h/7d quota pacers, 0-100 Efficiency Map, Workload Over Time, Daily Cost, caliper share bars, range whiskers, and Workspace gallery.",
    ),
    (
        "doc-architecture", 6, GROUPS[2], "System Architecture & Security", "06 · System Architecture & Security", "03 · Architecture",
        "docs/ARCHITECTURE.md", ["architecture", "security", "two-doorway", "praxis", "passkeys", "wire-budget", "polyglot", "sqlite"],
        "End-to-end topology, Two-Doorway isolation, Dual-Pool quota routing, BridgeCompatMiddleware, and Polyglot indexing.",
    ),
    (
        "doc-deployment", 7, GROUPS[3], "Deployment & Reverse Proxy", "07 · Deployment & Reverse Proxy", "04 · Reference",
        "docs/DEPLOYMENT.md", ["deployment", "docker", "systemd", "nginx", "cloudflare", "init_secrets", "AGY_RECOVERY_ALLOWED_IPS", "AGY_TRUSTED_PROXIES"],
        "Secrets initialization, IP-gated recovery, host companion service, Docker/systemd, reverse proxies, and troubleshooting.",
    ),
    (
        "doc-reference", 8, GROUPS[3], "Tools, Roles & Price Book", "08 · Tools, Roles & Price Book", "04 · Reference",
        "docs/REFERENCE.md", ["reference", "28-tools", "subagents", "env", "ports", "pricing", "price-book", "telemetry"],
        "Filterable 28 MCP tool catalog, 13 subagent roles, environment variables, ports, and active Price Book.",
    ),
    (
        "doc-changelog", 9, GROUPS[3], "Changelog", "09 · Changelog", "04 · Reference",
        ("CHANGELOG.md", "docs/CHANGELOG_ARCHIVE.md"), ["changelog", "releases", "archive", "history"],
        "Full release history across CHANGELOG.md and docs/CHANGELOG_ARCHIVE.md.",
    ),
    (
        "doc-roadmap", 10, GROUPS[3], "Roadmap (5.6 & 6.x)", "10 · Roadmap (5.6 & 6.x)", "04 · Reference",
        "docs/ROADMAP.md", ["Roadmap", "5.5", "5.6", "6.0", "6.1", "6.2", "Efficiency Map", "Daily Cost", "User Profile overlay", "Passkey", "Period Grid", "DPI Muting", "Density Bar Borders", "Provenance"],
        "Product roadmap covering shipped Release 5.6.3 Unified MCP Wire Scatter & Time-Domain Analytics, Release 5.6.2 Efficiency Map & Run Cost Map (Uncached Equivalent), Release 5.6.0 Unified Workload, Efficiency Map, Daily Cost, User Profile overlay & Passkey re-prompt, Release 5.5.3, Release 5.5.2 Native Windows 11 Support & Price Book Bot Fix, Release 5.5.1 Foldable Round-Trip Scaling, Resolution Restore & Release 5.5.0 Period Grid plus planned Release 6.0–6.2 Provenance & Federation milestones.",
    ),
)


def _slugify(text: str, used_ids: set[str]) -> str:
    clean = re.sub(r"`([^`]*)`", r"\1", re.sub(r"<[^>]+>", "", text))
    base = re.sub(r"[^a-z0-9]+", "-", clean.lower()).strip("-") or "section"
    cand, idx = base, 2
    while cand in used_ids:
        cand, idx = f"{base}-{idx}", idx + 1
    used_ids.add(cand)
    return cand


def _rewrite_doc_url(raw_url: str, source_rel: str, *, is_image: bool) -> tuple[str, bool]:
    url = raw_url.strip().split()[0] if raw_url.strip() else ""
    if not url or url.startswith(("http://", "https://", "mailto:")):
        return url, url.startswith(("http://", "https://"))
    if url.startswith("#"):
        return url, False
    if url in {"./demo/", "../demo/"} or url.startswith("./demo/#"):
        return ("../demo/" + url.split("./demo/", 1)[1]), False
    if url in {"./docs/", "../docs/"}:
        return "./", False
    base_part, sep, frag = url.partition("#")
    norm = posixpath.normpath(posixpath.join(posixpath.dirname(source_rel), base_part)) if base_part else ""
    if norm.startswith("./"):
        norm = norm[2:]
    if is_image:
        fname = posixpath.basename(norm)
        if fname.startswith("demo_thumb_"):
            return f"../demo/{fname}", False
        if "assets/" in norm or norm.startswith("docs/assets/"):
            return f"../assets/{fname}", False
        return f"{GITHUB_BLOB_BASE}{norm}", True
    fname = posixpath.basename(norm)
    if fname in _DOC_SLUG_MAP and norm in {fname, f"docs/{fname}"}:
        return (f"#{frag}" if frag else f"#doc-{_DOC_SLUG_MAP[fname]}"), False
    if norm in {"", "."} and sep:
        return f"#{frag}", False
    target = f"{GITHUB_BLOB_BASE}{norm.lstrip('/')}" + (f"#{frag}" if frag else "")
    return target, True


def _apply_emphasis(text: str) -> str:
    text = re.sub(r"\*\*([^\n*]+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"__([^\n_]+?)__", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^\n*]+?)\*(?!\*)", r"<em>\1</em>", text)
    text = re.sub(r"(?<![A-Za-z0-9_])_([^\n_]+?)_(?![A-Za-z0-9_])", r"<em>\1</em>", text)
    return re.sub(r"~~([^\n~]+?)~~", r"<del>\1</del>", text)


def _stash_code_pair(m: re.Match[str], slots: list[str]) -> str:
    raw = m.group(1) if m.group(1) is not None else (m.group(2) or "")
    slots.append(f"<code>{html.escape(raw, quote=False)}</code>")
    return f"\x00CODE{len(slots) - 1}\x00"


def _render_inline(text: str, source_rel: str) -> str:
    code_slots: list[str] = []
    link_slots: list[str] = []
    work = html.escape(re.sub(r"``([^`]+)``|`([^`\n]+)`", lambda m: _stash_code_pair(m, code_slots), text), quote=False)

    def _stash_img(m: re.Match[str]) -> str:
        raw_alt = html.unescape(re.sub(r"\x00CODE\d+\x00", "", m.group(1)))
        src, _ = _rewrite_doc_url(html.unescape(m.group(2)), source_rel, is_image=True)
        link_slots.append(f'<img src="{html.escape(src, quote=True)}" alt="{html.escape(raw_alt, quote=True)}" loading="lazy" decoding="async" />')
        return f"\x00LINK{len(link_slots) - 1}\x00"

    def _stash_link(m: re.Match[str]) -> str:
        href, is_ext = _rewrite_doc_url(html.unescape(m.group(2)), source_rel, is_image=False)
        rel_attr = ' rel="noopener noreferrer"' if is_ext else ""
        link_slots.append(f'<a href="{html.escape(href, quote=True)}"{rel_attr}>{_apply_emphasis(m.group(1))}</a>')
        return f"\x00LINK{len(link_slots) - 1}\x00"

    work = re.sub(r"!\[([^\]]*)\]\(([^)]+)\)", _stash_img, work)
    work = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", _stash_link, work)
    work = re.sub(r"  \n", "<br />\n", _apply_emphasis(work))
    while re.search(r"\x00LINK\d+\x00", work):
        work = re.sub(r"\x00LINK(\d+)\x00", lambda m: link_slots[int(m.group(1))], work)
    return re.sub(r"\x00CODE(\d+)\x00", lambda m: code_slots[int(m.group(1))], work)


def _split_pipe_row(line: str) -> list[str]:
    s = line.strip().removeprefix("|").removesuffix("|")
    return [cell.replace(r"\|", "|").strip() for cell in re.split(r"(?<!\\)\|", s)]


def _is_table_sep(line: str) -> bool:
    cells = _split_pipe_row(line)
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", c.strip()) for c in cells)


def _parse_fenced_code(lines: list[str], idx: int, base_indent: int = 0) -> tuple[str, int]:
    m = _FENCE_RE.match(lines[idx][base_indent:] if len(lines[idx]) >= base_indent else lines[idx])
    lang = m.group(1) if m else ""
    i, buf = idx + 1, []
    while i < len(lines):
        raw = lines[i]
        stripped = raw[base_indent:] if raw.startswith(" " * base_indent) else raw.lstrip()
        if stripped.strip() == "```":
            i += 1
            break
        buf.append(raw[base_indent:] if raw.startswith(" " * base_indent) else raw)
        i += 1
    cls = f' class="language-{html.escape(lang, quote=True)}"' if lang else ""
    return f"<pre><code{cls}>{html.escape(chr(10).join(buf), quote=False)}</code></pre>", i


def _parse_svg_block(lines: list[str], idx: int) -> tuple[str, int]:
    buf, i = [], idx
    while i < len(lines):
        ln = lines[i]
        if "</svg>" in ln:
            buf.append(ln.split("</svg>", 1)[0] + "</svg>")
            i += 1
            break
        buf.append(ln)
        i += 1
    svg_raw = re.sub(r"<(?:script|foreignObject|animate|set|iframe)\b[\s\S]*?</(?:script|foreignObject|animate|set|iframe)>", "", "\n".join(buf), flags=re.I)
    svg_raw = re.sub(r"\s+on[a-z]+\s*=\s*(?:\"[^\"]*\"|'[^']*'|[^\s>]+)", "", svg_raw, flags=re.I)
    svg_raw = re.sub(r"(?:javascript|vbscript):", "", svg_raw, flags=re.I)
    aria = re.search(r'aria-label="([^"]+)"', svg_raw)
    cap = f"<figcaption>{html.escape(html.unescape(aria.group(1)), quote=False)}</figcaption>" if aria else ""
    return f'<figure class="doc-diagram-frame">{svg_raw}{cap}</figure>', i


def _render_tool_grid(rows: list[list[str]], src: str) -> str:
    """Transform the 28 MCP Tools table into filterable `.doc-tool-card` grid markup."""
    cards: list[str] = []
    for row in rows:
        padded = row + [""] * max(0, 5 - len(row))
        tool_name = padded[0].strip().strip("`")
        doorway, category, access, desc_md = (c.strip() for c in padded[1:5])
        cards.append(
            f'<article class="doc-tool-card" data-tool-group="{html.escape(category, quote=True)}" '
            f'data-tool-doorway="{html.escape(doorway, quote=True)}" '
            f'data-tool-access="{html.escape(access, quote=True)}" '
            f'data-tool-name="{html.escape(tool_name, quote=True)}">'
            f'<h3><code>{html.escape(tool_name, quote=False)}</code></h3>'
            f'<div class="doc-tool-badges">'
            f'<span class="doc-tool-badge" data-badge="doorway">{html.escape(doorway, quote=False)}</span>'
            f'<span class="doc-tool-badge" data-badge="access">{html.escape(access, quote=False)}</span>'
            f'<span class="doc-tool-badge" data-badge="category">{html.escape(category, quote=False)}</span>'
            f'</div>'
            f'<p class="doc-tool-desc">{_render_inline(desc_md, src)}</p></article>'
        )
    return (
        '<div id="docsToolFilterBar" class="doc-tool-filter-bar"></div>\n'
        '<div id="docsToolFilterStatus" class="doc-tool-filter-status" role="status" aria-live="polite"></div>\n'
        f'<div id="docsToolGrid" class="doc-tool-grid">{"".join(cards)}</div>'
    )


def _parse_table(lines: list[str], idx: int, src: str, *, transform_tool_table: bool = False) -> tuple[str, int]:
    headers = _split_pipe_row(lines[idx])
    i, rows = idx + 2, []
    while i < len(lines) and "|" in lines[i] and lines[i].strip():
        rows.append(_split_pipe_row(lines[i]))
        i += 1
    if transform_tool_table and [h.strip().lower() for h in headers] == ["tool", "doorway", "category", "access", "description"]:
        return _render_tool_grid(rows, src), i
    ths = "".join(f"<th>{_render_inline(h, src)}</th>" for h in headers)
    body = []
    for row in rows:
        padded = row + [""] * max(0, len(headers) - len(row))
        body.append("<tr>" + "".join(f"<td>{_render_inline(c, src)}</td>" for c in padded[: len(headers)]) + "</tr>")
    return (
        '<div class="doc-table-wrap" tabindex="0" role="region" aria-label="Reference table">'
        f"<table><thead><tr>{ths}</tr></thead><tbody>{''.join(body)}</tbody></table></div>"
    ), i


def _parse_blockquote(lines: list[str], idx: int, src: str) -> tuple[str, int]:
    q_lines, i = [], idx
    while i < len(lines) and lines[i].lstrip().startswith(">"):
        q_lines.append(re.sub(r"^\s*>\s?", "", lines[i]))
        i += 1
    tone_attr, parts = "", []
    if q_lines and (cm := _CALLOUT_RE.match(q_lines[0].strip())):
        tone, label = _CALLOUT_TONES[cm.group(1).upper()]
        tone_attr = f' class="docs-callout" data-tone="{tone}"'
        parts.append(f'<p class="docs-callout-title"><strong>{label}</strong></p>')
        q_lines[0] = cm.group(2).strip()
    for p in (p.strip() for p in "\n".join(q_lines).split("\n\n") if p.strip()):
        parts.append(f"<p>{_render_inline(p, src)}</p>")
    return f"<blockquote{tone_attr}>{''.join(parts)}</blockquote>", i


def _parse_list(lines: list[str], idx: int, src: str) -> tuple[str, int]:
    first_ul = _UL_RE.match(lines[idx])
    ordered = first_ul is None
    base_indent = len((first_ul or _OL_RE.match(lines[idx])).group(1))
    items: list[str] = []
    has_task, i = False, idx
    while i < len(lines):
        line = lines[i]
        if not line.strip():
            if i + 1 < len(lines) and (_UL_RE.match(lines[i + 1]) or _OL_RE.match(lines[i + 1])):
                i += 1
                continue
            break
        m = (_OL_RE if ordered else _UL_RE).match(line)
        if not m or len(m.group(1)) != base_indent:
            break
        item_lines, sub_blocks, i = [m.group(2)], [], i + 1
        while i < len(lines) and lines[i].strip():
            nxt = lines[i]
            nm_ul, nm_ol = _UL_RE.match(nxt), _OL_RE.match(nxt)
            if (nm_ul and len(nm_ul.group(1)) > base_indent) or (nm_ol and len(nm_ol.group(1)) > base_indent):
                sub_html, i = _parse_list(lines, i, src)
                sub_blocks.append(sub_html)
                continue
            ind = len(nxt) - len(nxt.lstrip(" "))
            if ind >= base_indent + 2 and _FENCE_RE.match(nxt.lstrip()):
                code_html, i = _parse_fenced_code(lines, i, ind)
                sub_blocks.append(code_html)
                continue
            if ind >= base_indent + 2 and not nm_ul and not nm_ol:
                (sub_blocks.append(f"<p>{_render_inline(nxt.strip(), src)}</p>") if sub_blocks else item_lines.append(nxt.strip()))
                i += 1
                continue
            break
        tm = _TASK_RE.match(item_lines[0]) if not ordered else None
        if tm:
            has_task = True
            chk = " checked" if tm.group(1).lower() == "x" else ""
            txt = _render_inline(" ".join([tm.group(2)] + item_lines[1:]), src)
            items.append(f'<li class="task-list-item"><input type="checkbox" disabled{chk} /><span>{txt}</span>{"".join(sub_blocks)}</li>')
        else:
            items.append(f'<li>{_render_inline(" ".join(item_lines), src)}{"".join(sub_blocks)}</li>')
    tag = "ol" if ordered else "ul"
    return f'<{tag}{" class=\"contains-task-list\"" if has_task else ""}>{"".join(items)}</{tag}>', i


def _is_block_start(lines: list[str], i: int) -> bool:
    s = lines[i].strip()
    if not s or _FENCE_RE.match(s) or _HEADING_RE.match(lines[i]) or _UL_RE.match(lines[i]) or _OL_RE.match(lines[i]):
        return True
    if s.startswith((">", "<svg", "<details", "</details>", "---", "***")):
        return True
    return i + 1 < len(lines) and "|" in lines[i] and _is_table_sep(lines[i + 1])


def markdown_to_html(
    md_text: str, *, source_rel: str, used_ids: set[str], skip_top_h1: bool = True, heading_shift: int = 0, transform_tool_table: bool = False,
) -> str:
    """Compile GitHub-flavored Markdown + inline SVG blocks into Quiet UI docs HTML."""
    lines = re.sub(r"<!--[\s\S]*?-->", "", md_text.replace("\r\n", "\n")).splitlines()
    out: list[str] = []
    i, skipped_h1 = 0, False
    while i < len(lines):
        raw, s = lines[i], lines[i].strip()
        if not s:
            i += 1
        elif _FENCE_RE.match(s):
            blk, i = _parse_fenced_code(lines, i, len(raw) - len(raw.lstrip(" ")))
            out.append(blk)
        elif s.startswith("<svg"):
            blk, i = _parse_svg_block(lines, i)
            out.append(blk)
        elif s in {"<details>", "</details>"}:
            out.append(s)
            i += 1
        elif s.startswith("<summary>") and s.endswith("</summary>"):
            out.append(f"<summary>{_render_inline(s[9:-10], source_rel)}</summary>")
            i += 1
        elif re.fullmatch(r"[-*_]{3,}", s):
            out.append("<hr />")
            i += 1
        elif (hm := _HEADING_RE.match(raw)):
            lvl = len(hm.group(1))
            if skip_top_h1 and lvl == 1 and not skipped_h1:
                skipped_h1, i = True, i + 1
                continue
            shifted = max(2, min(4, lvl + heading_shift))
            out.append(f'<h{shifted} id="{_slugify(hm.group(2), used_ids)}">{_render_inline(hm.group(2), source_rel)}</h{shifted}>')
            i += 1
        elif i + 1 < len(lines) and "|" in raw and _is_table_sep(lines[i + 1]):
            blk, i = _parse_table(lines, i, source_rel, transform_tool_table=transform_tool_table)
            out.append(blk)
        elif raw.lstrip().startswith(">"):
            blk, i = _parse_blockquote(lines, i, source_rel)
            out.append(blk)
        elif _UL_RE.match(raw) or _OL_RE.match(raw):
            blk, i = _parse_list(lines, i, source_rel)
            out.append(blk)
        else:
            p_lines = [s]
            i += 1
            while i < len(lines) and not _is_block_start(lines, i):
                p_lines.append(lines[i].strip())
                i += 1
            inline_html = _render_inline(chr(10).join(p_lines), source_rel)
            if re.fullmatch(r"(?:\s*<a\b[^>]*><img\b[^>]*></a>(?:\s|<br\s*/?>)*)+", inline_html):
                out.append(f'<div class="docs-badge-strip">{re.sub(r"<br\s*/?>", "", inline_html).strip()}</div>')
            else:
                out.append(f"<p>{inline_html}</p>")
    return "\n".join(out)


def _html_to_plain_text(html_str: str) -> str:
    no_svg = re.sub(r"<svg[\s\S]*?</svg>", " ", html_str)
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", no_svg))).strip()


def _extract_subsections(body_html: str) -> list[dict[str, str]]:
    return [
        {"id": m.group(1), "title": html.unescape(re.sub(r"<[^>]+>", "", m.group(2))).strip()}
        for m in re.finditer(r'<h2\s+id="([^"]+)">([\s\S]*?)</h2>', body_html)
    ]


def _compile_chapter(
    repo_root: Path, spec: tuple[str, int, str, str, str, str, str | tuple[str, ...], list[str], str], used_ids: set[str],
) -> dict[str, Any]:
    cid, num, group, short_title, title, kicker, source, keywords, summary = spec
    if isinstance(source, tuple):
        parts = [markdown_to_html((repo_root / source[0]).read_text(encoding="utf-8"), source_rel=source[0], used_ids=used_ids, skip_top_h1=True)]
        parts.extend(
            markdown_to_html((repo_root / rel).read_text(encoding="utf-8"), source_rel=rel, used_ids=used_ids, skip_top_h1=False, heading_shift=1)
            for rel in source[1:]
        )
        body_html, source_val = "\n<hr />\n".join(parts), list(source)
    else:
        body_html = markdown_to_html(
            (repo_root / source).read_text(encoding="utf-8"),
            source_rel=source, used_ids=used_ids, skip_top_h1=True, transform_tool_table=(cid == "doc-reference"),
        )
        source_val = source
    return {
        "id": cid, "slug": cid.removeprefix("doc-"), "num": num, "group": group,
        "shortTitle": short_title, "title": title, "kicker": kicker, "source": source_val,
        "summary": summary, "keywords": keywords, "subsections": _extract_subsections(body_html),
        "searchText": _html_to_plain_text(body_html), "html": body_html,
    }


def build_docs_data(repo_root: Path, version: str) -> dict[str, Any]:
    """Compile the Four-Layer 10-Chapter documentation payload into `AGY_DOCS_DATA`."""
    used_ids: set[str] = {
        "doc-overview", "doc-concepts", "doc-quickstart", "doc-everyday-workflows", "doc-studio-tour",
        "doc-architecture", "doc-deployment", "doc-reference", "doc-changelog", "doc-roadmap",
        "docsToolFilterBar", "docsToolFilterStatus", "docsToolGrid",
        "oawTopbar", "btnContextSwitcher", "oawContextPopover", "btnViewSwitcher", "oawViewMenu",
        "btnGlobalSearch", "oawSearchDialog", "btnPillarSwitcher", "oawPillarPopover", "btnUserMenu",
        "oawUserPopover", "mainContent", "docsMobileSubbar", "docsCurrentChapterTitle",
        "docsSectionCrumb", "docsCurrentSectionTitle", "docsTocNav", "docsTocList", "docsArticleHost",
        "docsTocDialog", "docsTocDialogTitle", "docsTocModalNav", "docsTocModalList", "docsTocToggle",
        "docsSearchInput", "docsSearchClearBtn", "docsSearchStatus", "docsEmptyState", "docsEmptyQuery",
        "docsResetSearchBtn", "docsHeroMeta", "docsPager",
    }
    chapters = [_compile_chapter(repo_root, spec, used_ids) for spec in _CHAPTER_SPECS]
    return {
        "version": version,
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%d"),
        "groups": list(GROUPS),
        "aliases": dict(_ALIASES),
        "chapters": chapters,
    }


def build_site_pages(repo_root: Path, out_dir: Path, version: str) -> dict[str, Any]:
    """Emit Overview (`./`), Docs shell (`./docs/`), shared site assets, and `docs_data.js`."""
    site_dir, assets_out, docs_out = repo_root / "web" / "site", out_dir / "assets", out_dir / "docs"
    assets_out.mkdir(parents=True, exist_ok=True)
    docs_out.mkdir(parents=True, exist_ok=True)

    ver_pat = re.compile(r"((?:v9_layers|quiet-ui-tokens|oaw_topbar|oaw_search|site_shell|docs|docs_data|docs_app)\.(?:css|js))\?v=[^\"'\s>]+")
    (out_dir / "index.html").write_text(ver_pat.sub(rf"\1?v={version}", (site_dir / "index.html").read_text(encoding="utf-8")), encoding="utf-8")
    (docs_out / "index.html").write_text(ver_pat.sub(rf"\1?v={version}", (site_dir / "docs.html").read_text(encoding="utf-8")), encoding="utf-8")
    for asset_name in ("oaw_topbar.css", "oaw_search.css", "oaw_search.js", "site_shell.css", "site_shell.js", "docs.css", "docs_app.js"):
        shutil.copy2(site_dir / asset_name, assets_out / asset_name)

    data = build_docs_data(repo_root, version)
    for ch in data["chapters"]:
        for svg in re.findall(r"<svg\b[\s\S]*?</svg>", ch["html"]):
            if re.search(r"#[0-9a-fA-F]{3,8}\b", svg):
                raise ValueError(f"Disallowed #hex color inside SVG in {ch['id']}")
    json_payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    docs_js = f"/* AGY-Nexus Public Docs Data v{version} */\nwindow.AGY_DOCS_DATA = {json_payload};\n"
    (docs_out / "docs_data.js").write_text(docs_js, encoding="utf-8")
    tool_cards = sum(ch["html"].count('class="doc-tool-card"') for ch in data["chapters"])
    return {"chapters": len(data["chapters"]), "tool_cards": tool_cards, "docs_data_bytes": len(docs_js.encode("utf-8"))}
