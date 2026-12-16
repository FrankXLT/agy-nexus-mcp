/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Optional-Text Tap-to-Pin Image Markers & Companion Note Tray */
(() => {
  "use strict";
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const MAX_PINS = 50, MAX_NOTE = 500, MAX_COMP = 4000, DRAG_PX = 4;
  const SCOPE_RE = /^(brain:[a-zA-Z0-9_-]+|repo:[a-zA-Z0-9_.-]+)$/;
  const ROW_ST = { display: "flex", flexWrap: "wrap", alignItems: "center", gap: "0.4rem", minInlineSize: "0" };
  const SEP_ST = Object.assign({ paddingBlockStart: "0.35rem", borderBlockStart: "1px solid var(--border-hairline, #E2E8F0)" }, ROW_ST);
  const DOT_BASE = { position: "absolute", borderRadius: "999px", padding: "0", display: "inline-flex", alignItems: "center", justifyContent: "center", fontFamily: "var(--font-mono)", fontSize: "11px", fontWeight: "700", lineHeight: "1", pointerEvents: "auto" };
  const demoStore = new Map();
  let st = freshState();

  function freshState() {
    return {
      mounted: false, mountToken: 0, stageEl: null, bodyEl: null, metaEl: null, canvasEl: null, imgEl: null, overlayEl: null,
      item: null, pins: [], companionNote: "", selectedId: null, pinMode: true, companionOpen: false, persistent: false, cid: "",
      scope: "", relPath: "", storeKey: "", opChain: Promise.resolve(), nudgeTimer: null, drag: null, tap: null, suppressClickId: "",
      idAliases: new Map(), deletedIds: new Set(), localSeq: 0, trayEl: null, liveEl: null, cMap: null, dMap: null,
    };
  }
  const clampPct = (v) => { const n = Number(v); if (!Number.isFinite(n)) return 0; const c = Math.round(Math.max(0, Math.min(100, n)) * 100) / 100; return c === 0 ? 0 : c; };
  const isDark = () => String(document?.documentElement?.dataset?.theme || V9.state?.theme || "").startsWith("dark");
  const isCoarse = () => Boolean(typeof window.matchMedia === "function" && window.matchMedia("(pointer: coarse)").matches);
  const announce = (msg) => { if (st.liveEl && msg) st.liveEl.textContent = String(msg); };
  const styleEl = (node, obj) => { if (node && node.style && obj) Object.assign(node.style, obj); return node; };
  const clearNode = (node) => { while (node && node.firstChild) node.removeChild(node.firstChild); };
  const $id = (id) => document.getElementById(id);
  const normRel = (s) => String(s || "").replace(/\\/g, "/").replace(/^\/+/, "");
  const getImgRect = () => { const r = st.imgEl?.getBoundingClientRect?.(); return r && r.width > 0 && r.height > 0 ? r : null; };
  function mk(tag, cls, attrs, text, styles) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (attrs) Object.keys(attrs).forEach((k) => { if (attrs[k] != null) n.setAttribute(k, String(attrs[k])); });
    if (text != null) n.textContent = String(text);
    return styleEl(n, styles);
  }
  function mkBtn(id, cls, text, onClick, attrs, styles) {
    const b = mk("button", cls, Object.assign({ type: "button", id }, attrs || {}), text, styles);
    if (onClick) b.addEventListener("click", onClick);
    return b;
  }
  function clonePins(list) {
    if (!Array.isArray(list)) return [];
    return list.filter((p) => p && typeof p === "object").map((p, i) => ({
      id: String(p.id || `pin_${i + 1}`), num: i + 1, x_pct: clampPct(p.x_pct), y_pct: clampPct(p.y_pct), note: String(p.note || "").trim().slice(0, MAX_NOTE),
    }));
  }
  function parseMediaUrl(rawUrl) {
    const raw = String(rawUrl || "").trim(), m = raw.match(/\/web\/media\/[^/]+\/[^/]+\/([^/?#]+)\/([^?#]+)/i);
    if (m) { try { return { scope: decodeURIComponent(m[1]), relPath: normRel(decodeURIComponent(m[2])) }; } catch (_e) { return null; } }
    const q = raw.indexOf("?");
    if (q >= 0 && typeof URLSearchParams === "function") {
      const sp = new URLSearchParams(raw.slice(q + 1)), sc = (sp.get("scope") || "").trim(), rp = normRel(sp.get("rel_path") || sp.get("path") || "");
      if (sc && rp) return { scope: sc, relPath: rp };
    }
    return null;
  }
  const isLiveAuth = () => Boolean(!V9.state?.demoMode && !V9.isStaticShowcase?.() && (typeof V9.isLiveAuthenticated === "function" ? V9.isLiveAuthenticated() : (V9.state?.sessionUnlocked || V9.state?.passphrase)));
  function resolveIdentity(item) {
    const liveAuth = isLiveAuth(), cid = String(V9.state?.selectedSession || "").trim();
    let scope = String(item?.scope || "").trim(), relPath = String(item?.rel_path || "").trim();
    const isMediaOrHttp = (v) => /^https?:|^\/web\/media\//i.test(v);
    if (!scope || isMediaOrHttp(relPath)) { const p = parseMediaUrl(item?.signed_url || item?.url || relPath); if (p) { scope = scope || p.scope; relPath = p.relPath; } }
    relPath = normRel(relPath);
    const persistent = Boolean(liveAuth && cid && SCOPE_RE.test(scope) && relPath && !/^https?:/i.test(relPath));
    return { persistent, cid, scope, relPath, storeKey: scope && relPath ? `${scope}::${relPath}` : String(item?.signed_url || item?.url || item?.name || "preview") };
  }
  function findBucketPeers(item, scope, relPath) {
    const b = V9.state?.bucket;
    return b ? [...(b.visual_artifacts || []), ...(b.repo_visual_assets || [])].filter((c) => c === item || (scope && relPath && c?.scope === scope && normRel(c.rel_path) === relPath)) : [];
  }
  function syncExternalState() {
    if (!st.item) return;
    const cleanPins = clonePins(st.pins), cleanComp = String(st.companionNote || "").trim().slice(0, MAX_COMP);
    Object.assign(st.item, { pins: cleanPins, pin_count: cleanPins.length, companion_note: cleanComp });
    const summary = { scope: st.scope, rel_path: st.relPath, pins: cleanPins, pin_count: cleanPins.length, companion_note: cleanComp };
    if (!st.persistent && st.storeKey) demoStore.set(st.storeKey, { pins: clonePins(cleanPins), companion_note: cleanComp });
    findBucketPeers(st.item, st.scope, st.relPath).forEach((p) => { if (p !== st.item) Object.assign(p, { pins: clonePins(cleanPins), pin_count: cleanPins.length, companion_note: cleanComp }); });
    V9.Gallery?.syncItemPins?.(st.item, summary);
  }
  function resolveWithMap(map, id) { let c = String(id || ""); while (map.has(c)) c = map.get(c); return c; }
  const resolveId = (id) => resolveWithMap(st.idAliases, id);
  const findPin = (id) => st.pins.find((p) => resolveId(p.id) === resolveId(id)) || null;
  function handleApiError(err, rollbackPins, rollbackSel) {
    if (err && (err.status === 401 || err.status === 403)) V9.handleUnauthorized?.("Session locked (401) — enter passphrase to save pins.");
    else { const msg = (err && err.message) || "Pin request failed"; V9.showToast?.(`Pin update failed: ${msg}`); announce(`Pin update failed: ${msg}`); }
    if (rollbackPins) { st.pins = rollbackPins; st.selectedId = rollbackSel ?? null; syncExternalState(); renderPins(); }
  }

  function runRemoteOp(payload, onOk, onErr, ctx) {
    const c = ctx || st;
    if (!c.persistent || typeof V9.apiFetch !== "function") return;
    const { cid, scope, relPath, mountToken: tok, idAliases } = c, url = `/web/api/sessions/${encodeURIComponent(cid)}/pins`;
    const next = (ctx ? c.opChain : st.opChain).then(async () => {
      try {
        const body = Object.assign({ scope, rel_path: relPath }, payload);
        if (body.pin_id) body.pin_id = resolveWithMap(idAliases, body.pin_id);
        const res = await V9.apiFetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
        if (onOk) onOk(res, tok === st.mountToken && st.mounted);
      } catch (err) { if (tok === st.mountToken && st.mounted) { if (onErr) onErr(err); else handleApiError(err); } }
    }).catch(() => {});
    if (ctx) c.opChain = next; else st.opChain = next;
  }
  function mergeServerPins(serverPins, localPins) {
    const byId = new Map(localPins.map((p) => [resolveId(p.id), p]));
    const merged = clonePins(serverPins.filter((sp) => !st.deletedIds.has(String(sp.id)))).map((sp) => {
      const lp = byId.get(sp.id); return lp ? Object.assign({}, sp, { x_pct: lp.x_pct, y_pct: lp.y_pct, note: lp.note }) : sp;
    });
    const pending = localPins.filter((p) => String(resolveId(p.id)).startsWith("pin_local_") && !st.deletedIds.has(String(p.id)));
    return clonePins([...merged, ...pending]);
  }
  function addPin(xPct, yPct) {
    if (!st.mounted || !st.item) return;
    if (st.pins.length >= MAX_PINS) { const msg = `Maximum of ${MAX_PINS} pins per image reached.`; V9.showToast?.(msg); announce(msg); return; }
    const prevPins = clonePins(st.pins), prevSel = st.selectedId, tempId = `pin_local_${++st.localSeq}`;
    const nextPin = { id: tempId, num: st.pins.length + 1, x_pct: clampPct(xPct), y_pct: clampPct(yPct), note: "" };
    st.pins = [...st.pins, nextPin]; st.selectedId = null;
    syncExternalState(); renderPins(); announce(`Added pin #${nextPin.num} at ${nextPin.x_pct}%, ${nextPin.y_pct}%.`);
    const aliases = st.idAliases;
    runRemoteOp({ action: "add", x_pct: nextPin.x_pct, y_pct: nextPin.y_pct, note: "" }, (res, alive) => {
      if (res?.pin?.id) aliases.set(tempId, String(res.pin.id));
      if (!alive) return;
      const live = st.pins.find((p) => resolveId(p.id) === resolveId(tempId));
      if (live && res?.pin?.id) live.id = String(res.pin.id);
      if (res?.image?.pins && (!st.drag || st.drag.pinId !== tempId)) st.pins = mergeServerPins(res.image.pins, st.pins);
      syncExternalState(); if (!st.drag) renderPins();
    }, (err) => handleApiError(err, prevPins, prevSel));
  }
  function commitPinMove(pinId, xPct, yPct, ctx) {
    const nx = clampPct(xPct), ny = clampPct(yPct);
    if (!ctx) {
      const pin = findPin(pinId);
      if (pin) { pin.x_pct = nx; pin.y_pct = ny; syncExternalState(); applyPinVisualPos(pin, nx, ny); announce(`Moved pin #${pin.num} to ${nx}%, ${ny}%.`); }
    }
    runRemoteOp({ action: "update", pin_id: pinId, x_pct: nx, y_pct: ny }, (_r, alive) => { if (alive) syncExternalState(); }, null, ctx);
  }
  function savePinNote(pinId, rawNote) {
    const pin = findPin(pinId); if (!pin) return;
    const prevPins = clonePins(st.pins), clean = String(rawNote || "").trim().slice(0, MAX_NOTE);
    pin.note = clean; syncExternalState(); renderPins();
    announce(clean ? `Saved note for pin #${pin.num}.` : `Cleared note for pin #${pin.num}.`);
    runRemoteOp({ action: "update", pin_id: pinId, note: clean }, null, (err) => handleApiError(err, prevPins, st.selectedId));
  }
  function removePin(pinId) {
    const target = findPin(pinId); if (!target) return;
    const prevPins = clonePins(st.pins), prevSel = st.selectedId, removedNum = target.num, targetId = resolveId(target.id);
    if (st.nudgeTimer && resolveId(st.nudgeTimer.pinId) === targetId) { clearTimeout(st.nudgeTimer.tid); st.nudgeTimer = null; }
    const act = document?.activeElement, wasOv = Boolean(act && st.overlayEl?.contains?.(act)), wasInsp = Boolean(act && $id("v9PinInspector")?.contains?.(act));
    st.deletedIds.add(targetId);
    st.pins = clonePins(st.pins.filter((p) => resolveId(p.id) !== targetId));
    if (st.selectedId && resolveId(st.selectedId) === targetId) st.selectedId = null;
    syncExternalState(); renderPins();
    announce(`Removed pin #${removedNum}. ${st.pins.length} ${st.pins.length === 1 ? "pin" : "pins"} remaining.`);
    if (wasOv) (st.overlayEl?.querySelector?.(`.v9-pin-marker:nth-of-type(${Math.min(removedNum, st.pins.length)})`) || $id("v9PinModeBtn"))?.focus?.();
    else if (wasInsp) $id("v9PinModeBtn")?.focus?.();
    runRemoteOp({ action: "delete", pin_id: targetId }, (res, alive) => {
      if (alive && res?.image?.pins) { st.pins = mergeServerPins(res.image.pins, st.pins); syncExternalState(); renderPins(); }
    }, (err) => { st.deletedIds.delete(targetId); handleApiError(err, prevPins, prevSel); });
  }
  function saveCompanionNote(rawNote) {
    if (!st.mounted || !st.item) return;
    const prevComp = st.companionNote, clean = String(rawNote || "").trim().slice(0, MAX_COMP);
    st.companionNote = clean; syncExternalState(); updateTrayControls();
    announce(clean ? "Saved companion markdown note." : "Cleared companion markdown note.");
    runRemoteOp({ action: "companion_note", companion_note: clean }, null, (err) => { st.companionNote = prevComp; syncExternalState(); updateTrayControls(); handleApiError(err); });
  }
  function selectPin(pinId) { const p = findPin(pinId); st.selectedId = p ? p.id : null; renderPins(); if (p) announce(`Selected pin #${p.num} at ${p.x_pct}%, ${p.y_pct}%.`); }
  function flushPendingNudge() {
    if (!st.nudgeTimer) return;
    const p = st.nudgeTimer; clearTimeout(p.tid); st.nudgeTimer = null;
    commitPinMove(p.pinId, p.xPct, p.yPct, p.ctx && p.ctx.mountToken === st.mountToken && st.mounted ? null : p.ctx);
  }
  function applyPinVisualPos(pin, x, y) {
    styleEl(st.overlayEl?.querySelector?.(`[data-pin-id="${pin.id}"]`), { left: `${x}%`, top: `${y}%` });
    styleEl(st.overlayEl?.querySelector?.(`[data-pin-rm-id="${pin.id}"]`), { left: `${x}%`, top: `${y}%` });
    const badge = $id("v9PinBadge");
    if (badge && st.selectedId && resolveId(st.selectedId) === resolveId(pin.id)) badge.textContent = `#${pin.num} (${x}%, ${y}%)`;
  }
  function nudgePin(pinId, dx, dy) {
    const pin = findPin(pinId); if (!pin) return;
    pin.x_pct = clampPct(pin.x_pct + dx); pin.y_pct = clampPct(pin.y_pct + dy); st.selectedId = pin.id;
    applyPinVisualPos(pin, pin.x_pct, pin.y_pct); syncExternalState(); announce(`Moved pin #${pin.num} to ${pin.x_pct}%, ${pin.y_pct}%.`);
    if (st.nudgeTimer && resolveId(st.nudgeTimer.pinId) !== resolveId(pin.id)) flushPendingNudge();
    if (st.nudgeTimer) clearTimeout(st.nudgeTimer.tid);
    const ctx = { persistent: st.persistent, cid: st.cid, scope: st.scope, relPath: st.relPath, mountToken: st.mountToken, idAliases: st.idAliases, opChain: st.opChain };
    st.nudgeTimer = { pinId: pin.id, xPct: pin.x_pct, yPct: pin.y_pct, ctx, tid: setTimeout(() => { st.nudgeTimer = null; if (st.mounted && findPin(pin.id)) commitPinMove(pin.id, pin.x_pct, pin.y_pct); }, 180) };
  }

  const evtMap = (el, map, on) => { if (el && map) Object.keys(map).forEach((k) => el[on ? "addEventListener" : "removeEventListener"](k, map[k])); };

  function buildMarkerNode(pin, isSel, dark) {
    const sz = isCoarse() ? "30px" : "26px", lbl = pin.note ? `Pin #${pin.num} at ${pin.x_pct}%, ${pin.y_pct}%: ${pin.note}` : `Pin #${pin.num} at ${pin.x_pct}%, ${pin.y_pct}%`;
    const btn = mk("button", `v9-pin-marker${isSel ? " is-selected" : ""}${pin.note ? " has-note" : ""}`, { type: "button", "data-pin-id": pin.id, "aria-pressed": String(isSel), "aria-label": lbl, title: lbl }, String(pin.num), Object.assign({}, DOT_BASE, {
      left: `${pin.x_pct}%`, top: `${pin.y_pct}%`, transform: "translate(-50%, -50%)", touchAction: "none", userSelect: "none", webkitUserSelect: "none",
      minInlineSize: sz, minBlockSize: sz, inlineSize: sz, blockSize: sz, cursor: "grab", zIndex: isSel ? "4" : "2",
      background: isSel ? "var(--accent-primary, #1D4ED8)" : "var(--bg-surface, #FFFFFF)", color: isSel ? (dark ? "#090D16" : "#FFFFFF") : "var(--text-primary, #0F172A)",
      border: isSel ? "2px solid var(--bg-surface, #FFFFFF)" : "2px solid var(--accent-primary, #1D4ED8)",
      boxShadow: isSel ? "0 0 0 2px var(--accent-primary, #1D4ED8), 0 3px 10px rgba(9,13,22,0.45)" : "0 0 0 2px var(--bg-surface, #FFFFFF), 0 2px 6px rgba(9,13,22,0.35)",
    }));
    if (pin.note) btn.appendChild(mk("span", "v9-pin-note-dot", { "aria-hidden": "true" }, null, { position: "absolute", insetBlockEnd: "-2px", insetInlineEnd: "-2px", inlineSize: "7px", blockSize: "7px", borderRadius: "999px", background: "var(--v9-alert-ochre, #B45309)", border: "1.5px solid var(--bg-surface, #FFFFFF)", pointerEvents: "none" }));
    evtMap(btn, {
      pointerdown: (e) => {
        const rect = (e.button === undefined || e.button === 0) ? getImgRect() : null;
        if (!rect) return;
        e.stopPropagation();
        const cx = rect.left + (pin.x_pct / 100) * rect.width, cy = rect.top + (pin.y_pct / 100) * rect.height;
        st.drag = { pinId: pin.id, marker: btn, pointerId: e.pointerId, startX: e.clientX || 0, startY: e.clientY || 0, grabX: (e.clientX || 0) - cx, grabY: (e.clientY || 0) - cy, origX: pin.x_pct, origY: pin.y_pct, lastX: pin.x_pct, lastY: pin.y_pct, moved: false };
        try { btn.setPointerCapture?.(e.pointerId); } catch (_e) {}
      },
      pointermove: (e) => handleDragMove(e),
      pointerup: (e) => handleDragEnd(e, false),
      pointercancel: (e) => handleDragEnd(e, true),
      lostpointercapture: (e) => handleDragEnd(e, true),
      click: (e) => { e.stopPropagation(); if (st.suppressClickId === pin.id) { st.suppressClickId = ""; return; } selectPin(pin.id); },
    }, true);
    return btn;
  }

  function handleDragMove(e) {
    const d = st.drag;
    if (!d || e.__v9PinHandled || (d.pointerId !== undefined && e.pointerId !== undefined && e.pointerId !== d.pointerId)) return;
    e.__v9PinHandled = true;
    if (!d.moved && Math.hypot((e.clientX || 0) - d.startX, (e.clientY || 0) - d.startY) > DRAG_PX) { d.moved = true; d.marker.classList.add("is-dragging"); d.marker.style.cursor = "grabbing"; }
    const rect = d.moved ? getImgRect() : null;
    if (!rect) return;
    d.lastX = clampPct((((e.clientX || 0) - d.grabX - rect.left) / rect.width) * 100);
    d.lastY = clampPct((((e.clientY || 0) - d.grabY - rect.top) / rect.height) * 100);
    const p = findPin(d.pinId);
    if (p) applyPinVisualPos(p, d.lastX, d.lastY); else styleEl(d.marker, { left: `${d.lastX}%`, top: `${d.lastY}%` });
  }

  function handleDragEnd(e, cancelled) {
    const d = st.drag;
    if (!d || e.__v9PinHandled || (d.pointerId !== undefined && e.pointerId !== undefined && e.pointerId !== d.pointerId)) return;
    e.__v9PinHandled = true; e.stopPropagation?.(); st.drag = null;
    try { if (d.marker.hasPointerCapture?.(e.pointerId)) d.marker.releasePointerCapture(e.pointerId); } catch (_e) {}
    d.marker.classList.remove("is-dragging"); d.marker.style.cursor = "grab";
    if (cancelled) {
      const p = findPin(d.pinId);
      if (p) applyPinVisualPos(p, d.origX, d.origY); else styleEl(d.marker, { left: `${d.origX}%`, top: `${d.origY}%` });
      return;
    }
    st.suppressClickId = d.pinId; setTimeout(() => { if (st.suppressClickId === d.pinId) st.suppressClickId = ""; }, 50);
    if (d.moved) commitPinMove(d.pinId, d.lastX, d.lastY); else selectPin(d.pinId);
  }

  function renderPins() {
    if (!st.mounted || !st.overlayEl) return;
    const focusedId = document?.activeElement?.getAttribute?.("data-pin-id") || "";
    clearNode(st.overlayEl);
    const dark = isDark(), selNorm = st.selectedId ? resolveId(st.selectedId) : "";
    st.pins.forEach((pin) => {
      const isSel = Boolean(selNorm && resolveId(pin.id) === selNorm);
      st.overlayEl.appendChild(buildMarkerNode(pin, isSel, dark));
      if (!isSel) return;
      const rm = mkBtn(null, "v9-pin-quick-rm", "x", (e) => { e.stopPropagation(); removePin(pin.id); }, { "data-pin-rm-id": pin.id, "aria-label": `Remove pin #${pin.num}`, title: `Remove pin #${pin.num}` }, Object.assign({}, DOT_BASE, { left: `${pin.x_pct}%`, top: `${pin.y_pct}%`, transform: "translate(10px, -26px)", minInlineSize: "24px", minBlockSize: "24px", inlineSize: "24px", blockSize: "24px", cursor: "pointer", zIndex: "5", background: "var(--bg-surface, #FFFFFF)", color: "var(--status-danger, #B91C1C)", border: "1.5px solid var(--status-danger, #B91C1C)", boxShadow: "0 2px 6px rgba(9,13,22,0.35)" }));
      rm.addEventListener("pointerdown", (e) => e.stopPropagation());
      st.overlayEl.appendChild(rm);
    });
    if (focusedId && !st.overlayEl.contains?.(document.activeElement)) st.overlayEl.querySelector?.(`[data-pin-id="${focusedId}"]`)?.focus?.();
    updateTrayControls();
  }

  const setPanelVis = (el, open) => {
    if (!el) return;
    el.classList?.toggle?.("hidden", !open);
    el.hidden = !open;
    if (el.style) el.style.display = open ? "flex" : "none";
  };

  function updateTrayControls() {
    if (!st.trayEl) return;
    const modeBtn = $id("v9PinModeBtn"), hintEl = $id("v9PinScopeHint"), chipsEl = $id("v9PinChipList");
    const badgeEl = $id("v9PinBadge"), noteInp = $id("v9PinNoteInput"), rmBtn = $id("v9PinRemoveBtn"), compBtn = $id("v9PinCompanionToggleBtn"), compInp = $id("v9PinCompanionInput");
    if (modeBtn) {
      modeBtn.setAttribute("aria-pressed", String(st.pinMode));
      modeBtn.textContent = st.pinMode ? "Tap image to drop pins · Drag to move" : "Pin drop paused · Tap to enable";
      styleEl(modeBtn, { borderColor: st.pinMode ? "var(--accent-primary, #1D4ED8)" : "", color: st.pinMode ? "var(--accent-primary, #1D4ED8)" : "" });
    }
    if (st.imgEl) styleEl(st.imgEl, { cursor: st.pinMode ? "crosshair" : "auto" });
    if (hintEl) {
      const c = st.pins.length ? `${st.pins.length} ${st.pins.length === 1 ? "pin" : "pins"}` : "No pins";
      const liveAuth = isLiveAuth();
      hintEl.textContent = st.persistent ? `${c} · Saved to session` : (liveAuth ? c : `${c} · Demo preview pins (sign in to persist)`);
    }
    if (chipsEl) {
      clearNode(chipsEl);
      st.pins.forEach((p) => {
        const active = Boolean(st.selectedId && resolveId(st.selectedId) === resolveId(p.id));
        chipsEl.appendChild(mkBtn(null, "v9-nav-btn v9-mono-num", `#${p.num}`, () => selectPin(p.id), { "aria-pressed": String(active) }, { minBlockSize: "28px", padding: "0.1rem 0.42rem", borderColor: active ? "var(--accent-primary)" : "" }));
      });
    }
    const sel = st.selectedId ? findPin(st.selectedId) : null;
    setPanelVis($id("v9PinInspector"), Boolean(sel));
    if (sel && badgeEl && noteInp && rmBtn) {
      badgeEl.textContent = `#${sel.num} (${sel.x_pct}%, ${sel.y_pct}%)`; noteInp.placeholder = `Optional note for #${sel.num}...`;
      if (document?.activeElement !== noteInp) noteInp.value = sel.note || "";
      rmBtn.textContent = `Remove Pin #${sel.num}`;
    }
    if (compBtn) { compBtn.setAttribute("aria-expanded", String(st.companionOpen)); compBtn.textContent = st.companionNote ? "Companion Markdown Note (1)" : "Companion Markdown Note"; }
    setPanelVis($id("v9PinCompanionBody"), Boolean(st.companionOpen));
    if (compInp && document?.activeElement !== compInp) compInp.value = st.companionNote || "";
  }

  function buildTrayDom() {
    $id("v9PinTray")?.remove?.();
    const tray = mk("section", "v9-pin-tray", { id: "v9PinTray", "aria-label": "Image pin annotations" }, null, { display: "flex", flexDirection: "column", gap: "0.45rem", padding: "0.55rem 0.7rem", background: "var(--bg-elevated, #F8FAFC)", border: "1px solid var(--border-subtle, #E2E8F0)", borderRadius: "var(--radius-inner, 4px)", minInlineSize: "0" });
    const bar = mk("div", "v9-pin-tray-bar", { id: "v9PinTrayBar" }, null, Object.assign({ justifyContent: "space-between" }, ROW_ST));
    const left = mk("div", "v9-pin-tray-left", null, null, ROW_ST), right = mk("div", "v9-pin-tray-right", null, null, ROW_ST);
    left.append(mkBtn("v9PinModeBtn", "v9-nav-btn v9-pin-mode-pill", "Tap image to drop pins · Drag to move", () => { st.pinMode = !st.pinMode; updateTrayControls(); }, { "aria-pressed": "true" }, { whiteSpace: "normal", textAlign: "start", maxInlineSize: "100%" }), mk("span", "va-meta-inline", { id: "v9PinScopeHint" }, null, { whiteSpace: "normal" }));
    right.append(mk("div", "v9-pin-chips", { id: "v9PinChipList" }, null, { display: "inline-flex", flexWrap: "wrap", alignItems: "center", gap: "0.25rem" }), mkBtn("v9PinCompanionToggleBtn", "v9-nav-btn", "Companion Markdown Note", () => { st.companionOpen = !st.companionOpen; updateTrayControls(); if (st.companionOpen) $id("v9PinCompanionInput")?.focus?.(); }, { "aria-expanded": "false", "aria-controls": "v9PinCompanionBody" }));
    bar.append(left, right);

    const insp = mk("div", "v9-pin-inspector hidden", { id: "v9PinInspector", hidden: true }, null, Object.assign({}, SEP_ST, { display: "none" }));
    insp.hidden = true;
    const noteInp = mk("input", "v9-input", { id: "v9PinNoteInput", type: "text", maxlength: String(MAX_NOTE), placeholder: "Optional note for #1..." }, null, { flex: "1 1 160px", minInlineSize: "0", minBlockSize: "34px", padding: "0.3rem 0.55rem" });
    noteInp.addEventListener("keydown", (e) => { if (e.key === "Enter" && st.selectedId) { e.preventDefault(); savePinNote(st.selectedId, noteInp.value); } });
    insp.append(mk("span", "v9-warm-pill v9-mono-num", { id: "v9PinBadge" }), mk("label", "v9-sr-only", { for: "v9PinNoteInput" }, "Optional note for selected pin"), noteInp, mkBtn("v9PinNoteSaveBtn", "v9-nav-btn v9-btn-primary", "Save", () => { if (st.selectedId) savePinNote(st.selectedId, noteInp.value); }), mkBtn("v9PinRemoveBtn", "v9-nav-btn v9-btn-danger", "Remove Pin #1", () => { if (st.selectedId) removePin(st.selectedId); }));

    const compBody = mk("div", "v9-pin-companion hidden", { id: "v9PinCompanionBody", hidden: true }, null, Object.assign({}, SEP_ST, { alignItems: "flex-end", display: "none" }));
    compBody.hidden = true;
    const compInp = mk("textarea", "v9-input", { id: "v9PinCompanionInput", rows: "2", maxlength: String(MAX_COMP), placeholder: "Optional companion markdown note for this image..." }, null, { flex: "1 1 220px", minInlineSize: "0", minBlockSize: "48px", padding: "0.35rem 0.55rem", resize: "vertical" });
    compInp.addEventListener("keydown", (e) => { if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) { e.preventDefault(); saveCompanionNote(compInp.value); } });
    compBody.append(mk("label", "v9-sr-only", { for: "v9PinCompanionInput" }, "Companion Markdown Note"), compInp, mkBtn("v9PinCompanionSaveBtn", "v9-nav-btn v9-btn-primary", "Save Note", () => saveCompanionNote(compInp.value)));

    const live = mk("div", "v9-sr-only", { id: "v9PinLiveStatus", role: "status", "aria-live": "polite" });
    tray.append(bar, insp, compBody, live); st.trayEl = tray; st.liveEl = live;
    if (st.stageEl && st.stageEl.parentElement === st.bodyEl && typeof st.stageEl.insertAdjacentElement === "function") st.stageEl.insertAdjacentElement("afterend", tray);
    else if (st.bodyEl) st.bodyEl.appendChild(tray);
  }

  function bindGlobalListeners() {
    st.cMap = {
      pointerdown: (e) => { if (st.mounted && st.pinMode && (e.button === undefined || e.button === 0) && !e.target?.closest?.(".v9-pin-marker, .v9-pin-quick-rm") && (!e.target?.closest || e.target.closest(".v9-pin-img, .v9-pin-overlay"))) st.tap = { pointerId: e.pointerId, startX: e.clientX || 0, startY: e.clientY || 0 }; },
      pointerup: (e) => {
        const tap = st.tap; st.tap = null;
        if (!tap || !st.mounted || !st.pinMode || (tap.pointerId !== undefined && e.pointerId !== undefined && e.pointerId !== tap.pointerId) || e.target?.closest?.(".v9-pin-marker, .v9-pin-quick-rm") || Math.hypot((e.clientX || 0) - tap.startX, (e.clientY || 0) - tap.startY) > DRAG_PX) return;
        const rect = getImgRect();
        if (rect) addPin(((e.clientX - rect.left) / rect.width) * 100, ((e.clientY - rect.top) / rect.height) * 100);
      },
      pointercancel: () => { st.tap = null; },
    };
    st.dMap = {
      pointermove: (e) => handleDragMove(e),
      pointerup: (e) => handleDragEnd(e, false),
      pointercancel: (e) => handleDragEnd(e, true),
      keydown: (e) => {
        if (!st.mounted || e.target?.closest?.("input, textarea, select, [contenteditable]")) return;
        const mEl = e.target?.closest?.(".v9-pin-marker");
        if (e.target?.closest?.("button") && !mEl) return;
        const targetId = mEl ? mEl.getAttribute("data-pin-id") : st.selectedId;
        if (!targetId) return;
        if (e.key === "Delete" || e.key === "Backspace") { e.preventDefault(); e.stopPropagation(); removePin(targetId); return; }
        const step = e.shiftKey ? 5 : 1, d = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] }[e.key];
        if (d) { e.preventDefault(); e.stopPropagation(); nudgePin(targetId, d[0], d[1]); }
      },
    };
    evtMap(st.canvasEl, st.cMap, true); evtMap(document, st.dMap, true);
  }

  function hydrateRemotePins(token) {
    if (!st.persistent || Array.isArray(st.item?.pins) || typeof V9.apiFetch !== "function") return;
    V9.apiFetch(`/web/api/sessions/${encodeURIComponent(st.cid)}/pins?scope=${encodeURIComponent(st.scope)}&rel_path=${encodeURIComponent(st.relPath)}`).then((res) => {
      if (token !== st.mountToken || !st.mounted) return;
      if (Array.isArray(res?.pins)) st.pins = clonePins(res.pins);
      if (typeof res?.companion_note === "string") st.companionNote = res.companion_note.trim().slice(0, MAX_COMP);
      if (st.companionNote) st.companionOpen = true;
      syncExternalState(); renderPins();
    }).catch(() => {});
  }

  function mount(opts) {
    const o = opts && typeof opts === "object" ? opts : {};
    unmount();
    if (o.mode && o.mode !== "single") return;
    const stageEl = o.stageEl || $id("v9LbStage"), bodyEl = o.bodyEl || $id("v9LbBody");
    const canvasEl = o.canvasEl || stageEl?.querySelector?.(".v9-pin-canvas"), imgEl = o.imgEl || stageEl?.querySelector?.(".v9-pin-img, #v9LbImg"), overlayEl = o.overlayEl || canvasEl?.querySelector?.(".v9-pin-overlay");
    if (!o.item || !canvasEl || !imgEl || !overlayEl) return;
    const idInfo = resolveIdentity(o.item), savedDemo = !idInfo.persistent ? demoStore.get(idInfo.storeKey) : null;
    const peerHit = findBucketPeers(o.item, idInfo.scope, idInfo.relPath).find((p) => Array.isArray(p?.pins));
    const seedPins = Array.isArray(o.item.pins) ? o.item.pins : (savedDemo ? savedDemo.pins : (peerHit ? peerHit.pins : []));
    const seedComp = o.item.companion_note || savedDemo?.companion_note || peerHit?.companion_note || "";
    st = freshState();
    Object.assign(st, { mountToken: Date.now() + Math.random(), mounted: true, stageEl, bodyEl, metaEl: o.metaEl || $id("v9LbMeta"), canvasEl, imgEl, overlayEl, item: o.item, persistent: idInfo.persistent, cid: idInfo.cid, scope: idInfo.scope, relPath: idInfo.relPath, storeKey: idInfo.storeKey, pins: clonePins(seedPins), companionNote: String(seedComp || "").trim().slice(0, MAX_COMP), companionOpen: Boolean(seedComp) });
    styleEl(canvasEl, { position: "relative", display: "inline-block", lineHeight: "0", maxInlineSize: o.zoomMode === "native" ? "none" : "100%" });
    styleEl(imgEl, { userSelect: "none", webkitUserSelect: "none" });
    styleEl(overlayEl, { position: "absolute", inset: "0", pointerEvents: "none" });
    buildTrayDom(); bindGlobalListeners(); renderPins(); hydrateRemotePins(st.mountToken);
  }

  function unmount() {
    if (!st.mounted) { $id("v9PinTray")?.remove?.(); return; }
    flushPendingNudge(); evtMap(st.canvasEl, st.cMap, false); evtMap(document, st.dMap, false);
    st.trayEl?.remove?.(); clearNode(st.overlayEl); st = freshState();
  }

  V9.LightboxPins = { mount, unmount, getPins: () => clonePins(st.pins), renderPins };
})();
