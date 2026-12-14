#!/usr/bin/env python3
"""tests/test_v540_git_routes_and_security.py — v5.4.0 Git HTTP Routes, Security Guards, Secret Scrubbing & Demo VM Parity."""
from __future__ import annotations

import ast
import asyncio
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
WEB_DIR = ROOT_DIR / "web"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import agy_nexus.config as cfg  # noqa: E402
import agy_nexus.git_attribution as git_attribution  # noqa: E402
import agy_nexus.git_diff as git_diff  # noqa: E402
import agy_nexus.git_topology as git_topology  # noqa: E402
import agy_nexus.passkey_store as passkey_store  # noqa: E402
import agy_nexus.web_routes as web_routes  # noqa: E402


@pytest.fixture(autouse=True)
def _isolate_v540_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    """Hermetically isolate all AGY directories, workspace pillar roots, auth env, and git caches."""
    data_dir = tmp_path / "antigravity"
    brain_dir = data_dir / "brain"
    bg_dir = data_dir / "sidecar_data" / "ag-bridge-bg"
    cfg_dir = tmp_path / "config"
    ws_dir = tmp_path / "workspace"
    projects_dir = ws_dir / "projects"
    workbooks_dir = ws_dir / "workbooks"
    conf_dir = ws_dir / "configuration"
    gitlab_dir = ws_dir / "gitlab"
    for d in (data_dir, brain_dir, bg_dir, cfg_dir / "projects", projects_dir, workbooks_dir, conf_dir, gitlab_dir):
        d.mkdir(parents=True, exist_ok=True)
    db_file = data_dir / "missing.db"
    for env_k in ("AGY_RECOVERY_PASSWORD", "AGY_RECOVERY_PASSWORD_HASH", "AGY_RECOVERY_ALLOWED_IPS", "AGY_TRUSTED_PROXIES", "PATH_SECRET"):
        monkeypatch.delenv(env_k, raising=False)
    for mod in (cfg, web_routes, git_attribution):
        for attr, val in (
            ("AGY_DATA_DIR", data_dir), ("AGY_BRAIN_DIR", brain_dir), ("AGY_BG_DIR", bg_dir),
            ("AGY_DB_FILE", db_file), ("AGY_CONFIG_DIR", cfg_dir), ("AGY_WORKSPACE_DIR", ws_dir),
            ("AGY_PROJECTS_DIR", projects_dir), ("AGY_WORKBOOKS_DIR", workbooks_dir),
            ("AGY_CONFIGURATION_DIR", conf_dir), ("AGY_GITLAB_DIR", gitlab_dir),
            ("STATE_FILE", bg_dir / "session_state.json"),
        ):
            if hasattr(mod, attr):
                monkeypatch.setattr(mod, attr, val)
    monkeypatch.setattr(cfg, "PATH_SECRET", "")
    monkeypatch.setattr(cfg, "PASS_HASH", "")
    monkeypatch.setattr(git_topology, "resolve_source_repo_root", lambda _=None: None)
    git_topology.clear_git_topology_cache()
    yield {"tmp": tmp_path, "bg": bg_dir, "cfg": cfg_dir, "projects": projects_dir, "outside": tmp_path / "outside"}
    git_topology.clear_git_topology_cache()


def _run_git(repo: Path, *args: str) -> str:
    env = {"PATH": "/usr/bin:/bin:/usr/local/bin", "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C.UTF-8"}
    proc = subprocess.run(
        ["git", *args], cwd=str(repo), env=env, capture_output=True, text=True, check=True,
    )
    return proc.stdout


def _setup_demo_repo(env: dict[str, Path]) -> Path:
    repo = env["projects"] / "demo-repo"
    repo.mkdir(parents=True, exist_ok=True)
    _run_git(repo, "init", "-b", "main")
    _run_git(repo, "config", "user.name", "Maya Lin")
    _run_git(repo, "config", "user.email", "maya.lin@example.com")
    (repo / "README.md").write_text("# Demo Repo\n", encoding="utf-8")
    (repo / "app.py").write_text("VALUE = 1\n", encoding="utf-8")
    (repo / "big.txt").write_text("\n".join(f"line {i:03d}" for i in range(420)) + "\n", encoding="utf-8")
    (repo / "tracked.bin").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
    _run_git(repo, "add", ".")
    _run_git(repo, "commit", "-m", "chore: initial baseline")
    _run_git(repo, "checkout", "-b", "develop")
    (repo / "feature.py").write_text("FEATURE = True\n", encoding="utf-8")
    _run_git(repo, "add", "feature.py")
    _run_git(repo, "commit", "-m", "feat: add develop branch")
    proj_doc = {"id": "demo-proj", "name": "Demo Project", "projectResources": {"resources": [{"folderUri": str(repo)}]}}
    (env["cfg"] / "projects" / "demo-proj.json").write_text(json.dumps(proj_doc), encoding="utf-8")
    return repo


