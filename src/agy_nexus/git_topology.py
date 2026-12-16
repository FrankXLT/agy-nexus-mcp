#!/usr/bin/env python3
"""agy_nexus.git_topology — Safe Git Repo Resolution, Worktree/DAG Scanning & Fast Summary Cache."""
from __future__ import annotations

import copy, hashlib, json, os, re, subprocess, threading, time, urllib.parse
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import agy_nexus.config as cfg
from agy_nexus.handoff_queue_store import slugify_token
from agy_nexus.hygiene import resolve_source_repo_root
from agy_nexus.lane_guard import is_archived_workspace_path

_HOME_PREFIX_RE = re.compile(r"/(?:home/(?!dev(?:/|$))|Users/)[A-Za-z0-9_.-]+(?=/|$|[\s:,)'\"\]])")
_SINGLE_REF_RE = re.compile(r"^[A-Za-z0-9_./~^-]+$")
_ZERO_SHA = "0" * 40
_NO_GIT_PROMPT_ENV = {"GIT_TERMINAL_PROMPT": "0", "GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C.UTF-8", "GIT_ASKPASS": "", "SSH_ASKPASS": ""}
_EMPTY_SUMMARY: dict[str, Any] = {"available": False, "unborn": False, "active_branch": "", "dirty_count": 0, "staged_count": 0, "modified_count": 0, "untracked_count": 0, "branch_count": 0, "worktree_count": 0, "ahead": 0, "behind": 0, "head_sha": "", "short_sha": "", "head_at": "", "active_sessions_count": 0}
_CACHE_LOCK = threading.Lock()
_TOPO_CACHE: dict[tuple[Any, ...], tuple[float, tuple[Any, ...], dict[str, Any]]] = {}
_SUMMARY_CACHE: dict[tuple[str, str, str], tuple[float, tuple[Any, ...], dict[str, Any]]] = {}

def scrub_home_paths(text: str) -> str:
    """Replace host home directory prefixes with '~' while preserving '/home/dev/'."""
    out = str(text or "")
    if not out: return out
    try: homes = {str(Path.home()), str(Path.home().resolve())}
    except OSError: homes = set()
    for hp in sorted((h for h in homes if h and h not in ("/", "/home/dev")), key=len, reverse=True):
        out = re.sub(re.escape(hp) + r"(?=/|$|[\s:,)'\"\]])", "~", out)
    return _HOME_PREFIX_RE.sub("~", out)

def validate_git_ref(raw_ref: str, *, allow_range: bool = False) -> str:
    """Validate and normalize a git ref or bounded range expression."""
    def _ok(part: str) -> None:
        if not part or part.startswith(("-", "/", ".")) or part.endswith(("/", ".")) or any(t in part for t in ("..", "//", "@{", ":")) or not _SINGLE_REF_RE.fullmatch(part): raise ValueError(f"Invalid git ref: {part!r}")
    if not isinstance(raw_ref, str): raise ValueError("Git ref must be a string")
    ref = raw_ref.strip()
    if not ref or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in ref) or ref.startswith("-") or "@{" in ref or ":" in ref: raise ValueError(f"Invalid git ref: {raw_ref!r}")
    for sep in ("...", ".."):
        if sep in ref:
            if not allow_range or ref.count(sep) != 1: raise ValueError(f"Invalid git ref range: {raw_ref!r}")
            left, right = ref.split(sep, 1); _ok(left); _ok(right); return ref
    _ok(ref); return ref

def validate_git_pathspec(raw_path: str, repo_root: Path, *, check_symlink: bool = True) -> str:
    """Validate a repo-relative git pathspec against traversal, flags, and symlinks."""
    if not isinstance(raw_path, str): raise ValueError("Pathspec must be a string")
    norm = raw_path.strip().replace("\\", "/")
    while norm.startswith("./"): norm = norm[2:]
    if not norm or any(ord(c) < 32 or ord(c) == 127 for c in norm) or norm.startswith(("-", "/", ":")): raise ValueError(f"Unsafe git pathspec: {raw_path!r}")
    clean, parts = norm.rstrip("/"), [p for p in norm.rstrip("/").split("/") if p != ""]
    if not parts or "//" in clean or any(p in (".", "..") for p in parts): raise ValueError(f"Unsafe git pathspec traversal: {raw_path!r}")
    if check_symlink:
        if repo_root.is_symlink(): raise ValueError("Refusing symlink repo root")
        cur = repo_root
        for part in parts:
            if (cur := cur / part).is_symlink(): raise ValueError(f"Refusing symlink path component: {part}")
        root_res, cand_res = repo_root.resolve(), (repo_root / "/".join(parts)).resolve()
        if cand_res == root_res or not cand_res.is_relative_to(root_res): raise ValueError(f"Pathspec escapes repository root: {raw_path!r}")
    return "/".join(parts)

def _safe_res(path: Path) -> Path | None:
    try: return path.expanduser().resolve()
    except OSError: return None
def _get_projects_and_groups(projects_map: dict[str, Any] | None, groups: dict[str, Any] | None) -> tuple[dict[str, Any], dict[str, Any]]:
    if not isinstance(projects_map, dict):
        from agy_nexus.sessions import _load_projects_map; projects_map = _load_projects_map()
    if not isinstance(groups, dict):
        try: from agy_nexus.project_groups import load_project_groups; groups = load_project_groups(auto_seed=False)
        except Exception: groups = {"groups": {}, "project_overrides": {}}
    return projects_map, groups
def _allowed_pillar_roots() -> list[Path]:
    return list(dict.fromkeys(r for c in (*cfg.get_workspace_pillar_roots(), cfg.AGY_GITLAB_DIR, cfg.AGY_DATA_DIR / "worktrees") if (r := _safe_res(Path(c))) is not None))
def _allowed_repo_roots(repo_res: Path, extra_roots: list[Path] | None = None) -> list[Path]:
    src_root = resolve_source_repo_root(__file__)
    return list(dict.fromkeys((*_allowed_pillar_roots(), *(extra_roots or ()), repo_res, *([src_root] if src_root is not None else []))))
def _forbidden_roots() -> set[Path]:
    return {Path("/"), *cfg.get_umbrella_roots(), *([h] if (h := _safe_res(Path.home())) is not None else ())}
