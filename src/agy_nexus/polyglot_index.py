#!/usr/bin/env python3
"""agy_nexus.polyglot_index — Incremental SHA-256 Workspace Semantic Index & Symbol Search.

Maintains a fast per-workspace JSON hash index in AGY_DATA_DIR/sidecar_data/polyglot_index/
using (mtime_ns, size) fast-stat checks + SHA-256 content hashes so unchanged files require
zero re-parsing while modified/added/deleted files update incrementally in milliseconds.
"""
from __future__ import annotations

import hashlib, inspect, json, os
from pathlib import Path
import re, threading, time
from typing import Any

from agy_nexus.config import (
    AGY_CONFIG_DIR, AGY_DATA_DIR, AGY_GITLAB_DIR, AGY_PROJECTS_DIR, AGY_WORKSPACE_DIR,
    SESSION_STATE, get_antigravity_config_repo, get_umbrella_roots, get_workspace_pillar_roots,
)
from agy_nexus.ast_slicer import (
    enrich_symbols_with_byte_hashes, match_symbol_entry, parse_symbol_selector,
    slice_symbol_from_file, suggest_symbol_names,
)
from agy_nexus.handoff_queue_store import _strip_ws_uri
from agy_nexus.hygiene import is_sensitive_filename, resolve_source_repo_root
from agy_nexus.polyglot_outline import EXT_LANG, build_polyglot_outline

INDEX_SCHEMA_VERSION = 2
MAX_INDEX_FILE_BYTES = 524_288
MAX_INDEXED_FILES = 2_500
MEM_DEBOUNCE_SECONDS = 4.0

SKIP_DIRS: frozenset[str] = frozenset({
    ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "env", "__pycache__",
    ".pytest_cache", ".mypy_cache", ".ruff_cache", "dist", "build", "out", ".next",
    ".nuxt", "coverage", ".tox", "backups", "scratch", "archive", ".cache", "vendor",
    ".idea", ".vscode", ".system_generated", "sidecar_data",
})

_INDEX_LOCK = threading.Lock()
_MEM_INDEX_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}


def get_polyglot_index_dir() -> Path:
    idx_dir = AGY_DATA_DIR / "sidecar_data" / "polyglot_index"
    idx_dir.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(idx_dir, 0o700)
    except OSError:
        pass
    return idx_dir


def _allowed_workspace_roots() -> list[Path]:
    pkg_repo = resolve_source_repo_root(__file__)
    roots = [
        AGY_WORKSPACE_DIR.resolve(), *get_workspace_pillar_roots(),
        (AGY_DATA_DIR / "worktrees").resolve(), AGY_CONFIG_DIR.resolve(),
        *([pkg_repo] if pkg_repo is not None else []),
    ]
    blocked = {Path.home().resolve(), Path("/").resolve()}
    return list(dict.fromkeys(r for r in roots if r not in blocked))


def _is_safe_workspace(cand: Path) -> bool:
    try:
        res = cand.resolve()
    except Exception:
        return False
    if not res.is_dir() or res in get_umbrella_roots():
        return False
    return any(res == r or res.is_relative_to(r) for r in _allowed_workspace_roots())


def resolve_polyglot_workspace(workspace: str = "", *, strict_explicit: bool = False) -> Path:
    """Resolve an explicit path, repo short-name, or active session workspace safely."""
    raw = _strip_ws_uri(workspace)
    candidates: list[Path] = []
    if raw:
        p = Path(raw).expanduser()
        if p.is_absolute():
            candidates.append(p)
        else:
            slug = raw.strip("/")
            candidates.extend(pillar / slug for pillar in get_workspace_pillar_roots())
            wt_root = AGY_DATA_DIR / "worktrees"
            candidates.append(wt_root / slug)
            if wt_root.is_dir() and "/" not in slug and (wt_root / slug).is_dir():
                subs = [d for d in sorted((wt_root / slug).iterdir()) if d.is_dir()]
                if subs:
                    candidates.append(subs[-1])
    if strict_explicit and (workspace or "").strip():
        for cand in candidates:
            if _is_safe_workspace(cand):
                return cand.resolve()
        raise PermissionError(f"Workspace outside allowed boundaries: {workspace}")
    if sel_ws := str(SESSION_STATE.get("selected_workspace") or "").strip():
        candidates.append(Path(sel_ws))
    src_repo = resolve_source_repo_root(__file__)
    if src_repo is not None:
        candidates.append(src_repo)
    candidates.extend([AGY_PROJECTS_DIR / "agy-nexus-mcp", AGY_GITLAB_DIR / "agy-nexus-mcp", get_antigravity_config_repo(), AGY_CONFIG_DIR])
    for cand in candidates:
        if _is_safe_workspace(cand):
            return cand.resolve()
    return src_repo if src_repo is not None else AGY_CONFIG_DIR


