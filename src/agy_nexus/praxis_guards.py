#!/usr/bin/env python3
"""
agy_nexus.praxis_guards — Clean-Seam Claim Guards, Stale-Worktree Warnings,
Prior-Session Retirement, and Wave Complete Receipts (`WF-01`, `WF-02`, `WF-11`).
"""

from __future__ import annotations

from pathlib import Path
import re
import sqlite3
import subprocess
from typing import Any

from agy_nexus.ast_slicer import parse_symbol_selector, verify_symbol_reference
import agy_nexus.config as cfg
from agy_nexus.git_bounds import normalize_gotchas
from agy_nexus.retirement import is_session_retired, record_session_retirement
from agy_nexus.session_status import check_uncommitted_work, count_open_task_items

_LINE_SPAN_RE = re.compile(r"^L\d+(?:-L?\d+)?$")
_TEXT_PTR_RE = re.compile(
    r"(?:(?:polyglot|praxis):symbol:|symbol:)?([A-Za-z0-9_./\\-]+\.[A-Za-z0-9_]+)#([A-Za-z_][A-Za-z0-9_.]*)"
    r"(?:\s*(?:@|#|:|[\(\[])\s*(?:(?:body_ast_hash|ast_hash|symbol_hash|hash)\s*[:=]\s*)?|\s+(?:body_ast_hash|ast_hash|symbol_hash|hash)\s*[:=]\s*)"
    r"([0-9a-fA-F]{8,64})(?=[^0-9a-fA-F]|$)"
)


def _lookup_step_count(conv_id: str, db_file: Path | None = None) -> int:
    if not conv_id:
        return 0
    eff_db = db_file or cfg.AGY_DB_FILE
    if not eff_db.is_file():
        return 0
    try:
        con = sqlite3.connect(f"file:{eff_db}?mode=ro", uri=True, timeout=2.0)
        try:
            row = con.execute(
                "SELECT step_count FROM conversation_summaries WHERE conversation_id = ?",
                (conv_id,),
            ).fetchone()
            return int(row[0] or 0) if row else 0
        finally:
            con.close()
    except Exception:
        return 0


def _git_out(ws: str, args: list[str], timeout: float = 2.5) -> tuple[int, str]:
    try:
        p = subprocess.run(
            ["git", "-c", "safe.directory=*", "-C", ws, *args],
            capture_output=True, text=True, timeout=timeout, check=False,
        )
        return p.returncode, (p.stdout or "").strip()
    except Exception:
        return 1, ""


def maybe_retire_prior_clean_session(
    prior_cid: str,
    ws_path: str,
    brain_dir: Path,
    *,
    retire_session: bool,
    create_new_session: bool,
    defer_retire: bool = False,
) -> tuple[str, str]:
    """Retire a prior clean, idle session when rolling forward with create_new_session=True + retire_session=True."""
    if not (retire_session and create_new_session and prior_cid and not defer_retire):
        return "", ""
    if is_session_retired(prior_cid, brain_dir):
        return prior_cid, ""
    if cfg.AGY_DB_FILE.is_file():
        try:
            con = sqlite3.connect(f"file:{cfg.AGY_DB_FILE}?mode=ro", uri=True, timeout=2.0)
            try:
                row = con.execute(
                    "SELECT status, not_fully_idle FROM conversation_summaries WHERE conversation_id = ?",
                    (prior_cid,),
                ).fetchone()
            finally:
                con.close()
            if row and ("RUNNING" in str(row[0] or "").upper() or bool(row[1])):
                return "", f"Skipped retiring {prior_cid[:8]}: session is currently running."
        except Exception:
            pass
    if check_uncommitted_work(ws_path):
        return "", f"Skipped retiring {prior_cid[:8]}: uncommitted workspace changes present."
    if count_open_task_items(prior_cid, brain_dir) > 0:
        return "", f"Skipped retiring {prior_cid[:8]}: open items remain in task.md."
    head_sha = ""
    if ws_path and Path(ws_path).is_dir():
        rc, out = _git_out(ws_path, ["rev-parse", "--short", "HEAD"])
        if rc == 0:
            head_sha = out
    res = record_session_retirement(prior_cid, brain_dir, final_commit_sha=head_sha)
    if res.get("ok"):
        return prior_cid, ""
    return "", str(res.get("error") or "Retirement failed")


