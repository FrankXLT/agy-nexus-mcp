/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Topbar Notice Popover, Per-Warning Dismissal, Diff <dialog> & Unmapped M* Alert */
(() => {
  "use strict";
  const V9 = (window.AgyV9 = window.AgyV9 || {});
  const isLiveAuth = (s = V9.state) => (typeof V9.isLiveAuthenticated === "function" ? V9.isLiveAuthenticated() : Boolean(s && !s.demoMode && (s.sessionUnlocked || s.passphrase)));
  const rawEsc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#39;");
  const esc = (s) => (V9.escHtml ? V9.escHtml(s) : rawEsc(s));
  const DISMISS_KEY = "nexus_dismissed_notices_v1";
  const DISMISS_SVG = '<svg width="11" height="11" viewBox="0 0 12 12" fill="none" aria-hidden="true"><path d="M2.5 2.5L9.5 9.5M9.5 2.5L2.5 9.5" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>';
  let activeBundle = null, activeSync = null, activePulsePricing = null, activeNoticeKeys = [], lastCheckedKey = "", reloadBundleCb = null, eventsBound = false;
  let memDismissed = new Set(), catalogCount = 0, liveCount = 0;

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);

  function loadDismissedSet() {
    try {
      if (typeof localStorage === "undefined" || !localStorage) return new Set(memDismissed);
      const raw = localStorage.getItem(DISMISS_KEY), p = raw ? JSON.parse(raw) : null;
      if (Array.isArray(p)) return new Set(p.map((x) => String(x || "")).filter(Boolean));
      if (p && typeof p === "object") return new Set(Object.keys(p).filter((k) => p[k]));
    } catch (_e) { return new Set(memDismissed); }
    return new Set();
  }
  function saveDismissedSet(set) {
    const arr = Array.from(set).filter(Boolean); memDismissed = new Set(arr);
    try { if (typeof localStorage !== "undefined" && localStorage) localStorage.setItem(DISMISS_KEY, JSON.stringify(arr)); } catch (_e) {}
  }
  function catalogNoticeKey(sync) {
    const st = String(sync?.status || (sync?.update_available ? "update" : (sync?.override_active ? "override" : (sync?.local_repo_dirty ? "dirty" : "")))).trim();
    return `CATALOG_${st}:${sync?.remote_version || sync?.upstream_revision || sync?.local_version || sync?.effective_revision || st}`;
  }
  const unmappedNoticeKey = (list) => `UNMAPPED_MODELS:${list.map((m) => (typeof m === "string" ? m : String((m && (m.id || m.model_id || m.code || m.name)) || ""))).filter(Boolean).sort().join(",")}`;
  const calibratorNoticeKey = (al) => `${String(al?.code || "NOTICE").trim()}:${al?.cycle_key || al?.reset_time || al?.sunset_date || al?.key || "active"}`;
  const dismissBtnHtml = (key) => `<button type="button" class="v9-notice-dismiss" data-v9-dismiss-key="${esc(key)}" aria-label="Dismiss notice" title="Dismiss notice">${DISMISS_SVG}</button>`;
  const safeGithubIssueUrl = (url) => { const u = String(url || "").trim(); return /^https:\/\/github\.com\/[A-Za-z0-9._-]+\/[A-Za-z0-9._-]+\/issues\/new\b/i.test(u) && !/[\s<>"'`]/.test(u) ? u : ""; };
  const formatRatesPair = (inM, outM) => `$${(Number(inM || 0) / 1e6).toFixed(2)}/$${(Number(outM || 0) / 1e6).toFixed(2)}`;
  const hashKey = (str) => { let h = 2166136261; for (let i = 0; i < str.length; i += 1) { h ^= str.charCodeAt(i); h = Math.imul(h, 16777619); } return `${str.length}:${(h >>> 0).toString(16)}`; };
  const isPreviewForced = () => { try { const sp = new URLSearchParams(window.location.search || ""); return sp.get("preview_catalog") === "1" || sp.get("preview_catalog_banner") === "1"; } catch (_e) { return false; } };

  function renderDiffHtml(sync) {
    const d = (sync && sync.diff) || {}, ideLock = Array.isArray(d.ide_lock_violations) ? d.ide_lock_violations : [], rows = [];
    const metaHtml = `<div class="v9-diff-meta"><span><strong>Revision</strong> rev ${esc(d.revision_from || sync.effective_revision || "?")} to rev ${esc(d.revision_to || sync.upstream_revision || "?")}</span><span><strong>Updated</strong> ${esc(d.updated_at || "latest")}</span><span><strong>IDE Locks</strong> ${ideLock.length ? `WARN: ${esc(ideLock.join(", "))}` : "antigravity_ide preserved"}</span></div>`;
    (Array.isArray(d.rate_changes) ? d.rate_changes : []).forEach((rc) => rows.push(`<li class="v9-diff-row"><span class="v9-diff-model">${esc(rc.label || rc.model_key)} rates (${esc(rc.effective_from || "current")})</span><span class="v9-diff-delta">${esc(formatRatesPair(rc.old_in, rc.old_out))} to ${esc(formatRatesPair(rc.new_in, rc.new_out))} / 1M</span></li>`));
    (Array.isArray(d.api_changes) ? d.api_changes : []).forEach((ac) => rows.push(`<li class="v9-diff-row"><span class="v9-diff-model">${esc(ac.label || ac.model_key)} ${esc(ac.field)}</span><span class="v9-diff-delta">${esc(ac.old)} to ${esc(ac.new)}</span></li>`));
    (Array.isArray(d.new_models) ? d.new_models : []).forEach((mk) => rows.push(`<li class="v9-diff-row"><span class="v9-diff-model">New Model: ${esc(mk)}</span><span class="v9-diff-delta">Added to catalog</span></li>`));
    if (!rows.length && Array.isArray(d.summary_lines)) d.summary_lines.forEach((ln) => rows.push(`<li class="v9-diff-row"><span class="v9-diff-model">${esc(ln)}</span></li>`));
    return `${metaHtml}${rows.length ? `<ul class="v9-diff-list">${rows.join("")}</ul>` : `<p class="v9-cat-detail">Metadata revision increment only; no pricing delta detected.</p>`}`;
  }

  function openDiffModal(sync) {
    const dlg = getEl("v9CatalogDiffDialog"), body = getEl("v9CatalogDiffBody"), accBtn = getEl("v9CatalogDiffAcceptBtn");
    if (!dlg || !body) return;
    dlg.returnValue = ""; activeSync = sync; body.innerHTML = renderDiffHtml(sync);
    const canAccept = Boolean(!V9.state?.demoMode && isLiveAuth() && sync && sync.update_available);
    if (accBtn) { accBtn.disabled = !canAccept; accBtn.classList.toggle("hidden", !sync || !sync.update_available); }
    if (!dlg.open && typeof dlg.showModal === "function") dlg.showModal();
  }

  async function postCatalogAction(endpoint, busyBtn) {
    if (!isLiveAuth() || V9.state?.demoMode) return;
    if (busyBtn) busyBtn.disabled = true;
    try {
      const res = await V9.apiFetch(endpoint, { method: "POST", body: JSON.stringify({}) });
      activeSync = res.catalog_sync || activeSync;
      V9.showToast?.(endpoint.endsWith("/accept") ? `Accepted Price Book rev ${res.catalog_revision || activeSync?.effective_revision || ""}` : "Reset to repo-bundled Price Book");
      const dlg = getEl("v9CatalogDiffDialog"); if (dlg && dlg.open) dlg.close();
      if (typeof reloadBundleCb === "function") await reloadBundleCb();
    } catch (err) { V9.showToast?.(`Catalog sync error: ${err.message || "failed"}`); }
    finally { if (busyBtn) busyBtn.disabled = false; }
  }

  function bindDialogControls() {
    const dlg = getEl("v9CatalogDiffDialog");
    if (!dlg || dlg.dataset?.bound === "1") return;
    if (dlg.dataset) dlg.dataset.bound = "1";
    getEl("v9CatalogDiffCloseBtn")?.addEventListener?.("click", () => dlg.close());
    getEl("v9CatalogDiffCancelBtn")?.addEventListener?.("click", () => dlg.close());
    getEl("v9CatalogDiffAcceptBtn")?.addEventListener?.("click", (e) => postCatalogAction("/web/api/catalog/accept", e.currentTarget));
  }

  function renderPriceBookBannerHtml(sync, dismissed, activeKeys) {
    const showDemo = isPreviewForced() || Boolean(sync && sync._preview);
    if (V9.state.demoMode && !showDemo) return "";
    const st = String(sync?.status || "").trim();
    if (!sync || (!sync.update_available && !sync.override_active && !sync.local_repo_dirty && st !== "update" && st !== "stale" && st !== "error")) return "";
    const noticeKey = catalogNoticeKey(sync);
    if (dismissed?.has(noticeKey)) return "";
    if (activeKeys) activeKeys.push(noticeKey);

    let tone = "info", tag = "Price Book", title = `Price Book rev ${sync.effective_revision || sync.local_version || 1}`, detail = "";
    if (sync.update_available || st === "update") {
      tag = "Update Available";
      title = `Price Book rev ${sync.upstream_revision || sync.remote_version || "?"} available (local rev ${sync.effective_revision || sync.local_version || "?"})`;
      const nDiff = ((sync.diff && sync.diff.summary_lines) || []).length;
      detail = nDiff ? `${nDiff} change${nDiff === 1 ? "" : "s"} staged on ${sync.upstream_branch === "develop" ? "develop" : "main"}` : "Ready to preview";
    } else if (sync.override_active) {
      tone = "override"; tag = "Override Active";
      title = `User Price Book rev ${sync.effective_revision} active (repo bundled rev ${sync.bundled_revision})`;
      detail = "Saved in AGY_DATA_DIR/catalog_override.json";
    } else if (sync.local_repo_dirty) {
      tag = "Local Edits"; title = "Local repo Price Book edits active";
      detail = (sync.local_modified_files || []).join(", ");
    } else {
      tone = "warn"; tag = st === "stale" ? "Catalog Stale" : "Catalog Error";
      title = st === "stale" ? "Price Book catalog is stale" : "Price Book status check failed";
      detail = String(sync.error || (sync.local_version ? `Local version ${sync.local_version}` : "Check catalog sync"));
    }

    const canMutate = Boolean(!V9.state?.demoMode && isLiveAuth());
    const diffBtn = sync.update_available && sync.diff ? `<button type="button" class="v9-nav-btn" id="v9CatPreviewBtn">Preview Diff</button>` : "";
    const accBtn = sync.update_available ? `<button type="button" class="v9-nav-btn v9-btn-primary" id="v9CatAcceptBtn"${canMutate ? "" : " disabled"}>Accept Update</button>` : "";
    const rstBtn = sync.override_active ? `<button type="button" class="v9-nav-btn" id="v9CatResetBtn"${canMutate ? "" : " disabled"}>Reset Override</button>` : "";
    return `<div class="v9-cat-banner" data-tone="${tone}" data-notice-key="${esc(noticeKey)}" role="region" aria-label="Price Book update status"><div class="v9-cat-banner-msg"><span class="v9-cat-tag">${esc(tag)}</span><span class="v9-cat-title">${esc(title)}</span><span class="v9-cat-detail">${esc(detail)}</span></div><div class="v9-cat-actions">${diffBtn}${accBtn}${rstBtn}${dismissBtnHtml(noticeKey)}</div></div>`;
  }

  function renderUnmappedBannerHtml(bundle, dismissed, activeKeys) {
    const list = Array.isArray(bundle && bundle.unmapped_models) ? bundle.unmapped_models : [];
    if (!list.length) return "";
    const noticeKey = unmappedNoticeKey(list);
    if (dismissed?.has(noticeKey)) return "";
    if (activeKeys) activeKeys.push(noticeKey);
    const lead = list[0] || {}, stepsN = Number(lead.steps || 0);
    const modelId = typeof lead === "string" ? lead : (lead.id || "unknown");
    const msg = `Unmapped model code ${modelId}${list.length > 1 ? ` (+${list.length - 1} more)` : ""} seen in ${stepsN} step${stepsN === 1 ? "" : "s"}`;
    const issueUrl = safeGithubIssueUrl((bundle && bundle.unmapped_issue_url) || lead.issue_url || "");
    const linkHtml = issueUrl ? `<a class="v9-nav-btn v9-btn-warn" id="v9UnmappedReportLink" target="_blank" rel="noopener noreferrer" href="${esc(issueUrl)}">Report Model Code</a>` : "";
    return `<div class="v9-cat-banner" data-tone="warn" data-notice-key="${esc(noticeKey)}" role="status" aria-live="polite"><div class="v9-cat-banner-msg"><span class="v9-cat-tag">Unmapped Code</span><span class="v9-cat-title">${esc(msg)}</span><span class="v9-cat-detail">Fallback pricing applied until mapped in Price Book.</span></div><div class="v9-cat-actions">${linkHtml}${dismissBtnHtml(noticeKey)}</div></div>`;
  }

  const MODEL_NAMES = { claude_sonnet_5_5: "Claude Sonnet 5.5", claude_opus_5_5: "Claude Opus 5.5", gemini_4_hydrogen: "Gemini 4 Hydrogen", hydrogen: "Gemini 4 Hydrogen", gemini_4_carbon: "Gemini 4 Carbon", carbon: "Gemini 4 Carbon", gemini_4_neon: "Gemini 4 Neon", neon: "Gemini 4 Neon", gemini_4_argon: "Gemini 4 Argon", argon: "Gemini 4 Argon", flash_3_8: "Gemini 3.8 Flash", gpt_oss_120b: "GPT-OSS 120B" };
  const MODEL_SNAKE_RE = /(^|[^\w-])(claude_(?:sonnet|opus)_5_5|gemini_4_(?:hydrogen|carbon|neon|argon)|flash_3_8|gpt_oss_120b)(?![\w-])/gi;
  const MODEL_BARE_RE = /(^|[^\w-])(hydrogen|carbon|neon|argon)(?![\w-])/g;
  const humanizeModelKeys = (s) => String(s || "").replace(MODEL_SNAKE_RE, (_, p, k) => `${p}${MODEL_NAMES[k.toLowerCase()] || k}`).replace(MODEL_BARE_RE, (_, p, k) => `${p}${MODEL_NAMES[k] || k}`);

  function formatCalibratorAlertTag(al) {
    const code = String(al?.code || "").trim().toUpperCase();
    const prefix = String(al?.severity || "").trim().toUpperCase() === "HIGH" ? "HIGH \u00b7 " : "";
    if (code === "SHIFT_PARTNER") return `${prefix}CONSERVE`;
    if (code === "MODEL_SUNSET") return `${prefix}MODEL SUNSET`;
    return `${prefix}${code ? code.replace(/_/g, " ") : "NOTICE"}`;
  }

  function renderCalibratorAlertsHtml(bundle, dismissed, activeKeys) {
    const alerts = Array.isArray(bundle?.usage_calibrator?.alerts) ? bundle.usage_calibrator.alerts : [];
    if (!alerts.length) return "";
    const seen = new Set();
    return alerts.map((al) => {
      if (!al || typeof al !== "object") return "";
      const code = String(al.code || "").trim(), dedupeKey = `${code}|${String(al.cycle_key || al.title || al.summary || "")}`;
      if (dedupeKey !== "|" && seen.has(dedupeKey)) return "";
      seen.add(dedupeKey);
      const noticeKey = calibratorNoticeKey(al);
      if (dismissed?.has(noticeKey)) return "";
      if (activeKeys) activeKeys.push(noticeKey);
      const sev = String(al.severity || "WARNING").trim().toUpperCase();
      const title = humanizeModelKeys(al.title || al.summary || code || "Quota notice");
      const detail = humanizeModelKeys(al.recommended_action || (al.title && al.summary ? al.summary : ""));
      return `<div class="v9-cat-banner" data-tone="warn" data-alert-code="${esc(code)}" data-severity="${esc(sev)}" data-notice-key="${esc(noticeKey)}" role="status" aria-live="polite"><div class="v9-cat-banner-msg"><span class="v9-cat-tag">${esc(formatCalibratorAlertTag(al))}</span><span class="v9-cat-title">${esc(title)}</span>${detail ? `<span class="v9-cat-detail">${esc(detail)}</span>` : ""}</div><div class="v9-cat-actions">${dismissBtnHtml(noticeKey)}</div></div>`;
    }).filter(Boolean).join("");
  }

  function formatPulseModelTitle(dm) {
    const raw = typeof dm === "string" ? dm : String(dm?.label || dm?.model || dm?.model_key || dm?.key || dm?.id || dm?.pulse_model_id || "").trim();
    if (!raw) return "";
    if (typeof V9.UiShared?.normalizeModelLabel === "function") {
      const normalized = V9.UiShared.normalizeModelLabel(raw);
      if (normalized && normalized !== raw) return normalized;
    }
    const norm = raw.toLowerCase().replace(/\s*\((?:inherit|inherited)\)\s*/gi, " ").trim().replace(/[\s.-]+/g, "_");
    return MODEL_NAMES[norm] || humanizeModelKeys(raw);
  }
  const pulseDriftNoticeKey = (pp) => `PULSE_PRICING_DRIFT:${String(pp?.catalog_sha256 || pp?.latest_version || pp?.current_version || "drift").trim()}:${(Array.isArray(pp?.drifted_models) ? pp.drifted_models : []).map((m) => String((m && (m.model || m.model_key || m.id || m.label)) || "").trim()).filter(Boolean).sort().join(",")}`;
  function renderPulseDriftBannerHtml(pp, dismissed, activeKeys) {
    if (!pp || !pp.pricing_drift_detected) return "";
    const noticeKey = pulseDriftNoticeKey(pp);
    if (dismissed?.has(noticeKey)) return "";
    if (activeKeys) activeKeys.push(noticeKey);
    const drifted = Array.isArray(pp.drifted_models) ? pp.drifted_models : [], n = drifted.length;
    const title = n ? `Pricing drift detected on ${n} model${n === 1 ? "" : "s"}` : "OAW Pulse pricing drift detected";
    const names = drifted.slice(0, 2).map((m) => formatPulseModelTitle(m)).filter(Boolean);
    const detail = `${names.length ? `${names.join(", ")}${n > 2 ? ` +${n - 2} more` : ""} -- ` : ""}${pp.gemini_key_configured ? "Check Gemini API key & Price Book" : "Local rates diverge from OAW Pulse"}`;
    const openBtn = `<button type="button" class="v9-nav-btn v9-btn-warn" id="v9PulseDriftOpenBtn">Review Pricing</button>`;
    return `<div class="v9-cat-banner" data-tone="warn" data-pulse-drift="1" data-notice-key="${esc(noticeKey)}" role="status" aria-live="polite"><div class="v9-cat-banner-msg"><span class="v9-cat-tag">Pricing Drift</span><span class="v9-cat-title">${esc(title)}</span><span class="v9-cat-detail">${esc(detail)}</span></div><div class="v9-cat-actions">${openBtn}${dismissBtnHtml(noticeKey)}</div></div>`;
  }

  function positionPopover() {
    const pop = getEl("v9NoticePopover"); if (!pop || pop.classList?.contains?.("hidden")) return;
    const vw = typeof window !== "undefined" && Number(window.innerWidth) > 0 ? Number(window.innerWidth) : 1024;
    const vh = typeof window !== "undefined" && Number(window.innerHeight) > 0 ? Number(window.innerHeight) : 768;
    const pad = 8, isFixed = typeof getComputedStyle === "function" && getComputedStyle(pop).position === "fixed";
    if (pop.style) {
      pop.style.removeProperty?.("inset-inline-start"); pop.style.removeProperty?.("inset-inline-end");
      if (isFixed) pop.style.transform = "none"; else pop.style.removeProperty?.("transform");
      pop.style.maxInlineSize = `${Math.max(220, Math.min(390, vw - pad * 2))}px`; pop.style.maxBlockSize = `${Math.max(160, vh - 76)}px`;
    }
    if (typeof pop.getBoundingClientRect !== "function" || !pop.style) return;
    const r = pop.getBoundingClientRect();
    if (r.top > 0) pop.style.maxBlockSize = `${Math.max(160, vh - Math.ceil(r.top) - 12)}px`;
    if (isFixed) {
      if (r.left < pad) { pop.style.insetInlineEnd = "auto"; pop.style.insetInlineStart = `${pad}px`; }
      const r2 = pop.getBoundingClientRect();
      if (r2.right > vw - pad) { pop.style.insetInlineEnd = "auto"; pop.style.insetInlineStart = `${Math.max(pad, Math.floor(r2.left - (r2.right - (vw - pad))))}px`; }
      return;
    }
    const pLeft = pop.parentElement?.getBoundingClientRect?.().left || 0;
    if (r.left < pad) { pop.style.insetInlineEnd = "auto"; pop.style.insetInlineStart = `${Math.ceil(pad - pLeft)}px`; }
    const r2 = pop.getBoundingClientRect();
    if (r2.right > vw - pad) {
      if (pop.style.insetInlineStart) pop.style.insetInlineStart = `${(parseFloat(pop.style.insetInlineStart) || 0) - Math.ceil(r2.right - (vw - pad))}px`;
      else pop.style.insetInlineEnd = `${Math.ceil(r2.right - (vw - pad))}px`;
    }
  }

  const isAppUnlocked = () => Boolean(V9.state && (V9.state.passphrase || V9.state.sessionUnlocked || V9.state.demoMode));
  function openPopover() {
    const pop = getEl("v9NoticePopover"); if (!pop) return;
    V9._periodPopover?.closePeriodPopover?.(false); V9.PoolPopover?.closePopover?.(false); updateNoticeChrome(); pop.classList?.remove?.("hidden");
    getEl("v9NoticeBtn")?.setAttribute?.("aria-expanded", "true"); getEl("v9Topbar")?.classList?.add?.("is-popover-open"); positionPopover();
  }
  function closePopover(restoreFocus) {
    const pop = getEl("v9NoticePopover"), btn = getEl("v9NoticeBtn"), wasOpen = Boolean(pop && !pop.classList?.contains?.("hidden"));
    if (wasOpen) { pop.classList?.add?.("hidden"); pop.style?.removeProperty?.("inset-inline-start"); pop.style?.removeProperty?.("inset-inline-end"); pop.style?.removeProperty?.("transform"); }
    if (getEl("v9PoolPopover")?.classList?.contains?.("hidden") !== false) getEl("v9Topbar")?.classList?.remove?.("is-popover-open"); btn?.setAttribute?.("aria-expanded", "false");
    if (wasOpen && restoreFocus && typeof btn?.focus === "function") btn.focus();
  }
  const togglePopover = () => { const pop = getEl("v9NoticePopover"); if (pop) { if (pop.classList?.contains?.("hidden")) openPopover(); else closePopover(false); } };
  function openSettingsTab(tab) {
    closePopover(false);
    const trigger = getEl("v9NoticeBtn") || null, fn = V9.Settings?.activateSettingsTab || V9.activateSettingsTab;
    if (typeof fn === "function") fn(tab, trigger); else V9.Settings?.openDialog?.(tab, trigger);
    if (tab === "budget") getEl("v9SettingsPulseDriftMount")?.scrollIntoView?.({ block: "nearest" });
  }
  const openNotificationSettings = () => openSettingsTab("notifications"), openBudgetSettings = () => openSettingsTab("budget");

  function updateNoticeChrome(count) {
    if (count !== undefined) catalogCount = Math.max(0, Number(count) || 0);
    const wrap = getEl("v9NoticeWrap"), btn = getEl("v9NoticeBtn"), badge = getEl("v9NoticeBadge"), pop = getEl("v9NoticePopover"), n = catalogCount + liveCount;
    if (badge) { badge.textContent = n > 99 ? "99+" : String(n); badge.classList?.toggle?.("hidden", n === 0); }
    if (wrap) wrap.classList?.toggle?.("hidden", !isAppUnlocked());
    getEl("v9NoticeDismissAllBtn")?.classList?.toggle?.("hidden", n === 0);
    getEl("v9NoticeEmpty")?.classList?.toggle?.("hidden", n > 0);
    if (btn) btn.setAttribute?.("aria-label", n > 0 ? `Workspace notices (${n} unread)` : "Workspace notices");
    if (pop && !pop.classList?.contains?.("hidden")) positionPopover();
    if (btn && pop) btn.setAttribute?.("aria-expanded", pop.classList?.contains?.("hidden") ? "false" : "true");
  }

  const setLiveCount = (n) => { liveCount = Math.max(0, Number(n) || 0); updateNoticeChrome(); };
  const dismissNotice = (key) => { if (!key) return; const set = loadDismissedSet(); set.add(String(key)); saveDismissedSet(set); refreshUi(); };
  function dismissAllNotices() {
    if (activeNoticeKeys.length) { const set = loadDismissedSet(); activeNoticeKeys.forEach((k) => set.add(k)); saveDismissedSet(set); }
    liveCount = 0; const liveP = V9.Notifications?.dismissAllLive?.();
    if (liveP && typeof liveP.catch === "function") liveP.catch(() => {});
    closePopover(false); refreshUi();
  }

  function bindEvents() {
    [["v9NoticeBtn", togglePopover], ["v9NoticeDismissAllBtn", dismissAllNotices], ["v9NoticeSettingsBtn", openNotificationSettings]].forEach(([id, fn]) => {
      const el = getEl(id); if (el && el.dataset?.v9Bound !== "1") { if (el.dataset) el.dataset.v9Bound = "1"; el.addEventListener?.("click", (e) => { e?.stopPropagation?.(); fn(); }); }
    });
    const pop = getEl("v9NoticePopover"); if (pop && pop.dataset?.v9PopBound !== "1") { if (pop.dataset) pop.dataset.v9PopBound = "1"; pop.addEventListener?.("click", (e) => e?.stopPropagation?.()); }
    updateNoticeChrome(); if (eventsBound) return; eventsBound = true;
    if (typeof document !== "undefined" && typeof document.addEventListener === "function") {
      document.addEventListener("click", (e) => { const w = getEl("v9NoticeWrap"); if (w && typeof w.contains === "function" && !w.contains(e.target)) closePopover(false); });
      document.addEventListener("keydown", (e) => { if (!document.querySelector?.("dialog[open]") && e.key === "Escape") closePopover(true); });
    }
    if (typeof window !== "undefined" && typeof window.addEventListener === "function") window.addEventListener("resize", () => positionPopover());
  }

  function reset() {
    activeBundle = null; activeSync = null; activePulsePricing = null; activeNoticeKeys = []; lastCheckedKey = ""; reloadBundleCb = null; memDismissed = new Set(); catalogCount = 0; liveCount = 0;
    const host = getEl("v9CatalogAlertHost"); if (host) host.innerHTML = "";
    V9.Settings?.renderPulsePricingDrift?.(null); closePopover(false); updateNoticeChrome(0);
    const dlg = getEl("v9CatalogDiffDialog"); if (dlg && dlg.open) dlg.close();
  }

  function buildPreviewBundle(bundle) {
    const sync = Object.assign({ _preview: true, effective_revision: 2, upstream_revision: 3, bundled_revision: 2, update_available: true, override_active: false, diff: { revision_from: 2, revision_to: 3, updated_at: "2026-12-01", rate_changes: [{ model_key: "carbon", label: "Gemini 4 Carbon", effective_from: "2026-12-01", old_in: 2e6, old_out: 10e6, new_in: 4e6, new_out: 20e6 }], api_changes: [], new_models: [], ide_lock_violations: [], summary_lines: ["$ Gemini 4 Carbon: $2.00/$10.00 -> $4.00/$20.00 per 1M"] } }, (bundle && bundle.catalog_sync) || {});
    sync._preview = true; sync.update_available = true; sync.upstream_revision = Math.max(3, Number(sync.effective_revision || 2) + 1);
    const unmapped = (bundle && Array.isArray(bundle.unmapped_models) && bundle.unmapped_models.length) ? bundle.unmapped_models : [{ id: "MODEL_PLACEHOLDER_M610", steps: 4, tokens: 1200 }];
    return Object.assign({}, bundle || {}, { catalog_sync: sync, unmapped_models: unmapped, unmapped_issue_url: (bundle && bundle.unmapped_issue_url) || "https://github.com/FrankXLT/agy-nexus-mcp/issues/new?title=Unmapped%20M610" });
  }

  function render(bundle, opts) {
    bindDialogControls(); bindEvents();
    if (opts && typeof opts.onReload === "function") reloadBundleCb = opts.onReload;
    const pulseOnly = Boolean(bundle && bundle._pulseOnly), demo = Boolean(V9.state?.demoMode);
    if (!pulseOnly) activeBundle = bundle || null;
    const effBundle = (!pulseOnly && isPreviewForced() && (!bundle?.catalog_sync?.update_available || !(bundle?.unmapped_models || []).length)) ? buildPreviewBundle(bundle) : bundle;
    const sync = (effBundle && effBundle.catalog_sync) || activeSync;
    if (effBundle && effBundle.catalog_sync) activeSync = effBundle.catalog_sync;
    const hasExp = Boolean(effBundle && "pulse_pricing" in effBundle && effBundle.pulse_pricing);
    const pp = demo ? ((!pulseOnly && hasExp) ? effBundle.pulse_pricing : null) : ((effBundle && "pulse_pricing" in effBundle) ? (effBundle.pulse_pricing || null) : (V9.state?.bootDoc?.pulse_pricing ?? activePulsePricing));
    activePulsePricing = pp || null;
    V9.Settings?.renderPulsePricingDrift?.(activePulsePricing);
    const host = getEl("v9CatalogAlertHost");
    if (!host) { updateNoticeChrome(0); return; }
    const dismissed = loadDismissedSet(), keys = [];
    host.innerHTML = [renderPriceBookBannerHtml(sync, dismissed, keys), renderUnmappedBannerHtml(effBundle, dismissed, keys), renderCalibratorAlertsHtml(effBundle, dismissed, keys), renderPulseDriftBannerHtml(activePulsePricing, dismissed, keys)].filter(Boolean).join("");
    activeNoticeKeys = keys;
    if (host.dataset?.v9DismissBound !== "1" && typeof host.addEventListener === "function") {
      if (host.dataset) host.dataset.v9DismissBound = "1";
      host.addEventListener("click", (e) => {
        const btn = e?.target?.closest ? e.target.closest(".v9-notice-dismiss") : (e?.target?.dataset?.v9DismissKey ? e.target : null);
        const key = btn && (btn.dataset?.v9DismissKey || btn.getAttribute?.("data-v9-dismiss-key"));
        if (key) { e?.stopPropagation?.(); dismissNotice(key); return; }
        if (e?.target?.closest?.('[data-pulse-drift="1"]') && !e?.target?.closest?.("#v9PulseDriftOpenBtn")) { e?.stopPropagation?.(); openBudgetSettings(); }
      });
    }
    getEl("v9CatPreviewBtn")?.addEventListener?.("click", () => openDiffModal(sync));
    getEl("v9CatAcceptBtn")?.addEventListener?.("click", (e) => postCatalogAction("/web/api/catalog/accept", e.currentTarget));
    getEl("v9CatResetBtn")?.addEventListener?.("click", (e) => postCatalogAction("/web/api/catalog/reset", e.currentTarget));
    getEl("v9PulseDriftOpenBtn")?.addEventListener?.("click", (e) => { e?.stopPropagation?.(); openBudgetSettings(); });
    updateNoticeChrome(keys.length);
  }

  const refreshUi = () => {
    if (V9.state?.demoMode) {
      const hadPulse = Boolean(activePulsePricing); activePulsePricing = null;
      if (activeBundle) { render(activeBundle); return; }
      if (hadPulse) { render({ _pulseOnly: true, pulse_pricing: null }); return; }
    }
    if (activeBundle) render(activeBundle); else if (activePulsePricing) render({ _pulseOnly: true, pulse_pricing: activePulsePricing }); else updateNoticeChrome(activeNoticeKeys.length);
  };
  function syncPulsePricing(pp) {
    if (V9.state?.demoMode) { if (activePulsePricing !== null) { activePulsePricing = null; render(activeBundle || { _pulseOnly: true, pulse_pricing: null }); } return; }
    const next = pp || null;
    if (next === activePulsePricing) return;
    activePulsePricing = next;
    if (activeBundle && "pulse_pricing" in activeBundle) activeBundle = Object.assign({}, activeBundle, { pulse_pricing: next });
    refreshUi();
  }

  async function refreshStatusOnce(bundle, rerenderCb) {
    if (V9.state?.demoMode || !isLiveAuth()) return;
    const scopeId = V9.state?.passphrase ? hashKey(V9.state.passphrase) : "passkey-session";
    const key = `${scopeId}:${bundle?.version || ""}`;
    if (lastCheckedKey === key) return;
    lastCheckedKey = key;
    try {
      const res = await V9.apiFetch("/web/api/catalog/status");
      if (res && res.ok && res.catalog_sync) {
        activeSync = res.catalog_sync;
        if (V9.state.bundle) { V9.state.bundle.catalog_sync = res.catalog_sync; render(V9.state.bundle, { onReload: rerenderCb }); }
      }
    } catch (_err) { /* Fail-open when offline or unreachable */ }
  }

  V9.CatalogBanner = { render, refreshStatusOnce, openDiffModal, renderDiffHtml, renderCalibratorAlertsHtml, renderPulseDriftBannerHtml, syncPulsePricing, openPopover, closePopover, togglePopover, setLiveCount, refreshUi, bindEvents, reset };
})();
