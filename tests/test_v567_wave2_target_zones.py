#!/usr/bin/env python3
"""Hermetic v5.6.7 Wave 2 backend regression tests for Approved Target Zones."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import re
import sys
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR, SCRIPTS_DIR = REPO_ROOT / "src", REPO_ROOT / "scripts"
for _p in (SRC_DIR, SCRIPTS_DIR):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from agy_nexus import task_size_telemetry, task_size_zones  # noqa: E402

_BANNED_RE = re.compile(r"(wilson|cohort|iqr|whisker|first-try success)", re.I)

_CANONICAL_ROLE_CORRIDORS: dict[str, tuple[int, int]] = {
    "swarm-orchestrator": (2, 25),
    "test-auditor": (2, 120),
    "repo-scout": (5, 55),
    "primary-sentinel": (10, 60),
    "secondary-sentinel": (10, 60),
    "partner-sentinel": (10, 60),
    "rapid-prototyper": (10, 90),
    "gemini-surgeon": (10, 120),
    "gemini-specialist": (12, 120),
    "partner-specialist": (12, 120),
    "partner-backup": (12, 120),
    "lead-architect": (15, 90),
}


def _load_script_mod(name: str, path: Path) -> Any:
    """Load a standalone Python script module by file path."""
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _mk_run(
    r: str, m: str, st: int, sps: float | None, *,
    rw: int = 0, e: str = "M", pid: str = "proj-alpha", cid: str = "",
) -> dict[str, Any]:
    """Build a minimal synthetic speed-first-pass run record."""
    return {
        "r": r, "m": m, "e": e, "st": st,
        "_active_s": (st * sps) if (sps is not None and sps > 0) else 0.0,
        "rw": rw, "fp": 0.0 if rw else 100.0,
        "_pid": pid, "_cid": cid or f"conv-{pid}", "_age_s": 100.0,
    }


def _seed_agents(tmp_path: Path, caps: dict[str, int | None]) -> None:
    """Write synthetic agent markdown definitions with optional step_cap frontmatter."""
    ag = tmp_path / "agents"
    ag.mkdir(exist_ok=True)
    for role, cap in caps.items():
        cap_line = f"step_cap: {cap}\n" if cap is not None else ""
        (ag / f"{role}.md").write_text(f"---\nname: {role}\n{cap_line}---\n{role} role.\n", encoding="utf-8")


def _zone_by_key(zones: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    """Index target_zone entries by entity_key."""
    return {z["entity_key"]: z for z in zones if z.get("rule") == "target_zone"}


def _custom_subagent_runs() -> list[dict[str, Any]]:
    """Build synthetic runs covering single-run, custom cap, uncapped, and L/M/H slices."""
    return [
        _mk_run("swarm-orchestrator", "carbon", 12, 2.0, e="L", cid="c-sw-1"),  # 1-run lane
        _mk_run("my-worker", "carbon", 20, 2.0, e="M", cid="c-mw-1"),
        _mk_run("my-worker", "carbon", 65, 2.0, e="M", cid="c-mw-2"),  # over cap 50
        _mk_run("my-free", "carbon", 20, 2.0, e="M", cid="c-mf-1"),
        _mk_run("my-free", "carbon", 30, 2.0, e="M", cid="c-mf-2"),
        _mk_run("gemini-surgeon", "hydrogen", 5, 2.0, e="L", cid="c-gs-l1"),    # below min
        _mk_run("gemini-surgeon", "hydrogen", 15, 2.0, e="L", cid="c-gs-l2"),   # in bounds
        _mk_run("gemini-surgeon", "hydrogen", 30, 2.0, e="M", cid="c-gs-m1"),   # in bounds
        _mk_run("gemini-surgeon", "hydrogen", 40, 2.0, e="M", cid="c-gs-m2"),   # in bounds
        _mk_run("gemini-surgeon", "hydrogen", 130, 2.0, e="H", cid="c-gs-h1"),  # over max
    ]


def test_subagent_role_corridors_all_12_roles_and_zero_cutoff(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify all 12 canonical roles, swarm-orchestrator None fallback, 2-run/1-run lanes, custom caps, and L/M/H slices."""
    live_runs: list[dict[str, Any]] = []
    for role, (x_lo, x_hi) in _CANONICAL_ROLE_CORRIDORS.items():
        mid = (x_lo + x_hi) // 2
        live_runs.append(_mk_run(role, "hydrogen", x_lo, 2.0, e="M", cid=f"c-{role}-1"))
        live_runs.append(_mk_run(role, "hydrogen", mid, 2.2, e="M", cid=f"c-{role}-2"))

    payload: dict[str, Any] = {}
    task_size_telemetry.attach_task_size_summary(payload, live_runs, live_runs, agy_config_dir=REPO_ROOT)
    by_ek = _zone_by_key(payload["task_size_summary"]["views"]["subagents"]["zones"])

    for role, expected in _CANONICAL_ROLE_CORRIDORS.items():
        assert role in by_ek, f"Missing target_zone for 2-run canonical role {role}"
        z = by_ek[role]
        assert z["rule"] == "target_zone"
        assert z["severity"] == "target"
        assert (z["x_min"], z["x_max"]) == expected
        assert z["total_runs"] == 2
        assert z["affected_runs"] == 2
        assert z["share_pct"] == 100.0
        assert f"{role}::M" in by_ek
        assert (by_ek[f"{role}::M"]["x_min"], by_ek[f"{role}::M"]["x_max"]) == expected

    _seed_agents(tmp_path, {"swarm-orchestrator": None, "gemini-surgeon": 120, "my-worker": 50, "my-free": None})
    custom_runs = _custom_subagent_runs()
    p2: dict[str, Any] = {}
    task_size_telemetry.attach_task_size_summary(p2, custom_runs, custom_runs, agy_config_dir=tmp_path)
    z2 = _zone_by_key(p2["task_size_summary"]["views"]["subagents"]["zones"])

    assert (z2["swarm-orchestrator"]["x_min"], z2["swarm-orchestrator"]["x_max"]) == (2, 25)
    assert z2["swarm-orchestrator"]["total_runs"] == 1
    assert (z2["swarm-orchestrator::L"]["x_min"], z2["swarm-orchestrator::L"]["x_max"]) == (2, 25)

    assert (z2["my-worker"]["x_min"], z2["my-worker"]["x_max"]) == (2, 50)
    assert z2["my-worker"]["total_runs"] == 2
    assert z2["my-worker"]["over_max_runs"] == 1
    assert z2["my-worker"]["in_bounds_ratio"] == 1
    assert "my-free" not in z2
    assert "my-free::M" not in z2

    for ek, exp_tot, exp_in, exp_lo, exp_hi in (
        ("gemini-surgeon", 5, 3, 1, 1),
        ("gemini-surgeon::L", 2, 1, 1, 0),
        ("gemini-surgeon::M", 2, 2, 0, 0),
        ("gemini-surgeon::H", 1, 0, 0, 1),
    ):
        assert (z2[ek]["x_min"], z2[ek]["x_max"]) == (10, 120)
        assert z2[ek]["total_runs"] == exp_tot
        assert z2[ek]["in_bounds_ratio"] == exp_in
        assert z2[ek]["below_min_runs"] == exp_lo
        assert z2[ek]["over_max_runs"] == exp_hi

    monkeypatch.setattr(
        task_size_zones,
        "discover_agent_step_caps",
        lambda *a, **kw: {"swarm-orchestrator": (None, "custom_none")},
    )
    p3: dict[str, Any] = {}
    task_size_telemetry.attach_task_size_summary(
        p3,
        [_mk_run("swarm-orchestrator", "carbon", 10, 2.0, e="M")],
        [_mk_run("swarm-orchestrator", "carbon", 10, 2.0, e="M")],
    )
    z3 = _zone_by_key(p3["task_size_summary"]["views"]["subagents"]["zones"])
    assert (z3["swarm-orchestrator"]["x_min"], z3["swarm-orchestrator"]["x_max"]) == (2, 25)