def _read_gitdir_target(repo_root: Path, dot_git: Path) -> Path | None:
    gd = next((ln.split(":", 1)[1].strip() for ln in dot_git.read_text(encoding="utf-8", errors="replace")[:4096].splitlines() if ln.strip().lower().startswith("gitdir:")), "")
    return (Path(gd) if Path(gd).is_absolute() else (repo_root / gd)) if gd else None
def _validate_dot_git(repo_res: Path, allowed_dirs: list[Path]) -> tuple[bool, str]:
    dot_git, forbidden = repo_res / ".git", _forbidden_roots()
    if dot_git.is_symlink(): raise ValueError("Refusing symlink .git")
    if dot_git.is_dir():
        if not (dot_git / "HEAD").exists(): raise ValueError("Not a valid git repository (missing .git/HEAD)")
        return True, "primary"
    if not dot_git.is_file(): raise ValueError("Not a git repository (missing .git)")
    if (gd_raw := _read_gitdir_target(repo_res, dot_git)) is None: raise ValueError("Invalid .git file (missing gitdir)")
    if gd_raw.is_symlink(): raise ValueError("Refusing symlink gitdir target")
    if not gd_raw.exists(): return False, "unmounted_worktree"
    if (gd_res := gd_raw.resolve()) in forbidden or not any(gd_res == r or gd_res.is_relative_to(r) for r in allowed_dirs): raise PermissionError("gitdir resolves outside allowed roots")
    commondir = gd_res / "commondir"
    if commondir.is_symlink(): raise ValueError("Refusing symlink commondir")
    if commondir.is_file() and (rel_c := commondir.read_text(encoding="utf-8", errors="replace")[:1024].strip()):
        cm_raw = Path(rel_c) if Path(rel_c).is_absolute() else (gd_res / rel_c)
        if cm_raw.is_symlink(): raise ValueError("Refusing symlink commondir target")
        if not cm_raw.exists(): return False, "unmounted_worktree"
        if (cm_res := cm_raw.resolve()) in forbidden or not any(cm_res == r or cm_res.is_relative_to(r) for r in allowed_dirs): raise PermissionError("commondir resolves outside allowed roots")
    return True, "linked_worktree"
def _build_registered_entries(pmap: dict[str, Any], gdoc: dict[str, Any]) -> list[dict[str, Any]]:
    overrides = gdoc.get("project_overrides") if isinstance(gdoc.get("project_overrides"), dict) else {}
    out: list[dict[str, Any]] = []
    for pid, rec in pmap.items():
        if not isinstance(rec, dict): continue
        ov = overrides.get(pid) if isinstance(overrides.get(pid), dict) else {}
        pname = str(ov.get("name") or rec.get("name") or pid).strip()
        ws_list = [str(p).strip() for p in (rec.get("workspace_paths") or ()) if str(p).strip()]
        out.append({"project_id": pid, "project_name": pname, "slug": str(ov.get("slug") or "").strip() or slugify_token(Path(ws_list[0]).name if ws_list else pname, fallback=pid), "aliases": [str(a).strip().lower().lstrip("@") for a in (ov.get("aliases") or ()) if str(a).strip()], "workspace_paths": ws_list})
    return out

def resolve_safe_git_repo(repo_spec: str, *, projects_map: dict[str, Any] | None = None, groups: dict[str, Any] | None = None) -> tuple[Path, dict[str, Any]]:
    """Resolve a registered project or workspace pillar git repository safely."""
    spec = (repo_spec or "").strip(); spec = spec[7:].strip() if spec.startswith("file://") else spec
    if not spec: raise ValueError("Repository specifier is required")
    pmap, gdoc = _get_projects_and_groups(projects_map, groups)
    reg_entries, pillar_roots, src_root, forbidden = _build_registered_entries(pmap, gdoc), _allowed_pillar_roots(), resolve_source_repo_root(__file__), _forbidden_roots()
    reg_ws_roots = [r for ent in reg_entries for ws in ent["workspace_paths"] if not Path(ws).expanduser().is_symlink() and (r := _safe_res(Path(ws))) is not None and r not in forbidden]
    cand_path, matched_ent = None, None
    if not spec.startswith(("/", "~", "./")):
        low = (spec[3:] if spec.lower().startswith("ws:") else spec).lower().lstrip("@")
        proj_spec, sub_spec = (low.split("::", 1)[0], low.split("::", 1)[1]) if "::" in low else (low, "")
        for ent in reg_entries:
            if proj_spec in (ent["project_id"].lower(), ent["slug"].lower(), ent["project_name"].lower(), *ent["aliases"]):
                cands = [Path(w).expanduser() for w in ent["workspace_paths"] if Path(w).expanduser().is_dir() and not Path(w).expanduser().is_symlink() and (Path(w).expanduser() / ".git").exists()]
                cand_path = next((p for p in cands if not sub_spec or slugify_token(p.name, fallback="repo") == sub_spec), None if sub_spec else (cands[0] if cands else None))
                if cand_path is not None: matched_ent = ent; break
        if cand_path is None and src_root and low in (src_root.name.lower(), slugify_token(src_root.name)): cand_path = src_root
        if cand_path is None:
            cand_path = next((d for r in pillar_roots if (d := r / spec.lstrip("@")).is_dir() and not d.is_symlink() and (d / ".git").exists()), None) or next((c for r in pillar_roots if r.is_dir() for c in sorted(r.iterdir(), key=lambda x: x.name.lower()) if c.is_dir() and not c.is_symlink() and (c / ".git").exists() and slugify_token(c.name) == low), None)
    if cand_path is None:
        if (cand_path := Path(spec).expanduser()).is_symlink(): raise ValueError("Refusing symlink repository path")
        if not cand_path.is_dir(): raise PermissionError(f"Unknown or inaccessible repository: {scrub_home_paths(spec)}")
    if cand_path.is_symlink(): raise ValueError("Refusing symlink repository path")
    repo_res = cand_path.resolve()
    if repo_res in forbidden: raise ValueError(f"Refusing forbidden root directory: {scrub_home_paths(str(repo_res))}")
    if not (any(repo_res == r or repo_res.is_relative_to(r) for r in reg_ws_roots) or any(repo_res.is_relative_to(r) and repo_res != r for r in pillar_roots) or (src_root is not None and repo_res == src_root)):
        raise PermissionError(f"Repository outside registered workspace roots: {scrub_home_paths(str(repo_res))}")
    if matched_ent is None:
        matched_ent = next((ent for ent in reg_entries for ws in ent["workspace_paths"] if (wr := _safe_res(Path(ws))) is not None and (repo_res == wr or repo_res.is_relative_to(wr))), None)
    wt_accessible, parity_mode = _validate_dot_git(repo_res, _allowed_repo_roots(repo_res, reg_ws_roots))
    multi_ws, folder_tok = bool(matched_ent and len(matched_ent["workspace_paths"]) > 1), slugify_token(repo_res.name, fallback="repo")
    slug = (f"{matched_ent['slug']}-{folder_tok}" if multi_ws else matched_ent["slug"]) if matched_ent else folder_tok
    pid = matched_ent["project_id"] if matched_ent else f"ws:{slug}"
    rid, pname = (f"{pid}::{folder_tok}" if multi_ws else pid), (matched_ent["project_name"] if matched_ent else "") or repo_res.name
    return repo_res, {"repo_id": rid, "project_id": pid, "project_name": pname, "slug": slug, "display_path": scrub_home_paths(str(repo_res)), "worktree_accessible": wt_accessible, "parity_mode": parity_mode}

