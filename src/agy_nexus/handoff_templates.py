#!/usr/bin/env python3
"""
agy_nexus.handoff_templates — Proportional Execution Lifecycle & Security-Boundary Classifiers.
"""
from __future__ import annotations

import re

from agy_nexus.role_aliases import (
    CANONICAL_12_ROLES,
    PARTNER_CANONICAL_ROLES,
    ROLE_ALIASES,
    SUBAGENT_11_ROLES,
    _normalize_role_token,
)

_NEGATED_SECURITY_RE = re.compile(
    r"\b(?:non-(?:security|auth)|not\s+(?:touching|modifying|changing)\s+(?:(?:the|any|global|ui|css|layout)\s+){0,2}(?:security|auth|deadbolt|middleware))\b",
    re.IGNORECASE,
)

_SECURITY_SYMBOL_RE = re.compile(
    r"(?:middleware\.py|bridge_security\.py|bucket_api\.py|uploads\.py|media\.py|webhook_proxy\.py|"
    r"secrets\.env|PASS_HASH|PATH_SECRET|PRAXIS_MCP_TOKEN|POLYGLOT_MCP_TOKEN|HOST_BRIDGE_TOKEN|"
    r"verify_passphrase|verify_bridge_token|is_unlocked|is_client_ip_allowed|deadbolt|hmac)",
    re.IGNORECASE,
)

_SECURITY_KEYWORD_RE = re.compile(
    r"\b(?:auth|authentication|authorization|rbac|csrf|xss|sqli|ssrf|jwt|oauth|security|"
    r"passphrase|traversal|symlink|sandbox|cwe-\d+|command\s+injection)\b",
    re.IGNORECASE,
)

_DUAL_REVIEW_CONTEXT_RE = re.compile(
    r"\b(?:publish_to_github|release_closeout|release\s+closeout)\b|"
    r"\b(?:security|auth|authentication|authorization|rbac|csrf|xss|sqli|ssrf|jwt|oauth|passphrase)\s+"
    r"(?:audit|review|fix|gate|guard|boundary|bypass|flow|token|hash|hmac|middleware|check|policy|hardening|bug|vulnerability|model|layer|isolation|issue|route|endpoint|leak)\b|"
    r"\b(?:path\s+traversal|symlink\s+(?:escape|bypass|guard)|command\s+injection|fix\s+(?:xss|sqli|csrf|ssrf))\b|"
    r"\b(?:audit|review|harden|bypass|fix|enforce)\s+(?:[\w-]+\s+)?(?:security|authentication|authorization|xss|sqli|csrf|ssrf)\b",
    re.IGNORECASE,
)


def _strip_negated_security_phrases(text: str) -> str:
    return _NEGATED_SECURITY_RE.sub(" ", text or "")


def touches_security_boundary(body_clean: str) -> bool:
    """Return True when handoff text indicates security, auth, deadbolt, crypto, or middleware scope."""
    cleaned = _strip_negated_security_phrases(body_clean)
    return bool(_SECURITY_SYMBOL_RE.search(cleaned) or _SECURITY_KEYWORD_RE.search(cleaned))


def should_inject_dual_review(research_markdown: str, handoff_mode: str = "") -> bool:
    """Return True only when release closeout, publishing, or genuine security/auth/deadbolt boundaries are in scope."""
    if (handoff_mode or "").strip().lower() in ("release_closeout", "closeout"):
        return True
    cleaned = _strip_negated_security_phrases(research_markdown)
    return bool(_SECURITY_SYMBOL_RE.search(cleaned) or _DUAL_REVIEW_CONTEXT_RE.search(cleaned))


_DELIVERABLE_ITEM_RE = re.compile(
    r"(?:^|\n)\s*(?:\d{1,2}[.)]|[-*]\s*\[\s*[xX ]?\s*\]|#{2,3}\s+\d{1,2}\.)\s+",
)


def count_deliverables(body_clean: str) -> int:
    """Count numbered/checkbox/section deliverables in a handoff specification."""
    return len(_DELIVERABLE_ITEM_RE.findall(body_clean or ""))


