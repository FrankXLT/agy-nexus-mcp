#!/usr/bin/env python3
"""agy_nexus.praxis_review_bundle — Compact Diff & Polyglot Symbol Review Bundle for agy-praxis-mcp."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
import re
import subprocess
import tempfile
from typing import Any

import agy_nexus.config as cfg
from agy_nexus.config import _compact_json
from agy_nexus.handoff_queue_store import _strip_ws_uri
from agy_nexus.hygiene import (
    HARD_MAX_FILE_LINES, TARGET_FILE_LINES, compact_payload_to_wire_budget,
    is_sensitive_filename, resolve_source_repo_root, within_wire_budget,
)
import agy_nexus.polyglot_index as pidx
from agy_nexus.polyglot_outline import LONG_FUNCTION_LINES, build_polyglot_outline
from agy_nexus.uploads import validate_conv_id
from agy_nexus.workspace import _resolve_workspace_str

_WIRE_RAW_BYTES = 17_200
_WIRE_ESCAPED_BYTES = 18_000
_BASE_REF_RE = re.compile(r"^[A-Za-z0-9._/~^@{}-]+$")
_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
_DIFF_HDR_RE = re.compile(r'^diff --git (?:"?a/(.+?)"?|a/(\S+)) (?:"?b/(.+?)"?|b/(\S+))$')
_MAX_UNTRACKED_FILES = 25
_MAX_UNTRACKED_LINES = 120
_MAX_UNTRACKED_BYTES = 8_192
_MAX_GIT_STDOUT_BYTES = 2_000_000


def _allowed_praxis_roots() -> list[Path]:
    raw_roots: list[Path] = [
        cfg.AGY_WORKSPACE_DIR, *cfg.get_workspace_pillar_roots(),
        cfg.AGY_DATA_DIR / "worktrees", cfg.AGY_CONFIG_DIR, *pidx._allowed_workspace_roots(),
    ]
    if (src_repo := resolve_source_repo_root(__file__)) is not None:
        raw_roots.append(src_repo)
    blocked = {Path.home().resolve(), Path("/").resolve()}
    out: list[Path] = []
    seen: set[Path] = set()
    for cand in raw_roots:
        try:
            res = Path(cand).resolve()
        except OSError:
            continue
        if res not in blocked and res not in seen:
            seen.add(res)
            out.append(res)
    return out


def _is_safe_praxis_ws(cand: Path, allowed_roots: list[Path]) -> bool:
    try:
        res = cand.resolve()
    except OSError:
        return False
    if not res.is_dir() or res in cfg.get_umbrella_roots() or res in (Path.home().resolve(), Path("/").resolve()):
        return False
    return any(res == root or res.is_relative_to(root) for root in allowed_roots)


def _resolve_praxis_ws(workspace: str = "") -> Path:
    """Resolve an explicit workspace path/slug safely or fall back to the active Polyglot workspace."""
    raw = _strip_ws_uri(workspace)
    if not raw:
        ws = pidx.resolve_polyglot_workspace("")
        if not ws.is_dir():
            raise ValueError("Could not resolve a valid default workspace directory.")
        return ws.resolve()
    if ".." in [pt for pt in raw.replace("\\", "/").split("/") if pt]:
        raise ValueError(f"Path traversal rejected in workspace: {workspace}")

    allowed = _allowed_praxis_roots()
    candidates: list[Path] = []
    exp = Path(raw).expanduser()
    if exp.is_absolute():
        candidates.append(exp)
    else:
        slug = raw.strip("/")
        candidates.extend(pillar / slug for pillar in cfg.get_workspace_pillar_roots())
        wt_root = cfg.AGY_DATA_DIR / "worktrees"
        candidates.append(wt_root / slug)
        if "/" not in slug and (wt_root / slug).is_dir():
            subs = [d for d in sorted((wt_root / slug).iterdir()) if d.is_dir()]
            if subs:
                candidates.append(subs[-1])
        if (src_repo := resolve_source_repo_root(__file__)) is not None and src_repo.name == slug:
            candidates.append(src_repo)
        if resolved_str := _resolve_workspace_str(raw):
            candidates.append(Path(resolved_str))

    for cand in candidates:
        if _is_safe_praxis_ws(cand, allowed):
            return cand.resolve()
    raise ValueError(f"Workspace not found or outside allowed roots: {workspace}")


def _validate_base_ref(base_ref: str) -> str:
    """Validate git base_ref strictly to block option injection, whitespace, and '..' tricks."""
    clean = (base_ref or "").strip()
    if not clean:
        return ""
    if any(ch.isspace() for ch in clean) or "\x00" in clean:
        raise ValueError("base_ref must not contain whitespace or control characters.")
    if clean.startswith("-") or ".." in clean or "//" in clean:
        raise ValueError("base_ref rejected: leading '-', '..', and '//' are disallowed.")
    if clean.startswith("/") or clean.endswith("/") or len(clean) > 200 or not _BASE_REF_RE.fullmatch(clean):
        raise ValueError("base_ref rejected: disallowed characters or invalid ref boundaries.")
    return clean


def _run_git(ws_root: Path, args: list[str], timeout: float = 10.0) -> subprocess.CompletedProcess[str]:
    cmd = ["git", "-c", "safe.directory=*", "-c", "core.quotePath=false", "-C", str(ws_root), *args]
    return subprocess.run(cmd, capture_output=True, text=True, errors="replace", timeout=timeout, check=False)


def _collect_git_diff(ws_root: Path, clean_ref: str) -> tuple[str, str | None]:
    """Collect bounded unified git diff vs HEAD, base_ref...HEAD, or unborn index fallback."""
    has_head = _run_git(ws_root, ["rev-parse", "--verify", "HEAD"]).returncode == 0
    if clean_ref:
        if not has_head:
            return "", "Repository has no HEAD commit to diff against base_ref."
        if _run_git(ws_root, ["rev-parse", "--verify", f"{clean_ref}^{{commit}}"]).returncode != 0:
            return "", f"base_ref '{clean_ref}' did not resolve to a valid commit."
        proc = _run_git(ws_root, ["diff", "--no-ext-diff", "--unified=3", f"{clean_ref}...HEAD", "--"])
        if proc.returncode not in (0, 1):
            proc = _run_git(ws_root, ["diff", "--no-ext-diff", "--unified=3", f"{clean_ref}..HEAD", "--"])
        if proc.returncode not in (0, 1):
            return "", (proc.stderr or "git diff failed").strip()[:240]
        return proc.stdout[:_MAX_GIT_STDOUT_BYTES], None
    if has_head:
        return _run_git(ws_root, ["diff", "--no-ext-diff", "--unified=3", "HEAD", "--"]).stdout[:_MAX_GIT_STDOUT_BYTES], None
    staged = _run_git(ws_root, ["diff", "--no-ext-diff", "--unified=3", "--cached", "--"]).stdout
    unstaged = _run_git(ws_root, ["diff", "--no-ext-diff", "--unified=3", "--"]).stdout
    sep = "\n" if staged and unstaged and not staged.endswith("\n") else ""
    return (staged + sep + unstaged)[:_MAX_GIT_STDOUT_BYTES], None


def _build_untracked_diffs(ws_root: Path) -> tuple[list[str], list[str], int, int]:
    """Build bounded unified-diff previews for untracked files while skipping sensitive/binary files."""
    proc = _run_git(ws_root, ["ls-files", "--others", "--exclude-standard", "-z"])
    if proc.returncode != 0 or not proc.stdout:
        return [], [], 0, 0
    rel_paths = [p for p in proc.stdout.split("\x00") if p]
    blocks, warnings, included, sensitive_skipped = [], [], 0, 0
    ws_res = ws_root.resolve()
    for rel in rel_paths:
        if is_sensitive_filename(rel):
            sensitive_skipped += 1
            warnings.append(f"SENSITIVE_FILE_SKIPPED: {rel}")
            continue
        if included >= _MAX_UNTRACKED_FILES:
            warnings.append(f"UNTRACKED_PREVIEW_CAPPED: showed {_MAX_UNTRACKED_FILES} of {len(rel_paths)} untracked files")
            break
        fpath = ws_root / rel
        try:
            if not fpath.is_file() or fpath.is_symlink() or not fpath.resolve().is_relative_to(ws_res):
                continue
            raw_bytes = fpath.read_bytes()[:_MAX_UNTRACKED_BYTES]
        except OSError:
            continue
        if b"\x00" in raw_bytes[:4096]:
            blocks.append(f"diff --git a/{rel} b/{rel}\nnew file mode 100644\nBinary files /dev/null and b/{rel} differ\n")
        else:
            lines = raw_bytes.decode("utf-8", errors="replace").splitlines()[:_MAX_UNTRACKED_LINES]
            hdr = f"diff --git a/{rel} b/{rel}\nnew file mode 100644\n--- /dev/null\n+++ b/{rel}\n@@ -0,0 +1,{len(lines)} @@\n"
            blocks.append(hdr + "".join(f"+{ln}\n" for ln in lines))
        included += 1
    return blocks, warnings, included, sensitive_skipped


def _unquote_diff_path(raw: str) -> str:
    s = raw.strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        s = s[1:-1].replace('\\"', '"').replace("\\\\", "\\")
    return s


def _extract_diff_paths(lines: list[str]) -> tuple[str, str]:
    old_p, new_p = "", ""
    if lines and (m_hdr := _DIFF_HDR_RE.match(lines[0])):
        old_p = _unquote_diff_path(m_hdr.group(1) or m_hdr.group(2) or "")
        new_p = _unquote_diff_path(m_hdr.group(3) or m_hdr.group(4) or "")
    for ln in lines[1:12]:
        if ln.startswith("rename from "):
            old_p = _unquote_diff_path(ln[12:])
        elif ln.startswith("rename to "):
            new_p = _unquote_diff_path(ln[10:])
        elif ln.startswith("--- "):
            cand = _unquote_diff_path(ln[4:])
            if cand != "/dev/null":
                old_p = cand[2:] if cand.startswith("a/") else cand
        elif ln.startswith("+++ "):
            cand = _unquote_diff_path(ln[4:])
            if cand != "/dev/null":
                new_p = cand[2:] if cand.startswith("b/") else cand
    return old_p, new_p


def _parse_unified_diff(raw_diff: str, *, untracked_paths: set[str] | None = None) -> tuple[list[dict[str, Any]], list[str], list[str], int]:
    """Split unified diff into per-file sections, drop sensitive files, and parse hunk ranges."""
    if not raw_diff.strip():
        return [], [], [], 0
    parsed, kept_blocks, warnings, sensitive_skipped = [], [], [], 0
    u_set = untracked_paths or set()
    for sec in re.split(r"(?=^diff --git )", raw_diff, flags=re.MULTILINE):
        if not sec.strip():
            continue
        lines = sec.splitlines(keepends=True)
        old_p, new_p = _extract_diff_paths([ln.rstrip("\r\n") for ln in lines])
        rel_path = new_p or old_p
        if not rel_path:
            continue
        if is_sensitive_filename(old_p) or is_sensitive_filename(new_p):
            sensitive_skipped += 1
            warnings.append(f"SENSITIVE_FILE_SKIPPED: {rel_path}")
            continue
        status, is_binary, hunks, adds, dels = "modified", False, [], 0, 0
        for raw_ln in lines[1:]:
            ln = raw_ln.rstrip("\r\n")
            if ln.startswith("new file mode ") or ln == "--- /dev/null":
                status = "untracked" if rel_path in u_set else "added"
            elif ln.startswith("deleted file mode ") or ln == "+++ /dev/null":
                status = "deleted"
            elif ln.startswith("rename to ") and status == "modified":
                status = "renamed"
            elif ln.startswith("Binary files ") or ln == "GIT binary patch":
                is_binary = True
            elif m_hk := _HUNK_RE.match(ln):
                hunks.append({
                    "old_start": int(m_hk.group(1)),
                    "old_count": int(m_hk.group(2)) if m_hk.group(2) is not None else 1,
                    "new_start": int(m_hk.group(3)),
                    "new_count": int(m_hk.group(4)) if m_hk.group(4) is not None else 1,
                })
            elif ln.startswith("+") and not ln.startswith("+++ "):
                adds += 1
            elif ln.startswith("-") and not ln.startswith("--- "):
                dels += 1
        kept_blocks.append(sec if sec.endswith("\n") else sec + "\n")
        parsed.append({"path": rel_path, "status": status, "is_binary": is_binary, "additions": adds, "deletions": dels, "hunks": hunks})
    return parsed, kept_blocks, warnings, sensitive_skipped


def _resolve_patch_output_path(ws_root: Path, conversation_id: str) -> Path:
    """Resolve session brain scratch/review_diff.patch or safe temp fallback; never repo-root scratch/."""
    conv_clean = (conversation_id or "").strip()
    if conv_clean and validate_conv_id(conv_clean) and (cfg.AGY_BRAIN_DIR / conv_clean).is_dir():
        return cfg.AGY_BRAIN_DIR / conv_clean / "scratch" / "review_diff.patch"
    uid = getattr(os, "getuid", lambda: 0)()
    ws_hash = hashlib.sha256(str(ws_root.resolve()).encode("utf-8")).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / f"agy-praxis-bundles-{uid}" / ws_hash / "review_diff.patch"


def _atomic_write_patch_600(target_path: Path, text: str) -> tuple[int, int]:
    """Write patch atomically with 0600 permissions and return (byte_count, line_count)."""
    target_path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        os.chmod(target_path.parent, 0o700)
    except OSError:
        pass
    if target_path.is_symlink():
        target_path.unlink()
    tmp_name = ""
    try:
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=str(target_path.parent), prefix=".review_diff_", suffix=".tmp", delete=False,
        ) as tf:
            tmp_name = tf.name
            tf.write(text)
        os.chmod(tmp_name, 0o600)
        os.replace(tmp_name, target_path)
        tmp_name = ""
    finally:
        if tmp_name and os.path.exists(tmp_name):
            try:
                os.unlink(tmp_name)
            except OSError:
                pass
    return target_path.stat().st_size, len(text.splitlines())


def _map_hunks_to_symbols(
    hunks: list[dict[str, int]],
    symbol_items: list[dict[str, Any]],
    rel_path: str = "",
) -> list[dict[str, Any]]:
    matched: list[dict[str, Any]] = []
    seen: set[tuple[str, str, int, int]] = set()
    for hk in hunks:
        h_start = max(1, hk["new_start"])
        h_end = h_start if hk["new_count"] <= 0 else (h_start + hk["new_count"] - 1)
        for sym in symbol_items:
            s_st, s_en = int(sym.get("start_line") or 0), int(sym.get("end_line") or sym.get("start_line") or 0)
            if s_st <= h_end and s_en >= h_start:
                key = (str(sym.get("name") or ""), str(sym.get("kind") or ""), s_st, s_en)
                if key not in seen:
                    seen.add(key)
                    item: dict[str, Any] = {
                        "name": key[0], "kind": key[1], "start_line": s_st, "end_line": s_en,
                        "lines": int(sym.get("lines") or max(1, s_en - s_st + 1)),
                        "summary": str(sym.get("summary") or "")[:120],
                    }
                    if sym.get("body_ast_hash"):
                        item["body_ast_hash"] = str(sym["body_ast_hash"])
                    if sym_uri := (sym.get("symbol_uri") or (f"symbol:{rel_path}#{key[0]}" if rel_path and key[0] else "")):
                        item["symbol_uri"] = str(sym_uri)
                    matched.append(item)
    matched.sort(key=lambda s: (s["start_line"], s["end_line"]))
    return matched[:12]


def _outline_touched_files(ws_root: Path, parsed_files: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[str]]:
    ws_res = ws_root.resolve()
    touched, warnings = [], []
    for pf in parsed_files:
        rel_path = pf["path"]
        entry: dict[str, Any] = {
            "path": rel_path, "status": pf["status"], "additions": pf["additions"], "deletions": pf["deletions"],
            "hunk_ranges": [f"{h['new_start']},{h['new_count']}" for h in pf["hunks"][:12]],
            "touched_symbols": [], "exceeds_500_lines": False, "exceeds_650_ceiling": False, "long_functions": [],
        }
        if pf["status"] == "deleted" or pf["is_binary"]:
            if pf["is_binary"]:
                entry["is_binary"] = True
            touched.append(entry)
            continue
        abs_file = ws_root / rel_path
        try:
            if not abs_file.is_file() or abs_file.is_symlink() or not abs_file.resolve().is_relative_to(ws_res):
                touched.append(entry)
                continue
        except OSError:
            touched.append(entry)
            continue
        outline = build_polyglot_outline(abs_file, ws_root=ws_root, max_chars=2400, include_callers=False)
        total_lines = int(outline.get("total_lines") or 0)
        long_funcs = list(outline.get("long_functions") or [])
        over_500, over_650 = total_lines > TARGET_FILE_LINES, total_lines > HARD_MAX_FILE_LINES
        entry.update({
            "language": str(outline.get("language") or ""), "total_lines": total_lines,
            "exceeds_500_lines": over_500, "exceeds_650_ceiling": over_650,
            "long_functions": long_funcs[:8],
            "touched_symbols": _map_hunks_to_symbols(pf["hunks"], outline.get("symbol_items") or [], rel_path=rel_path),
        })
        if over_650:
            warnings.append(f"HARD_CEILING_650L: {rel_path} ({total_lines}L > {HARD_MAX_FILE_LINES}L)")
        elif over_500:
            warnings.append(f"TARGET_500L_EXCEEDED: {rel_path} ({total_lines}L > {TARGET_FILE_LINES}L)")
        for lf in long_funcs:
            warnings.append(f"LONG_FUNCTION_100L: {rel_path}:{lf['name']} ({lf['lines']}L > {LONG_FUNCTION_LINES}L)")
        touched.append(entry)
    return touched, warnings


def _shrink_review_bundle_to_wire(payload: dict[str, Any]) -> None:
    """Progressively trim touched_files symbol/hunk detail and lists until payload fits <18KB wire cap."""
    def _fits() -> bool:
        return within_wire_budget(_compact_json(payload), _WIRE_RAW_BYTES, _WIRE_ESCAPED_BYTES)

    if _fits():
        return
    tfiles = payload.get("touched_files")
    if isinstance(tfiles, list):
        for tf in tfiles:
            if isinstance(tf, dict):
                for sym in tf.get("touched_symbols") or []:
                    if isinstance(sym, dict):
                        sym.pop("summary", None)
        if _fits():
            return
        for sym_cap, hk_cap in ((6, 6), (3, 3), (1, 1), (0, 0)):
            for tf in tfiles:
                if isinstance(tf, dict):
                    if isinstance(tf.get("touched_symbols"), list):
                        tf["touched_symbols"] = tf["touched_symbols"][:sym_cap]
                    if isinstance(tf.get("hunk_ranges"), list):
                        tf["hunk_ranges"] = tf["hunk_ranges"][:hk_cap]
                    if sym_cap == 0 and isinstance(tf.get("long_functions"), list):
                        tf["long_functions"] = tf["long_functions"][:2]
            if _fits():
                return
        dropped = 0
        while len(tfiles) > 1 and not _fits():
            tfiles.pop()
            dropped += 1
        if dropped:
            payload.update({"touched_files_truncated": True, "omitted_files_count": dropped})
    warns = payload.get("hygiene_warnings")
    if isinstance(warns, list) and not _fits():
        for w_cap in (25, 10, 5):
            if len(warns) > w_cap:
                payload["hygiene_warnings"] = warns[:w_cap] + [f"... (+{len(warns) - w_cap} more warnings)"]
                if _fits():
                    return


def build_praxis_review_bundle(
    workspace: str = "",
    conversation_id: str = "",
    base_ref: str = "",
    max_patch_lines: int = 1200,
    include_untracked: bool = True,
) -> str:
    """Build a bounded git diff + Polyglot symbol impact bundle under <18 KB wire budget."""
    try:
        ws_root = _resolve_praxis_ws(workspace)
    except ValueError as exc:
        return _compact_json({"ok": False, "status": "INVALID_WORKSPACE", "error": str(exc)})
    try:
        clean_ref = _validate_base_ref(base_ref)
    except ValueError as exc:
        return _compact_json({"ok": False, "status": "INVALID_BASE_REF", "error": str(exc)})
    if _run_git(ws_root, ["rev-parse", "--is-inside-work-tree"]).returncode != 0:
        return _compact_json({"ok": False, "status": "NOT_A_GIT_REPO", "error": f"Not a git repository: {ws_root}"})
    diff_txt, diff_err = _collect_git_diff(ws_root, clean_ref)
    if diff_err:
        return _compact_json({"ok": False, "status": "NO_HEAD" if "no HEAD" in diff_err else "BASE_REF_NOT_FOUND", "error": diff_err})

    u_blocks, u_warns, u_count, u_sens = _build_untracked_diffs(ws_root) if include_untracked else ([], [], 0, 0)
    u_paths = {m.group(3) or m.group(4) or "" for blk in u_blocks if (m := _DIFF_HDR_RE.match(blk.splitlines()[0]))}
    combined_raw = diff_txt + ("\n" if diff_txt and u_blocks and not diff_txt.endswith("\n") else "") + "".join(u_blocks)
    parsed_files, kept_blocks, diff_warns, diff_sens = _parse_unified_diff(combined_raw, untracked_paths=u_paths)

    eff_max_lines = max(20, min(int(max_patch_lines or 1200), 10_000))
    full_patch = "".join(kept_blocks)
    all_lines = full_patch.splitlines(keepends=True)
    patch_truncated = len(all_lines) > eff_max_lines
    if patch_truncated:
        head_txt = "".join(all_lines[: eff_max_lines - 1])
        if head_txt and not head_txt.endswith("\n"):
            head_txt += "\n"
        written_patch = head_txt + f"... [patch truncated at {eff_max_lines} of {len(all_lines)} total diff lines]\n"
    else:
        written_patch = full_patch
    patch_path = _resolve_patch_output_path(ws_root, conversation_id)
    patch_bytes, patch_lines = _atomic_write_patch_600(patch_path, written_patch)
    touched_files, outline_warns = _outline_touched_files(ws_root, parsed_files)

    payload: dict[str, Any] = {
        "ok": True, "workspace": str(ws_root), "base_ref": clean_ref or "HEAD",
        "patch_path": str(patch_path), "patch_bytes": patch_bytes, "patch_lines": patch_lines,
        "stats": {
            "files_changed": len(touched_files),
            "additions": sum(int(f.get("additions") or 0) for f in touched_files),
            "deletions": sum(int(f.get("deletions") or 0) for f in touched_files),
            "hunks_total": sum(len(pf.get("hunks") or []) for pf in parsed_files),
            "total_diff_lines": len(all_lines), "patch_truncated": patch_truncated,
            "untracked_included": u_count, "sensitive_skipped": u_sens + diff_sens,
            "files_over_500_lines": sum(1 for f in touched_files if f.get("exceeds_500_lines")),
            "files_over_650_ceiling": sum(1 for f in touched_files if f.get("exceeds_650_ceiling")),
            "long_functions_count": sum(len(f.get("long_functions") or []) for f in touched_files),
        },
        "hygiene_warnings": list(dict.fromkeys([*u_warns, *diff_warns, *outline_warns])),
        "touched_files": touched_files,
    }
    _shrink_review_bundle_to_wire(payload)
    return compact_payload_to_wire_budget(payload, serializer=_compact_json, max_raw_bytes=_WIRE_RAW_BYTES, max_escaped_bytes=_WIRE_ESCAPED_BYTES)