def _index_file_for_workspace(ws_root: Path) -> Path:
    slug = re.sub(r"[^a-zA-Z0-9_.-]+", "_", ws_root.name)[:48] or "workspace"
    h8 = hashlib.sha256(str(ws_root.resolve()).encode("utf-8")).hexdigest()[:8]
    return get_polyglot_index_dir() / f"{slug}__{h8}.json"


def _iter_source_files(ws_root: Path) -> list[tuple[str, Path, os.stat_result]]:
    found: list[tuple[str, Path, os.stat_result]] = []
    for dirpath, dirnames, filenames in os.walk(str(ws_root), topdown=True, followlinks=False):
        dirnames[:] = sorted(d for d in dirnames if d not in SKIP_DIRS and not (d.startswith(".") and d not in (".github", ".agents")))
        for fname in sorted(filenames):
            ext = os.path.splitext(fname)[1].lower()
            if is_sensitive_filename(fname) or ext not in EXT_LANG or fname.endswith((".min.js", ".min.css", ".lock")):
                continue
            fpath = Path(dirpath) / fname
            try:
                if fpath.is_symlink():
                    continue
                st = fpath.stat()
            except OSError:
                continue
            if 0 < st.st_size <= MAX_INDEX_FILE_BYTES:
                found.append((str(fpath.relative_to(ws_root)).replace("\\", "/"), fpath, st))
                if len(found) >= MAX_INDEXED_FILES:
                    return found
    return found


