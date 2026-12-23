#!/usr/bin/env python3
"""agy_nexus.usage_calibrator — Rate Comparison, Fleet Session Metrics, Quota Calibration & Alerts."""
from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, timezone
import inspect, json, math, re, threading, time
from pathlib import Path
from typing import Any, Callable, Iterator

import agy_nexus.config as cfg
from agy_nexus.file_lock import LOCK_EX, LOCK_SH, LOCK_UN, flock
from agy_nexus.handoff_queue_store import _strip_ws_uri, _write_mode_600
from agy_nexus.inventory import parse_markdown_frontmatter
from agy_nexus.ls_quota_probe import parse_utc_epoch
from agy_nexus.model_pricing import classify_model_key, classify_model_key_status, compute_step_cost_micros, get_canonical_model_keys, get_model_specs_map, resolve_rate_epoch, split_estimated_tokens
from agy_nexus.quota_burndown import WINDOW_SECONDS, merge_burndown_observations
from agy_nexus.quota_history import detect_bucket_boundary
from agy_nexus.relay_schema import MAX_PROSE_CHARS, MAX_SUMMARY_CHARS
import agy_nexus.relay_store as relay_store
from agy_nexus.stats_aggregator import load_agent_role_specs

MAX_CALIBRATION_SAMPLES, MAX_STATE_BYTES = 64, 262_144
CALIBRATOR_FILENAME, CALIBRATOR_STATE_FILENAME = "quota_calibrator.json", "calibrator_state.json"
_RELAY_CFG_LOCK = threading.Lock()
_PROSE_EXT_RE = re.compile(r"(?<![0-9])\.[A-Za-z][A-Za-z0-9]{0,15}\b|\.[0-9]*[A-Za-z][A-Za-z0-9]{0,15}\b")
_VER_DOT_RE = re.compile(r"\b(\d+)\.(\d+)\b(?!%)")
_REWORK_KEYS: tuple[str, ...] = ("edit_ops", "unique_files_edited", "rework_loops", "read_bytes", "failed_tool_steps", "gross_edited_lines")
MODEL_SUNSET_SCHEDULE: dict[str, dict[str, Any]] = {
    "flash_3_8": {"sunset_date": "2026-11-30", "effective_date": "2026-12-01", "replacements": ["hydrogen"], "label": "Gemini 3.8 Flash"},
    "argon": {"sunset_date": "2026-11-30", "effective_date": "2026-12-01", "replacements": ["carbon", "neon"], "label": "Gemini 4 Argon"},
    "gpt_oss_120b": {"sunset_date": "2026-11-30", "effective_date": "2026-12-01", "replacements": ["claude_sonnet_5_5"], "label": "GPT-OSS 120B"},
}
_WINDOW_SOURCES: tuple[tuple[str, str, str], ...] = (
    ("google.5h", "google", "bucket_5h"), ("google.weekly", "google", "bucket_weekly"),
    ("partner.5h", "partner", "bucket_5h"), ("partner.weekly", "partner", "bucket_weekly"),
)

def _sf(val: Any, default: float | None = 0.0) -> float | None:
    if isinstance(val, bool) or val is None: return default
    try: return num if math.isfinite(num := float(val)) else default
    except (TypeError, ValueError, OverflowError): return default

def _si(val: Any, default: int = 0) -> int:
    return int(n) if (n := _sf(val, None)) is not None else default

def _parse_date(raw: Any, fallback: date | None = None) -> date:
    try: return date.fromisoformat(str(raw or "").strip()[:10])
    except ValueError: return fallback or datetime.now(timezone.utc).date()

@contextmanager
def _locked_json_file(path: Path, default_factory: Callable[[], dict[str, Any]], *, write: bool = True) -> Iterator[tuple[dict[str, Any], dict[str, bool]]]:
    state = {"save": False}
    if not write and not path.is_file():
        yield default_factory(), state; return
    path.parent.mkdir(parents=True, exist_ok=True)
    with (path.parent / f".{path.name}.lock").open("a+", encoding="utf-8") as lf:
        flock(lf.fileno(), LOCK_EX if write else LOCK_SH)
        try:
            doc = default_factory()
            if path.is_file() and not path.is_symlink() and path.stat().st_size <= MAX_STATE_BYTES:
                try:
                    if isinstance((ld := json.loads(path.read_text(encoding="utf-8", errors="replace"))), dict): doc = ld
                except Exception: pass
            yield doc, state
            if write and state["save"]: _write_mode_600(path, json.dumps(doc, indent=2, ensure_ascii=False) + "\n")
        finally:
            flock(lf.fileno(), LOCK_UN)

def _extract_token_row(mk_raw: str, val: Any, default_date: str) -> dict[str, Any] | None:
    mk = classify_model_key(mk_raw)
    if isinstance(val, (int, float)) and not isinstance(val, bool):
        tok = max(0, _si(val)); u_in, c_in, out_t = split_estimated_tokens(tok)
        return {"model_key": mk, "date_iso": default_date, "tokens": tok, "u_in": u_in, "c_in": c_in, "out_t": out_t, "pm": None, "sm": None}
    if isinstance(val, (list, tuple)) and len(val) >= 3:
        u_in, c_in, out_t = max(0, _si(val[0])), max(0, _si(val[1])), max(0, _si(val[2]))
        return {"model_key": mk, "date_iso": default_date, "tokens": u_in + c_in + out_t, "u_in": u_in, "c_in": c_in, "out_t": out_t, "pm": None, "sm": None}
    if not isinstance(val, dict): return None
    u_in = max(0, _si(val.get("uncached_input_tokens") if val.get("uncached_input_tokens") is not None else val.get("input_tokens")))
    c_in = max(0, _si(val.get("cached_input_tokens") if val.get("cached_input_tokens") is not None else val.get("cache_read_tokens")))
    out_t = max(0, _si(val.get("output_tokens")))
    tok = max(0, _si(next((val.get(k) for k in ("tokens", "est_tokens", "total_tokens") if val.get(k) is not None), 0)))
    if (u_in + c_in + out_t) == 0 and tok > 0: u_in, c_in, out_t = split_estimated_tokens(tok)
    elif tok == 0: tok = u_in + c_in + out_t
    p_mic = next((val.get(k) for k in ("cost_usd_micros", "promo_cost_micros") if val.get(k) is not None), None)
    s_mic = next((val.get(k) for k in ("forecast_cost_micros", "standard_cost_micros") if val.get(k) is not None), None)
    return {"model_key": mk, "date_iso": str(val.get("date_iso") or val.get("date") or default_date)[:10], "tokens": tok, "u_in": u_in, "c_in": c_in, "out_t": out_t, "pm": _si(p_mic) if p_mic is not None else None, "sm": _si(s_mic) if s_mic is not None else None}