def run_git_readonly(repo_root: Path, args: list[str], *, timeout: float = 2.5) -> tuple[int, str, str, bool]:
    """Run a non-locking read-only git command with strict timeout and zero prompts."""
    env, cmd = {**os.environ, **_NO_GIT_PROMPT_ENV}, ["git", "--no-optional-locks", "-c", "safe.directory=*", "-c", "core.quotePath=false", *args]
    try:
        proc = subprocess.run(cmd, cwd=str(repo_root), env=env, capture_output=True, text=False, timeout=max(0.1, float(timeout)), check=False)
        return proc.returncode, proc.stdout.decode("utf-8", errors="replace"), proc.stderr.decode("utf-8", errors="replace"), False
    except subprocess.TimeoutExpired: return 124, "", "git command timed out", True
    except (OSError, ValueError) as exc: return 1, "", scrub_home_paths(str(exc)), False

def _git_line(repo_root: Path, args: list[str], *, timeout: float = 0.8) -> str:
    rc, out, _, _ = run_git_readonly(repo_root, args, timeout=timeout)
    return out.strip() if rc == 0 else ""
def _parse_status_z(raw: str) -> dict[str, int]:
    counts = {"staged_count": 0, "modified_count": 0, "untracked_count": 0, "conflicted_count": 0, "dirty_files_total": 0}
    tokens, i = raw.split("\0"), 0
    while i < len(tokens):
        tok = tokens[i]; i += 1
        if len(tok) < 3: continue
        x, y = tok[0], tok[1]
        if x in ("R", "C"): i += 1
        if x == "!" and y == "!": continue
        counts["dirty_files_total"] += 1
        if x == "U" or y == "U" or (x, y) in (("A", "A"), ("D", "D")): counts["conflicted_count"] += 1
        elif x == "?" and y == "?": counts["untracked_count"] += 1
        else: counts["staged_count"] += int(x != " "); counts["modified_count"] += int(y != " ")
    return counts
def _numstat_target_path(raw_path: str) -> str:
    tok = (raw_path or "").strip()
    if "{" in tok and " => " in tok:
        pref, _, rest = tok.partition("{"); inner, _, suff = rest.partition("}")
        return f"{pref}{inner.partition(' => ')[2]}{suff}".replace("//", "/")
    return tok.rsplit(" => ", 1)[-1].strip() if " => " in tok else tok
def _sum_numstat_lines(raw: str) -> tuple[int, int, int]:
    from agy_nexus.git_bounds import is_excluded_git_bounds_path
    added = deleted = files = 0
    for line in raw.splitlines():
        if len(parts := line.split("\t", 2)) >= 3:
            files += 1
            if is_excluded_git_bounds_path(pt := _numstat_target_path(parts[2])) or pt.startswith(("web/v9/vendor/", "v9/vendor/")): continue
            added += int(parts[0]) if parts[0].isdigit() else 0; deleted += int(parts[1]) if parts[1].isdigit() else 0
    return added, deleted, files
def _is_worktree_accessible(wt_path: Path, allowed_dirs: list[Path] | None = None) -> bool:
    try:
        if not wt_path.is_dir() or wt_path.is_symlink(): return False
        wt_res = wt_path.resolve()
        if wt_res in _forbidden_roots() or any(wt_res == s or wt_res.is_relative_to(s) for s in (Path("/etc"), Path("/proc"), Path("/sys"), Path("/dev"))): return False
        if (wt_res / ".git").is_dir() and allowed_dirs is not None and not any(wt_res == r or wt_res.is_relative_to(r) for r in allowed_dirs): return False
        return _validate_dot_git(wt_res, allowed_dirs if allowed_dirs is not None else _allowed_repo_roots(wt_res))[0]
    except (ValueError, PermissionError, OSError): return False
