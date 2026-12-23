# SPDX-License-Identifier: AGPL-3.0-or-later
"""Cross-platform unit tests for Windows and percent-encoded file:// workspace URI normalization."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sqlite3
import sys
import types
from unittest.mock import patch

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SRC_DIR = REPO_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import (
    bucket_scanner,
    digest_evidence,
    polyglot_index,
    session_gallery,
    session_status,
    sessions,
    target_resolver,
    tools_workspace,
    virtual_uris,
    wire_schemas,
    workspace,
)
from agy_nexus.handoff_queue_store import _strip_ws_uri

_VALID_WINDOWS_AND_POSIX_CASES = [
    ("file:///d%3A/Projects/example-repo", "D:/Projects/example-repo"),
    ("file:///d%3A/Projects/example-repo/", "D:/Projects/example-repo"),
    ("file:///c%3A/Projects/%E4%B8%AD%E6%96%87%E7%9B%AE%E5%BD%95", "C:/Projects/中文目录"),
    ("file://localhost/d%3A/Projects/my%20repo/", "D:/Projects/my repo"),
    ("/d%3A/Projects/example-repo/", "D:/Projects/example-repo"),
    ("/d%3A\\Projects\\repo", "D:/Projects/repo"),
    ("file:///d:/", "D:/"),
    ("file:///d://", "D:/"),
    ("D:\\\\", "D:/"),
    ("D:\\Projects\\example-repo\\", "D:/Projects/example-repo"),
    ("file:///home/user/my%20repo/", "/home/user/my repo"),
    ("file:///%255C%255Cevil%255Cshare", "/%5C%5Cevil%5Cshare"),
    ("file:///foo#L10", "/foo#L10"),
    ("/home/user/example-repo/", "/home/user/example-repo"),
    ("/", "/"),
    ("", ""),
]

_REJECTED_UNC_SSRF_AND_CTRL_URIS = [
    "file://evil/share",
    "FiLe://evil/share",
    "file://evil.example/c$/foo",
    "file://user@evil/share",
    "file://[::1]/share",
    "file://evil%2Fshare",
    "file://localhost:8080/repo",
    "file://localhost?foo=1",
    "file://localhost#frag",
    "file://?q",
    "file://#frag",
    "file://localhost\\evil\\share",
    "file:/\\evil/share",
    "file:\\/etc/passwd",
    "file:/\\/etc/passwd",
    "file:\\\\evil\\share",
    "file:////evil/share",
    "//evil/share/repo",
    "\\\\evil\\share\\repo",
    "file://localhost//evil/share",
    "file://localhost/%5C%5Cevil%5Cshare",
    "file://localhost/%2F%2Fevil/share",
    "file:///c%3A",
    "file:///%20",
    "file:///c%3A/foo%00bar",
    "file:///c%3A/foo%0abar",
    "file:///c%3A/foo%1fbar",
    "file:///c%3A/foo%7fbar",
    "C:\\foo\\bar\x00",
    "file:///home/user/a\nrepo",
    "file://",
    "file://localhost",
]


@pytest.fixture(scope="module")
def host_bridge_pm() -> types.ModuleType:
    """Load host_bridge/project_manager.py via importlib without mutating sys.path."""
    hb_dir = REPO_ROOT / "host_bridge"
    saved = {k: sys.modules.get(k) for k in ("host_bridge", "host_bridge.bridge_security", "host_bridge.project_manager")}
    try:
        pkg = types.ModuleType("host_bridge")
        pkg.__path__ = [str(hb_dir)]
        sys.modules["host_bridge"] = pkg
        sec_spec = importlib.util.spec_from_file_location("host_bridge.bridge_security", hb_dir / "bridge_security.py")
        assert sec_spec is not None and sec_spec.loader is not None
        sec_mod = importlib.util.module_from_spec(sec_spec)
        sys.modules["host_bridge.bridge_security"] = sec_mod
        sec_spec.loader.exec_module(sec_mod)

        pm_spec = importlib.util.spec_from_file_location("host_bridge.project_manager", hb_dir / "project_manager.py")
        assert pm_spec is not None and pm_spec.loader is not None
        pm_mod = importlib.util.module_from_spec(pm_spec)
        pm_spec.loader.exec_module(pm_mod)
        return pm_mod
    finally:
        for k, prev in saved.items():
            if prev is None:
                sys.modules.pop(k, None)
            else:
                sys.modules[k] = prev


@pytest.mark.parametrize(("raw", "expected"), _VALID_WINDOWS_AND_POSIX_CASES)
def test_strip_ws_uri_windows_and_posix(raw: str, expected: str) -> None:
    assert _strip_ws_uri(raw) == expected


def test_strip_ws_uri_single_pass_percent_decode(host_bridge_pm: types.ModuleType) -> None:
    double_encoded_unc = "file:///%255C%255Cevil%255Cshare"
    for fn in (_strip_ws_uri, host_bridge_pm._strip_ws_uri):
        out = fn(double_encoded_unc)
        assert out == "/%5C%5Cevil%5Cshare"
        assert not out.startswith("//")


@pytest.mark.parametrize("raw", _REJECTED_UNC_SSRF_AND_CTRL_URIS)
def test_strip_ws_uri_rejects_unc_ssrf_and_control_bytes(raw: str) -> None:
    assert _strip_ws_uri(raw) == ""


@pytest.mark.parametrize(
    ("raw", "expected"),
    [*_VALID_WINDOWS_AND_POSIX_CASES, *((u, "") for u in _REJECTED_UNC_SSRF_AND_CTRL_URIS)],
)
def test_host_bridge_strip_ws_uri_matches_matrix(
    host_bridge_pm: types.ModuleType, raw: str, expected: str
) -> None:
    assert host_bridge_pm._strip_ws_uri(raw) == expected


def test_hardened_call_sites_fail_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    bad_uri = "file://evil/share"
    assert session_gallery._normalize_ws_path(bad_uri) == ""
    assert digest_evidence.safe_module_label(bad_uri) == ""

    sign_calls: list[tuple[str, str]] = []
    md_in = f"![pic]({bad_uri})"
    md_out = bucket_scanner._rewrite_md_media_targets(
        md_in,
        [(tmp_path, "repo:ws", tmp_path, tmp_path)],
        sign_fn=lambda scope, rel, ttl_seconds=0: sign_calls.append((scope, rel)) or "/web/media/x",
    )
    assert md_out == md_in
    assert sign_calls == []

    validated_path, _, _ = virtual_uris._validate_workspace_subpath(tmp_path, bad_uri)
    assert validated_path is None

    lease_err = tools_workspace.validate_scoped_subpaths(bad_uri, "conv-123", tmp_path, [])
    assert lease_err is not None
    assert "LEASE_SCOPE_MISMATCH" in lease_err

    seen_ws_paths: list[Path] = []
    monkeypatch.setattr(wire_schemas, "_scan_cached_mcp_buckets", lambda _d: ({}, {}))
    monkeypatch.setattr(wire_schemas, "_load_schema_filter", lambda _d: {"active": False})
    monkeypatch.setattr(wire_schemas, "discover_workspace_paths", lambda _ctx: ([], {}))
    monkeypatch.setattr(
        wire_schemas,
        "scan_workspace_mcp_configs",
        lambda ws_paths, _ws_pids: seen_ws_paths.extend(ws_paths) or {},
    )
    paths_ctx = {"mcp_cache_dir": tmp_path / "mcp"}
    wire_schemas._discover_base_mcp_schemas(
        tmp_path,
        paths_ctx,
        include_live=False,
        extra_projects_map={"proj-bad": {"workspace_paths": [bad_uri]}},
    )
    assert seen_ws_paths == []
    assert Path("/") not in seen_ws_paths
    assert Path.cwd() not in seen_ws_paths


def test_scoped_subpaths_and_selectors_fail_closed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    repo_ws = tmp_path / "myrepo"
    repo_ws.mkdir()
    rejected_subpaths = [
        "outline:file://evil/share",
        "symbol:file:///etc/passwd",
        "file:file:///%2e%2e/%2e%2e/etc/passwd",
        "[myrepo] file://evil/share",
        "file:///d%3A/Secret/x.py",
        "X:foo",
    ]
    for sub in rejected_subpaths:
        err = tools_workspace.validate_scoped_subpaths(sub, "conv-123", repo_ws, [])
        assert err is not None and "LEASE_SCOPE_MISMATCH" in err, f"Expected rejection for {sub!r}"
    assert tools_workspace.validate_scoped_subpaths("file:src/app.py", "conv-123", repo_ws, []) is None
    assert tools_workspace.validate_scoped_subpaths("outline:src/app.py#foo", "conv-123", repo_ws, []) is None

    for bad_root in ("\\\\evil\\share", "myproj\x00", "foo\\..\\bar"):
        guard = target_resolver._guard_outside_allowed_roots(bad_root, "none")
        assert guard is not None
        assert guard["guard_error"]["status"] == "OUTSIDE_ALLOWED_ROOTS"

    monkeypatch.setitem(workspace.SESSION_STATE, "selected_workspace", str(repo_ws))
    assert workspace._resolve_workspace_str("file://evil/share") == ""

    for bad_sel in (
        "\\\\evil\\share\\a.py", "//evil/share/a.py", "file:\\\\evil\\share\\a.py",
        "file:/\\evil/share", "file:\\/etc/passwd", "file:/\\/etc/passwd",
        "file://localhost\\evil\\share", "file:///c%3A", "file:///%20",
        "file://?q", "file://#frag", "outline:file:\\/etc/passwd", "src/a.py\x00.txt",
    ):
        assert polyglot_index._clean_selector_uri(bad_sel) == "", f"Expected rejection for {bad_sel!r}"
    assert polyglot_index._clean_selector_uri("src/app.py#L10-L20") == "src/app.py#L10-L20"

    monkeypatch.setattr(polyglot_index, "_allowed_workspace_roots", lambda: [repo_ws])
    is_file_calls: list[Path] = []
    orig_is_file = Path.is_file
    def _spy_is_file(self: Path) -> bool:
        is_file_calls.append(self)
        return orig_is_file(self)
    monkeypatch.setattr(Path, "is_file", _spy_is_file)
    for bad_target in ("", "//evil/share/a.py", "/\\evil/share/a.py", str(tmp_path / "outside.py")):
        cand, err_obj = polyglot_index._resolve_target_file(repo_ws, bad_target)
        assert cand is None and err_obj is not None and err_obj["error_code"] == "ACCESS_DENIED"
    assert is_file_calls == []


def test_find_latest_session_ignores_root_uri_and_normalizes_ws_path(tmp_path: Path) -> None:
    db_file = tmp_path / "state.vscdb"
    con = sqlite3.connect(db_file)
    con.execute(
        "CREATE TABLE conversation_summaries "
        "(conversation_id TEXT, workspace_uris TEXT, parent_conversation_id TEXT, last_modified_time INTEGER)"
    )
    con.executemany(
        "INSERT INTO conversation_summaries VALUES (?, ?, ?, ?)",
        [
            ("conv-root", '["file:///"]', "", 400),
            ("conv-drv", '["file:///d%3A/"]', "", 350),
            ("conv-app2", '["file:///projects/app2"]', "", 300),
            ("conv-win", '["file:///d%3A/Projects/app"]', "", 200),
        ],
    )
    con.commit()
    con.close()

    assert session_status.find_latest_session_for_workspace("/projects/my-repo", db_file=db_file) == ""
    assert session_status.find_latest_session_for_workspace("/projects/app", db_file=db_file) == ""
    assert session_status.find_latest_session_for_workspace("D:\\Projects\\other", db_file=db_file) == ""
    assert session_status.find_latest_session_for_workspace("file:///d%3A/Projects/app", db_file=db_file) == "conv-win"
    assert session_status.find_latest_session_for_workspace("D:\\Projects\\app", db_file=db_file) == "conv-win"


def test_load_projects_map_decodes_windows_file_uris(tmp_path: Path) -> None:
    proj_dir = tmp_path / "projects"
    proj_dir.mkdir()
    payload = {
        "id": "proj-win-01",
        "name": "example-repo",
        "projectResources": {
            "resources": [
                {"gitFolder": {"folderUri": "file:///d%3A/Projects/example-repo"}},
                {"folderUri": "file:///c%3A/Work/%E4%B8%AD%E6%96%87%E7%9B%AE%E5%BD%95/"},
            ]
        },
    }
    (proj_dir / "proj-win-01.json").write_text(json.dumps(payload), encoding="utf-8")

    with patch.object(sessions.cfg, "AGY_CONFIG_DIR", tmp_path):
        proj_map = sessions._load_projects_map()

    assert proj_map["proj-win-01"]["workspace_paths"] == [
        "D:/Projects/example-repo",
        "C:/Work/中文目录",
    ]


def test_resolve_canonical_project_matches_encoded_windows_uri(tmp_path: Path) -> None:
    proj_dir = tmp_path / "projects"
    proj_dir.mkdir()
    payload = {
        "id": "proj-win-02",
        "name": "sample-app",
        "projectResources": {
            "resources": [
                {"gitFolder": {"folderUri": "file:///d%3A/Projects/sample-app"}},
            ]
        },
    }
    (proj_dir / "proj-win-02.json").write_text(json.dumps(payload), encoding="utf-8")

    with patch.object(sessions.cfg, "AGY_CONFIG_DIR", tmp_path):
        pid, pname = sessions.resolve_canonical_project_for_workspace(
            "file:///d%3A/Projects/sample-app/sub", ""
        )

    assert (pid, pname) == ("proj-win-02", "sample-app")
