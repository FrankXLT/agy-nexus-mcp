#!/usr/bin/env python3
"""agy_nexus.model_pricing — 8-Model Catalog, Effective-Dated Micro-USD Pricing & Billing Math."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timezone
import copy, json, os, threading
from pathlib import Path
from typing import Any, Iterator, NamedTuple

from agy_nexus.catalog_sync import (
    REPO_CATALOG_PATH as CATALOG_PATH, REPO_LEDGER_PATH as COST_LEDGER_DATA_PATH,
    _resolve_data_dir, get_effective_catalog_pair, merge_catalog_and_ledger,
)

DEFAULT_SPLIT = (0.05, 0.94, 0.01)
DEC_1_TRANSITION_DATE = "2026-12-01"
SUNSET_REPLACEMENTS: dict[str, tuple[str, ...]] = {"argon": ("carbon", "neon"), "flash_3_8": ("hydrogen",), "gpt_oss_120b": ("claude_sonnet_5_5",)}
_VENDOR_BY_POOL = {"google": "Google", "claude": "Anthropic", "gpt_oss": "OpenAI"}
_EMPTY_EPOCH: dict[str, Any] = {"input_micros": 0, "output_micros": 0, "cache_read_micros": 0, "note": ""}
_BUILTIN_IMAGE_MODELS = frozenset({"nano_banana_3", "recognized"})
_BUILTIN_IMAGE_TOKENS = ("nano banana 3", "gemini-nano-banana-3", "nano_banana_3", "nano-banana-3")
_CACHE_EPOCH, _CACHE_LOCK, _SCOPE_TLS = 0, threading.Lock(), threading.local()


class _CatalogBundle(NamedTuple):
    catalog: dict[str, Any]
    canonical_keys: tuple[str, ...]
    specs_map: dict[str, dict[str, Any]]
    placeholder_map: dict[str, dict[str, str]]
    alias_lookup: dict[str, str]
    fallback_split: tuple[float, float]
    tier_by_ph: dict[str, dict[str, str]]


_CATALOG_CACHE: dict[tuple[str, tuple[int, int], tuple[int, int], tuple[int, int]], _CatalogBundle] = {}


def _normalize_iso_date(raw_date: str | date | None) -> str:
    """Normalize a date or ISO timestamp string to YYYY-MM-DD, or '' if invalid."""
    if isinstance(raw_date, (datetime, date)):
        return (raw_date.date() if isinstance(raw_date, datetime) else raw_date).isoformat()
    s = str(raw_date or "").strip()
    if not s:
        return ""
    try:
        return date.fromisoformat(s[:10].replace("/", "-")).isoformat()
    except ValueError:
        return ""


def _safe_file_sig(p: Path) -> tuple[int, int]:
    try:
        st = p.stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return (0, 0)


def _build_catalog_bundle(merged: dict[str, Any]) -> _CatalogBundle:
    """Precompute canonical keys, spec/placeholder/alias maps, and fallback split for a merged catalog."""
    keys: list[str] = []
    specs: dict[str, dict[str, Any]] = {}
    ph_map: dict[str, dict[str, str]] = {}
    aliases: dict[str, str] = {}
    tier_maps: dict[str, dict[str, str]] = {}
    for m in merged.get("models") or []:
        mk, lbl, pool, pk = str(m["key"]), str(m["label"]), str(m["pool_label"]), str(m["pool_key"])
        keys.append(mk)
        specs[mk] = m
        raw_tiers = m.get("tier_placeholders") or {}
        t_by_ph = {str(v): str(t) for t, v in raw_tiers.items()}
        tier_maps[mk] = {str(v).upper(): str(t) for t, v in raw_tiers.items()}
        for ph in m.get("placeholders") or []:
            ph_s = str(ph)
            t_lbl = t_by_ph.get(ph_s, "")
            ph_map[ph_s] = {
                "id": ph_s, "model_key": mk, "label": lbl,
                "tier_label": f"{lbl} ({t_lbl})" if t_lbl else lbl,
                "pool": pool, "pool_key": pk, "subagent_inherit": lbl,
            }
        for x in (*(m.get("model_ids") or ()), *(m.get("aliases") or ())):
            aliases.setdefault(str(x).lower(), mk)
    cfg_split = merged.get("fallback_token_split") or {}
    split = (float(cfg_split.get("uncached_input_ratio", DEFAULT_SPLIT[0])), float(cfg_split.get("cached_input_ratio", DEFAULT_SPLIT[1])))
    return _CatalogBundle(merged, tuple(keys), specs, ph_map, aliases, split, tier_maps)


@contextmanager
def cached_catalog_scope() -> Iterator[None]:
    """Re-entrant thread-local scope caching catalog & overrides (file overrides snapshot-frozen per pass)."""
    depth = getattr(_SCOPE_TLS, "depth", 0)
    _SCOPE_TLS.depth = depth + 1
    if depth == 0:
        _SCOPE_TLS.cat_entry, _SCOPE_TLS.price_overrides = None, {}
    try:
        yield
    finally:
        if depth <= 0:
            _SCOPE_TLS.depth = 0
            _SCOPE_TLS.cat_entry = _SCOPE_TLS.price_overrides = None
        else:
            _SCOPE_TLS.depth = depth


def clear_model_catalog_cache() -> None:
    """Clear in-memory merged catalog cache after override accept/reset."""
    global _CACHE_EPOCH
    with _CACHE_LOCK:
        _CATALOG_CACHE.clear()
        _CACHE_EPOCH += 1


def _catalog_bundle(data_dir: Path | None = None) -> _CatalogBundle:
    """Return cached _CatalogBundle, using _SCOPE_TLS fast path inside cached_catalog_scope()."""
    in_scope = getattr(_SCOPE_TLS, "depth", 0) > 0
    scope_env = (os.environ.get("AGY_DATA_DIR", ""), os.environ.get("HOME", "")) if (in_scope and data_dir is None) else None
    if scope_env is not None and (entry := getattr(_SCOPE_TLS, "cat_entry", None)) is not None and entry[0] == (*scope_env, _CACHE_EPOCH):
        return entry[1]
    d_dir = _resolve_data_dir(data_dir)
    ov_p = d_dir / "catalog_override.json"
    ck = (str(d_dir), _safe_file_sig(ov_p), _safe_file_sig(CATALOG_PATH), _safe_file_sig(COST_LEDGER_DATA_PATH))
    with _CACHE_LOCK:
        epoch_before = _CACHE_EPOCH
        cached = _CATALOG_CACHE.get(ck)
        if cached is not None:
            if scope_env is not None:
                _SCOPE_TLS.cat_entry = ((*scope_env, epoch_before), cached)
            return cached
    cat, led, meta = get_effective_catalog_pair(d_dir)
    merged = merge_catalog_and_ledger(cat, led, override_active=bool(meta["override_active"]), bundled_revision=int(meta["bundled_revision"]))
    bundle = _build_catalog_bundle(merged)
    ck_after = (str(d_dir), _safe_file_sig(ov_p), _safe_file_sig(CATALOG_PATH), _safe_file_sig(COST_LEDGER_DATA_PATH))
    with _CACHE_LOCK:
        epoch_now = _CACHE_EPOCH
        if (ck_after == ck or (meta.get("retired_stale_override") and ck_after[1] == (0, 0))) and epoch_now == epoch_before:
            if len(_CATALOG_CACHE) > 8:
                _CATALOG_CACHE.clear()
            _CATALOG_CACHE[ck_after] = bundle
        if scope_env is not None and epoch_now == epoch_before:
            _SCOPE_TLS.cat_entry = ((*scope_env, epoch_now), bundle)
    return bundle


def load_model_catalog(data_dir: Path | None = None) -> dict[str, Any]:
    """Load merged repo Price Book (model_catalog + cost_ledger) plus newer validated AGY_DATA_DIR/catalog_override.json."""
    return _catalog_bundle(data_dir).catalog


def get_canonical_model_keys() -> tuple[str, ...]:
    """Return all canonical model keys in display order."""
    return _catalog_bundle().canonical_keys


def get_model_specs_map() -> dict[str, dict[str, Any]]:
    """Return mapping of canonical model_key -> catalog spec."""
    return copy.deepcopy(_catalog_bundle().specs_map)


def get_placeholder_map() -> dict[str, dict[str, str]]:
    """Build exact MODEL_PLACEHOLDER_* -> metadata mapping for main-chat & transcript resolution."""
    return {k: dict(v) for k, v in _catalog_bundle().placeholder_map.items()}


def get_target_allocation_map(profile: str = "ultra-20x") -> dict[str, dict[str, Any]]:
    """Return per-model target percentage map for ultra-20x or ultra-5x."""
    prof = (profile or "ultra-20x").strip().lower()
    if prof not in ("ultra-20x", "ultra-5x"):
        prof = "ultra-20x"
    out: dict[str, dict[str, Any]] = {}
    for m in _catalog_bundle().catalog.get("models") or []:
        tmap = m.get("target_pct") or {}
        out[str(m["key"])] = {
            "label": str(m["label"]), "short_label": str(m["short_label"]),
            "pool": str(m["pool_label"]), "pool_key": str(m["pool_key"]),
            "quota_group": str(m["quota_group"]),
            "target_pct": float(tmap.get(prof, tmap.get("ultra-20x", 0.0))),
        }
    return out


def get_pool_target_split(profile: str = "ultra-20x") -> dict[str, Any]:
    """Return dynamic Google vs Partner target split totals derived from active model catalog."""
    targets = get_target_allocation_map(profile)
    g_pct = round(sum(float(v.get("target_pct", 0.0)) for v in targets.values() if v.get("pool_key") == "google"), 1)
    p_pct = round(sum(float(v.get("target_pct", 0.0)) for v in targets.values() if v.get("pool_key") != "google"), 1)
    fmt = lambda n: str(int(round(n))) if abs(n - round(n)) < 0.05 else f"{n:.1f}"
    return {"google_target_pct": g_pct, "partner_target_pct": p_pct, "label": f"{fmt(g_pct)}/{fmt(p_pct)}"}


_FAMILY_TOKEN_TABLE: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("claude_opus_5_5", ("opus",)), ("claude_sonnet_5_5", ("sonnet", "claude")),
    ("gpt_oss_120b", ("gpt", "120b")), ("neon", ("neon",)),
    ("helium", ("helium", "gemini helium", "gemini-helium", "gemini-4-helium")),
    ("hydrogen", ("hydrogen",)), ("flash_3_8", ("flash", "3.8", "3.6", "m318", "m319", "m320", "m322")),
    ("carbon", ("carbon", "m427", "m437", "m438", "orchestrator", "gemini-pro-orchestrator")),
    ("argon", ("argon", "m417", "m418", "m419")),
)


def classify_model_key_status(raw_model: str, agent_name: str = "") -> tuple[str, bool]:
    """Resolve raw model ID/slug/agent to (canonical_key, is_mapped) without hiding unknown M* barcodes."""
    bundle = _catalog_bundle()
    raw_s = (raw_model or "").strip()
    raw_up = raw_s.upper()
    if (ph_entry := bundle.placeholder_map.get(raw_up)) is not None: return ph_entry["model_key"], True
    if raw_up.startswith("M") and raw_up[1:].isdigit() and raw_up[1:].isascii() and (ph_entry := bundle.placeholder_map.get(f"MODEL_PLACEHOLDER_{raw_up}")) is not None: return ph_entry["model_key"], True
    raw_low = raw_s.lower()
    if raw_low in bundle.specs_map:
        return raw_low, True
    if (alias_mk := bundle.alias_lookup.get(raw_low)) is not None:
        return alias_mk, True
    if raw_up.startswith(("MODEL_PLACEHOLDER_", "MODEL_OPENAI_")):
        return "hydrogen", False
    s = f"{raw_model or ''} {agent_name or ''}".lower()
    if any(tok in s for tok in _BUILTIN_IMAGE_TOKENS):
        return "nano_banana_3", True
    for mk, toks in _FAMILY_TOKEN_TABLE:
        if any(tok in s for tok in toks):
            return mk, True
    return "hydrogen", False


def is_mapped_model_identifier(raw_model: str) -> bool:
    """Return True if raw_model matches a known placeholder, catalog ID, alias, or family token."""
    if not (raw_model or "").strip():
        return True
    _mk, mapped = classify_model_key_status(raw_model, "")
    return mapped


def classify_model_key(raw_model: str, agent_name: str = "") -> str:
    """Resolve placeholder ID, model slug, or agent name to one of the 8 canonical model keys."""
    return classify_model_key_status(raw_model, agent_name)[0]


def _today_display_iso() -> str:
    try:
        from agy_nexus.telemetry_scanner import DISPLAY_TZ
        return datetime.now(DISPLAY_TZ).date().isoformat()
    except Exception:
        return datetime.now(timezone.utc).date().isoformat()


def _resolve_canonical_if_known(raw_key: str) -> str:
    raw_s = str(raw_key or "").strip()
    if not raw_s:
        return ""
    low = raw_s.lower()
    if low in SUNSET_REPLACEMENTS or low in _catalog_bundle().specs_map:
        return low
    mk, mapped = classify_model_key_status(raw_s, "")
    return mk if mapped else ""


def is_model_sunset(model_key: str, on_date: str | None = None) -> bool:
    """Return True on dates >= 2026-12-01 (default today in DISPLAY_TZ) for retired models."""
    mk = _resolve_canonical_if_known(model_key)
    if mk not in SUNSET_REPLACEMENTS:
        return False
    day_s = _normalize_iso_date(on_date) if on_date is not None else _today_display_iso()
    if not day_s:
        day_s = _today_display_iso()
    return day_s >= DEC_1_TRANSITION_DATE


def get_recommended_replacement(model_key: str) -> str:
    """Return primary post-Nov-30 replacement model key, or '' if active or unknown."""
    mk = _resolve_canonical_if_known(model_key)
    reps = SUNSET_REPLACEMENTS.get(mk)
    return reps[0] if reps else ""


def get_model_vendor_and_tier(model_key: str, raw_placeholder: str = "") -> dict[str, Any]:
    """Return vendor_family, tier_rank/effort, sunset status, sunset_on, and recommended_replacement."""
    ph_raw = str(raw_placeholder or (model_key if str(model_key or "").strip().upper().startswith("MODEL_") else "")).strip()
    mk = _resolve_canonical_if_known(model_key)
    if not mk and ph_raw:
        mk = _resolve_canonical_if_known(ph_raw)
    bundle = _catalog_bundle()
    spec = bundle.specs_map.get(mk) or {}
    vendor = _VENDOR_BY_POOL.get(str(spec.get("pool_key") or ""), "")
    effort = ""
    if ph_raw:
        tier_by_ph = bundle.tier_by_ph.get(mk) or {}
        ph_up = ph_raw.upper()
        effort = tier_by_ph.get(ph_up, "") or (tier_by_ph.get(f"MODEL_PLACEHOLDER_{ph_up}", "") if ph_up.startswith("M") and ph_up[1:].isdigit() else "")
        if not effort:
            ph_low = ph_raw.lower()
            for suf, lbl in (("-xhigh", "XHigh"), ("-high", "High"), ("-medium", "Medium"), ("-low", "Low"), ("-tiered", "Tiered")):
                if ph_low.endswith(suf) or ph_low.endswith(f"_{suf[1:]}"):
                    effort = lbl
                    break
    retired = mk in SUNSET_REPLACEMENTS
    return {
        "model_key": mk, "vendor_family": vendor, "tier_rank": effort, "effort": effort,
        "sunset": is_model_sunset(mk) if retired else False,
        "sunset_on": "2026-11-30" if retired else "",
        "recommended_replacement": get_recommended_replacement(mk),
    }


def _load_price_overrides(bg_dir: Path | str | None = None) -> dict[str, dict[str, int]]:
    ov_cache = getattr(_SCOPE_TLS, "price_overrides", None) if getattr(_SCOPE_TLS, "depth", 0) > 0 else None
    env_raw = os.environ.get("AGY_MODEL_PRICE_OVERRIDES", "")
    ck: tuple[str, str, str, str, int] | None = None
    if ov_cache is not None:
        bg_raw = str(bg_dir or "")
        cwd_if_rel = ""
        if bg_raw and not Path(bg_raw).is_absolute():
            try:
                cwd_if_rel = os.getcwd()
            except OSError:
                pass
        ck = (bg_raw, cwd_if_rel, os.environ.get("HOME", ""), env_raw, _CACHE_EPOCH)
        if (cached := ov_cache.get(ck)) is not None:
            return cached
    overrides: dict[str, dict[str, int]] = {}
    sources: list[str] = []
    if bg_dir and (ov_file := Path(bg_dir).expanduser() / "model_price_overrides.json").is_file():
        try:
            sources.append(ov_file.read_text(encoding="utf-8"))
        except Exception:
            pass
    if env_stripped := env_raw.strip():
        sources.append(env_stripped)
    for raw in sources:
        try:
            loaded = json.loads(raw)
            if isinstance(loaded, dict):
                overrides.update(loaded)
        except Exception:
            pass
    if ov_cache is not None and ck is not None:
        ov_cache[ck] = overrides
    return overrides


def _resolve_rate_epoch_raw(
    model_key: str, date_iso: str, *, forecast: bool = False, bg_dir: Path | str | None = None,
) -> tuple[dict[str, Any], bool]:
    if model_key in _BUILTIN_IMAGE_MODELS:
        return _EMPTY_EPOCH, False
    specs = _catalog_bundle().specs_map
    spec = specs.get(model_key) or specs.get("hydrogen") or specs["carbon"]
    epochs = spec.get("rate_epochs") or ()
    if not epochs:
        return _EMPTY_EPOCH, False
    chosen = epochs[-1] if forecast else epochs[0]
    if not forecast and date_iso and (d_day := _normalize_iso_date(date_iso)):
        for ep in epochs:
            ef, et = str(ep.get("effective_from") or "0000-01-01"), ep.get("effective_to")
            if d_day >= ef and (not et or d_day <= str(et)):
                chosen = ep
                break
        else:
            if d_day > str(epochs[0].get("effective_to") or "9999-12-31"):
                chosen = epochs[-1]
    overrides = _load_price_overrides(bg_dir)
    if model_key in overrides and isinstance(overrides[model_key], dict):
        out = dict(chosen)
        for k in ("input_micros", "output_micros", "cache_read_micros"):
            v = overrides[model_key].get(k)
            if v is not None and not isinstance(v, bool):
                try:
                    out[k] = max(0, int(v))
                except (TypeError, ValueError):
                    pass
        out["note"] = "Configured override"
        return out, True
    return chosen, False


def resolve_rate_epoch(
    model_key: str, date_iso: str, *, forecast: bool = False, bg_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Return the active (or upcoming forecast) rate epoch in integer micro-USD per 1M tokens."""
    ep, is_copy = _resolve_rate_epoch_raw(model_key, date_iso, forecast=forecast, bg_dir=bg_dir)
    return ep if is_copy else dict(ep)


