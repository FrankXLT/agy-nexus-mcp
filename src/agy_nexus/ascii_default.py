#!/usr/bin/env python3
"""agy-nexus-mcp — Default (72-Col) & Quick (40-Col) Monospace ASCII Telemetry Renderers."""

from __future__ import annotations

import math
import time
from datetime import datetime, timezone
from typing import Any

from agy_nexus.model_pricing import format_usd, get_model_specs_map
from . import __version__


def is_google_pool_model(m: dict[str, Any]) -> bool:
    """Classify a model breakdown entry into Google vs Partner pool dynamically without hardcoded keys."""
    pk = str(m.get("pool_key") or "").strip().lower()
    if pk:
        return pk == "google"
    pool = str(m.get("pool") or "").lower()
    if "google" in pool or "20x" in pool:
        return True
    return "gemini" in str(m.get("quota_group") or "").lower()


def get_model_short_labels() -> tuple[dict[str, str], dict[str, str]]:
    """Return (short_11_map, short_7_map) dynamically from model_catalog.json."""
    specs = get_model_specs_map()
    s11: dict[str, str] = {}
    s7: dict[str, str] = {}
    for mk, sp in specs.items():
        lbl = str(sp.get("short_label") or sp.get("label") or mk)
        s11[mk] = str(sp.get("short_11") or lbl[:11]).ljust(11)[:11]
        s7[mk] = str(sp.get("short_7") or lbl[:7]).ljust(7)[:7]
    return s11, s7

def fmt_tok(val: int | float, tilde: bool = True) -> str:
    v, p = float(val or 0), ("~" if tilde else "")
    for thr, div, suf, dec in ((1e9, 1e9, "B", 1), (1e6, 1e6, "M", 1), (1e5, 1e3, "k", 0), (1e3, 1e3, "k", 1)):
        if v >= thr:
            return f"{p}{v / div:.{dec}f}{suf}"
    return "0" if v <= 0 else f"{int(v)}"

def fmt_rate(val: int | float) -> str:
    v = float(val or 0)
    for thr, div, suf, dec in ((1e9, 1e9, "B", 2), (1e7, 1e6, "M", 1), (1e6, 1e6, "M", 2), (1e4, 1e3, "k", 0), (1e3, 1e3, "k", 1)):
        if v >= thr:
            return f"{v / div:.{dec}f}{suf}"
    return "0" if v <= 0 else f"{int(v)}"

def fmt_k(val: int | float) -> str:
    v = float(val or 0)
    return f"{v / 1_000.0:.1f}k" if v >= 1_000 else f"{int(v)}"

def fmt_short_date(iso_str: str) -> str:
    try:
        return datetime.strptime(iso_str[:10], "%Y-%m-%d").strftime("%b %d")
    except Exception:
        return iso_str[:10]

def build_quota_bar_with_pin(actual_pct: float, target_pct: float, width: int = 20) -> str:
    filled = max(0, min(width, round((max(0.0, actual_pct) / 100.0) * width)))
    cells = ["█" if i < filled else "░" for i in range(width)]
    if 0 < filled < width and (actual_pct / 100.0) * width - filled > -0.35:
        cells[min(width - 1, filled)] = "▓"
    pin_idx = max(0, min(width - 1, round((max(0.0, target_pct) / 100.0) * (width - 1))))
    cells[pin_idx] = "▏" if pin_idx == 0 else "┼"
    return "".join(cells)

def build_reversed_weeks(heatmap_series: list[dict[str, Any]], num_weeks: int = 22) -> list[dict[str, Any]]:
    """Group daily heatmap_series into Monday..Sunday weeks ordered NEWEST (W01) on LEFT to OLDEST on RIGHT."""
    weeks_chron: list[dict[str, Any]] = []
    cur_week: dict[int, dict[str, Any]] = {}
    for item in heatmap_series:
        wd = int(item.get("weekday", 0))
        if wd == 0 and cur_week:
            weeks_chron.append({"days": cur_week, "steps": sum(d.get("steps", 0) for d in cur_week.values())})
            cur_week = {}
        cur_week[wd] = item
    if cur_week:
        weeks_chron.append({"days": cur_week, "steps": sum(d.get("steps", 0) for d in cur_week.values())})
    rev = list(reversed(weeks_chron))[:num_weeks]
    while len(rev) < num_weeks:
        rev.append({"days": {}, "steps": 0})
    return rev

