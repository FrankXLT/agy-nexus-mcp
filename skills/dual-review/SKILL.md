---
name: dual-review
description: Bundled PR & diff review skill defaulting to single-shot API Code Review (praxis_cloud_review at 0% IDE pool cost) and falling back to post-November-30 sentinels (Gemini 4 Neon, Gemini 4 Carbon, Claude Sonnet 5.5) only when UNCONFIGURED or BUDGET_LOW.
---

# `dual-review` — Tier-0 API Code Review & Sentinel Fallback Gate

Always gate code review by **quota cost first**: run single-shot **API Code Review** (`praxis_cloud_review`) before spawning multi-turn IDE sentinel subagents.

## 1. Tier-0 Default: Single-Shot `API Code Review` (`praxis_cloud_review`)
1. Run `praxis_cloud_review(workspace=..., base_ref=..., release_closeout=...)` first inside the IDE via `agy-praxis-mcp`:
   - Draws exclusively from the user-capped **Gemini API Budget** (`$5` / `$20` / `$70` rolling limits) at **`0%` Gemini IDE Pool / Partner IDE Pool cost**.
   - Automatically excludes compiled `docs/` showcase HTML/JS bundles and package lockfiles (`uv.lock`, `package-lock.json`, etc.) from diff bodies so source hunks never truncate.
   - Routes standard diffs to `Gemini 4 Hydrogen` and automatically escalates security-boundary diffs or `release_closeout=True` to `Gemini 4 Carbon`.
2. When `status == "REVIEWED"`, inspect any high/medium findings (`verdict` in `APPROVE`, `APPROVE_WITH_NOTES`, `REQUEST_CHANGES`), fix defects cleanly, and re-run tests.

## 2. Local Sentinel Fallback (`UNCONFIGURED` or `BUDGET_LOW` Only)
Only spawn local read-only sentinel reviews when `praxis_cloud_review` returns **`UNCONFIGURED`** (no `GEMINI_API_KEY`) or **`BUDGET_LOW`**, OR when manual defense-in-depth adversarial review is explicitly requested:
1. **Pre-Built Diff & Bounded Digest Required (ZERO Scans / Shell Commands)**:
   - Call `praxis_review_bundle(workspace=..., conversation_id=..., base_ref=...)` to generate `review_diff.patch` + touched `Lstart-Lend` symbol spans + `>500L`/`>650L`/`>100L` modularity warnings, AND run `scripts/bounded_check.py` to generate a bounded test/lint digest.
   - Pass both the pre-built `review_diff.patch` and the `bounded_check.py` digest directly into each sentinel prompt so shell-free sentinels perform **ZERO broad repo scans and ZERO shell commands**.
2. **Hard `60`-Step Sentinel Cap (`<= 60` steps, `30–55` target)**:
   - Enforce a **`60`-step hard cap (`<= 60` steps, `30–55` target steps)** on all shell-free read-only review sentinels (`argon-sentinel`, `carbon-sentinel`, `claude-sentinel`).
3. **Post-November-30 Active Sentinel Models (Never Legacy Sunset Models)**:
   - **Tab 1 — Google-Led Chat (`Gemini 4 Carbon` / `Gemini 4 Hydrogen`)**:
     - Pair **`argon-sentinel`** configured cleanly on **`Gemini 4 Neon`** (`model: pro`, Google 20x) + **`carbon-sentinel`** (`model: inherit` -> `Gemini 4 Carbon`, Google 20x) at `0%` Partner IDE Pool usage.
     - *(Note: canonical role IDs such as `argon-sentinel` map to post-November-30 `Gemini 4 Neon` in `agents/argon-sentinel.md`; sunset `Gemini 4 Argon` is retired.)*
   - **Tab 2 — Partner-Led Chat (`Claude Sonnet 5.5` / `Claude Opus 5.5`)**:
     - Do **NOT** trigger `model: inherit` subagent fan-out while conserving `1x` Partner Pool unless explicitly performing high-risk auth/crypto review in Mode B, pairing **`claude-sentinel`** (`Claude Sonnet 5.5`) against **`argon-sentinel`** (`Gemini 4 Neon`, Google 20x).
4. **Never Self-Approve**: Code authors do not sign off their own diffs; fix reported P0/P1 invariants before committing cleanly to `develop`.
