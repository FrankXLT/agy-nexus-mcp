"""Regression checks for Day-1 06:00 UTC New Year's Day & calendar-rollover showcase behavior."""
from __future__ import annotations

from datetime import date, datetime, timezone
import json
from pathlib import Path
import sys

import pytest

TESTS_DIR = Path(__file__).resolve().parent
REPO_ROOT = TESTS_DIR.parent
for _p in (REPO_ROOT / "src", REPO_ROOT / "scripts"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from agy_nexus import error_telemetry, stats  # noqa: E402
from agy_nexus.telemetry_scanner import DISPLAY_TZ  # noqa: E402
from showcase_git_fixtures import resolve_showcase_anchor_date  # noqa: E402


@pytest.mark.parametrize(
    ("today", "expected"),
    [
        (date(2027, 1, 1), "2026-12-31"),
        (date(2027, 1, 2), "2026-12-31"),
        (date(2027, 1, 3), "2026-12-31"),
        (date(2027, 1, 4), ""),
        (date(2027, 4, 1), "2027-03-31"),
        (date(2027, 7, 1), "2027-06-30"),
        (date(2027, 10, 1), "2027-09-30"),
        (date(2027, 2, 1), "2027-01-31"),
        (date(2027, 3, 1), "2027-02-28"),
        (date(2028, 3, 1), "2028-02-29"),
        (date(2027, 1, 15), ""),
        (date(2027, 6, 15), ""),
        (date(2027, 12, 28), ""),
    ],
)
def test_v566_wave5b_showcase_anchor_date_rollover(today: date, expected: str) -> None:
    """Showcase anchor snaps Days 1-3 of any month/quarter/year to prior month-end and clears on Day 4+."""
    assert resolve_showcase_anchor_date(today) == expected


def test_v566_wave5b_window_bounds_day1_vs_mid_month() -> None:
    """Live MTD preserves Day-1 auto-zoom while showcase-anchored bounds cover prior completed windows."""
    day1 = date(2027, 1, 1)
    assert stats._resolve_window_bounds("", "month", "to_date", 0, "", day1)[:2] == (
        date(2027, 1, 1),
        date(2027, 1, 1),
    )
    anchor_day1 = resolve_showcase_anchor_date(day1)
    assert anchor_day1 == "2026-12-31"
    for timeframe, offset, expected in (
        ("month", 0, (date(2026, 12, 1), date(2026, 12, 31))),
        ("month", -1, (date(2026, 11, 1), date(2026, 11, 30))),
        ("quarter", 0, (date(2026, 10, 1), date(2026, 12, 31))),
        ("year", 0, (date(2026, 1, 1), date(2026, 12, 31))),
    ):
        assert stats._resolve_window_bounds("", timeframe, "to_date", offset, anchor_day1, day1)[:2] == expected

    mid = date(2027, 6, 15)
    anchor_mid = resolve_showcase_anchor_date(mid)
    assert anchor_mid == ""
    for timeframe, offset, expected in (
        ("month", 0, (date(2027, 6, 1), date(2027, 6, 15))),
        ("month", -1, (date(2027, 5, 1), date(2027, 5, 31))),
        ("quarter", 0, (date(2027, 4, 1), date(2027, 6, 15))),
    ):
        assert stats._resolve_window_bounds("", timeframe, "to_date", offset, anchor_mid, mid)[:2] == expected


def _build_isolated_error_summary(tmp_path: Path, case_id: str, event_iso: str, now_utc: datetime) -> dict:
    root = tmp_path / case_id
    brain_dir, bg_dir = root / "brain", root / "bg"
    log_dir = brain_dir / f"cid-{case_id}" / ".system_generated" / "logs"
    log_dir.mkdir(parents=True, exist_ok=True)
    bg_dir.mkdir(parents=True, exist_ok=True)
    step = {
        "step_index": 1,
        "type": "ERROR_MESSAGE",
        "status": "DONE",
        "error": "The stream was interrupted unexpectedly.",
        "created_at": event_iso,
    }
    (log_dir / "transcript.jsonl").write_text(json.dumps(step) + "\n", encoding="utf-8")
    now_loc = now_utc.astimezone(DISPLAY_TZ)
    return error_telemetry.build_error_summary(
        brain_dir=brain_dir,
        db_convs={},
        quota_info=None,
        bg_dir=bg_dir,
        start_d=now_loc.date().replace(day=1),
        end_d=now_loc.date(),
        now_loc=now_loc,
        total_calls=1,
        persist=False,
    )


@pytest.mark.parametrize(
    ("case_id", "event_iso", "now_utc"),
    [
        ("nyd_0600", "2027-01-01T06:00:00Z", datetime(2027, 1, 1, 6, 5, tzinfo=timezone.utc)),
        ("mid_month", "2027-06-15T14:00:00Z", datetime(2027, 6, 15, 14, 5, tzinfo=timezone.utc)),
    ],
)
def test_v566_wave5b_error_summary_day1_and_mid_month(
    tmp_path: Path, case_id: str, event_iso: str, now_utc: datetime
) -> None:
    """Error telemetry captures transcript errors on Day-1 06:00 UTC New Year's Day and mid-month."""
    summary = _build_isolated_error_summary(tmp_path, case_id, event_iso, now_utc)
    assert summary["total_errors"] >= 1


def test_v566_wave5b_showcase_script_line_budgets() -> None:
    """Enforce <= 500 line ceiling on showcase export and fixture scripts."""
    for rel in ("scripts/export_depersonalized_showcase.py", "scripts/showcase_git_fixtures.py"):
        lines = (REPO_ROOT / rel).read_text(encoding="utf-8").splitlines()
        assert len(lines) <= 500, f"{rel} exceeded 500L ceiling ({len(lines)}L)"
