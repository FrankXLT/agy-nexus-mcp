#!/usr/bin/env python3
"""
agy_nexus.reply_guidance — Two-Speed Mobile Reply Standards, Mode Shapes & Chip Guidance.
"""

from __future__ import annotations

from typing import Final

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
    "bullets vs 3+ col tables. End with <FollowUp label=\"...\" query=\"@Agy Nexus Mcp ...\" /> or "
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
