#!/usr/bin/env python3
"""agy_nexus.git_diff — Safe Git Status Tree, Diff Payload Pagination & Secret Scrubbing."""
from __future__ import annotations

import fnmatch, re
from pathlib import Path
from typing import Any

from agy_nexus.git_topology import (
    _is_worktree_accessible, _scan_worktrees_internal, run_git_readonly,
    scrub_home_paths, validate_git_pathspec, validate_git_ref,
)
from agy_nexus.hygiene import NXL_TOKEN_RE, is_sensitive_filename, scrub_nxl_text

MAX_TOTAL_UNTRACKED_BYTES = 1048576
REDACTED_SECRET = "[REDACTED_SECRET]"
MAX_UNTRACKED_BYTES = 262144
VALID_DIFF_SCOPES = frozenset({"unstaged", "staged", "all", "untracked", "commit"})

_BLOCKED_EXACT_NAMES = frozenset({"id_rsa", "id_ed25519", ".netrc", ".npmrc", ".pypirc", ".htpasswd"})
_BLOCKED_SUFFIXES = (".p12", ".pfx", ".jks", ".pem", ".key")
_PEM_KEY_RE = re.compile(
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----(?:(?!\n(?:diff --|@@ ))[\s\S])*?"
    r"(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|(?=\n(?:diff --|@@ )|\Z))"
)
_PEM_BEGIN_RE = re.compile(r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----")
_TOKEN_RES = (
    re.compile(r"\bAIza[0-9A-Za-z_-]{20,}"), re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"),
    re.compile(r"\bgh[pou]_[A-Za-z0-9]{16,}"), re.compile(r"\bgithub_pat_[A-Za-z0-9_]{20,}"),
    re.compile(r"\bglpat-[A-Za-z0-9_-]{16,}"), re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
)
_BEARER_RE = re.compile(r"(?i)\bBearer\s+(?!\[REDACTED)[A-Za-z0-9._~+/=-]{6,}")
_AUTH_HEADER_RE = re.compile(
    r"(?i)(\bAuthorization\s*:\s*)(?!\[REDACTED)(?!Bearer\s+\[REDACTED)(?!\"\[REDACTED)(?!'\[REDACTED)"
    r"(\"[^\r\n\"]{3,}\"|'[^\r\n']{3,}'|(?:Basic|Digest|Token|ApiKey|Bearer|Negotiate|OAuth|AWS4-[A-Za-z0-9-]+)\s+[^\r\n\"';}\]|]+|[^\s\"'`;,)\]}\r\n]{3,})"
)
_CRED_ASSIGN_RE = re.compile(
    r"(?i)(\b(?:password|secret|api_key|access_token|private_key)\s*=\s*)"
    r"(?!\"?\[REDACTED)(?!'?\[REDACTED)"
    r"(\"([^\r\n\"]{2,})\"|'([^\r\n']{2,})'|([^\s\"'`;,)\]}\r\n]{2,}))"
)


def scrub_git_secrets(text: str) -> tuple[str, int]:
    """Redact nxl_ tokens, credentials, private keys, and host home paths."""
    out = text if isinstance(text, str) else str(text or "")
    if not out: return "", 0
    count = len(NXL_TOKEN_RE.findall(out))
    if count: out = scrub_nxl_text(out)
    for pat, repl in ((_PEM_KEY_RE, REDACTED_SECRET), *((p, REDACTED_SECRET) for p in _TOKEN_RES), (_BEARER_RE, f"Bearer {REDACTED_SECRET}"), (_AUTH_HEADER_RE, rf"\1{REDACTED_SECRET}")):
        out, n = pat.subn(repl, out)
        count += n

    def _cred_repl(m: re.Match[str]) -> str:
        if m.group(2) is not None: return f'{m.group(1)}"{REDACTED_SECRET}"'
        if m.group(3) is not None: return f"{m.group(1)}'{REDACTED_SECRET}'"
        return f"{m.group(1)}{REDACTED_SECRET}"

    out, n = _CRED_ASSIGN_RE.subn(_cred_repl, out)
    return scrub_home_paths(out), count + n


def is_blocked_git_diff_path(rel_path: str) -> tuple[bool, str]:
    """Return (True, 'sensitive_filename') when rel_path targets credentials, keys, or .git/."""
    norm = str(rel_path or "").strip().replace("\\", "/")
    if not norm: return False, ""
    parts = [p.lower() for p in norm.split("/") if p]
    if ".git" in parts or is_sensitive_filename(norm): return True, "sensitive_filename"
    base = parts[-1] if parts else ""
    if base.endswith(_BLOCKED_SUFFIXES) or base in _BLOCKED_EXACT_NAMES or fnmatch.fnmatch(base, "credentials*") or fnmatch.fnmatch(base, "secrets.*"):
        return True, "sensitive_filename"
    return False, ""


def _unquote_git_path(raw: str) -> str:
    s = str(raw or "").strip()
    if len(s) >= 2 and s[0] == '"' and s[-1] == '"':
        inner, raw_b, i = s[1:-1], bytearray(), 0
        esc = {"a": 7, "b": 8, "t": 9, "n": 10, "v": 11, "f": 12, "r": 13, '"': 34, "\\": 92}
        while i < len(inner):
            ch = inner[i]
            if ch == "\\" and i + 1 < len(inner):
                nxt = inner[i + 1]
                if nxt in esc: raw_b.append(esc[nxt]); i += 2; continue
                if i + 3 < len(inner) and all(c in "01234567" for c in inner[i + 1 : i + 4]):
                    raw_b.append(int(inner[i + 1 : i + 4], 8)); i += 4; continue
            raw_b.extend(ch.encode("utf-8")); i += 1
        return raw_b.decode("utf-8", errors="replace")
    return s


def _is_safe_worktree_file(scan_root: Path, rel_path: str) -> tuple[bool, bool]:
    try:
        root_res, cur = scan_root.resolve(), scan_root
        for part in Path(rel_path).parts:
            cur = cur / part
            if cur.is_symlink(): return True, False
        target_res = cur.resolve()
        return False, target_res == root_res or target_res.is_relative_to(root_res)
    except OSError:
        return True, False


def _resolve_scan_root(repo_root: Path, worktree_id: str) -> tuple[Path | None, bool, str]:
    worktrees, wt_paths = _scan_worktrees_internal(repo_root)
    wt_id = (worktree_id or "").strip()
    if wt_id:
        wt_meta = next((w for w in worktrees if w.get("worktree_id") == wt_id), None)
        if wt_meta is None: raise ValueError(f"Unknown worktree_id: {wt_id}")
        wt_path = wt_paths.get(wt_id)
        return wt_path, wt_path is not None, str(wt_meta.get("display_path") or scrub_home_paths(str(repo_root)))
    accessible = _is_worktree_accessible(repo_root)
    return (repo_root if accessible else None), accessible, scrub_home_paths(str(repo_root))


def _try_host_bridge_inspect(ws_path: str, *, include_untracked: bool = True, file_path: str = "") -> dict[str, Any]:
    try:
        from agy_nexus.workspace import _host_git_inspect
        res = _host_git_inspect(ws_path, target_branch="HEAD", include_untracked=include_untracked, summary_only=False, file_path=file_path)
        return res if isinstance(res, dict) else {}
    except Exception:
        return {}


def _parse_numstat_z(raw: str) -> dict[str, tuple[int, int, bool]]:
    out: dict[str, tuple[int, int, bool]] = {}
    tokens, i = raw.split("\0"), 0
    while i < len(tokens):
        tok = tokens[i]; i += 1
        if "\t" not in tok or len(parts := tok.split("\t", 2)) < 3: continue
        add_s, del_s, path_part = parts
        if path_part == "":
            if i + 1 >= len(tokens): break
            path_part = tokens[i + 1]; i += 2
        if path_part:
            out[path_part] = (int(add_s) if add_s.isdigit() else 0, int(del_s) if del_s.isdigit() else 0, add_s == "-" or del_s == "-")
    return out


def _make_status_entry(scan_root: Path | None, rel_path: str, status_code: str, stats: tuple[int, int, bool] | None, *, check_untracked_bin: bool = False) -> dict[str, Any]:
    is_sens, _ = is_blocked_git_diff_path(rel_path)
    is_sym, inside_root = _is_safe_worktree_file(scan_root, rel_path) if scan_root is not None else (False, True)
    if scan_root is not None and not inside_root: is_sym = True
    added, deleted, is_bin = stats if stats is not None else (0, 0, False)
    if check_untracked_bin and scan_root is not None and not is_sens and not is_sym and inside_root:
        try:
            if (target := scan_root / rel_path).is_file():
                with target.open("rb") as fh: is_bin = b"\x00" in fh.read(8192)
        except OSError: pass
    return {
        "path": scrub_home_paths(rel_path), "status": status_code, "is_sensitive": is_sens,
        "is_symlink": is_sym, "is_binary": is_bin, "added": added, "deleted": deleted,
        "diffable": not (is_sens or is_sym or is_bin),
    }


def _finalize_status_tree(
    buckets: tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]],
    worktree_id: str, display_path: str, eff_limit: int, *, accessible: bool = True, source: str = "",
) -> dict[str, Any]:
    staged_all, modified_all, untracked_all, conflicted_all = buckets
    all_items = [*conflicted_all, *staged_all, *modified_all, *untracked_all]
    rem, sliced = eff_limit, []
    for lst in (conflicted_all, staged_all, modified_all, untracked_all):
        take = lst[:rem]; sliced.append(take); rem = max(0, rem - len(take))
    out: dict[str, Any] = {
        "ok": True, "accessible": accessible, "worktree_id": worktree_id, "display_path": display_path,
        "staged": sliced[1], "modified": sliced[2], "untracked": sliced[3], "conflicted": sliced[0],
        "counts": {
            "staged": len(staged_all), "modified": len(modified_all), "untracked": len(untracked_all),
            "conflicted": len(conflicted_all), "total": len(all_items),
            "sensitive_redacted": sum(1 for e in all_items if e["is_sensitive"]),
            "binary_files": sum(1 for e in all_items if e["is_binary"]),
        },
        "truncated": len(all_items) > eff_limit,
    }
    if source: out["source"] = source
    return out


