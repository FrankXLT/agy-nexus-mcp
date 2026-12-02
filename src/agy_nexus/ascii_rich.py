#!/usr/bin/env python3
"""
agy-nexus-mcp — Rich (76-Col) Box-Drawn Monospace TUI Telemetry Renderer
"""

from __future__ import annotations

import math
from typing import Any

from . import __version__

from agy_nexus.ascii_default import (
    _trunc_line,
    build_quota_bar_with_pin,
    build_reversed_8h_stack_canvas,
    build_reversed_weeks,
    fmt_k,
    fmt_rate,
    fmt_short_date,
    fmt_tok,
    get_model_short_labels,
    is_google_pool_model,
    resolve_std_rate_fields,
    summarize_calibrator,
)
from agy_nexus.model_pricing import format_usd


def _share_gauge(pct: float, width: int = 6) -> str:
    val = max(0.0, min(100.0, float(pct or 0.0)))
    exact = (val / 100.0) * width
    full = int(exact)
    rem = exact - full
    cells = ["█" if i < full else "░" for i in range(width)]
    if full < width and rem >= 0.25:
        cells[full] = "▍"
    return f"{''.join(cells)} {val:>4.1f}%"


def _box_split(left_36: str, right_37: str) -> str:
    return f"║ {left_36[:35].ljust(35)}│ {right_37[:35].ljust(35)} ║"


def _box_full(inner_72: str) -> str:
    return f"║ {inner_72[:72].ljust(72)} ║"


def _fmt_wk_3c(steps: int) -> str:
    if steps <= 0:
        return " · "
    if steps >= 950:
        return f"{int(round(steps / 1000.0)):>2}k"
    return f"{steps:>3}"


def _build_rich_calibrator_rows(
    billing: dict[str, Any], calibrator: dict[str, Any] | None,
    quota_and_pools: dict[str, Any] | None = None, run_advisor: dict[str, Any] | None = None,
) -> list[str]:
    """Build 76-col boxed rows for StdRate comparison, clean-seam fleet averages, projection, and alerts."""
    rows: list[str] = []
    if billing or (calibrator and calibrator.get("standard_rate_comparison")):
        p_u, s_u, d_pct, tok_per_std, mult = resolve_std_rate_fields(billing, calibrator)
        tok_part = f" | {fmt_tok(tok_per_std, False)}/std$" if tok_per_std > 0 else ""
        mult_part = f" | 20x {mult:.1f}x" if billing else ""
        std_row = f"StdRate CMP: Promo {format_usd(p_u)} vs Std {format_usd(s_u)} ({d_pct:+.0f}%){tok_part}{mult_part}"
        if len(std_row) > 72 and mult_part and tok_part:
            std_row = f"StdRate CMP: Promo {format_usd(p_u)} vs Std {format_usd(s_u)} ({d_pct:+.0f}%){tok_part}"
        rows.append(_box_full(std_row))

    cal = summarize_calibrator(calibrator, quota_and_pools, run_advisor=run_advisor)
    if cal and cal["has_fleet_or_proj"]:
        seam_base = f"CALIBRATOR : Seam {cal['avg_steps_str']}/{cal['seam_steps']}s · {cal['avg_files_str']}f · {cal['avg_diff_str']}L"
        seam_row = f"{seam_base} | {cal['proj_label']}"
        if len(seam_row) > 72 and cal["proj_left"] is not None:
            seam_row = f"{seam_base} | ~{cal['proj_left']} sess"
        rows.append(_box_full(seam_row))

    for al in (cal or {}).get("alerts", []):
        code = str(al.get("code") or "").strip()
        sev = str(al.get("severity") or "WARN").upper()[:4]
        msg = str(al.get("summary") or al.get("title") or code).strip()
        rows.append(_box_full(_trunc_line(f"ALERT [{sev}] {code}: {msg}", 72)))
    return rows


