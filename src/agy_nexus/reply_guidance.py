#!/usr/bin/env python3
"""
agy_nexus.reply_guidance — Five Top-Down Mobile Reply Shapes, Mode Specs & Chip Guidance.
"""

from __future__ import annotations

from datetime import datetime, timezone
import math
from typing import Any, Final
from zoneinfo import ZoneInfo

ROADMAP_TALLY_FIELDS: Final[tuple[str, str, str]] = ("Just finished", "Now", "Up next")

PLAIN_PROSE_TRANSLATION_RULE: Final[str] = (
    "Translate internal function or method names, parameter flags, error status codes, and "
    "filesystem paths into plain everyday prose rather than inline backtick grey pills; "
    "reserve inline backticks strictly for copy-paste runnable commands."
)

ERROR_REPLY_GUIDANCE: Final[str] = (
    "Explain this error or block in plain everyday prose—never echo raw status codes, internal "
    "function names, parameter flags, or filesystem paths as inline backtick grey pills; "
    "reserve backticks strictly for copy-paste runnable commands."
)

MOBILE_ANTI_FATIGUE_RULES: Final[dict[str, object]] = {
    "fast_scan": (
        "Top-Down Fast Scan: 1-2 sentence status or trade-off upfront (no filler openers), "
        "tappable links or exact blocker right under line 1, and 2-4 non-repetitive bullets "
        "with **bold 2-4 word leads** (no Roadmap or Key Details and Notes boilerplate)."
    ),
    "bottom_layer": (
        "Bottom layer: optional 1-line Note + single Next line + 1-tap @Agy Nexus Mcp chip "
        "(no Key Details and Notes or 1-line Receipt boilerplate; omit Launch Card when headless auto-launched)."
    ),
    "identifiers": (
        "Use human project names and short ticket numbers (#191) in prose; keep 36-char UUIDs "
        "strictly inside hidden <FollowUp>/<Elicitation> query attributes (never raw Wave Session IDs in prose)."
    ),
    "typography": (
        "Use plain text for numbers, counts, dates, branches (develop, main), and milestones. "
        + PLAIN_PROSE_TRANSLATION_RULE
    ),
    "tables": "Use stacked vertical bullets instead of 3+ column clipped chat tables at 390px.",
    "roadmap_fields": ROADMAP_TALLY_FIELDS,
    "checkin_clock": (
        "Show actual local wall-clock check-in targets (e.g. try ~10:08 PM) instead of "
        "relative minutes remaining when running; omit wait timers when idle or awaiting approval."
    ),
}

REPLY_MODE_ORDER: Final[tuple[str, ...]] = (
    "brainstorming",
    "handoff_launch",
    "status_checkin",
    "completed_closeout",
    "blocked_decision",
)

REPLY_MODE_SHAPES: Final[dict[str, dict[str, object]]] = {
    "brainstorming": {
        "id": "brainstorming",
        "title": "Brainstorming and Strategy",
        "roadmap": False,
        "sections": (
            "Core Trade-Off",
            "Stacked Options",
            "Recommendation",
            "Next",
            "ElicitationsGroup",
        ),
        "summary": (
            "MODE Brainstorming: 1-2 sentence trade-off -> 2-3 stacked options "
            "(Name, how it works, pro/con in plain prose) -> Recommendation "
            "-> single Next line -> <ElicitationsGroup> choices."
        ),
    },
    "handoff_launch": {
        "id": "handoff_launch",
        "title": "Handoff Launch or Approval",
        "roadmap": False,
        "sections": (
            "Launch Confirmation",
            "Deliverables",
            "Note",
            "Next",
            "Launch Card (manual/fallback only)",
            "FollowUp",
        ),
        "summary": (
            "MODE Handoff Launch: 1-sentence confirm (project + #ticket, branch, push OFF/ON, model; "
            "no feature list) -> 3-4 deliverable bullets -> optional Note -> Next line + chip "
            "(4-line Launch Card ONLY if manual/failed; omit if headless auto-launch)."
        ),
    },
    "status_checkin": {
        "id": "status_checkin",
        "title": "Status Check-In and Code Exploration",
        "roadmap": False,
        "sections": (
            "Progress & Health",
            "Active Links",
            "Newly Finished & Running",
            "Next",
            "FollowUp",
        ),
        "summary": (
            "MODE Status Check-In: 1-sentence progress & step health -> active PR/CI/gallery link row "
            "under line 1 (if any) -> 2-3 bullets (ONLY newly finished since last check-in + running now) "
            "-> single Next line -> wall-clock check-in chip."
        ),
    },
    "completed_closeout": {
        "id": "completed_closeout",
        "title": "Completed Closeout and Clean Audits",
        "roadmap": False,
        "sections": (
            "Verdict",
            "Artifact Links",
            "Verified Highlights",
            "Next",
            "FollowUp",
        ),
        "summary": (
            "MODE Completed Closeout: 1-2 sentence verdict -> tappable gallery/screenshot/release links "
            "under line 1 -> 3-4 verified highlights (omit Needs Attention if clean; no Zero Blockers header) "
            "-> single Next line -> follow-up choices."
        ),
    },
    "blocked_decision": {
        "id": "blocked_decision",
        "title": "Blocked or Decision Needed",
        "roadmap": False,
        "sections": (
            "Blocker Alert",
            "Symptom & Fix",
            "Note",
            "Next",
            "ElicitationsGroup",
        ),
        "summary": (
            "MODE Blocked / Decision: 1-sentence alert naming exact blocker at top -> **Symptom** and "
            "**Fix** bullets (plain prose, no code pills) -> optional 1-line healthy Note "
            "-> single Next line -> fix choices."
        ),
    },
    "troubleshooting": {
        "id": "troubleshooting",
        "title": "Troubleshooting and Review Audits",
        "roadmap": False,
        "sections": (
            "Verdict or Blocker",
            "Artifact Links",
            "Highlights or Symptom & Fix",
            "Note",
            "Next",
            "FollowUp",
        ),
        "summary": (
            "MODE Troubleshooting: Clean = Completed Closeout (verdict -> links -> 3-4 highlights, "
            "omit Needs Attention); Active = Blocked alert (exact blocker -> **Symptom**/**Fix** "
            "-> optional healthy Note) -> single Next line -> chips."
        ),
    },
}

