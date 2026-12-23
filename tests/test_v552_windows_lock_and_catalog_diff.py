# SPDX-License-Identifier: AGPL-3.0-or-later
"""Unit tests for cross-platform file locking, host-bridge Windows locking, catalog diff, and packaging."""
from __future__ import annotations

import ast
import errno
import importlib.util
import json
import os
from pathlib import Path
import sys
import tomllib
import types
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import catalog_report, catalog_sync, file_lock, project_groups


class _FakeMsvcrt:
    """Minimal msvcrt.locking simulator recording fd, mode, nbytes, and file offset."""

    LK_UNLCK = 0
    LK_NBLCK = 2
    LK_NBRLCK = 4

    def __init__(self, outcomes: list[Exception | None] | None = None) -> None:
        self.outcomes = list(outcomes or [])
        self.calls: list[tuple[int, int, int, int]] = []

    def locking(self, fd: int, mode: int, nbytes: int) -> None:
        cur_pos = os.lseek(fd, 0, os.SEEK_CUR)
        self.calls.append((fd, mode, nbytes, cur_pos))
        if self.outcomes:
            nxt = self.outcomes.pop(0)
            if nxt is not None:
                raise nxt


def _load_host_bridge_module() -> types.ModuleType:
    """Load host_bridge/agy_host_bridge.py via importlib without mutating sys.path."""
    hb_dir = REPO_ROOT / "host_bridge"
    keys = (
        "host_bridge",
        "host_bridge.bridge_security",
        "host_bridge.project_manager",
        "host_bridge.agy_host_bridge",
    )
    saved = {k: sys.modules.get(k) for k in keys}
    try:
        pkg = types.ModuleType("host_bridge")
        pkg.__path__ = [str(hb_dir)]
        sys.modules["host_bridge"] = pkg
        for mod_name in ("bridge_security", "project_manager"):
            full_name = f"host_bridge.{mod_name}"
            spec = importlib.util.spec_from_file_location(full_name, hb_dir / f"{mod_name}.py")
            assert spec is not None and spec.loader is not None
            mod = importlib.util.module_from_spec(spec)
            sys.modules[full_name] = mod
            spec.loader.exec_module(mod)
        hb_spec = importlib.util.spec_from_file_location("host_bridge.agy_host_bridge", hb_dir / "agy_host_bridge.py")
        assert hb_spec is not None and hb_spec.loader is not None
        hb_mod = importlib.util.module_from_spec(hb_spec)
        hb_spec.loader.exec_module(hb_mod)
        return hb_mod
    finally:
        for k, prev in saved.items():
            if prev is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = prev


def test_posix_file_lock_ex_sh_nb_and_un(tmp_path: Path) -> None:
    if not file_lock.is_posix_lock():
        pytest.skip("POSIX fcntl locking unavailable on this platform")
    lock_file = tmp_path / "posix.lock"
    with open(lock_file, "a+b") as fh1, open(lock_file, "a+b") as fh2:
        file_lock.flock(fh1, file_lock.LOCK_EX | file_lock.LOCK_NB)
        with pytest.raises(BlockingIOError):
            file_lock.flock(fh2, file_lock.LOCK_EX | file_lock.LOCK_NB)
        with pytest.raises(BlockingIOError):
            file_lock.flock(fh2, file_lock.LOCK_SH | file_lock.LOCK_NB)

        file_lock.flock(fh1, file_lock.LOCK_UN)
        file_lock.flock(fh2, file_lock.LOCK_SH | file_lock.LOCK_NB)
        file_lock.flock(fh1, file_lock.LOCK_SH | file_lock.LOCK_NB)
        file_lock.funlock(fh1)

        with pytest.raises(BlockingIOError):
            file_lock.flock(fh1, file_lock.LOCK_EX | file_lock.LOCK_NB)
        file_lock.funlock(fh2)

        file_lock.flock(fh1, file_lock.LOCK_EX | file_lock.LOCK_NB)
        file_lock.funlock(fh1)