def _status_tree_from_host_bridge(host_res: dict[str, Any], worktree_id: str, display_path: str, eff_limit: int) -> dict[str, Any]:
    staged_all, modified_all, untracked_all, conflicted_all, seen_u = [], [], [], [], set()
    for line in str(host_res.get("status_short") or "").splitlines():
        if len(line) < 4: continue
        x, y, raw_tail = line[0], line[1], line[3:].strip()
        if m := re.match(r'^(?:"(?:[^"\\]|\\.)*"|\S+)\s+->\s+("(?:[^"\\]|\\.)*"|.+)$', raw_tail):
            raw_tail = m.group(1)
        rp = _unquote_git_path(raw_tail)
        if x == "U" or y == "U" or (x, y) in (("A", "A"), ("D", "D")):
            conflicted_all.append(_make_status_entry(None, rp, f"{x}{y}", None))
        elif x == "?" and y == "?":
            seen_u.add(rp); untracked_all.append(_make_status_entry(None, rp, "??", None))
        else:
            if x != " ": staged_all.append(_make_status_entry(None, rp, x, None))
            if y != " ": modified_all.append(_make_status_entry(None, rp, y, None))
    for u_path in host_res.get("untracked_files") or ():
        if (rp := _unquote_git_path(str(u_path).strip())) and rp not in seen_u:
            untracked_all.append(_make_status_entry(None, rp, "??", None))
    return _finalize_status_tree((staged_all, modified_all, untracked_all, conflicted_all), worktree_id, display_path, eff_limit, source="host_bridge")


