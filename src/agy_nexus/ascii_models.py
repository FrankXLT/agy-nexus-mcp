#!/usr/bin/env python3
"""
agy_nexus.ascii_models — Deadbolt-Safe 76-Col Live Model, Subagent, Subscription & Drift Matrix.
"""

from __future__ import annotations

from datetime import datetime
import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any
import urllib.request

from agy_nexus.config import AGY_BG_DIR, AGY_CONFIG_DIR, AGY_DATA_DIR
from agy_nexus.cost_ledger import read_model_drift_status
from agy_nexus.inventory import parse_markdown_frontmatter
from agy_nexus.model_pricing import (
    classify_model_key,
    get_model_specs_map,
    load_model_catalog,
    resolve_rate_epoch,
)
from agy_nexus.telemetry_scanner import get_live_quota_and_pool_status

_HOME_USER_RE = re.compile(r"/home/(?!dev(?:/|$))[A-Za-z0-9_.-]+")


def _box_full(inner_72: str) -> str:
    return f"║ {inner_72[:72].ljust(72)} ║"


def _box_split(left_35: str, right_35: str) -> str:
    return f"║ {left_35[:35].ljust(35)}│ {right_35[:35].ljust(35)} ║"


def _fmt_ctx(tokens: int) -> str:
    if tokens >= 1_000_000:
        return f"{tokens / 1_000_000:.0f}M" if tokens % 1_000_000 < 100_000 else f"{tokens / 1_000_000:.1f}M"
    if tokens >= 1_000:
        return f"{tokens // 1_000}k"
    return str(tokens)


def _fetch_ls_live_configs(bg_dir: Path | None = None) -> list[dict[str, Any]]:
    """Best-effort query to local Language Server or fresh host snapshot without blocking (> 1.5s)."""
    from agy_nexus.ls_quota_probe import probe_or_read_quota_snapshot

    try:
        snap = probe_or_read_quota_snapshot(bg_dir or AGY_BG_DIR, allow_subprocess=True, write_if_live=False)
        if snap.get("is_fresh"):
            return list(snap.get("client_model_configs") or [])
    except Exception:
        pass
    return []


def _ls_remaining_by_model_key(ls_configs: list[dict[str, Any]]) -> dict[str, int]:
    rem_map: dict[str, int] = {}
    for cfg in ls_configs:
        if not isinstance(cfg, dict):
            continue
        raw_id = str((cfg.get("modelOrAlias") or {}).get("model") or cfg.get("label") or "")
        mk = classify_model_key(raw_id, str(cfg.get("label") or ""))
        qinfo = cfg.get("quotaInfo") or {}
        if not isinstance(qinfo, dict):
            continue
        rf = qinfo.get("remainingFraction")
        if rf is not None and not isinstance(rf, bool):
            try:
                pct = max(0, min(100, int(round(float(rf) * 100.0))))
                rem_map[mk] = min(rem_map[mk], pct) if mk in rem_map else pct
            except (TypeError, ValueError):
                pass
    return rem_map


from agy_nexus.hygiene import resolve_package_resource_dir
from agy_nexus.role_aliases import (
    CANONICAL_11_ROLES,
    CANONICAL_ROLE_SPECS,
    get_role_aliases,
    resolve_canonical_role,
)

_CANONICAL_ORDER = {role: idx for idx, role in enumerate(CANONICAL_11_ROLES)}
_SYNC_SEVERITY = {"SYNCED": 0, "ALIAS": 1, "MISSING": 2, "PENDING": 3}


def _extract_perms_from_tools(tools: Any) -> str:
    if isinstance(tools, str):
        tools = [t.strip() for t in tools.split(",") if t.strip()]
    t_set = {str(t).strip() for t in (tools or [])}
    has_w = bool(t_set & {"replace_file_content", "write_to_file", "multi_replace_file_content"})
    has_ex = "run_command" in t_set
    return "RW+Ex" if (has_w and has_ex) else ("RW" if has_w else ("RO+Ex" if has_ex else "RO"))