def resolve_execution_mode_with_reason(
    raw_exec_mode: str,
    eff_handoff_mode: str,
    body_clean: str,
    allow_chained_publish: bool,
    resume_headless: bool,
    target_agent_role: str = "",
) -> tuple[str, bool, str]:
    """Resolve effective execution_mode plus (coerced_from_fast, advisory_reason)."""
    mode_norm = (raw_exec_mode or "auto").strip().lower()
    sec_hit = touches_security_boundary(body_clean)
    deliv_count = count_deliverables(body_clean)
    heavy_feature = (
        eff_handoff_mode == "feature_update"
        and (len(body_clean or "") > 2200 or deliv_count >= 3 or sec_hit)
    )
    if mode_norm == "plan":
        return "plan", False, ""
    if mode_norm == "fast":
        if eff_handoff_mode in ("prototype", "rapid_prototype") or normalize_target_agent_role(target_agent_role) == "rapid-prototyper":
            return "plan", True, "Coerced execution_mode='fast' -> 'plan' for strong-spec prototype."
        if eff_handoff_mode == "new_project":
            return "plan", True, "Coerced execution_mode='fast' -> 'plan' for new_project architecture."
        if heavy_feature:
            return (
                "plan",
                True,
                f"Coerced execution_mode='fast' -> 'plan' for multi-deliverable/complex feature_update (chars={len(body_clean or '')}, deliverables={deliv_count}).",
            )
        return "fast", False, ""
    if is_prototype_dispatch(eff_handoff_mode, target_agent_role):
        return "plan", False, ""
    if eff_handoff_mode == "new_project":
        return "plan", False, ""
    if allow_chained_publish and resume_headless and not heavy_feature and not sec_hit:
        return "fast", False, ""
    if eff_handoff_mode == "release_closeout":
        return "fast", False, ""
    if (
        eff_handoff_mode == "bug_or_visual_fix"
        and len(body_clean or "") < 6500
        and not sec_hit
    ):
        return "fast", False, ""
    return "plan", False, ""


def resolve_effective_execution_mode(
    raw_exec_mode: str,
    eff_handoff_mode: str,
    body_clean: str,
    allow_chained_publish: bool,
    resume_headless: bool,
    target_agent_role: str = "",
) -> str:
    """Resolve 'auto' execution mode proportionally to task scope and security risk."""
    eff_mode, _, _ = resolve_execution_mode_with_reason(
        raw_exec_mode, eff_handoff_mode, body_clean, allow_chained_publish, resume_headless, target_agent_role=target_agent_role
    )
    return eff_mode


def is_surgical_fast_path(
    eff_exec_mode: str,
    eff_handoff_mode: str,
    body_clean: str,
    target_agent_role: str = "",
) -> bool:
    """Return True when a release_closeout or compact non-security bugfix qualifies for Main-Chat fast-path execution."""
    if is_prototype_dispatch(eff_handoff_mode, target_agent_role):
        return False
    if eff_exec_mode != "fast":
        return False
    if eff_handoff_mode == "release_closeout":
        return True
    return eff_handoff_mode == "bug_or_visual_fix" and not touches_security_boundary(body_clean)


_CANONICAL_ROLE_ALLOWLIST = ", ".join(f"`{role}`" for role in SUBAGENT_11_ROLES)
_CANONICAL_12_ROLE_SET = frozenset(CANONICAL_12_ROLES)

_THIN_COORDINATOR_LAW = (
    "**Thin-Coordinator Law**: Main Chat (`swarm-orchestrator` on `Gemini 4 Carbon`) stays a lightweight `< 250`-step coordinator and MUST obey the **11-role Canonical Subagent Allowlist** "
    f"({_CANONICAL_ROLE_ALLOWLIST}; 12 permanent roles total including `swarm-orchestrator`). "
    "Never invent task-prefixed or ad-hoc `TypeName`s (e.g., `wave1-secondary-sentinel`, `diff-auditor`) or fall back to built-in `\"research\"` / `\"self\"`. "
    "If any canonical subagent role is missing from `<subagents>`, register that exact canonical role via `define_subagent` before `invoke_subagent`."
)


_DIRECT_ROLE_NAMES = frozenset({"main-agent", "main_agent", "main agent"})


def _clean_role_input(target_agent_role: str = "") -> str:
    return (target_agent_role or "").strip().lower().strip("`").strip()


def normalize_target_agent_role(target_agent_role: str = "") -> str:
    """Resolve canonical 12-role or legacy alias target_agent_role strings via role_aliases."""
    cleaned = _clean_role_input(target_agent_role)
    if not cleaned:
        return ""
    if cleaned in _DIRECT_ROLE_NAMES:
        return "main-agent"
    mapped = ROLE_ALIASES.get(_normalize_role_token(cleaned), "")
    return mapped if mapped in _CANONICAL_12_ROLE_SET else ""