def get_git_status_tree(repo_root: Path, *, worktree_id: str = "", limit: int = 500) -> dict[str, Any]:
    """Return classified staged/modified/untracked/conflicted status entries with safety flags."""
    eff_limit = max(1, min(int(limit or 500), 2000))
    scan_root, accessible, display_path = _resolve_scan_root(repo_root, worktree_id)
    if not accessible or scan_root is None:
        if (not worktree_id or worktree_id == "wt_primary") and (host_res := _try_host_bridge_inspect(str(repo_root))):
            return _status_tree_from_host_bridge(host_res, worktree_id, display_path, eff_limit)
        return _finalize_status_tree(([], [], [], []), worktree_id, display_path, eff_limit, accessible=False)
    st_rc, st_out, st_err, _ = run_git_readonly(scan_root, ["status", "--porcelain=v1", "-z", "-uall"], timeout=2.0)
    if st_rc != 0:
        return {"ok": False, "accessible": True, "worktree_id": worktree_id, "display_path": display_path, "error": scrub_home_paths(st_err or "git status failed")}
    un_rc, un_out, _, _ = run_git_readonly(scan_root, ["diff", "--numstat", "-z"], timeout=2.0)
    ca_rc, ca_out, _, _ = run_git_readonly(scan_root, ["diff", "--cached", "--numstat", "-z"], timeout=2.0)
    unstaged_stats = _parse_numstat_z(un_out) if un_rc == 0 else {}
    staged_stats = _parse_numstat_z(ca_out) if ca_rc == 0 else {}
    staged_all, modified_all, untracked_all, conflicted_all = [], [], [], []
    tokens, i = st_out.split("\0"), 0
    while i < len(tokens):
        tok = tokens[i]; i += 1
        if len(tok) < 4: continue
        x, y, rel_path = tok[0], tok[1], tok[3:]
        if x in ("R", "C"): i += 1
        if x == "!" and y == "!": continue
        if x == "U" or y == "U" or (x, y) in (("A", "A"), ("D", "D")):
            conflicted_all.append(_make_status_entry(scan_root, rel_path, f"{x}{y}", unstaged_stats.get(rel_path) or staged_stats.get(rel_path)))
        elif x == "?" and y == "?":
            untracked_all.append(_make_status_entry(scan_root, rel_path, "??", None, check_untracked_bin=True))
        else:
            if x != " ": staged_all.append(_make_status_entry(scan_root, rel_path, x, staged_stats.get(rel_path)))
            if y != " ": modified_all.append(_make_status_entry(scan_root, rel_path, y, unstaged_stats.get(rel_path)))
    return _finalize_status_tree((staged_all, modified_all, untracked_all, conflicted_all), worktree_id, display_path, eff_limit)