def test_model_lmh_combined_corridors_and_empty_proj_sess_zones(tmp_path: Path) -> None:
    """Verify model L/M/H and Combined corridors, unknown model envelope derivation, and empty projects/sessions zones."""
    _seed_agents(tmp_path, {"gemini-surgeon": 120})
    runs = [
        _mk_run("gemini-surgeon", "carbon", 10, 2.0, e="L"),
        _mk_run("gemini-surgeon", "carbon", 20, 2.0, e="M"),
        _mk_run("gemini-surgeon", "carbon", 50, 2.0, e="H"),
        _mk_run("gemini-surgeon", "hydrogen", 12, 2.0, e="L"),
        _mk_run("gemini-surgeon", "hydrogen", 30, 2.0, e="M"),
        _mk_run("gemini-surgeon", "hydrogen", 70, 2.0, e="H"),
        _mk_run("gemini-surgeon", "helium", 25, 2.0, e="H"),
        _mk_run("gemini-surgeon", "neon", 40, 2.0, e="H"),
        _mk_run("gemini-surgeon", "claude_sonnet_5_5", 45, 2.0, e="H"),
        _mk_run("gemini-surgeon", "nebula", 20, 2.0, e="M"),
        _mk_run("gemini-surgeon", "nebula", 80, 2.0, e="H"),
        _mk_run("gemini-surgeon", "quasar", 10, 2.0, e="L"),
        _mk_run("gemini-surgeon", "quasar", 25, 2.0, e="M"),
        _mk_run("gemini-surgeon", "pulsar", 15, 2.0, e=""),
    ]
    payload: dict[str, Any] = {}
    task_size_telemetry.attach_task_size_summary(payload, runs, runs, agy_config_dir=tmp_path)
    views = payload["task_size_summary"]["views"]
    mz = _zone_by_key(views["models"]["zones"])

    expected_corridors = {
        "carbon::L": (2, 25), "hydrogen::L": (2, 25), "quasar::L": (2, 25),
        "carbon::M": (2, 35), "hydrogen::M": (4, 55), "nebula::M": (4, 55), "quasar::M": (4, 55),
        "helium::H": (8, 90), "hydrogen::H": (12, 120), "carbon::H": (12, 120), "nebula::H": (12, 120),
        "carbon": (2, 90), "hydrogen": (4, 120), "helium": (5, 90), "neon": (10, 120),
        "claude_sonnet_5_5": (10, 120), "nebula": (4, 120), "quasar": (2, 55), "pulsar": (2, 120),
    }
    for key, exp in expected_corridors.items():
        assert key in mz, f"Missing target_zone for {key}"
        assert (mz[key]["x_min"], mz[key]["x_max"]) == exp

    assert views["projects"]["zones"] == []
    assert views["sessions"]["zones"] == []