def check_stale_worktree(ws_path: str) -> dict[str, Any]:
    """Detect whether ws_path is inside a linked git worktree whose branch is behind develop."""
    if not ws_path or not Path(ws_path).is_dir():
        return {"is_linked_worktree": False, "behind_develop": 0, "branch": "", "warning": ""}
    rc_gd, git_dir = _git_out(ws_path, ["rev-parse", "--path-format=absolute", "--git-dir"])
    rc_gc, common_dir = _git_out(ws_path, ["rev-parse", "--path-format=absolute", "--git-common-dir"])
    if rc_gd != 0:
        rc_gd, git_dir = _git_out(ws_path, ["rev-parse", "--git-dir"])
        rc_gc, common_dir = _git_out(ws_path, ["rev-parse", "--git-common-dir"])
    is_wt = (rc_gd == 0 and rc_gc == 0 and git_dir != common_dir) or ("/worktrees/" in str(ws_path))
    if not is_wt:
        return {"is_linked_worktree": False, "behind_develop": 0, "branch": "", "warning": ""}
    _, branch = _git_out(ws_path, ["rev-parse", "--abbrev-ref", "HEAD"])
    behind = 0
    for base_ref in ("develop", "origin/develop"):
        rc_v, _ = _git_out(ws_path, ["rev-parse", "--verify", base_ref])
        if rc_v == 0:
            rc_c, cnt_s = _git_out(ws_path, ["rev-list", "--count", f"HEAD..{base_ref}"])
            if rc_c == 0 and cnt_s.isdigit():
                behind = int(cnt_s)
            break
    warn = (
        f"STALE_WORKTREE_WARNING: Linked worktree branch '{branch or 'HEAD'}' is {behind} commit(s) "
        "behind develop — switch to Environment `Local` (main checkout) or recreate the worktree from develop."
        if behind > 0 else ""
    )
    return {"is_linked_worktree": True, "behind_develop": behind, "branch": branch, "warning": warn}


def build_claim_warnings(workspace: str, conversation_id: str, brain_dir: Path | None = None) -> dict[str, Any]:
    """Build 1-line SESSION_SEAM_WARNING (>=300 clean steps) and STALE_WORKTREE_WARNING for praxis_claim_handoff."""
    out: dict[str, Any] = {}
    eff_brain = brain_dir or cfg.AGY_BRAIN_DIR
    steps = _lookup_step_count(conversation_id)
    uncommitted = check_uncommitted_work(workspace)
    open_tasks = count_open_task_items(conversation_id, eff_brain)
    if steps >= 300 and not uncommitted and open_tasks == 0:
        out["session_seam_warning"] = (
            f"SESSION_SEAM_WARNING: Claiming chat has {steps} steps on a clean repo — "
            "consider opening a New IDE Chat (Environment: Local) before starting a big Wave."
        )
    wt = check_stale_worktree(workspace)
    if wt.get("warning"):
        out["stale_worktree_warning"] = wt["warning"]
    return out


def _extract_git_bounds(ticket: dict[str, Any]) -> dict[str, Any]:
    """Extract git_bounds dict or synthesize from top-level SHA/diff fields on ticket."""
    raw_gb = ticket.get("git_bounds")
    if isinstance(raw_gb, dict) and raw_gb:
        return dict(raw_gb)
    keys = ("head_sha_before", "head_sha_after", "authored_added", "authored_deleted")
    if any(k in ticket and ticket.get(k) not in (None, "") for k in keys):
        return {
            "head_sha_before": str(ticket.get("head_sha_before") or ""),
            "head_sha_after": str(ticket.get("head_sha_after") or ""),
            "authored_added": int(ticket.get("authored_added") or 0),
            "authored_deleted": int(ticket.get("authored_deleted") or 0),
        }
    return {}