def _build_rich_model_and_tables(
    models: list[dict[str, Any]],
    billing: dict[str, Any],
    workspaces: list[dict[str, Any]],
    subagents: list[dict[str, Any]],
    calibrator: dict[str, Any] | None = None,
    quota_and_pools: dict[str, Any] | None = None,
    run_advisor: dict[str, Any] | None = None,
) -> list[str]:
    """Build 76-col boxed 8-model quota+cost rows, standard-rate/calibrator rows, workspaces, and subagents."""
    s11, _ = get_model_short_labels()
    lines = [
        "╠══════════════════════════════════════════════════════════════════════════╣",
        _box_full("MODEL       [QUOTA ┼ TARGET] SHARE    CALLS     TOK    EST.$  DLT  STAT"),
    ]
    for m in models:
        mk = str(m.get("model_key", ""))
        ml = s11.get(mk, str(m.get("short_label") or m.get("label") or mk)[:11].ljust(11))
        ap, tp, dp = float(m.get("actual_pct", 0.0)), float(m.get("target_pct", 0.0)), float(m.get("delta_pct", 0.0))
        b14 = build_quota_bar_with_pin(ap, tp, width=14)
        usd_s = format_usd(float(m.get("est_cost_usd", 0.0) or 0.0))
        tks = fmt_tok(int(m.get("est_tokens", 0)), False)
        stat = "OK  " if abs(dp) <= 12.0 else "WRN "
        lines.append(_box_full(f"{ml} [{b14}] {ap:>4.1f}% {int(m.get('actual_calls', 0)):>7,} {tks:>7} {usd_s:>7} {dp:>+4.0f}% {stat}"))

    lines.extend(_build_rich_calibrator_rows(billing, calibrator, quota_and_pools, run_advisor))

    lines.extend([
        "╠══════════════════════════════════════════════════════════════════════════╣",
        _box_full(f"{f'WORKSPACES ({len(workspaces)})':<16} CHATS   STEPS     TOK   TOK/D   EST.$ SHARE GAUGE"),
    ])
    for idx, w in enumerate(workspaces, start=1):
        wn = f"{idx}. {str(w.get('workspace', 'root'))}"[:16].ljust(16)
        gg = _share_gauge(float(w.get("share_pct", 0.0)), width=6)
        usd_w = format_usd(float(w.get("est_cost_usd", 0.0) or 0.0))
        lines.append(_box_full(f"{wn} {int(w.get('sessions', 0)):>3}c {int(w.get('steps', 0)):>7,} {fmt_tok(w.get('tokens', 0), False):>7} {fmt_rate(w.get('tok_per_day', 0)):>6} {usd_w:>7} {gg}"))

    if subagents:
        lines.extend([
            "╟──────────────────────────────────────────────────────────────────────────╢",
            _box_full(f"{f'SUBAGENTS ({len(subagents)})':<16}  RUNS   STEPS     TOK   TOK/D   EST.$ SHARE GAUGE"),
        ])
        for idx, sa in enumerate(subagents, start=1):
            sn = f"{idx}. {str(sa.get('role', 'subagent'))}"[:16].ljust(16)
            gg = _share_gauge(float(sa.get("share_pct", 0.0)), width=6)
            usd_s = format_usd(float(sa.get("est_cost_usd", 0.0) or 0.0))
            lines.append(_box_full(f"{sn} {int(sa.get('runs', 0)):>3}r {int(sa.get('steps', 0)):>7,} {fmt_tok(sa.get('tokens', 0), False):>7} {fmt_rate(sa.get('tok_per_day', 0)):>6} {usd_s:>7} {gg}"))
    lines.append("╚══════════════════════════════════════════════════════════════════════════╝")
    return lines


def _parse_reset_ep(bucket: dict[str, Any]) -> float | None:
    rt_ep = bucket.get("reset_epoch")
    if isinstance(rt_ep, (int, float)) and not isinstance(rt_ep, bool):
        return float(rt_ep)
    rt_str = str(bucket.get("reset_time") or "").strip()
    if rt_str:
        from agy_nexus.ls_quota_probe import parse_utc_epoch
        return parse_utc_epoch(rt_str)
    return None


def _fmt_reset_short(bucket: dict[str, Any] | None, now_ep: float) -> str:
    if not isinstance(bucket, dict) or not bucket.get("has_active_reset"):
        return "idle"
    rt_ep = _parse_reset_ep(bucket)
    if rt_ep is not None:
        rem_s = max(0, int(round(rt_ep - now_ep)))
    elif isinstance(bucket.get("offset_seconds"), (int, float)) and not isinstance(bucket.get("offset_seconds"), bool):
        rem_s = max(0, int(round(float(bucket["offset_seconds"]))))
    else:
        return "actv"
    if rem_s <= 60:
        return "soon"
    if rem_s < 3600:
        return f"{rem_s // 60}m"
    if rem_s < 86400:
        return f"{rem_s // 3600}h{(rem_s % 3600) // 60:02d}"
    return f"{rem_s // 86400}d{(rem_s % 86400) // 3600}h"