def is_valid_target_agent_role(target_agent_role: str = "") -> bool:
    """Return True when target_agent_role is a canonical 12-role name, known legacy alias, or Main Agent direct target."""
    return bool(normalize_target_agent_role(target_agent_role))


def is_prototype_dispatch(eff_handoff_mode: str = "", target_agent_role: str = "") -> bool:
    """Return True when a handoff uses prototype mode or targets rapid-prototyper."""
    if (eff_handoff_mode or "").strip().lower() in ("prototype", "rapid_prototype"):
        return True
    return normalize_target_agent_role(target_agent_role) == "rapid-prototyper"


def is_partner_conservation_active(quota_and_pools: dict | None = None, today_iso: str | None = None) -> bool:
    """Return True when the live Dual-Pool snapshot triggers the SHIFT_PARTNER conservation alert (fail-open to False)."""
    if not isinstance(quota_and_pools, dict):
        return False
    try:
        from agy_nexus.usage_calibrator import evaluate_calibrator_alerts

        alerts = evaluate_calibrator_alerts(quota_and_pools, today_iso=today_iso, agent_specs=[])
    except Exception:  # noqa: BLE001 - quota telemetry must never block handoff generation
        return False
    return any(str(a.get("code") or "") == "SHIFT_PARTNER" for a in alerts if isinstance(a, dict))


def resolve_partner_mode(target_agent_role: str = "", quota_and_pools: dict | None = None) -> bool:
    """Direct (no Google subagent dispatch) lifecycle applies for Main Agent / partner role targets (canonical or legacy), or when Google weekly conservation is active."""
    cleaned = _clean_role_input(target_agent_role)
    if cleaned in _DIRECT_ROLE_NAMES:
        return True
    canonical = ROLE_ALIASES.get(_normalize_role_token(cleaned), "")
    return canonical in PARTNER_CANONICAL_ROLES or is_partner_conservation_active(quota_and_pools)


_FOREGROUND_POLL_NOTE = (
    "Use 9-second synchronous foreground command polling (`WaitMsBeforeAsync=9000` / foreground wait loops — avoiding intermediate idle planner turns on headless runs without a GUI tab) "
    "and rotate sessions at 450-500 steps."
)

_FAST_DISPATCH_BLOCK = (
    "2. **Surgical Edit (`<= 500L`/file)**: Apply edits directly in Main Chat (`<= 500` lines/file, `650L` ceiling, functions `<= 100` lines), update `docs/WORKFLOWS.md` if behavior changed, and preserve `PWA_ASSETS` + `web/sw.js` parity if `web/` changed. "
    f"{_FOREGROUND_POLL_NOTE}\n"
)

_DEFAULT_DISPATCH_BLOCK = (
    "2. **Implement (Parallel Surgeon Dispatch Matrix — Hydrogen-First Routing)**: Delegate multi-file work (`1–2` owned files per dispatch, `40–80` target steps, hard `<= 120` cap, `<= 500L`/file, `650L` ceiling, functions `<= 100L`; surgeons inspect known targets via single-symbol AST reads first (`polyglot_outline(..., symbol=...)`, mandatory `symbol=` on `>=300L` files, `<20 KB`)):\n"
    "   - `gemini-surgeon` (`targetModel: \"Gemini 4 Hydrogen\"`, `High` effort — **DEFAULT**): backend/state/algorithmic Python, API routes, DOM wiring, test files, mechanical edits, docs, and everyday HTML/CSS modules (`2–4` files, `1–2` owned files/dispatch).\n"
    "   - `gemini-specialist` (`targetModel: \"Gemini 4 Neon\"`, `Medium` effort — **STRICTLY RESERVED**): complex UI layout, CSS grids, intricate SVG/ECharts geometry, and multi-viewport grid math only.\n"
    "   - `rapid-prototyper` (`targetModel: \"Gemini Helium\"`, `High` effort, `30–60` target steps, hard `<= 90` cap): greenfield scratch UI layouts, standalone SVG/diagram components & net-new isolated test suites (`390px`/`860px`/`1440px`, 4 Quiet UI themes, loading/empty/error states; isolated worktree optional unless editing shared tracked files) + Strong-Spec Guardrail Contract for first-pass prototyping.\n"
    "   - `lead-architect` (`targetModel: \"Gemini 4 Carbon\"`, `High` effort, `40–75` target steps, hard `<= 90` cap): `6+ cross-module files` OR any `4+ file multi-surgeon wave` needing `OWNED_FILES` splits & 1M+ context blueprinting.\n"
    f"   Update `docs/WORKFLOWS.md` whenever behavior changes. {_FOREGROUND_POLL_NOTE}\n"
)

