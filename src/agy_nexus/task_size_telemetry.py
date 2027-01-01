#!/usr/bin/env python3
"""agy_nexus.task_size_telemetry — Single-pass task-size distribution & cohort rollup."""
from __future__ import annotations

from collections import Counter
from pathlib import Path
from typing import Any

from agy_nexus.speed_helpers import _quantile
from agy_nexus.task_size_stats import (
    _EFFORT_ORDER,
    _StatsAcc,
    _clean_pct as _clean_pct,
    _is_measured_run as _is_measured_run,
    _normalize_run,
)

_MAX_ENTITY_ROWS = 80
_MAX_BUCKET_HANDLERS = 8
_MAX_BUCKET_BY_KEY = 12

BUCKET_DEFS: tuple[dict[str, Any], ...] = (
    {"id": "1-5", "label": "1\u20135", "tag": "Tiny", "min": 1, "max": 5},
    {"id": "6-15", "label": "6\u201315", "tag": "Short", "min": 6, "max": 15},
    {"id": "16-35", "label": "16\u201335", "tag": "Normal", "min": 16, "max": 35},
    {"id": "36-75", "label": "36\u201375", "tag": "Large", "min": 36, "max": 75},
    {"id": "76-150", "label": "76\u2013150", "tag": "Deep", "min": 76, "max": 150},
    {"id": "150+", "label": "150+", "tag": "Huge", "min": 151, "max": None},
)


def _bucket_index(steps: int) -> int:
    """Map positive step count into 0..5 bucket index, or -1 if steps <= 0."""
    if steps <= 0: return -1
    if steps <= 5: return 0
    if steps <= 15: return 1
    if steps <= 35: return 2
    if steps <= 75: return 3
    return 4 if steps <= 150 else 5


def _build_lookup_labels(raw_rows: Any, id_keys: tuple[str, ...]) -> dict[str, str]:
    """Build {entity_id: label} map from payload by_project / by_session lists."""
    out: dict[str, str] = {}
    if not isinstance(raw_rows, list):
        return out
    for r in raw_rows:
        if isinstance(r, dict) and (lbl := str(r.get("label") or "").strip()):
            for k in id_keys:
                if eid := str(r.get(k) or "").strip():
                    out.setdefault(eid, lbl)
    return out


def _finalize_bucket(
    b_def: dict[str, Any], b_acc: dict[str, Any], labels: dict[str, str], pinned_keys: tuple[str, ...] | list[str] = (),
) -> dict[str, Any]:
    """Finalize one task-size bucket with top handlers, remainder totals, and by_key map."""
    b_runs, b_ed, b_cl, b_rt = b_acc["runs"], b_acc["ed"], b_acc["cl"], b_acc["rt"]
    ordered = sorted(b_acc["by_h"].items(), key=lambda kv: (-kv[1][0], kv[0]))
    top_h, rest_h = ordered[:_MAX_BUCKET_HANDLERS], ordered[_MAX_BUCKET_HANDLERS:]
    handlers = [
        {
            "key": hk, "label": labels.get(hk, hk), "runs": cnts[0],
            "share_pct": round((cnts[0] / b_runs) * 100.0, 1) if b_runs > 0 else 0.0,
            "editable_runs": cnts[1], "clean_runs": cnts[2], "retry_runs": cnts[3],
            "clean_pct": _clean_pct(cnts[2], cnts[1]),
        }
        for hk, cnts in top_h
    ]
    kept = {hk: list(cnts) for hk, cnts in ordered[:_MAX_BUCKET_BY_KEY]}
    for pk in pinned_keys:
        if pk in b_acc["by_h"] and pk not in kept:
            kept[pk] = list(b_acc["by_h"][pk])
    return {
        "id": b_def["id"], "label": b_def["label"], "tag": b_def["tag"],
        "runs": b_runs, "editable_runs": b_ed, "clean_runs": b_cl, "retry_runs": b_rt,
        "clean_pct": _clean_pct(b_cl, b_ed),
        "median_dur_s": _quantile(b_acc["dur_s"], 0.5, 1),
        "median_sps": _quantile(b_acc["sps"], 0.5, 3),
        "handlers": handlers,
        "other_runs": sum(c[0] for _, c in rest_h),
        "other_editable_runs": sum(c[1] for _, c in rest_h),
        "other_clean_runs": sum(c[2] for _, c in rest_h),
        "other_retry_runs": sum(c[3] for _, c in rest_h),
        "by_key": kept,
    }


