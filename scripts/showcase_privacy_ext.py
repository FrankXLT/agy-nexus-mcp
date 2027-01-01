#!/usr/bin/env python3
"""Companion privacy, realistic aliasing, and v5.6.0 telemetry scrubbers for showcase export."""
from __future__ import annotations

import contextlib, copy, hashlib, hmac, json, os, re, sqlite3
from pathlib import Path
from typing import Any, Iterable
try: from showcase_privacy_zones import ALLOWED_TSS_ROW_KEYS, ALLOWED_TSS_VIEW_KEYS, scrub_task_size_zones, scrub_zone_row_meta
except ImportError: from scripts.showcase_privacy_zones import ALLOWED_TSS_ROW_KEYS, ALLOWED_TSS_VIEW_KEYS, scrub_task_size_zones, scrub_zone_row_meta

REALISTIC_PROJECT_POOL: tuple[tuple[str, str], ...] = (
    ("api-gateway", "API Gateway"), ("edge-router", "Edge Router"), ("mobile-app", "Mobile App"), ("search-indexer", "Search Indexer"), ("billing-service", "Billing Service"), ("design-system", "Design System"), ("telemetry-pipeline", "Telemetry Pipeline"),
    ("docs-portal", "Docs Portal"), ("auth-service", "Auth Service"), ("notification-hub", "Notification Hub"), ("event-broker", "Event Broker"), ("cache-cluster", "Cache Cluster"), ("analytics-core", "Analytics Core"), ("deploy-runner", "Deploy Runner"),
    ("config-store", "Config Store"), ("scheduler-daemon", "Scheduler Daemon"), ("log-aggregator", "Log Aggregator"), ("feature-flags", "Feature Flags"), ("webhook-relay", "Webhook Relay"), ("report-engine", "Report Engine"), ("media-transcoder", "Media Transcoder"),
    ("queue-worker", "Queue Worker"), ("cli-toolkit", "CLI Toolkit"), ("sdk-runtime", "SDK Runtime"), ("schema-registry", "Schema Registry"), ("metrics-agent", "Metrics Agent"), ("status-page", "Status Page"), ("graphql-mesh", "GraphQL Mesh"),
    ("policy-engine", "Policy Engine"), ("audit-stream", "Audit Stream"), ("sync-worker", "Sync Worker"), ("release-bot", "Release Bot"), ("rate-limiter", "Rate Limiter"), ("job-orchestrator", "Job Orchestrator"), ("vector-store", "Vector Store"),
    ("secret-vault", "Secret Vault"), ("trace-collector", "Trace Collector"), ("alert-router", "Alert Router"), ("query-planner", "Query Planner"), ("asset-bundler", "Asset Bundler"), ("stream-processor", "Stream Processor"), ("token-issuer", "Token Issuer"),
    ("health-checker", "Health Checker"), ("diff-viewer", "Diff Viewer"), ("data-catalog", "Data Catalog"), ("patch-manager", "Patch Manager"), ("edge-cache", "Edge Cache"), ("model-registry", "Model Registry"), ("build-cache", "Build Cache"),
    ("artifact-store", "Artifact Store"), ("config-diff", "Config Diff"), ("session-proxy", "Session Proxy"), ("audit-ledger", "Audit Ledger"), ("quota-guard", "Quota Guard"), ("route-planner", "Route Planner"), ("bundle-lint", "Bundle Lint"),
    ("state-machine", "State Machine"), ("event-replay", "Event Replay"), ("metric-bridge", "Metric Bridge"), ("schema-linter", "Schema Linter"), ("log-router", "Log Router"), ("span-buffer", "Span Buffer"), ("batch-loader", "Batch Loader"),
    ("task-runner", "Task Runner"), ("cron-service", "Cron Service"), ("file-watcher", "File Watcher"), ("blob-gateway", "Blob Gateway"), ("key-rotator", "Key Rotator"), ("cert-manager", "Cert Manager"), ("dns-updater", "DNS Updater"),
    ("flag-service", "Flag Service"), ("hook-broker", "Hook Broker"), ("diff-engine", "Diff Engine"), ("lint-daemon", "Lint Daemon"), ("spec-checker", "Spec Checker"), ("flow-builder", "Flow Builder"), ("grid-engine", "Grid Engine"),
    ("plot-service", "Plot Service"), ("chart-kernel", "Chart Kernel"), ("data-sampler", "Data Sampler"), ("pack-builder", "Pack Builder"), ("sync-adapter", "Sync Adapter"), ("edge-worker", "Edge Worker"), ("node-monitor", "Node Monitor"),
    ("mail-gateway", "Mail Gateway"),
)