def _extract_section_paths(lines: list[str]) -> tuple[str, list[str]]:
    candidates: list[str] = []

    def _strip_ab(val: str, prefix: str) -> str:
        s = val.strip()
        if s.startswith(f'"{prefix}'): return _unquote_git_path(s)[len(prefix):]
        return _unquote_git_path(s[len(prefix):]) if s.startswith(prefix) else _unquote_git_path(s)

    if lines:
        ln0 = lines[0]
        if ln0.startswith("diff --git "):
            tail0 = ln0[11:].strip()
            if m := re.match(r'^(?:"a/((?:[^"\\]|\\.)+)"|a/(.+?))\s+(?:"b/((?:[^"\\]|\\.)+)"|b/(.+))$', tail0):
                b_p = _unquote_git_path(f'"{m.group(3)}"' if m.group(3) else m.group(4))
                a_p = _unquote_git_path(f'"{m.group(1)}"' if m.group(1) else m.group(2))
                candidates.extend([b_p, a_p])
        elif ln0.startswith(("diff --cc ", "diff --combined ")):
            candidates.append(_unquote_git_path(ln0.split(" ", 2)[2].strip()))
    for ln in lines[:14]:
        if ln.startswith("+++ "): candidates.insert(0, _strip_ab(ln[4:], "b/"))
        elif ln.startswith("--- "): candidates.append(_strip_ab(ln[4:], "a/"))
        elif ln.startswith(("rename to ", "copy to ")): candidates.insert(0, _unquote_git_path(ln.split(" to ", 1)[1]))
        elif ln.startswith(("rename from ", "copy from ")): candidates.append(_unquote_git_path(ln.split(" from ", 1)[1]))
    clean = [c for c in candidates if c and c != "/dev/null"]
    return (clean[0] if clean else ""), clean


def _is_blank_span(text: str, s: int, e: int) -> bool:
    return True if e <= s else (not text[s:e].strip() if e - s <= 4096 else (False if text[s : s + 4096].strip() else not text[s:e].strip()))

def _next_diff_boundary(text: str, start: int, end: int) -> int:
    pos = start
    while pos < end:
        nl = text.find("\ndiff --", pos, end)
        if nl < 0: return end
        cand = nl + 1
        if text.startswith(("diff --git ", "diff --cc ", "diff --combined "), cand): return cand
        pos = cand
    return end

def _extract_header_lines(raw_diff: str, s: int, e: int, limit: int = 14) -> list[str]:
    lines, pos = [], s
    while pos < e and len(lines) < limit:
        nl = raw_diff.find("\n", pos, e); le = (nl + 1) if nl >= 0 else e
        lines.append(raw_diff[pos:le]); pos = le
    return lines

def _scan_section_body(raw_diff: str, s: int, e: int) -> tuple[int, int, int, int]:
    pos, added, deleted = s, 0, 0
    while pos < e:
        nl = raw_diff.find("\n", pos, e); le = (nl + 1) if nl >= 0 else e
        if (raw_diff.find("GIT binary patch", pos, le) >= 0 and raw_diff[pos:le].strip() == "GIT binary patch") or (raw_diff.startswith("Binary files ", pos) and raw_diff[pos:le].rstrip().endswith(" differ")):
            return pos, le, added, deleted
        c0 = raw_diff[pos]
        if c0 == "+" and not raw_diff.startswith("+++ ", pos): added += 1
        elif c0 == "-" and not raw_diff.startswith("--- ", pos): deleted += 1
        pos = le
    return -1, -1, added, deleted

