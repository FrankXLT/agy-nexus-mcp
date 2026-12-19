#!/usr/bin/env python3
"""
Tests for W3-A1: `agy_nexus.image_pins` 0600 atomic optional-text image pin store.
"""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import json
import math
from pathlib import Path
import stat
import sys

import pytest

ROOT_DIR = Path(__file__).resolve().parents[1]
SRC_DIR = ROOT_DIR / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

import agy_nexus.config as cfg  # noqa: E402
import agy_nexus.image_pins as image_pins  # noqa: E402


@pytest.fixture
def brain_root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    root = tmp_path / "brain"
    root.mkdir(parents=True, exist_ok=True)
    monkeypatch.setattr(cfg, "AGY_BRAIN_DIR", root)
    return root


def _mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_dynamic_brain_dir_permissions_and_lock_artifacts(brain_root: Path) -> None:
    cid = "conv-w3a1-01"
    res = image_pins.add_image_pin(cid, f"brain:{cid}", "scratch/uploads_1/01_ui.png", 25.0, 75.0)
    assert res["ok"] is True

    scratch_dir = brain_root / cid / "scratch"
    pins_file = scratch_dir / "image_pins.json"
    lock_file = scratch_dir / ".image_pins.lock"
    notes_file = scratch_dir / "image_pins_notes.md"

    assert _mode(scratch_dir) == 0o700
    assert _mode(pins_file) == 0o600
    assert _mode(lock_file) == 0o600
    assert _mode(notes_file) == 0o600

    loaded = json.loads(pins_file.read_text(encoding="utf-8"))
    key = f"brain:{cid}::scratch/uploads_1/01_ui.png"
    assert key in loaded["images"]
    entry = loaded["images"][key]
    assert entry["companion_note"] == ""
    assert len(entry["pins"]) == 1
    assert entry["pins"][0]["note"] == ""


def test_optional_text_add_update_clear_and_renumber(brain_root: Path) -> None:
    cid = "conv-w3a1-02"
    scope = f"brain:{cid}"
    rel = "shots/dashboard.png"

    p1 = image_pins.add_image_pin(cid, scope, rel, 10.126, 20.444)["pin"]
    p2 = image_pins.add_image_pin(cid, scope, rel, 50, 60, "Check badge")["pin"]
    p3 = image_pins.add_image_pin(cid, scope, rel, 90, 95, pin_id="custom_pin_3")["pin"]

    assert (p1["num"], p1["x_pct"], p1["y_pct"], p1["note"]) == (1, 10.13, 20.44, "")
    assert (p2["num"], p2["note"]) == (2, "Check badge")
    assert (p3["num"], p3["id"]) == (3, "custom_pin_3")

    # Move p2 without passing note -> preserves existing note
    moved = image_pins.update_image_pin(cid, scope, rel, p2["id"], x_pct=55.5, y_pct=66.6)["pin"]
    assert (moved["x_pct"], moved["y_pct"], moved["note"]) == (55.5, 66.6, "Check badge")

    # Clear p2 note explicitly
    cleared = image_pins.update_image_pin(cid, scope, rel, p2["id"], note="")["pin"]
    assert cleared["note"] == ""

    # Delete #1 -> #2 becomes #1 and #3 becomes #2 cleanly without gaps
    del_res = image_pins.delete_image_pin(cid, scope, rel, p1["id"])
    assert del_res["ok"] is True
    remaining = del_res["image"]["pins"]
    assert [(p["id"], p["num"]) for p in remaining] == [(p2["id"], 1), ("custom_pin_3", 2)]


def test_coordinate_clamping_and_invalid_numeric_rejection(brain_root: Path) -> None:
    cid = "conv-w3a1-03"
    scope = "repo:demo-app"
    rel = "docs/layout.png"

    clamped = image_pins.add_image_pin(cid, scope, rel, -15.5, 142.899)["pin"]
    assert (clamped["x_pct"], clamped["y_pct"]) == (0.0, 100.0)

    neg_zero = image_pins.add_image_pin(cid, scope, rel, -0.0, 0.001)["pin"]
    assert str(neg_zero["x_pct"]) == "0.0"
    assert neg_zero["y_pct"] == 0.0

    for bad_x, bad_y in [
        (float("nan"), 10.0),
        (10.0, float("inf")),
        (float("-inf"), 10.0),
        ("not-a-num", 10.0),
        (True, 10.0),
        (10.0, False),
        (None, 10.0),
    ]:
        with pytest.raises(ValueError):
            image_pins.add_image_pin(cid, scope, rel, bad_x, bad_y)  # type: ignore[arg-type]


