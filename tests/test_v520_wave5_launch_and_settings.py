"""tests/test_v520_wave5_launch_and_settings.py — Wave 5 Regression Suite (Digest Schema, Retired Exclusion, Scoped Launch Card & Settings Parity)."""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from agy_nexus import config as cfg
from agy_nexus import digest_llm, handoff_queue, run_advisor_scope, session_tree, stats_budget_views

REPO_ROOT = Path(__file__).resolve().parent.parent
V9_DIR = REPO_ROOT / "web" / "v9"


def _run_node(tmp_path: Path, name: str, script: str) -> dict[str, Any]:
    if shutil.which("node") is None:
        pytest.skip("node executable not available")
    target = tmp_path / name
    target.write_text(script, encoding="utf-8")
    proc = subprocess.run(["node", str(target)], cwd=str(REPO_ROOT), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"Node probe failed ({name}):\nSTDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    return json.loads(proc.stdout.strip().splitlines()[-1])


def _seed_ticket_file(bg_dir: Path, handoff_id: str, title: str) -> str:
    q_dir = bg_dir / "staged_handoffs"
    q_dir.mkdir(parents=True, exist_ok=True)
    fp = q_dir / f"{handoff_id}__task.md"
    fp.write_text(f"# {title}\n", encoding="utf-8")
    return str(fp)


def _seed_retired(brain_dir: Path, conv_id: str) -> None:
    d = brain_dir / conv_id
    d.mkdir(parents=True, exist_ok=True)
    (d / "RETIRED.json").write_text(json.dumps({"ok": True, "conversation_id": conv_id}), encoding="utf-8")


def _seed_wave5_queue(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    bg_dir, brain_dir = tmp_path / "bg", tmp_path / "brain"
    bg_dir.mkdir(parents=True, exist_ok=True)
    brain_dir.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cfg, "AGY_BG_DIR", bg_dir)
    monkeypatch.setattr(cfg, "AGY_BRAIN_DIR", brain_dir)

    _seed_retired(brain_dir, "conv-retired-target")
    _seed_retired(brain_dir, "conv-retired-claimed")

    tickets = [
        {
            "handoff_id": "proj-alpha-01", "repo_slug": "proj-alpha", "sequence": 1, "status": "STAGED",
            "project_id": "proj-alpha", "project_name": "Project Alpha", "workspace_path": "/ws/alpha",
            "target_conversation_id": "conv-retired-target", "claimed_by_conversation_id": "",
            "execution_mode": "plan", "handoff_mode": "intent",
            "handoff_file": _seed_ticket_file(bg_dir, "proj-alpha-01", "Retired Target"),
            "title": "Retired Target", "created_at": "2026-12-07T01:00:00+00:00", "updated_at": "2026-12-07T01:00:00+00:00",
        },
        {
            "handoff_id": "proj-alpha-02", "repo_slug": "proj-alpha", "sequence": 2, "status": "IN_WORK",
            "project_id": "proj-alpha", "project_name": "Project Alpha", "workspace_path": "/ws/alpha",
            "target_conversation_id": "", "claimed_by_conversation_id": "conv-retired-claimed",
            "execution_mode": "plan", "handoff_mode": "intent",
            "handoff_file": _seed_ticket_file(bg_dir, "proj-alpha-02", "Retired Claim"),
            "title": "Retired Claim", "created_at": "2026-12-07T02:00:00+00:00", "updated_at": "2026-12-07T02:00:00+00:00",
        },
        {
            "handoff_id": "proj-alpha-03", "repo_slug": "proj-alpha", "sequence": 3, "status": "STAGED",
            "project_id": "proj-alpha", "project_name": "Project Alpha", "workspace_path": "/ws/alpha",
            "target_conversation_id": "", "claimed_by_conversation_id": "",
            "superseded_by": "proj-alpha-04", "execution_mode": "plan", "handoff_mode": "intent",
            "handoff_file": _seed_ticket_file(bg_dir, "proj-alpha-03", "Superseded Ticket"),
            "title": "Superseded Ticket", "created_at": "2026-12-07T03:00:00+00:00", "updated_at": "2026-12-07T03:00:00+00:00",
        },
        {
            "handoff_id": "proj-alpha-04", "repo_slug": "proj-alpha", "sequence": 4, "status": "STAGED",
            "project_id": "proj-alpha", "project_name": "Project Alpha", "workspace_path": "/ws/alpha",
            "target_conversation_id": "", "claimed_by_conversation_id": "",
            "superseded_ids": ["proj-alpha-03"], "execution_mode": "plan", "handoff_mode": "intent",
            "handoff_file": _seed_ticket_file(bg_dir, "proj-alpha-04", "Active Alpha Build"),
            "title": "Active Alpha Build", "created_at": "2026-12-07T04:00:00+00:00", "updated_at": "2026-12-07T04:00:00+00:00",
        },
        {
            "handoff_id": "proj-beta-01", "repo_slug": "proj-beta", "sequence": 1, "status": "STAGED",
            "project_id": "proj-beta", "project_name": "Project Beta", "workspace_path": "/ws/beta",
            "target_conversation_id": "conv-retired-target", "claimed_by_conversation_id": "",
            "execution_mode": "fast", "handoff_mode": "bug_or_visual_fix",
            "handoff_file": _seed_ticket_file(bg_dir, "proj-beta-01", "Retired Beta Target"),
            "title": "Retired Beta Target", "created_at": "2026-12-07T05:00:00+00:00", "updated_at": "2026-12-07T05:00:00+00:00",
        },
    ]
    (bg_dir / "staged_handoffs" / "index.json").write_text(
        json.dumps({"version": 1, "counters": {"proj-alpha": 4, "proj-beta": 1}, "tickets": tickets}),
        encoding="utf-8",
    )
    return {"bg_dir": bg_dir, "brain_dir": brain_dir, "db_file": tmp_path / "missing.vscdb"}


def test_wave5_digest_llm_schema_and_dual_project_insights_parsing() -> None:
    """Verify digest_llm schema has zero additionalProperties and parses both list & dict project_insights."""
    schema = digest_llm.build_digest_generation_schema()

    def _has_key(node: Any, bad: str = "additionalProperties") -> bool:
        if isinstance(node, dict):
            return bad in node or any(_has_key(v, bad) for v in node.values())
        if isinstance(node, list):
            return any(_has_key(v, bad) for v in node)
        return False

    assert not _has_key(schema)
    pi_schema = schema["properties"]["project_insights"]
    assert pi_schema["type"] == "array"
    assert pi_schema["items"]["type"] == "object"
    assert set(pi_schema["items"]["required"]) == {"project_id", "rework_takeaway", "error_takeaway", "mcp_takeaway"}
    assert set(pi_schema["items"]["properties"]) == {"project_id", "rework_takeaway", "error_takeaway", "mcp_takeaway"}

    parsed_list = digest_llm.parse_digest_response(json.dumps({
        "rework_takeaway": "Rework in launch_modal.js.",
        "error_takeaway": "none",
        "mcp_takeaway": "Portainer idle.",
        "change_highlight": "Launch modal updated.",
        "project_insights": [
            {"project_id": "proj-alpha", "rework_takeaway": "Alpha edits clean.", "error_takeaway": None, "mcp_takeaway": "Trim unused MCPs."},
            {"project_id": "proj-beta", "rework_takeaway": "Beta loop fixed.", "error_takeaway": "429 retry spike.", "mcp_takeaway": "All MCPs used."},
        ],
    }))
    assert parsed_list["error_takeaway"] is None
    assert set(parsed_list["project_insights"]) == {"proj-alpha", "proj-beta"}
    assert parsed_list["project_insights"]["proj-beta"]["error_takeaway"] == "429 retry spike."

    parsed_dict = digest_llm.parse_digest_response("```json\n" + json.dumps({
        "rework_takeaway": "Legacy format works.",
        "error_takeaway": "503 timeout",
        "mcp_takeaway": "Drop idle tools.",
        "change_highlight": "Steady day.",
        "project_insights": {
            "proj-alpha": {"rework_takeaway": "Dict entry ok.", "error_takeaway": "null", "mcp_takeaway": "Zero idle."},
        },
    }) + "\n```")
    assert parsed_dict["error_takeaway"] == "503 timeout"
    assert parsed_dict["project_insights"]["proj-alpha"] == {
        "rework_takeaway": "Dict entry ok.",
        "error_takeaway": None,
        "mcp_takeaway": "Zero idle.",
    }


def test_wave5_retired_superseded_exclusion_and_reconciliation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify retired/superseded tickets are excluded from launch candidates & session tree and reconciled."""
    env = _seed_wave5_queue(tmp_path, monkeypatch)
    monkeypatch.setattr(session_tree, "_list_saved_sessions_internal", lambda **_: [])
    monkeypatch.setattr(session_tree, "_load_projects_map", lambda: {})
    monkeypatch.setattr(handoff_queue, "_emit_handoff_completed", lambda *a, **k: None)

    raw_tickets = json.loads((env["bg_dir"] / "staged_handoffs" / "index.json").read_text(encoding="utf-8"))["tickets"]
    filtered = run_advisor_scope.filter_launchable_tickets(raw_tickets, brain_dir=env["brain_dir"])
    assert [t["handoff_id"] for t in filtered] == ["proj-alpha-04"]

    tree = session_tree.build_project_session_tree(bg_dir=env["bg_dir"], brain_dir=env["brain_dir"])
    by_pid = {p["project_id"]: p for p in tree["projects"]}
    assert by_pid["proj-alpha"]["staged_count"] == 1
    assert by_pid["proj-alpha"]["in_work_handoff_count"] == 0
    assert by_pid["proj-beta"]["staged_count"] == 0
    assert by_pid["proj-beta"]["in_work_handoff_count"] == 0

    completed = handoff_queue.reconcile_completed_tickets(env["bg_dir"], db_file=env["db_file"], brain_dir=env["brain_dir"])
    assert isinstance(completed, list)
    statuses = {
        t["handoff_id"]: t["status"]
        for t in handoff_queue.list_handoff_tickets(env["bg_dir"], auto_reconcile=False)["tickets"]
    }
    assert statuses["proj-alpha-01"] == "COMPLETED"
    assert statuses["proj-alpha-02"] == "COMPLETED"
    assert statuses["proj-alpha-03"] == "SUPERSEDED"
    assert statuses["proj-alpha-04"] == "STAGED"
    assert statuses["proj-beta-01"] == "COMPLETED"


def test_wave5_scope_aware_advisor_home_vs_selected_project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """Verify Home neutrality, active project card, and zero cross-project leak on project without staged tickets."""
    env = _seed_wave5_queue(tmp_path, monkeypatch)
    quota = {"pools": {"google": {"bucket_weekly": {"remaining_pct": 78}}, "claude": {"bucket_weekly": {"remaining_pct": 91}}}}

    home_ctx = run_advisor_scope.select_scoped_launch_context(
        quota, project_id="", project_name="", bg_dir=env["bg_dir"], brain_dir=env["brain_dir"], api_budget=False,
    )
    assert home_ctx["scope_mode"] == "home"
    assert home_ctx["recommended_setup"]["handoff_id"] == ""
    assert home_ctx["recommended_setup"]["paste_prompt"] == "Open a New IDE Chat"
    assert "Open a New IDE Chat" in home_ctx["launch_card"]
    assert "proj-alpha-04" not in home_ctx["launch_card"]
    assert [c["handoff_id"] for c in home_ctx["launch_candidates"]] == ["proj-alpha-04"]
    assert {"project_id", "project_name", "handoff_id", "launch_card"} <= set(home_ctx["launch_candidates"][0])
    assert home_ctx["launch_candidates"][0]["project_id"] == "proj-alpha"
    assert home_ctx["launch_candidates"][0]["project_name"] == "Project Alpha"

    alpha_adv = stats_budget_views.safe_run_advisor(
        quota, project_id="proj-alpha", project_name="Project Alpha", bg_dir=env["bg_dir"], brain_dir=env["brain_dir"],
    )
    assert alpha_adv["scope_mode"] == "project"
    assert alpha_adv["recommended_setup"]["handoff_id"] == "proj-alpha-04"
    assert alpha_adv["launch_card"].startswith("**Project:** Project Alpha\n")
    assert [c["handoff_id"] for c in alpha_adv["launch_candidates"]] == ["proj-alpha-04"]

    beta_adv = stats_budget_views.safe_run_advisor(
        quota, project_id="proj-beta", project_name="Project Beta", bg_dir=env["bg_dir"], brain_dir=env["brain_dir"],
    )
    assert beta_adv["scope_mode"] == "project"
    assert beta_adv["recommended_setup"]["handoff_id"] == ""
    assert beta_adv["recommended_setup"]["paste_prompt"] == "Continue Project Beta in a New IDE Chat"
    assert beta_adv["launch_card"].startswith("**Project:** Project Beta\n")
    assert "Continue Project Beta in a New IDE Chat" in beta_adv["launch_card"]
    assert "proj-alpha-04" not in beta_adv["launch_card"]
    assert beta_adv["launch_candidates"] == []


def test_wave5_launch_modal_and_demo_quota_node_vm(tmp_path: Path) -> None:
    """Verify v9_quota_cards + v9_launch_modal Home picker, 5-row switch, copy states, project isolation & demo placeholders."""
    script = f"""
const fs = require("fs"), vm = require("vm");
const elems = {{}}, copiedCalls = [];
function makeClassList(node) {{
  const s = new Set();
  return {{
    _s: s,
    _sync() {{ node._cls = Array.from(s).join(" "); }},
    add(c) {{ String(c || "").split(/\\s+/).filter(Boolean).forEach((x) => s.add(x)); this._sync(); }},
    remove(c) {{ String(c || "").split(/\\s+/).filter(Boolean).forEach((x) => s.delete(x)); this._sync(); }},
    toggle(c, f) {{ const on = f === undefined ? !s.has(c) : Boolean(f); if (on) s.add(c); else s.delete(c); this._sync(); }},
    contains(c) {{ return s.has(c); }},
  }};
}}
function makeNode(tag) {{
  const n = {{
    tagName: String(tag || "div").toUpperCase(), _id: "", _cls: "", textContent: "", value: "", attrs: {{}},
    dataset: {{}}, children: [], parentNode: null, _ev: {{}},
    appendChild(c) {{
      if (!c) return c;
      c.parentNode = this; this.children.push(c);
      if (this.tagName === "SELECT" && c.tagName === "OPTION" && this.children.length === 1 && !this.value) this.value = String(c.value || "");
      return c;
    }},
    append(...xs) {{ xs.forEach((x) => {{ if (x && typeof x === "object") this.appendChild(x); }}); }},
    replaceChildren(...xs) {{ this.children = []; this.append(...xs); }},
    setAttribute(k, v) {{ this.attrs[k] = String(v); if (k === "id") {{ this._id = String(v); elems[this._id] = this; }} if (k === "class") this.className = String(v); }},
    getAttribute(k) {{ return k in this.attrs ? this.attrs[k] : null; }},
    removeAttribute(k) {{ delete this.attrs[k]; }},
    addEventListener(t, fn) {{ (this._ev[t] = this._ev[t] || []).push(fn); }},
    dispatchEvent(ev) {{ const e = Object.assign({{ target: this, currentTarget: this, stopPropagation() {{}}, preventDefault() {{}} }}, ev || {{}}); (this._ev[e.type] || []).forEach((f) => f(e)); }},
    querySelector(sel) {{ if (sel.startsWith("#")) return elems[sel.slice(1)] || null; return null; }},
    querySelectorAll() {{ return []; }},
    focus() {{}},
  }};
  n.classList = makeClassList(n);
  Object.defineProperty(n, "id", {{ get() {{ return this._id; }}, set(v) {{ this._id = String(v || ""); if (this._id) elems[this._id] = this; this.attrs.id = this._id; }} }});
  Object.defineProperty(n, "className", {{ get() {{ return this._cls; }}, set(v) {{ this.classList._s.clear(); this.classList.add(v); }} }});
  if (n.tagName === "SELECT") {{
    Object.defineProperty(n, "options", {{ get() {{ return n.children.filter((c) => c.tagName === "OPTION"); }} }});
  }}
  return n;
}}
const reg = (id, tag = "div") => {{ const el = makeNode(tag); el.id = id; return el; }};
reg("v9LaunchCardDialog", "dialog"); reg("v9LaunchCardCloseBtn", "button"); reg("v9LaunchCardBody", "div");
elems.v9LaunchCardDialog.showModal = () => {{ elems.v9LaunchCardDialog.open = true; }};
elems.v9LaunchCardDialog.close = () => {{ elems.v9LaunchCardDialog.open = false; }};

const ctx = {{
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Intl, URLSearchParams, WeakMap, WeakSet,
  location: {{ search: "", hash: "#analytics", pathname: "/web", hostname: "localhost" }},
  history: {{ replaceState() {{}} }},
  setTimeout, clearTimeout,
  document: {{
    readyState: "complete",
    createElement: (t) => makeNode(t),
    getElementById: (id) => elems[id] || null,
    querySelector: () => null, querySelectorAll: () => [],
    addEventListener() {{}}, dispatchEvent() {{}},
  }},
  localStorage: {{ getItem: () => null, setItem() {{}}, removeItem() {{}} }},
  addEventListener() {{}}, removeEventListener() {{}}, dispatchEvent() {{}},
}};
ctx.window = ctx.globalThis = ctx;
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_state.js"))}, "utf8"), ctx);
ctx.AgyV9.copyText = (txt, label) => {{ copiedCalls.push({{ txt, label }}); return true; }};
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_quota_cards.js"))}, "utf8"), ctx);
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_launch_modal.js"))}, "utf8"), ctx);
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_demo_quota.js"))}, "utf8"), ctx);

const V9 = ctx.AgyV9;
const readRows = () => {{
  const body = elems.v9LaunchCardBody;
  const wrap = body.children.find((c) => c.classList.contains("v9-ide-pop-lines"));
  return (wrap ? wrap.children : []).map((r) => ({{ k: r.children[0].textContent, v: r.children[1].textContent }}));
}};

V9.state.bundle = {{
  quota_and_pools: {{ pools: {{ google: {{ bucket_weekly: {{ remaining_pct: 78 }} }}, claude: {{ bucket_weekly: {{ remaining_pct: 91 }} }} }} }},
  run_advisor: {{
    scope_mode: "home",
    recommended_setup: {{
      model: "Gemini 4 Carbon", pool: "Gemini IDE Pool", ide_mode: "Plan", surgeon_role: "hydrogen-surgeon",
      handoff_id: "", paste_prompt: "Open a New IDE Chat", path_label: "General New IDE Session",
      gemini_weekly_remaining_pct: 78, partner_weekly_remaining_pct: 91,
    }},
    launch_candidates: [
      {{
        handoff_id: "alpha-04", project_id: "proj-alpha", project_name: "Project Alpha", title: "Alpha Launch",
        recommended_setup: {{ model: "Gemini 4 Hydrogen", pool: "Gemini IDE Pool", ide_mode: "Fast", surgeon_role: "flash-surgeon", handoff_id: "alpha-04", paste_prompt: "Run handoff alpha-04", branch: "feat/alpha", gemini_weekly_remaining_pct: 78, partner_weekly_remaining_pct: 91, path_label: "Staged Locally" }},
        launch_card: "**Session & Branch:** Open a New IDE Chat · Keep Worktree OFF · `feat/alpha`\\n**Model & Mode:** Gemini 4 Hydrogen · Fast · flash-surgeon\\n**Quota Pools:** Google 78% wk · Partner 91% wk · Staged Locally\\n**Prompt:** `Run handoff alpha-04`",
      }},
      {{
        handoff_id: "beta-02", project_id: "proj-beta", project_name: "Project Beta", title: "Beta Fix",
        recommended_setup: {{ model: "Claude Sonnet 5.5", pool: "Partner IDE Pool", ide_mode: "Plan", surgeon_role: "neon-surgeon", handoff_id: "beta-02", paste_prompt: "Run handoff beta-02", branch: "main", gemini_weekly_remaining_pct: 78, partner_weekly_remaining_pct: 91, path_label: "Staged IDE Build" }},
      }},
    ],
  }},
}};
V9.QuotaCards.openLaunchCardPopover();
const sel = elems.v9LaunchTargetSelect;
const homeInitVal = sel ? sel.value : null;
const homeOpts = sel ? sel.options.map((o) => ({{ value: o.value, text: o.textContent }})) : [];
const homeInitRows = readRows();
const copyCardCls = elems.v9LaunchCardCopyBtn?.className;
const copyPromptCls = elems.v9LaunchCardCopyPromptBtn?.className;

sel.value = "alpha-04";
sel.dispatchEvent({{ type: "change" }});
const homeSwitchedRows = readRows();
elems.v9LaunchCardCopyBtn.dispatchEvent({{ type: "click" }});
const cardCopiedCls = elems.v9LaunchCardCopyBtn.classList.contains("is-copied");
const cardCopiedTxt = elems.v9LaunchCardCopyBtn.textContent;
elems.v9LaunchCardCopyPromptBtn.dispatchEvent({{ type: "click" }});
const promptCopiedCls = elems.v9LaunchCardCopyPromptBtn.classList.contains("is-copied");
const promptCopiedTxt = elems.v9LaunchCardCopyPromptBtn.textContent;

V9.state.bundle = {{
  scope: {{ project_id: "proj-alpha", project_name: "Project Alpha" }},
  quota_and_pools: {{ pools: {{ google: {{ bucket_weekly: {{ remaining_pct: 78 }} }}, claude: {{ bucket_weekly: {{ remaining_pct: 91 }} }} }} }},
  run_advisor: {{
    scope_mode: "project",
    recommended_setup: {{ project_id: "proj-alpha", project_name: "Project Alpha", model: "Gemini 4 Hydrogen", pool: "Gemini IDE Pool", ide_mode: "Fast", surgeon_role: "flash-surgeon", handoff_id: "alpha-04", paste_prompt: "Run handoff alpha-04", gemini_weekly_remaining_pct: 78, partner_weekly_remaining_pct: 91 }},
    launch_candidates: [
      {{ handoff_id: "alpha-04", project_id: "proj-alpha", project_name: "Project Alpha", recommended_setup: {{ project_id: "proj-alpha", project_name: "Project Alpha", model: "Gemini 4 Hydrogen", ide_mode: "Fast", surgeon_role: "flash-surgeon", handoff_id: "alpha-04", paste_prompt: "Run handoff alpha-04", gemini_weekly_remaining_pct: 78, partner_weekly_remaining_pct: 91 }} }},
      {{ handoff_id: "beta-02", project_id: "proj-beta", project_name: "Project Beta", recommended_setup: {{ project_id: "proj-beta", project_name: "Project Beta", handoff_id: "beta-02", paste_prompt: "Run handoff beta-02" }} }},
    ],
  }},
}};
delete elems.v9LaunchTargetSelect;
V9.QuotaCards.openLaunchCardPopover();
const projHasPicker = Boolean(elems.v9LaunchTargetSelect);
const projRows = readRows();

const demoHome = V9.DemoQuota.buildDemoRunAdvisor({{
  quota_and_pools: {{ pools: {{ google: {{ bucket_weekly: {{ remaining_pct: 80 }} }}, claude: {{ bucket_weekly: {{ remaining_pct: 90 }} }} }} }},
  run_advisor: {{ recommended_setup: {{ handoff_id: "<handoff_id>", ide_mode: "Plan" }} }},
}});
const demoProj = V9.DemoQuota.buildDemoRunAdvisor({{
  scope: {{ project_id: "proj-beta", project_name: "Project Beta" }},
  quota_and_pools: {{ pools: {{ google: {{ bucket_weekly: {{ remaining_pct: 80 }} }}, claude: {{ bucket_weekly: {{ remaining_pct: 90 }} }} }} }},
  run_advisor: {{ recommended_setup: {{}} }},
}});

console.log(JSON.stringify({{
  homeInitVal, homeOpts, homeInitRows, homeSwitchedRows,
  copyCardCls, copyPromptCls, cardCopiedCls, cardCopiedTxt, promptCopiedCls, promptCopiedTxt,
  copiedCalls, projHasPicker, projRows, demoHome, demoProj,
}}));
"""
    out = _run_node(tmp_path, "v520_launch_modal.cjs", script)
    assert out["homeInitVal"] == "__general__"
    assert out["homeOpts"][0] == {"value": "__general__", "text": "General New IDE Session"}
    assert any(o["value"] == "alpha-04" and o["text"].startswith("Project Alpha · alpha-04") for o in out["homeOpts"])
    assert any(o["value"] == "beta-02" and o["text"].startswith("Project Beta · beta-02") for o in out["homeOpts"])
    assert [r["k"] for r in out["homeInitRows"]] == ["Project", "Session & Branch", "Model & Mode", "Quota Pools", "Prompt"]
    assert out["homeInitRows"][0]["v"] == "General New IDE Session"
    assert out["homeInitRows"][4]["v"] == "Open a New IDE Chat"

    assert [r["k"] for r in out["homeSwitchedRows"]] == ["Project", "Session & Branch", "Model & Mode", "Quota Pools", "Prompt"]
    assert out["homeSwitchedRows"][0]["v"] == "Project Alpha"
    assert out["homeSwitchedRows"][1]["v"] == "Open a New IDE Chat · Keep Worktree OFF · feat/alpha"
    assert out["homeSwitchedRows"][2]["v"] == "Gemini 4 Hydrogen · Fast · gemini-surgeon"
    assert out["homeSwitchedRows"][3]["v"] == "Google 78% wk · Partner 91% wk · Staged Locally"
    assert out["homeSwitchedRows"][4]["v"] == "Run handoff alpha-04"

    assert out["copyCardCls"] == "v9-nav-btn"
    assert out["copyPromptCls"] == "v9-nav-btn v9-btn-primary"
    assert out["cardCopiedCls"] is True and out["cardCopiedTxt"] == "Copied"
    assert out["promptCopiedCls"] is True and out["promptCopiedTxt"] == "Copied"
    assert out["copiedCalls"][0]["label"] == "Launch card copied" and "Project: Project Alpha" in out["copiedCalls"][0]["txt"]
    assert out["copiedCalls"][1] == {"txt": "Run handoff alpha-04", "label": "Prompt copied"}

    assert out["projHasPicker"] is False
    assert [r["k"] for r in out["projRows"]] == ["Project", "Session & Branch", "Model & Mode", "Quota Pools", "Prompt"]
    assert out["projRows"][0]["v"] == "Project Alpha"
    assert "beta-02" not in json.dumps(out["projRows"])

    for demo_res in (out["demoHome"], out["demoProj"]):
        assert "<handoff_id>" not in json.dumps(demo_res)
        assert demo_res["recommended_setup"]["handoff_id"] == ""
    assert out["demoHome"]["scope_mode"] == "home"
    assert out["demoHome"]["recommended_setup"]["paste_prompt"] == "Open a New IDE Chat"
    assert out["demoProj"]["scope_mode"] == "project"
    assert out["demoProj"]["recommended_setup"]["paste_prompt"] == "Continue Project Beta in a New IDE Chat"


def test_wave5_settings_digest_and_lease_pills_node_vm(tmp_path: Path) -> None:
    """Verify Settings digest copy, [data-v9-default-max] & [data-v9-default-revisit] pill sync, and select change events."""
    script = f"""
const fs = require("fs"), vm = require("vm");
const elems = {{}}, fetchCalls = [];
function makeClassList(node) {{
  const s = new Set();
  return {{
    _s: s,
    _sync() {{ node._cls = Array.from(s).join(" "); }},
    add(c) {{ String(c || "").split(/\\s+/).filter(Boolean).forEach((x) => s.add(x)); this._sync(); }},
    remove(c) {{ String(c || "").split(/\\s+/).filter(Boolean).forEach((x) => s.delete(x)); this._sync(); }},
    toggle(c, f) {{ const on = f === undefined ? !s.has(c) : Boolean(f); if (on) s.add(c); else s.delete(c); this._sync(); }},
    contains(c) {{ return s.has(c); }},
  }};
}}
function walkNodes(rootNode, pred, acc = []) {{
  (rootNode?.children || []).forEach((ch) => {{ if (pred(ch)) acc.push(ch); walkNodes(ch, pred, acc); }});
  return acc;
}}
function matchesSel(node, sel) {{
  const mAttr = /^\\[([^=\\]]+)(?:="([^"]*)")?\\]$/.exec(sel.trim());
  if (mAttr) {{
    const v = node.getAttribute(mAttr[1]);
    return mAttr[2] === undefined ? v !== null : v === mAttr[2];
  }}
  if (sel.startsWith("#")) return node.id === sel.slice(1);
  if (sel.startsWith(".")) return node.classList.contains(sel.slice(1));
  return false;
}}
function makeNode(tag) {{
  const n = {{
    tagName: String(tag || "div").toUpperCase(), _id: "", _cls: "", _txt: "", value: "", attrs: {{}},
    dataset: {{}}, children: [], parentNode: null, _ev: {{}}, hidden: false, disabled: false, open: false,
    appendChild(c) {{
      if (!c) return c;
      c.parentNode = this; this.children.push(c);
      if (this.tagName === "SELECT" && c.tagName === "OPTION" && this.children.length === 1 && !this.value) this.value = String(c.value || "");
      return c;
    }},
    insertBefore(c, ref) {{
      if (!c) return c;
      const idx = this.children.indexOf(ref);
      c.parentNode = this;
      if (idx >= 0) this.children.splice(idx, 0, c); else this.children.push(c);
      return c;
    }},
    append(...xs) {{ xs.forEach((x) => {{ if (x && typeof x === "object") this.appendChild(x); }}); }},
    setAttribute(k, v) {{ this.attrs[k] = String(v); if (k === "id") {{ this._id = String(v); elems[this._id] = this; }} if (k === "class") this.className = String(v); }},
    getAttribute(k) {{ return k in this.attrs ? this.attrs[k] : null; }},
    removeAttribute(k) {{ delete this.attrs[k]; }},
    addEventListener(t, fn) {{ (this._ev[t] = this._ev[t] || []).push(fn); }},
    dispatchEvent(ev) {{ const e = Object.assign({{ target: this, currentTarget: this, stopPropagation() {{}}, preventDefault() {{}} }}, ev || {{}}); (this._ev[e.type] || []).forEach((f) => f(e)); }},
    querySelectorAll(sel) {{
      const parts = String(sel || "").split(",").map((s) => s.trim()).filter(Boolean);
      return walkNodes(this, (ch) => parts.some((p) => matchesSel(ch, p)));
    }},
    querySelector(sel) {{ return this.querySelectorAll(sel)[0] || null; }},
    closest() {{ return null; }}, contains(o) {{ return o === this || walkNodes(this, (c) => c === o).length > 0; }},
    focus() {{}}, scrollIntoView() {{}},
  }};
  n.classList = makeClassList(n);
  Object.defineProperty(n, "id", {{ get() {{ return this._id; }}, set(v) {{ this._id = String(v || ""); if (this._id) elems[this._id] = this; this.attrs.id = this._id; }} }});
  Object.defineProperty(n, "className", {{ get() {{ return this._cls; }}, set(v) {{ this.classList._s.clear(); this.classList.add(v); }} }});
  Object.defineProperty(n, "textContent", {{ get() {{ return this._txt + this.children.map((c) => c.textContent).join(" "); }}, set(v) {{ this._txt = String(v ?? ""); this.children = []; }} }});
  if (n.tagName === "SELECT") {{
    Object.defineProperty(n, "options", {{ get() {{ return n.children.filter((c) => c.tagName === "OPTION"); }} }});
    Object.defineProperty(n, "selectedIndex", {{ get() {{ return Math.max(0, n.options.findIndex((o) => String(o.value) === String(n.value))); }} }});
  }}
  return n;
}}
const reg = (id, tag = "div", parent = null) => {{ const el = makeNode(tag); el.id = id; if (parent) parent.appendChild(el); return el; }};
const dlg = reg("v9SettingsDialog", "dialog");
dlg.showModal = () => {{ dlg.open = true; }};
dlg.close = () => {{ dlg.open = false; }};
reg("v9SettingsBtn", "button");
reg("v9SettingsCloseBtn", "button", dlg);
reg("v9SettingsTablist", "div", dlg);
const body = reg("v9SettingsBody", "div", dlg); body.className = "v9-settings-body";
const pApp = reg("v9SettingsPanelAppearance", "div", body);
const pSec = reg("v9SettingsPanelSecurity", "div", body);
const pkMount = reg("v9SettingsPasskeysMount", "section", pSec); pkMount.className = "v9-settings-section hidden";
reg("v9SecurityLockedHint", "div", pSec);
const pNotif = reg("v9SettingsPanelNotifications", "div", body);
const pBud = reg("v9SettingsPanelBudget", "div", body);
reg("v9SettingsBudgetForm", "form", pBud);
reg("v9SettingsLimit5h", "input", pBud);
reg("v9SettingsLimit7d", "input", pBud);
reg("v9SettingsDigestMount", "section", pBud);
reg("v9SettingsUpdateCheck", "input", pBud);
reg("v9SettingsUpdateStatus", "span", pBud);

