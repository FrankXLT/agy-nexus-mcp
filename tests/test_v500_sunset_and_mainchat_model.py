"""Unit tests for v5.0.0 MODEL_SUNSET post-sunset suppression and live mainchat model detection."""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest

from agy_nexus.telemetry_scanner import get_active_mainchat_model
from agy_nexus.usage_calibrator import (
    _extract_post_sunset_usage_models,
    build_usage_calibrator_summary,
    evaluate_calibrator_alerts,
)


def test_post_sunset_suppression_via_explicit_fields_and_daily_records(tmp_path: Path) -> None:
    """Verify MODEL_SUNSET is suppressed when post-sunset calls == 0 and fires when > 0."""
    # 1. Explicit post_sunset_calls == 0 suppresses pre-sunset 90d history
    alerts_suppressed = evaluate_calibrator_alerts(
        today_iso="2026-12-05",
        agent_specs={},
        model_usage_vs_target=[{"model_key": "argon", "actual_calls": 50, "post_sunset_calls": 0}],
    )
    assert not any(a["code"] == "MODEL_SUNSET" for a in alerts_suppressed)

    alerts_active = evaluate_calibrator_alerts(
        today_iso="2026-12-05",
        agent_specs={},
        model_usage_vs_target=[{"model_key": "argon", "actual_calls": 50, "post_sunset_calls": 2}],
    )
    assert [a["affected_models"][0] for a in alerts_active if a["code"] == "MODEL_SUNSET"] == ["argon"]

    # 2. Explicit last_call_date / last_used_date against effective_date 2026-12-01
    assert not any(
        a["code"] == "MODEL_SUNSET"
        for a in evaluate_calibrator_alerts(
            today_iso="2026-12-05",
            agent_specs={},
            model_usage_vs_target=[{"model_key": "flash_3_8", "actual_calls": 12, "last_call_date": "2026-11-30"}],
        )
    )
    assert any(
        a["code"] == "MODEL_SUNSET" and a["affected_models"] == ["flash_3_8"]
        for a in evaluate_calibrator_alerts(
            today_iso="2026-12-05",
            agent_specs={},
            model_usage_vs_target=[{"model_key": "flash_3_8", "actual_calls": 12, "last_used_date": "2026-12-01"}],
        )
    )

    # 3. daily_records suppresses pre-sunset-only 90d history and detects post-sunset usage
    pre_only_daily = {"2026-11-28": {"gpt_oss_120b": 25}, "2026-12-03": {"carbon": 10}}
    assert not any(
        a["code"] == "MODEL_SUNSET"
        for a in evaluate_calibrator_alerts(
            today_iso="2026-12-05",
            agent_specs={},
            model_usage_vs_target=[{"model_key": "gpt_oss_120b", "actual_calls": 25}],
            daily_records=pre_only_daily,
        )
    )
    post_daily = {"2026-11-28": {"gpt_oss_120b": 25}, "2026-12-02": {"gpt_oss_120b": 1}}
    assert any(
        a["code"] == "MODEL_SUNSET" and a["affected_models"] == ["gpt_oss_120b"]
        for a in evaluate_calibrator_alerts(
            today_iso="2026-12-05",
            agent_specs={},
            model_usage_vs_target=[{"model_key": "gpt_oss_120b", "actual_calls": 26}],
            daily_records=post_daily,
        )
    )

    # 4. build_usage_calibrator_summary wires daily_records into alert evaluation
    summary = build_usage_calibrator_summary(
        data_dir=tmp_path,
        config_dir=tmp_path,
        model_usage_vs_target=[{"model_key": "argon", "actual_calls": 15}],
        daily_records={"2026-11-29": {"argon": 15}, "2026-12-04": {"carbon": 8}},
        today_iso="2026-12-05",
        record_snapshot=False,
        emit_relay_notices=False,
    )
    assert not any(a["code"] == "MODEL_SUNSET" for a in summary["alerts"])

    # 5. Backward compatibility (no daily_records / post_sunset_calls / last_call_date) & pre-sunset warning
    assert "argon" in _extract_post_sunset_usage_models([{"model_key": "argon", "actual_calls": 5}], None, datetime(2026, 12, 5).date())
    assert "flash_3_8" in _extract_post_sunset_usage_models(None, {"2026-11-27": {"flash_3_8": 4}}, datetime(2026, 11, 28).date())