def _build_pace_test_runs() -> list[dict[str, Any]]:
    """Build timed disagreement runs and untimed runs for pace-bound tests."""
    # 13 gemini-surgeon runs (8 at sps=2.0 so median is unambiguously 2.0)
    runs_gs = [_mk_run("gemini-surgeon", "hydrogen", 20, 2.0, e="M", cid=f"gs-b-{i}") for i in range(8)]
    runs_gs.extend([
        _mk_run("gemini-surgeon", "hydrogen", 20, 3.0, e="M", cid="gs-disagree-slow"),  # +1.0s IN, 1.5x OUT
        _mk_run("gemini-surgeon", "hydrogen", 20, 0.8, e="M", cid="gs-disagree-fast"),  # -1.2s IN, 0.4x OUT
        _mk_run("gemini-surgeon", "hydrogen", 25, 4.0, e="M", cid="gs-slow-both"),      # +2.0s OUT, 2.0x OUT
        _mk_run("gemini-surgeon", "hydrogen", 5, 2.0, e="M", cid="gs-below"),
        _mk_run("gemini-surgeon", "hydrogen", 130, 2.0, e="M", cid="gs-over"),
    ])
    # 7 repo-scout runs at base_sps=4.0 to test fast_pace_s_runs (< -2.0s) and boundary +1.5s vs 1.375x
    runs_rs = [_mk_run("repo-scout", "carbon", 20, 4.0, e="M", cid=f"rs-b-{i}") for i in range(5)]
    runs_rs.extend([
        _mk_run("repo-scout", "carbon", 20, 1.5, e="M", cid="rs-fast-both"),
        _mk_run("repo-scout", "carbon", 20, 5.5, e="M", cid="rs-sec-ok-ratio-slow"),
    ])
    # 4 lead-architect runs at base_sps=3.0 with fast run sps=0.5 (-2.5s / 0.17x)
    runs_la = [_mk_run("lead-architect", "hydrogen", 30, 3.0, e="M", cid=f"la-b-{i}") for i in range(3)]
    runs_la.append(_mk_run("lead-architect", "hydrogen", 30, 0.5, e="M", cid="la-fast-both"))
    # test-auditor [2, 120] completely untimed (sps=None)
    runs_ta = [
        _mk_run("test-auditor", "helium", 1, None, e="M", cid="ta-1"),
        _mk_run("test-auditor", "helium", 15, None, e="M", cid="ta-2"),
        _mk_run("test-auditor", "helium", 80, None, e="M", cid="ta-3"),
        _mk_run("test-auditor", "helium", 150, None, e="M", cid="ta-4"),
    ]
    return runs_gs + runs_rs + runs_la + runs_ta


