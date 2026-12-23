#!/usr/bin/env python3
"""agy_nexus.bucket_scanner — Session Upload/Artifact Scanners & Markdown Media URL Rewriter."""
from __future__ import annotations

from pathlib import Path
import re
import time
from typing import Any

import agy_nexus.config as cfg
from agy_nexus.handoff_queue_store import _strip_ws_uri
from agy_nexus.hygiene import is_sensitive_filename
from agy_nexus.media import ALLOWED_MEDIA_EXTENSIONS, is_allowed_workspace_dir, sign_media_url
from agy_nexus.upload_targets import canonicalize_project_slug
from agy_nexus.uploads import validate_conv_id

_MAX_DOC_BYTES = 10 * 1024 * 1024


def _call_sign_fn(sign_fn: Any, scope: str, rel_path: str, ttl_seconds: int = 604800) -> str:
    """Invoke custom `sign_fn` or default `sign_media_url` with 7-day relative `/web/media/` signing."""
    if sign_fn is None:
        return sign_media_url(scope, rel_path, ttl_seconds=ttl_seconds, relative=True)
    for kw in ({"ttl_seconds": ttl_seconds, "relative": True}, {"relative": True}, {}):
        try:
            return str(sign_fn(scope, rel_path, **kw) or "")
        except TypeError:
            continue
    return ""


def _no_symlink_segment(base_dir: Path, target_rel: Path) -> bool:
    """Return True when no path segment from `base_dir` through `target_rel` is a symlink."""
    cur = base_dir
    for seg in target_rel.parts:
        cur = cur / seg
        if cur.is_symlink():
            return False
    return True


def _pre_resolve_rel(target_path: Path, rel_root: Path, contain_root: Path) -> Path | None:
    """Verify pre-resolve segments from `rel_root` to leaf have no symlinks and lie inside `contain_root`."""
    pre_base: Path | None = None
    if target_path.is_relative_to(rel_root):
        pre_base = rel_root
    else:
        for anc in reversed(target_path.parents):
            try:
                if anc.resolve() == rel_root:
                    if anc.is_symlink():
                        return None
                    pre_base = anc
                    break
            except OSError:
                return None
    if pre_base is None:
        return None
    pre_rel = target_path.relative_to(pre_base)
    if not pre_rel.parts or not _no_symlink_segment(pre_base, pre_rel):
        return None
    if contain_root != rel_root:
        contain_rel = contain_root.relative_to(rel_root)
        if pre_rel == contain_rel or not pre_rel.is_relative_to(contain_rel):
            return None
    return pre_rel