def build_wave_complete_receipt(
    ticket: dict[str, Any] | str,
    gotchas: str | dict[str, Any] = "",
    *,
    handoff_id: str = "",
    conversation_id: str = "",
) -> dict[str, Any]:
    """Format concise `🏁 Wave Complete` receipt with pools, API budget, git bounds, gotchas, and Next Up."""
    if isinstance(ticket, dict):
        eff_ticket, eff_gotchas_raw = ticket, (gotchas if isinstance(gotchas, str) else "")
        eff_hid = (handoff_id or str(eff_ticket.get("handoff_id") or "")).strip()
    else:
        eff_ticket = gotchas if isinstance(gotchas, dict) else {}
        eff_hid = (str(ticket or "") or handoff_id or str(eff_ticket.get("handoff_id") or "")).strip()
        eff_gotchas_raw = ""
    eff_cid = (conversation_id or str(eff_ticket.get("claimed_by_conversation_id") or eff_ticket.get("target_conversation_id") or "")).strip()
    steps = _lookup_step_count(eff_cid)
    g_pct: float | None = None
    p_pct: float | None = None
    try:
        from agy_nexus.telemetry_scanner import get_live_quota_and_pool_status
        from agy_nexus.run_advisor import _extract_pool_weekly_remaining
        qi = get_live_quota_and_pool_status(cfg.AGY_DATA_DIR, cfg.AGY_CONFIG_DIR, bg_dir=cfg.AGY_BG_DIR)
        g_pct, p_pct = _extract_pool_weekly_remaining(qi)
    except Exception:
        pass
    api_str = "Not Configured"
    try:
        from agy_nexus.stats_budget_views import safe_gemini_api_budget
        bs = safe_gemini_api_budget()
        if bs.get("configured") and isinstance(bs.get("windows"), dict):
            w7 = bs["windows"].get("7d") or {}
            rem = w7.get("headroom_usd") if w7.get("headroom_usd") is not None else w7.get("remaining_usd")
            api_str = f"${float(rem):.2f} remaining" if isinstance(rem, (int, float)) else str(bs.get("state") or "Configured")
    except Exception:
        pass

    final_gotchas = normalize_gotchas(eff_gotchas_raw.strip() or str(eff_ticket.get("gotchas") or ""))
    git_bounds = _extract_git_bounds(eff_ticket)
    wave_lbl = str(eff_ticket.get("wave_label") or "").strip()
    hid_lbl = f"{eff_hid} ({wave_lbl})" if (eff_hid and wave_lbl) else (eff_hid or wave_lbl)
    g_txt = f"{g_pct:.0f}% weekly" if g_pct is not None else "n/a"
    p_txt = f"{p_pct:.0f}% weekly" if p_pct is not None else "n/a"
    next_up = (
        f"Open a **New IDE Chat (Environment: Local)** for the next Wave (current chat at {steps} steps >= 220)."
        if steps >= 220
        else f"Stay in current IDE chat (Environment: Local, {steps} steps) or check Nexus Server for next Wave."
    )
    lines = [
        f"🏁 Wave Complete — {hid_lbl} · {steps} steps" if hid_lbl else f"🏁 Wave Complete · {steps} steps",
        f"- Gemini IDE Pool: {g_txt} · Partner IDE Pool: {p_txt} · Gemini API Budget: {api_str}",
    ]
    sha_b = str(git_bounds.get("head_sha_before") or "").strip()
    sha_a = str(git_bounds.get("head_sha_after") or "").strip()
    added, deleted = int(git_bounds.get("authored_added") or 0), int(git_bounds.get("authored_deleted") or 0)
    if sha_b or sha_a or added or deleted:
        sha_span = f" ({sha_b[:7]}..{sha_a[:7]})" if (sha_b and sha_a) else (f" ({(sha_b or sha_a)[:7]})" if (sha_b or sha_a) else "")
        lines.append(f"- Git bounds: +{added}/-{deleted}{sha_span}")
    if final_gotchas:
        g_lines = final_gotchas.splitlines()
        lines.append(f"- Gotchas: {g_lines[0]}" if len(g_lines) == 1 else "- Gotchas:\n" + "\n".join(f"  - {ln}" for ln in g_lines))
    lines.append(f"👉 Next Up: {next_up}")
    return {
        "summary": "\n".join(lines), "steps": steps, "wave_label": wave_lbl,
        "gemini_ide_pool_weekly_pct": g_pct, "partner_ide_pool_weekly_pct": p_pct,
        "gemini_api_budget": api_str, "next_up": next_up,
        "git_bounds": git_bounds, "gotchas": final_gotchas,
    }