def _resolve_agent_sync_state(
    src_name: str,
    canonical_role: str,
    raw_text: str,
    user_agents: Path,
) -> str:
    """Compare bundled agent markdown against canonical or legacy-alias files in user_agents."""
    canonical_dst = user_agents / f"{canonical_role}.md"
    src_dst = user_agents / src_name
    sh1 = hashlib.sha256(raw_text.encode("utf-8")).hexdigest()
    if canonical_dst.is_file():
        sh2 = hashlib.sha256(canonical_dst.read_bytes()).hexdigest()
        return "SYNCED" if sh1 == sh2 else "PENDING"
    if src_dst != canonical_dst and src_dst.is_file():
        sh2 = hashlib.sha256(src_dst.read_bytes()).hexdigest()
        return "SYNCED" if sh1 == sh2 else "PENDING"
    for alias in get_role_aliases(canonical_role):
        if (user_agents / f"{alias}.md").is_file():
            return "ALIAS"
    return "MISSING"


def _check_agent_roster_and_sync(agy_config_dir: Path) -> list[dict[str, str]]:
    """Build tracked 11-role subagent summary with legacy alias resolution and zero path disclosure."""
    repo_agents = resolve_package_resource_dir("agents", __file__)
    user_agents = agy_config_dir / "agents"
    if not repo_agents.is_dir():
        return []
    by_role: dict[str, dict[str, str]] = {}
    canonical_seen: set[str] = set()
    for src in sorted(repo_agents.glob("*.md")):
        if src.name.lower() == "readme.md":
            continue
        raw = src.read_text(encoding="utf-8", errors="replace")
        fm, _ = parse_markdown_frontmatter(raw)
        raw_role = str(fm.get("name") or src.stem)
        canonical_role = resolve_canonical_role(raw_role) or src.stem
        is_canonical_src = src.stem == canonical_role
        spec = CANONICAL_ROLE_SPECS.get(canonical_role)
        sync_state = _resolve_agent_sync_state(src.name, canonical_role, raw, user_agents)
        perms = _extract_perms_from_tools(fm.get("tools"))
        row = {
            "role": canonical_role,
            "model": str(fm.get("model") or "inherit"),
            "target": str((fm.get("targetModel") if is_canonical_src or not spec else spec.get("targetModel")) or "-"),
            "effort": str((fm.get("difficultyLevel") if is_canonical_src or not spec else spec.get("effort")) or "Medium"),
            "perms": perms if (is_canonical_src or not spec) else str(spec.get("tool_class") or perms),
            "cap": "<=120",
            "sync": sync_state,
        }
        if canonical_role not in by_role or is_canonical_src:
            if canonical_role in by_role and canonical_role not in canonical_seen:
                prev_sync = by_role[canonical_role]["sync"]
                if _SYNC_SEVERITY.get(prev_sync, 0) > _SYNC_SEVERITY.get(sync_state, 0):
                    row["sync"] = prev_sync
            by_role[canonical_role] = row
            if is_canonical_src:
                canonical_seen.add(canonical_role)
        elif canonical_role not in canonical_seen:
            prev = by_role[canonical_role]
            if _SYNC_SEVERITY.get(sync_state, 0) > _SYNC_SEVERITY.get(prev["sync"], 0):
                prev["sync"] = sync_state
    return sorted(
        by_role.values(),
        key=lambda r: (_CANONICAL_ORDER.get(r["role"], len(_CANONICAL_ORDER)), r["role"]),
    )


def _sanitize_alert_text(text: Any) -> str:
    return _HOME_USER_RE.sub("/home/dev", str(text or "")).strip()


def _resolve_calibrator_alerts(
    calibrator_alerts: list[dict[str, Any]] | None,
    *,
    quota: dict[str, Any],
    live_cfgs: list[dict[str, Any]],
    agy_config_dir: Path | None,
    effective_config_dir: Path,
) -> list[dict[str, Any]]:
    """Resolve explicit calibrator alerts or evaluate them lazily when inputs are valid."""
    if calibrator_alerts is not None:
        return [a for a in calibrator_alerts if isinstance(a, dict)]
    has_valid_cfg = (
        Path(agy_config_dir).expanduser().is_dir()
        if agy_config_dir is not None
        else effective_config_dir.is_dir()
    )
    if not (live_cfgs or quota) or not (live_cfgs or has_valid_cfg):
        return []
    try:
        from agy_nexus.usage_calibrator import evaluate_calibrator_alerts

        return evaluate_calibrator_alerts(
            quota_and_pools=quota,
            config_dir=effective_config_dir,
            ls_configs=live_cfgs,
        )
    except Exception:
        return []


