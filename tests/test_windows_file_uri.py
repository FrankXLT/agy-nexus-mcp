# SPDX-License-Identifier: AGPL-3.0-or-later
"""Cross-platform unit tests for Windows and percent-encoded file:// workspace URI normalization."""
from __future__ import annotations

import json
from pathlib import Path
import sys
from unittest.mock import patch

import pytest

SRC_DIR = Path(__file__).resolve().parents[1] / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus.handoff_queue_store import _strip_ws_uri
from agy_nexus import sessions


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("file:///d%3A/Projects/example-repo", "D:/Projects/example-repo"),
        ("file:///d%3A/Projects/example-repo/", "D:/Projects/example-repo"),
        ("file:///c%3A/Projects/%E4%B8%AD%E6%96%87%E7%9B%AE%E5%BD%95", "C:/Projects/中文目录"),
        ("file://localhost/d%3A/Projects/my%20repo/", "D:/Projects/my repo"),
        ("/d%3A/Projects/example-repo/", "D:/Projects/example-repo"),
        ("file:///d:/", "D:/"),
        ("file:///d://", "D:/"),
        ("D:\\\\", "D:/"),
        ("D:\\Projects\\example-repo\\", "D:/Projects/example-repo"),
        ("file:///home/user/my%20repo/", "/home/user/my repo"),
        ("/home/user/example-repo/", "/home/user/example-repo"),
        ("/", "/"),
        ("", ""),
    ],
)
def test_strip_ws_uri_windows_and_posix(raw: str, expected: str) -> None:
    assert _strip_ws_uri(raw) == expected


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
