/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Settings Modal, Appearance, Palette, Density, Budget & Update Opt-Out */
(() => {
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  root.V9 = root.V9 || V9;
  const PALETTES = ["maritime", "fjord", "jade", "telemetry"];
  const SETTINGS_TABS = ["appearance", "security", "notifications", "budget"];
  const PANEL_IDS = { appearance: "v9SettingsPanelAppearance", security: "v9SettingsPanelSecurity", notifications: "v9SettingsPanelNotifications", budget: "v9SettingsPanelBudget" };
  const DEMO_OPT_OUT_KEY = "nexus_v9_demo_opt_out";
  const CLOCK_OPTS = [["auto", "Auto"], ["24h", "24-Hour"], ["12h", "12-Hour"]];
  const DATE_OPTS = [["auto", "Auto"], ["iso", "YYYY-MM-DD"], ["mdy", "MMM D, YYYY"], ["dmy", "D MMM YYYY"]];
  const USD_STYLE_OPTS = [["auto", "Auto"], ["cents", "Exact Cents"], ["compact", "Compact"]];
  const DIGEST_CADENCES = [[0, "Off"], [2, "2h"], [4, "4h"], [6, "6h"], [8, "8h"], [12, "12h"], [16, "16h"], [24, "24h Nightly"]];
  const PREF_KEYS = { clockFormat: "nexus_v9_clock_fmt", dateFormat: "nexus_v9_date_fmt", usdStyle: "nexus_v9_usd_style", creditsPurchasedUsd: "nexus_v9_credits_usd", effectivePlanCostUsd: "nexus_v9_plan_cost_usd" };
  const boundEvts = new WeakMap(), boundDlgs = new WeakSet();
  let triggerRef = null, activeTab = "appearance", budgetSavedTimer = null, savingBudget = false, savingOptOut = false, savingDigest = false, digestFetchSeq = 0;

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const qsa = (node, sel) => (node && typeof node.querySelectorAll === "function" ? Array.from(node.querySelectorAll(sel)) : []);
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
      return { clockFormat: p.clockFormat || "auto", dateFormat: p.dateFormat || "auto", usdStyle: p.usdStyle || "auto", creditsPurchasedUsd: p.creditsPurchasedUsd ?? ov.creditsPurchasedUsd ?? 0, effectivePlanCostUsd: p.effectivePlanCostUsd !== undefined ? p.effectivePlanCostUsd : (ov.effectivePlanCostUsd ?? null) };
    }
    const st = getState(), rawCr = st.creditsPurchasedUsd ?? readStore(PREF_KEYS.creditsPurchasedUsd), rawPl = st.effectivePlanCostUsd ?? readStore(PREF_KEYS.effectivePlanCostUsd);
    const numOr = (v, fb) => (v !== null && v !== undefined && v !== "" && Number.isFinite(Number(v)) && Number(v) >= 0 ? Number(v) : fb);
    return { clockFormat: st.clockFormat || readStore(PREF_KEYS.clockFormat) || "auto", dateFormat: st.dateFormat || readStore(PREF_KEYS.dateFormat) || "auto", usdStyle: st.usdStyle || readStore(PREF_KEYS.usdStyle) || "auto", creditsPurchasedUsd: numOr(rawCr, 0), effectivePlanCostUsd: numOr(rawPl, null) };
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

  function buildSegGroup(title, attr, opts, ariaLabel) {
    const wrap = makeEl("div", { class: "v9-locale-group" }), seg = makeEl("div", { class: "v9-app-seg", role: "group", "aria-label": ariaLabel });
    opts.forEach(([val, lbl]) => seg.appendChild(makeEl("button", { type: "button", class: "v9-app-btn", [attr]: val, "aria-pressed": "false" }, lbl)));
    wrap.append(makeEl("span", { class: "v9-locale-sublabel" }, title), seg); return wrap;
  }

  function ensureDisplayLocaleSection() {
    const mount = ensureMount("v9SettingsDisplayLocaleMount", "v9SettingsPanelAppearance", "Display and locale");
    if (!mount || getEl("v9SettingsDateFmtSelect")) return mount;
    mount.textContent = "";
    const dateRow = makeEl("label", { class: "v9-lease-defaults-row v9-select-row", for: "v9SettingsDateFmtSelect" }), dateMeta = makeEl("span", { class: "v9-toggle-meta" });
    dateMeta.append(makeEl("span", { class: "v9-toggle-title" }, "Date Format"), makeEl("span", { class: "v9-toggle-sub" }, "Charts, tables, and workspace timestamps"));
    const sel = makeEl("select", { id: "v9SettingsDateFmtSelect", class: "v9-select", name: "dateFormat" });
    DATE_OPTS.forEach(([val, lbl]) => { const o = makeEl("option", { value: val }, lbl); o.value = val; sel.appendChild(o); });
    dateRow.append(dateMeta, sel);
    mount.append(makeEl("h3", { class: "v9-settings-label" }, "Display & Locale"), buildSegGroup("Clock Format", "data-v9-clock-fmt", CLOCK_OPTS, "Clock format"), dateRow, buildSegGroup("USD Number Style", "data-v9-usd-style", USD_STYLE_OPTS, "USD number style"), makeEl("p", { class: "v9-settings-hint" }, "Display-only formatting in USD ($); zero currency conversion."));
    return mount;
  }

  function ensureBillingOverridesSection() {
    const mount = ensureMount("v9SettingsBillingOverridesMount", "v9SettingsPanelBudget", "Monthly plan and credits override in USD", "v9SettingsBudgetForm");
    if (!mount || getEl("v9SettingsCreditsUsdInput")) return mount;
    mount.textContent = "";
    const mkField = (id, name, lblText, ph) => {
      const lbl = makeEl("label", { class: "v9-settings-budget-field", for: id }), wrap = makeEl("span", { class: "v9-usd-wrap" });
      const attrs = { id, class: "v9-input", name, type: "number", min: "0", step: "0.01", inputmode: "decimal", "aria-describedby": "v9SettingsBillingHint" };
      if (ph) attrs.placeholder = ph;
      wrap.append(makeEl("span", { class: "v9-usd-prefix", "aria-hidden": "true" }, "$"), makeEl("input", attrs));
      lbl.append(makeEl("span", null, lblText), wrap); return lbl;
    };
    const grid = makeEl("div", { class: "v9-settings-budget-grid" }), actions = makeEl("div", { class: "v9-budget-actions v9-override-actions" });
    grid.append(mkField("v9SettingsCreditsUsdInput", "creditsPurchasedUsd", "Credits Purchased This Month (USD)"), mkField("v9SettingsPlanCostUsdInput", "effectivePlanCostUsd", "Effective Monthly Plan Cost (USD)", "Auto (tier fee)"));
    actions.appendChild(makeEl("button", { type: "button", id: "v9SettingsBillingResetBtn", class: "v9-nav-btn" }, "Reset Overrides"));
    mount.append(makeEl("h3", { class: "v9-settings-label" }, "Monthly Plan & Credits Override (USD)"), grid, makeEl("p", { id: "v9SettingsBillingHint", class: "v9-settings-hint" }, "USD ($) only. Adds purchased credits and optionally overrides the monthly tier fee."), actions);
    return mount;
  }

  const readDigestSummary = (st = getState()) => (st.bundle && st.bundle.api_digest && typeof st.bundle.api_digest === "object" ? st.bundle.api_digest : (st.apiDigest || null));
  const normalizeDigestCadence = (v) => (DIGEST_CADENCES.some(([h]) => h === Number(v)) ? Number(v) : 12);

  function ensureDigestSection() {
    const mount = getEl("v9SettingsDigestMount");
    if (!mount || getEl("v9SettingsDigestCadenceSelect")) return mount;
    mount.textContent = ""; mount.setAttribute?.("aria-label", "Background API Insights");
    const row = makeEl("label", { class: "v9-lease-defaults-row v9-select-row", for: "v9SettingsDigestCadenceSelect" }), meta = makeEl("span", { class: "v9-toggle-meta" });
    meta.append(makeEl("span", { class: "v9-toggle-title" }, "API Insights Cadence"), makeEl("span", { class: "v9-toggle-sub" }, "Automatic background evaluation on new activity ($0.00 when idle)"));
    const sel = makeEl("select", { id: "v9SettingsDigestCadenceSelect", class: "v9-select", name: "digestCadence" });
    DIGEST_CADENCES.forEach(([val, lbl]) => { const o = makeEl("option", { value: String(val) }, lbl); o.value = String(val); sel.appendChild(o); });
    sel.value = "12"; row.append(meta, sel);
    mount.append(makeEl("h3", { class: "v9-settings-label" }, "Background API Insights"), row, makeEl("p", { id: "v9SettingsDigestHint", class: "v9-settings-hint" }, "Evaluates new activity automatically in the background and skips at $0.00 when idle."));
    return mount;
  }

  const DIGEST_STATUS_MSGS = {
    ok: (w, m) => `Last ${m} API Insights check ran${w}. Skips at $0.00 when idle.`,
    skipped_idle: (w, m) => `Last checked${w}: no new activity ($0.00 spent; ${m}).`,
    skipped_no_key: (w, m) => `Last checked${w}: Gemini API key not set ($0.00 spent; ${m}).`,
    skipped_budget: (w, m) => `Last checked${w}: budget cap reached ($0.00 spent; ${m}).`,
    error: (w, m) => `Last checked${w}: API Insights check failed ($0.00 spent; ${m}).`,
  };

  function formatDigestHint(digest) {
    const d = digest && typeof digest === "object" ? digest : null, model = (d && d.model_label) || "Hydrogen 4";
    const ts = d && (d.last_checked_at || d.last_evaluated_at || d.evaluated_at);
    const clk = ts && typeof V9.fmtClock === "function" ? String(V9.fmtClock(ts) || "") : "";
    const when = clk ? ` at ${clk}` : "", cad = normalizeDigestCadence(d ? d.cadence_hours : 12), fn = DIGEST_STATUS_MSGS[String(d?.last_status || "never")];
    if (cad === 0) return "Paused (Off). Automatic API Insights evaluation is off ($0.00 spent).";
    return fn ? fn(when, model) : `Evaluates new activity automatically in the background and skips at $0.00 when idle (${model}${clk ? `; last checked ${clk}` : ""}).`;
  }

  function applyDigestSummary(summary) {
    const st = getState(), d = summary && typeof summary === "object" ? summary : { cadence_hours: 12 }, cad = normalizeDigestCadence(d.cadence_hours);
    const merged = Object.assign({}, d, { cadence_hours: cad });
    if (st.bundle && typeof st.bundle === "object") st.bundle.api_digest = Object.assign({}, st.bundle.api_digest || {}, merged);
    st.apiDigest = merged;
    const sel = getEl("v9SettingsDigestCadenceSelect"), hint = getEl("v9SettingsDigestHint");
    if (sel) sel.value = String(cad);
    if (hint) hint.textContent = formatDigestHint(merged);
    return merged;
  }

  function syncDigestUI(opts) {
    ensureDigestSection(); if (!getEl("v9SettingsDigestCadenceSelect")) return;
    applyDigestSummary(readDigestSummary() || { cadence_hours: 12 });
    if (opts?.fetchLive && isLiveUnlocked() && typeof V9.apiFetch === "function") {
      const seq = ++digestFetchSeq;
      Promise.resolve(V9.apiFetch("/web/api/digest")).then((res) => { if (seq === digestFetchSeq && res && !res.locked) applyDigestSummary(res); }).catch(() => {});
    }
  }

  const isLiveUnlocked = () => { const st = getState(); return Boolean(V9.isLiveAuthenticated?.() ?? (!st.demoMode && (st.sessionUnlocked || st.passphrase))); };
  const syncSecurityLockedHint = () => { const hint = getEl("v9SecurityLockedHint"), mount = getEl("v9SettingsPasskeysMount"); if (hint) hint.classList?.toggle?.("hidden", isLiveUnlocked() && (!mount || !mount.classList?.contains?.("hidden"))); };
  const syncPasskeysSection = () => { const pk = root.V9?.Passkeys || V9.Passkeys; if (typeof pk?.refresh === "function") pk.refresh(); else pk?.syncSettingsSection?.(); syncSecurityLockedHint(); };
  const getTabButtons = (dlg) => qsa(getEl("v9SettingsTablist") || dlg, '[role="tab"][data-v9-settings-tab]');

  function setActiveTab(name, opts) {
    const next = SETTINGS_TABS.includes(name) ? name : "appearance", dlg = getEl("v9SettingsDialog");
    activeTab = next; let activeBtn = null;
    getTabButtons(dlg).forEach((btn) => {
      const isSel = btn.getAttribute?.("data-v9-settings-tab") === next;
      btn.setAttribute?.("aria-selected", String(isSel)); btn.setAttribute?.("tabindex", isSel ? "0" : "-1"); btn.classList?.toggle?.("active", isSel);
      if (isSel) { activeBtn = btn; btn.scrollIntoView?.({ block: "nearest", inline: "nearest" }); }
    });
    SETTINGS_TABS.forEach((k) => { const p = getEl(PANEL_IDS[k]); if (p) p.hidden = k !== next; });
    if (opts && opts.focus) activeBtn?.focus?.();
    if (!opts || !opts.skipHooks) {
      if (next === "security") syncPasskeysSection();
      else if (next === "notifications") (root.V9?.Notifications || V9.Notifications)?.refreshConfig?.();
      else if (next === "budget") { ensureBillingOverridesSection(); prefillBudgetInputs(); syncDisplayAndBillingUI(); syncDigestUI({ fetchLive: true }); }
    }
    return next;
  }

  function handleTabKeydown(ev, dlg) {
    const key = ev?.key; if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(key)) return;
    const tabs = getTabButtons(dlg); if (!tabs.length) return;
    ev.preventDefault?.();
    const docActive = typeof document !== "undefined" ? document.activeElement : null;
    let idx = tabs.indexOf(ev.target);
    if (idx < 0 && docActive) idx = tabs.indexOf(docActive);
    if (idx < 0) idx = Math.max(0, tabs.findIndex((b) => b.getAttribute?.("data-v9-settings-tab") === activeTab));
    idx = key === "ArrowRight" ? (idx + 1) % tabs.length : key === "ArrowLeft" ? (idx - 1 + tabs.length) % tabs.length : (key === "Home" ? 0 : tabs.length - 1);
    const nextName = tabs[idx]?.getAttribute?.("data-v9-settings-tab"); if (nextName) setActiveTab(nextName, { focus: true });
  }

  function syncDisplayAndBillingUI(opts) {
    const prefs = readDisplayPrefsSafe(), localeScope = getEl("v9SettingsDisplayLocaleMount") || getEl("v9SettingsDialog");
    if (localeScope) { setGroupActive(localeScope, "data-v9-clock-fmt", prefs.clockFormat); setGroupActive(localeScope, "data-v9-usd-style", prefs.usdStyle); }
    const dateSel = getEl("v9SettingsDateFmtSelect"); if (dateSel) dateSel.value = prefs.dateFormat;
    if (!opts || !opts.skipOverrideInputs) {
      const crInp = getEl("v9SettingsCreditsUsdInput"), plInp = getEl("v9SettingsPlanCostUsdInput");
      if (crInp) { crInp.value = String(prefs.creditsPurchasedUsd ?? 0); crInp.removeAttribute?.("aria-invalid"); crInp.setCustomValidity?.(""); }
      if (plInp) { plInp.value = prefs.effectivePlanCostUsd == null ? "" : String(prefs.effectivePlanCostUsd); plInp.removeAttribute?.("aria-invalid"); plInp.setCustomValidity?.(""); }
    }
  }

  function syncUI(opts) {
    ensureDisplayLocaleSection(); ensureBillingOverridesSection();
    const dlg = getEl("v9SettingsDialog"), st = getState(), { appearance, paper } = resolveAppearanceState();
    const docPal = typeof document !== "undefined" ? document.documentElement?.getAttribute?.("data-palette") : "";
    const palette = PALETTES.find((p) => p === st.palette || p === readStore("nexus_v9_palette") || p === docPal) || "maritime";
    const density = st.density === "d3" || readStore("nexus_v9_density") === "d3" ? "d3" : "d2";
    if (dlg) { setGroupActive(dlg, "data-v9-appearance", appearance); setGroupActive(dlg, "data-v9-palette", palette); setGroupActive(dlg, "data-v9-density", density); }
    const paperToggle = getEl("v9PaperSurfaceToggle"); if (paperToggle) paperToggle.checked = paper;
    syncDisplayAndBillingUI(); prefillBudgetInputs(); syncDigestUI({ fetchLive: opts?.fetchDigest ?? !opts?.skipDigestFetch });
    syncUpdateStatusUI(); syncSecurityLockedHint();
    if (!opts || !opts.skipPasskeys) syncPasskeysSection();
  }

  function refreshVisualSurfaces(eventName, detail) {
    if (typeof V9.renderCharts === "function") V9.renderCharts();
    if (typeof V9.LiveQuota?.render === "function" && getState().bundle) V9.LiveQuota.render(getState().bundle);
    if (eventName) dispatchEvt(eventName, detail);
  }

  function triggerDisplayPrefsRerender() {
    const st = getState(), b = st.bundle; if (!b) return;
    if (typeof V9.renderAnalyticsBundle === "function") { V9.renderAnalyticsBundle(b); return; }
    V9.QuotaCards?.renderFourTileSummaryStrip?.(b, st.metric || "steps");
    if (typeof V9.Billing?.render === "function") V9.Billing.render(b); else V9.Billing?.renderBillingCard?.(b);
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
    if ("creditsPurchasedUsd" in patch) { const v = Number(patch.creditsPurchasedUsd); st.creditsPurchasedUsd = Number.isFinite(v) && v >= 0 ? v : 0; writeStore(PREF_KEYS.creditsPurchasedUsd, st.creditsPurchasedUsd); }
    if ("effectivePlanCostUsd" in patch) {
      const raw = patch.effectivePlanCostUsd, v = raw === null || raw === "" || raw === undefined ? null : Number(raw);
      st.effectivePlanCostUsd = v !== null && Number.isFinite(v) && v >= 0 ? v : null;
      if (st.effectivePlanCostUsd === null) delStore(PREF_KEYS.effectivePlanCostUsd); else writeStore(PREF_KEYS.effectivePlanCostUsd, st.effectivePlanCostUsd);
    }
    const snap = readDisplayPrefsSafe(); dispatchEvt("v9-display-prefs-changed", snap); return snap;
  }

  function commitDisplayPrefs(patch, syncInputs) {
    const next = writeDisplayPrefsSafe(patch); syncDisplayAndBillingUI({ skipOverrideInputs: !syncInputs }); triggerDisplayPrefsRerender(next); return next;
  }

  function commitTheme(mode, paper, preferThemeApi) {
    const st = getState(), isDarkPref = typeof root.matchMedia === "function" && root.matchMedia("(prefers-color-scheme: dark)").matches;
    const effective = mode === "auto" ? (isDarkPref ? "dark" : "light") : mode;
    const targetTheme = mode === "auto" && !preferThemeApi ? "auto" : (effective === "dark" ? (paper ? "dark-paper" : "dark") : (paper ? "paper" : "white"));
    st.appearance = mode; st.paperSurface = Boolean(paper);
    writeStore("nexus_v9_appearance", mode); writeStore("nexus_v9_paper", paper ? "1" : "0");
    if (preferThemeApi && mode !== "auto" && typeof V9.applyTheme === "function") V9.applyTheme(targetTheme);
    else if (typeof V9.applyAppearance === "function") {
      V9.applyAppearance(mode, Boolean(paper));
      if (paper && mode !== "auto" && st.theme !== targetTheme && typeof V9.applyTheme === "function") V9.applyTheme(targetTheme);
    } else if (typeof V9.applyTheme === "function") V9.applyTheme(targetTheme);
    else { st.theme = targetTheme; writeStore("nexus_v9_theme", targetTheme); if (typeof document !== "undefined") document.documentElement?.setAttribute?.("data-theme", targetTheme); }
    syncUI({ skipDigestFetch: true }); refreshVisualSurfaces("v9-theme-changed", { appearance: mode, paper: Boolean(paper), theme: st.theme || targetTheme });
  }

  function commitAttrChoice(apiFn, stateKey, storeKey, domAttr, val, evtName) {
    const st = getState();
    if (typeof apiFn === "function") apiFn(val);
    else { st[stateKey] = val; writeStore(storeKey, val); if (typeof document !== "undefined") document.documentElement?.setAttribute?.(domAttr, val); }
    syncUI({ skipDigestFetch: true }); refreshVisualSurfaces(evtName, { [stateKey]: val });
  }

  const clearBudgetSaved = () => { if (budgetSavedTimer) { clearTimeout(budgetSavedTimer); budgetSavedTimer = null; } getEl("v9SettingsBudgetSaved")?.classList?.add?.("hidden"); };
  function showBudgetSaved() {
    clearBudgetSaved(); const savedEl = getEl("v9SettingsBudgetSaved"); if (!savedEl) return;
    savedEl.classList?.remove?.("hidden");
    if (typeof setTimeout === "function") budgetSavedTimer = setTimeout(() => { budgetSavedTimer = null; getEl("v9SettingsBudgetSaved")?.classList?.add?.("hidden"); }, 2800);
  }
  const setBudgetError = (msg) => { const el = getEl("v9SettingsBudgetErr"); if (!el) return; const t = String(msg || "").trim(); el.textContent = t; el.classList?.toggle?.("hidden", !t); };
  const setBudgetBusy = (busy) => {
    savingBudget = Boolean(busy); const btn = getEl("v9SettingsBudgetSaveBtn"); if (!btn) return;
    btn.disabled = savingBudget; btn.setAttribute?.("aria-busy", String(savingBudget)); btn.textContent = savingBudget ? "Saving..." : "Save Limits";
  };
  const parseLimitInput = (id, label) => {
    const inp = getEl(id), raw = inp ? String(inp.value ?? "").trim() : "";
    if (!raw) return { error: `Enter a valid dollar limit for ${label}.` };
    const val = Number(raw);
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
      if (res && (res.locked || res.error)) { setBudgetError(res.locked ? "Session locked — unlock with your passphrase to update budget limits." : String(res.error)); return; }
      applyBudgetUpdate(st, res && res.windows ? res : null, "Saved Gemini API budget limits");
    } catch (err) { setBudgetError((err && err.message) || "Failed to save budget limits."); }
    finally { setBudgetBusy(false); }
  }

  function applyOptOutUpdate(info, toastMsg) {
    const st = getState(); st.releaseInfo = info; syncUpdateStatusUI();
    if (typeof V9.AboutModal?.syncUpdateDot === "function") V9.AboutModal.syncUpdateDot(info);
    else { const dot = getEl("v9UpdateDot"), show = Boolean(info && info.update_available === true && !info.opt_out); dot?.classList?.toggle?.("hidden", !show); dot?.setAttribute?.("aria-hidden", String(!show)); }
    const aboutDlg = getEl("v9AboutDialog");
    if (aboutDlg && aboutDlg.open && typeof V9.AboutModal?.render === "function") V9.AboutModal.render(info);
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
        if (statusEl) statusEl.textContent = res.locked ? "Session locked — unlock to update GitHub release check settings." : String(res.error);
        return res;
      }
      const nextInfo = Object.assign({}, st.releaseInfo || {}, res || {}, { opt_out: res && typeof res.opt_out === "boolean" ? res.opt_out : nextOptOut });
      return applyOptOutUpdate(nextInfo, nextInfo.opt_out ? "GitHub update checks paused" : "GitHub update checks enabled");
    } catch (err) {
      if (toggle) toggle.checked = !prevOptOut;
      if (statusEl) statusEl.textContent = (err && err.message) || "Could not update release check preference."; return null;
    } finally { savingOptOut = false; if (toggle) toggle.disabled = false; }
  }

  async function handleDigestChange(ev) {
    const sel = getEl("v9SettingsDigestCadenceSelect"), hint = getEl("v9SettingsDigestHint"), st = getState();
    const prev = readDigestSummary(st), prevHours = normalizeDigestCadence(prev ? prev.cadence_hours : 12);
    const nextHours = normalizeDigestCadence(ev?.target?.value ?? sel?.value), lockMsg = "Session locked — unlock to update API Insights cadence.";
    if (st.demoMode) {
      if (!st.bundle || typeof st.bundle !== "object") st.bundle = {};
      const next = applyDigestSummary(Object.assign({ model_label: "Hydrogen 4", last_status: "never" }, prev || {}, { cadence_hours: nextHours }));
      dispatchEvt("v9-digest-changed", { digest: next }); V9.showToast?.("Updated API Insights cadence"); return next;
    }
    if (savingDigest || typeof V9.apiFetch !== "function") { if (sel) sel.value = String(prevHours); return null; }
    savingDigest = true; digestFetchSeq++; if (sel) sel.disabled = true;
    try {
      const res = await V9.apiFetch("/web/api/digest", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ cadence_hours: nextHours }) });
      if (!res || res.locked || res.error) {
        if (sel) sel.value = String(prevHours);
        if (hint) hint.textContent = res?.locked ? lockMsg : String(res?.error || "Could not update API Insights cadence.");
        return res || null;
      }
      const next = applyDigestSummary(Object.assign({}, prev || {}, res));
      dispatchEvt("v9-digest-changed", { digest: next }); V9.showToast?.("Updated API Insights cadence"); return next;
    } catch (err) {
      if (sel) sel.value = String(prevHours);
      if (hint) hint.textContent = (err && (err.status === 401 || /locked/i.test(err.message || ""))) ? lockMsg : ((err && err.message) || "Failed to update API Insights cadence.");
      return null;
    } finally { savingDigest = false; if (sel) sel.disabled = false; }
  }

  let wantRestoreFocus = true;
  const resetPasskeyPendingConfirm = () => (root.V9?.Passkeys || V9.Passkeys)?.resetPendingConfirm?.();
  const isHiddenEl = (el) => !el || el.hidden || el.classList?.contains?.("hidden") || (typeof el.closest === "function" && Boolean(el.closest("[hidden], .hidden")));

  function closeDialog(restoreFocus) {
    const dlg = getEl("v9SettingsDialog"); if (!dlg) return;
    wantRestoreFocus = restoreFocus !== false;
    if (dlg.open && typeof dlg.close === "function") dlg.close();
    else { dlg.open = false; dlg.removeAttribute?.("open"); if (wantRestoreFocus) triggerRef?.focus?.(); }
    setBudgetError(""); clearBudgetSaved(); setBudgetBusy(false); resetPasskeyPendingConfirm();
  }

  function openDialog(activeTabArg, maybeTrigger) {
    const dlg = getEl("v9SettingsDialog"); if (!dlg) return;
    bindEvents(); wantRestoreFocus = true;
    const reqTab = typeof activeTabArg === "string" ? activeTabArg : (activeTabArg?.tab || "appearance");
    const trig = typeof activeTabArg === "string" ? maybeTrigger : (activeTabArg && typeof activeTabArg.focus === "function" ? activeTabArg : activeTabArg?.triggerEl);
    triggerRef = trig || getEl("v9SettingsBtn") || null;
    setBudgetError(""); clearBudgetSaved(); setBudgetBusy(false); syncUI({ skipPasskeys: true, fetchDigest: true });
    const tab = setActiveTab(reqTab, { skipHooks: true }); syncPasskeysSection();
    if (isLiveUnlocked() || tab === "notifications") (root.V9?.Notifications || V9.Notifications)?.refreshConfig?.();
    if (!dlg.open) { if (typeof dlg.showModal === "function") dlg.showModal(); else { dlg.open = true; dlg.setAttribute?.("open", ""); } }
    const focusables = qsa(dlg, 'button:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])');
    (focusables.find((el) => !isHiddenEl(el)) || focusables[0])?.focus?.();
  }

  const bindOnce = (el, evt, handler) => {
    if (!el || typeof el !== "object") return;
    let set = boundEvts.get(el); if (!set) { set = new Set(); boundEvts.set(el, set); }
    if (set.has(evt)) return; set.add(evt); el.addEventListener?.(evt, handler);
  };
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

  function bindEvents() {
    const openBtn = getEl("v9SettingsBtn"); bindOnce(openBtn, "click", () => openDialog("appearance", openBtn));
    const dlg = getEl("v9SettingsDialog"); if (!dlg) return;
    ensureDisplayLocaleSection(); ensureBillingOverridesSection(); ensureDigestSection();
    [getEl("v9SettingsCloseBtn"), ...qsa(dlg, "[data-v9-close-settings], [data-close-dialog]")].forEach((b) => bindOnce(b, "click", () => closeDialog(true)));
    const tablist = getEl("v9SettingsTablist") || qsa(dlg, '[role="tablist"]')[0] || null;
    getTabButtons(dlg).forEach((btn) => bindOnce(btn, "click", () => setActiveTab(btn.getAttribute?.("data-v9-settings-tab"))));
    bindOnce(tablist, "keydown", (ev) => handleTabKeydown(ev, dlg));
    if (!boundDlgs.has(dlg)) {
      boundDlgs.add(dlg);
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
    bindGroupAttr(dlg, "data-v9-appearance", (m) => { if (["light", "dark", "auto"].includes(m)) commitTheme(m, Boolean(getEl("v9PaperSurfaceToggle")?.checked), false); });
    bindOnce(getEl("v9PaperSurfaceToggle"), "change", (ev) => commitTheme(resolveAppearanceState().appearance, Boolean(ev?.target?.checked), true));
    bindGroupAttr(dlg, "data-v9-palette", (p) => { if (PALETTES.includes(p)) commitAttrChoice(V9.applyPalette, "palette", "nexus_v9_palette", "data-palette", p, "v9-palette-changed"); });
    bindGroupAttr(dlg, "data-v9-density", (d) => commitAttrChoice(V9.applyDensity, "density", "nexus_v9_density", "data-density", d === "d3" ? "d3" : "d2", "v9-density-changed"));
    const localeMount = getEl("v9SettingsDisplayLocaleMount") || dlg;
    bindGroupAttr(localeMount, "data-v9-clock-fmt", (v) => commitDisplayPrefs({ clockFormat: v }, false));
    bindOnce(getEl("v9SettingsDateFmtSelect"), "change", (ev) => commitDisplayPrefs({ dateFormat: ev?.target?.value || "auto" }, false));
    bindGroupAttr(localeMount, "data-v9-usd-style", (v) => commitDisplayPrefs({ usdStyle: v }, false));
    bindUsdOverrideInput("v9SettingsCreditsUsdInput", "creditsPurchasedUsd", 0);
    bindUsdOverrideInput("v9SettingsPlanCostUsdInput", "effectivePlanCostUsd", null);
    bindOnce(getEl("v9SettingsBillingResetBtn"), "click", () => { commitDisplayPrefs({ creditsPurchasedUsd: 0, effectivePlanCostUsd: null }, true); V9.showToast?.("Reset USD billing overrides"); });
    ["v9SettingsLimit5h", "v9SettingsLimit7d"].forEach((id) => bindOnce(getEl(id), "input", () => { setBudgetError(""); clearBudgetSaved(); }));
    bindOnce(getEl("v9SettingsBudgetForm"), "submit", handleBudgetSubmit);
    bindOnce(getEl("v9SettingsDigestCadenceSelect"), "change", handleDigestChange);
    bindOnce(getEl("v9SettingsUpdateCheck"), "change", (ev) => setReleaseOptOut(!Boolean(ev?.target?.checked)));
    syncUI({ skipPasskeys: true, skipDigestFetch: true });
  }

  function activateSettingsTab(tab, trigger) {
    const dlg = getEl("v9SettingsDialog");
    if (dlg && dlg.open) return setActiveTab(tab, { focus: true });
    openDialog(tab, trigger); return tab;
  }

  V9.activateSettingsTab = activateSettingsTab;
  V9.Settings = { openDialog, closeDialog, bindEvents, syncUI, syncDigestUI, setReleaseOptOut, setActiveTab, activateSettingsTab };
})();
