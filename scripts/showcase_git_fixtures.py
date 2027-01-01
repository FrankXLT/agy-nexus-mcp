#!/usr/bin/env python3
"""Cohesive depersonalization and demo git fixtures for Wave 1D showcase export."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
import hashlib
import re
from typing import Any

_DEFAULT_SALT = b"agy-nexus-v323-public-showcase"
_ROLLOVER_SEAM_STEPS = 700
_STD_BRANCHES = frozenset({"main", "master", "develop", "dev", "staging", "release"})
_PARITY_MODES = frozenset({"primary", "worktree", "fallback", "none"})
_HOME_RE = re.compile(r"/(?:home|Users)/[A-Za-z0-9._-]+/")


def _iso_ago(hours: float) -> str:
    return (datetime.now(timezone.utc) - timedelta(hours=float(hours))).strftime("%Y-%m-%dT%H:%M:%SZ")


def resolve_showcase_anchor_date(today: date | None = None, *, min_days: int = 4) -> str:
    """Return prior month-end ISO date during early-month days (< min_days), else ''."""
    if today is None:
        try:
            from agy_nexus.telemetry_scanner import DISPLAY_TZ
            tz = DISPLAY_TZ
        except ImportError:
            tz = timezone.utc
        today = datetime.now(tz).date()
    if today.day < max(1, int(min_days)):
        return (today.replace(day=1) - timedelta(days=1)).isoformat()
    return ""


def _scrub(text: Any, dp: Any) -> str:
    raw = str(text or "").strip()
    if not raw: return ""
    out = dp.scrub_text(raw) if (dp is not None and hasattr(dp, "scrub_text")) else raw
    return _HOME_RE.sub("/home/dev/", out)


def _hash_sha(raw_sha: Any, dp: Any) -> str:
    s = str(raw_sha or "").strip()
    if not s: return ""
    if dp is not None and hasattr(dp, "sha_alias"): return str(dp.sha_alias(s))
    return hashlib.sha256(_DEFAULT_SALT + s.encode("utf-8")).hexdigest()[: len(s)]


def _safe_branch(raw_name: Any, dp: Any, *, is_public: bool, is_rollup: bool, wave_idx: int = 1, default_fb: str = "main") -> str:
    if is_rollup: return ""
    cleaned = _scrub(raw_name, dp)
    if not cleaned: return default_fb
    return cleaned if (is_public or cleaned in _STD_BRANCHES) else f"feat/wave-{wave_idx}"


def _clean_branch_chips(raw_chips: Any, dp: Any, *, is_public: bool, is_rollup: bool) -> list[Any]:
    if is_rollup or not isinstance(raw_chips, list): return []
    chips: list[Any] = []; seen: set[str] = set(); wave_idx = 1
    for item in raw_chips[:8]:
        if isinstance(item, str):
            name = _safe_branch(item, dp, is_public=is_public, is_rollup=False, wave_idx=wave_idx)
            if name not in _STD_BRANCHES and not is_public: wave_idx += 1
            if name and name not in seen: seen.add(name); chips.append(name)
        elif isinstance(item, dict):
            name = _safe_branch(item.get("name") or item.get("branch") or "", dp, is_public=is_public, is_rollup=False, wave_idx=wave_idx)
            if name not in _STD_BRANCHES and not is_public: wave_idx += 1
            if not name or name in seen: continue
            seen.add(name)
            chip: dict[str, Any] = {"name": name, "lane": int(item.get("lane") or 0)}
            for bk in ("is_active", "is_base", "is_release", "is_default", "is_head", "is_worktree", "is_remote"):
                if bk in item: chip[bk] = bool(item[bk])
            for ik in ("ahead", "behind"):
                if ik in item: chip[ik] = max(0, int(item[ik] or 0))
            if item.get("head_sha") or item.get("sha"): chip["head_sha"] = _hash_sha(item.get("head_sha") or item.get("sha"), dp)
            if item.get("remote_ref"): chip["remote_ref"] = f"origin/{name}"
            if item.get("tag") and (is_public or re.fullmatch(r"v?\d+\.\d+(?:\.\d+)?", str(item["tag"]).strip())): chip["tag"] = _scrub(item["tag"], dp)
            chips.append(chip)
    return chips


def depersonalize_git_summary(
    raw_summary: Any, dp: Any, *, slug: str = "", is_public: bool = False, is_rollup: bool = False,
) -> dict[str, Any]:
    """Normalize git_summary onto canonical git_topology fields for depersonalized snapshots."""
    raw = raw_summary if isinstance(raw_summary, dict) else {}
    raw_slug = slug or raw.get("repo_slug") or raw.get("repo_id") or ""
    eff_slug = "" if is_rollup else (str(dp.alias_repo(raw_slug)) if (dp is not None and hasattr(dp, "alias_repo") and not is_public) else _scrub(raw_slug, dp))
    head_sha = _hash_sha(raw.get("head_sha"), dp)
    latest_sha = _hash_sha(raw.get("latest_commit_sha") or raw.get("head_sha"), dp)
    avail = bool(raw.get("available", False))
    parity = str(raw.get("parity_mode") or ("primary" if avail else "none")).strip().lower()
    active_sess = raw.get("active_sessions_count") if raw.get("active_sessions_count") is not None else (raw.get("active_git_sessions_count") or 0)
    ahead = raw.get("ahead") if raw.get("ahead") is not None else (raw.get("ahead_count") or 0)
    behind = raw.get("behind") if raw.get("behind") is not None else (raw.get("behind_count") or 0)
    out: dict[str, Any] = {
        "available": avail, "unborn": bool(raw.get("unborn", False)), "repo_id": eff_slug, "repo_slug": eff_slug,
        "dirty_count": max(0, int(raw.get("dirty_count") or 0)), "staged_count": max(0, int(raw.get("staged_count") or 0)),
        "modified_count": max(0, int(raw.get("modified_count") or 0)), "untracked_count": max(0, int(raw.get("untracked_count") or 0)),
        "additions": max(0, int(raw.get("additions") or 0)), "deletions": max(0, int(raw.get("deletions") or 0)),
        "branch_count": max(0, int(raw.get("branch_count") or 0)), "worktree_count": max(0, int(raw.get("worktree_count") or 0)),
        "active_sessions_count": max(0, int(active_sess)), "ahead": max(0, int(ahead)), "behind": max(0, int(behind)),
        "default_branch": _safe_branch(raw.get("default_branch"), dp, is_public=is_public, is_rollup=is_rollup),
        "active_branch": _safe_branch(raw.get("active_branch"), dp, is_public=is_public, is_rollup=is_rollup),
        "detached": bool(raw.get("detached", False)), "worktree_accessible": bool(raw.get("worktree_accessible", avail)),
        "parity_mode": parity if parity in _PARITY_MODES else "primary",
        "head_sha": head_sha, "latest_commit_sha": latest_sha, "short_sha": head_sha[:7] if head_sha else "",
        "head_at": str(raw.get("head_at") or ""),
        "branch_chips": _clean_branch_chips(raw.get("branch_chips"), dp, is_public=is_public, is_rollup=is_rollup),
    }
    if is_rollup:
        out["repo_count"] = max(0, int(raw.get("repo_count") or 0))
        out["dirty_repo_count"] = max(0, int(raw.get("dirty_repo_count") or 0))
    return out


def _budget(used: int) -> dict[str, Any]:
    return {
        "steps": used, "rollover_seam_steps": _ROLLOVER_SEAM_STEPS,
        "budget_pct": round((used / float(_ROLLOVER_SEAM_STEPS)) * 100.0, 1),
        "at_risk": used >= 560,
        "health": "rollover_due" if used >= 700 else ("warning" if used >= 560 else "healthy"),
    }


def _author(name: str, initials: str) -> dict[str, str]:
    return {"name": name, "initials": initials, "handle_hash": hashlib.sha256(f"{initials}:{name}".lower().encode("utf-8")).hexdigest()[:12]}


def _mk_commit(sha: str, lane: int, branch: str, msg: str, ts: str, author: dict[str, str], *, parents: list[str] | None = None, tier: int = 3, source: str = "git_author", sid: str = "", hid: str = "", steps: int = 0, tools: int = 0, tokens: int = 0, cache: float = 0.0, model: str = "", model_label: str = "", split: tuple[float, float, float] = (0.0, 0.0, 0.0), status: str = "", add: int = 24, rem: int = 6, files: int = 2, wt_id: str = "", is_tip: bool = False, tag: str = "", remote_ref: str = "", trailers: dict[str, str] | None = None, wave: str = "") -> dict[str, Any]:
    out: dict[str, Any] = {
        "sha": sha, "short_sha": "working" if is_tip else sha[:7], "parents": parents or [], "lane": lane, "branch": branch,
        "message": msg, "subject": msg.splitlines()[0], "timestamp": ts, "authored_at": ts, "is_working_tip": is_tip,
        "author": author, "author_name": author["name"], "author_initials": author["initials"], "files_changed": files,
        "attribution_tier": tier, "attribution_source": source, "authored_added": add, "authored_deleted": rem, "added": add, "deleted": rem, "trailers": trailers or {},
        "attribution": {"tier": tier, "source": source, "actor_type": "collaborator_agent" if tier == 2 else ("local_agent" if tier == 1 else "human"), "conversation_id": sid, "handoff_id": hid, "wave_label": wave, "trailers": trailers or {}},
    }
    if tag: out["tag"] = tag
    if wt_id: out["worktree_id"] = wt_id
    if remote_ref: out["remote_ref"] = remote_ref
    if sid or tier == 1:
        out.update({"session_id": sid, "handoff_id": hid, "wave_label": wave, "steps": steps, "context_budget": _budget(steps), "tool_calls": tools, "tokens": tokens, "cache_hit_pct": cache, "dominant_model": model, "dominant_model_label": model_label or model, "quota_pool_split": {"google_pct": split[0], "partner_pct": split[1], "api_pct": split[2]}, "status": status or "COMPLETED"})
    return out


def _collabs_from_commits(commits: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_k: dict[str, dict[str, Any]] = {}; sids: dict[str, set[str]] = {}
    for c in commits:
        au = c.get("author") or {}; key = str(au.get("handle_hash") or au.get("name") or "")
        ent = by_k.setdefault(key, {**au, "commits": 0, "added": 0, "deleted": 0, "sessions_count": 0})
        ent["commits"] += 1; ent["added"] += int(c.get("added") or 0); ent["deleted"] += int(c.get("deleted") or 0)
        if sid := str(c.get("session_id") or ""): sids.setdefault(key, set()).add(sid)
    for k, ent in by_k.items(): ent["sessions_count"] = len(sids.get(k) or ())
    return sorted(by_k.values(), key=lambda r: (-r["commits"], -r["added"], r["name"].lower()))


def _build_branches_payload(repo: dict[str, Any], branches: list[dict[str, Any]], commits: list[dict[str, Any]], base_br: str) -> dict[str, Any]:
    br_out: list[dict[str, Any]] = []
    for b in branches:
        bc = [c for c in commits if c.get("branch") == b["name"]]
        tiers = {f"tier_{t}": sum(1 for c in bc if c.get("attribution_tier") == t) for t in (1, 2, 3)}
        by_sid: dict[str, list[dict[str, Any]]] = {}; hids: set[str] = set()
        for c in bc:
            if c.get("handoff_id"): hids.add(str(c["handoff_id"]))
            if sid := str(c.get("session_id") or ""): by_sid.setdefault(sid, []).append(c)
        sessions: list[dict[str, Any]] = []
        for sid, sc in by_sid.items():
            last = sc[-1]; add_s, del_s = sum(int(x.get("added") or 0) for x in sc), sum(int(x.get("deleted") or 0) for x in sc)
            sessions.append({
                "conversation_id": sid, "short_id": sid[:8], "steps": int(last.get("steps") or 0), "context_budget": last.get("context_budget") or _budget(0),
                "tool_calls": int(last.get("tool_calls") or 0), "tokens": int(last.get("tokens") or 0), "cache_hit_pct": float(last.get("cache_hit_pct") or 0.0),
                "dominant_model": str(last.get("dominant_model") or ""), "dominant_model_label": str(last.get("dominant_model_label") or last.get("dominant_model") or ""),
                "quota_pool_split": last.get("quota_pool_split") or {"google_pct": 0.0, "partner_pct": 0.0, "api_pct": 0.0},
                "status": str(last.get("status") or "COMPLETED"), "authored_added": add_s, "authored_deleted": del_s,
                "handoff_id": str(last.get("handoff_id") or ""), "wave_label": str(last.get("wave_label") or ""), "title": str(last.get("subject") or sid[:8]),
                "commits": len(sc), "added": add_s, "deleted": del_s, "tiers": sorted({int(x.get("attribution_tier") or 3) for x in sc}),
                "actor_type": str((last.get("attribution") or {}).get("actor_type") or "local_agent"),
            })
        t3_add = sum(int(c.get("added") or 0) for c in bc if not c.get("session_id"))
        t3_del = sum(int(c.get("deleted") or 0) for c in bc if not c.get("session_id"))
        active = [s for s in sessions if s["status"] not in ("RETIRED", "COMPLETED")]
        retired_cnt = sum(1 for s in sessions if s["status"] == "RETIRED")
        max_steps = max((s["steps"] for s in (active or sessions)), default=0)
        dom = (active or sessions)[0] if (active or sessions) else {}
        br_status = next((st for st in ("RUNNING", "IN_WORK", "STAGED", "IDLE") if any(s["status"] == st for s in sessions)), "RETIRED" if (retired_cnt and not active) else ("COMPLETED" if sessions else "IDLE"))
        effort = {
            "steps": sum(s["steps"] for s in sessions), "context_budget": _budget(max_steps),
            "tool_calls": sum(s["tool_calls"] for s in sessions), "tokens": sum(s["tokens"] for s in sessions),
            "cache_hit_pct": round(sum(s["cache_hit_pct"] for s in sessions) / len(sessions), 1) if sessions else 0.0,
            "dominant_model": str(dom.get("dominant_model") or ""), "dominant_model_label": str(dom.get("dominant_model_label") or ""),
            "quota_pool_split": dom.get("quota_pool_split") or {"google_pct": 0.0, "partner_pct": 0.0, "api_pct": 0.0},
            "authored_added": sum(s["authored_added"] for s in sessions) + t3_add, "authored_deleted": sum(s["authored_deleted"] for s in sessions) + t3_del,
            "session_count": len(sessions), "active_session_count": len(active), "retired_session_count": retired_cnt,
            "handoff_count": len(hids), "status": br_status,
        }
        br_out.append({**b, "commit_count": len(bc), "tier_counts": tiers, "unattributed_commits": tiers["tier_3"], "sessions": sessions, "collaborators": _collabs_from_commits(bc), "effort": effort})
    all_tiers = {f"tier_{t}": sum(1 for c in commits if c.get("attribution_tier") == t) for t in (1, 2, 3)}
    return {
        "ok": True, "demo": True, "repo_id": repo["repo_id"], "repo": repo, "base_branch": base_br, "active_branch": repo["active_branch"],
        "rollover_seam_steps": _ROLLOVER_SEAM_STEPS, "branches": br_out, "worktrees": repo["worktrees"],
        "collaborators": _collabs_from_commits(commits), "tier_counts": all_tiers, "unattributed_commits": all_tiers["tier_3"],
    }


def _status_payload(repo: dict[str, Any], wt_id: str, display_path: str, by_wt: dict[str, list[dict[str, Any]]]) -> dict[str, Any]:
    files = by_wt[wt_id]
    secs = {k: [f for f in files if f["section"] == k] for k in ("staged", "modified", "untracked", "conflicted")}
    wt_meta = next((w for w in repo.get("worktrees", []) if w.get("worktree_id") == wt_id), None)
    return {
        "ok": True, "demo": True, "accessible": True, "repo_id": repo["repo_id"], "repo": repo, "worktree_id": wt_id,
        "display_path": display_path, "worktree": wt_meta, **secs, "files": files, "by_worktree": by_wt, "truncated": False,
        "counts": {**{k: len(v) for k, v in secs.items()}, "total": len(files), "sensitive_redacted": sum(1 for f in files if f.get("is_sensitive")), "binary_files": sum(1 for f in files if f.get("is_binary"))},
    }


def _diff_payload(repo_id: str, wt_id: str, display_path: str, diff_text: str, files: list[dict[str, Any]], *, scope: str = "unstaged", path: str = "", commit: str = "", base: str = "", redacted: bool = False, redaction_reason: str = "", is_binary: bool = False, is_sensitive: bool = False, diffable: bool = True, secrets: int = 0) -> dict[str, Any]:
    lines = diff_text.splitlines(keepends=True) if diff_text else []
    out: dict[str, Any] = {
        "ok": True, "demo": True, "accessible": True, "repo_id": repo_id, "scope": scope, "path": path, "commit": commit, "base": base,
        "worktree_id": wt_id, "display_path": display_path, "redacted": redacted, "redaction_reason": redaction_reason, "is_binary": is_binary,
        "files": files, "offset_lines": 0, "max_lines": 300, "max_bytes": 32768, "total_lines": len(lines), "returned_lines": len(lines),
        "byte_length": len(diff_text.encode("utf-8")), "truncated": False, "next_offset_lines": None, "secrets_scrubbed": secrets, "diff_text": diff_text,
    }
    if is_sensitive: out["is_sensitive"] = True
    if not diffable: out["diffable"] = False
    return out


_USERS: dict[str, dict[str, str]] = {
    "ML": _author("Maya Lin", "ML"),
    "DP": _author("Devon Park", "DP"),
    "PN": _author("Priya Nair", "PN"),
    "SP": _author("Samira Patel", "SP"),
    "LV": _author("Leo Vance", "LV"),
}


def _mk_repo(slug: str, pname: str, head_sha: str, def_br: str, rel_br: str, tag: str, act_br: str, *, ahead: int = 0, behind: int = 0, dirty: int = 0, staged: int = 0, modified: int = 0, untracked: int = 0, conflicted: int = 0, add: int = 0, del_: int = 0, active_sess: int = 0, head_ago: float = 2.0, url: str = "", worktrees: list[dict[str, Any]], branches: list[dict[str, Any]]) -> dict[str, Any]:
    return {
        "repo_id": slug, "project_id": slug, "project_name": pname, "name": slug, "slug": slug, "repo_slug": slug,
        "repo_url": url, "display_path": f"/home/dev/agentic_workspace/projects/{slug}",
        "default_branch": def_br, "release_branch": rel_br, "release_tag": tag, "active_branch": act_br,
        "available": True, "unborn": False, "ahead": ahead, "behind": behind, "dirty_count": dirty,
        "staged_count": staged, "modified_count": modified, "untracked_count": untracked, "conflicted_count": conflicted,
        "additions": add, "deletions": del_, "branch_count": len(branches), "worktree_count": len(worktrees),
        "active_sessions_count": active_sess, "head_sha": head_sha, "short_sha": head_sha[:7],
        "latest_commit_sha": head_sha, "head_at": _iso_ago(head_ago), "detached": False,
        "worktree_accessible": True, "parity_mode": "primary", "worktrees": worktrees, "branch_chips": branches,
    }


def _agy_bundle(ver: str) -> dict[str, Any]:
    ml, dp_a = _USERS["ML"], _USERS["DP"]
    s60, s61, s59 = "e82b4d90-51a4-4c7e-b39f-8a62d1070160", "b61d90f3-3a8c-4b21-9e4d-7c30f58a0161", "c39f72e1-64b8-4d09-a2c5-9e81b4700204"
    wt_main = {"worktree_id": "wt_develop", "path": "/home/dev/agentic_workspace/projects/agy-nexus-mcp", "branch": "develop", "is_main": True, "dirty_count": 5, "session_id": s60, "handoff_id": "agy-nexus-mcp-60", "owner_name": "Maya Lin", "owner_initials": "ML"}
    wt_lanes = {"worktree_id": "wt_feat_lanes", "path": "/home/dev/.gemini/antigravity/worktrees/agy-nexus-mcp/feat-git-lanes", "branch": "feat/git-lanes", "is_main": False, "dirty_count": 3, "session_id": s61, "handoff_id": "agy-nexus-mcp-61", "owner_name": "Maya Lin", "owner_initials": "ML"}
    branches = [
        {"name": "main", "lane": 0, "tag": f"v{ver}", "is_release": True, "ahead": 0, "behind": 0, "head_sha": "a10c532e", "is_active": False, "is_worktree": False, "owner_initials": "ML"},
        {"name": "develop", "lane": 1, "is_base": True, "is_active": True, "ahead": 3, "behind": 0, "head_sha": "d40f91e2", "is_worktree": True, "worktree_id": "wt_develop", "has_working_tip": True, "owner_initials": "ML"},
        {"name": "feat/git-lanes", "lane": 2, "ahead": 2, "behind": 0, "head_sha": "f20b84c1", "is_active": False, "is_worktree": True, "worktree_id": "wt_feat_lanes", "session_id": s61, "handoff_id": "agy-nexus-mcp-61", "owner_name": "Maya Lin", "owner_initials": "ML"},
        {"name": "feat/collab-diff-pins", "lane": 3, "remote_ref": "origin/feat/collab-diff-pins", "is_remote": True, "ahead": 2, "behind": 1, "head_sha": "c30e71a8", "is_active": False, "is_worktree": False, "owner_name": "Devon Park", "owner_initials": "DP", "session_id": s59, "handoff_id": "agy-nexus-mcp-59"},
    ]
    commits = [
        _mk_commit("a10c532e", 0, "main", f"release: tag v{ver} showcase baseline", _iso_ago(52), ml, tag=f"v{ver}", add=38, rem=11),
        _mk_commit("d40a11b4", 1, "develop", "feat(quota): calibrate pool rollover telemetry", _iso_ago(30), ml, parents=["a10c532e"], tier=1, source="retired_sha", sid="f49e210a-7c3b-4a8e-91b2-5d04a8c30155", hid="agy-nexus-mcp-55", steps=682, tools=94, tokens=418200, cache=84.0, model="argon", model_label="Gemini 4 Argon", split=(72.0, 20.0, 8.0), status="RETIRED", add=184, rem=42, wave="Wave 1"),
        _mk_commit("d40f91e2", 1, "develop", "feat(adapter): isolate showcase git fixtures", _iso_ago(18), ml, parents=["d40a11b4"], tier=1, source="handoff_bounds", sid="a73c8b14-2e91-4f50-8d6a-3b19c04e0158", hid="agy-nexus-mcp-58", steps=415, tools=61, tokens=265400, cache=88.0, model="claude_sonnet_5_5", model_label="Claude Sonnet 5.5", split=(24.0, 68.0, 8.0), status="COMPLETED", add=142, rem=29, wave="Wave 1"),
        _mk_commit("wt_develop_tip", 1, "develop", "wip(develop): uncommitted lease scrubber & env guard", _iso_ago(0.25), ml, parents=["d40f91e2"], tier=1, source="active_worktree", sid=s60, hid="agy-nexus-mcp-60", steps=196, tools=28, tokens=118500, cache=91.0, model="carbon", model_label="Gemini 4 Carbon", split=(82.0, 12.0, 6.0), status="RUNNING", add=64, rem=12, files=5, wt_id="wt_develop", is_tip=True, wave="Wave 1A"),
        _mk_commit("f20b84c1", 2, "feat/git-lanes", "feat(git): bind 700-step session budget pills to nodes", _iso_ago(1.5), ml, parents=["d40f91e2"], tier=1, source="active_worktree", sid=s61, hid="agy-nexus-mcp-61", steps=348, tools=53, tokens=218900, cache=89.0, model="hydrogen", model_label="Gemini 4 Hydrogen", split=(80.0, 15.0, 5.0), status="IDLE", add=128, rem=19, files=3, wt_id="wt_feat_lanes", wave="Wave 1B"),
        _mk_commit("c30e71a8", 3, "feat/collab-diff-pins", f"feat(diff): persist collaborator pin comments\n\nAgy-Session: {s59}\nAgy-Handoff: agy-nexus-mcp-59", _iso_ago(3), dp_a, parents=["d40a11b4"], tier=2, source="git_trailers", sid=s59, hid="agy-nexus-mcp-59", steps=212, tools=34, tokens=138000, cache=85.5, model="claude_sonnet_5_5", model_label="Claude Sonnet 5.5", split=(18.0, 74.0, 8.0), status="COMPLETED", add=96, rem=14, files=3, remote_ref="origin/feat/collab-diff-pins", trailers={"Agy-Session": s59, "Agy-Handoff": "agy-nexus-mcp-59"}, wave="Wave 1C"),
    ]
    by_wt = {
        "wt_develop": [
            {"path": "web/v9/v9_demo_git.js", "status": "staged", "section": "staged", "added": 32, "deleted": 4, "diffable": True, "is_sensitive": False, "is_binary": False, "handoff_id": "agy-nexus-mcp-60"},
            {"path": "src/git_lease_scrubber.py", "status": "modified", "section": "modified", "added": 24, "deleted": 6, "diffable": True, "is_sensitive": False, "is_binary": False, "secrets_scrubbed": 2},
            {"path": "docs/assets/code-health-watchlist.png", "status": "modified", "section": "modified", "added": 0, "deleted": 0, "diffable": False, "is_sensitive": False, "is_binary": True},
            {"path": ".env.local", "status": "untracked", "section": "untracked", "added": 0, "deleted": 0, "diffable": False, "is_sensitive": True, "is_binary": False, "redacted": True, "redaction_reason": "sensitive_filename"},
            {"path": "web/v9/v9_git_panel.js", "status": "conflicted", "section": "conflicted", "added": 8, "deleted": 2, "diffable": True, "is_sensitive": False, "is_binary": False},
        ],
        "wt_feat_lanes": [
            {"path": "web/v9/v9_git_wave.js", "status": "staged", "section": "staged", "added": 88, "deleted": 12, "diffable": True, "is_sensitive": False, "is_binary": False, "handoff_id": "agy-nexus-mcp-61"},
            {"path": "web/v9/v9_git_wave.css", "status": "modified", "section": "modified", "added": 40, "deleted": 7, "diffable": True, "is_sensitive": False, "is_binary": False, "handoff_id": "agy-nexus-mcp-61"},
            {"path": "docs/assets/git-wave-preview.png", "status": "untracked", "section": "untracked", "added": 0, "deleted": 0, "diffable": False, "is_sensitive": False, "is_binary": True},
        ],
    }
    scrub_diff = "diff --git a/src/git_lease_scrubber.py b/src/git_lease_scrubber.py\n--- a/src/git_lease_scrubber.py\n+++ b/src/git_lease_scrubber.py\n@@ -14,3 +14,5 @@ def sanitize_git_header(headers: dict) -> dict:\n-    headers['X-Lease-Token'] = 'demo_raw_token'\n+    headers['X-Lease-Token'] = '[REDACTED_LEASE_TOKEN]'\n+    headers['Authorization'] = 'Bearer [REDACTED_SECRET]'\n     return headers"
    repo = _mk_repo(
        "agy-nexus-mcp", "AGY Nexus MCP", "d40f91e2", "develop", "main", f"v{ver}", "develop",
        ahead=3, dirty=5, staged=1, modified=2, untracked=1, conflicted=1, add=64, del_=12, active_sess=1, head_ago=0.25,
        url="https://github.com/FrankXLT/agy-nexus-mcp", worktrees=[wt_main, wt_lanes], branches=branches,
    )
    lanes = [{"id": 0, "name": "main", "label": f"main (v{ver})", "role": "release"}, {"id": 1, "name": "develop", "label": "develop", "role": "base"}, {"id": 2, "name": "feat/git-lanes", "label": "feat/git-lanes", "role": "worktree"}, {"id": 3, "name": "feat/collab-diff-pins", "label": "origin/feat/collab-diff-pins", "role": "remote"}]
    br_payload = _build_branches_payload(repo, branches, commits, "develop")
    topo = {"ok": True, "demo": True, "unborn": False, "repo": repo, "default_branch": "develop", "base_branch": "develop", "head_branch": "develop", "head_sha": "d40f91e2", "lanes": lanes, "branches": branches, "worktrees": [wt_main, wt_lanes], "commits": commits, "collaborators": br_payload["collaborators"], "attribution_summary": br_payload["tier_counts"]}
    dp_root = wt_main["path"]
    scrub_file = {"path": "src/git_lease_scrubber.py", "status": "modified", "added": 2, "deleted": 1, "is_binary": False, "is_sensitive": False, "redacted": True, "secrets_scrubbed": 2, "diff_text": scrub_diff}
    diffs = {
        "default_diff": _diff_payload("agy-nexus-mcp", "wt_develop", dp_root, scrub_diff, [scrub_file], redacted=True, secrets=2),
        "by_path": {
            "src/git_lease_scrubber.py": _diff_payload("agy-nexus-mcp", "wt_develop", dp_root, scrub_diff, [scrub_file], path="src/git_lease_scrubber.py", redacted=True, secrets=2),
            ".env.local": _diff_payload("agy-nexus-mcp", "wt_develop", dp_root, "", [{"path": ".env.local", "is_sensitive": True, "redacted": True, "is_binary": False, "diffable": False, "redaction_reason": "sensitive_filename"}], path=".env.local", redacted=True, redaction_reason="sensitive_filename", is_sensitive=True, diffable=False),
            "docs/assets/code-health-watchlist.png": _diff_payload("agy-nexus-mcp", "wt_develop", dp_root, "", [{"path": "docs/assets/code-health-watchlist.png", "is_sensitive": False, "redacted": False, "is_binary": True, "diffable": False}], path="docs/assets/code-health-watchlist.png", is_binary=True, diffable=False),
        },
    }
    return {"repo": repo, "topology": topo, "branches": br_payload, "status": _status_payload(repo, "wt_develop", dp_root, by_wt), "diffs": diffs}


_PROJECT_SPECS: tuple[tuple[Any, ...], ...] = (
    ("telemetry-ingestor", "Telemetry Ingestor", "1b0117e2", "v2.4.1", "main", "feat/batch-backpressure", 2, 0, 2, 1, 1, 48, 11, 0.4, "PN", "RUNNING", "src/ingestor/ring_buffer.py", "feat(ingest): bound ring buffer backpressure", "", (
        ("1b0117e2", 0, "main", "release: telemetry-ingestor v2.4.1", 42.0, "ML", "RETIRED", 540, 110, 28),
        ("1b04a9c3", 1, "develop", "perf(ingest): coalesce span batch writes", 11.0, "ML", "COMPLETED", 390, 92, 21),
        ("1b09e2d4", 2, "feat/batch-backpressure", "feat(ingest): emit queue high-watermark alerts", 2.2, "PN", "IDLE", 284, 68, 14),
    )),
    ("task-dispatcher", "Task Dispatcher", "6232c2ee", "v1.8.0", "main", "main", 0, 0, 0, 0, 0, 36, 9, 9.5, "SP", "COMPLETED", "src/dispatcher/lease.py", "feat(lease): enforce idempotent worker claim", "", (
        ("6232c2ee", 0, "main", "release: task-dispatcher v1.8.0", 28.0, "ML", "RETIRED", 480, 62, 18),
        ("6239b4a1", 1, "feat/lease-ttl", "fix(lease): align retry backoff jitter", 9.5, "SP", "COMPLETED", 210, 36, 9),
    )),
    ("edge-proxy-rs", "Edge Proxy", "4c489c5c", "v0.9.4", "main", "main", 1, 0, 0, 0, 0, 52, 14, 16.0, "LV", "IDLE", "src/proxy/upstream.rs", "feat(tls): rotate ALPN session tickets", "", (
        ("4c489c5c", 0, "main", "release: edge-proxy-rs v0.9.4", 64.0, "LV", "RETIRED", 590, 88, 22),
        ("4c4d10a2", 1, "feat/alpn-rotation", "perf(http3): zero-copy header framing", 16.0, "DP", "IDLE", 265, 52, 14),
    )),
    ("quiet-ui-skills", "Quiet UI Skills", "q140a11b", "v1.4.0", "main", "main", 1, 0, 0, 0, 0, 46, 11, 14.0, "DP", "COMPLETED", "tokens/surfaces.css", "feat(tokens): refine dark surface contrast", "https://github.com/FrankXLT/quiet-ui-skills", (
        ("q140a11b", 0, "main", "release: quiet-ui-skills v1.4.0", 48.0, "ML", "COMPLETED", 120, 18, 4),
        ("q141c20e", 1, "feat/token-contrast", "feat(tokens): refine dark surface contrast", 14.0, "DP", "COMPLETED", 180, 46, 11),
    )),
    ("billing-ledger", "Billing Ledger", "6486a211", "v3.1.0", "main", "develop", 2, 1, 0, 0, 0, 74, 19, 5.5, "PN", "IDLE", "src/ledger/reconcile.py", "fix(ledger): clamp micro-cent rounding drift", "", (
        ("6486a211", 0, "main", "release: billing-ledger v3.1.0", 72.0, "ML", "RETIRED", 610, 105, 31),
        ("6489c0e4", 1, "develop", "feat(ledger): split partner quota invoices", 22.0, "PN", "COMPLETED", 320, 74, 19),
        ("648b77d9", 2, "feat/rounding-guard", "fix(ledger): clamp micro-cent rounding drift", 5.5, "PN", "IDLE", 195, 42, 12),
    )),
    ("mail-triage-ui", "Mail Triage UI", "8d915606", "v7.2.0", "main", "feat/sankey-filter", 1, 0, 1, 0, 1, 29, 7, 3.2, "SP", "IDLE", "src/views/sankey_filter.js", "feat(ui): filter vendor consolidation lanes", "", (
        ("8d915606", 0, "main", "release: mail-triage-ui v7.2.0", 54.0, "SP", "RETIRED", 512, 82, 24),
        ("8d94f3c1", 1, "feat/sankey-filter", "feat(ui): filter vendor consolidation lanes", 3.2, "SP", "IDLE", 164, 29, 7),
    )),
    ("cache-shard-kv", "Cache Shard KV", "0765943d", "v1.2.3", "main", "main", 0, 0, 0, 0, 0, 41, 8, 26.0, "LV", "COMPLETED", "src/shard/consistent_ring.go", "perf(ring): rebalance vnode weights", "", (
        ("0765943d", 0, "main", "release: cache-shard-kv v1.2.3", 84.0, "LV", "RETIRED", 440, 58, 16),
        ("0768a1b9", 1, "feat/vnode-balance", "perf(ring): rebalance vnode weights", 26.0, "ML", "COMPLETED", 230, 41, 8),
    )),
    ("sensor-fusion-py", "Sensor Fusion", "fdf21e38", "v0.6.1", "main", "main", 0, 1, 0, 0, 0, 33, 12, 38.0, "DP", "COMPLETED", "src/fusion/kalman_step.py", "fix(kalman): stabilize covariance matrix", "", (
        ("fdf21e38", 0, "main", "release: sensor-fusion-py v0.6.1", 96.0, "DP", "RETIRED", 380, 49, 15),
        ("fdf5c410", 1, "feat/kalman-guard", "fix(kalman): stabilize covariance matrix", 38.0, "DP", "COMPLETED", 190, 33, 12),
    )),
    ("auth-broker-oidc", "Auth Broker OIDC", "2c599f76", "v2.0.2", "main", "main", 1, 0, 0, 0, 0, 58, 15, 7.5, "PN", "IDLE", "src/oidc/jwks_cache.py", "feat(oidc): add JWKS key rollover grace window", "", (
        ("2c599f76", 0, "main", "release: auth-broker-oidc v2.0.2", 58.0, "ML", "RETIRED", 495, 71, 20),
        ("2c5c88e1", 1, "feat/jwks-grace", "feat(oidc): add JWKS key rollover grace window", 7.5, "PN", "IDLE", 248, 58, 15),
    )),
)


def _project_bundle(spec: tuple[Any, ...]) -> dict[str, Any]:
    slug, pname, head_sha, tag, def_br, act_br, ahead, behind, dirty, staged, modified, add, del_, head_ago, owner_key, tip_st, file_path, subj, url, c_specs = spec
    owner, wt_id = _USERS[owner_key], f"wt_{slug.replace('-', '_')}_main"
    wt_list: list[dict[str, Any]] = [{"worktree_id": wt_id, "path": f"/home/dev/agentic_workspace/projects/{slug}", "branch": def_br, "is_main": True, "dirty_count": dirty, "owner_name": owner["name"], "owner_initials": owner["initials"]}]
    if slug == "telemetry-ingestor":
        wt_list.append({"worktree_id": "wt_tel_bp", "path": f"/home/dev/.gemini/antigravity/worktrees/{slug}/batch-backpressure", "branch": act_br, "is_main": False, "dirty_count": dirty, "session_id": "b72e4109-4c2a-4d18-9e3f-1b09e2d40102", "handoff_id": f"{slug}-14", "owner_name": owner["name"], "owner_initials": owner["initials"]})
    br_map: dict[str, dict[str, Any]] = {}
    commits: list[dict[str, Any]] = []
    for idx, (sha, lane, br, msg, hrs, uk, st, steps, ca, cd) in enumerate(c_specs):
        u = _USERS[uk]
        if br not in br_map:
            is_wt = br == def_br or (slug == "telemetry-ingestor" and br == act_br)
            br_map[br] = {"name": br, "lane": lane, "tag": tag if lane == 0 else "", "is_base": br == def_br, "is_release": lane == 0, "is_active": br == act_br, "ahead": 0 if br == def_br else ahead, "behind": 0 if br == def_br else behind, "head_sha": sha, "is_worktree": is_wt, "worktree_id": wt_id if br == def_br else ("wt_tel_bp" if slug == "telemetry-ingestor" and br == act_br else ""), "owner_name": u["name"], "owner_initials": u["initials"]}
        else:
            br_map[br]["head_sha"] = sha
        tier = 3 if (idx == 0 and st == "COMPLETED") else 1
        sid = f"{sha[:8]}-4a2c-4e17-b6d3-{sha[:4]}0301{idx}a00" if tier == 1 else ""
        commits.append(_mk_commit(sha, lane, br, msg, _iso_ago(hrs), u, parents=[] if idx == 0 else [c_specs[idx - 1][0]], tier=tier, source="retired_sha" if st == "RETIRED" else ("handoff_bounds" if tier == 1 else "git_author"), sid=sid, hid=f"{slug}-{10 + idx}" if sid else "", steps=steps, tools=max(12, round(steps / 7)), tokens=steps * 580, cache=88.0, model="argon" if st == "RETIRED" else "hydrogen", model_label="Gemini 4 Argon" if st == "RETIRED" else "Gemini 4 Hydrogen", split=(80.0, 15.0, 5.0), status=st, add=ca, rem=cd, tag=tag if lane == 0 else "", wave=f"Wave {idx + 1}"))
    if tip_st == "RUNNING":
        last = c_specs[-1]
        commits.append(_mk_commit("wt_tel_tip", last[1], act_br, f"wip({act_br}): {subj}", _iso_ago(head_ago), owner, parents=[last[0]], tier=1, source="active_worktree", sid="b72e4109-4c2a-4d18-9e3f-1b09e2d40102", hid=f"{slug}-15", steps=142, tools=22, tokens=86400, cache=91.0, model="carbon", model_label="Gemini 4 Carbon", split=(82.0, 12.0, 6.0), status="RUNNING", add=add, rem=del_, files=dirty, wt_id="wt_tel_bp", is_tip=True, wave="Wave 2A"))
    branches = list(br_map.values())
    repo = _mk_repo(slug, pname, head_sha, def_br, def_br, tag, act_br, ahead=ahead, behind=behind, dirty=dirty, staged=staged, modified=modified, add=add, del_=del_, active_sess=1 if tip_st == "RUNNING" else 0, head_ago=head_ago, url=url, worktrees=wt_list, branches=branches)
    br_payload = _build_branches_payload(repo, branches, commits, def_br)
    lanes = [{"id": b["lane"], "name": b["name"], "label": f"{b['name']} ({b['tag']})" if b.get("tag") else b["name"], "role": "release" if b.get("is_release") else ("base" if b.get("is_base") else "feature")} for b in branches]
    topo = {"ok": True, "demo": True, "unborn": False, "repo": repo, "default_branch": def_br, "base_branch": def_br, "head_branch": act_br, "head_sha": head_sha, "lanes": lanes, "branches": branches, "worktrees": wt_list, "commits": commits, "collaborators": br_payload["collaborators"], "attribution_summary": br_payload["tier_counts"]}
    f_item = {"path": file_path, "status": "staged" if staged else "modified", "section": "staged" if staged else "modified", "added": add, "deleted": del_, "diffable": True, "is_sensitive": False, "is_binary": False}
    by_wt = {wt_id: [f_item] if dirty else []}
    if slug == "telemetry-ingestor":
        by_wt["wt_tel_bp"] = [f_item, {"path": "tests/test_backpressure.py", "status": "modified", "section": "modified", "added": 18, "deleted": 4, "diffable": True, "is_sensitive": False, "is_binary": False}]
    diff = f"diff --git a/{file_path} b/{file_path}\n--- a/{file_path}\n+++ b/{file_path}\n@@ -4,2 +4,4 @@\n+// {subj}\n+const activeRevision = \"{head_sha[:7]}\";"
    diffs = {"default_diff": _diff_payload(slug, wt_id, wt_list[0]["path"], diff, [{**f_item, "redacted": False, "secrets_scrubbed": 0, "diff_text": diff}]), "by_path": {}}
    return {"repo": repo, "topology": topo, "branches": br_payload, "status": _status_payload(repo, wt_id, wt_list[0]["path"], by_wt), "diffs": diffs}


def build_demo_git_fixtures(dp: Any = None, ws_tree: dict[str, Any] | None = None, bundles: dict[str, Any] | None = None) -> dict[str, Any]:
    """Build depersonalized git_fixtures matching /web/api/git/* and V9.DemoGit."""
    ver = str((ws_tree or {}).get("version") or ((bundles or {}).get("current_month") or {}).get("version") or "5.4.1")
    entries = {"agy-nexus-mcp": _agy_bundle(ver), **{spec[0]: _project_bundle(spec) for spec in _PROJECT_SPECS}}
    summaries = {slug: depersonalize_git_summary(ent["repo"], dp, slug=slug, is_public=True) for slug, ent in entries.items()}
    rollup_raw = {"available": True, "unborn": False, "repo_count": len(summaries), "dirty_repo_count": sum(1 for s in summaries.values() if s["dirty_count"] > 0), "head_at": max((str(s.get("head_at") or "") for s in summaries.values()), default="")}
    for k in ("dirty_count", "staged_count", "modified_count", "untracked_count", "additions", "deletions", "branch_count", "worktree_count", "active_sessions_count", "ahead", "behind"):
        rollup_raw[k] = sum(s[k] for s in summaries.values())
    rollup = depersonalize_git_summary(rollup_raw, dp, is_rollup=True)
    rollup["active_branches"] = [{"repo_id": s["repo_id"], "branch": s["active_branch"]} for s in summaries.values()]
    return {
        "repos": [ent["repo"] for ent in entries.values()], "topology_by_repo": {s: e["topology"] for s, e in entries.items()},
        "branches_by_repo": {s: e["branches"] for s, e in entries.items()}, "status_by_repo": {s: e["status"] for s, e in entries.items()},
        "diffs_by_repo": {s: e["diffs"] for s, e in entries.items()}, "git_summaries_by_slug": summaries, "git_rollup": rollup,
    }