_MODE_ALIASES: Final[dict[str, str]] = {
    "status": "status_checkin",
    "status_check_in": "status_checkin",
    "status check-in": "status_checkin",
    "code_exploration": "status_checkin",
    "code exploration": "status_checkin",
    "handoff": "handoff_launch",
    "handoff_launch": "handoff_launch",
    "handoff launch": "handoff_launch",
    "handoff launch or approval": "handoff_launch",
    "brainstorm": "brainstorming",
    "brainstorming": "brainstorming",
    "brainstorming and strategy": "brainstorming",
    "completed": "completed_closeout",
    "completed_closeout": "completed_closeout",
    "completed closeout": "completed_closeout",
    "closeout": "completed_closeout",
    "release_closeout": "completed_closeout",
    "clean_audit": "completed_closeout",
    "clean_closeout": "completed_closeout",
    "blocked": "blocked_decision",
    "blocked_decision": "blocked_decision",
    "blocked decision": "blocked_decision",
    "decision": "blocked_decision",
    "decision_needed": "blocked_decision",
    "needs_decision": "blocked_decision",
    "drift": "blocked_decision",
    "error": "blocked_decision",
    "alert": "blocked_decision",
    "troubleshoot": "troubleshooting",
    "troubleshooting": "troubleshooting",
    "troubleshooting and visual audits": "troubleshooting",
    "audit": "troubleshooting",
    "review_audit": "troubleshooting",
    "review audit": "troubleshooting",
    "review": "troubleshooting",
}

REPLY_PROMPT_GUIDANCE: Final[str] = (
    "FIVE TOP-DOWN SHAPES: Start with 1-2 sentence status/trade-off (no filler) -> links/blockers under "
    "line 1 -> 2-4 non-repetitive bullets -> single Next line (omit Launch Card when headless auto-launched). "
    "Use project + #ticket in prose (UUIDs only in query attrs). Translate internal names, flags, error "
    "codes, and paths into plain prose—never inline backtick grey pills (backticks strictly for runnable "
    "commands); plain numbers/branches, stacked bullets vs 3+ col tables. Show wall-clock target "
    "(try ~10:08 PM) when running; omit timers when idle/awaiting approval. End with <FollowUp label=\"...\" query=\"@Agy Nexus Mcp ...\" /> "
    "or <ElicitationsGroup message=\"...\"><Elicitation label=\"...\" query=\"@Agy Nexus Mcp ...\" />"
    "</ElicitationsGroup> (prefer suggested_actions.followup_xml)."
)


def _resolve_mode_key(mode: str) -> str:
    """Resolve user/caller mode labels into a canonical REPLY_MODE_SHAPES key."""
    cleaned = (mode or "").strip().lower()
    if cleaned in REPLY_MODE_SHAPES:
        return cleaned
    return _MODE_ALIASES.get(cleaned, "status_checkin")


def get_reply_mode_spec(mode: str) -> dict[str, object]:
    """Return a shallow copy of the mode specification dictionary for ``mode``."""
    spec = REPLY_MODE_SHAPES[_resolve_mode_key(mode)]
    return dict(spec)


def build_mode_guidance(mode: str, detail: str = "") -> str:
    """Build compact mode-specific assistant_guidance ending with REPLY_PROMPT_GUIDANCE."""
    spec = REPLY_MODE_SHAPES[_resolve_mode_key(mode)]
    summary = str(spec["summary"]).strip()[:260]
    extra = (detail or "").strip()
    parts = [summary]
    if extra:
        parts.append(extra)
    parts.append(REPLY_PROMPT_GUIDANCE)
    return " ".join(parts)