def build_reversed_8h_stack_canvas(
    bundle: dict[str, Any], width: int = 65, height: int = 4
) -> tuple[list[str], list[str], int, int]:
    """Render reversed (NOW on LEFT -> OLDER on RIGHT) 2x half-block curve + dithered project stack."""
    vel_obj = bundle.get("velocity_series") or {}
    ws_obj = bundle.get("workspace_series") or {}
    vals_rev = list(reversed(list(vel_obj.get("values") or [0]))) or [0]
    dates_rev = list(reversed(list(vel_obj.get("dates") or [""]))) or [""]
    ws_keys = list(ws_obj.get("keys") or [])[:3]
    ws_layers = ws_obj.get("layers") or {}
    n_src = len(vals_rev)

    col_vals, col_dates, col_ws_dom = [], [], []
    shades_rank = ["█", "▓", "▒"]
    for c in range(width):
        idx = min(n_src - 1, int((c / max(1, width - 1)) * (n_src - 1)))
        col_vals.append(int(vals_rev[idx]))
        col_dates.append(str(dates_rev[idx])[:10])
        rev_idx = n_src - 1 - idx
        best_sh, best_v = "░", 0
        for r_i, wk in enumerate(ws_keys):
            arr = ws_layers.get(wk) or []
            wv = int(arr[rev_idx]) if 0 <= rev_idx < len(arr) else 0
            if wv > best_v:
                best_v, best_sh = wv, shades_rank[r_i]
        col_ws_dom.append(best_sh if best_v > 0 else "░")

    peak_v = max(max(col_vals, default=1), 100)
    nz_vals = [v for v in col_vals if v > 0]
    avg_v = int(round(sum(nz_vals) / max(1, len(nz_vals)))) if nz_vals else int(peak_v * 0.33)
    sub_h = height * 2
    avg_row = max(1, min(height - 2, height - 1 - int(round((avg_v / max(1, peak_v)) * (height - 1)))))

    grid = [[" " for _ in range(width)] for _ in range(height)]
    for c in range(width):
        v, dom_ch = col_vals[c], col_ws_dom[c]
        level_2x = max(0, min(sub_h, int(round((v / float(peak_v)) * sub_h))))
        for r in range(height):
            low_sub = (height - 1 - r) * 2
            if level_2x > low_sub + 1:
                grid[r][c] = "█" if r < height - 1 else dom_ch
            elif level_2x > low_sub:
                grid[r][c] = "▄"
            elif r == avg_row:
                grid[r][c] = "─"
    return ["".join(r) for r in grid], col_dates, peak_v, avg_v

def _fmt_num(val: float) -> str:
    return f"{val:.0f}" if abs(val - round(val)) < 0.05 else f"{val:.1f}"


def _trunc_line(text: str, limit: int) -> str:
    if len(text) <= limit:
        return text
    cut = text[: max(1, limit - 1)].rstrip()
    if " " in cut and cut.rfind(" ") > limit // 2:
        cut = cut[: cut.rfind(" ")].rstrip()
    return (cut + "…")[:limit]


def resolve_std_rate_fields(
    billing: dict[str, Any] | None, calibrator: dict[str, Any] | None = None, *, fallback_promo: float = 0.0, fallback_std: float = 0.0,
) -> tuple[float, float, float, float, float]:
    """Return (promo_usd, standard_usd, standard_delta_pct, tokens_per_standard_dollar, mult_20x)."""
    bill, std_cmp = billing or {}, (calibrator or {}).get("standard_rate_comparison") or {}
    p_raw = next((v for v in (bill.get("promo_usd"), std_cmp.get("promo_usd"), bill.get("historical_usd")) if v is not None), fallback_promo)
    s_raw = next((v for v in (bill.get("standard_usd"), std_cmp.get("standard_usd"), bill.get("forecast_usd")) if v is not None), fallback_std)
    d_raw = next((v for v in (bill.get("standard_delta_pct"), std_cmp.get("standard_delta_pct"), bill.get("forecast_delta_pct")) if v is not None), 0.0)
    t_raw = next((v for v in (bill.get("tokens_per_standard_dollar"), std_cmp.get("tokens_per_standard_dollar")) if v is not None), 0.0)
    tiers = bill.get("tiers") or []
    u20 = next((t for t in tiers if "20x" in str(t.get("id") or "")), tiers[-1] if tiers else {})
    return float(p_raw or 0.0), float(s_raw or 0.0), float(d_raw or 0.0), float(t_raw or 0.0), float(u20.get("value_multiplier", 0.0) or 0.0)


def _norm_pool_tok(val: Any) -> str | None:
    """Map pool/model token, metadata dict, or list to 'google', 'partner', or None."""
    if isinstance(val, dict):
        return next((p for k in ("pool_key", "pool", "model_key", "vendor_family", "label", "short_label", "id") if (p := _norm_pool_tok(val.get(k))) is not None), None)
    if isinstance(val, (list, tuple)):
        return next((p for x in val if (p := _norm_pool_tok(x)) is not None), None)
    s = str(val or "").strip().lower()
    if any(t in s for t in ("partner", "claude", "opus", "sonnet", "anthropic", "gpt", "openai", "120b")):
        return "partner"
    return "google" if any(t in s for t in ("google", "gemini", "carbon", "neon", "argon", "hydrogen", "flash")) else None


def _src_rem_pct(src: dict[str, Any] | None) -> float | None:
    if not isinstance(src, dict):
        return None
    return r if (r := _finite_pct(src.get("remaining_pct"))) is not None else ((100.0 - u) if (u := _finite_pct(src.get("used_pct"))) is not None else None)