def test_pace_bounds_disagreement_untimed_centerline_and_clean_copy(tmp_path: Path) -> None:
    """Verify fast-floor pace bounds, fast-run inclusion in Seconds & Ratio, untimed centerline, and clean copy."""
    _seed_agents(tmp_path, {"gemini-surgeon": 120, "repo-scout": 55, "lead-architect": 90, "test-auditor": 120})
    all_runs = _build_pace_test_runs()
    payload: dict[str, Any] = {}
    task_size_telemetry.attach_task_size_summary(payload, all_runs, all_runs, agy_config_dir=tmp_path)
    sz = _zone_by_key(payload["task_size_summary"]["views"]["subagents"]["zones"])

    gz = sz["gemini-surgeon"]
    assert gz["y_band"] == "full"
    assert gz["is_untimed"] is False
    assert gz["base_sps"] == pytest.approx(2.0)
    assert gz["y_min_s"] is None and gz["y_max_s"] == 1.5
    assert gz["y_min_ratio"] is None and gz["y_max_ratio"] == 1.35
    assert gz["total_runs"] == 13
    assert gz["below_min_runs"] == 1
    assert gz["over_max_runs"] == 1
    assert gz["slow_pace_s_runs"] == 1
    assert gz["fast_pace_s_runs"] == 0
    assert gz["slow_pace_ratio_runs"] == 2
    assert gz["fast_pace_ratio_runs"] == 0
    assert gz["in_bounds_s"] == 10
    assert gz["in_bounds_ratio"] == 9
    assert gz["affected_runs"] == 9
    assert gz["share_pct"] == round((9 / 13) * 100.0, 1)
    assert "fast runs included" in gz["evidence"]

    rz = sz["repo-scout"]
    assert rz["base_sps"] == pytest.approx(4.0)
    assert rz["y_min_s"] is None and rz["y_max_s"] == 1.5
    assert rz["y_min_ratio"] is None and rz["y_max_ratio"] == 1.35
    assert rz["fast_pace_s_runs"] == 0
    assert rz["fast_pace_ratio_runs"] == 0
    assert rz["slow_pace_s_runs"] == 0
    assert rz["slow_pace_ratio_runs"] == 1
    assert rz["in_bounds_s"] == 7
    assert rz["in_bounds_ratio"] == 6
    assert "fast runs included" in rz["evidence"]

    laz = sz["lead-architect"]
    assert laz["base_sps"] == pytest.approx(3.0)
    assert laz["fast_pace_s_runs"] == 0
    assert laz["fast_pace_ratio_runs"] == 0
    assert laz["in_bounds_s"] == 4
    assert laz["in_bounds_ratio"] == 4
    assert laz["share_pct"] == 100.0
    assert "fast runs included" in laz["lever"]

    tz = sz["test-auditor"]
    assert tz["y_band"] == "centerline"
    assert tz["is_untimed"] is True
    assert tz["base_sps"] is None
    assert tz["y_min_s"] is None and tz["y_max_s"] == 1.5
    assert tz["y_min_ratio"] is None and tz["y_max_ratio"] == 1.35
    assert tz["timed_runs"] == 0
    assert tz["total_runs"] == 4
    assert tz["below_min_runs"] == 1
    assert tz["over_max_runs"] == 1
    assert tz["slow_pace_s_runs"] == 0
    assert tz["fast_pace_s_runs"] == 0
    assert tz["slow_pace_ratio_runs"] == 0
    assert tz["fast_pace_ratio_runs"] == 0
    assert tz["in_bounds_s"] == 2
    assert tz["in_bounds_ratio"] == 2
    assert tz["affected_runs"] == 2
    assert tz["share_pct"] == 50.0

    for view in payload["task_size_summary"]["views"].values():
        for z in view.get("zones", []):
            for field in ("id", "entity_key", "severity", "rule", "label", "y_band", "lever", "evidence"):
                val = str(z.get(field) or "")
                assert not _BANNED_RE.search(val), f"Banned jargon in {field}: {val}"
            for field in ("lever", "evidence"):
                txt = str(z.get(field) or "")
                for forbidden in ("-2.0s", "0.5x", "0.5\u00d7"):
                    assert forbidden not in txt, f"Unexpected lower-bound wording {forbidden!r} in {field}: {txt}"