def _sanitize_multifile_diff(raw_diff: str) -> tuple[str, list[dict[str, Any]], bool, str]:
    n = len(raw_diff)
    if _is_blank_span(raw_diff, 0, n): return "", [], False, ""
    out_entries: list[tuple[int, int] | str] = []
    files: list[dict[str, Any]] = []
    any_redacted, redaction_reason, rewritten, s = False, "", False, 0
    while s < n:
        e = _next_diff_boundary(raw_diff, s, n)
        if _is_blank_span(raw_diff, s, e):
            rewritten = True; s = e; continue
        primary, all_cands = _extract_section_paths(_extract_header_lines(raw_diff, s, e))
        blocked_res = next(((True, b[1]) for p in all_cands if (b := is_blocked_git_diff_path(p))[0]), (False, ""))
        if blocked_res[0]:
            any_redacted, redaction_reason, rewritten = True, redaction_reason or blocked_res[1], True
            safe_p = scrub_home_paths(primary or "redacted")
            out_entries.append(f"diff --git a/{safe_p} b/{safe_p}\n# [REDACTED: {blocked_res[1]}]\n")
            files.append({"path": safe_p, "is_sensitive": True, "redacted": True, "is_binary": False, "added": 0, "deleted": 0})
            s = e; continue
        bin_s, bin_e, added, deleted = _scan_section_body(raw_diff, s, e)
        if bin_s >= 0:
            rewritten = True
            header = [ln for ln in raw_diff[s:bin_s].splitlines(keepends=True) if not ln.startswith(("GIT binary patch", "literal ", "delta "))]
            marker = raw_diff[bin_s:bin_e] if raw_diff.startswith("Binary files ", bin_s) else f"Binary files a/{primary} and b/{primary} differ\n"
            out_entries.append("".join([*header, marker]))
            files.append({"path": scrub_home_paths(primary), "is_sensitive": False, "redacted": False, "is_binary": True, "added": 0, "deleted": 0})
            s = e; continue
        out_entries.append((s, e))
        files.append({"path": scrub_home_paths(primary), "is_sensitive": False, "redacted": False, "is_binary": False, "added": added, "deleted": deleted})
        s = e
    out_text = "".join(ent if isinstance(ent, str) else raw_diff[ent[0]:ent[1]] for ent in out_entries) if rewritten else raw_diff
    return out_text, files, any_redacted, redaction_reason


def _build_untracked_diff(scan_root: Path, clean_path: str) -> tuple[str, list[dict[str, Any]], bool, str]:
    args = ["ls-files", "--others", "--exclude-standard", "-z", *(["--", clean_path] if clean_path else [])]
    rc, out, _, _ = run_git_readonly(scan_root, args, timeout=2.0)
    rel_paths = [p for p in out.split("\0") if p] if rc == 0 else []
    chunks, files, any_redacted, redaction_reason, used_total = [], [], False, "", 0
    for raw_p in rel_paths:
        try: rel_p = validate_git_pathspec(raw_p, scan_root, check_symlink=True)
        except ValueError: continue
        blocked, reason = is_blocked_git_diff_path(rel_p)
        if blocked:
            any_redacted, redaction_reason = True, redaction_reason or reason
            chunks.append(f"diff --git a/{rel_p} b/{rel_p}\n# [REDACTED: {reason}]\n")
            files.append({"path": rel_p, "is_sensitive": True, "redacted": True, "is_binary": False, "added": 0, "deleted": 0})
            continue
        is_sym, inside_root = _is_safe_worktree_file(scan_root, rel_p)
        target = scan_root / rel_p
        if is_sym or not inside_root or not target.is_file(): continue
        try:
            f_size = target.stat().st_size
            if f_size > MAX_UNTRACKED_BYTES:
                chunks.append(f"diff --git a/{rel_p} b/{rel_p}\n# [SKIPPED: untracked file exceeds 256 KB]\n")
                files.append({"path": rel_p, "is_sensitive": False, "redacted": False, "is_binary": False, "added": 0, "deleted": 0, "too_large": True})
                continue
            if used_total + f_size > MAX_TOTAL_UNTRACKED_BYTES:
                chunks.append(f"diff --git a/{rel_p} b/{rel_p}\n# [SKIPPED: total untracked diff cap exceeded]\n")
                files.append({"path": rel_p, "is_sensitive": False, "redacted": False, "is_binary": False, "added": 0, "deleted": 0, "too_large": True})
                break
            used_total += f_size
            raw_bytes = target.read_bytes()
        except OSError: continue
        if b"\x00" in raw_bytes[:8192] or b"\x00" in raw_bytes:
            chunks.append(f"diff --git a/{rel_p} b/{rel_p}\nnew file mode 100644\nBinary files /dev/null and b/{rel_p} differ\n")
            files.append({"path": rel_p, "is_sensitive": False, "redacted": False, "is_binary": True, "added": 0, "deleted": 0})
            continue
        text_lines = raw_bytes.decode("utf-8", errors="replace").splitlines()
        hunk_hdr = f"@@ -0,0 +1,{len(text_lines)} @@" if text_lines else "@@ -0,0 +0,0 @@"
        body = "\n".join(f"+{ln}" for ln in text_lines)
        chunks.append(f"diff --git a/{rel_p} b/{rel_p}\nnew file mode 100644\n--- /dev/null\n+++ b/{rel_p}\n{hunk_hdr}\n" + (f"{body}\n" if body else ""))
        files.append({"path": rel_p, "is_sensitive": False, "redacted": False, "is_binary": False, "added": len(text_lines), "deleted": 0})
    return "".join(chunks), files, any_redacted, redaction_reason