DOMAIN_TITLES: dict[str, list[str]] = {
    "graphql-mesh": ["Deterministic Schema Stitching & Federation Graph", "Mesh Studio — Canvas Router, Rate Solver & Portals", "Progressive Setup Wizard, Cache Layer & Adaptive UI", "Capsule Vault, Query Governance & Telemetry Shell"],
    "telemetry-pipeline": ["Edge Telemetry v2.0 — Event Bus Audit & Alert Debounce", "Stream Ingest v2.0 — Clip Indexing & Responsive Dashboard", "Storage Collector Integration — Sequence Engine & Buffering", "Pipeline Presets Migration, Curve Solver & Timeline Views"],
    "edge-router": ["Edge Router Collector & Device Registry Sync", "Mobile Control Panel Redesign & Responsive Grid Overhaul"],
    "docs-portal": ["Docs Core Sprints 1–14 — Publishing Engine & Edge CI", "Portal Landing Page, Control-Plane & OIDC Auth", "Interactive Module Views & Search Index Overhaul", "Stepped Domain Mosaics & Navigation Skill Trees", "Sprint 12 Release Closeout & Live Preview"],
    "queue-worker": ["Sprints 1–5 (v1.0.0) — Core UX, Quick-Add & Calendar Sync", "Phase 0.5 — Container Stack, Scoped Auth & Core UI", "Phase 1.5 — Explorer Slideout, Routines & Category Filters"],
    "notification-hub": ["Stages 1.0–3.8 — Core Classifier, Wizard & Flow Audit", "Stage 5.1 — 3-Factor Outcomes & Multi-Pool Rules", "Stage 6.0 — Parent Provider Consolidation & 6-Stage Flow", "Stage 7.2 — Holdout Verification & Delta Scoreboard"],
    "deploy-runner": ["Infra Ops v2.0 — Container Guardrails & Observability", "Document Archive Recovery & Worker Pinning Fix", "Identity Phase 1 — Directory OIDC & SSO Standup", "Service Gateways v1.1 — Config Sync & Internal Routing"],
    "release-bot": ["Compose Hardening, Memory Caps & Watchdog Monitors", "Automated Stack Sync & Rollback Verification"],
    "config-store": ["Workspace v2.0 — 3-Pillar Layout & Worktree Recovery", "Permissions v1.0 — Sandbox & Command Allowlist Rules", "Service Fleet v1.0 — Sidecar Health & Readiness Sweep", "Architecture v2.6 — Dual-Pool 8-Agent Roster & Carbon 4"],
    "media-transcoder": ["Edition 6.0 — Interactive DSP Pipeline & 3-Tier Solver"],
    "design-system": ["Component Token Bank & Responsive Theme Editor"],
    "analytics-core": ["Coordinate Solver & Time-Series Horizon Renderer"],
    "search-indexer": ["Sprint 0 — Inverted Index, Boundaries & Query Layers"],
    "scratch-prototypes": ["Workspace Hygiene v1.0 — Session Archiver & Standardization"],
}

