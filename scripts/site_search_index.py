"""
scripts/site_search_index.py — Static Search Index Builder for Antigravity Nexus.

Builds `search-index.json` indexing:
  - Overview sections and cards parsed from `web/site/index.html`
  - Live Demo views & capabilities (`Analytics`, `Workspace`, `Session Gallery`, `Heatmap`, `Hierarchy`)
  - All compiled Docs chapters (`./docs/#doc-*`) and subsections from `docs_data["chapters"]`
"""
from __future__ import annotations

import html
import json
import re
from datetime import UTC, datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

CANONICAL_BASE = "https://projects.oaworkbench.org/agy-nexus-mcp/"
_STOPWORDS = frozenset({
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "how",
    "in", "into", "is", "it", "of", "on", "or", "that", "the", "this", "to",
    "with", "your", "you", "all", "can", "per", "via", "vs",
})


def _clean_text(raw: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(raw or "")).strip()


def _truncate(text: str, limit: int = 180) -> str:
    clean = _clean_text(text)
    if len(clean) <= limit:
        return clean
    cut = clean[: limit - 3].rsplit(" ", 1)[0].rstrip(" ,;:-")
    return (cut or clean[: limit - 3]) + "..."


def _strip_html(raw_html: str) -> str:
    return _clean_text(re.sub(r"<[^>]+>", " ", re.sub(r"<svg[\s\S]*?</svg>", " ", raw_html)))


_URL_COORD_RE = re.compile(
    r"(?:https?://|ghcr\.io/|io\.github\.|raw\.githubusercontent\.com/|github\.com/)[^\s)\],;\"']+"
)


def _tokenize(*parts: str, extra: list[str] | None = None, limit: int = 14) -> list[str]:
    seen: set[str] = set()
    tokens: list[str] = []
    for raw in list(extra or []) + list(parts):
        cleaned = _URL_COORD_RE.sub(" ", str(raw or ""))
        for tok in re.findall(r"[A-Za-z0-9][A-Za-z0-9._+-]{1,}", cleaned):
            low = tok.lower().strip("._+-")
            if len(low) < 2 or low in _STOPWORDS or low in seen:
                continue
            seen.add(low)
            tokens.append(low)
            if len(tokens) >= limit:
                return tokens
    return tokens


def _make_item(
    item_id: str,
    title: str,
    summary: str,
    section: str,
    path: str,
    keywords: list[str],
    *,
    layer: str = "",
    kicker: str = "",
    plain_text: str = "",
) -> dict[str, Any]:
    rel_path = path if path.startswith("./") else f"./{path.lstrip('/')}"
    item: dict[str, Any] = {
        "id": item_id,
        "title": _clean_text(title),
        "summary": _truncate(summary, 180),
        "section": section,
        "scope": "projects",
        "pillar": "Projects",
        "project": "Antigravity Nexus",
        "path": rel_path,
        "url": CANONICAL_BASE + rel_path[2:],
        "keywords": keywords,
    }
    if layer:
        item["layer"] = _clean_text(layer)
    if kicker:
        item["kicker"] = _clean_text(kicker)
    if kicker or layer:
        item["category"] = _clean_text(kicker or layer)
    if plain_text:
        item["plainText"] = _clean_text(plain_text)
    return item