def _build_privacy_zones(raw_pid: str) -> list[dict[str, Any]]:
    """Build synthetic model and subagent zone payloads with leaks, inversions, None floors, and unknown keys."""
    return [
        {
            "id": "models:target_zone:hydrogen::H", "entity_key": "hydrogen::H",
            "severity": "target", "rule": "target_zone", "label": "Approved target zone",
            "x_min": 12, "x_max": 120, "y_band": "full",
            "y_min_s": -2.0, "y_max_s": 1.5, "y_min_ratio": -0.4, "y_max_ratio": 1.35,
            "base_sps": 2.1, "is_untimed": "yes",  # non-bool must be rejected -> False
            "affected_runs": 7, "total_runs": 10, "share_pct": 70.0,
            "in_bounds_s": 8, "in_bounds_ratio": 7, "timed_runs": 10,
            "below_min_runs": 1, "over_max_runs": 1,
            "slow_pace_s_runs": 0, "fast_pace_s_runs": 0,
            "slow_pace_ratio_runs": 1, "fast_pace_ratio_runs": 0,
            "contributors": [],
            "lever": f"Keep /home/fakeuser/secret-proj clean for {raw_pid} on box.lan 192.168.42.7.",
            "evidence": "Token fake-tok-99 should be scrubbed.",
            "raw_secret_path": "/home/fakeuser/.ssh/id_ed25519",
            "arbitrary_unknown_key": "leak-me",
        },
        {
            "id": "subagents:target_zone:repo-scout::H", "entity_key": "repo-scout::H",
            "severity": "target", "rule": "target_zone", "label": "Approved target zone",
            "x_min": 5, "x_max": 55, "y_band": "centerline",
            "y_min_s": 1.2, "y_max_s": -0.8,  # inverted -> clamps up to y_min_s (1.2)
            "y_min_ratio": 0.5, "y_max_ratio": 0.2,  # inverted -> clamps up to y_min_ratio (0.5)
            "base_sps": None, "is_untimed": True,
            "affected_runs": 2, "total_runs": 2, "share_pct": 100.0,
            "contributors": [], "lever": "Target corridor.", "evidence": "2 of 2 runs.",
        },
        {
            "id": "models:target_zone:carbon::M", "entity_key": "carbon::M",
            "severity": "target", "rule": "target_zone", "label": "Approved target zone",
            "x_min": 2, "x_max": 35, "y_band": "full",
            "y_min_s": None, "y_max_s": 1.5, "y_min_ratio": None, "y_max_ratio": 1.35,
            "base_sps": 1.8, "is_untimed": False,
            "affected_runs": 5, "total_runs": 5, "share_pct": 100.0,
            "in_bounds_s": 5, "in_bounds_ratio": 5, "timed_runs": 5,
            "below_min_runs": 0, "over_max_runs": 0,
            "slow_pace_s_runs": 0, "fast_pace_s_runs": 0,
            "slow_pace_ratio_runs": 0, "fast_pace_ratio_runs": 0,
            "contributors": [], "lever": "Target corridor.", "evidence": "5 of 5 runs.",
        },
    ]


def _build_privacy_sfp(raw_pid: str, raw_cid: str, direct_zones: list[dict[str, Any]]) -> dict[str, Any]:
    """Build a synthetic speed_first_pass payload for showcase depersonalization."""
    return {
        "by_project": [{"project_id": raw_pid, "project_name": "Secret Proj", "workspace": "/home/fakeuser/projects/secret-proj"}],
        "by_session": [{"project_id": raw_pid, "conversation_id": raw_cid, "short_id": raw_cid[:8], "title": "Private", "workspace": "/home/fakeuser/projects/secret-proj"}],
        "task_size_summary": {"schema_version": 1, "views": {
            "subagents": {"rows": [{"key": "repo-scout", "label": "Repo Scout", "runs": 2}], "top_handler_keys": ["repo-scout"], "buckets": [], "zones": [direct_zones[1]]},
            "models": {"rows": [{"key": "hydrogen", "label": "Hydrogen", "runs": 10}], "top_handler_keys": ["hydrogen"], "buckets": [], "zones": [direct_zones[0], direct_zones[2]]},
            "projects": {"rows": [{"key": raw_pid, "label": "Secret Proj", "runs": 10}], "top_handler_keys": [raw_pid], "buckets": [], "zones": []},
            "sessions": {"rows": [{"key": raw_cid, "label": "Private", "project_id": raw_pid, "short_id": raw_cid[:8], "runs": 10}], "top_handler_keys": [raw_cid], "buckets": [], "zones": []},
        }},
    }