def _split_lf_keepends(text: str) -> list[str]:
    if not text: return []
    parts = text.split("\n"); return [f"{p}\n" for p in parts[:-1]] + ([parts[-1]] if parts[-1] else [])

def _step_pem_state(raw_diff: str, pos: int, le: int, active_pem: str) -> str:
    if raw_diff.startswith(("diff --", "@@ "), pos): return ""
    if (le - pos) > 65536: return active_pem
    hi = min(le, pos + 4096); end_pos = raw_diff.find("-----END ", pos, hi)
    if beg_m := _PEM_BEGIN_RE.search(raw_diff, pos, hi): return "" if (end_pos >= 0 and end_pos > beg_m.end()) else f"{beg_m.group(0)}\n"
    return "" if (active_pem and end_pos >= 0) else active_pem

def _scrub_bounded_units(target_parts: list[str], entry_pem: str) -> tuple[list[tuple[str, int]], int]:
    if not entry_pem and not any("-----BEGIN " in p for p in target_parts):
        scrubbed, n_sc = scrub_git_secrets("".join(target_parts))
        return [(ln, 1) for ln in _split_lf_keepends(scrubbed)], n_sc
    units, pem_buf, cur_pem, hdr_pending, total_sc = [], [], entry_pem, bool(entry_pem), 0
    def _flush() -> None:
        nonlocal hdr_pending, total_sc
        if not pem_buf: return
        prefix = entry_pem if hdr_pending else ""; hdr_pending = False
        k, had_nl = len(pem_buf), pem_buf[-1].endswith("\n"); sc, n_sc = scrub_git_secrets(f"{prefix}{''.join(pem_buf)}"); total_sc += n_sc; pem_buf.clear()
        sc = f"{sc}\n" if (had_nl and not sc.endswith("\n")) else sc; sc_lines = _split_lf_keepends(sc) or [""]
        units.append((sc_lines[0], max(1, k - len(sc_lines) + 1))); units.extend((ln, 1) for ln in sc_lines[1:])
    for part in target_parts:
        if part.startswith(("diff --", "@@ ")): _flush(); cur_pem = ""
        elif len(part) <= 65536 and (beg_m := _PEM_BEGIN_RE.search(part, 0, 4096)):
            _flush()
            if part.find("-----END ", beg_m.end(), 4096) < 0: cur_pem = f"{beg_m.group(0)}\n"; hdr_pending = False; pem_buf.append(part); continue
            cur_pem = ""
        elif cur_pem:
            pem_buf.append(part)
            if len(part) <= 65536 and "-----END " in part[:4096]: _flush(); cur_pem = ""
            continue
        sc, n_sc = scrub_git_secrets(part); total_sc += n_sc; units.extend((ln, 1) for ln in _split_lf_keepends(sc))
    _flush(); return units, total_sc

