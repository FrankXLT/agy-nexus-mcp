#!/usr/bin/env python3
"""tests/test_v543_roles_complexity_colors_prototyper.py — Release 5.4.3 Hermetic Regression Suite."""
from __future__ import annotations

import copy
import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
from typing import Any

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT_DIR / "src"
V9_DIR = ROOT_DIR / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import agy_nexus  # noqa: E402
from agy_nexus import (  # noqa: E402
    handoff,
    handoff_templates,
    role_aliases,
    run_advisor,
    stats_series,
)

WILDCARD_CASES: tuple[tuple[str, str], ...] = (
    ("sprint19-sentinel", "primary-sentinel"),
    ("v960-argon-sentinel", "secondary-sentinel"),
    ("v3-argon-sentinel", "secondary-sentinel"),
    ("wave1-argon-sentinel", "secondary-sentinel"),
    ("foo-neon-sentinel", "secondary-sentinel"),
    ("bar-secondary-sentinel", "secondary-sentinel"),
    ("x-claude-sentinel", "partner-sentinel"),
    ("y-partner-sentinel", "partner-sentinel"),
    ("z-carbon-sentinel", "primary-sentinel"),
    ("a-primary-sentinel", "primary-sentinel"),
    ("research", "repo-scout"),
    ("custom-scout", "repo-scout"),
    ("my-flash-scout-2", "repo-scout"),
    ("wave2-architect", "lead-architect"),
    ("qa-auditor", "test-auditor"),
    ("ui-claude-specialist", "partner-specialist"),
    ("z-partner-specialist", "partner-specialist"),
    ("quota-failover", "partner-backup"),
    ("alt-partner-backup", "partner-backup"),
    ("chart-neon-surgeon", "gemini-specialist"),
    ("algo-argon-surgeon", "gemini-specialist"),
    ("my-gemini-specialist", "gemini-specialist"),
    ("ui-prototyper", "rapid-prototyper"),
    ("helium-proto-dash", "rapid-prototyper"),
    ("v1-helium-proto", "rapid-prototyper"),
    ("api-surgeon", "gemini-surgeon"),
    ("wave3-surgeon", "gemini-surgeon"),
)


@pytest.fixture(autouse=True)
def _isolate_v543_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Hermetically isolate HOME, AGY_* dirs, and repo discovery for tests."""
    data_dir = tmp_path / "antigravity"
    bg_dir = data_dir / "sidecar_data" / "ag-bridge-bg"
    cfg_dir = tmp_path / "config"
    for d in (data_dir, bg_dir, cfg_dir / "projects"):
        d.mkdir(parents=True, exist_ok=True)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("AGY_DATA_DIR", str(data_dir))
    monkeypatch.setattr(stats_series, "discover_registered_repos", lambda **kw: [])
    monkeypatch.setattr(stats_series, "read_relay_cockpit_signals", lambda **kw: {})
    return {"data": data_dir, "bg": bg_dir, "cfg": cfg_dir}


def _run_node_vm(tmp_path: Path, name: str, files: list[str], body: str) -> dict[str, Any]:
    """Execute a Node VM probe against web/v9 modules and parse its JSON output."""
    node_bin = shutil.which("node")
    assert node_bin, "node binary is required for v9 frontend VM regression checks"
    probe = tmp_path / name
    loads = "\n".join(
        f'vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / f))}, "utf-8"), ctx);'
        for f in files
    )
    script = f"""