def compute_step_cost_micros(
    model_key: str, date_iso: str, uncached_input_tokens: int, cached_input_tokens: int,
    output_tokens: int, *, forecast: bool = False, bg_dir: Path | str | None = None,
) -> int:
    """Compute exact integer micro-USD cost for one step at the effective rate epoch."""
    ep, _ = _resolve_rate_epoch_raw(model_key, date_iso, forecast=forecast, bg_dir=bg_dir)
    total_raw = (
        max(0, int(uncached_input_tokens)) * int(ep.get("input_micros") or 0)
        + max(0, int(output_tokens)) * int(ep.get("output_micros") or 0)
        + max(0, int(cached_input_tokens)) * int(ep.get("cache_read_micros") or 0)
    )
    return 0 if total_raw <= 0 else (total_raw + 500_000) // 1_000_000


def split_estimated_tokens(total_tokens: int) -> tuple[int, int, int]:
    """Split legacy/estimated total tokens into (uncached_input, cached_input, output) matching empirical ratios."""
    tot = max(0, int(total_tokens or 0))
    if tot <= 0:
        return 0, 0, 0
    r_in, r_ca = _catalog_bundle().fallback_split
    u_in, c_in = int(round(tot * r_in)), int(round(tot * r_ca))
    return u_in, c_in, max(0, tot - u_in - c_in)