def _asgi_call(
    path: str, method: str = "GET", raw_qs: str = "",
    headers: list[tuple[bytes, bytes]] | None = None, client_ip: str = "127.0.0.1",
) -> tuple[bool, int, dict[str, str], Any]:
    sent: list[dict[str, Any]] = []
    done = False

    async def _receive() -> dict[str, Any]:
        nonlocal done
        if not done:
            done = True
            return {"type": "http.request", "body": b"", "more_body": False}
        return {"type": "http.disconnect"}

    async def _send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    scope = {"type": "http", "method": method, "path": path, "headers": headers or [], "client": (client_ip, 50540)}
    handled = asyncio.run(web_routes.handle_web_request(scope, _receive, _send, WEB_DIR, path, method, headers or [], raw_qs=raw_qs))
    start = next((m for m in sent if m.get("type") == "http.response.start"), {})
    hdr_map = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in start.get("headers", [])}
    raw_out = b"".join(m.get("body", b"") for m in sent if m.get("type") == "http.response.body")
    body = json.loads(raw_out.decode("utf-8")) if raw_out else {}
    return handled, int(start.get("status", 0)), hdr_map, body


def test_v540_git_routes_auth_csrf_and_method_gate(
    _isolate_v540_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Enforce Bearer/cookie auth, nxl_ rejection, unapproved-IP 403, CSRF 403, 405 Allow, 404 & 400."""
    _setup_demo_repo(_isolate_v540_env)
    endpoints = ("repos", "topology", "branches", "status", "diff")
    for ep in endpoints:
        qs = "demo=1" if ep == "topology" else ""
        handled, st, _, body = _asgi_call(f"/web/api/git/{ep}", raw_qs=qs)
        assert handled and st == 401 and body.get("locked") is True
        lease_hdr = [(b"authorization", b"Bearer nxl_fakeLeaseToken0000000001")]
        _, st_l, _, body_l = _asgi_call(f"/web/api/git/{ep}", raw_qs=qs, headers=lease_hdr)
        assert st_l == 401 and body_l.get("locked") is True

    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", "test-recovery-v540")
    monkeypatch.setenv("AGY_RECOVERY_ALLOWED_IPS", "127.0.0.1/32")
    _, st_ip, _, body_ip = _asgi_call(
        "/web/api/git/repos", headers=[(b"x-nexus-passphrase", b"test-recovery-v540")], client_ip="198.51.100.42",
    )
    assert st_ip == 403 and body_ip.get("code") == "RECOVERY_IP_NOT_ALLOWED"

    monkeypatch.setattr(cfg, "PATH_SECRET", "test-path-secret-v540-only")
    bearer_hdr = [(b"authorization", b"Bearer test-path-secret-v540-only")]
    for ep in endpoints:
        _, st_ok, _, body_ok = _asgi_call(f"/web/api/git/{ep}", raw_qs="repo=demo-proj", headers=bearer_hdr)
        assert st_ok == 200 and body_ok.get("ok") is True

    sess = passkey_store.issue_web_session(bg_dir=_isolate_v540_env["bg"])
    cookie_hdr = [(b"cookie", f"{sess['cookie_name']}={sess['cookie_value']}".encode("utf-8"))]
    for ep in endpoints:
        _, st_ck, _, body_ck = _asgi_call(f"/web/api/git/{ep}", raw_qs="repo=demo-proj", headers=cookie_hdr)
        assert st_ck == 200 and body_ck.get("ok") is True

    _, st_csrf, _, body_csrf = _asgi_call(
        "/web/api/git/repos", method="POST", headers=[*cookie_hdr, (b"sec-fetch-site", b"cross-site")],
    )
    assert st_csrf == 403 and body_csrf.get("code") == "ORIGIN_MISMATCH"

    for verb in ("POST", "DELETE"):
        _, st_405, hdrs_405, _ = _asgi_call("/web/api/git/repos", method=verb, headers=bearer_hdr)
        assert st_405 == 405 and hdrs_405.get("allow") == "GET, HEAD"
    _, st_head, _, body_head = _asgi_call("/web/api/git/repos", method="HEAD", headers=bearer_hdr)
    assert st_head == 200 and body_head == {}
    _, st_404, _, _ = _asgi_call("/web/api/git/nope", headers=bearer_hdr)
    assert st_404 == 404

    for ep, qs in (
        ("status", "repo=../../etc"),
        ("status", "repo=demo-proj&worktree=wt_missing"),
        ("topology", "repo=demo-proj&base=-p"),
        ("diff", "repo=demo-proj&scope=commit&commit=--exec=id"),
        ("diff", "repo=demo-proj&path=../secrets"),
    ):
        _, st_400, _, _ = _asgi_call(f"/web/api/git/{ep}", raw_qs=qs, headers=bearer_hdr)
        assert st_400 == 400


def test_v540_symlinks_traversal_and_cwe88_rejected(
    _isolate_v540_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Refuse symlinked repo roots, .git dirs, target files, path traversal, NUL bytes, and CWE-88 flags."""
    repo = _setup_demo_repo(_isolate_v540_env)
    outside = _isolate_v540_env["outside"]
    outside.mkdir(parents=True, exist_ok=True)
    secret_file = outside / "outside.txt"
    secret_file.write_text("TOP_SECRET\n", encoding="utf-8")

    sym_repo = _isolate_v540_env["projects"] / "sym-repo"
    sym_repo.symlink_to(repo)
    bad_git_repo = _isolate_v540_env["projects"] / "bad-git-repo"
    bad_git_repo.mkdir()
    (bad_git_repo / ".git").symlink_to(repo / ".git")
    (repo / "link.txt").symlink_to(secret_file)

    with pytest.raises(ValueError, match="symlink"):
        git_topology.resolve_safe_git_repo(str(sym_repo))
    with pytest.raises(ValueError, match="symlink"):
        git_topology.resolve_safe_git_repo(str(bad_git_repo))
    with pytest.raises(ValueError, match="symlink"):
        git_topology.validate_git_pathspec("link.txt", repo, check_symlink=True)

    for bad_ref in ("-p", "--exec=id", "main\x00bad", "../HEAD", "refs//bad", "head@{0}"):
        with pytest.raises(ValueError):
            git_topology.validate_git_ref(bad_ref)
    for bad_path in ("../secrets", "a/../../b", "foo\x00bar", "-p", "--upload-pack=evil", "/etc/passwd"):
        with pytest.raises(ValueError):
            git_topology.validate_git_pathspec(bad_path, repo, check_symlink=True)

    monkeypatch.setattr(cfg, "PATH_SECRET", "test-path-secret-v540-only")
    auth = [(b"authorization", b"Bearer test-path-secret-v540-only")]
    for ep, qs in (
        ("status", f"repo={sym_repo}"),
        ("status", f"repo={bad_git_repo}"),
        ("diff", "repo=demo-proj&path=link.txt"),
        ("diff", "repo=demo-proj&path=../secrets"),
        ("diff", "repo=demo-proj&path=foo%00bar"),
        ("diff", "repo=demo-proj&path=-p"),
        ("diff", "repo=demo-proj&scope=commit&commit=--exec=id"),
        ("topology", "repo=demo-proj&base=-p"),
        ("topology", "repo=demo-proj&base=main%00x"),
    ):
        _, st, _, _ = _asgi_call(f"/web/api/git/{ep}", raw_qs=qs, headers=auth)
        assert st == 400
    _, st_tree, _, tree_body = _asgi_call("/web/api/git/status", raw_qs="repo=demo-proj", headers=auth)
    assert st_tree == 200
    link_entry = next(e for e in tree_body["untracked"] if e["path"] == "link.txt")
    assert link_entry["is_symlink"] is True and link_entry["diffable"] is False


def test_v540_sensitive_files_secret_scrubbing_binary_and_pagination(
    _isolate_v540_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Redact sensitive filenames, scrub fake tokens/home paths, shield binary bytes, and paginate diffs."""
    repo = _setup_demo_repo(_isolate_v540_env)
    monkeypatch.setattr(cfg, "PATH_SECRET", "test-path-secret-v540-only")
    auth = [(b"authorization", b"Bearer test-path-secret-v540-only")]

    sens_names = (".env", "secrets.env", "credentials.json", "private.key")
    for name in sens_names:
        (repo / name).write_text("DUMMY_PLACEHOLDER=1\n", encoding="utf-8")
        assert git_diff.is_blocked_git_diff_path(name) == (True, "sensitive_filename")

    fake_vals = [
        "nxl_" + "a1b2c3d4" * 3,
        "AIza" + "FakeTestKeyValue123456",
        "sk-" + "FakeOpenAIToken123456",
        "ghp_" + "FakeGitHubToken123456",
        "glpat-" + "FakeGitLabToken123456",
        "FakeBearerTokenValue99",
        "FakePassWordValue99",
    ]
    raw_secret_lines = "\n".join([
        f"LEASE={fake_vals[0]}", f"GKEY={fake_vals[1]}", f"OKEY={fake_vals[2]}",
        f"GH={fake_vals[3]}", f"GL={fake_vals[4]}", f"Authorization: Bearer {fake_vals[5]}",
        f"password={fake_vals[6]}", f"HOME_REF={Path.home() / 'workspace' / 'notes.md'}",
    ])
    scrubbed, n_scrub = git_diff.scrub_git_secrets(raw_secret_lines)
    assert n_scrub >= 7
    assert "[REDACTED_LEASE_TOKEN]" in scrubbed and "[REDACTED_SECRET]" in scrubbed
    assert "~/workspace/notes.md" in scrubbed
    for tok in fake_vals:
        assert tok not in scrubbed

    (repo / "app.py").write_text(f"VALUE = 2\n# {raw_secret_lines.replace(chr(10), ' | ')}\n", encoding="utf-8")
    (repo / "blob.bin").write_bytes(b"\x00\x01\x02RAW_BINARY_SENTINEL\x00\xff")
    (repo / "tracked.bin").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDRRAW_TRACKED_BIN")
    (repo / "big.txt").write_text("\n".join(f"updated {i:03d} payload" for i in range(420)) + "\n", encoding="utf-8")

    _, st_status, _, status_body = _asgi_call("/web/api/git/status", raw_qs="repo=demo-proj", headers=auth)
    assert st_status == 200
    all_entries = {e["path"]: e for bucket in ("untracked", "modified", "staged", "conflicted") for e in status_body[bucket]}
    for name in sens_names:
        assert all_entries[name]["is_sensitive"] is True and all_entries[name]["diffable"] is False
        _, st_d, _, d_body = _asgi_call("/web/api/git/diff", raw_qs=f"repo=demo-proj&scope=untracked&path={name}", headers=auth)
        assert st_d == 200 and d_body["redacted"] is True and d_body["redaction_reason"] == "sensitive_filename" and d_body["diff_text"] == ""

    _, st_app, _, app_diff = _asgi_call("/web/api/git/diff", raw_qs="repo=demo-proj&scope=unstaged&path=app.py", headers=auth)
    assert st_app == 200 and app_diff["secrets_scrubbed"] >= 7
    assert "[REDACTED_LEASE_TOKEN]" in app_diff["diff_text"] and "[REDACTED_SECRET]" in app_diff["diff_text"]
    for tok in fake_vals:
        assert tok not in app_diff["diff_text"]

    for scope_name, bname, sentinel in (("untracked", "blob.bin", "RAW_BINARY_SENTINEL"), ("unstaged", "tracked.bin", "RAW_TRACKED_BIN")):
        _, st_b, _, b_diff = _asgi_call("/web/api/git/diff", raw_qs=f"repo=demo-proj&scope={scope_name}&path={bname}", headers=auth)
        assert st_b == 200 and b_diff["is_binary"] is True and sentinel not in b_diff["diff_text"] and "\x00" not in b_diff["diff_text"]

    _, st_p1, _, p1 = _asgi_call("/web/api/git/diff", raw_qs="repo=demo-proj&scope=unstaged&path=big.txt&offset_lines=0&max_lines=45", headers=auth)
    assert st_p1 == 200 and p1["truncated"] is True and p1["returned_lines"] == 45 and p1["next_offset_lines"] == 45
    _, st_p2, _, p2 = _asgi_call("/web/api/git/diff", raw_qs="repo=demo-proj&scope=unstaged&path=big.txt&offset_lines=45&max_lines=45", headers=auth)
    assert st_p2 == 200 and p2["returned_lines"] == 45 and p2["diff_text"] != p1["diff_text"]
    _, st_pb, _, pb = _asgi_call("/web/api/git/diff", raw_qs="repo=demo-proj&scope=unstaged&path=big.txt&max_bytes=1024", headers=auth)
    assert st_pb == 200 and pb["truncated"] is True and pb["byte_length"] <= 1024 and (pb["next_offset_lines"] or 0) > 0


def test_v540_demo_git_vm_and_stats_hierarchy() -> None:
    """Verify DEMO_SNAPSHOT.git_fixtures, V9.DemoAdapter git APIs, 3-tier attribution & 700-step budget in Node VM."""
    node_bin = shutil.which("node")
    assert node_bin, "Node.js is required for v5.4.0 demo VM verification"
    probe = f"""
const fs = require("fs"), vm = require("vm");
const ctx = {{ window: {{}}, console, Date, Math, JSON, Array, Object, Number, String, Boolean, Set, Map, RegExp, Error, Promise, URL, encodeURIComponent, decodeURIComponent }};
ctx.window = ctx; ctx.AgyV9 = {{ state: {{}} }};
vm.createContext(ctx);
for (const rel of ["demo_snapshot.js", "v9/v9_demo_git.js", "v9/v9_demo_adapter.js"]) {{
  vm.runInContext(fs.readFileSync({json.dumps(str(WEB_DIR))} + "/" + rel, "utf8"), ctx, {{ filename: rel }});
}}
const A = ctx.AgyV9.DemoAdapter;
const snapFx = ctx.DEMO_SNAPSHOT && ctx.DEMO_SNAPSHOT.git_fixtures;
const snapTopo = snapFx && snapFx.topology_by_repo && snapFx.topology_by_repo["agy-nexus-mcp"];
const repos = A.getDemoGitRepos();
const topo = A.getDemoGitTopology("agy-nexus-mcp");
const branches = A.getDemoGitBranches("agy-nexus-mcp");
const status = A.getDemoGitStatus("agy-nexus-mcp", "wt_feat_lanes");
const diffDef = A.getDemoGitDiff("agy-nexus-mcp");
const diffCommit = A.getDemoGitDiff("agy-nexus-mcp", {{ scope: "commit", commit: "c30e71a8", path: "web/v9/v9_git_wave.js" }});
const diffEnv = A.getDemoGitDiff("agy-nexus-mcp", {{ path: ".env.local" }});
const diffPng = A.getDemoGitDiff("agy-nexus-mcp", {{ path: "docs/assets/code-health-watchlist.png" }});
const bundle = A.getDemoStatsBundle("month", "to_date", 0);
const synHier = {{
  top_projects: [{{ project_id: "agy-nexus-mcp" }}],
  other_projects: {{ project_id: "__other_projects__", projects: [{{ project_id: "quiet-ui-skills" }}] }},
  project_scope: {{ project_id: "all", is_rollup: true }},
}};
ctx.AgyV9.DemoGit.decorateHierarchyWithGit(synHier);
const br0 = (branches.branches || []).find((b) => b.name === "develop") || (branches.branches || [])[0];
process.stdout.write(JSON.stringify({{
  hasSnapFx: Boolean(snapFx),
  snapBranches: (snapTopo && snapTopo.branches || []).map(b => b.name),
  snapAuthors: [...new Set((snapTopo && snapTopo.commits || []).map(c => (c.author?.name || c.author_name) + ":" + (c.author?.initials || c.author_initials)))],
  usesSnapStatusByRepo: (status.files || []).some((f) => f.path === "web/v9/v9_git_wave.js") && Array.isArray(status.staged) && typeof status.counts?.total === "number",
  repoIds: (repos.repos || []).map(r => r.repo_id),
  canonRepoKeys: Boolean(repos.repos?.[0] && ("ahead" in repos.repos[0]) && ("behind" in repos.repos[0]) && ("active_sessions_count" in repos.repos[0])),
  tiers: [...new Set((topo.commits || []).map(c => Number(c.attribution_tier)))].sort(),
  authors: [...new Set((topo.commits || []).map(c => (c.author?.name || c.author_name) + ":" + (c.author?.initials || c.author_initials)))],
  seamSteps: [...new Set((topo.commits || []).map(c => c.context_budget && c.context_budget.rollover_seam_steps).filter(Boolean))],
  canonBudgetKeys: Boolean(br0?.effort?.context_budget && ("steps" in br0.effort.context_budget) && ("health" in br0.effort.context_budget) && Array.isArray(br0.sessions)),
  branchCount: (branches.branches || []).length,
  diffCommitScopeOk: diffCommit.scope === "commit" && diffCommit.commit === "c30e71a8",
  diffDefRedacted: Boolean(diffDef.redacted && diffDef.secrets_scrubbed >= 1 && String(diffDef.diff_text || "").includes("[REDACTED_LEASE_TOKEN]")),
  diffEnvOk: Boolean(diffEnv.redacted && diffEnv.is_sensitive && diffEnv.redaction_reason === "sensitive_filename" && diffEnv.diff_text === ""),
  diffPngOk: Boolean(diffPng.is_binary && diffPng.diff_text === ""),
  topGitSummaries: (bundle.project_hierarchy?.top_projects || []).every(p => Boolean(p.git_summary)),
  otherProjDecorated: Boolean(synHier.other_projects.git_summary?.available && synHier.other_projects.projects[0].git_summary?.available && synHier.git_rollup?.repo_count >= 1),
  hasRollup: Boolean(bundle.project_hierarchy?.git_rollup && ("repo_count" in bundle.project_hierarchy.git_rollup) && ("dirty_repo_count" in bundle.project_hierarchy.git_rollup)),
}}));
"""
    proc = subprocess.run([node_bin, "-e", probe], cwd=str(ROOT_DIR), capture_output=True, text=True, check=False, timeout=20)
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    assert out["hasSnapFx"] is True and len(out["snapBranches"]) >= 3
    assert {"Maya Lin:ML", "Devon Park:DP"}.issubset(set(out["snapAuthors"]))
    assert out["usesSnapStatusByRepo"] and out["canonRepoKeys"] and out["canonBudgetKeys"]
    assert "agy-nexus-mcp" in out["repoIds"] and out["tiers"] == [1, 2, 3]
    assert {"Maya Lin:ML", "Devon Park:DP"}.issubset(set(out["authors"]))
    assert out["seamSteps"] == [700] and out["branchCount"] >= 3 and out["diffCommitScopeOk"]
    assert out["diffDefRedacted"] and out["diffEnvOk"] and out["diffPngOk"]
    assert out["topGitSummaries"] and out["otherProjDecorated"] and out["hasRollup"]


def test_v540_p1_diff_redaction_and_bypass_hardening(
    _isolate_v540_env: dict[str, Path], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify Basic/Token Auth + truncated PEM scrubbing, .gitignore untracked guard, blob guard, diff --cc/quoted/headerless parsing, and ENAMETOOLONG 400."""
    repo = _setup_demo_repo(_isolate_v540_env)
    monkeypatch.setattr(cfg, "PATH_SECRET", "test-path-secret-v540-only")
    auth = [(b"authorization", b"Bearer test-path-secret-v540-only")]

    pem_and_auth = "Authorization: Basic dXNlcjpwYXNz\nAuthorization: Token secret999\n+-----BEGIN RSA PRIVATE KEY-----\n+MIIEpAIBAAKCAQEAxyz\n@@ -9,2 +9,2 @@\n+KEEP_LINE = 1\n"
    scrubbed, n_sc = git_diff.scrub_git_secrets(pem_and_auth)
    assert n_sc >= 3 and "dXNlcjpwYXNz" not in scrubbed and "secret999" not in scrubbed and "MIIEpAIBAAKCAQEAxyz" not in scrubbed and "KEEP_LINE = 1" in scrubbed
    assert git_diff.is_blocked_git_diff_path("credentials_prod.yaml") == (True, "sensitive_filename")

    (repo / ".gitignore").write_text("ignored_secret.txt\n", encoding="utf-8")
    (repo / "ignored_secret.txt").write_text("DO_NOT_LEAK_IGNORED\n", encoding="utf-8")
    _, st_ig, _, d_ig = _asgi_call("/web/api/git/diff", raw_qs="repo=demo-proj&scope=untracked&path=ignored_secret.txt", headers=auth)
    assert st_ig == 200 and "DO_NOT_LEAK_IGNORED" not in d_ig["diff_text"] and d_ig["diff_text"] == ""

    outside = _isolate_v540_env["outside"]
    outside.mkdir(parents=True, exist_ok=True)
    (outside / "s.txt").write_text("OUT\n", encoding="utf-8")
    (repo / "symdir").symlink_to(outside)
    _, st_sym_s, _, tree_s = _asgi_call("/web/api/git/status", raw_qs="repo=demo-proj", headers=auth)
    assert st_sym_s == 200 and any(e["is_symlink"] and not e["diffable"] for e in tree_s["untracked"])
    assert _asgi_call("/web/api/git/diff", raw_qs="repo=demo-proj&path=symdir/s.txt", headers=auth)[1] == 400

    blob_sha = _run_git(repo, "rev-parse", "HEAD:app.py").strip()
    assert _asgi_call("/web/api/git/diff", raw_qs=f"repo=demo-proj&scope=commit&commit={blob_sha}", headers=auth)[1] == 400

    raw_multi = (
        "diff --cc .env\nindex a,b..c\n--- a/.env\n+++ b/.env\n+SECRET=1\n"
        "--- a/secrets.yaml\n+++ b/secrets.yaml\n@@ -1 +1 @@\n+API_KEY=abc\n"
        'diff --git "a/dir space/id_rsa" "b/dir space/public.txt"\nrename from "dir space/id_rsa"\nrename to "dir space/public.txt"\n'
    )
    san, files_m, red_m, _ = git_diff._sanitize_multifile_diff(raw_multi)
    assert red_m is True and "SECRET=1" not in san and "API_KEY=abc" not in san and all(f["redacted"] for f in files_m)

    calls: list[str] = []
    monkeypatch.setattr(git_diff, "_is_worktree_accessible", lambda _p: False)
    monkeypatch.setattr(git_diff, "_try_host_bridge_inspect", lambda *a, **k: calls.append("called") or {})
    sens_res = git_diff.get_git_diff_payload(repo, scope="unstaged", path=".env")
    assert sens_res["redacted"] is True and sens_res["diff_text"] == "" and calls == []
    import agy_nexus.git_web_routes as git_web_routes
    monkeypatch.setattr(git_web_routes, "get_git_diff_payload", lambda *a, **k: (_ for _ in ()).throw(OSError("File name too long")))
    _, st_os, _, body_os = _asgi_call("/web/api/git/diff", raw_qs="repo=demo-proj&scope=unstaged&path=app.py", headers=auth)
    assert st_os == 400 and "File name too long" in body_os.get("error", "")
    import agy_nexus.handoff_queue as hq_mod
    hq_calls: list[dict[str, Any]] = []
    monkeypatch.setattr(git_web_routes, "get_warm_ledger_snapshot", lambda **_k: {"tree_bundle": {"projects": [{"project_id": "other-proj", "sessions": [{"conversation_id": "s-live-1", "is_running": True, "workspace_path": str(repo)}]}]}})
    monkeypatch.setattr(agy_handoffs_fn := hq_mod, "list_handoff_tickets", lambda *_a, **kw: hq_calls.append(kw) or {"tickets": [{"handoff_id": "demo-proj-1", "status": "IN_WORK", "project_id": "demo-proj", "claimed_by_conversation_id": "s-live-2"}]})
    _, st_rp, _, body_rp = _asgi_call("/web/api/git/repos", headers=auth)
    assert st_rp == 200 and body_rp["repos"][0]["summary"]["active_sessions_count"] == 2
    assert hq_calls and hq_calls[0].get("auto_reconcile") is False and hq_calls[0].get("status_filter") == "IN_WORK"


def test_v540_large_diff_pagination_giant_line_and_non_ascii() -> None:
    """Verify zero-copy _sanitize_multifile_diff and bounded pagination on multi-MB diffs with giant non-ASCII lines."""
    hdr = "diff --git a/big.js b/big.js\nindex 111..222 100644\n--- a/big.js\n+++ b/big.js\n@@ -1,2 +1,3 @@\n"
    tok_ln = '+var token = "sk-liveSecretToken1234567890";\n'
    giant_ln = '+var art = "' + ("░▒▓█" * 1_100_000) + '";\n'
    big_diff = hdr + tok_ln + giant_ln
    san, files_b, red_b, _ = git_diff._sanitize_multifile_diff(big_diff)
    assert san is big_diff and red_b is False and files_b[0]["added"] == 2 and files_b[0]["deleted"] == 0

    p0 = git_diff._paginate_and_scrub_diff(big_diff, 0, 50, 4096)
    assert "sk-liveSecretToken" not in p0["diff_text"] and git_diff.REDACTED_SECRET in p0["diff_text"]
    assert p0["secrets_scrubbed"] >= 1 and p0["truncated"] is True and p0["byte_length"] <= 4096 and p0["next_offset_lines"] == 6

    p1 = git_diff._paginate_and_scrub_diff(big_diff, 6, 50, 4096)
    assert p1["returned_lines"] == 1 and p1["byte_length"] <= 4096 and "░" in p1["diff_text"]
    assert p1["truncated"] is True and p1["total_lines"] == 7

    p_end = git_diff._paginate_and_scrub_diff(big_diff, 99, 50, 4096)
    assert p_end["diff_text"] == "" and p_end["returned_lines"] == 0 and p_end["truncated"] is False and p_end["total_lines"] == 7


def test_v540_large_diff_multiline_pem_lookback() -> None:
    """Verify >64L PEM active-state tracking, mid-diff/EOF next_offset_lines, and LF-only alignment with \\u2028/\\r."""
    pad_lines = [f"+pad_{i:04d} = '{'a' * 100}'\n" for i in range(1600)]
    pem_hdr, pem_end = "+-----BEGIN RSA PRIVATE KEY-----\n", "+-----END RSA PRIVATE KEY-----\n"
    pem_body = [f"+MIIEpAIBAAKCAQEA_BODY_{i:02d}\n" for i in range(73)]
    pem_eof_diff = "".join(["diff --git a/a.py b/a.py\n", "@@ -1,1 +1,1675 @@\n", *pad_lines, pem_hdr, *pem_body, pem_end])
    pem_start = 2 + len(pad_lines)
    p_eof = git_diff._paginate_and_scrub_diff(pem_eof_diff, pem_start + 70, 20, 32768)
    assert "MIIEpAIBAAKCAQEA_BODY_" not in p_eof["diff_text"] and git_diff.REDACTED_SECRET in p_eof["diff_text"]
    assert p_eof["truncated"] is False and p_eof["next_offset_lines"] is None and p_eof["secrets_scrubbed"] >= 1

    tail_lines = [f"+SAFE_AFTER_PEM_{i} = {i}\n" for i in range(3)]
    pem_mid_diff = pem_eof_diff + "".join(tail_lines)
    p1 = git_diff._paginate_and_scrub_diff(pem_mid_diff, pem_start + 70, 6, 32768)
    assert "MIIEpAIBAAKCAQEA_BODY_" not in p1["diff_text"] and "SAFE_AFTER_PEM_0 = 0" in p1["diff_text"]
    assert p1["truncated"] is True and p1["next_offset_lines"] == pem_start + 76
    p2 = git_diff._paginate_and_scrub_diff(pem_mid_diff, p1["next_offset_lines"], 10, 32768)
    assert p2["diff_text"].startswith("+SAFE_AFTER_PEM_1 = 1") and git_diff.REDACTED_SECRET not in p2["diff_text"]

    uni_diff = "".join(["diff --git a/u.js b/u.js\n", "@@ -1,1 +1,1602 @@\n", *pad_lines, "+s = 'a\u2028b\rc';\n", "+NEXT_UNI = 1\n"])
    pu = git_diff._paginate_and_scrub_diff(uni_diff, 2 + len(pad_lines), 1, 32768)
    assert pu["returned_lines"] == 1 and pu["next_offset_lines"] == 2 + len(pad_lines) + 1
    assert git_diff._paginate_and_scrub_diff(uni_diff, pu["next_offset_lines"], 1, 32768)["diff_text"] == "+NEXT_UNI = 1\n"


def test_v540_wave_hygiene_pwa_assets_and_mcp_tool_parity() -> None:
    """Enforce <=500L/<=100L budgets, v9_demo_git.js in PWA_ASSETS, and unchanged 15/13 MCP tool counts."""
    wave_py = [
        SRC_DIR / "agy_nexus" / name for name in (
            "git_attribution.py", "git_bounds.py", "git_diff.py",
            "git_remote.py", "git_topology.py", "git_web_routes.py", "tools_workspace.py",
        )
    ] + [Path(__file__).resolve()]
    for py_path in wave_py:
        text = py_path.read_text(encoding="utf-8")
        lines = text.splitlines()
        assert len(lines) <= 500, f"{py_path.name} exceeded 500L ({len(lines)})"
        for node in ast.walk(ast.parse(text)):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.end_lineno:
                span = node.end_lineno - node.lineno + 1
                assert span <= 100, f"{py_path.name}:{node.name} exceeded 100L ({span})"

    for js_path in sorted((WEB_DIR / "v9").glob("v9_demo_*.js")):
        assert len(js_path.read_text(encoding="utf-8").splitlines()) <= 500, f"{js_path.name} exceeded 500L"

    assert "v9/v9_demo_git.js" in web_routes.PWA_ASSETS

    nexus_count = praxis_count = 0
    tool_re = re.compile(r"@(mcp|praxis_mcp)\.tool\b")
    for py_path in sorted((SRC_DIR / "agy_nexus").glob("*.py")):
        for m in tool_re.finditer(py_path.read_text(encoding="utf-8")):
            if m.group(1) == "mcp":
                nexus_count += 1
            else:
                praxis_count += 1
    assert nexus_count == 15 and praxis_count == 13