def build_error_guidance(detail: str = "", *, mode: str = "troubleshooting") -> str:
    """Build compact error/block assistant_guidance enforcing plain-prose translation."""
    extra = (detail or "").strip()
    combined = f"{extra} {ERROR_REPLY_GUIDANCE}".strip() if extra else ERROR_REPLY_GUIDANCE
    return build_mode_guidance(mode, combined)


_DEFAULT_WAIT_BY_MODE: Final[dict[str, int]] = {
    "audit": 5,
    "bugfix": 5,
    "bug_or_visual_fix": 5,
    "troubleshooting": 5,
    "release_closeout": 6,
    "closeout": 6,
    "feature_update": 10,
    "refactor": 10,
    "new_project": 12,
}

_INACTIVE_CLOCK_PHASES: Final[frozenset[str]] = frozenset({
    "idle",
    "completed",
    "retired",
    "ready_to_ship",
    "audit_clean",
    "high_step_retirement",
    "ready_to_run",
    "pre_dispatch",
    "inspect_visual_artifacts",
})

_ACTIVE_CLOCK_PHASES: Final[frozenset[str]] = frozenset({
    "in_flight",
    "running",
    "launched",
    "headless_launched",
})
ACTIVE_CLOCK_PHASES: Final[frozenset[str]] = _ACTIVE_CLOCK_PHASES


def _resolve_display_tz() -> Any:
    """Lazily resolve DISPLAY_TZ via telemetry_scanner with safe ZoneInfo fallback."""
    try:
        from agy_nexus.telemetry_scanner import get_display_tz

        tz = get_display_tz()
        if tz is not None:
            return tz
    except Exception:
        pass
    try:
        return ZoneInfo("America/New_York")
    except Exception:
        return timezone.utc


def compute_checkin_target_clock(
    avg_step_seconds: float | None = None,
    remaining_steps: int | None = None,
    handoff_mode: str = "",
    now_epoch: float | None = None,
    is_running: bool = False,
    phase: str = "",
) -> dict[str, Any]:
    """Compute a deterministic [3, 18]-minute local wall-clock check-in target when running."""
    p_norm = (phase or "").strip().lower()
    if p_norm in _INACTIVE_CLOCK_PHASES or (not is_running and p_norm not in _ACTIVE_CLOCK_PHASES):
        return {"wait_minutes": None, "clock_label": "", "target_iso": ""}

    raw_minutes: int | None = None
    if avg_step_seconds is not None and remaining_steps is not None:
        try:
            avg_s = float(avg_step_seconds)
            rem_steps = int(remaining_steps)
            if math.isfinite(avg_s) and avg_s > 0 and rem_steps > 0:
                raw_minutes = round((avg_s * rem_steps) / 60.0)
        except (TypeError, ValueError, OverflowError):
            raw_minutes = None
    if raw_minutes is None:
        raw_minutes = _DEFAULT_WAIT_BY_MODE.get((handoff_mode or "").strip().lower(), 6)

    wait_minutes = max(3, min(18, int(raw_minutes)))
    base_epoch: float | None = None
    if now_epoch is not None:
        try:
            cand_epoch = float(now_epoch)
            if math.isfinite(cand_epoch):
                base_epoch = cand_epoch
        except (TypeError, ValueError, OverflowError):
            base_epoch = None
    if base_epoch is None:
        base_epoch = datetime.now(timezone.utc).timestamp()

    target_dt = datetime.fromtimestamp(
        base_epoch + wait_minutes * 60.0, tz=timezone.utc
    ).astimezone(_resolve_display_tz())
    clock_label = target_dt.strftime("%I:%M %p").lstrip("0")
    return {
        "wait_minutes": wait_minutes,
        "clock_label": clock_label,
        "target_iso": target_dt.isoformat(timespec="seconds"),
    }


def format_checkin_followup_label(base: str, clock_label: str, max_len: int = 36) -> str:
    """Format a <=max_len check-in chip label embedding the local wall-clock target time."""
    if max_len <= 0:
        return ""
    clean_base = " ".join(str(base or "").split()) or "Check Build"
    clean_clock = " ".join(str(clock_label or "").split())
    if not clean_clock:
        return clean_base if len(clean_base) <= max_len else (clean_base[: max(0, max_len - 3)].rstrip() + "...")[:max_len]
    full = f"{clean_base} try ~{clean_clock}"
    if len(full) <= max_len:
        return full
    suffix = f" try ~{clean_clock}"
    if len(suffix) < max_len:
        avail = max_len - len(suffix)
        head = clean_base[: max(1, avail - 3)].rstrip() + "..." if avail > 4 else clean_base[:avail].rstrip()
        if len(f"{head}{suffix}") <= max_len:
            return f"{head}{suffix}"
    return f"Check try ~{clean_clock}"[:max_len]

