"""Companion module for advanced Gemini Notebook & Gemini Tasks workflows.

Provides:
1. Incremental Walkthrough & Plan export (`export_notebook_bundle`) for Google Drive / Gemini Notebook sync without duplicate write loops.
2. Single-turn multi-repository Git drift auditing (`inspect_multi_repo_drift`) for scheduled Gemini Tasks.
3. Split-trust quarantine handoff staging (`stage_quarantine_handoff`) for unattended scheduled runs when opted in via `AG_BRIDGE_ALLOW_LOCKED_STAGING=true`.
"""

from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
from typing import Any

from agy_nexus import session_leases
from agy_nexus.config import get_workspace_pillar_roots
from agy_nexus.handoff_queue_store import _strip_ws_uri
from agy_nexus.hygiene import scrub_nxl_text
from agy_nexus.lease_policy import canonical_project_matches


def _slugify(value: str, fallback: str = "session", max_len: int = 36) -> str:
    """Convert arbitrary title or project string into a filesystem-safe lowercase slug."""
    cleaned = re.sub(r"[^a-z0-9]+", "-", (value or "").lower()).strip("-")
    if not cleaned:
        return fallback
    return cleaned[:max_len].rstrip("-") or fallback


def _pid_matches_target(cand_pid: str, target_pid: str, target_pname: str = "") -> bool:
    """Return True if non-empty `cand_pid` matches `target_pid` directly or canonically."""
    if not cand_pid or not target_pid:
        return False
    return bool(
        cand_pid == target_pid
        or canonical_project_matches(cand_pid, target_pid, target_pname)
        or canonical_project_matches(target_pid, cand_pid)
    )


def _load_notebook_session_meta(
    db_file: Path, projects_map: dict[str, dict[str, Any]], limit: int,
    project_id: str = "",
) -> dict[str, dict[str, Any]]:
    meta_by_id: dict[str, dict[str, Any]] = {}
    if not db_file.is_file():
        return meta_by_id
    target_pid = (project_id or "").strip()
    target_pname = str(projects_map.get(target_pid, {}).get("name") or "") if target_pid else ""
    try:
        with closing(sqlite3.connect(f"file:{db_file}?mode=ro", uri=True)) as con:
            if target_pid and target_pid in projects_map:
                rows = con.execute(
                    "SELECT conversation_id, title, step_count, last_modified_time, workspace_uris, project_id "
                    "FROM conversation_summaries "
                    "WHERE (parent_conversation_id IS NULL OR parent_conversation_id = '') "
                    "AND (project_id = ? OR project_id IS NULL OR project_id = '') "
                    "ORDER BY last_modified_time DESC LIMIT ?",
                    (target_pid, max(limit * 4, 120)),
                ).fetchall()
            else:
                rows = con.execute(
                    "SELECT conversation_id, title, step_count, last_modified_time, workspace_uris, project_id "
                    "FROM conversation_summaries WHERE parent_conversation_id IS NULL OR parent_conversation_id = '' "
                    "ORDER BY last_modified_time DESC LIMIT ?",
                    (max(limit * 6, 200) if target_pid else max(limit * 3, 60),),
                ).fetchall()
        for row in rows:
            cid, pid = str(row[0] or "").strip(), str(row[5] or "").strip()
            if not cid:
                continue
            first_u = ""
            try:
                uris = json.loads(str(row[4] or "[]"))
                if uris and isinstance(uris, list) and uris[0]:
                    first_u = _strip_ws_uri(str(uris[0]))
            except Exception:
                pass
            if not pid and first_u:
                for map_pid, map_info in projects_map.items():
                    ws_list = [stripped for p in (map_info.get("workspace_paths") or []) if p and (stripped := _strip_ws_uri(str(p)))]
                    if any(first_u == wp or first_u.startswith(wp.rstrip("/") + "/") for wp in ws_list):
                        pid = map_pid
                        break
            if target_pid and pid and not _pid_matches_target(pid, target_pid, target_pname):
                continue
            pname = projects_map.get(pid, {}).get("name", pid or "workspace")
            ws_name = Path(first_u).name if first_u else pname
            meta_by_id[cid] = {
                "title": str(row[1] or cid), "step_count": int(row[2] or 0),
                "last_modified": str(row[3] or ""), "project_id": pid,
                "project_name": pname, "workspace_name": ws_name,
            }
    except Exception:
        pass
    return meta_by_id