def _scan_worktrees_internal(repo_root: Path) -> tuple[list[dict[str, Any]], dict[str, Path]]:
    rc, out, _, _ = run_git_readonly(repo_root, ["worktree", "list", "--porcelain", "-z"], timeout=2.0)
    nul_mode = rc == 0 and "\0" in out
    if rc != 0: rc, out, _, _ = run_git_readonly(repo_root, ["worktree", "list", "--porcelain"], timeout=2.0)
    stanzas, cur = [], []
    for tok in (out.split("\0") if nul_mode else out.splitlines()) if rc == 0 else ():
        if tok: cur.append(tok)
        elif cur: stanzas.append(cur); cur = []
    stanzas = (stanzas + ([cur] if cur else [])) or [[f"worktree {repo_root}"]]
    allowed_dirs, public_list, paths_by_id = _allowed_repo_roots(repo_root.resolve()), [], {}
    for idx, lines in enumerate(stanzas):
        rp, sha, ref, branch, detached, locked, prunable = "", "", "", "", False, False, False
        for ln in lines:
            if ln.startswith("worktree "): rp = ln[9:].strip()
            elif ln.startswith("HEAD "): sha = "" if (h := ln[5:].strip()) == _ZERO_SHA else h
            elif ln.startswith("branch "): ref = ln[7:].strip(); branch = ref[11:] if ref.startswith("refs/heads/") else ref
            elif ln == "detached": detached = True
            elif ln == "locked" or ln.startswith("locked "): locked = True
            elif ln == "prunable" or ln.startswith("prunable "): prunable = True
        if not rp: continue
        wt_id = "wt_primary" if idx == 0 else f"wt_{hashlib.sha1(rp.encode('utf-8')).hexdigest()[:8]}"
        wt_p, accessible = Path(rp), _is_worktree_accessible(Path(rp), allowed_dirs=allowed_dirs)
        uncommitted, numstat = {"staged_count": 0, "modified_count": 0, "untracked_count": 0, "conflicted_count": 0, "dirty_files_total": 0}, {"added": 0, "deleted": 0}
        if accessible:
            paths_by_id[wt_id] = wt_p
            if (st := run_git_readonly(wt_p, ["status", "--porcelain=v1", "-z"], timeout=1.5))[0] == 0: uncommitted = _parse_status_z(st[1])
            df = df if (df := run_git_readonly(wt_p, ["diff", "--numstat", "HEAD"], timeout=1.5))[0] == 0 else run_git_readonly(wt_p, ["diff", "--cached", "--numstat"], timeout=1.5)
            if df[0] == 0: add_n, del_n, _ = _sum_numstat_lines(df[1]); numstat = {"added": add_n, "deleted": del_n}
        public_list.append({"worktree_id": wt_id, "label": branch or wt_p.name or wt_id, "display_path": scrub_home_paths(rp), "branch": branch, "ref": ref, "head_sha": sha, "short_sha": sha[:8] if sha else "", "detached": detached, "is_primary": idx == 0, "accessible": accessible, "locked": locked, "prunable": prunable, "uncommitted": uncommitted, "numstat": numstat})
    return public_list, paths_by_id

def list_repo_worktrees(repo_root: Path) -> list[dict[str, Any]]:
    """List primary and linked git worktrees with home-scrubbed paths and dirty stats."""
    return _scan_worktrees_internal(repo_root)[0]

def _rev_list_counts(repo_root: Path, left_ref: str, right_ref: str) -> tuple[int, int]:
    rc, out, _, _ = run_git_readonly(repo_root, ["rev-list", "--left-right", "--count", f"{left_ref}...{right_ref}"], timeout=1.2)
    parts = out.strip().split() if rc == 0 else []
    return (int(parts[0]), int(parts[1])) if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit() else (0, 0)

def _collect_branches(repo_root: Path, *, base_branch: str, include_remotes: bool, head_branch: str, unborn: bool) -> tuple[str, str, list[dict[str, Any]]]:
    patterns = ["refs/heads", "refs/remotes"] if include_remotes else ["refs/heads"]
    rc, out, _, _ = run_git_readonly(repo_root, ["for-each-ref", "--format=%(refname)\x1f%(refname:short)\x1f%(objectname)\x1f%(upstream:short)\x1f%(symref)\x1f%(creatordate:iso-strict)", *patterns], timeout=1.5)
    rows, local_names, remote_names = [], [], []
    for line in (out.splitlines() if rc == 0 else ()):
        if len(parts := line.split("\x1f")) < 6 or parts[4] or parts[1].endswith("/HEAD"): continue
        refname, short, sha, upstream, _, created_at = parts[:6]
        kind = "local" if refname.startswith("refs/heads/") else "remote"
        (local_names if kind == "local" else remote_names).append(short)
        rows.append({"ref": refname, "name": short, "kind": kind, "sha": sha, "short_sha": sha[:8], "upstream": upstream, "authored_at": created_at})
    cand_def = _git_line(repo_root, ["symbolic-ref", "--short", "refs/remotes/origin/HEAD"], timeout=1.0).split("/", 1)[-1]
    default_branch = cand_def if (cand_def in local_names or f"origin/{cand_def}" in remote_names) else next((c for c in ("main", "master", "develop") if c in local_names), head_branch or (local_names[0] if local_names else "main"))
    eff_base = validate_git_ref(base_branch) if base_branch else ("develop" if "develop" in local_names else default_branch)
    base_cmp = eff_base if (not unborn and (eff_base in local_names or eff_base in remote_names)) else ""
    lane_map: dict[str, int] = {default_branch: 0, f"origin/{default_branch}": 0}
    if eff_base != default_branch: lane_map[eff_base] = lane_map[f"origin/{eff_base}"] = 1
    next_lane = 2 if eff_base != default_branch else 1
    for name in ([head_branch] if head_branch in local_names else []) + sorted(n for n in local_names if n != head_branch):
        if name not in lane_map: lane_map[name] = next_lane; next_lane += 1
    for name in sorted(remote_names):
        if name not in lane_map: lane_map[name] = lane_map.get(name.split("/", 1)[-1], next_lane); next_lane += int(lane_map[name] == next_lane)
    for idx, b in enumerate(rows):
        bn = b["name"]
        b["lane"], b["is_head"] = lane_map.get(bn, 0), b["kind"] == "local" and bn == head_branch
        b["is_default"], b["is_base"] = bn in (default_branch, f"origin/{default_branch}"), bn in (eff_base, f"origin/{eff_base}")
        beh, ahd = _rev_list_counts(repo_root, base_cmp, b["ref"]) if (base_cmp and bn != base_cmp and idx < 40) else (0, 0)
        ubeh, uahd = _rev_list_counts(repo_root, b["upstream"], b["ref"]) if (not unborn and b["upstream"] and idx < 40) else (0, 0)
        b["ahead_vs_base"], b["behind_vs_base"], b["ahead_vs_upstream"], b["behind_vs_upstream"] = ahd, beh, uahd, ubeh
    return default_branch, eff_base, rows

