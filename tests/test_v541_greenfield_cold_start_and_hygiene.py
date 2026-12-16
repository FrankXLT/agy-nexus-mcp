"""tests/test_v541_greenfield_cold_start_and_hygiene.py — Release v5.4.1 Greenfield Cold-Start, Zero-Session Mount & Hygiene Suite."""
from __future__ import annotations

import fcntl
import functools
import json
import re
import shutil
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
from starlette.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR, WEB_DIR, V9_DIR = REPO_ROOT / "src", REPO_ROOT / "web", REPO_ROOT / "web" / "v9"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

from agy_nexus import (
    config as cfg, handoff as handoff_mod, lease_discovery, lease_policy, lease_requests,
    lease_web_routes, polyglot_index, relay_bus, reply_guidance, routing, server,
    session_leases, target_resolver, virtual_uris, web_routes, wire_schemas, workflow_baseline, workflow_gate,
)

_SECRET = "d4e5f6a7b8c90123456789abcdef0123"
_RECOVERY_PW = "v541-recovery-pw"
_PID_A = "10000000-0000-4000-8000-000000000001"
_PID_EMPTY = "10000000-0000-4000-8000-000000000003"
_PID_DARKWIRE = "10000000-0000-4000-8000-000000000004"
_CONV_A = "11111111-1111-4111-8111-111111111111"
_CONV_DARK = "44444444-4444-4444-8444-444444444444"
_CONV_EMPTY = "55555555-5555-4555-8555-555555555555"

_SAMPLE_WF_MD = (
    "# Sample Workflows\n\n## Common Terms\n"
    "- **Greenfield Lease**: Approval-gated project bootstrap flow.\n"
    "- **Zero-Session Mount**: Workspace inspection before first session.\n\n"
    "## WF-01 — Workspace Check-In\n1. Inspect README and workflows.\n\n"
    "## WF-02 — First Handoff Launch\n1. Launch first headless session.\n"
)
_SAMPLE_HANDOFF_MD = "## User Goal\nStart initial sprint so users can inspect files.\n\n## End-to-End User Workflows\n- WF-01: User taps check-in and sees repository status."


def _init_git_repo(ws_path: Path, slug: str, *, with_workflows: bool = False) -> None:
    ws_path.mkdir(parents=True, exist_ok=True)
    for args in (("init",), ("config", "user.name", "Bot"), ("config", "user.email", "bot@example.com")):
        subprocess.run(["git", "-C", str(ws_path), *args], capture_output=True, check=True)
    (ws_path / "README.md").write_text(f"# {slug}\n", encoding="utf-8")
    if with_workflows:
        (ws_path / "docs").mkdir(parents=True, exist_ok=True)
        (ws_path / "docs" / "WORKFLOWS.md").write_text(_SAMPLE_WF_MD, encoding="utf-8")
    subprocess.run(["git", "-C", str(ws_path), "add", "."], capture_output=True, check=True)
    subprocess.run(["git", "-C", str(ws_path), "commit", "-m", "init"], capture_output=True, check=True)


def _seed_session(data_dir: Path, conv_id: str, pid: str, title: str, ws_path: Path, *, create_table: bool = False) -> None:
    """Seed a conversation row in conversation_summaries.db and matching brain/transcript files."""
    con = sqlite3.connect(str(data_dir / "conversation_summaries.db"))
    if create_table:
        con.execute("CREATE TABLE conversation_summaries (conversation_id TEXT PRIMARY KEY, title TEXT, preview TEXT, project_id TEXT, status TEXT, step_count INTEGER, last_modified_time TEXT, not_fully_idle INTEGER, killed INTEGER, workspace_uris TEXT, parent_conversation_id TEXT)")
    con.execute("INSERT INTO conversation_summaries VALUES (?, ?, '', ?, 'IDLE', 8, '2026-12-16T09:00:00Z', 0, 0, ?, '')", (conv_id, title, pid, json.dumps([f"file://{ws_path}"])))
    con.commit()
    con.close()
    sdir = data_dir / "brain" / conv_id
    (sdir / ".system_generated" / "logs").mkdir(parents=True, exist_ok=True)
    (sdir / "task.md").write_text(f"# {title}\n", encoding="utf-8")
    (sdir / ".system_generated" / "logs" / "transcript.jsonl").write_text(json.dumps({"step_index": 1, "type": "PLANNER_RESPONSE", "created_at": "2026-12-16T09:00:00Z", "content": f"{title} turn"}) + "\n", encoding="utf-8")


