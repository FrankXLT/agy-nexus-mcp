#!/usr/bin/env python3
"""agy_nexus.ast_slicer — Exact Byte-Offset Slicing & AST Hash Verification.

Provides O(1) byte-range symbol slicing, position-invariant Python AST hashes,
comment/whitespace-normalized block hashes for non-Python languages, symbol
selector parsing, and single-file staleness verification using stdlib only.
"""
from __future__ import annotations

import ast
import difflib
import hashlib
from pathlib import Path
import re
from typing import Any

_LINE_SPAN_RE = re.compile(r"^L\d+(?:-L?\d+)?$")
_TRAILING_LINE_SPAN_RE = re.compile(r"#L\d+(?:-L?\d+)?$")
_WS_RE = re.compile(r"\s+")
_SELECTOR_PREFIXES = ("polyglot:symbol:", "praxis:symbol:", "symbol:")

_C_RULE = (("//",), (("/*", "*/"),), True)
_HASH_RULE = (("#",), (), True)
_HTML_RULE = ((), (("<!--", "-->"),), False)
_LANG_COMMENT_RULES: dict[str, tuple[tuple[str, ...], tuple[tuple[str, str], ...], bool]] = {
    "css": ((), (("/*", "*/"),), True),
    "powershell": (("#",), (("<#", "#>"),), True),
    "sql": (("--",), (("/*", "*/"),), True),
    "vue": (("//",), (("<!--", "-->"), ("/*", "*/")), True),
    **{k: _C_RULE for k in ("scss", "javascript", "typescript", "jsonc", "go", "rust", "c", "cpp")},
    **{k: _HASH_RULE for k in ("python", "shell", "bash", "zsh", "yaml", "toml")},
    **{k: _HTML_RULE for k in ("html", "htm", "markdown")},
}
_DEFAULT_COMMENT_RULES = (("//", "#"), (("/*", "*/"), ("<!--", "-->")), True)


def compute_line_byte_offsets(raw_bytes: bytes) -> list[int]:
    """Return 0-indexed cumulative byte offsets for 1-indexed lines."""
    offsets = [0]
    pos = 0
    for chunk in raw_bytes.splitlines(keepends=True):
        pos += len(chunk)
        offsets.append(pos)
    return offsets


def _hash_ast_node(node: ast.AST) -> str:
    return hashlib.sha256(ast.dump(node, include_attributes=False).encode("utf-8")).hexdigest()[:16]