def test_simulated_windows_msvcrt_lock_modes_and_offset_restore(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = _FakeMsvcrt()
    monkeypatch.setattr(file_lock, "_fcntl", None)
    monkeypatch.setattr(file_lock, "_msvcrt", fake)

    target = tmp_path / "win.lock"
    target.write_bytes(b"0123456789")
    with open(target, "r+b") as fh:
        fd = fh.fileno()
        os.lseek(fd, 5, os.SEEK_SET)

        file_lock.flock(fh, file_lock.LOCK_EX | file_lock.LOCK_NB)
        assert fake.calls[-1] == (fd, fake.LK_NBLCK, 1, 0)
        assert os.lseek(fd, 0, os.SEEK_CUR) == 5

        file_lock.flock(fh, file_lock.LOCK_SH | file_lock.LOCK_NB)
        assert fake.calls[-1] == (fd, fake.LK_NBRLCK, 1, 0)
        assert os.lseek(fd, 0, os.SEEK_CUR) == 5

        file_lock.flock(fh, file_lock.LOCK_UN)
        assert fake.calls[-1] == (fd, fake.LK_UNLCK, 1, 0)
        assert os.lseek(fd, 0, os.SEEK_CUR) == 5

        with pytest.raises(OSError) as exc_info:
            file_lock.flock(fd, 0)
        assert exc_info.value.errno == errno.EINVAL


def test_simulated_windows_msvcrt_contention_and_blocking_retry(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "retry.lock"
    target.write_bytes(b"abcdef")
    monkeypatch.setattr(file_lock, "_fcntl", None)
    monkeypatch.setattr(file_lock.time, "sleep", lambda _s: None)

    nb_fake = _FakeMsvcrt([OSError(errno.EACCES, "locked")])
    monkeypatch.setattr(file_lock, "_msvcrt", nb_fake)
    with open(target, "r+b") as fh:
        os.lseek(fh.fileno(), 3, os.SEEK_SET)
        with pytest.raises(BlockingIOError):
            file_lock.flock(fh, file_lock.LOCK_EX | file_lock.LOCK_NB)
        assert os.lseek(fh.fileno(), 0, os.SEEK_CUR) == 3

    retry_fake = _FakeMsvcrt([OSError(errno.EACCES, "busy"), OSError(errno.EACCES, "busy"), None])
    monkeypatch.setattr(file_lock, "_msvcrt", retry_fake)
    with open(target, "r+b") as fh:
        file_lock.flock(fh, file_lock.LOCK_EX, timeout_s=1.0)
        assert len(retry_fake.calls) == 3
        assert all(c[1] == retry_fake.LK_NBLCK and c[2] == 1 and c[3] == 0 for c in retry_fake.calls)


def test_flock_guard_does_not_unlock_on_acquire_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    lock_path = tmp_path / "groups.lock"
    for exc in (TimeoutError("timed out"), BlockingIOError(errno.EAGAIN, "busy")):
        calls: list[tuple[Any, int]] = []

        def _failing_flock(fd_or_fh: Any, flags: int, _exc: Exception = exc) -> None:
            calls.append((fd_or_fh, flags))
            raise _exc

        monkeypatch.setattr(project_groups, "flock", _failing_flock)
        with pytest.raises(type(exc)):
            with project_groups._flock_guard(lock_path, exclusive=isinstance(exc, TimeoutError)):
                pass
        expected_flag = project_groups.LOCK_EX if isinstance(exc, TimeoutError) else project_groups.LOCK_SH
        assert [flag for _, flag in calls] == [expected_flag]
        assert project_groups.LOCK_UN not in [flag for _, flag in calls]


def test_simulated_windows_chmod_helpers_and_atomic_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fchmod_calls: list[tuple[int, int]] = []
    monkeypatch.setattr(os, "fchmod", lambda fd, mode: fchmod_calls.append((fd, mode)), raising=False)
    file_lock.safe_fchmod(123, 0o640)
    file_lock.safe_fchmod_600(456)
    assert fchmod_calls == [(123, 0o640), (456, 0o600)]

    def _raise_fchmod(fd: int, mode: int) -> None:
        fchmod_calls.append((fd, mode))
        raise OSError(errno.EPERM, "denied")

    monkeypatch.setattr(os, "fchmod", _raise_fchmod, raising=False)
    with pytest.raises(OSError):
        file_lock.safe_fchmod(123, 0o600)
    with pytest.raises(OSError):
        file_lock.safe_fchmod_600(123)

    monkeypatch.delattr(os, "fchmod", raising=False)
    file_lock.safe_fchmod(123, 0o600)
    file_lock.safe_fchmod_600(123)

    out_path = tmp_path / "nested" / "payload.json"
    catalog_sync._atomic_write_json_600(out_path, {"ok": True, "rev": 2})
    assert json.loads(out_path.read_text(encoding="utf-8")) == {"ok": True, "rev": 2}

    monkeypatch.setattr(os, "chmod", lambda *_a, **_kw: (_ for _ in ()).throw(OSError(errno.EPERM, "denied")))
    monkeypatch.setattr(file_lock, "_fcntl", None)
    file_lock.safe_chmod_600(out_path)

    monkeypatch.setattr(file_lock, "_fcntl", object())
    with pytest.raises(OSError):
        file_lock.safe_chmod_600(out_path)


def test_host_bridge_record_launcher_error_simulated_windows(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    hb_mod = _load_host_bridge_module()
    fake = _FakeMsvcrt()
    monkeypatch.setattr(hb_mod, "_fcntl", None)
    monkeypatch.setattr(hb_mod, "_msvcrt", fake)
    monkeypatch.setattr(hb_mod, "AGY_DATA_DIR", tmp_path)

    hb_mod._record_launcher_error("send-message", "stream timed out", 504)

    log_file = tmp_path / "sidecar_data" / "ag-bridge-bg" / "error_events.jsonl"
    assert log_file.is_file()
    record = json.loads(log_file.read_text(encoding="utf-8").splitlines()[-1])
    assert record["source"] == "agy_launcher"
    assert record["category"] == "timeout_stream_drop"
    assert record["status_code"] == "504"
    assert "send-message: stream timed out" in record["detail"]
    assert [c[1] for c in fake.calls] == [fake.LK_NBLCK, fake.LK_UNLCK]
    assert all(c[2] == 1 and c[3] == 0 for c in fake.calls)


def _flash_pair(
    revision: int, updated_at: str, epochs: list[dict[str, Any]]
) -> tuple[dict[str, Any], dict[str, Any]]:
    ide_lock = {"context_window": 1000000, "max_output_tokens": 65536}
    pub_api = {
        "api_context_window": 1000000,
        "api_max_output_tokens": 65536,
        "source_url": "https://ai.google.dev/gemini-api/docs/pricing",
    }
    cat = {
        "catalog_revision": revision,
        "updated_at": updated_at,
        "models": [{"key": "flash_3_8", "label": "Gemini 3.8 Flash", "antigravity_ide": ide_lock, "public_api": pub_api}],
    }
    led = {"models": {"flash_3_8": {"rate_epochs": epochs}}}
    return cat, led


def test_compute_catalog_diff_pr28_flash_3_8_active_epoch() -> None:
    old_eps = [
        {"effective_from": "2025-01-01", "effective_to": "2026-12-31", "input_micros": 750000, "output_micros": 3750000, "cache_read_micros": 187500},
        {"effective_from": "2027-01-01", "effective_to": None, "input_micros": 1500000, "output_micros": 7500000, "cache_read_micros": 375000},
    ]
    new_eps = [
        {"effective_from": "2025-01-01", "effective_to": "2026-12-20", "input_micros": 750000, "output_micros": 3750000, "cache_read_micros": 187500},
        {"effective_from": "2026-12-21", "effective_to": "2026-12-31", "input_micros": 1500000, "output_micros": 7500000, "cache_read_micros": 375000},
        {"effective_from": "2027-01-01", "effective_to": None, "input_micros": 1500000, "output_micros": 7500000, "cache_read_micros": 375000},
    ]
    for cand_updated_at in ("2026-12-21", "2026-12-21T10:00:00Z", "2026-12-10"):
        diff = catalog_sync.compute_catalog_diff(
            _flash_pair(1, "2026-12-01", old_eps),
            _flash_pair(2, cand_updated_at, new_eps),
        )
        assert "$ Gemini 3.8 Flash: $0.75/$3.75 -> $1.50/$7.50 per 1M" in diff["summary_lines"]
        assert "$0.00/$0.00 -> $1.50/$7.50" not in "\n".join(diff["summary_lines"])
        assert "$1.50/$7.50 -> $1.50/$7.50" not in "\n".join(diff["summary_lines"])
        assert diff["rate_changes"][0]["old_in"] == 750000
        assert diff["rate_changes"][0]["new_in"] == 1500000
        assert diff["rate_changes"][0]["effective_from"] == "2026-12-21"

    o_pre, n_pre = catalog_report.pick_diff_epochs(old_eps, new_eps, "2026-12-10")
    assert (o_pre["input_micros"], n_pre["input_micros"], n_pre["effective_from"]) == (750000, 1500000, "2026-12-21")


def test_compute_catalog_diff_future_only_and_unsorted_epochs_non_mutating() -> None:
    old_eps = [
        {"effective_from": "2027-06-01", "effective_to": None, "input_micros": 2100000, "output_micros": 10500000, "cache_read_micros": 525000},
        {"effective_from": "2027-01-01", "effective_to": "2027-05-31", "input_micros": 1500000, "output_micros": 7500000, "cache_read_micros": 375000},
    ]
    new_eps = [
        {"effective_from": "2027-06-01", "effective_to": None, "input_micros": 2400000, "output_micros": 12000000, "cache_read_micros": 600000},
        {"effective_from": "2027-01-01", "effective_to": "2027-05-31", "input_micros": 1800000, "output_micros": 9000000, "cache_read_micros": 450000},
    ]
    old_snap, new_snap = list(old_eps), list(new_eps)
    o_ep, n_ep = catalog_report.pick_diff_epochs(old_eps, new_eps, "2026-12-10")
    assert old_eps == old_snap and new_eps == new_snap
    assert (o_ep["effective_from"], o_ep["input_micros"]) == ("2027-01-01", 1500000)
    assert (n_ep["effective_from"], n_ep["input_micros"]) == ("2027-01-01", 1800000)

    diff = catalog_sync.compute_catalog_diff(
        _flash_pair(1, "2026-12-01", old_eps),
        _flash_pair(2, "2026-12-21T10:00:00Z", new_eps),
    )
    assert "$ Gemini 3.8 Flash: $1.50/$7.50 -> $1.80/$9.00 per 1M" in diff["summary_lines"]
    assert diff["rate_changes"][0]["old_in"] == 1500000
    assert diff["rate_changes"][0]["new_in"] == 1800000
    assert diff["rate_changes"][0]["effective_from"] == "2027-01-01"


def test_catalog_sync_workflow_targets_develop_and_resets_bot_branch() -> None:
    wf_text = (REPO_ROOT / ".github" / "workflows" / "catalog-sync.yml").read_text(encoding="utf-8")
    assert "group: catalog-sync-${{ github.ref_name || 'develop' }}" in wf_text
    assert "ref: ${{ github.ref_name || 'develop' }}" in wf_text
    assert "BASE_BRANCH: ${{ github.ref_name || 'develop' }}" in wf_text
    assert 'git checkout -B "$BOT_BRANCH" HEAD' in wf_text
    assert "assert_antigravity_ide_untouched" in wf_text
    assert "ALLOWED_CATALOG_BOT_PATHS" in wf_text
    assert 'new_mode != "100644"' in wf_text
    assert 'gh pr create --base "$BASE_BRANCH"' in wf_text


def test_tzdata_win32_dependency_in_pyproject_and_requirements() -> None:
    pyproject_data = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    deps = [str(d) for d in pyproject_data["project"]["dependencies"]]
    assert any("tzdata>=2024.1" in d and "sys_platform" in d and "'win32'" in d for d in deps)

    req_lines = [ln.strip() for ln in (REPO_ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines() if ln.strip()]
    assert any("tzdata>=2024.1" in ln and "sys_platform" in ln and "win32" in ln for ln in req_lines)


def _scan_lock_or_fchmod_offenders(source: str, filename: str) -> list[str]:
    offenders: list[str] = []
    tree = ast.parse(source, filename=filename)
    fcntl_names, os_names = {"fcntl"}, {"os"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "fcntl":
                    fcntl_names.add(alias.asname or alias.name)
                    offenders.append(f"{filename}:{node.lineno}: import {alias.name}")
                elif alias.name == "os" and alias.asname:
                    os_names.add(alias.asname)
        elif isinstance(node, ast.ImportFrom):
            if node.module == "fcntl":
                offenders.append(f"{filename}:{node.lineno}: from fcntl import")
            elif node.module == "os" and any(alias.name == "fchmod" for alias in node.names):
                offenders.append(f"{filename}:{node.lineno}: from os import fchmod")
    for node in ast.walk(tree):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.value.id in fcntl_names and node.attr == "flock":
                offenders.append(f"{filename}:{node.lineno}: {node.value.id}.flock")
            if node.value.id in os_names and node.attr == "fchmod":
                offenders.append(f"{filename}:{node.lineno}: {node.value.id}.fchmod")
    return offenders


def test_no_direct_fcntl_or_unguarded_fchmod_in_src_agy_nexus() -> None:
    assert len(_scan_lock_or_fchmod_offenders("import fcntl as fc\nfrom os import fchmod\nfc.flock(1, 2)\n", "sample.py")) == 3
    offenders: list[str] = []
    for py_path in sorted((REPO_ROOT / "src" / "agy_nexus").glob("*.py")):
        if py_path.name == "file_lock.py":
            continue
        offenders.extend(_scan_lock_or_fchmod_offenders(py_path.read_text(encoding="utf-8"), py_path.name))
    assert offenders == []