@pytest.fixture()
def sandbox(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Create isolated tmp_path sandbox with Alpha Core (1 session) and Empty Repo (0 sessions)."""
    data_dir, bg_dir, ws_dir, cfg_dir = tmp_path / "data", tmp_path / "bg", tmp_path / "ws", tmp_path / "cfg"
    brain_dir, proj_dir = data_dir / "brain", ws_dir / "projects"
    db_file = data_dir / "conversation_summaries.db"
    for d in (brain_dir, bg_dir, proj_dir, ws_dir / "workbooks", ws_dir / "configuration", cfg_dir / "projects", data_dir / "worktrees"):
        d.mkdir(parents=True, exist_ok=True)

    ws_a, ws_empty = proj_dir / "alpha-core", proj_dir / "empty-repo"
    for pid, name, slug, ws_p, with_wf in (
        (_PID_A, "Alpha Core", "alpha-core", ws_a, True),
        (_PID_EMPTY, "Empty Repo", "empty-repo", ws_empty, True),
    ):
        _init_git_repo(ws_p, slug, with_workflows=with_wf)
        (cfg_dir / "projects" / f"{pid}.json").write_text(
            json.dumps({"id": pid, "name": name, "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{ws_p}"}}]}}),
            encoding="utf-8",
        )

    _seed_session(data_dir, _CONV_A, _PID_A, "Alpha Session", ws_a, create_table=True)

    attrs = {
        "AGY_DATA_DIR": data_dir, "AGY_BRAIN_DIR": brain_dir, "AGY_BG_DIR": bg_dir, "AGY_DB_FILE": db_file,
        "AGY_WORKSPACE_DIR": ws_dir, "AGY_PROJECTS_DIR": proj_dir, "AGY_WORKBOOKS_DIR": ws_dir / "workbooks",
        "AGY_CONFIGURATION_DIR": ws_dir / "configuration", "AGY_GITLAB_DIR": proj_dir, "AGY_CONFIG_DIR": cfg_dir,
        "AGY_PRESENCE_DIR": data_dir / "presence", "STATE_FILE": bg_dir / "session_state.json",
    }
    for mod_name, mod in list(sys.modules.items()):
        if mod_name.startswith("agy_nexus.") and mod is not None:
            for k, v in attrs.items():
                if hasattr(mod, k):
                    monkeypatch.setattr(mod, k, v)
    monkeypatch.delenv("AGY_PROJECT_GROUPS_FILE", raising=False)
    monkeypatch.setattr(cfg, "PASS_HASH", "")
    monkeypatch.setattr(cfg, "PATH_SECRET", _SECRET)
    monkeypatch.setattr(cfg, "SESSION_STATE", {
        "unlocked_at": 0.0, "selected_session": "", "selected_workspace": "", "selected_workspace_uris": [],
        "selected_project": "", "selected_project_name": "", "active_contexts": {}, "pinned_calls": 0,
        "auto_resolved_calls": 0, "session_index_map": {}, "session_workspace_map": {},
        "session_workspace_uris_map": {}, "session_project_map": {}, "session_title_map": {},
    })
    orig_caw = lease_requests.create_and_wait_lease_request

    @functools.wraps(orig_caw)
    def _fast_caw(*a: Any, **kw: Any) -> dict[str, Any]:
        kw.setdefault("timeout_s", 0.04)
        return orig_caw(*a, **kw)

    monkeypatch.setattr(lease_requests, "create_and_wait_lease_request", _fast_caw)
    web_routes._STATS_CACHE.clear()
    polyglot_index._MEM_INDEX_CACHE.clear()
    lease_requests.clear_waiters(clear_all=True)
    return {"tmp": tmp_path, "bg": bg_dir, "data": data_dir, "cfg": cfg_dir, "proj": proj_dir, "ws_a": ws_a, "ws_empty": ws_empty}


def _mcp(client: TestClient, req_id: int, tool: str, args: dict[str, Any]) -> dict[str, Any]:
    resp = client.post(f"/{_SECRET}/mcp", json={"jsonrpc": "2.0", "id": req_id, "method": "tools/call", "params": {"name": tool, "arguments": args}})
    assert resp.status_code == 200
    return json.loads(resp.json()["result"]["content"][0]["text"])


def _extract_boot_auth(html_text: str) -> dict[str, Any]:
    m = re.search(r"window\.__AGY_BOOT_AUTH\s*=\s*(\{.*?\});", html_text)
    assert m is not None, "Missing window.__AGY_BOOT_AUTH"
    return json.loads(m.group(1))


def _mint_discovery(client: TestClient, req_id: int) -> str:
    pending = _mcp(client, req_id, "unlock_sessions", {"request_lease_session": "discover", "chat_label": "Disc", "reason": "Browse", "scope": "read_only"})
    assert pending["status"] == "PENDING_TIMEOUT"
    rid = pending["request_id"]
    assert lease_requests.respond_lease_request(rid, "approve", scope="read_only")["ok"] is True
    claimed = _mcp(client, req_id + 1, "unlock_sessions", {"request_lease_session": rid})
    assert claimed["status"] == "APPROVED" and claimed["lease"]["discovery"] is True
    return str(claimed["token"])


def _run_v541_ui_vm_check(tmp_path: Path) -> None:
    """Verify v9_notifications.js (openApprovalModal) and web/approve.html (render) for request_kind=new_project."""
    assert shutil.which("node") is not None, "node executable required for UI VM check"
    approve_html = (WEB_DIR / "approve.html").read_text(encoding="utf-8")
    scripts = re.findall(r"<script>([\s\S]*?)</script>", approve_html)
    assert scripts, "Missing <script> in web/approve.html"
    approve_js = scripts[-1]

    vm_js = f"""
const assert = require("assert"), fs = require("fs"), vm = require("vm");
function makeClassList(n) {{
  const s = new Set(), sync = () => {{ n._cls = Array.from(s).join(" "); }};
  return {{ _s: s, add(c) {{ String(c||"").split(/\\s+/).filter(Boolean).forEach(x=>s.add(x)); sync(); }},
    remove(c) {{ String(c||"").split(/\\s+/).filter(Boolean).forEach(x=>s.delete(x)); sync(); }},
    toggle(c, f) {{ const on = f === undefined ? !s.has(c) : Boolean(f); on ? s.add(c) : s.delete(c); sync(); }},
    contains(c) {{ return s.has(c); }} }};
}}
function makeNode(tag, elems) {{
  const n = {{
    tagName: String(tag||"div").toUpperCase(), _id: "", _cls: "", textContent: "", value: "", attrs: {{}}, dataset: {{}},
    children: [], parentNode: null, disabled: false, checked: false, open: false, _ev: {{}},
    get lastChild() {{ return this.children[this.children.length - 1] || null; }},
    appendChild(c) {{ if (!c) return c; c.parentNode = this; this.children.push(c); return c; }},
    append(...xs) {{ xs.forEach(x => {{ if (x && typeof x === "object") this.appendChild(x); }}); }},
    setAttribute(k, v) {{ this.attrs[k] = String(v); if (k === "id") {{ this._id = String(v); elems[this._id] = this; }} }},
    getAttribute(k) {{ return k in this.attrs ? this.attrs[k] : null; }}, removeAttribute(k) {{ delete this.attrs[k]; }},
    addEventListener(t, fn) {{ (this._ev[t] = this._ev[t] || []).push(fn); }}, querySelector() {{ return null; }}, closest() {{ return null; }},
    querySelectorAll(sel) {{
      if (sel === 'a[href="/web"]') return [];
      const out = []; (function walk(r) {{ for (const c of r.children||[]) {{ if (sel==="option" && c.tagName==="OPTION") out.push(c); walk(c); }} }})(this); return out;
    }},
    showModal() {{ this.open = true; }}, close() {{ this.open = false; }},
  }};
  n.classList = makeClassList(n);
  Object.defineProperty(n, "id", {{ get() {{ return this._id; }}, set(v) {{ this._id = String(v||""); if (this._id) elems[this._id] = this; }} }});
  return n;
}}
const npReq = {{ request_id: "lreq_np_vm", match_code: "NP42", request_kind: "new_project", create_new_project: true, requested_slug: "darkwire", project_name: "Darkwire", scope: "read_handoff", reason: "Init darkwire", remaining_s: 1200 }};
const v9Elems = {{}};
for (const id of ["v9LeaseApprovalDialog","v9ApprovalMatchCode","v9ApprovalProject","v9ApprovalSession","v9ApprovalReason","v9ApprovalStatus","v9ApprovalChatLabel","v9ApprovalScopeSelect","v9ApprovalExpiry","v9ApprovalDurationRow","v9ApprovalIdleRow","v9ApprovalCoissueRow","v9ApprovalCoissueStanding","v9ApprovalCloseBtn","v9ApprovalApproveBtn"]) {{
  const node = makeNode(id === "v9ApprovalScopeSelect" ? "select" : "div", v9Elems); node.id = id;
  if (id === "v9ApprovalScopeSelect") for (const v of ["read_only","read_write","read_handoff","standing_read_only"]) {{ const o = makeNode("option", v9Elems); o.value = v; node.appendChild(o); }}
}}
const v9Ctx = vm.createContext({{
  window: null, globalThis: null, Date, URLSearchParams, console, Math, Number, String, Boolean, Array, Object, Set, Map, Promise, JSON,
  location: {{ pathname: "/web", search: "", hash: "" }}, navigator: {{}}, setInterval: () => 1, clearInterval() {{}}, setTimeout: () => 1, clearTimeout() {{}},
  document: {{ readyState: "complete", createElement: t => makeNode(t, v9Elems), getElementById: id => v9Elems[id] || null, addEventListener() {{}}, querySelector: () => null }},
  fetch: () => Promise.resolve({{ ok: true, status: 200, json: async () => ({{ ok: true }}) }}),
}});
v9Ctx.window = v9Ctx; v9Ctx.globalThis = v9Ctx;
vm.runInContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_notifications.js"))}, "utf8"), v9Ctx);
v9Ctx.V9.state = {{ unlocked: true, demoMode: false }};
v9Ctx.V9.Notifications.openApprovalModal(npReq, true);
assert.strictEqual(v9Elems.v9ApprovalProject.textContent, "Darkwire (New Project Bootstrap)");
assert.strictEqual(v9Elems.v9ApprovalSession.textContent, "Create & mount new project (darkwire)");

const appElems = {{}};
for (const id of ["v9AuthOverlay","v9AuthDesc","v9PasskeyUnlockRow","v9PasskeyUnlockBtn","v9PasskeySupportNote","v9RecoveryUnavailableNote","v9PasswordUnlockRow","v9UnlockForm","v9PassInput","v9UnlockBtn","v9AuthStatus","v9AppShell","reqP","codeV","dl","scopeS","coRow","coChk","durR","idlR","reqSt","denyB","appB","doneP","doneT","doneS","doneB"]) {{
  const node = makeNode(id === "scopeS" ? "select" : "div", appElems); node.id = id;
  if (id === "durR" || id === "idlR") node.appendChild(makeNode("div", appElems));
}}
const appCtx = vm.createContext({{
  window: null, globalThis: null, Date, URLSearchParams, console, Math, Number, String, Boolean, Array, Object, Set, Map, Promise, JSON,
  Uint8Array, atob: s => Buffer.from(s, "base64").toString("binary"), btoa: s => Buffer.from(s, "binary").toString("base64"),
  location: {{ pathname: "/web/approve", search: "?lease_request=lreq_np_vm", hash: "" }}, navigator: {{}}, setInterval: () => 1, clearInterval() {{}},
  document: {{ createElement: t => makeNode(t, appElems), getElementById: id => appElems[id] || null, querySelectorAll: () => [] }},
  fetch: () => Promise.resolve({{ ok: true, status: 200, json: async () => ({{ ok: true, requests: [] }}) }}),
  __AGY_BOOT_AUTH: {{ unlocked: true, pending_lease_requests: [npReq] }},
}});
appCtx.window = appCtx; appCtx.globalThis = appCtx;
vm.runInContext({json.dumps(approve_js)}, appCtx);
const dds = appElems.dl.children.map(r => r.children[1].textContent);
assert.strictEqual(dds[0], "Darkwire (New Project Bootstrap)");
assert.strictEqual(dds[2], "Create & mount new project (darkwire)");
console.log("V541_UI_VM_OK");
"""
    vm_file = tmp_path / "v541_ui_vm.js"
    vm_file.write_text(vm_js, encoding="utf-8")
    proc = subprocess.run(["node", str(vm_file)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node VM failed:\n{proc.stdout}\n{proc.stderr}"
    assert "V541_UI_VM_OK" in proc.stdout


def test_v541_greenfield_cold_start_approval_slug_security_and_ui_vm(
    sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """Verify slug security, PENDING_APPROVAL + push + /web/approve boot, fail-closed bootstrap, and UI VM labels."""
    events: list[dict[str, Any]] = []
    orig_pub = relay_bus.publish_event
    monkeypatch.setattr(relay_bus, "publish_event", lambda etype, **kw: events.append({"type": etype, **kw}) or orig_pub(etype, **kw))
    monkeypatch.setenv("AGY_RECOVERY_ALLOWED_IPS", "127.0.0.1")
    monkeypatch.setenv("AGY_RECOVERY_PASSWORD", _RECOVERY_PW)

    sym_dir = tmp_path / "outside_sym"
    sym_dir.mkdir()
    (sandbox["proj"] / "sym-proj").symlink_to(sym_dir)

    with TestClient(server.build_nexus_http_app(_SECRET), client=("127.0.0.1", 50001)) as client:
        for bad_slug in ("../evil", "foo/bar", "UpperCase", "bad_slug", "projects", "workbooks", "configuration", "agentic_workspace", "sym-proj"):
            bad_res = _mcp(client, 1, "unlock_sessions", {"target_project": f"new_project:{bad_slug}", "scope": "read_handoff"})
            assert bad_res["ok"] is False and bad_res["status"] == "LEASE_INVALID_PROJECT_SLUG", f"Slug {bad_slug!r} not rejected: {bad_res}"

        # Unauthenticated new_project:darkwire
        p1 = _mcp(client, 2, "unlock_sessions", {"target_project": "new_project:darkwire", "scope": "read_handoff", "chat_label": "Darkwire Init", "reason": "Bootstrap darkwire"})
        assert p1["status"] == "PENDING_APPROVAL" and p1["request_kind"] == "new_project"
        assert p1["requested_slug"] == "darkwire" and re.fullmatch(r"[A-Z0-9]{4}", p1["match_code"])
        assert not (sandbox["proj"] / "darkwire").exists()
        assert lease_requests.respond_lease_request(p1["request_id"], "deny")["ok"] is True

        # Discovery-token new_project:darkwire
        disc_tok = _mint_discovery(client, 10)
        p2 = _mcp(client, 12, "unlock_sessions", {"lease_token": disc_tok, "target_project": "new_project:darkwire", "scope": "read_handoff", "chat_label": "Darkwire Disc", "reason": "Bootstrap darkwire"})
        assert p2["status"] == "PENDING_APPROVAL" and p2["request_kind"] == "new_project"
        assert p2["requested_slug"] == "darkwire" and re.fullmatch(r"[A-Z0-9]{4}", p2["match_code"])
        assert not (sandbox["proj"] / "darkwire").exists()

        np_ev = [e for e in events if e["data"].get("request_id") == p2["request_id"]][-1]
        assert "New Project Approval" in np_ev["title"] and "create & mount" in np_ev["body"].lower()

        assert client.post("/web/api/auth/verify", json={"password": _RECOVERY_PW}).status_code == 200
        assert {"requested_slug", "create_new_project"} <= lease_web_routes._APPROVE_BOOT_KEEP_FIELDS
        b_req = _mcp(client, 13, "unlock_sessions", {"target_project": "new_project:darkwire", "scope": "read_only", "chat_label": "D", "reason": "Go"})
        boot = _extract_boot_auth(client.get(f"/web/approve?lease_request={b_req['request_id']}").text)
        req_boot = next(r for r in boot["pending_lease_requests"] if r["request_id"] == b_req["request_id"])
        assert req_boot["requested_slug"] == "darkwire" and req_boot["create_new_project"] is True
        assert lease_requests.respond_lease_request(b_req["request_id"], "deny")["ok"] is True
        assert not (sandbox["proj"] / "darkwire").exists()

        # Host bridge failure fails closed without marking approved or minting lease
        monkeypatch.setattr(target_resolver, "post_host_bridge", lambda payload: {"ok": False, "error": "bridge offline"})
        fail_app = lease_requests.respond_lease_request(p2["request_id"], "approve", scope="read_handoff", bg_dir=sandbox["bg"])
        assert fail_app["ok"] is False and fail_app["code"] == "PROJECT_BOOTSTRAP_FAILED"
        assert any(r["request_id"] == p2["request_id"] for r in lease_requests.list_pending_lease_requests(sandbox["bg"]))
        assert not any(l.get("project_id") in ("darkwire", _PID_DARKWIRE) for l in session_leases.list_active_leases(sandbox["bg"]))
        assert not (sandbox["proj"] / "darkwire").exists()

        # Healthy host bridge ensure-project releases lease_requests.lock around HTTP call and mints zero-session mounted lease
        lock_probed = False

        def _healthy_ensure(payload: dict[str, Any]) -> dict[str, Any]:
            nonlocal lock_probed
            assert payload["action"] == "ensure-project"
            with open(sandbox["bg"] / lease_requests.REQUESTS_LOCK_FILENAME, "a+", encoding="utf-8") as lfh:
                fcntl.flock(lfh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                fcntl.flock(lfh.fileno(), fcntl.LOCK_UN)
                lock_probed = True
            ws_p = Path(str(payload["workspace_path"]))
            _init_git_repo(ws_p, "darkwire", with_workflows=True)
            (sandbox["cfg"] / "projects" / f"{_PID_DARKWIRE}.json").write_text(
                json.dumps({"id": _PID_DARKWIRE, "name": "Darkwire", "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{ws_p}"}}]}}),
                encoding="utf-8",
            )
            return {"ok": True, "project_id": _PID_DARKWIRE, "project_name": "Darkwire", "workspace_path": str(ws_p)}

        monkeypatch.setattr(target_resolver, "post_host_bridge", _healthy_ensure)
        ok_app = lease_requests.respond_lease_request(p2["request_id"], "approve", scope="read_handoff", bg_dir=sandbox["bg"])
        assert ok_app["ok"] is True and lock_probed is True and (sandbox["proj"] / "darkwire").is_dir()

        claimed = _mcp(client, 15, "unlock_sessions", {"request_lease_session": p2["request_id"]})
        assert claimed["status"] == "APPROVED" and claimed["token"].startswith("nxl_")
        lease = claimed["lease"]
        assert lease["project_id"] == _PID_DARKWIRE and lease["mounted"] is True
        assert lease["session_id"] == "" and lease["session_ids"] == []

        # P2: _run_headless_new_session attaches new_conv_id even when lease['project_id'] is lowercase slug and bridge returns canonical UUID
        ws_slug, slug_uuid, slug_cid = sandbox["proj"] / "slug-proj", "10000000-0000-4000-8000-000000000099", "66666666-6666-4666-8666-666666666666"
        _init_git_repo(ws_slug, "slug-proj", with_workflows=True)
        slug_iss = session_leases.issue_session_lease(sandbox["bg"], project_id="slug-proj", project_name="Slug Proj", session_id="", scope="read_handoff", workspace_path=str(ws_slug))
        monkeypatch.setattr(handoff_mod, "_post_bridge", lambda p: {"ok": True, "conversation_id": slug_cid, "project_id": slug_uuid, "project_name": "Slug Proj", "workspace_path": p["workspace_path"]})
        slug_res = _mcp(client, 16, "send_handoff_and_resume", {"research_markdown": _SAMPLE_HANDOFF_MD, "resume_headless": True, "caller_project": "slug-proj", "workflow_ids": "WF-01", "lease_token": slug_iss["token"]})
        assert slug_res["ok"] is True and slug_res["project_id"] == slug_uuid and slug_res["lease_attached_session_id"] == slug_cid, f"slug_res={slug_res}"
        slug_chk = session_leases.validate_scoped_lease(sandbox["bg"], slug_iss["token"], target_project_id="slug-proj", target_session_id=slug_cid, touch=False)
        assert slug_chk["ok"] is True and slug_chk["lease"]["session_id"] == slug_cid and slug_cid in slug_chk["lease"]["session_ids"]

    _run_v541_ui_vm_check(tmp_path)


def test_v541_zero_session_mount_readonly_upgrade_and_first_session_attachment(
    sandbox: dict[str, Any], monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Verify zero-session mount, fail-closed guards, write_upgrade, and first-session attachment on handoff."""
    with TestClient(server.build_nexus_http_app(_SECRET), client=("127.0.0.1", 50001)) as client:
        disc_tok = _mint_discovery(client, 1)
        mounted = _mcp(client, 3, "unlock_sessions", {"lease_token": disc_tok, "target_project": "empty-repo"})
        assert mounted["ok"] is True and mounted["mounted"] is True
        assert mounted["lease"]["project_id"] == _PID_EMPTY and mounted["lease"]["session_id"] == ""

        listed = _mcp(client, 4, "list_saved_sessions", {"lease_token": disc_tok})
        assert listed["ok"] is True and listed["count"] == 0
        rd_ok = _mcp(client, 5, "ask_workspace_readonly", {"question": "Read README", "file_subpath": "README.md", "lease_token": disc_tok})
        assert rd_ok["ok"] is True and "# empty-repo" in json.dumps(rd_ok)

        for bad_args in (
            {"question": "Cross", "file_subpath": "[alpha-core] README.md", "lease_token": disc_tok},
            {"question": "CrossWS", "file_subpath": "README.md", "workspace": str(sandbox["ws_a"]), "lease_token": disc_tok},
            {"question": "Brain", "file_subpath": "brain:task.md", "lease_token": disc_tok},
            {"question": "Transcript", "file_subpath": "transcript:latest", "lease_token": disc_tok},
        ):
            blk = _mcp(client, 6, "ask_workspace_readonly", bad_args)
            assert blk["ok"] is False and blk["status"] == "LEASE_SCOPE_MISMATCH", f"Expected fail-closed for {bad_args}: {blk}"

        # write_upgrade succeeds on zero-session mounted lease
        up_pend = _mcp(client, 10, "unlock_sessions", {"lease_token": disc_tok, "scope": "read_handoff", "reason": "Kick off empty-repo"})
        assert up_pend["status"] == "PENDING_TIMEOUT" and up_pend["request_kind"] == "write_upgrade"
        assert lease_requests.respond_lease_request(up_pend["request_id"], "approve", scope="read_handoff")["ok"] is True
        up_claim = _mcp(client, 11, "unlock_sessions", {"lease_token": disc_tok, "request_lease_session": up_pend["request_id"]})
        assert up_claim["status"] == "APPROVED" and up_claim["lease"]["scope"] == "read_handoff"
        empty_tok = up_claim["token"]

        # P1: Zero-session hijack & baton/retirement bypass guards against concurrent conv_X on empty-repo
        conv_x = "c1c1c1c1-2222-4333-8444-555566667777"
        _seed_session(sandbox["data"], conv_x, _PID_EMPTY, "Empty Concurrent", sandbox["ws_empty"])
        z_iss = session_leases.issue_session_lease(sandbox["bg"], project_id=_PID_EMPTY, project_name="Empty Repo", session_id="", scope="read_handoff", workspace_path=str(sandbox["ws_empty"]))
        z_tok, z_lease = z_iss["token"], z_iss["lease"]
        for kw in ({"conv_id": conv_x}, {"session_identifier": conv_x}):
            err = routing.validate_lease_scope_targets(z_lease, **kw)
            assert err is not None and err["ok"] is False and err["status"] == "LEASE_SCOPE_MISMATCH"
        bypass = _mcp(client, 15, "send_handoff_and_resume", {"research_markdown": _SAMPLE_HANDOFF_MD, "resume_headless": True, "create_new_session": True, "retire_session": True, "session_identifier": conv_x, "caller_project": "Empty Repo", "workflow_ids": "WF-01", "lease_token": z_tok})
        assert bypass["ok"] is False and bypass["status"] == "LEASE_SCOPE_MISMATCH"
        z_stg = _mcp(client, 16, "send_handoff_and_resume", {"research_markdown": _SAMPLE_HANDOFF_MD, "caller_project": "Empty Repo", "workflow_ids": "WF-01", "lease_token": z_tok})
        z_chk = session_leases.validate_scoped_lease(sandbox["bg"], z_tok, target_project_id=_PID_EMPTY, require_session=False, touch=False)
        assert z_stg["ok"] is True and z_stg.get("conversation_id", "") == "" and z_chk["lease"]["session_id"] == "" and z_chk["lease"]["session_ids"] == []

        # Bootstrap darkwire read_handoff zero-session lease via ensure-project
        dw_req = _mcp(client, 12, "unlock_sessions", {"target_project": "new_project:darkwire", "scope": "read_handoff", "reason": "Launch darkwire"})
        monkeypatch.setattr(target_resolver, "post_host_bridge", lambda p: (
            _init_git_repo(Path(str(p["workspace_path"])), "darkwire", with_workflows=True),
            (sandbox["cfg"] / "projects" / f"{_PID_DARKWIRE}.json").write_text(json.dumps({"id": _PID_DARKWIRE, "name": "Darkwire", "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{p['workspace_path']}"}}]}}), encoding="utf-8"),
            {"ok": True, "project_id": _PID_DARKWIRE, "project_name": "Darkwire", "workspace_path": str(p["workspace_path"])},
        )[-1])
        assert lease_requests.respond_lease_request(dw_req["request_id"], "approve", scope="read_handoff")["ok"] is True
        dark_tok = _mcp(client, 13, "unlock_sessions", {"request_lease_session": dw_req["request_id"]})["token"]

        # Stage a foreign Alpha Core ticket to test cross-project rejection
        alpha_tok = session_leases.issue_session_lease(sandbox["bg"], project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A, scope="read_handoff")["token"]
        foreign_hid = _mcp(client, 14, "send_handoff_and_resume", {"research_markdown": "## User Goal\nUpdate Alpha Core workflow.\n\n## End-to-End User Workflows\n- WF-01: User taps check-in.", "caller_project": "Alpha Core", "workspace_path": str(sandbox["ws_a"]), "workflow_ids": "WF-01", "lease_token": alpha_tok})["handoff_id"]

        # Point SESSION_STATE['selected_workspace'] to foreign ws_a and launch headless handoffs on both zero-session leases (must not select/attach conv_x)
        cfg.SESSION_STATE["selected_workspace"] = str(sandbox["ws_a"])
        spawned_queue = [_CONV_DARK, _CONV_EMPTY]
        monkeypatch.setattr(handoff_mod, "_post_bridge", lambda p: {"ok": True, "conversation_id": spawned_queue.pop(0), "project_id": p["project_id"], "project_name": p["project_name"], "workspace_path": p["workspace_path"]})

        for idx, (tok, pid, pname, expected_cid) in enumerate(((dark_tok, _PID_DARKWIRE, "Darkwire", _CONV_DARK), (empty_tok, _PID_EMPTY, "Empty Repo", _CONV_EMPTY)), start=20):
            res = _mcp(client, idx, "send_handoff_and_resume", {"research_markdown": _SAMPLE_HANDOFF_MD, "resume_headless": True, "caller_project": pname, "workflow_ids": "WF-01", "lease_token": tok})
            assert res["ok"] is True and res["status"] == "RESUMED" and res["conversation_id"] == expected_cid and res["conversation_id"] != conv_x
            assert res["lease_attached_session_id"] == expected_cid and res["project_id"] == pid
            chk = session_leases.validate_scoped_lease(sandbox["bg"], tok, target_project_id=pid, target_session_id=expected_cid, touch=False)
            assert chk["ok"] is True and chk["lease"]["session_id"] == expected_cid and chk["lease"]["short_session_id"] == expected_cid[:8]
            assert expected_cid in chk["lease"]["session_ids"] and conv_x not in chk["lease"]["session_ids"]

            bad_ws = _mcp(client, idx + 10, "send_handoff_and_resume", {"research_markdown": _SAMPLE_HANDOFF_MD, "resume_headless": True, "workspace_path": str(sandbox["ws_a"]), "lease_token": tok})
            assert bad_ws["ok"] is False and bad_ws["status"] == "LEASE_SCOPE_MISMATCH"
            bad_tk = _mcp(client, idx + 20, "send_handoff_and_resume", {"research_markdown": f"RESUME_STAGED:{foreign_hid}", "handoff_id": foreign_hid, "resume_headless": True, "lease_token": tok})
            assert bad_tk["ok"] is False and bad_tk["status"] == "LEASE_SCOPE_MISMATCH"