def _fmt_cal_reset(win: dict[str, Any] | None, bkt: dict[str, Any] | None, now_ep: float) -> str | None:
    if (isinstance(win, dict) and win.get("standby")) or (isinstance(bkt, dict) and bkt.get("standby") and not bkt.get("has_active_reset")):
        return None
    for src in (win, bkt):
        if not isinstance(src, dict):
            continue
        rem_s = next((max(0, int(round(float(v) - (now_ep if is_ep else 0.0)))) for k, is_ep in (("reset_epoch", True), ("offset_seconds", False)) if isinstance(v := src.get(k), (int, float)) and not isinstance(v, bool) and math.isfinite(float(v))), None)
        if rem_s is None and (rt := str(src.get("reset_time") or "").strip()):
            try:
                dt = datetime.fromisoformat(rt.replace("Z", "+00:00"))
                rem_s = max(0, int(round((dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt).timestamp() - now_ep)))
            except ValueError:
                pass
        if rem_s is not None:
            return "soon" if rem_s <= 60 else (f"{rem_s // 60}m" if rem_s < 3600 else (f"{rem_s // 3600}h{(rem_s % 3600) // 60:02d}" if rem_s < 86400 else f"{rem_s // 86400}d{(rem_s % 86400) // 3600}h"))
    return None

def _collect_cand_wins(wins: dict[str, Any], pools: dict[str, Any], active_pool: str) -> list[tuple[str, str, str, dict[str, Any] | None, dict[str, Any] | None]]:
    g_k, p_k = ("google.weekly", "google.7d", "google.5h"), ("partner.weekly", "partner.7d", "claude.weekly", "claude.7d", "partner.5h", "claude.5h")
    pri, sec = (p_k, g_k) if active_pool == "partner" else (g_k, p_k)
    ext = sorted((k for k in wins if k not in pri and k not in sec), key=lambda k: (0 if _norm_pool_tok(k) == active_pool else 1, 0 if ("weekly" in str(k).lower() or "7d" in str(k).lower()) else 1))
    out: list[tuple[str, str, str, dict[str, Any] | None, dict[str, Any] | None]] = []
    for wk in (*pri, *sec, *ext):
        if isinstance(w := wins.get(wk), dict):
            pk = _norm_pool_tok(w.get("pool") or str(wk).split(".", 1)[0]) or active_pool
            rw = str(w.get("window") or (str(wk).split(".", 1)[1] if "." in str(wk) else wk)).strip().lower()
            wd = "weekly" if rw in ("weekly", "7d") else ("5h" if rw == "5h" else rw)
            qb = (pools.get("claude" if pk == "partner" else "google") or {}).get("bucket_weekly" if wd == "weekly" else "bucket_5h")
            out.append((str(wk), pk, wd, w, qb if isinstance(qb, dict) else None))
    for pk in (("partner", "google") if active_pool == "partner" else ("google", "partner")):
        if isinstance(po := pools.get("claude" if pk == "partner" else "google"), dict):
            out.extend((f"{pk}.{wd}", pk, wd, None, qb) for bk, wd in (("bucket_weekly", "weekly"), ("bucket_5h", "5h")) if isinstance(qb := po.get(bk), dict))
    return out

def summarize_calibrator(
    calibrator: dict[str, Any] | None, quota_and_pools: dict[str, Any] | None = None, *, run_advisor: dict[str, Any] | None = None,
) -> dict[str, Any] | None:
    """Normalize fleet_session_averages, active-pool recorded quota % left + reset, and active alerts."""
    if not isinstance(calibrator, dict) or not calibrator:
        return None
    fleet = calibrator.get("fleet_session_averages") if isinstance(calibrator.get("fleet_session_averages"), dict) else {}
    qp = calibrator.get("quota_projection") if isinstance(calibrator.get("quota_projection"), dict) else {}
    alerts = [a for a in (calibrator.get("alerts") or []) if isinstance(a, dict) and str(a.get("code") or "").strip() in ("SHIFT_PARTNER", "MODEL_SUNSET")]
    if not fleet and not qp and not alerts:
        return None
    avg_steps, avg_files, avg_diff = float(fleet.get("avg_steps", 0.0) or 0.0), float(fleet.get("avg_touched_files", 0.0) or 0.0), float(fleet.get("avg_diff_lines", 0.0) or 0.0)
    wins = qp.get("windows") if isinstance(qp.get("windows"), dict) else {}
    pools = quota_and_pools.get("pools") if isinstance(quota_and_pools, dict) and isinstance(quota_and_pools.get("pools"), dict) else {}
    g_share = float((pools.get("google") if isinstance(pools.get("google"), dict) else {}).get("call_share_pct") or 0)
    p_share = max(float((pools.get(k) if isinstance(pools.get(k), dict) else {}).get("call_share_pct") or 0) for k in ("claude", "partner"))
    rec_pool = run_advisor["recommended_setup"].get("pool") if isinstance(run_advisor, dict) and isinstance(run_advisor.get("recommended_setup"), dict) else None
    p_sts = [(k, str(pools[k].get("status") or "").strip().upper()) for k in ("google", "claude", "partner") if isinstance(pools.get(k), dict)]
    non_cd = [k for k, st in p_sts if st != "COOLDOWN_429"] if any(st == "COOLDOWN_429" for _, st in p_sts) else []
    srcs = [s for s in (quota_and_pools, qp, calibrator) if isinstance(s, dict)]
    cands = [*[s.get(k) for s in srcs for k in ("active_model_pool", "active_pool", "pool_key", "pool")], *(["google" if g_share >= p_share else "claude"] if (g_share + p_share) > 0 else []), rec_pool, calibrator.get("recommended_pool"), *[s.get(k) for s in srcs for k in ("active_pools", "activePools")], *non_cd, *[s.get("active_mainchat_model") for s in srcs]]
    active_pool = next((p for c in cands if (p := _norm_pool_tok(c)) is not None), "google")
    win_key = pool_key = win_label = rem_pct = rem_str = reset_short = None
    short_tag, now_ep = "", time.time()
    for wk, pk, wd, w, qb in _collect_cand_wins(wins, pools, active_pool):
        if (w and (w.get("standby") is True or str(w.get("calibration_status") or "").upper() == "STANDBY")) or (not w and qb and qb.get("standby") is True):
            continue
        if (rem := _src_rem_pct(w) if _src_rem_pct(w) is not None else _src_rem_pct(qb)) is not None:
            p_disp = "Partner" if pk == "partner" else "Google"
            win_key, pool_key, rem_pct = wk, pk, round(rem, 1)
            rem_str = f"{rem_pct:.0f}%" if abs(rem_pct - round(rem_pct)) < 0.05 else f"{rem_pct:.1f}%"
            win_label, short_tag, reset_short = f"{p_disp} {wd}".strip(), f"{p_disp[0]}-{'wk' if wd == 'weekly' else wd}", _fmt_cal_reset(w, qb, now_ep)
            break
    q_lbl = f"{win_label} {rem_str} left" + (f" (rst {reset_short})" if reset_short else "") if rem_pct is not None else None
    q_sht = f"{short_tag} {rem_str} left" + (f" ({reset_short})" if reset_short else "") if rem_pct is not None else None
    return {"has_fleet": bool(fleet), "has_fleet_or_proj": bool(fleet or rem_pct is not None), "avg_steps": avg_steps, "avg_files": avg_files, "avg_diff": avg_diff, "avg_steps_str": _fmt_num(avg_steps), "avg_files_str": _fmt_num(avg_files), "avg_diff_str": _fmt_num(avg_diff), "active_pool": active_pool, "pool_key": pool_key, "window_key": win_key, "window_label": win_label, "short_tag": short_tag, "rem_pct": rem_pct, "rem_str": rem_str, "reset_short": reset_short, "quota_label": q_lbl, "quota_short": q_sht, "alerts": alerts}