def _rewrite_md_media_targets(md_content: str, scope_roots: list[tuple[Path, str, Path, Path]], ttl_seconds: int = 604800, sign_fn: Any = None) -> str:
    """Rewrite local file:///... and relative media references using `(resolve_base, scope_label, rel_root, contain_root)` tuples."""
    if not md_content or not scope_roots:
        return md_content or ""

    def _replace_target(target_path_str: str, preserve_title: bool = False) -> str:
        raw_s = target_path_str.strip()
        title_suffix, url_token = "", raw_s
        if preserve_title:
            if m_ang := re.match(r"^<([^>]+)>(.*)$", raw_s):
                url_token, title_suffix = m_ang.group(1).strip(), m_ang.group(2)
            elif m_tit := re.match(r'^(\S+)(\s+(?:"[^"]*"|\'[^\']*\'))\s*$', raw_s):
                url_token, title_suffix = m_tit.group(1), m_tit.group(2)
        clean = url_token.strip().strip("'\"")
        if clean.startswith(("/web/media/", "http://", "https://", "data:", "#")):
            return target_path_str

        fs_raw = _strip_ws_uri(clean)
        if not fs_raw:
            return target_path_str
        target_path = Path(fs_raw)
        if ".." in target_path.parts or is_sensitive_filename(target_path.name):
            return target_path_str

        if target_path.is_absolute():
            try:
                if target_path.is_symlink():
                    return target_path_str
                for _, scope_lbl, rel_root, contain_root in scope_roots:
                    if _pre_resolve_rel(target_path, rel_root, contain_root) is None:
                        continue
                    res_path = target_path.resolve()
                    if (
                        res_path != contain_root and res_path.is_relative_to(contain_root)
                        and res_path != rel_root and res_path.is_relative_to(rel_root)
                        and res_path.is_file() and res_path.suffix.lower() in ALLOWED_MEDIA_EXTENSIONS
                        and not is_sensitive_filename(res_path.name)
                    ):
                        rel = str(res_path.relative_to(rel_root)).replace("\\", "/")
                        return _call_sign_fn(sign_fn, scope_lbl, rel, ttl_seconds=ttl_seconds) + title_suffix
            except Exception:
                pass
        else:
            rel_clean = fs_raw.lstrip("/")[2:] if fs_raw.lstrip("/").startswith("./") else fs_raw.lstrip("/")
            if not rel_clean or not Path(rel_clean).parts:
                return target_path_str
            for resolve_base, scope_lbl, rel_root, contain_root in scope_roots:
                try:
                    raw_cand = resolve_base / rel_clean
                    if raw_cand.is_symlink() or not raw_cand.is_relative_to(rel_root):
                        continue
                    pre_rel = raw_cand.relative_to(rel_root)
                    if not pre_rel.parts or not _no_symlink_segment(rel_root, pre_rel):
                        continue
                    if contain_root != rel_root:
                        contain_rel = contain_root.relative_to(rel_root)
                        if pre_rel == contain_rel or not pre_rel.is_relative_to(contain_rel):
                            continue
                    cand = raw_cand.resolve()
                    if (
                        cand != contain_root and cand.is_relative_to(contain_root)
                        and cand != rel_root and cand.is_relative_to(rel_root)
                        and cand.is_file() and cand.suffix.lower() in ALLOWED_MEDIA_EXTENSIONS
                        and not is_sensitive_filename(cand.name)
                    ):
                        return _call_sign_fn(sign_fn, scope_lbl, str(cand.relative_to(rel_root)).replace("\\", "/"), ttl_seconds=ttl_seconds) + title_suffix
                except Exception:
                    continue
        return target_path_str

    rewritten = re.sub(r"!\[(.*?)\]\(([^)]+)\)", lambda m: f"![{m.group(1)}]({_replace_target(m.group(2), preserve_title=True)})", md_content)
    return re.sub(r"(<img\b[^>]*?\bsrc=[\"'])([^\"']+)([\"'][^>]*>)", lambda m: f"{m.group(1)}{_replace_target(m.group(2), preserve_title=False)}{m.group(3)}", rewritten, flags=re.IGNORECASE)


def rewrite_markdown_media_links(md_content: str, conv_id: str, ws_path: str = "", ttl_seconds: int = 604800, brain_dir: Path | None = None) -> str:
    """Rewrite local file:///... and relative image references into 7-day signed /web/media/ URLs."""
    if not md_content or not conv_id or not validate_conv_id(conv_id):
        return md_content or ""
    eff_brain = brain_dir if brain_dir is not None else cfg.AGY_BRAIN_DIR
    raw_s_dir = eff_brain / conv_id
    if raw_s_dir.is_symlink() or not (s_brain_dir := raw_s_dir.resolve()).is_relative_to(eff_brain.resolve()):
        return md_content
    ws_dir = Path(ws_path).resolve() if (ws_path and is_allowed_workspace_dir(ws_path)) else None
    roots: list[tuple[Path, str, Path, Path]] = [(s_brain_dir, f"brain:{conv_id}", s_brain_dir, s_brain_dir)]
    if ws_dir is not None:
        roots.append((ws_dir, f"repo:{ws_dir.name or 'repo'}", ws_dir, ws_dir))
    return _rewrite_md_media_targets(md_content, roots, ttl_seconds=ttl_seconds)


