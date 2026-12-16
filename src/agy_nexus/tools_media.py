#!/usr/bin/env python3
"""agy_nexus.tools_media — Multimodal MCP ImageContent Endpoint (<20 KB WebP Thumbnails & Region Zoom)."""

from __future__ import annotations

import io, json, os, re, shutil
from pathlib import Path
from typing import Any

from fastmcp.utilities.types import Image as McpImage
from mcp.types import ImageContent, TextContent
try:
    from PIL import Image as PilImage, ImageDraw, ImageOps
    PilImage.MAX_IMAGE_PIXELS = 40_000_000
except ImportError:
    PilImage = ImageDraw = ImageOps = None  # type: ignore[assignment]

import agy_nexus.config as cfg
from agy_nexus.config import (
    AGY_BRAIN_DIR, AGY_DATA_DIR, READONLY_ANNOTATIONS,
    _compact_json, get_umbrella_roots, get_workspace_pillar_roots, mcp,
)
from agy_nexus.hygiene import scrub_nxl_tokens
from agy_nexus.image_pins import build_session_pins_index, make_image_key
import agy_nexus.lease_policy as lease_policy
from agy_nexus.lease_policy import lease_error_payload, require_mcp_lease
from agy_nexus.media import (
    ALLOWED_MEDIA_EXTENSIONS, VISUAL_INSPECTION_HINT, build_workspace_deep_link,
    discover_visual_artifacts, get_overwatch_base_url, get_public_base_url,
    record_verified_public_origin, sign_media_url,
)
from agy_nexus.media_discovery import read_image_dimensions_fast
from agy_nexus.reply_guidance import build_mode_guidance
from agy_nexus.retirement import build_suggested_actions
from agy_nexus.session_gallery import COPY_READY_LINK_GUIDANCE, build_tool_gallery_links, sign_gallery_url
from agy_nexus.session_leases import (
    issue_session_lease, resolve_conv_project_and_workspace, resolve_session_identifier_readonly,
)
from agy_nexus.telemetry_scanner import detect_product_name
from agy_nexus.workspace import _resolve_workspace_str

MAX_SOURCE_IMAGE_BYTES = 45 * 1024 * 1024
MAX_TOTAL_RAW_WEBP_BYTES = 10_400  # <= 13.9 KB base64 + ~3.5 KB JSON/gallery/suggested_actions = <= 18.2 KB wire (<20 KB limit)

_REGION_PRESETS: dict[str, tuple[float, float, float, float]] = {
    "full": (0.0, 0.0, 1.0, 1.0), "top": (0.0, 0.0, 1.0, 0.38), "upper": (0.0, 0.18, 1.0, 0.56),
    "middle": (0.0, 0.31, 1.0, 0.69), "center": (0.0, 0.31, 1.0, 0.69), "lower": (0.0, 0.44, 1.0, 0.82),
    "bottom": (0.0, 0.62, 1.0, 1.0),
}


def _apply_region_crop(im: Any, region: str) -> tuple[Any, str]:
    """Crop an image to a named preset ('top'/'middle'/'bottom') or 'x,y,w,h' box before resizing."""
    w, h = im.size
    rk = (region or "full").strip().lower()
    if not rk or rk == "full":
        return im, "full"
    if rk in _REGION_PRESETS:
        fx0, fy0, fx1, fy1 = _REGION_PRESETS[rk]
        x0, y0, x1, y1 = int(w * fx0), int(h * fy0), max(int(w * fx0) + 16, int(w * fx1)), max(int(h * fy0) + 16, int(h * fy1))
        return im.crop((max(0, x0), max(0, y0), min(w, x1), min(h, y1))), rk
    parts = [p.strip() for p in rk.split(",")]
    if len(parts) == 4:
        try:
            vals = [float(p) for p in parts]
            if max(vals) <= 1.0 and min(vals) >= 0.0:
                x0, y0 = int(w * vals[0]), int(h * vals[1])
                x1, y1 = x0 + int(w * vals[2]), y0 + int(h * vals[3])
            else:
                x0, y0, x1, y1 = int(vals[0]), int(vals[1]), int(vals[0] + vals[2]), int(vals[1] + vals[3])
            x0, y0 = max(0, min(w - 16, x0)), max(0, min(h - 16, y0))
            x1, y1 = max(x0 + 16, min(w, x1)), max(y0 + 16, min(h, y1))
            return im.crop((x0, y0, x1, y1)), f"{x0},{y0},{x1 - x0},{y1 - y0}"
        except ValueError:
            pass
    return im, "full"


