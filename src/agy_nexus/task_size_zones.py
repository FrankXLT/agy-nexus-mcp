#!/usr/bin/env python3
"""agy_nexus.task_size_zones — Zero-API self-calibrating optimization zones."""
from __future__ import annotations

from collections import Counter, defaultdict
import math
from pathlib import Path
import re
from typing import Any, NamedTuple

from agy_nexus.hygiene import resolve_package_resource_dir
from agy_nexus.inventory import parse_markdown_frontmatter
from agy_nexus.role_aliases import resolve_canonical_role
from agy_nexus.speed_helpers import _quantile, _sint
from agy_nexus.task_size_stats import _is_measured_run, _run_active_s, _run_sps

_CAP_KEYS = ("stepCap", "step_cap", "maxSteps", "max_steps", "stepLimit", "step_limit")
_CAP_MIN, _CAP_MAX, _MIN_SLICE, _MIN_SIDE = 5, 2000, 15, 5
_KNEE_CUTS = (5, 15, 35, 75, 150)
_OVERLAP_BUCKETS = ((1, 5), (6, 15), (16, 35), (36, 75), (76, 150), (151, 500))
_EFFORT_PAIRS = (("L", "M"), ("L", "H"), ("M", "H"))
_EFFORT_LABELS = {"L": "Low", "M": "Medium", "H": "High"}
_SEV_RANK = {"high": 0, "medium": 1, "info": 2}
_DIM_ATTRS = {"subagents": ("role", "model"), "models": ("model", "role"), "projects": ("pid", "role"), "sessions": ("cid", "role")}
_HARD_CAP_RE = re.compile(r"\bhard\s+[`*_]*(\d{2,4})[`*_]*\s*-?\s*step\s*(?:hard\s+)?(?:cap|ceiling)\b", re.I)
_LTE_CAP_RE = re.compile(r"<=\s*[`*_]*(\d{2,4})[`*_]*(?:\s*-?\s*step)?\s*(?:hard\s+)?(?:cap|ceiling|steps?)\b", re.I)
_STEP_CAP_RE = re.compile(r"[`*_]*(\d{2,4})[`*_]*\s*-?\s*step\s*(?:hard\s+)?(?:cap|ceiling)\b", re.I)


class _NormRun(NamedTuple):
    idx: int; role: str; model: str; effort: str; st: int; sps: float | None
    measured: bool; is_retry: bool; pid: str; cid: str


def _wilson_bounds(k: int, n: int, z: float = 1.645) -> tuple[float, float]:
    if n <= 0: return 0.0, 0.0
    zc, kc = abs(float(z)), max(0, min(int(k), int(n)))
    p, z2 = kc / n, zc * zc
    denom = 1.0 + z2 / n
    center = (p + z2 / (2.0 * n)) / denom
    margin = (zc * math.sqrt((p * (1.0 - p) + z2 / (4.0 * n)) / n)) / denom
    return max(0.0, min(1.0, center - margin)), max(0.0, min(1.0, center + margin))


def wilson_lower_bound(k: int, n: int, z: float = 1.645) -> float:
    """Return lower Wilson score interval bound clamped to [0.0, 1.0]."""
    return _wilson_bounds(k, n, z)[0]


def wilson_upper_bound(k: int, n: int, z: float = 1.645) -> float:
    """Return upper Wilson score interval bound clamped to [0.0, 1.0]."""
    return _wilson_bounds(k, n, z)[1]


def _parse_cap_int(raw: Any) -> int | None:
    if isinstance(raw, bool) or raw is None: return None
    try: val = int(str(raw).strip()) if isinstance(raw, str) else int(raw)
    except (TypeError, ValueError): return None
    return val if _CAP_MIN <= val <= _CAP_MAX else None


def _scan_prose_cap(text: str) -> int | None:
    for pat in (_HARD_CAP_RE, _LTE_CAP_RE, _STEP_CAP_RE):
        for m in pat.finditer(text):
            if (val := _parse_cap_int(m.group(1))) is not None: return val
    return None


def _extract_step_cap(fm: dict[str, Any], body: str) -> tuple[int | None, str]:
    for key in _CAP_KEYS:
        if key in fm and (val := _parse_cap_int(fm.get(key))) is not None: return val, "frontmatter"
    if (val := _scan_prose_cap(str(fm.get("description") or ""))) is not None: return val, "prose"
    raw_main = fm.get("mainAgent")
    is_main = raw_main if isinstance(raw_main, bool) else str(raw_main or "").strip().lower() in ("true", "1", "yes")
    if not is_main and (val := _scan_prose_cap(body)) is not None: return val, "prose"
    return None, "custom_none"


