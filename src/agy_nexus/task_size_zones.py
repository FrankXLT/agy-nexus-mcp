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
_CAP_MIN, _CAP_MAX = 5, 2000
_SWARM_ORCHESTRATOR_FALLBACK_CAP = 25

PACE_MIN_S: float | None = None
PACE_MAX_S = 1.5
PACE_MIN_RATIO: float | None = None
PACE_MAX_RATIO = 1.35

_ROLE_STEP_FLOORS: dict[str, int] = {
    "test-auditor": 2,
    "swarm-orchestrator": 2,
    "repo-scout": 5,
    "primary-sentinel": 10,
    "secondary-sentinel": 10,
    "partner-sentinel": 10,
    "rapid-prototyper": 10,
    "gemini-surgeon": 10,
    "gemini-specialist": 12,
    "partner-specialist": 12,
    "partner-backup": 12,
    "lead-architect": 15,
}
_MODEL_COMBINED_CORRIDORS: dict[str, tuple[int, int]] = {
    "carbon": (2, 90),
    "hydrogen": (4, 120),
    "helium": (5, 90),
    "neon": (10, 120),
    "claude_sonnet_5_5": (10, 120),
}
_SEV_RANK = {"target": 0, "high": 1, "medium": 2, "info": 3}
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


def _collect_spawn_index(
    db_convs: dict[str, Any] | None, agent_role_specs: dict[str, Any] | None = None,
) -> tuple[set[str], dict[str, int], dict[str, int]]:
    """Collect dispatcher roles, role spawn counts, and per-parent-cid child counts."""
    convs = db_convs if isinstance(db_convs, dict) else {}
    specs = agent_role_specs if isinstance(agent_role_specs, dict) else {}
    spec_mains = sorted(str(k).strip().lower() for k, v in specs.items() if isinstance(v, dict) and v.get("is_main_agent") is True and str(k).strip())
    main_role = spec_mains[0] if spec_mains else "main-agent"
    children, total_convs, spawns, spawning_convs = Counter(), Counter(), Counter(), Counter()
    for entry in convs.values():
        if not isinstance(entry, dict): continue
        if pid := str(entry.get("parent_id") or "").strip(): children[pid] += 1
        if role := _resolve_conv_role(entry, main_role): total_convs[role] += 1
    child_counts: dict[str, int] = {}
    for parent_cid, n_kids in children.items():
        if isinstance(parent := convs.get(parent_cid), dict):
            child_counts[parent_cid] = n_kids
            if role := _resolve_conv_role(parent, main_role):
                spawns[role] += n_kids; spawning_convs[role] += 1
    dispatchers = set(spec_mains)
    for role, n_kids in spawns.items():
        if n_kids >= 2 or (spawning_convs[role] >= 1 and total_convs[role] > 0 and spawning_convs[role] / total_convs[role] >= 0.10):
            dispatchers.add(role)
    return dispatchers, dict(sorted(spawns.items())), child_counts


def detect_dispatcher_roles(
    db_convs: dict[str, Any] | None, agent_role_specs: dict[str, Any] | None = None,
) -> tuple[set[str], dict[str, int]]:
    """Detect empirical dispatcher roles from parent-child spawns and main-agent specs."""
    dispatchers, spawns, _ = _collect_spawn_index(db_convs, agent_role_specs)
    return dispatchers, spawns


def _is_dispatcher_role(role: str, dispatchers: set[str] | frozenset[str]) -> bool:
    if not role or not dispatchers: return False
    return role in dispatchers or (resolve_canonical_role(role) or role) in dispatchers


def _slice_spawned(
    runs: list[_NormRun], child_counts: dict[str, int], dispatchers: set[str] | frozenset[str] = frozenset(),
) -> int:
    if not child_counts: return 0
    return sum(
        child_counts[c]
        for c in {r.cid for r in runs if r.cid and r.cid in child_counts and (not dispatchers or _is_dispatcher_role(r.role, dispatchers))}
    )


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