def get_subscription_tiers(data_dir: Path | None = None) -> list[dict[str, Any]]:
    """Return normalized USD subscription tier definitions from the active model catalog."""
    from agy_nexus.tier_billing import get_subscription_tiers as _get_tiers
    return _get_tiers(data_dir, catalog=load_model_catalog(data_dir))


def build_billing_comparison(
    historical_cost_micros: int, forecast_cost_micros: int, *,
    window_days: int = 30, active_days: int = 1, active_profile: str = "ultra-20x",
    drift_status: dict[str, Any] | None = None,
    model_token_splits: dict[str, Any] | list[dict[str, Any]] | None = None,
    total_tokens: int | None = None, date_iso: str = "", bg_dir: Path | str | None = None,
    quota_info: dict[str, Any] | None = None, credits_purchased_usd: float = 0.0,
    effective_plan_cost_usd: float | None = None, api_metered_usd: float = 0.0,
) -> dict[str, Any]:
    """Compute Capacity-Aware Additive Subscription Billing comparison payload (USD-only)."""
    from agy_nexus.tier_billing import compute_tier_billing_comparison
    return compute_tier_billing_comparison(
        historical_cost_micros, forecast_cost_micros, window_days=window_days, active_days=active_days,
        active_profile=active_profile, drift_status=drift_status, model_token_splits=model_token_splits,
        total_tokens=total_tokens, date_iso=date_iso, bg_dir=bg_dir, quota_info=quota_info,
        credits_purchased_usd=credits_purchased_usd, effective_plan_cost_usd=effective_plan_cost_usd,
        api_metered_usd=api_metered_usd, catalog=load_model_catalog(),
    )