def _build_strong_spec_guardrail_block(partner_mode: bool = False) -> str:
    """Build Strong-Spec prototype guardrail block, omitting Gemini Helium phrasing when partner_mode=True."""
    exploratory_subject = "Prototype creative freedom" if partner_mode else "Gemini Helium creative freedom"
    role_tag = "Partner Prototype" if partner_mode else "`rapid-prototyper`"
    return (
        f"\n### Strong-Spec Rapid-Prototyper Guardrail Contract ({role_tag})\n"
        "- **Hard Invariants (Zero Deviation Permitted)**: Quiet UI layer & semantic theme tokens (zero raw magic hex soup, zero `!important`), "
        "`390px` / `860px` / `1440px` responsive breakpoints, exact backend-to-frontend API routes, JSON fields, DOM IDs & data hooks, "
        "safe DOM construction (`textContent`/sanitizer, zero unguarded `innerHTML`), loading/empty/error states, "
        "never modifying auth/security/lease middleware, never committing/pushing directly to `main`/`develop`, "
        "and `<= 500L` modular hygiene (`<= 100L` functions).\n"
        f"- **Bounded Exploratory Envelope**: {exploratory_subject} is strictly limited to spacing rhythm, draft micro-copy, "
        "and competing layout compositions inside a standalone scratch prototype preview or new isolated test files (isolated worktree optional unless editing shared tracked files) prior to Carbon + Hydrogen/Neon production promotion.\n"
    )


STRONG_SPEC_GUARDRAIL_BLOCK = _build_strong_spec_guardrail_block(partner_mode=False)

_PARTNER_DISPATCH_BLOCK = (
    "2. **Implement (Main Agent Direct — Partner-Conserving, Gemini IDE Pool at 0% spend)**: Execute the Wave directly in Main Agent; do **NOT** spawn any Google subagent "
    "(`gemini-specialist`, `lead-architect`, `gemini-surgeon`, `rapid-prototyper`, `repo-scout`, `test-auditor`, `primary-sentinel`, `secondary-sentinel`) and do **NOT** pause for plan-mode approval (pre-scoped handoffs proceed immediately; slash `plan` is for raw ad-hoc chats only). "
    f"Keep files `<= 500L` (`650L` ceiling, functions `<= 100L`) and update `docs/WORKFLOWS.md` whenever behavior changes. {_FOREGROUND_POLL_NOTE}\n"
    "   - Optional delegation: only `partner-specialist` (`Claude Sonnet 5.5`, `1–2` owned files, `40–80` target steps, hard `<= 120` cap) or `partner-backup` on a genuinely Claude-led session (Anti-Masquerade: never spoof model identity on a Gemini tab).\n"
    "3. **Verify (Main Agent Direct)**: Run targeted single-file `pytest <touched_test_file>` checks mid-wave and save the full `pytest` + `--self-test` + `agy-visual-matrix` sweep for closeout with bounded flags (optionally include a 3-line `gotchas` summary via `praxis_update_handoff` / `reconcile_completed_tickets`). For review use `praxis_cloud_review` and, if needed, Mode B `partner-sentinel` (`Claude Sonnet 5.5`, `30–55` target steps, hard `<= 60`-step cap) on a genuinely Claude-led session fed strictly a pre-built `review_diff.patch` (`praxis_review_bundle`) + bounded test/lint digest (`bounded_check.py`) with ZERO broad repo scans or shell commands. Never fall back to `\"research\"` / `\"self\"` or any Google subagent.\n"
)

_PARTNER_VISUAL_STEP = (
    "4. **Visual & Preview Gate**: If any `.html`, `.css`, or frontend `.js` files were modified, run `agy-visual-matrix --matrix ...` directly in Main Agent across `390px` / `860px` / `1440px` (no `test-auditor`). "
    "When `allow_chained_publish=False`, halt at local staging + preview without pushing (restart `ag-bridge-mcp` whenever Python/web files change).\n"
)


