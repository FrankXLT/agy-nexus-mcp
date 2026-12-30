"""tests/test_v545_target_guide_rebalance.py — Release 5.4.5 Hydrogen-First Target Guide Regression Suite."""
from __future__ import annotations

import json
import re
import subprocess
from pathlib import Path

import agy_nexus
from agy_nexus import catalog_report, catalog_sync, catalog_validator, model_pricing

REPO_ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = REPO_ROOT / "web"
V9_DIR = WEB_DIR / "v9"

EXPECTED_ULTRA_20X: dict[str, float] = {
    "hydrogen": 45.0,
    "carbon": 20.0,
    "neon": 20.0,
    "helium": 5.0,
    "claude_sonnet_5_5": 7.0,
    "claude_opus_5_5": 3.0,
    "argon": 0.0,
    "flash_3_8": 0.0,
    "gpt_oss_120b": 0.0,
}

EXPECTED_ULTRA_5X: dict[str, float] = {
    "hydrogen": 38.0,
    "carbon": 17.0,
    "neon": 15.0,
    "helium": 5.0,
    "claude_sonnet_5_5": 17.0,
    "claude_opus_5_5": 8.0,
    "argon": 0.0,
    "flash_3_8": 0.0,
    "gpt_oss_120b": 0.0,
}


def test_catalog_rev4_strict_schema_epochs_and_file_budgets() -> None:
    """Verify catalog revision 4 validates strictly, preserves historical epochs, and stays <=500L."""
    ok, errs, info = catalog_validator.validate_catalog_files_strict(
        catalog_sync.REPO_CATALOG_PATH,
        catalog_sync.REPO_LEDGER_PATH,
        schemas_dir=catalog_sync.DATA_DIR / "schemas",
        require_jsonschema=True,
    )
    assert ok is True and errs == []
    assert info["jsonschema_checked"] is True
    assert int(info["catalog_revision"]) >= 4
    assert info["model_count"] == 9

    cat = json.loads(catalog_sync.REPO_CATALOG_PATH.read_text(encoding="utf-8"))
    led = json.loads(catalog_sync.REPO_LEDGER_PATH.read_text(encoding="utf-8"))
    assert int(cat["catalog_revision"]) >= 4 and cat["catalog_revision"] == led["catalog_revision"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(cat["updated_at"]))
    assert cat["updated_at"] >= "2026-12-21"
    assert cat["catalog_version"] == cat["updated_at"]
    assert led["updated_at"] == cat["updated_at"]

    assert any(
        ep.get("effective_from") == "2026-12-18" and ep.get("verified_at") == "2026-12-18"
        for ep in led["models"]["helium"]["rate_epochs"]
    )
    assert any(ep.get("effective_from") == "2026-12-01" for ep in led["models"]["carbon"]["rate_epochs"])
    assert any(ep.get("effective_from") == "2027-01-01" for ep in led["models"]["flash_3_8"]["rate_epochs"])

    for rel in ("src/agy_nexus/data/model_catalog.json", "src/agy_nexus/data/cost_ledger.json"):
        size_bytes = (REPO_ROOT / rel).stat().st_size
        assert size_bytes <= catalog_validator.MAX_CATALOG_BYTES, (
            f"{rel} exceeded {catalog_validator.MAX_CATALOG_BYTES}B budget ({size_bytes}B)"
        )

    for rel, max_lines in (
        ("CHANGELOG.md", 450),
        ("docs/WORKFLOWS.md", 500),
        ("docs/workflows/wf_03_06_09_studio_and_site.md", 500),
        ("docs/workflows/wf_07_08_11_12_platform_git.md", 500),
        ("web/v9/v9_demo_quota.js", 500),
        ("tests/test_v545_target_guide_rebalance.py", 500),
    ):
        line_count = len((REPO_ROOT / rel).read_text(encoding="utf-8").splitlines())
        assert line_count <= max_lines, f"{rel} exceeded {max_lines}L budget ({line_count}L)"


def test_hydrogen_first_target_allocations_and_pool_splits() -> None:
    """Verify exact float target_pct maps and 90/10 + 75/25 Google-to-Partner pool ratios."""
    cat = json.loads(catalog_sync.REPO_CATALOG_PATH.read_text(encoding="utf-8"))
    by_key = {m["key"]: m for m in cat["models"]}
    assert set(by_key.keys()) == set(EXPECTED_ULTRA_20X.keys())

    for mk in EXPECTED_ULTRA_20X:
        tmap = by_key[mk]["antigravity_ide"]["target_pct"]
        assert isinstance(tmap["ultra-20x"], float), f"{mk} ultra-20x must be float"
        assert isinstance(tmap["ultra-5x"], float), f"{mk} ultra-5x must be float"
        assert tmap["ultra-20x"] == EXPECTED_ULTRA_20X[mk]
        assert tmap["ultra-5x"] == EXPECTED_ULTRA_5X[mk]

    assert round(sum(EXPECTED_ULTRA_20X.values()), 6) == 100.0
    assert round(sum(EXPECTED_ULTRA_5X.values()), 6) == 100.0

    map_20x = model_pricing.get_target_allocation_map("ultra-20x")
    map_5x = model_pricing.get_target_allocation_map("ultra-5x")
    for mk, exp in EXPECTED_ULTRA_20X.items():
        assert map_20x[mk]["target_pct"] == exp
    for mk, exp in EXPECTED_ULTRA_5X.items():
        assert map_5x[mk]["target_pct"] == exp

    split_20x = model_pricing.get_pool_target_split("ultra-20x")
    split_5x = model_pricing.get_pool_target_split("ultra-5x")
    assert (split_20x["google_target_pct"], split_20x["partner_target_pct"], split_20x["label"]) == (90.0, 10.0, "90/10")
    assert (split_5x["google_target_pct"], split_5x["partner_target_pct"], split_5x["label"]) == (75.0, 25.0, "75/25")


