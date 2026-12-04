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
  const boundEls = new WeakSet();
  let triggerRef = null, activeTab = "appearance", budgetSavedTimer = null, savingBudget = false, savingOptOut = false, closingInternally = false;

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const qsa = (node, sel) => (node && typeof node.querySelectorAll === "function" ? Array.from(node.querySelectorAll(sel)) : []);
  const getState = () => (V9.state = V9.state || {});
  const readStore = (k) => { try { return typeof localStorage !== "undefined" ? localStorage.getItem(k) : null; } catch (_) { return null; } };
  const writeStore = (k, v) => { try { if (typeof localStorage !== "undefined") localStorage.setItem(k, String(v)); } catch (_) {} };
  const dispatchEvt = (name, detail) => { if (typeof root.dispatchEvent === "function" && typeof CustomEvent === "function") root.dispatchEvent(new CustomEvent(name, { detail })); };

  function readWindowLimit(budget, winKey) {
    const defaults = (V9.BudgetLimits && V9.BudgetLimits.DEFAULTS) || { "5h": 5, "7d": 20 };
    const n = Number(budget && budget.windows && budget.windows[winKey] && budget.windows[winKey].limit_usd);
    return Number.isFinite(n) && n >= 0 ? n : defaults[winKey];
  }

  function resolveAppearanceState() {
    const st = getState();
    const theme = String(st.theme || readStore("nexus_v9_theme") || "white");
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
    const info = st.releaseInfo;
    if (optOut) statusEl.textContent = "Automatic GitHub release checks are paused.";
    else if (info && info.update_available) statusEl.textContent = `Update available: ${info.latest_tag || info.latest_version || "new release"}.`;
    else if (info && (info.latest_tag || info.latest_version)) statusEl.textContent = `Up to date (${info.latest_tag || info.latest_version}).`;
    else statusEl.textContent = "Automatic GitHub release checks are enabled.";
  }

  function prefillBudgetInputs() {
    const st = getState();
    let budget = st.bundle && st.bundle.gemini_api_budget ? st.bundle.gemini_api_budget : null;
    if (!budget && st.demoMode && typeof V9.DemoQuota?.buildDemoBudget === "function") budget = V9.DemoQuota.buildDemoBudget();
    [["v9SettingsLimit5h", "5h"], ["v9SettingsLimit7d", "7d"]].forEach(([id, key]) => {
      const inp = getEl(id); if (inp) inp.value = String(readWindowLimit(budget, key));
    });
  }

  function isLiveUnlocked() {
    const st = getState();
    return Boolean(V9.isLiveAuthenticated?.() ?? (!st.demoMode && (st.sessionUnlocked || st.passphrase)));
  }

  function syncSecurityLockedHint() {
    const hint = getEl("v9SecurityLockedHint");
    if (!hint) return;
    const mount = getEl("v9SettingsPasskeysMount");
    const mountShown = Boolean(mount && !mount.classList?.contains?.("hidden"));
    hint.classList?.toggle?.("hidden", isLiveUnlocked() && (!mount || mountShown));
  }

  function syncPasskeysSection() {
    const pk = root.V9?.Passkeys || V9.Passkeys;
    if (typeof pk?.refresh === "function") pk.refresh(); else pk?.syncSettingsSection?.();
    syncSecurityLockedHint();
  }

  const getTabButtons = (dlg) => qsa(getEl("v9SettingsTablist") || dlg, '[role="tab"][data-v9-settings-tab]');

  function setActiveTab(name, opts) {
    const next = SETTINGS_TABS.includes(name) ? name : "appearance";
    activeTab = next;
    const dlg = getEl("v9SettingsDialog");
    let activeBtn = null;
    getTabButtons(dlg).forEach((btn) => {
      const isSel = btn.getAttribute?.("data-v9-settings-tab") === next;
      btn.setAttribute?.("aria-selected", String(isSel)); btn.setAttribute?.("tabindex", isSel ? "0" : "-1"); btn.classList?.toggle?.("active", isSel);
      if (isSel) { activeBtn = btn; if (typeof btn.scrollIntoView === "function") btn.scrollIntoView({ block: "nearest", inline: "nearest" }); }
    });
    SETTINGS_TABS.forEach((tabKey) => { const panel = getEl(PANEL_IDS[tabKey]); if (panel) panel.hidden = tabKey !== next; });
    if (opts && opts.focus && activeBtn && typeof activeBtn.focus === "function") activeBtn.focus();
    if (!opts || !opts.skipHooks) {
      if (next === "security") syncPasskeysSection();
      else if (next === "notifications") (root.V9?.Notifications || V9.Notifications)?.refreshConfig?.();
      else if (next === "budget") prefillBudgetInputs();
    }
    return next;
  }

  function handleTabKeydown(ev, dlg) {
    const key = ev?.key;
    if (!["ArrowRight", "ArrowLeft", "Home", "End"].includes(key)) return;
    const tabs = getTabButtons(dlg);
    if (!tabs.length) return;
    ev.preventDefault?.();
    const docActive = typeof document !== "undefined" ? document.activeElement : null;
    let idx = tabs.indexOf(ev.target);
    if (idx < 0 && docActive) idx = tabs.indexOf(docActive);
    if (idx < 0) idx = Math.max(0, tabs.findIndex((b) => b.getAttribute?.("data-v9-settings-tab") === activeTab));
    if (key === "ArrowRight") idx = (idx + 1) % tabs.length;
    else if (key === "ArrowLeft") idx = (idx - 1 + tabs.length) % tabs.length;
    else idx = key === "Home" ? 0 : tabs.length - 1;
    const nextName = tabs[idx]?.getAttribute?.("data-v9-settings-tab");
    if (nextName) setActiveTab(nextName, { focus: true });
  }

  function syncUI(opts) {
    const dlg = getEl("v9SettingsDialog"), st = getState();
    const { appearance, paper } = resolveAppearanceState();
    const docPal = typeof document !== "undefined" ? document.documentElement?.getAttribute?.("data-palette") : "";
    const palette = PALETTES.find((p) => p === st.palette || p === readStore("nexus_v9_palette") || p === docPal) || "maritime";
    const density = st.density === "d3" || readStore("nexus_v9_density") === "d3" ? "d3" : "d2";
    if (dlg) {
      setGroupActive(dlg, "data-v9-appearance", appearance);
      setGroupActive(dlg, "data-v9-palette", palette);
      setGroupActive(dlg, "data-v9-density", density);
    }
    const paperToggle = getEl("v9PaperSurfaceToggle");
    if (paperToggle) paperToggle.checked = paper;
    prefillBudgetInputs();
    syncUpdateStatusUI();
    syncSecurityLockedHint();
    if (!opts || !opts.skipPasskeys) syncPasskeysSection();
  }

  function refreshVisualSurfaces(eventName, detail) {
    if (typeof V9.renderCharts === "function") V9.renderCharts();
    if (typeof V9.LiveQuota?.render === "function" && getState().bundle) V9.LiveQuota.render(getState().bundle);
    if (eventName) dispatchEvt(eventName, detail);
  }

  function commitTheme(mode, paper, preferThemeApi) {
    const st = getState();
    const isDarkPref = typeof root.matchMedia === "function" && root.matchMedia("(prefers-color-scheme: dark)").matches;
    const effective = mode === "auto" ? (isDarkPref ? "dark" : "light") : mode;
    const targetTheme = mode === "auto" && !preferThemeApi ? "auto" : (effective === "dark" ? (paper ? "dark-paper" : "dark") : (paper ? "paper" : "white"));
    st.appearance = mode;
    st.paperSurface = Boolean(paper);
    writeStore("nexus_v9_appearance", mode);
    writeStore("nexus_v9_paper", paper ? "1" : "0");

    if (preferThemeApi && mode !== "auto" && typeof V9.applyTheme === "function") V9.applyTheme(targetTheme);
    else if (typeof V9.applyAppearance === "function") {
      V9.applyAppearance(mode, Boolean(paper));
      if (paper && mode !== "auto" && st.theme !== targetTheme && typeof V9.applyTheme === "function") V9.applyTheme(targetTheme);
    } else if (typeof V9.applyTheme === "function") V9.applyTheme(targetTheme);
    else {
      st.theme = targetTheme;
      writeStore("nexus_v9_theme", targetTheme);
      if (typeof document !== "undefined") document.documentElement?.setAttribute?.("data-theme", targetTheme);
    }
    syncUI();
    refreshVisualSurfaces("v9-theme-changed", { appearance: mode, paper: Boolean(paper), theme: st.theme || targetTheme });
  }

  function commitAttrChoice(apiFn, stateKey, storeKey, domAttr, val, evtName) {
    const st = getState();
    if (typeof apiFn === "function") apiFn(val);
    else {
      st[stateKey] = val;
      writeStore(storeKey, val);
      if (typeof document !== "undefined") document.documentElement?.setAttribute?.(domAttr, val);
    }
    syncUI();
    refreshVisualSurfaces(evtName, { [stateKey]: val });
  }

  function clearBudgetSaved() {
    if (budgetSavedTimer) { clearTimeout(budgetSavedTimer); budgetSavedTimer = null; }
    getEl("v9SettingsBudgetSaved")?.classList?.add?.("hidden");
  }

  function showBudgetSaved() {
    clearBudgetSaved();
    const savedEl = getEl("v9SettingsBudgetSaved");
    if (!savedEl) return;
    savedEl.classList?.remove?.("hidden");
    if (typeof setTimeout === "function") {
      budgetSavedTimer = setTimeout(() => {
        budgetSavedTimer = null;
        getEl("v9SettingsBudgetSaved")?.classList?.add?.("hidden");
      }, 2800);
    }
  }

  function setBudgetError(msg) {
    const errEl = getEl("v9SettingsBudgetErr");
    if (!errEl) return;
    const txt = String(msg || "").trim();
    errEl.textContent = txt;
    errEl.classList?.toggle?.("hidden", !txt);
  }

  function setBudgetBusy(busy) {
    savingBudget = Boolean(busy);
    const btn = getEl("v9SettingsBudgetSaveBtn");
    if (!btn) return;
    btn.disabled = savingBudget;
    btn.setAttribute?.("aria-busy", String(savingBudget));
    btn.textContent = savingBudget ? "Saving..." : "Save Limits";
  }

  function parseLimitInput(id, label) {
    const inp = getEl(id);
    const raw = inp ? String(inp.value ?? "").trim() : "";
    if (!raw) return { error: `Enter a valid dollar limit for ${label}.` };
    const val = Number(raw);
    if (!Number.isFinite(val) || val < 0) return { error: `${label} limit must be a non-negative number.` };
    return { value: Math.round(val * 100) / 100 };
  }

  function invalidateStatsAndPacerCaches(st) {
    if (st) st.pacerData = null;
    root.V9AuthBoot?.clearWarmStats?.();
    V9.AuthBoot?.clearWarmStats?.();
  }

  async function handleBudgetSubmit(ev) {
    if (ev && typeof ev.preventDefault === "function") ev.preventDefault();
    if (savingBudget) return;
    clearBudgetSaved();
    const limits_usd = {};
    for (const [id, label, key] of [["v9SettingsLimit5h", "5-hour", "5h"], ["v9SettingsLimit7d", "7-day", "7d"]]) {
      const parsed = parseLimitInput(id, label);
      if (parsed.error) { setBudgetError(parsed.error); getEl(id)?.focus?.(); return; }
      limits_usd[key] = parsed.value;
    }
    setBudgetError("");
    const st = getState();
    if (st.demoMode) {
      const updated = typeof V9.DemoQuota?.setLimits === "function" ? V9.DemoQuota.setLimits(limits_usd) : null;
      if (updated && st.bundle) st.bundle.gemini_api_budget = updated;
      invalidateStatsAndPacerCaches(st);
      prefillBudgetInputs();
      if (typeof V9.LiveQuota?.render === "function" && st.bundle) V9.LiveQuota.render(st.bundle);
      dispatchEvt("v9-budget-changed", { budget: updated });
      showBudgetSaved();
      V9.showToast?.("Updated demo budget limits");
      return;
    }
    setBudgetBusy(true);
    try {
      const res = await V9.apiFetch("/web/api/budget", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ limits_usd }) });
      if (res && (res.locked || res.error)) {
        setBudgetError(res.locked ? "Session locked — unlock with your passphrase to update budget limits." : String(res.error));
        return;
      }
      const nextBudget = res && res.windows ? res : null;
      if (nextBudget && st.bundle) st.bundle.gemini_api_budget = nextBudget;
      invalidateStatsAndPacerCaches(st);
      prefillBudgetInputs();
      if (typeof V9.LiveQuota?.render === "function" && st.bundle) V9.LiveQuota.render(st.bundle);
      dispatchEvt("v9-budget-changed", { budget: nextBudget });
      showBudgetSaved();
      V9.showToast?.("Saved Gemini API budget limits");
    } catch (err) {
      setBudgetError((err && err.message) || "Failed to save budget limits.");
    } finally {
      setBudgetBusy(false);
    }
  }

  function applyOptOutUpdate(info, toastMsg) {
    const st = getState();
    st.releaseInfo = info;
    syncUpdateStatusUI();
    if (typeof V9.AboutModal?.syncUpdateDot === "function") V9.AboutModal.syncUpdateDot(info);
    else {
      const dot = getEl("v9UpdateDot"), show = Boolean(info && info.update_available === true && !info.opt_out);
      dot?.classList?.toggle?.("hidden", !show);
      dot?.setAttribute?.("aria-hidden", String(!show));
    }
    const aboutDlg = getEl("v9AboutDialog");
    if (aboutDlg && aboutDlg.open && typeof V9.AboutModal?.render === "function") V9.AboutModal.render(info);
    if (toastMsg) V9.showToast?.(toastMsg);
    return info;
  }

  async function setReleaseOptOut(optOut) {
    const nextOptOut = Boolean(optOut), st = getState(), toggle = getEl("v9SettingsUpdateCheck"), statusEl = getEl("v9SettingsUpdateStatus");
    if (st.demoMode) {
      writeStore(DEMO_OPT_OUT_KEY, nextOptOut ? "1" : "0");
      return applyOptOutUpdate(Object.assign({}, st.releaseInfo || {}, { opt_out: nextOptOut }), nextOptOut ? "Update checks paused (Demo)" : "Update checks enabled (Demo)");
    }
    if (savingOptOut || typeof V9.apiFetch !== "function") return null;
    const prevOptOut = Boolean(st.releaseInfo && st.releaseInfo.opt_out);
    savingOptOut = true;
    if (toggle) toggle.disabled = true;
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
      if (statusEl) statusEl.textContent = (err && err.message) || "Could not update release check preference.";
      return null;
    } finally {
      savingOptOut = false;
      if (toggle) toggle.disabled = false;
    }
  }

  let wantRestoreFocus = true;

  function resetPasskeyPendingConfirm() {
    (root.V9?.Passkeys || V9.Passkeys)?.resetPendingConfirm?.();
  }

  function isHiddenEl(el) {
    if (!el || el.hidden || el.classList?.contains?.("hidden")) return true;
    return typeof el.closest === "function" && Boolean(el.closest("[hidden], .hidden"));
  }

  function closeDialog(restoreFocus) {
    const dlg = getEl("v9SettingsDialog");
    if (!dlg) return;
    wantRestoreFocus = restoreFocus !== false;
    closingInternally = true;
    if (dlg.open && typeof dlg.close === "function") dlg.close();
    else { dlg.open = false; dlg.removeAttribute?.("open"); if (wantRestoreFocus && triggerRef?.focus) triggerRef.focus(); }
    closingInternally = false;
    setBudgetError("");
    clearBudgetSaved();
    setBudgetBusy(false);
    resetPasskeyPendingConfirm();
  }

  function openDialog(activeTabArg, maybeTrigger) {
    const dlg = getEl("v9SettingsDialog");
    if (!dlg) return;
    bindEvents();
    wantRestoreFocus = true;
    const reqTab = typeof activeTabArg === "string" ? activeTabArg : (activeTabArg?.tab || "appearance");
    const trig = typeof activeTabArg === "string" ? maybeTrigger : (activeTabArg && typeof activeTabArg.focus === "function" ? activeTabArg : activeTabArg?.triggerEl);
    triggerRef = trig || getEl("v9SettingsBtn") || null;
    setBudgetError("");
    clearBudgetSaved();
    setBudgetBusy(false);
    syncUI({ skipPasskeys: true });
    const tab = setActiveTab(reqTab, { skipHooks: true });
    syncPasskeysSection();
    if (isLiveUnlocked() || tab === "notifications") (root.V9?.Notifications || V9.Notifications)?.refreshConfig?.();
    if (!dlg.open) {
      if (typeof dlg.showModal === "function") dlg.showModal();
      else { dlg.open = true; dlg.setAttribute?.("open", ""); }
    }
    const focusables = qsa(dlg, 'button:not([disabled]), input:not([disabled]), select:not([disabled]), [tabindex]:not([tabindex="-1"])');
    (focusables.find((el) => !isHiddenEl(el)) || focusables[0])?.focus?.();
  }

  function bindOnce(el, evt, handler) {
    if (!el || typeof el !== "object" || boundEls.has(el)) return;
    boundEls.add(el);
    el.addEventListener?.(evt, handler);
  }

  function bindEvents() {
    const openBtn = getEl("v9SettingsBtn");
    bindOnce(openBtn, "click", () => openDialog("appearance", openBtn));
    const dlg = getEl("v9SettingsDialog");
    if (!dlg) return;
    [getEl("v9SettingsCloseBtn"), ...qsa(dlg, "[data-v9-close-settings], [data-close-dialog]")].forEach((b) => bindOnce(b, "click", () => closeDialog(true)));
    const tablist = getEl("v9SettingsTablist") || qsa(dlg, '[role="tablist"]')[0] || null;
    getTabButtons(dlg).forEach((btn) => bindOnce(btn, "click", () => setActiveTab(btn.getAttribute?.("data-v9-settings-tab"))));
    bindOnce(tablist, "keydown", (ev) => handleTabKeydown(ev, dlg));
    if (!boundEls.has(dlg)) {
      boundEls.add(dlg);
      dlg.addEventListener?.("cancel", (ev) => { ev.preventDefault?.(); closeDialog(true); });
      dlg.addEventListener?.("close", () => {
        if (wantRestoreFocus && triggerRef?.focus) triggerRef.focus();
        wantRestoreFocus = true;
        setBudgetError("");
        clearBudgetSaved();
        resetPasskeyPendingConfirm();
      });
      dlg.addEventListener?.("click", (ev) => {
        if (ev.target !== dlg || typeof dlg.getBoundingClientRect !== "function") return;
        const r = dlg.getBoundingClientRect();
        if (ev.clientX < r.left || ev.clientX > r.right || ev.clientY < r.top || ev.clientY > r.bottom) closeDialog(true);
      });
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
    qsa(dlg, "[data-v9-appearance]").forEach((btn) => bindOnce(btn, "click", () => {
      const mode = btn.getAttribute("data-v9-appearance");
      if (["light", "dark", "auto"].includes(mode)) commitTheme(mode, Boolean(getEl("v9PaperSurfaceToggle")?.checked), false);
    }));
    bindOnce(getEl("v9PaperSurfaceToggle"), "change", (ev) => commitTheme(resolveAppearanceState().appearance, Boolean(ev?.target?.checked), true));
    qsa(dlg, "[data-v9-palette]").forEach((btn) => bindOnce(btn, "click", () => {
      const pal = btn.getAttribute("data-v9-palette");
      if (PALETTES.includes(pal)) commitAttrChoice(V9.applyPalette, "palette", "nexus_v9_palette", "data-palette", pal, "v9-palette-changed");
    }));
    qsa(dlg, "[data-v9-density]").forEach((btn) => bindOnce(btn, "click", () => {
      const d = btn.getAttribute("data-v9-density") === "d3" ? "d3" : "d2";
      commitAttrChoice(V9.applyDensity, "density", "nexus_v9_density", "data-density", d, "v9-density-changed");
    }));
    ["v9SettingsLimit5h", "v9SettingsLimit7d"].forEach((id) => bindOnce(getEl(id), "input", () => { setBudgetError(""); clearBudgetSaved(); }));
    bindOnce(getEl("v9SettingsBudgetForm"), "submit", handleBudgetSubmit);
    bindOnce(getEl("v9SettingsUpdateCheck"), "change", (ev) => setReleaseOptOut(!Boolean(ev?.target?.checked)));
    syncUI({ skipPasskeys: true });
  }

  function activateSettingsTab(tab, trigger) {
    const dlg = getEl("v9SettingsDialog");
    if (dlg && dlg.open) return setActiveTab(tab, { focus: true });
    openDialog(tab, trigger);
    return tab;
  }

  V9.activateSettingsTab = activateSettingsTab;
  V9.Settings = { openDialog, closeDialog, bindEvents, syncUI, setReleaseOptOut, setActiveTab, activateSettingsTab };
})();