def format_calibrator_row(cal: dict[str, Any] | None, *, prefix: str = "CALIBRATOR: ", width: int = 72) -> str | None:
    """Format exact recorded fleet averages and quota % left + reset countdown within width."""
    if not cal or not cal.get("has_fleet_or_proj"):
        return None
    avg_long = f"Avg {cal['avg_steps_str']} steps · {cal['avg_files_str']} files" if cal.get("has_fleet") else ""
    avg_diff, avg_cmp = (f"{avg_long} · {cal['avg_diff_str']}L" if avg_long else ""), (f"Avg {cal['avg_steps_str']}s·{cal['avg_files_str']}f·{cal['avg_diff_str']}L" if cal.get("has_fleet") else "")
    q_long, q_short = cal.get("quota_label"), cal.get("quota_short")
    if avg_long and q_long:
        return next((c for a_p, q_p in ((avg_diff, q_long), (avg_long, q_long), (avg_diff, q_short), (avg_long, q_short), (avg_cmp, q_short)) if len(c := f"{prefix}{a_p} | {q_p}") <= width), f"{prefix}{avg_cmp} | {q_short}"[:width])
    return (f"{prefix}{avg_diff}" if len(f"{prefix}{avg_diff}") <= width else f"{prefix}{avg_long}"[:width]) if avg_long else (f"{prefix}{q_long}" if len(f"{prefix}{q_long}") <= width else f"{prefix}{q_short}"[:width])

def _build_default_calibrator_lines_72(billing: dict[str, Any], calibrator: dict[str, Any] | None, quota_and_pools: dict[str, Any] | None = None, run_advisor: dict[str, Any] | None = None) -> list[str]:
    """Build BILLING standard-rate comparison, CALIBRATOR averages/quota, and ALERT lines (<= 72 cols)."""
    lines: list[str] = []
    if billing or (calibrator and calibrator.get("standard_rate_comparison")):
        p_u, s_u, d_pct, tok_per_std, mult = resolve_std_rate_fields(billing, calibrator)
        tok_part, mult_part = (f" | {fmt_tok(tok_per_std, False)}/std$" if tok_per_std > 0 else ""), (f" | 20x:{mult:.1f}x" if billing else "")
        bill_line = f"BILLING    Promo:{format_usd(p_u)} | Std:{format_usd(s_u)} ({d_pct:+.0f}%){tok_part}{mult_part}"
        lines.append((f"BILLING    Promo:{format_usd(p_u)} | Std:{format_usd(s_u)} ({d_pct:+.0f}%){tok_part}" if len(bill_line) > 72 and mult_part and tok_part else bill_line)[:72])
    cal = summarize_calibrator(calibrator, quota_and_pools, run_advisor=run_advisor)
    if (cal_line := format_calibrator_row(cal, prefix="CALIBRATOR: ", width=72)):
        lines.append(cal_line[:72])
    lines.extend(_trunc_line(f"ALERT     : {str(al.get('code') or '').strip()}: {str(al.get('summary') or al.get('title') or al.get('code') or '').strip()}", 72) for al in (cal or {}).get("alerts", []))
    return lines