def _slice_page_bytes(units: list[tuple[str, int]], total_lines: int, offset_lines: int, max_bytes: int, secrets_scrubbed: int, pre_truncated: bool) -> dict[str, Any]:
    kept, used_bytes, raw_consumed, byte_truncated = [], 0, 0, False
    for idx, (ln, raw_span) in enumerate(units):
        ln_bytes = len(ln.encode("utf-8"))
        if used_bytes + ln_bytes <= max_bytes: kept.append(ln); used_bytes += ln_bytes; raw_consumed += raw_span
        else:
            if idx == 0: kept.append(ln.encode("utf-8")[:max_bytes].decode("utf-8", errors="ignore")); raw_consumed += raw_span
            byte_truncated = True; break
    diff_text = "".join(kept); returned_lines = len(kept)
    truncated = byte_truncated or pre_truncated or (offset_lines + raw_consumed < total_lines)
    return {"diff_text": diff_text, "total_lines": total_lines, "returned_lines": returned_lines, "byte_length": len(diff_text.encode("utf-8")), "truncated": truncated, "next_offset_lines": (offset_lines + raw_consumed) if truncated else None, "secrets_scrubbed": secrets_scrubbed}

def _paginate_and_scrub_diff(raw_diff: str, offset_lines: int, max_lines: int, max_bytes: int) -> dict[str, Any]:
    offset_lines = max(0, int(offset_lines or 0))
    if not raw_diff: return _slice_page_bytes([], 0, offset_lines, max_bytes, 0, False)
    if len(raw_diff) <= max(max_bytes * 2, 131072):
        scrubbed, secrets_scrubbed = scrub_git_secrets(raw_diff)
        if not scrubbed: return _slice_page_bytes([], 0, offset_lines, max_bytes, secrets_scrubbed, False)
        lines = scrubbed.splitlines(keepends=True)
        return _slice_page_bytes([(ln, 1) for ln in lines[offset_lines : offset_lines + max_lines]] if max_lines > 0 else [], len(lines), offset_lines, max_bytes, secrets_scrubbed, False)
    n, target_end = len(raw_diff), offset_lines + max(0, max_lines)
    target_spans, total_lines, pos, active_pem, entry_pem = [], 0, 0, "", ""
    while pos < n:
        nl = raw_diff.find("\n", pos); le = (nl + 1) if nl >= 0 else n
        if total_lines < offset_lines: active_pem = _step_pem_state(raw_diff, pos, le, active_pem)
        elif total_lines == offset_lines: entry_pem = "" if raw_diff.startswith(("diff --", "@@ "), pos) else active_pem
        if offset_lines <= total_lines < target_end: target_spans.append((pos, le))
        total_lines += 1; pos = le
    if max_lines <= 0 or offset_lines >= total_lines or not target_spans: return _slice_page_bytes([], total_lines, offset_lines, max_bytes, 0, False)
    char_cap, target_parts, collected_chars, pre_truncated = max(max_bytes * 4, 32768) + 4096, [], 0, False
    for idx, (a, b) in enumerate(target_spans):
        if idx == 0 and (b - a) > char_cap: target_parts.append(raw_diff[a : a + char_cap]); pre_truncated = True; break
        if idx > 0 and ((b - a) > char_cap or collected_chars >= char_cap): pre_truncated = True; break
        target_parts.append(raw_diff[a:b]); collected_chars += (b - a)
    units, secrets_scrubbed = _scrub_bounded_units(target_parts, entry_pem)
    return _slice_page_bytes(units, total_lines, offset_lines, max_bytes, secrets_scrubbed, pre_truncated)


def _run_scoped_git_diff(scan_root: Path, eff_scope: str, clean_path: str, clean_commit: str, clean_base: str) -> tuple[int, str, str]:
    tail = ["--", clean_path] if clean_path else ["--"]
    if eff_scope == "unstaged": args = ["diff", "--no-ext-diff", "--no-textconv", *tail]
    elif eff_scope == "staged": args = ["diff", "--cached", "--no-ext-diff", "--no-textconv", *tail]
    elif eff_scope == "all":
        has_head = run_git_readonly(scan_root, ["rev-parse", "--verify", "HEAD"], timeout=1.0)[0] == 0
        args = ["diff", "--no-ext-diff", "--no-textconv", "HEAD", *tail] if has_head else ["diff", "--cached", "--no-ext-diff", "--no-textconv", *tail]
    else:
        for ref in (clean_commit, clean_base):
            if not ref: continue
            t_rc, t_out, _, _ = run_git_readonly(scan_root, ["cat-file", "-t", ref], timeout=1.0)
            if t_rc == 0 and t_out.strip().lower() not in ("commit", "tag"):
                raise ValueError(f"Git ref {ref!r} resolves to {t_out.strip()!r}, expected commit or tag")
        if clean_base: args = ["diff", "--no-ext-diff", "--no-textconv", f"{clean_base}..{clean_commit}", *tail]
        else: args = ["show", "--no-ext-diff", "--no-textconv", "--format=", "--patch", clean_commit, *tail]
    rc, out, err, _ = run_git_readonly(scan_root, args, timeout=3.0)
    return rc, out, err