def build_execution_lifecycle_footer(
    eff_exec_mode: str,
    eff_handoff_mode: str,
    body_clean: str,
    partner_mode: bool = False,
    target_agent_role: str = "",
) -> str:
    """Return proportional Tier 1 Surgical Fast-Path or Tier 2 Full 4-Step Dual-Review footer."""
    if is_surgical_fast_path(eff_exec_mode, eff_handoff_mode, body_clean, target_agent_role=target_agent_role):
        verify_step = (
            "3. **Release Gate & Verification**: Run targeted `pytest <touched_test_file>` checks mid-wave and save the full `pytest` + `--self-test` sweep for closeout (directly or 1 bounded `test-auditor` pass). Run `praxis_cloud_review` FIRST on Gemini API Budget (`0%` IDE pool cost, supporting automatic dual Helium+Carbon review on security changes) on unreviewed diffs before publishing/closing out; spawn IDE `primary-sentinel` + `secondary-sentinel` subagents ONLY as fallback when `praxis_cloud_review` returns `UNCONFIGURED`, `BUDGET_LOW`, or `API_ERROR` — passing pre-built `review_diff.patch` (`praxis_review_bundle`) + bounded test/lint digest (`bounded_check.py`) under a hard `<= 60`-step cap (`30–55` target steps, ZERO broad repo scans or shell commands). Optionally include a 3-line `gotchas` summary via `praxis_update_handoff` / `reconcile_completed_tickets`.\n"
            if eff_handoff_mode == "release_closeout"
            else "3. **Fast Verification**: Run targeted single-file `pytest <touched_test_file>` checks mid-wave and save the full `pytest` + `--self-test` sweep for closeout (directly or 1 quick `test-auditor` pass). When `4+` source modules or security/auth boundaries change, run `praxis_cloud_review` FIRST on Gemini API Budget (`0%` IDE pool cost, supporting automatic dual Helium+Carbon review on security changes) and spawn IDE `primary-sentinel` + `secondary-sentinel` ONLY as fallback when `praxis_cloud_review` returns `UNCONFIGURED`, `BUDGET_LOW`, or `API_ERROR` — passing pre-built `review_diff.patch` (`praxis_review_bundle`) + bounded test/lint digest (`bounded_check.py`) under a hard `<= 60`-step cap (`30–55` target steps, ZERO broad repo scans or shell commands; skipping dual-review otherwise). Optionally include a 3-line `gotchas` summary via `praxis_update_handoff` / `reconcile_completed_tickets`.\n"
        )
        footer = (
            "\n---\n\n"
            "## Surgical Fast-Path Lifecycle (`fast` Mode — Thin-Coordinator Direct)\n\n"
            f"- {_THIN_COORDINATOR_LAW}\n\n"
            "1. **Direct Scout (Single-Symbol AST Reads First — `polyglot_outline` / `view_file`)**: Read attached `SKILL.md` contracts and inspect `1–2 known files` directly in **Main Chat (`swarm-orchestrator` on `Gemini 4 Carbon`)** via `agy-praxis-mcp` / `serena`. Prefer single-symbol AST reads (`polyglot_outline(..., symbol=...)` — mandatory `symbol=` on `>=300L` files, `<20 KB` — or `symbol:<path>#<sym>`) before full-file reads whenever inspecting known functions, classes, or CSS blocks (`85–95%` fewer read tokens). Do **NOT** spawn `repo-scout` or surgeons when `< 3` files are touched.\n"
            + _FAST_DISPATCH_BLOCK
            + verify_step
            + "4. **Local Restart & Preview**: Restart `ag-bridge-mcp` whenever Python/web files change, run 1 concise browser check when `web/` UI changed, and halt at local staging if `allow_chained_publish=False`.\n"
        )
    elif partner_mode:
        footer = (
            "\n---\n\n"
            "## Mandatory 4-Step Execution Lifecycle & Thin-Coordinator Verification Gate (Partner-Conserving Dispatch)\n\n"
            f"- {_THIN_COORDINATOR_LAW}\n\n"
            "1. **Direct Scout (Single-Symbol AST Reads First — `agy-praxis-mcp` / Serena LSP)**: Read attached `SKILL.md` contracts first and prefer single-symbol AST reads (`polyglot_outline(..., symbol=...)` — mandatory `symbol=` on `>=300L` files, `<20 KB` — or `symbol:<path>#<sym>`) before full-file reads when inspecting known functions, classes, or CSS blocks (`85–95%` fewer read tokens) directly in Main Agent via `agy-praxis-mcp` (`polyglot_map`, `polyglot_search`, `polyglot_outline`) or `serena` LSP. Do **NOT** spawn `repo-scout`.\n"
            + _PARTNER_DISPATCH_BLOCK
            + _PARTNER_VISUAL_STEP
        )
    else:
        footer = (
            "\n---\n\n"
            "## Mandatory 4-Step Execution Lifecycle & Thin-Coordinator Verification Gate\n\n"
            f"- {_THIN_COORDINATOR_LAW}\n\n"
            "1. **Scout (Single-Symbol AST Reads First — `agy-praxis-mcp` / Serena LSP / `repo-scout`)**: Read attached `SKILL.md` contracts first. `swarm-orchestrator`, scouts, and surgeons MUST prefer single-symbol AST reads (`polyglot_outline(..., symbol=...)` — mandatory `symbol=` on `>=300L` files, `<20 KB` — or `symbol:<path>#<sym>`) before full-file reads whenever inspecting known functions, classes, or CSS blocks (`85–95%` fewer read tokens). Scope routing: `1–2 known files` -> `swarm-orchestrator` direct `polyglot_outline(..., symbol=...)` (`agy-praxis-mcp` / `serena` LSP); `3–6 coupled files` -> `repo-scout` (`Gemini 4 Hydrogen`, `Medium` effort, `20–45` target steps, hard `<= 55` cap) to locate connected routes, static allowlists (e.g., `PWA_ASSETS`), caches, and responsive containers; `6+ cross-module files` OR any `4+ file multi-surgeon wave` needing `OWNED_FILES` splits -> `lead-architect` (`Gemini 4 Carbon`, `High` effort, `40–75` target steps, hard `<= 90` cap).\n"
            "   - Optional Cloud Plan (`4+` file waves): When Gemini API Budget is healthy, optionally run `praxis_cloud_plan` for wave/symbol blueprinting (falling back cleanly to Polyglot/`lead-architect` if `UNCONFIGURED` or `BUDGET_LOW`).\n"
            + _DEFAULT_DISPATCH_BLOCK
            + "3. **Audit (`test-auditor` & `praxis_cloud_review`-First Review)**: Run targeted single-file `pytest <touched_test_file>` checks during intermediate waves and save the full `pytest` suite + `--self-test` sweep for the single closeout `test-auditor` (`Gemini 4 Hydrogen`, `Low` effort, `40–80` steps) pass (bounded flags). Optionally include a concise 3-line `gotchas` summary via `praxis_update_handoff` / `reconcile_completed_tickets`. Run `praxis_cloud_review` FIRST on Gemini API Budget (`0%` IDE pool cost, supporting automatic dual Helium+Carbon review on security changes); spawn Tab 1 IDE `primary-sentinel` (`Gemini 4 Carbon`) + `secondary-sentinel` (`Gemini 4 Neon`) subagents ONLY as fallback when `praxis_cloud_review` returns `UNCONFIGURED`, `BUDGET_LOW`, or `API_ERROR` — strictly shell-free read-only with a **hard `<= 60`-step cap (`30–55` target steps)**, fed pre-built `review_diff.patch` (`praxis_review_bundle`) + bounded test/lint digest (`bounded_check.py`) and touched `Lstart-Lend` spans for ZERO broad repo scans or shell commands (`0%` Partner quota; never `\"research\"` or `partner-sentinel` on Gemini tabs!). Escalate Strike-2 blockers via a `<3k` brief to Tab 2 (`partner-specialist` / Mode B `partner-sentinel`, or `partner-backup` for pool failover).\n"
            "4. **Visual & Preview Gate**: If any `.html`, `.css`, or frontend `.js` files were modified, `swarm-orchestrator` MUST delegate `pytest` + `~/.gemini/config/skills/visual-architecture-system/scripts/verify_visual_contract.py --matrix ...` together in **one bounded `test-auditor` (`Gemini 4 Hydrogen`, `Low` effort) call** (leveraging `~/.cache/agy_visual_cache` instead of running multi-step screenshot loops in Main Chat), saving desktop + mobile screenshots to the session artifact directory and testing locked/unlocked flows across `390px` / `860px` / `1440px` on the target app's real port. When `allow_chained_publish=False`, halt at local staging + preview without pushing or redeploying (restarting `ag-bridge-mcp` whenever Python/web files change so fixes take effect in memory immediately).\n"
            "   - Optional Visual Audit: When Gemini API Budget is healthy, optionally run `praxis_visual_audit` on captured matrix PNGs (falling back cleanly to local `test-auditor` checks if `UNCONFIGURED` or `BUDGET_LOW`).\n"
        )
    if is_prototype_dispatch(eff_handoff_mode, target_agent_role):
        return footer + _build_strong_spec_guardrail_block(partner_mode=partner_mode)
    return footer


