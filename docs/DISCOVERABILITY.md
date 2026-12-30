# AGY-Nexus MCP Discoverability & Release Metadata (`v5.6.2`)

This reference holds the ready-to-apply metadata for the **`v5.6.2`** release across GitHub Repository Settings, the Official MCP Registry (`server.json`), Python packaging (`pyproject.toml`), and the static project site.

---

## 1. Concise Repository Summary (`98` chars)

Use this single-sentence summary for GitHub **About -> Description**, `pyproject.toml`, and registry listings:

```text
Two-doorway MCP server to steer your IDE from Gemini, track quota % left, and route helper models.
```

### `v5.6.2` Release Summary & Capabilities

- **Wire Analytics, Handoff Wire Guard & Warm RAM Speed (`v5.6.2`)**: Separates Option 1 `20 KB` **Hosted Gemini** cap calls from uncapped **Local IDE** traffic in **MCP Wire Footprint**, enforces a strict `< 19.5 KB` `send_handoff_and_resume` wire guard while preserving full markdown on disk, delivers sub-`6 ms` warm RAM span/resolution switches, and adds individual-run **Efficiency Map** & Billing **Run Cost Map** scatters.
- **6-Tab Unified Scope Cockpit**: Symmetric **Analytics**, **Billing Metrics**, **Handoffs**, **Relays**, **Docs & Captures**, and **Git** navigation (`Analytics · Billing · Handoffs · Relays · Docs · Git` on mobile) with zero tabs hidden when scoped.
- **Unified Studio Analytics & Billing**: **Workload Over Time** (`Models` / `Subagents` / `Projects` + `Combined | Split L-M-H` difficulty breakout), **Daily Cost** (`Models` / `Projects` stacked USD spend), and **Efficiency Map** (`0%`–`100%` locked vertical axis, 4 Plot Purpose presets, `True Scatter: Age`, `Spread Bars`, and linked `Span -> 7d -> 5h` solo trend circles).
- **Three-Group User Profile Overlay & Plot Types Guide**: Unified **User Profile overlay** organized into **Account and Access**, **Settings**, and **System and Community**, paired with the interactive [**Plot Types Guide**](STUDIO_TOUR.md#guide-to-overwatch-plot-types).
- **Depersonalized Real-Data Demo Showcase**: Safe offline `/web?demo=1` and `./demo/` preview exported via `scripts/export_depersonalized_showcase.py` + `scripts/showcase_privacy_ext.py` and verified zero-leak by `scripts/build_github_showcase.py`.

---

## 2. Fourteen Curated GitHub Search Topics

Apply all **14** topics in GitHub **Repository Settings -> About -> Topics** (or via `gh repo edit`):

1. `mcp`
2. `model-context-protocol`
3. `mcp-server`
4. `gemini`
5. `antigravity-ide`
6. `claude-code`
7. `ai-coding-assistant`
8. `multi-agent-orchestration`
9. `subagents`
10. `token-usage-tracker`
11. `quota-tracker`
12. `developer-tools`
13. `self-hosted`
14. `progressive-web-app`

Space-separated topic string for quick paste:

```text
mcp model-context-protocol mcp-server gemini antigravity-ide claude-code ai-coding-assistant multi-agent-orchestration subagents token-usage-tracker quota-tracker developer-tools self-hosted progressive-web-app
```

**Release Keywords (`v5.6.2`)**: `unified-scope-cockpit`, `git-cockpit`, `efficiency-map`, `run-cost-map`, `wire-footprint-gemini-cap`, `workload-over-time`, `daily-cost`, `user-profile-overlay`, `plot-types-guide`, `depersonalized-demo-showcase`.

---

## 3. Registry & Project Site URLs

### Canonical Project Site & Relative Hub Links

| Target | Value | Usage |
| :--- | :--- | :--- |
| Canonical Project URL | `https://projects.oaworkbench.org/agy-nexus-mcp/` | Primary homepage for GitHub About, `server.json`, and `pyproject.toml` |
| Static Interactive Demo | `./demo/` | Relative portfolio switcher route (`https://projects.oaworkbench.org/agy-nexus-mcp/demo/`, `/web?demo=1` equivalent) |
| Documentation Hub | `./docs/` | Relative portfolio switcher route (`https://projects.oaworkbench.org/agy-nexus-mcp/docs/`) |

### Manifest Alignment Checklist (`v5.6.2`)

| File | Field | Target `v5.6.2` Value | Verified State |
| :--- | :--- | :--- | :--- |
| `pyproject.toml` | `project.description` | `Two-doorway MCP server to steer your IDE from Gemini, track quota % left, and route helper models.` | Aligned (`version = "5.6.2"`) |
| `pyproject.toml` | `[project.urls].Homepage` | `https://projects.oaworkbench.org/agy-nexus-mcp/` | Aligned for `v5.6.2` |
| `pyproject.toml` | `[project.urls].Documentation` | `https://projects.oaworkbench.org/agy-nexus-mcp/docs/` | Aligned for `v5.6.2` |
| `server.json` | `websiteUrl` | `https://projects.oaworkbench.org/agy-nexus-mcp/` | Aligned for `v5.6.2` |
| `server.json` | `version` & OCI tag | `5.6.2` / `ghcr.io/frankxlt/agy-nexus-mcp:5.6.2` | Aligned (`<= 100` char description) |

---

## 4. Social Preview Asset Check

- **Expected Path**: `docs/assets/social-preview.png`
- **Required Dimensions**: `1280x640` (`2:1` aspect ratio, PNG under `1 MB`)
- **Current Status**: **Ready** — `docs/assets/social-preview.png` (`1280x640`) and the `v5.6.2` `docs/assets/` screenshots (`dashboard-desktop.png`, `dashboard-mobile.png`, `workspace-desktop.png`, `workspace-mobile.png`, `billing-desktop.png`, `billing-client-desktop.png`, and `billing-mobile.png`) are stripped of all PNG metadata chunks and synced into `build/gh-pages/assets/` alongside the depersonalized real-data demo bundle.
- **Release Action**: After release approval and `main` merge, upload `docs/assets/social-preview.png` under GitHub **Settings -> General -> Social preview** alongside applying the 14 topics and repository homepage URL.