def _format_quick_calibrator_line(calibrator: dict[str, Any] | None, quota_and_pools: dict[str, Any] | None = None, run_advisor: dict[str, Any] | None = None) -> str | None:
    """Return 1 compact Cal: or Alert: line <= 40 chars when alerts, quota, or fleet averages exist."""
    if not (cal := summarize_calibrator(calibrator, quota_and_pools, run_advisor=run_advisor)):
        return None
    tag, rst = str(cal.get("short_tag") or ""), str(cal.get("reset_short") or "")
    tag_s, rst_s = (f" {tag}" if tag else ""), (f" {rst}" if rst else "")
    if cal["alerts"]:
        al, code = cal["alerts"][0], str(cal["alerts"][0].get("code") or "").strip()
        if cal["rem_str"] is not None:
            m_tag = "" if code == "SHIFT_PARTNER" else (f" {m}" if (m := ",".join(str(x) for x in (al.get("affected_models") or [])[:1])) else "")
            return f"Alert:{code}{m_tag} |{tag_s} {cal['rem_str']} lft{rst_s}"[:40]
        return _trunc_line(f"Alert:{code} {str(al.get('summary') or al.get('title') or '').strip()}".strip(), 40)
    if cal["rem_str"] is not None:
        lead = f"Cal:{f'{tag} ' if tag else ''}{cal['rem_str']}"
        return (f"{lead} lft{rst_s} | {cal['avg_steps_str']}s·{cal['avg_files_str']}f" if cal["has_fleet"] else f"{lead} left{f' (rst {rst})' if rst else ''}")[:40]
    return f"Avg:{cal['avg_steps_str']} steps · {cal['avg_files_str']} files"[:40] if cal["has_fleet"] else None


def _build_default_tables_72(
    models: list[dict[str, Any]], billing: dict[str, Any], workspaces: list[dict[str, Any]], subagents: list[dict[str, Any]],
    calibrator: dict[str, Any] | None = None, quota_and_pools: dict[str, Any] | None = None, run_advisor: dict[str, Any] | None = None,
) -> list[str]:
    """Render dynamic 8-model quota/cost table, billing comparison, calibrator, workspaces, and subagents (<= 72 cols)."""
    s11, _ = get_model_short_labels()
    lines = ["────────────────────────────────────────────────────────────────────────", "MODEL       [QUOTA ┼ TARGET] SHARE    CALLS     TOK    EST.$  DLT  STAT"]
    for m in models:
        mk = str(m.get("model_key", ""))
        ml = s11.get(mk, str(m.get("short_label") or m.get("label") or mk)[:11].ljust(11))
        ap, tp, dp = float(m.get("actual_pct", 0.0)), float(m.get("target_pct", 0.0)), float(m.get("delta_pct", 0.0))
        b14, calls, tks = build_quota_bar_with_pin(ap, tp, width=14), int(m.get("actual_calls", 0)), fmt_tok(int(m.get("est_tokens", 0)), False)
        usd_s, stat = format_usd(float(m.get("est_cost_usd", 0.0) or 0.0)), ("OK  " if abs(dp) <= 12.0 else "WARN")
        lines.append(f"{ml} [{b14}] {ap:>4.1f}% {calls:>7,} {tks:>7} {usd_s:>7} {dp:>+4.0f}% {stat}"[:72])

    lines.extend(_build_default_calibrator_lines_72(billing, calibrator, quota_and_pools, run_advisor))

    sections = [(f"{f'WORKSPACES ({len(workspaces)})':<17}CHATS  STEPS    TOK   TOK/D   TOK/WK   EST.$  SHARE", workspaces, "workspace", "sessions", "c", "root")]
    if subagents:
        sections.append((f"{f'SUBAGENTS ({len(subagents)})':<17} RUNS  STEPS    TOK   TOK/D   TOK/WK   EST.$  SHARE", subagents, "role", "runs", "r", "subagent"))
    for hdr, rows, k_name, k_cnt, unit, d_lbl in sections:
        lines.extend(["────────────────────────────────────────────────────────────────────────", hdr[:72]])
        for idx, r in enumerate(rows, start=1):
            nm = f"{idx}. {str(r.get(k_name, d_lbl))}"[:16].ljust(16)
            usd_r = format_usd(float(r.get("est_cost_usd", 0.0) or 0.0))
            lines.append(f"{nm} {int(r.get(k_cnt, 0)):>3}{unit} {int(r.get('steps', 0)):>6,} {fmt_tok(r.get('tokens', 0), False):>7} {fmt_rate(r.get('tok_per_day', 0)):>6} {fmt_rate(r.get('tok_per_week', 0)):>7} {usd_r:>7} {float(r.get('share_pct', 0.0)):>5.1f}%"[:72])
    lines.append("════════════════════════════════════════════════════════════════════════")
    return lines


def _finite_pct(val: Any) -> float | None:
    """Parse val as a finite float clamped to [0.0, 100.0], or None if invalid/non-finite."""
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(100.0, num)) if math.isfinite(num) else None