def _author_initials(name: str) -> str:
    tokens = [t for t in re.split(r"[\s._-]+", (name or "").strip()) if t]
    return "??" if not tokens else (tokens[0][0] + (tokens[-1][0] if len(tokens) > 1 else (tokens[0][1] if len(tokens[0]) > 1 else ""))).upper()

def _resolve_worktree_git_author(scan_root: Path, commits: list[dict[str, Any]]) -> dict[str, str]:
    if aname := _git_line(scan_root, ["config", "--get", "user.name"], timeout=0.6):
        email = _git_line(scan_root, ["config", "--get", "user.email"], timeout=0.6)
        return {"name": aname, "initials": _author_initials(aname), "handle_hash": hashlib.sha256(email.lower().encode("utf-8")).hexdigest()[:12] if email else ""}
    return dict(commits[0]["author"]) if commits and isinstance(commits[0].get("author"), dict) else {"name": "Local Worktree", "initials": "", "handle_hash": ""}

def _parse_git_log_commits(repo_root: Path, *, limit: int, include_remotes: bool, branch_lanes: dict[str, int], head_branch: str) -> list[dict[str, Any]]:
    scope_args = ["--branches", "--tags", "HEAD"] + (["--remotes"] if include_remotes else [])
    fmt = "--format=%x1e%H%x1f%P%x1f%an%x1f%ae%x1f%aI%x1f%D%x1f%s%x1f%(trailers:unfold,separator=%x1c)%x1d"
    rc, out, _, _ = run_git_readonly(repo_root, ["log", "--date-order", "--numstat", f"-n{limit}", fmt, *scope_args], timeout=2.5)
    if rc != 0 or not out: return []
    commits, sha_lane = [], {}
    for rec in out.split("\x1e"):
        if not rec.strip(): continue
        hdr, _, num_raw = rec.partition("\x1d")
        if len(f := hdr.split("\x1f")) < 8: continue
        sha, parents_s, aname, aemail, aiso, decos, subj, trailers = f[:8]
        parents, refs = [p for p in parents_s.split() if p], [r.strip() for r in decos.split(",") if r.strip()]
        hint, lane = "", sha_lane.get(sha)
        for r in refs:
            clean_r = r.split("->", 1)[-1].strip() if "->" in r else r.replace("tag:", "").strip()
            if not hint and not r.startswith("tag:"): hint = clean_r
            if lane is None and clean_r in branch_lanes: lane = branch_lanes[clean_r]
        lane = branch_lanes.get(head_branch, 0) if lane is None else lane
        if parents and parents[0] not in sha_lane: sha_lane[parents[0]] = lane
        added, deleted, files_changed = _sum_numstat_lines(num_raw)
        ahash = hashlib.sha256(aemail.strip().lower().encode("utf-8")).hexdigest()[:12] if aemail.strip() else ""
        commits.append({"sha": sha, "short_sha": sha[:8], "parents": parents, "is_merge": len(parents) > 1, "lane": lane, "branch_hint": hint, "refs": refs, "subject": scrub_home_paths(subj.strip()), "authored_at": aiso.strip(), "author": {"name": aname.strip(), "initials": _author_initials(aname), "handle_hash": ahash}, "trailers_raw": trailers.strip(), "added": added, "deleted": deleted, "files_changed": files_changed})
    return commits

def scan_repo_topology(repo_root: Path, *, base_branch: str = "", include_remotes: bool = True, limit: int = 60, worktree_id: str = "", repo_meta: dict[str, Any] | None = None) -> dict[str, Any]:
    """Scan branches, worktrees, commit DAG, uncommitted tips, and graph edges."""
    eff_limit = max(1, min(int(limit or 60), 120))
    worktrees, wt_paths = _scan_worktrees_internal(repo_root)
    if worktree_id and worktree_id not in wt_paths: raise ValueError(f"Unknown worktree_id: {worktree_id}")
    scan_root = wt_paths[worktree_id] if worktree_id else repo_root
    head_sha = _git_line(scan_root, ["rev-parse", "--verify", "HEAD"], timeout=1.0)
    unborn, head_branch = not head_sha, _git_line(scan_root, ["symbolic-ref", "--short", "HEAD"], timeout=1.0)
    default_branch, eff_base, branches = _collect_branches(scan_root, base_branch=base_branch, include_remotes=include_remotes, head_branch=head_branch, unborn=unborn)
    branch_lanes = {b["name"]: b["lane"] for b in branches}
    commits = [] if unborn else _parse_git_log_commits(scan_root, limit=eff_limit, include_remotes=include_remotes, branch_lanes=branch_lanes, head_branch=head_branch)
    wt_author = _resolve_worktree_git_author(scan_root, commits)
    uncommitted_nodes = [{"node_id": f"wt_tip:{wt['worktree_id']}", "worktree_id": wt["worktree_id"], "label": wt["label"], "branch": wt["branch"], "head_sha": wt["head_sha"], "lane": branch_lanes.get(wt["branch"], 0), "dirty_files_total": dt, "uncommitted": wt["uncommitted"], "numstat": wt["numstat"], "is_dirty": dt > 0, "author": wt_author} for wt in worktrees if wt["accessible"] and ((dt := int((wt.get("uncommitted") or {}).get("dirty_files_total") or 0)) > 0 or wt["is_primary"] or (worktree_id and wt["worktree_id"] == worktree_id))]
    edges = [*({"from": n["node_id"], "to": n["head_sha"], "kind": "uncommitted", "lane": n["lane"]} for n in uncommitted_nodes if n["head_sha"]), *({"from": c["sha"], "to": p, "kind": "merge_parent" if idx > 0 else "parent", "lane": c["lane"]} for c in commits for idx, p in enumerate(c["parents"]))]
    slug = slugify_token(repo_root.name, fallback="repo")
    safe_meta = dict(repo_meta) if isinstance(repo_meta, dict) else {"repo_id": f"ws:{slug}", "project_id": f"ws:{slug}", "project_name": repo_root.name, "slug": slug, "display_path": scrub_home_paths(str(repo_root)), "worktree_accessible": True, "parity_mode": "primary"}
    return {"repo": safe_meta, "unborn": unborn, "default_branch": default_branch, "base_branch": eff_base, "head_branch": head_branch, "head_sha": head_sha, "worktrees": worktrees, "branches": branches, "commits": commits, "uncommitted_nodes": uncommitted_nodes, "edges": edges, "limit": eff_limit, "scanned_at": datetime.now(timezone.utc).isoformat(), "cache": {"hit": False, "age_ms": 0}}