def _scan_upload_batches(scratch_dir: Path, s_res: Path, scope: str, prompt_prefix: str, proj_res: Path | None = None, sign_fn: Any = None, collect_docs: bool = False) -> tuple[list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]:
    """Scan `scratch/uploads_*` batches with symlink, containment, and sensitive-filename guards."""
    batches, visuals, docs = [], [], []
    if collect_docs and proj_res is not None:
        for item in sorted(scratch_dir.iterdir(), key=lambda p: p.name.lower()):
            if item.is_symlink() or not item.is_file() or item.suffix.lower() != ".md":
                continue
            res_item = item.resolve()
            if res_item != s_res and res_item.is_relative_to(s_res) and not is_sensitive_filename(item.name) and not is_sensitive_filename(res_item.name):
                st = res_item.stat()
                if st.st_size <= _MAX_DOC_BYTES:
                    raw_t = res_item.read_text(encoding="utf-8", errors="replace")
                    docs.append({"name": item.name, "rel_path": f"scratch/{item.name}", "folder_name": "", "scope": scope, "size": int(st.st_size), "mtime": float(st.st_mtime), "type": "scratchpad_doc", "content": _rewrite_md_media_targets(raw_t, [(s_res, scope, proj_res, s_res), (proj_res, scope, proj_res, s_res)], sign_fn=sign_fn), "raw_content": raw_t})
    subdirs = sorted([d for d in scratch_dir.iterdir() if d.is_dir() and not d.is_symlink() and d.name.startswith("uploads_") and d.resolve() != s_res and d.resolve().is_relative_to(s_res)], key=lambda p: p.stat().st_mtime, reverse=True)
    for sd in subdirs:
        sd_res, files_meta, signed_images, total_size, idx_full, idx_prev = sd.resolve(), [], [], 0, "", ""
        for item in sorted(sd.iterdir(), key=lambda p: p.name.lower()):
            if item.is_symlink() or not item.is_file():
                continue
            res_item = item.resolve()
            if res_item == sd_res or not res_item.is_relative_to(sd_res) or not res_item.is_relative_to(s_res) or is_sensitive_filename(item.name) or is_sensitive_filename(res_item.name):
                continue
            st = res_item.stat()
            sz, rel = int(st.st_size), f"scratch/{sd.name}/{item.name}"
            total_size += sz
            is_img = res_item.suffix.lower() in ALLOWED_MEDIA_EXTENSIONS
            s_url = _call_sign_fn(sign_fn, scope, rel) if is_img else ""
            files_meta.append({"name": item.name, "rel_path": rel, "size": sz, "is_image": is_img, "thumbnail_url": s_url, **({"signed_url": s_url} if proj_res is not None and s_url else {})})
            if is_img and s_url:
                vis = {"name": item.name, "rel_path": rel, "scope": scope, "mtime": float(st.st_mtime), "signed_url": s_url, **({"category": "repo_asset", "source": "project_scratchpad", "is_scratchpad": True, "size": sz, "bytes": sz} if proj_res is not None else {})}
                signed_images.append(vis); visuals.append(vis)
            if (item.name.upper() == "INDEX.MD" or (collect_docs and res_item.suffix.lower() == ".md")) and sz <= _MAX_DOC_BYTES:
                raw_t = res_item.read_text(encoding="utf-8", errors="replace")
                rew_t = _rewrite_md_media_targets(raw_t, [(sd_res, scope, proj_res, s_res), (s_res, scope, proj_res, s_res), (proj_res, scope, proj_res, s_res)], sign_fn=sign_fn) if proj_res is not None else raw_t
                if collect_docs and res_item.suffix.lower() == ".md":
                    docs.append({"name": item.name, "rel_path": rel, "folder_name": sd.name, "scope": scope, "size": sz, "mtime": float(st.st_mtime), "type": "scratchpad_index" if item.name.upper() == "INDEX.MD" else "scratchpad_doc", "content": rew_t, "raw_content": raw_t})
                if item.name.upper() == "INDEX.MD":
                    idx_full, idx_prev = rew_t, rew_t[:4000]
        non_idx, sd_st = len([f for f in files_meta if f["name"].upper() != "INDEX.MD"]), sd_res.stat()
        batch: dict[str, Any] = {"folder_name": sd.name, "created_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(sd_st.st_mtime)), "mtime": sd_st.st_mtime, "total_size": total_size, "file_count": len(files_meta), "files": files_meta, "signed_images": signed_images, "app_prompt": f"Evaluate the {non_idx} uploaded files in {prompt_prefix}/{sd.name}/ (see INDEX.md for sequence order).", "index_rel_path": f"scratch/{sd.name}/INDEX.md", "index_preview": idx_prev}
        if proj_res is not None:
            batch.update({"relative_folder": f"scratch/{sd.name}", "project_slug": scope.split(":", 1)[1], "media_scope": scope, "index_content": idx_full})
        batches.append(batch)
    visuals.sort(key=lambda v: float(v.get("mtime") or 0.0), reverse=True)
    return batches, visuals, docs


def scan_session_uploads(conv_id: str, brain_dir: Path | None = None) -> list[dict[str, Any]]:
    """Scan scratch/uploads_YYYYMMDD_HHMMSS[_label] directories for a session."""
    if not conv_id or not validate_conv_id(conv_id):
        return []
    raw_brain = brain_dir if brain_dir is not None else cfg.AGY_BRAIN_DIR
    conv_root = raw_brain / conv_id
    scratch_dir = conv_root / "scratch"
    if not conv_root.is_dir() or conv_root.is_symlink() or not conv_root.resolve().is_relative_to(raw_brain.resolve()) or not scratch_dir.is_dir() or scratch_dir.is_symlink():
        return []
    s_res = scratch_dir.resolve()
    if not s_res.is_relative_to(conv_root.resolve()):
        return []
    try:
        return _scan_upload_batches(scratch_dir, s_res, f"brain:{conv_id}", f"~/.gemini/antigravity/brain/{conv_id}/scratch")[0]
    except Exception:
        return []


def scan_session_artifacts(conv_id: str, brain_dir: Path | None = None) -> list[dict[str, Any]]:
    """Scan markdown artifacts and handoffs in session brain folder."""
    if not conv_id or not validate_conv_id(conv_id):
        return []
    raw_brain = brain_dir if brain_dir is not None else cfg.AGY_BRAIN_DIR
    b_dir = raw_brain / conv_id
    if not b_dir.is_dir() or b_dir.is_symlink() or not b_dir.resolve().is_relative_to(raw_brain.resolve()):
        return []
    b_res, artifacts = b_dir.resolve(), []
    try:
        scan_dirs: list[tuple[Path, str]] = [(b_res, "")]
        scratch_dir = b_dir / "scratch"
        if scratch_dir.is_dir() and not scratch_dir.is_symlink() and (s_res := scratch_dir.resolve()).is_relative_to(b_res):
            scan_dirs.append((s_res, "scratch/"))
        for folder_res, prefix in scan_dirs:
            for item in folder_res.iterdir():
                if item.is_symlink() or not item.is_file() or item.suffix.lower() != ".md":
                    continue
                res_item = item.resolve()
                if res_item == folder_res or not res_item.is_relative_to(folder_res) or is_sensitive_filename(res_item.name):
                    continue
                st, rel_p = res_item.stat(), f"{prefix}{item.name}"
                artifacts.append({"name": rel_p, "rel_path": rel_p, "size": st.st_size, "mtime": st.st_mtime, "type": ("handoff" if "handoff" in item.name.lower() else "scratch") if prefix else "artifact"})
    except Exception:
        pass
    artifacts.sort(key=lambda a: a["mtime"], reverse=True)
    return artifacts


def _resolve_scratchpad_dirs(brain_dir: Path | None, project_slug: str) -> tuple[str, tuple[Path, Path, Path] | None, str]:
    """Resolve symlink-free `(proj_res, scratch_dir, s_res)` for `.projects/<clean_slug>/scratch`."""
    raw = (project_slug or "").strip()
    if any(tok in raw for tok in ("..", "/", "\\", "\x00")) or not (clean_slug := canonicalize_project_slug(raw)):
        return "", None, "invalid"
    raw_brain = Path(brain_dir) if brain_dir is not None else cfg.AGY_BRAIN_DIR
    projects_dir, proj_dir = raw_brain / ".projects", raw_brain / ".projects" / clean_slug
    scratch_dir = proj_dir / "scratch"
    if projects_dir.is_symlink() or proj_dir.is_symlink() or scratch_dir.is_symlink():
        return clean_slug, None, "symlink"
    if not scratch_dir.is_dir():
        return clean_slug, None, "missing"
    try:
        b_res, p_res, proj_res, s_res = raw_brain.resolve(), projects_dir.resolve(), proj_dir.resolve(), scratch_dir.resolve()
        if not (p_res.is_relative_to(b_res) and proj_res != p_res and proj_res.is_relative_to(p_res) and s_res != proj_res and s_res.is_relative_to(proj_res)):
            return clean_slug, None, "traversal"
        return clean_slug, (proj_res, scratch_dir, s_res), ""
    except OSError:
        return clean_slug, None, "missing"


def scan_project_scratchpad_uploads(brain_dir: Path | None, project_slug: str, sign_fn: Any = None) -> dict[str, Any]:
    """Scan `<brain_dir>/.projects/<clean_slug>/scratch/uploads_*` for batches, signed media, and docs."""
    empty: dict[str, Any] = {"upload_batches": [], "visual_artifacts": [], "docs": []}
    clean_slug, dirs, _ = _resolve_scratchpad_dirs(brain_dir, project_slug)
    if not clean_slug or dirs is None:
        return empty
    proj_res, scratch_dir, s_res = dirs
    try:
        batches, visuals, docs = _scan_upload_batches(scratch_dir, s_res, f"project:{clean_slug}", f"~/.gemini/antigravity/brain/.projects/{clean_slug}/scratch", proj_res=proj_res, sign_fn=sign_fn, collect_docs=True)
        return {"upload_batches": batches, "visual_artifacts": visuals, "docs": docs}
    except Exception:
        return empty


def build_project_scratchpad_bucket_payload(brain_dir: Path | None, project_raw: str, sign_fn: Any = None) -> dict[str, Any]:
    """Assemble project scratchpad bucket payload with symlink/traversal guards."""
    clean_slug, dirs, err_kind = _resolve_scratchpad_dirs(brain_dir, project_raw)
    if not clean_slug:
        return {"ok": False, "error": "Invalid project slug", "status_code": 403 if any(t in (project_raw or "") for t in ("..", "/", "\\", "\x00")) else 400}
    if err_kind in ("symlink", "traversal"):
        return {"ok": False, "error": "Symlink or path traversal rejected", "status_code": 403}
    scan = scan_project_scratchpad_uploads(brain_dir, clean_slug, sign_fn=sign_fn) if dirs is not None else {"upload_batches": [], "visual_artifacts": [], "docs": []}
    return {"ok": True, "project_slug": clean_slug, "slug": clean_slug, "media_scope": f"project:{clean_slug}", "batches": scan["upload_batches"], "upload_batches": scan["upload_batches"], "visual_artifacts": scan["visual_artifacts"], "docs": scan["docs"], "scratchpad_captures": len(scan["visual_artifacts"]), "index_markdown": scan["docs"][0]["content"] if scan["docs"] else ""}


def read_project_scratchpad_file(brain_dir: Path | None, project_raw: str, rel_path: str, sign_fn: Any = None) -> tuple[int, dict[str, Any]]:
    """Safely fetch a project scratchpad file with traversal, symlink, sensitive-file, and 10 MB guards."""
    if not project_raw or not rel_path or "\x00" in project_raw or "\x00" in rel_path:
        return 400, {"ok": False, "error": "Missing or invalid project or path"}
    clean_slug, dirs, err_kind = _resolve_scratchpad_dirs(brain_dir, project_raw)
    if not clean_slug:
        return (403 if any(t in project_raw for t in ("..", "/", "\\")) else 400), {"ok": False, "error": "Invalid project slug"}
    clean_rel = rel_path.strip().lstrip("/")
    cand_rel = clean_rel[len("scratch/"):] if clean_rel.startswith("scratch/") else clean_rel
    if not cand_rel or "\\" in clean_rel or ".." in Path(clean_rel).parts or is_sensitive_filename(clean_rel):
        return 403, {"ok": False, "error": "Path traversal or sensitive file rejected"}
    if err_kind in ("symlink", "traversal"):
        return 403, {"ok": False, "error": "Symlink or traversal rejected"}
    if dirs is None:
        return 404, {"ok": False, "error": "Project scratchpad not found"}
    proj_res, scratch_dir, s_res = dirs
    cur = scratch_dir
    for seg in Path(cand_rel).parts:
        cur = cur / seg
        if cur.is_symlink() or is_sensitive_filename(seg):
            return 403, {"ok": False, "error": "Symlink or sensitive file rejected"}
    target = cur.resolve()
    if target == s_res or not target.is_relative_to(s_res):
        return 403, {"ok": False, "error": "Path escapes scratchpad boundary"}
    if not target.is_file():
        return 404, {"ok": False, "error": "File not found"}
    if target.is_symlink() or is_sensitive_filename(target.name):
        return 403, {"ok": False, "error": "Sensitive or symlink file rejected"}
    try:
        st = target.stat()
        if st.st_size > _MAX_DOC_BYTES:
            return 413, {"ok": False, "error": "File exceeds 10 MB preview limit"}
        raw_t = target.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return 500, {"ok": False, "error": "Failed reading scratchpad file"}
    scope = f"project:{clean_slug}"
    return 200, {"ok": True, "project_slug": clean_slug, "rel_path": f"scratch/{cand_rel}", "content": _rewrite_md_media_targets(raw_t, [(target.parent, scope, proj_res, s_res), (s_res, scope, proj_res, s_res), (proj_res, scope, proj_res, s_res)], sign_fn=sign_fn), "raw_content": raw_t, "size": st.st_size, "mtime": st.st_mtime}