def test_max_50_pins_cap_and_note_length_and_nxl_scrubbing(brain_root: Path) -> None:
    cid = "conv-w3a1-04"
    scope = f"brain:{cid}"
    rel = "shots/dense.png"

    for i in range(50):
        out = image_pins.add_image_pin(cid, scope, rel, i, i)
        assert out["pin"]["num"] == i + 1

    with pytest.raises(ValueError, match="50"):
        image_pins.add_image_pin(cid, scope, rel, 50, 50)

    first_id = image_pins.get_image_pin_summary(cid, scope, rel)["pins"][0]["id"]
    image_pins.delete_image_pin(cid, scope, rel, first_id)

    secret_token = "nxl_AbCdEfGh1234567890xyZ"
    long_note = f"Leak {secret_token} " + ("x" * 700)
    added = image_pins.add_image_pin(cid, scope, rel, 12, 34, note=long_note)["pin"]
    assert secret_token not in added["note"]
    assert "[REDACTED_LEASE_TOKEN]" in added["note"]
    assert len(added["note"]) == 500


def test_path_traversal_scope_and_sensitive_filename_guards(brain_root: Path) -> None:
    for bad_cid in ("", "../escape", "a/b", "a\\b", "..", "   "):
        with pytest.raises(ValueError):
            image_pins.add_image_pin(bad_cid, "repo:app", "shot.png", 10, 10)

    for bad_scope in ("", "other:app", "brain:../evil", "repo:..", "repo:a/b", "repo:.env", "repo:x\x00y"):
        with pytest.raises(ValueError):
            image_pins.add_image_pin("conv-ok-1", bad_scope, "shot.png", 10, 10)

    for bad_rel in (
        "",
        "/",
        "shots/",
        "../secret.png",
        "a/../b.png",
        "a\\..\\b.png",
        "bad\x00name.png",
        ".env",
        "sub/.env/shot.png",
        "config.json",
        "nested/secrets.env",
        "credentials.json",
    ):
        with pytest.raises(ValueError):
            image_pins.add_image_pin("conv-ok-1", "repo:app", bad_rel, 10, 10)

    # Leading slash and backslashes canonicalize to the same key
    image_pins.add_image_pin("conv-ok-1", "repo:app", "\\assets\\ui\\hero.png", 10, 20)
    summary = image_pins.get_image_pin_summary("conv-ok-1", "repo:app", "/assets/ui/hero.png")
    assert summary["key"] == "repo:app::assets/ui/hero.png"
    assert summary["pin_count"] == 1


def test_companion_note_markdown_sync_and_stale_cleanup(brain_root: Path) -> None:
    cid = "conv-w3a1-05"
    scope = f"brain:{cid}"
    rel = "scratch/uploads_1/01_screen.png"
    notes_file = brain_root / cid / "scratch" / "image_pins_notes.md"

    secret_token = "nxl_TestSecretToken12345678"
    comp_res = image_pins.set_image_companion_note(
        cid, scope, rel, f"Inspect {secret_token} " + ("a" * 4500)
    )
    assert comp_res["notes_md_written"] is True
    assert len(comp_res["companion_note"]) == 4000
    assert secret_token not in comp_res["companion_note"]
    assert "[REDACTED_LEASE_TOKEN]" in comp_res["companion_note"]
    assert notes_file.is_file() and _mode(notes_file) == 0o600
    md_text = notes_file.read_text(encoding="utf-8")
    assert "Companion Note" in md_text
    assert secret_token not in md_text

    # Add a pin then clear companion note -> markdown remains because pin exists
    pin_id = image_pins.add_image_pin(cid, scope, rel, 42, 18)["pin"]["id"]
    image_pins.set_image_companion_note(cid, scope, rel, "")
    assert notes_file.is_file()
    assert "(no note)" in notes_file.read_text(encoding="utf-8")

    # Delete the last pin -> no pins/notes remain, so stale markdown is removed
    image_pins.delete_image_pin(cid, scope, rel, pin_id)
    assert not notes_file.exists()


