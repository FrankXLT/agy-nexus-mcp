# Bundled Antigravity Agent Roles (`Canonical 12-Role Pool-and-Job Roster`)

This directory contains the 12 canonical tracked agent definitions used by `agy-nexus-mcp`, `list_models_and_agents`, `src/agy_nexus/role_aliases.py`, and `scripts/sync_agents.py`. All subagents enforce a `<= 120`-step ceiling (`<= 90` for `lead-architect` & `rapid-prototyper`, `<= 60` for shell-free sentinels, `<= 55` for `repo-scout`) and `model:` values compatible with Antigravity's YAML loader (`inherit`, `flash`, `pro`, `flash_lite`), while `targetModel`, `difficultyLevel`, and `modelBinding` annotate the physical model, effort tier, and binding mode:

| Agent File | Role | `model` Arg | `targetModel` | Effort | Tools | Binding | Primary Responsibility |
| :--- | :--- | :---: | :--- | :---: | :--- | :--- | :--- |
| `lead-architect.md` | System Blueprint Architect | `pro` | Gemini 4 Carbon | High | `RO+Ex` | Standard | `6+` cross-module discovery files, `4+` file multi-surgeon wave `OWNED_FILES` splits, 1M+ context blueprinting & schema design (`40–75` target, `<= 90` cap) |
| `swarm-orchestrator.md` | Mission Control Orchestrator | `inherit` | Gemini 4 Carbon | Medium | `RO` | Main Agent | Thin-orchestrator Dual-Tab routing loop (`< 250` Main-Chat steps) |
| `repo-scout.md` | Fast Codebase Mapper | `flash` | Gemini 4 Hydrogen | Medium | `RO+Ex` | Standard | Bounded `3–6` coupled file read-only discovery & AST symbol slicing (`20–45` target, `<= 55` cap; escalate `6+` to `lead-architect`) |
| `test-auditor.md` | Single Closeout Verifier | `flash` | Gemini 4 Hydrogen | Low | `RO+Ex` | Standard | Single closeout pass: bounded `pytest`, `--self-test`, `build_github_showcase.py --check`, visual matrix, Strong-Spec prototype audits |
| `gemini-surgeon.md` | Everyday Implementation Surgeon | `flash` | Gemini 4 Hydrogen | High | `RW+Ex` | Standard | Default everyday HTML, CSS, DOM wiring, API routes, Python modules, tests, docs & `<= 500L` splits |
| `gemini-specialist.md` | Visualization & Deep Systems Specialist | `pro` | Gemini 4 Neon | Medium | `RW+Ex` | Standard | Intricate SVG/ECharts geometry, multi-viewport grid math, concurrency/state-machine modules (`1–2` files) |
| `rapid-prototyper.md` | Guardrailed First-Pass Prototyper | `flash` | Gemini Helium | High | `RW+Ex` | Standard | Greenfield scratch UI layouts, standalone SVG/diagram components, and net-new isolated test suites (`390px`/`860px`/`1440px`, 4 Quiet UI themes, loading/empty/error states) under Strong-Spec Guardrail Contract (`30–60` target, `<= 90` cap) |
| `partner-specialist.md` | Strike-2 & `SHIFT_PARTNER` Surgeon | `pro` | Claude Sonnet 5.5 | Medium | `RW+Ex` | Explicit | Resolves Strike-2 bugs from `<3k` token escalation briefs; primary implementer under `SHIFT_PARTNER` |
| `partner-backup.md` | Quota Arbitrage Dispatcher | `flash` | Claude Sonnet 5.5 | Medium | `RO+Ex` | Standard | Queries `quota-router.sh` for Partner Pool / Gemini Helium failover routing |
| `primary-sentinel.md` | Primary Intra-Google Security Gate | `pro` | Gemini 4 Carbon | High | `RO` (shell-free) | Explicit | Mode A security, auth & contract auditor (`0%` Partner) |
| `secondary-sentinel.md` | Invariant & Safety Auditor | `pro` | Gemini 4 Neon | High | `RO` (shell-free) | Standard | Race conditions, resource leaks, and 6-point invariant checks |
| `partner-sentinel.md` | Cross-Family Security Gate | `pro` | Claude Sonnet 5.5 | High | `RO` (shell-free) | Explicit | Mode B orthogonal auth, crypto, and `/dual-review` security audits |

## Legacy Alias Rollup Map

