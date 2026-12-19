#!/usr/bin/env python3
"""agy_nexus.retirement — Terminal Session Closeout, In-Place Retirement & 5-Phase Action Engine."""
from __future__ import annotations

from datetime import datetime, timezone
import html
import json
from pathlib import Path
import re
import subprocess
from typing import Any

from agy_nexus.config import AGY_BRAIN_DIR


def _safe_retired_file(conv_id: str, brain_dir: Path | None = None) -> Path | None:
    """Resolve RETIRED.json safely within brain_dir, rejecting traversal and symlinks."""
    if not isinstance(conv_id, str) or not conv_id or conv_id in (".", "..") or any(c in conv_id for c in ("/", "\\", "\x00")):
        return None
    base = (brain_dir or AGY_BRAIN_DIR).resolve()
    conv_dir, target = base / conv_id, base / conv_id / "RETIRED.json"
    if base.is_symlink() or conv_dir.is_symlink() or target.is_symlink():
        return None
    try:
        return target if target.resolve().is_relative_to(base) else None
    except OSError:
        return None


def is_session_retired(conv_id: str, brain_dir: Path | None = None) -> bool:
    """Check if a session has an on-disk RETIRED.json manifest in its brain folder."""
    target = _safe_retired_file(conv_id, brain_dir)
    return bool(target and target.is_file())


def get_retirement_record(conv_id: str, brain_dir: Path | None = None) -> dict[str, Any] | None:
    """Read RETIRED.json from session brain folder if present."""
    target = _safe_retired_file(conv_id, brain_dir)
    if not target or not target.is_file():
        return None
    try:
        data = json.loads(target.read_text(encoding="utf-8", errors="replace"))
        return data if isinstance(data, dict) else None
    except Exception:
        return None


def record_session_retirement(conv_id: str, brain_dir: Path | None = None, final_commit_sha: str = "", metadata: dict[str, Any] | None = None) -> dict[str, Any]:
    """Persist RETIRED.json manifest in session brain folder with timestamp and final commit SHA."""
    if not conv_id:
        return {"ok": False, "error": "Missing conversation_id"}
    sess_dir = (brain_dir or AGY_BRAIN_DIR) / conv_id
    sess_dir.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {"ok": True, "conversation_id": conv_id, "retired_at": datetime.now(timezone.utc).isoformat(), "final_commit_sha": (final_commit_sha or "").strip()}
    if metadata and isinstance(metadata, dict):
        payload.update(metadata)
    try:
        (sess_dir / "RETIRED.json").write_text(json.dumps(payload, indent=2), encoding="utf-8")
        try:
            from agy_nexus.config import AGY_BG_DIR
            from agy_nexus.handoff_queue import reconcile_completed_tickets
            reconcile_completed_tickets(AGY_BG_DIR, brain_dir=brain_dir or AGY_BRAIN_DIR)
        except Exception:
            pass
        return payload
    except Exception as e:
        return {"ok": False, "error": f"Failed writing RETIRED.json: {e}"}


def is_closeout_intent(research_markdown: str = "", retire_session: bool = False, continuity: str = "") -> bool:
    """Detect if handoff intent indicates final closeout, publishing, or retirement."""
    if retire_session or (continuity or "").strip().lower() == "closeout":
        return True
    raw = (research_markdown or "").lower()
    closeout_keywords = (
        "closeout", "final publish", "release publish", "tag release",
        "clean up, push & deploy", "clean up & commit", "retire session", "retire",
    )
    return any(k in raw for k in closeout_keywords)


def infer_continuity_intent(research_markdown: str = "", allow_chained_publish: bool = False, is_clean_seam: bool = True, retire_session: bool = False) -> str:
    """Infer continuity intent ('closeout', 'continuation', 'new_topic') from handoff text and state."""
    if allow_chained_publish or retire_session or is_closeout_intent(research_markdown, retire_session):
        return "closeout"
    raw = (research_markdown or "").lower()
    if any(k in raw for k in ("v3.0.0", "new sprint", "phase 2", "next epic")) or re.search(r"\bv\d+\.\d+\.\d+\b", raw):
        return "new_topic"
    return "new_topic" if (is_clean_seam and (raw.startswith("#") or "handshake" in raw)) else "continuation"