const assert = require("assert");
const fs = require("fs");
const vm = require("vm");
const store = {{}};
const elems = {{}};
const mkEl = (id, tag = "div") => {{
  if (elems[id]) return elems[id];
  const attrs = {{}}, cls = new Set(), ds = {{}}, listeners = {{}};
  const el = {{
    id, tagName: tag.toUpperCase(), innerHTML: "", textContent: "", value: "", clientWidth: 960, clientHeight: 260,
    style: {{}}, dataset: ds,
    classList: {{
      add: (...c) => c.forEach((x) => cls.add(x)),
      remove: (...c) => c.forEach((x) => cls.delete(x)),
      toggle: (c, f) => (f === undefined ? (cls.has(c) ? cls.delete(c) : cls.add(c)) : (f ? cls.add(c) : cls.delete(c))),
      contains: (c) => cls.has(c),
    }},
    getAttribute: (k) => (k === "class" ? Array.from(cls).join(" ") : (attrs[k] !== undefined ? attrs[k] : null)),
    setAttribute: (k, v) => {{ attrs[k] = String(v); }},
    removeAttribute: (k) => {{ delete attrs[k]; }},
    addEventListener: (ev, fn) => {{ (listeners[ev] = listeners[ev] || []).push(fn); }},
    closest: () => null, querySelector: () => null, querySelectorAll: () => [],
  }};
  elems[id] = el;
  return el;
}};
const docTheme = {{ theme: "white" }};
const ctx = {{
  console, Math, Date, Number, String, Array, Object, Boolean, Set, Map, JSON, RegExp, Intl, URLSearchParams, WeakSet, WeakMap,
  setTimeout, clearTimeout, requestAnimationFrame: (fn) => {{ fn(); return 1; }}, cancelAnimationFrame: () => {{}},
  localStorage: {{ getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => {{ store[k] = String(v); }}, removeItem: (k) => {{ delete store[k]; }} }},
  sessionStorage: {{ getItem: () => null, setItem: () => {{}}, removeItem: () => {{}} }},
  innerWidth: 1440, location: {{ search: "", hash: "#analytics", pathname: "/web", hostname: "localhost" }},
  history: {{ replaceState: () => {{}} }}, addEventListener: () => {{}}, removeEventListener: () => {{}}, dispatchEvent: () => {{}},
  CustomEvent: function(type, init) {{ return {{ type, detail: init && init.detail }}; }},
  document: {{
    documentElement: {{
      dataset: docTheme,
      getAttribute: (k) => (k === "data-theme" ? docTheme.theme : null),
      setAttribute: (k, v) => {{ if (k === "data-theme") docTheme.theme = String(v); }},
    }},
    readyState: "complete", getElementById: (id) => mkEl(id), querySelector: () => null, querySelectorAll: () => [], addEventListener: () => {{}},
  }},
}};
ctx.window = ctx.globalThis = ctx;
{loads}
{body}
"""
    probe.write_text(script, encoding="utf-8")
    proc = subprocess.run([node_bin, str(probe)], cwd=str(ROOT_DIR), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _extract_css_vars(css_text: str, selector_marker: str) -> dict[str, str]:
    """Parse --var: val declarations inside a top-level theme block in v9_palettes.css."""
    idx = css_text.index(selector_marker)
    brace_open = css_text.index("{", idx)
    brace_close = css_text.index("}", brace_open)
    block = css_text[brace_open + 1 : brace_close]
    return {
        m.group(1): m.group(2).strip()
        for m in re.finditer(r"(--v9-[a-z0-9-]+)\s*:\s*([^;]+);", block)
    }


def test_v543_12_role_roster_and_hydrogen_restoration() -> None:
    """Verify permanent 12-role roster, backward-compat aliases, Hydrogen restoration, and agent specs."""
    assert len(role_aliases.CANONICAL_12_ROLES) == 12
    assert len(role_aliases.SUBAGENT_11_ROLES) == 11
    assert role_aliases.SUBAGENT_TOP_CAP == 12
    assert role_aliases.CANONICAL_11_ROLES == role_aliases.CANONICAL_12_ROLES
    assert role_aliases.SUBAGENT_10_ROLES == role_aliases.SUBAGENT_11_ROLES

    for role in ("gemini-surgeon", "test-auditor"):
        spec = role_aliases.CANONICAL_ROLE_SPECS[role]
        assert spec["default_model_key"] == "hydrogen"
        assert spec["targetModel"] == "Gemini 4 Hydrogen"

    scout = role_aliases.CANONICAL_ROLE_SPECS["repo-scout"]
    assert scout["default_model_key"] == "hydrogen"
    assert scout["targetModel"] == "Gemini 4 Hydrogen"
    assert scout["effort"] == "Medium"
    assert scout["tool_class"] == "RO+Ex"

    proto = role_aliases.CANONICAL_ROLE_SPECS["rapid-prototyper"]
    assert proto["default_model_key"] == "helium"
    assert proto["targetModel"] == "Gemini Helium"
    assert proto["effort"] == "High"
    assert proto["tool_class"] == "RW+Ex"
    assert proto["pool"] == "google"
    assert proto["is_subagent"] is True
    assert proto["shell_free"] is False

    proto_md = (ROOT_DIR / "agents" / "rapid-prototyper.md").read_text(encoding="utf-8")
    for token in ("Strong-Spec Guardrail Contract", "390px", "860px", "1440px", "Keep Worktree OFF"):
        assert token in proto_md
    for agent_name in ("gemini-surgeon.md", "test-auditor.md"):
        agent_md = (ROOT_DIR / "agents" / agent_name).read_text(encoding="utf-8")
        assert 'targetModel: "Gemini 4 Hydrogen"' in agent_md
    scout_md = (ROOT_DIR / "agents" / "repo-scout.md").read_text(encoding="utf-8")
    assert 'targetModel: "Gemini 4 Hydrogen"' in scout_md
    assert 'difficultyLevel: "Medium"' in scout_md


def test_v543_wildcard_role_rollup_and_slot_map() -> None:
    """Verify Python wildcard prefix/suffix role resolution and non-mutating slot rollup."""
    for raw_role, expected_canonical in WILDCARD_CASES:
        assert role_aliases.resolve_canonical_role(raw_role) == expected_canonical, raw_role

    raw_slots = {
        "sprint19-sentinel": {"2026-10-15T10": 3, "2026-11-02T09": 2},
        "z-carbon-sentinel": {"2026-10-15T10": 4, "2026-11-03T11": 1},
        "v960-argon-sentinel": {"2026-10-16T12": 5},
        "foo-neon-sentinel": {"2026-10-16T12": 6},
        "research": {"2026-10-17T08": 7},
        "my-flash-scout-2": {"2026-10-17T08": 8},
        "helium-proto-dash": {"2026-11-04T15": 9},
        "ui-prototyper": {"2026-11-04T15": 10},
    }
    snapshot = copy.deepcopy(raw_slots)
    rolled = role_aliases.rollup_slot_map_by_canonical_role(raw_slots)
    assert raw_slots == snapshot
    assert rolled["primary-sentinel"] == {"2026-10-15T10": 7, "2026-11-02T09": 2, "2026-11-03T11": 1}
    assert rolled["secondary-sentinel"] == {"2026-10-16T12": 11}
    assert rolled["repo-scout"] == {"2026-10-17T08": 15}
    assert rolled["rapid-prototyper"] == {"2026-11-04T15": 19}


def test_v543_subagent_series_normalization_and_cap_12(_isolate_v543_env: dict[str, Path]) -> None:
    """Verify historical Oct/Nov 2026 legacy subagent keys normalize into all 12 canonical series."""
    s1_sub_steps = {
        "sprint19-sentinel": {"2026-10-12T10": 12, "2026-11-08T14": 8},
        "v960-argon-sentinel": {"2026-10-14T11": 9, "2026-11-10T16": 6},
        "research": {"2026-10-18T09": 15, "2026-11-12T12": 5},
        "helium-proto-ui": {"2026-10-20T13": 7, "2026-11-15T17": 11},
        "wave3-surgeon": {"2026-10-21T10": 20, "2026-11-16T10": 14},
    }
    s1_sub_toks = {k: {s: v * 100 for s, v in sm.items()} for k, sm in s1_sub_steps.items()}
    s1_sub_cost = {k: {s: v * 10_000 for s, v in sm.items()} for k, sm in s1_sub_steps.items()}
    subagent_list = [{"role": r, "runs": 2, "steps": 10} for r in role_aliases.CANONICAL_12_ROLES]

    res = stats_series.build_series_and_project_hierarchy(
        period_key="year",
        trimmed_days=["2026-10-12", "2026-10-14", "2026-10-18", "2026-10-20", "2026-10-21", "2026-11-08", "2026-11-10", "2026-11-12", "2026-11-15", "2026-11-16"],
        today_iso="2026-11-30",
        now_hour=23,
        s1_tot_steps={"2026-10-12T10": 12},
        s1_tot_toks={"2026-10-12T10": 1200},
        s1_mod_steps={},
        s1_mod_toks={},
        s1_sub_steps=s1_sub_steps,
        s1_sub_toks=s1_sub_toks,
        s1_sub_cost=s1_sub_cost,
        s1_ws_steps={},
        all_ws_list=[],
        subagent_list=subagent_list,
        root_sess_stats={},
        db_convs={},
        projects_map={},
        tree_bundle={"projects": []},
        bg_dir=_isolate_v543_env["bg"],
    )
    sub_series = res["subagent_series"]
    assert sub_series["keys"] == list(role_aliases.CANONICAL_12_ROLES)
    assert "other-subagents" not in sub_series["keys"]

    dates = sub_series["dates"]
    oct_idx = [i for i, d in enumerate(dates) if d.startswith("2026-10")]
    nov_idx = [i for i, d in enumerate(dates) if d.startswith("2026-11")]
    for role, oct_exp, nov_exp in (
        ("primary-sentinel", 12, 8),
        ("secondary-sentinel", 9, 6),
        ("repo-scout", 15, 5),
        ("rapid-prototyper", 7, 11),
        ("gemini-surgeon", 20, 14),
    ):
        arr = sub_series["layers"][role]
        assert sum(arr[i] for i in oct_idx) == oct_exp
        assert sum(arr[i] for i in nov_idx) == nov_exp
        assert sum(sub_series["token_layers"][role][i] for i in oct_idx) == oct_exp * 100
        assert sum(sub_series["cost_layers"][role][i] for i in nov_idx) == pytest.approx(nov_exp * 0.01)


def _assert_palette_css_parity(theme_colors: dict[str, Any]) -> None:
    """Assert v9_palettes.css complexity-role and deprecated-model tokens match JS fallbacks."""
    css_text = (V9_DIR / "v9_palettes.css").read_text(encoding="utf-8")
    white_vars = _extract_css_vars(css_text, ':root, [data-theme="white"] {')
    paper_vars = _extract_css_vars(css_text, '[data-theme="paper"] {')
    dark_paper_vars = _extract_css_vars(css_text, '[data-theme="dark-paper"] {')
    dark_vars = _extract_css_vars(css_text, '[data-theme="dark"] {')

    for theme_vars in (white_vars, paper_vars, dark_paper_vars, dark_vars):
        for k, val in theme_vars.items():
            if k.startswith(("--v9-dep-", "--v9-role-")):
                assert "!important" not in val
                assert "color-mix(" not in val
        assert theme_vars["--v9-role-other"].startswith("rgba(")
    assert ":root,\n  [data-theme=\"white\"]," in css_text
    assert "--v9-sunset-muted: #475569;" in css_text
    assert "--v9-sunset-muted: #94A3B8;" in css_text

    for theme, css_vars, teal_hex in (("white", white_vars, "#0D9488"), ("dark", dark_vars, "#2DD4BF")):
        tc = theme_colors[theme]
        assert tc["surgeonOverrides"] == [teal_hex, teal_hex, teal_hex]
        for role, col in tc["roles"].items():
            assert col == css_vars[f"--v9-role-{role}"], (theme, role, col)
        assert len({tc["roles"]["lead-architect"], tc["roles"]["swarm-orchestrator"], tc["roles"]["primary-sentinel"]}) == 3
        assert len({
            tc["roles"]["gemini-specialist"], tc["roles"]["secondary-sentinel"],
            tc["roles"]["partner-sentinel"], tc["roles"]["partner-specialist"], tc["roles"]["partner-backup"],
        }) == 5
        for low_role in ("rapid-prototyper", "test-auditor", "repo-scout"):
            assert tc["roles"][low_role].startswith("rgba(")
        assert len({tc["roles"]["rapid-prototyper"], tc["roles"]["test-auditor"], tc["roles"]["repo-scout"]}) == 3

        dep = tc["dep"]
        for dk, dcol in dep.items():
            assert dcol.startswith("rgba("), (theme, dk, dcol)
            assert dcol not in ("#64748B", "#94A3B8")
        assert dep["group"] == css_vars["--v9-dep-group"]
        assert dep["argon"] == css_vars["--v9-dep-0"]
        assert dep["flash_3_8"] == css_vars["--v9-dep-1"]
        assert dep["gpt_oss_120b"] == css_vars["--v9-dep-2"]
        assert len(set(dep.values())) == 4


def test_v543_node_vm_colors_deprecated_rollup_and_css_parity(tmp_path: Path) -> None:
    """Verify JS wildcard rollup, permanent complexity colors, deprecated blends, Cap 12 table, and CSS parity."""
    body = f"""