def build_existing_session_lifecycle_text(
    eff_exec_mode: str,
    eff_handoff_mode: str,
    body_clean: str,
    gate_directive: str,
    partner_mode: bool = False,
    target_agent_role: str = "",
) -> str:
    """Return proportional lifecycle instructions for follow-up wakeup prompts on existing sessions."""
    if is_surgical_fast_path(eff_exec_mode, eff_handoff_mode, body_clean, target_agent_role=target_agent_role):
        text = (
            "Follow the Surgical Fast-Path Lifecycle (Thin-Coordinator Direct):\n"
            f"- {_THIN_COORDINATOR_LAW}\n"
            "1. Scout: Read attached SKILL.md contracts and inspect 1–2 known files via single-symbol AST reads (polyglot_outline(..., symbol=...) — mandatory symbol= on >=300L files, <20 KB — or symbol:<path>#<sym>) before full-file reads when inspecting known functions, classes, or CSS blocks (85-95% fewer read tokens) via polyglot_outline / view_file / serena (skip repo-scout and surgeons when < 3 files).\n"
            f"2. Implement: Apply surgical edits directly in Main Chat (<= 500L/file, 650L ceiling, functions <= 100L) and update docs/WORKFLOWS.md if behavior changed. {_FOREGROUND_POLL_NOTE}\n"
            "3. Verify: Run targeted single-file pytest <touched_test_file> checks mid-wave and save the full pytest + --self-test sweep for closeout (directly or 1 quick test-auditor pass). When 4+ source modules or security/auth boundaries change, run praxis_cloud_review FIRST on Gemini API Budget (0% IDE pool cost, supporting automatic dual Helium+Carbon review on security changes) and spawn IDE primary-sentinel + secondary-sentinel ONLY as fallback when praxis_cloud_review returns UNCONFIGURED, BUDGET_LOW, or API_ERROR — passing pre-built review_diff.patch (praxis_review_bundle) + bounded test/lint digest (bounded_check.py) under a hard <= 60-step cap (30-55 target steps, ZERO broad repo scans or shell commands; skipping dual-review otherwise); optionally include a 3-line gotchas summary when closing waves via praxis_update_handoff / reconcile_completed_tickets.\n"
            f"4. Gate: {gate_directive}"
        )
    elif partner_mode:
        text = (
            "Follow the Partner-Conserving 4-Step Execution Lifecycle (Thin-Coordinator Hybrid):\n"
            f"- {_THIN_COORDINATOR_LAW}\n"
            "1. Scout: Read attached SKILL.md contracts first and prefer single-symbol AST reads (polyglot_outline(..., symbol=...) — mandatory symbol= on >=300L files, <20 KB — or symbol:<path>#<sym>) before full-file reads when inspecting known functions, classes, or CSS blocks (85-95% fewer read tokens) directly in Main Agent via agy-praxis-mcp or serena LSP (do not spawn repo-scout).\n"
            + _PARTNER_DISPATCH_BLOCK
            + _PARTNER_VISUAL_STEP
            + f"Gate: {gate_directive}"
        )
    else:
        text = (
            "Follow the Mandatory 4-Step Execution Lifecycle (Thin-Coordinator Hybrid):\n"
            f"- {_THIN_COORDINATOR_LAW}\n"
            "1. Scout: Read attached SKILL.md contracts first. swarm-orchestrator, scouts, and surgeons MUST prefer single-symbol AST reads (polyglot_outline(..., symbol=...) — mandatory symbol= on >=300L files, <20 KB — or symbol:<path>#<sym>) before full-file reads whenever inspecting known functions, classes, or CSS blocks (85-95% fewer read tokens). Scope routing: 1–2 known files -> swarm-orchestrator direct polyglot_outline(..., symbol=...) via agy-praxis-mcp / serena LSP; 3–6 coupled files -> repo-scout (Gemini 4 Hydrogen, Medium effort, 20–45 target steps, hard <= 55 cap); 6+ cross-module files OR any 4+ file multi-surgeon wave needing OWNED_FILES splits -> lead-architect (Gemini 4 Carbon, High effort, 40–75 target steps, hard <= 90 cap). Optionally run praxis_cloud_plan for 4+ file waves when Gemini API Budget is healthy (falling back cleanly to Polyglot/lead-architect if UNCONFIGURED or BUDGET_LOW).\n"
            f"2. Implement (Parallel Surgeon Dispatch Matrix — Hydrogen-First Routing, 1-2 owned files/dispatch, 40-80 target steps, hard <= 120 cap, <= 500L/file, 650L ceiling, functions <= 100L; prefer single-symbol AST reads first): gemini-surgeon (Gemini 4 Hydrogen, High effort — DEFAULT: backend/state/algorithmic Python, API routes, DOM wiring, test files, mechanical edits, docs, everyday HTML/CSS across 2-4 files), gemini-specialist (Gemini 4 Neon, Medium effort — STRICTLY RESERVED: complex UI layout, CSS grids, intricate SVG/ECharts geometry & multi-viewport grid math), rapid-prototyper (Gemini Helium, High effort, 30–60 target steps, hard <= 90 cap: greenfield scratch UI layouts, standalone SVG/diagram components & net-new isolated test suites across 390px/860px/1440px, 4 Quiet UI themes, loading/empty/error states; isolated worktree optional unless editing shared tracked files + Strong-Spec Guardrail Contract for first-pass prototyping), lead-architect (Gemini 4 Carbon, High effort, 40–75 target steps, hard <= 90 cap: 6+ cross-module files OR any 4+ file multi-surgeon wave needing OWNED_FILES splits & 1M+ context blueprinting). Update docs/WORKFLOWS.md whenever behavior changes. {_FOREGROUND_POLL_NOTE}\n"
            "3. Audit: Run targeted single-file pytest <touched_test_file> checks mid-wave and save the full pytest suite + --self-test sweep + (if .html/.css/.js changed) ~/.gemini/config/skills/visual-architecture-system/scripts/verify_visual_contract.py --matrix ... for the single closeout test-auditor (Gemini 4 Hydrogen, Low effort, 40-80 steps) pass (leveraging ~/.cache/agy_visual_cache instead of Main Chat screenshot loops, saving desktop + mobile screenshots to the session artifact directory across 390px / 860px / 1440px locked/unlocked flows). Optionally include a 3-line gotchas summary when closing waves via praxis_update_handoff / reconcile_completed_tickets. Run praxis_cloud_review FIRST on Gemini API Budget (0% IDE pool cost, supporting automatic dual Helium+Carbon review on security changes); spawn Tab 1 IDE primary-sentinel (Gemini 4 Carbon) + secondary-sentinel (Gemini 4 Neon) subagents ONLY as fallback when praxis_cloud_review returns UNCONFIGURED, BUDGET_LOW, or API_ERROR — strictly shell-free read-only with a hard <= 60-step cap (30-55 target steps), fed pre-built review_diff.patch (praxis_review_bundle) + bounded test/lint digest (bounded_check.py) and touched Lstart-Lend spans for ZERO broad repo scans or shell commands (0% Partner quota; never \"research\" or partner-sentinel on Gemini tabs!). Escalate Strike-2 blockers via a <3k brief to Tab 2 (partner-specialist / Mode B partner-sentinel, or partner-backup for pool failover).\n"
            f"4. Gate: If UI changed, confirm the single bounded test-auditor --matrix verification passed (optionally running praxis_visual_audit on captured matrix PNGs when Gemini API Budget is healthy, falling back cleanly if UNCONFIGURED or BUDGET_LOW); restart ag-bridge-mcp whenever Python/web files change; {gate_directive}"
        )
    if is_prototype_dispatch(eff_handoff_mode, target_agent_role):
        return text.rstrip("\n") + "\n" + _build_strong_spec_guardrail_block(partner_mode=partner_mode)
    return text