def _resolve_partner_wk_left(quota: dict[str, Any]) -> float:
    """Resolve partner weekly remaining% from claude.bucket_weekly or legacy quota fields."""
    c_wk = ((quota.get("pools") or {}).get("claude") or {}).get("bucket_weekly")
    if (rem := _src_rem_pct(c_wk)) is not None:
        return round(rem, 1)
    for val in quota.values():
        if isinstance(val, dict) and (ceil := _finite_pct(val.get("recommended_cumulative_ceiling_pct"))) is not None:
            return round(100.0 - ceil, 1)
    return 85.7


def render_ascii_default(bundle: dict[str, Any]) -> str:
    """Render Default 72-Column Stats: 2-col split header (40┆31), then full-width 72-col sections."""
    kpis, period = bundle.get("kpis") or {}, bundle.get("period") or {}
    quota, wire = bundle.get("quota_and_pools") or {}, bundle.get("wire_telemetry") or {}
    models = bundle.get("model_usage_vs_target") or []
    workspaces = bundle.get("all_workspaces") or bundle.get("top_workspaces") or []
    subagents = bundle.get("subagent_list") or []
    series = bundle.get("heatmap_series") or []
    billing, calibrator = bundle.get("billing_comparison") or {}, bundle.get("usage_calibrator") or {}

    s_dt, e_dt = fmt_short_date(str(period.get("start_date") or "")), fmt_short_date(str(period.get("end_date") or ""))
    act_days = max(1, int(kpis.get("active_days", period.get("active_days", 1)) or 1))
    cal_days = max(1, int(period.get("total_days", 90) or 90))
    tot_steps, tot_tools = int(kpis.get("window_steps", 0)), int(kpis.get("window_tool_calls", 0))
    tot_chats, tot_subs = int(kpis.get("total_conversations", 0)), int(kpis.get("total_subagents_spawned", 0))
    tot_tok = int(kpis.get("window_tokens", 0))
    tot_cost = float(kpis.get("window_cost_usd", 0.0) or 0.0)
    cost_d = float(kpis.get("cost_per_day_usd", tot_cost / act_days) or 0.0)

    g_pct = sum(float(m.get("actual_pct", 0.0)) for m in models if is_google_pool_model(m))
    p_used = max(0.0, 100.0 - g_pct)
    p_rem = max(0.0, 100.0 - p_used)
    g_bar, p_bar = build_quota_bar_with_pin(g_pct, 90.0, 10), build_quota_bar_with_pin(p_used, 10.0, 10)
    g_pool = (quota.get("pools") or {}).get("google") or {}
    g_429, g_stat = int(g_pool.get("total_429_count", 0)), ("HEALTHY" if g_pool.get("status", "HEALTHY") == "HEALTHY" else "COOLDWN")
    wk_left = _resolve_partner_wk_left(quota)
    w_calls, w_avg, w_max = int(wire.get("total_recorded_calls", 0)), float(wire.get("avg_kb", 0.0)), float(wire.get("max_kb", 0.0))
    w_tok, w_pct = fmt_tok(int(wire.get("total_mcp_tokens", 0)), False), int(round(float(wire.get("budget_compliance_pct", 100.0))))
    by_prod = wire.get("by_product") or {}
    has_web = any("Web" in k or "Mobile" in k for k in by_prod)
    has_prx = any("Praxis" in k or "IDE" in k for k in by_prod)
    w_client = "Web+Praxis" if (has_web and has_prx) else ("Praxis IDE" if has_prx else "Gemini Web")

    code_health = bundle.get("code_health") or {}
    v_info, m_info, ast_info = code_health.get("version") or {}, code_health.get("modular_hygiene") or {}, code_health.get("ast_integrity") or {}
    rel_label = v_info.get("status_label", f"v{__version__}")

    def _sr(l40: str, r31: str) -> str:
        return f"{l40[:40].ljust(40)}┆{r31[:31].ljust(31)}"

    lines = [
        "════════════════════════════════════════╤═══════════════════════════════",
        _sr(f"AGY-NEXUS v{__version__} // {cal_days}d ({e_dt} ◄── {s_dt})", f" {rel_label[:30]}"),
        "════════════════════════════════════════╪═══════════════════════════════",
        _sr(f"GOOGLE 20x : {g_pct:>5.1f}% [{g_bar}] {g_stat}", f" {g_429}x 429s | Ultra-20x (T:>=90%)"),
        _sr(f"PARTNER 1x : {p_rem:>5.1f}% [{p_bar}] OK     ", f" {wk_left:>4.1f}% Wk Left | Lim <=14.3%/d"),
        _sr(f"STEPS/TOOLS: {tot_steps:,}s | {tot_tools:,}t | {tot_chats}c", f" {tot_steps // act_days:,} s/act-d | {tot_steps // cal_days:,} s/cal-d"),
        _sr(f"TOKEN BURN : {fmt_tok(tot_tok)} | ${tot_cost:,.2f}", f" {fmt_rate(tot_tok / act_days)}/d | ${cost_d:,.2f}/d ({tot_subs}r)"),
        _sr(f"MCP WIRE   : {w_pct}% <20KB (avg {w_avg:.1f}/{w_max:.1f}KB)", f" {w_calls} req ({w_tok} tok) | {w_client}"),
        _sr(
            f"CODE HEALTH: Poly {int((code_health.get('polyglot_health') or ast_info).get('total_symbols', 0))} syms | {m_info.get('compliant_500', m_info.get('compliant_300', 0))}/{m_info.get('total_modules', 0)} <=500L",
            f" {m_info.get('violations_over_650', 0)} >650L | Praxis+Serena",
        ),
        "────────────────────────────────────────┴───────────────────────────────",
    ]

    pk = kpis.get("peak_day") or {"date": "", "steps": 0}
    pk_dt, pk_st = str(pk.get("date") or "")[-5:].replace("-", "/") or "--/--", int(pk.get("steps") or 0)
    lines.append(f"DAILY HEATMAP (NOW: W01 ──► 22w AGO)   Peak: {pk_dt} ({pk_st:,}s) | Act: {act_days}d"[:72])
    weeks_22 = build_reversed_weeks(series, num_weeks=22)
    lines.append("Wk    " + " ".join(f"{i + 1:02d}" for i in range(22)))
    cmap = {0: "··", 1: "░░", 2: "▒▒", 3: "▓▓", 4: "██"}
    for wd_idx, d_name in enumerate(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]):
        cells = [cmap.get(int((wk["days"].get(wd_idx) or {}).get("level", 0)), "··") for wk in weeks_22]
        lines.append(f"{d_name}   " + " ".join(cells))

    max_wk = max(max((w["steps"] for w in weeks_22), default=1), 1)
    sparks = ["──", "▁▁", "▂▂", "▃▃", "▄▄", "▅▅", "▆▆", "██"]
    vol = ["──" if w["steps"] <= 0 else sparks[min(7, max(1, int(round((w["steps"] / float(max_wk)) * 7))))] for w in weeks_22]
    lines.extend(["Vol   " + " ".join(vol), "────────────────────────────────────────────────────────────────────────"])

    c_rows, c_dates, pk_8h, avg_8h = build_reversed_8h_stack_canvas(bundle, width=65, height=4)
    old_lbl = fmt_short_date(c_dates[-1]).upper() if c_dates else "OLDER"
    lines.extend([
        f"8H SUB-DAILY PACE (NOW ──► {old_lbl})   [Avg: {fmt_k(avg_8h)}/8h | Peak: {fmt_k(pk_8h)} | ░▒▓█]"[:72],
        f"{fmt_k(pk_8h):>4} ╷{c_rows[0]}", f"{fmt_k(pk_8h * 0.52):>4} ┤{c_rows[1]}",
        f"{fmt_k(avg_8h):>4} ┼{c_rows[2]}", f"   0 ╵{c_rows[3]}",
        "     └─▲────────────▲────────────▲────────────▲────────────▲──────────▲─",
    ])
    tl = [fmt_short_date(c_dates[min(len(c_dates) - 1, idx)]) for idx in (0, 13, 26, 39, 52, 64)]
    lines.append(f"      {tl[0]:<12} {tl[1]:<12} {tl[2]:<12} {tl[3]:<12} {tl[4]:<10} {tl[5]:<6}"[:72])
    leg = [f"[{s}] {str(w.get('workspace', ''))[:13]} ({float(w.get('share_pct', 0.0)):.0f}%)" for s, w in zip(["█", "▓", "▒"], workspaces[:3])]
    if leg:
        lines.append(("      Stack: " + "  ".join(leg))[:72])
    lines.extend(_build_default_tables_72(models, billing, workspaces, subagents, calibrator, quota, bundle.get("run_advisor")))
    return "\n".join(line[:72] for line in lines)