def get_closeout_directives(ws_path: str = "", conv_id: str = "", retire_after_closeout: bool = False) -> str:
    """Generate Markdown directives for terminal session closeout and workspace cleanup."""
    cid_hint = conv_id or "<conv_id>"
    retire_line = (
        f"- **Deferred Final-Step Retirement (`retire_after_closeout=True`)**: Do NOT retire mid-run. Only **AFTER** `git commit` and `git push` succeed, call `record_session_retirement('{cid_hint}', final_commit_sha=<HEAD_SHA>)` (or write `brain/{cid_hint}/RETIRED.json` with `retired_at` and `final_commit_sha=<HEAD_SHA>`)."
        if retire_after_closeout
        else f"- **Persist RETIRED.json**: Write `brain/{cid_hint}/RETIRED.json` with `retired_at` timestamp and `final_commit_sha`."
    )
    directives = [
        "### Terminal Session Closeout & In-Place Retirement Directives",
        "- **Worktree Pruning**: Run `git worktree prune` to purge any detached or stale worktree references.",
        "- **Temp Cleanup**: Remove untracked verification temp files (e.g. scratch scripts and temporary logs).",
        "- **Mark Tickets Completed**: Ensure all active staged handoff tickets for this repository are marked `COMPLETED`.",
        "- **Full HTTPS Closeout Links**: Write full `https://` URLs in your final summary, `walkthrough.md`, and `task.md` for all deployed routes (Overview, Demo, Docs), Pull Requests, Releases, and CI runs—never relative shorthand like `./demo/`, `PR #N`, or `run #N`.",
        retire_line,
    ]
    if ws_path:
        directives.append(f"- **Workspace Scope**: `{ws_path}`")
    return "\n".join(directives) + "\n\n"


def extract_prior_session_baton(prev_conv_id: str, brain_dir: Path | None = None, ws_path: str = "") -> str:
    """Extract a compact Prior Session Baton from a previous session's brain folder and git status."""
    if not prev_conv_id:
        return ""
    p_dir = (brain_dir or AGY_BRAIN_DIR) / prev_conv_id
    if not p_dir.is_dir():
        return ""
    parts = [f"## Prior Session Baton ({prev_conv_id})", f"- **Previous Session ID**: `{prev_conv_id}`"]
    t_file = p_dir / "task.md"
    if t_file.is_file():
        try:
            t_text = t_file.read_text(encoding="utf-8", errors="replace")
            t_lines = [l.strip() for l in t_text.splitlines() if l.strip().startswith(("#", "- [x]", "- [/]", "- [ ]"))]
            parts.append(f"- **Prior Task State**:\n" + ("\n".join(t_lines[:16]) if t_lines else t_text[:500]))
        except Exception:
            pass
    w_file = p_dir / "walkthrough.md"
    if w_file.is_file():
        try:
            w_text = w_file.read_text(encoding="utf-8", errors="replace")
            w_lines = [l.strip() for l in w_text.splitlines() if l.strip().startswith(("#", "### "))]
            parts.append(f"- **Prior Walkthrough Highlights**:\n" + ("\n".join(w_lines[:8]) if w_lines else w_text[:400]))
        except Exception:
            pass
    h_file = p_dir / "scratch" / "gemini_research_handoff.md"
    if h_file.is_file():
        try:
            from agy_nexus.workflow_baseline import extract_user_intent_from_handoff
            h_text = h_file.read_text(encoding="utf-8", errors="replace")
            intent_summary = extract_user_intent_from_handoff(h_text, max_chars=1200)
            if intent_summary:
                parts.append(f"- **Prior User Goal & Workflow Context**:\n{intent_summary}")
        except Exception:
            pass
    if ws_path and Path(ws_path).is_dir():
        try:
            proc = subprocess.run(["git", "-c", "safe.directory=*", "status", "--short"], cwd=ws_path, capture_output=True, text=True, timeout=3, check=False)
            git_st = proc.stdout.strip()
            if git_st:
                st_lines = git_st.splitlines()
                if len(st_lines) > 20:
                    git_st = "\n".join(st_lines[:20]) + f"\n... [{len(st_lines) - 20} more files]"
                parts.append(f"- **Current Git Working Tree Status**:\n```text\n{git_st}\n```")
        except Exception:
            pass
    return "\n\n".join(parts) + "\n\n"


def _clean_chip_text(val: Any) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[\x00-\x1f\x7f-\x9f\ufffe\uffff]+", " ", str(val or ""))).strip()


def _elicit_group(msg: str, items: list[tuple[str, str]]) -> str:
    from agy_nexus.run_advisor import clip_chip_label
    esc = lambda s: html.escape(_clean_chip_text(s), quote=True)
    inner = "".join(f'<Elicitation label="{esc(clip_chip_label(lbl))}" query="{esc(qry)}" />' for lbl, qry in items)
    return f'<ElicitationsGroup message="{esc(msg)}">{inner}</ElicitationsGroup>'


def _ret_chips(res: dict[str, Any], phase: str, is_running: bool, has_visuals: bool, tgt: str, cid: str, hid: str) -> dict[str, Any]:
    from agy_nexus.media import decorate_suggested_actions_with_visual_audit
    return decorate_suggested_actions_with_visual_audit(res, phase, is_running, has_visuals, tgt, cid, hid)


