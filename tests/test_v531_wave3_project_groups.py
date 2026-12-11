"""tests/test_v531_wave3_project_groups.py — Release v5.3.1 Wave 3 Project Groups & Relays Tests."""
from __future__ import annotations

import base64
import json
from pathlib import Path
import shutil
import stat
import subprocess
import sys
from typing import Any

import pytest
from starlette.testclient import TestClient

REPO_ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = REPO_ROOT / "src"
SCRIPTS_DIR = REPO_ROOT / "scripts"
for _p in (str(SRC_DIR), str(SCRIPTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

from agy_nexus import config as cfg, project_groups, relay_schema, relay_store, server, tools_relay
import showcase_digest_scrub as scrub

_SECRET = "d1e2f3a4b5c60718293a4b5c6d7e8f90"
_PID_A = "10000000-0000-4000-8000-000000000011"
_PID_B = "10000000-0000-4000-8000-000000000012"
_PID_C = "10000000-0000-4000-8000-000000000013"
_PROJECTS = {
    _PID_A: ("Alpha Core", "alpha-core"),
    _PID_B: ("Beta Platform", "beta-platform"),
    _PID_C: ("Gamma Portal", "gamma-portal"),
}


def _add_project(env: dict[str, Any], pid: str) -> Path:
    name, slug = _PROJECTS[pid]
    ws = env["proj"] / slug
    ws.mkdir(parents=True, exist_ok=True)
    (env["cfg"] / "projects" / f"{pid}.json").write_text(
        json.dumps({"id": pid, "name": name, "projectResources": {"resources": [{"gitFolder": {"folderUri": f"file://{ws}"}}]}}),
        encoding="utf-8",
    )
    return ws


@pytest.fixture()
def clean_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Create empty isolated AGY_DATA_DIR + cfg_dir with 2 local projects and zero relay_room.json."""
    data_dir, bg_dir, ws_dir, cfg_dir = tmp_path / "data", tmp_path / "bg", tmp_path / "ws", tmp_path / "cfg"
    proj_dir = ws_dir / "projects"
    for d in (data_dir, bg_dir, proj_dir, cfg_dir / "projects"):
        d.mkdir(parents=True, exist_ok=True)
    attrs = {
        "AGY_DATA_DIR": data_dir, "AGY_BG_DIR": bg_dir, "AGY_CONFIG_DIR": cfg_dir,
        "AGY_WORKSPACE_DIR": ws_dir, "AGY_PROJECTS_DIR": proj_dir, "STATE_FILE": bg_dir / "session_state.json",
    }
    for mod_name, mod in list(sys.modules.items()):
        if mod_name.startswith("agy_nexus.") and mod is not None:
            for k, v in attrs.items():
                if hasattr(mod, k):
                    monkeypatch.setattr(mod, k, v)
    monkeypatch.delenv("AGY_PROJECT_GROUPS_FILE", raising=False)
    monkeypatch.setattr(cfg, "PATH_SECRET", _SECRET)
    monkeypatch.setattr(cfg, "PASS_HASH", "")
    monkeypatch.setitem(cfg.SESSION_STATE, "unlocked_at", 1e12)
    env = {"tmp": tmp_path, "data": data_dir, "bg": bg_dir, "cfg": cfg_dir, "proj": proj_dir}
    _add_project(env, _PID_A)
    _add_project(env, _PID_B)
    return env


def test_clean_external_install_empty_and_0600(clean_env: dict[str, Any]) -> None:
    """Empty AGY_DATA_DIR + 2 projects returns empty groups, rejects @oaw, and persists 0600 on startup."""
    cfg_dir, data_dir = clean_env["cfg"], clean_env["data"]
    assert not (data_dir / "relay_room.json").exists()
    assert project_groups.load_project_groups(config_dir=cfg_dir) == {"version": 1, "groups": {}, "project_overrides": {}}
    assert project_groups.list_group_definitions(config_dir=cfg_dir) == []
    assert project_groups.resolve_group_projects("oaw", config_dir=cfg_dir) == []

    err = relay_store.post_relay_message(
        "alpha-core", kind="FYI", area="boot", summary="Unknown group check",
        what_and_why="Fresh install has no built-in oaw group.", to="@oaw", config_dir=cfg_dir,
    )
    assert err["ok"] is False and err["status"] == "RELAY_RECIPIENT_UNKNOWN"
    assert relay_store.get_relay_web_bundle(unlocked=True, config_dir=cfg_dir)["groups"] == []

    doc = project_groups.init_project_groups_on_startup(config_dir=cfg_dir)
    assert doc == {"version": 1, "groups": {}, "project_overrides": {}}
    store_file = data_dir / "project_groups.json"
    assert store_file.is_file()
    assert stat.S_IMODE(store_file.stat().st_mode) == 0o600


def test_symlink_refusal_flock_and_reserved_tags(clean_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Symlinked store/lock files raise ValueError, corrupt stores back up at 0600, and env override is ignored when patched."""
    cfg_dir, data_dir = clean_env["cfg"], clean_env["data"]
    decoy = clean_env["tmp"] / "decoy.json"
    decoy.write_text("{}", encoding="utf-8")
    store_path, lock_path = data_dir / "project_groups.json", data_dir / ".project_groups.lock"

    store_path.symlink_to(decoy)
    with pytest.raises(ValueError, match="symlink"):
        project_groups.load_project_groups(config_dir=cfg_dir)
    with pytest.raises(ValueError, match="symlink"):
        project_groups.save_project_groups({"groups": {}, "project_overrides": {}}, config_dir=cfg_dir)
    with pytest.raises(ValueError, match="symlink"):
        project_groups.set_project_group("core", [_PID_A], config_dir=cfg_dir)
    store_path.unlink()

    lock_path.symlink_to(decoy)
    with pytest.raises(ValueError, match="symlink"):
        project_groups.save_project_groups({"groups": {}, "project_overrides": {}}, config_dir=cfg_dir)
    with pytest.raises(ValueError, match="symlink"):
        project_groups.set_project_group("core", [_PID_A], config_dir=cfg_dir)
    lock_path.unlink()

    for reserved in sorted(project_groups.RESERVED_GROUP_TAGS):
        with pytest.raises(ValueError, match="reserved"):
            project_groups.save_project_groups(
                {"groups": {reserved: {"label": reserved, "project_ids": [_PID_A]}}, "project_overrides": {}},
                config_dir=cfg_dir,
            )
        with pytest.raises(ValueError, match="reserved"):
            project_groups.set_project_group(f"@{reserved}", [_PID_A], config_dir=cfg_dir)

    monkeypatch.setenv("AGY_PROJECT_GROUPS_FILE", str(clean_env["tmp"] / "ignored_groups.json"))
    assert project_groups._store_paths()[0] == store_path
    saved = project_groups.set_project_group("core", [_PID_A, _PID_B], label="Core", config_dir=cfg_dir)
    assert saved["groups"]["core"] == {"tag": "core", "label": "Core", "project_ids": [_PID_A, _PID_B]}
    assert stat.S_IMODE(store_path.stat().st_mode) == 0o600
    assert not (clean_env["tmp"] / "ignored_groups.json").exists()

    for bad_bytes in (b"\xff\xfe{corrupt", b"{bad json"):
        for old in data_dir.glob("project_groups.corrupt.*.json"):
            old.unlink()
        store_path.write_bytes(bad_bytes)
        assert project_groups.load_project_groups(config_dir=cfg_dir) == {"version": 1, "groups": {}, "project_overrides": {}}
        project_groups.set_project_group("core", [_PID_A], config_dir=cfg_dir)
        backups = list(data_dir.glob("project_groups.corrupt.*.json"))
        assert len(backups) == 1 and stat.S_IMODE(backups[0].stat().st_mode) == 0o600

    for r_sym in (data_dir / "relay_room.json", data_dir / "relay_room.lock"):
        r_sym.symlink_to(decoy)
        with pytest.raises((ValueError, OSError)):
            relay_store.post_relay_message("alpha-core", kind="FYI", area="sym", summary="Symlink check", what_and_why="Refuse relay symlinks.", config_dir=cfg_dir)
        r_sym.unlink()


def test_one_time_auto_seed_without_mutating_relay_room(clean_env: dict[str, Any]) -> None:
    """Legacy relay_room.json seeds oaw once at 0600 without mutating relay_room.json or re-seeding after clear."""
    cfg_dir, data_dir = clean_env["cfg"], clean_env["data"]
    relay_path = data_dir / "relay_room.json"
    legacy_doc = {
        "version": 1, "next_seq": 2,
        "messages": [{
            "id": "rly-0001", "kind": "FYI", "area": "seed", "summary": "Legacy group seed",
            "header": "[FYI][seed] Legacy group seed", "scope": "oaw", "to_raw": "@oaw",
            "sender_project_id": _PID_A, "target_project_ids": [_PID_A, _PID_B],
            "target_tags": ["@alpha-legacy", "@beta-legacy"],
            "target_names": {_PID_A: "Alpha Legacy Name", _PID_B: "Beta Legacy Name"},
            "created_ts": 1700000000.0, "receipts": {},
        }],
        "project_statuses": {},
    }
    relay_path.write_text(json.dumps(legacy_doc, indent=2) + "\n", encoding="utf-8")
    before_bytes = relay_path.read_bytes()

    seeded = project_groups.load_project_groups(config_dir=cfg_dir)
    assert seeded["groups"] == {"oaw": {"tag": "oaw", "label": "OAW", "project_ids": [_PID_A, _PID_B]}}
    assert seeded["project_overrides"][_PID_A]["name"] == "Alpha Core"
    assert seeded["project_overrides"][_PID_A]["slug"] == "alpha-core"
    assert "alpha-legacy" in seeded["project_overrides"][_PID_A]["aliases"]
    assert "beta-legacy" in seeded["project_overrides"][_PID_B]["aliases"]
    assert stat.S_IMODE((data_dir / "project_groups.json").stat().st_mode) == 0o600
    assert relay_path.read_bytes() == before_bytes

    project_groups.save_project_groups({"groups": {}, "project_overrides": {}}, config_dir=cfg_dir)
    reloaded = project_groups.load_project_groups(config_dir=cfg_dir)
    assert reloaded == {"version": 1, "groups": {}, "project_overrides": {}}
    assert relay_path.read_bytes() == before_bytes


def test_generic_all_default_group_scope_and_queries(clean_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Default to=@all, configured @core/@platform groups, cross-tenant isolation, and supersede checks."""
    _add_project(clean_env, _PID_C)
    cfg_dir = clean_env["cfg"]
    project_groups.set_project_group("core", [_PID_A, _PID_B], label="Core", config_dir=cfg_dir)
    project_groups.set_project_group("platform", [_PID_B, _PID_C], label="Platform", config_dir=cfg_dir)

    t0 = 1700000000.0
    m_all = relay_store.post_relay_message(
        "alpha-core", kind="FYI", area="all", summary="Default all post",
        what_and_why="No explicit recipient defaults to all projects.", now_ts=t0 + 10, config_dir=cfg_dir,
    )["message"]
    assert m_all["scope"] == "all" and m_all["to_raw"] == "@all"

    m_core = relay_store.post_relay_message(
        "alpha-core", kind="STYLE", area="cards", summary="Core styling update",
        what_and_why="Scoped strictly to core group.", to="@core", now_ts=t0 + 20, config_dir=cfg_dir,
    )["message"]
    assert (m_core["scope"], m_core["group_tag"], m_core["group_tags"], m_core["group_label"]) == ("group", "core", ["core"], "Core")
    assert m_core["target_project_ids"] == [_PID_B]

    m_plat = relay_store.post_relay_message(
        "beta-platform", kind="BREAKING", area="tokens", summary="Platform token change",
        what_and_why="Scoped strictly to platform group.", to="@platform", now_ts=t0 + 30, config_dir=cfg_dir,
    )["message"]
    assert m_plat["scope"] == "group" and m_plat["group_tag"] == "platform"

    m_dir = relay_store.post_relay_message(
        "alpha-core", kind="HANDOFF", area="portal", summary="Direct portal handoff",
        what_and_why="Directed to gamma portal only.", to="@gamma-portal", now_ts=t0 + 40, config_dir=cfg_dir,
    )["message"]
    assert m_dir["scope"] == "directed"

    m_gem = relay_store.post_relay_message(
        "alpha-core", kind="QUESTION", area="review", summary="Ask gemini review",
        what_and_why="Upward question for gemini.", to="@gemini", now_ts=t0 + 50, config_dir=cfg_dir,
    )["message"]
    assert m_gem["scope"] == "gemini" and m_gem["is_gemini_request"] is True

    m_bg = relay_store.post_relay_message(
        "beta-platform", kind="HANDOFF", area="priv", summary="Beta to gamma private",
        what_and_why="Private directed note between beta and gamma.", to="@gamma-portal", now_ts=t0 + 52, config_dir=cfg_dir,
    )["message"]
    m_gem_b = relay_store.post_relay_message(
        "beta-platform", kind="QUESTION", area="ask", summary="Beta asks gemini",
        what_and_why="Upward @gemini query from beta.", to="@gemini", now_ts=t0 + 54, config_dir=cfg_dir,
    )["message"]

    def _ids(caller: str, sc: str) -> set[str]:
        res = relay_store.list_relay_headers(caller, scope=sc, unread_only=False, now_ts=t0 + 60, config_dir=cfg_dir)
        assert res["ok"] is True
        return {h["id"] for h in res["headers"]}

    assert _ids("beta-platform", "all") == {m_all["id"], m_core["id"], m_plat["id"], m_bg["id"], m_gem_b["id"]}
    assert _ids("beta-platform", "group") == {m_core["id"], m_plat["id"]}
    assert _ids("beta-platform", "core") == {m_core["id"]}
    assert _ids("beta-platform", "@core") == {m_core["id"]}
    assert _ids("gamma-portal", "directed") == {m_dir["id"], m_bg["id"]}
    assert _ids("alpha-core", "gemini") == {m_gem["id"], m_gem_b["id"]}
    assert _ids("alpha-core", "gamma-portal") == {m_all["id"], m_dir["id"]}
    assert _ids("alpha-core", "beta-platform") == {m_all["id"], m_core["id"]}

    monkeypatch.setattr(tools_relay, "require_mcp_lease", lambda **_kw: (True, None, {}))
    rd = json.loads(tools_relay.read_relay_messages(caller_project="alpha-core", ids=[m_bg["id"], m_plat["id"], m_gem_b["id"]]))
    assert rd["ok"] is True and [m["id"] for m in rd["messages"]] == [m_gem_b["id"]]
    assert set(rd["missing_ids"]) == {m_bg["id"], m_plat["id"]}

    for to_bad, sup_id in (("@core", m_dir["id"]), ("@gemini", m_dir["id"]), ("@beta-platform", m_gem["id"])):
        sup_err = relay_store.post_relay_message(
            "alpha-core", kind="FYI", area="sup", summary="Invalid supersede",
            what_and_why="Cross-scope supersede blocked.", to=to_bad, supersedes_id=sup_id, now_ts=t0 + 70, config_dir=cfg_dir,
        )
        assert sup_err["ok"] is False and sup_err["status"] == "RELAY_SUPERSEDE_INVALID"


def test_legacy_oaw_compat_and_locked_bundle_privacy(clean_env: dict[str, Any]) -> None:
    """Legacy scope='oaw' messages normalize to scope='group', and locked bundles never leak group names."""
    cfg_dir, data_dir = clean_env["cfg"], clean_env["data"]
    t0 = 1700000100.0
    (data_dir / "relay_room.json").write_text(json.dumps({
        "version": 1, "next_seq": 2,
        "messages": [{
            "id": "rly-0001", "kind": "FYI", "area": "compat", "summary": "Legacy OAW note",
            "header": "[FYI][compat] Legacy OAW note", "scope": "oaw", "to_raw": "@oaw",
            "sender_project_id": _PID_A, "sender_project_name": "Alpha Core", "sender_slug": "alpha-core",
            "sender_tag": "@alpha-core", "target_project_ids": [_PID_B], "target_tags": ["@beta-platform"],
            "target_names": {_PID_B: "Beta Platform"}, "what_and_why": "Backward compatibility check.",
            "created_at": "2023-11-14T22:15:00Z", "created_ts": t0,
            "receipts": {_PID_B: {"status": "unseen"}},
        }],
        "project_statuses": {_PID_A: {"project_id": _PID_A, "project_name": "Alpha Core", "is_oaw": True, "updated_ts": t0}},
    }), encoding="utf-8")

    for sc in ("oaw", "@oaw", "group"):
        hdrs = relay_store.list_relay_headers("beta-platform", scope=sc, unread_only=False, now_ts=t0 + 30, config_dir=cfg_dir)
        assert hdrs["total"] == 1
        h = hdrs["headers"][0]
        assert (h["scope"], h["group_tag"], h["group_tags"], h["group_label"]) == ("group", "oaw", ["oaw"], "OAW")

    read_res = relay_store.read_relay_messages("beta-platform", ["rly-0001"], now_ts=t0 + 40, config_dir=cfg_dir)
    msg = read_res["messages"][0]
    assert (msg["scope"], msg["group_tag"], msg["group_label"]) == ("group", "oaw", "OAW")

    unlocked = relay_store.get_relay_web_bundle(unlocked=True, now_ts=t0 + 40, config_dir=cfg_dir)
    assert unlocked["locked"] is False and any(g["tag"] == "oaw" and g["label"] == "OAW" for g in unlocked["groups"])

    locked = relay_store.get_relay_web_bundle(unlocked=False, now_ts=t0 + 40, config_dir=cfg_dir)
    assert locked["ok"] is True and locked["locked"] is True
    assert set(locked.keys()) == {"ok", "locked", "counts"}
    assert locked["counts"]["active_30d_count"] == 1
    assert "oaw" not in json.dumps(locked).lower()


_NODE_TOOLBAR_PROBE = """
const fs = require("fs"), vm = require("vm"), assert = require("assert");
function makeNode(tag) {
  const n = {
    tagName: String(tag || "DIV").toUpperCase(), className: "", id: "", hidden: false,
    _text: "", _val: "", selected: false, checked: false, attributes: {}, children: [], listeners: {},
    get firstChild() { return this.children[0] || null; },
    get textContent() { return this._text; },
    set textContent(v) { this._text = String(v ?? ""); if (this._text === "") this.children = []; },
    get value() { return this._val; },
    set value(v) { this._val = String(v ?? ""); },
    removeChild(c) { this.children = this.children.filter((x) => x !== c); return c; },
    appendChild(c) { if (c) { c.parentNode = this; this.children.push(c); } return c; },
    setAttribute(k, v) { this.attributes[k] = String(v); if (k === "hidden") this.hidden = true; if (k === "id") this.id = String(v); if (k === "value") this._val = String(v); },
    getAttribute(k) { return Object.prototype.hasOwnProperty.call(this.attributes, k) ? this.attributes[k] : null; },
    removeAttribute(k) { delete this.attributes[k]; if (k === "hidden") this.hidden = false; },
    addEventListener(ev, fn) { (this.listeners[ev] = this.listeners[ev] || []).push(fn); },
    click() { (this.listeners.click || []).forEach((fn) => fn({ currentTarget: this, target: this, preventDefault() {} })); },
    _walk(out = []) { out.push(this); (this.children || []).forEach((c) => c && typeof c._walk === "function" && c._walk(out)); return out; },
    querySelectorAll(sel) {
      const m = /^\\[([a-z0-9_-]+)\\]$/i.exec(sel.trim());
      if (m) return this._walk().filter((el) => el.getAttribute(m[1]) !== null);
      if (sel.startsWith(".")) { const c = sel.slice(1); return this._walk().filter((el) => String(el.className || "").split(/\\s+/).includes(c)); }
      return [];
    },
  };
  return n;
}
const host = makeNode("div"); host.id = "v9RelaysHost";
const ctx = {
  console, setTimeout, clearTimeout, Date, Math, Set, Map, JSON, URL,
  localStorage: { getItem: () => null, setItem() {} },
  AgyV9: { state: { demoMode: false, sessionUnlocked: true, soloProject: "" }, isLiveAuthenticated: () => true, showToast() {}, CockpitNav: { syncChrome() {} }, WorkspacesState: { setNotesSelectedId() {} }, apiFetch: async () => ({ ok: true }) },
  document: { createElement: (t) => makeNode(t), getElementById: (id) => (id === "v9RelaysHost" ? host : null), querySelectorAll: () => [] },
  addEventListener() {}, dispatchEvent() {},
};
ctx.window = ctx; ctx.globalThis = ctx;
for (let i = 2; i <= 4; i += 1) vm.runInNewContext(fs.readFileSync(process.argv[i], "utf8"), ctx);
const WN = ctx.window.AgyV9.WorkspaceNotes;
const scopeKeys = () => host.querySelectorAll("[data-v9-notes-scope]").map((b) => b.getAttribute("data-v9-notes-scope"));
const pressedKey = () => host.querySelectorAll("[data-v9-notes-scope]").find((b) => b.getAttribute("aria-pressed") === "true")?.getAttribute("data-v9-notes-scope");

WN.render(host, { groups: [], messages: [
  { id: "r1", kind: "FYI", scope: "all", sender_tag: "@alpha", target_project_ids: ["a", "b"], summary: "All", my_status: "unseen", counts: { unseen: 1 } },
  { id: "r2", kind: "HANDOFF", scope: "directed", sender_tag: "@alpha", target_tags: ["@beta"], target_project_ids: ["b"], summary: "Dir", my_status: "unseen", counts: { unseen: 1 } },
] });
assert.deepStrictEqual(scopeKeys(), ["all", "directed", "gemini"]);

const grpBundle = {
  groups: [{ tag: "core", label: "Core" }, { tag: "platform", label: "Platform" }],
  messages: [
    { id: "g1", kind: "STYLE", scope: "group", group_tag: "core", group_tags: ["core"], group_label: "Core", sender_tag: "@alpha", target_project_ids: ["a", "b"], summary: "Core note", my_status: "unseen", counts: { unseen: 1 } },
    { id: "g2", kind: "FYI", scope: "all", sender_tag: "@beta", target_project_ids: ["a", "b", "c"], summary: "All note", my_status: "read", counts: { unseen: 0 } },
    { id: "g3", kind: "FYI", scope: "group", group_tag: "platform", group_tags: ["platform"], group_label: "Platform", sender_tag: "@gamma", target_project_ids: ["b", "c"], summary: "Plat note", my_status: "unseen", counts: { unseen: 1 } },
  ],
};
WN.render(host, grpBundle);
assert.deepStrictEqual(scopeKeys(), ["all", "core", "platform", "directed", "gemini"]);
assert.strictEqual(WN.formatRoute(grpBundle.messages[0]), "@alpha -> @core (2)");
assert.strictEqual(WN.formatRoute(grpBundle.messages[1]), "@beta -> @all (3)");
assert.deepStrictEqual(WN.filterNotesLocally(grpBundle.messages, { scope: "core" }).map((m) => m.id), ["g1"]);

ctx.window.AgyV9.state.demoMode = true;
ctx.window.DEMO_SNAPSHOT = { workspace_notes: grpBundle };
host.querySelectorAll("[data-v9-notes-scope]").find((b) => b.getAttribute("data-v9-notes-scope") === "core").click();
setTimeout(() => {
  (async () => {
    assert.strictEqual(pressedKey(), "core");
    assert.deepStrictEqual(host.querySelectorAll(".v9-ws-notes-card").map((c) => c.getAttribute("data-note-id")), ["g1"]);

    ctx.window.AgyV9.state.demoMode = false;
    WN.render(host, { groups: [], messages: [{ id: "o1", kind: "FYI", scope: "oaw", sender_tag: "@alpha", target_project_ids: ["b"], summary: "Legacy", my_status: "unseen", counts: { unseen: 1 } }] });
    assert.strictEqual(pressedKey(), "all");
    assert.deepStrictEqual(scopeKeys(), ["all", "oaw", "directed", "gemini"]);
    assert.strictEqual(WN.formatRoute({ scope: "oaw", sender_tag: "@alpha", target_project_ids: ["b"] }), "@alpha -> @oaw (1)");

    ctx.window.DEMO_SNAPSHOT = { workspace_notes: JSON.parse(process.argv[5]) };
    WN.render(host, ctx.window.AgyV9.DemoDocs.getDemoWorkspaceNotesBundle({ scope: "all", include_superseded: true }));
    assert.deepStrictEqual(scopeKeys(), ["all", "core", "platform", "directed", "gemini"]);

    ["all", "group", "directed", "gemini"].forEach((t) => assert.strictEqual(WN.normGroupTag(t), ""));
    assert.deepStrictEqual(WN.filterNotesLocally(grpBundle.messages, { scope: "all", project_id: "a" }).map((m) => m.id), ["g1", "g2"]);
    assert.strictEqual(ctx.window.AgyV9.CockpitNav.computeBadgeCounts(null, { projects: [{ project_id: "a", slug: "alpha", unread_relays: 0 }] }, grpBundle, "a").relays, 1);
    ctx.window.AgyV9.state.demoMode = true;
    ctx.window.DEMO_SNAPSHOT = { workspace_notes: grpBundle };
    await WN.loadAndRender(host, { scope: "group" });
    WN.render(host, grpBundle);
    assert.deepStrictEqual(host.querySelectorAll(".v9-ws-notes-card").map((c) => c.getAttribute("data-note-id")), ["g1", "g3"]);
    console.log("WAVE3_TOOLBAR_VM_OK");
  })().catch((err) => { console.error(err); process.exit(1); });
}, 15);
""".strip()


def test_relays_dynamic_toolbar_and_demo_snapshot_node_vm(tmp_path: Path) -> None:
    """Verify demo snapshot groups + zero legacy oaw tokens and Node VM dynamic Relays toolbar."""
    snap = relay_schema.build_demo_relay_snapshot("5.3.1")
    assert [g["tag"] for g in snap["groups"]] == ["core", "platform"]
    snap_json = json.dumps(snap)
    for banned in ("@oaw", "is_oaw", "oaw-"):
        assert banned not in snap_json.lower()

    if shutil.which("node") is None:
        pytest.skip("node not available")

    probe = tmp_path / "wave3_groups_toolbar.cjs"
    probe.write_text(_NODE_TOOLBAR_PROBE, encoding="utf-8")
    proc = subprocess.run(
        [
            "node", str(probe),
            str(REPO_ROOT / "web" / "v9" / "v9_cockpit_nav.js"),
            str(REPO_ROOT / "web" / "v9" / "v9_demo_docs.js"),
            str(REPO_ROOT / "web" / "v9" / "v9_workspace_notes.js"),
            snap_json,
        ],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, f"{proc.stdout}\n{proc.stderr}"
    assert "WAVE3_TOOLBAR_VM_OK" in proc.stdout


def test_mcp_tools_list_byte_gate_post_schema_and_hygiene(clean_env: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify HTTP tools/list <= 11500B, instructions <= 4200B, to=@all default, and source hygiene."""
    app = server.build_nexus_http_app(_SECRET)
    with TestClient(app, client=("127.0.0.1", 50001)) as client:
        r_tl = client.post(f"/{_SECRET}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        assert r_tl.status_code == 200
        assert len(r_tl.content) <= 11500, f"tools/list exceeded 11500B: {len(r_tl.content)}"
        assert len(cfg.mcp.instructions.encode("utf-8")) <= 4200
        tools = {t["name"]: t for t in r_tl.json()["result"]["tools"]}
        assert tools["post_relay_message"]["inputSchema"]["properties"]["to"]["default"] == "@all"

    assert scrub.find_personal_identifier_leaks(json.dumps(relay_schema.build_demo_relay_snapshot("5.3.1"))) == []
    assert scrub.find_personal_identifier_leaks(Path(__file__).read_text(encoding="utf-8")) == []

    synth_uuid = "aaaaaaaa-bbbb-4ccc-8ddd-eeeeeeeeeeee"
    synth_repo = "synthetic-private-repo"
    synth_host = "synthetic.example.github.io"
    monkeypatch.setattr(scrub, "_PERSONAL_UUID_HASHES_12", frozenset({scrub._sha12(synth_uuid)}))
    monkeypatch.setattr(scrub, "_PERSONAL_REPO_HASHES_12", frozenset({scrub._sha12(synth_repo)}))
    monkeypatch.setattr(scrub, "_PERSONAL_HOST_HASH_12", scrub._sha12(synth_host))
    leaks = scrub.find_personal_identifier_leaks(f"{synth_uuid} {synth_repo} https://{synth_host}/other-page")
    assert any(item.startswith("banned_personal_uuid:") for item in leaks)
    assert any(item.startswith("banned_personal_repo:") for item in leaks)
    assert any(item.startswith("banned_personal_host:") for item in leaks)
    assert scrub.find_personal_identifier_leaks(f"https://{synth_host}/agy-nexus-mcp") == []

    b64_repo = base64.b64decode("c3ludGhldGljLXByaXZhdGUtcmVwbw==").decode("ascii")
    for wrapped in ("-".join(("x", b64_repo, "y")), "_".join(("x", b64_repo, "y")), ".".join(("x", b64_repo, "y"))):
        assert any(item.startswith("banned_personal_repo:") for item in scrub.find_personal_identifier_leaks(wrapped))
    assert any(item.startswith("banned_personal_host:") for item in scrub.find_personal_identifier_leaks("".join(("https://sub.", synth_host, "/agy-nexus-mcp"))))

    mini_repo = clean_env["tmp"] / "mini_repo"
    (mini_repo / "src").mkdir(parents=True, exist_ok=True)
    (mini_repo / "src" / "clean.py").write_text("VALUE = 'ok'\n", encoding="utf-8")
    ext_leak = clean_env["tmp"] / "ext_leak.py"
    ext_leak.write_text(f"LEAK = '{b64_repo}'\n", encoding="utf-8")
    (mini_repo / "src" / "sym.py").symlink_to(ext_leak)
    assert scrub.scan_repo_source_hygiene(mini_repo) == []
    (mini_repo / "src" / "leak.py").write_text(f"LEAK = '{synth_repo}'\n", encoding="utf-8")
    assert any(f.startswith("src/leak.py: banned_personal_repo:") for f in scrub.scan_repo_source_hygiene(mini_repo))