def render_ascii_quick(bundle: dict[str, Any]) -> str:
    """Render Quick 40-Column Mobile Stats (strictly <= 40 chars per line)."""
    kpis, period = bundle.get("kpis") or {}, bundle.get("period") or {}
    quota, models = bundle.get("quota_and_pools") or {}, bundle.get("model_usage_vs_target") or []
    workspaces = bundle.get("all_workspaces") or bundle.get("top_workspaces") or []
    subagents, series = bundle.get("subagent_list") or [], bundle.get("heatmap_series") or []
    _, s7 = get_model_short_labels()

    s_dt, e_dt = fmt_short_date(str(period.get("start_date") or "")), fmt_short_date(str(period.get("end_date") or ""))
    act_days, cal_days = max(1, int(kpis.get("active_days", period.get("active_days", 1)) or 1)), max(1, int(period.get("total_days", 90) or 90))
    tot_steps, tot_tools, tot_tok = int(kpis.get("window_steps", 0)), int(kpis.get("window_tool_calls", 0)), int(kpis.get("window_tokens", 0))
    tot_cost = float(kpis.get("window_cost_usd", 0.0) or 0.0)
    g_pct = sum(float(m.get("actual_pct", 0.0)) for m in models if is_google_pool_model(m))
    p_rem = max(0.0, 100.0 - max(0.0, 100.0 - g_pct))
    g_bar, p_bar = build_quota_bar_with_pin(g_pct, 90.0, 10), build_quota_bar_with_pin(100.0 - g_pct, 10.0, 10)
    g_429 = int(((quota.get("pools") or {}).get("google") or {}).get("total_429_count", 0))
    wk_left = int(round(_resolve_partner_wk_left(quota)))
    code_health = bundle.get("code_health") or {}
    v_info, m_info = code_health.get("version") or {}, code_health.get("modular_hygiene") or {}
    poly_info = code_health.get("polyglot_health") or code_health.get("ast_integrity") or {}

    lines = [
        "════════════════════════════════════════",
        f"AGY-NEXUS v{__version__} // {cal_days}d ({e_dt} ◄── {s_dt})"[:40],
        "════════════════════════════════════════",
        f"G-20x:{g_pct:>4.0f}% [{g_bar}] OK | {g_429}x 429s"[:40],
        f"P-1x :{p_rem:>4.0f}% [{p_bar}] OK | {wk_left}% WkLft"[:40],
        f"Steps:{fmt_k(tot_steps):>6} | Tools:{fmt_k(tot_tools):>5} | Act:{act_days}d"[:40],
        f"Burn:{fmt_tok(tot_tok, False):>5} | {format_usd(tot_cost)} | {fmt_rate(tot_tok / act_days)}/d"[:40],
        f"Health: Poly {int(poly_info.get('total_symbols', 0))}s | {m_info.get('compliant_500', m_info.get('compliant_300', 0))}/{m_info.get('total_modules', 0)} <=500L | {v_info.get('status', 'OK')[:6]}"[:40],
    ]
    if (q_cal := _format_quick_calibrator_line(bundle.get("usage_calibrator"), quota, bundle.get("run_advisor"))):
        lines.append(q_cal[:40])
    lines.extend(["────────────────────────────────────────", "HEATMAP (NOW ──► 13w Ago)  │ PEAK & VOL"])
    weeks_13, cmap1 = build_reversed_weeks(series, num_weeks=13), {0: "·", 1: "░", 2: "▒", 3: "▓", 4: "█"}
    pk = kpis.get("peak_day") or {"date": "", "steps": 0}
    callouts = [
        f"Pk: {str(pk.get('date') or '')[-5:].replace('-', '/')}", f"{int(pk.get('steps') or 0):,} stp",
        f"Avg:{tot_steps // act_days:,}/d", f"Cost: {format_usd(tot_cost)}",
        f"Subs : {int(kpis.get('total_subagents_spawned', 0))}r", f"Tok/d:{fmt_rate(tot_tok / act_days)}",
        f"Tok/w:{fmt_rate(tot_tok / max(1.0, act_days / 7.0))}",
    ]
    for wd_idx, d_lbl in enumerate(["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"]):
        cells_13 = "".join(cmap1.get(int((w["days"].get(wd_idx) or {}).get("level", 0)), "·") for w in weeks_13)
        lines.append(f"{d_lbl} {cells_13}           │ {callouts[wd_idx]}"[:40])

    c_rows, _, pk_8h, avg_8h = build_reversed_8h_stack_canvas(bundle, width=32, height=4)
    lines.extend([
        "────────────────────────────────────────", f"8H PACE & STACK (NOW──►OLD) Pk:{fmt_k(pk_8h)}"[:40],
        f"{fmt_k(pk_8h):>4}╷{c_rows[0]}"[:40], f"{fmt_k(pk_8h * 0.5):>4}┤{c_rows[1]}"[:40],
        f"{fmt_k(avg_8h):>4}┼{c_rows[2]}"[:40], f"   0╵{c_rows[3]}"[:40],
        "────────────────────────────────────────", "MODEL   [PIN]    PCT   TOK  EST.$   DLT",
    ])
    for m in models:
        mk = str(m.get("model_key", ""))
        b8 = build_quota_bar_with_pin(float(m.get("actual_pct", 0.0)), float(m.get("target_pct", 0.0)), 8)
        tk_q = fmt_tok(m.get("est_tokens", 0), False)
        usd_q = format_usd(float(m.get("est_cost_usd", 0.0) or 0.0))
        lines.append(f"{s7.get(mk, mk[:7]):<7} [{b8}]{float(m.get('actual_pct', 0.0)):>3.0f}% {tk_q:>5} {usd_q:>6} {float(m.get('delta_pct', 0.0)):>+3.0f}"[:40])

    lines.extend(["────────────────────────────────────────", "WORKSPACES & SUBS  TOK   EST.$  TOK/WK"])
    for w in workspaces[:6]:
        usd_w = format_usd(float(w.get("est_cost_usd", 0.0) or 0.0))
        lines.append(f"{str(w.get('workspace', 'root'))[:15]:<15} {fmt_tok(w.get('tokens', 0), False):>5} {usd_w:>7} {fmt_rate(w.get('tok_per_week', 0)):>7}"[:40])
    for sa in subagents[:3]:
        usd_s = format_usd(float(sa.get("est_cost_usd", 0.0) or 0.0))
        lines.append(f"{('*' + str(sa.get('role', 'sub')))[:15]:<15} {fmt_tok(sa.get('tokens', 0), False):>5} {usd_s:>7} {fmt_rate(sa.get('tok_per_week', 0)):>7}"[:40])
    lines.append("════════════════════════════════════════")
    return "\n".join(line[:40] for line in lines)