_STD_BRANCHES = frozenset({"main", "master", "develop", "dev", "staging", "release"})
_GENERIC_HOME_USERS = frozenset({"dev", "ubuntu", "app"})
_GENERIC_HOME_CHECK = _GENERIC_HOME_USERS | frozenset({"root", "user", "runner", "actions", "docker"})
_ENV_SECRET_KEYS = ("PATH_SECRET", "PRAXIS_MCP_TOKEN", "POLYGLOT_MCP_TOKEN", "HOST_BRIDGE_TOKEN", "GEMINI_API_KEY", "SUBDOMAIN_HASH")
_EXTRA_HOST_LOCAL_RE = re.compile(r"(?<![A-Za-z0-9_.-])(?!app-node\.local\b)[a-z0-9_-]+(?:\.[a-z0-9_-]+)*\.local\b", re.I)
_EXTRA_HOST_NET_RE = re.compile(r"(?<![A-Za-z0-9_.-])[a-z0-9_-]+(?:\.[a-z0-9_-]+)*\.(?:lan|ts\.net|home\.arpa)\b", re.I)
_BARE_HOME_RE = re.compile(r"(/(?:home|Users)/|[A-Za-z]:(?:/|\\{1,2})(?i:Users)(?:/|\\{1,2}))([A-Za-z0-9._-]+)(?![A-Za-z0-9._-])")
_BAD_HOST_LEAK_RE = re.compile(r"(?<![A-Za-z0-9_.-])(?:(?!app-node\.local\b)[a-z0-9_-]+(?:\.[a-z0-9_-]+)*\.local|[a-z0-9_-]+(?:\.[a-z0-9_-]+)*\.(?:lan|ts\.net|home\.arpa))\b", re.I)
_RFC1918_RE = re.compile(r"\b(?:192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+)\b")
_UUID_EXACT_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", re.I)
_UUID_SCAN_RE = re.compile(r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b", re.I)
_SFP_SKIP_SCRUB_KEYS = frozenset({"project_id", "p", "pl", "label", "project_name", "conversation_id", "cid", "sl", "short_id", "title", "workspace", "key", "effort", "model_key", "deprecated", "sunset_date", "b", "e"})
_SFP_EM_KNOWN = frozenset({"projects", "sessions", "subagents", "models"})
_SFP_TOP_KNOWN = frozenset({
    "by_project", "by_session", "effort_medians", "project_runs", "session_runs",
    "by_role", "by_model", "runs", "model_runs", "task_size_summary",
    "scatter_mode", "scatter_cap", "scatter_tables", "scatter_cols", "scatter_runs",
    "has_cost_data", "total_cost_usd", "total_cache_saved_usd",
})
_SFP_CANONICAL_ROLES = frozenset({
    "lead-architect", "swarm-orchestrator", "repo-scout", "test-auditor",
    "gemini-surgeon", "rapid-prototyper", "gemini-specialist", "partner-specialist",
    "partner-backup", "primary-sentinel", "secondary-sentinel", "partner-sentinel",
    "subagent",
})
_DW_SEC_KNOWN = frozenset({"keys", "by_key", "layers", "cost_layers", "token_layers"})

_SHOWCASE_SALT = b"agy-nexus-v323-public-showcase"
def _h12(raw: str) -> str: return hashlib.sha256((raw or "").strip().lower().encode("utf-8")).hexdigest()[:12]
def _hmac6(raw: str) -> str: return hmac.new(_SHOWCASE_SALT, (raw or "").strip().lower().encode("utf-8"), hashlib.sha256).hexdigest()[:6]

def repo_slug_from_ws(raw_ws: str) -> str:
    """Extract repository slug from a workspace or worktree path across both worktree layouts."""
    clean = (raw_ws or "").strip().replace("\\", "/").rstrip("/")
    if not clean or not (parts := [p for p in Path(clean).parts if p and p != "/"]): return ""
    if "worktrees" in parts:
        idx = parts.index("worktrees")
        if idx + 2 < len(parts): return parts[idx + 1]
        return parts[idx - 1] if idx > 0 else (parts[idx + 1] if idx + 1 < len(parts) else "")
    return Path(clean).name

def pick_realistic_alias(raw_slug: str, used_slugs: Iterable[str]) -> tuple[str, str]:
    """Deterministically pick an unused (slug, display_name) from REALISTIC_PROJECT_POOL via SHA-256."""
    used, n = set(used_slugs or ()), len(REALISTIC_PROJECT_POOL)
    start = int(_h12(raw_slug), 16) % n
    for offset in range(n):
        slug, disp = REALISTIC_PROJECT_POOL[(start + offset) % n]
        if slug not in used: return slug, disp
    ver = 2
    while True:
        for offset in range(n):
            base_slug, base_disp = REALISTIC_PROJECT_POOL[(start + offset) % n]
            if (cand := f"{base_slug}-v{ver}") not in used: return cand, f"{base_disp} V{ver}"
        ver += 1

def load_all_secret_values() -> list[str]:
    """Load all secret values (>= 6 chars, including '/' URLs/tokens) from secrets.env and env vars."""
    env_file = os.environ.get("AG_BRIDGE_ENV_FILE", "").strip()
    sec_p = Path(env_file).expanduser() if env_file else (Path.home() / ".config" / "ag-bridge-mcp" / "secrets.env")
    vals: set[str] = set()
    if sec_p.is_file():
        for ln in sec_p.read_text(encoding="utf-8", errors="ignore").splitlines():
            if (s := ln.strip()) and not s.startswith("#") and "=" in s:
                if len(v := s.split("=", 1)[1].strip().strip("\"'")) >= 6: vals.add(v)
    for ek in _ENV_SECRET_KEYS:
        if len(ev := os.environ.get(ek, "").strip()) >= 6: vals.add(ev)
    return sorted(vals, key=len, reverse=True)

def scrub_extra_text_guards(text: str, secret_vals: Iterable[str]) -> str:
    """Scrub secret values (including '/'), internal hostnames, and bare POSIX/Windows home paths."""
    if not text: return ""
    out = text
    for sec in sorted((str(s) for s in (secret_vals or ()) if len(str(s)) >= 6), key=len, reverse=True):
        if len(sec) >= 8: out = re.sub(re.escape(sec), "showcase_token", out, flags=re.I)
        elif sec in out: out = out.replace(sec, "showcase_token")
    out = _EXTRA_HOST_LOCAL_RE.sub("app-node.local", _EXTRA_HOST_NET_RE.sub("app-node.local", out))
    return _BARE_HOME_RE.sub(
        lambda m: (f"/home/{m.group(2) if m.group(2) in _GENERIC_HOME_USERS else 'dev'}"
                   if m.group(1).startswith("/") else f"{m.group(1)}{m.group(2) if m.group(2) in _GENERIC_HOME_USERS else 'dev'}"),
        out,
    )

def normalize_handoff_branch(raw_branch: Any, is_public: bool, dp: Any) -> str:
    """Preserve standard branches, scrub public repo branches, and map private branches to feat/wave-N."""
    if not (raw := str(raw_branch or "").strip()): return ""
    if raw.lower() in _STD_BRANCHES: return raw.lower()
    if is_public: return str(dp.scrub_text(raw))
    return f"feat/wave-{(int(hashlib.sha256(raw.lower().encode('utf-8')).hexdigest()[:8], 16) % 8) + 1}"

def _scrub_str(val: Any, dp: Any, scrub_dyn_ws: Any) -> str:
    return str(scrub_dyn_ws(dp.scrub_text(str(val)), dp)) if val else ""

def _scrub_nested(val: Any, dp: Any, scrub_dyn_ws: Any) -> Any:
    if isinstance(val, str): return _scrub_str(val, dp, scrub_dyn_ws)
    if isinstance(val, list): return [_scrub_nested(x, dp, scrub_dyn_ws) for x in val]
    if isinstance(val, dict): return {(_scrub_str(k, dp, scrub_dyn_ws) if isinstance(k, str) else k): _scrub_nested(v, dp, scrub_dyn_ws) for k, v in val.items()}
    return val

def _scrub_remaining_strings(row: dict[str, Any], dp: Any, scrub_dyn_ws: Any) -> None:
    for k, v in list(row.items()):
        if k not in _SFP_SKIP_SCRUB_KEYS and isinstance(v, (str, list, dict)): row[k] = _scrub_nested(v, dp, scrub_dyn_ws)

def _slug_from_pid(raw_pid: str, aliased_pname: str, dp: Any, pid_slugs: dict[str, str]) -> str:
    if raw_pid in pid_slugs: return pid_slugs[raw_pid]
    if raw_pid and isinstance((p2a := getattr(dp, "_pid_to_alias", None)), dict) and raw_pid in p2a and p2a[raw_pid] and p2a[raw_pid][0]:
        return str(p2a[raw_pid][0])
    if raw_pid == "outside-of-project": return "scratch-prototypes"
    if raw_pid.startswith("ws:"): return str(dp.alias_repo(raw_pid[3:]))
    if aliased_pname:
        for slug, disp in getattr(dp, "_SLUG_DISPLAY", {}).items():
            if disp == aliased_pname: return str(slug)
    return "scratch-prototypes"

def _strip_effort_suffix(label: str, effort: str) -> str:
    suffix = f" ({effort})"
    return label[: -len(suffix)] if effort and label.endswith(suffix) else label

def _is_pid_mapped(raw_pid: str, dp: Any, pid_slugs: dict[str, str]) -> bool:
    if not raw_pid: return False
    p2a = getattr(dp, "_pid_to_alias", None)
    return raw_pid in pid_slugs or (isinstance(p2a, dict) and raw_pid in p2a and bool(p2a[raw_pid][0]))

def _alias_sfp_id(raw_id: Any, dp: Any) -> str:
    val = str(raw_id or "")
    return str(dp.uuid_alias(val)) if val else ""

def _scrub_sfp_project_row(
    row: dict[str, Any], dp: Any, scrub_dyn_ws: Any, pid_slugs: dict[str, str], *, has_effort_suffix: bool = False,
    label_map: dict[str, tuple[str, str]] | None = None,
) -> None:
    raw_pid, eff = str(row.get("project_id") or row.get("p") or row.get("key") or ""), str(row.get("effort") or "")
    raw_lbl = _strip_effort_suffix(str(row.get("label") or ""), eff) if (has_effort_suffix and row.get("label")) else ""
    raw_name = str(row.get("project_name") or row.get("pl") or raw_lbl or row.get("label") or "")
    raw_ws = str(row.get("workspace") or "")
    ws_slug = dp.alias_repo(ws_raw) if (ws_raw := repo_slug_from_ws(raw_ws)) else ""
    new_pid, new_pname = _alias_sfp_id(raw_pid, dp), dp.alias_project_name(raw_pid, raw_name, ws_slug)
    mapped_slug = _slug_from_pid(raw_pid, new_pname, dp, pid_slugs)
    slug_hint = mapped_slug if _is_pid_mapped(raw_pid, dp, pid_slugs) else (ws_slug or mapped_slug)
    if raw_pid:
        pid_slugs[raw_pid] = slug_hint
        if isinstance((p2a := getattr(dp, "_pid_to_alias", None)), dict) and raw_pid != "__other_projects__":
            p2a.setdefault(raw_pid, (slug_hint, new_pname))
        if label_map is not None: label_map.setdefault(raw_pid, (new_pid, new_pname))
    for pk in ("project_id", "p"):
        if pk in row: row[pk] = new_pid
    if "key" in row:
        if str(row.get("key") or "") == raw_pid: row["key"] = new_pid
        elif isinstance(row["key"], str): row["key"] = _scrub_str(row["key"], dp, scrub_dyn_ws)
    for nk in ("project_name", "pl"):
        if nk in row: row[nk] = new_pname
    if "label" in row: row["label"] = f"{new_pname} ({eff})" if (has_effort_suffix and eff) else new_pname
    if raw_ws: row["workspace"] = dp.alias_workspace_path(raw_ws, slug_hint)
    new_cid = ""
    for ck in ("conversation_id", "cid"):
        if row.get(ck): row[ck] = new_cid = _alias_sfp_id(row[ck], dp)
    if "short_id" in row: row["short_id"] = new_cid[:8]
    for tk in ("title", "sl"):
        if row.get(tk): row[tk] = dp.alias_title(str(row[tk]), slug_hint, new_cid or new_pid)
    _scrub_remaining_strings(row, dp, scrub_dyn_ws)

def _scrub_sfp_session_row(
    row: dict[str, Any], dp: Any, scrub_dyn_ws: Any, pid_slugs: dict[str, str], *, has_effort_suffix: bool = False,
    label_map: dict[str, tuple[str, str]] | None = None,
) -> None:
    raw_pid = str(row.get("project_id") or row.get("p") or "")
    raw_cid, eff = str(row.get("conversation_id") or row.get("cid") or row.get("key") or ""), str(row.get("effort") or "")
    new_pid, new_cid = _alias_sfp_id(raw_pid, dp), _alias_sfp_id(raw_cid, dp)
    raw_ws = str(row.get("workspace") or "")
    ws_slug = dp.alias_repo(ws_raw) if (ws_raw := repo_slug_from_ws(raw_ws)) else ""
    mapped_slug = _slug_from_pid(raw_pid, "", dp, pid_slugs)
    slug_hint = mapped_slug if _is_pid_mapped(raw_pid, dp, pid_slugs) else (ws_slug or mapped_slug)
    raw_lbl = _strip_effort_suffix(str(row.get("label") or ""), eff) if (has_effort_suffix and row.get("label")) else ""
    new_title = dp.alias_title(str(row.get("title") or row.get("sl") or raw_lbl or row.get("label") or ""), slug_hint, new_cid)
    if label_map is not None and raw_cid: label_map.setdefault(raw_cid, (new_cid, new_title))
    for ck in ("conversation_id", "cid"):
        if ck in row: row[ck] = new_cid
    if "key" in row:
        if str(row.get("key") or "") == raw_cid: row["key"] = new_cid
        elif isinstance(row["key"], str): row["key"] = _scrub_str(row["key"], dp, scrub_dyn_ws)
    if "short_id" in row: row["short_id"] = new_cid[:8]
    for pk in ("project_id", "p"):
        if pk in row: row[pk] = new_pid
    for tk in ("title", "sl"):
        if tk in row: row[tk] = new_title
    if "label" in row: row["label"] = f"{new_title} ({eff})" if (has_effort_suffix and eff) else new_title
    if raw_ws: row["workspace"] = dp.alias_workspace_path(raw_ws, slug_hint)
    new_pname = dp.alias_project_name(raw_pid, str(row.get("project_name") or row.get("pl") or ""), slug_hint)
    for nk in ("project_name", "pl"):
        if nk in row: row[nk] = new_pname
    if raw_pid and raw_pid != "__other_projects__":
        pid_slugs.setdefault(raw_pid, slug_hint)
        if isinstance((p2a := getattr(dp, "_pid_to_alias", None)), dict): p2a.setdefault(raw_pid, (slug_hint, new_pname))
    _scrub_remaining_strings(row, dp, scrub_dyn_ws)

def _scrub_sfp_scatter_row(row: dict[str, Any], dp: Any, scrub_dyn_ws: Any, pid_slugs: dict[str, str]) -> None:
    if any(k in row for k in ("p", "pl", "project_id", "project_name")): _scrub_sfp_project_row(row, dp, scrub_dyn_ws, pid_slugs)
    elif any(k in row for k in ("cid", "conversation_id", "sl", "short_id", "title")): _scrub_sfp_session_row(row, dp, scrub_dyn_ws, pid_slugs)
    else:
        if row.get("workspace"):
            row["workspace"] = dp.alias_workspace_path(str(row["workspace"]), dp.alias_repo(repo_slug_from_ws(str(row["workspace"]))))
        for k in ("key", "label"):
            if isinstance(row.get(k), str): row[k] = _scrub_str(row[k], dp, scrub_dyn_ws)
        _scrub_remaining_strings(row, dp, scrub_dyn_ws)

def _load_model_specs_map() -> dict[str, dict[str, Any]]:
    try: from agy_nexus import model_pricing
    except ImportError:
        import sys
        if (src_dir := str(Path(__file__).resolve().parent.parent / "src")) not in sys.path: sys.path.insert(0, src_dir)
        from agy_nexus import model_pricing
    return model_pricing.get_model_specs_map()

def _canonical_model_keys() -> frozenset[str]: return frozenset(str(k) for k in _load_model_specs_map())

def _scrub_sfp_scatter_tables(st: Any, dp: Any, scrub_dyn_ws: Any) -> None:
    if not isinstance(st, dict): return
    if isinstance(st.get("p"), list): st["p"] = [_alias_sfp_id(v, dp) for v in st["p"]]
    if isinstance(st.get("c"), list): st["c"] = [_alias_sfp_id(v, dp) for v in st["c"]]
    if isinstance(st.get("r"), list):
        st["r"] = [s if (s := str(v or "")) in _SFP_CANONICAL_ROLES else _scrub_str(s, dp, scrub_dyn_ws) for v in st["r"]]
    if isinstance(st.get("m"), list):
        canon_models = _canonical_model_keys()
        st["m"] = [s if (s := str(v or "")) in canon_models else _scrub_str(s, dp, scrub_dyn_ws) for v in st["m"]]
    _scrub_unlisted_keys(st, ("r", "m", "p", "c"), dp)

def _scrub_unlisted_keys(mapping: dict[str, Any], known: Iterable[str], dp: Any) -> None:
    known_set = set(known)
    for k in list(mapping.keys()):
        if k not in known_set:
            nk = dp.scrub_text(k) if isinstance(k, str) else k
            v = mapping.pop(k) if nk != k else mapping[k]
            mapping[nk] = _scrub_plain(v, dp)

_ACTIVE_PEER_SUFFIX_RE = re.compile(r"^(.*?)( \+\d+)$")

def _scrub_tss_active_peers(val: Any, all_canon_labels: frozenset[str]) -> str:
    if not (raw := str(val or "").strip()): return ""
    kept: list[str] = []
    for tok in raw.split(","):
        if not (t := tok.strip()): continue
        m = _ACTIVE_PEER_SUFFIX_RE.match(t)
        base, suf = (m.group(1).strip(), m.group(2)) if m else (t, "")
        if base and base in all_canon_labels: kept.append(f"{base}{suf}")
    return ", ".join(kept) if kept else "other"

def _tss_remap(raw_key: Any, raw_lbl: Any, kind: str, dp: Any, scrub_dyn_ws: Any, pid_slugs: dict[str, str], lmap: dict[str, tuple[str, str]], canon: frozenset[str], pid_hint: str = "") -> tuple[str, str]:
    ks, ls = str(raw_key or ""), str(raw_lbl or "")
    if kind in ("subagents", "models"):
        return (ks, _scrub_plain(ls, dp) if ls else "") if ks in canon else (f"{kind[:-1]}-{_hmac6(ks)}" if ks else "other", "Other")
    if ks and ks in lmap and lmap[ks][1]: return lmap[ks]
    nk, slug = (_alias_sfp_id(ks, dp) if ks else ""), _slug_from_pid(pid_hint or (ks if kind == "projects" else ""), "", dp, pid_slugs)
    nl = (dp.alias_project_name(ks, ls, slug) if kind == "projects" else dp.alias_title(ls, slug, nk)) if (ks or ls) else ""
    if ks: lmap[ks] = (nk, nl)
    return nk, nl

def _scrub_tss_entry(entry: dict[str, Any], kind: str, dp: Any, scrub_dyn_ws: Any, pid_slugs: dict[str, str], maps: dict[str, dict[str, tuple[str, str]]], canon: frozenset[str], all_canon: frozenset[str], all_canon_labels: frozenset[str], key_hint: str = "") -> str:
    raw_pid = str(entry.get("project_id") or entry.get("p") or ((entry.get("key") or key_hint) if kind == "projects" else "") or "")
    raw_ws = str(entry.get("workspace") or "")
    ws_slug = dp.alias_repo(ws_raw) if (ws_raw := repo_slug_from_ws(raw_ws)) else ""
    raw_lbl = entry.get("label") or (entry.get("project_name") or entry.get("pl") if kind == "projects" else (entry.get("title") or entry.get("sl") if kind == "sessions" else None))
    nk, nl = _tss_remap(entry.get("key") or key_hint, raw_lbl, kind, dp, scrub_dyn_ws, pid_slugs, maps.get(kind, {}), canon, raw_pid)
    if "key" in entry: entry["key"] = nk
    if "label" in entry: entry["label"] = nl
    if "active_peers" in entry: entry["active_peers"] = _scrub_tss_active_peers(entry["active_peers"], all_canon_labels)
    if "peer_keys" in entry: entry["peer_keys"] = [str(x) if str(x) in all_canon else "other" for x in entry["peer_keys"]] if isinstance(entry["peer_keys"], list) else (["other"] if entry["peer_keys"] else [])
    npid = ""
    if raw_pid or "project_name" in entry or "pl" in entry:
        npid, npname = _tss_remap(raw_pid, entry.get("project_name") or entry.get("pl"), "projects", dp, scrub_dyn_ws, pid_slugs, maps["projects"], frozenset(), raw_pid)
        for k in (k for k in ("project_id", "p", "project_name", "pl") if k in entry): entry[k] = npid if k in ("project_id", "p") else npname
    new_cid, sess_title = "", ""
    for ck in ("conversation_id", "cid"):
        if ck in entry:
            new_cid, sess_title = _tss_remap(entry[ck], entry.get("title") or entry.get("sl"), "sessions", dp, scrub_dyn_ws, pid_slugs, maps["sessions"], frozenset(), raw_pid)
            entry[ck] = new_cid
    if "short_id" in entry: entry["short_id"] = str(entry.get("conversation_id") or entry.get("cid") or (nk if kind == "sessions" else ""))[:8]
    mapped_slug = _slug_from_pid(raw_pid, "", dp, pid_slugs)
    slug_hint = mapped_slug if _is_pid_mapped(raw_pid, dp, pid_slugs) else (ws_slug or mapped_slug)
    for tk in (k for k in ("title", "sl") if k in entry): entry[tk] = nl if kind == "sessions" else (sess_title or dp.alias_title(str(entry[tk] or ""), slug_hint, new_cid or npid or nk))
    if raw_ws: entry["workspace"] = dp.alias_workspace_path(raw_ws, slug_hint)
    scrub_zone_row_meta(entry)
    _scrub_unlisted_keys(entry, ALLOWED_TSS_ROW_KEYS, dp)
    return nk

def _scrub_tss_seq(seq: Any, cb: Any, dp: Any) -> Any:
    if not isinstance(seq, list): return _scrub_plain(seq, dp)
    for i, x in enumerate(seq): seq[i] = x if (isinstance(x, dict) and cb(x) is not None) else _scrub_plain(x, dp)
    return seq

def _scrub_task_size_summary(tss: Any, dp: Any, scrub_dyn_ws: Any, pid_slugs: dict[str, str], proj_label_map: dict[str, tuple[str, str]], sess_label_map: dict[str, tuple[str, str]]) -> None:
    """Depersonalize task_size_summary views, buckets, handlers, and top_handler_keys consistently."""
    if not isinstance(tss, dict): return
    if not isinstance(views := tss.get("views"), dict): _scrub_unlisted_keys(tss, () if "views" in tss else ("views",), dp); return
    specs_map, canon_models = _load_model_specs_map(), _canonical_model_keys()
    all_canon, maps = _SFP_CANONICAL_ROLES | canon_models, {"projects": proj_label_map, "sessions": sess_label_map}
    all_canon_labels = all_canon | {" ".join(w.capitalize() for w in r.split("-")) for r in _SFP_CANONICAL_ROLES} | {str(v) for m in specs_map.values() for f in ("label", "short_label") if (v := m.get(f))}
    for kind in _SFP_EM_KNOWN:
        if not isinstance(view := views.get(kind), dict):
            if kind in views: views[kind] = _scrub_plain(view, dp)
            continue
        canon = _SFP_CANONICAL_ROLES if kind == "subagents" else (canon_models if kind == "models" else frozenset())
        scrub_ent = lambda row, kh="", k=kind, c=canon: _scrub_tss_entry(row, k, dp, scrub_dyn_ws, pid_slugs, maps, c, all_canon, all_canon_labels, kh)
        if "rows" in view: view["rows"] = _scrub_tss_seq(view["rows"], scrub_ent, dp)
        if isinstance(b_src := view.get("buckets"), list): view["buckets"] = b_src = [b if isinstance(b, dict) else _scrub_plain(b, dp) for b in b_src]
        elif isinstance(b_src, dict): view["buckets"] = b_src = {(dp.scrub_text(k) if isinstance(k, str) else k): (v if isinstance(v, dict) else _scrub_plain(v, dp)) for k, v in b_src.items()}
        elif "buckets" in view: view["buckets"] = _scrub_plain(b_src, dp)
        for b in (x for x in (b_src if isinstance(b_src, list) else (b_src.values() if isinstance(b_src, dict) else ())) if isinstance(x, dict)):
            if "handlers" in b: b["handlers"] = _scrub_tss_seq(b["handlers"], scrub_ent, dp)
            if isinstance(raw_bk := b.get("by_key"), dict):
                remapped: dict[str, Any] = {}
                for k, v in raw_bk.items():
                    nk = scrub_ent(v, str(k or "")) if isinstance(v, dict) else _tss_remap(k, "", kind, dp, scrub_dyn_ws, pid_slugs, maps.get(kind, {}), canon)[0]
                    sv = v if isinstance(v, dict) else _scrub_plain(v, dp)
                    remapped[nk] = _merge_dw_value(remapped[nk], sv) if nk in remapped else sv
                b["by_key"] = remapped
            elif "by_key" in b: b["by_key"] = _scrub_plain(raw_bk, dp)
            _scrub_unlisted_keys(b, ("handlers", "by_key"), dp)
        if isinstance(thk := view.get("top_handler_keys"), list):
            seen: set[str] = set(); view["top_handler_keys"] = [nk for k in thk if (nk := _tss_remap(k, "", kind, dp, scrub_dyn_ws, pid_slugs, maps.get(kind, {}), canon)[0]) not in seen and not seen.add(nk)]
        elif "top_handler_keys" in view: view["top_handler_keys"] = _scrub_plain(thk, dp)
        if "zones" in view: view["zones"] = scrub_task_size_zones(view["zones"], kind, dp, scrub_dyn_ws, pid_slugs, maps, canon, all_canon, _tss_remap)
        _scrub_unlisted_keys(view, ALLOWED_TSS_VIEW_KEYS, dp)
    _scrub_unlisted_keys(views, _SFP_EM_KNOWN, dp); _scrub_unlisted_keys(tss, ("views",), dp)

def depersonalize_speed_first_pass(sfp: Any, dp: Any, scrub_dyn_ws: Any) -> Any:
    """Scrub project/session IDs, titles, workspaces, and text in speed_first_pass while preserving metrics/horizons."""
    if not isinstance(sfp, dict): return sfp
    out, pid_slugs, proj_label_map, sess_label_map = copy.deepcopy(sfp), {}, {}, {}
    for row in (r for r in (out.get("by_project") or ()) if isinstance(r, dict)): _scrub_sfp_project_row(row, dp, scrub_dyn_ws, pid_slugs, label_map=proj_label_map)
    for row in (r for r in (out.get("by_session") or ()) if isinstance(r, dict)): _scrub_sfp_session_row(row, dp, scrub_dyn_ws, pid_slugs, label_map=sess_label_map)
    _scrub_sfp_scatter_tables(out.get("scatter_tables"), dp, scrub_dyn_ws)
    if isinstance(em := out.get("effort_medians"), dict):
        for row in (r for r in (em.get("projects") or ()) if isinstance(r, dict)): _scrub_sfp_project_row(row, dp, scrub_dyn_ws, pid_slugs, has_effort_suffix=True); scrub_zone_row_meta(row)
        for row in (r for r in (em.get("sessions") or ()) if isinstance(r, dict)): _scrub_sfp_session_row(row, dp, scrub_dyn_ws, pid_slugs, has_effort_suffix=True); scrub_zone_row_meta(row)
        for sk in ("subagents", "models"):
            for row in (r for r in (em.get(sk) or ()) if isinstance(r, dict)): _scrub_sfp_scatter_row(row, dp, scrub_dyn_ws, pid_slugs); scrub_zone_row_meta(row)
        _scrub_unlisted_keys(em, _SFP_EM_KNOWN, dp)
    for row in (r for r in (out.get("project_runs") or ()) if isinstance(r, dict)): _scrub_sfp_project_row(row, dp, scrub_dyn_ws, pid_slugs)
    for row in (r for r in (out.get("session_runs") or ()) if isinstance(r, dict)): _scrub_sfp_session_row(row, dp, scrub_dyn_ws, pid_slugs)
    for lk in ("by_role", "by_model", "runs", "model_runs"):
        for row in (r for r in (out.get(lk) or ()) if isinstance(r, dict)): _scrub_sfp_scatter_row(row, dp, scrub_dyn_ws, pid_slugs)
    _scrub_task_size_summary(out.get("task_size_summary"), dp, scrub_dyn_ws, pid_slugs, proj_label_map, sess_label_map)
    _scrub_unlisted_keys(out, _SFP_TOP_KNOWN, dp)
    return out

def _merge_dw_value(dst: Any, src: Any) -> Any:
    if isinstance(dst, (int, float)) and not isinstance(dst, bool) and isinstance(src, (int, float)) and not isinstance(src, bool):
        return dst + src
    if isinstance(dst, list) and isinstance(src, list) and len(dst) == len(src):
        if all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in dst + src): return [a + b for a, b in zip(dst, src)]
    if isinstance(dst, dict) and isinstance(src, dict):
        merged = dict(dst)
        for k, sv in src.items(): merged[k] = _merge_dw_value(merged[k], sv) if k in merged else sv
        return merged
    return dst