def test_compact_wire_summary_session_index_and_read_isolation(brain_root: Path) -> None:
    cid = "conv-w3a1-06"
    # Read-only lookup on fresh session must NOT create scratch directory
    empty_summary = image_pins.get_image_pin_summary(cid, f"brain:{cid}", "shots/none.png")
    empty_index = image_pins.build_session_pins_index(cid)
    assert empty_summary["pin_count"] == 0
    assert "companion_note" not in empty_summary
    assert empty_index == {"conv_id": cid, "image_count": 0, "total_pins": 0, "images": {}}
    assert not (brain_root / cid).exists()

    # Populate two images: one with textless pin, one with note + companion note
    image_pins.add_image_pin(cid, f"brain:{cid}", "shots/a.png", 20, 30)
    image_pins.add_image_pin(cid, "repo:web-ui", "public/b.png", 40, 50, "Align icon")
    image_pins.set_image_companion_note(cid, "repo:web-ui", "public/b.png", "Mobile viewport")

    sum_a = image_pins.get_image_pin_summary(cid, f"brain:{cid}", "shots/a.png")
    assert "companion_note" not in sum_a
    assert "note" not in sum_a["pins"][0]

    idx = image_pins.build_session_pins_index(cid)
    assert idx["image_count"] == 2
    assert idx["total_pins"] == 2
    assert idx["images"][f"brain:{cid}::shots/a.png"]["pin_count"] == 1
    assert idx["images"]["repo:web-ui::public/b.png"]["companion_note"] == "Mobile viewport"
    assert idx["images"]["repo:web-ui::public/b.png"]["pins"][0]["note"] == "Align icon"


def test_symlink_refusal_corrupt_recovery_and_concurrent_writes(brain_root: Path) -> None:
    cid = "conv-w3a1-07"
    scope = f"brain:{cid}"
    rel = "shots/concurrent.png"

    # Concurrent threads adding 20 pins
    def _worker(i: int) -> str:
        return image_pins.add_image_pin(cid, scope, rel, i * 3, i * 4, f"p{i}")["pin"]["id"]

    with ThreadPoolExecutor(max_workers=6) as pool:
        ids = list(pool.map(_worker, range(20)))
    assert len(set(ids)) == 20
    summary = image_pins.get_image_pin_summary(cid, scope, rel)
    assert summary["pin_count"] == 20
    assert [p["num"] for p in summary["pins"]] == list(range(1, 21))

    # Corrupt JSON recovery creates backup and recovers cleanly
    scratch = brain_root / cid / "scratch"
    pins_file = scratch / "image_pins.json"
    pins_file.write_text("{corrupt json", encoding="utf-8")
    after_corrupt = image_pins.add_image_pin(cid, scope, rel, 5, 5)
    assert after_corrupt["pin"]["num"] == 1
    assert list(scratch.glob("image_pins.corrupt.*.json"))

    # Symlink refusal on image_pins.json
    pins_file.unlink()
    target = brain_root / "outside.json"
    target.write_text("{}", encoding="utf-8")
    pins_file.symlink_to(target)
    with pytest.raises(image_pins.ImagePinStoreError):
        image_pins.add_image_pin(cid, scope, rel, 1, 1)


def _asgi_call(
    path: str, method: str = "GET", raw_qs: str = "", headers: list[tuple[bytes, bytes]] | None = None, body: bytes = b""
) -> tuple[bool, int, dict[str, Any]]:
    import asyncio
    from agy_nexus import web_routes

    sent: list[dict[str, Any]] = []
    done = False

    async def _receive() -> dict[str, Any]:
        nonlocal done
        if not done:
            done = True
            return {"type": "http.request", "body": body, "more_body": False}
        return {"type": "http.disconnect"}

    async def _send(msg: dict[str, Any]) -> None:
        sent.append(msg)

    scope = {"type": "http", "method": method, "path": path, "headers": headers or [], "client": ("127.0.0.1", 50000)}
    handled = asyncio.run(web_routes.handle_web_request(scope, _receive, _send, ROOT_DIR / "web", path, method, headers or [], raw_qs=raw_qs))
    start = next((m for m in sent if m.get("type") == "http.response.start"), {})
    raw_out = b"".join(m.get("body", b"") for m in sent if m.get("type") == "http.response.body")
    return handled, int(start.get("status", 0)), (json.loads(raw_out.decode("utf-8")) if raw_out else {})


def _encode_multipart(fields: list[tuple[str, str]], files: list[tuple[str, str, bytes, str]]) -> tuple[bytes, str]:
    b = "----agyBoundary500"
    parts: list[bytes] = []
    for k, v in fields:
        parts.append(f"--{b}\r\nContent-Disposition: form-data; name=\"{k}\"\r\n\r\n{v}\r\n".encode("utf-8"))
    for fname, content, ctype in [(f[1], f[2], f[3]) for f in files]:
        parts.append(
            f"--{b}\r\nContent-Disposition: form-data; name=\"files\"; filename=\"{fname}\"\r\nContent-Type: {ctype}\r\n\r\n".encode("utf-8")
            + content + b"\r\n"
        )
    parts.append(f"--{b}--\r\n".encode("utf-8"))
    return b"".join(parts), f"multipart/form-data; boundary={b}"


