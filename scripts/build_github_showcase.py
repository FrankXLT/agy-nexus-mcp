#!/usr/bin/env python3
"""
scripts/build_github_showcase.py — Build & Privacy-Audit Public Static GitHub Pages Showcase.

Produces a completely self-contained, zero-backend static bundle in `build/gh-pages/`:
  - `.nojekyll` + relative `./` asset URLs + `manifest.webmanifest`
  - Quiet UI Studio (`index.html` with `window.AGY_STATIC_SHOWCASE = true`)
  - Real-distribution depersonalized `demo_snapshot.js` across 7 windows & bundled Docs & Captures sessions
  - Metadata-stripped PNG thumbnails (`tEXt`/`iTXt`/`zTXt`/`eXIf`/`tIME` chunks removed)
  - Hard fail-closed 0-leak privacy gate (`scan_showcase_privacy`)
"""
from __future__ import annotations

import argparse, hashlib, json, re, shutil, struct, sys, tempfile
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parent.parent
for _p in (REPO_ROOT / "src", REPO_ROOT / "scripts"):
    if str(_p) not in sys.path: sys.path.insert(0, str(_p))
from agy_nexus import __version__  # noqa: E402
from showcase_digest_scrub import find_personal_identifier_leaks, scan_repo_source_hygiene  # noqa: E402
from showcase_privacy_ext import _BAD_HOST_LEAK_RE  # noqa: E402

_PNG_SIG = b"\x89PNG\r\n\x1a\n"
_PNG_META_CHUNKS = frozenset({b"tEXt", b"zTXt", b"iTXt", b"eXIf", b"tIME"})
_TEXT_EXTS = frozenset({".html", ".js", ".css", ".json", ".webmanifest", ".md", ".svg"})
_PACING_SCAN_EXTS = frozenset({".html", ".js", ".css", ".md"})
_BANNED_PACING_TERMS = ("quota pacing", "quota-pacing", "weekly pacing", "partner_weekly_pacing")
_PUBLIC_COPY_DOCS = (
    "README.md", "docs/OVERVIEW.md", "docs/CONCEPTS.md", "docs/QUICKSTART.md", "docs/EVERYDAY_WORKFLOWS.md", "docs/STUDIO_TOUR.md",
    "docs/ARCHITECTURE.md", "docs/DEPLOYMENT.md", "docs/REFERENCE.md", "docs/WORKFLOWS.md", "SECURITY.md", "ACCESSIBILITY.md", "web/site/index.html", "web/site/docs.html",
)
_ACTIVE_SUNSET_DOCS = frozenset({
    "README.md", "docs/OVERVIEW.md", "docs/CONCEPTS.md", "docs/QUICKSTART.md", "docs/EVERYDAY_WORKFLOWS.md", "docs/STUDIO_TOUR.md",
    "docs/ARCHITECTURE.md", "docs/DEPLOYMENT.md", "docs/REFERENCE.md", "docs/DISCOVERABILITY.md", "SECURITY.md", "ACCESSIBILITY.md",
})
_LAYER13_HYGIENE_DOCS = frozenset({"docs/OVERVIEW.md", "docs/CONCEPTS.md", "docs/QUICKSTART.md", "docs/EVERYDAY_WORKFLOWS.md", "docs/STUDIO_TOUR.md"})
_LAYER13_CHAPTER_IDS = frozenset({"doc-overview", "doc-concepts", "doc-quickstart", "doc-everyday-workflows", "doc-studio-tour"})
_BANNED_META_COPY_RE = re.compile(r"\b(?:plain[-\s]+(?:language|english)|book[-\s]+style\s+documentation|fresh\s+studio\s+captures?)\b", re.IGNORECASE)
_BANNED_CHATBUS_RE = re.compile(r"\bantigravity(?:[-_]chat(?:[-_ ](?:mcp|bus))?|[-_ ]chat[-_ ](?:mcp|bus))\b", re.IGNORECASE)
_BANNED_SUNSET_MODEL_RE = re.compile(r"\b(?:flash\s*3[.-]8|3[.-]8\s*flash|gpt[-\s]*oss(?:\s*120b)?|gemini\s+4\s+argon|argon\s+4|argon\s*/\s*carbon)\b|(?<!-)\bargon\b(?!-(?:architect|surgeon|sentinel))", re.IGNORECASE)
_LAYER13_LEAK_PATS = (
    ("layer1-3 CSS selector leak", re.compile(r"(?<![A-Za-z0-9_-])\.(?:v9|va)-[A-Za-z0-9_-]+")),
    ("layer1-3 SHA-256 digest leak", re.compile(r"\b[0-9a-f]{64}\b", re.IGNORECASE)),
    ("layer1-3 wire byte cap leak", re.compile(r"(?:18\.5|19\.8)\s*KB", re.IGNORECASE)),
    ("layer1-3 viewport assertion leak", re.compile(r"\b(?:verify_visual_contract|1904x971|playwright|selenium)\b", re.IGNORECASE)),
)
_ALLOWED_PUBLIC_STRINGS = (
    "https://github.com/FrankXLT/agy-nexus-mcp.git", "https://github.com/FrankXLT/agy-nexus-mcp", "github.com/FrankXLT/agy-nexus-mcp", "raw.githubusercontent.com/FrankXLT/agy-nexus-mcp",
    "https://FrankXLT.github.io/agy-nexus-mcp", "FrankXLT.github.io/agy-nexus-mcp", "io.github.FrankXLT/agy-nexus-mcp", "ghcr.io/frankxlt/agy-nexus-mcp", "FrankXLT/agy-nexus-mcp",
    "https://github.com/FrankXLT/quiet-ui-skills", "https://github.com/FrankXLT", "@FrankXLT", "https://projects.oaworkbench.org/quiet-ui-skills/",
    "https://projects.oaworkbench.org/mcp-adv-netutils/", "https://projects.oaworkbench.org/search-index.json", "https://projects.oaworkbench.org/quiet-ui-skills/search-index.json",
    "https://projects.oaworkbench.org/mcp-adv-netutils/search-index.json", "https://projects.oaworkbench.org", "projects.oaworkbench.org", "https://oaworkbench.org/search-index.json",
    "https://oaworkbench.org", "oaworkbench.org", "https://learn.oaworkbench.org/search-index.json", "https://learn.oaworkbench.org", "learn.oaworkbench.org",
    "https://research.oaworkbench.org/search-index.json", "https://research.oaworkbench.org", "research.oaworkbench.org", "https://www.oaworkbench.org", "www.oaworkbench.org", "https://pulse.oaworkbench.org/v1/pulse-feed.js", "https://pulse.oaworkbench.org", "pulse.oaworkbench.org",
    "@users.noreply.github.com", "/home/dev/", "/home/dev", "selftest_runner.py", "google-nexus 27.8%", "github.com/sponsors/FrankXLT", "raw.githubusercontent.com/FrankXLT/.github", "FrankXLT Supporters Hall of Fame",
    "172.16.0.0/12", "python3 scripts/sync_agents.py --apply",
)
_BANNED_HASHES = frozenset({
    "d3b2fffdf371", "7e4712893a83", "b69a2bdcf5ff", "c79698445329", "c96d8cec0414", "706b7e095944", "5ee3540e48a0", "6f85b417c3da", "03aac20b09f0", "e4618e9965fa", "0bcd728f4324",
    "1cca6683e2c3", "6ab73f5201aa", "fdab4c070761", "68ed130a8c40", "870cda499a7c", "855b121cc8bb", "2f23e841e448", "81df0b8858d1", "d6ae5d4f33c5", "e25f1cb29a5e", "a6e9ab25d0a2",
    "5639308b1ddd", "5c61d4f74fd5", "251615180347", "51f3746109d1", "d14f94143998", "d7b198e6b435", "8a802bc9956a", "43a90bfe213e", "13398c7a9455", "8c214ac536b7", "2a6574634363",
    "b1426473816d", "8ba6d143eee8", "07a07ff2a800", "d98970309b28", "ce29c26322ab", "fa232a37422c", "ac56ac1145af", "29478196cd2c", "2279a2478c30", "ace3ceff4857", "a955b9f5c160",
})