def format_usd(usd_or_micros: float | int, *, from_micros: bool = False) -> str:
    """Format USD amounts compactly for tables and ASCII columns."""
    val = (float(usd_or_micros or 0) / 1_000_000.0) if from_micros else float(usd_or_micros or 0.0)
    return f"${val:,.0f}" if val >= 1000.0 else (f"${val:.1f}" if val >= 10.0 else f"${val:.2f}")


def compute_fleet_cumulative_counts(
    full_conv_cache: dict[str, dict[str, Any]] | None,
    ledger: dict[str, Any] | None,
) -> tuple[int, int, int]:
    """Compute window-independent monotonic fleet-wide steps, tokens, and conversation count."""
    cache_src = full_conv_cache if isinstance(full_conv_cache, dict) else {}
    cum_steps = sum(int(v or 0) for cd in cache_src.values() if isinstance(cd, dict) for v in (cd.get("day_steps") or {}).values())
    cum_tokens = sum(int(v or 0) for cd in cache_src.values() if isinstance(cd, dict) for v in (cd.get("day_tokens") or {}).values())
    sess_cnt = len(cache_src)
    for cid, entry in ((ledger or {}).get("conversations") or {}).items():
        if cid in cache_src or not isinstance(entry, dict):
            continue
        vals = [mv for dm in (entry.get("by_date_model") or {}).values() if isinstance(dm, dict) for mv in dm.values() if isinstance(mv, dict)]
        e_st, e_tk = sum(int(mv.get("steps") or 0) for mv in vals), sum(int(mv.get("tokens") or 0) for mv in vals)
        cum_steps, cum_tokens = cum_steps + e_st, cum_tokens + e_tk
        if e_st > 0 or e_tk > 0:
            sess_cnt += 1
    return cum_steps, cum_tokens, sess_cnt