def _collect_rate_rows(model_token_splits: Any, daily_records: Any, default_date: str) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for src in (model_token_splits, daily_records):
        if isinstance(src, list):
            rows.extend(r for it in src if isinstance(it, dict) and (r := _extract_token_row(str(it.get("model_key") or it.get("model") or "hydrogen"), it, default_date)))
        elif isinstance(src, dict):
            for k, v in src.items():
                if src is daily_records and isinstance(v, dict) and not any(f in v for f in ("model_key", "model", "tokens", "est_tokens", "uncached_input_tokens")):
                    rows.extend(r for mk, mv in v.items() if (r := _extract_token_row(str(mk), mv, str(k)[:10] or default_date)))
                elif (r := _extract_token_row(str((v.get("model_key") or v.get("model") or "hydrogen") if (src is daily_records and isinstance(v, dict)) else k), {**v, "date_iso": str(k)[:10] or default_date} if (src is daily_records and isinstance(v, dict)) else v, default_date)):
                    rows.append(r)
    return rows

def compute_standard_rate_comparison(
    model_token_splits: dict[str, Any] | list[dict[str, Any]] | None = None, *, daily_records: dict[str, Any] | list[dict[str, Any]] | None = None,
    promo_usd: float | None = None, historical_usd: float | None = None, total_tokens: int | None = None,
    date_iso: str = "", default_model_key: str = "hydrogen", bg_dir: Path | str | None = None,
) -> dict[str, Any]:
    """Compare promotional/effective API cost against trailing standard advertised list rates."""
    eff_date, b_dir = (date_iso or datetime.now(timezone.utc).date().isoformat())[:10], (Path(bg_dir).expanduser() if bg_dir else None)
    eff_promo_in, rows = (promo_usd if promo_usd is not None else historical_usd), _collect_rate_rows(model_token_splits, daily_records, eff_date)
    promo_micros = std_micros = rec_tokens = 0
    for r in rows:
        mk, d_iso, u_in, c_in, out_t = r["model_key"], r["date_iso"], r["u_in"], r["c_in"], r["out_t"]
        _ = resolve_rate_epoch(mk, d_iso, forecast=False, bg_dir=b_dir), resolve_rate_epoch(mk, d_iso, forecast=True, bg_dir=b_dir)
        promo_micros += r["pm"] if r["pm"] is not None else compute_step_cost_micros(mk, d_iso, u_in, c_in, out_t, forecast=False, bg_dir=b_dir)
        std_micros += r["sm"] if r["sm"] is not None else compute_step_cost_micros(mk, d_iso, u_in, c_in, out_t, forecast=True, bg_dir=b_dir)
        rec_tokens += r["tokens"]
    eff_tokens = max(0, int(tok_f)) if (tok_f := _sf(total_tokens, None)) is not None else rec_tokens
    if not rows and eff_tokens > 0:
        u_in, c_in, out_t = split_estimated_tokens(eff_tokens); mk = classify_model_key(default_model_key)
        promo_micros, std_micros = compute_step_cost_micros(mk, eff_date, u_in, c_in, out_t, forecast=False, bg_dir=b_dir), compute_step_cost_micros(mk, eff_date, u_in, c_in, out_t, forecast=True, bg_dir=b_dir)
    promo_in_f = _sf(eff_promo_in, None)
    out_promo = round(max(0.0, promo_in_f), 2) if promo_in_f is not None else round(promo_micros / 1_000_000.0, 2)
    out_std = max(out_promo, round(std_micros / 1_000_000.0, 2)) if (not rows and promo_in_f is not None) else round(std_micros / 1_000_000.0, 2)
    delta_usd = round(out_std - out_promo, 2)
    return {
        "promo_usd": out_promo, "standard_usd": out_std, "standard_delta_usd": delta_usd,
        "standard_delta_pct": round((delta_usd / out_promo) * 100.0, 1) if out_promo > 0 else 0.0,
        "tokens_per_standard_dollar": round(eff_tokens / out_std, 1) if out_std > 0 else 0.0, "total_tokens": eff_tokens, "rate_epoch_date": eff_date,
        "promo_cost_micros": int(round(out_promo * 1_000_000)) if (promo_in_f is not None and not rows) else promo_micros,
        "standard_cost_micros": std_micros if (rows or promo_in_f is None) else int(round(out_std * 1_000_000)),
    }

def _count_replace_diff_lines(target_text: str, replacement_text: str) -> int:
    if target_text == replacement_text: return 0
    tgt_l, rep_l = (target_text.splitlines() if target_text else []), (replacement_text.splitlines() if replacement_text else [])
    if not tgt_l: return len(rep_l)
    p, s, lim = 0, 0, min(len(tgt_l), len(rep_l))
    while p < lim and tgt_l[p] == rep_l[p]: p += 1
    while s < (lim - p) and tgt_l[-1 - s] == rep_l[-1 - s]: s += 1
    return max(1, (len(tgt_l) - p - s) + (len(rep_l) - p - s))