def _load_caps_from_dir(agents_dir: Path, *, force_source: str | None = None) -> dict[str, tuple[int | None, str]]:
    out: dict[str, tuple[int | None, str]] = {}
    for path in sorted(agents_dir.glob("*.md")):
        if path.name.lower() == "readme.md": continue
        try: text = path.read_text(encoding="utf-8", errors="replace")
        except OSError: continue
        fm, body = parse_markdown_frontmatter(text)
        if not (role_key := str(fm.get("name") or path.stem).strip().lower()): continue
        cap, src = _extract_step_cap(fm, body)
        out[role_key] = entry = (cap, force_source or src)
        if isinstance(aliases := fm.get("aliases"), list):
            for alias in aliases:
                if isinstance(alias, str) and (ak := alias.strip().lower()): out.setdefault(ak, entry)
    return out


def discover_agent_step_caps(
    agy_config_dir: Path | None = None, *, allow_demo_fallback: bool = True,
) -> dict[str, tuple[int | None, str]]:
    """Discover per-role step caps from agent markdown files with optional bundled demo fallback."""
    primary = (Path(agy_config_dir) / "agents") if agy_config_dir is not None else None
    if primary is not None and primary.is_dir(): return _load_caps_from_dir(primary)
    if allow_demo_fallback and (demo_dir := resolve_package_resource_dir("agents", __file__)).is_dir():
        return _load_caps_from_dir(demo_dir, force_source="bundled_demo")
    return {}


def _resolve_conv_role(entry: dict[str, Any], main_role: str) -> str:
    raw = str(entry.get("agent_name") or "").strip()
    if not entry.get("is_subagent"):
        return main_role if (not raw or raw.lower() == "subagent") else (resolve_canonical_role(raw) or raw.lower())
    return "" if not raw else (resolve_canonical_role(raw) or raw.lower())


def detect_dispatcher_roles(
    db_convs: dict[str, Any] | None, agent_role_specs: dict[str, Any] | None = None,
) -> tuple[set[str], dict[str, int]]:
    """Detect empirical dispatcher roles from parent-child spawns and main-agent specs."""
    convs = db_convs if isinstance(db_convs, dict) else {}
    specs = agent_role_specs if isinstance(agent_role_specs, dict) else {}
    spec_mains = sorted(str(k).strip().lower() for k, v in specs.items() if isinstance(v, dict) and v.get("is_main_agent") is True and str(k).strip())
    main_role = spec_mains[0] if spec_mains else "main-agent"
    children, total_convs, spawns, spawning_convs = Counter(), Counter(), Counter(), Counter()
    for entry in convs.values():
        if not isinstance(entry, dict): continue
        if pid := str(entry.get("parent_id") or "").strip(): children[pid] += 1
        if role := _resolve_conv_role(entry, main_role): total_convs[role] += 1
    for parent_cid, n_kids in children.items():
        if isinstance(parent := convs.get(parent_cid), dict) and (role := _resolve_conv_role(parent, main_role)):
            spawns[role] += n_kids; spawning_convs[role] += 1
    dispatchers = set(spec_mains)
    for role, n_kids in spawns.items():
        if n_kids >= 2 or (spawning_convs[role] >= 1 and total_convs[role] > 0 and spawning_convs[role] / total_convs[role] >= 0.10):
            dispatchers.add(role)
    return dispatchers, dict(sorted(spawns.items()))


def _normalize_zone_runs(all_runs: list[dict[str, Any]] | None) -> list[_NormRun]:
    out: list[_NormRun] = []
    for x in all_runs or ():
        if not isinstance(x, dict) or (st := max(0, _sint(x.get("st")))) <= 0: continue
        eff, measured = str(x.get("e") or "").strip().upper(), _is_measured_run(x)
        out.append(_NormRun(
            len(out), str(x.get("r") or "").strip().lower(), str(x.get("m") or "").strip(),
            eff if eff in ("L", "M", "H") else "", st, _run_sps(x, st, _run_active_s(x)),
            measured, measured and _sint(x.get("rw")) > 0,
            str(x.get("_pid") or x.get("p") or "").strip(), str(x.get("_cid") or x.get("cid") or x.get("c") or "").strip(),
        ))
    return out