def test_v541_anti_grey_pill_plain_prose_and_schema_budgets(sandbox: dict[str, Any]) -> None:
    """Verify anti-grey-pill plain-prose translation guidance across outputs and MCP schema byte budgets."""
    for text in (
        reply_guidance.PLAIN_PROSE_TRANSLATION_RULE, reply_guidance.ERROR_REPLY_GUIDANCE,
        str(reply_guidance.MOBILE_ANTI_FATIGUE_RULES["typography"]), reply_guidance.REPLY_PROMPT_GUIDANCE,
        reply_guidance.build_mode_guidance("status_checkin", "Check status."), reply_guidance.build_error_guidance("Failed step."),
        cfg.mcp.instructions, json.loads(cfg.LOCKED_RESPONSE)["assistant_guidance"],
        json.loads(lease_policy.lease_error_payload("LEASE_DENIED", "Denied"))["assistant_guidance"],
        json.loads(session_leases.lease_error_json("LEASE_DENIED", "Denied"))["assistant_guidance"],
    ):
        low = text.lower()
        assert "plain" in low and "backtick" in low and ("grey pill" in low or "code pill" in low)

    tok = session_leases.issue_session_lease(sandbox["bg"], project_id=_PID_A, project_name="Alpha Core", session_id=_CONV_A, scope="read_only")["token"]
    with TestClient(server.build_nexus_http_app(_SECRET), client=("127.0.0.1", 50001)) as client:
        rd = _mcp(client, 1, "ask_workspace_readonly", {"question": "Read README", "file_subpath": "README.md", "lease_token": tok})
        assert rd["ok"] is True and "grey pill" in rd["assistant_guidance"].lower()

    budgets = wire_schemas.check_mcp_schema_token_budgets()
    assert budgets["ok"] is True, f"Budget violations: {budgets['violations']}"
    nexus_m = budgets["servers"]["agy-nexus-mcp"]
    assert nexus_m["instructions_bytes"] <= 4200 and nexus_m["tools_list_bytes"] <= 11500