def get_git_diff_payload(
    repo_root: Path, *, scope: str = "unstaged", path: str = "", commit: str = "", base: str = "",
    worktree_id: str = "", offset_lines: int = 0, max_lines: int = 300, max_bytes: int = 32768,
) -> dict[str, Any]:
    """Return a sanitized, secret-scrubbed, paginated git diff payload for the requested scope."""
    eff_scope = (scope or "unstaged").strip().lower()
    if eff_scope not in VALID_DIFF_SCOPES: raise ValueError(f"Invalid diff scope: {scope!r}")
    eff_offset = max(0, int(offset_lines or 0))
    eff_max_lines = max(20, min(int(max_lines or 300), 800))
    eff_max_bytes = max(1024, min(int(max_bytes or 32768), 65536))
    clean_commit = validate_git_ref(commit) if commit and commit.strip() else ""
    clean_base = validate_git_ref(base) if base and base.strip() else ""
    if eff_scope == "commit" and not clean_commit: raise ValueError("commit is required when scope='commit'")
    pre_path = validate_git_pathspec(path, Path("."), check_symlink=False) if path and path.strip() else ""
    scan_root, accessible, display_path = _resolve_scan_root(repo_root, worktree_id)
    if pre_path and (blocked := is_blocked_git_diff_path(pre_path))[0]:
        return {
            "ok": True, "accessible": accessible, "scope": eff_scope, "path": pre_path, "worktree_id": worktree_id, "display_path": display_path,
            "redacted": True, "redaction_reason": blocked[1], "diff_text": "", "files": [{"path": pre_path, "is_sensitive": True, "redacted": True, "is_binary": False}],
            "offset_lines": eff_offset, "max_lines": eff_max_lines, "max_bytes": eff_max_bytes, "total_lines": 0, "returned_lines": 0, "byte_length": 0, "truncated": False, "next_offset_lines": None, "secrets_scrubbed": 0,
        }
    if not accessible or scan_root is None:
        if (not worktree_id or worktree_id == "wt_primary") and eff_scope in ("unstaged", "staged", "all"):
            if host_res := _try_host_bridge_inspect(str(repo_root), include_untracked=False, file_path=pre_path):
                sanitized, files, redacted, redaction_reason = _sanitize_multifile_diff(str(host_res.get("diff") or ""))
                page = _paginate_and_scrub_diff(sanitized, eff_offset, eff_max_lines, eff_max_bytes)
                return {"ok": True, "accessible": True, "source": "host_bridge", "scope": eff_scope, "path": pre_path, "commit": clean_commit, "base": clean_base, "worktree_id": worktree_id, "display_path": display_path, "redacted": redacted, "redaction_reason": redaction_reason, "files": files, "offset_lines": eff_offset, "max_lines": eff_max_lines, "max_bytes": eff_max_bytes, **page}
        return {"ok": False, "accessible": False, "scope": eff_scope, "worktree_id": worktree_id, "display_path": display_path, "diff_text": "", "files": [], "error": "Worktree is not accessible locally"}
    clean_path = validate_git_pathspec(pre_path, scan_root, check_symlink=True) if pre_path else ""
    if eff_scope == "untracked":
        sanitized, files, redacted, redaction_reason = _build_untracked_diff(scan_root, clean_path)
    else:
        rc, raw_out, err = _run_scoped_git_diff(scan_root, eff_scope, clean_path, clean_commit, clean_base)
        if rc != 0: return {"ok": False, "accessible": True, "scope": eff_scope, "path": clean_path, "worktree_id": worktree_id, "display_path": display_path, "diff_text": "", "files": [], "error": scrub_home_paths(err or "git diff failed")}
        sanitized, files, redacted, redaction_reason = _sanitize_multifile_diff(raw_out)
    page = _paginate_and_scrub_diff(sanitized, eff_offset, eff_max_lines, eff_max_bytes)
    return {"ok": True, "accessible": True, "scope": eff_scope, "path": clean_path, "commit": clean_commit, "base": clean_base, "worktree_id": worktree_id, "display_path": display_path, "redacted": redacted, "redaction_reason": redaction_reason, "files": files, "offset_lines": eff_offset, "max_lines": eff_max_lines, "max_bytes": eff_max_bytes, **page}