def _extract_entity_identity(
    x: dict[str, Any], mode: str, model_labels: dict[str, str], ext_labels: dict[str, str],
) -> tuple[str, str, str]:
    """Return (entity_key, peer_key, display_label) for a run in the given view mode."""
    if mode == "subagents":
        key = str(x.get("r") or "").strip()
        return key, str(x.get("m") or "").strip(), (" ".join(w.capitalize() for w in key.split("-")) if key else "")
    if mode == "models":
        key = str(x.get("m") or "").strip()
        return key, str(x.get("r") or "").strip(), model_labels.get(key) or str(x.get("ml") or key)
    if mode == "projects":
        key = str(x.get("_pid") or x.get("p") or "").strip()
        return key, str(x.get("r") or "").strip(), ext_labels.get(key) or str(x.get("_pname") or x.get("pl") or key)
    key = str(x.get("_cid") or x.get("cid") or x.get("c") or "").strip()
    return key, str(x.get("r") or "").strip(), ext_labels.get(key) or str(x.get("_stitle") or x.get("sl") or key[:8])


def _finalize_view_rows(
    selected_keys: list[str], *, mode: str, model_labels: dict[str, str], labels: dict[str, str],
    ent_stats: dict[str, _StatsAcc], ent_efforts: dict[str, dict[str, _StatsAcc]],
    ent_eff_cnt: dict[str, Counter[str]], ent_peer_cnt: dict[str, Counter[str]],
    role_caps: dict[str, tuple[int | None, str]] | None = None,
) -> tuple[list[dict[str, Any]], bool]:
    """Build sorted row dicts and effort_rows_present flag for a view."""
    rows: list[dict[str, Any]] = []
    effort_rows_present = False
    for key in selected_keys:
        ec = ent_eff_cnt[key]
        dom_eff = sorted(ec.items(), key=lambda kv: (-kv[1], kv[0]))[0][0] if ec else ""
        peers = [pk for pk, _ in sorted(ent_peer_cnt[key].items(), key=lambda kv: (-kv[1], kv[0]))]
        disp_peers = [model_labels.get(pk, pk) for pk in peers[:3]] if mode == "subagents" else peers[:3]
        active_peers = ", ".join(disp_peers) + (f" +{len(peers) - 3}" if len(peers) > 3 else "")
        eff_map = {ek: ent_efforts[key][ek].to_dict() for ek in _EFFORT_ORDER if ek in ent_efforts[key]}
        if eff_map:
            effort_rows_present = True
        target_limit = (role_caps.get(key) or (None, ""))[0] if (mode == "subagents" and role_caps) else None
        rows.append({
            "key": key, "label": labels[key], "effort": dom_eff, **ent_stats[key].to_dict(),
            "active_peers": active_peers, "peer_keys": peers[:6],
            "target_limit": target_limit,
            "efforts": eff_map,
        })
    rows.sort(key=lambda r: (r["steps_q"] is None, r["steps_q"][2] if r["steps_q"] is not None else 0.0, -r["runs"], r["key"]))
    return rows, effort_rows_present