def _remap_dw_section(sec: Any, dp: Any) -> None:
    if not isinstance(sec, dict): return
    if isinstance(sec.get("keys"), list):
        seen: set[str] = set()
        sec["keys"] = [nk for k in sec["keys"] if (nk := str(dp.uuid_alias(str(k)))) not in seen and not seen.add(nk)]
    for map_k in ("by_key", "layers", "cost_layers", "token_layers"):
        if not isinstance(raw_m := sec.get(map_k), dict): continue
        remapped: dict[str, Any] = {}
        for k, v in raw_m.items():
            nk, sv = str(dp.uuid_alias(str(k))), _scrub_plain(v, dp)
            remapped[nk] = _merge_dw_value(remapped[nk], sv) if nk in remapped else sv
        sec[map_k] = remapped
    _scrub_unlisted_keys(sec, _DW_SEC_KNOWN, dp)

def depersonalize_difficulty_workload(dw: Any, dp: Any) -> Any:
    """Preserve real tiers, dates, models, subagents while remapping projects, project_last_ts, and sessions."""
    if not isinstance(dw, dict): return dw
    out = copy.deepcopy(dw)
    _remap_dw_section(out.get("projects"), dp)
    _remap_dw_section(out.get("sessions"), dp)
    if isinstance(out.get("project_last_ts"), dict):
        pts: dict[str, float] = {}
        for k, v in out["project_last_ts"].items():
            nk = str(dp.uuid_alias(str(k)))
            try: fv = float(v or 0.0) if not isinstance(v, bool) else 0.0
            except (TypeError, ValueError): fv = 0.0
            pts[nk] = max(pts.get(nk, 0.0), fv)
        out["project_last_ts"] = pts
    _scrub_unlisted_keys(out, ("projects", "sessions", "project_last_ts"), dp)
    return out

