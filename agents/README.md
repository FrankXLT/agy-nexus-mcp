# Bundled Antigravity Agent Roles (`8-Model Multi-Agent Roster`)

This directory contains the tracked agent definitions used by `agy-nexus-mcp`, `list_models_and_agents`, and `scripts/sync_agents.py`. All subagents enforce a `<= 120`-step ceiling and `model:` values compatible with Antigravity's YAML loader (`inherit`, `flash`, `pro`, `flash_lite`), while `targetModel` and `difficultyLevel` annotate the physical model and effort tier:

| Agent File | Role | `model` Arg | `targetModel` | Effort | Tools | Primary Responsibility |
| :--- | :--- | :---: | :--- | :---: | :--- | :--- |
| `flash-scout.md` | Fast Codebase Mapper | `flash` | Gemini 4 Hydrogen | Low | Read-Only | Directory mapping, symbol indexing, fast grep scans |
| `argon-architect.md` | System Blueprint Architect | `pro` | Gemini 4 Carbon | High | Read-Only | 1M+ context blueprinting, schema design, task decomposition |
| `flash-surgeon.md` | High-Volume Code Writer | `flash` | Gemini 4 Hydrogen | Medium | Read-Write | Boilerplate, CRUD, version bumps, docs, test fixtures |
| `hydrogen-surgeon.md` | Everyday Multi-File Surgeon | `flash` | Gemini 4 Hydrogen | Medium | Read-Write | Default everyday HTML, CSS, DOM wiring, API routes, tests, Python modules & `<= 500L` splits |
| `neon-surgeon.md` | Frontend & Visual Surgeon | `pro` | Gemini 4 Neon | Medium | Read-Write | Strictly reserved for intricate SVG/ECharts geometry & complex multi-viewport grid math |
| `argon-surgeon.md` | Deep Systems Surgeon | `pro` | Gemini 4 Neon | Medium | Read-Write | State machines, async concurrency, algorithms (`1–3` files) |
| `flash-auditor.md` | Single Closeout Verifier | `flash` | Gemini 4 Hydrogen | Low | Read+Exec | Single closeout pass: full `pytest`, `--self-test`, `build_github_showcase.py --check`, visual matrix |
| `argon-sentinel.md` | Invariant & Safety Auditor | `pro` | Gemini 4 Neon | High | Read-Only | Race conditions, resource leaks, and security invariant checks |
| `carbon-sentinel.md` | Tab 1 Orthogonal Gate | `inherit` | Gemini 4 Carbon | High | Read-Only | Mode A Tab 1 security, auth & contract auditor (`0%` Partner) |
| `claude-specialist.md` | Strike-2 Escalation Surgeon | `inherit` | Claude Sonnet 5.5 | Medium | Read-Write | Resolves Strike-2 bugs from `<3k` token escalation briefs |
| `claude-sentinel.md` | Cross-Family Security Gate | `inherit` | Claude Sonnet 5.5 | High | Read-Only | Orthogonal auth, crypto, and `/dual-review` security audits |
| `pool-failover.md` | Quota Arbitrage Dispatcher | `flash` | Claude Sonnet 5.5 / Gemini 4 Hydrogen | Medium | Read+Exec | Queries `quota-router.sh` for Partner Pool / Hydrogen failover routing |
| `swarm-orchestrator.md` | Mission Control Orchestrator | `inherit` | Gemini 4 Carbon | Medium | Main Agent | Thin-orchestrator Dual-Tab routing loop |

## Routing & Verification Discipline

- **Hydrogen-First Routing**: Route everyday HTML, CSS, DOM wiring, API routes, test files, and Python modules (`2–4` files, `1–2` owned files/dispatch) to `hydrogen-surgeon`; reserve `neon-surgeon` strictly for intricate SVG/ECharts geometry and complex multi-viewport grid math.
- **Single-Symbol AST Slicing**: Pull targeted AST slices via `polyglot_outline(..., symbol=...)` / `symbol:<path>#<sym>` before `view_file(StartLine=..., EndLine=...)` or full-file reads.
- **Mid-Wave vs. Closeout Split**: Surgeons run only targeted single-file `pytest <touched_test_file>` mid-wave; `flash-auditor` runs the single closeout pass (`pytest`, `--self-test`, `scripts/build_github_showcase.py --check`, and `verify_visual_contract.py --matrix`) once at wave completion.

## Sync Parity & Installation

Check SHA-256 parity against `~/.gemini/config/agents/` without mutating global files:

```bash
python3 scripts/sync_agents.py --check
```

Explicitly apply tracked repo templates to `~/.gemini/config/agents/` when desired outside feature sessions:

```bash
python3 scripts/sync_agents.py --apply
```
