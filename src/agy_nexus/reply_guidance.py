#!/usr/bin/env python3
"""
agy_nexus.reply_guidance — Two-Speed Mobile Reply Standards, Mode Shapes & Chip Guidance.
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
        "Top Fast Scan: plain 1-2 sentence headline with zero filler openers, "
        "3-bullet Roadmap (Just finished, Now, Up next) on multi-step work, "
        "and 1-line summary or decision bullets with **bold 2-4 word leads**."
    ),
    "bottom_layer": (
        "Bottom layer: Key Details and Notes (2-4 human-sentence bullets) + quiet 1-line Receipt "
        "(Project · Pass & Ticket · Steps & Tests · plain-label link) + 1-tap @Agy Nexus Mcp chip."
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
    "status_checkin",
    "handoff_launch",
    "brainstorming",
    "troubleshooting",
)

REPLY_MODE_SHAPES: Final[dict[str, dict[str, object]]] = {
    "status_checkin": {
        "id": "status_checkin",
        "title": "Status Check-In and Code Exploration",
        "roadmap": True,
        "sections": (
            "Headline",
            "Roadmap",
            "Done & Running Now",
            "Key Details and Notes",
            "Receipt",
            "FollowUp",
        ),
        "summary": (
            "MODE Status Check-In: Plain headline -> 3-bullet Roadmap (Just finished, Now, Up next) "
            "-> Done & Running Now (plain prose for functions/flags/paths, no code pills) "
            "-> Key Details and Notes -> 1-line Receipt -> 1-tap <FollowUp>."
        ),
    },
    "handoff_launch": {
        "id": "handoff_launch",
        "title": "Handoff Launch or Approval",
        "roadmap": True,
        "sections": (
            "Goal",
            "Roadmap",
            "What Changes",
            "Guardrails",
            "Key Details and Notes",
            "Launch Card",
            "FollowUp",
        ),
        "summary": (
            "MODE Handoff Launch: Plain Goal -> 3-bullet Roadmap -> What Changes (3-5 plain-prose outcome bullets) "
            "-> Guardrails (branch & remote push OFF/ON) -> Key Details and Notes -> verbatim 4-line "
            "Launch Card (U+2003 em-spaces) -> 1-tap <FollowUp>."
        ),
    },
    "brainstorming": {
        "id": "brainstorming",
        "title": "Brainstorming and Strategy",
        "roadmap": False,
        "sections": (
            "Core Trade-Off",
            "Stacked Options",
            "Recommendation",
            "Key Details and Notes",
            "ElicitationsGroup",
        ),
        "summary": (
            "MODE Brainstorming: 2-sentence trade-off -> 2-3 stacked vertical options "
            "(Name, How it works, Pro and Con in plain prose, no code pills) -> Recommendation "
            "-> Key Details and Notes -> <ElicitationsGroup> 1-tap choices."
        ),
    },
    "troubleshooting": {
        "id": "troubleshooting",
        "title": "Troubleshooting and Review Audits",
        "roadmap": True,
        "sections": (
            "Verdict",
            "Roadmap",
            "Needs Attention",
            "Verified Green",
            "Key Details and Notes",
            "Receipt",
            "FollowUp",
        ),
        "summary": (
            "MODE Troubleshooting & Audits: 1-sentence Verdict -> 3-bullet Roadmap -> Needs Attention "
            "(translate error codes, paths, flags, and functions into plain prose, no code pills) "
            "-> Verified Green -> Key Details and Notes -> 1-line Receipt -> 1-tap <FollowUp>."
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
    "troubleshoot": "troubleshooting",
    "troubleshooting": "troubleshooting",
    "troubleshooting and visual audits": "troubleshooting",
    "audit": "troubleshooting",
    "review_audit": "troubleshooting",
    "review audit": "troubleshooting",
    "review": "troubleshooting",
}

REPLY_PROMPT_GUIDANCE: Final[str] = (
    "TWO-SPEED MOBILE REPLY: Fast Scan = plain 1-2 sentence headline (no filler), 3-bullet Roadmap "
    "(Just finished/Now/Up next), **bold-lead** 1-line bullets; Bottom = Key Details and Notes + 1-line "
    "Receipt. Use project + #ticket in prose (UUIDs only in query attrs). Translate internal functions, "
    "parameter flags, error status codes, and file paths into plain everyday prose—never inline backtick "
    "grey pills (backticks strictly for copy-paste runnable commands); plain text numbers/branches, stacked "
    "bullets vs 3+ col tables. When running, show local clock check-in target (try ~10:08 PM) vs relative "
    "minutes; omit timers when idle/awaiting approval. End with <FollowUp label=\"...\" query=\"@Agy Nexus Mcp ...\" /> or "
    "<ElicitationsGroup message=\"...\"><Elicitation label=\"...\" query=\"@Agy Nexus Mcp ...\" />"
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
    paren = f"{clean_base} (~{clean_clock})"
    if len(paren) <= max_len:
        return paren
    suffix = f" try ~{clean_clock}"
    if len(suffix) < max_len:
        avail = max_len - len(suffix)
        head = clean_base[: max(1, avail - 3)].rstrip() + "..." if avail > 4 else clean_base[:avail].rstrip()
        if len(f"{head}{suffix}") <= max_len:
            return f"{head}{suffix}"
    return f"Check try ~{clean_clock}"[:max_len]