def clear_git_topology_cache() -> None:
    """Clear both topology graph and fast summary caches."""
    with _CACHE_LOCK: _TOPO_CACHE.clear(); _SUMMARY_CACHE.clear()

def _resolve_git_dir_fast(repo_root: Path, allowed_dirs: list[Path] | None = None) -> Path | None:
    try:
        if repo_root.is_symlink() or (repo_res := _safe_res(repo_root)) is None: return None
        if not _validate_dot_git(repo_res, allowed_dirs if allowed_dirs is not None else _allowed_repo_roots(repo_res))[0]: return None
        if (dg := repo_res / ".git").is_dir(): return dg
        return p.resolve() if (dg.is_file() and (p := _read_gitdir_target(repo_res, dg)) is not None and p.is_dir()) else None
    except (ValueError, PermissionError, OSError): return None
def _git_repo_signature(repo_root: Path, allowed_dirs: list[Path] | None = None) -> tuple[Any, ...]:
    """Return lightweight stat() signature across key .git metadata paths without subprocesses."""
    if (gdir := _resolve_git_dir_fast(repo_root, allowed_dirs=allowed_dirs)) is None: return ()
    def _st(n: str) -> Any:
        try: s = (gdir / n).stat(); return (s.st_mtime_ns, s.st_size)
        except OSError: return None
    return tuple(_st(n) for n in ("HEAD", "index", "packed-refs", "refs/heads", "worktrees"))

def get_repo_topology_cached(repo_root: Path, *, base_branch: str = "", include_remotes: bool = True, limit: int = 60, worktree_id: str = "", repo_meta: dict[str, Any] | None = None, ttl_s: float = 5.0) -> dict[str, Any]:
    """Return cached repository topology when TTL and .git stat signature match."""
    eff_limit = max(1, min(int(limit or 60), 120))
    ck, sig, now = (str(repo_root), base_branch.strip(), bool(include_remotes), eff_limit, worktree_id.strip()), _git_repo_signature(repo_root), time.monotonic()
    with _CACHE_LOCK:
        if (cached := _TOPO_CACHE.get(ck)) is not None and (now - cached[0]) <= ttl_s and cached[1] == sig:
            out = copy.deepcopy(cached[2]); out["cache"] = {"hit": True, "age_ms": int((now - cached[0]) * 1000)}; return out
    payload = scan_repo_topology(repo_root, base_branch=base_branch, include_remotes=include_remotes, limit=eff_limit, worktree_id=worktree_id, repo_meta=repo_meta)
    with _CACHE_LOCK:
        if len(_TOPO_CACHE) >= 64: _TOPO_CACHE.clear()
        _TOPO_CACHE[ck] = (now, sig, copy.deepcopy(payload))
    return payload
def _parse_porcelain_v2_branch(raw: str) -> dict[str, Any]:
    res = {"head_sha": "", "active_branch": "", "ahead": 0, "behind": 0, "dirty_count": 0, "staged_count": 0, "modified_count": 0, "untracked_count": 0}
    tokens, i = raw.split("\0"), 0
    while i < len(tokens):
        tok = tokens[i]; i += 1
        if not tok: continue
        if tok.startswith("# branch.oid "): oid = tok[13:].strip(); res["head_sha"] = "" if oid in ("", "(initial)") else oid
        elif tok.startswith("# branch.head "): hb = tok[14:].strip(); res["active_branch"] = "HEAD" if hb == "(detached)" else hb
        elif tok.startswith("# branch.ab ") and len(pts := tok[12:].strip().split()) >= 2:
            res["ahead"], res["behind"] = (int(a) if (a := pts[0].lstrip("+")).isdigit() else 0), (int(b) if (b := pts[1].lstrip("-")).isdigit() else 0)
        elif tok.startswith(("# ", "! ")): continue
        elif tok.startswith("? "): res["dirty_count"] += 1; res["untracked_count"] += 1
        elif tok.startswith(("1 ", "2 ", "u ")):
            if tok.startswith("2 "): i += 1
            res["dirty_count"] += 1
            if len(tok) >= 4 and not tok.startswith("u "): res["staged_count"] += int(tok[2] != "."); res["modified_count"] += int(tok[3] != ".")
    return res