def extract_step_edit_metrics(step_obj: dict[str, Any]) -> tuple[list[str], int]:
    """Extract unique touched file paths and approximate diff lines from a JSONL step's tool_calls."""
    tcs = step_obj.get("tool_calls") if isinstance(step_obj, dict) else None
    if not isinstance(tcs, list) or not tcs: return [], 0
    touched, diff_lines = [], 0
    def _add_path(raw_p: Any) -> None:
        if (s := _strip_ws_uri(str(raw_p or ""))) and s not in touched: touched.append(s)
    for tc in (t for t in tcs if isinstance(t, dict)):
        name, raw_args = str(tc.get("name") or tc.get("tool") or "").strip().lower(), (tc.get("arguments") if tc.get("arguments") is not None else tc.get("args"))
        try: args: Any = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
        except Exception: args = {"patch": raw_args} if name in ("apply_patch", "patch_file") else {}
        if not isinstance(args, dict): continue
        for pk in ("TargetFile", "target_file", "path", "file_path", "filepath", "NotebookPath", "notebook_path"):
            if args.get(pk): _add_path(args[pk]); break
        if name in ("write_to_file", "create_file", "notebook_edit"):
            diff_lines += len(str(args.get("CodeContent") or args.get("code_content") or args.get("Content") or args.get("content") or args.get("text") or "").splitlines())
        elif name in ("replace_file_content", "edit_file", "multi_replace_file_content", "multi_edit"):
            chunks = (args.get("ReplacementChunks") or args.get("replacement_chunks") or args.get("chunks") or args.get("edits")) if "multi" in name else [args]
            for ch in (c for c in (chunks if isinstance(chunks, list) else []) if isinstance(c, dict)):
                diff_lines += _count_replace_diff_lines(str(ch.get("TargetContent") or ch.get("target_content") or ch.get("old_str") or ""), str(ch.get("ReplacementContent") or ch.get("replacement_content") or ch.get("new_str") or ch.get("content") or ""))
        elif name in ("apply_patch", "patch_file"):
            for line in str(args.get("patch") or args.get("PatchContent") or args.get("diff") or args.get("input") or "").splitlines():
                if line.startswith(("*** Update File:", "*** Add File:", "*** Delete File:")): _add_path(line.split(":", 1)[1])
                elif line.startswith("+++ ") and (p := line[4:].strip()) != "/dev/null": _add_path(p[2:] if p.startswith("b/") else p)
                elif not line.startswith(("--- ", "***")) and line.startswith(("+", "-")): diff_lines += 1
    return touched, diff_lines


def _extract_rework_summary(rows: list[dict[str, Any]], rework_summary: Any = None, agg: Any = None, stats_bundle: Any = None) -> dict[str, int] | None:
    cands = (rework_summary, stats_bundle.get("rework_summary") if isinstance(stats_bundle, dict) else None, stats_bundle.get("rework_counters") if isinstance(stats_bundle, dict) else None, agg.get("rework_summary") if isinstance(agg, dict) else None, agg.get("rework_counters") if isinstance(agg, dict) else None)
    if (src := next((c for c in cands if isinstance(c, dict) and any(k in c for k in _REWORK_KEYS)), None)) is not None:
        return {k: max(0, _si(src.get(k))) for k in _REWORK_KEYS}
    found, totals = False, {k: 0 for k in _REWORK_KEYS}
    for r in rows:
        if (sub := next((x for x in (r.get("rework_summary"), r.get("rework_counters"), r) if isinstance(x, dict) and any(k in x for k in _REWORK_KEYS)), None)) is not None:
            found = True
            for k in _REWORK_KEYS: totals[k] += max(0, _si(sub.get(k)))
    return totals if found else None