def _bucket_clock_pct(bucket: dict[str, Any], default_sec: int, now_ep: float) -> float:
    if not isinstance(bucket, dict) or not bucket.get("has_active_reset"):
        return 0.0
    win_sec = max(1, int(bucket.get("window_seconds") or default_sec))
    rt_ep = _parse_reset_ep(bucket)
    if rt_ep is not None:
        rem = max(0.0, min(float(win_sec), rt_ep - now_ep))
        return round(max(0.0, min(100.0, (1.0 - rem / float(win_sec)) * 100.0)), 1)
    raw = bucket.get("elapsed_pct")
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return max(0.0, min(100.0, float(raw)))
    return 0.0


def _finite_pct(val: Any) -> float | None:
    """Parse val as a finite float clamped to [0.0, 100.0], or None if invalid/non-finite."""
    if val is None or isinstance(val, bool):
        return None
    try:
        num = float(val)
    except (TypeError, ValueError):
        return None
    return max(0.0, min(100.0, num)) if math.isfinite(num) else None


def _bkt_rem_pct(bkt: dict[str, Any]) -> float:
    """Return finite remaining percentage [0.0, 100.0] from remaining_pct or 100 - used_pct."""
    rem = _finite_pct(bkt.get("remaining_pct"))
    if rem is not None:
        return rem
    used = _finite_pct(bkt.get("used_pct"))
    return 100.0 - used if used is not None else 100.0


def _rich_quota_line(
    tag: str, bkt: dict[str, Any], default_sec: int, now_ep: float, is_cd: bool = False
) -> str:
    """Format a single 35-col quota bucket line showing % remaining and reset timer."""
    del default_sec
    rem = _bkt_rem_pct(bkt)
    has_r = bool(bkt.get("has_active_reset"))
    cd = bool(is_cd or bkt.get("_is_cooldown") or bkt.get("is_cooldown"))
    if not has_r and rem >= 99.95 and not cd:
        return f"{tag}: Stdby [██████] 100%  OK "[:35]
    filled = max(0, min(6, int(round((rem / 100.0) * 6))))
    bar = ("█" * filled) + ("·" * (6 - filled))
    rst = _fmt_reset_short(bkt, now_ep)
    lvl = "LIM" if (cd or rem < 10.0) else ("LOW" if rem < 25.0 else "OK ")
    return f"{tag}:{rem:>3.0f}% lft [{bar}] {rst:<5} {lvl}"[:35]


_rich_pace_line = _rich_quota_line


def _resolve_rich_target_split(quota: dict[str, Any], models: list[dict[str, Any]]) -> tuple[float, str]:
    tts = quota.get("tier_target_split")
    if isinstance(tts, dict) and tts.get("label"):
        return float(tts.get("google_target_pct", 90.0)), str(tts["label"])
    if models:
        g_t = round(sum(float(m.get("target_pct", 0.0) or 0.0) for m in models if is_google_pool_model(m)), 1)
        p_t = round(max(0.0, 100.0 - g_t), 1)
        if g_t > 0:
            fmt = lambda n: str(int(round(n))) if abs(n - round(n)) < 0.05 else f"{n:.1f}"
            return g_t, f"{fmt(g_t)}/{fmt(p_t)}"
    if str(quota.get("active_tier_profile") or "").strip().lower() == "ultra-5x":
        return 75.0, "75/25"
    return 90.0, "90/10"