let leaseState = {{ max_duration_hours: 4, revisit_seconds: 3600 }};
const ctx = {{
  Set, Map, Array, Object, String, Number, Boolean, JSON, Math, Date, RegExp, Promise, WeakMap, WeakSet,
  setTimeout, clearTimeout, setInterval: () => 0, clearInterval() {{}},
  CustomEvent: function(n, o) {{ return {{ type: n, detail: o && o.detail }}; }},
  Headers: function(init) {{ return Object.assign({{}}, init || {{}}); }},
  location: {{ pathname: "/web", hostname: "localhost" }},
  document: {{
    readyState: "complete",
    documentElement: {{ getAttribute: () => "maritime", setAttribute() {{}}, dataset: {{}} }},
    createElement: (t) => makeNode(t),
    getElementById: (id) => elems[id] || null,
    querySelector: (sel) => (sel.includes("v9SettingsPanelSecurity") ? pSec : null),
    querySelectorAll: (sel) => dlg.querySelectorAll(sel),
    addEventListener() {{}}, dispatchEvent() {{}},
  }},
  localStorage: {{ getItem: () => null, setItem() {{}}, removeItem() {{}} }},
  fetch: async (url, init) => {{
    const method = (init && init.method) || "GET";
    const bodyObj = init && init.body ? JSON.parse(init.body) : null;
    fetchCalls.push({{ url, method, body: bodyObj }});
    if (url.includes("/web/api/leases/defaults")) {{
      leaseState = {{ max_duration_hours: bodyObj.max_duration_hours, revisit_seconds: bodyObj.revisit_seconds }};
      return {{ ok: true, status: 200, json: async () => ({{ ok: true, allowed_hours: [1, 2, 4, 8, 12], allowed_revisit_seconds: [900, 1800, 3600, 7200, 14400], default_max_hours: leaseState.max_duration_hours, default_revisit_seconds: leaseState.revisit_seconds }}) }};
    }}
    if (url.includes("/web/api/leases")) {{
      return {{ ok: true, status: 200, json: async () => ({{ leases: [], allowed_hours: [1, 2, 4, 8, 12], allowed_revisit_seconds: [900, 1800, 3600, 7200, 14400], default_max_hours: leaseState.max_duration_hours, default_revisit_seconds: leaseState.revisit_seconds }}) }};
    }}
    if (url.includes("/web/api/auth/passkeys")) return {{ ok: true, status: 200, json: async () => ({{ passkeys: [] }}) }};
    if (url.includes("/web/api/digest")) return {{ ok: true, status: 200, json: async () => ({{ cadence_hours: 12, last_status: "never" }}) }};
    return {{ ok: true, status: 200, json: async () => ({{}}) }};
  }},
  addEventListener() {{}}, removeEventListener() {{}}, dispatchEvent() {{}},
}};
ctx.window = ctx.globalThis = ctx;
ctx.AgyV9 = ctx.V9 = {{
  state: {{ demoMode: false, sessionUnlocked: true, bundle: {{ projects: [{{ project_id: "proj-alpha", project_name: "Project Alpha" }}], api_digest: {{ cadence_hours: 12, last_status: "never" }} }} }},
  isLiveAuthenticated: () => true,
  apiFetch: async (url, init) => (await ctx.fetch(url, init)).json(),
  showToast() {{}},
}};

vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_lease_ui.js"))}, "utf8"), ctx);
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_passkeys.js"))}, "utf8"), ctx);
vm.runInNewContext(fs.readFileSync({json.dumps(str(V9_DIR / "v9_settings.js"))}, "utf8"), ctx);

(async () => {{
  ctx.AgyV9.Settings.openDialog("budget");
  const digestText = elems.v9SettingsDigestMount.textContent;
  const digestHidden = Boolean(elems.v9SettingsDigestMount.hidden);
  const digestCalls = fetchCalls.filter((c) => c.url.includes("/web/api/digest")).length;
  await ctx.AgyV9.Passkeys.syncSettingsSection();
  const row = elems.v9LeaseDefaultsRow;
  const maxSel = elems.v9LeaseDefaultMaxSelect;
  const revSel = elems.v9LeaseDefaultRevisitSelect;
  const maxPills = row.querySelectorAll("[data-v9-default-max]").map((b) => ({{ val: b.getAttribute("data-v9-default-max"), label: b.textContent.trim(), pressed: b.getAttribute("aria-pressed") }}));
  const revPills = row.querySelectorAll("[data-v9-default-revisit]").map((b) => ({{ val: b.getAttribute("data-v9-default-revisit"), label: b.textContent.trim(), pressed: b.getAttribute("aria-pressed") }}));

  row.querySelector('[data-v9-default-max="8"]').dispatchEvent({{ type: "click" }});
  await new Promise((r) => setTimeout(r, 10));
  const afterMaxPill = {{ selVal: maxSel.value, selHidden: maxSel.classList.contains("hidden"), active8: row.querySelector('[data-v9-default-max="8"]').getAttribute("aria-pressed") }};

  row.querySelector('[data-v9-default-revisit="14400"]').dispatchEvent({{ type: "click" }});
  await new Promise((r) => setTimeout(r, 10));
  const afterRevPill = {{ selVal: revSel.value, selHidden: revSel.classList.contains("hidden"), active4h: row.querySelector('[data-v9-default-revisit="14400"]').getAttribute("aria-pressed") }};

  maxSel.value = "2";
  maxSel.dispatchEvent({{ type: "change" }});
  await new Promise((r) => setTimeout(r, 10));
  const afterProgMax = {{ selVal: maxSel.value, active2h: row.querySelector('[data-v9-default-max="2"]').getAttribute("aria-pressed"), active8h: row.querySelector('[data-v9-default-max="8"]').getAttribute("aria-pressed") }};

  revSel.value = "7200";
  revSel.dispatchEvent({{ type: "change" }});
  await new Promise((r) => setTimeout(r, 10));
  const afterProgRev = {{ selVal: revSel.value, active2h: row.querySelector('[data-v9-default-revisit="7200"]').getAttribute("aria-pressed"), active4h: row.querySelector('[data-v9-default-revisit="14400"]').getAttribute("aria-pressed") }};

  console.log(JSON.stringify({{
    digestText, digestHidden, digestCalls, maxPills, revPills, afterMaxPill, afterRevPill, afterProgMax, afterProgRev,
    defaultsPosts: fetchCalls.filter((c) => c.url.includes("/web/api/leases/defaults")).map((c) => c.body),
  }}));
}})();
"""
    out = _run_node(tmp_path, "v520_settings_leases.cjs", script)
    assert out["digestText"] == ""
    assert out["digestHidden"] is True
    assert out["digestCalls"] == 0

    assert [(p["val"], p["label"]) for p in out["maxPills"]] == [("2", "2h"), ("4", "4h"), ("8", "8h")]
    assert [(p["val"], p["label"]) for p in out["revPills"]] == [("3600", "1h"), ("7200", "2h"), ("14400", "4h")]
    assert out["afterMaxPill"] == {"selVal": "8", "selHidden": True, "active8": "true"}
    assert out["afterRevPill"] == {"selVal": "14400", "selHidden": True, "active4h": "true"}
    assert out["afterProgMax"] == {"selVal": "2", "active2h": "true", "active8h": "false"}
    assert out["afterProgRev"] == {"selVal": "7200", "active2h": "true", "active4h": "false"}
    assert out["defaultsPosts"] == [
        {"max_duration_hours": 8, "revisit_seconds": 3600},
        {"max_duration_hours": 8, "revisit_seconds": 14400},
        {"max_duration_hours": 2, "revisit_seconds": 14400},
        {"max_duration_hours": 2, "revisit_seconds": 7200},
    ]


def test_wave5_static_parity_css_contracts_and_line_budgets() -> None:
    """Verify #v9ProfileDrawerCloseBtn SVG parity, v9_settings.css contracts, 0 !important, and <=500L budgets."""
    index_html = (V9_DIR / "index.html").read_text(encoding="utf-8")
    m_launch = re.search(r'<button[^>]*id="v9LaunchCardCloseBtn"[^>]*>(.*?)</button>', index_html, re.DOTALL)
    m_drawer = re.search(r'<button[^>]*id="v9ProfileDrawerCloseBtn"[^>]*>(.*?)</button>', index_html, re.DOTALL)
    assert m_launch and m_drawer
    assert "<svg" in m_drawer.group(1) and "<span>Close</span>" in m_drawer.group(1)
    assert m_drawer.group(1) == m_launch.group(1)
    assert "v9SettingsDigestMount" not in index_html

    settings_js = (V9_DIR / "v9_settings.js").read_text(encoding="utf-8")
    assert "skips at $0.00 when idle" not in settings_js
    assert "skips at $0.00 when idle" not in index_html

    settings_css = (V9_DIR / "v9_settings.css").read_text(encoding="utf-8")
    assert "600px" in settings_css
    assert "scrollbar-gutter: stable" in settings_css
    assert re.search(r"\.v9-settings-budget-grid\s*\{[^}]*align-items:\s*end", settings_css, re.DOTALL)

    wave5_files = (
        "web/v9/v9_launch_modal.js", "web/v9/v9_quota_cards.js", "web/v9/v9_demo_quota.js",
        "web/v9/v9_settings.js", "web/v9/v9_lease_ui.js", "web/v9/v9_passkeys.js",
        "web/v9/v9_settings.css", "web/v9/v9_passkeys.css", "web/v9/v9_notifications.css", "web/v9/v9_quota_cards.css",
        "src/agy_nexus/run_advisor_scope.py", "src/agy_nexus/handoff_queue.py", "src/agy_nexus/session_tree.py",
        "src/agy_nexus/stats_budget_views.py", "src/agy_nexus/run_advisor.py", "src/agy_nexus/stats.py",
        "src/agy_nexus/digest_llm.py",
    )
    for rel in wave5_files:
        txt = (REPO_ROOT / rel).read_text(encoding="utf-8")
        lines = len(txt.splitlines())
        assert lines <= 500, f"{rel} exceeds 500 lines ({lines})"
        if rel.endswith(".css"):
            assert "!important" not in txt, f"!important found in {rel}"