def compute_fleet_session_averages(
    session_rows: Any, *, total_steps: int | None = None, total_tokens: int | None = None,
    rework_summary: dict[str, Any] | None = None, agg: dict[str, Any] | None = None, stats_bundle: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Compute fleet per-session averages and optional rework metrics."""
    rows = [r for r in (session_rows or []) if isinstance(r, dict)]
    rw = _extract_rework_summary(rows, rework_summary, agg, stats_bundle)
    if not (cnt := len(rows)):
        out = {"sessions_count": 0, "total_steps": max(0, _si(total_steps)), "total_tokens": max(0, _si(total_tokens)), "total_touched_files": 0, "total_diff_lines": 0, "avg_steps": 0.0, "avg_tokens": 0.0, "avg_touched_files": 0.0, "avg_diff_lines": 0.0}
        return {**out, **rw, "rework_summary": dict(rw)} if rw is not None else out
    sum_steps, sum_tok, sum_files, sum_diff = 0, 0, 0, 0
    for r in rows:
        sum_steps += max(0, _si(next((r.get(k) for k in ("steps", "step_count", "window_steps", "total_steps") if r.get(k) is not None), 0)))
        sum_tok += max(0, _si(next((r.get(k) for k in ("tokens", "window_tokens", "total_tokens", "est_tokens") if r.get(k) is not None), 0)))
        tf = next((r.get(k) for k in ("touched_files_count", "touched_files", "files_touched") if r.get(k) is not None), 0)
        sum_files += len(tf) if isinstance(tf, (list, tuple, set)) else max(0, _si(tf))
        sum_diff += max(0, _si(next((r.get(k) for k in ("diff_lines", "approx_diff_lines", "edit_diff_lines") if r.get(k) is not None), 0)))
    eff_st, eff_tk = (max(0, _si(total_steps)) if total_steps is not None else sum_steps), (max(0, _si(total_tokens)) if total_tokens is not None else sum_tok)
    out = {
        "sessions_count": cnt, "total_steps": eff_st, "total_tokens": eff_tk, "total_touched_files": sum_files, "total_diff_lines": sum_diff,
        "avg_steps": round(eff_st / cnt, 1), "avg_tokens": round(eff_tk / cnt, 1), "avg_touched_files": round(sum_files / cnt, 1), "avg_diff_lines": round(sum_diff / cnt, 1),
    }
    return {**out, **rw, "rework_summary": dict(rw)} if rw is not None else out

def _extract_bucket_metrics(bucket: Any, *, win_key: str = "", now_ep: float | None = None) -> dict[str, Any]:
    if not isinstance(bucket, dict):
        return {"remaining_pct": None, "used_pct": None, "elapsed_pct": 0.0, "elapsed_hours": 0.0, "reset_time": "", "reset_epoch": None, "has_active_reset": False, "standby": False}
    rem, used = _sf(bucket.get("remaining_pct"), None), _sf(bucket.get("used_pct"), None)
    if rem is None:
        rem = max(0.0, min(100.0, 100.0 - used)) if used is not None else (max(0.0, min(100.0, rf * 100.0)) if (rf := _sf(bucket.get("remaining_fraction"), None)) is not None else None)
    used, has_flag = (max(0.0, min(100.0, 100.0 - rem)) if (used is None and rem is not None) else used), bucket.get("has_active_reset")
    rt = "" if has_flag is False else str(bucket.get("reset_time") or bucket.get("resetTime") or "").strip()
    rt_ep = None if has_flag is False else (_sf(bucket.get("reset_epoch"), None) or (parse_utc_epoch(rt) if rt else None))
    has_reset = bool(has_flag) if isinstance(has_flag, bool) else (rt_ep is not None or bool(rt))
    standby = bool(rem is not None and rem >= 99.9 and not has_reset)
    raw_el, raw_eh, win_sec = _sf(bucket.get("elapsed_pct"), None), _sf(bucket.get("elapsed_hours"), None), float(WINDOW_SECONDS["7d" if "weekly" in win_key else "5h"])
    win_h = win_sec / 3600.0
    if standby: el_pct, el_h = 0.0, 0.0
    elif rt_ep is not None and now_ep is not None and raw_el is None and raw_eh is None:
        rem_sec = max(0.0, min(win_sec, rt_ep - now_ep))
        el_pct, el_h = max(0.0, min(100.0, (1.0 - rem_sec / win_sec) * 100.0)), round(max(0.0, min(win_h, (win_sec - rem_sec) / 3600.0)), 4)
    else:
        el_pct = max(0.0, min(100.0, raw_el if raw_el is not None else ((raw_eh / win_h) * 100.0 if raw_eh is not None else 0.0)))
        el_h = round(max(0.0, min(win_h, raw_eh if raw_eh is not None else (el_pct / 100.0) * win_h)), 4)
    return {"remaining_pct": rem, "used_pct": used, "elapsed_pct": el_pct, "elapsed_hours": el_h, "reset_time": rt, "reset_epoch": rt_ep, "has_active_reset": has_reset, "standby": standby}

def _extract_all_windows(quota_and_pools: dict[str, Any] | None, *, now_ep: float | None = None) -> dict[str, dict[str, Any]]:
    pools = (quota_and_pools or {}).get("pools") or {}
    by_pool = {"google": pools.get("google") or {}, "partner": pools.get("claude") or pools.get("partner") or {}}
    return {w_key: _extract_bucket_metrics((by_pool.get(pk) or {}).get(bk), win_key=w_key, now_ep=now_ep) for w_key, pk, bk in _WINDOW_SOURCES}

def _mask_obs(pts: list[dict[str, Any]], max_h: float, max_pct: float, win_h: float) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for pt in pts:
        ep, eh = _sf(pt.get("elapsed_pct"), None), _sf(pt.get("elapsed_hours"), None)
        eh = (ep / 100.0) * win_h if (eh is None and ep is not None) else eh
        if (ep is None or ep <= max_pct + 1e-6) and (eh is None or eh <= max_h + 1e-6): out.append(pt)
    return out

def _record_burn_delta(
    win_doc: dict[str, Any], samples: list[dict[str, Any]], obs_list: list[dict[str, Any]], baseline: dict[str, Any],
    obs_pt: dict[str, Any], new_base: dict[str, Any], prev_rem: float, curr_rem: float, cum_steps: int, cum_tokens: int, sess_cnt: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    burn, steps_d, sess_d = prev_rem - curr_rem, max(0, cum_steps - _si(baseline.get("cumulative_steps"))), max(0, sess_cnt - _si(baseline.get("session_count")))
    burn_r = round(burn, 3)
    samples = (samples + [{**obs_pt, "burn_pct": burn_r, "steps_delta": steps_d, "tokens_delta": max(0, cum_tokens - _si(baseline.get("cumulative_tokens"))), "session_delta": sess_d}])[-MAX_CALIBRATION_SAMPLES:]
    win_doc["samples"], win_doc["baseline"] = samples, {**new_base, "opened_by_early_refill": bool(baseline.get("opened_by_early_refill", False))}
    win_doc["cycle_delta_used"] = round((_sf(win_doc.get("cycle_delta_used"), 0.0) or 0.0) + burn, 4)
    win_doc["last_delta_pct"] = burn_r
    return samples, obs_list + [obs_pt]

def _update_window_calibration(
    win_doc: dict[str, Any], cur: dict[str, Any], *, cum_steps: int, cum_tokens: int, sess_cnt: int, now_ep: float, record_snapshot: bool, win_key: str = "5h",
) -> tuple[dict[str, Any], bool, bool]:
    curr_rem, samples = cur["remaining_pct"], [s for s in (win_doc.get("samples") or []) if isinstance(s, dict)]
    obs_list = [o for o in (win_doc.get("observations") or []) if isinstance(o, dict)]
    baseline = win_doc.get("baseline") if isinstance(win_doc.get("baseline"), dict) else None
    win_h, rec_d, res_d, el_pct, el_h = float(WINDOW_SECONDS["7d" if "weekly" in win_key else "5h"]) / 3600.0, False, False, round(cur["elapsed_pct"], 2), round(cur["elapsed_hours"], 4)
    if record_snapshot and curr_rem is not None:
        obs_pt = {"ts": round(now_ep, 3), "elapsed_hours": el_h, "elapsed_pct": el_pct, "remaining_pct": round(curr_rem, 3), "used_pct": round(max(0.0, 100.0 - curr_rem), 3), "reset_time": cur["reset_time"], "reset_epoch": cur["reset_epoch"], "has_active_reset": cur["has_active_reset"]}
        new_base = {**obs_pt, "cumulative_steps": cum_steps, "cumulative_tokens": cum_tokens, "session_count": sess_cnt, "recorded_epoch": obs_pt["ts"], "standby": cur["standby"]}
        prev_rem = _sf(baseline.get("remaining_pct"), None) if baseline is not None else None
        if prev_rem is None:
            win_doc["baseline"], obs_list, win_doc["cycle_delta_used"], win_doc["early_refill"], win_doc["last_delta_pct"] = new_base, ([] if cur["standby"] else [obs_pt]), 0.0, False, None
        else:
            bnd = detect_bucket_boundary(baseline, curr_rem, cur["reset_epoch"], curr_has_reset=cur["has_active_reset"], now_ts=now_ep)
            steps_reg = cum_steps < _si(baseline.get("cumulative_steps"))
            if cur["standby"] or bnd["boundary"] or steps_reg:
                is_early = bool(bnd["early_refill"]) and not cur["standby"]
                if bnd.get("closed_reason") in ("early_refill", "natural_reset") or (steps_reg and not cur["standby"]):
                    reason = str(bnd.get("closed_reason") or ("early_refill" if is_early else "step_reset"))
                    win_doc["closed_cycles"] = (list(win_doc.get("closed_cycles") or []) + [{**baseline, "closed_ts": round(now_ep, 3), "closed_reason": reason, "early_refill": is_early, "closed_elapsed_hours": el_h, "closed_elapsed_pct": el_pct}])[-MAX_CALIBRATION_SAMPLES:]
                    res_d = True
                win_doc["baseline"], obs_list, win_doc["cycle_delta_used"], win_doc["early_refill"] = {**new_base, "opened_by_early_refill": is_early}, ([] if cur["standby"] else [obs_pt]), 0.0, is_early
                if is_early:
                    win_doc["last_delta_pct"] = None
            elif prev_rem > curr_rem:
                samples, obs_list = _record_burn_delta(win_doc, samples, obs_list, baseline, obs_pt, new_base, prev_rem, curr_rem, cum_steps, cum_tokens, sess_cnt); rec_d = True
            elif not obs_list or abs(curr_rem - (_sf(obs_list[-1].get("remaining_pct"), curr_rem) or curr_rem)) >= 0.1 or abs(el_pct - (_sf(obs_list[-1].get("elapsed_pct"), el_pct) or el_pct)) >= 0.5 or abs(now_ep - (_sf(obs_list[-1].get("ts"), 0.0) or 0.0)) >= 300.0:
                obs_list = obs_list + [obs_pt]
        obs_list = [] if cur["standby"] else _mask_obs(obs_list, el_h, el_pct, win_h)[-MAX_CALIBRATION_SAMPLES:]
        win_doc["observations"] = obs_list

    obs_masked = [] if cur["standby"] else _mask_obs(obs_list, el_h, el_pct, win_h)
    obs_cnt, stored_delta = len(obs_masked), _sf(win_doc.get("cycle_delta_used"), None)
    delta_used = stored_delta if stored_delta is not None else (max(0.0, (_sf(obs_masked[0].get("remaining_pct"), curr_rem) or curr_rem) - curr_rem) if (obs_masked and curr_rem is not None) else 0.0)
    if stored_delta is None and delta_used <= 0 and len(samples) >= 1 and obs_cnt >= 2 and not win_doc.get("early_refill"):
        delta_used = sum(_sf(s.get("burn_pct"), 0.0) or 0.0 for s in samples)
    pace = round(max(0.0, r0 - r1) / ((t1 - t0) / 86400.0), 2) if (not cur["standby"] and obs_cnt >= 2 and delta_used > 0.0 and None not in (t0 := _sf(obs_masked[0].get("ts"), None), t1 := _sf(obs_masked[-1].get("ts"), None), r0 := _sf(obs_masked[0].get("remaining_pct"), None), r1 := _sf(obs_masked[-1].get("remaining_pct"), None)) and t1 > t0) else None
    if curr_rem is None: status, c_state = "UNINITIALIZED", "UNINITIALIZED"
    elif cur["standby"]: status, c_state = "STANDBY", "STANDBY"
    elif obs_cnt >= 2 and delta_used > 0.0 and len(samples) >= 1: status, c_state = "CALIBRATED", "ACTIVE"
    elif len(samples) == 0 and obs_cnt == 1 and not win_doc.get("early_refill") and not res_d: status, c_state = "AWAITING_DELTA", "COLD_START"
    else: status, c_state = "COLD_START", "COLD_START"
    last_delta = _sf(win_doc.get("last_delta_pct"), None)
    if last_delta is None and delta_used > 0.0 and samples:
        last_delta = _sf(samples[-1].get("burn_pct"), None)
    return {
        "remaining_pct": round(curr_rem, 1) if curr_rem is not None else None, "used_pct": round(cur["used_pct"], 1) if cur["used_pct"] is not None else None,
        "elapsed_hours": round(cur["elapsed_hours"], 3), "elapsed_pct": el_pct, "reset_time": cur["reset_time"] or None,
        "calibration_status": status, "cycle_state": c_state, "standby": cur["standby"], "cold_start": c_state == "COLD_START",
        "early_refill": bool(win_doc.get("early_refill", False)), "samples": len(samples), "delta_count": len(samples), "cycle_samples": obs_cnt,
        "last_delta_pct": round(last_delta, 3) if last_delta is not None else None, "active_pace_pct_per_day": pace,
    }, rec_d, res_d

def load_calibrator_store(data_dir: Path | str | None) -> dict[str, Any] | None:
    """Read persisted quota_calibrator.json safely without creating or mutating it."""
    if not data_dir or not (cal_path := Path(data_dir).expanduser() / CALIBRATOR_FILENAME).is_file(): return None
    try:
        with _locked_json_file(cal_path, lambda: {}, write=False) as (doc, _):
            return doc if isinstance(doc, dict) and isinstance(doc.get("windows"), dict) else None
    except OSError: return None

def merge_calibrator_burndown(snapshot: dict[str, Any] | None, data_dir: Path | str | None) -> dict[str, Any]:
    """Merge persisted calibrator window observations/samples into a snapshot burndown ring."""
    cal_doc = load_calibrator_store(data_dir)
    wins = cal_doc.get("windows") if isinstance(cal_doc, dict) else None
    return merge_burndown_observations(snapshot, cal_doc if isinstance(wins, dict) and any(isinstance(w, dict) and (w.get("observations") or w.get("samples") or w.get("baseline")) for w in wins.values()) else None)

def record_and_project_quota_deltas(
    data_dir: Path | str | None, quota_and_pools: dict[str, Any] | None, *, cumulative_steps: int, cumulative_tokens: int,
    session_count: int, avg_steps_per_session: float | None = None, now_ts: float | None = None, record_snapshot: bool = True,
) -> dict[str, Any]:
    """Record positive same-window LS quota burn deltas and report quota delta telemetry."""
    eff_now = n_ts if (n_ts := _sf(now_ts, None)) is not None else time.time()
    now_iso, win_inputs = datetime.fromtimestamp(eff_now, tz=timezone.utc).isoformat().replace("+00:00", "Z"), _extract_all_windows(quota_and_pools, now_ep=eff_now)
    eff_avg = avg_f if (avg_f := _sf(avg_steps_per_session, None)) is not None and avg_f > 0 else 0.0
    cum_st, cum_tk, sess_cnt = max(0, _si(cumulative_steps)), max(0, _si(cumulative_tokens)), max(0, _si(session_count))
    cal_path = Path(data_dir).expanduser() / CALIBRATOR_FILENAME if data_dir else None

    def _run_doc(doc: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], int, int]:
        doc_wins, out_wins, d_cnt, r_cnt = doc.setdefault("windows", {}), {}, 0, 0
        for w_key, pk, _ in _WINDOW_SOURCES:
            proj, rec_d, res_d = _update_window_calibration(doc_wins.setdefault(w_key, {"samples": []}), win_inputs[w_key], cum_steps=cum_st, cum_tokens=cum_tk, sess_cnt=sess_cnt, now_ep=eff_now, record_snapshot=record_snapshot, win_key=w_key)
            proj["pool"], proj["window"] = pk, ("weekly" if "weekly" in w_key else "5h")
            out_wins[w_key], d_cnt, r_cnt = proj, d_cnt + int(rec_d), r_cnt + int(res_d)
        doc["schema_version"], doc["updated_at"], doc["updated_epoch"] = 1, now_iso, round(eff_now, 3)
        return out_wins, d_cnt, r_cnt

    out_wins = None
    if cal_path is not None:
        try:
            with _locked_json_file(cal_path, lambda: {"schema_version": 1, "windows": {}}, write=record_snapshot) as (doc, state):
                out_wins, d_cnt, r_cnt = _run_doc(doc); state["save"] = bool(record_snapshot)
        except OSError:
            out_wins = None
    if out_wins is None:
        out_wins, d_cnt, r_cnt = _run_doc({"schema_version": 1, "windows": {}})
    sts = {w["calibration_status"] for w in out_wins.values()}
    top_st = next((s for s in ("CALIBRATED", "AWAITING_DELTA", "COLD_START", "STANDBY") if s in sts), "UNINITIALIZED")
    tot_deltas = sum(int(w.get("delta_count") or 0) for w in out_wins.values())
    return {"schema_version": 1, "calibration_status": top_st, "avg_steps_per_session": round(eff_avg, 1), "recorded_at": now_iso, "deltas_recorded": d_cnt, "delta_count": tot_deltas, "resets_detected": r_cnt, "windows": out_wins}

def _load_active_agent_targets(config_dir: Path | str | None, agent_specs: Any) -> dict[str, list[str]]:
    def _parse_tgt(raw_t: Any, stem: str) -> list[str]:
        return list(dict.fromkeys(mk for p in str(raw_t or "").split("/") if p.strip() for mk, ok in (classify_model_key_status(p.strip(), stem),) if ok))
    by_model: dict[str, list[str]] = {}
    if isinstance(agent_specs, dict): items = [(k, v) for k, v in agent_specs.items() if isinstance(v, dict)]
    elif isinstance(agent_specs, list): items = [(str(v.get("name") or v.get("role") or ""), v) for v in agent_specs if isinstance(v, dict)]
    elif config_dir is None or Path(config_dir).expanduser().resolve() == cfg.AGY_CONFIG_DIR.resolve():
        items = list(load_agent_role_specs(Path(config_dir).expanduser() if config_dir else cfg.AGY_CONFIG_DIR).items())
    else:
        ag_dir, items = Path(config_dir).expanduser() / "agents", []
        for md in (sorted(ag_dir.glob("*.md")) if ag_dir.is_dir() else []):
            if md.name.lower() != "readme.md":
                try: fm, _ = parse_markdown_frontmatter(md.read_text(encoding="utf-8", errors="replace")); items.append((str(fm.get("name") or md.stem).strip().lower(), {"intended_model_keys": _parse_tgt(fm.get("targetModel"), md.stem)}))
                except OSError: pass
    seen: set[str] = set()
    for role_name, spec in items:
        if (r_clean := str(role_name or "").strip().lower()) and r_clean not in seen:
            seen.add(r_clean)
            for mk in dict.fromkeys(list(spec.get("intended_model_keys") or []) or _parse_tgt(spec.get("targetModel"), r_clean)): by_model.setdefault(mk, []).append(r_clean)
    return {k: sorted(v) for k, v in by_model.items()}

def _check_shift_partner_alert(quota_and_pools: dict[str, Any] | None, today_d: date) -> dict[str, Any] | None:
    wins = _extract_all_windows(quota_and_pools)
    gw, pw = wins["google.weekly"], wins["partner.weekly"]
    g_rem, g_used, p_rem = gw["remaining_pct"], gw["used_pct"], pw["remaining_pct"]
    if None in (g_rem, g_used, p_rem) or not (((runway := (100.0 - g_used) / max(100.0 - gw["elapsed_pct"], 1.0)) < 0.70 or g_rem < 35.0) and p_rem >= 50.0): return None
    rt_tag = gw["reset_time"][:10] if gw["reset_time"] else (datetime.fromtimestamp(gw["reset_epoch"], tz=timezone.utc).date().isoformat() if gw["reset_epoch"] is not None else today_d.isoformat())
    return {"code": "SHIFT_PARTNER", "severity": "HIGH" if (g_rem < 15.0 or runway < 0.45) else "WARNING", "title": "Shift workload toward Partner pool", "summary": f"Google weekly {g_rem:.0f}% left vs Partner {p_rem:.0f}% — shift tasks"[:MAX_SUMMARY_CHARS], "recommended_action": f"Google weekly remaining is {g_rem:.1f}% with runway ratio {runway:.2f} while Partner weekly remaining is {p_rem:.1f}%. Route eligible work to Claude Sonnet.", "affected_models": [mk for mk, sp in get_model_specs_map().items() if str(sp.get("pool_key")) == "google"], "replacements": ["claude_sonnet_5_5", "claude_opus_5_5"], "runway_ratio": round(runway, 3), "cycle_key": f"google_wk:{rt_tag}"}

def _extract_post_sunset_usage_models(model_usage_vs_target: Any, daily_records: Any, today_d: date) -> set[str]:
    """Resolve sunset-scheduled model keys with active usage (or post-effective-date usage once retired)."""
    canonical, row_has_tot, row_has_cnt, row_ps_calls, row_last_dt = set(get_canonical_model_keys()), set(), set(), {}, {}
    for r in (model_usage_vs_target if isinstance(model_usage_vs_target, list) else ()):
        if not isinstance(r, dict) or (mk := str(r.get("model_key") or "").strip().lower()) not in canonical: continue
        if any(r.get(k) is not None for k in ("actual_calls", "steps", "est_tokens", "tokens")): row_has_cnt.add(mk)
        if _si(r.get("actual_calls") if r.get("actual_calls") is not None else r.get("steps")) > 0 or _si(r.get("est_tokens") if r.get("est_tokens") is not None else r.get("tokens")) > 0: row_has_tot.add(mk)
        if r.get("post_sunset_calls") is not None: row_ps_calls[mk] = row_ps_calls.get(mk, 0) + _si(r.get("post_sunset_calls"))
        if (ld := str(r.get("last_call_date") or r.get("last_used_date") or "").strip()[:10]) and ld > row_last_dt.get(mk, ""): row_last_dt[mk] = ld
    daily_hits: dict[str, list[str]] = {}
    def _add_daily(d_raw: Any, mk_raw: Any, mv: Any) -> None:
        if len(d_s := str(d_raw or "").strip()[:10]) != 10 or d_s[4] != "-": return
        mk_s = str(mk_raw or "").strip().lower()
        if (mk := mk_s if mk_s in canonical else classify_model_key(mk_s)) not in canonical: return
        if (_si(next((mv.get(fk) for fk in ("actual_calls", "calls", "steps", "est_tokens", "tokens") if mv.get(fk) is not None), 0)) if isinstance(mv, dict) else _si(mv)) > 0: daily_hits.setdefault(mk, []).append(d_s)
    if isinstance(daily_records, dict):
        for k, v in daily_records.items():
            if isinstance(v, dict):
                is_dt = len(str(k).strip()) >= 10 and str(k).strip()[4:5] == "-"
                for k2, mv in v.items(): _add_daily(k if is_dt else k2, k2 if is_dt else k, mv)
    elif isinstance(daily_records, list):
        for it in daily_records:
            if isinstance(it, dict): _add_daily(it.get("date_iso") or it.get("date"), it.get("model_key") or it.get("model"), it)
    usage_models: set[str] = set()
    for mk, spec in MODEL_SUNSET_SCHEDULE.items():
        eff_str = str(spec.get("effective_date") or spec["sunset_date"])[:10]
        if today_d < _parse_date(eff_str, _parse_date(spec["sunset_date"], today_d)): used = (mk in row_has_tot) or bool(daily_hits.get(mk))
        elif mk in row_ps_calls: used = row_ps_calls[mk] > 0
        elif mk in row_last_dt: used = ((mk in row_has_tot) or (mk not in row_has_cnt)) and (row_last_dt[mk] >= eff_str)
        elif daily_records is not None: used = any(ds >= eff_str for ds in daily_hits.get(mk, ()))
        else: used = mk in row_has_tot
        if used: usage_models.add(mk)
    return usage_models

def _check_model_sunset_alerts(*, today_d: date, agent_targets: dict[str, list[str]], ls_configs: list[dict[str, Any]] | None, model_usage_vs_target: Any, daily_records: Any = None) -> list[dict[str, Any]]:
    canonical, ls_models = set(get_canonical_model_keys()), set()
    for c in (c for c in (ls_configs or []) if isinstance(c, dict)):
        if (mk_ex := str(c.get("model_key") or "").strip().lower()) in canonical: ls_models.add(mk_ex)
        elif (pair := classify_model_key_status(str((c.get("modelOrAlias") or {}).get("model") or c.get("label") or "").strip(), str(c.get("label") or "")))[1]: ls_models.add(pair[0])
    usage_models, specs_map, alerts = _extract_post_sunset_usage_models(model_usage_vs_target, daily_records, today_d), get_model_specs_map(), []
    for mk, spec in MODEL_SUNSET_SCHEDULE.items():
        days_until = (_parse_date(spec["sunset_date"], today_d) - today_d).days
        agents, in_ls, has_usage = agent_targets.get(mk, []), mk in ls_models, mk in usage_models
        if days_until <= 30 and (agents or in_ls or has_usage):
            reps, lbl, eff_date = list(spec["replacements"]), str(spec["label"]), str(spec.get("effective_date") or spec["sunset_date"])
            rep_lbls = ", ".join(str((specs_map.get(r) or {}).get("label") or r) for r in reps)
            timing = "retired" if days_until < 0 else (f"sunsets in {days_until}d" if days_until > 0 else "sunsets today")
            verb = f"retired on {eff_date} (after {spec['sunset_date']} sunset)" if days_until < 0 else f"reaches scheduled sunset on {spec['sunset_date']}"
            alerts.append({"code": "MODEL_SUNSET", "severity": "HIGH" if days_until <= 3 else "WARNING", "title": f"Model sunset notice for {lbl}", "summary": f"{lbl} {timing} ({spec['sunset_date']}) -> {rep_lbls}"[:MAX_SUMMARY_CHARS], "recommended_action": f"Model {lbl} {verb} and remains active in {('agents ' + ', '.join(agents)) if agents else 'active config or usage'}. Migrate targets to {rep_lbls}.", "affected_models": [mk], "affected_agents": agents, "replacements": reps, "sunset_date": spec["sunset_date"], "days_until": days_until, "sources": [s for s, f in (("agents", bool(agents)), ("ls_configs", in_ls), ("usage", has_usage)) if f], "cycle_key": f"{mk}:{spec['sunset_date']}"})
    return alerts

def evaluate_calibrator_alerts(quota_and_pools: dict[str, Any] | None = None, *, today_iso: str | None = None, config_dir: Path | str | None = None, agent_specs: dict[str, Any] | list[dict[str, Any]] | None = None, ls_configs: list[dict[str, Any]] | None = None, model_usage_vs_target: Any = None, daily_records: Any = None) -> list[dict[str, Any]]:
    """Evaluate pool-conservation SHIFT_PARTNER and MODEL_SUNSET_SCHEDULE alerts."""
    today_d = _parse_date(today_iso)
    alerts = [a for a in [_check_shift_partner_alert(quota_and_pools, today_d)] if a is not None] + _check_model_sunset_alerts(today_d=today_d, agent_targets=_load_active_agent_targets(config_dir, agent_specs), ls_configs=ls_configs, model_usage_vs_target=model_usage_vs_target, daily_records=daily_records)
    for al in alerts:
        if not str(al.get("cycle_key") or "").strip(): al["cycle_key"] = str(al.get("reset_time") or al.get("sunset_date") or today_d.isoformat())
    return alerts

def _sanitize_relay_prose(text: str) -> str:
    clean = _VER_DOT_RE.sub(r"\1-\2", str(text or "").replace("```", "").replace("~~~", "").replace("/", " ").replace("\\", " "))
    out = re.sub(r"\s+", " ", _PROSE_EXT_RE.sub(lambda m: m.group(0).replace(".", " "), clean)).strip() or "Quota calibration notice triggered."
    return out if len(out) <= MAX_PROSE_CHARS else (out[: MAX_PROSE_CHARS - 3].rstrip() + "...")

def _post_relay_safe(*, summary: str, what_and_why: str, config_dir: Path | None, data_dir: Path, now_ts: float) -> dict[str, Any]:
    kwargs: dict[str, Any] = {"caller_project": "agy-nexus-mcp", "kind": "FYI", "area": "quota", "summary": summary, "affects": ["mcp"], "what_and_why": what_and_why, "now_ts": now_ts, "config_dir": config_dir}
    try:
        sig = inspect.signature(relay_store.post_relay_message)
        if "data_dir" in sig.parameters or any(p.kind == inspect.Parameter.VAR_KEYWORD for p in sig.parameters.values()): return relay_store.post_relay_message(**kwargs, data_dir=data_dir)
        with _RELAY_CFG_LOCK:
            prev, cfg.AGY_DATA_DIR = cfg.AGY_DATA_DIR, data_dir
            try: return relay_store.post_relay_message(**kwargs)
            finally: cfg.AGY_DATA_DIR = prev
    except Exception as exc: return {"ok": False, "status": "RELAY_ERROR", "error": str(exc)}

def maybe_emit_calibrator_relay_notices(
    data_dir: Path | str | None, alerts: list[dict[str, Any]] | None, *, config_dir: Path | str | None = None, now_ts: float | None = None
) -> dict[str, Any]:
    """Emit deduplicated Relay Room FYI notices per (code, cycle_key) when data_dir exists and alerts non-empty."""
    if not data_dir or not alerts or not (d_dir := Path(data_dir).expanduser()).is_dir():
        return {"ok": True, "emitted_count": 0, "skipped_duplicate_count": 0, "error_count": 0, "emitted": [], "errors": []}
    eff_now, c_dir, emitted, errors, skipped = (n_ts if (n_ts := _sf(now_ts, None)) is not None else time.time()), (Path(config_dir).expanduser() if config_dir else None), [], [], 0
    try:
        with _locked_json_file(d_dir / CALIBRATOR_STATE_FILENAME, lambda: {"schema_version": 1, "emitted": {}}, write=True) as (doc, state):
            seen = doc.setdefault("emitted", {})
            for al in alerts:
                if not isinstance(al, dict) or not (code := str(al.get("code") or "").strip()) or not (ckey := str(al.get("cycle_key") or "").strip()): continue
                if (dedupe_k := f"{code}|{ckey}") in seen: skipped += 1; continue
                s_raw = re.sub(r"\s+", " ", str(al.get("summary") or al.get("title") or code)).strip() or "Quota calibrator notice"
                summary = s_raw if len(s_raw) <= MAX_SUMMARY_CHARS else (s_raw[: MAX_SUMMARY_CHARS - 3].rstrip() + "...")
                res = _post_relay_safe(summary=summary, what_and_why=_sanitize_relay_prose(str(al.get("recommended_action") or al.get("summary") or code)), config_dir=c_dir, data_dir=d_dir, now_ts=eff_now)
                if isinstance(res, dict) and res.get("ok"):
                    msg_id = str(((res.get("message") or {}).get("id")) or "")
                    seen[dedupe_k] = {"code": code, "cycle_key": ckey, "relay_id": msg_id, "summary": summary, "emitted_epoch": round(eff_now, 3)}
                    state["save"] = True; emitted.append({"code": code, "cycle_key": ckey, "relay_id": msg_id, "summary": summary})
                else: errors.append({"code": code, "cycle_key": ckey, "error": str((res or {}).get("error") or (res or {}).get("status") or "post failed")})
    except OSError as exc: errors.append({"code": "STATE_IO", "cycle_key": "", "error": str(exc)})
    return {"ok": not errors or bool(emitted), "emitted_count": len(emitted), "skipped_duplicate_count": skipped, "error_count": len(errors), "emitted": emitted, "errors": errors}

def build_usage_calibrator_summary(
    *, data_dir: Path | str | None = None, config_dir: Path | str | None = None, bg_dir: Path | str | None = None,
    quota_and_pools: dict[str, Any] | None = None, model_usage_vs_target: Any = None, model_token_splits: Any = None,
    daily_records: Any = None, session_rows: list[dict[str, Any]] | None = None, ls_configs: list[dict[str, Any]] | None = None,
    promo_usd: float | None = None, total_steps: int | None = None, total_tokens: int | None = None,
    cumulative_steps: int | None = None, cumulative_tokens: int | None = None, session_count: int | None = None,
    rework_summary: dict[str, Any] | None = None, agg: dict[str, Any] | None = None, stats_bundle: dict[str, Any] | None = None,
    today_iso: str | None = None, now_ts: float | None = None, record_snapshot: bool = True, emit_relay_notices: bool = True, date_iso: str = "",
) -> dict[str, Any]:
    """Assemble standard rate comparison, fleet session averages, quota delta telemetry, alerts & relay notices."""
    rate_cmp = compute_standard_rate_comparison(model_token_splits if model_token_splits is not None else model_usage_vs_target, daily_records=daily_records, promo_usd=promo_usd, total_tokens=total_tokens, date_iso=date_iso, bg_dir=bg_dir)
    fleet_avg = compute_fleet_session_averages(session_rows or [], total_steps=total_steps, total_tokens=total_tokens, rework_summary=rework_summary, agg=agg, stats_bundle=stats_bundle)
    quota_proj = record_and_project_quota_deltas(data_dir, quota_and_pools, cumulative_steps=cumulative_steps if cumulative_steps is not None else int(fleet_avg["total_steps"]), cumulative_tokens=cumulative_tokens if cumulative_tokens is not None else int(rate_cmp["total_tokens"] or fleet_avg["total_tokens"]), session_count=session_count if session_count is not None else int(fleet_avg["sessions_count"]), avg_steps_per_session=fleet_avg["avg_steps"], now_ts=now_ts, record_snapshot=record_snapshot)
    alerts = evaluate_calibrator_alerts(quota_and_pools, today_iso=today_iso, config_dir=config_dir, ls_configs=ls_configs, model_usage_vs_target=model_usage_vs_target, daily_records=daily_records)
    relay_res = maybe_emit_calibrator_relay_notices(data_dir, alerts, config_dir=config_dir, now_ts=now_ts) if (emit_relay_notices and record_snapshot) else {"ok": True, "emitted_count": 0, "skipped_duplicate_count": 0, "error_count": 0, "emitted": [], "errors": []}
    return {"schema_version": 1, "standard_rate_comparison": rate_cmp, "fleet_session_averages": fleet_avg, "quota_projection": quota_proj, "alerts": alerts, "alert_count": len(alerts), "relay_notices": relay_res}