For historical telemetry and backward compatibility (`src/agy_nexus/role_aliases.py`), the 12 superseded template names roll up deterministically into the canonical 12-role roster:

| Legacy Name(s) | Canonical Role | Notes |
| :--- | :--- | :--- |
| `argon-architect` | `lead-architect` | High-context Carbon architect |
| `flash-scout` | `repo-scout` | Hydrogen Medium bounded `3–6` file reconnaissance mapper |
| `flash-auditor` | `test-auditor` | Hydrogen Low closeout verifier |
| `flash-surgeon`, `hydrogen-surgeon` | `gemini-surgeon` | Consolidated Hydrogen High everyday implementer |
| `neon-surgeon`, `argon-surgeon` | `gemini-specialist` | Consolidated Neon Medium visualization & deep systems specialist |
| `claude-specialist` | `partner-specialist` | Explicit non-inherited Claude Sonnet 5.5 binding |
| `pool-failover` | `partner-backup` | `quota-router.sh` failover dispatcher |
| `carbon-sentinel` | `primary-sentinel` | Explicit non-inherited Gemini 4 Carbon shell-free sentinel |
| `argon-sentinel` | `secondary-sentinel` | Gemini 4 Neon shell-free sentinel |
| `claude-sentinel` | `partner-sentinel` | Explicit non-inherited Claude Sonnet 5.5 shell-free sentinel |

> **Wildcard & Built-In Telemetry Rollups**: Built-in or wildcard telemetry tokens (such as `research`, `*-sentinel`, `*-surgeon`, etc.) roll up to their canonical roster counterparts for historical reporting while direct `invoke_subagent` dispatch strictly requires exact canonical `TypeName`s.

## Routing & Verification Discipline

- **Hydrogen-First Everyday Routing + Guardrailed Helium Prototyping**: Route everyday HTML, CSS, DOM wiring, API routes, test files, docs, and Python modules (`2–4` files, `1–2` owned files/dispatch) to `gemini-surgeon` (Gemini 4 Hydrogen); reserve `gemini-specialist` strictly for intricate SVG/ECharts geometry, complex multi-viewport grid math, or deep concurrency/state-machine modules. Dispatch `repo-scout` on `Gemini 4 Hydrogen` Medium (`3–6` files, `20–45` target, `<= 55` cap), escalating `6+` files or `4+` file multi-surgeon waves to `lead-architect` (`40–75` target, `<= 90` cap). Dispatch `rapid-prototyper` (Gemini Helium; `30–60` target, `<= 90` cap) on explicit greenfield triggers—greenfield scratch UI layouts, standalone SVG/diagram components, and net-new isolated test suites (`390px`/`860px`/`1440px`, 4 Quiet UI themes, loading/empty/error states)—without a mandatory worktree (isolated worktree optional unless editing shared tracked files) under a Strong-Spec Guardrail Contract for first-pass prototypes audited by `test-auditor` before production promotion by `lead-architect` (Carbon) and `gemini-surgeon` / `gemini-specialist` (Hydrogen/Neon).
- **Single-Symbol AST Slicing**: Pull targeted AST slices via `polyglot_outline(..., symbol=...)` / `symbol:<path>#<sym>` before `view_file(StartLine=..., EndLine=...)` or full-file reads, and explicitly require `symbol=` on `polyglot_outline` calls for files `>= 300L` (`< 20 KB` payload).
- **Mid-Wave vs. Closeout Split**: Surgeons run only targeted single-file `pytest <touched_test_file>` mid-wave; `test-auditor` runs the single closeout pass (`pytest`, `--self-test`, `scripts/build_github_showcase.py --check`, and `verify_visual_contract.py --matrix`) once at wave completion.
- **Shell-Free Sentinels & Explicit Bindings**: `primary-sentinel`, `secondary-sentinel`, and `partner-sentinel` omit `run_command` and inspect pre-built `review_diff.patch` bundles only (`<= 60` steps). `partner-specialist`, `primary-sentinel`, and `partner-sentinel` declare `modelBinding: explicit` (`model: pro` for Antigravity YAML loader compliance) so they never silently inherit an unintended tab model.

## Sync Parity & Installation

Check SHA-256 parity against `~/.gemini/config/agents/` without mutating global files:

```bash
python3 scripts/sync_agents.py --check
```

Explicitly apply tracked repo templates to `~/.gemini/config/agents/` when desired outside feature sessions:

```bash
python3 scripts/sync_agents.py --apply
```