def _format_rich_quota_lines(quota: dict[str, Any], models: list[dict[str, Any]], now_ep: float) -> list[str]:
    pools = quota.get("pools") or {}
    g_p, c_p = pools.get("google") or {}, pools.get("claude") or {}
    g_429 = int(g_p.get("total_429_count", 0) or 0) + int(c_p.get("total_429_count", 0) or 0)
    if models:
        g_shr = sum(float(m.get("actual_pct", 0.0)) for m in models if is_google_pool_model(m))
        p_raw = sum(float(m.get("actual_pct", 0.0)) for m in models if not is_google_pool_model(m))
        p_shr = max(0.0, 100.0 - g_shr) if (g_shr + p_raw) > 0.0 else 0.0
    else:
        g_shr = float(g_p.get("call_share_pct", 0.0) or 0.0)
        p_shr = float(c_p.get("call_share_pct", 0.0) or 0.0)
    tgt_g, tgt_lbl = _resolve_rich_target_split(quota, models)
    lq = quota.get("live_quota") or {}
    g5, gw = g_p.get("bucket_5h") or {}, g_p.get("bucket_weekly") or {}
    c5, cw = c_p.get("bucket_5h") or {}, c_p.get("bucket_weekly") or {}
    if lq.get("is_fresh") and (g5 or gw):
        g_cd = str(g_p.get("status", "HEALTHY")).upper() not in ("HEALTHY", "OK", "")
        c5_rem, cw_rem = _bkt_rem_pct(c5), _bkt_rem_pct(cw)
        if c5_rem < 99.95 or cw_rem < 99.95:
            p_bkt, p_tag, p_rem = (c5, "5h", c5_rem) if c5_rem < 99.95 else (cw, "Wk", cw_rem)
            p_rst = _fmt_reset_short(p_bkt, now_ep)
            l3 = f"P:{p_tag}{p_rem:>3.0f}% {p_rst} G{round(g_shr):.0f}/{round(p_shr):.0f} 429:{g_429}"
        else:
            l3 = f"Split:{round(g_shr):.0f}/{round(p_shr):.0f} T{tgt_lbl} P:Stby 429:{g_429}"
        return [
            _rich_quota_line("G 5h", g5, 5 * 3600, now_ep, is_cd=bool(g_cd and _bkt_rem_pct(g5) <= _bkt_rem_pct(gw))),
            _rich_quota_line("G Wk", gw, 7 * 86400, now_ep, is_cd=bool(g_cd and _bkt_rem_pct(gw) < _bkt_rem_pct(g5))),
            l3[:35],
        ]
    b5g, b7g = g_p.get("burn_5h") or {}, g_p.get("burn_7d") or {}
    b5c, b7c = c_p.get("burn_5h") or {}, c_p.get("burn_7d") or {}
    state_lbl = "IDE Off" if lq.get("state") == "IDE_OFFLINE" else "No LS"
    tok_5h = fmt_tok(int(b5g.get("tokens", 0)) + int(b5c.get("tokens", 0)), False)
    usd_5h = format_usd(float(b5g.get("cost_usd", 0.0) or 0.0) + float(b5c.get("cost_usd", 0.0) or 0.0))
    usd_7d = format_usd(float(b7g.get("cost_usd", 0.0) or 0.0) + float(b7c.get("cost_usd", 0.0) or 0.0))
    split_bar = build_quota_bar_with_pin(g_shr, tgt_g, 9)
    return [
        f"Split {round(g_shr):>3}/{round(p_shr):<2}% [{split_bar}] {state_lbl}"[:35],
        f"Tgt {tgt_lbl} | 429:{g_429} | 5h:{tok_5h}"[:35],
        f"Burn 5h:{usd_5h} | 7d:{usd_7d}"[:35],
    ]


