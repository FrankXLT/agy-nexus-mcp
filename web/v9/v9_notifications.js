/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Notifications Settings, Live SSE Alerts, Web Push & Lease Approval Modal */
(() => {
  "use strict";
  const root = typeof window !== "undefined" ? window : globalThis;
  const boundEls = typeof WeakSet === "function" ? new WeakSet() : null;
  const TRIGGERS = [
    ["lease_approval", "Remote Lease Approvals"], ["build_status", "Build Complete or Stalled"],
    ["relay_mention", "Project & @gemini Mentions"], ["quota_alert", "Quota Low < 20% or Refilled"],
    ["stream_drop_spike", "Stream Disconnect Spikes"],
  ];
  let config = null, notices = [], pendingRequests = [], activePushSub = null;
  const dismissedReqIds = new Set();
  let sseWanted = false, sseAbort = null, sseTimer = null, sseBackoffMs = 2000;
  let activeModalReqId = "", modalExpiryAtMs = 0, modalTimer = null, pendingDeepLinkId = "";
  let modalBusy = false, webhookBusy = false, pushBusy = false, swListenerBound = false;

  const getV9 = () => { const v9 = root.AgyV9 || root.V9 || {}; if (!root.AgyV9) root.AgyV9 = v9; if (!root.V9) root.V9 = v9; return v9; };
  const getState = () => { const V9 = getV9(); return (V9.state = V9.state || {}); };
  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const getBasePath = () => (typeof getV9().getBasePath === "function" ? String(getV9().getBasePath() || "") : (typeof root.location?.pathname === "string" ? root.location.pathname : "").replace(/\/web(?:\/v9)?(?:\/index\.html)?\/?$/, "")).replace(/\/+$/, "");
  const isLiveUnlocked = () => {
    const V9 = getV9(), st = getState();
    if (st.demoMode) return false;
    if (typeof st.unlocked === "boolean") return st.unlocked;
    return Boolean(typeof V9.isLiveAuthenticated === "function" ? V9.isLiveAuthenticated() : (st.sessionUnlocked || st.passphrase));
  };
  const isPushSupported = () => Boolean(typeof root !== "undefined" && "Notification" in root && typeof navigator !== "undefined" && "serviceWorker" in navigator && "PushManager" in root);
  const syncLiveCount = () => getV9().CatalogBanner?.setLiveCount?.(notices.length);

  function el(tag, className, text, attrs) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    if (attrs) Object.entries(attrs).forEach(([k, v]) => (k === "role" || k.startsWith("aria-") || k.startsWith("data-") ? node.setAttribute(k, String(v)) : (node[k] = v)));
    return node;
  }

  function mkBtn(className, text, onClick, attrs) {
    const b = el("button", className, text, Object.assign({ type: "button" }, attrs || {}));
    if (typeof onClick === "function") b.addEventListener("click", onClick);
    return b;
  }

  function mkToggleRow(rowCls, titleText, inpAttrs, onChange) {
    const row = el("label", rowCls, null, inpAttrs.id ? { htmlFor: inpAttrs.id } : null), meta = el("span", "v9-toggle-meta");
    meta.appendChild(el("span", "v9-toggle-title", titleText));
    const inp = el("input", "v9-switch", null, Object.assign({ type: "checkbox" }, inpAttrs));
    if (typeof onChange === "function") inp.addEventListener("change", () => onChange(Boolean(inp.checked), inp));
    row.append(meta, inp); return row;
  }

  function bindOnce(node, evt, handler) {
    if (!node || typeof node.addEventListener !== "function" || (boundEls && boundEls.has(node))) return;
    if (boundEls) boundEls.add(node);
    node.addEventListener(evt, handler);
  }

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

  function urlBase64ToUint8Array(b64Str) {
    const clean = String(b64Str || "").trim().replace(/-/g, "+").replace(/_/g, "/");
    const bin = atob(clean + (clean.length % 4 ? "=".repeat(4 - (clean.length % 4)) : "")), out = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i += 1) out[i] = bin.charCodeAt(i);
    return out;
  }

  function setFeedback(id, msg, tone) {
    const node = getEl(id); if (!node) return;
    node.textContent = String(msg || "").trim();
    node.classList?.toggle?.("is-ok", tone === "ok"); node.classList?.toggle?.("is-error", tone === "error");
    if (tone) node.setAttribute?.("data-tone", tone); else node.removeAttribute?.("data-tone");
  }

  function formatNoticeTime(ts, iso) {
    const num = Number(ts), d = Number.isFinite(num) && num > 0 ? new Date(num * 1000) : (iso ? new Date(iso) : null);
    if (!d || Number.isNaN(d.getTime())) return "";
    const V9 = getV9();
    return typeof V9?.fmtClock === "function" ? V9.fmtClock(d) : d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  }

  function navigateToNoticeUrl(rawUrl) {
    const V9 = getV9(), s = String(rawUrl || "").trim();
    if (!s) return;
    if (s.startsWith("#")) { root.location.hash = s; V9.CatalogBanner?.closePopover?.(false); return; }
    if (!s.startsWith("/web")) return;
    const qIdx = s.indexOf("?"), hIdx = s.indexOf("#");
    const reqId = qIdx >= 0 ? new URLSearchParams(s.slice(qIdx + 1, hIdx >= 0 ? hIdx : undefined)).get("lease_request") : "";
    if (reqId) { V9.CatalogBanner?.closePopover?.(false); handleDeepLinkLease(reqId); return; }
    if (hIdx >= 0) { root.location.hash = s.slice(hIdx); V9.CatalogBanner?.closePopover?.(false); return; }
    root.location.assign(s);
  }

  function normalizeNotice(raw, fallbackEvent) {
    if (!raw || typeof raw !== "object") return null;
    const id = String(raw.id || raw.notice_id || "").trim();
    return (!id || raw.dismissed) ? null : Object.assign({}, raw, { id, event: String(raw.event || fallbackEvent || "notice") });
  }

  function buildReqFromNotice(n) {
    const d = (n && n.data && typeof n.data === "object") ? n.data : {}, rid = String(d.request_id || "").trim();
    if (!rid) return null;
    return {
      request_id: rid, match_code: String(d.match_code || "----"), status: "PENDING",
      caller_project: String(d.caller_project || ""), project_id: String(d.project_id || ""), project_name: String(d.project_name || ""),
      session_id: String(d.session_id || ""), short_session_id: String(d.short_session_id || ""), session_title: String(d.session_title || ""),
      chat_label: String(d.chat_label || ""), scope: String(d.scope || "read_only"),
      reason: String(d.reason || ""), expires_at: Number(d.expires_at || 0),
      remaining_s: Math.max(0, Math.round(Number(d.expires_at || 0) - Date.now() / 1000)),
    };
  }

  function renderLiveAlerts() {
    const host = getEl("v9LiveAlertsHost"); if (!host) return;
    host.textContent = "";
    notices.forEach((n) => {
      const row = el("div", "v9-live-alert", null, { role: "listitem", "data-severity": String(n.severity || "info").toLowerCase(), "data-notice-id": n.id });
      const hdr = el("div", "v9-live-alert-hdr");
      hdr.append(el("h4", "v9-live-alert-title", n.title || n.event), el("span", "v9-live-alert-time", formatNoticeTime(n.ts, n.iso)));
      row.appendChild(hdr);
      if (n.body) row.appendChild(el("p", "v9-live-alert-body", n.body));
      const actions = el("div", "v9-live-alert-actions");
      const openItem = () => {
        if (n.event === "lease_approval" && n.data?.request_id) { getV9().CatalogBanner?.closePopover?.(false); openRequestById(String(n.data.request_id), true, buildReqFromNotice(n)); }
        else if (n.url) navigateToNoticeUrl(n.url);
      };
      if (n.event === "lease_approval" || n.url) {
        actions.appendChild(mkBtn("v9-live-alert-open", n.event === "lease_approval" ? "Review" : "Open", (ev) => { ev?.stopPropagation?.(); openItem(); }));
        row.addEventListener("click", openItem);
      }
      actions.appendChild(mkBtn("v9-live-alert-dismiss", "Dismiss", (ev) => { ev?.stopPropagation?.(); dismissNotice(n.id); }, { "aria-label": "Dismiss notification" }));
      row.appendChild(actions); host.appendChild(row);
    });
  }

  async function dismissNotice(noticeId) {
    const nid = String(noticeId || "").trim(); if (!nid) return;
    notices = notices.filter((n) => n.id !== nid); renderLiveAlerts(); syncLiveCount();
    if (isLiveUnlocked()) { try { await postJson("/web/api/notifications/dismiss", { notice_id: nid }); } catch (_e) {} }
  }

  async function dismissAllLive() {
    notices = []; renderLiveAlerts(); syncLiveCount();
    if (!isLiveUnlocked()) return { ok: true };
    try { return await postJson("/web/api/notifications/dismiss", { all: true }); } catch (_e) { return { ok: false }; }
  }

  function updateModalCountdown() {
    const expEl = getEl("v9ApprovalExpiry"), dlg = getEl("v9LeaseApprovalDialog"); if (!expEl || !dlg) return;
    const rem = Math.max(0, Math.ceil((modalExpiryAtMs - Date.now()) / 1000));
    expEl.textContent = rem > 0 ? `Expires in ${rem}s` : "Expired";
    if (rem <= 0) {
      if (modalTimer) { clearInterval(modalTimer); modalTimer = null; }
      dlg.querySelectorAll?.('[data-v9-lease-action="approve"]')?.forEach((b) => { b.disabled = true; });
    }
  }

  function closeApprovalModal(markDismissed = true) {
    if (modalTimer) { clearInterval(modalTimer); modalTimer = null; }
    if (markDismissed && activeModalReqId) dismissedReqIds.add(activeModalReqId);
    activeModalReqId = ""; modalExpiryAtMs = 0; modalBusy = false;
    const dlg = getEl("v9LeaseApprovalDialog");
    if (dlg) { if (dlg.open && typeof dlg.close === "function") dlg.close(); else { dlg.open = false; dlg.removeAttribute?.("open"); } }
    setFeedback("v9ApprovalStatus", ""); getEl("v9ApprovalStatus")?.classList?.add?.("hidden");
  }

  function bindApprovalModalEvents() {
    const dlg = getEl("v9LeaseApprovalDialog");
    if (!dlg || dlg.dataset?.v9NotifBound === "1") return;
    if (dlg.dataset) dlg.dataset.v9NotifBound = "1";
    getEl("v9ApprovalCloseBtn")?.addEventListener?.("click", () => closeApprovalModal(true));
    dlg.addEventListener?.("cancel", (ev) => { ev?.preventDefault?.(); closeApprovalModal(true); });
    dlg.addEventListener?.("close", () => { if (modalTimer) { clearInterval(modalTimer); modalTimer = null; } if (activeModalReqId) dismissedReqIds.add(activeModalReqId); activeModalReqId = ""; });
    let downOut = false;
    const isOut = (ev) => { if (typeof dlg.getBoundingClientRect !== "function") return false; const r = dlg.getBoundingClientRect(); return ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom; };
    dlg.addEventListener?.("pointerdown", (ev) => { downOut = ev.target === dlg && isOut(ev); });
    dlg.addEventListener?.("pointerup", (ev) => { if (downOut && ev.target === dlg && isOut(ev)) closeApprovalModal(true); downOut = false; });
    dlg.addEventListener?.("click", (ev) => { if (dlg.open && ev.target === dlg && isOut(ev)) closeApprovalModal(true); });
    dlg.querySelectorAll?.("[data-v9-lease-action]")?.forEach((btn) => btn.addEventListener("click", () => respondToActiveLease(btn.getAttribute("data-v9-lease-action"), Number(btn.getAttribute("data-v9-lease-hours") || 4))));
  }

  const setModalButtonsDisabled = (disabled) => {
    const off = Boolean(disabled);
    getEl("v9LeaseApprovalDialog")?.querySelectorAll?.("[data-v9-lease-action]")?.forEach((b) => { b.disabled = off; });
    const scopeEl = getEl("v9ApprovalScopeSelect"); if (scopeEl) scopeEl.disabled = off;
  };

  function openApprovalModal(req, forceOpen = false) {
    if (!req || !req.request_id || !isLiveUnlocked()) return;
    const rid = String(req.request_id);
    if (!forceOpen && dismissedReqIds.has(rid)) return;
    if (forceOpen) dismissedReqIds.delete(rid);
    const dlg = getEl("v9LeaseApprovalDialog"); if (!dlg) return;
    bindApprovalModalEvents(); activeModalReqId = rid;
    const remSec = Number.isFinite(Number(req.remaining_s)) && Number(req.remaining_s) > 0 ? Number(req.remaining_s) : Math.max(0, Math.round(Number(req.expires_at || 0) - Date.now() / 1000));
    modalExpiryAtMs = Date.now() + remSec * 1000;
    const codeEl = getEl("v9ApprovalMatchCode"), projEl = getEl("v9ApprovalProject"), sessEl = getEl("v9ApprovalSession"), reasonEl = getEl("v9ApprovalReason"), statusEl = getEl("v9ApprovalStatus"), chatEl = getEl("v9ApprovalChatLabel"), scopeEl = getEl("v9ApprovalScopeSelect");
    if (codeEl) codeEl.textContent = String(req.match_code || "----");
    const tp = String(req.project_name || req.project_id || "").trim(), cp = String(req.caller_project || "").trim();
    if (projEl) projEl.textContent = cp && tp && cp !== tp ? `${cp} -> ${tp}` : (tp || cp || "Unknown");
    if (sessEl) sessEl.textContent = String(req.session_title || req.short_session_id || req.session_id || "Unknown");
    if (chatEl) chatEl.textContent = String(req.chat_label || req.caller_project || req.short_session_id || "Chat");
    if (scopeEl) scopeEl.value = String(req.scope || "read_only") === "read_handoff" ? "read_handoff" : "read_only";
    if (reasonEl) reasonEl.textContent = String(req.reason || "No reason provided");
    if (statusEl) { statusEl.textContent = ""; statusEl.classList?.add?.("hidden"); }
    setModalButtonsDisabled(false); updateModalCountdown();
    if (modalTimer) clearInterval(modalTimer);
    if (remSec > 0) modalTimer = setInterval(updateModalCountdown, 1000);
    if (!dlg.open) { if (typeof dlg.showModal === "function") dlg.showModal(); else { dlg.open = true; dlg.setAttribute?.("open", ""); } }
  }

  function removeResolvedRequest(reqId) {
    const rid = String(reqId || "");
    pendingRequests = pendingRequests.filter((r) => String(r.request_id) !== rid);
    notices = notices.filter((n) => !(n.event === "lease_approval" && String(n.data?.request_id || "") === rid));
    dismissedReqIds.delete(rid); renderLiveAlerts(); syncLiveCount();
  }

  async function respondToActiveLease(action, durationHours) {
    const V9 = getV9(), rid = activeModalReqId;
    if (!rid || modalBusy || !isLiveUnlocked()) return;
    const scope = String(getEl("v9ApprovalScopeSelect")?.value || "read_only");
    modalBusy = true; setModalButtonsDisabled(true);
    const statusEl = getEl("v9ApprovalStatus"); if (statusEl) { statusEl.textContent = ""; statusEl.classList?.add?.("hidden"); }
    try {
      const body = action === "approve" ? { action: "approve", duration_hours: Number(durationHours || 4), scope } : { action: "deny" };
      const res = await postJson(`/web/api/leases/requests/${encodeURIComponent(rid)}/respond`, body);
      removeResolvedRequest(rid); closeApprovalModal(false);
      (V9.Passkeys?.refresh || V9.Passkeys?.syncSettingsSection)?.();
      const scopeLabel = scope === "read_handoff" ? "Read + Handoff" : "Read-Only";
      V9.showToast?.(action === "approve" ? `Approved ${body.duration_hours}h ${scopeLabel} lease` : "Denied remote lease request");
      return res;
    } catch (err) {
      const msg = (err && err.message) || "Failed to respond to lease request.";
      if (statusEl) { statusEl.textContent = msg; statusEl.classList?.remove?.("hidden"); }
      if (err && (err.status === 404 || /expired|resolved/i.test(msg))) removeResolvedRequest(rid);
      setModalButtonsDisabled(false); modalBusy = false; return null;
    }
  }

  async function openRequestById(requestId, forceOpen = true, fallbackReq = null) {
    const rid = String(requestId || "").trim(); if (!rid || !isLiveUnlocked()) return;
    let found = pendingRequests.find((r) => String(r.request_id) === rid);
    if (!found) {
      try { const res = await apiJson("/web/api/leases/requests"); if (Array.isArray(res?.requests)) { pendingRequests = res.requests; found = pendingRequests.find((r) => String(r.request_id) === rid); } } catch (_e) {}
    }
    if (!found && fallbackReq) found = fallbackReq;
    if (found) openApprovalModal(found, forceOpen); else getV9().showToast?.("Lease request already resolved or expired");
  }

  function handleDeepLinkLease(requestId) {
    const rid = String(requestId || "").trim(); if (!rid) return;
    if (!isLiveUnlocked()) { pendingDeepLinkId = rid; return; }
    pendingDeepLinkId = "";
    if (typeof root.history?.replaceState === "function" && root.location?.search) {
      const sp = new URLSearchParams(root.location.search);
      if (sp.has("lease_request")) { sp.delete("lease_request"); const qs = sp.toString(); root.history.replaceState(null, "", `${root.location.pathname}${qs ? `?${qs}` : ""}${root.location.hash || ""}`); }
    }
    openRequestById(rid, true);
  }

  function handlePendingDeepLink() {
    let rid = pendingDeepLinkId;
    if (!rid && typeof root.location?.search === "string") rid = new URLSearchParams(root.location.search).get("lease_request") || "";
    if (rid) handleDeepLinkLease(rid);
  }

  function handleSseEvent(eventName, payload) {
    if (!payload || typeof payload !== "object") return;
    if (eventName === "snapshot") {
      notices = (Array.isArray(payload.notices) ? payload.notices : []).map((x) => normalizeNotice(x)).filter(Boolean);
      pendingRequests = Array.isArray(payload.pending_lease_requests) ? payload.pending_lease_requests : [];
      renderLiveAlerts(); syncLiveCount();
      if (pendingDeepLinkId) handlePendingDeepLink();
      else if (pendingRequests.length && !getEl("v9LeaseApprovalDialog")?.open) openApprovalModal(pendingRequests[0], false);
      return;
    }
    if (eventName === "lease_request_resolved") {
      const rid = String(payload.request_id || ""), wasActive = activeModalReqId === rid;
      removeResolvedRequest(rid);
      if (wasActive) { closeApprovalModal(false); getV9().showToast?.(`Lease request ${String(payload.status || "resolved").toLowerCase()}`); }
      (getV9().Passkeys?.refresh || getV9().Passkeys?.syncSettingsSection)?.(); return;
    }
    const notice = normalizeNotice(payload, eventName); if (!notice) return;
    notices = [notice, ...notices.filter((x) => x.id !== notice.id)].slice(0, 40);
    renderLiveAlerts(); syncLiveCount();
    if (eventName === "lease_approval" && notice.data?.request_id) {
      const req = buildReqFromNotice(notice);
      if (req) { pendingRequests = [req, ...pendingRequests.filter((r) => r.request_id !== req.request_id)]; openApprovalModal(req, false); }
    }
  }

  function parseSseBlock(block) {
    if (!block || !block.trim()) return;
    let evName = "message"; const dataLines = [];
    block.split("\n").forEach((line) => {
      if (!line || line.startsWith(":")) return;
      if (line.startsWith("event:")) evName = line.slice(6).trim() || "message";
      else if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
    });
    if (dataLines.length) { try { handleSseEvent(evName, JSON.parse(dataLines.join("\n"))); } catch (_e) {} }
  }

  function scheduleSseReconnect() {
    if (!sseWanted || !isLiveUnlocked()) return;
    if (sseTimer) clearTimeout(sseTimer);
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
    try { activePushSub = await (await navigator.serviceWorker.ready).pushManager.getSubscription(); return activePushSub; }
    catch (_e) { activePushSub = null; return null; }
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
    } catch (err) { setFeedback("v9PushStatus", (err && err.message) || "Failed to update Web Push subscription.", "error"); }
    finally { pushBusy = false; renderSettingsPanel(); }
  }

  async function sendTestPush() {
    if (pushBusy || !isLiveUnlocked()) return;
    pushBusy = true; renderSettingsPanel();
    try {
      const res = await postJson("/web/api/push/test", {});
      setFeedback("v9PushStatus", `Test push: sent ${Number(res?.sent || 0)}, failed ${Number(res?.failed || 0)}, total ${Number(res?.total || 0)}.`, res?.failed && !res?.sent ? "error" : "ok");
      getV9().showToast?.("Sent test Web Push");
    } catch (err) { setFeedback("v9PushStatus", (err && err.message) || "Test push failed.", "error"); }
    finally { pushBusy = false; renderSettingsPanel(); }
  }

  async function saveTrigger(key, checked, inputEl) {
    if (!isLiveUnlocked()) { inputEl.checked = !checked; return; }
    const prev = config?.triggers ? Boolean(config.triggers[key]) : !checked;
    if (config?.triggers) config.triggers[key] = checked;
    try { const updated = await postJson("/web/api/notifications/config", { triggers: { [key]: checked } }); if (updated?.ok) config = updated; getV9().showToast?.("Updated notification trigger"); }
    catch (err) { if (config?.triggers) config.triggers[key] = prev; inputEl.checked = prev; getV9().showToast?.((err && err.message) || "Failed to update trigger"); }
  }

  async function saveWebhook(clearSecret = false) {
    if (webhookBusy || !isLiveUnlocked()) return;
    webhookBusy = true;
    const secretVal = String(getEl("v9WebhookSecret")?.value || "");
    const webhook = { url: String(getEl("v9WebhookUrl")?.value || "").trim(), enabled: Boolean(getEl("v9WebhookEnabled")?.checked), allow_lan: Boolean(getEl("v9WebhookAllowLan")?.checked) };
    if (clearSecret) webhook.clear_secret = true; else if (secretVal) webhook.secret = secretVal;
    try {
      const updated = await postJson("/web/api/notifications/config", { webhook });
      if (updated?.ok) config = updated;
      renderSettingsPanel(); setFeedback("v9WebhookStatus", clearSecret ? "Webhook signing secret cleared." : "Webhook settings saved.", "ok");
      getV9().showToast?.(clearSecret ? "Cleared webhook secret" : "Saved webhook settings");
    } catch (err) { setFeedback("v9WebhookStatus", (err && err.message) || "Failed to save webhook.", "error"); }
    finally { webhookBusy = false; }
  }

  async function testWebhook() {
    if (webhookBusy || !isLiveUnlocked()) return;
    webhookBusy = true;
    try {
      const res = await postJson("/web/api/notifications/webhook/test", {});
      if (res && res.ok === false) throw new Error(res.error || "Webhook test failed.");
      setFeedback("v9WebhookStatus", `Webhook test delivered (HTTP ${res?.status || 200}).`, "ok"); getV9().showToast?.("Webhook test delivered");
    } catch (err) { setFeedback("v9WebhookStatus", (err && err.message) || "Webhook test failed.", "error"); }
    finally { webhookBusy = false; }
  }

  function buildTriggersCard(unlocked) {
    const card = el("section", "v9-notif-card", null, { "aria-label": "Event Triggers" }), hdr = el("div", "v9-notif-card-hdr"), list = el("div", "v9-notif-triggers"), tr = config?.triggers || {};
    hdr.append(el("h4", "v9-notif-card-title", "Event Triggers"), el("span", `v9-notif-pill${unlocked ? " is-ok" : " is-warn"}`, unlocked ? "Live" : "Locked"));
    TRIGGERS.forEach(([key, label]) => list.appendChild(mkToggleRow("v9-toggle-row v9-notif-trig-row", label, { checked: tr[key] !== false, disabled: !unlocked, "data-v9-trigger": key }, (chk, inp) => saveTrigger(key, chk, inp))));
    card.append(hdr, list); return card;
  }

  function buildPushCard(unlocked) {
    const card = el("section", "v9-notif-card", null, { "aria-label": "Device Web Push" }), hdr = el("div", "v9-notif-card-hdr"), btnRow = el("div", "v9-notif-btn-row");
    const supported = isPushSupported(), perm = supported ? String(root.Notification.permission || "default") : "unsupported", subCount = Array.isArray(config?.push?.subscriptions) ? config.push.subscriptions.length : 0, isSub = Boolean(activePushSub);
    const pillTone = !supported ? "warn" : (perm === "denied" ? "error" : (isSub ? "ok" : ""));
    hdr.append(el("h4", "v9-notif-card-title", "Device Web Push"), el("span", `v9-notif-pill${pillTone ? ` is-${pillTone}` : ""}`, supported ? (isSub ? "Active" : perm) : "Unsupported", { id: "v9PushSupportPill" }));
    btnRow.append(mkBtn(`v9-nav-btn${isSub ? "" : " v9-btn-primary"}`, isSub ? "Unsubscribe" : "Enable Push", togglePushSubscription, { id: "v9PushEnableBtn", disabled: !unlocked || pushBusy }), mkBtn("v9-nav-btn", "Send Test Push", sendTestPush, { id: "v9PushTestBtn", disabled: !unlocked || pushBusy || subCount === 0 }));
    const summary = supported ? `Permission: ${perm} | Active subscriptions: ${subCount}` : `Headless/unsupported PushManager | Backend subscriptions: ${subCount}`;
    card.append(hdr, btnRow, el("p", "v9-notif-feedback", summary, { id: "v9PushStatus", role: "status", "aria-live": "polite" })); return card;
  }

  function buildWebhookCard(unlocked) {
    const wh = config?.webhook || {}, hasSec = Boolean(wh.has_secret), card = el("section", "v9-notif-card", null, { "aria-label": "Outbound Webhook" }), hdr = el("div", "v9-notif-card-hdr"), form = el("div", "v9-notif-form"), btns = el("div", "v9-notif-btn-row");
    hdr.append(el("h4", "v9-notif-card-title", "Outbound Webhook"), el("span", `v9-notif-pill${wh.enabled ? " is-ok" : ""}`, wh.enabled ? "Enabled" : "Disabled"));
    const urlField = el("label", "v9-notif-field", "Endpoint URL", { htmlFor: "v9WebhookUrl" }), secField = el("label", "v9-notif-field", "Signing Secret", { htmlFor: "v9WebhookSecret" });
    urlField.appendChild(el("input", "v9-input", null, { type: "url", id: "v9WebhookUrl", value: String(wh.url || ""), placeholder: "https://hooks.example.com/nexus", disabled: !unlocked }));
    secField.appendChild(el("input", "v9-input", null, { type: "password", id: "v9WebhookSecret", value: "", placeholder: hasSec ? "Configured (leave blank to keep)" : "HMAC-SHA256 signing secret", disabled: !unlocked }));
    btns.append(mkBtn("v9-nav-btn v9-btn-primary", "Save Webhook", () => saveWebhook(false), { id: "v9WebhookSaveBtn", disabled: !unlocked }), mkBtn(`v9-nav-btn${hasSec ? "" : " hidden"}`, "Clear Secret", () => saveWebhook(true), { id: "v9WebhookClearSecretBtn", disabled: !unlocked }), mkBtn("v9-nav-btn", "Send Test", testWebhook, { id: "v9WebhookTestBtn", disabled: !unlocked || !wh.url }));
    form.append(mkToggleRow("v9-toggle-row", "Enable Webhook Delivery", { id: "v9WebhookEnabled", checked: Boolean(wh.enabled), disabled: !unlocked }), urlField, secField, mkToggleRow("v9-toggle-row", "Allow LAN targets", { id: "v9WebhookAllowLan", checked: Boolean(wh.allow_lan), disabled: !unlocked }), btns, el("p", "v9-notif-feedback", "", { id: "v9WebhookStatus", role: "status", "aria-live": "polite" }));
    card.append(hdr, form); return card;
  }

  function renderSettingsPanel() {
    const mount = getEl("v9SettingsNotificationsMount"); if (!mount) return;
    mount.textContent = ""; const unlocked = isLiveUnlocked(), grid = el("div", "v9-notif-grid");
    grid.append(buildTriggersCard(unlocked), buildPushCard(unlocked), buildWebhookCard(unlocked)); mount.appendChild(grid);
  }

  async function loadConfig() {
    if (!isLiveUnlocked()) { config = null; return null; }
    try { const res = await apiJson("/web/api/notifications/config"); if (res?.ok) config = res; } catch (_e) {}
    return config;
  }

  async function syncSettingsSection() {
    renderSettingsPanel(); if (!isLiveUnlocked()) return;
    await Promise.all([loadConfig(), detectCurrentPushSub()]); renderSettingsPanel();
  }

  function bindSwMessages() {
    if (swListenerBound || typeof navigator === "undefined" || !navigator.serviceWorker?.addEventListener) return;
    swListenerBound = true;
    navigator.serviceWorker.addEventListener("message", (ev) => {
      const msg = ev?.data; if (!msg || typeof msg !== "object") return;
      if (msg.type === "nexus:open_lease_request" && msg.request_id) handleDeepLinkLease(msg.request_id);
      else if (msg.type === "nexus:lease_resolved" && msg.request_id) {
        const rid = String(msg.request_id), wasActive = activeModalReqId === rid;
        removeResolvedRequest(rid); if (wasActive) closeApprovalModal(false);
      } else if (msg.type === "nexus:notification_click" && msg.payload) {
        if (msg.payload.data?.request_id) handleDeepLinkLease(msg.payload.data.request_id);
        else if (msg.payload.url) navigateToNoticeUrl(msg.payload.url);
      }
    });
  }

  function reset() {
    stopSSE(); notices = []; pendingRequests = []; config = null; activePushSub = null; dismissedReqIds.clear();
    closeApprovalModal(false); const host = getEl("v9LiveAlertsHost"); if (host) host.textContent = "";
    syncLiveCount(); renderSettingsPanel();
  }

  function initDomBindings() {
    bindSwMessages(); bindApprovalModalEvents();
    bindOnce(getEl("v9SettingsBtn"), "click", () => syncSettingsSection());
    bindOnce(getEl("v9SettingsTabNotifications"), "click", () => syncSettingsSection());
  }

  const api = { startSSE, stopSSE, loadConfig, syncSettingsSection, refreshConfig: syncSettingsSection, renderSettingsPanel, renderLiveAlerts, dismissNotice, dismissAllLive, openApprovalModal, closeApprovalModal, handleDeepLinkLease, handlePendingDeepLink, reset, getStateSnapshot: () => ({ notices: notices.slice(), pendingRequests: pendingRequests.slice(), config }) };
  const V9 = getV9(); V9.Notifications = api; root.AgyV9.Notifications = api; root.V9.Notifications = api;
  if (typeof document !== "undefined") { if (document.readyState === "loading") document.addEventListener?.("DOMContentLoaded", initDomBindings, { once: true }); else initDomBindings(); }
})();