def _scrub_plain(val: Any, dp: Any) -> Any:
    if isinstance(val, str): return dp.scrub_text(val)
    if isinstance(val, list): return [_scrub_plain(x, dp) for x in val]
    return {(dp.scrub_text(k) if isinstance(k, str) else k): _scrub_plain(v, dp) for k, v in val.items()} if isinstance(val, dict) else val

def depersonalize_daily_cost_by_pool(dcp: Any, dp: Any) -> Any:
    """Deep-copy daily_cost_by_pool and scrub any stray text while preserving real pool cost numbers."""
    return _scrub_plain(copy.deepcopy(dcp), dp) if isinstance(dcp, dict) else dcp

def collect_real_cids(brain_dir: Any, data_dir: Any, db_file: Any) -> set[str]:
    """Collect real session UUIDs from brain, conversations, and SQLite for fail-closed export leak checks."""
    out: set[str] = set()
    for base, suf in ((brain_dir, ""), (Path(data_dir) / "conversations" if data_dir else None, ".pb")):
        if not base: continue
        with contextlib.suppress(OSError):
            if (p := Path(base)).is_dir():
                out.update(e.stem.lower() if suf else e.name.lower() for e in p.iterdir()
                           if (not suf or e.suffix == suf) and _UUID_EXACT_RE.fullmatch(e.stem if suf else e.name))
    if db_file and (dbp := Path(db_file)).is_file() and not dbp.is_symlink():
        with contextlib.closing(sqlite3.connect(f"file:{dbp}?mode=ro", uri=True)) as con:
            out.update(str(cid).strip().lower() for (cid,) in con.execute("SELECT conversation_id FROM conversation_summaries")
                       if cid and _UUID_EXACT_RE.fullmatch(str(cid).strip()))
    return out