def _build_view(
    runs: list[dict[str, Any]], *, mode: str, model_labels: dict[str, str],
    ext_labels: dict[str, str], row_cap: int | None = None,
    role_caps: dict[str, tuple[int | None, str]] | None = None,
) -> dict[str, Any]:
    """Aggregate one complete view (subagents | models | projects | sessions) in a single pass."""
    total_runs = editable_runs = timed_runs = excluded_zero_step = 0
    labels: dict[str, str] = {}
    ent_stats: dict[str, _StatsAcc] = {}
    ent_efforts: dict[str, dict[str, _StatsAcc]] = {}
    ent_eff_cnt: dict[str, Counter[str]] = {}
    ent_peer_cnt: dict[str, Counter[str]] = {}
    b_accs: list[dict[str, Any]] = [{"runs": 0, "ed": 0, "cl": 0, "rt": 0, "dur_s": [], "sps": [], "by_h": {}} for _ in BUCKET_DEFS]

    for x in runs:
        if not isinstance(x, dict):
            continue
        key, peer, raw_lbl = _extract_entity_identity(x, mode, model_labels, ext_labels)
        if not key:
            continue
        steps, active_s, sps, eff, measured, is_retry, in_7d, in_5h = _normalize_run(x)
        total_runs += 1
        editable_runs += int(measured)
        timed_runs += int(active_s > 0.0)
        labels.setdefault(key, raw_lbl or key)
        if (acc := ent_stats.get(key)) is None:
            acc = ent_stats[key] = _StatsAcc()
            ent_efforts[key], ent_eff_cnt[key], ent_peer_cnt[key] = {}, Counter(), Counter()
        acc.add(steps, active_s, sps, measured, is_retry, in_7d, in_5h)
        if eff:
            ent_eff_cnt[key][eff] += 1
            ent_efforts[key].setdefault(eff, _StatsAcc()).add(steps, active_s, sps, measured, is_retry, in_7d, in_5h)
        if peer:
            ent_peer_cnt[key][peer] += 1
        if (b_idx := _bucket_index(steps)) < 0:
            excluded_zero_step += 1
            continue
        ba = b_accs[b_idx]
        ba["runs"] += 1
        if active_s > 0.0: ba["dur_s"].append(active_s)
        if sps is not None and sps > 0.0: ba["sps"].append(sps)
        hc = ba["by_h"].setdefault(key, [0, 0, 0, 0])
        hc[0] += 1
        if measured:
            ba["ed"] += 1; hc[1] += 1
            if is_retry: ba["rt"] += 1; hc[3] += 1
            else: ba["cl"] += 1; hc[2] += 1

    ordered_keys = [k for k, _ in sorted(ent_stats.items(), key=lambda kv: (-kv[1].runs, kv[0]))]
    selected_keys = ordered_keys[:row_cap] if (row_cap is not None and row_cap > 0) else ordered_keys
    rows, effort_rows_present = _finalize_view_rows(
        selected_keys, mode=mode, model_labels=model_labels, labels=labels,
        ent_stats=ent_stats, ent_efforts=ent_efforts, ent_eff_cnt=ent_eff_cnt, ent_peer_cnt=ent_peer_cnt,
        role_caps=role_caps,
    )
    top_handler_keys = ordered_keys[:3]
    return {
        "total_runs": total_runs, "editable_runs": editable_runs, "timed_runs": timed_runs,
        "excluded_zero_step": excluded_zero_step, "effort_rows_present": effort_rows_present,
        "top_handler_keys": top_handler_keys, "rows": rows,
        "buckets": [_finalize_bucket(b_def, b_acc, labels, top_handler_keys) for b_def, b_acc in zip(BUCKET_DEFS, b_accs)],
    }


def attach_task_size_summary(
    payload: dict[str, Any],
    sub_runs: list[dict[str, Any]],
    all_runs: list[dict[str, Any]],
    *,
    model_labels: dict[str, str] | None = None,
    db_convs: dict[str, Any] | None = None,
    agent_role_specs: dict[str, Any] | None = None,
    agy_config_dir: Path | None = None,
    is_single_project: bool = False,
) -> dict[str, Any]:
    """Attach task_size_summary across subagents, models, projects, and sessions onto payload."""
    from agy_nexus.task_size_zones import attach_optimization_zones, discover_agent_step_caps

    m_labels = dict(model_labels or {})
    role_caps = discover_agent_step_caps(agy_config_dir=agy_config_dir, allow_demo_fallback=True)
    by_proj = payload.get("by_project") if isinstance(payload.get("by_project"), list) else []
    by_sess = payload.get("by_session") if isinstance(payload.get("by_session"), list) else []
    proj_labels = _build_lookup_labels(by_proj, ("key", "project_id"))
    sess_labels = _build_lookup_labels(by_sess, ("key", "conversation_id"))
    proj_cap = min(_MAX_ENTITY_ROWS, len(by_proj)) if by_proj else _MAX_ENTITY_ROWS
    sess_cap = min(_MAX_ENTITY_ROWS, len(by_sess)) if by_sess else _MAX_ENTITY_ROWS
    summary: dict[str, Any] = {
        "schema_version": 1,
        "bucket_defs": [dict(b) for b in BUCKET_DEFS],
        "views": {
            "subagents": _build_view(sub_runs or [], mode="subagents", model_labels=m_labels, ext_labels={}, role_caps=role_caps),
            "models": _build_view(all_runs or [], mode="models", model_labels=m_labels, ext_labels={}),
            "projects": _build_view(all_runs or [], mode="projects", model_labels=m_labels, ext_labels=proj_labels, row_cap=proj_cap),
            "sessions": _build_view(all_runs or [], mode="sessions", model_labels=m_labels, ext_labels=sess_labels, row_cap=sess_cap),
        },
    }
    payload["task_size_summary"] = attach_optimization_zones(
        summary,
        all_runs=all_runs,
        db_convs=db_convs,
        agent_role_specs=agent_role_specs,
        agy_config_dir=agy_config_dir,
        is_single_project=is_single_project,
    )
    return payload
