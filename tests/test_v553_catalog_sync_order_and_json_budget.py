# SPDX-License-Identifier: AGPL-3.0-or-later
"""tests/test_v553_catalog_sync_order_and_json_budget.py — Release 5.5.3 Catalog Sync & JSON Budget Tests."""
from __future__ import annotations

from datetime import datetime, timezone
import importlib.util
import io
import json
from pathlib import Path
import re
import shutil
import sys
import types
from typing import Any
import urllib.request

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import catalog_report, catalog_sync, catalog_validator, code_health, hygiene


def _load_catalog_sync_cli() -> types.ModuleType:
    """Load scripts/catalog_sync.py as an isolated module for hermetic CLI testing."""
    script_path = REPO_ROOT / "scripts" / "catalog_sync.py"
    spec = importlib.util.spec_from_file_location("test_catalog_sync_cli", script_path)
    assert spec is not None and spec.loader is not None
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class _FixedUtcDatetime(datetime):
    """Deterministic UTC clock pinned to 2026-12-23 for hermetic epoch split tests."""

    @classmethod
    def now(cls, tz: Any = None) -> datetime:
        return datetime(2026, 12, 23, 12, 0, 0, tzinfo=tz or timezone.utc)


def _make_fake_urlopen(feed_payload: dict[str, Any]) -> Any:
    """Build a context-manager urlopen stub returning JSON bytes with HTTP 200."""
    raw_bytes = json.dumps(feed_payload).encode("utf-8")

    class _FakeResp(io.BytesIO):
        status = 200

        def __enter__(self) -> "_FakeResp":
            return self

        def __exit__(self, *_args: Any) -> bool:
            self.close()
            return False

    def _fake_urlopen(_req: Any, timeout: float = 8.0) -> _FakeResp:
        assert timeout > 0
        return _FakeResp(raw_bytes)

    return _fake_urlopen


def _seed_hermetic_catalog_repo(
    tmp_path: Path,
) -> tuple[Path, Path, Path, Path, dict[str, Any]]:
    """Copy repo catalog, ledger, schemas, and docs into tmp_path at rev-4 baseline."""
    data_dir = tmp_path / "src" / "agy_nexus" / "data"
    schemas_dir = data_dir / "schemas"
    docs_dir = tmp_path / "docs"
    schemas_dir.mkdir(parents=True, exist_ok=True)
    docs_dir.mkdir(parents=True, exist_ok=True)

    for schema_file in (catalog_sync.DATA_DIR / "schemas").glob("*.json"):
        shutil.copy2(schema_file, schemas_dir / schema_file.name)

    base_cat = json.loads(catalog_sync.REPO_CATALOG_PATH.read_text(encoding="utf-8"))
    base_led = json.loads(catalog_sync.REPO_LEDGER_PATH.read_text(encoding="utf-8"))
    base_cat["catalog_revision"] = 4
    base_cat["updated_at"] = "2026-12-21"
    base_cat["catalog_version"] = "2026-12-21"
    base_led["catalog_revision"] = 4
    base_led["updated_at"] = "2026-12-21"
    base_led["models"]["flash_3_8"]["rate_epochs"] = [
        {
            "effective_from": "2025-01-01",
            "effective_to": "2026-12-31",
            "input_micros": 750000,
            "output_micros": 3750000,
            "cache_read_micros": 75000,
            "source_url": "https://ai.google.dev/gemini-api/docs/pricing",
            "verified_at": "2026-11-24",
            "note": "Introductory rate through Dec 31",
        },
        {
            "effective_from": "2027-01-01",
            "effective_to": None,
            "input_micros": 1500000,
            "output_micros": 7500000,
            "cache_read_micros": 150000,
            "source_url": "https://ai.google.dev/gemini-api/docs/pricing",
            "verified_at": "2026-11-24",
            "note": "Scheduled Jan 1 standard rate",
        },
    ]

    cat_path = data_dir / "model_catalog.json"
    led_path = data_dir / "cost_ledger.json"
    docs_path = docs_dir / "PRICING_HISTORY.md"
    cat_path.write_text(json.dumps(base_cat, indent=2) + "\n", encoding="utf-8")
    led_path.write_text(json.dumps(base_led, indent=2) + "\n", encoding="utf-8")
    docs_path.write_text(catalog_report.render_pricing_history_markdown(base_cat, base_led), encoding="utf-8")
    return cat_path, led_path, schemas_dir, docs_path, base_cat


