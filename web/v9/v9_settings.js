/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Settings Drawer Panel, Appearance, Palette, Density, Budget & Update Opt-Out */
(() => {
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  root.V9 = root.V9 || V9;
  const PALETTES = ["maritime", "fjord", "jade", "telemetry"], CORNERS = ["sharp", "subtle", "rounded"];
  const SETTINGS_TABS = ["appearance", "security", "notifications", "budget"];
  const PANEL_IDS = { appearance: "v9SettingsPanelAppearance", security: "v9SettingsPanelSecurity", notifications: "v9SettingsPanelNotifications", budget: "v9SettingsPanelBudget", quota: "v9SettingsPanelQuota" };
  const DEMO_OPT_OUT_KEY = "nexus_v9_demo_opt_out";
  const CLOCK_OPTS = [["auto", "Auto"], ["24h", "24-Hour"], ["12h", "12-Hour"]];
  const DATE_OPTS = [["auto", "Auto"], ["iso", "YYYY-MM-DD"], ["mdy", "MMM D, YYYY"], ["dmy", "D MMM YYYY"]];
  const USD_STYLE_OPTS = [["auto", "Auto"], ["cents", "Exact Cents"], ["compact", "Compact"]];
  const PREF_KEYS = { clockFormat: "nexus_v9_clock_fmt", dateFormat: "nexus_v9_date_fmt", usdStyle: "nexus_v9_usd_style", creditsPurchasedUsd: "nexus_v9_credits_usd", effectivePlanCostUsd: "nexus_v9_plan_cost_usd" };
  const boundEvts = new WeakMap(), boundDlgs = new WeakSet();
  let triggerRef = null, activeTab = "appearance", budgetSavedTimer = null, savingBudget = false, savingOptOut = false, openingDrawer = false, cachedPulsePricing = null;

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const qsa = (node, sel) => (node && typeof node.querySelectorAll === "function" ? Array.from(node.querySelectorAll(sel)) : []);
  const getDrawer = () => getEl("v9ProfileDrawer");
  const getSettingsHost = () => { const d = getDrawer(); return d ? (d.querySelector?.('[data-drawer-panel="settings"]') || getEl("v9SettingsTablist")?.parentNode || d) : getEl("v9SettingsDialog"); };
  const getDialog = () => getDrawer() || getEl("v9SettingsDialog");
  const getState = () => (V9.state = V9.state || {});
  const readStore = (k) => { try { return typeof localStorage !== "undefined" ? localStorage.getItem(k) : null; } catch (_) { return null; } };
  const writeStore = (k, v) => { try { if (typeof localStorage !== "undefined") localStorage.setItem(k, String(v)); } catch (_) {} };
  const delStore = (k) => { try { if (typeof localStorage !== "undefined") localStorage.removeItem(k); } catch (_) {} };
  const dispatchEvt = (name, detail) => { if (typeof root.dispatchEvent === "function" && typeof CustomEvent === "function") root.dispatchEvent(new CustomEvent(name, { detail })); };

  function makeEl(tag, attrs, text) {
    const node = document.createElement(tag);
    if (attrs) Object.entries(attrs).forEach(([k, v]) => {
      if (v !== null && v !== undefined && v !== false) { if (k === "class") node.className = String(v); else node.setAttribute?.(k, v === true ? "" : String(v)); }
    });
    if (text !== undefined) node.textContent = String(text);
    return node;
  }

  function readWindowLimit(budget, winKey) {
    const defaults = (V9.BudgetLimits && V9.BudgetLimits.DEFAULTS) || { "5h": 5, "7d": 20 };
    const n = Number(budget && budget.windows && budget.windows[winKey] && budget.windows[winKey].limit_usd);
    return Number.isFinite(n) && n >= 0 ? n : defaults[winKey];
  }

  function resolveAppearanceState() {
    const st = getState(), theme = String(st.theme || readStore("nexus_v9_theme") || "white");
    const paper = theme === "paper" || theme === "dark-paper" || (theme === "auto" && readStore("nexus_v9_paper") === "1") || Boolean(st.paperSurface && theme !== "white" && theme !== "dark");
    let appearance = String(st.appearance || readStore("nexus_v9_appearance") || "");
    if (!["light", "dark", "auto"].includes(appearance)) appearance = theme === "auto" ? "auto" : (theme.startsWith("dark") ? "dark" : "light");
    return { theme, appearance, paper };
  }

  function setGroupActive(dlg, attr, activeVal) {
    qsa(dlg, `[${attr}]`).forEach((btn) => {
      const active = btn.getAttribute?.(attr) === activeVal;
      btn.classList?.toggle?.("active", active); btn.setAttribute?.("aria-pressed", String(active));
    });
  }

  function syncUpdateStatusUI() {
    const st = getState(), toggle = getEl("v9SettingsUpdateCheck"), statusEl = getEl("v9SettingsUpdateStatus");
    const demo = Boolean(st.demoMode), optOut = demo ? readStore(DEMO_OPT_OUT_KEY) === "1" : Boolean(st.releaseInfo && st.releaseInfo.opt_out);
    if (toggle) toggle.checked = !optOut;
    if (!statusEl) return;
    if (demo) { statusEl.textContent = optOut ? "Demo mode: update checks paused (local preference)." : "Demo mode: update checks enabled (local preference)."; return; }
    const info = st.releaseInfo, tag = info && (info.latest_tag || info.latest_version);
    statusEl.textContent = optOut ? "Automatic GitHub release checks are paused." : (info && info.update_available ? `Update available: ${tag || "new release"}.` : (tag ? `Up to date (${tag}).` : "Automatic GitHub release checks are enabled."));
  }

  function prefillBudgetInputs() {
    const st = getState();
    let budget = st.bundle && st.bundle.gemini_api_budget ? st.bundle.gemini_api_budget : null;
    if (!budget && st.demoMode && typeof V9.DemoQuota?.buildDemoBudget === "function") budget = V9.DemoQuota.buildDemoBudget();
    [["v9SettingsLimit5h", "5h"], ["v9SettingsLimit7d", "7d"]].forEach(([id, key]) => { const inp = getEl(id); if (inp) inp.value = String(readWindowLimit(budget, key)); });
  }

  function readDisplayPrefsSafe() {
    if (typeof V9.getDisplayPrefs === "function") {
      const p = V9.getDisplayPrefs() || {}, ov = typeof V9.getBillingOverrides === "function" ? (V9.getBillingOverrides() || {}) : {};
      return { clockFormat: p.clockFormat || "auto", dateFormat: p.dateFormat || "auto", usdStyle: p.usdStyle || "auto", creditsPurchasedUsd: p.creditsPurchasedUsd !== undefined ? p.creditsPurchasedUsd : (ov.creditsPurchasedUsd ?? null), effectivePlanCostUsd: p.effectivePlanCostUsd !== undefined ? p.effectivePlanCostUsd : (ov.effectivePlanCostUsd ?? null) };
    }
    const st = getState(), rawCr = st.creditsPurchasedUsd ?? readStore(PREF_KEYS.creditsPurchasedUsd), rawPl = st.effectivePlanCostUsd ?? readStore(PREF_KEYS.effectivePlanCostUsd);
    const numOr = (v, fb) => (v !== null && v !== undefined && v !== "" && Number.isFinite(Number(v)) && Number(v) >= 0 ? Number(v) : fb);
    return { clockFormat: st.clockFormat || readStore(PREF_KEYS.clockFormat) || "auto", dateFormat: st.dateFormat || readStore(PREF_KEYS.dateFormat) || "auto", usdStyle: st.usdStyle || readStore(PREF_KEYS.usdStyle) || "auto", creditsPurchasedUsd: numOr(rawCr, null), effectivePlanCostUsd: numOr(rawPl, null) };
  }

  function ensureMount(mountId, panelId, ariaLabel, afterId) {
    if (typeof document === "undefined" || typeof document.createElement !== "function") return null;
    let mount = getEl(mountId); if (mount) return mount;
    const panel = getEl(panelId); if (!panel) return null;
    mount = makeEl("section", { id: mountId, class: "v9-settings-section", "aria-label": ariaLabel });
    const afterEl = afterId ? getEl(afterId) : null;
    if (afterEl && afterEl.parentNode === panel && afterEl.nextSibling) panel.insertBefore(mount, afterEl.nextSibling);
    else panel.appendChild(mount);
    return mount;
  }

  function makeSettingRow(titleText, hintText, ctrlNode, opts) {
    const row = makeEl("div", { class: "v9-setting-row" }), meta = makeEl("div", { class: "v9-setting-meta" });
    const titleAttrs = { class: "v9-settings-row-title" };
    if (opts && opts.forId) titleAttrs.for = opts.forId;
    meta.append(makeEl(opts && opts.forId ? "label" : "span", titleAttrs, titleText));
    if (hintText || (opts && opts.hintId)) {
      const hintAttrs = { class: "v9-settings-hint" };
      if (opts && opts.hintId) hintAttrs.id = opts.hintId;
      meta.append(makeEl("span", hintAttrs, hintText || ""));
    }
    const ctrl = makeEl("div", { class: "v9-setting-ctrl" });
    ctrl.append(ctrlNode); row.append(meta, ctrl); return row;
  }

  function buildSegGroup(id, attr, opts, ariaLabel) {
    const seg = makeEl("div", { id, class: "v9-app-seg", role: "group", "aria-label": ariaLabel });
    opts.forEach(([val, lbl]) => seg.appendChild(makeEl("button", { type: "button", class: "v9-app-btn", [attr]: val, "aria-pressed": "false" }, lbl)));
    return seg;
  }

  function ensureDisplayLocaleSection() {
    const mount = ensureMount("v9SettingsDisplayLocaleMount", "v9SettingsPanelAppearance", "Display and locale");
    if (!mount || getEl("v9SettingsDateFmtSelect")) return mount;
    mount.textContent = "";
    const sel = makeEl("select", { id: "v9SettingsDateFmtSelect", class: "v9-select", name: "dateFormat" });
    DATE_OPTS.forEach(([val, lbl]) => { const o = makeEl("option", { value: val }, lbl); o.value = val; sel.appendChild(o); });
    mount.append(makeEl("h3", { class: "v9-settings-label" }, "Display & Locale"), makeSettingRow("Clock Format", "Card & axis timestamps", buildSegGroup("v9SettingsClockSeg", "data-v9-clock-fmt", CLOCK_OPTS, "Clock format")), makeSettingRow("Date Format", "Locale date order", sel, { forId: "v9SettingsDateFmtSelect" }), makeSettingRow("USD Number Style", "Compact USD display", buildSegGroup("v9SettingsUsdFormatSeg", "data-v9-usd-style", USD_STYLE_OPTS, "USD number style")), makeEl("p", { class: "v9-settings-hint" }, "Display-only formatting in USD ($); zero currency conversion."));
    return mount;
  }

  function ensureBillingOverridesSection() {
    const mount = ensureMount("v9SettingsBillingOverridesMount", "v9SettingsPanelBudget", "Monthly plan and credits override in USD", "v9SettingsBudgetForm");
    if (!mount || getEl("v9SettingsCreditsUsdInput")) return mount;
    mount.textContent = "";
    const mkUsdCtrl = (id, name, ph) => {
      const field = makeEl("span", { class: "v9-settings-budget-field" }), wrap = makeEl("span", { class: "v9-usd-wrap" });
      const attrs = { id, class: "v9-input", name, type: "number", min: "0", step: "0.01", inputmode: "decimal", "aria-describedby": "v9SettingsBillingHint" };
      if (ph) attrs.placeholder = ph;
      wrap.append(makeEl("span", { class: "v9-usd-prefix", "aria-hidden": "true" }, "$"), makeEl("input", attrs));
      field.append(wrap); return field;
    };
    mount.append(makeEl("h3", { class: "v9-settings-label" }, "Monthly Plan & Credits Override (USD)"), makeSettingRow("Credits Purchased (USD)", "Top-up credits added this month", mkUsdCtrl("v9SettingsCreditsUsdInput", "creditsPurchasedUsd", "0"), { forId: "v9SettingsCreditsUsdInput" }), makeSettingRow("Monthly Plan Cost (USD)", "Optional override for monthly tier fee", mkUsdCtrl("v9SettingsPlanCostUsdInput", "effectivePlanCostUsd", "Auto (tier fee)"), { forId: "v9SettingsPlanCostUsdInput" }), makeSettingRow("Reset Overrides", "Restore automatic tier fee and zero credits", makeEl("button", { type: "button", id: "v9SettingsBillingResetBtn", class: "v9-nav-btn" }, "Reset Overrides")), makeEl("p", { id: "v9SettingsBillingHint", class: "v9-settings-hint" }, "USD ($) only. Adds purchased credits and optionally overrides the monthly tier fee."));
    return mount;
  }

  const hideStaleDigestMount = () => { const m = getEl("v9SettingsDigestMount"); if (m) { m.hidden = true; m.textContent = ""; } };
  const PULSE_MODEL_TITLES = { carbon: "Gemini 4 Carbon", neon: "Gemini 4 Neon", argon: "Gemini 4 Argon", hydrogen: "Gemini 4 Hydrogen", flash_3_8: "Gemini 3.8 Flash", claude_opus_5_5: "Claude Opus 5.5", claude_sonnet_5_5: "Claude Sonnet 5.5", gpt_oss_120b: "GPT-OSS 120B" };
  const fmtPulseModel = (dm) => { const raw = String(dm?.label || dm?.display_name || dm?.model || dm?.model_key || dm?.id || "").trim(); if (!raw) return "unknown"; const norm = V9.UiShared?.normalizeModelLabel?.(raw); return (norm && norm !== raw ? norm : "") || PULSE_MODEL_TITLES[raw.toLowerCase().replace(/-/g, "_")] || norm || raw; };
  const fmtPulseRate = (v) => {
    const n = v === null || v === undefined || v === "" ? NaN : Number(v);
    if (!Number.isFinite(n)) return "--";
    const u = Math.abs(n) >= 1000 ? n / 1e6 : n;
    return `$${u >= 1 ? u.toFixed(2) : (u > 0 && Math.round(u * 1000) % 10 !== 0 ? u.toFixed(3) : u.toFixed(2))}`;
  };
  const resolvePulsePricing = (pp) => {
    const st = getState();
    if (pp !== undefined) return (cachedPulsePricing = pp || null);
    if (st.demoMode) { cachedPulsePricing = null; return st.bundle?.pulse_pricing || null; }
    return st.bundle?.pulse_pricing || st.bootDoc?.pulse_pricing || cachedPulsePricing || null;
  };
  function renderPulsePricingDrift(pulsePricing) {
    const pp = resolvePulsePricing(pulsePricing), mount = getEl("v9SettingsPulseDriftMount");
    if (!mount) return null;
    const drifted = Array.isArray(pp?.drifted_models) ? pp.drifted_models : [];
    if (!pp || !pp.pricing_drift_detected) { mount.hidden = true; mount.textContent = ""; return mount; }
    mount.hidden = false; mount.textContent = "";
    const card = makeEl("article", { class: "v9-drawer-feed-card", role: "status", "aria-live": "polite" });
    const head = makeEl("div", { class: "v9-drawer-card-head" });
    head.append(makeEl("h4", null, "OAW Pulse Catalog Sync"), makeEl("span", { class: "va-pill", "data-variant": "status", "data-state": "warn" }, "Pricing Drift Detected"));
    const stripV = (s) => String(s || "").replace(/^v/i, ""), ver = [pp.current_version && `v${stripV(pp.current_version)}`, pp.latest_version && stripV(pp.latest_version) !== stripV(pp.current_version) && `latest v${stripV(pp.latest_version)}`].filter(Boolean).join(" -> ");
    const hint = pp.gemini_key_configured ? " Check Gemini API key configuration and Price Book alignment." : " Review bundled Price Book against live OAW Pulse rates.";
    card.append(head, makeEl("p", { class: "v9-drawer-card-meta" }, `Local model rates diverge from the live OAW Pulse catalog${ver ? ` (${ver})` : ""}.${hint}`));
    if (drifted.length) {
      const list = makeEl("ul", { class: "v9-diff-list" });
      drifted.forEach((dm) => {
        if (!dm || typeof dm !== "object") return;
        const lIn = dm.local_input ?? dm.local?.input_per_1m_usd, lOut = dm.local_output ?? dm.local?.output_per_1m_usd, lCa = dm.local_cache_read ?? dm.local?.cached_input_per_1m_usd;
        const pIn = dm.pulse_input ?? dm.pulse?.input_per_1m_usd, pOut = dm.pulse_output ?? dm.pulse?.output_per_1m_usd, pCa = dm.pulse_cache_read ?? dm.pulse?.cached_input_per_1m_usd;
        const cache = (lCa != null || pCa != null) ? ` | cache ${fmtPulseRate(lCa)} -> ${fmtPulseRate(pCa)}` : "";
        const row = makeEl("li", { class: "v9-diff-row" });
        row.append(makeEl("span", { class: "v9-diff-model" }, fmtPulseModel(dm)), makeEl("span", { class: "v9-diff-delta v9-mono-num" }, `local ${fmtPulseRate(lIn)}/${fmtPulseRate(lOut)} vs Pulse ${fmtPulseRate(pIn)}/${fmtPulseRate(pOut)}${cache} / 1M`));
        list.appendChild(row);
      });
      card.appendChild(list);
    }
    mount.appendChild(card); return mount;
  }

  const isLiveUnlocked = () => { const st = getState(); return Boolean(V9.isLiveAuthenticated?.() ?? (!st.demoMode && (st.sessionUnlocked || st.passphrase))); };
  const syncSecurityLockedHint = () => { const hint = getEl("v9SecurityLockedHint"), mount = getEl("v9SettingsPasskeysMount"); if (hint) hint.classList?.toggle?.("hidden", isLiveUnlocked() && (!mount || !mount.classList?.contains?.("hidden"))); };
  const syncPasskeysSection = () => { const pk = root.V9?.Passkeys || V9.Passkeys; if (typeof pk?.refresh === "function") pk.refresh(); else pk?.syncSettingsSection?.(); syncSecurityLockedHint(); };
  const getTabButtons = (host) => qsa(getEl("v9SettingsTablist") || host, '[role="tab"][data-v9-settings-tab]');

  function resolveTabName(name, host) {
    const tabs = getTabButtons(host).map((b) => b.getAttribute?.("data-v9-settings-tab")).filter(Boolean);
    const avail = tabs.length ? tabs : SETTINGS_TABS;
    if (avail.includes(name)) return name;
    if (name === "quota" && avail.includes("budget")) return "budget";
    return avail.includes("appearance") ? "appearance" : (avail[0] || "appearance");
  }

  function setActiveTab(name, opts) {
    const host = getSettingsHost(), next = resolveTabName(name, host), hasTablist = Boolean(getEl("v9SettingsTablist"));
    activeTab = next;
    if (!hasTablist && typeof V9.ProfileDrawer?.switchSection === "function") {
      if (!opts?.skipHooks) V9.ProfileDrawer.switchSection(next, opts?.focus ? { focusTab: true } : undefined);
      return next;
    } else {
      let activeBtn = null;
      const buttons = getTabButtons(host), toggled = new Set();
      buttons.forEach((btn) => {
        const tName = btn.getAttribute?.("data-v9-settings-tab"), isSel = tName === next;
        btn.setAttribute?.("aria-selected", String(isSel)); btn.setAttribute?.("tabindex", isSel ? "0" : "-1"); btn.classList?.toggle?.("active", isSel);
        if (isSel) {
          activeBtn = btn; const p = btn.parentNode;
          if (p && typeof p.scrollLeft === "number" && p.scrollWidth > p.clientWidth && typeof btn.offsetLeft === "number") { const l = btn.offsetLeft - 16, r = btn.offsetLeft + (btn.offsetWidth || 0) + 16; if (l < p.scrollLeft) p.scrollLeft = Math.max(0, l); else if (r > p.scrollLeft + p.clientWidth) p.scrollLeft = Math.max(0, r - p.clientWidth); }
        }
        const ctrlId = btn.getAttribute?.("aria-controls") || PANEL_IDS[tName], panel = ctrlId ? getEl(ctrlId) : null;
        if (panel) { panel.hidden = !isSel; toggled.add(ctrlId); }
      });
      Object.entries(PANEL_IDS).forEach(([k, id]) => { if (!toggled.has(id)) { const p = getEl(id); if (p) p.hidden = k !== next; } });
      if (opts && opts.focus) activeBtn?.focus?.();
    }
    if (!opts || !opts.skipHooks) {
      if (next === "security") syncPasskeysSection();
      else if (next === "notifications") (root.V9?.Notifications || V9.Notifications)?.refreshConfig?.();
      else if (next === "budget" || next === "quota") { ensureBillingOverridesSection(); hideStaleDigestMount(); prefillBudgetInputs(); syncDisplayAndBillingUI(); renderPulsePricingDrift(); }
    }
    return next;
  }

  function handleTabKeydown(ev, host) {
    const key = ev?.key; if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(key)) return;
    const tabs = getTabButtons(host); if (!tabs.length) return;
    ev.preventDefault?.();
    const docActive = typeof document !== "undefined" ? document.activeElement : null;
    let idx = tabs.indexOf(ev.target);
    if (idx < 0 && docActive) idx = tabs.indexOf(docActive);
    if (idx < 0) idx = Math.max(0, tabs.findIndex((b) => b.getAttribute?.("data-v9-settings-tab") === activeTab));
    idx = key === "ArrowRight" ? (idx + 1) % tabs.length : key === "ArrowLeft" ? (idx - 1 + tabs.length) % tabs.length : (key === "Home" ? 0 : tabs.length - 1);
    const nextName = tabs[idx]?.getAttribute?.("data-v9-settings-tab"); if (nextName) setActiveTab(nextName, { focus: true });
  }

  function syncDisplayAndBillingUI(opts) {
    const prefs = readDisplayPrefsSafe(), localeScope = getEl("v9SettingsDisplayLocaleMount") || getSettingsHost();
    if (localeScope) { setGroupActive(localeScope, "data-v9-clock-fmt", prefs.clockFormat); setGroupActive(localeScope, "data-v9-usd-style", prefs.usdStyle); }
    const dateSel = getEl("v9SettingsDateFmtSelect"); if (dateSel) dateSel.value = prefs.dateFormat;
    if (!opts || !opts.skipOverrideInputs) {
      const crInp = getEl("v9SettingsCreditsUsdInput"), plInp = getEl("v9SettingsPlanCostUsdInput");
      if (crInp) { crInp.value = prefs.creditsPurchasedUsd == null ? "" : String(prefs.creditsPurchasedUsd); crInp.removeAttribute?.("aria-invalid"); crInp.setCustomValidity?.(""); }
      if (plInp) { plInp.value = prefs.effectivePlanCostUsd == null ? "" : String(prefs.effectivePlanCostUsd); plInp.removeAttribute?.("aria-invalid"); plInp.setCustomValidity?.(""); }
    }
  }

  function syncUI(opts) {
    ensureDisplayLocaleSection(); ensureBillingOverridesSection(); hideStaleDigestMount();
    const host = getSettingsHost(), st = getState(), { appearance, paper } = resolveAppearanceState();
    const docPal = typeof document !== "undefined" ? document.documentElement?.getAttribute?.("data-palette") : "";
    const palette = PALETTES.find((p) => p === st.palette || p === readStore("nexus_v9_palette") || p === docPal) || "maritime";
    const rawDensity = st.density === "d2" || st.density === "d3" || st.density === "d4" ? st.density : readStore("nexus_v9_density"), density = rawDensity === "d3" || rawDensity === "d4" ? "d3" : "d2";
    const rawCorners = CORNERS.includes(st.corners) ? st.corners : readStore("nexus_v9_corners"), corners = CORNERS.includes(rawCorners) ? rawCorners : "sharp";
    if (host) { setGroupActive(host, "data-v9-appearance", appearance); setGroupActive(host, "data-v9-palette", palette); setGroupActive(host, "data-v9-density", density); setGroupActive(host, "data-v9-corners", corners); }
    const paperToggle = getEl("v9PaperSurfaceToggle"); if (paperToggle) paperToggle.checked = paper;
    if (st.demoMode) cachedPulsePricing = null;
    syncDisplayAndBillingUI(); prefillBudgetInputs(); renderPulsePricingDrift(); V9.CatalogBanner?.syncPulsePricing?.(resolvePulsePricing());
    syncUpdateStatusUI(); syncSecurityLockedHint();
    if (!opts || !opts.skipPasskeys) syncPasskeysSection();
  }

  function refreshVisualSurfaces(eventName, detail) {
    if (typeof V9.renderCharts === "function") { try { V9.renderCharts(); } catch (_e) {} }
    const st = getState(); if (typeof V9.LiveQuota?.render === "function" && st.bundle && (!st.cockpitView || st.cockpitView === "analytics")) { try { V9.LiveQuota.render(st.bundle); } catch (_e) {} }
    if (eventName) dispatchEvt(eventName, detail);
  }

  function triggerDisplayPrefsRerender() {
    const st = getState(), b = st.bundle; if (!b) return;
    if (typeof V9.renderAnalyticsBundle === "function") { V9.renderAnalyticsBundle(b); return; }
    V9.QuotaCards?.renderFourTileSummaryStrip?.(b, st.metric || "steps");
    if (typeof V9.Billing?.render === "function") V9.Billing.render(b); else V9.Billing?.renderBillingCard?.(b);
    V9.BillingClient?.render?.(b);
    V9.LiveQuota?.render?.(b);
    if (typeof V9.Charts?.render === "function") V9.Charts.render(b); else (V9.Charts?.renderAllCharts || V9.renderCharts)?.(b);
    V9.Heatmap?.renderHeatmap?.(b);
    if (typeof V9.WorkloadTables?.render === "function") V9.WorkloadTables.render(b);
    else { V9.WorkloadTables?.renderModelSection?.(b); V9.WorkloadTables?.renderSubagentSection?.(b); }
  }

  function writeDisplayPrefsSafe(patch) {
    if (typeof V9.setDisplayPrefs === "function") { const snap = V9.setDisplayPrefs(patch); if (!V9.AnalyticsState) dispatchEvt("v9-display-prefs-changed", snap); return snap; }
    const st = getState();
    ["clockFormat", "dateFormat", "usdStyle"].forEach((k) => { if (k in patch) { st[k] = patch[k] || "auto"; writeStore(PREF_KEYS[k], st[k]); } });
    ["creditsPurchasedUsd", "effectivePlanCostUsd"].forEach((k) => {
      if (!(k in patch)) return;
      const raw = patch[k], v = raw === null || raw === "" || raw === undefined ? null : Number(raw);
      st[k] = v !== null && Number.isFinite(v) && v >= 0 ? v : null;
      if (st[k] === null) delStore(PREF_KEYS[k]); else writeStore(PREF_KEYS[k], st[k]);
    });
    const snap = readDisplayPrefsSafe(); dispatchEvt("v9-display-prefs-changed", snap); return snap;
  }

  function commitDisplayPrefs(patch, syncInputs) {
    const next = writeDisplayPrefsSafe(patch); syncDisplayAndBillingUI({ skipOverrideInputs: !syncInputs }); triggerDisplayPrefsRerender(next); return next;
  }

  function withTrackedEvt(evtName, active, fn) {
    const track = Boolean(evtName && active && typeof root.addEventListener === "function"); let sawEvt = false; const onEvt = () => { sawEvt = true; };
    if (track) root.addEventListener(evtName, onEvt); try { fn(); } finally { if (track) root.removeEventListener?.(evtName, onEvt); } return sawEvt;
  }
  function commitTheme(mode, paper, preferThemeApi) {
    const st = getState(), isDarkPref = typeof root.matchMedia === "function" && root.matchMedia("(prefers-color-scheme: dark)").matches;
    const effective = mode === "auto" ? (isDarkPref ? "dark" : "light") : mode;
    const targetTheme = mode === "auto" && !preferThemeApi ? "auto" : (effective === "dark" ? (paper ? "dark-paper" : "dark") : (paper ? "paper" : "white"));
    st.appearance = mode; st.paperSurface = Boolean(paper); writeStore("nexus_v9_appearance", mode); writeStore("nexus_v9_paper", paper ? "1" : "0");
    const hasApp = typeof V9.applyAppearance === "function", hasThm = typeof V9.applyTheme === "function";
    const sawEvt = withTrackedEvt("v9-theme-changed", hasApp || hasThm, () => {
      if (preferThemeApi && mode !== "auto" && hasThm) V9.applyTheme(targetTheme);
      else if (hasApp) { V9.applyAppearance(mode, Boolean(paper)); if (paper && mode !== "auto" && st.theme !== targetTheme && hasThm) V9.applyTheme(targetTheme); }
      else if (hasThm) V9.applyTheme(targetTheme);
      else { st.theme = targetTheme; writeStore("nexus_v9_theme", targetTheme); if (typeof document !== "undefined") document.documentElement?.setAttribute?.("data-theme", targetTheme); }
    }); syncUI(); refreshVisualSurfaces(sawEvt ? "" : "v9-theme-changed", { appearance: mode, paper: Boolean(paper), theme: st.theme || targetTheme });
  }
  function commitAttrChoice(apiFn, stateKey, storeKey, domAttr, val, evtName) {
    const st = getState(), hasApi = typeof apiFn === "function", sawEvt = withTrackedEvt(evtName, hasApi, () => {
      if (hasApi) apiFn(val); else { st[stateKey] = val; writeStore(storeKey, val); if (typeof document !== "undefined") document.documentElement?.setAttribute?.(domAttr, val); }
    }); syncUI({ skipPasskeys: true }); refreshVisualSurfaces(sawEvt ? "" : evtName, { [stateKey]: val });
  }

  const clearBudgetSaved = () => { if (budgetSavedTimer) { clearTimeout(budgetSavedTimer); budgetSavedTimer = null; } getEl("v9SettingsBudgetSaved")?.classList?.add?.("hidden"); };
  const showBudgetSaved = () => { clearBudgetSaved(); const s = getEl("v9SettingsBudgetSaved"); if (s) { s.classList?.remove?.("hidden"); if (typeof setTimeout === "function") budgetSavedTimer = setTimeout(() => { budgetSavedTimer = null; getEl("v9SettingsBudgetSaved")?.classList?.add?.("hidden"); }, 2800); } };
  const setBudgetError = (msg) => { const el = getEl("v9SettingsBudgetErr"); if (!el) return; const t = String(msg || "").trim(); el.textContent = t; el.classList?.toggle?.("hidden", !t); };
  const setBudgetBusy = (busy) => { savingBudget = Boolean(busy); const btn = getEl("v9SettingsBudgetSaveBtn"); if (btn) { btn.disabled = savingBudget; btn.setAttribute?.("aria-busy", String(savingBudget)); btn.textContent = savingBudget ? "Saving..." : "Save Limits"; } };
  const parseLimitInput = (id, label) => {
    const inp = getEl(id), raw = inp ? String(inp.value ?? "").trim() : "", val = raw ? Number(raw) : NaN;
    if (!raw) return { error: `Enter a valid dollar limit for ${label}.` };
    return !Number.isFinite(val) || val < 0 ? { error: `${label} limit must be a non-negative number.` } : { value: Math.round(val * 100) / 100 };
  };
  const applyBudgetUpdate = (st, nextBudget, toastMsg) => {
    if (nextBudget && st.bundle) st.bundle.gemini_api_budget = nextBudget;
    if (st) st.pacerData = null;
    root.V9AuthBoot?.clearWarmStats?.(); V9.AuthBoot?.clearWarmStats?.(); prefillBudgetInputs();
    if (typeof V9.LiveQuota?.render === "function" && st.bundle) V9.LiveQuota.render(st.bundle);
    dispatchEvt("v9-budget-changed", { budget: nextBudget }); showBudgetSaved(); V9.showToast?.(toastMsg);
  };

  async function handleBudgetSubmit(ev) {
    ev?.preventDefault?.(); if (savingBudget) return; clearBudgetSaved();
    const limits_usd = {};
    for (const [id, label, key] of [["v9SettingsLimit5h", "5-hour", "5h"], ["v9SettingsLimit7d", "7-day", "7d"]]) {
      const parsed = parseLimitInput(id, label);
      if (parsed.error) { setBudgetError(parsed.error); getEl(id)?.focus?.(); return; }
      limits_usd[key] = parsed.value;
    }
    setBudgetError(""); const st = getState();
    if (st.demoMode) { applyBudgetUpdate(st, typeof V9.DemoQuota?.setLimits === "function" ? V9.DemoQuota.setLimits(limits_usd) : null, "Updated demo budget limits"); return; }
    setBudgetBusy(true);
    try {
      const res = await V9.apiFetch("/web/api/budget", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ limits_usd }) });
      if (res && (res.locked || res.error)) { setBudgetError(res.locked ? "Session locked -- unlock with your passphrase to update budget limits." : String(res.error)); return; }
      applyBudgetUpdate(st, res && res.windows ? res : null, "Saved Gemini API budget limits");
    } catch (err) { setBudgetError((err && err.message) || "Failed to save budget limits."); }
    finally { setBudgetBusy(false); }
  }

  function applyOptOutUpdate(info, toastMsg) {
    const st = getState(); st.releaseInfo = info; syncUpdateStatusUI();
    if (typeof V9.AboutModal?.syncUpdateDot === "function") V9.AboutModal.syncUpdateDot(info);
    else { const dot = getEl("v9UpdateDot"), show = Boolean(info && info.update_available === true && !info.opt_out); dot?.classList?.toggle?.("hidden", !show); dot?.setAttribute?.("aria-hidden", String(!show)); }
    const aboutHost = getDrawer() || getEl("v9AboutDialog");
    if (aboutHost && aboutHost.open && typeof V9.AboutModal?.render === "function") V9.AboutModal.render(info);
    if (toastMsg) V9.showToast?.(toastMsg); return info;
  }

  async function setReleaseOptOut(optOut) {
    const nextOptOut = Boolean(optOut), st = getState(), toggle = getEl("v9SettingsUpdateCheck"), statusEl = getEl("v9SettingsUpdateStatus");
    if (st.demoMode) {
      writeStore(DEMO_OPT_OUT_KEY, nextOptOut ? "1" : "0");
      return applyOptOutUpdate(Object.assign({}, st.releaseInfo || {}, { opt_out: nextOptOut }), nextOptOut ? "Update checks paused (Demo)" : "Update checks enabled (Demo)");
    }
    if (savingOptOut || typeof V9.apiFetch !== "function") return null;
    const prevOptOut = Boolean(st.releaseInfo && st.releaseInfo.opt_out); savingOptOut = true; if (toggle) toggle.disabled = true;
    try {
      const res = await V9.apiFetch("/web/api/release/metadata", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ opt_out: nextOptOut }) });
      if (res && (res.locked || res.error)) {
        if (toggle) toggle.checked = !prevOptOut;
        if (statusEl) statusEl.textContent = res.locked ? "Session locked -- unlock to update GitHub release check settings." : String(res.error);
        return res;
      }
      const nextInfo = Object.assign({}, st.releaseInfo || {}, res || {}, { opt_out: res && typeof res.opt_out === "boolean" ? res.opt_out : nextOptOut });
      return applyOptOutUpdate(nextInfo, nextInfo.opt_out ? "GitHub update checks paused" : "GitHub update checks enabled");
    } catch (err) {
      if (toggle) toggle.checked = !prevOptOut;
      if (statusEl) statusEl.textContent = (err && err.message) || "Could not update release check preference."; return null;
    } finally { savingOptOut = false; if (toggle) toggle.disabled = false; }
  }

  let wantRestoreFocus = true;
  const resetPasskeyPendingConfirm = () => (root.V9?.Passkeys || V9.Passkeys)?.resetPendingConfirm?.();
  const isHiddenEl = (el) => !el || el.hidden || el.classList?.contains?.("hidden") || (typeof el.closest === "function" && Boolean(el.closest("[hidden], .hidden")));

  function closeDialog(restoreFocus) {
    setBudgetError(""); clearBudgetSaved(); setBudgetBusy(false); resetPasskeyPendingConfirm();
    if (typeof V9.ProfileDrawer?.close === "function" && (getDrawer() || !getEl("v9SettingsDialog"))) { V9.ProfileDrawer.close(restoreFocus); return; }
    const dlg = getDialog(); if (!dlg) return;
    wantRestoreFocus = restoreFocus !== false;
    if (dlg.open && typeof dlg.close === "function") dlg.close();
    else { dlg.open = false; dlg.removeAttribute?.("open"); if (wantRestoreFocus) triggerRef?.focus?.(); }
  }

  function openDialog(activeTabArg, maybeTrigger) {
    const drawer = getDrawer(), legacyDlg = getEl("v9SettingsDialog"), host = getSettingsHost();
    if (!drawer && !legacyDlg && typeof V9.ProfileDrawer?.openSection !== "function") return;
    bindEvents(); wantRestoreFocus = true;
    const reqTab = typeof activeTabArg === "string" ? activeTabArg : (activeTabArg?.tab || "appearance");
    const trig = typeof activeTabArg === "string" ? maybeTrigger : (activeTabArg && typeof activeTabArg.focus === "function" ? activeTabArg : activeTabArg?.triggerEl);
    triggerRef = trig || getEl("v9ProfileBtn") || getEl("v9SettingsBtn") || null;
    setBudgetError(""); clearBudgetSaved(); setBudgetBusy(false); syncUI({ skipPasskeys: true });
    const tab = setActiveTab(reqTab, { skipHooks: true }); syncPasskeysSection();
    if (isLiveUnlocked() || tab === "notifications") (root.V9?.Notifications || V9.Notifications)?.refreshConfig?.();
    if ((drawer || !legacyDlg) && typeof V9.ProfileDrawer?.openSection === "function") {
      if (!openingDrawer) { openingDrawer = true; try { V9.ProfileDrawer.openSection("settings", { tab, triggerEl: triggerRef }); } finally { openingDrawer = false; } }
      return;
    }
    const dlg = drawer || legacyDlg; if (!dlg) return;
    if (drawer) qsa(drawer, "[data-drawer-panel]").forEach((p) => { p.hidden = p.getAttribute?.("data-drawer-panel") !== "settings"; });
    if (!dlg.open) { if (typeof dlg.showModal === "function") dlg.showModal(); else { dlg.open = true; dlg.setAttribute?.("open", ""); } }
    const focusables = qsa(host || dlg, 'button:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])');
    (focusables.find((el) => !isHiddenEl(el)) || focusables[0])?.focus?.();
  }
  const bindOnce = (el, evt, handler) => { if (!el || typeof el !== "object") return; let set = boundEvts.get(el); if (!set) { set = new Set(); boundEvts.set(el, set); } if (!set.has(evt)) { set.add(evt); el.addEventListener?.(evt, handler); } };
  const bindGroupAttr = (scope, attr, fn) => qsa(scope, `[${attr}]`).forEach((btn) => bindOnce(btn, "click", () => fn(btn.getAttribute(attr))));

  function bindUsdOverrideInput(id, key, emptyVal) {
    const inp = getEl(id); if (!inp) return;
    const apply = (ev, validateErr) => {
      const raw = String(ev?.target?.value ?? inp.value ?? "").trim();
      if (raw === "") { inp.removeAttribute?.("aria-invalid"); inp.setCustomValidity?.(""); commitDisplayPrefs({ [key]: emptyVal }, validateErr); return; }
      const num = Number(raw);
      if (!Number.isFinite(num) || num < 0) { if (validateErr) { inp.setAttribute?.("aria-invalid", "true"); inp.setCustomValidity?.("Enter a non-negative USD amount."); } return; }
      inp.removeAttribute?.("aria-invalid"); inp.setCustomValidity?.(""); commitDisplayPrefs({ [key]: num }, false);
    };
    bindOnce(inp, "input", (ev) => apply(ev, false)); bindOnce(inp, "change", (ev) => apply(ev, true)); bindOnce(inp, "blur", (ev) => apply(ev, true));
  }

  function bindLegacyDialogChrome(dlg) {
    if (!dlg || boundDlgs.has(dlg)) return; boundDlgs.add(dlg);
    dlg.addEventListener?.("cancel", (ev) => { ev.preventDefault?.(); closeDialog(true); });
    dlg.addEventListener?.("close", () => { if (wantRestoreFocus) triggerRef?.focus?.(); wantRestoreFocus = true; setBudgetError(""); clearBudgetSaved(); resetPasskeyPendingConfirm(); });
    dlg.addEventListener?.("click", (ev) => { if (ev.target !== dlg || typeof dlg.getBoundingClientRect !== "function") return; const r = dlg.getBoundingClientRect(); if (ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom) closeDialog(true); });
    dlg.addEventListener?.("keydown", (ev) => {
      if (ev.key === "Escape") { ev.preventDefault?.(); ev.stopPropagation?.(); closeDialog(true); return; }
      if (ev.key !== "Tab") return;
      const items = qsa(dlg, 'input:not([disabled]), select:not([disabled]), button:not([disabled]), [tabindex]:not([tabindex="-1"])').filter((el) => !isHiddenEl(el));
      if (!items.length) return;
      const first = items[0], last = items[items.length - 1], active = typeof document !== "undefined" ? document.activeElement : null;
      if (ev.shiftKey && (active === first || !dlg.contains?.(active))) { ev.preventDefault?.(); last.focus?.(); }
      else if (!ev.shiftKey && active === last) { ev.preventDefault?.(); first.focus?.(); }
    });
  }

  function bindEvents() {
    const openBtn = getEl("v9SettingsBtn"); if (openBtn) bindOnce(openBtn, "click", () => openDialog("appearance", openBtn));
    bindOnce(getEl("v9SettingsUpdateCheck"), "change", (ev) => setReleaseOptOut(!Boolean(ev?.target?.checked)));
    const drawer = getDrawer(), legacyDlg = getEl("v9SettingsDialog"), host = getSettingsHost(); if (!host) return;
    ensureDisplayLocaleSection(); ensureBillingOverridesSection(); hideStaleDigestMount();
    if (drawer) {
      qsa(host, "[data-v9-close-settings]").forEach((b) => bindOnce(b, "click", () => closeDialog(true)));
      if (!boundDlgs.has(drawer)) { boundDlgs.add(drawer); drawer.addEventListener?.("close", () => { setBudgetError(""); clearBudgetSaved(); setBudgetBusy(false); resetPasskeyPendingConfirm(); }); }
    } else if (legacyDlg) {
      [getEl("v9SettingsCloseBtn"), ...qsa(legacyDlg, "[data-v9-close-settings], [data-close-dialog]")].forEach((b) => bindOnce(b, "click", () => closeDialog(true)));
      bindLegacyDialogChrome(legacyDlg);
    }
    const legacyTablist = getEl("v9SettingsTablist"), tablist = legacyTablist || (typeof V9.ProfileDrawer?.switchSection !== "function" ? qsa(host, '[role="tablist"]')[0] : null);
    if (legacyTablist || typeof V9.ProfileDrawer?.switchSection !== "function") { getTabButtons(host).forEach((btn) => bindOnce(btn, "click", () => setActiveTab(btn.getAttribute?.("data-v9-settings-tab")))); bindOnce(tablist, "keydown", (ev) => handleTabKeydown(ev, host)); }
    bindGroupAttr(host, "data-v9-appearance", (m) => { if (["light", "dark", "auto"].includes(m)) commitTheme(m, Boolean(getEl("v9PaperSurfaceToggle")?.checked), false); });
    bindOnce(getEl("v9PaperSurfaceToggle"), "change", (ev) => commitTheme(resolveAppearanceState().appearance, Boolean(ev?.target?.checked), true));
    bindGroupAttr(host, "data-v9-palette", (p) => { if (PALETTES.includes(p)) commitAttrChoice(V9.applyPalette, "palette", "nexus_v9_palette", "data-palette", p, "v9-palette-changed"); });
    bindGroupAttr(host, "data-v9-density", (d) => commitAttrChoice(V9.applyDensity, "density", "nexus_v9_density", "data-density", d === "d3" || d === "d4" ? "d3" : "d2", "v9-density-changed"));
    bindGroupAttr(host, "data-v9-corners", (c) => commitAttrChoice(V9.applyCorners, "corners", "nexus_v9_corners", "data-corners", CORNERS.includes(c) ? c : "sharp", "v9-corners-changed"));
    const localeMount = getEl("v9SettingsDisplayLocaleMount") || host;
    bindGroupAttr(localeMount, "data-v9-clock-fmt", (v) => commitDisplayPrefs({ clockFormat: v }, false)); bindGroupAttr(localeMount, "data-v9-usd-style", (v) => commitDisplayPrefs({ usdStyle: v }, false));
    bindOnce(getEl("v9SettingsDateFmtSelect"), "change", (ev) => commitDisplayPrefs({ dateFormat: ev?.target?.value || "auto" }, false));
    bindUsdOverrideInput("v9SettingsCreditsUsdInput", "creditsPurchasedUsd", null); bindUsdOverrideInput("v9SettingsPlanCostUsdInput", "effectivePlanCostUsd", null);
    bindOnce(getEl("v9SettingsBillingResetBtn"), "click", () => { commitDisplayPrefs({ creditsPurchasedUsd: null, effectivePlanCostUsd: null }, true); V9.showToast?.("Reset USD billing overrides"); });
    ["v9SettingsLimit5h", "v9SettingsLimit7d"].forEach((id) => bindOnce(getEl(id), "input", () => { setBudgetError(""); clearBudgetSaved(); }));
    bindOnce(getEl("v9SettingsBudgetForm"), "submit", handleBudgetSubmit);
    bindOnce(host, "click", (ev) => { const t = ev?.target; if (!t || typeof t.closest !== "function" || t.closest("label, button, a, input, select, .v9-app-seg")) return; t.closest(".v9-setting-row")?.querySelector?.("input.v9-switch:not(:disabled)")?.click?.(); });
    syncUI({ skipPasskeys: true });
  }
  function activateSettingsTab(tab, trigger) {
    const drawer = getDrawer(), legacyDlg = getEl("v9SettingsDialog");
    if (drawer && drawer.open) {
      if (typeof V9.ProfileDrawer?.openSection !== "function") return setActiveTab(tab, { focus: true });
      if (!openingDrawer) { openingDrawer = true; try { V9.ProfileDrawer.openSection("settings", { tab, triggerEl: trigger }); } finally { openingDrawer = false; } }
      return setActiveTab(tab, { skipHooks: true });
    }
    if (legacyDlg && legacyDlg.open) return setActiveTab(tab, { focus: true });
    openDialog(tab, trigger); return tab;
  }
  V9.activateSettingsTab = activateSettingsTab;
  V9.Settings = { openDialog, open: openDialog, closeDialog, close: closeDialog, bindEvents, syncUI, setReleaseOptOut, setActiveTab, activateSettingsTab, renderPulsePricingDrift };
})();