def _attach_row_spawn_meta(
    dim: str, row: dict[str, Any], raw_k: str, lane: list[_NormRun],
    caps: dict[str, tuple[int | None, str]], dispatchers: set[str] | frozenset[str],
    spawn_counts: dict[str, int], child_counts: dict[str, int],
) -> None:
    if dim == "subagents":
        rk = raw_k.lower()
        canon = resolve_canonical_role(rk) or rk
        cap, src = caps[rk] if rk in caps else caps.get(canon, (None, "unknown"))
        meta = {
            "target_limit": cap, "cap_source": src,
            "is_dispatcher": _is_dispatcher_role(rk, dispatchers),
            "spawned_children": int(spawn_counts.get(rk) or spawn_counts.get(canon) or 0),
        }
        row.update(meta)
        has_cid_spawns = any(r.cid in child_counts for r in lane)
        for ek, eff_row in (row.get("efforts") or {}).items():
            if not isinstance(eff_row, dict): continue
            eff_sp = (
                _slice_spawned([r for r in lane if r.effort == ek], child_counts, dispatchers)
                if (meta["is_dispatcher"] and has_cid_spawns)
                else (meta["spawned_children"] if meta["is_dispatcher"] else 0)
            )
            eff_row.update({**meta, "is_dispatcher": meta["is_dispatcher"], "spawned_children": eff_sp})
    elif dim == "models":
        spawned_model = _slice_spawned(lane, child_counts, dispatchers)
        row["is_dispatcher"] = bool(spawned_model > 0 or any(_is_dispatcher_role(r.role, dispatchers) for r in lane))
        row["spawned_children"] = spawned_model
        for ek, eff_row in (row.get("efforts") or {}).items():
            if not isinstance(eff_row, dict): continue
            eff_lane = [r for r in lane if r.effort == ek]
            eff_sp = _slice_spawned(eff_lane, child_counts, dispatchers)
            eff_row["is_dispatcher"] = bool(eff_sp > 0 or any(_is_dispatcher_role(r.role, dispatchers) for r in eff_lane))
            eff_row["spawned_children"] = eff_sp


def _resolve_subagent_corridor(
    raw_k: str, caps: dict[str, tuple[int | None, str]],
) -> tuple[int, int] | None:
    """Resolve [x_min, x_max] step corridor for a subagent role, or None if uncapped."""
    rk = raw_k.lower()
    canon = resolve_canonical_role(rk) or rk
    cap, _src = caps[rk] if rk in caps else caps.get(canon, (None, "unknown"))
    if not (isinstance(cap, int) and not isinstance(cap, bool) and cap > 0):
        if canon == "swarm-orchestrator":
            cap = _SWARM_ORCHESTRATOR_FALLBACK_CAP
        else:
            return None
    floor = _ROLE_STEP_FLOORS.get(rk, _ROLE_STEP_FLOORS.get(canon, 2))
    return min(floor, cap), cap


def _model_effort_corridor(model_key: str, eff: str) -> tuple[int, int] | None:
    """Return [x_min, x_max] step corridor for a model::effort lane."""
    mk = model_key.strip().lower()
    if eff == "L":
        return (2, 25)
    if eff == "M":
        return (2, 35) if mk == "carbon" else (4, 55)
    if eff == "H":
        return (8, 90) if mk == "helium" else (12, 120)
    return None


def _resolve_model_combined_corridor(
    model_key: str, row: dict[str, Any], lane: list[_NormRun],
) -> tuple[int, int]:
    """Return [x_min, x_max] step corridor for a Combined model lane."""
    mk = model_key.strip().lower()
    if mk in _MODEL_COMBINED_CORRIDORS:
        return _MODEL_COMBINED_CORRIDORS[mk]
    effs_map = row.get("efforts") if isinstance(row.get("efforts"), dict) else {}
    present = [e for e in ("L", "M", "H") if e in effs_map or any(r.effort == e for r in lane)]
    corridors = [c for e in present if (c := _model_effort_corridor(mk, e)) is not None]
    if not corridors:
        return (2, 120)
    return min(c[0] for c in corridors), max(c[1] for c in corridors)


def _target_lever(
    x_min: int, x_max: int, below_min: int, over_max: int, slow_ratio: int,
) -> str:
    if over_max > 0 and below_min > 0:
        return f"Keep runs within {x_min}\u2013{x_max} steps: route tiny <{x_min}-step tasks lighter and split >{x_max}-step runs earlier."
    if over_max > 0:
        return f"Split tasks earlier or narrow file scope before crossing the {x_max}-step ceiling."
    if below_min > 0:
        return f"Route <{x_min}-step tasks to a lighter role or effort tier to avoid overkill."
    if slow_ratio > 0:
        return "Inspect context growth or child wait drag on slow runs above the <= +1.5s vs median / <= 1.35x base pace ceiling."
    return f"Target corridor {x_min}\u2013{x_max} steps within the fast-floor pace corridor (<= +1.5s vs median / <= 1.35x base pace, fast runs included)."