def _top_contributors(runs: list[_NormRun], attr: str, labels: dict[str, str]) -> list[dict[str, Any]]:
    cnt = Counter(str(getattr(r, attr) or "").strip() for r in runs)
    cnt.pop("", None)
    return [{"key": k, "label": labels.get(k, k), "runs": n} for k, n in sorted(cnt.items(), key=lambda kv: (-kv[1], kv[0]))[:3]]


def _zone_dict(
    dim: str, entity_key: str, severity: str, rule: str, label: str, x_min: int, x_max: int,
    y_band: str, affected: int, total: int, contributors: list[dict[str, Any]], lever: str, evidence: str,
) -> dict[str, Any]:
    return {
        "id": f"{dim}:{rule}:{entity_key}", "entity_key": entity_key, "severity": severity, "rule": rule,
        "label": label, "x_min": int(x_min), "x_max": int(max(x_min, x_max)), "y_band": y_band,
        "affected_runs": int(affected), "total_runs": int(total),
        "share_pct": round((affected / total) * 100.0, 1) if total > 0 else 0.0,
        "contributors": contributors[:3], "lever": lever, "evidence": evidence,
    }


def _eval_cap_overrun(dim: str, key: str, runs: list[_NormRun], cap: int | None, c_attr: str, c_labels: dict[str, str]) -> dict[str, Any] | None:
    if cap is None or cap <= 0 or len(runs) < _MIN_SLICE: return None
    over = [r for r in runs if r.st > cap]
    if len(over) / len(runs) < 0.25: return None
    x_max, share = max(r.st for r in over), round((len(over) / len(runs)) * 100.0, 1)
    return _zone_dict(
        dim, key, "high", "cap_overrun", "Over step cap", cap, x_max, "full", len(over), len(runs),
        _top_contributors(over, c_attr, c_labels),
        "Split tasks earlier or tighten file scope before hitting the role step ceiling.",
        f"{len(over)} of {len(runs)} runs ({share:.1f}%) exceeded the {cap}-step limit (max {x_max} steps).",
    )


def _eval_stall_knee(dim: str, key: str, runs: list[_NormRun], c_attr: str, c_labels: dict[str, str]) -> dict[str, Any] | None:
    mt = [r for r in runs if r.measured and r.sps is not None and r.sps > 0.0]
    if len(mt) < _MIN_SLICE or (med_lane := _quantile([r.sps for r in mt if r.sps], 0.5, 6)) is None or med_lane <= 0.0: return None
    for cut in _KNEE_CUTS:
        lo, hi = [r for r in mt if r.st <= cut], [r for r in mt if r.st > cut]
        if len(lo) < _MIN_SIDE or len(hi) < _MIN_SIDE: continue
        k_lo, n_lo, k_hi, n_hi = sum(r.is_retry for r in lo), len(lo), sum(r.is_retry for r in hi), len(hi)
        rw_lo, rw_hi = k_lo / n_lo, k_hi / n_hi
        if not ((k_hi >= 3) if k_lo == 0 else (rw_hi >= 2.5 * rw_lo)): continue
        if wilson_lower_bound(k_hi, n_hi) <= wilson_upper_bound(k_lo, n_lo): continue
        if (med_hi := _quantile([r.sps for r in hi if r.sps], 0.5, 6)) is None or med_hi <= 1.25 * med_lane: continue
        return _zone_dict(
            dim, key, "high", "stall_knee", "Pace slowdown knee", cut, max(r.st for r in hi), "full",
            n_hi, len(mt), _top_contributors(hi, c_attr, c_labels),
            "Hand off or split work before runs cross this step threshold.",
            f"Above {cut} steps, rework rose from {rw_lo * 100:.1f}% ({k_lo}/{n_lo}) to {rw_hi * 100:.1f}% ({k_hi}/{n_hi}) "
            f"— a reliable rework jump — and median pace slowed to {med_hi:.1f}s/step vs {med_lane:.1f}s/step.",
        )
    return None


