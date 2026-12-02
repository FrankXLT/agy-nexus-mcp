/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 — Settings Modal, Appearance, Palette, Density, Budget & Update Opt-Out */
(() => {
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || {});
  const PALETTES = ["maritime", "fjord", "jade", "telemetry"];
  const DEMO_OPT_OUT_KEY = "nexus_v9_demo_opt_out";
  const boundEls = new WeakSet();
  let triggerRef = null, savingBudget = false, savingOptOut = false, closingInternally = false;

  const getEl = (id) => (typeof document !== "undefined" && typeof document.getElementById === "function" ? document.getElementById(id) : null);
  const qsa = (node, sel) => (node && typeof node.querySelectorAll === "function" ? Array.from(node.querySelectorAll(sel)) : []);
  const getState = () => (V9.state = V9.state || {});
  const readStore = (k) => { try { return typeof localStorage !== "undefined" ? localStorage.getItem(k) : null; } catch (_) { return null; } };
  const writeStore = (k, v) => { try { if (typeof localStorage !== "undefined") localStorage.setItem(k, String(v)); } catch (_) {} };
  const dispatchEvt = (name, detail) => {
    if (typeof root.dispatchEvent === "function" && typeof CustomEvent === "function") root.dispatchEvent(new CustomEvent(name, { detail }));
  };

  function readWindowLimit(budget, winKey) {
    const defaults = (V9.BudgetLimits && V9.BudgetLimits.DEFAULTS) || { "5h": 5, "7d": 20, "28d": 70 };
    const n = Number(budget && budget.windows && budget.windows[winKey] && budget.windows[winKey].limit_usd);
    return Number.isFinite(n) && n >= 0 ? n : defaults[winKey];
  }

  function resolveAppearanceState() {
    const st = getState();
    const theme = String(st.theme || readStore("nexus_v9_theme") || "white");
    const paper = theme === "paper" || theme === "dark-paper" || (theme === "auto" && readStore("nexus_v9_paper") === "1") || Boolean(st.paperSurface && theme !== "white" && theme !== "dark");
    let appearance = String(st.appearance || readStore("nexus_v9_appearance") || "");
    if (!["light", "dark", "auto"].includes(appearance)) {
      appearance = theme === "auto" ? "auto" : (theme.startsWith("dark") ? "dark" : "light");
    }
    return { theme, appearance, paper };
  }

  function setGroupActive(dlg, attr, activeVal) {
    qsa(dlg, `[${attr}]`).forEach((btn) => {
      const active = btn.getAttribute?.(attr) === activeVal;
      btn.classList?.toggle?.("active", active);
      btn.setAttribute?.("aria-pressed", String(active));
    });
  }

  function syncUpdateStatusUI() {
    const st = getState(), toggle = getEl("v9SettingsUpdateCheck"), statusEl = getEl("v9SettingsUpdateStatus");
    const demo = Boolean(st.demoMode);
    const optOut = demo ? readStore(DEMO_OPT_OUT_KEY) === "1" : Boolean(st.releaseInfo && st.releaseInfo.opt_out);
    if (toggle) toggle.checked = !optOut;
    if (!statusEl) return;
    if (demo) {
      statusEl.textContent = optOut ? "Demo mode: update checks paused (local preference)." : "Demo mode: update checks enabled (local preference).";
      return;
    }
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
    [["v9SettingsLimit5h", "5h"], ["v9SettingsLimit7d", "7d"], ["v9SettingsLimit28d", "28d"]].forEach(([id, key]) => {
      const inp = getEl(id);
      if (inp) inp.value = String(readWindowLimit(budget, key));
    });
  }

  function syncPasskeysSection() {
    (root.V9?.Passkeys || V9.Passkeys)?.syncSettingsSection?.();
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

  async function handleBudgetSubmit(ev) {
    if (ev && typeof ev.preventDefault === "function") ev.preventDefault();
    if (savingBudget) return;
    const limits_usd = {};
    for (const [id, label, key] of [["v9SettingsLimit5h", "5-hour", "5h"], ["v9SettingsLimit7d", "7-day", "7d"], ["v9SettingsLimit28d", "4-week", "28d"]]) {
      const parsed = parseLimitInput(id, label);
      if (parsed.error) { setBudgetError(parsed.error); getEl(id)?.focus?.(); return; }
      limits_usd[key] = parsed.value;
    }
    setBudgetError("");
    const st = getState();
    if (st.demoMode) {
      const updated = typeof V9.DemoQuota?.setLimits === "function" ? V9.DemoQuota.setLimits(limits_usd) : null;
      if (updated && st.bundle) st.bundle.gemini_api_budget = updated;
      prefillBudgetInputs();
      if (typeof V9.LiveQuota?.render === "function" && st.bundle) V9.LiveQuota.render(st.bundle);
      dispatchEvt("v9-budget-changed", { budget: updated });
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
      prefillBudgetInputs();
      if (typeof V9.LiveQuota?.render === "function" && st.bundle) V9.LiveQuota.render(st.bundle);
      dispatchEvt("v9-budget-changed", { budget: nextBudget });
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

  function closeDialog(restoreFocus) {
    const dlg = getEl("v9SettingsDialog");
    if (!dlg) return;
    wantRestoreFocus = restoreFocus !== false;
    closingInternally = true;
    if (dlg.open && typeof dlg.close === "function") dlg.close();
    else { dlg.open = false; dlg.removeAttribute?.("open"); if (wantRestoreFocus && triggerRef?.focus) triggerRef.focus(); }
    closingInternally = false;
    setBudgetError("");
    setBudgetBusy(false);
    resetPasskeyPendingConfirm();
  }

  function openDialog(triggerArg) {
    const dlg = getEl("v9SettingsDialog");
    if (!dlg) return;
    bindEvents();
    wantRestoreFocus = true;
    triggerRef = (triggerArg && typeof triggerArg.focus === "function" ? triggerArg : triggerArg?.triggerEl) || getEl("v9SettingsBtn") || null;
    setBudgetError("");
    setBudgetBusy(false);
    syncUI({ skipPasskeys: true });
    syncPasskeysSection();
    if (!dlg.open) {
      if (typeof dlg.showModal === "function") dlg.showModal();
      else { dlg.open = true; dlg.setAttribute?.("open", ""); }
    }
    qsa(dlg, 'button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex="-1"])')[0]?.focus?.();
  }

  function bindOnce(el, evt, handler) {
    if (!el || typeof el !== "object" || boundEls.has(el)) return;
    boundEls.add(el);
    el.addEventListener?.(evt, handler);
  }

  function bindEvents() {
    const openBtn = getEl("v9SettingsBtn");
    bindOnce(openBtn, "click", () => openDialog(openBtn));
    const dlg = getEl("v9SettingsDialog");
    if (!dlg) return;
    [getEl("v9SettingsCloseBtn"), getEl("v9SettingsDoneBtn"), ...qsa(dlg, "[data-v9-close-settings], [data-close-dialog]")].forEach((b) => bindOnce(b, "click", () => closeDialog(true)));
    if (!boundEls.has(dlg)) {
      boundEls.add(dlg);
      dlg.addEventListener?.("cancel", (ev) => { ev.preventDefault?.(); closeDialog(true); });
      dlg.addEventListener?.("close", () => {
        if (wantRestoreFocus && triggerRef?.focus) triggerRef.focus();
        wantRestoreFocus = true;
        setBudgetError("");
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
        const items = qsa(dlg, 'input:not([disabled]), button:not([disabled]), [tabindex]:not([tabindex="-1"])');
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
    bindOnce(getEl("v9SettingsBudgetForm"), "submit", handleBudgetSubmit);
    bindOnce(getEl("v9SettingsUpdateCheck"), "change", (ev) => setReleaseOptOut(!Boolean(ev?.target?.checked)));
    syncUI({ skipPasskeys: true });
  }

  V9.Settings = { openDialog, closeDialog, bindEvents, syncUI, setReleaseOptOut };
})();