def test_active_mainchat_model_from_recent_transcript_turns(tmp_path: Path) -> None:
    """Verify get_active_mainchat_model prefers fresher root transcript turns over stale pbtxt and excludes .Archive/subagents."""
    data_dir = tmp_path / "agy"
    brain_dir = data_dir / "brain"
    brain_dir.mkdir(parents=True)
    pb_file = data_dir / "antigravity_state.pbtxt"
    pb_file.write_text('last_selected_agent_model: "MODEL_PLACEHOLDER_M427"\n', encoding="utf-8")

    now_utc = datetime.now(timezone.utc)
    stale_ts = (now_utc - timedelta(hours=3)).timestamp()
    os.utime(pb_file, (stale_ts, stale_ts))

    # 1. Subagent and .Archive transcripts with different models must be ignored
    db_file = data_dir / "conversation_summaries.db"
    with sqlite3.connect(str(db_file)) as con:
        con.execute("CREATE TABLE conversation_summaries (conversation_id TEXT, parent_conversation_id TEXT)")
        con.execute("INSERT INTO conversation_summaries VALUES (?, ?)", ("root-1", ""))
        con.execute("INSERT INTO conversation_summaries VALUES (?, ?)", ("sub-1", "root-1"))
        con.commit()

    sub_tp = brain_dir / "sub-1" / ".system_generated" / "logs" / "transcript.jsonl"
    arch_tp = brain_dir / ".Archive" / "old-root" / ".system_generated" / "logs" / "transcript.jsonl"
    for p, model_id, delta_m in ((sub_tp, "MODEL_PLACEHOLDER_M404", 10), (arch_tp, "MODEL_PLACEHOLDER_M404", 15)):
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"type": "PLANNER_RESPONSE", "model": model_id, "created_at": (now_utc + timedelta(minutes=delta_m)).isoformat()}) + "\n", encoding="utf-8")

    # Root transcript > 64KB with bounded seek tail and explicit M405 + unmapped M610
    root_tp = brain_dir / "root-1" / ".system_generated" / "logs" / "transcript.jsonl"
    root_tp.parent.mkdir(parents=True, exist_ok=True)
    pad_line = json.dumps({"type": "GENERIC", "content": "x" * 2048, "created_at": (now_utc - timedelta(hours=4)).isoformat()}) + "\n"
    turn_iso = (now_utc - timedelta(minutes=5)).isoformat()
    tail_lines = [
        json.dumps({"type": "PLANNER_RESPONSE", "model": "MODEL_PLACEHOLDER_M405", "created_at": turn_iso}) + "\n",
        json.dumps({"type": "PLANNER_RESPONSE", "model": "MODEL_PLACEHOLDER_M610", "created_at": now_utc.isoformat()}) + "\n",
    ]
    root_tp.write_text(pad_line * 36 + "".join(tail_lines), encoding="utf-8")

    res = get_active_mainchat_model(data_dir)
    assert res["source"] == "recent_turn"
    assert res["id"] == "MODEL_PLACEHOLDER_M405"
    assert res["model_key"] == "claude_sonnet_5_5"
    assert res["state_updated_date"] == (now_utc - timedelta(minutes=5)).strftime("%Y-%m-%d")

    # 2. MODEL_CHANGE_RE in recent turn when pbtxt is absent
    pb_file.unlink()
    root_tp.write_text(
        json.dumps({"type": "USER_REQUEST", "content": "User changed setting `Model Selection` from `Gemini 4 Carbon` to `Gemini 4 Hydrogen`. No need to ack.", "created_at": now_utc.isoformat()}) + "\n",
        encoding="utf-8",
    )
    res_sel = get_active_mainchat_model(data_dir)
    assert res_sel["source"] == "recent_turn"
    assert res_sel["model_key"] == "hydrogen"
    assert res_sel["label"] == "Gemini 4 Hydrogen"

    # 3. Fresher pb_file beats older transcript turn
    pb_file.write_text("last_selected_agent_model: MODEL_PLACEHOLDER_M427\n", encoding="utf-8")
    fut_ts = (now_utc + timedelta(hours=1)).timestamp()
    os.utime(pb_file, (fut_ts, fut_ts))
    res_pb = get_active_mainchat_model(data_dir)
    assert res_pb["source"] == "antigravity_state"
    assert res_pb["id"] == "MODEL_PLACEHOLDER_M427"
    assert res_pb["model_key"] == "carbon"