def _eval_dispatch_wait(dim: str, key: str, runs: list[_NormRun], spawned: int, c_labels: dict[str, str]) -> dict[str, Any] | None:
    if spawned <= 0 or len(runs) < _MIN_SLICE: return None
    all_sps = [r.sps for r in runs if r.sps is not None and r.sps > 0.0]
    if len(all_sps) < _MIN_SLICE: return None
    short_runs = [r for r in runs if r.st <= 15 and r.sps is not None and r.sps > 0.0]
    if len(short_runs) < _MIN_SIDE: return None
    hi_sps = [r.sps for r in runs if r.effort == "H" and r.sps is not None and r.sps > 0.0]
    med_short = _quantile([r.sps for r in short_runs if r.sps], 0.5, 6)
    med_ref = _quantile(hi_sps if _MIN_SIDE <= len(hi_sps) < len(all_sps) else all_sps, 0.5, 6)
    if med_short is None or med_ref is None or med_ref <= 0.0 or med_short < 1.30 * med_ref: return None
    return _zone_dict(
        dim, key, "info", "dispatch_wait", "Dispatch wait drag", 1, 15, "upper", len(short_runs), len(all_sps),
        _top_contributors(short_runs, "model", c_labels),
        "Short orchestrator runs include waiting on spawned subagents; judge them by delegated outcomes, not raw pace.",
        f"Short runs (1\u201315 steps) ran at {med_short:.1f}s/step vs {med_ref:.1f}s/step baseline ({med_short / med_ref:.2f}x) across {spawned} spawned child runs.",
    )


def _eval_tier_overlap(
    dim: str, runs: list[_NormRun], view_keys: set[str], dispatchers: set[str], is_single_project: bool, c_labels: dict[str, str],
) -> list[dict[str, Any]]:
    attr, c_attr = _DIM_ATTRS[dim]
    cells: dict[tuple[tuple[str, ...], int, str], dict[str, list[_NormRun]]] = defaultdict(lambda: defaultdict(list))
    tier_totals: Counter[tuple[str, str]] = Counter()
    for r in runs:
        if not r.measured or not r.effort or r.role in dispatchers or not (ent := getattr(r, attr)) or ent not in view_keys: continue
        tier_totals[(ent, r.effort)] += 1
        if (b_idx := next((i for i, (lo, hi) in enumerate(_OVERLAP_BUCKETS) if lo <= r.st <= hi), -1)) >= 0:
            cells[((r.role,) if is_single_project else (r.pid, r.role), b_idx, ent)][r.effort].append(r)
    agg: dict[tuple[str, str, str, int], dict[str, Any]] = {}
    for (_stratum, b_idx, ent), by_eff in sorted(cells.items()):
        for lo_e, hi_e in _EFFORT_PAIRS:
            lo_r, hi_r = by_eff.get(lo_e, ()), by_eff.get(hi_e, ())
            if len(lo_r) < _MIN_SLICE or len(hi_r) < _MIN_SIDE: continue
            if sum(x.is_retry for x in lo_r) / len(lo_r) > sum(x.is_retry for x in hi_r) / len(hi_r): continue
            sps_lo, sps_hi = [x.sps for x in lo_r if x.sps], [x.sps for x in hi_r if x.sps]
            if sps_lo and sps_hi and (m_lo := _quantile(sps_lo, 0.5, 6)) is not None and (m_hi := _quantile(sps_hi, 0.5, 6)) is not None and m_lo > m_hi:
                continue
            slot = agg.setdefault((ent, lo_e, hi_e, b_idx), {"hi": {}, "lo": {}})
            slot["hi"].update((x.idx, x) for x in hi_r); slot["lo"].update((x.idx, x) for x in lo_r)
    by_pair: dict[tuple[str, str, str], list[tuple[int, dict[str, Any]]]] = defaultdict(list)
    for (ent, lo_e, hi_e, b_idx), slot in sorted(agg.items()):
        by_pair[(ent, lo_e, hi_e)].append((b_idx, slot))
    zones: list[dict[str, Any]] = []
    for (ent, lo_e, hi_e), items in sorted(by_pair.items()):
        runs_grp: list[tuple[int, int, dict[int, _NormRun], dict[int, _NormRun]]] = []
        for b_idx, slot in sorted(items):
            if runs_grp and b_idx == runs_grp[-1][1] + 1:
                runs_grp[-1] = (runs_grp[-1][0], b_idx, {**runs_grp[-1][2], **slot["hi"]}, {**runs_grp[-1][3], **slot["lo"]})
            else:
                runs_grp.append((b_idx, b_idx, dict(slot["hi"]), dict(slot["lo"])))
        lo_lbl, hi_lbl = _EFFORT_LABELS[lo_e], _EFFORT_LABELS[hi_e]
        for s_idx, e_idx, hi_map, lo_map in runs_grp:
            b_lo, b_hi = _OVERLAP_BUCKETS[s_idx][0], _OVERLAP_BUCKETS[e_idx][1]
            hi_list, lo_list = list(hi_map.values()), list(lo_map.values())
            tot = max(len(hi_list), tier_totals[(ent, hi_e)])
            rw_lo = (sum(x.is_retry for x in lo_list) / len(lo_list)) * 100.0 if lo_list else 0.0
            rw_hi = (sum(x.is_retry for x in hi_list) / len(hi_list)) * 100.0 if hi_list else 0.0
            zones.append(_zone_dict(
                dim, f"{ent}::{hi_e}", "medium", "tier_overlap", "Lower tier matches", b_lo, b_hi, "full",
                len(hi_list), tot, _top_contributors(hi_list, c_attr, c_labels),
                f"Try routing {b_lo}\u2013{b_hi}-step runs on {lo_lbl} effort first to save quota.",
                f"In matched {b_lo}\u2013{b_hi}-step work, {lo_lbl} matched or beat {hi_lbl} rework ({rw_lo:.1f}% vs {rw_hi:.1f}%) across {len(hi_list)} of {tot} upper-tier runs.",
            ))
    return zones