def _sync_notebook_markdown_file(
    sdir: Path, export_root: Path, meta: dict[str, Any], dry_run: bool,
) -> tuple[str, dict[str, Any]]:
    cid = sdir.name
    walk_path, plan_path = sdir / "walkthrough.md", sdir / "implementation_plan.md"
    walk_text = walk_path.read_text(encoding="utf-8", errors="replace").strip() if walk_path.is_file() and walk_path.stat().st_size > 40 else ""
    plan_text = plan_path.read_text(encoding="utf-8", errors="replace").strip() if plan_path.is_file() and plan_path.stat().st_size > 40 else ""
    title = scrub_nxl_text(str(meta.get("title") or cid))
    ws_name = str(meta.get("workspace_name") or meta.get("project_name") or "workspace")
    last_mod = str(meta.get("last_modified") or "")
    date_prefix = last_mod[:10] if len(last_mod) >= 10 and last_mod[4:5] == "-" else datetime.fromtimestamp(sdir.stat().st_mtime, tz=timezone.utc).strftime("%Y-%m-%d")
    fname = f"{date_prefix}_{_slugify(ws_name, 'repo', 20)}_{_slugify(title, 'session', 32)}_{cid[:8]}.md"
    target_path = export_root / fname
    sections = [
        f"# {title}", "", f"- **Session ID**: `{cid}`", f"- **Repository / Project**: `{ws_name}`",
        f"- **Date**: `{date_prefix}`", f"- **Steps**: `{meta.get('step_count', 0)}`", "",
    ]
    if walk_text:
        sections.extend(["## Walkthrough & Verification Summary", "", walk_text, ""])
    if plan_text:
        sections.extend(["## Implementation Plan & Architecture", "", plan_text, ""])
    compiled_md = scrub_nxl_text("\n".join(sections).rstrip() + "\n")
    new_digest = hashlib.sha256(compiled_md.encode("utf-8")).hexdigest()
    state_label = "created"
    if target_path.is_file():
        try:
            old_digest = hashlib.sha256(target_path.read_bytes()).hexdigest()
        except Exception:
            old_digest = ""
        if old_digest == new_digest:
            state_label = "unchanged"
        else:
            if not dry_run:
                target_path.write_text(compiled_md, encoding="utf-8")
            state_label = "updated"
    elif not dry_run:
        target_path.write_text(compiled_md, encoding="utf-8")
    return state_label, {
        "file": fname, "conversation_id": cid, "title": title, "repository": ws_name,
        "sync_state": state_label, "bytes": len(compiled_md.encode("utf-8")),
    }


def export_notebook_bundle(
    brain_dir: Path, db_file: Path, bg_dir: Path, projects_map: dict[str, dict[str, Any]],
    limit: int = 25, dry_run: bool = False, project_id: str = "",
) -> dict[str, Any]:
    """Export completed session implementation_plan.md and walkthrough.md artifacts with SHA-256 deduplication."""
    export_root = Path(os.getenv("AGY_NOTEBOOK_EXPORT_DIR", str(bg_dir / "notebook_exports"))).expanduser()
    if not dry_run:
        export_root.mkdir(parents=True, exist_ok=True)
    target_pid = (project_id or "").strip()
    target_pname = str(projects_map.get(target_pid, {}).get("name") or "") if target_pid else ""
    meta_by_id = _load_notebook_session_meta(db_file, projects_map, limit, project_id=target_pid)
    counts = {"created": 0, "updated": 0, "unchanged": 0}
    exported_files: list[dict[str, Any]] = []
    if not brain_dir.is_dir():
        return {"export_dir": str(export_root), "dry_run": dry_run, "total_exported": 0, **counts, "files": []}
    candidate_dirs = sorted(
        [d for d in brain_dir.iterdir() if d.is_dir() and not d.name.startswith(".")],
        key=lambda p: p.stat().st_mtime if p.exists() else 0, reverse=True,
    )
    for sdir in candidate_dirs:
        if len(exported_files) >= limit:
            break
        if target_pid:
            s_meta = meta_by_id.get(sdir.name)
            db_pid = str(s_meta.get("project_id") or "").strip() if isinstance(s_meta, dict) else ""
            conv_pid, _, _ = session_leases.resolve_conv_project_and_workspace(sdir.name, "")
            eff_pid = conv_pid or db_pid
            if not _pid_matches_target(eff_pid, target_pid, target_pname):
                continue
        has_walk = (sdir / "walkthrough.md").is_file() and (sdir / "walkthrough.md").stat().st_size > 40
        has_plan = (sdir / "implementation_plan.md").is_file() and (sdir / "implementation_plan.md").stat().st_size > 40
        if not has_walk and not has_plan:
            continue
        state_label, rec = _sync_notebook_markdown_file(sdir, export_root, meta_by_id.get(sdir.name, {}), dry_run)
        counts[state_label] += 1
        exported_files.append(rec)
    return {"export_dir": str(export_root), "dry_run": dry_run, "total_exported": len(exported_files), **counts, "files": exported_files}