def encode_image_to_webp_budget(
    file_path: Path, budget_bytes: int = MAX_TOTAL_RAW_WEBP_BYTES, max_edge: int = 960, region: str = "full", min_quality: int = 22,
) -> tuple[bytes, dict[str, Any]]:
    """Downscale and encode PNG/JPEG/WebP/GIF to RGB WebP strictly within budget_bytes."""
    if PilImage is None or ImageOps is None:
        raise RuntimeError("Pillow is not installed in the active Python environment; install Pillow>=10.4.0.")
    st_size = file_path.stat().st_size
    if st_size > MAX_SOURCE_IMAGE_BYTES:
        raise ValueError(f"Image size ({st_size} B) exceeds 45 MB safety limit.")
    with PilImage.open(file_path) as raw_im:
        im = ImageOps.exif_transpose(raw_im)
        orig_w, orig_h = im.size
        cropped, applied_reg = _apply_region_crop(im, region)
        if cropped.mode in ("RGBA", "LA") or (cropped.mode == "P" and "transparency" in cropped.info):
            rgba = cropped.convert("RGBA")
            bg = PilImage.new("RGB", rgba.size, (15, 23, 42))
            bg.paste(rgba, mask=rgba.split()[3])
            rgb = bg
        else:
            rgb = cropped.convert("RGB")

    cw, ch = rgb.size
    full_ladder = [
        (1.0, 78), (1.0, 68), (0.92, 62), (0.84, 58), (0.74, 58),
        (0.64, 58), (0.60, 48), (0.50, 38), (0.38, 30), (0.28, 26), (0.20, 22),
    ]
    preferred = [step for step in full_ladder if step[1] >= min_quality] or full_ladder
    fallback = [step for step in full_ladder if step[1] < min_quality]
    best_bytes, thumb_w, thumb_h, used_q = b"", cw, ch, 78
    for scale, qual in (*preferred, *fallback):
        lim_edge = max(80, int(round(max_edge * scale)))
        if max(cw, ch) > lim_edge:
            ratio = lim_edge / float(max(cw, ch))
            tw, th = max(1, int(round(cw * ratio))), max(1, int(round(ch * ratio)))
            work = rgb.resize((tw, th), PilImage.Resampling.LANCZOS)
        else:
            tw, th, work = cw, ch, rgb
        buf = io.BytesIO()
        work.save(buf, format="WEBP", quality=qual, method=4)
        cand = buf.getvalue()
        best_bytes, thumb_w, thumb_h, used_q = cand, tw, th, qual
        if len(cand) <= budget_bytes:
            break

    b64_len = ((len(best_bytes) + 2) // 3) * 4
    return best_bytes, {
        "original_px": f"{orig_w}x{orig_h}", "thumb_px": f"{thumb_w}x{thumb_h}", "region": applied_reg,
        "quality": used_q, "source_bytes": st_size, "webp_bytes": len(best_bytes), "wire_b64_bytes": b64_len,
    }


def _is_strict_child(cand: Path, roots: tuple[Path, ...]) -> bool:
    try:
        rc = cand.resolve()
        forbidden = {Path("/").resolve(), Path.home().resolve(), *get_umbrella_roots()}
        if rc in forbidden:
            return False
        return any(rc != r and rc.is_relative_to(r) for r in roots)
    except Exception:
        return False


def _build_visual_catalog(conv_id: str, ws_path: Path, batch_folder: str = "") -> list[dict[str, Any]]:
    """Build sandbox-verified catalog of session scratch upload images + session/workspace visual artifacts."""
    catalog: list[dict[str, Any]] = []
    seen_real: set[str] = set()
    brain_root = AGY_BRAIN_DIR.resolve()
    allowed_ws_roots = (*get_workspace_pillar_roots(), (AGY_DATA_DIR / "worktrees").resolve())
    safe_cid = re.sub(r"[^a-zA-Z0-9_-]", "", conv_id)

    def _add_entry(fpath: Path, base_dir: Path, scope: str, seq_hint: int = 0, batch_name: str = "") -> None:
        try:
            rp = fpath.resolve()
            if str(rp) in seen_real or not rp.is_file() or rp.suffix.lower() not in ALLOWED_MEDIA_EXTENSIONS:
                return
            if rp == base_dir.resolve() or not rp.is_relative_to(base_dir.resolve()):
                return
            seen_real.add(str(rp))
            rel_str = str(rp.relative_to(base_dir.resolve())).replace("\\", "/")
            m_seq = re.match(r"^0*(\d{1,3})[_.-]", rp.name)
            seq_num = seq_hint or (int(m_seq.group(1)) if m_seq else 0)
            catalog.append({
                "seq": seq_num, "name": rp.name, "rel_path": rel_str, "scope": scope,
                "batch_folder": batch_name, "abs_path": rp, "signed_url": sign_media_url(scope, rel_str),
            })
        except Exception:
            return

    if safe_cid:
        sdir = (AGY_BRAIN_DIR / safe_cid).resolve()
        if sdir.is_dir() and _is_strict_child(sdir, (brain_root,)):
            scratch_dir = sdir / "scratch"
            if scratch_dir.is_dir():
                clean_bf = re.sub(r"[^a-zA-Z0-9_-]", "", batch_folder.strip())
                bf_cand = (scratch_dir / clean_bf).resolve() if clean_bf else None
                batches = [bf_cand] if (bf_cand and bf_cand.is_dir() and _is_strict_child(bf_cand, (scratch_dir.resolve(),))) else sorted(scratch_dir.glob("uploads_*"), reverse=True)
                for bdir in batches:
                    if bdir.is_dir() and _is_strict_child(bdir, (scratch_dir.resolve(),)):
                        imgs = [f for f in sorted(bdir.iterdir(), key=lambda x: x.name) if f.is_file() and f.suffix.lower() in ALLOWED_MEDIA_EXTENSIONS]
                        for idx, img_f in enumerate(imgs, 1):
                            _add_entry(img_f, sdir, f"brain:{safe_cid}", seq_hint=idx, batch_name=bdir.name)
            if not batch_folder.strip():
                for item in discover_visual_artifacts(safe_cid, str(ws_path), limit=40):
                    sc, rel = str(item.get("scope") or ""), str(item.get("rel_path") or "")
                    if sc == f"brain:{safe_cid}":
                        _add_entry(sdir / rel, sdir, sc)
                    elif sc.startswith("repo:") and ws_path.is_dir() and _is_strict_child(ws_path, allowed_ws_roots):
                        _add_entry(ws_path.resolve() / rel, ws_path.resolve(), sc)
    elif ws_path.is_dir() and _is_strict_child(ws_path, allowed_ws_roots):
        for item in discover_visual_artifacts("", str(ws_path), limit=40):
            _add_entry(ws_path.resolve() / str(item.get("rel_path") or ""), ws_path.resolve(), str(item.get("scope") or f"repo:{ws_path.name}"))
    return catalog


def _select_targets(catalog: list[dict[str, Any]], targets: str, conv_id: str, ws_path: Path, offset: int, limit: int) -> list[dict[str, Any]]:
    """Match sequence numbers ('#01', '1-3', '42'), relative paths, or substrings up to limit (1..4)."""
    eff_lim = max(1, min(int(limit or 2), 4))
    raw_t = (targets or "").strip()
    if not raw_t:
        start = max(0, int(offset or 0))
        return catalog[start : start + eff_lim]

    tokens: list[str] = []
    for part in [p.strip() for p in raw_t.split(",") if p.strip()]:
        m_rng = re.match(r"^#?0*(\d{1,3})\s*-\s*#?0*(\d{1,3})$", part)
        if m_rng:
            a, b = int(m_rng.group(1)), int(m_rng.group(2))
            step = 1 if b >= a else -1
            tokens.extend(str(n) for n in range(a, b + step, step)[:eff_lim])
        else:
            tokens.append(part)

    picked: list[dict[str, Any]] = []
    seen_paths: set[str] = set()
    brain_root = AGY_BRAIN_DIR.resolve()
    allowed_ws_roots = (*get_workspace_pillar_roots(), (AGY_DATA_DIR / "worktrees").resolve())
    safe_cid = re.sub(r"[^a-zA-Z0-9_-]", "", conv_id)

    for tok in tokens:
        if len(picked) >= eff_lim:
            break
        clean_tok = re.sub(r"^(?:image:|visual:)", "", tok.strip(), flags=re.IGNORECASE).strip()
        m_num = re.match(r"^#?0*(\d{1,3})$", clean_tok)
        match_item: dict[str, Any] | None = None
        if m_num:
            want_seq = int(m_num.group(1))
            match_item = next((c for c in catalog if c["seq"] == want_seq or re.match(rf"^0*{want_seq}[_.-]", c["name"])), None)
        if match_item is None:
            low = clean_tok.lower().lstrip("/")
            match_item = next((c for c in catalog if c["rel_path"].lower() == low or c["name"].lower() == low or c["rel_path"].lower().endswith("/" + low) or low in c["name"].lower()), None)
        if match_item is None and ".." not in Path(clean_tok).parts:
            for root_cand, sc_lbl in (
                (((AGY_BRAIN_DIR / safe_cid).resolve(), f"brain:{safe_cid}") if safe_cid else (None, "")),
                ((ws_path.resolve(), f"repo:{ws_path.name}") if ws_path.is_dir() else (None, "")),
            ):
                if root_cand and root_cand.is_dir():
                    is_ok_root = _is_strict_child(root_cand, (brain_root,)) if sc_lbl.startswith("brain:") else _is_strict_child(root_cand, allowed_ws_roots)
                    cand_f = (root_cand / clean_tok.lstrip("/")).resolve()
                    if is_ok_root and cand_f.is_file() and _is_strict_child(cand_f, (root_cand,)) and cand_f.suffix.lower() in ALLOWED_MEDIA_EXTENSIONS:
                        rel_s = str(cand_f.relative_to(root_cand)).replace("\\", "/")
                        match_item = {"seq": 0, "name": cand_f.name, "rel_path": rel_s, "scope": sc_lbl, "batch_folder": "", "abs_path": cand_f, "signed_url": sign_media_url(sc_lbl, rel_s)}
                        break
        if match_item and str(match_item["abs_path"]) not in seen_paths:
            seen_paths.add(str(match_item["abs_path"]))
            picked.append(match_item)
    return picked


def _is_cloud_mcp_caller() -> tuple[bool, str]:
    """Return (is_cloud_mcp, product_label) for the active HTTP MCP request context."""
    ctx = cfg._MCP_REQUEST_CTX.get()
    if not isinstance(ctx, dict):
        return False, "local"
    prod = detect_product_name(str(ctx.get("product") or ""), str(ctx.get("user_agent") or ""), "inspect_visual_artifacts", str(ctx.get("doorway") or ""))
    return prod in ("Gemini Web / Cloud MCP", "Gemini Mobile"), prod


def _lookup_pin_entry(item: dict[str, Any], pins_map: dict[str, Any]) -> dict[str, Any] | None:
    if not pins_map: return None
    try: _, _, p_key = make_image_key(str(item.get("scope") or ""), str(item.get("rel_path") or ""))
    except ValueError: return None
    return pins_map.get(p_key)


def _trim_media_wire_budget(summary_payload: dict[str, Any], image_blocks: list[ImageContent]) -> None:
    """Trim optional fields, pins, and trailing images so combined wire payload stays <= 19,500 bytes."""
    def _wire_bytes() -> int:
        return len(json.dumps([{"type": "text", "text": _compact_json(summary_payload)}, *[{"type": "image", "data": blk.data, "mimeType": "image/webp"} for blk in image_blocks]], separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    if _wire_bytes() <= 19_500: return
    items = [m for m in (summary_payload.get("items") or []) if isinstance(m, dict)]
    for m in items: m.pop("svg_excerpt", None)
    if _wire_bytes() <= 19_500: return
    summary_payload["verified_urls"] = list(summary_payload.get("verified_urls") or [])[:3]
    if _wire_bytes() <= 19_500: return
    for m in items:
        if len(str(m.get("companion_note") or "")) > 120: m["companion_note"] = str(m["companion_note"])[:100] + "..."
        for p in m.get("pins") or []:
            if isinstance(p, dict) and len(str(p.get("note") or "")) > 60: p["note"] = str(p["note"])[:45] + "..."
    for key in ("suggested_actions", "visual_inspection_hint", "assistant_guidance", "zoom_tip", "zoom_warning"):
        if _wire_bytes() <= 19_500: return
        summary_payload.pop(key, None)
    if _wire_bytes() <= 19_500: return
    summary_payload["verified_urls"] = []
    if _wire_bytes() <= 19_500: return
    for m in items:
        m.pop("companion_note", None)
        for p in m.get("pins") or []:
            if isinstance(p, dict): p.pop("note", None)
    for cap in (12, 4, 0):
        if _wire_bytes() <= 19_500: return
        for m in items:
            if isinstance(m.get("pins"), list):
                if cap: m["pins"] = m["pins"][:cap]
                else: m.pop("pins", None)
    while image_blocks and _wire_bytes() > 19_500:
        image_blocks.pop()
        summary_payload["returned_images"] = len(image_blocks)
        if (dropped := next((m for m in reversed(items) if "webp_bytes" in m and not m.get("thumbnail_dropped")), None)) is not None:
            dropped["thumbnail_dropped"] = "wire_budget_exceeded"


def _build_visual_item(
    item: dict[str, Any], *, skip_webp: bool, per_img_budget: int, max_edge: int, region: str, min_qual: int,
    pin_entry: dict[str, Any] | None = None,
) -> tuple[dict[str, Any], ImageContent | None]:
    """Process one media artifact using header-only metadata on Cloud MCP or budgeted WebP locally."""
    fpath: Path = item["abs_path"]
    base_meta: dict[str, Any] = {"seq": item["seq"], "name": item["name"], "rel_path": item["rel_path"]}
    if isinstance(pin_entry, dict):
        if pin_entry.get("pins"): base_meta["pins"] = [dict(p) for p in pin_entry["pins"]]
        if pin_entry.get("companion_note"): base_meta["companion_note"] = str(pin_entry["companion_note"])
    if fpath.suffix.lower() == ".svg":
        try:
            st_size = fpath.stat().st_size
            if st_size > MAX_SOURCE_IMAGE_BYTES: return {**base_meta, "error": "SVG exceeds 45 MB limit."}, None
            svg_txt = fpath.read_text(encoding="utf-8", errors="replace")[:2200].encode("utf-8")[:2200].decode("utf-8", errors="ignore")
            return {**base_meta, "signed_url": item["signed_url"], "source_bytes": st_size, "format": "svg_xml_text", "svg_excerpt": svg_txt}, None
        except Exception as exc:
            return {**base_meta, "error": str(exc)}, None
    if skip_webp:
        try:
            st_size = fpath.stat().st_size
            if st_size > MAX_SOURCE_IMAGE_BYTES: return {**base_meta, "error": f"Image exceeds {MAX_SOURCE_IMAGE_BYTES // (1024 * 1024)} MB limit."}, None
            dims = read_image_dimensions_fast(fpath)
            px_str = f"{dims[0]}x{dims[1]}" if dims else "unknown"
            return {**base_meta, "batch_folder": item["batch_folder"], "signed_url": item["signed_url"], "source_bytes": st_size, "original_px": px_str, "thumbnail_skipped": "cloud_mcp_metadata_fastpath"}, None
        except Exception as exc:
            return {**base_meta, "error": str(exc)}, None
    try:
        webp_bytes, enc_meta = encode_image_to_webp_budget(fpath, budget_bytes=per_img_budget, max_edge=max_edge, region=region, min_quality=min_qual)
        return {**base_meta, "batch_folder": item["batch_folder"], "signed_url": item["signed_url"], **enc_meta}, McpImage(data=webp_bytes, format="webp").to_image_content()
    except Exception as exc:
        return {**base_meta, "error": str(exc)}, None


def _resolve_visual_context(
    session_identifier: str, workspace: str, lease_token: str = "", spoken_passphrase: str = "",
) -> tuple[str | None, str, Path, bool]:
    """Enforce 100% lease-only authorization and resolve (err_json, conv_id, ws_path, ws_ok)."""
    allowed_ws_roots = (*get_workspace_pillar_roots(), (AGY_DATA_DIR / "worktrees").resolve())
    raw_sid, raw_ws = session_identifier.strip(), workspace.strip()
    ok_pre, err_pre, lease = require_mcp_lease(lease_token=lease_token, spoken_passphrase=spoken_passphrase, touch=False)
    if not ok_pre or not lease: return err_pre or lease_error_payload("LEASE_DENIED", "Lease denied."), "", Path(""), False
    if raw_ws.upper() in ("ALL", "*", "ALL_REPOS") or "," in raw_ws or ";" in raw_ws:
        return lease_error_payload("LEASE_SCOPE_MISMATCH", "Scoped lease forbids multi-workspace visual queries."), "", Path(""), False
    ws_hint = _resolve_workspace_str(raw_ws) if raw_ws else ""
    if raw_ws and not ws_hint: return lease_error_payload("LEASE_SCOPE_MISMATCH", f"Workspace hint {raw_ws!r} is invalid or an umbrella root."), "", Path(""), False
    if not raw_sid:
        conv_id = str(lease.get("session_id") or "").strip()
        if not conv_id: return lease_error_payload("LEASE_SCOPE_MISMATCH", "Scoped lease has no bound session_id."), "", Path(""), False
        ok_ws, err_ws, _ = require_mcp_lease(lease_token=lease_token, spoken_passphrase=spoken_passphrase, conv_id=conv_id, workspace_hint=ws_hint, touch=False)
        if not ok_ws: return err_ws or lease_error_payload("LEASE_DENIED", "Lease denied."), "", Path(""), False
    else:
        if raw_sid.upper() in ("ALL", "*", "ALL_SESSIONS") or "," in raw_sid or ";" in raw_sid:
            return lease_error_payload("LEASE_SCOPE_MISMATCH", "Scoped lease requires an explicit single session_identifier (not empty or ALL)."), "", Path(""), False
        ok_sid, conv_id, err_sid = lease_policy.resolve_lease_session_target(lease, raw_sid)
        if not ok_sid or not conv_id: return err_sid or lease_error_payload("LEASE_SCOPE_MISMATCH", f"Could not resolve session_identifier {raw_sid!r} for scoped lease."), "", Path(""), False
        ok_lease, err_json, _ = require_mcp_lease(lease_token=lease_token, spoken_passphrase=spoken_passphrase, conv_id=conv_id, workspace_hint=ws_hint, touch=False)
        if not ok_lease: return err_json or lease_error_payload("LEASE_DENIED", "Lease denied."), "", Path(""), False
    ws_cand = Path(ws_hint or resolve_conv_project_and_workspace(conv_id, ws_hint)[1] or "/nonexistent-scoped-ws")
    ws_ok = ws_cand.is_dir() and _is_strict_child(ws_cand, allowed_ws_roots)
    return None, conv_id, (ws_cand if ws_ok else Path("/nonexistent-scoped-ws")), ws_ok


@mcp.tool(annotations=READONLY_ANNOTATIONS, output_schema=None)
def inspect_visual_artifacts(
    targets: str = "", session_identifier: str = "", batch_folder: str = "", region: str = "full",
    offset: int = 0, limit: int = 2, workspace: str = "", include_thumbnails: bool = False,
    lease_token: str = "", spoken_passphrase: str = "",
) -> list[TextContent | ImageContent]:
    """7-day media links & thumbs (strip binary safe)."""
    err_json, conv_id, ws_path, ws_ok = _resolve_visual_context(session_identifier, workspace, lease_token, spoken_passphrase)
    if err_json is not None: return [TextContent(type="text", text=err_json)]
    eff_limit = max(1, min(int(limit or (1 if targets.strip() and "," not in targets and "-" not in targets else 2)), 4))
    catalog = _build_visual_catalog(conv_id, ws_path, batch_folder=batch_folder)
    selected = _select_targets(catalog, targets, conv_id, ws_path, offset=offset, limit=eff_limit)
    gallery_links = build_tool_gallery_links(conv_id, str(ws_path) if ws_ok else "", max_urls=10)
    guidance = build_mode_guidance("troubleshooting", COPY_READY_LINK_GUIDANCE)
    if not selected:
        miss_payload = scrub_nxl_tokens({
            "ok": False, "conversation_id": conv_id, "total_available": len(catalog),
            "gallery_url": gallery_links["gallery_url"], "verified_urls": gallery_links["verified_urls"],
            "assistant_guidance": guidance, "error": f"No matching visual artifacts found for targets='{targets}'.",
            "available_preview": [{"seq": c["seq"], "name": c["name"], "rel_path": c["rel_path"]} for c in catalog[:10]],
        })
        return [TextContent(type="text", text=_compact_json(miss_payload))]
    ok_t, err_t, _ = require_mcp_lease(lease_token=lease_token, spoken_passphrase=spoken_passphrase, conv_id=conv_id, touch=True)
    if not ok_t: return [TextContent(type="text", text=err_t or lease_error_payload("LEASE_DENIED", "Lease denied."))]
    try: pins_map = (build_session_pins_index(conv_id, brain_dir=AGY_BRAIN_DIR).get("images") or {}) if conv_id else {}
    except Exception: pins_map = {}
    is_cloud_caller, client_product = _is_cloud_mcp_caller()
    reg_norm = (region or "full").strip().lower() or "full"
    skip_webp = bool(is_cloud_caller and (not include_thumbnails) and reg_norm == "full")
    count = len(selected)
    verified_urls = list(gallery_links["verified_urls"])[:6] if (not skip_webp and count >= 3) else list(gallery_links["verified_urls"])
    next_off = (max(0, int(offset or 0)) + count) if not targets.strip() else None
    has_more = bool(next_off is not None and next_off < len(catalog))
    summary_payload: dict[str, Any] = {
        "ok": True, "conversation_id": conv_id, "returned_images": 0 if skip_webp else count,
        "total_available": len(catalog), "has_more": has_more, "next_offset": next_off if has_more else None,
        "gallery_url": gallery_links["gallery_url"], "verified_urls": verified_urls,
        "assistant_guidance": guidance, "visual_inspection_hint": VISUAL_INSPECTION_HINT,
        "suggested_actions": build_suggested_actions("inspect_visual_artifacts", target=Path(ws_path).name if ws_ok else "workspace", conv_id=conv_id, has_visuals=True),
        "items": [],
    }
    if not skip_webp:
        summary_payload["zoom_tip"] = "Pass region='top'|'middle'|'bottom' or 'x,y,w,h' with 1-2 targets for retina-level text legibility."
        if count > 2 and reg_norm == "full":
            summary_payload["zoom_warning"] = "Multi-image (count>2) full-frame thumbnails compress small UI text to stay <20 KB. Pass limit=1 or limit=2 with region='top'|'middle'|'bottom' for crisp legibility."
    est_items = [{"seq": i["seq"], "name": i["name"], "rel_path": i["rel_path"], "batch_folder": i["batch_folder"], "signed_url": i["signed_url"], "original_px": "1920x1080", "thumb_px": "840x840", "region": region, "quality": 58, "source_bytes": 999999, "webp_bytes": 9999, "wire_b64_bytes": 99999, **({k: pe[k] for k in ("pins", "companion_note") if pe.get(k)} if (pe := _lookup_pin_entry(i, pins_map)) else {})} for i in selected]
    overhead_b = len(json.dumps({"type": "text", "text": _compact_json({**summary_payload, "items": est_items})}, separators=(",", ":"), ensure_ascii=False).encode("utf-8")) + (120 * count)
    avail_raw = max(512, min(MAX_TOTAL_RAW_WEBP_BYTES, ((19_000 - overhead_b) * 3) // 4))
    per_img_budget, max_edge, min_qual = min(avail_raw, max(600, avail_raw // max(1, count))), (960 if count == 1 else (840 if count == 2 else (560 if count == 3 else 460))), (58 if count <= 2 else 22)
    image_blocks: list[ImageContent] = []
    items_meta: list[dict[str, Any]] = []
    for item in selected:
        meta, img_block = _build_visual_item(item, skip_webp=skip_webp, per_img_budget=per_img_budget, max_edge=max_edge, region=region, min_qual=min_qual, pin_entry=_lookup_pin_entry(item, pins_map))
        items_meta.append(meta)
        if img_block is not None: image_blocks.append(img_block)
    summary_payload["returned_images"], summary_payload["items"] = len(image_blocks), items_meta
    if skip_webp and any(isinstance(m, dict) and m.get("thumbnail_skipped") for m in items_meta):
        for k in ("zoom_tip", "zoom_warning", "visual_inspection_hint"): summary_payload.pop(k, None)
        summary_payload.update({"cloud_fast_path": True, "client_product": client_product, "note": "Cloud MCP strips binary ImageContent on ingress; WebP encoding skipped (<2ms header metadata + 7-day signed_url links). Pass include_thumbnails=True if thumbnails are needed."})
        if len(_compact_json(summary_payload).encode("utf-8")) > 3750: summary_payload.pop("suggested_actions", None)
    elif not image_blocks:
        for k in ("zoom_tip", "zoom_warning"): summary_payload.pop(k, None)
    summary_payload = scrub_nxl_tokens(summary_payload)
    _trim_media_wire_budget(summary_payload, image_blocks)
    return [TextContent(type="text", text=_compact_json(summary_payload)), *image_blocks]


def run_multimodal_media_self_test(test_phrase: str = "", expected_hash: str = "") -> None:
    """Self-test public media URL resolution (zero PATH_SECRET leak) and <20 KB WebP ImageContent MCP wire delivery."""
    import tempfile
    import agy_nexus.media as media_mod
    tmp_cid = "00000000-0000-0000-0000-000000000099"
    env_keys = ("AG_BRIDGE_PUBLIC_URL", "AG_BRIDGE_OVERWATCH_URL", "AG_BRIDGE_DOMAIN", "SUBDOMAIN_HASH", "_DERIVED_SECRETS_PUBLIC_URL")
    orig_env, orig_ver = {k: os.environ.get(k) for k in env_keys}, media_mod._VERIFIED_REQUEST_ORIGIN
    try:
        media_mod._VERIFIED_REQUEST_ORIGIN = ""
        os.environ.update({"AG_BRIDGE_PUBLIC_URL": "https://ag-test1234.example.net/secret_should_strip/mcp", "AG_BRIDGE_OVERWATCH_URL": "ftp://bad.example.net"})
        assert get_public_base_url() == "https://ag-test1234.example.net" and get_overwatch_base_url() == "https://ag-test1234.example.net"
        os.environ["AG_BRIDGE_OVERWATCH_URL"] = "https://user:pw@agy-mcp.example.net/secret_should_strip/mcp?q=1"
        assert get_overwatch_base_url() == "https://agy-mcp.example.net" and sign_media_url("brain:test", "shot.png").startswith("https://ag-test1234.example.net/web/media/")
        assert build_workspace_deep_link(tmp_cid, "shot.png").startswith("https://agy-mcp.example.net/web?") and sign_gallery_url(tmp_cid).startswith("https://agy-mcp.example.net/web/gallery/")
        os.environ.update({"AG_BRIDGE_OVERWATCH_URL": "", "AG_BRIDGE_PUBLIC_URL": "", "SUBDOMAIN_HASH": "ab12cd34ef56", "AG_BRIDGE_DOMAIN": "example.net"})
        assert get_public_base_url() == "https://ag-ab12cd34ef56.example.net"
        os.environ.update({"AG_BRIDGE_DOMAIN": "example.com", "_DERIVED_SECRETS_PUBLIC_URL": "https://ag-derived99.example.net"})
        assert get_public_base_url() == "https://ag-derived99.example.net"
        os.environ["_DERIVED_SECRETS_PUBLIC_URL"] = ""
        record_verified_public_origin([(b"host", b"evil.lan")], client_ip="10.0.0.10")
        assert media_mod._VERIFIED_REQUEST_ORIGIN == ""
        record_verified_public_origin([(b"host", b"workstation.lan:8765"), (b"x-forwarded-host", b"ag-proxy99.example.net")], client_ip="10.0.0.10")
        assert media_mod._VERIFIED_REQUEST_ORIGIN == "https://ag-proxy99.example.net"
        assert not _resolve_workspace_str("/etc").startswith("/etc")
    finally:
        media_mod._VERIFIED_REQUEST_ORIGIN = orig_ver
        for k, v in orig_env.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)

    tmp_bdir = AGY_BRAIN_DIR / tmp_cid / "scratch" / "uploads_20261111_120000"
    tmp_ws = AGY_DATA_DIR / "worktrees" / "_selftest_media_ws"
    orig_bg = cfg.AGY_BG_DIR
    contexts = cfg.SESSION_STATE.setdefault("active_contexts", {})
    had_slot, orig_slot = tmp_cid in contexts, contexts.get(tmp_cid)
    with tempfile.TemporaryDirectory() as tmp_bg_dir:
        cfg.AGY_BG_DIR = Path(tmp_bg_dir)
        try:
            tmp_bdir.mkdir(parents=True, exist_ok=True)
            tmp_ws.mkdir(parents=True, exist_ok=True)
            contexts[tmp_cid] = {"project_id": "selftest-media-proj", "workspace": str(tmp_ws)}
            for idx in (1, 2):
                im = PilImage.new("RGBA", (1080, 2400), (14, 18, 26, 255))
                dr = ImageDraw.Draw(im)
                for y in range(0, 2400, 48):
                    dr.rectangle([24, y + 8, 1056, y + 38], fill=(30 + (y % 90), 90 + (idx * 30), 160, 255))
                buf = io.BytesIO()
                im.save(buf, format="PNG")
                (tmp_bdir / f"{idx:02d}_mobile_shot.png").write_bytes(buf.getvalue())

            tok = issue_session_lease(cfg.AGY_BG_DIR, project_id="selftest-media-proj", session_id=tmp_cid, scope="read_only")["token"]
            denied = json.loads(inspect_visual_artifacts(targets="#01", session_identifier=tmp_cid, spoken_passphrase=test_phrase or "legacy-phrase")[0].text)
            assert denied.get("status") == "LEASE_REQUIRED"
            blocks_single = inspect_visual_artifacts(targets="#01", session_identifier=tmp_cid, region="top", lease_token=tok)
            assert len(blocks_single) == 2 and isinstance(blocks_single[1], ImageContent) and blocks_single[1].mime_type == "image/webp"
            blocks_pair = inspect_visual_artifacts(targets="1-2", lease_token=tok)
            assert len(blocks_pair) == 3 and all(isinstance(b, ImageContent) for b in blocks_pair[1:])
            from starlette.testclient import TestClient
            with TestClient(mcp.http_app(path="/mcp", stateless_http=True, json_response=True)) as client:
                r = client.post("/mcp", headers={"Accept": "application/json, text/event-stream"}, json={"jsonrpc": "2.0", "id": 77, "method": "tools/call", "params": {"name": "inspect_visual_artifacts", "arguments": {"targets": "1-2", "session_identifier": tmp_cid, "lease_token": tok}}})
                assert r.status_code == 200 and len(r.content) <= 20480, f"HTTP wire response failed or exceeded 20 KB: status={r.status_code} bytes={len(r.content)}"
                content_arr = r.json()["result"]["content"]
                assert len(content_arr) == 3 and content_arr[1]["type"] == "image" and content_arr[1]["mimeType"] == "image/webp"
        finally:
            cfg.AGY_BG_DIR = orig_bg
            if had_slot:
                contexts[tmp_cid] = orig_slot
            else:
                contexts.pop(tmp_cid, None)
            shutil.rmtree(AGY_BRAIN_DIR / tmp_cid, ignore_errors=True)
            shutil.rmtree(tmp_ws, ignore_errors=True)