def summarize_project_git_cached(ws_paths: list[str] | tuple[str, ...], *, project_slug: str = "", project_id: str = "", active_sessions_count: int = 0, max_stale_s: float = 15.0) -> dict[str, Any]:
    """Return ultra-fast cached git rollup summary without running git log or diffs."""
    forbidden = _forbidden_roots()
    cand_roots = [res for raw_ws in (ws_paths or ()) if raw_ws and not (p := Path(str(raw_ws).replace("file://", "").strip()).expanduser()).is_symlink() and p.is_dir() and (res := _safe_res(p)) is not None and res not in forbidden]
    repo_root, gdir, eff_allowed = next(((res, gd, eff) for res in cand_roots if (gd := _resolve_git_dir_fast(res, allowed_dirs=(eff := _allowed_repo_roots(res, cand_roots)))) is not None), (None, None, []))
    if repo_root is None or gdir is None: return {**_EMPTY_SUMMARY, "active_sessions_count": int(active_sessions_count or 0)}
    ck, sig, now = (str(repo_root), project_slug, project_id), _git_repo_signature(repo_root, allowed_dirs=eff_allowed), time.monotonic()
    with _CACHE_LOCK:
        if (cached := _SUMMARY_CACHE.get(ck)) is not None and (now - cached[0]) <= max_stale_s and cached[1] == sig:
            return {**cached[2], "active_sessions_count": int(active_sessions_count or 0)}
    s_rc, s_out, _, _ = run_git_readonly(repo_root, ["status", "--porcelain=v2", "-z", "--branch"], timeout=1.2)
    if s_rc != 0: return {**_EMPTY_SUMMARY, "active_sessions_count": int(active_sessions_count or 0)}
    parsed = _parse_porcelain_v2_branch(s_out)
    r_rc, r_out, _, _ = run_git_readonly(repo_root, ["for-each-ref", "--format=%(refname)%09%(authordate:iso-strict)%09%(HEAD)%09%(objectname)", "refs/heads"], timeout=1.0)
    lines = [ln for ln in (r_out.splitlines() if r_rc == 0 else ()) if ln.strip()]
    head_at = next((pts[1].strip() for ln in lines if len(pts := ln.split("\t")) >= 3 and pts[2].strip() == "*"), "")
    head_sha = parsed["head_sha"] or _git_line(repo_root, ["rev-parse", "--verify", "HEAD"], timeout=1.0)
    if not head_sha and lines:
        head_sha = next((pts[3].strip() for ln in lines if len(pts := ln.split("\t")) >= 4 and pts[2].strip() == "*" and pts[3].strip()), "") or next((pts[3].strip() for ln in lines if len(pts := ln.split("\t")) >= 4 and pts[3].strip()), "")
    if not head_sha: head_sha = next((ln.strip() for ln in _git_line(repo_root, ["show-ref", "--heads", "-s"], timeout=0.8).splitlines() if ln.strip()), "")
    if head_sha and not head_at: head_at = _git_line(repo_root, ["show", "-s", "--format=%aI", head_sha], timeout=1.0)
    wt_dir = gdir / "worktrees"
    worktree_count = 1 if ((repo_root / ".git").is_dir() and not (wt_dir.is_dir() and any(wt_dir.iterdir()))) else (sum(1 for ln in w[1].splitlines() if ln.startswith("worktree ")) if (w := run_git_readonly(repo_root, ["worktree", "list", "--porcelain"], timeout=1.0))[0] == 0 else 1)
    summary = {"available": True, "unborn": not bool(head_sha) and not bool(lines), "active_branch": parsed["active_branch"], "dirty_count": parsed["dirty_count"], "staged_count": parsed["staged_count"], "modified_count": parsed["modified_count"], "untracked_count": parsed["untracked_count"], "branch_count": len(lines), "worktree_count": worktree_count, "ahead": parsed["ahead"], "behind": parsed["behind"], "head_sha": head_sha, "short_sha": head_sha[:7] if head_sha else "", "head_at": head_at, "active_sessions_count": int(active_sessions_count or 0)}
    with _CACHE_LOCK:
        if len(_SUMMARY_CACHE) >= 512: _SUMMARY_CACHE.clear()
        _SUMMARY_CACHE[ck] = (now, sig, dict(summary))
    return summary

def merge_git_summaries(summaries: list[dict[str, Any] | None]) -> dict[str, Any]:
    """Merge multiple project git summaries into an aggregate rollup summary."""
    avail = [s for s in (summaries or ()) if isinstance(s, dict) and s.get("available")]
    if not avail: return {**_EMPTY_SUMMARY, "repo_count": 0, "dirty_repo_count": 0, "active_repo_count": 0}
    def _is_sub(s: dict[str, Any]) -> bool: return (rc := int(s.get("repo_count") or 0)) > 1 or ("repo_count" in s and "dirty_repo_count" in s and rc > 0)
    repo_total = sum((rc if (rc := int(s.get("repo_count") or 0)) > 0 else 1) for s in avail)
    dirty_repos = sum(int(s.get("dirty_repo_count") or 0) if _is_sub(s) else int(int(s.get("dirty_count") or 0) > 0) for s in avail)
    active_repos = sum(int(s.get("active_repo_count") if s.get("active_repo_count") is not None else s.get("dirty_repo_count") or 0) if _is_sub(s) else int(int(s.get("dirty_count") or 0) > 0 or int(s.get("active_sessions_count") or 0) > 0) for s in avail)
    return {**_EMPTY_SUMMARY, "available": True, "unborn": all(bool(s.get("unborn")) for s in avail), "repo_count": repo_total, "dirty_repo_count": dirty_repos, "active_repo_count": active_repos, **{k: sum(int(s.get(k) or 0) for s in avail) for k in ("dirty_count", "staged_count", "modified_count", "untracked_count", "branch_count", "worktree_count", "ahead", "behind", "active_sessions_count")}, "head_at": max((str(s.get("head_at") or "") for s in avail), default="")}

def compute_registered_git_rollup(repos: list[dict[str, Any]], *, bg_dir: Path | None = None, write_cache: bool = True) -> dict[str, Any]:
    """Compute aggregate rollup across registered primary repos and optionally atomically cache it."""
    reg_repos: list[dict[str, Any]] = []; seen: set[tuple[str, str]] = set()
    for r in (repos or ()):
        if not isinstance(r, dict) or r.get("is_registered") is False or str(r.get("project_id") or "").startswith("ws:"): continue
        dk = (str(r.get("project_id") or "").strip().lower(), str(r.get("slug") or r.get("repo_id") or "").strip().lower())
        if any(dk) and (dk in seen or seen.add(dk)): continue
        reg_repos.append(r)
    rollup = merge_git_summaries([s for r in reg_repos if isinstance(s := (r.get("summary") if isinstance(r.get("summary"), dict) else r), dict) and s.get("available")])
    rollup["registered_repo_count"] = len(reg_repos)
    for k in ("active_repo_count", "dirty_repo_count", "repo_count"): rollup[k] = int(rollup.get(k) or 0)
    if write_cache and bg_dir is not None:
        cdir = Path(bg_dir); cpath = cdir / "git_registered_rollup_cache.json"; tpath = cdir / f".git_reg_rollup.{os.getpid()}.{threading.get_ident()}.tmp"
        slim = {**{k: rollup[k] for k in ("repo_count", "registered_repo_count", "dirty_repo_count", "active_repo_count")}, "available": bool(rollup.get("available")), "dirty_count": int(rollup.get("dirty_count") or 0), "active_sessions_count": int(rollup.get("active_sessions_count") or 0), "head_at": str(rollup.get("head_at") or ""), "cached_at": datetime.now(timezone.utc).isoformat()}
        try:
            cdir.mkdir(parents=True, exist_ok=True); tpath.write_text(json.dumps(slim, separators=(",", ":")), encoding="utf-8")
            os.chmod(tpath, 0o600); os.replace(tpath, cpath)
        except OSError:
            try: tpath.unlink(missing_ok=True)
            except OSError: pass
    return rollup