def _target_evidence(
    x_min: int, x_max: int, total_runs: int, in_bounds_ratio: int, share_pct: float,
    base_sps: float | None, is_untimed: bool,
    below_min: int, over_max: int, slow_ratio: int,
) -> str:
    if is_untimed or base_sps is None:
        return (
            f"{in_bounds_ratio} of {total_runs} runs ({share_pct:.1f}%) fell within {x_min}\u2013{x_max} steps "
            f"(untimed centerline; {below_min} below min, {over_max} over max)."
        )
    return (
        f"{in_bounds_ratio} of {total_runs} runs ({share_pct:.1f}%) met {x_min}\u2013{x_max} steps and "
        f"fast-floor pace (<= 1.35x base pace / <= +1.5s vs median {base_sps:.2f}s/step, fast runs included; "
        f"{below_min} below min, {over_max} over max, {slow_ratio} slow)."
    )


def _build_target_zone(
    dim: str,
    entity_key: str,
    x_min: int,
    x_max: int,
    slice_runs: list[_NormRun],
    slice_row: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute one deterministic 2D target_zone corridor with exact step and pace run counts."""
    x_lo = int(x_min)
    x_hi = int(max(x_lo, x_max))
    total_runs = len(slice_runs)
    timed_sps = [r.sps for r in slice_runs if r.sps is not None and r.sps > 0.0]
    timed_runs = len(timed_sps)

    raw_med = slice_row.get("median_sps") if isinstance(slice_row, dict) else None
    base_val: float | None = None
    if isinstance(raw_med, (int, float)) and not isinstance(raw_med, bool) and math.isfinite(raw_med) and raw_med > 0.0:
        base_val = float(raw_med)
    elif timed_sps:
        base_val = _quantile(timed_sps, 0.5, 3)
    base_sps = (round(base_val, 3) or base_val) if (base_val is not None and math.isfinite(base_val) and base_val > 0.0) else None
    is_untimed = base_sps is None or base_sps <= 0.0 or timed_runs == 0
    y_band = "centerline" if is_untimed else "full"

    below_min_runs = over_max_runs = 0
    slow_pace_s_runs = fast_pace_s_runs = 0
    slow_pace_ratio_runs = fast_pace_ratio_runs = 0
    in_bounds_s = in_bounds_ratio = 0

    for r in slice_runs:
        if r.st < x_lo:
            below_min_runs += 1
        elif r.st > x_hi:
            over_max_runs += 1
        step_ok = x_lo <= r.st <= x_hi

        if not is_untimed and base_sps is not None and base_sps > 0.0 and r.sps is not None and r.sps > 0.0:
            delta_s = r.sps - base_sps
            ratio = r.sps / base_sps
            if delta_s > PACE_MAX_S:
                slow_pace_s_runs += 1
            if ratio > PACE_MAX_RATIO:
                slow_pace_ratio_runs += 1
            if step_ok:
                if (PACE_MIN_S is None or delta_s >= PACE_MIN_S) and delta_s <= PACE_MAX_S:
                    in_bounds_s += 1
                if (PACE_MIN_RATIO is None or ratio >= PACE_MIN_RATIO) and ratio <= PACE_MAX_RATIO:
                    in_bounds_ratio += 1
        elif step_ok:
            # Untimed lanes and untimed runs inside a timed lane use step-bounds only
            # so missing step timers do not penalize run share.
            in_bounds_s += 1
            in_bounds_ratio += 1

    share_pct = round((in_bounds_ratio / total_runs) * 100.0, 1) if total_runs > 0 else 0.0
    return {
        "id": f"{dim}:target_zone:{entity_key}",
        "entity_key": entity_key,
        "severity": "target",
        "rule": "target_zone",
        "label": "Approved target zone",
        "x_min": x_lo,
        "x_max": x_hi,
        "y_band": y_band,
        "y_min_s": PACE_MIN_S,
        "y_max_s": PACE_MAX_S,
        "y_min_ratio": PACE_MIN_RATIO,
        "y_max_ratio": PACE_MAX_RATIO,
        "base_sps": base_sps,
        "is_untimed": is_untimed,
        "affected_runs": in_bounds_ratio,
        "total_runs": total_runs,
        "share_pct": share_pct,
        "in_bounds_s": in_bounds_s,
        "in_bounds_ratio": in_bounds_ratio,
        "timed_runs": timed_runs,
        "below_min_runs": below_min_runs,
        "over_max_runs": over_max_runs,
        "slow_pace_s_runs": slow_pace_s_runs,
        "fast_pace_s_runs": fast_pace_s_runs,
        "slow_pace_ratio_runs": slow_pace_ratio_runs,
        "fast_pace_ratio_runs": fast_pace_ratio_runs,
        "contributors": [],
        "lever": _target_lever(x_lo, x_hi, below_min_runs, over_max_runs, slow_pace_ratio_runs),
        "evidence": _target_evidence(
            x_lo, x_hi, total_runs, in_bounds_ratio, share_pct, base_sps, is_untimed,
            below_min_runs, over_max_runs, slow_pace_ratio_runs,
        ),
    }


def _eval_row_target_zones(
    dim: str,
    row: dict[str, Any],
    raw_k: str,
    lane: list[_NormRun],
    caps: dict[str, tuple[int | None, str]],
) -> list[dict[str, Any]]:
    """Build deterministic target_zone entries for a row's Combined and L/M/H lanes."""
    if not lane:
        return []
    out: list[dict[str, Any]] = []
    eff_rows = row.get("efforts") if isinstance(row.get("efforts"), dict) else {}

    if dim == "subagents":
        corridor = _resolve_subagent_corridor(raw_k, caps)
        if corridor is None:
            return out
        x_min, x_max = corridor
        out.append(_build_target_zone(dim, raw_k, x_min, x_max, lane, row))
        for eff in ("L", "M", "H"):
            eff_lane = [r for r in lane if r.effort == eff]
            if eff_lane:
                out.append(_build_target_zone(dim, f"{raw_k}::{eff}", x_min, x_max, eff_lane, eff_rows.get(eff)))
    elif dim == "models":
        x_min, x_max = _resolve_model_combined_corridor(raw_k, row, lane)
        out.append(_build_target_zone(dim, raw_k, x_min, x_max, lane, row))
        for eff in ("L", "M", "H"):
            eff_lane = [r for r in lane if r.effort == eff]
            if eff_lane and (eff_corridor := _model_effort_corridor(raw_k, eff)) is not None:
                out.append(_build_target_zone(dim, f"{raw_k}::{eff}", eff_corridor[0], eff_corridor[1], eff_lane, eff_rows.get(eff)))
    return out


def _dedup_and_sort_zones(zones: list[dict[str, Any]]) -> list[dict[str, Any]]:
    zones.sort(key=lambda z: (_SEV_RANK.get(z["severity"], 9), -z["affected_runs"], z["entity_key"], z["rule"]))
    deduped: list[dict[str, Any]] = []
    seen_keys: set[tuple[Any, ...]] = set()
    seen_ids: set[str] = set()
    for z in zones:
        dk = (z["entity_key"], z["rule"], z["x_min"], z["x_max"], z["y_band"])
        if dk in seen_keys: continue
        seen_keys.add(dk)
        zid = str(z["id"])
        if zid in seen_ids:
            n = 2
            while f"{zid}:{n}" in seen_ids: n += 1
            zid = f"{zid}:{n}"
            z["id"] = zid
        seen_ids.add(zid)
        deduped.append(z)
    return deduped


def attach_optimization_zones(
    summary: dict[str, Any], *, all_runs: list[dict[str, Any]] | None = None,
    db_convs: dict[str, Any] | None = None, agent_role_specs: dict[str, Any] | None = None,
    agy_config_dir: Path | None = None, is_single_project: bool = False,
) -> dict[str, Any]:
    """Attach role step-cap metadata and deterministic target_zone corridors across summary views."""
    if not isinstance(views := (summary.get("views") if isinstance(summary, dict) else None), dict): return summary
    caps = discover_agent_step_caps(agy_config_dir)
    dispatchers, spawn_counts, child_counts = _collect_spawn_index(db_convs, agent_role_specs)
    runs = _normalize_zone_runs(all_runs)
    for dim, (ent_attr, _c_attr) in _DIM_ATTRS.items():
        if not isinstance(view := views.get(dim), dict): continue
        if dim not in ("subagents", "models"):
            view["zones"] = []
            continue
        rows = [r for r in (view.get("rows") or ()) if isinstance(r, dict) and str(r.get("key") or "").strip()]
        view_keys = {str(r["key"]).strip().lower() if dim == "subagents" else str(r["key"]).strip() for r in rows}
        by_key: dict[str, list[_NormRun]] = defaultdict(list)
        for r in runs:
            if (ek := getattr(r, ent_attr)) and ek in view_keys: by_key[ek].append(r)
        zones: list[dict[str, Any]] = []
        for row in rows:
            raw_k = str(row["key"]).strip()
            lane = by_key.get(raw_k.lower() if dim == "subagents" else raw_k, [])
            _attach_row_spawn_meta(dim, row, raw_k, lane, caps, dispatchers, spawn_counts, child_counts)
            zones.extend(_eval_row_target_zones(dim, row, raw_k, lane, caps))
        view["zones"] = _dedup_and_sort_zones(zones)
    return summary