def attach_optimization_zones(
    summary: dict[str, Any], *, all_runs: list[dict[str, Any]] | None = None,
    db_convs: dict[str, Any] | None = None, agent_role_specs: dict[str, Any] | None = None,
    agy_config_dir: Path | None = None, is_single_project: bool = False,
) -> dict[str, Any]:
    """Attach role step-cap metadata and deterministic optimization zones across summary views."""
    if not isinstance(views := (summary.get("views") if isinstance(summary, dict) else None), dict): return summary
    caps = discover_agent_step_caps(agy_config_dir)
    dispatchers, spawn_counts = detect_dispatcher_roles(db_convs, agent_role_specs)
    runs = _normalize_zone_runs(all_runs)
    model_labels = {str(r.get("key") or ""): str(r.get("label") or r.get("key") or "") for r in (views.get("models") or {}).get("rows") or () if isinstance(r, dict)}
    for row in (views.get("subagents") or {}).get("rows") or ():
        if not isinstance(row, dict): continue
        rk = str(row.get("key") or "").strip().lower()
        canon = resolve_canonical_role(rk) or rk
        cap, src = caps[rk] if rk in caps else caps.get(canon, (None, "unknown"))
        meta = {"target_limit": cap, "cap_source": src, "is_dispatcher": (rk in dispatchers) or (canon in dispatchers), "spawned_children": int(spawn_counts.get(rk) or spawn_counts.get(canon) or 0)}
        row.update(meta)
        for eff_row in (row.get("efforts") or {}).values():
            if isinstance(eff_row, dict): eff_row.update(meta)
    for dim, (ent_attr, c_attr) in _DIM_ATTRS.items():
        if not isinstance(view := views.get(dim), dict): continue
        rows = [r for r in (view.get("rows") or ()) if isinstance(r, dict) and str(r.get("key") or "").strip()]
        view_keys = {str(r["key"]).strip().lower() if dim == "subagents" else str(r["key"]).strip() for r in rows}
        by_key: dict[str, list[_NormRun]] = defaultdict(list)
        for r in runs:
            if (ek := getattr(r, ent_attr)) and ek in view_keys: by_key[ek].append(r)
        c_labels, zones = (model_labels if c_attr == "model" else {}), []
        for row in rows:
            raw_k = str(row["key"]).strip()
            lane = by_key.get(raw_k.lower() if dim == "subagents" else raw_k, [])
            if dim == "subagents":
                cap = row.get("target_limit")
                if z := _eval_cap_overrun(dim, raw_k, lane, cap if isinstance(cap, int) else None, c_attr, c_labels): zones.append(z)
                if row.get("is_dispatcher") and (z := _eval_dispatch_wait(dim, raw_k, lane, int(row.get("spawned_children") or 0), c_labels)): zones.append(z)
            if z := _eval_stall_knee(dim, raw_k, lane, c_attr, c_labels): zones.append(z)
        if dim in ("subagents", "models"):
            zones.extend(_eval_tier_overlap(dim, runs, view_keys, dispatchers, is_single_project, c_labels))
        zones.sort(key=lambda z: (_SEV_RANK.get(z["severity"], 9), -z["affected_runs"], z["entity_key"], z["rule"]))
        view["zones"] = zones
    return summary