def test_v553_split_epoch_sync_ci_over_500l_json_and_docs_parity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verify --sync-ci epoch split (rev 4->5), >500L JSON byte budget, strict schema, docs parity, and hygiene exemption."""
    cat_path, led_path, schemas_dir, docs_path, base_cat = _seed_hermetic_catalog_repo(tmp_path)
    summary_path = tmp_path / "catalog_sync_summary.json"
    cli = _load_catalog_sync_cli()

    feed_payload = {
        "google": {
            "models": {
                "gemini-3.8-flash": {
                    "cost": {"input": 0.90, "output": 4.50, "cache_read": 0.09},
                    "limit": {"context": 1_000_000, "output": 65_536},
                    "source_url": "https://ai.google.dev/gemini-api/docs/pricing",
                }
            }
        },
        "anthropic": {"models": {}},
        "openai": {"models": {}},
    }

    monkeypatch.setattr(catalog_sync, "REPO_CATALOG_PATH", cat_path)
    monkeypatch.setattr(catalog_sync, "REPO_LEDGER_PATH", led_path)
    monkeypatch.setattr(cli, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(cli, "REPO_CATALOG_PATH", cat_path)
    monkeypatch.setattr(cli, "REPO_LEDGER_PATH", led_path)
    monkeypatch.setattr(cli, "DOCS_HISTORY_PATH", docs_path)
    monkeypatch.setattr(cli, "datetime", _FixedUtcDatetime)
    monkeypatch.setattr(urllib.request, "urlopen", _make_fake_urlopen(feed_payload))
    monkeypatch.setattr(sys, "argv", ["catalog_sync.py", "--sync-ci", "--pr-summary-out", str(summary_path)])

    assert cli.main() == 0

    summary = json.loads(summary_path.read_text(encoding="utf-8"))
    assert summary["changed"] is True
    assert summary["revision"] == 5
    assert summary["changed_models"] == ["flash_3_8"]

    new_cat = json.loads(cat_path.read_text(encoding="utf-8"))
    new_led = json.loads(led_path.read_text(encoding="utf-8"))
    assert new_cat["catalog_revision"] == 5 and new_led["catalog_revision"] == 5
    assert new_cat["updated_at"] == "2026-12-23" and new_led["updated_at"] == "2026-12-23"

    epochs = new_led["models"]["flash_3_8"]["rate_epochs"]
    assert [(ep["effective_from"], ep["effective_to"]) for ep in epochs] == [
        ("2025-01-01", "2026-12-22"),
        ("2026-12-23", "2026-12-31"),
        ("2027-01-01", None),
    ]
    assert (epochs[1]["input_micros"], epochs[1]["output_micros"], epochs[1]["cache_read_micros"]) == (
        900000,
        4500000,
        90000,
    )

    cat_text = cat_path.read_text(encoding="utf-8")
    assert len(cat_text.splitlines()) > 500
    assert cat_path.stat().st_size <= catalog_validator.MAX_CATALOG_BYTES
    assert led_path.stat().st_size <= catalog_validator.MAX_CATALOG_BYTES

    ok, errs, info = catalog_validator.validate_catalog_files_strict(
        cat_path, led_path, schemas_dir=schemas_dir, require_jsonschema=True
    )
    assert ok is True and errs == []
    assert info["jsonschema_checked"] is True and info["catalog_revision"] == 5

    rendered = catalog_report.render_pricing_history_markdown(new_cat, new_led)
    assert docs_path.read_text(encoding="utf-8") == rendered
    assert catalog_sync.assert_antigravity_ide_untouched(base_cat, new_cat) == []

    sliced = hygiene.slice_file_content(
        cat_text,
        "src/agy_nexus/data/model_catalog.json",
        per_file_cap=14000,
    )
    assert "modularity_advisory" not in sliced

    over_650_text = cat_text + ("\n" * 250)
    assert len(over_650_text.splitlines()) > hygiene.HARD_MAX_FILE_LINES
    sliced_over_650 = hygiene.slice_file_content(
        over_650_text,
        "src/agy_nexus/data/model_catalog.json",
        per_file_cap=14000,
    )
    assert "modularity_advisory" not in sliced_over_650

    over_cap_text = ("x\n" * 140_000)
    assert len(over_cap_text.encode("utf-8")) > catalog_validator.MAX_CATALOG_BYTES
    sliced_over_cap = hygiene.slice_file_content(
        over_cap_text,
        "src/agy_nexus/data/model_catalog.json",
        per_file_cap=14000,
    )
    assert "modularity_advisory" in sliced_over_cap

    hygiene_summary = code_health.get_modular_hygiene_summary()
    assert hygiene_summary["ceiling_pass"] is True
    assert hygiene_summary["warning_501_650"] == 0
    assert hygiene_summary["violations_over_650"] == 0
    assert hygiene_summary["syntax_errors"] == {}


def test_v553_structured_data_json_exemption_and_workflow_order() -> None:
    """Verify structured JSON exemption scope and fail-fast workflow ordering before pytest."""
    for allowed in (
        "src/agy_nexus/data/model_catalog.json",
        "src/agy_nexus/data/cost_ledger.json",
        "src/agy_nexus/data/schemas/model_catalog.schema.json",
        "src/agy_nexus/data/schemas/cost_ledger.schema.json",
    ):
        assert hygiene.is_structured_data_json(allowed) is True, f"Expected exemption for {allowed}"

    for rejected in (
        "src/agy_nexus/hygiene.py",
        "src/agy_nexus/data/helper.py",
        "src/agy_nexus/data/script.js",
        "secrets.json",
        "src/agy_nexus/data/secrets.json",
        "src/agy_nexus/data/.secrets.json",
        "src/agy_nexus/data/..foo.json",
        "../agy_nexus/data/model_catalog.json",
        "foo/../src/agy_nexus/data/model_catalog.json",
        "\x00/src/agy_nexus/data/model_catalog.json",
        "web/demo_snapshot.js",
        "web/v9/dist/bundle_manifest.json",
        "src/agy_nexus/data/nested/extra/data.json",
    ):
        assert hygiene.is_structured_data_json(rejected) is False, f"Expected rejection for {rejected}"

    wf_text = (REPO_ROOT / ".github" / "workflows" / "catalog-sync.yml").read_text(encoding="utf-8")
    assert re.search(r"pip install[^\n]*\s-e\s+\.", wf_text), "Workflow must install editable package (-e .)"

    pytest_match = re.search(r"(?m)^\s*pytest(?:\s+[^\n]*)?$", wf_text)
    assert pytest_match is not None, "Workflow must invoke pytest"
    pytest_pos = pytest_match.start()

    render_docs_match = re.search(
        r"(?m)^\s*python3?\s+scripts/catalog_sync\.py\s+--render-docs(?:\s+#.*)?$",
        wf_text,
    )
    assert render_docs_match is not None, "Workflow must run scripts/catalog_sync.py --render-docs"
    assert render_docs_match.start() < pytest_pos, "--render-docs must execute strictly before pytest"

    for marker in (
        "scripts/catalog_sync.py --validate-strict --require-jsonschema",
        "scripts/catalog_sync.py --render-docs --check",
        "verify_catalog_bot_changed_paths",
        "is_symlink",
        "assert_antigravity_ide_untouched",
    ):
        idx = wf_text.find(marker)
        assert idx != -1, f"Missing expected workflow step/check: {marker}"
        assert idx < pytest_pos, f"{marker} must execute strictly before pytest"


def test_v553_version_parity() -> None:
    """Verify Release 5.6.3 version parity across package, manifests, docs, and web shell."""
    import agy_nexus

    assert agy_nexus.__version__ == "5.6.6"
    assert 'version = "5.6.6"' in (REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    srv = json.loads((REPO_ROOT / "server.json").read_text(encoding="utf-8"))
    assert srv["version"] == "5.6.6" and srv["packages"][0]["identifier"] == "ghcr.io/frankxlt/agy-nexus-mcp:5.6.6"

    ch_lines = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8").splitlines()
    assert len(ch_lines) <= 450, f"CHANGELOG.md exceeded 450L budget ({len(ch_lines)}L)"
    assert ch_lines[6].startswith("## [5.6.6]")

    rm = (REPO_ROOT / "docs" / "ROADMAP.md").read_text(encoding="utf-8")
    shipped, planned = rm.split("## [Planned]", 1)
    assert "### NEXUS-5.6.5" in shipped and "### NEXUS-5.6.5" not in planned
    assert "### NEXUS-5.6.1" in shipped and "### NEXUS-5.6.1" not in planned
    assert "### NEXUS-5.5.3" in shipped and "### NEXUS-5.5.3" not in planned

    wf = (REPO_ROOT / "docs" / "WORKFLOWS.md").read_text(encoding="utf-8")
    for wf_id in ("WF-07", "WF-08", "WF-09"):
        assert re.search(rf"{wf_id}.*v5\.5\.3", wf), f"{wf_id} missing v5.5.3 tag in docs/WORKFLOWS.md"

    web_dir = REPO_ROOT / "web"
    assert 'CACHE_NAME = "agy-nexus-v5.6.6"' in (web_dir / "sw.js").read_text(encoding="utf-8")
    live_html = (web_dir / "index.html").read_text(encoding="utf-8")
    assert '<span id="v9AboutInstalled">5.6.6</span>' in live_html and "?v=5.6.6" in live_html
    assert 'version: "5.6.6"' in (web_dir / "demo_snapshot.js").read_text(encoding="utf-8")