def _build_rich_activity_section(
    bundle: dict[str, Any], series: list[dict[str, Any]], kpis: dict[str, Any], act_days: int, tot_steps: int, tot_subs: int, workspaces: list[dict[str, Any]],
) -> list[str]:
    """Build 13-week activity matrix and 8h horizon curve sections for 76-col rich output."""
    lines = [_box_full("DAILY ACTIVITY MATRIX (NOW: W01 ──► W13)     [·· 0  ░░ <1k  ▒▒ <4k  ██]")]
    weeks_13 = build_reversed_weeks(series, num_weeks=13)
    lines.append(_box_full("Wk   " + " ".join(f"W{i + 1:02d}" for i in range(13)) + "  ┌─ PEAK DAY ─┐"))
    pk = kpis.get("peak_day") or {"date": "", "steps": 0}
    box_side = [
        f"│ {fmt_short_date(str(pk.get('date') or '')):<10} │",
        f"│ {int(pk.get('steps') or 0):>6,} stp │",
        "├────────────┤",
        f"│ Act: {act_days:>2}d   │",
        f"│ Avg: {fmt_k(tot_steps / act_days):>5} │",
        f"│ Sub: {tot_subs:>3}r  │",
        "└────────────┘",
    ]
    cmap3 = {0: "···", 1: "░░░", 2: "▒▒▒", 3: "▓▓▓", 4: "███"}
    for wd_idx, d_name in enumerate(["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]):
        c3 = " ".join(cmap3.get(int((w["days"].get(wd_idx) or {}).get("level", 0)), "···") for w in weeks_13)
        lines.append(_box_full(f"{d_name}  {c3}  {box_side[wd_idx]}"))
    max_wk = max(max((w["steps"] for w in weeks_13), default=1), 1)
    sp3 = ["───", "▁▁▁", "▂▂▂", "▃▃▃", "▄▄▄", "▅▅▅", "▆▆▆", "███"]
    vol3 = " ".join("───" if w["steps"] <= 0 else sp3[min(7, max(1, int(round((w["steps"] / float(max_wk)) * 7))))] for w in weeks_13)
    stp3 = " ".join(_fmt_wk_3c(int(w["steps"])) for w in weeks_13)
    lines.extend([
        _box_full(f"Vol  {vol3}  PeakWk:{fmt_k(max_wk):>5}"),
        _box_full(f"Steps {stp3}"),
        "╠══════════════════════════════════════════════════════════════════════════╣",
    ])
    c_rows, c_dates, pk_8h, avg_8h = build_reversed_8h_stack_canvas(bundle, width=64, height=6)
    old_lbl = fmt_short_date(c_dates[-1]).upper() if c_dates else "OLDER"
    lines.extend([
        _box_full(f"8H SUB-DAILY HORIZON CURVE & PROJECT STACK (NOW ──► {old_lbl})"),
        _box_full(f"{fmt_k(pk_8h):>4} ╷{c_rows[0]}"), _box_full(f"{fmt_k(pk_8h * 0.78):>4} ┤{c_rows[1]}"),
        _box_full(f"{fmt_k(pk_8h * 0.55):>4} ┤{c_rows[2]}"), _box_full(f"{fmt_k(avg_8h):>4} ┼{c_rows[3]}"),
        _box_full(f"{fmt_k(pk_8h * 0.18):>4} ┤{c_rows[4]}"), _box_full(f"   0 ╵{c_rows[5]}"),
        _box_full("     └─▲───────────▲───────────▲───────────▲───────────▲───────────▲───"),
    ])
    tl = [fmt_short_date(c_dates[min(len(c_dates) - 1, idx)]) for idx in (0, 13, 26, 39, 52, 63)]
    lines.append(_box_full(f"      {tl[0]:<11} {tl[1]:<11} {tl[2]:<11} {tl[3]:<11} {tl[4]:<11} {tl[5]:<6}"))
    leg = [f"[{s}]{str(w.get('workspace', ''))[:12]}({float(w.get('share_pct', 0.0)):.0f}%)" for s, w in zip(["█", "▓", "▒"], workspaces[:3])]
    if leg:
        lines.append(_box_full("      Stack: " + "  ".join(leg)))
    return lines


def render_ascii_rich(bundle: dict[str, Any]) -> str:
    """Render Rich 76-Column Box-Drawn TUI Telemetry Rig."""
    kpis, period = bundle.get("kpis") or {}, bundle.get("period") or {}
    quota, wire = bundle.get("quota_and_pools") or {}, bundle.get("wire_telemetry") or {}
    models = bundle.get("model_usage_vs_target") or []
    workspaces = bundle.get("all_workspaces") or bundle.get("top_workspaces") or []
    subagents, series = bundle.get("subagent_list") or [], bundle.get("heatmap_series") or []
    billing, calibrator = bundle.get("billing_comparison") or {}, bundle.get("usage_calibrator") or {}

    s_dt, e_dt = fmt_short_date(str(period.get("start_date") or "")), fmt_short_date(str(period.get("end_date") or ""))
    act_days = max(1, int(kpis.get("active_days", period.get("active_days", 1)) or 1))
    cal_days = max(1, int(period.get("total_days", 90) or 90))
    tot_steps, tot_tools = int(kpis.get("window_steps", 0)), int(kpis.get("window_tool_calls", 0))
    tot_chats, tot_subs = int(kpis.get("total_conversations", 0)), int(kpis.get("total_subagents_spawned", 0))
    tot_tok, tot_cost = int(kpis.get("window_tokens", 0)), float(kpis.get("window_cost_usd", 0.0) or 0.0)
    fore_cost = float(kpis.get("forecast_cost_usd", tot_cost) or tot_cost)
    cost_d = float(kpis.get("cost_per_day_usd", tot_cost / act_days) or 0.0)
    p_u, s_u, d_pct, tok_per_std, _ = resolve_std_rate_fields(billing, calibrator, fallback_promo=tot_cost, fallback_std=fore_cost)
    tok_s = f"{fmt_tok(tok_per_std, False)}/$" if tok_per_std > 0 else "0/$"
    std_rt_cell = f"StdRt:{format_usd(p_u)}/{format_usd(s_u)} {d_pct:+.0f}% {tok_s}"
    if len(std_rt_cell) > 35:
        std_rt_cell = f"StdRt:{format_usd(p_u)}/{format_usd(s_u)} ({d_pct:+.0f}%)"

    import time as _time
    q_lines = _format_rich_quota_lines(quota, models, _time.time())
    w_calls, w_avg, w_max = int(wire.get("total_recorded_calls", 0)), float(wire.get("avg_kb", 0.0)), float(wire.get("max_kb", 0.0))
    w_tok, w_pct = fmt_tok(int(wire.get("total_mcp_tokens", 0)), False), int(round(float(wire.get("budget_compliance_pct", 100.0))))
    by_prod = wire.get("by_product") or {}
    p_tot = max(1, sum(int((v or {}).get("calls", 0)) for v in by_prod.values()))
    web_c = sum(int((v or {}).get("calls", 0)) for k, v in by_prod.items() if "Web" in k or "Client" in k)
    prx_c = sum(int((v or {}).get("calls", 0)) for k, v in by_prod.items() if "Praxis" in k or "IDE" in k)
    mob_c = sum(int((v or {}).get("calls", 0)) for k, v in by_prod.items() if "Mobile" in k)
    client_line = f"Client: Web {round(web_c * 100 / p_tot)}% · Prx {round(prx_c * 100 / p_tot)}% · Mob {round(mob_c * 100 / p_tot)}%" if by_prod else "Client: Gemini Web (100% / 0 Mob)"

    code_health = bundle.get("code_health") or {}
    v_info, m_info = code_health.get("version") or {}, code_health.get("modular_hygiene") or {}
    poly_info = code_health.get("polyglot_health") or code_health.get("ast_integrity") or {}

    lines = [
        "╔══════════════════════════════════════════════════════════════════════════╗",
        _box_full(f"▄▀█ █▀▀ █▄█ ▄▄ █▄░█ █▀▀ ▀▄▀ █░█ █▀   v{__version__} // RICH TELEMETRY RIG"),
        _box_full(f"█▀█ █▄█ ░█░ ░░ █░▀█ ██▄ █░█ █▄█ ▄█   WINDOW: {cal_days}d ({e_dt} ◄── {s_dt})"),
        "╠════════════════════════════════════╦═════════════════════════════════════╣",
        _box_split("QUOTA & RESETS & POOL SPLIT", "STEP & TOOL VELOCITY"),
        _box_split(q_lines[0], f"Total : {tot_steps:,} steps | {tot_tools:,} tools"),
        _box_split(q_lines[1], f"Active: {tot_steps // act_days:,} s/act-d ({act_days}d active)"),
        _box_split(q_lines[2], f"Calend: {tot_steps // cal_days:,} s/cal-d ({tot_chats}c, {tot_subs}r)"),
        "╠════════════════════════════════════╬═════════════════════════════════════╣",
        _box_split("TOKEN BURN & API COST LEDGER", "MCP WIRE & CLIENT SURFACES"),
        _box_split(f"Total : {fmt_tok(tot_tok)} | ${tot_cost:,.2f}", f"Wire  : {w_pct}% <20KB (avg {w_avg:.1f}/{w_max:.1f}KB)"),
        _box_split(f"Daily : {fmt_rate(tot_tok / act_days)}/d (${cost_d:,.2f}/d)", f"Calls : {w_calls} MCP reqs ({w_tok} tok)"),
        _box_split(std_rt_cell, client_line),
        "╠════════════════════════════════════╦═════════════════════════════════════╣",
        _box_split("VERSION & RELEASE STATUS", "POLYGLOT & MODULAR CODE HEALTH"),
        _box_split(
            f"Installed: v{__version__} ({v_info.get('status', 'OK')})",
            f"Poly: {int(poly_info.get('total_symbols', 0))}s | {m_info.get('compliant_500', m_info.get('compliant_300', 0))}/{m_info.get('total_modules', 0)} <=500L {m_info.get('violations_over_650', 0)}>650L",
        ),
        _box_split(f"Remote   : {v_info.get('remote', 'unknown')}", "IDE MCP  : agy-praxis-mcp + Serena"),
        "╠════════════════════════════════════╩═════════════════════════════════════╣",
    ]
    lines.extend(_build_rich_activity_section(bundle, series, kpis, act_days, tot_steps, tot_subs, workspaces))
    lines.extend(_build_rich_model_and_tables(models, billing, workspaces, subagents, calibrator, quota, bundle.get("run_advisor")))
    return "\n".join(lines)