def read_cached_registered_git_rollup(bg_dir: Path | None = None) -> dict[str, Any] | None:
    """Non-blocking read of the slim registered git rollup cache JSON, or None if missing/invalid."""
    try:
        base_dir = Path(bg_dir) if bg_dir is not None else (Path(cfg.AGY_BG_DIR) if getattr(cfg, "AGY_BG_DIR", None) else None)
        if base_dir is None: return None
        data = json.loads((base_dir / "git_registered_rollup_cache.json").read_text(encoding="utf-8"))
        return data if isinstance(data, dict) and "repo_count" in data else None
    except (OSError, ValueError): return None
def _norm_git_url(raw: str) -> str:
    if not (u := (raw or "").strip().rstrip("/")): return ""
    if "://" in u:
        p = urllib.parse.urlsplit(u)
        try: port = f":{p.port}" if p.port else ""
        except ValueError: port = ""
        u = f"{f'[{p.hostname}]' if (p.hostname and ':' in p.hostname) else (p.hostname or '')}{port}{p.path}"
    else:
        u = u.rsplit("@", 1)[1] if "@" in u else u
        u = u.replace(":", "/", 1) if ":" in u.split("/", 1)[0] else u
    return (u[:-4] if (u := u.rstrip("/")).lower().endswith(".git") else u).lower()
def _repo_identity_key(repo_root: Path, meta: dict[str, Any]) -> tuple[str, tuple[int, int] | None, str, str, str, str]:
    """Return lightweight identity signature (realpath, dev_ino, root_commit, origin, head_sha, branch)."""
    real = os.path.realpath(repo_root)
    try: st = os.stat(real); dev_ino: tuple[int, int] | None = (st.st_dev, st.st_ino)
    except OSError: dev_ino = None
    root_sha = ",".join(sorted(_git_line(repo_root, ["rev-list", "--max-parents=0", "HEAD"]).split()))
    origin = _norm_git_url(_git_line(repo_root, ["config", "--get", "remote.origin.url"]))
    summ = meta.get("summary") if isinstance(meta.get("summary"), dict) else {}
    head_sha = str(summ.get("head_sha") or "").strip() or (_git_line(repo_root, ["rev-parse", "--verify", "HEAD"]) if root_sha else "")
    branch = str(summ.get("active_branch") or "").strip() or _git_line(repo_root, ["symbolic-ref", "--short", "HEAD"])
    return (real, dev_ino, root_sha, origin, head_sha, branch)

def discover_registered_repos(*, projects_map: dict[str, Any] | None = None, groups: dict[str, Any] | None = None, include_summaries: bool = True, include_pillars: bool = True) -> list[dict[str, Any]]:
    """Discover non-archived registered projects and pillar git repositories."""
    pmap, gdoc = _get_projects_and_groups(projects_map, groups)
    reg_entries, forbidden, repos = _build_registered_entries(pmap, gdoc), _forbidden_roots(), []
    seen_roots: set[Path] = set(); seen_reals: set[str] = set(); seen_inodes: set[tuple[int, int]] = set(); reg_origins: set[tuple[str, str]] = set(); reg_heads: set[tuple[str, str]] = set(); reg_full: set[tuple[str, str, str, str]] = set()
    def _try_add(cand_path: Path, ent: dict[str, Any] | None, *, is_src_root: bool = False) -> None:
        if cand_path.is_symlink() or not cand_path.is_dir() or is_archived_workspace_path(str(cand_path)) or (res := _safe_res(cand_path)) is None or res in forbidden or res in seen_roots: return
        try: _, meta = resolve_safe_git_repo(str(res), projects_map=pmap, groups=gdoc)
        except (ValueError, PermissionError, OSError): return
        if include_pillars: real, dev_ino, root_sha, origin, head_sha, branch = _repo_identity_key(res, meta)
        else:
            real, root_sha, origin, head_sha, branch = os.path.realpath(res), "", "", "", ""
            try: st = os.stat(real); dev_ino: tuple[int, int] | None = (st.st_dev, st.st_ino)
            except OSError: dev_ino = None
        if real in seen_reals or (dev_ino is not None and dev_ino in seen_inodes): return
        if include_pillars and str(meta.get("project_id") or "").startswith("ws:"):
            if is_src_root and ((origin and root_sha and (origin, root_sha) in reg_origins) or (root_sha and head_sha and (root_sha, head_sha) in reg_heads)): return
            if not is_src_root and root_sha and head_sha and (root_sha, origin, head_sha, branch) in reg_full:
                rc, st_out, _, timed_out = run_git_readonly(res, ["status", "--porcelain=v1", "-z"], timeout=0.8)
                if rc == 0 and not timed_out and not st_out.strip(): return
        seen_roots.add(res); seen_reals.add(real); dev_ino is not None and seen_inodes.add(dev_ino)
        if include_pillars and not str(meta.get("project_id") or "").startswith("ws:"):
            if origin and root_sha: reg_origins.add((origin, root_sha))
            if root_sha and head_sha: reg_heads.add((root_sha, head_sha)); reg_full.add((root_sha, origin, head_sha, branch))
        if include_summaries: meta["summary"] = summarize_project_git_cached([str(res)], project_slug=meta["slug"], project_id=meta["project_id"])
        meta["is_registered"] = bool(not str(meta["project_id"]).startswith("ws:"))
        repos.append(meta)
    for ent in reg_entries:
        for ws in ent["workspace_paths"]: _try_add(Path(ws).expanduser(), ent)
    if include_pillars:
        if (src_root := resolve_source_repo_root(__file__)) is not None: _try_add(src_root, None, is_src_root=True)
        for child in (c for p in _allowed_pillar_roots() if p.is_dir() for c in sorted(p.iterdir(), key=lambda x: x.name.lower())): _try_add(child, None)
    return sorted(repos, key=lambda r: (0 if not str(r["project_id"]).startswith("ws:") else 1, str(r["slug"]).lower()))