def test_showcase_privacy_round_trip_target_zones(monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify showcase_privacy_zones preserves None floors & signed y_min_s, clamps inversions/negative ratios, and scrubs leaks."""
    spz = _load_script_mod("showcase_privacy_zones", SCRIPTS_DIR / "showcase_privacy_zones.py")
    ext = _load_script_mod("showcase_privacy_ext", SCRIPTS_DIR / "showcase_privacy_ext.py")
    eds = _load_script_mod("export_depersonalized_showcase", SCRIPTS_DIR / "export_depersonalized_showcase.py")
    monkeypatch.setattr(eds, "load_all_secret_values", lambda *a, **kw: set())

    dp = eds.ShowcaseDepersonalizer()
    dp._home_user, dp._secret_vals = "fakeuser", ["fake-tok-99"]
    raw_pid = "aaaaaaaa-1111-4111-8111-111111111111"
    raw_cid = "bbbbbbbb-2222-4222-8222-222222222222"
    direct_zones = _build_privacy_zones(raw_pid)

    canon_models = frozenset({"hydrogen", "carbon", "helium"})
    canon_roles = frozenset({"repo-scout", "gemini-surgeon"})
    all_canon = canon_models | canon_roles
    scrubbed_models = spz.scrub_task_size_zones(
        [direct_zones[0], direct_zones[2]], "models", dp, eds._scrub_dyn_ws, {}, {}, canon_models, all_canon, ext._tss_remap,
    )
    z0, z2 = scrubbed_models[0], scrubbed_models[1]
    assert z0["entity_key"] == "hydrogen::H"
    assert z0["rule"] == "target_zone" and z0["severity"] == "target"
    assert z0["y_min_s"] == -2.0 and z0["y_max_s"] == 1.5
    assert z0["y_min_ratio"] == 0.0 and z0["y_max_ratio"] == 1.35
    assert z0["is_untimed"] is False
    assert "raw_secret_path" not in z0 and "arbitrary_unknown_key" not in z0
    assert z2["entity_key"] == "carbon::M"
    assert z2["y_min_s"] is None and z2["y_max_s"] == 1.5
    assert z2["y_min_ratio"] is None and z2["y_max_ratio"] == 1.35

    z1 = spz.scrub_task_size_zones(
        [direct_zones[1]], "subagents", dp, eds._scrub_dyn_ws, {}, {}, canon_roles, all_canon, ext._tss_remap,
    )[0]
    assert z1["entity_key"] == "repo-scout::H" and z1["y_band"] == "centerline"
    assert z1["y_min_s"] == 1.2 and z1["y_max_s"] == 1.2
    assert z1["y_min_ratio"] == 0.5 and z1["y_max_ratio"] == 0.5
    assert z1["is_untimed"] is True

    sfp = _build_privacy_sfp(raw_pid, raw_cid, direct_zones)
    out = ext.depersonalize_speed_first_pass(sfp, dp, eds._scrub_dyn_ws)
    dumped = json.dumps(out)
    ext.assert_no_export_leaks(dumped, dp, {raw_cid}, set())
    for bad in (raw_pid, raw_cid, "fakeuser", "192.168.42.7", "box.lan", "fake-tok-99", "secret-proj", "leak-me"):
        assert bad not in dumped
    round_mz = out["task_size_summary"]["views"]["models"]["zones"][0]
    assert round_mz["y_min_s"] == -2.0 and round_mz["y_max_s"] == 1.5
    assert round_mz["y_min_ratio"] == 0.0
    assert round_mz["entity_key"] == "hydrogen::H" and round_mz["rule"] == "target_zone"
    round_mz_ff = out["task_size_summary"]["views"]["models"]["zones"][1]
    assert round_mz_ff["entity_key"] == "carbon::M"
    assert round_mz_ff["y_min_s"] is None and round_mz_ff["y_max_s"] == 1.5
    assert round_mz_ff["y_min_ratio"] is None and round_mz_ff["y_max_ratio"] == 1.35