class _OverviewHtmlParser(HTMLParser):
    """Extract headings (h1-h3), their section/element IDs, and paired paragraph summaries inside <main>."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.in_main = False
        self.skip_depth = 0
        self.el_stack: list[tuple[str, str, bool, bool]] = []
        self.active_heading: dict[str, Any] | None = None
        self.active_p: list[str] | None = None
        self.active_term: list[str] | None = None
        self.pending_term = ""
        self.entries: list[dict[str, str]] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "main":
            self.in_main = True
            return
        if not self.in_main:
            return
        if tag in {"svg", "script", "style", "pre"}:
            self.skip_depth += 1
            return
        if self.skip_depth:
            return
        attr_map = {k: (v or "") for k, v in attrs}
        el_id, classes = attr_map.get("id", "").strip(), set(attr_map.get("class", "").split())
        is_sec = tag == "section"
        is_card = tag == "article" or bool(classes & {"payoff-card", "bridge-card", "how-step-item"})
        self.el_stack.append((tag, el_id, is_sec, is_card))
        if is_sec:
            self.pending_term = ""
        if tag == "span" and "bridge-term" in classes:
            self.active_term = []
        if tag in {"h1", "h2", "h3"}:
            sec_id = next((eid for _t, eid, sec, _c in reversed(self.el_stack) if sec and eid), "")
            card_id = next((eid for _t, eid, _s, crd in reversed(self.el_stack) if crd and eid), "")
            self.active_heading = {
                "tag": tag, "id": el_id, "section_id": sec_id,
                "card_id": card_id, "term": self.pending_term, "buf": [],
            }
            self.pending_term = ""
        elif tag == "p" and self.entries and not self.entries[-1]["summary"]:
            self.active_p = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "main":
            self.in_main = False
            self.el_stack.clear()
            return
        if not self.in_main:
            return
        if tag in {"svg", "script", "style", "pre"}:
            self.skip_depth = max(0, self.skip_depth - 1)
            return
        if self.skip_depth:
            return
        if tag == "span" and self.active_term is not None:
            self.pending_term = _clean_text("".join(self.active_term))
            self.active_term = None
        elif tag in {"h1", "h2", "h3"} and self.active_heading is not None:
            title = _clean_text("".join(self.active_heading["buf"]))
            if title:
                self.entries.append({
                    "tag": self.active_heading["tag"], "id": self.active_heading["id"],
                    "section_id": self.active_heading["section_id"], "card_id": self.active_heading["card_id"],
                    "term": self.active_heading["term"], "title": title, "summary": "",
                })
            self.active_heading = None
        elif tag == "p" and self.active_p is not None:
            if self.entries and not self.entries[-1]["summary"]:
                self.entries[-1]["summary"] = _clean_text("".join(self.active_p))
            self.active_p = None
        for idx in range(len(self.el_stack) - 1, -1, -1):
            if self.el_stack[idx][0] == tag:
                del self.el_stack[idx:]
                break

    def handle_data(self, data: str) -> None:
        if not self.in_main or self.skip_depth:
            return
        if self.active_heading is not None:
            self.active_heading["buf"].append(data)
        elif self.active_p is not None:
            self.active_p.append(data)
        elif self.active_term is not None:
            self.active_term.append(data)


def _index_overview(repo_root: Path) -> list[dict[str, Any]]:
    index_path = repo_root / "web" / "site" / "index.html"
    if not index_path.is_file():
        return []
    parser = _OverviewHtmlParser()
    parser.feed(index_path.read_text(encoding="utf-8"))
    items: list[dict[str, Any]] = []
    used_ids: set[str] = set()
    for idx, entry in enumerate(parser.entries):
        tag, el_id = entry["tag"], entry["id"]
        anchor = "" if tag == "h1" else (
            (entry["section_id"] or el_id) if tag == "h2" else (el_id or entry["card_id"] or entry["section_id"])
        )
        anchor = "" if anchor == "heroTitle" else anchor
        path = f"./#{anchor}" if anchor else "./"
        slug = re.sub(r"[^a-z0-9]+", "-", (el_id or entry["title"]).lower()).strip("-") or f"section-{idx}"
        item_id = f"overview-{slug}" if f"overview-{slug}" not in used_ids else f"overview-{slug}-{idx}"
        used_ids.add(item_id)
        summary = entry["summary"] or entry["title"]
        kw = _tokenize(entry["title"], entry["term"], summary, extra=["overview", anchor])
        items.append(_make_item(item_id, entry["title"], summary, "Overview", path, kw))
    return items


def _index_demo_views() -> list[dict[str, Any]]:
    specs = [
        ("demo-analytics", "Analytics Studio & Quota Gauges", "Interactive 8-model telemetry KPIs, Gemini 20x and Partner 1x quota % left gauges, reset countdowns, and step analytics.", "./demo/", ["demo", "analytics", "quota", "kpis", "models", "countdown", "pool", "telemetry"]),
        ("demo-heatmap", "Activity Heatmap & Hourly Whiskers", "Active-day hourly Min/Avg/Max range whiskers, trailing 24h markers, and daily step heatmap inside the Analytics view.", "./demo/", ["demo", "heatmap", "whiskers", "hourly", "activity", "steps", "24h", "analytics"]),
        ("demo-hierarchy", "Project & Subagent Hierarchy", "Model workload distribution, subagent pool routing breakdown, and project token/cost hierarchy tables.", "./demo/", ["demo", "hierarchy", "subagent", "routing", "workload", "projects", "models", "analytics"]),
        ("demo-workspace", "Workspace Session & Plan Explorer", "Two-pane workspace explorer with bundled depersonalized project trees, implementation plans, and markdown artifacts.", "./demo/#workspace", ["demo", "workspace", "sessions", "artifacts", "markdown", "plans", "explorer", "tree"]),
        ("demo-session-gallery", "Session Screenshot & Capture Gallery", "Inspect desktop, foldable, and mobile viewport captures and repository visual assets side by side in Workspace.", "./demo/#workspace", ["demo", "gallery", "screenshots", "captures", "visuals", "mobile", "desktop", "workspace"]),
    ]
    return [_make_item(iid, title, summary, "Demo", path, kw) for iid, title, summary, path, kw in specs]


def _extract_tool_tokens(raw_html: str, raw_text: str) -> list[str]:
    found: list[str] = []
    for pat in (r'data-tool(?:-name)?="([a-z][a-z0-9_]{3,})"', r"<code>([a-z][a-z0-9_]{3,})</code>", r"\b([a-z][a-z0-9]+_[a-z0-9_]{2,})\b"):
        for tok in re.findall(pat, raw_html if "data-tool" in pat or "<code>" in pat else raw_text):
            if tok not in found:
                found.append(tok)
    return found


def _index_docs(docs_data: dict[str, Any]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    heading_re = re.compile(r'<h([2-4])\b[^>]*\bid="([^"]+)"[^>]*>([\s\S]*?)</h\1>', re.IGNORECASE)
    seen_ids: set[str] = set()
    for ch in docs_data.get("chapters") or []:
        raw_slug = str(ch.get("slug") or "chapter").strip().removeprefix("doc-")
        ch_id = str(ch.get("id") or f"doc-{raw_slug}")
        ch_title = _clean_text(str(ch.get("title") or ch_id))
        ch_layer = _clean_text(str(ch.get("layer") or ch.get("group") or ""))
        ch_kicker = _clean_text(str(ch.get("kicker") or ch_layer or ""))
        ch_html = str(ch.get("html") or "")
        ch_plain_raw = _clean_text(str(ch.get("searchText") or ch.get("plainText") or _strip_html(ch_html)))
        is_ref = ch_id == "doc-reference" or raw_slug == "reference"
        is_changelog = ch_id == "doc-changelog" or raw_slug == "changelog"
        default_summary = f"{ch_title} — Release history through v{docs_data.get('version', '4.9.6')}." if is_changelog else (ch_plain_raw or ch_title)
        ch_summary = str(ch.get("summary") or default_summary)

        matches = list(heading_re.finditer(ch_html))
        sub_items: list[dict[str, Any]] = []
        ref_tool_snippets: list[str] = []
        ref_tool_tokens: list[str] = []
        for i, m in enumerate(matches):
            if is_changelog and m.group(1) != "2":
                continue
            sub_id, sub_title = m.group(2).strip(), _strip_html(m.group(3))
            if not sub_id or not sub_title or f"docs-{sub_id}" in seen_ids:
                continue
            seen_ids.add(f"docs-{sub_id}")
            body_end = matches[i + 1].start() if i + 1 < len(matches) else len(ch_html)
            sub_html = ch_html[m.end() : body_end]
            snippet = "" if is_changelog else _strip_html(sub_html)
            summary = f"{ch_title}: {snippet}" if snippet else f"{ch_title} — {sub_title}"
            sub_tools = _extract_tool_tokens(sub_html, snippet) if is_ref else []
            if is_ref and (sub_tools or "tool" in sub_id.lower()):
                ref_tool_snippets.append(snippet)
                for tok in sub_tools:
                    if tok not in ref_tool_tokens:
                        ref_tool_tokens.append(tok)
            kw = _tokenize(
                sub_title, ch_title, ch_kicker, ch_layer,
                snippet[:2400] if (is_ref and sub_tools) else snippet[:240],
                extra=sub_tools + ([] if is_changelog else list(ch.get("keywords") or [])[:4]) + ["docs"],
                limit=64 if (is_ref and sub_tools) else 14,
            )
            sub_plain = snippet[:20000] if (is_ref and sub_tools) else ""
            sub_items.append(_make_item(f"docs-{sub_id}", sub_title, summary, "Docs", f"./docs/#{sub_id}", kw, layer=ch_layer, kicker=ch_kicker, plain_text=sub_plain))

        if is_ref and not ref_tool_tokens:
            ref_tool_tokens = _extract_tool_tokens(ch_html, ch_plain_raw)
        ch_kw = _tokenize(
            ch_title, ch_kicker, ch_layer, ch_summary,
            extra=ref_tool_tokens + ([] if is_changelog else list(ch.get("keywords") or [])) + ["docs"],
            limit=64 if is_ref else 14,
        )
        ch_plain = " ".join(ref_tool_snippets) if (is_ref and ref_tool_snippets) else (ch_plain_raw[:20000] if is_ref else "")
        ch_item_id = f"docs-{ch_id}"
        if ch_item_id not in seen_ids:
            seen_ids.add(ch_item_id)
            items.append(_make_item(ch_item_id, ch_title, ch_summary, "Docs", f"./docs/#{ch_id}", ch_kw, layer=ch_layer, kicker=ch_kicker, plain_text=ch_plain))
        items.extend(sub_items)
    return items


def build_search_index(repo_root: Path, docs_data: dict[str, Any], version: str) -> dict[str, Any]:
    """Build the unified `search-index.json` payload for Overview, Demo, and Docs."""
    items = _index_overview(repo_root) + _index_demo_views() + _index_docs(docs_data)
    return {
        "version": "1",
        "project": "agy-nexus-mcp",
        "projectTitle": "Antigravity Nexus",
        "mcpPackage": version,
        "generatedAt": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "items": items,
    }


def write_search_index(repo_root: Path, out_dir: Path, docs_data: dict[str, Any], version: str) -> Path:
    """Write `out_dir / 'search-index.json'` and return its path."""
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / "search-index.json"
    out_path.write_text(json.dumps(build_search_index(repo_root, docs_data, version), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return out_path
