# Feature Spec Template

**Checkpoint ID:** `vX.Y-cpN` | **Status:** `Draft | Approved | In-Work | Verified` | **Owner:** `<role/agent>`

## 1. Summary & Motivation
- **Problem / Gap:** `<1-3 sentences describing the user/system pain point and root cause>`
- **Proposed Change:** `<Concise summary of the behavioral and architectural delta>`

## 2. Bound Workflows (`WF-01..WF-NN`) & `workflow_delta`
- **Bound Workflows:** `WF-XX`, `WF-YY` *(from `docs/WORKFLOWS.md`)*
- **`workflow_delta`:**
  - `before`: `<Current workflow behavior or friction>`
  - `after`: `<Expected workflow behavior after this checkpoint>`
  - `docs_update_required`: `Yes (docs/WORKFLOWS.md, README.md) | No`

## 3. Target Modules & File Budget (`<= 500L` Target, `650L` Ceiling)
> Assign **`1-2` owned files per parallel surgeon dispatch**; keep functions `<= 100L`.

| Wave | Owned File(s) | Action (`Create / Modify / Split`) | Current -> Target Lines |
| :--- | :--- | :--- | :---: |
| W1 | `src/agy_nexus/<module>.py` | Modify | `~320 -> ~380` |
| W1 | `tests/test_<feature>.py` | Create / Modify | `0 -> ~140` |

## 4. Surgeon Routing & Subagent Plan
- **Default Implementation (`hydrogen-surgeon`):** Everyday `src/agy_nexus/`, `host_bridge/`, `scripts/`, and standard `web/` JS/state wiring (`1-2` owned files/wave).
- **SVG / Grid / Quiet UI Geometry (`neon-surgeon`):** Reserve for SVG/ECharts charts, responsive CSS grids, and 4-theme token geometry (`Obsidian`, `Dark Paper`, `Warm Paper`, `Pure White`).
- **Mechanical / Docs / Tests (`flash-surgeon`):** Rule updates, manifest bumps, docs, and fixture expansion.
- **Review Gate:** Tab 1 Mode A (`argon-sentinel` + `carbon-sentinel`, `0%` Partner) or Tab 2 Mode B (`claude-sentinel` + `argon-sentinel`).

## 5. Verification Matrix
| Stage | Gate / Command | Scope |
| :--- | :--- | :--- |
| Mid-Wave | `uv run --with pytest --with pytest-asyncio pytest tests/test_<feature>.py` | Targeted single-file pass |
| Bundle *(if `web/v9/*.js` touched)* | `python3 scripts/build_web_bundles.py` | Rebuild `web/v9/dist/` |
| Visual *(if `web/` touched)* | `verify_visual_contract.py --matrix` | `390px`, `860px`, `1440px` light/dark |
| Closeout (`flash-auditor`) | `uv run --with pytest --with pytest-asyncio pytest` | Full suite + MCP Token Gate |
| Self-Tests | `python3 ag_bridge.py --self-test` & `python3 -m agy_nexus.tools_praxis --self-test` | Both Nexus (15) & Praxis (13) |

## 6. Git Bounds & Known Gotchas
- **Git Bounds:** Target branch `<branch>`, commit scope `<checkpoint>`, zero unrelated unstaged churn, `0` leaked secrets/LAN IPs/user paths.
- **Gotchas / Invariants:**
  - Deadbolt (`is_unlocked()`), `/praxis/` LAN-only `403` guard, `0600` `fcntl.flock` writes, `< 20 KB` wire budget (`within_wire_budget`), `anyio.to_thread.run_sync` for sync I/O.
  - Maintain symmetric 6-tab Unified Scope Cockpit parity (Analytics, Billing Metrics, Handoffs, Relays, Docs & Captures, Git across Home & Selected Project), zero `!important`, zero emojis in `web/` JS/CSS, synced `PWA_ASSETS` (`src/agy_nexus/web_routes.py`) & `SHELL_ASSETS` (`web/sw.js`), and `verify_visual_contract.py --matrix` pure-CDP behavioral checks (`scrollY === 0` reset, full-column table fill, line-breakable inline `<code>`, valid chapter links).

## 7. Non-Goals / Out-of-Scope
- `<Explicitly list adjacent refactors, UI redesigns, or global ~/.gemini/config/* edits excluded from this checkpoint>`
