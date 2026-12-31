/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Notifications Settings, Live SSE Alerts, Web Push & Lease Approval Modal */
(() => {
  "use strict";
  const root = typeof window !== "undefined" ? window : globalThis;
  const boundEls = typeof WeakSet === "function" ? new WeakSet() : null;
  const TRIGGERS = [["lease_approval", "Remote Lease Approvals"], ["build_status", "Build Complete or Stalled"], ["relay_mention", "Project & @gemini Mentions"], ["quota_alert", "Quota Low < 20% or Refilled"], ["stream_drop_spike", "Stream Disconnect Spikes"]];
  let config = null, notices = [], pendingRequests = [], activePushSub = null;
  const dismissedReqIds = new Set();
  let sseWanted = false, sseAbort = null, sseTimer = null, sseBackoffMs = 2000, sseLeaseSeq = 0;
  let activeModalReqId = "", activeModalReq = null, modalExpiryAtMs = 0, activeModalHasExpiry = false, modalExpiryHandled = false, modalTimer = null, pendingDeepLinkId = "";
  let selectedDurationHours = 4, selectedIdleSeconds = 3600, controlsWired = false, lastVisCheckMs = 0, visListenerBound = false, pendingPollInFlight = null;
  let modalBusy = false, webhookBusy = false, pushBusy = false, swListenerBound = false, syncInFlight = null, openReqInFlightId = "", openReqInFlightPromise = null;
  const PENDING_APPROVE_KEY = "agy_pending_approve_req";
  const SAFE_REQ_RE = /^lreq_[A-Za-z0-9_-]+$/;
  const cleanMeta = (v, maxLen) => String(v || "").replace(/[\x00-\x1f\x7f<>]/g, "").trim().slice(0, maxLen);

  const getV9 = () => { const v9 = root.AgyV9 || root.V9 || {}; if (!root.AgyV9) root.AgyV9 = v9; if (!root.V9) root.V9 = v9; return v9; };
  const getState = () => { const V9 = getV9(); return (V9.state = V9.state || {}); };
  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const getBasePath = () => (typeof getV9().getBasePath === "function" ? String(getV9().getBasePath() || "") : (typeof root.location?.pathname === "string" ? root.location.pathname : "").replace(/\/web(?:\/v9)?(?:\/index\.html)?\/?$/, "")).replace(/\/+$/, "").replace(/^\/{2,}/, "/");
  const isLiveUnlocked = () => {
    const V9 = getV9(), st = getState();
    if (st.demoMode) return false;
    if (typeof st.unlocked === "boolean") return st.unlocked;
    if (typeof V9.isLiveAuthenticated === "function") return Boolean(V9.isLiveAuthenticated());
    if (typeof st.sessionUnlocked === "boolean") return Boolean(st.sessionUnlocked || st.passphrase);
    return Boolean(st.passphrase || root.__AGY_BOOT_AUTH?.unlocked);
  };
  const isPushSupported = () => Boolean(typeof root !== "undefined" && "Notification" in root && typeof navigator !== "undefined" && "serviceWorker" in navigator && "PushManager" in root);
  const syncLiveCount = () => getV9().CatalogBanner?.setLiveCount?.(notices.length);
  function stashPendingApprove(rid, meta) {
    const m = meta && typeof meta === "object" ? meta : {}, id = String(rid || m.request_id || "").trim(); if (!SAFE_REQ_RE.test(id)) return;
    const prev = readPendingApprove(), samePrev = prev && prev.request_id === id ? prev : null; pendingDeepLinkId = id;
    const matchCode = cleanMeta(m.match_code, 16) || (samePrev ? samePrev.match_code : ""), projectName = cleanMeta(m.project_name || m.caller_project, 80) || (samePrev ? samePrev.project_name : "");
    try { root.sessionStorage?.setItem?.(PENDING_APPROVE_KEY, JSON.stringify({ request_id: id, match_code: matchCode, project_name: projectName })); } catch (_e) {}
  }
  function readPendingApprove() {
    try { const raw = root.sessionStorage?.getItem?.(PENDING_APPROVE_KEY); if (raw) { const p = JSON.parse(raw), id = String(p?.request_id || "").trim(); if (SAFE_REQ_RE.test(id) && (!pendingDeepLinkId || pendingDeepLinkId === id)) return { request_id: id, match_code: cleanMeta(p.match_code, 16), project_name: cleanMeta(p.project_name, 80) }; } } catch (_e) {}
    return SAFE_REQ_RE.test(pendingDeepLinkId) ? { request_id: pendingDeepLinkId, match_code: "", project_name: "" } : null;
  }
  function clearPendingApprove() { pendingDeepLinkId = ""; try { root.sessionStorage?.removeItem?.(PENDING_APPROVE_KEY); root.sessionStorage?.removeItem?.("pending_approve_request_id"); } catch (_e) {} }

  function el(tag, className, text, attrs) { const node = document.createElement(tag); if (className) node.className = className; if (text !== undefined && text !== null) node.textContent = String(text); if (attrs) Object.entries(attrs).forEach(([k, v]) => (k === "role" || k.startsWith("aria-") || k.startsWith("data-") ? node.setAttribute(k, String(v)) : (node[k] = v))); return node; }
  function mkBtn(className, text, onClick, attrs) { const b = el("button", className, text, Object.assign({ type: "button" }, attrs || {})); if (typeof onClick === "function") b.addEventListener("click", onClick); return b; }
  function mkToggleRow(rowCls, titleText, inpAttrs, onChange) { const row = el("label", rowCls, null, inpAttrs.id ? { htmlFor: inpAttrs.id } : null), meta = el("span", "v9-toggle-meta"); meta.appendChild(el("span", "v9-toggle-title", titleText)); const inp = el("input", "v9-switch", null, Object.assign({ type: "checkbox" }, inpAttrs)); if (typeof onChange === "function") inp.addEventListener("change", () => onChange(Boolean(inp.checked), inp)); row.append(meta, inp); return row; }
  function bindOnce(node, evt, handler) { if (!node || typeof node.addEventListener !== "function" || (boundEls && boundEls.has(node))) return; if (boundEls) boundEls.add(node); node.addEventListener(evt, handler); }
  async function apiJson(subPath, init) {
    const V9 = getV9(), st = getState(), opts = Object.assign({ credentials: "same-origin" }, init || {});
    if (typeof V9.apiFetch === "function" && !st.apiRoot) return V9.apiFetch(subPath, opts);
    const hdrs = typeof V9.authHeaders === "function" ? V9.authHeaders(opts.headers) : Object.assign({}, opts.headers || {});
    if (st.passphrase && !hdrs["X-Nexus-Passphrase"] && !hdrs["x-nexus-passphrase"]) hdrs["X-Nexus-Passphrase"] = st.passphrase;
    opts.headers = hdrs;
    const res = await fetch(`${getBasePath()}${subPath.startsWith("/") ? subPath : `/${subPath}`}`, opts);
    let data = null; try { data = await res.json(); } catch (_e) {}
    if (!res.ok) { const err = new Error((data && data.error) || `HTTP ${res.status}`); err.status = res.status; if (data?.code) err.code = data.code; throw err; }
    return data;
  }
  const postJson = (subPath, body) => apiJson(subPath, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) });
  function urlBase64ToUint8Array(b64Str) { const clean = String(b64Str || "").trim().replace(/-/g, "+").replace(/_/g, "/"), bin = atob(clean + (clean.length % 4 ? "=".repeat(4 - (clean.length % 4)) : "")), out = new Uint8Array(bin.length); for (let i = 0; i < bin.length; i += 1) out[i] = bin.charCodeAt(i); return out; }
  function setFeedback(id, msg, tone) { const node = getEl(id); if (!node) return; node.textContent = String(msg || "").trim(); node.classList?.toggle?.("is-ok", tone === "ok"); node.classList?.toggle?.("is-error", tone === "error"); if (tone) node.setAttribute?.("data-tone", tone); else node.removeAttribute?.("data-tone"); }
  function formatNoticeTime(ts, iso) { const num = Number(ts), d = Number.isFinite(num) && num > 0 ? new Date(num * 1000) : (iso ? new Date(iso) : null); if (!d || Number.isNaN(d.getTime())) return ""; const V9 = getV9(); return typeof V9?.fmtClock === "function" ? V9.fmtClock(d) : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }); }
  function closeNoticePopover() { getEl("v9NoticePopover")?.classList?.add?.("hidden"); getEl("v9NoticeBtn")?.setAttribute?.("aria-expanded", "false"); getV9().CatalogBanner?.closePopover?.(false); }
  function focusTelemetryNotice(notice) {
    const V9 = getV9(), targetId = String(notice?.data?.focus_target || "v9EfficiencyCard").trim() || "v9EfficiencyCard";
    if (notice?.id) dismissNotice(notice.id); closeNoticePopover(); V9.switchView?.("analytics");
    if (typeof V9.LiveToast?.scrollAndFocusTarget === "function") V9.LiveToast.scrollAndFocusTarget(targetId);
    else (getEl(targetId) || getEl("v9EfficiencyCard"))?.scrollIntoView?.({ behavior: "smooth", block: "nearest" });
  }
  function navigateToNoticeUrl(rawUrl) {
    const s = String(rawUrl || "").trim(); if (!s) return;
    if (s.startsWith("#")) { root.location.hash = s; closeNoticePopover(); return; }
    if (!s.startsWith("/web")) return;
    const qIdx = s.indexOf("?"), hIdx = s.indexOf("#"), reqId = qIdx >= 0 ? new URLSearchParams(s.slice(qIdx + 1, hIdx >= 0 ? hIdx : undefined)).get("lease_request") : "";
    if (reqId) { closeNoticePopover(); handleDeepLinkLease(reqId); return; }
    if (hIdx >= 0) { root.location.hash = s.slice(hIdx); closeNoticePopover(); return; }
    root.location.assign(s);
  }
  function normalizeNotice(raw, fallbackEvent) { if (!raw || typeof raw !== "object") return null; const id = String(raw.id || raw.notice_id || "").trim(); return (!id || raw.dismissed) ? null : Object.assign({}, raw, { id, event: String(raw.event || fallbackEvent || "notice") }); }
  function noticeDedupeKey(n) { const dk = String(n?.dedupe_key || "").trim(); return dk || ((n?.event === "lease_approval" && n?.data?.request_id) ? `lease_approval:${String(n.data.request_id).trim()}` : `${n?.event || "notice"}:${String(n?.title || "").trim()}`); }
  function dedupeNotices(list) { if (!Array.isArray(list)) return []; const seen = new Set(), out = []; for (const n of list.filter((x) => x && typeof x === "object" && !x.dismissed && x.event !== "telemetry_refresh").sort((a, b) => ((Number(b.seq) || 0) - (Number(a.seq) || 0)) || ((Number(b.ts) || 0) - (Number(a.ts) || 0)))) { const k = noticeDedupeKey(n); if (!seen.has(k)) { seen.add(k); out.push(n); if (out.length >= 40) break; } } return out; }
  const resolveReqScope = (src) => { const raw = String(src?.scope || "").trim(), rSc = String(src?.requested_scope || "").trim(); return (src?.request_kind === "write_upgrade" && (!raw || raw === "read_only")) ? ((rSc === "read_handoff" || rSc === "read_write") ? rSc : "read_write") : (raw || "read_only"); };
  function buildReqFromNotice(n) {
    const d = (n && n.data && typeof n.data === "object") ? n.data : {}, rid = String(d.request_id || "").trim();
    if (!rid) return null;
    const ea = Number(d.expires_at), hasEa = Number.isFinite(ea) && ea > 0;
    return Object.assign({ request_id: rid, match_code: String(d.match_code || "----"), status: "PENDING", request_kind: String(d.request_kind || (d.discovery ? "discovery" : "direct")), discovery: Boolean(d.discovery || d.request_kind === "discovery"), create_new_project: Boolean(d.create_new_project || d.request_kind === "new_project"), requested_slug: String(d.requested_slug || ""), requested_query: String(d.requested_query || ""), requested_scope: String(d.requested_scope || ""), caller_project: String(d.caller_project || ""), project_id: String(d.project_id || ""), project_name: String(d.project_name || ""), session_id: String(d.session_id || ""), short_session_id: String(d.short_session_id || ""), session_title: String(d.session_title || ""), chat_label: String(d.chat_label || ""), scope: resolveReqScope(d), standing: Boolean(d.standing), reason: String(d.reason || ""), expires_at: hasEa ? ea : 0 }, hasEa ? { remaining_s: Math.max(0, Math.round(ea - Date.now() / 1000)) } : {});
  }
  function openNoticeItem(n) { if (!n) return; if (n.event === "lease_approval" && n.data?.request_id) { closeNoticePopover(); openRequestById(String(n.data.request_id), true, buildReqFromNotice(n)); } else if (n.data?.focus_target) focusTelemetryNotice(n); else if (n.url) navigateToNoticeUrl(n.url); }
  function renderLiveAlerts() {
    const host = getEl("v9LiveAlertsHost"); if (!host) return; host.textContent = "";
    notices.forEach((n) => {
      const row = el("div", "v9-live-alert", null, { role: "listitem", "data-severity": String(n.severity || "info").toLowerCase(), "data-notice-id": n.id });
      const hdr = el("div", "v9-live-alert-hdr"), actions = el("div", "v9-live-alert-actions");
      hdr.append(el("h4", "v9-live-alert-title", n.title || n.event), el("span", "v9-live-alert-time", formatNoticeTime(n.ts, n.iso)));
      row.appendChild(hdr); if (n.body) row.appendChild(el("p", "v9-live-alert-body", n.body));
      const isFocus = Boolean(n.data?.focus_target);
      if (n.event === "lease_approval" || isFocus || n.url) {
        const lbl = n.event === "lease_approval" ? "Review" : (isFocus ? "View" : "Open");
        actions.appendChild(mkBtn("v9-live-alert-open", lbl, (ev) => { ev?.stopPropagation?.(); openNoticeItem(n); }));
        row.addEventListener("click", () => openNoticeItem(n));
      }
      actions.appendChild(mkBtn("v9-live-alert-dismiss", "Dismiss", (ev) => { ev?.stopPropagation?.(); dismissNotice(n.id); }, { "aria-label": "Dismiss notification" }));
      row.appendChild(actions); host.appendChild(row);
    });
  }
  async function dismissNotice(noticeId) { const nid = String(noticeId || "").trim(); if (!nid) return; notices = notices.filter((n) => n.id !== nid); renderLiveAlerts(); syncLiveCount(); if (isLiveUnlocked()) { try { await postJson("/web/api/notifications/dismiss", { notice_id: nid }); } catch (_e) {} } }
  async function dismissAllLive() { notices = []; renderLiveAlerts(); syncLiveCount(); if (!isLiveUnlocked()) return { ok: true }; try { return await postJson("/web/api/notifications/dismiss", { all: true }); } catch (_e) { return { ok: false }; } }
  const SCOPE_LABELS = { standing_read_only: "Standing Read-Only", read_write: "Timed Write & Relay", read_handoff: "Read + Handoff", read_only: "Read-Only" };
  const findLeaseActionBtn = (dlg, h) => dlg?.querySelector?.(`[data-v9-lease-hours="${h}"]`) || Array.from(dlg?.querySelectorAll?.("[data-v9-lease-action]") || []).find((b) => String(b?.getAttribute?.("data-v9-lease-hours") || "") === String(h)) || null;
  const pickNearest = (val, choices, fb) => { const n = Number(val); return !Number.isFinite(n) || n <= 0 ? fb : choices.reduce((b, c) => (Math.abs(c - n) < Math.abs(b - n) ? c : b), choices[0]); };
  function applyLeaseDefaults(defs) {
    if (!defs || typeof defs !== "object") return;
    const mh = defs.max_duration_hours ?? defs.default_max_hours, rs = defs.revisit_seconds ?? defs.default_revisit_seconds;
    if (mh !== undefined && mh !== null) selectedDurationHours = pickNearest(mh, [2, 4, 8], selectedDurationHours);
    if (rs !== undefined && rs !== null) selectedIdleSeconds = pickNearest(rs, [3600, 7200, 14400], selectedIdleSeconds);
    if (selectedIdleSeconds > selectedDurationHours * 3600) selectedIdleSeconds = Math.min(7200, selectedDurationHours * 3600);
  }
  function syncApprovalCoissueRow() {
    const isUp = activeModalReq?.request_kind === "write_upgrade", scope = String(getEl("v9ApprovalScopeSelect")?.value || "read_only"), isSt = !isUp && scope === "standing_read_only", allowCo = scope === "read_write" || scope === "read_handoff";
    const coRow = getEl("v9ApprovalCoissueRow"), coChk = getEl("v9ApprovalCoissueStanding"), expEl = getEl("v9ApprovalExpiry");
    if (coRow) coRow.classList?.toggle?.("hidden", !allowCo); if (!allowCo && coChk) coChk.checked = false;
    if (expEl) { if (activeModalHasExpiry) updateModalCountdown(); else expEl.textContent = isSt ? "Until revoked" : "—"; }
  }
  const getDataNum = (b, attr, prop) => { const v = b?.getAttribute?.(attr) ?? b?.dataset?.[prop]; return v === "" || v == null ? NaN : Number(v); };
  function syncApprovalPills(dlg) {
    const d = dlg || getEl("v9LeaseApprovalDialog"); if (!d) return;
    const isUp = activeModalReq?.request_kind === "write_upgrade", scope = String(getEl("v9ApprovalScopeSelect")?.value || resolveReqScope(activeModalReq)), isSt = !isUp && scope === "standing_read_only", allowNoExp = !isUp && (scope === "read_only" || isSt);
    if (!Number.isFinite(selectedDurationHours) || selectedDurationHours <= 0 || ((isUp || scope === "read_write" || scope === "read_handoff") && ![2, 4, 8].includes(Number(selectedDurationHours)))) selectedDurationHours = 4;
    if (selectedIdleSeconds > selectedDurationHours * 3600) selectedIdleSeconds = Math.min(7200, selectedDurationHours * 3600);
    getEl("v9ApprovalDurationRow")?.classList?.remove?.("hidden");
    const idleRow = getEl("v9ApprovalIdleRow"); idleRow?.classList?.remove?.("hidden"); idleRow?.classList?.toggle?.("is-disabled", isSt);
    (d.querySelectorAll?.("[data-v9-lease-duration]") || []).forEach((b) => { const h = getDataNum(b, "data-v9-lease-duration", "v9LeaseDuration"), isNoExp = h === 0, dis = isNoExp && !allowNoExp; b.disabled = modalBusy || dis; b.setAttribute("aria-disabled", String(dis)); b.setAttribute("aria-pressed", String(isNoExp ? (!dis && isSt) : (!isSt && h === selectedDurationHours))); });
    const idlePills = d.querySelectorAll?.("[data-v9-lease-idle]") || [];
    idlePills.forEach((b) => { const s = getDataNum(b, "data-v9-lease-idle", "v9LeaseIdle"), dis = isSt || !Number.isFinite(s) || s > selectedDurationHours * 3600; b.disabled = modalBusy || dis; b.setAttribute("aria-disabled", String(dis)); b.setAttribute("aria-pressed", String(!dis && s === selectedIdleSeconds)); });
    const appBtn = getEl("v9ApprovalApproveBtn");
    if (appBtn) { appBtn.setAttribute?.("data-v9-lease-hours", String(selectedDurationHours)); appBtn.textContent = isSt ? "Approve Standing" : "Approve"; }
    else if (!idlePills.length) {
      const b1 = findLeaseActionBtn(d, 1), b4 = findLeaseActionBtn(d, 4), b8 = findLeaseActionBtn(d, 8);
      if (b1) { b1.classList?.toggle?.("hidden", isSt); b1.textContent = "Approve 1h"; }
      if (b8) { b8.classList?.toggle?.("hidden", isSt); b8.textContent = "Approve 8h"; }
      if (b4) { b4.classList?.remove?.("hidden"); b4.textContent = isSt ? "Approve Standing" : "Approve 4h"; }
    }
  }
  function updateModalCountdown() {
    const expEl = getEl("v9ApprovalExpiry"), dlg = getEl("v9LeaseApprovalDialog"); if (!expEl || !dlg) return;
    const rem = Math.max(0, Math.ceil((modalExpiryAtMs - Date.now()) / 1000)), isSt = String(getEl("v9ApprovalScopeSelect")?.value || "") === "standing_read_only", expired = activeModalHasExpiry && rem <= 0;
    const formatted = !expired && rem > 0 && !isSt ? (getV9().LeaseUi?.formatApprovalCountdown?.(rem) || (rem < 60 ? `${rem}s` : rem < 3600 ? (rem % 60 ? `${Math.floor(rem / 60)}m ${rem % 60}s` : `${Math.floor(rem / 60)}m`) : `${Math.floor(rem / 3600)}h${Math.floor((rem % 3600) / 60) ? ` ${Math.floor((rem % 3600) / 60)}m` : ""}`)) : "";
    expEl.textContent = expired ? "Expired" : (isSt ? "Until revoked" : (rem > 0 ? `Expires in ${formatted}` : "Expired"));
    if (expired || (!isSt && rem <= 0)) { if (modalTimer) { clearInterval(modalTimer); modalTimer = null; } dlg.querySelectorAll?.('[data-v9-lease-action="approve"]')?.forEach((b) => { b.disabled = true; }); if (expired && activeModalReqId && !modalExpiryHandled) { modalExpiryHandled = true; removeResolvedRequest(activeModalReqId, false); } }
  }
  function closeApprovalModal(markDismissed = true) {
    if (modalTimer) { clearInterval(modalTimer); modalTimer = null; }
    if (markDismissed && activeModalReqId) dismissedReqIds.add(activeModalReqId);
    activeModalReqId = ""; activeModalReq = null; modalExpiryAtMs = 0; activeModalHasExpiry = false; modalExpiryHandled = false; modalBusy = false;
    const dlg = getEl("v9LeaseApprovalDialog");
    if (dlg) { if (dlg.open && typeof dlg.close === "function") dlg.close(); else { dlg.open = false; dlg.removeAttribute?.("open"); } }
    setFeedback("v9ApprovalStatus", ""); getEl("v9ApprovalStatus")?.classList?.add?.("hidden");
  }
  function wireApprovalControls(dlg) {
    const d = dlg || getEl("v9LeaseApprovalDialog"); if (!d || controlsWired || d.dataset?.v9ControlsWired === "1") return;
    controlsWired = true; if (d.dataset) d.dataset.v9ControlsWired = "1";
    bindOnce(getEl("v9ApprovalScopeSelect"), "change", () => { syncApprovalCoissueRow(d); syncApprovalPills(d); });
    d.querySelectorAll?.("[data-v9-lease-duration]")?.forEach((b) => b.addEventListener("click", () => { if (b.disabled || modalBusy || b.getAttribute?.("aria-disabled") === "true") return; const h = getDataNum(b, "data-v9-lease-duration", "v9LeaseDuration"), scopeEl = getEl("v9ApprovalScopeSelect"); if (h === 0) { if (activeModalReq?.request_kind === "write_upgrade" || (scopeEl && scopeEl.value !== "read_only" && scopeEl.value !== "standing_read_only")) return; if (scopeEl) scopeEl.value = "standing_read_only"; } else if (Number.isFinite(h) && h > 0) { selectedDurationHours = h; if (scopeEl && scopeEl.value === "standing_read_only") scopeEl.value = "read_only"; } else return; syncApprovalCoissueRow(d); syncApprovalPills(d); }));
    d.querySelectorAll?.("[data-v9-lease-idle]")?.forEach((b) => b.addEventListener("click", () => { if (b.disabled || modalBusy || b.getAttribute?.("aria-disabled") === "true") return; const s = getDataNum(b, "data-v9-lease-idle", "v9LeaseIdle"); if (Number.isFinite(s) && s > 0) selectedIdleSeconds = s; syncApprovalPills(d); }));
    d.querySelectorAll?.("[data-v9-lease-action]")?.forEach((btn) => btn.addEventListener("click", () => respondToActiveLease(btn.getAttribute("data-v9-lease-action"), btn.id === "v9ApprovalApproveBtn" ? selectedDurationHours : Number(btn.getAttribute("data-v9-lease-hours") || selectedDurationHours || 4))));
  }
  function bindApprovalModalEvents() {
    const dlg = getEl("v9LeaseApprovalDialog"); if (!dlg) return;
    wireApprovalControls(dlg);
    if (dlg.dataset?.v9NotifBound === "1") return;
    if (dlg.dataset) dlg.dataset.v9NotifBound = "1";
    getEl("v9ApprovalCloseBtn")?.addEventListener?.("click", () => closeApprovalModal(true));
    dlg.addEventListener?.("cancel", (ev) => { ev?.preventDefault?.(); closeApprovalModal(true); });
    dlg.addEventListener?.("close", () => { if (modalTimer) { clearInterval(modalTimer); modalTimer = null; } if (activeModalReqId) dismissedReqIds.add(activeModalReqId); activeModalReqId = ""; activeModalReq = null; activeModalHasExpiry = false; modalExpiryHandled = false; });
    let downOut = false;
    const isOut = (ev) => typeof dlg.getBoundingClientRect === "function" && (() => { const r = dlg.getBoundingClientRect(); return ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom; })();
    dlg.addEventListener?.("pointerdown", (ev) => { downOut = ev.target === dlg && isOut(ev); });
    dlg.addEventListener?.("pointerup", (ev) => { if (downOut && ev.target === dlg && isOut(ev)) closeApprovalModal(true); downOut = false; });
  }
  const setModalButtonsDisabled = (disabled) => { const off = Boolean(disabled), dlg = getEl("v9LeaseApprovalDialog"), scopeEl = getEl("v9ApprovalScopeSelect"); dlg?.querySelectorAll?.("[data-v9-lease-action]")?.forEach((b) => { b.disabled = off; }); if (scopeEl) scopeEl.disabled = off; if (dlg) syncApprovalPills(dlg); };
  function openApprovalModal(req, forceOpen = false) {
    if (!req || !req.request_id || !isLiveUnlocked()) return;
    const rid = String(req.request_id); if (!forceOpen && dismissedReqIds.has(rid)) return;
    if (forceOpen) dismissedReqIds.delete(rid);
    const dlg = getEl("v9LeaseApprovalDialog"); if (!dlg || (!forceOpen && activeModalReqId === rid && dlg.open)) return;
    bindApprovalModalEvents(); activeModalReqId = rid; activeModalReq = req; modalExpiryHandled = false;
    const isFin = (v) => v !== undefined && v !== null && Number.isFinite(Number(v));
    const remSec = isFin(req.remaining_s) && Number(req.remaining_s) > 0 ? Number(req.remaining_s) : (isFin(req.expires_in_s) && Number(req.expires_in_s) > 0 ? Number(req.expires_in_s) : (isFin(req.expires_at) && Number(req.expires_at) > 0 ? Math.max(0, Math.round(Number(req.expires_at) - Date.now() / 1000)) : 0));
    activeModalHasExpiry = isFin(req.remaining_s) || isFin(req.expires_in_s) || (isFin(req.expires_at) && Number(req.expires_at) > 0);
    modalExpiryAtMs = activeModalHasExpiry ? Date.now() + remSec * 1000 : 0;
    const codeEl = getEl("v9ApprovalMatchCode"), projEl = getEl("v9ApprovalProject"), sessEl = getEl("v9ApprovalSession"), reasonEl = getEl("v9ApprovalReason"), statusEl = getEl("v9ApprovalStatus"), chatEl = getEl("v9ApprovalChatLabel"), scopeEl = getEl("v9ApprovalScopeSelect");
    const isDisc = Boolean(req.discovery || req.request_kind === "discovery"), isUp = req.request_kind === "write_upgrade", isNewProj = Boolean(req.request_kind === "new_project" || req.create_new_project === true);
    const tp = String(req.project_name || req.project_id || "").trim(), cp = String(req.caller_project || "").trim(), sessBase = String(req.session_title || req.short_session_id || req.session_id || "Unknown");
    if (codeEl) codeEl.textContent = String(req.match_code || "----"); if (chatEl) chatEl.textContent = String(req.chat_label || req.caller_project || req.short_session_id || "Chat");
    if (projEl) projEl.textContent = isNewProj ? `${tp || req.requested_slug || cp || "New Project"} (New Project Bootstrap)` : (isDisc ? (cp ? `${cp} (Discovery)` : "Discovery (All Projects)") : (cp && tp && cp !== tp ? `${cp} -> ${tp}` : (tp || cp || "Unknown")));
    if (sessEl) sessEl.textContent = isNewProj ? `Create & mount new project (${String(req.requested_slug || tp || cp || "project")})` : (isDisc ? (req.requested_query ? `Query: ${req.requested_query}` : "Read-Only Discovery (Unpinned)") : (isUp ? `${sessBase} (Write Step-Up)` : sessBase));
    const rawSc = resolveReqScope(req), coChk = getEl("v9ApprovalCoissueStanding");
    if (scopeEl) {
      Array.from(scopeEl.options || scopeEl.querySelectorAll?.("option") || []).forEach((opt) => { if (!opt) return; opt.disabled = (isDisc && (opt.value === "read_write" || opt.value === "read_handoff")) || (isUp && opt.value === "standing_read_only"); if (opt.value === "standing_read_only") opt.textContent = isDisc ? "Standing Read-Only Discovery (All Projects)" : "Standing Read-Only (Until Revoked)"; else if (opt.value === "read_only") opt.textContent = isDisc ? "Read-Only Discovery (Browse)" : "Read-Only (Workspaces & Notes)"; });
      scopeEl.value = (!isUp && (req.standing === true || rawSc === "standing_read_only")) ? "standing_read_only" : (!isDisc && (rawSc === "read_write" || rawSc === "read_handoff") ? rawSc : "read_only");
    }
    if (coChk) coChk.checked = false; if (reasonEl) reasonEl.textContent = String(req.reason || "No reason provided");
    if (statusEl) { statusEl.textContent = ""; statusEl.classList?.add?.("hidden"); }
    modalBusy = false; setModalButtonsDisabled(false); if (activeModalHasExpiry) updateModalCountdown(); syncApprovalCoissueRow(dlg); syncApprovalPills(dlg);
    if (modalTimer) clearInterval(modalTimer); if (remSec > 0) modalTimer = setInterval(updateModalCountdown, 1000);
    if (!dlg.open) { if (typeof dlg.showModal === "function") dlg.showModal(); else { dlg.open = true; dlg.setAttribute?.("open", ""); } }
  }
  function closeSwLeaseNotifications(reqId) {
    const rid = String(reqId || "").trim(); if (!rid || typeof navigator === "undefined" || !("serviceWorker" in navigator)) return;
    const msg = { type: "nexus:close_notification", request_id: rid, tag: `nexus-${rid}` };
    try { navigator.serviceWorker.controller?.postMessage?.(msg); navigator.serviceWorker.ready?.then?.((reg) => { reg?.active?.postMessage?.(msg); reg?.getNotifications?.({ tag: msg.tag })?.then?.((list) => list.forEach((n) => n.close?.())).catch?.(() => {}); })?.catch?.(() => {}); } catch (_e) {}
  }
  function reconcileLeaseNotices(liveReqs, cutoffMs = 0) {
    const activeSet = new Set((Array.isArray(liveReqs) ? liveReqs : []).map((r) => String(r?.request_id || "").trim()).filter(Boolean)), removed = new Set(), prevLen = notices.length;
    notices = notices.filter((n) => { if (n?.event !== "lease_approval") return true; const rid = String(n.data?.request_id || "").trim(); if (activeSet.has(rid) || (cutoffMs > 0 && Number(n.ts || 0) * 1000 >= cutoffMs)) return true; if (rid) removed.add(rid); return false; });
    removed.forEach(closeSwLeaseNotifications); return notices.length !== prevLen;
  }
  function removeResolvedRequest(reqId, persistDismiss = false) {
    const rid = String(reqId || "").trim(); if (!rid) return; sseLeaseSeq += 1;
    if (readPendingApprove()?.request_id === rid) clearPendingApprove();
    const staleIds = notices.filter((n) => n.event === "lease_approval" && String(n.data?.request_id || "").trim() === rid).map((n) => String(n.id || "")).filter(Boolean);
    closeSwLeaseNotifications(rid);
    if (persistDismiss && isLiveUnlocked()) { if (staleIds.length) staleIds.forEach((nid) => postJson("/web/api/notifications/dismiss", { notice_id: nid }).catch(() => {})); else postJson("/web/api/notifications/dismiss", { request_id: rid }).catch(() => {}); }
    pendingRequests = pendingRequests.filter((r) => String(r.request_id || "").trim() !== rid); notices = notices.filter((n) => !(n.event === "lease_approval" && String(n.data?.request_id || "").trim() === rid));
    dismissedReqIds.delete(rid); renderLiveAlerts(); syncLiveCount();
  }
  async function respondToActiveLease(action, durationHours) {
    const V9 = getV9(), rid = activeModalReqId, dlg = getEl("v9LeaseApprovalDialog"); if (!rid || modalBusy || !isLiveUnlocked()) return;
    const activeReq = pendingRequests.find((r) => String(r.request_id) === String(activeModalReqId)) || activeModalReq, isDisc = Boolean(activeReq && (activeReq.discovery || activeReq.request_kind === "discovery")), isUp = activeReq?.request_kind === "write_upgrade", rawScope = String(getEl("v9ApprovalScopeSelect")?.value || resolveReqScope(activeReq)), scope = isDisc && rawScope !== "standing_read_only" ? "read_only" : (isUp && rawScope === "standing_read_only" ? resolveReqScope(activeReq) : rawScope), isSt = !isUp && scope === "standing_read_only"; modalBusy = true; setModalButtonsDisabled(true);
    const statusEl = getEl("v9ApprovalStatus"); if (statusEl) { statusEl.textContent = ""; statusEl.classList?.add?.("hidden"); }
    try {
      const hasIdle = (dlg?.querySelectorAll?.("[data-v9-lease-idle]")?.length || 0) > 0, hrs = hasIdle ? selectedDurationHours : Number(durationHours || selectedDurationHours || 4);
      const co = !isDisc && getEl("v9ApprovalCoissueStanding")?.checked === true && (scope === "read_write" || scope === "read_handoff");
      const timed = Object.assign({ action: "approve", duration_hours: hrs, scope }, hasIdle ? { revisit_seconds: selectedIdleSeconds, standing: false } : {}, co ? { also_standing_read_only: true } : {});
      const body = action !== "approve" ? { action: "deny" } : (isSt ? { action: "approve", scope: "read_only", standing: true } : timed);
      const res = await postJson(`/web/api/leases/requests/${encodeURIComponent(rid)}/respond`, body);
      removeResolvedRequest(rid, true); closeApprovalModal(false);
      if (typeof V9.Passkeys?.loadLeaseSettings === "function") V9.Passkeys.loadLeaseSettings(); else (V9.Passkeys?.refresh || V9.Passkeys?.syncSettingsSection)?.();
      const lbl = SCOPE_LABELS[scope] || "Read-Only";
      V9.showToast?.(action !== "approve" ? "Denied remote lease request" : (isSt ? `Approved ${lbl} lease` : `Approved ${body.duration_hours}h ${lbl} lease`));
      return res;
    } catch (err) {
      if (err && (err.status === 401 || err.status === 403)) {
        stashPendingApprove(rid, activeReq); modalBusy = false; closeApprovalModal(false);
        const mc = String(activeReq?.match_code || "").trim(), code = mc ? ` [${mc}]` : "";
        V9.handleUnauthorized?.(`Session expired — sign in with Passkey to approve lease${code}.`);
        return null;
      }
      const isExp = Boolean(err && (err.status === 410 || err.code === "REQUEST_EXPIRED")), isRes = Boolean(err && (err.status === 409 || err.status === 410 || (err.status === 404 && /^REQUEST_(NOT_FOUND|ALREADY_RESOLVED|EXPIRED)$/.test(String(err.code || "")))));
      const msg = isExp ? "Request expired — trigger a new request from chat." : (isRes ? "Already approved or resolved." : ((err && err.message) || "Failed to respond to lease request."));
      if (statusEl) { statusEl.textContent = msg; statusEl.classList?.remove?.("hidden"); }
      if (isRes) V9.showToast?.(msg, 6500);
      modalBusy = false; if (isRes) { removeResolvedRequest(rid, true); dlg?.querySelectorAll?.('[data-v9-lease-action="approve"]')?.forEach((b) => { b.disabled = true; }); } else { setModalButtonsDisabled(false); if (activeModalHasExpiry) updateModalCountdown(); } return null;
    }
  }
  function openRequestById(requestId, forceOpen = true, fallbackReq = null) {
    const rid = String(requestId || "").trim(); if (!rid || !isLiveUnlocked()) return Promise.resolve();
    if (openReqInFlightPromise && openReqInFlightId === rid) return openReqInFlightPromise;
    let settled = false; openReqInFlightId = rid;
    const p = (async () => {
      try {
        let found = pendingRequests.find((r) => String(r.request_id) === rid), fetchedOk = false;
        if (!found) {
          const seq0 = sseLeaseSeq;
          try {
            const res = await apiJson("/web/api/leases/requests");
            if (res?.lease_defaults) applyLeaseDefaults(res.lease_defaults);
            if (Array.isArray(res?.requests) && sseLeaseSeq === seq0) { fetchedOk = true; pendingRequests = res.requests; found = pendingRequests.find((r) => String(r.request_id) === rid); }
          } catch (err) {
            if (err && (err.status === 401 || err.status === 403)) {
              stashPendingApprove(rid || (fallbackReq && fallbackReq.request_id), fallbackReq);
              const mc = String(fallbackReq?.match_code || "").trim(), code = mc ? ` [${mc}]` : "";
              getV9().handleUnauthorized?.(`Session expired — sign in with Passkey to approve lease${code}.`); return;
            }
          }
        }
        if (!found && fetchedOk) { removeResolvedRequest(rid, true); clearPendingApprove(); getV9().showToast?.("Lease request already approved or expired — trigger a new request from chat if needed.", 6500); return; }
        if (!found && fallbackReq) found = fallbackReq;
        if (found) { openApprovalModal(found, forceOpen); clearPendingApprove(); } else { clearPendingApprove(); getV9().showToast?.("Lease request already approved or expired — trigger a new request from chat if needed.", 6500); }
      } finally { settled = true; if (openReqInFlightPromise === p) { openReqInFlightPromise = null; openReqInFlightId = ""; } }
    })();
    if (!settled) openReqInFlightPromise = p; else if (openReqInFlightId === rid) { openReqInFlightId = ""; openReqInFlightPromise = null; }
    return p;
  }
  function hydrateFromBootAuth() {
    const boot = root.__AGY_BOOT_AUTH; if (!boot || typeof boot !== "object" || getState().demoMode) return false;
    if (boot.lease_defaults) applyLeaseDefaults(boot.lease_defaults);
    if (!boot.unlocked || !Array.isArray(boot.pending_lease_requests) || !boot.pending_lease_requests.length) return false;
    pendingRequests = boot.pending_lease_requests.slice();
    const qId = pendingDeepLinkId || readPendingApprove()?.request_id || (typeof root.location?.search === "string" ? new URLSearchParams(root.location.search).get("lease_request") || "" : "");
    const match = qId ? (pendingRequests.find((r) => String(r.request_id) === String(qId)) || null) : pendingRequests[0];
    if (match && !getEl("v9LeaseApprovalDialog")?.open) { openApprovalModal(match, Boolean(qId)); if (qId) clearPendingApprove(); }
    return Boolean(match);
  }
  async function pollPendingRequests() {
    if (!isLiveUnlocked()) return []; if (pendingPollInFlight) return pendingPollInFlight;
    pendingPollInFlight = (async () => {
      try {
        const seq0 = sseLeaseSeq, startedMs = Date.now(); const res = await apiJson("/web/api/leases/requests"), dlg = getEl("v9LeaseApprovalDialog");
        if (res?.lease_defaults) { applyLeaseDefaults(res.lease_defaults); if (dlg?.open) syncApprovalPills(dlg); }
        if (Array.isArray(res?.requests) && sseLeaseSeq === seq0) {
          pendingRequests = res.requests; if (reconcileLeaseNotices(pendingRequests, startedMs - 15000)) { renderLiveAlerts(); syncLiveCount(); }
          const next = pendingRequests.find((r) => r?.request_id && !dismissedReqIds.has(String(r.request_id)));
          if (next && String(next.request_id) !== activeModalReqId && !dlg?.open) openApprovalModal(next, false);
          else if (activeModalReqId && dlg?.open && !pendingRequests.some((r) => String(r.request_id) === activeModalReqId)) closeApprovalModal(false);
        }
        return pendingRequests;
      } catch (_e) { return pendingRequests; } finally { pendingPollInFlight = null; }
    })();
    return pendingPollInFlight;
  }
  const checkPendingRequestsNow = () => (isLiveUnlocked() ? pollPendingRequests() : Promise.resolve([]));
  function handleDeepLinkLease(requestId, payloadMeta) {
    const rid = String(requestId || "").trim(); if (!rid) return;
    if (!isLiveUnlocked()) {
      stashPendingApprove(rid, payloadMeta);
      const mc = String(payloadMeta?.match_code || "").trim(), code = mc ? ` [${mc}]` : "";
      getV9().handleUnauthorized?.(`Session expired — sign in with Passkey to approve lease${code}.`);
      return;
    }
    if (typeof root.history?.replaceState === "function" && root.location?.search) {
      const sp = new URLSearchParams(root.location.search);
      if (sp.has("lease_request")) { sp.delete("lease_request"); const qs = sp.toString(); root.history.replaceState(null, "", `${root.location.pathname}${qs ? `?${qs}` : ""}${root.location.hash || ""}`); }
    }
    const fb = payloadMeta && typeof payloadMeta === "object" && (payloadMeta.match_code || payloadMeta.project_name || payloadMeta.caller_project) ? buildReqFromNotice({ data: Object.assign({}, payloadMeta, { request_id: rid }) }) : null;
    openRequestById(rid, true, fb);
  }
  function handlePendingDeepLink() {
    const pending = readPendingApprove(); let rid = pending?.request_id || pendingDeepLinkId;
    if (!rid && typeof root.location?.search === "string") rid = new URLSearchParams(root.location.search).get("lease_request") || "";
    if (!rid || (openReqInFlightPromise && openReqInFlightId === rid)) return;
    handleDeepLinkLease(rid, pending || null);
  }
  function handleSseEvent(eventName, payload) {
    if (!payload || typeof payload !== "object") return; if (eventName === "snapshot" || eventName === "lease_approval" || eventName === "lease_request_resolved") sseLeaseSeq += 1;
    if (eventName === "snapshot") {
      if (payload.lease_defaults) applyLeaseDefaults(payload.lease_defaults);
      notices = dedupeNotices((Array.isArray(payload.notices) ? payload.notices : []).map((x) => normalizeNotice(x)).filter(Boolean));
      pendingRequests = Array.isArray(payload.pending_lease_requests) ? payload.pending_lease_requests : [];
      reconcileLeaseNotices(pendingRequests, (Number(payload.server_ts) > 0 ? Number(payload.server_ts) * 1000 : Date.now()) - 15000); renderLiveAlerts(); syncLiveCount();
      if (pendingDeepLinkId || readPendingApprove()?.request_id) handlePendingDeepLink();
      else if (pendingRequests.length && !getEl("v9LeaseApprovalDialog")?.open) openApprovalModal(pendingRequests[0], false);
      return;
    }
    if (eventName === "lease_request_resolved") {
      const rid = String(payload.request_id || "").trim(), wasActive = Boolean(rid && activeModalReqId === rid); removeResolvedRequest(rid, false);
      if (wasActive) { closeApprovalModal(false); getV9().showToast?.(`Lease request ${String(payload.status || "resolved").toLowerCase()}`); }
      (getV9().Passkeys?.refresh || getV9().Passkeys?.syncSettingsSection)?.(); return;
    }
    const notice = normalizeNotice(payload, eventName); if (!notice) return;
    const nk = noticeDedupeKey(notice);
    notices = dedupeNotices([notice, ...notices.filter((x) => x.id !== notice.id && noticeDedupeKey(x) !== nk)]);
    renderLiveAlerts(); syncLiveCount();
    if (notice.event === "telemetry_refresh") return;
    if (eventName === "lease_approval" && notice.data?.request_id) {
      const req = buildReqFromNotice(notice);
      if (req) { pendingRequests = [req, ...pendingRequests.filter((r) => r.request_id !== req.request_id)]; openApprovalModal(req, false); }
    } else if ((eventName === "notice" || eventName === "build_status") && Boolean(notice.data?.focus_target)) {
      const V9 = getV9();
      if (isLiveUnlocked() && typeof V9.reloadStats === "function") V9.reloadStats({ refresh: true });
      if (typeof V9.LiveToast?.show === "function") V9.LiveToast.show({ title: "Analytics & KPI card details updated", detail: String(payload.body || notice.body || "").trim(), actionLabel: "View", onAction: () => focusTelemetryNotice(notice), onDismiss: () => dismissNotice(payload.id || notice.id) });
      else V9.showToast?.("Analytics & KPI card details updated");
    }
  }
  function parseSseBlock(block) {
    if (!block || !block.trim()) return;
    let evName = "message"; const dataLines = [];
    block.split("\n").forEach((line) => { if (!line || line.startsWith(":")) return; if (line.startsWith("event:")) evName = line.slice(6).trim() || "message"; else if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart()); });
    if (dataLines.length) { try { handleSseEvent(evName, JSON.parse(dataLines.join("\n"))); } catch (_e) {} }
  }
  function scheduleSseReconnect() {
    if (!sseWanted || !isLiveUnlocked()) return; if (sseTimer) clearTimeout(sseTimer);
    const delay = sseBackoffMs; sseBackoffMs = Math.min(30000, sseBackoffMs * 2);
    sseTimer = setTimeout(() => { sseTimer = null; if (sseWanted && isLiveUnlocked()) connectSse(); }, delay);
  }
  async function connectSse() {
    if (!sseWanted || !isLiveUnlocked() || sseAbort) return;
    const V9 = getV9(), ctrl = typeof AbortController === "function" ? new AbortController() : null;
    sseAbort = ctrl;
    try {
      const hdrs = typeof V9.authHeaders === "function" ? V9.authHeaders({ Accept: "text/event-stream" }) : { Accept: "text/event-stream" };
      const resp = await fetch(`${getBasePath()}/web/api/notifications/events`, { headers: hdrs, credentials: "same-origin", cache: "no-store", signal: ctrl?.signal });
      if (!resp.ok) { if (resp.status === 401 || resp.status === 403) { sseWanted = false; return; } throw new Error(`SSE HTTP ${resp.status}`); }
      sseBackoffMs = 2000;
      if (resp.body && typeof resp.body.getReader === "function") {
        const reader = resp.body.getReader(), dec = new TextDecoder(); let buf = "", idx;
        while (sseWanted && isLiveUnlocked()) {
          const { value, done } = await reader.read(); if (done) break;
          buf += dec.decode(value, { stream: true }).replace(/\r\n/g, "\n");
          while ((idx = buf.indexOf("\n\n")) !== -1) { parseSseBlock(buf.slice(0, idx)); buf = buf.slice(idx + 2); }
        }
        if (buf.trim()) parseSseBlock(buf);
      } else if (typeof resp.text === "function") (await resp.text()).replace(/\r\n/g, "\n").split("\n\n").forEach(parseSseBlock);
    } catch (err) { if (err && err.name === "AbortError") return; }
    finally { if (sseAbort === ctrl) sseAbort = null; }
    if (sseWanted && isLiveUnlocked()) scheduleSseReconnect();
  }
  function startSSE() { if (isLiveUnlocked()) { sseWanted = true; if (!sseAbort && !sseTimer) connectSse(); } }
  function stopSSE() { sseWanted = false; sseBackoffMs = 2000; if (sseTimer) { clearTimeout(sseTimer); sseTimer = null; } if (sseAbort) { try { sseAbort.abort(); } catch (_e) {} sseAbort = null; } }
  async function detectCurrentPushSub() {
    if (!isPushSupported()) { activePushSub = null; return null; }
    try { return (activePushSub = await (await navigator.serviceWorker.ready).pushManager.getSubscription()); } catch (_e) { activePushSub = null; return null; }
  }
  async function togglePushSubscription() {
    const V9 = getV9(); if (pushBusy || !isLiveUnlocked()) return;
    if (!isPushSupported()) { setFeedback("v9PushStatus", "Web Push is not supported in this browser.", "error"); return; }
    pushBusy = true; renderSettingsPanel();
    try {
      const reg = await navigator.serviceWorker.ready, existing = await reg.pushManager.getSubscription();
      if (existing) {
        await existing.unsubscribe().catch(() => {}); await postJson("/web/api/push/unsubscribe", { endpoint: existing.endpoint });
        activePushSub = null; await loadConfig(); setFeedback("v9PushStatus", "Device unsubscribed from Web Push.", "ok"); V9.showToast?.("Push notifications disabled"); return;
      }
      let perm = root.Notification.permission; if (perm === "default") perm = await root.Notification.requestPermission();
      if (perm !== "granted") { setFeedback("v9PushStatus", "Browser notification permission was denied.", "error"); return; }
      const pubKey = config?.push?.public_key || (await apiJson("/web/api/push/vapid-key"))?.public_key || "";
      if (!pubKey) throw new Error("Missing server VAPID public key.");
      const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: urlBase64ToUint8Array(pubKey) });
      await postJson("/web/api/push/subscribe", { subscription: typeof sub.toJSON === "function" ? sub.toJSON() : JSON.parse(JSON.stringify(sub)), label: navigator.platform || "Web Browser" });
      activePushSub = sub; await loadConfig(); setFeedback("v9PushStatus", "Web Push enabled for this device.", "ok"); V9.showToast?.("Push notifications enabled");
    } catch (err) { setFeedback("v9PushStatus", (err && err.message) || "Failed to update Web Push subscription.", "error"); } finally { pushBusy = false; renderSettingsPanel(); }
  }
  async function sendTestPush() {
    if (pushBusy || !isLiveUnlocked()) return;
    pushBusy = true; renderSettingsPanel();
    try {
      const res = await postJson("/web/api/push/test", {});
      setFeedback("v9PushStatus", `Test push: sent ${Number(res?.sent || 0)}, failed ${Number(res?.failed || 0)}, total ${Number(res?.total || 0)}.`, res?.failed && !res?.sent ? "error" : "ok");
      getV9().showToast?.("Sent test Web Push");
    } catch (err) { setFeedback("v9PushStatus", (err && err.message) || "Test push failed.", "error"); } finally { pushBusy = false; renderSettingsPanel(); }
  }
  async function saveTrigger(key, checked, inputEl) {
    if (!isLiveUnlocked()) { inputEl.checked = !checked; return; }
    const prev = config?.triggers ? Boolean(config.triggers[key]) : !checked; if (config?.triggers) config.triggers[key] = checked;
    try { const u = await postJson("/web/api/notifications/config", { triggers: { [key]: checked } }); if (u?.ok) config = u; getV9().showToast?.("Updated notification trigger"); }
    catch (err) { if (config?.triggers) config.triggers[key] = prev; inputEl.checked = prev; getV9().showToast?.((err && err.message) || "Failed to update trigger"); }
  }
  async function saveWebhook(clearSecret = false) {
    if (webhookBusy || !isLiveUnlocked()) return;
    webhookBusy = true;
    const sec = String(getEl("v9WebhookSecret")?.value || ""), webhook = { url: String(getEl("v9WebhookUrl")?.value || "").trim(), enabled: Boolean(getEl("v9WebhookEnabled")?.checked), allow_lan: Boolean(getEl("v9WebhookAllowLan")?.checked) };
    if (clearSecret) webhook.clear_secret = true; else if (sec) webhook.secret = sec;
    try { const u = await postJson("/web/api/notifications/config", { webhook }); if (u?.ok) config = u; renderSettingsPanel(); setFeedback("v9WebhookStatus", clearSecret ? "Webhook signing secret cleared." : "Webhook settings saved.", "ok"); getV9().showToast?.(clearSecret ? "Cleared webhook secret" : "Saved webhook settings"); }
    catch (err) { setFeedback("v9WebhookStatus", (err && err.message) || "Failed to save webhook.", "error"); } finally { webhookBusy = false; }
  }
  async function testWebhook() {
    if (webhookBusy || !isLiveUnlocked()) return;
    webhookBusy = true;
    try { const res = await postJson("/web/api/notifications/webhook/test", {}); if (res && res.ok === false) throw new Error(res.error || "Webhook test failed."); setFeedback("v9WebhookStatus", `Webhook test delivered (HTTP ${res?.status || 200}).`, "ok"); getV9().showToast?.("Webhook test delivered"); }
    catch (err) { setFeedback("v9WebhookStatus", (err && err.message) || "Webhook test failed.", "error"); } finally { webhookBusy = false; }
  }
  const mkNotifCard = (title, pillCls, pillTxt, pillAttrs) => { const c = el("section", "v9-notif-card", null, { "aria-label": title }), h = el("div", "v9-notif-card-hdr"); h.append(el("h4", "v9-notif-card-title", title), el("span", `v9-notif-pill${pillCls}`, pillTxt, pillAttrs)); c.appendChild(h); return c; };
  function buildTriggersCard(unlocked) {
    const card = mkNotifCard("Event Triggers", unlocked ? " is-ok" : " is-warn", unlocked ? "Live" : "Locked"), list = el("div", "v9-notif-triggers"), tr = config?.triggers || {};
    TRIGGERS.forEach(([key, label]) => list.appendChild(mkToggleRow("v9-toggle-row v9-notif-trig-row", label, { checked: tr[key] !== false, disabled: !unlocked, "data-v9-trigger": key }, (chk, inp) => saveTrigger(key, chk, inp))));
    card.appendChild(list); return card;
  }
  function buildPushCard(unlocked) {
    const sup = isPushSupported(), perm = sup ? String(root.Notification.permission || "default") : "unsupported", cnt = Array.isArray(config?.push?.subscriptions) ? config.push.subscriptions.length : 0, isSub = Boolean(activePushSub), tone = !sup ? "warn" : (perm === "denied" ? "error" : (isSub ? "ok" : ""));
    const card = mkNotifCard("Device Web Push", tone ? ` is-${tone}` : "", sup ? (isSub ? "Active" : perm) : "Unsupported", { id: "v9PushSupportPill" }), btnRow = el("div", "v9-notif-btn-row");
    btnRow.append(mkBtn(`v9-nav-btn${isSub ? "" : " v9-btn-primary"}`, isSub ? "Unsubscribe" : "Enable Push", togglePushSubscription, { id: "v9PushEnableBtn", disabled: !unlocked || pushBusy }), mkBtn("v9-nav-btn", "Send Test Push", sendTestPush, { id: "v9PushTestBtn", disabled: !unlocked || pushBusy || cnt === 0 }));
    card.append(btnRow, el("p", "v9-notif-feedback", sup ? `Permission: ${perm} | Active subscriptions: ${cnt}` : `Headless/unsupported PushManager | Backend subscriptions: ${cnt}`, { id: "v9PushStatus", role: "status", "aria-live": "polite" })); return card;
  }
  function buildWebhookCard(unlocked) {
    const wh = config?.webhook || {}, hasSec = Boolean(wh.has_secret), card = mkNotifCard("Outbound Webhook", wh.enabled ? " is-ok" : "", wh.enabled ? "Enabled" : "Disabled"), form = el("div", "v9-notif-form"), btns = el("div", "v9-notif-btn-row");
    const uFld = el("label", "v9-notif-field", "Endpoint URL", { htmlFor: "v9WebhookUrl" }), sFld = el("label", "v9-notif-field", "Signing Secret", { htmlFor: "v9WebhookSecret" });
    uFld.appendChild(el("input", "v9-input", null, { type: "url", id: "v9WebhookUrl", value: String(wh.url || ""), placeholder: "https://hooks.example.com/nexus", disabled: !unlocked }));
    sFld.appendChild(el("input", "v9-input", null, { type: "password", id: "v9WebhookSecret", value: "", placeholder: hasSec ? "Configured (leave blank to keep)" : "HMAC-SHA256 signing secret", disabled: !unlocked }));
    btns.append(mkBtn("v9-nav-btn v9-btn-primary", "Save Webhook", () => saveWebhook(false), { id: "v9WebhookSaveBtn", disabled: !unlocked }), mkBtn(`v9-nav-btn${hasSec ? "" : " hidden"}`, "Clear Secret", () => saveWebhook(true), { id: "v9WebhookClearSecretBtn", disabled: !unlocked }), mkBtn("v9-nav-btn", "Send Test", testWebhook, { id: "v9WebhookTestBtn", disabled: !unlocked || !wh.url }));
    form.append(mkToggleRow("v9-toggle-row", "Enable Webhook Delivery", { id: "v9WebhookEnabled", checked: Boolean(wh.enabled), disabled: !unlocked }), uFld, sFld, mkToggleRow("v9-toggle-row", "Allow LAN targets", { id: "v9WebhookAllowLan", checked: Boolean(wh.allow_lan), disabled: !unlocked }), btns, el("p", "v9-notif-feedback", "", { id: "v9WebhookStatus", role: "status", "aria-live": "polite" }));
    card.appendChild(form); return card;
  }
  function renderSettingsPanel() { const mount = getEl("v9SettingsNotificationsMount"); if (!mount) return; mount.textContent = ""; const u = isLiveUnlocked(), g = el("div", "v9-notif-grid"); g.append(buildTriggersCard(u), buildPushCard(u), buildWebhookCard(u)); mount.appendChild(g); getV9().OverlayHelpers?.renderAutoDismissCard?.(getEl("v9NotificationsAutoDismissMount")); }
  async function loadConfig() { if (!isLiveUnlocked()) { config = null; return null; } try { const res = await apiJson("/web/api/notifications/config"); if (res?.ok) config = res; } catch (_e) {} return config; }
  function syncSettingsSection() { if (syncInFlight) return syncInFlight; if (!getEl("v9SettingsNotificationsMount")?.children?.length) renderSettingsPanel(); if (!isLiveUnlocked()) return Promise.resolve(null); const p = (async () => { try { await Promise.all([loadConfig(), detectCurrentPushSub()]); const ae = typeof document !== "undefined" ? document.activeElement : null; if (ae && (ae.id === "v9WebhookUrl" || ae.id === "v9WebhookSecret")) return config; renderSettingsPanel(); return config; } finally { if (syncInFlight === p) syncInFlight = null; } })(); return (syncInFlight = p); }
  function bindSwMessages() {
    if (swListenerBound || typeof navigator === "undefined" || !navigator.serviceWorker?.addEventListener) return; swListenerBound = true;
    navigator.serviceWorker.addEventListener("message", (ev) => {
      const msg = ev?.data; if (!msg || typeof msg !== "object") return;
      if (msg.type === "nexus:open_lease_request" && msg.request_id) handleDeepLinkLease(msg.request_id, msg.auth_required ? Object.assign({}, msg.payload || {}, { auth_required: true }) : msg.payload);
      else if (msg.type === "nexus:lease_resolved" && msg.request_id) { const rid = String(msg.request_id).trim(), wasActive = Boolean(rid && activeModalReqId === rid); if (rid) { removeResolvedRequest(rid, false); if (wasActive) closeApprovalModal(false); } }
      else if (msg.type === "nexus:notification_click" && msg.payload) {
        const p = msg.payload, rid = p.request_id || p.data?.request_id, ft = p.focus_target || p.data?.focus_target;
        if (ft) focusTelemetryNotice(p.data ? p : { data: p }); else if (rid) handleDeepLinkLease(rid, p.auth_required ? Object.assign({}, p.data || p, { auth_required: true }) : (p.data || p)); else if (p.url) navigateToNoticeUrl(p.url);
      }
    });
  }
  function bindVisibilityCheck() { if (visListenerBound || typeof document === "undefined" || typeof document.addEventListener !== "function") return; visListenerBound = true; document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden" || document.hidden) return; const now = Date.now(); if (now - lastVisCheckMs >= 2000) { lastVisCheckMs = now; if (isLiveUnlocked()) checkPendingRequestsNow(); } }); }
  function reset() {
    stopSSE(); sseLeaseSeq += 1; notices = []; pendingRequests = []; config = null; activePushSub = null; dismissedReqIds.clear(); selectedDurationHours = 4; selectedIdleSeconds = 3600; lastVisCheckMs = 0; pendingPollInFlight = null; syncInFlight = null; openReqInFlightId = ""; openReqInFlightPromise = null;
    closeApprovalModal(false); const host = getEl("v9LiveAlertsHost"); if (host) host.textContent = ""; syncLiveCount(); renderSettingsPanel();
  }
  function initDomBindings() { bindSwMessages(); bindApprovalModalEvents(); bindVisibilityCheck(); hydrateFromBootAuth(); bindOnce(getEl("v9SettingsBtn"), "click", () => syncSettingsSection()); bindOnce(getEl("v9DrawerTabSettings"), "click", () => syncSettingsSection()); bindOnce(getEl("v9ProfileBtn"), "click", () => { const p = getEl("v9SettingsPanelNotifications") || getEl("v9DrawerPanelSettings"); if (p && !p.hidden) syncSettingsSection(); }); bindOnce(getEl("v9SettingsTabNotifications"), "click", () => syncSettingsSection()); }
  const api = { startSSE, stopSSE, loadConfig, syncSettingsSection, refreshConfig: syncSettingsSection, renderSettingsPanel, renderLiveAlerts, noticeDedupeKey, dedupeNotices, dismissNotice, dismissAllLive, openApprovalModal, closeApprovalModal, handleDeepLinkLease, handlePendingDeepLink, hydrateFromBootAuth, checkPendingRequestsNow, pollPendingRequests, syncApprovalPills, wireApprovalControls, stashPendingApprove, readPendingApprove, clearPendingApprove, reset, getStateSnapshot: () => ({ notices: notices.slice(), pendingRequests: pendingRequests.slice(), config }) };
  const V9 = getV9(); V9.Notifications = api; root.AgyV9.Notifications = api; root.V9.Notifications = api;
  if (typeof document !== "undefined") { if (document.readyState === "loading") document.addEventListener?.("DOMContentLoaded", initDomBindings, { once: true }); else initDomBindings(); }
})();