def build_suggested_actions(
    phase: str, target: str = "", conv_id: str = "", step_count: int = 0,
    catches_count: int = 0, is_running: bool = False, handoff_id: str = "", has_visuals: bool = False,
    execution_mode: str = "plan", task_size_hint: str = "", api_budget_ok: bool = False, launcher_api_capable: bool = False,
    avg_step_seconds: float | None = None, remaining_steps: int | None = None, handoff_mode: str = "", now_epoch: float | None = None,
) -> dict[str, Any]:
    """Generate job-focused 1-tap Yes transitions and @Agy Nexus Mcp XML chips with <=36-char Common Term labels."""
    from agy_nexus.reply_guidance import ACTIVE_CLOCK_PHASES, compute_checkin_target_clock, format_checkin_followup_label
    from agy_nexus.run_advisor import build_ready_to_run_chips, clip_chip_label
    tgt = _clean_chip_text(target) or "target"
    tgt_short = tgt if len(tgt) <= 24 else tgt[:21] + "..."
    cid, hid, p_norm = _clean_chip_text(conv_id), _clean_chip_text(handoff_id), _clean_chip_text(phase).lower()
    ref_lbl = hid or tgt_short
    if p_norm == "inspect_visual_artifacts":
        return _ret_chips({}, p_norm, False, True, tgt, cid, hid)
    if p_norm == "retired" and not is_running:
        prompt = "Start next task or view session tree?"
        q1 = "@Agy Nexus Mcp Show the Nexus Server session tree and pool status across workspaces."
        q2 = f"@Agy Nexus Mcp Inspect {tgt} workspace via Nexus Server for the next task."
        xml = _elicit_group("Session retired cleanly — what next?", [("View Nexus Server Tree", q1), (f"New Task on {tgt_short}", q2)])
        return _ret_chips({"phase": "retired", "prompt": prompt, "actions": [prompt], "options": [{"label": "Yes", "value": q1}, {"label": clip_chip_label(f"Inspect {tgt_short}"), "value": q2}], "followup_xml": xml}, p_norm, is_running, has_visuals, tgt, cid, hid)
    if p_norm in ACTIVE_CLOCK_PHASES or is_running:
        prompt = "Check in on the build?"
        ctx_meta = f" ({hid}, {tgt})" if hid else f" ({tgt})"
        q1 = f"@Agy Nexus Mcp Check in on {cid}{ctx_meta} via Nexus Server to inspect build progress, visual captures, and test status." if cid else (f"@Agy Nexus Mcp Check in on {hid or tgt} build via Nexus Server" if (hid or tgt != "target") else "@Agy Nexus Mcp Check in on the build via Nexus Server")
        clock_info = compute_checkin_target_clock(avg_step_seconds, remaining_steps, handoff_mode or task_size_hint, now_epoch, is_running or p_norm == "in_flight", p_norm)
        base_lbl = f"Check {tgt_short} Build" if tgt != "target" else "Check Build"
        lbl = format_checkin_followup_label(base_lbl, clock_info["clock_label"]) if clock_info["clock_label"] else (clip_chip_label(f"Check {tgt_short} Build") if tgt != "target" else "Check In on Build")
        return {"phase": "in_flight", "prompt": prompt, "actions": [prompt], "options": [{"label": lbl if clock_info["clock_label"] else "Yes", "value": q1}], "followup_xml": f'<FollowUp label="{html.escape(lbl, quote=True)}" query="{html.escape(_clean_chip_text(q1), quote=True)}" />', **({"checkin_target_clock": clock_info} if clock_info["clock_label"] else {})}
    if p_norm in ("ready_to_ship", "audit_clean", "high_step_retirement") or (step_count or 0) >= 900:
        prompt = f"Ship {tgt} to GitHub?"
        q1 = f"@Agy Nexus Mcp Run release closeout on {cid} ({tgt}) to verify tests, commit, tag, push to GitHub, and retire the session." if cid else f"@Agy Nexus Mcp Ship {tgt} to GitHub and close out the session."
        q2 = f"@Agy Nexus Mcp Run API Code Review or inspect git diff on {cid or tgt}."
        xml = _elicit_group(f"Ready to ship {tgt_short} or run review?", [(f"Ship {tgt_short} & Retire", q1), ("Run API Code Review", q2)])
        return _ret_chips({"phase": "ready_to_ship", "prompt": prompt, "actions": [prompt], "options": [{"label": "Yes", "value": q1}, {"label": clip_chip_label(f"API Code Review: {tgt_short}"), "value": q2}], "followup_xml": xml}, p_norm, is_running, has_visuals, tgt, cid, hid)
    prompt = "Run these changes and update the live preview?"
    chips = build_ready_to_run_chips(tgt, cid, hid, execution_mode, task_size_hint, api_budget_ok, launcher_api_capable)
    xml = _elicit_group(f"How would you like to run {ref_lbl}?", chips)
    q_yes = chips[1][1] if (api_budget_ok and launcher_api_capable and "Background API Run" in chips[1][1]) else chips[0][1]
    opts = [{"label": "Yes", "value": q_yes}, {"label": chips[1][0], "value": chips[1][1]}, {"label": chips[2][0], "value": chips[2][1]}]
    return _ret_chips({"phase": "ready_to_run", "prompt": prompt, "actions": [prompt], "options": opts, "followup_xml": xml}, p_norm, is_running, has_visuals, tgt, cid, hid)