def _h12(raw: str) -> str:
    return hashlib.sha256((raw or "").strip().lower().encode("utf-8")).hexdigest()[:12]


def _pick_featured_sessions(ws_tree: dict[str, Any]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    picked, seen_cids = [], set()
    preferred = ("AGY Nexus MCP", "API Gateway", "Telemetry Pipeline", "Design System")
    ordered = sorted(list(ws_tree.get("projects") or []), key=lambda p: (0 if p.get("project_name") in preferred else 1, -float(p.get("last_updated_ts") or 0)))
    for proj in ordered:
        if not (sessions := proj.get("sessions") or []): continue
        sess = sessions[0]
        if (cid := str(sess.get("conversation_id") or "")) and cid not in seen_cids:
            seen_cids.add(cid)
            picked.append((proj, sess))
            if len(picked) >= 4: break
    return picked


def _render_session_markdown_docs(
    proj: dict[str, Any], sess: dict[str, Any], idx: int, kpi_mtd: dict[str, Any], kpi_90d: dict[str, Any],
) -> dict[str, str]:
    pname = str(proj.get("project_name") or "Project Scope")
    title = str(sess.get("title") or f"{pname} Architecture Session")
    ws_path = str(sess.get("workspace_path") or "/home/dev/agentic_workspace/projects/telemetry-pipeline")
    repo_slug, steps = Path(ws_path).name or "telemetry-pipeline", int(sess.get("step_count") or 180)
    mtd_cost, d90_steps = float(kpi_mtd.get("window_cost_usd") or 0.0), int(kpi_90d.get("window_steps") or 0)
    thumb_name = ("demo_thumb_desktop.png", "demo_thumb_workspace.png", "demo_thumb_foldable.png", "demo_thumb_mobile.png")[idx % 4]
    docs: dict[str, str] = {
        "task.md": (
            f"# {title}\n\n- **Repository**: `{repo_slug}` (`{ws_path}`)\n"
            f"- **Session Window**: {steps:,} steps · `{sess.get('relative_age', 'recent')}` · Posture `{sess.get('rollover_posture', 'FRESH')}`\n\n"
            "## Execution Checklist\n"
            "- [x] Sync Quiet UI Studio `Analytics` tokens & zero-CDN ECharts adapters\n"
            "- [x] Reconcile `Billing Metrics`, `Per-Project Client Billing` & `Prompt Cache Savings`\n"
            "- [x] Ship v5.6.2 True Token Efficiency (Uncached Equivalent contours), 390px Show All fit, depersonalized real-data demo & Plot Types Guide\n"
            "- [x] Validate responsive `Analytics` (`390px / 820px / 1440px`) and `Docs & Captures` views\n"
        ),
        "implementation_plan.md": (
            f"# Implementation Plan — {pname}\n\n## Architecture Summary\n"
            f"Cohesive modular rollout for `{repo_slug}` grounded in live 90-day fleet throughput "
            f"(`{d90_steps:,}` steps fleet-wide, MTD API equivalent `${mtd_cost:,.2f}`).\n\n"
            "| Module | Budget | Verification |\n| :--- | :---: | :--- |\n"
            "| `v9_analytics.js` | <= 500L | `Analytics`, `Billing Metrics` & `Prompt Cache Savings` parity |\n"
            "| `v9_billing_client.js` | <= 500L | `Per-Project Client Billing` & model rate card ledger |\n"
            "| `v9_workspace.js` | <= 500L | Unified Scope Cockpit (`Tasks · Plan · Handoff · Workflows · Captures`) |\n\n"
            "> [!NOTE]\n> All private repository identifiers, endpoints, and session UUIDs in this preview are SHA-256 aliased.\n"
        ),
        "workflows.md": (
            f"# Workflow Index — {pname}\n\nUnified Scope Cockpit workflow baseline for `{repo_slug}` (`Docs & Captures` -> `Workflows`).\n\n"
            "- **WF-03 — Overwatch Analytics**: Horizon KPIs, quota burndown, `Billing Metrics`, and `Prompt Cache Savings` across `390px / 820px / 1440px`.\n"
            "- **WF-04 — Unified Scope Docs & Captures**: Single sub-bar (`Tasks · Plan · Handoff · Workflows · Captures`) with `Per-Project Client Billing`, handoffs, and notes.\n"
            "- **WF-06 — Quiet UI Live Studio & Showcase**: Zero-CDN ECharts adapters, `?demo=1` snapshot parity, and 0-leak privacy gate.\n"
            "- **WF-09 — Three-Route Site & Docs**: Relative `./`, `./demo/`, `./docs/` static routes and client search index.\n"
        ),
        "walkthrough.md": (
            f"# Verification Walkthrough — {pname}\n\n## Visual & Telemetry Verification\n"
            f"Rendered and verified clean DOM geometry without horizontal overflow.\n\n![{pname} Studio Capture](./{thumb_name})\n\n"
            "- **Modular Hygiene**: Every Python and frontend module remains `<= 500` lines.\n"
            "- **Billing & Cache Parity**: Reconciles `Billing Metrics`, `Per-Project Client Billing`, and `Prompt Cache Savings`.\n"
        ),
    }
    if idx == 0:
        docs["scratch/gemini_research_handoff.md"] = (
            f"# Session Handoff — {repo_slug}-40\n\n- **Execution Mode**: `plan` (`stage & preview`)\n"
            "- **Artifact Scope**: Unified Scope Cockpit (`Analytics`, `Billing Metrics`, `Docs & Captures` `Tasks · Plan · Handoff · Workflows · Captures`)\n"
            "- **Status**: Passed static hygiene, JS syntax check, and 0-leak privacy gate.\n"
        )
    return docs


def build_demo_sessions(dp: Any, ws_tree: dict[str, Any], bundles: dict[str, Any]) -> dict[str, Any]:
    """Attach 3-4 depersonalized bundled Docs & Captures sessions with rich artifacts and captures."""
    kpi_mtd, kpi_90d = ((bundles.get("current_month") or {}).get("kpis") or {}), ((bundles.get("last_90d") or {}).get("kpis") or {})
    thumb_specs = [("demo_thumb_desktop.png", "desktop_analytics_1440x900.png", "desktop", 1440, 900), ("demo_thumb_workspace.png", "workspace_split_reader.png", "desktop", 1440, 900), ("demo_thumb_foldable.png", "foldable_unfolded_820x1080.png", "foldable", 820, 1080), ("demo_thumb_mobile.png", "mobile_viewport_390x844.png", "mobile", 390, 844)]
    out: dict[str, Any] = {}
    for idx, (proj, sess) in enumerate(_pick_featured_sessions(ws_tree)):
        cid, repo_slug = str(sess["conversation_id"]), Path(str(sess.get("workspace_path") or "")).name or "telemetry-pipeline"
        clean_docs = {k: dp.scrub_text(v) for k, v in _render_session_markdown_docs(proj, sess, idx, kpi_mtd, kpi_90d).items()}
        artifacts = [{"name": k.split("/")[-1], "rel_path": k, "size": len(v), "type": "artifact"} for k, v in clean_docs.items()]
        rotated = thumb_specs[idx % len(thumb_specs) :] + thumb_specs[: idx % len(thumb_specs)]
        visuals = [{"name": name, "scope": f"demo-{cid}", "rel_path": name, "category": cat, "size": 64000, "width": w, "height": h, "asset_rel": rel} for rel, name, cat, w, h in rotated]
        repo_assets = [{"name": "code-health-watchlist.png", "scope": "repo-demo", "rel_path": "docs/assets/code-health-watchlist.png", "category": "repo_asset", "size": 51200, "width": 960, "height": 600, "asset_rel": "demo_thumb_health.png"}]
        out[cid] = {"repo_slug": repo_slug, "artifacts": artifacts, "uploads": [], "visual_artifacts": visuals, "repo_visual_assets": repo_assets, "files": clean_docs}
        sess["capture_count"], sess["artifacts"] = len(visuals), artifacts
    return out


def _sanitized_burn(raw: Any, fb_steps: int, fb_tok: int, fb_usd: float, src: str) -> dict[str, Any]:
    r = raw if isinstance(raw, dict) else {}
    return {"steps": int(r.get("steps") if r.get("steps") is not None else fb_steps), "tokens": int(r.get("tokens") if r.get("tokens") is not None else fb_tok), "cost_usd": round(float(r.get("cost_usd") if r.get("cost_usd") is not None else fb_usd), 2), "window_source": src}


def _sanitized_prev_rem(raw_bkt: dict[str, Any], rem_pct: float, default_delta: float) -> float:
    pv = raw_bkt.get("previous_remaining_pct")
    if pv is not None and not isinstance(pv, bool):
        try: return round(max(0.0, min(100.0, float(pv))), 1)
        except (TypeError, ValueError): pass
    return round(min(100.0, rem_pct + default_delta), 1) if rem_pct < 99.9 else round(rem_pct, 1)


def _sanitize_demo_burndown(pools_out: dict[str, Any], raw_bd: Any) -> dict[str, Any]:
    bd_win = raw_bd.get("windows") if isinstance(raw_bd, dict) and isinstance(raw_bd.get("windows"), dict) else {}
    bd_ser = raw_bd.get("series") if isinstance(raw_bd, dict) and isinstance(raw_bd.get("series"), dict) else {}
    windows: dict[str, list[dict[str, Any]]] = {"5h": [], "7d": []}
    for pk, bk_key, win_k, hue, lbl in (
        ("google", "bucket_5h", "5h", "cobalt", "Gemini 5h"), ("claude", "bucket_5h", "5h", "vermilion", "Partner 5h"),
        ("google", "bucket_weekly", "7d", "cerulean", "Gemini 7d"), ("claude", "bucket_weekly", "7d", "gold", "Partner 7d"),
    ):
        bkt = pools_out[pk][bk_key]
        sid, el, rem, prev = f"{pk}_{win_k}", float(bkt["elapsed_pct"]), float(bkt["remaining_pct"]), float(bkt["previous_remaining_pct"])
        raw_ent = next((e for e in (bd_win.get(win_k) or []) if isinstance(e, dict) and e.get("id") == sid), bd_ser.get(sid))
        pts: list[dict[str, float]] = []
        if isinstance(raw_ent, dict) and isinstance(raw_ent.get("points"), list):
            for pt in raw_ent["points"][-24:]:
                if isinstance(pt, dict) and pt.get("elapsed_pct") is not None and pt.get("remaining_pct") is not None:
                    pts.append({"elapsed_pct": round(max(0.0, min(100.0, float(pt["elapsed_pct"]))), 1), "remaining_pct": round(max(0.0, min(100.0, float(pt["remaining_pct"]))), 1)})
        if not pts:
            if rem >= 99.9:
                pts = [{"elapsed_pct": round(el, 1), "remaining_pct": round(rem, 1)}]
            else:
                pts = [
                    {"elapsed_pct": 0.0, "remaining_pct": 100.0},
                    {"elapsed_pct": round(el * 0.3, 1), "remaining_pct": round(min(100.0, prev + (100.0 - prev) * 0.68), 1)},
                    {"elapsed_pct": round(el * 0.58, 1), "remaining_pct": round(min(100.0, prev + (100.0 - prev) * 0.32), 1)},
                    {"elapsed_pct": round(el * 0.84, 1), "remaining_pct": round(prev, 1)},
                    {"elapsed_pct": round(el, 1), "remaining_pct": round(rem, 1)},
                ]
        windows[win_k].append({
            "id": sid, "label": lbl, "pool": pk, "window": win_k, "hue_key": hue,
            "elapsed_pct": round(el, 1), "remaining_pct": round(rem, 1), "previous_remaining_pct": round(prev, 1),
            "sample_count": len(pts), "points": pts, "convergence_target": [100.0, 0.0],
        })
    return {"schema_version": 1, "windows": windows, "palette_contract": {"google": ["cobalt", "amethyst", "cerulean", "viridian"], "claude": ["vermilion", "gold", "crimson"]}}


def sanitize_demo_quota_and_pools(qp: dict[str, Any] | None, models: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    """Return a clean, zero-PII quota_and_pools object with relative 5h/Weekly demo countdown offsets."""
    from agy_nexus.model_pricing import get_pool_target_split

    raw_src = qp if isinstance(qp, dict) else {}
    src = {k: raw_src[k] for k in ("active_tier_profile", "partner_weekly_window") if k in raw_src}
    src["tier_target_split"] = get_pool_target_split(str(src.get("active_tier_profile") or "ultra-20x"))
    if isinstance(raw_src.get("active_mainchat_model"), dict):
        am = raw_src["active_mainchat_model"]
        src["active_mainchat_model"] = {k: am[k] for k in ("model_key", "label", "state_updated_date") if k in am}
    pools, mod_list = (raw_src.get("pools") if isinstance(raw_src.get("pools"), dict) else {}), list(models or [])
    g_src = pools.get("google") if isinstance(pools.get("google"), dict) else {}
    p_src = pools.get("claude") if isinstance(pools.get("claude"), dict) else {}
    g_share = g_src.get("call_share_pct") if g_src.get("call_share_pct") is not None else (sum(float(m.get("actual_pct") or 0) for m in mod_list if "google" in str(m.get("pool") or "").lower()) if mod_list else 86.4)
    p_share = p_src.get("call_share_pct") if p_src.get("call_share_pct") is not None else (sum(float(m.get("actual_pct") or 0) for m in mod_list if "partner" in str(m.get("pool") or "").lower()) if mod_list else max(0.0, 100.0 - float(g_share)))
    g5 = g_src.get("bucket_5h") if isinstance(g_src.get("bucket_5h"), dict) else {}
    g_wk = g_src.get("bucket_weekly") if isinstance(g_src.get("bucket_weekly"), dict) else {}
    p5 = p_src.get("bucket_5h") if isinstance(p_src.get("bucket_5h"), dict) else {}
    p_wk = p_src.get("bucket_weekly") if isinstance(p_src.get("bucket_weekly"), dict) else {}
    g5_rem = round(100.0 - float(g5.get("used_pct") if g5.get("used_pct") is not None else 14.2), 1)
    g_wk_rem = round(100.0 - float(g_wk.get("used_pct") if g_wk.get("used_pct") is not None else 44.7), 1)
    p5_rem = round(100.0 - float(p5.get("used_pct") if p5.get("used_pct") is not None else 0.0), 1)
    p_wk_rem = round(100.0 - float(p_wk.get("used_pct") if p_wk.get("used_pct") is not None else 18.5), 1)
    src["live_quota"] = {"state": "LIVE", "ls_alive": True, "is_fresh": True, "source": "demo_showcase", "tier_id": "g1-ultra-tier", "tier_label": "Google AI Ultra (20x)", "snapshot_age_seconds": 12}
    src["pools"] = {
        "google": {
            "status": "HEALTHY", "cooldown_remaining_seconds": 0, "total_429_count": int(g_src.get("total_429_count") or 0), "call_share_pct": round(float(g_share), 1),
            "bucket_5h": {"window": "5h", "window_seconds": 18000, "used_pct": round(100.0 - g5_rem, 1), "remaining_pct": g5_rem, "previous_remaining_pct": _sanitized_prev_rem(g5, g5_rem, 8.4), "elapsed_pct": 42.7, "has_active_reset": True, "offset_seconds": 10320, "description": "Gemini Models"},
            "bucket_weekly": {"window": "weekly", "window_seconds": 604800, "used_pct": round(100.0 - g_wk_rem, 1), "remaining_pct": g_wk_rem, "previous_remaining_pct": _sanitized_prev_rem(g_wk, g_wk_rem, 6.8), "elapsed_pct": 41.1, "has_active_reset": True, "offset_seconds": 356400, "description": "Gemini Models"},
            "burn_5h": _sanitized_burn(g_src.get("burn_5h"), 640, 41_200_000, 14.8, "demo_5h"), "burn_7d": _sanitized_burn(g_src.get("burn_7d"), 14_820, 942_000_000, 318.4, "demo_7d"),
        },
        "claude": {
            "status": "HEALTHY", "cooldown_remaining_seconds": 0, "total_429_count": int(p_src.get("total_429_count") or 0), "call_share_pct": round(float(p_share), 1),
            "bucket_5h": {"window": "5h", "window_seconds": 18000, "used_pct": round(100.0 - p5_rem, 1), "remaining_pct": p5_rem, "previous_remaining_pct": _sanitized_prev_rem(p5, p5_rem, 5.2), "elapsed_pct": 0.0, "has_active_reset": p5_rem < 99.9, "description": "Claude and GPT models"},
            "bucket_weekly": {"window": "weekly", "window_seconds": 604800, "used_pct": round(100.0 - p_wk_rem, 1), "remaining_pct": p_wk_rem, "previous_remaining_pct": _sanitized_prev_rem(p_wk, p_wk_rem, 4.6), "elapsed_pct": 41.1, "has_active_reset": True, "offset_seconds": 356400, "description": "Claude and GPT models"},
            "burn_5h": _sanitized_burn(p_src.get("burn_5h"), 0, 0, 0.0, "demo_5h"), "burn_7d": _sanitized_burn(p_src.get("burn_7d"), 1_840, 118_500_000, 49.2, "demo_7d"),
        },
    }
    src["burndown"] = _sanitize_demo_burndown(src["pools"], raw_src.get("burndown"))
    return src


def strip_png_metadata(src_path: Path, dst_path: Path) -> None:
    """Copy a PNG while stripping tEXt/zTXt/iTXt/eXIf/tIME ancillary metadata chunks."""
    data = src_path.read_bytes()
    if not data.startswith(_PNG_SIG): raise ValueError(f"Invalid PNG signature in {src_path}")
    chunks, pos, saw_iend = [_PNG_SIG], len(_PNG_SIG), False
    while pos + 12 <= len(data):
        length, ctype = struct.unpack(">I", data[pos : pos + 4])[0], data[pos + 4 : pos + 8]
        if length > len(data) - pos - 12: raise ValueError(f"Truncated/oversized PNG chunk in {src_path}")
        end = pos + 12 + length
        if ctype not in _PNG_META_CHUNKS: chunks.append(data[pos:end])
        pos = end
        if ctype == b"IEND":
            saw_iend = True
            break
    if not saw_iend: raise ValueError(f"Missing IEND chunk in {src_path}")
    dst_path.parent.mkdir(parents=True, exist_ok=True)
    dst_path.write_bytes(b"".join(chunks))


def _load_extra_banned_literals() -> set[str]:
    banned: set[str] = set()
    home_user = Path.home().name
    if len(home_user) >= 3 and home_user.lower() not in {"dev", "root", "user", "runner", "ubuntu", "actions", "docker"}: banned.add(home_user.lower())
    if (sec_p := Path.home() / ".config/ag-bridge-mcp/secrets.env").is_file():
        for ln in sec_p.read_text(encoding="utf-8", errors="ignore").splitlines():
            if (s := ln.strip()) and not s.startswith("#") and "=" in s and len(val := s.split("=", 1)[1].strip().strip("\"'")) >= 8 and "/" not in val:
                banned.add(val.lower())
    return banned


def _load_live_relay_literals() -> set[str]:
    rp = Path.home() / ".gemini/antigravity/relay_room.json"
    if not rp.is_file(): return set()
    try:
        doc = json.loads(rp.read_text(encoding="utf-8"))
    except Exception as exc:
        raise RuntimeError(f"Refusing showcase build: unreadable live relay store {rp}: {exc}") from exc
    st_raw = doc.get("project_statuses")
    st_list = list(st_raw.values()) if isinstance(st_raw, dict) else (st_raw if isinstance(st_raw, list) else [])
    msgs = [m for m in (doc.get("messages") or []) if isinstance(m, dict)]
    texts = [s.get(k) for s in st_list if isinstance(s, dict) for k in ("working_on_now", "up_next")]
    texts += [m.get(k) for m in msgs for k in ("summary", "what_and_why", "technical_nugget")]
    texts += [r.get("note") for m in msgs for r in (m.get("references") or []) if isinstance(r, dict)]
    skip = {"no active tasks right now", "ready for final verification", "work in progress across modules"}
    allowed_low = tuple(a.lower() for a in _ALLOWED_PUBLIC_STRINGS)
    return {
        ln.strip().lower() for txt in texts for ln in str(txt or "").splitlines()
        if len(ln.strip()) >= 24 and ln.strip().lower() not in skip
        and not any(a in ln.strip().lower() and len(ln.strip()) - len(a) < 16 for a in allowed_low)
    }


def _live_brain_uuids() -> set[str]:
    brain_dir = Path.home() / ".gemini/antigravity/brain"
    uuid_pat = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.IGNORECASE)
    return {p.name.lower() for p in brain_dir.iterdir() if p.is_dir() and uuid_pat.match(p.name)} if brain_dir.is_dir() else set()


def _inspect_png_privacy(png_path: Path, banned_literals: set[str], rel: str) -> list[str]:
    findings, raw = [], png_path.read_bytes()
    if not raw.startswith(_PNG_SIG):
        return [f"{rel}: invalid PNG header"]
    pos, saw_iend = len(_PNG_SIG), False
    while pos + 12 <= len(raw):
        length, ctype = struct.unpack(">I", raw[pos : pos + 4])[0], raw[pos + 4 : pos + 8]
        if length > len(raw) - pos - 12:
            findings.append(f"{rel}: truncated or oversized PNG chunk")
            break
        if ctype in _PNG_META_CHUNKS: findings.append(f"{rel}: disallowed PNG metadata chunk {ctype.decode('ascii', 'replace')}")
        pos += 12 + length
        if ctype == b"IEND":
            saw_iend = True
            break
    if not saw_iend: findings.append(f"{rel}: missing PNG IEND terminator")
    elif pos != len(raw): findings.append(f"{rel}: trailing bytes after PNG IEND ({len(raw) - pos} B)")
    low_bytes = raw.lower()
    findings.extend(f"{rel}: raw secret/username byte match" for lit in banned_literals if lit.encode("utf-8") in low_bytes)
    return findings


_UUID_LOW_RE = re.compile(r"(?=([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}))")
_RELAY_TOK_RE = re.compile(r"[a-z0-9]+")
_ALLOWED_PUBLIC_SPECS: tuple[tuple[str, bool, re.Pattern[str] | None], ...] = tuple(
    (a, True, None) if " " in a else (a, False, re.compile((("" if a.startswith(("https://", "http://")) else r"(?<![A-Za-z0-9._-])") + re.escape(a)) if a.endswith("/") else ((r"(?<![A-Za-z0-9._-])" if (a.startswith("/") or not a.startswith(("https://", "http://", "@"))) else "") + re.escape(a) + r"(?![A-Za-z0-9_-]|\.[A-Za-z0-9._-])")))
    for a in sorted(_ALLOWED_PUBLIC_STRINGS, key=len, reverse=True)
)

def _scan_text_file_privacy(fp: Path, rel: str, banned_lits: set[str], live_uuids: set[str], lan_pat: re.Pattern[str] | None, ip_pat: re.Pattern[str], relay_lits: set[str] | None = None) -> list[str]:
    findings, txt = [], fp.read_text(encoding="utf-8", errors="ignore")
    if fp.suffix.lower() in _PACING_SCAN_EXTS:
        raw_low = txt.lower()
        findings.extend(f"{rel}: disallowed quota-pacing term `{term}`" for term in _BANNED_PACING_TERMS if term in raw_low)
    sanitized = txt
    for allow, is_plain, pat in _ALLOWED_PUBLIC_SPECS:
        if allow in sanitized: sanitized = sanitized.replace(allow, " ") if is_plain else pat.sub(" ", sanitized)  # type: ignore[union-attr]
    low = sanitized.lower()
    findings.extend(f"{rel}: stale demo alias `{term}`" for term in ("sandbox-app-", "home telemetry", "home-telemetry", "stem curriculum lab", "stem-curriculum-lab", "net topology anms", "net-topology-anms") if term in low)
    findings.extend(f"{rel}: disallowed internal host `{m.group(0)}`" for m in _BAD_HOST_LEAK_RE.finditer(sanitized) if sanitized[m.end() : m.end() + 2] != "?." and not (rel.startswith(("v9/vendor/", "v9/dist/v9_vendor.")) and m.group(0).lower().endswith(".local") and len(m.group(0)) <= 8))
    findings.extend(f"{rel}: private IP `{m}`" for m in ip_pat.findall(sanitized) if m not in {"10.0.0.10", "172.17.0.1"})
    findings.extend(f"{rel}: matched banned host/secret literal" for lit in banned_lits if lit in low and re.search(rf"(?<![a-z0-9]){re.escape(lit)}(?![a-z0-9])", low))
    if relay_lits:
        if len(relay_lits) > 8 and len(low) >= 4096:
            tok_set = set(_RELAY_TOK_RE.findall(low))
            relay_cands = [lit for lit in relay_lits if all(m.group(0) in tok_set for m in _RELAY_TOK_RE.finditer(lit) if m.start() > 0 and m.end() < len(lit))]
        else: relay_cands = list(relay_lits)
        findings.extend(f"{rel}: leaked live relay prose literal" for lit in relay_cands if lit in low)
    if live_uuids: findings.extend(f"{rel}: un-aliased live UUID `{u[:8]}...`" for u in (set(_UUID_LOW_RE.findall(low)) & live_uuids))
    for tok in set(re.findall(r"[A-Za-z0-9][A-Za-z0-9._+-]{2,}", sanitized)):
        for part in [tok] + [p for p in re.split(r"[-._/+]", tok) if len(p) >= 5]:
            if _h12(part) in _BANNED_HASHES:
                findings.append(f"{rel}: hashed private identifier matched `{part[:3]}***`")
                break
    findings.extend(f"{rel}: {leak}" for leak in find_personal_identifier_leaks(sanitized))
    return findings

def scan_showcase_privacy(out_dir: Path, *, include_repo_source: bool = True) -> list[str]:
    """Fail-closed scanner ensuring 0 leaked repos, domains, LAN IPs, UUIDs, secrets, pacing terms, or PNG metadata."""
    findings: list[str] = []
    banned_lits, relay_lits, live_uuids = _load_extra_banned_literals(), _load_live_relay_literals(), _live_brain_uuids()
    ip_pat = re.compile(r"\b(?:192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+)\b")
    for fp in sorted(p for p in out_dir.rglob("*") if p.is_file()):
        rel = fp.relative_to(out_dir).as_posix()
        if fp.suffix.lower() == ".png": findings.extend(_inspect_png_privacy(fp, banned_lits, rel))
        elif fp.suffix.lower() in _TEXT_EXTS or fp.name == ".nojekyll":
            findings.extend(_scan_text_file_privacy(fp, rel, banned_lits, live_uuids, _BAD_HOST_LEAK_RE, ip_pat, relay_lits))
    if include_repo_source: findings.extend(scan_repo_source_hygiene(REPO_ROOT))
    return findings


def _find_copy_hygiene_hits(text: str, rel: str, *, check_sunset: bool = False, check_layer13: bool = False) -> list[str]:
    pats = [("disallowed meta-copy", _BANNED_META_COPY_RE), ("out-of-scope chat-bus ref", _BANNED_CHATBUS_RE)]
    if check_sunset: pats.append(("sunset model ref", _BANNED_SUNSET_MODEL_RE))
    if check_layer13: pats.extend(_LAYER13_LEAK_PATS)
    return [f"{rel}: {lbl} `{m.group(0)}`" for lbl, pat in pats for m in pat.finditer(text)][:5]


def check_public_copy_hygiene(out_dir: Path, repo_root: Path = REPO_ROOT) -> list[str]:
    """Fail-closed check ensuring generated HTML/JSON, docs_data.js, and public docs omit banned copy/models/leaks."""
    findings: list[str] = []
    for fp in sorted(p for p in out_dir.rglob("*") if p.is_file() and p.suffix.lower() in {".html", ".json"}):
        rel, txt = fp.relative_to(out_dir).as_posix(), fp.read_text(encoding="utf-8", errors="ignore")
        if fp.name == "search-index.json":
            try: txt = json.dumps([it for it in (json.loads(txt).get("items") or []) if not str(it.get("summary") or "").startswith("Changelog & Quiet UI Field Report:")], ensure_ascii=False)
            except Exception: pass
        findings.extend(_find_copy_hygiene_hits(txt, rel, check_sunset=fp.suffix.lower() == ".html"))
    if (djs := out_dir / "docs" / "docs_data.js").is_file() and (m := re.search(r"window\.AGY_DOCS_DATA\s*=\s*(\{[\s\S]*\})\s*;?\s*$", djs.read_text(encoding="utf-8", errors="ignore"))):
        try:
            for ch in (json.loads(m.group(1)).get("chapters") or []):
                cid = str(ch.get("id") or "")
                if cid != "doc-changelog":
                    findings.extend(_find_copy_hygiene_hits(json.dumps(ch, ensure_ascii=False), f"docs/docs_data.js#{cid}", check_sunset=True, check_layer13=cid in _LAYER13_CHAPTER_IDS))
        except Exception: pass
    for rel_doc in sorted({*_PUBLIC_COPY_DOCS, *_ACTIVE_SUNSET_DOCS, *(p.relative_to(repo_root).as_posix() for p in (repo_root / "web" / "site").glob("*.html"))}):
        if (dp := repo_root / rel_doc).is_file():
            findings.extend(_find_copy_hygiene_hits(dp.read_text(encoding="utf-8", errors="ignore"), rel_doc, check_sunset=rel_doc in _ACTIVE_SUNSET_DOCS or rel_doc.startswith("web/site/"), check_layer13=rel_doc in _LAYER13_HYGIENE_DOCS))
    return findings


def _extract_demo_oaw_topbar(site_index_path: Path, version: str) -> str:
    raw = site_index_path.read_text(encoding="utf-8")
    m = re.search(r"<!-- OAW_UNIFIED_TOPBAR_START -->\s*([\s\S]*?)\s*<!-- OAW_UNIFIED_TOPBAR_END -->", raw)
    assert m, "Missing OAW_UNIFIED_TOPBAR markers in web/site/index.html"
    bar = m.group(1).replace('<header id="oawTopbar" class="oaw-topbar" role="banner">', '<div id="v9ShowcaseBar" class="v9-showcase-bar oaw-topbar">', 1)
    assert bar.endswith("</header>"), "Missing closing </header> in OAW topbar"
    bar = bar[:-len("</header>")] + "</div>"
    for old, new in (('href="./demo/"', 'href="__OAW_DEMO__"'), ('href="./docs/"', 'href="../docs/"'), ('href="./"', 'href="../"'), ('href="__OAW_DEMO__"', 'href="./"'), ('data-search-index="./search-index.json"', 'data-search-index="../search-index.json"')):
        bar = bar.replace(old, new)

    def _flip_tab(tm: re.Match[str]) -> str:
        tag_html, tab = tm.group(0), tm.group(1)
        tag_html = re.sub(r'\s*aria-current="page"', "", tag_html)
        if tab == "overview":
            return re.sub(r'class="([^"]+)"', lambda cm: 'class="' + " ".join(c for c in cm.group(1).split() if c != "is-active") + '"', tag_html)
        tag_html = re.sub(r'class="([^"]+)"', lambda cm: cm.group(0) if "is-active" in cm.group(1).split() else f'class="{cm.group(1)} is-active"', tag_html)
        return tag_html.replace('data-oaw-tab="demo"', 'aria-current="page" data-oaw-tab="demo"') if ("oaw-context-tab" in tag_html or "oaw-pop-tab" in tag_html) else tag_html

    bar = re.sub(r'<a\b[^>]*data-oaw-tab="(overview|demo)"[^>]*>', _flip_tab, bar)
    assert bar.count('aria-current="page" data-oaw-tab="demo"') == 2
    return re.sub(r"\?v=\d+\.\d+\.\d+", f"?v={version}", bar)


def _rewrite_demo_index_for_static(html_text: str) -> str:
    out = html_text.replace('href="/web/', 'href="../').replace('src="/web/', 'src="../').replace('content="/web/', 'content="../')
    topbar_html = _extract_demo_oaw_topbar(REPO_ROOT / "web" / "site" / "index.html", __version__)
    out, n = re.subn(r'<nav id="v9ShowcaseBar"[\s\S]*?</nav>', lambda _m: topbar_html, out, count=1)
    assert n == 1, "Failed to replace #v9ShowcaseBar with unified OAW topbar"
    css_extra = f'  <link rel="stylesheet" href="../assets/oaw_topbar.css?v={__version__}" />\n  <link rel="stylesheet" href="../assets/oaw_search.css?v={__version__}" />'
    for css_pat in (r'  <link rel="stylesheet" href="\.\./v9/dist/v9_studio_css(?:\.[^"]+)?\.css(?:\?v=[^"]*)?" />', r'  <link rel="stylesheet" href="\.\./v9/v9_shell\.css(?:\?v=[^"]*)?" />'):
        out, cn = re.subn(css_pat, lambda m: f"{m.group(0)}\n{css_extra}", out, count=1)
        if cn: break
    out = out.replace("</body>", f'  <script defer src="../assets/site_shell.js?v={__version__}"></script>\n  <script src="../assets/oaw_search.js?v={__version__}" defer></script>\n</body>', 1)
    if "AGY_STATIC_SHOWCASE" not in out:
        flag_tag = "<script>window.AGY_STATIC_SHOWCASE = true;</script>\n    "
        for js_pat in (r'<script src="\.\./v9/dist/v9_auth_boot(?:\.[^"]+)?\.js(?:\?v=[^"]*)?"></script>', r'<script src="\.\./v9/v9_auth_boot\.js(?:\?v=[^"]*)?"></script>', r'<script src="\.\./demo_snapshot\.js(?:\?v=[^"]*)?"></script>'):
            out, jn = re.subn(js_pat, lambda m: f"{flag_tag}{m.group(0)}", out, count=1)
            if jn: break
    return out


def _rewrite_manifest_for_static(raw_manifest: str) -> str:
    data = json.loads(raw_manifest)
    data["id"], data["start_url"], data["scope"] = "./", "./", "./"
    for ic in data.get("icons") or []:
        if isinstance(ic, dict) and isinstance(ic.get("src"), str): ic["src"] = ic["src"].replace("/web/", "./")
    return json.dumps(data, indent=2) + "\n"


def build_showcase(out_dir: Path, *, refresh: bool = False) -> dict[str, Any]:
    """Assemble static Three-Route Public Project Site in `out_dir` and enforce 0-leak privacy + copy gates."""
    if refresh:
        import export_depersonalized_showcase as eds
        eds.main()
    import site_docs_builder, site_search_index
    web_dir, v9_dir, demo_out, assets_out = REPO_ROOT / "web", REPO_ROOT / "web" / "v9", out_dir / "demo", out_dir / "assets"
    if out_dir.exists(): shutil.rmtree(out_dir)
    for d in (out_dir, demo_out, assets_out, out_dir / "v9"): d.mkdir(parents=True, exist_ok=True)
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")
    src_html = web_dir / "index.html" if (web_dir / "index.html").is_file() else v9_dir / "index.html"
    demo_html = _rewrite_demo_index_for_static(src_html.read_text(encoding="utf-8"))
    assert "window.AGY_STATIC_SHOWCASE = true;" in demo_html, "Missing AGY_STATIC_SHOWCASE flag in demo/index.html"
    (demo_out / "index.html").write_text(demo_html, encoding="utf-8")
    (out_dir / "manifest.webmanifest").write_text(_rewrite_manifest_for_static((web_dir / "manifest.webmanifest").read_text(encoding="utf-8")), encoding="utf-8")
    for asset_name in ("demo_snapshot.js", "gallery_select.js", "sheet_builder.js", "icon.svg", "icon-192.png", "icon-512.png"):
        if (src := web_dir / asset_name).is_file():
            strip_png_metadata(src, out_dir / asset_name) if src.suffix.lower() == ".png" else shutil.copy2(src, out_dir / asset_name)
    for src_d, pat, dst_d in ((web_dir, "demo_thumb_*.png", demo_out), (REPO_ROOT / "docs" / "assets", "*.png", assets_out), (REPO_ROOT / "docs" / "assets", "*.svg", assets_out)):
        for asset_file in sorted(src_d.glob(pat)): strip_png_metadata(asset_file, dst_d / asset_file.name) if asset_file.suffix.lower() == ".png" else shutil.copy2(asset_file, dst_d / asset_file.name)
    for fp in sorted([*v9_dir.glob("v9_*.css"), *v9_dir.glob("v9_*.js")]): shutil.copy2(fp, out_dir / "v9" / fp.name)
    shutil.copytree(v9_dir / "vendor", out_dir / "v9" / "vendor", dirs_exist_ok=True)
    if (v9_dir / "dist").is_dir(): shutil.copytree(v9_dir / "dist", out_dir / "v9" / "dist", dirs_exist_ok=True)
    site_meta = site_docs_builder.build_site_pages(REPO_ROOT, out_dir, __version__)
    site_search_index.write_search_index(REPO_ROOT, out_dir, site_docs_builder.build_docs_data(REPO_ROOT, __version__), __version__)
    if findings := scan_showcase_privacy(out_dir):
        raise RuntimeError(f"Showcase privacy scan failed ({len(findings)} issue(s)):\n  - " + "\n  - ".join(findings[:10]))
    if copy_findings := check_public_copy_hygiene(out_dir, REPO_ROOT):
        raise RuntimeError(f"Showcase public-copy hygiene failed ({len(copy_findings)} issue(s)):\n  - " + "\n  - ".join(copy_findings[:10]))
    files = [p for p in out_dir.rglob("*") if p.is_file()]
    return {"ok": True, "version": __version__, "out_dir": str(out_dir), "files": len(files), "bytes": sum(p.stat().st_size for p in files), "privacy_findings": 0, "copy_findings": 0, **site_meta}


def main() -> int:
    parser = argparse.ArgumentParser(description="Build depersonalized static GitHub Pages showcase.")
    parser.add_argument("--out", default=str(REPO_ROOT / "build" / "gh-pages"), help="Output directory")
    parser.add_argument("--refresh", action="store_true", help="Re-export web/demo_snapshot.js from live data first")
    parser.add_argument("--check", action="store_true", help="Build into a temp dir and fail non-zero on any leak or copy issue")
    args = parser.parse_args()
    if args.check:
        with tempfile.TemporaryDirectory() as tmp_dir: res = build_showcase(Path(tmp_dir), refresh=args.refresh)
        if res.get("privacy_findings", 0) != 0 or res.get("copy_findings", 0) != 0: return 1
        print(f"[✓] Verified v{res['version']} showcase ({res['files']} files, {res['chapters']} chapters, {res.get('tool_cards', 0)} tool cards, 0 hygiene findings)")
        return 0
    res = build_showcase(Path(args.out).resolve(), refresh=args.refresh)
    print(f"[✓] Built v{res['version']} showcase in {res['out_dir']} ({res['files']} files, {res['bytes']} B, {res['chapters']} chapters, {res.get('tool_cards', 0)} tool cards, 0 hygiene findings)")
    return 0

if __name__ == "__main__": sys.exit(main())