def build_calibrator_and_sync_billing(
    *, agg: dict[str, Any], tbl: dict[str, Any], quota_info: dict[str, Any], billing_cmp: dict[str, Any],
    base_data: Path | None, config_dir: Path | None, bg_dir: Path, today: date, end_d: date, e_iso: str, target_pid: str,
    full_conv_cache: dict[str, dict[str, Any]] | None = None, ledger: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Build usage calibrator summary (read-only for closed/filtered windows) and sync billing rate fields."""
    from agy_nexus.usage_calibrator import build_usage_calibrator_summary

    session_rows = [
        {"session_id": cid, "steps": int(st.get("win_steps") or 0), "tokens": int(st.get("win_tokens") or 0),
         "touched_files": st.get("win_touched_files", 0), "diff_lines": st.get("win_diff_lines", 0)}
        for cid, st in (agg.get("root_sess_stats") or {}).items()
        if int(st.get("win_steps") or 0) > 0 or int(st.get("win_tokens") or 0) > 0
    ]
    is_live_window = (today <= end_d) and not bool(target_pid)
    model_rows = tbl["model_comp"]
    has_fleet = full_conv_cache is not None or ledger is not None
    fleet_cum_steps, fleet_cum_tokens, fleet_sess_count = compute_fleet_cumulative_counts(full_conv_cache, ledger) if has_fleet else (None, None, None)
    cal_summary = build_usage_calibrator_summary(
        data_dir=base_data, config_dir=config_dir, bg_dir=bg_dir, quota_and_pools=quota_info,
        model_usage_vs_target=model_rows, model_token_splits=model_rows, session_rows=session_rows,
        promo_usd=billing_cmp["historical_usd"], total_steps=tbl["win_steps_sum"], total_tokens=tbl["win_tokens_sum"],
        cumulative_steps=fleet_cum_steps, cumulative_tokens=fleet_cum_tokens, session_count=fleet_sess_count, rework_summary=agg.get("rework_summary"),
        today_iso=today.isoformat(), date_iso=e_iso, record_snapshot=is_live_window, emit_relay_notices=is_live_window,
    )
    rate_cmp = cal_summary.get("standard_rate_comparison") or {}
    cur_u = float(billing_cmp.get("current_usage_usd") or billing_cmp.get("historical_usd") or 0.0)
    raw_ret = billing_cmp.get("api_retail_equivalent_usd")
    eff_ret = round(float(raw_ret if raw_ret is not None else cur_u), 2)
    if rate_cmp.get("standard_usd", 0.0) > 0 or rate_cmp.get("total_tokens", 0) > 0:
        for k in ("promo_usd", "standard_usd", "standard_delta_usd", "standard_delta_pct", "tokens_per_standard_dollar"):
            if k in rate_cmp:
                billing_cmp[k] = rate_cmp[k]
        std_u = float(billing_cmp.get("standard_usd") or 0.0)
        api_m = float(billing_cmp.get("api_metered_usd") or 0.0)
        billing_cmp["est_api_only_usd"] = round(max(cur_u, std_u) + api_m, 2)
        billing_cmp["net_savings_usd"] = round(billing_cmp["est_api_only_usd"] - float(billing_cmp.get("actual_spend_usd") or 0.0), 2)
    billing_cmp["est_api_retail_usd"] = billing_cmp["api_retail_equivalent_usd"] = eff_ret
    if isinstance(rate_cmp, dict):
        rate_cmp["est_api_retail_usd"] = rate_cmp["api_retail_equivalent_usd"] = eff_ret
    return cal_summary