def compute_python_ast_hashes(source: str) -> dict[tuple[str, int], str]:
    """Walk Python classes/methods/functions and compute position-invariant AST hashes."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return {}
    hashes: dict[tuple[str, int], str] = {}
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            hashes[(node.name, node.lineno)] = _hash_ast_node(node)
            for member in node.body:
                if isinstance(member, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    hashes[(f"{node.name}.{member.name}", member.lineno)] = _hash_ast_node(member)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            hashes[(node.name, node.lineno)] = _hash_ast_node(node)
    return hashes


def _strip_comments(
    text: str,
    *,
    line_prefixes: tuple[str, ...],
    block_pairs: tuple[tuple[str, str], ...],
    string_aware: bool,
    shell_hash_boundary: bool = False,
) -> str:
    """Strip line and block comments cleanly without corrupting string literals."""
    out: list[str] = []
    i, n, in_quote = 0, len(text), ""
    while i < n:
        ch = text[i]
        if in_quote:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                i += 1
                out.append(text[i])
            elif ch == in_quote:
                in_quote = ""
            i += 1
            continue
        if string_aware and ch in ('"', "'", "`"):
            in_quote = ch
            out.append(ch)
            i += 1
            continue
        matched = False
        for b_open, b_close in block_pairs:
            if text.startswith(b_open, i):
                end = text.find(b_close, i + len(b_open))
                out.append(" ")
                i = n if end == -1 else end + len(b_close)
                matched = True
                break
        if matched:
            continue
        for l_pfx in line_prefixes:
            if text.startswith(l_pfx, i):
                if shell_hash_boundary and l_pfx == "#" and i > 0 and not text[i - 1].isspace() and text[i - 1] not in ";|&(":
                    continue
                end = text.find("\n", i + len(l_pfx))
                out.append(" ")
                i = n if end == -1 else end + 1
                matched = True
                break
        if not matched:
            out.append(ch)
            i += 1
    return "".join(out)


def compute_normalized_block_hash(snippet_bytes: bytes, lang: str = "") -> str:
    """Strip comments, collapse whitespace, and return a 16-char sha256 digest."""
    norm_lang = (lang or "").strip().lower()
    line_pfxs, block_pairs, string_aware = _LANG_COMMENT_RULES.get(norm_lang, _DEFAULT_COMMENT_RULES)
    stripped = _strip_comments(
        snippet_bytes.decode("utf-8", errors="replace"),
        line_prefixes=line_pfxs,
        block_pairs=block_pairs,
        string_aware=string_aware,
        shell_hash_boundary=norm_lang in ("shell", "bash", "zsh"),
    )
    normalized = _WS_RE.sub(" ", stripped).strip()
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:16]


def enrich_symbols_with_byte_hashes(
    symbols: list[dict[str, Any]],
    raw_bytes: bytes,
    lang: str = "",
    source_text: str | None = None,
) -> list[dict[str, Any]]:
    """Attach start_byte, end_byte, and body_ast_hash to every symbol dict in-place."""
    offsets = compute_line_byte_offsets(raw_bytes)
    max_line = max(0, len(offsets) - 1)
    norm_lang = (lang or "").strip().lower()
    py_hashes: dict[tuple[str, int], str] = {}
    if norm_lang == "python":
        text = source_text if source_text is not None else raw_bytes.decode("utf-8", errors="replace")
        py_hashes = compute_python_ast_hashes(text)

    for sym in symbols:
        orig_st = int(sym.get("start_line") or 1)
        if max_line == 0:
            sb, eb = 0, 0
        else:
            st = max(1, min(orig_st, max_line))
            en = max(st, min(int(sym.get("end_line") or st), max_line))
            sb, eb = offsets[st - 1], offsets[en]
        sym["start_byte"] = sb
        sym["end_byte"] = eb
        name = str(sym.get("name") or "")
        sym["body_ast_hash"] = py_hashes.get((name, orig_st)) or compute_normalized_block_hash(
            raw_bytes[sb:eb], lang=norm_lang
        )
    return symbols


def parse_symbol_selector(file_subpath: str, explicit_symbol: str = "") -> tuple[str, str]:
    """Parse symbol:<path>#<sym>, <path>#<sym>, or <path>::<sym> while preserving #Lstart-Lend."""
    cleaned = (file_subpath or "").strip()
    exp = (explicit_symbol or "").strip()
    had_prefix = False
    low = cleaned.lower()
    for pfx in _SELECTOR_PREFIXES:
        if low.startswith(pfx):
            cleaned = cleaned[len(pfx) :].strip()
            had_prefix = True
            break

    if had_prefix and cleaned.startswith("#"):
        frag = cleaned[1:].strip()
        if frag and not _LINE_SPAN_RE.match(frag):
            return "", exp or frag

    if exp:
        cleaned = _TRAILING_LINE_SPAN_RE.sub("", cleaned).strip()

    if "#" in cleaned:
        path_part, frag = cleaned.split("#", 1)
        if frag and not _LINE_SPAN_RE.match(frag) and path_part:
            return path_part.strip(), exp or frag.strip()
        return cleaned, exp

    if "::" in cleaned:
        path_part, sym_part = cleaned.split("::", 1)
        if path_part and sym_part:
            return path_part.strip(), exp or sym_part.strip()

    if (
        had_prefix
        and cleaned
        and "/" not in cleaned
        and "\\" not in cleaned
        and "." not in cleaned
        and "#" not in cleaned
        and ":" not in cleaned
    ):
        return "", exp or cleaned

    return cleaned, exp


def match_symbol_entry(symbols: list[dict[str, Any]], symbol_name: str) -> dict[str, Any] | None:
    """Match exact name, unambiguous .method suffix, or unambiguous case-insensitive name."""
    target = (symbol_name or "").strip()
    if not target or not symbols:
        return None
    exact = [s for s in symbols if str(s.get("name") or "") == target]
    if exact:
        return exact[0]
    suffix_matches = [s for s in symbols if str(s.get("name") or "").endswith(f".{target}")]
    if suffix_matches:
        return suffix_matches[0] if len(suffix_matches) == 1 else None
    low = target.lower()
    ci_exact = [s for s in symbols if str(s.get("name") or "").lower() == low]
    if len(ci_exact) == 1:
        return ci_exact[0]
    ci_suffix = [s for s in symbols if str(s.get("name") or "").lower().endswith(f".{low}")]
    return ci_suffix[0] if len(ci_suffix) == 1 else None


def suggest_symbol_names(symbols: list[dict[str, Any]], symbol_name: str, limit: int = 8) -> list[str]:
    """Suggest candidate symbol names ordered by suffix/substring and fuzzy similarity."""
    if not symbols or limit <= 0:
        return []
    names = list(dict.fromkeys(str(s.get("name") or "") for s in symbols if s.get("name")))
    target = (symbol_name or "").strip().lower()
    if not target:
        return names[:limit]

    suggestions: list[str] = []
    seen: set[str] = set()
    for nm in names:
        low = nm.lower()
        if low.endswith(f".{target}") or target in low:
            suggestions.append(nm)
            seen.add(nm)
            if len(suggestions) >= limit:
                return suggestions
    for nm in difflib.get_close_matches(symbol_name.strip(), names, n=limit, cutoff=0.4):
        if nm not in seen:
            suggestions.append(nm)
            seen.add(nm)
            if len(suggestions) >= limit:
                return suggestions
    return suggestions[:limit] if suggestions else names[:limit]