def assert_no_export_leaks(
    snap_text: str, dp: Any, real_cids: Iterable[str], banned_hashes: Iterable[str],
) -> None:
    """Fail-closed check raising ValueError on any leaked hash, real UUID, secret, internal host, IP, or path."""
    findings, banned_h = [], set(banned_hashes or ())
    for ln in snap_text.splitlines():
        for tok in set(re.findall(r"[A-Za-z0-9][A-Za-z0-9&._:/-]{2,}", ln)):
            for part in [tok] + [p for p in re.split(r"[-_./:]", tok) if len(p) >= 3]:
                if (hx := _h12(part)) in banned_h: findings.append(f"banned_hash:{hx}")
        for tag in set(re.findall(r"\[([A-Za-z0-9]{2,5})-", ln)):
            if (hx := _h12(tag)) in banned_h: findings.append(f"banned_tag_hash:{hx}")
    cids_low = {str(c).lower() for c in (real_cids or ()) if c}
    real_pids = {str(k).lower() for k in getattr(dp, "_pid_to_alias", {}) if _UUID_EXACT_RE.fullmatch(str(k).strip())}
    if leaked := (set(u.lower() for u in _UUID_SCAN_RE.findall(snap_text)) & (cids_low | real_pids)):
        findings.append(f"real_session_uuid:{next(iter(leaked))[:8]}")
    cid_shorts = {c[:8] for c in cids_low if len(c) >= 8}
    if leaked_s := ({s.lower() for s in re.findall(r'"short_id"\s*:\s*"([0-9a-f]{8})"', snap_text, re.I)} & cid_shorts):
        findings.append(f"real_short_id:{next(iter(leaked_s))}")
    low_snap = snap_text.lower()
    for sec in getattr(dp, "_secret_vals", ()):
        if len(s_str := str(sec)) >= 6:
            cands = dict.fromkeys((s_str, json.dumps(s_str)[1:-1]))
            if any((c.lower() in low_snap if len(s_str) >= 8 else c in snap_text) for c in cands):
                findings.append("secret_value_leak"); break
    dyn_ws = getattr(dp, "_dynamic_ws", {}) or {}
    base_excl = ({str(s).lower() for s in getattr(dp, "_TARGET_SLUGS", ())} | {str(s).lower() for s in getattr(dp, "_PUBLIC_REPOS", ())}
                 | {str(s).lower() for s in getattr(dp, "_SLUG_DISPLAY", {})} | {str(v).lower() for v in dyn_ws.values()} | {"other_projects"})
    excl_ws = base_excl | {s.replace("-", "_") for s in base_excl}
    for raw_ws in dyn_ws:
        for cand in dict.fromkeys((rw := str(raw_ws).strip().lower(), rw.replace("-", "_"))):
            if len(cand) >= 4 and cand not in excl_ws and re.search(rf"(?<![A-Za-z0-9]){re.escape(cand)}(?![A-Za-z0-9])", low_snap):
                findings.append("dynamic_ws_leak"); break
    if len(hu := str(getattr(dp, "_home_user", "") or "").strip()) >= 4 and hu.lower() not in _GENERIC_HOME_CHECK:
        h_scan = snap_text
        for pat in (f"github.com/{hu}/agy-nexus-mcp", f"github.com/{hu}/quiet-ui-skills", f"io.github.{hu}/agy-nexus-mcp",
                    f"{hu}.github.io/agy-nexus-mcp", f"github.com/sponsors/{hu}", f"raw.githubusercontent.com/{hu}/.github", f"{hu} Supporters Hall of Fame"):
            h_scan = re.sub(re.escape(pat), "ORG_PUBLIC_REF", h_scan, flags=re.I)
        if re.search(rf"\b{re.escape(hu)}\b", h_scan, flags=re.I): findings.append("home_user_leak")
    if _BAD_HOST_LEAK_RE.search(snap_text): findings.append("internal_host_leak")
    if bad_ips := [ip for ip in _RFC1918_RE.findall(snap_text) if ip != "10.0.0.10"]: findings.append(f"rfc1918_ip_leak:{len(bad_ips)}")
    if bad_homes := [m.group(2) for m in _BARE_HOME_RE.finditer(snap_text) if m.group(2) not in _GENERIC_HOME_USERS]:
        findings.append(f"home_path_leak:{len(bad_homes)}")
    if "sandbox-app-" in low_snap: findings.append("sandbox_app_leak")
    if "home telemetry" in low_snap: findings.append("home_telemetry_leak")
    if findings: raise ValueError("Export privacy check failed: " + ", ".join(dict.fromkeys(findings)))