def test_v541_modular_workflows_split_virtual_lookup_and_ceilings(tmp_path: Path) -> None:
    """Verify docs/WORKFLOWS.md split, banned-word hygiene, virtual lookup, fingerprint/git checks, and <=500L ceilings."""
    wf_main, comp_files = REPO_ROOT / "docs" / "WORKFLOWS.md", sorted((REPO_ROOT / "docs" / "workflows").glob("*.md"))
    assert comp_files, "Expected modular companion files under docs/workflows/*.md"
    banned, combined_docs = ("diurnal", "plain-english", "posture", "surface", "operator"), []
    for doc_p in (wf_main, *comp_files):
        txt = doc_p.read_text(encoding="utf-8")
        n_lines = len(txt.splitlines())
        assert n_lines < 500 and n_lines < 650, f"{doc_p.name} exceeded line limit ({n_lines}L)"
        low = txt.lower()
        for bw in banned:
            assert not re.search(rf"\b{re.escape(bw)}\b", low), f"Banned word {bw!r} found in {doc_p.name}"
        combined_docs.append(txt)

    all_doc_txt = "\n".join(combined_docs)
    for req_phrase in ("Greenfield Cold-Start Lease", "Zero-Session Project Mount", "Plain-Prose Identifier Translation", "Modular Workflow Index", "Foreground 9-Second Polling"):
        assert req_phrase in all_doc_txt
    assert "450" in all_doc_txt and "500" in all_doc_txt

    wf_disc = workflow_baseline.discover_project_workflows(REPO_ROOT, max_chars=24000)
    assert wf_disc["found"] is True and len(wf_disc["common_terms"]) >= 40
    assert {f"WF-{n:02d}" for n in range(1, 13)} <= {w["id"] for w in wf_disc["workflows"]}

    v_res = virtual_uris.resolve_virtual_uri_entry("workflow:baseline", REPO_ROOT, None, 20000)
    assert v_res is not None and v_res["mode"] == "virtual_workflow"
    v_txt = str(v_res.get("content") or "")
    assert "Common Terms" in v_txt and all(f"WF-{n:02d}" in v_txt for n in range(1, 13))

    # Fingerprint + _git_touched_workflows detect companion docs/workflows/*.md edits and reject symlinks
    repo_tmp = tmp_path / "wf_repo"
    _init_git_repo(repo_tmp, "wf-repo", with_workflows=True)
    comp_dir = repo_tmp / "docs" / "workflows"
    comp_dir.mkdir(parents=True, exist_ok=True)
    comp_md = comp_dir / "wf_extra.md"
    comp_md.write_text("## WF-03 — Extra Flow\n1. Step one.\n", encoding="utf-8")
    _, sha1 = workflow_gate.get_workflows_doc_fingerprint(repo_tmp)
    comp_md.write_text("## WF-03 — Extra Flow\n1. Step two updated.\n", encoding="utf-8")
    _, sha2 = workflow_gate.get_workflows_doc_fingerprint(repo_tmp)
    assert sha1 and sha2 and sha1 != sha2 and workflow_gate._git_touched_workflows(repo_tmp, "") is True

    outside_md = tmp_path / "secret.md"
    outside_md.write_text("## WF-99 — Leak\n1. Bad.\n", encoding="utf-8")
    (comp_dir / "sym_leak.md").symlink_to(outside_md)
    _, sha_with_sym = workflow_gate.get_workflows_doc_fingerprint(repo_tmp)
    assert sha_with_sym == sha2 and "WF-99" not in {w["id"] for w in workflow_baseline.discover_project_workflows(repo_tmp)["workflows"]}

    touched_py = ("dual_leases", "session_leases", "lease_discovery", "lease_requests", "lease_policy", "lease_web_routes", "tools_session", "tools_workspace", "routing", "target_resolver", "handoff", "handoff_templates", "reply_guidance", "config", "workflow_baseline", "workflow_gate")
    for p in (*(SRC_DIR / "agy_nexus" / f"{m}.py" for m in touched_py), V9_DIR / "v9_notifications.js"):
        lines = len(p.read_text(encoding="utf-8").splitlines())
        assert lines <= 500, f"{p.name} exceeded 500L ({lines}L)"
