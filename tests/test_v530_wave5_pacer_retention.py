"""Regression checks for Release v5.3 Wave 5 (7d Pacer Retention, Plateau Compression, RDP & Gap Recovery)."""
from __future__ import annotations

import ast
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
if str(REPO_ROOT / "src") not in sys.path:
    sys.path.insert(0, str(REPO_ROOT / "src"))

from agy_nexus import quota_curve, quota_history, quota_pacer_period  # noqa: E402
from agy_nexus.quota_pacer_period import _display_tz  # noqa: E402

DISPLAY_TZ = _display_tz()


def _snap_7d(rem: float, reset_ep: float, *, pool: str = "google") -> dict:
    b_key = "bucket_weekly"
    return {
        "ls_alive": True,
        "pools": {
            pool: {
                b_key: {
                    "remaining_pct": rem,
                    "reset_epoch": reset_ep,
                    "reset_time": quota_history._iso_utc(reset_ep),
                    "has_active_reset": True,
                }
            }
        },
    }


def test_v530_wave5_module_budgets_and_stdlib_import(tmp_path: Path) -> None:
    """Enforce <=500L modules, <=100L functions, and stdlib-only import for quota_curve + quota_history."""
    for rel in (
        "src/agy_nexus/quota_curve.py",
        "src/agy_nexus/quota_history.py",
        "src/agy_nexus/quota_pacer_period.py",
    ):
        src = (REPO_ROOT / rel).read_text(encoding="utf-8")
        assert len(src.splitlines()) <= 500, f"{rel} exceeded 500L ceiling"
        tree = ast.parse(src, filename=rel)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.end_lineno is not None:
                assert (node.end_lineno - node.lineno + 1) <= 100, f"{rel}:{node.name} exceeds 100L"

    assert quota_history.MAX_ACTIVE_POINTS == 2400
    assert quota_history.MAX_CLOSED_CYCLE_POINTS == 336

    script = (
        "import sys; sys.modules['fastmcp'] = None\n"
        f"sys.path.insert(0, {json.dumps(str(REPO_ROOT / 'src'))})\n"
        "from agy_nexus import quota_curve, quota_history, quota_pacer_period\n"
        "assert quota_history.MAX_ACTIVE_POINTS == 2400\n"
    )
    proc = subprocess.run([sys.executable, "-c", script], capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr


def test_v530_wave5_full_7d_retention_and_plateau_compression(tmp_path: Path) -> None:
    """2016+ streaming 5-minute probes across 7 days retain all daytime drops & overnight flat plateaus."""
    t0 = 1_800_000_000.0
    reset_ep = t0 + 7 * 86400.0
    bg_dir = tmp_path / "bg_7d_stream"
    bg_dir.mkdir()

    # Simulate 2017 probes (5m spacing for full 7 days):
    # Each day has 16h idle overnight sleep (flat) and 8h active bursts (0.5% drop/h in 5m increments).
    rem = 100.0
    expected_day_ends: list[tuple[float, float]] = []
    for step in range(2017):
        ts = t0 + step * 300.0
        hour_of_day = (step // 12) % 24
        if 8 <= hour_of_day < 16 and step > 0:
            rem = round(max(0.0, rem - 0.05), 2)
        quota_history.record_quota_history_snapshot(_snap_7d(rem, reset_ep), bg_dir, now_ts=ts)
        if step > 0 and (step % 288 == 0 or (hour_of_day == 15 and step % 12 == 11)):
            expected_day_ends.append((round((ts - t0) / 3600.0, 2), rem))

    doc = quota_history.load_quota_history(bg_dir, now_ts=t0 + 7 * 86400.0)
    act = doc["buckets"]["google_weekly"]["active_cycle"]
    pts = act["points"]

    # Flat overnight sleep compresses dramatically below 2400 while retaining every single daytime drop
    assert len(pts) < 1200
    assert pts[0]["remaining_pct"] == 100.0
    assert pts[-1]["remaining_pct"] == rem

    # Verify zero multi-hour unexplained drops (every overnight gap is flat and every daytime burst is preserved)
    for i in range(1, len(pts)):
        dt_h = (pts[i]["ts"] - pts[i - 1]["ts"]) / 3600.0
        drop = pts[i - 1]["remaining_pct"] - pts[i]["remaining_pct"]
        if dt_h > 1.0:
            assert abs(drop) <= 0.05, f"Unexpected non-flat multi-hour gap {dt_h:.2f}h with drop={drop:.2f}% at idx {i}"

    # Verify collinear plateau compression keeps exact pre-drop corner on sudden drop and avoids 0.01% creep
    flat_dir = tmp_path / "bg_flat_edge"
    flat_dir.mkdir()
    for idx, (dt, r_val) in enumerate((
        (0, 100.0), (300, 100.0), (600, 90.0), (900, 90.0),
        (1200, 90.0), (1500, 89.99), (1800, 89.98), (2100, 89.97),
    )):
        quota_history.record_quota_history_snapshot(_snap_7d(r_val, reset_ep), flat_dir, now_ts=t0 + dt)
    f_pts = quota_history.load_quota_history(flat_dir, now_ts=t0 + 2400.0)["buckets"]["google_weekly"]["active_cycle"]["points"]
    assert [(round(p["ts"] - t0), p["remaining_pct"]) for p in f_pts] == [
        (0, 100.0),
        (300, 100.0),   # frozen pre-drop corner
        (600, 90.0),    # drop corner (must not be overwritten by 900)
        (1800, 90.0),   # extended right edge of flat plateau (89.99 & 89.98 <= 0.02% delta)
        (2100, 89.97),  # >0.02% delta below 90.0 breaks plateau cleanly
    ]


def test_v530_wave5_rdp_downsampling_zero_middle_shredder() -> None:
    """Verify RDP simplification preserves major daytime steps/plateaus with zero middle-index shredding."""
    # Create 2600 distinct non-collinear active curve points (> 2400 cap) across 7 days with 4 sharp bursts & 4 plateaus
    pts: list[dict[str, float]] = []
    rem = 100.0
    for i in range(2600):
        el_pct = round((i / 2599.0) * 100.0, 3)
        # Sharp bursts around 15%, 38%, 62%, 85%; gentle 0.01% oscillation elsewhere to ensure >2400 non-collinear pts
        if 380 <= i <= 400 or 980 <= i <= 1000 or 1600 <= i <= 1620 or 2200 <= i <= 2220:
            rem = round(max(0.0, rem - 0.7), 3)
        else:
            rem = round(max(0.0, rem - (0.002 if i % 2 == 0 else 0.005)), 3)
        pts.append({
            "ts": 1_800_000_000.0 + i * 230.0,
            "elapsed_hours": round((i * 230.0) / 3600.0, 4),
            "elapsed_pct": el_pct,
            "remaining_pct": rem,
        })

    out_active = quota_history._downsample_points(pts, quota_history.MAX_ACTIVE_POINTS)
    assert len(out_active) == quota_history.MAX_ACTIVE_POINTS
    assert out_active[0] is pts[0] and out_active[-1] is pts[-1]

    # Verify zero middle-index shredding: all 8 burst corners survive and linear interpolation error at every dropped point < 0.02%
    kept_idxs = sorted(pts.index(p) for p in out_active)
    kept_set = set(kept_idxs)
    for corner in (379, 400, 979, 1000, 1599, 1620, 2199, 2220):
        assert corner in kept_set, f"Burst inflection corner {corner} lost in RDP!"
    for pos in range(len(kept_idxs) - 1):
        i0, i1 = kept_idxs[pos], kept_idxs[pos + 1]
        if i1 - i0 <= 1:
            continue
        x0, y0 = pts[i0]["elapsed_pct"], pts[i0]["remaining_pct"]
        x1, y1 = pts[i1]["elapsed_pct"], pts[i1]["remaining_pct"]
        for k in range(i0 + 1, i1):
            t = (pts[k]["elapsed_pct"] - x0) / max(1e-9, x1 - x0)
            interp_y = y0 + t * (y1 - y0)
            assert abs(pts[k]["remaining_pct"] - interp_y) < 0.02, f"Excessive simplification error at idx {k}"

    # Verify streaming 2550 non-flat probes (>2400 cap) across 7 days never shreds Day 1..Day 7 bursts
    t0 = 1_800_000_000.0
    stream_pts: list[dict[str, float]] = []
    s_rem = 100.0
    for step in range(2550):
        obs_ep = t0 + step * 230.0
        if step in (144, 145, 500, 1200, 1800, 2450):
            s_rem = round(max(0.0, s_rem - 2.0), 2)
        elif step > 0:
            s_rem = round(max(0.0, s_rem - (0.01 if step % 3 == 0 else 0.03)), 2)
        pt = {
            "ts": obs_ep,
            "elapsed_hours": round((obs_ep - t0) / 3600.0, 4),
            "elapsed_pct": round((step / 2549.0) * 100.0, 2),
            "remaining_pct": s_rem,
            "used_pct": round(100.0 - s_rem, 2),
        }
        stream_pts = quota_curve.append_or_compress_cycle_point(stream_pts, pt, obs_ep, quota_history.MAX_ACTIVE_POINTS)
    assert len(stream_pts) <= quota_history.MAX_ACTIVE_POINTS
    for i in range(1, len(stream_pts)):
        # No multi-drop collapse hole (>2.5%) anywhere in the streamed curve
        assert (stream_pts[i - 1]["remaining_pct"] - stream_pts[i]["remaining_pct"]) <= 2.5

    # Verify closed-cycle cap 336 retains all 8 burst corners cleanly
    out_closed = quota_history._downsample_points(pts, quota_history.MAX_CLOSED_CYCLE_POINTS)
    assert len(out_closed) <= quota_history.MAX_CLOSED_CYCLE_POINTS
    closed_idxs = {pts.index(p) for p in out_closed}
    for corner in (379, 400, 979, 1000, 1599, 1620, 2199, 2220):
        assert corner in closed_idxs


def test_v530_wave5_hourly_model_pool_resolution_and_interior_gap_recovery(tmp_path: Path) -> None:
    """Verify canonical/alias/placeholder model resolution and prefix+interior multi-hour gap bridging."""
    t0 = datetime(2026, 12, 1, 0, 0, tzinfo=DISPLAY_TZ).timestamp()
    reset_ep = t0 + 7 * 86400.0

    # Active cycle has:
    # - prefix gap: 0h (100%) -> 6h (80%) [20% drop across hour 02..03]
    # - interior gap A: 6h (80%) -> 54h (30%) [48h gap, 50% drop across Day1 10h..12h and Day2 14h..15h]
    # - interior gap B (flat idle): 54h (30%) -> 78h (30%) [24h gap, 0% drop -> must stay untouched!]
    # - short gap C: 78h (30%) -> 78.5h (28%) [0.5h <= 1h -> must not bridge!]
    # - interior gap D (early-refill style): tested separately below
    p6, p54, p78, p785 = t0 + 6 * 3600.0, t0 + 54 * 3600.0, t0 + 78 * 3600.0, t0 + 78.5 * 3600.0
    eval_ep = t0 + 80 * 3600.0

    def _raw_pt(ep: float, rem: float) -> dict:
        eh = round((ep - t0) / 3600.0, 4)
        return {"ts": quota_history._iso_utc(ep), "epoch": ep, "elapsed_hours": eh, "elapsed_pct": round((eh / 168.0) * 100.0, 2), "remaining_pct": rem, "used_pct": round(100.0 - rem, 2)}

    bg_dir = tmp_path / "bg_gap"
    bg_dir.mkdir()
    doc = {
        "schema_version": 1, "retention_days": 400, "updated_epoch": eval_ep,
        "buckets": {
            "google_weekly": {
                "id": "google_weekly", "label": "Gemini 7d", "pool": "google", "window": "7d", "window_seconds": 604800,
                "last_obs": {"ts": eval_ep, "remaining_pct": 28.0, "reset_epoch": reset_ep, "elapsed_pct": round((80 / 168) * 100, 2), "standby": False},
                "active_cycle": {
                    "cycle_id": "g7_gaps", "started_ts": t0, "reset_epoch": reset_ep, "opened_by_early_refill": False,
                    "points": [_raw_pt(p6, 80.0), _raw_pt(p54, 30.0), _raw_pt(p78, 30.0), _raw_pt(p785, 28.0)],
                },
                "closed_cycles": [],
            },
            "claude_weekly": {
                "id": "claude_weekly", "label": "Partner 7d", "pool": "claude", "window": "7d", "window_seconds": 604800,
                "last_obs": {"ts": eval_ep, "remaining_pct": 70.0, "reset_epoch": reset_ep, "elapsed_pct": round((80 / 168) * 100, 2), "standby": False},
                "active_cycle": {
                    "cycle_id": "p7_gaps", "started_ts": t0, "reset_epoch": reset_ep, "opened_by_early_refill": False,
                    "points": [_raw_pt(p6, 100.0), _raw_pt(p54, 70.0), _raw_pt(p78, 70.0)],
                },
                "closed_cycles": [],
            },
        },
    }
    (bg_dir / quota_history.QUOTA_HISTORY_FILENAME).write_text(json.dumps(doc), encoding="utf-8")

    slot_fn = lambda h: datetime.fromtimestamp(t0 + h * 3600.0 + 60.0, tz=DISPLAY_TZ).strftime("%Y-%m-%dT%H")
    # Mix canonical keys, aliases, full placeholders, and short barcodes across Google and Partner pools!
    cache_payload = {
        "conversations": {
            "c_google": {
                "slot_1h_models": {
                    slot_fn(2): {"carbon": 10},                         # prefix 02..03 -> 20% drop
                    slot_fn(10): {"MODEL_PLACEHOLDER_M532": 20},        # Neon High -> 10% drop
                    slot_fn(11): {"Gemini 4 Hydrogen": 20},             # alias -> 10% drop
                    slot_fn(38): {"M427": 60},                          # short barcode -> 30% drop (total 100 steps for 50% drop)
                    slot_fn(60): {"carbon": 50},                        # inside flat 54..78h (0% drop -> must NOT drop!)
                    slot_fn(18): {"unknown_bogus_model_xyz": 9999},     # unmapped bogus key -> must be ignored!
                }
            },
            "c_partner": {
                "slot_1h_models": {
                    slot_fn(12): {"MODEL_PLACEHOLDER_M403": 10},        # Sonnet Low -> 10% drop
                    slot_fn(40): {"M404": 10, "gpt-oss": 10},           # short barcode + alias -> 20% drop (total 30 steps for 30% drop)
                }
            },
        }
    }
    (bg_dir / "nexus_stats_cache.json").write_text(json.dumps(cache_payload), encoding="utf-8")

    resp = quota_history.build_pacer_response(bg_dir, now_ts=eval_ep)
    gw = resp["buckets"]["google_weekly"]
    assert gw["backfilled"] is True
    assert [(p["elapsed_hours"], p["remaining_pct"]) for p in gw["active_curve"]] == [
        (0.0, 100.0),
        (2.0, 100.0),   # flat prefix idle 0..2h
        (3.0, 80.0),    # prefix active 2..3h
        (6.0, 80.0),    # flat idle into p6 (6h, 80%)
        (10.0, 80.0),   # flat idle 6..10h
        (11.0, 70.0),   # active hour 10..11h (-10%)
        (12.0, 60.0),   # active hour 11..12h (-10%)
        (38.0, 60.0),   # flat overnight/idle plateau 12..38h!
        (39.0, 30.0),   # active hour 38..39h (-30%)
        (54.0, 30.0),   # flat plateau 39..54h into p54
        (78.0, 30.0),   # flat 54..78h stays flat despite slot_fn(60) activity (zero drop recorded)
        (78.5, 28.0),   # short <=1h gap preserved directly
    ]

    pw = resp["buckets"]["claude_weekly"]
    assert pw["backfilled"] is True
    assert [(p["elapsed_hours"], p["remaining_pct"]) for p in pw["active_curve"]] == [
        (0.0, 100.0),
        (6.0, 100.0),
        (12.0, 100.0),
        (13.0, 90.0),
        (40.0, 90.0),
        (41.0, 70.0),
        (54.0, 70.0),
        (78.0, 70.0),
    ]

    # Early-refill cycle skips [0, 100] prefix while still bridging >1h interior drop gaps
    steps = quota_pacer_period.load_pool_hourly_steps(bg_dir, "google")
    er_pts = [_raw_pt(p6, 80.0), _raw_pt(p54, 30.0)]
    er_out, er_changed = quota_curve.backfill_cycle_points(er_pts, t0, 604800.0, early_refill=True, hourly_steps=steps)
    assert er_changed is True
    assert er_out[0]["elapsed_hours"] == 6.0 and er_out[0]["remaining_pct"] == 80.0
    assert (38.0, 60.0) in [(p["elapsed_hours"], p["remaining_pct"]) for p in er_out]
    # Idempotent if run twice
    er_out2, er_changed2 = quota_curve.backfill_cycle_points(er_out, t0, 604800.0, early_refill=True, hourly_steps=steps)
    assert er_changed2 is False and er_out2 == er_out