def _collect_symbol_pointers(ticket: dict[str, Any]) -> list[tuple[str, str, str]]:
    """Collect deduplicated (path, symbol, expected_hash) tuples from ticket references, notes, and target_files."""
    ptrs: list[tuple[str, str, str]] = []
    seen: set[tuple[str, str, str]] = set()

    def _add(path: str, sym: str, h: str) -> None:
        p = re.sub(r"^(?:\./)+", "", path.split("#", 1)[0].strip()).lstrip("/")
        s, hx = sym.strip(), h.strip().lower()
        if p and s and not _LINE_SPAN_RE.match(s) and (p, s, hx) not in seen:
            seen.add((p, s, hx))
            ptrs.append((p, s, hx))

    for key, require_hash in (("references", False), ("notes", True), ("target_files", True)):
        raw_val = ticket.get(key)
        items = raw_val if isinstance(raw_val, list) else ([raw_val] if (require_hash and isinstance(raw_val, str)) else [])
        for entry in items:
            if isinstance(entry, dict):
                hx = str(entry.get("body_ast_hash") or entry.get("ast_hash") or entry.get("symbol_hash") or entry.get("expected_hash") or entry.get("hash") or "").strip()
                if require_hash and not hx:
                    continue
                raw_p = str(entry.get("path_span") or entry.get("file") or entry.get("path") or entry.get("file_path") or entry.get("subpath") or entry.get("span") or "").strip()
                raw_s = str(entry.get("symbol") or entry.get("symbol_name") or entry.get("name") or "").strip()
                p, s = parse_symbol_selector(raw_p, raw_s) if raw_p else (parse_symbol_selector(raw_s, "") if raw_s else ("", ""))
                _add(p, s, hx)
            elif isinstance(entry, str):
                for m in _TEXT_PTR_RE.finditer(entry):
                    _add(m.group(1), m.group(2), m.group(3))
    return ptrs


def validate_handoff_symbol_pointers(ticket: dict[str, Any], workspace_path: str = "") -> list[dict[str, Any]]:
    """Verify handoff symbol pointers against workspace_path and return compact staleness records."""
    ptrs = _collect_symbol_pointers(ticket) if isinstance(ticket, dict) else []
    if not ptrs:
        return []
    raw_ws = (workspace_path or str(ticket.get("claimed_workspace_path") or ticket.get("workspace_path") or ticket.get("workspace") or "")).strip()
    if raw_ws.startswith("file://"):
        raw_ws = raw_ws[7:]
    ws_dir = Path(raw_ws) if raw_ws else None
    ws_ok = bool(ws_dir and ws_dir.is_dir())
    out: list[dict[str, Any]] = []
    for rel_path, sym, exp_hash in ptrs:
        res = verify_symbol_reference(ws_dir, rel_path, sym, exp_hash) if (ws_ok and ws_dir is not None) else {}
        status = str(res.get("status") or "UNVERIFIED")
        is_stale = bool(res.get("stale")) or status in ("STALE SYMBOL", "SYMBOL_MISSING")
        out.append({"path": rel_path, "symbol": sym, "status": status, "stale": is_stale, "stale_label": "[STALE SYMBOL]" if is_stale else ""})
    return out