def test_pricing_history_and_demo_quota_rev4_upgrade_vm() -> None:
    """Verify docs/PRICING_HISTORY.md sync and v9_demo_quota.js decorate() rev-3->rev-4 & NaN safety."""
    cat, led = catalog_sync.load_bundled_catalog_pair()
    rendered = catalog_report.render_pricing_history_markdown(cat, led)
    pricing_doc = (REPO_ROOT / "docs" / "PRICING_HISTORY.md").read_text(encoding="utf-8")
    assert pricing_doc == rendered
    rev = int(cat["catalog_revision"])
    assert rev >= 4
    assert f"**Catalog Revision `{rev}`**" in pricing_doc and cat["updated_at"] in pricing_doc

    dq_path = V9_DIR / "v9_demo_quota.js"
    node_code = f"""
const fs = require("fs"), vm = require("vm");
const ctx = {{ window: {{ AgyV9: {{}} }}, console, Date, Math, Number, Object, Array, Map, Set, JSON, String, Boolean, RegExp }};
ctx.globalThis = ctx;
vm.runInNewContext(fs.readFileSync({json.dumps(str(dq_path))}, "utf8"), ctx);
const DQ = ctx.window.AgyV9.DemoQuota;
const rev3 = {{
  pricing_catalog: {{ catalog_revision: 3, catalog_version: "2026-12-18", updated_at: "2026-12-18" }},
  catalog_sync: {{ effective_revision: 3 }},
  kpis: {{ window_tokens: 1000000 }},
  quota_and_pools: {{ pools: {{ google: {{}}, claude: {{}} }} }},
  model_usage_vs_target: [
    {{ model_key: "hydrogen", actual_calls: 10, est_tokens: 100000, target_pct: 10 }},
    {{ model_key: "carbon", actual_calls: 25, est_tokens: 250000, target_pct: 25 }},
    {{ model_key: "neon", actual_calls: 20, est_tokens: 200000, target_pct: 20 }},
    {{ model_key: "helium", actual_calls: 35, est_tokens: 350000, target_pct: 35 }},
    {{ model_key: "claude_sonnet_5_5", actual_calls: 7, est_tokens: 70000, target_pct: 7 }},
    {{ model_key: "claude_opus_5_5", actual_calls: 3, est_tokens: 30000, target_pct: 3 }},
    {{ model_key: "argon", actual_calls: 1, est_tokens: 10000, target_pct: 5 }},
  ],
}};
const bad = {{
  pricing_catalog: {{ catalog_revision: "bad" }},
  catalog_sync: {{ effective_revision: "bad" }},
  kpis: {{ window_tokens: 100000 }},
  model_usage_vs_target: [{{ model_key: "hydrogen", actual_calls: 10, est_tokens: 100000, target_pct: "not-a-num" }}],
}};
DQ.decorate(rev3);
DQ.decorate(bad);
console.log(JSON.stringify({{
  snap: DQ.DEMO_CATALOG_SNAPSHOT,
  targets: DQ.DEMO_TARGET_PCT,
  rev3CatRev: rev3.pricing_catalog.catalog_revision,
  rev3SyncRev: rev3.catalog_sync.effective_revision,
  rev3Targets: Object.fromEntries(rev3.model_usage_vs_target.map(r => [r.model_key, r.target_pct])),
  rev3DeltasFinite: rev3.model_usage_vs_target.every(r => Number.isFinite(r.delta_pct)),
  badCatRev: bad.pricing_catalog.catalog_revision,
  badSyncRev: bad.catalog_sync.effective_revision,
  badHyd: bad.model_usage_vs_target.find(r => r.model_key === "hydrogen"),
}}));
"""
    proc = subprocess.run(["node", "-e", node_code], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["snap"]["catalog_revision"] == 4 and out["snap"]["updated_at"] == "2026-12-21"
    assert out["snap"]["target_split"] == {"google_target_pct": 90, "partner_target_pct": 10, "label": "90/10"}
    assert out["targets"] == {
        "carbon": 20, "neon": 20, "helium": 5, "hydrogen": 45,
        "claude_opus_5_5": 3, "opus": 3, "claude_sonnet_5_5": 7, "sonnet": 7,
        "argon": 0, "flash_3_8": 0, "gpt_oss_120b": 0,
    }
    assert out["rev3CatRev"] == 4 and out["rev3SyncRev"] == 4 and out["rev3DeltasFinite"] is True
    assert out["rev3Targets"]["hydrogen"] == 45 and out["rev3Targets"]["helium"] == 5
    assert out["rev3Targets"]["carbon"] == 20 and out["rev3Targets"]["argon"] == 0
    assert out["badCatRev"] == 4 and out["badSyncRev"] == 4
    assert out["badHyd"]["target_pct"] == 45 and isinstance(out["badHyd"]["delta_pct"], (int, float))


def test_v545_version_parity_and_roadmap_preservation() -> None:
    """Verify Release 5.4.5 version parity across manifests, bundles, site HTML, workflows, and demo snapshot."""
    assert agy_nexus.__version__ == "5.6.2"
    assert 'version = "5.6.2"' in (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    srv = json.loads((REPO_ROOT / "server.json").read_text(encoding="utf-8"))
    assert srv["version"] == "5.6.2" and srv["packages"][0]["identifier"] == "ghcr.io/frankxlt/agy-nexus-mcp:5.6.2"
    mf = json.loads((V9_DIR / "dist" / "bundle_manifest.json").read_text(encoding="utf-8"))
    assert mf["version"] == "5.6.2"
    assert 'APP_VERSION = "5.6.2"' in (REPO_ROOT / "scripts" / "build_web_bundles.py").read_text(encoding="utf-8")
    assert 'APP_VERSION = "5.6.2"' in (V9_DIR / "v9_auth_boot.js").read_text(encoding="utf-8")

    ch_lines = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
    ch = "\n".join(ch_lines)
    assert ch_lines[6].startswith("## [5.6.2]")
    assert ch.index("## [5.6.2]") < ch.index("## [5.6.1]") < ch.index("## [5.6.0]") < ch.index("## [5.5.3]") < ch.index("## [5.5.2]") < ch.index("## [5.4.6]") < ch.index("## [5.4.5]") < ch.index("## [5.4.4]") < ch.index("## [5.4.3]")
    assert "## [4.0.2]" not in ch and "legacy retired slots" in ch
    assert "## [4.0.2]" in (REPO_ROOT / "docs" / "CHANGELOG_ARCHIVE.md").read_text(encoding="utf-8")

    rm = (REPO_ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8")
    shipped, planned = rm.split("## [Planned]", 1)
    assert "### NEXUS-5.6.2" in shipped and "Shipped (`v5.6.2`)" in shipped and "### NEXUS-5.6.1" in shipped and "Shipped (`v5.6.1`)" in shipped and "### NEXUS-5.6.0" in shipped
    assert "### NEXUS-5.5.3" in shipped and "Shipped (`v5.5.3`)" in shipped
    assert "### NEXUS-5.5.2" in shipped and "Shipped (`v5.5.2`)" in shipped
    assert "### NEXUS-5.4.5" in shipped and "Shipped (`v5.4.5`)" in shipped
    assert "through `v5.6.2`" in rm
    for parked in ("Release 6.0.0", "Release 6.1.0", "Release 6.2.0", "### NEXUS-6.0.0", "### NEXUS-6.1.0", "### NEXUS-6.2.0"):
        assert parked in planned or (parked.startswith("Release ") and parked in rm)
    assert "### NEXUS-5.6.2" not in planned
    assert "### NEXUS-5.6.1" not in planned
    assert "### NEXUS-5.5.3" not in planned
    assert "### NEXUS-5.5.2" not in planned
    assert "### NEXUS-5.4.5" not in planned

    wf = (REPO_ROOT / "docs" / "WORKFLOWS.md").read_text(encoding="utf-8")
    for wf_id in ("WF-03", "WF-06", "WF-09"):
        assert re.search(rf"{wf_id}.*v5\.6\.2", wf), f"{wf_id} missing v5.6.2 tag in docs/WORKFLOWS.md"
    assert re.search(r"WF-08.*v5\.4\.5", wf), "WF-08 missing v5.4.5 tag in docs/WORKFLOWS.md"

    ref = (REPO_ROOT / "docs" / "REFERENCE.md").read_text(encoding="utf-8")
    for pair in ("`45%` / `38%`", "`20%` / `17%`", "`20%` / `15%`", "`5%` / `5%`", "`7%` / `17%`", "`3%` / `8%`"):
        assert pair in ref, f"Missing target pair {pair} in docs/REFERENCE.md"

    assert 'CACHE_NAME = "agy-nexus-v5.6.2"' in (WEB_DIR / "sw.js").read_text(encoding="utf-8")
    live_html = (WEB_DIR / "index.html").read_text(encoding="utf-8")
    assert live_html == (V9_DIR / "index.html").read_text(encoding="utf-8")
    assert '<span id="v9AboutInstalled">5.6.2</span>' in live_html and "?v=5.6.2" in live_html
    assert "v5.6.2" in (WEB_DIR / "site" / "index.html").read_text(encoding="utf-8")
    assert "v5.6.2" in (WEB_DIR / "site" / "docs.html").read_text(encoding="utf-8")
    assert 'version: "5.6.2"' in (WEB_DIR / "demo_snapshot.js").read_text(encoding="utf-8")
