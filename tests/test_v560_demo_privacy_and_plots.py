"""Regression tests for v5.6.0 depersonalized real-data demo export, privacy invariants, and Plot Types Guide docs."""
from __future__ import annotations

import ast
import importlib.util
import json
import re
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
from PIL import Image

REPO_ROOT = Path(__file__).resolve().parent.parent
SCRIPTS_DIR = REPO_ROOT / "scripts"
WEB_DIR = REPO_ROOT / "web"
DOCS_DIR = REPO_ROOT / "docs"
ASSETS_DIR = DOCS_DIR / "assets"

for _p in (str(REPO_ROOT / "src"), str(SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)


def _load_mod(name: str, path: Path) -> Any:
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_v560_showcase_privacy_ext_budget_and_alias_determinism() -> None:
    ext = _load_mod("showcase_privacy_ext", SCRIPTS_DIR / "showcase_privacy_ext.py")
    ext_src = (SCRIPTS_DIR / "showcase_privacy_ext.py").read_text(encoding="utf-8")
    assert len(ext_src.splitlines()) <= 500
    for node in ast.walk(ast.parse(ext_src)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            assert (node.end_lineno or node.lineno) - node.lineno + 1 <= 100

    assert len(ext.REALISTIC_PROJECT_POOL) >= 32
    used: set[str] = set()
    for i in range(40):
        slug, disp = ext.pick_realistic_alias(f"private-proj-{i}", used)
        assert "sandbox-app-" not in slug
        assert not disp.lower().startswith("home ")
        assert slug not in used
        used.add(slug)

    assert ext.normalize_handoff_branch("main", False, None) == "main"
    assert ext.normalize_handoff_branch("develop", False, None) == "develop"
    assert ext.normalize_handoff_branch("private-lab/secret-branch", False, None).startswith("feat/wave-")

    guarded = ext.scrub_extra_text_guards(
        "url=https://sec.example/token123 host=nas.home.arpa box=dev.ts.net dir=/home/realperson",
        ["https://sec.example/token123"],
    )
    assert "token123" not in guarded
    assert "home.arpa" not in guarded
    assert "ts.net" not in guarded
    assert "/home/realperson" not in guarded


def test_v560_assert_no_export_leaks_negative_cases() -> None:
    ext = _load_mod("showcase_privacy_ext", SCRIPTS_DIR / "showcase_privacy_ext.py")
    real_pid = "11111111-2222-4333-8444-555555555555"
    real_cid = "deadbeef-1111-4111-8111-222233334444"
    dp = SimpleNamespace(
        _secret_vals=["https://hooks.example.invalid/t0k3n/xyz", 'val"withquote99'],
        _dynamic_ws={"priv-dyn-repo": "api-gateway"},
        _home_user="alicepriv",
        _pid_to_alias={real_pid: ("api-gateway", "API Gateway")},
        _short_id_map={"deadbeef": "a1b2c3d4"},
    )
    banned_hashes = {ext._h12("synthproj")}
    clean = 'code_health: {"host": "app-node.local", "path": "/home/dev/repo", "ip": "10.0.0.10"}'
    ext.assert_no_export_leaks(clean, dp, {real_cid}, banned_hashes)

    bad_payloads = [
        ('code_health: {"repo": "synthproj"}', "banned hash inside code_health"),
        ('relay_room: {"repo": "synthproj"}', "banned hash inside relay_room"),
        ("host=my_nas.lan", "underscore .lan hostname"),
        ("host=dev_box.ts.net", "underscore .ts.net hostname"),
        ("host=nas_01.home.arpa", "underscore .home.arpa hostname"),
        ("host=printer.local", "non-app-node.local .local hostname"),
        (r"path=C:\Users\alice\repo", "Windows C:\\Users path"),
        (json.dumps({"path": r"C:\Users\alice\repo"}), "JSON-escaped Windows C:\\\\Users path"),
        ("url=https://hooks.example.invalid/t0k3n/xyz", "secret containing slash"),
        (json.dumps({"s": 'val"withquote99'}), "JSON-escaped quote secret"),
        ("repo=priv-dyn-repo", "dynamic slug from dp._dynamic_ws"),
        ("owner=alicepriv", "bare dp._home_user"),
        (f"pid={real_pid}", "real project UUID from dp._pid_to_alias"),
        ('{"short_id": "deadbeef"}', "real short_id prefix"),
    ]
    for payload, label in bad_payloads:
        with pytest.raises(ValueError, match="Export privacy check failed"):
            ext.assert_no_export_leaks(payload, dp, {real_cid}, banned_hashes)
        assert label


def test_v560_build_showcase_scan_text_file_privacy(tmp_path: Path) -> None:
    bgs = _load_mod("build_github_showcase", SCRIPTS_DIR / "build_github_showcase.py")
    ip_pat = re.compile(r"\b(?:192\.168\.\d+\.\d+|10\.\d+\.\d+\.\d+|172\.(?:1[6-9]|2\d|3[01])\.\d+\.\d+)\b")

    clean_fp = tmp_path / "v9_settings.js"
    clean_fp.write_text("const x = dm.local?.input_per_1m_usd; const h = 'app-node.local';", encoding="utf-8")
    assert bgs._scan_text_file_privacy(clean_fp, "v9/v9_settings.js", set(), set(), None, ip_pat) == []

    for idx, bad in enumerate((
        "home-telemetry",
        "stem curriculum lab",
        "net-topology-anms",
        "host=my_nas.lan",
        "host=dev_box.ts.net",
        "host=nas_01.home.arpa",
        "host=printer.local",
    )):
        fp = tmp_path / f"bad_{idx}.js"
        fp.write_text(bad, encoding="utf-8")
        assert bgs._scan_text_file_privacy(fp, f"bad_{idx}.js", set(), set(), None, ip_pat), f"Missed {bad}"


def test_v560_repo_slug_and_env_file_secrets(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    ext = _load_mod("showcase_privacy_ext", SCRIPTS_DIR / "showcase_privacy_ext.py")

    assert ext.repo_slug_from_ws("/home/dev/agentic_workspace/projects/alpha-svc/worktrees/feat-1") == "alpha-svc"
    assert ext.repo_slug_from_ws("/home/dev/.gemini/antigravity/worktrees/beta-svc/feat-2") == "beta-svc"
    assert ext.repo_slug_from_ws("/home/dev/agentic_workspace/projects/gamma-svc") == "gamma-svc"
    assert ext.repo_slug_from_ws("") == ""

    env_file = tmp_path / "custom_secrets.env"
    env_file.write_text(
        "# comment\nSHORT_TOK=\"abc\"\nAPI_TOKEN=\"SuperSecretToken123\"\n"
        "WEBHOOK_URL=https://hooks.example.invalid/services/T00/B00/XYZ\nQUOTED_VAL='val\"withquote99'\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("AG_BRIDGE_ENV_FILE", str(env_file))
    secrets = ext.load_all_secret_values()
    assert "SuperSecretToken123" in secrets
    assert "https://hooks.example.invalid/services/T00/B00/XYZ" in secrets
    assert 'val"withquote99' in secrets
    assert "abc" not in secrets


def test_v560_depersonalize_speed_first_pass() -> None:
    ext = _load_mod("showcase_privacy_ext", SCRIPTS_DIR / "showcase_privacy_ext.py")
    eds = _load_mod("export_depersonalized_showcase", SCRIPTS_DIR / "export_depersonalized_showcase.py")
    dp = eds.ShowcaseDepersonalizer()
    dp._home_user = "alicepriv"
    raw_pid = "aaaaaaaa-1111-4111-8111-111111111111"
    raw_cid = "bbbbbbbb-2222-4222-8222-222222222222"
    aliased_pid = dp.uuid_alias(raw_pid)
    aliased_cid = dp.uuid_alias(raw_cid)

    sfp = {
        "by_project": [{
            "project_id": raw_pid,
            "project_name": "Secret Repo",
            "workspace": "/home/alicepriv/agentic_workspace/projects/secret-repo/worktrees/wt-1",
            "short_id": "deadbeef",
            "meta": {"note": "host=nas.home.arpa", "deep": ["box=dev.ts.net"]},
        }],
        "by_session": [{
            "project_id": raw_pid,
            "conversation_id": raw_cid,
            "short_id": raw_cid[:8],
            "title": "Secret Session",
            "workspace": "/home/alicepriv/.gemini/antigravity/worktrees/secret-repo/wt-2",
            "nested": {"host": "printer.local"},
        }],
        "effort_medians": {
            "projects": [{
                "key": f"{raw_pid}|high",
                "project_id": raw_pid,
                "effort": "high",
                "label": "Secret Repo (high)",
                "workspace": "/home/alicepriv/agentic_workspace/projects/secret-repo",
            }],
            "sessions": [{
                "key": f"{raw_cid}|low",
                "conversation_id": raw_cid,
                "effort": "low",
                "label": "Secret Session (low)",
            }],
        },
        "runs": [{
            "key": "gemini-4-hydrogen",
            "label": "Gemini 4 Hydrogen",
            "workspace": "/home/alicepriv/agentic_workspace/projects/secret-repo/worktrees/wt-3",
            "nested": {"path": "/home/alicepriv/notes"},
        }],
    }
    out_sfp = ext.depersonalize_speed_first_pass(sfp, dp, eds._scrub_dyn_ws)
    bp = out_sfp["by_project"][0]
    assert bp["short_id"] == ""
    assert "home.arpa" not in bp["meta"]["note"]
    assert "ts.net" not in bp["meta"]["deep"][0]
    assert "secret-repo" not in bp["workspace"]

    bs = out_sfp["by_session"][0]
    assert bs["short_id"] == aliased_cid[:8]
    assert "printer.local" not in bs["nested"]["host"]
    assert "secret-repo" not in bs["workspace"]

    assert out_sfp["effort_medians"]["projects"][0]["key"] == f"{aliased_pid}|high"
    assert "secret-repo" not in out_sfp["effort_medians"]["projects"][0]["workspace"]
    assert out_sfp["effort_medians"]["sessions"][0]["key"] == f"{aliased_cid}|low"

    run = out_sfp["runs"][0]
    assert run["workspace"].startswith("/home/dev/")
    assert "secret-repo" not in run["workspace"]
    assert "alicepriv" not in run["nested"]["path"]


def test_v560_depersonalize_difficulty_workload() -> None:
    ext = _load_mod("showcase_privacy_ext", SCRIPTS_DIR / "showcase_privacy_ext.py")
    eds = _load_mod("export_depersonalized_showcase", SCRIPTS_DIR / "export_depersonalized_showcase.py")
    dp = eds.ShowcaseDepersonalizer()
    dp._home_user = "alicepriv"
    raw_pid = "aaaaaaaa-1111-4111-8111-111111111111"
    aliased_pid = dp.uuid_alias(raw_pid)

    raw_cid = "bbbbbbbb-2222-4222-8222-222222222222"

    dw = {
        "projects": {
            "keys": ["outside-of-project", "ws:scratch-prototypes"],
            "layers": {"outside-of-project": [2, 3], "ws:scratch-prototypes": [5, 7]},
            "by_key": {
                "outside-of-project": {
                    "counts": {"easy": 1, "hard": 4},
                    "note": "host=nas.home.arpa",
                    "meta": {"host": "dev_box.ts.net", "path": "/home/alicepriv/repo", "cid": raw_cid},
                },
                "ws:scratch-prototypes": {
                    "counts": {"easy": 2, "medium": 3},
                    "note": "clean",
                },
            },
        },
        "project_last_ts": {
            "outside-of-project": "not-a-timestamp",
            "ws:scratch-prototypes": 1700000123.5,
            raw_pid: None,
        },
    }
    out_dw = ext.depersonalize_difficulty_workload(dw, dp)
    assert out_dw["projects"]["keys"] == ["ws:scratch-prototypes"]
    assert out_dw["projects"]["layers"]["ws:scratch-prototypes"] == [7, 10]
    merged = out_dw["projects"]["by_key"]["ws:scratch-prototypes"]
    assert merged["counts"] == {"easy": 3, "hard": 4, "medium": 3}
    merged_json = json.dumps(merged)
    assert "alicepriv" not in merged_json and "home.arpa" not in merged_json
    assert "ts.net" not in merged_json and raw_cid not in merged_json
    assert out_dw["project_last_ts"]["ws:scratch-prototypes"] == 1700000123.5
    assert isinstance(out_dw["project_last_ts"][aliased_pid], (int, float))


def test_v560_demo_snapshot_has_real_telemetry_and_clean_project_names() -> None:
    snap_path = WEB_DIR / "demo_snapshot.js"
    txt = snap_path.read_text(encoding="utf-8")
    assert "sandbox-app-" not in txt.lower()
    assert "home telemetry bus" not in txt.lower()
    assert "home telemetry" not in txt.lower()
    assert "stem curriculum lab" not in txt.lower()
    assert "net topology anms" not in txt.lower()

    # Confirm zero internal .lan/.ts.net/.home.arpa or non-app-node.local .local hostnames.
    assert not re.findall(r"\b[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*\.(?:lan|ts\.net|home\.arpa)\b", txt, re.I)
    assert not re.findall(r"(?<![A-Za-z0-9._-])(?!app-node\.local\b)[A-Za-z0-9_-]+(?:\.[A-Za-z0-9_-]+)*\.local\b", txt, re.I)

    # Confirm zero non-generic /home/<user>, /Users/<user>, or Windows C:\Users\<user> paths.
    generic_users = {"dev", "ubuntu", "app"}
    assert not [u for u in re.findall(r"/(?:home|Users)/([A-Za-z0-9._-]+)", txt) if u not in generic_users]
    assert not [u for u in re.findall(r"[A-Za-z]:\\+Users\\+([A-Za-z0-9._-]+)", txt) if u not in generic_users]

    # Confirm all 3 RFC1918 ranges (except scrubbed placeholder 10.0.0.10) are absent.
    for ip in re.findall(r"\b(?:192\.168|10\.\d+|172\.(?:1[6-9]|2\d|3[01]))\.\d+\.\d+\b", txt):
        assert ip == "10.0.0.10", f"Unscrubbed RFC1918 IP in demo_snapshot.js: {ip}"

    # Verify live v5.6.0 sections are present inside the exported bundle keys.
    for key in ('"speed_first_pass":', '"difficulty_workload":', '"daily_cost_by_pool":', '"workspace_series":'):
        assert key in txt, f"Missing live exported telemetry key {key} in web/demo_snapshot.js"

    # Confirm zero V2 suffix overflow on top_projects, speed_first_pass.by_project, or effort_medians.projects via node VM.
    import subprocess
    js = (
        "const fs=require('fs'), vm=require('vm');"
        f"const ctx={{window:{{}}}}; vm.runInNewContext(fs.readFileSync({json.dumps(str(snap_path))},'utf8'), ctx);"
        "const b=ctx.window.DEMO_SNAPSHOT.bundles.last_90d;"
        "const top=(b.project_hierarchy?.top_projects||[]).map(p=>p.project_name);"
        "const sfp=(b.speed_first_pass?.by_project||[]).map(p=>p.label);"
        "const em=(b.speed_first_pass?.effort_medians?.projects||[]).map(p=>p.label);"
        "const ws=(ctx.window.DEMO_SNAPSHOT.workspace_tree?.projects||[]).map(p=>p.project_name);"
        "console.log(JSON.stringify({ver:ctx.window.DEMO_SNAPSHOT.version,top,sfp,em,ws,runs:b.speed_first_pass?.total_runs||0,hasDw:Boolean(b.difficulty_workload?.models),hasDcp:Boolean(b.daily_cost_by_pool?.dates?.length)}));"
    )
    proc = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True)
    info = json.loads(proc.stdout.strip())
    assert info["ver"] == "5.6.4"
    assert info["runs"] > 0
    assert info["hasDw"] is True
    assert info["hasDcp"] is True
    v2_names = [n for n in (*info["top"], *info["sfp"], *info["em"], *info["ws"]) if re.search(r" V\d+\b", n)]
    assert not v2_names, f"Unexpected alias overflow names: {v2_names}"


def test_v560_docs_site_roadmap_and_png_metadata_hygiene() -> None:
    roadmap = (DOCS_DIR / "ROADMAP.md").read_text(encoding="utf-8")
    m = re.search(r"### NEXUS-5\.6\.0[\s\S]*?- \*\*Summary:\*\* ([^\n]+)", roadmap)
    assert m, "Missing NEXUS-5.6.0 summary in docs/ROADMAP.md"
    assert len(m.group(1)) < 1000, f"NEXUS-5.6.0 summary >= 1000 chars ({len(m.group(1))})"

    studio_tour = (DOCS_DIR / "STUDIO_TOUR.md").read_text(encoding="utf-8")
    assert "## Guide to Overwatch Plot Types" in studio_tour
    for term in (
        "Efficiency Map",
        "Workload Over Time",
        "Daily Cost",
        "Account and Access",
        "System and Community",
        "0%",
        "100%",
        "94%",
        "20 KB",
    ):
        assert term in studio_tour, f"Missing '{term}' in docs/STUDIO_TOUR.md"
    assert "Speed & First-Pass Success" not in studio_tour
    assert "Cost by Model & Subagent Role" not in studio_tour

    site_idx = (WEB_DIR / "site" / "index.html").read_text(encoding="utf-8")
    assert len(site_idx.splitlines()) <= 500
    assert 'id="plot-guide"' in site_idx
    assert "Four-Tab Settings" not in site_idx
    assert "Two-Speed Mobile-First Replies" not in site_idx

    site_docs = (WEB_DIR / "site" / "docs.html").read_text(encoding="utf-8")
    assert "Roadmap (5.6 &amp; 6.x)" in site_docs or "Roadmap (5.6 & 6.x)" in site_docs
    assert "Roadmap (5.3 & 5.4)" not in site_docs

    for png in (*ASSETS_DIR.glob("*.png"), *WEB_DIR.glob("demo_thumb_*.png")):
        with Image.open(png) as im:
            assert im.mode == "RGB", f"{png.name} mode should be RGB, got {im.mode}"
            assert not im.info, f"{png.name} has unstripped PNG metadata chunks: {list(im.info.keys())}"