const V9 = ctx.AgyV9;
for (const [raw, exp] of {json.dumps(WILDCARD_CASES)}) {{
  assert.strictEqual(V9.resolveCanonicalRole(raw), exp, `Mismatch for ${{raw}}`);
}}
const sampleRoles = [
  "lead-architect", "swarm-orchestrator", "primary-sentinel", "gemini-specialist",
  "secondary-sentinel", "partner-sentinel", "partner-specialist", "partner-backup",
  "gemini-surgeon", "rapid-prototyper", "test-auditor", "repo-scout",
];
const themeColors = {{}};
for (const theme of ["white", "dark"]) {{
  ctx.document.documentElement.setAttribute("data-theme", theme);
  V9.state.theme = theme;
  const roles = {{}};
  for (const r of sampleRoles) roles[r] = V9.getRolePoolColor(r);
  const surgeonOverrides = ["helium", "hydrogen", "carbon"].map((mk) =>
    V9.getRolePoolColor({{ role: "gemini-surgeon", dominant_model_key: mk }})
  );
  const dep = {{
    group: V9.getDeprecatedGroupColor(),
    argon: V9.getDeprecatedModelColor("argon"),
    flash_3_8: V9.getDeprecatedModelColor("flash_3_8"),
    gpt_oss_120b: V9.getDeprecatedModelColor("gpt_oss_120b"),
  }};
  themeColors[theme] = {{ roles, surgeonOverrides, dep }};
}}
ctx.document.documentElement.setAttribute("data-theme", "white");
V9.state.theme = "white";
const mkRows = (roles, reg) => roles.map((r, i) => ({{
  role: r, runs: 10 + i, steps: 100 + i * 5, tokens: 1000 + i * 50,
  dominant_model_key: i % 2 === 0 ? "hydrogen" : "carbon", ...(reg ? {{ is_registered: true }} : {{}}),
}}));
V9.WorkloadTables.renderSubagentSection({{ subagent_list: mkRows({json.dumps(list(role_aliases.SUBAGENT_11_ROLES))}, false) }});
const tbody11Html = ctx.document.getElementById("v9SubagentTableBody").innerHTML;
V9.WorkloadTables.renderSubagentSection({{ subagent_list: mkRows({json.dumps(list(role_aliases.CANONICAL_12_ROLES))}, true) }});
const tbody12Html = ctx.document.getElementById("v9SubagentTableBody").innerHTML;
console.log(JSON.stringify({{ themeColors, tbody11Html, tbody12Html }}));
"""
    out = _run_node_vm(
        tmp_path,
        "v543_frontend.cjs",
        ["v9_ui_shared.js", "v9_state.js", "v9_workload_tables.js", "v9_charts.js"],
        body,
    )
    _assert_palette_css_parity(out["themeColors"])
    for role in role_aliases.SUBAGENT_11_ROLES:
        assert f'data-solo-key="{role}"' in out["tbody11Html"]
    assert "Other Roles" not in out["tbody11Html"]
    for role in role_aliases.CANONICAL_12_ROLES:
        assert f'data-solo-key="{role}"' in out["tbody12Html"]
    assert "Other Roles" not in out["tbody12Html"]
    assert 'data-sub-rollup="other"' not in out["tbody12Html"]


def test_v543_run_advisor_and_strong_spec_guardrail() -> None:
    """Verify Run Advisor Hydrogen default, Helium prototype routing, and Strong-Spec Guardrail injection."""
    healthy_quota = {
        "pools": {
            "google": {"bucket_weekly": {"remaining_pct": 85.0}},
            "claude": {"bucket_weekly": {"remaining_pct": 90.0}},
        }
    }
    fast_setup = run_advisor.choose_recommended_setup(
        execution_mode="fast",
        quota_info=healthy_quota,
        title="Fix quota pill spacing",
        branch="develop",
    )
    assert fast_setup["model"] == "Gemini 4 Hydrogen"
    assert fast_setup["surgeon_role"] == "gemini-surgeon"
    assert fast_setup["worktree_recommendation"] == "Keep Worktree OFF"

    for proto_kw in ({"target_agent_role": "rapid-prototyper"}, {"handoff_mode": "prototype"}):
        p_setup = run_advisor.choose_recommended_setup(
            quota_info=healthy_quota,
            title="Explore layout composition",
            branch="develop",
            **proto_kw,
        )
        assert p_setup["model"] == "Gemini Helium"
        assert p_setup["surgeon_role"] == "rapid-prototyper"
        assert p_setup["worktree_recommendation"] == "Keep Worktree OFF"
        assert p_setup["requires_worktree"] is False
        assert p_setup["worktree_optional"] is True
        assert p_setup["standalone_scratch_allowed"] is True
        assert p_setup["is_prototype"] is True
        assert p_setup["guardrail_contract"] == "strong_spec_quiet_ui_connectivity"

    p_parallel = run_advisor.choose_recommended_setup(
        quota_info=healthy_quota,
        title="Explore layout composition",
        branch="develop",
        handoff_mode="prototype",
        parallel_writer_active=True,
    )
    assert p_parallel["worktree_recommendation"] == "New Worktree ON"

    for fn_call in (
        lambda **kw: handoff_templates.build_execution_lifecycle_footer("plan", kw.get("hm", "feature_update"), "UI layout exploration", target_agent_role=kw.get("role", "")),
        lambda **kw: handoff_templates.build_existing_session_lifecycle_text("plan", kw.get("hm", "feature_update"), "UI layout exploration", "Stage locally", target_agent_role=kw.get("role", "")),
    ):
        for kw in ({"hm": "prototype"}, {"role": "rapid-prototyper"}):
            txt = fn_call(**kw)
            for req in ("Hard Invariants", "Quiet UI", "390px", "860px", "1440px", "Bounded Exploratory Envelope"):
                assert req in txt
        everyday_txt = fn_call(hm="feature_update", role="gemini-surgeon")
        assert "Gemini 4 Hydrogen" in everyday_txt

    assert handoff.MODE_MAPPING["prototype"] == "prototype"
    assert handoff.MODE_MAPPING["rapid_prototype"] == "prototype"


def test_v543_version_metadata() -> None:
    """Verify Release 5.6.3 version metadata parity across package, pyproject.toml, and server.json."""
    assert agy_nexus.__version__ == "5.6.5"
    pyproject_text = (ROOT_DIR / "pyproject.toml").read_text(encoding="utf-8")
    assert 'version = "5.6.5"' in pyproject_text
    server_meta = json.loads((ROOT_DIR / "server.json").read_text(encoding="utf-8"))
    assert server_meta["version"] == "5.6.5"
    assert server_meta["packages"][0]["identifier"] == "ghcr.io/frankxlt/agy-nexus-mcp:5.6.5"


def test_v543_sentinel_p1_regressions(tmp_path: Path, _isolate_v543_env: dict[str, Path]) -> None:
    """Verify Sentinel P1 fixes across dispatch gating, partner markers, prototype guards, ticket persistence, and color checks."""
    from agy_nexus import handoff_queue

    for bad_role in ("wave1-secondary-sentinel", "foo-surgeon", "research", "ui-prototyper"):
        assert handoff_templates.normalize_target_agent_role(bad_role) == "", bad_role
    assert handoff_templates.normalize_target_agent_role("rapid-prototyper") == "rapid-prototyper"

    for raw_partner, forbidden in (
        ("claude-surgeon", "gemini-surgeon"),
        ("partner-surgeon", "gemini-surgeon"),
        ("opus-sentinel", "primary-sentinel"),
        ("sonnet-sentinel", "primary-sentinel"),
    ):
        assert role_aliases.resolve_canonical_role(raw_partner) != forbidden
    assert role_aliases.resolve_canonical_role("@argon-sentinel") == "secondary-sentinel"

    mode, coerced, reason = handoff_templates.resolve_execution_mode_with_reason("fast", "prototype", "", False, False)
    assert mode == "plan" and coerced is True and "prototype" in reason.lower()
    assert run_advisor.is_compact_task("fast", "", "prototype") is False
    assert handoff_templates.is_surgical_fast_path("fast", "prototype", "") is False
    assert handoff_templates.is_surgical_fast_path("fast", "bug_or_visual_fix", "", target_agent_role="rapid-prototyper") is False

    low_google_quota = {
        "pools": {
            "google": {"bucket_weekly": {"remaining_pct": 12.0}},
            "claude": {"bucket_weekly": {"remaining_pct": 92.0}},
        }
    }
    proto_low = run_advisor.choose_recommended_setup(
        quota_info=low_google_quota, handoff_mode="prototype", title="Rapid prototype panel", branch="develop",
    )
    assert proto_low["model"] == "Gemini Helium" and proto_low["surgeon_role"] == "rapid-prototyper"
    card = run_advisor.build_launch_card(
        {"model": "Claude Sonnet 5.5", "surgeon_role": "gemini-surgeon", "ide_mode": "Plan"}, title="Cross-pool check",
    )
    assert "partner-specialist" in card and "gemini-surgeon" not in card

    tk = handoff_queue.record_handoff_ticket(
        _isolate_v543_env["bg"], full_markdown="proto spec", chars_written=10, repo_slug="demo-app",
        title="Proto Ticket", handoff_mode="prototype", target_agent_role="rapid-prototyper",
    )
    assert tk["target_agent_role"] == "rapid-prototyper"
    handoff_src = (SRC_DIR / "agy_nexus" / "handoff.py").read_text(encoding="utf-8")
    assert "PROTOTYPE_API_RUN_UNSUPPORTED" in handoff_src and "is_prototype_dispatch" in handoff_src

    col_files = ("v9_ui_shared.js", "v9_spark_bars.js", "v9_caliper_bars.js", "v9_workload_tables.js", "v9_charts.js", "v9_billing_pool_chart.js")
    regexes = [re.search(r"const VALID_COL_RE = (/.+/);", (V9_DIR / f).read_text(encoding="utf-8")).group(1) for f in col_files]
    assert len(set(regexes)) == 1
    assert handoff_templates.normalize_target_agent_role("rapid_prototyper") == "rapid-prototyper"
    assert handoff_templates.normalize_target_agent_role("@rapid-prototyper") == "rapid-prototyper"
    assert handoff_templates.resolve_partner_mode("partner_specialist") is True
    proto_fast_role = run_advisor.choose_recommended_setup(
        execution_mode="fast", task_size_hint="small_fix", handoff_mode="feature_update",
        target_agent_role="rapid-prototyper", api_budget_ok=True, launcher_api_capable=True, branch="develop",
    )
    assert proto_fast_role["ide_mode"] == "Plan" and proto_fast_role["task_size"] == "big_build"
    assert proto_fast_role["background_api_run_eligible"] is False
    out = _run_node_vm(
        tmp_path, "v543_p1_colors.cjs", ["v9_ui_shared.js", "v9_state.js"],
        f"""
const rx = {regexes[0]};
const accepted = ["GrayText", "CanvasText", "hsla(210, 50%, 50%, 0.4)", "var(--v9-dep-0, #fff)"].map((c) => rx.test(c));
const rejected = ["javascript:alert(1)", "red;background:url(x)"].map((c) => rx.test(c));
const pGuard = ["claude-architect", "partner-auditor", "opus-sentinel", "sonnet-surgeon"].map((r) => ctx.AgyV9.resolveCanonicalRole(r));
ctx.document.documentElement.setAttribute("data-theme", "white");
ctx.AgyV9.state.theme = "white";
const sunsetCol = ctx.AgyV9.getModelColor({{ model_key: "custom-model", deprecated: false, is_sunset: true }});
const depCol = ctx.AgyV9.getDeprecatedModelColor("custom-model");
console.log(JSON.stringify({{ accepted, rejected, pGuard, sunsetCol, depCol }}));
""",
    )
    assert out["accepted"] == [True, True, True, True]
    assert out["rejected"] == [False, False]
    assert out["pGuard"] == ["claude-architect", "partner-auditor", "opus-sentinel", "sonnet-surgeon"]
    assert out["sunsetCol"] == out["depCol"] and out["sunsetCol"].startswith("rgba(")