def _format_calibrator_alert_rows(alerts: list[dict[str, Any]]) -> list[str]:
    """Format calibrator alerts into exact 76-col boxed ALERT [SEV] rows without leaking paths."""
    rows: list[str] = []
    for al in alerts:
        code = _sanitize_alert_text(al.get("code") or "ALERT")
        sev = _sanitize_alert_text(al.get("severity") or "WARN").upper()[:4]
        msg = _sanitize_alert_text(al.get("summary") or al.get("title") or code)
        body = f"{code}: {msg}" if code and not msg.startswith(code) else msg
        inner = f"ALERT [{sev}] {body}"
        if len(inner) > 72:
            inner = inner[:69].rstrip() + "..."
        rows.append(_box_full(inner))
    return rows


def render_ascii_models_status(
    *,
    data_dir: Path | None = None,
    agy_config_dir: Path | None = None,
    bg_dir: Path | None = None,
    ls_configs: list[dict[str, Any]] | None = None,
    calibrator_alerts: list[dict[str, Any]] | None = None,
) -> str:
    """Render deadbolt-safe <=76-col monospace 9-model, subagent, pricing, subscription & drift status."""
    d_dir = data_dir or AGY_DATA_DIR
    c_dir = agy_config_dir or AGY_CONFIG_DIR
    b_dir = bg_dir or AGY_BG_DIR
    cat = load_model_catalog()
    specs = get_model_specs_map()
    quota = get_live_quota_and_pool_status(d_dir, c_dir, bg_dir=b_dir)
    main_info = quota.get("active_mainchat_model") or {}
    main_mk = str(main_info.get("model_key") or "carbon")
    main_lbl = str((specs.get(main_mk) or {}).get("short_label") or main_mk)
    prof = str(quota.get("active_tier_profile") or "ultra-20x")
    pools = quota.get("pools") or {}
    g_p, c_p = pools.get("google") or {}, pools.get("claude") or {}

    live_cfgs = ls_configs if ls_configs is not None else _fetch_ls_live_configs(bg_dir=b_dir)
    ls_rem = _ls_remaining_by_model_key(live_cfgs)
    drift = read_model_drift_status(b_dir)
    roster = _check_agent_roster_and_sync(c_dir)
    alerts = _resolve_calibrator_alerts(
        calibrator_alerts,
        quota=quota,
        live_cfgs=live_cfgs,
        agy_config_dir=agy_config_dir,
        effective_config_dir=c_dir,
    )

    lines = [
        "╔══════════════════════════════════════════════════════════════════════════╗",
        _box_full("AGY-NEXUS LIVE MODELS, SUBAGENTS & PRICING MATRIX  (76-COL SAFE REPORT)"),
        "╠════════════════════════════════════╦═════════════════════════════════════╣",
        _box_split(f"Profile: {prof} | Main: {main_lbl}", f"Pools: G {g_p.get('status', 'OK')[:7]} | C {c_p.get('status', 'OK')[:7]}"),
        _box_split(f"Google 429s: {int(g_p.get('total_429_count', 0))} | LS Live: {'YES' if ls_rem else 'NO'}", f"Drift Cron: {str(drift.get('status') or 'NOT_RUN')[:14]}"),
        "╠════════════════════════════════════╩═════════════════════════════════════╣",
        _box_full("MODEL       TIER / IDS     CTX/OUT  CUR $/1M     NEXT $/1M    POOL LS%"),
    ]
    today_iso = datetime.now().strftime("%Y-%m-%d")
    for m in cat.get("models") or []:
        mk = str(m.get("key") or "")
        ml = str(m.get("short_11") or mk)[:11].ljust(11)
        ph_list = [str(p).replace("MODEL_PLACEHOLDER_", "").replace("MODEL_OPENAI_", "") for p in (m.get("placeholders") or [])]
        ids_col = "/".join(ph_list[:3])[:14].ljust(14)
        ctx_out = f"{_fmt_ctx(int(m.get('context_window', 0)))}/{_fmt_ctx(int(m.get('max_output_tokens', 0)))}".ljust(8)
        cur_ep = resolve_rate_epoch(mk, today_iso, bg_dir=b_dir)
        nxt_ep = resolve_rate_epoch(mk, today_iso, forecast=True, bg_dir=b_dir)
        cur_s = f"${cur_ep.get('input_micros', 0) / 1_000_000:.2f}/${cur_ep.get('output_micros', 0) / 1_000_000:.2f}"
        if (
            int(nxt_ep.get("input_micros") or 0) != int(cur_ep.get("input_micros") or 0)
            or int(nxt_ep.get("output_micros") or 0) != int(cur_ep.get("output_micros") or 0)
        ) and nxt_ep.get("effective_from"):
            ef = str(nxt_ep.get("effective_from") or "")[2:7]
            nxt_s = f"{ef}:${nxt_ep.get('input_micros', 0) / 1_000_000:.0f}/${nxt_ep.get('output_micros', 0) / 1_000_000:.0f}"
        else:
            nxt_s = "Stable"
        p_tag = "G20x" if str(m.get("pool_key") or "") == "google" else ("GPT0" if "gpt" in mk else "Prtn")
        rem_s = f"{ls_rem[mk]:>3}%" if mk in ls_rem else " -- "
        lines.append(_box_full(f"{ml} {ids_col} {ctx_out} {cur_s:<12} {nxt_s:<12} {p_tag:<4}{rem_s}"))

    lines.extend([
        _box_full("Tiers: Low/Med/High (Gemini+Claude) | Cache Read: $0.075-$0.20 / 1M tok"),
        "╠══════════════════════════════════════════════════════════════════════════╣",
        _box_full(f"SUBAGENT ROSTER ({len(roster)})   MODEL   TARGET MODEL      EFFORT PERMS CAP   SYNC"),
    ])
    for r in roster:
        lines.append(_box_full(
            f"{r['role'][:19]:<19} {r['model'][:7]:<7} {r['target'][:17]:<17} {r['effort'][:6]:<6} {r['perms'][:5]:<5} {r['cap'][:5]:<5} {r['sync'][:4]:<4}"
        ))

    cat_rev = int(cat.get("effective_catalog_revision") or cat.get("catalog_revision") or 1)
    ovr_s = "OVR" if cat.get("override_active") else "REPO"
    synced_cnt = sum(1 for r in roster if r["sync"] == "SYNCED")
    alias_cnt = sum(1 for r in roster if r["sync"] == "ALIAS")
    parity_s = f"{synced_cnt}/{len(roster)} SYNCED" + (f" ({alias_cnt} ALIAS)" if alias_cnt else "")
    lines.extend([
        _box_full(f"Agent Parity: {parity_s} | PriceBook r{cat_rev} ({ovr_s})"),
        "╠══════════════════════════════════════════════════════════════════════════╣",
        _box_full(_format_subscription_tiers_line(cat.get("subscription_tiers") or [])),
        _box_full(
            f"DRIFT 01:45: {str(drift.get('status') or 'NOT_RUN'):<12} Checked: {str(drift.get('checked_at') or 'never')[:16]:<16} Findings: {int(drift.get('drift_count') or 0)}"
        ),
        _box_full(f"Drift Note : {str(drift.get('summary') or 'Drift check not yet run')[:59]}"),
        *_format_calibrator_alert_rows(alerts),
        "╚══════════════════════════════════════════════════════════════════════════╝",
    ])
    return "\n".join(line[:76] for line in lines)


def _short_tier_label(tier: dict[str, Any]) -> str:
    tid = str(tier.get("id") or "").lower()
    lbl = str(tier.get("label") or tid)
    if "20x" in tid or "20x" in lbl.lower():
        return "20x"
    if "5x" in tid or "5x" in lbl.lower():
        return "5x"
    if lbl.lower().startswith("google ai "):
        return lbl[10:].strip()
    return lbl.split()[-1] if lbl else tid


def _format_subscription_tiers_line(tiers: list[dict[str, Any]]) -> str:
    """Format subscription tiers dynamically within the 72-char inner box limit."""
    parts = [f"{_short_tier_label(t)} ${int(t.get('monthly_usd_micros') or 0) / 1_000_000.0:.2f}" for t in tiers]
    joined = " | ".join(parts)
    full = f"SUBSCRIPTION TIERS: {joined}"
    if len(full) <= 72:
        return full
    compact = f"TIERS: {joined}"
    return compact[:72]