def inspect_multi_repo_drift(
    gitlab_dir: Path | None = None,
    data_dir: Path | None = None,
    workspace_override: str = "ALL",
    include_untracked: bool = True,
) -> dict[str, Any]:
    """Scan all (or comma-separated) local Git repositories in a single turn and return uncommitted drift status."""
    raw = (workspace_override or "ALL").strip()
    is_all = raw.upper() in ("ALL", "*", "ALL_REPOS")
    requested_names = {
        p.strip().lower().rstrip("/")
        for p in re.split(r"[,;]+", raw)
        if p.strip()
    }

    candidates: list[Path] = []
    seen_cands: set[Path] = set()
    search_dirs = list(get_workspace_pillar_roots())
    if gitlab_dir and gitlab_dir.is_dir() and gitlab_dir.resolve() not in search_dirs:
        search_dirs.append(gitlab_dir.resolve())
    gh_dir = gitlab_dir.parent / "github" if gitlab_dir else None
    if gh_dir and gh_dir.is_dir() and gh_dir.resolve() not in search_dirs:
        search_dirs.append(gh_dir.resolve())

    for host_dir in search_dirs:
        if host_dir.is_dir():
            for entry in sorted(host_dir.iterdir()):
                if entry.is_dir() and not entry.name.startswith(".") and (entry / ".git").exists():
                    res_e = entry.resolve()
                    if (is_all or entry.name.lower() in requested_names) and res_e not in seen_cands:
                        seen_cands.add(res_e)
                        candidates.append(entry)

    wt_root = (data_dir / "worktrees") if data_dir else None
    if wt_root and wt_root.is_dir():
        for proj_wt in sorted(wt_root.iterdir()):
            if proj_wt.is_dir() and not proj_wt.name.startswith("."):
                if is_all or proj_wt.name.lower() in requested_names:
                    sub_wts = sorted([d for d in proj_wt.iterdir() if d.is_dir()], key=lambda x: x.stat().st_mtime, reverse=True)
                    if sub_wts and sub_wts[0].resolve() not in seen_cands:
                        seen_cands.add(sub_wts[0].resolve())
                        candidates.append(sub_wts[0])

    repo_reports: list[dict[str, Any]] = []
    dirty_count = 0
    clean_count = 0

    for repo_path in candidates[:25]:
        try:
            br_proc = subprocess.run(
                ["git", "-c", "safe.directory=*", "rev-parse", "--abbrev-ref", "HEAD"],
                cwd=str(repo_path), capture_output=True, text=True, timeout=4, check=False,
            )
            if br_proc.returncode != 0:
                continue
            branch = br_proc.stdout.strip()
            st_proc = subprocess.run(
                ["git", "-c", "safe.directory=*", "status", "--short"],
                cwd=str(repo_path), capture_output=True, text=True, timeout=4, check=False,
            )
            status_lines = [l for l in st_proc.stdout.splitlines() if l.strip()]
            if not include_untracked:
                status_lines = [l for l in status_lines if not l.startswith("??")]
            is_dirty = len(status_lines) > 0
            if is_dirty:
                dirty_count += 1
            else:
                clean_count += 1

            stat_str = ""
            if is_dirty:
                stat_proc = subprocess.run(
                    ["git", "-c", "safe.directory=*", "diff", "--stat", "HEAD", "--"],
                    cwd=str(repo_path), capture_output=True, text=True, timeout=4, check=False,
                )
                stat_str = stat_proc.stdout.strip()[:400]

            repo_reports.append({
                "repository": repo_path.name,
                "path": str(repo_path),
                "branch": branch,
                "is_dirty": is_dirty,
                "changed_files_count": len(status_lines),
                "status_short": "\n".join(status_lines[:15]),
                "diff_stat": stat_str,
            })
        except Exception:
            continue

    # Sort dirty repositories first so drift stands out immediately
    repo_reports.sort(key=lambda r: (not r["is_dirty"], r["repository"]))
    return {
        "ok": True,
        "mode": "multi_repo_drift_audit",
        "scanned_repositories_count": len(repo_reports),
        "dirty_repositories_count": dirty_count,
        "clean_repositories_count": clean_count,
        "repositories": repo_reports,
    }

def stage_quarantine_handoff(
    bg_dir: Path,
    research_markdown: str,
    session_title: str = "",
    project_name: str = "",
    workspace_path: str = "",
) -> dict[str, Any]:
    """Stage an incoming unattended research brief into the quarantine folder while the deadbolt is locked."""
    q_dir = bg_dir / "quarantine_handoffs"
    q_dir.mkdir(parents=True, exist_ok=True)
    now_utc = datetime.now(timezone.utc)
    ts_iso = now_utc.isoformat()
    ts_slug = now_utc.strftime("%Y%m%d-%H%M%S")
    title_slug = _slugify(session_title or project_name or "scheduled-handoff", "handoff", 32)
    target_file = q_dir / f"{ts_slug}_{title_slug}.md"

    body = research_markdown.strip()
    content = (
        f"<!-- Unattended Quarantine Handoff (Staged While Locked) -->\n"
        f"<!-- Staged At: {ts_iso} | Title: {session_title} | Project: {project_name} | Workspace: {workspace_path} -->\n\n"
        f"{body}\n"
    )
    target_file.write_text(content, encoding="utf-8")
    (q_dir / "latest_quarantine_handoff.md").write_text(content, encoding="utf-8")
    return {
        "ok": True,
        "status": "QUARANTINE_STAGED",
        "locked": True,
        "resumed": False,
        "chars_written": len(body),
        "quarantine_file": str(target_file),
        "message": (
            "Unattended handoff safely staged in quarantine while deadbolt is locked. "
            "No live session files were modified and headless execution was not triggered."
        ),
    }