def test_asgi_pins_crud_and_bucket_hydration(brain_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import agy_nexus.bucket_api as bucket_api

    cid = "conv-asgi-pins-1"
    scope = f"brain:{cid}"
    rel = "shots/ui.png"
    img = brain_root / cid / "shots" / "ui.png"
    img.parent.mkdir(parents=True, exist_ok=True)
    img.write_bytes(b"\x89PNG\r\n\x1a\n" + b"0" * 16)

    monkeypatch.setattr(bucket_api, "AGY_BRAIN_DIR", brain_root)
    monkeypatch.setattr(bucket_api, "AGY_DB_FILE", brain_root / "missing.db")
    monkeypatch.setattr(bucket_api, "authorize_web_request", lambda *a, **kw: {"method": "recovery_password"})
    monkeypatch.setattr(bucket_api, "SESSION_STATE", {
        "active_contexts": {cid: {"workspace": "", "project_name": "DemoProj", "title": "Pin Demo"}},
        "session_project_map": {}, "session_workspace_map": {}, "session_project_name_map": {}, "session_title_map": {},
    })

    url = f"/web/api/sessions/{cid}/pins"
    h1, s1, d1 = _asgi_call(url, "POST", body=json.dumps({"action": "add", "scope": scope, "rel_path": rel, "x_pct": 12.5, "y_pct": 34.5}).encode())
    h2, s2, d2 = _asgi_call(url, "POST", body=json.dumps({"action": "add", "scope": scope, "rel_path": rel, "x_pct": 70, "y_pct": 80, "note": "Button"}).encode())
    assert (h1, s1, d1["ok"], d1["pin"]["num"], d1["pin"]["note"]) == (True, 200, True, 1, "")
    assert (h2, s2, d2["ok"], d2["pin"]["num"], d2["pin"]["note"]) == (True, 200, True, 2, "Button")

    p1_id = d1["pin"]["id"]
    _, s3, d3 = _asgi_call(url, "POST", body=json.dumps({"action": "update", "scope": scope, "rel_path": rel, "pin_id": p1_id, "x_pct": 15.0, "y_pct": 40.0}).encode())
    _, s4, d4 = _asgi_call(url, "POST", body=json.dumps({"action": "companion_note", "scope": scope, "rel_path": rel, "companion_note": "Check spacing"}).encode())
    assert (s3, d3["pin"]["x_pct"], d3["pin"]["y_pct"]) == (200, 15.0, 40.0)
    assert (s4, d4["companion_note"]) == (200, "Check spacing")

    _, sg, dg = _asgi_call(url, "GET", raw_qs=f"scope={scope}&rel_path={rel}")
    assert (sg, dg["pin_count"], dg["companion_note"], len(dg["pins"])) == (200, 2, "Check spacing", 2)

    _, sb, db = _asgi_call(f"/web/api/sessions/{cid}/bucket", "GET")
    assert sb == 200
    vis = next(v for v in db["visual_artifacts"] if v["rel_path"] == rel)
    assert (vis["pin_count"], vis["companion_note"], len(vis["pins"])) == (2, "Check spacing", 2)

    _, sd, dd = _asgi_call(url, "DELETE", raw_qs=f"scope={scope}&rel_path={rel}&pin_id={p1_id}")
    assert (sd, dd["ok"], len(dd["image"]["pins"]), dd["image"]["pins"][0]["num"]) == (200, True, 1, 1)


def test_asgi_workspaces_upload_auto_explicit_sensitive_and_limit(brain_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import agy_nexus.retirement as retirement
    import agy_nexus.session_tree as session_tree
    import agy_nexus.uploads as uploads

    monkeypatch.setattr(uploads, "AGY_BRAIN_DIR", brain_root)
    monkeypatch.setattr(uploads, "authorize_web_request", lambda *a, **kw: {"method": "recovery_password"})
    monkeypatch.setattr(retirement, "is_session_retired", lambda *a, **kw: False)
    monkeypatch.setattr(session_tree, "build_project_session_tree", lambda **kw: {
        "projects": [{
            "project_id": "proj-alpha", "project_slug": "alpha-app", "project_name": "Alpha App",
            "sessions": [
                {"conversation_id": "sess-old", "last_updated_ts": 100.0},
                {"conversation_id": "sess-new", "last_updated_ts": 200.0},
            ],
        }]
    })

    b1, ct1 = _encode_multipart([("project_slug", "alpha-app"), ("session_id", "auto"), ("label", "r1")], [("files", "shot.png", b"png1", "image/png")])
    h1, s1, d1 = _asgi_call("/web/api/workspaces/upload", "POST", headers=[(b"content-type", ct1.encode())], body=b1)
    assert (h1, s1, d1["ok"], d1["conversation_id"]) == (True, 200, True, "sess-new")

    b2, ct2 = _encode_multipart([("project_slug", "alpha-app"), ("session_id", "sess-old")], [("files", "old.png", b"png2", "image/png")])
    h2, s2, d2 = _asgi_call("/web/api/workspaces/upload", "POST", headers=[(b"content-type", ct2.encode())], body=b2)
    assert (h2, s2, d2["ok"], d2["conversation_id"]) == (True, 200, True, "sess-old")

    b_env, ct_env = _encode_multipart([("project_slug", "alpha-app"), ("session_id", "auto")], [("files", ".env", b"KEY=1", "text/plain")])
    _, s_env, d_env = _asgi_call("/web/api/workspaces/upload", "POST", headers=[(b"content-type", ct_env.encode())], body=b_env)
    assert s_env == 400 and d_env["ok"] is False

    many = [("files", f"img_{i:02d}.png", b"x", "image/png") for i in range(31)]
    b_max, ct_max = _encode_multipart([("project_slug", "alpha-app"), ("session_id", "auto")], many)
    _, s_max, d_max = _asgi_call("/web/api/workspaces/upload", "POST", headers=[(b"content-type", ct_max.encode())], body=b_max)
    assert (s_max == 400 and d_max["ok"] is False) or (s_max == 200 and d_max.get("file_count", 99) <= 30)


def _build_pins_vm_harness(v9_dir: Path) -> str:
    return f"""
const assert = require("assert"), fs = require("fs"), vm = require("vm"), allNodes = [];
function matchOne(el, tok) {{
  if (tok.startsWith("#")) return el.id === tok.slice(1);
  const mA = tok.match(/^\\[([\\w-]+)="([^"]*)"\\]$/); if (mA) return el.getAttribute(mA[1]) === mA[2];
  const cls = tok.split(".").filter(Boolean); return cls.length && cls.every((c) => el.classList.contains(c));
}}
function matchSel(el, sel) {{
  return sel.split(",").map((s) => s.trim()).some((part) => {{
    const chain = part.split(/\\s+/).filter(Boolean);
    if (!chain.length || !matchOne(el, chain[chain.length - 1])) return false;
    let cur = el.parentElement;
    for (let i = chain.length - 2; i >= 0; i -= 1) {{
      while (cur && !matchOne(cur, chain[i])) cur = cur.parentElement;
      if (!cur) return false; cur = cur.parentElement;
    }}
    return true;
  }});
}}
function mkNode(tag, id = "") {{
  const cls = new Set(), attrs = {{}}, ls = {{}}, kids = []; if (id) attrs.id = id;
  const setCls = (v) => {{ cls.clear(); String(v || "").split(/\\s+/).filter(Boolean).forEach((c) => cls.add(c)); }};
  const el = {{
    tagName: tag.toUpperCase(), id, style: {{}}, dataset: {{}}, value: "", textContent: "", parentElement: null, children: kids,
    get firstChild() {{ return kids[0] || null; }},
    get className() {{ return Array.from(cls).join(" "); }}, set className(v) {{ setCls(v); }},
    classList: {{ add: (...c) => c.forEach((x) => cls.add(x)), remove: (...c) => c.forEach((x) => cls.delete(x)), toggle: (c, f) => (f === undefined ? (cls.has(c) ? cls.delete(c) : cls.add(c)) : (f ? cls.add(c) : cls.delete(c))), contains: (c) => cls.has(c) }},
    setAttribute: (k, v) => {{ attrs[k] = String(v); if (k === "id") el.id = String(v); if (k === "class") setCls(v); }},
    getAttribute: (k) => (k === "class" ? Array.from(cls).join(" ") : (attrs[k] ?? null)),
    appendChild: (c) => {{ c.parentElement = el; kids.push(c); return c; }}, append: (...xs) => xs.forEach((x) => el.appendChild(x)),
    removeChild: (c) => {{ const i = kids.indexOf(c); if (i >= 0) {{ kids.splice(i, 1); c.parentElement = null; }} return c; }},
    remove: () => {{ el.parentElement?.removeChild(el); }}, insertAdjacentElement: (_p, c) => {{ el.parentElement?.appendChild(c); return c; }},
    contains: (t) => el === t || kids.some((k) => k.contains(t)),
    closest: (s) => (matchSel(el, s) ? el : (el.parentElement ? el.parentElement.closest(s) : null)),
    querySelector: (s) => el.querySelectorAll(s)[0] || null,
    querySelectorAll: (s) => {{ const out = []; const walk = (n) => n.children.forEach((k) => {{ if (matchSel(k, s)) out.push(k); walk(k); }}); walk(el); return out; }},
    addEventListener: (ev, fn) => {{ (ls[ev] = ls[ev] || []).push(fn); }}, removeEventListener: (ev, fn) => {{ ls[ev] = (ls[ev] || []).filter((f) => f !== fn); }},
    dispatchEvent: (e) => {{ e.target = e.target || el; (ls[e.type] || []).slice().forEach((fn) => fn(e)); }},
    focus: () => {{ ctx.document.activeElement = el; }}, getBoundingClientRect: () => ({{ left: 100, top: 50, width: 200, height: 100 }}),
  }};
  allNodes.push(el); return el;
}}
const body = mkNode("body", "body"), root = mkNode("div", "root"); body.appendChild(root);
const stageEl = mkNode("div", "v9LbStage"), lbBody = mkNode("div", "v9LbBody"), lbMeta = mkNode("div", "v9LbMeta");
const canvasEl = mkNode("div"), imgEl = mkNode("img", "v9LbImg"), overlayEl = mkNode("div");
canvasEl.classList.add("v9-pin-canvas"); imgEl.classList.add("v9-pin-img"); overlayEl.classList.add("v9-pin-overlay");
canvasEl.append(imgEl, overlayEl); stageEl.appendChild(canvasEl); lbBody.append(lbMeta, stageEl); root.appendChild(lbBody);
const galGrid = mkNode("div", "v9GalGrid"), repoGrid = mkNode("div", "v9RepoAssetsGrid"), galBar = mkNode("div", "v9GalToolbar");
root.append(galGrid, repoGrid, galBar);
const ctx = {{
  console, Math, Date, Number, String, Array, Object, Boolean, Set, Map, JSON, RegExp, URLSearchParams, Promise, setTimeout, clearTimeout,
  innerWidth: 1440, location: {{ search: "", hash: "#workspace", pathname: "/web", hostname: "localhost" }}, history: {{ replaceState: () => {{}} }},
  localStorage: {{ getItem: () => null, setItem: () => {{}}, removeItem: () => {{}} }}, sessionStorage: {{ getItem: () => null, setItem: () => {{}}, removeItem: () => {{}} }},
  matchMedia: () => ({{ matches: false }}),
  document: {{ documentElement: {{ dataset: {{ theme: "white" }} }}, activeElement: null, createElement: (t) => mkNode(t), createTextNode: () => mkNode("#text"), getElementById: (id) => allNodes.find((n) => n.id === id) || null, querySelector: (s) => root.querySelector(s), querySelectorAll: (s) => root.querySelectorAll(s), addEventListener: (ev, fn) => root.addEventListener(ev, fn), removeEventListener: (ev, fn) => root.removeEventListener(ev, fn), dispatchEvent: (e) => root.dispatchEvent(e) }},
}};
ctx.window = ctx.globalThis = ctx;
["v9_state.js", "v9_gallery.js", "v9_lightbox_pins.js"].forEach((f) => vm.runInNewContext(fs.readFileSync({json.dumps(str(v9_dir))} + "/" + f, "utf8"), ctx));
"""


def test_node_vm_lightbox_pins_and_gallery_sync(tmp_path: Path) -> None:
    import subprocess

    script = _build_pins_vm_harness(ROOT_DIR / "web" / "v9") + """
const V9 = ctx.AgyV9; V9.state.demoMode = true;
const item = { name: "shot.png", scope: "brain:c1", rel_path: "shots/shot.png", signed_url: "/web/media/x/shot.png", size: 123 };
const card = mkNode("article"); card.classList.add("v9-gal-card"); card.setAttribute("data-idx", "0");
const badge = mkNode("span"); badge.classList.add("v9-gal-pin-badge", "hidden");
card.appendChild(badge);
V9.Gallery.renderBucketGallery({ repo_slug: "r", visual_artifacts: [item], repo_visual_assets: [] });
galGrid.children.length = 0; galGrid.appendChild(card);

V9.LightboxPins.mount({ mode: "single", item, stageEl, bodyEl: lbBody, metaEl: lbMeta, canvasEl, imgEl, overlayEl });
const tap = (x, y) => {
  canvasEl.dispatchEvent({ type: "pointerdown", button: 0, pointerId: 1, clientX: x, clientY: y, target: imgEl });
  canvasEl.dispatchEvent({ type: "pointerup", button: 0, pointerId: 1, clientX: x, clientY: y, target: imgEl });
};
tap(150, 75); tap(250, 100);
assert.strictEqual(V9.LightboxPins.getPins().length, 2);
assert.strictEqual(V9.LightboxPins.getPins()[0].note, "");
assert.strictEqual(badge.textContent, "2 pins");
assert.strictEqual(badge.classList.contains("hidden"), false);

const m1 = overlayEl.querySelectorAll(".v9-pin-marker")[0];
m1.dispatchEvent({ type: "pointerdown", button: 0, pointerId: 2, clientX: 150, clientY: 75, stopPropagation: () => {} });
m1.dispatchEvent({ type: "pointermove", pointerId: 2, clientX: 500, clientY: 250 });
m1.dispatchEvent({ type: "pointerup", pointerId: 2, clientX: 500, clientY: 250, stopPropagation: () => {} });
const moved = V9.LightboxPins.getPins()[0];
assert.strictEqual(moved.x_pct, 100); assert.strictEqual(moved.y_pct, 100);

(async () => {
  await new Promise((r) => setTimeout(r, 60));
  m1.dispatchEvent({ type: "click", stopPropagation: () => {} });
  ctx.document.getElementById("v9PinNoteInput").value = "";
  ctx.document.getElementById("v9PinNoteSaveBtn").dispatchEvent({ type: "click" });
  ctx.document.getElementById("v9PinRemoveBtn").dispatchEvent({ type: "click" });
  assert.strictEqual(V9.LightboxPins.getPins().length, 1);
  assert.strictEqual(V9.LightboxPins.getPins()[0].num, 1);
  assert.strictEqual(badge.textContent, "1 pin");

  ctx.document.getElementById("v9PinCompanionInput").value = "## Mobile check";
  ctx.document.getElementById("v9PinCompanionSaveBtn").dispatchEvent({ type: "click" });
  assert.strictEqual(item.companion_note, "## Mobile check");
  console.log(JSON.stringify({ ok: true, pins: V9.LightboxPins.getPins(), badge: badge.textContent }));
})().catch((e) => { console.error(e); process.exit(1); });
"""
    probe = tmp_path / "v500_pins_vm.cjs"
    probe.write_text(script, encoding="utf-8")
    proc = subprocess.run(["node", str(probe)], cwd=str(ROOT_DIR), capture_output=True, text=True, check=False)
    assert proc.returncode == 0, f"STDOUT:\n{proc.stdout}\nSTDERR:\n{proc.stderr}"
    out = json.loads(proc.stdout.strip().splitlines()[-1])
    assert out["ok"] is True and out["badge"] == "1 pin"


def test_mode_a_upload_405_symlink_limit_and_pins_recovery(tmp_path: Path, brain_root: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    import stat
    import subprocess
    import agy_nexus.uploads as uploads

    monkeypatch.setattr(uploads, "AGY_BRAIN_DIR", brain_root)
    monkeypatch.setattr(uploads, "authorize_web_request", lambda *a, **kw: {"method": "recovery_password"})

    # 1. Non-POST on upload routes must return 405 with Allow: POST (never fall through to 200 HTML)
    for up_path in ("/web/api/workspaces/upload", "/web/api/sessions/conv-405/upload"):
        h, s, d = _asgi_call(up_path, "GET")
        assert (h, s, d["ok"]) == (True, 405, False)

    # 2. Content-Length exceeding base64-aware JSON wire limit aborts 413 before full buffering
    too_big = int(uploads.MAX_BATCH_BYTES * 4 / 3) + 65536 + 1024
    h_big, s_big, d_big = _asgi_call(
        "/web/api/workspaces/upload", "POST",
        headers=[(b"content-type", b"application/json"), (b"content-length", str(too_big).encode())],
        body=b"{}",
    )
    assert (h_big, s_big, d_big["ok"]) == (True, 413, False)

    # 3. Symlink guard refuses symlinked scratch dir, while valid upload sets 0700 dirs / 0600 files
    ext_dir = tmp_path / "outside_dir"
    ext_dir.mkdir(parents=True, exist_ok=True)
    sym_sess = brain_root / "conv-sym"
    sym_sess.mkdir(parents=True, exist_ok=True)
    (sym_sess / "scratch").symlink_to(ext_dir)
    sym_res = uploads.save_scratch_upload_batch("conv-sym", [("shot.png", b"png", "image/png")], brain_dir=brain_root)
    assert sym_res["ok"] is False and "symlink" in sym_res["error"].lower()

    saved = uploads.save_scratch_upload_batch("conv-perm", [("shot.png", b"png-ok", "image/png")], brain_dir=brain_root)
    assert saved["ok"] is True
    assert stat.S_IMODE((brain_root / "conv-perm" / "scratch").stat().st_mode) == 0o700
    saved_file = Path(saved["batch_folder"]) / saved["files"][0]["saved_name"]
    assert stat.S_IMODE(saved_file.stat().st_mode) == 0o600

    # 4. Double-tap rapid pin drops + removePin preserve unconfirmed pin_local_* & pointercancel restores coords + WorkspaceNotes non-element guard
    v9_dir = ROOT_DIR / "web" / "v9"
    script = _build_pins_vm_harness(v9_dir) + f"""
vm.runInNewContext(fs.readFileSync({json.dumps(str(v9_dir / "v9_workspace_notes.js"))}, "utf8"), ctx);
const V9 = ctx.AgyV9;
V9.state.demoMode = false; V9.state.sessionUnlocked = true; V9.state.selectedSession = "c1";
const item = {{ name: "shot.png", conversation_id: "c1", scope: "brain:c1", rel_path: "shots/shot.png", signed_url: "/web/media/x/shot.png" }};
let resolveFirstAdd;
V9.apiFetch = (url, opts) => {{
  if (opts && opts.method === "POST" && url.includes("/pins")) {{
    const body = JSON.parse(opts.body);
    if (!resolveFirstAdd) return new Promise((r) => {{ resolveFirstAdd = () => r({{ ok: true, pin: {{ id: "srv-1", num: 1, x_pct: body.x_pct, y_pct: body.y_pct, note: "" }}, image: {{ pins: [{{ id: "srv-1", num: 1, x_pct: body.x_pct, y_pct: body.y_pct, note: "" }}] }} }}); }});
    return Promise.resolve({{ ok: true, pin: {{ id: "srv-2", num: 2, x_pct: body.x_pct, y_pct: body.y_pct, note: "" }}, image: {{ pins: [{{ id: "srv-1", num: 1, x_pct: 25, y_pct: 25, note: "" }}, {{ id: "srv-2", num: 2, x_pct: body.x_pct, y_pct: body.y_pct, note: "" }}] }} }});
  }}
  return Promise.resolve({{ ok: true, image: {{ pins: [{{ id: "srv-1", num: 1, x_pct: 25, y_pct: 25, note: "" }}] }} }});
}};
V9.LightboxPins.mount({{ mode: "single", item, stageEl, bodyEl: lbBody, metaEl: lbMeta, canvasEl, imgEl, overlayEl }});
const tap = (x, y) => {{
  canvasEl.dispatchEvent({{ type: "pointerdown", button: 0, pointerId: 1, clientX: x, clientY: y, target: imgEl }});
  canvasEl.dispatchEvent({{ type: "pointerup", button: 0, pointerId: 1, clientX: x, clientY: y, target: imgEl }});
}};
tap(150, 75); tap(250, 100);
assert.strictEqual(V9.LightboxPins.getPins().length, 2);
(async () => {{
  await new Promise((r) => setTimeout(r, 10));
  assert.strictEqual(typeof resolveFirstAdd, "function");
  resolveFirstAdd();
  await new Promise((r) => setTimeout(r, 20));
  assert.strictEqual(V9.LightboxPins.getPins().length, 2, "unconfirmed local pin preserved after first add resolves");
  const m1 = overlayEl.querySelectorAll(".v9-pin-marker")[0];
  m1.dispatchEvent({{ type: "pointerdown", button: 0, pointerId: 5, clientX: 150, clientY: 75, stopPropagation: () => {{}} }});
  m1.dispatchEvent({{ type: "pointermove", pointerId: 5, clientX: 280, clientY: 140 }});
  m1.dispatchEvent({{ type: "pointercancel", pointerId: 5, stopPropagation: () => {{}} }});
  assert.strictEqual(m1.style.left, "25%");
  V9.WorkspaceNotes.render({{ clockFormat: "24h" }});
  console.log(JSON.stringify({{ ok: true }}));
}})().catch((e) => {{ console.error(e); process.exit(1); }});
"""
    p2 = tmp_path / "v500_pins_mode_a.cjs"
    p2.write_text(script, encoding="utf-8")
    proc2 = subprocess.run(["node", str(p2)], cwd=str(ROOT_DIR), capture_output=True, text=True, check=False)
    assert proc2.returncode == 0, f"STDOUT:\n{proc2.stdout}\nSTDERR:\n{proc2.stderr}"
    assert json.loads(proc2.stdout.strip().splitlines()[-1])["ok"] is True