def _truncate_utf8_safe(text: str, max_chars: int) -> tuple[str, bool]:
    """Clip content to stay under max_chars and comfortably under 2 KB UTF-8."""
    max_bytes = 1950 if max_chars >= 1850 else max_chars * 4
    if len(text) <= max_chars and len(text.encode("utf-8")) <= max_bytes:
        return text, False
    marker = "\n... [clipped]"
    limit = max(0, max_chars - len(marker))
    clipped_text = text[:limit].rstrip()
    while clipped_text and len((clipped_text + marker).encode("utf-8")) > max_bytes:
        clipped_text = clipped_text[:-1]
    return (clipped_text + marker) if limit > 0 else marker.lstrip(), True


def slice_symbol_from_file(
    file_path: Path,
    symbol_entry: dict[str, Any],
    *,
    rel_path: str = "",
    max_chars: int = 1850,
) -> dict[str, Any]:
    """O(1) seek and read of a symbol's exact byte span from disk."""
    sb = max(0, int(symbol_entry.get("start_byte") or 0))
    eb = max(sb, int(symbol_entry.get("end_byte") or sb))
    st = int(symbol_entry.get("start_line") or 1)
    en = max(st, int(symbol_entry.get("end_line") or st))
    name = str(symbol_entry.get("name") or "")
    label = rel_path or file_path.name
    try:
        with file_path.open("rb") as handle:
            handle.seek(sb)
            raw_slice = handle.read(eb - sb) if eb > sb else b""
    except OSError as exc:
        return {"ok": False, "mode": "polyglot_symbol", "file": label, "path": str(file_path), "symbol": name, "error": str(exc)}

    slice_text, clipped = _truncate_utf8_safe(raw_slice.decode("utf-8", errors="replace"), max_chars)
    return {
        "ok": True,
        "mode": "polyglot_symbol",
        "file": label,
        "path": str(file_path),
        "symbol": name,
        "kind": str(symbol_entry.get("kind") or ""),
        "start_line": st,
        "end_line": en,
        "start_byte": sb,
        "end_byte": eb,
        "lines": en - st + 1,
        "signature": str(symbol_entry.get("signature") or ""),
        "body_ast_hash": str(symbol_entry.get("body_ast_hash") or ""),
        "clipped": clipped,
        "content": slice_text,
    }


def verify_symbol_reference(
    ws_root: Path,
    file_subpath: str,
    symbol_name: str,
    expected_hash: str = "",
) -> dict[str, Any]:
    """Verify a symbol reference's live body_ast_hash on disk for a single file."""
    clean_path, clean_sym = parse_symbol_selector(file_subpath, symbol_name)
    exp = (expected_hash or "").strip().lower()

    def _res(status: str, stale: bool, curr: str = "", st: int = 0, en: int = 0) -> dict[str, Any]:
        return {"status": status, "stale": stale, "current_hash": curr, "expected_hash": exp, "start_line": st, "end_line": en}

    if not ws_root or not clean_path or not clean_sym or Path(clean_path).is_absolute():
        return _res("UNVERIFIED", False)

    try:
        root = Path(ws_root).resolve()
    except OSError:
        return _res("UNVERIFIED", False)

    from agy_nexus.config import get_umbrella_roots
    from agy_nexus.hygiene import is_sensitive_filename

    if root == Path("/").resolve() or root == Path.home().resolve() or root in get_umbrella_roots():
        return _res("UNVERIFIED", False)

    try:
        candidate = (root / clean_path).resolve()
    except OSError:
        return _res("UNVERIFIED", False)
    if not candidate.is_relative_to(root) or candidate == root or not candidate.is_file():
        return _res("UNVERIFIED", False)
    if is_sensitive_filename(candidate.name) or any(is_sensitive_filename(pt) for pt in candidate.relative_to(root).parts):
        return _res("UNVERIFIED", False)

    from agy_nexus.polyglot_outline import build_polyglot_outline

    outline = build_polyglot_outline(candidate, ws_root=None, include_callers=False)
    entry = match_symbol_entry(outline.get("symbol_items") or [], clean_sym)
    if entry is None:
        return _res("SYMBOL_MISSING", True)

    curr = str(entry.get("body_ast_hash") or "").lower()
    st, en = int(entry.get("start_line") or 0), int(entry.get("end_line") or 0)
    if not exp:
        return _res("UNVERIFIED", False, curr, st, en)
    is_valid = bool(curr) and (curr == exp or (8 <= len(exp) < len(curr) and curr.startswith(exp)))
    return _res("VALID" if is_valid else "STALE SYMBOL", not is_valid, curr, st, en)