def refresh_polyglot_index(ws_root: Path, force: bool = False, rebuild_all: bool = False) -> dict[str, Any]:
    """Incrementally update the SHA-256 Polyglot index for ws_root and return index + stats."""
    ws_res = ws_root.resolve()
    ws_key, now = str(ws_res), time.time()
    idx_path = _index_file_for_workspace(ws_res)

    def _pack(doc: dict[str, Any], reidx: int, reuse: int, pruned: int, ms: float, mem: bool) -> dict[str, Any]:
        return {
            "index": doc,
            "stats": {
                "workspace": ws_key, "index_file": str(idx_path),
                "total_files": len(doc.get("files", {})), "reindexed": reidx,
                "reused": reuse, "pruned": pruned, "elapsed_ms": ms, "from_memory": mem,
            },
        }

    if not force and not rebuild_all:
        cached = _MEM_INDEX_CACHE.get(ws_key)
        if cached and (now - cached[0]) < MEM_DEBOUNCE_SECONDS and cached[1].get("schema_version") == INDEX_SCHEMA_VERSION:
            n_files = len(cached[1].get("files", {}))
            return _pack(cached[1], 0, n_files, 0, 0, True)

    t0 = time.perf_counter()
    prev_files: dict[str, dict[str, Any]] = {}
    if not rebuild_all and idx_path.is_file():
        try:
            loaded = json.loads(idx_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and loaded.get("schema_version") == INDEX_SCHEMA_VERSION:
                prev_files = loaded.get("files") or {}
        except Exception:
            prev_files = {}

    new_files: dict[str, dict[str, Any]] = {}
    reindexed = reused = 0
    supports_raw_bytes = "raw_bytes" in inspect.signature(build_polyglot_outline).parameters
    for rel, fpath, st in _iter_source_files(ws_res):
        prev = prev_files.get(rel)
        if not rebuild_all and isinstance(prev, dict) and prev.get("mtime_ns") == st.st_mtime_ns and prev.get("size") == st.st_size:
            new_files[rel] = prev
            reused += 1
            continue
        try:
            raw_bytes = fpath.read_bytes()
        except OSError:
            continue
        sha = hashlib.sha256(raw_bytes).hexdigest()
        if not rebuild_all and isinstance(prev, dict) and prev.get("sha256") == sha:
            new_files[rel] = {**prev, "mtime_ns": st.st_mtime_ns, "size": st.st_size}
            reused += 1
            continue
        text = raw_bytes.decode("utf-8", errors="replace")
        if supports_raw_bytes:
            ol = build_polyglot_outline(fpath, full_text=text, ws_root=ws_res, max_chars=4800, include_callers=False, raw_bytes=raw_bytes)
        else:
            ol = build_polyglot_outline(fpath, full_text=text, ws_root=ws_res, max_chars=4800, include_callers=False)
            enrich_symbols_with_byte_hashes(ol.get("symbol_items") or [], raw_bytes, lang=ol["language"], source_text=text)
        new_files[rel] = {
            "sha256": sha, "mtime_ns": st.st_mtime_ns, "size": st.st_size,
            "lang": ol["language"], "lines": ol["total_lines"], "summary": ol.get("summary", ""),
            "symbol_count": ol["symbol_count"], "long_functions": ol.get("long_functions", []),
            "syntax_error": ol.get("syntax_error"), "symbols": ol.get("symbol_items", []),
        }
        reindexed += 1

    pruned = max(0, len(set(prev_files) - set(new_files)))
    index_doc: dict[str, Any] = {
        "schema_version": INDEX_SCHEMA_VERSION, "workspace": ws_key, "workspace_name": ws_res.name,
        "updated_at": now, "file_count": len(new_files),
        "total_symbols": sum(int(v.get("symbol_count", 0)) for v in new_files.values()),
        "files": new_files,
    }
    if reindexed > 0 or pruned > 0 or not idx_path.is_file():
        _write_index_atomic(idx_path, index_doc)
    _MEM_INDEX_CACHE[ws_key] = (time.time(), index_doc)
    return _pack(index_doc, reindexed, reused, pruned, round((time.perf_counter() - t0) * 1000, 1), False)


def _write_index_atomic(idx_path: Path, index_doc: dict[str, Any]) -> None:
    """Persist serialized Praxis index atomically under mode 0600."""
    with _INDEX_LOCK:
        tmp_path = idx_path.with_suffix(f".json.{os.getpid()}.{threading.get_ident()}.tmp")
        try:
            fd = os.open(str(tmp_path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(index_doc, separators=(",", ":")))
            os.replace(tmp_path, idx_path)
        except OSError:
            tmp_path.unlink(missing_ok=True)


def _build_directory_summary(matched_keys: list[str], files_map: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """Group matched repository files by top directory for compact map overview."""
    buckets: dict[str, dict[str, Any]] = {}
    for rel in matched_keys:
        parts = Path(rel).parent.parts
        dkey = "/".join(parts[:2]) if parts else "."
        info = files_map[rel]
        b = buckets.setdefault(dkey, {"dir": dkey, "files": 0, "lines": 0, "symbols": 0})
        b["files"] += 1
        b["lines"] += int(info.get("lines") or 0)
        b["symbols"] += int(info.get("symbol_count") or 0)
    return sorted(buckets.values(), key=lambda x: (-x["files"], -x["symbols"], x["dir"]))[:30]


def _json_utf8_len(payload: dict[str, Any]) -> int:
    return len(json.dumps(payload, separators=(",", ": "), ensure_ascii=False).encode("utf-8"))


def polyglot_repo_map(workspace: str = "", path_prefix: str = "", limit: int = 120, force_refresh: bool = False, max_bytes: int = 17500, strict_explicit: bool = False) -> dict[str, Any]:
    """Return a byte-bounded semantic repository map backed by the incremental SHA-256 index."""
    ws_root = resolve_polyglot_workspace(workspace, strict_explicit=strict_explicit)
    ref = refresh_polyglot_index(ws_root, force=force_refresh)
    files_map: dict[str, dict[str, Any]] = ref["index"].get("files", {})
    pfx = path_prefix.strip().lstrip("./")
    matched_keys = [k for k in sorted(files_map) if not pfx or k.startswith(pfx)]
    cap = max(1, min(int(limit or 120), 300))
    eff_max_bytes = max(1500, min(int(max_bytes or 17500), 200_000))
    dir_summary = _build_directory_summary(matched_keys, files_map)
    ordered_keys = (
        sorted(matched_keys, key=lambda k: (-int(files_map[k].get("symbol_count") or 0), -int(files_map[k].get("lines") or 0), k))
        if (not pfx and len(matched_keys) > 40) else matched_keys
    )
    drilldown = "Pass path_prefix='<dir>/' to polyglot_map or call polyglot_outline(file_subpath=...) for full symbol spans."
    header_line = f"# Polyglot Map: {ws_root.name} ({len(matched_keys)} files matched)"

    def _assemble(ent_list: list[dict[str, Any]], md_body: list[str], trunc: bool) -> dict[str, Any]:
        md_all = [header_line, *md_body]
        if trunc:
            md_all.append(f"... [truncated at {len(ent_list)}/{len(matched_keys)} files for <={eff_max_bytes}B budget; pass path_prefix='<dir>/']")
        res_obj: dict[str, Any] = {
            "ok": True, "workspace": str(ws_root), "path_prefix": pfx,
            "matched_files": len(matched_keys), "shown_files": len(ent_list), "truncated": trunc,
            "directory_summary": dir_summary, "index_stats": ref["stats"],
            "files": ent_list, "formatted_map": "\n".join(md_all),
        }
        if trunc:
            res_obj["drilldown_hint"] = drilldown
        return res_obj

    entries: list[dict[str, Any]] = []
    md_chunks: list[list[str]] = []
    byte_trimmed = False
    est_bytes = _json_utf8_len(_assemble([], [], True))
    for rel in ordered_keys[:cap]:
        info = files_map[rel]
        syms = info.get("symbols") or []
        top_syms = [f"L{s['start_line']}-L{s['end_line']} {s['name']}" for s in syms[:6] if isinstance(s, dict) and s.get("name")]
        entry = {"path": rel, "lang": info.get("lang", ""), "lines": info.get("lines", 0), "symbol_count": info.get("symbol_count", 0), "summary": info.get("summary", ""), "top_symbols": top_syms}
        summ = f" — {info['summary']}" if info.get("summary") else ""
        lines_for_file = [f"- `{rel}` ({info.get('lang')}, {info.get('lines')}L, {info.get('symbol_count')} syms){summ}"]
        if top_syms:
            lines_for_file.append(f"  [{', '.join(top_syms)}]")
        delta = len(json.dumps(entry, separators=(",", ": "), ensure_ascii=False).encode("utf-8")) + sum(len(l.encode("utf-8")) + 2 for l in lines_for_file) + 4
        if est_bytes + delta > eff_max_bytes - 180:
            cand_bytes = _json_utf8_len(_assemble([*entries, entry], [ln for ch in md_chunks for ln in ch] + lines_for_file, True))
            if cand_bytes > eff_max_bytes:
                byte_trimmed = True
                break
            est_bytes = cand_bytes
        else:
            est_bytes += delta
        entries.append(entry)
        md_chunks.append(lines_for_file)

    is_trunc = byte_trimmed or (len(entries) < len(matched_keys))
    out = _assemble(entries, [ln for ch in md_chunks for ln in ch], is_trunc)
    while _json_utf8_len(out) > eff_max_bytes and entries:
        entries.pop()
        md_chunks.pop()
        out = _assemble(entries, [ln for ch in md_chunks for ln in ch], True)
    while _json_utf8_len(out) > eff_max_bytes and len(dir_summary) > 1:
        dir_summary.pop()
        out = _assemble(entries, [ln for ch in md_chunks for ln in ch], True)
    return out


def polyglot_symbol_search(query: str, workspace: str = "", kind: str = "", limit: int = 25, force_refresh: bool = False, strict_explicit: bool = False) -> dict[str, Any]:
    """Search symbols, signatures, and 1-liner semantic docstrings across the workspace index."""
    ws_root = resolve_polyglot_workspace(workspace, strict_explicit=strict_explicit)
    ref = refresh_polyglot_index(ws_root, force=force_refresh)
    q_raw = (query or "").strip()
    q_low = q_raw.lower()
    tokens = [t for t in re.findall(r"[a-z0-9_]{2,}", q_low)][:8]
    kind_low = (kind or "").strip().lower()
    cap = max(1, min(int(limit or 25), 100))

    scored: list[tuple[int, dict[str, Any]]] = []
    for rel, info in ref["index"].get("files", {}).items():
        rel_low = rel.lower()
        file_sum_low = str(info.get("summary") or "").lower()
        for sym in info.get("symbols") or []:
            s_kind = str(sym.get("kind") or "").lower()
            if kind_low and kind_low not in s_kind:
                continue
            name = str(sym.get("name") or "")
            name_low = name.lower()
            sig_low = str(sym.get("signature") or "").lower()
            sum_low = str(sym.get("summary") or "").lower()
            hay = f"{name_low} {sig_low} {sum_low} {rel_low} {file_sum_low}"

            score = 0
            if q_raw and name == q_raw:
                score = 100
            elif q_low and (name_low == q_low or name_low.endswith(f".{q_low}")):
                score = 95
            elif q_low and name_low.startswith(q_low):
                score = 82
            elif q_low and q_low in name_low:
                score = 70
            elif q_low and q_low in hay:
                score = 55
            elif tokens:
                hits = sum(1 for t in tokens if t in hay)
                if hits == len(tokens):
                    score = 50
                elif hits >= max(1, len(tokens) - 1) and len(tokens) >= 2:
                    score = 35
            if score > 0:
                st, en = int(sym.get("start_line", 1)), int(sym.get("end_line", 1))
                match_entry: dict[str, Any] = {
                    "score": score, "file": rel, "lang": info.get("lang", ""), "name": name,
                    "kind": sym.get("kind", ""), "start_line": st, "end_line": en,
                    "lines": sym.get("lines", en - st + 1), "signature": sym.get("signature", ""),
                    "summary": sym.get("summary", ""), "slice_hint": f"{rel}:{st}-{en}",
                }
                if name:
                    match_entry["symbol_uri"] = f"symbol:{rel}#{name}"
                for k in ("start_byte", "end_byte", "body_ast_hash"):
                    if sym.get(k) is not None:
                        match_entry[k] = sym[k]
                scored.append((score, match_entry))

    scored.sort(key=lambda pair: (-pair[0], pair[1]["file"], pair[1]["start_line"]))
    return {"ok": True, "query": q_raw, "workspace": str(ws_root), "total_matches": len(scored), "matches": [item for _, item in scored[:cap]], "index_stats": ref["stats"]}


def _resolve_target_file(ws_root: Path, cleaned: str) -> tuple[Path | None, dict[str, Any] | None]:
    """Resolve a workspace-relative or allowed-root file path safely."""
    s = (cleaned or "").strip()
    if not s or s.replace("\\", "/").startswith("//") or s.lower().startswith("file:") or any(ord(ch) < 32 or ord(ch) == 127 for ch in s):
        return None, {"ok": False, "error_code": "ACCESS_DENIED", "error": "Access denied: invalid or UNC file path.", "workspace": str(ws_root)}
    raw_p = Path(s).expanduser()
    cand = raw_p.resolve() if raw_p.is_absolute() else (ws_root / raw_p).resolve()
    if not raw_p.is_absolute() and not cand.is_relative_to(ws_root):
        return None, {"ok": False, "error_code": "ACCESS_DENIED", "error": "Access denied: relative path escapes workspace boundary.", "workspace": str(ws_root)}
    if not any(cand == r or cand.is_relative_to(r) for r in _allowed_workspace_roots()):
        return None, {"ok": False, "error_code": "ACCESS_DENIED", "error": f"Access denied: path outside allowed workspaces: {cleaned}", "workspace": str(ws_root)}
    if is_sensitive_filename(cand.name):
        return None, {"ok": False, "error_code": "ACCESS_DENIED", "error": "Access denied: sensitive configuration or credential file.", "workspace": str(ws_root)}
    if not cand.is_file():
        return None, {"ok": False, "error_code": "FILE_NOT_FOUND", "error": f"File not found inside allowed workspaces: {cleaned}", "workspace": str(ws_root)}
    return cand, None


def _fresh_file_symbols(ws_root: Path, cand: Path, rel: str) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
    """Return fresh symbol_items for cand, forcing an index refresh if stat changed during debounce."""
    if not cand.is_relative_to(ws_root):
        return build_polyglot_outline(cand, ws_root=ws_root, include_callers=False).get("symbol_items", []), None
    try:
        st = cand.stat()
    except OSError as exc:
        return [], {"ok": False, "error": str(exc), "workspace": str(ws_root), "file": rel}
    info = refresh_polyglot_index(ws_root)["index"].get("files", {}).get(rel)
    if not isinstance(info, dict) or info.get("mtime_ns") != st.st_mtime_ns or info.get("size") != st.st_size or any("start_byte" not in s or "body_ast_hash" not in s for s in (info.get("symbols") or []) if isinstance(s, dict)):
        info = refresh_polyglot_index(ws_root, force=True)["index"].get("files", {}).get(rel)
    if isinstance(info, dict):
        return info.get("symbols", []), None
    return build_polyglot_outline(cand, ws_root=ws_root, include_callers=False).get("symbol_items", []), None


def _symbol_not_found(ws_root: Path, rel: str, sym: str, symbols: list[dict[str, Any]]) -> dict[str, Any]:
    msg = f"Symbol '{sym}' not found in {rel}." if sym else f"Symbol name required for {rel}."
    return {"ok": False, "error_code": "SYMBOL_NOT_FOUND", "error": msg, "workspace": str(ws_root), "file": rel, "symbol": sym, "available_symbols": suggest_symbol_names(symbols, sym)}


def _clean_selector_uri(raw: str) -> str:
    """Strip outline: prefix first, then normalize via _strip_ws_uri (rejecting UNC, control bytes, and file:\\)."""
    s = re.sub(r"^(?:outline:)+", "", (raw or "").strip()).strip()
    cleaned = _strip_ws_uri(s)
    return "" if cleaned.lower().startswith("file:") else cleaned


def polyglot_symbol(file_or_symbol: str, symbol: str = "", workspace: str = "", strict_explicit: bool = False) -> dict[str, Any]:
    """O(1) byte-seek slice of a single symbol by file+symbol selector or workspace symbol search."""
    ws_root = resolve_polyglot_workspace(workspace, strict_explicit=strict_explicit).resolve()
    raw_clean = _clean_selector_uri(file_or_symbol)
    if (file_or_symbol or "").strip() and not raw_clean:
        return {"ok": False, "error_code": "ACCESS_DENIED", "error": "Access denied: invalid or UNC file path.", "workspace": str(ws_root)}
    clean_arg, sym_name = parse_symbol_selector(raw_clean, symbol)
    if not clean_arg and not sym_name:
        return {"ok": False, "error": "file_or_symbol or symbol is required.", "workspace": str(ws_root)}

    cand: Path | None = None
    if clean_arg:
        cand, err = _resolve_target_file(ws_root, clean_arg)
        if err is not None:
            looks_like_path = bool(sym_name) or "/" in clean_arg or "\\" in clean_arg or Path(clean_arg).expanduser().is_absolute() or Path(clean_arg).suffix.lower() in EXT_LANG
            if err.get("error_code") == "ACCESS_DENIED" or looks_like_path:
                return err

    if cand is not None:
        rel = str(cand.relative_to(ws_root)).replace("\\", "/") if cand.is_relative_to(ws_root) else str(cand)
        symbols, stat_err = _fresh_file_symbols(ws_root, cand, rel)
        if stat_err is not None:
            return stat_err
        entry = match_symbol_entry(symbols, sym_name) if sym_name else None
        if entry is None:
            return _symbol_not_found(ws_root, rel, sym_name, symbols)
        sliced = slice_symbol_from_file(cand, entry, rel_path=rel)
        if sliced.get("ok"):
            sliced["workspace"] = str(ws_root)
            sliced["symbol_uri"] = f"symbol:{rel}#{sliced['symbol']}"
        return sliced

    bare_sym = sym_name or clean_arg
    search_res = polyglot_symbol_search(bare_sym, workspace=str(ws_root), limit=5, strict_explicit=strict_explicit)
    matches = search_res.get("matches") or []
    if not matches:
        return {"ok": False, "error_code": "SYMBOL_NOT_FOUND", "error": f"No symbol matching '{bare_sym}' found in workspace.", "workspace": str(ws_root), "file": "", "symbol": bare_sym, "available_symbols": []}
    top = matches[0]
    top_rel = str(top["file"])
    top_cand, top_err = _resolve_target_file(ws_root, top_rel)
    if top_err is not None or top_cand is None:
        return top_err or {"ok": False, "error_code": "FILE_NOT_FOUND", "error": f"File not found: {top_rel}", "workspace": str(ws_root)}
    rel_key = str(top_cand.relative_to(ws_root)).replace("\\", "/") if top_cand.is_relative_to(ws_root) else top_rel
    symbols, stat_err = _fresh_file_symbols(ws_root, top_cand, rel_key)
    if stat_err is not None:
        return stat_err
    target_sym = str(top.get("name") or bare_sym)
    fresh_entry = match_symbol_entry(symbols, target_sym) or match_symbol_entry(symbols, bare_sym)
    if fresh_entry is None:
        return _symbol_not_found(ws_root, top_rel, target_sym, symbols)
    sliced = slice_symbol_from_file(top_cand, fresh_entry, rel_path=top_rel)
    if sliced.get("ok"):
        sliced["workspace"] = str(ws_root)
        sliced["symbol_uri"] = f"symbol:{top_rel}#{sliced['symbol']}"
        if len(matches) > 1:
            sliced["total_matches"] = search_res.get("total_matches", len(matches))
            sliced["ambiguous_candidates"] = [{"file": m["file"], "name": m["name"], "kind": m.get("kind", ""), "start_line": m["start_line"], "end_line": m["end_line"], "score": m.get("score", 0), "symbol_uri": m.get("symbol_uri", f"symbol:{m['file']}#{m['name']}")} for m in matches[1:5]]
    return sliced


def polyglot_file_outline(file_subpath: str, workspace: str = "", include_callers: bool = False, symbol: str = "", strict_explicit: bool = False) -> dict[str, Any]:
    """Return a rich Polyglot semantic outline (with Lstart-Lend spans & 1-liners) or O(1) symbol slice."""
    raw_clean = _clean_selector_uri(file_subpath)
    if (file_subpath or "").strip() and not raw_clean:
        return {"ok": False, "error_code": "ACCESS_DENIED", "error": "Access denied: invalid or UNC file path."}
    clean_path, sym_name = parse_symbol_selector(raw_clean, symbol)
    if sym_name:
        return polyglot_symbol(clean_path, sym_name, workspace=workspace, strict_explicit=strict_explicit)
    if not clean_path:
        return {"ok": False, "error": "file_subpath is required."}
    ws_root = resolve_polyglot_workspace(workspace, strict_explicit=strict_explicit).resolve()
    cand, err = _resolve_target_file(ws_root, clean_path)
    if err is not None:
        return err
    assert cand is not None
    ol = build_polyglot_outline(cand, ws_root=ws_root, max_chars=6000, include_callers=include_callers)
    rel = str(cand.relative_to(ws_root)).replace("\\", "/") if cand.is_relative_to(ws_root) else str(cand)
    return {"ok": True, "workspace": str(ws_root), "path": rel, "abs_path": str(cand), **ol}
