/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Unified Billing Daily Cost Tabs (Models / Projects) */
((global) => {
  "use strict";
  const root = global && global.window ? global.window : global;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const TAB_KEY = "agy_v9_billing_tab";
  const VALID_TABS = new Set(["models", "projects"]);
  const TABS = [
    { key: "models", tabId: "v9BuTabModels", controlsId: "v9DailyModelTableWrap", label: "Models" },
    { key: "projects", tabId: "v9BuTabProjects", controlsId: "v9HomeProjectsCard", label: "Projects" },
  ];
  let lastBundle = null, lastActions = null, resizeRaf = 0;

  const lsGet = (k) => { try { return window.localStorage?.getItem?.(k) || ""; } catch (_e) { return ""; } };
  const lsSet = (k, v) => { try { window.localStorage?.setItem?.(k, String(v)); } catch (_e) {} };
  const normKey = (s) => String(s || "").trim().toLowerCase();
  const fmtNum = (n) => (typeof V9.fmtNum === "function" ? V9.fmtNum(n) : Math.round(Number(n || 0)).toLocaleString());

  function mkEl(tag, cls, attrs, text) {
    const el = document.createElement(tag);
    if (cls) el.className = cls;
    if (attrs) {
      Object.keys(attrs).forEach((k) => {
        if (attrs[k] == null || attrs[k] === false) return;
        if (k === "id") el.id = String(attrs[k]);
        el.setAttribute(k, attrs[k] === true ? "" : String(attrs[k]));
      });
    }
    if (text != null) el.textContent = String(text);
    return el;
  }

  function setHiddenState(el, hide) {
    if (!el) return;
    const h = Boolean(hide);
    el.hidden = h;
    if (h) { el.setAttribute?.("hidden", ""); el.classList?.add?.("is-bu-hidden"); }
    else { el.removeAttribute?.("hidden"); el.classList?.remove?.("is-bu-hidden"); }
  }

  function getTab() {
    const mem = normKey(V9.state?.billingTab);
    if (VALID_TABS.has(mem)) return mem;
    const saved = normKey(lsGet(TAB_KEY));
    return VALID_TABS.has(saved) ? saved : "models";
  }

  function rateCardRows(rc) {
    if (Array.isArray(rc)) return rc;
    if (!rc || typeof rc !== "object") return [];
    if (Array.isArray(rc.rows)) return rc.rows;
    if (Array.isArray(rc.models)) return rc.models;
    return Object.keys(rc).reduce((acc, k) => {
      const v = rc[k];
      if (v && typeof v === "object" && !Array.isArray(v)) acc.push({ key: k, ...v });
      return acc;
    }, []);
  }

  function hasModelActivity(item) {
    const keys = ["actual_calls", "calls", "steps", "market_value_usd", "direct_api_usd", "ide_retail_usd", "api_retail_usd", "est_cost_usd", "cost_usd_micros", "tokens", "est_tokens"];
    if (keys.some((k) => item[k] != null)) return keys.some((k) => Number(item[k] || 0) > 0);
    if (Array.isArray(item.data)) return item.data.some((v) => Number(v || 0) > 0);
    return true;
  }

  function collectModelCount(bundle) {
    if (!bundle || typeof bundle !== "object") return 0;
    const rcArr = rateCardRows(bundle.model_rate_card);
    const homeRc = rateCardRows(bundle.home_billing?.model_rate_card);
    const projRc = rateCardRows(bundle.project_billing?.model_rate_card);
    const scopedUvt = Array.isArray(bundle.project_scope?.model_usage_vs_target) ? bundle.project_scope.model_usage_vs_target : [];
    const uvt = Array.isArray(bundle.model_usage_vs_target) ? bundle.model_usage_vs_target : [];
    const ser = Array.isArray(bundle.daily_cost_by_model?.series) ? bundle.daily_cost_by_model.series : [];
    const homeSer = Array.isArray(bundle.home_billing?.daily_cost_by_model?.series) ? bundle.home_billing.daily_cost_by_model.series : [];
    const projSer = Array.isArray(bundle.project_billing?.daily_cost_by_model?.series) ? bundle.project_billing.daily_cost_by_model.series : [];
    const candidates = bundle.project_scope ? [scopedUvt, projSer, ser, uvt, projRc, rcArr] : [rcArr, homeRc, uvt, ser, homeSer];
    const src = candidates.find((a) => a.length > 0) || [];
    const seen = new Set();
    src.forEach((item) => {
      if (!item || typeof item !== "object" || item.is_rollup || !hasModelActivity(item)) return;
      const k = normKey(item.model_key || item.key || item.id || item.name || item.label || "");
      if (k) seen.add(k);
    });
    return seen.size;
  }

  function collectProjectCount(bundle) {
    if (!bundle || typeof bundle !== "object") return 0;
    const ph = bundle.project_hierarchy || {}, oth = ph.other_projects;
    const othObj = oth && !Array.isArray(oth) && typeof oth === "object" ? oth : null;
    const othArr = Array.isArray(oth) ? oth : (Array.isArray(othObj?.projects) ? othObj.projects : (othObj && !othObj.is_rollup && othObj.project_id ? [othObj] : []));
    const costRows = Array.isArray(bundle.home_billing?.project_cost_rows) ? bundle.home_billing.project_cost_rows : [];
    const idleArr = Array.isArray(ph.idle_projects) ? ph.idle_projects : [];
    const seen = new Set();
    [...costRows, ...(Array.isArray(ph.top_projects) ? ph.top_projects : []), ...othArr, ...idleArr].forEach((p) => {
      if (!p || p.is_rollup) return;
      const pid = String(p.project_id || p.id || "").trim();
      if (pid) seen.add(pid);
    });
    const rawCnt = Number(othObj?.projects_count);
    const extraCnt = !othArr.length && Number.isFinite(rawCnt) && rawCnt > 0 ? Math.trunc(rawCnt) : 0;
    return seen.size + extraCnt;
  }

  function resolveSpanPrefix(bundle) {
    const rawTag = V9.PeriodGrid?.CADENCE_TAGS?.[V9.state?.resolution] || (bundle?.period?.resolution ? `(${bundle.period.resolution})` : "(Daily)");
    const cad = String(rawTag || "").replace(/[()]/g, "").trim();
    const spanRaw = typeof V9.getActiveSpanTag === "function" ? String(V9.getActiveSpanTag(bundle) || "").trim() : "";
    if (spanRaw && cad && !spanRaw.toLowerCase().includes(cad.toLowerCase())) return `${spanRaw} \u00b7 ${cad}`;
    return spanRaw || cad;
  }

  function syncMeta(bundle, tabOverride) {
    const metaEl = document.getElementById("v9BillingUnifiedMeta");
    if (!metaEl) return "";
    const b = bundle || lastBundle || V9.state?.bundle;
    if (!b) { metaEl.textContent = ""; return ""; }
    const effTab = tabOverride || (b.project_scope ? "models" : getTab());
    const spanPrefix = resolveSpanPrefix(b);
    const n = effTab === "projects" ? collectProjectCount(b) : collectModelCount(b);
    const noun = effTab === "projects" ? (n === 1 ? "project" : "projects") : (n === 1 ? "model" : "models");
    const countPart = `${fmtNum(n)} ${noun}`;
    const txt = spanPrefix ? `${spanPrefix} \u00b7 ${countPart}` : countPart;
    metaEl.textContent = txt;
    return txt;
  }

  function buildTabButton(t) {
    const PP = V9.ProjectPalette || root.V9?.ProjectPalette;
    let btn;
    if (PP?.createEntityTabButton) {
      btn = PP.createEntityTabButton({
        key: t.key, label: t.label, title: t.label, className: "v9-bu-tab", activeClass: "is-active",
        role: "tab", dataAttr: "data-bu-tab", dataValue: t.key, active: false, onClick: () => setTab(t.key),
      });
      btn.id = t.tabId;
      btn.setAttribute("aria-controls", t.controlsId);
      btn.setAttribute("tabindex", "-1");
      return btn;
    }
    btn = mkEl("button", "v9-entity-tab v9-bu-tab v9-bu-tab-text", {
      type: "button", role: "tab", id: t.tabId, "data-bu-tab": t.key,
      "aria-controls": t.controlsId, "aria-selected": "false", "aria-label": t.label, title: t.label, tabindex: "-1",
    }, t.label);
    btn.addEventListener("click", () => setTab(t.key));
    return btn;
  }

  function buildUnifiedBar(poolCard) {
    let bar = document.getElementById("v9BillingUnifiedBar");
    if (!bar) {
      bar = mkEl("div", "v9-bu-bar", { id: "v9BillingUnifiedBar" });
      const left = mkEl("div", "v9-bu-head-left");
      const titleEl = mkEl("h2", "v9-bu-title", { id: "v9BillingUnifiedTitle" }, "Daily Cost");
      V9.PlotHelp?.attach?.("billing", titleEl);
      left.append(titleEl, mkEl("span", "v9-bu-meta", { id: "v9BillingUnifiedMeta" }, ""));
      const tablist = mkEl("div", "v9-bu-tabs", { role: "tablist", "aria-label": "Daily cost view", focusgroup: "tablist nomemory" });
      TABS.forEach((t) => tablist.appendChild(buildTabButton(t)));
      tablist.addEventListener("keydown", (ev) => {
        if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(ev.key)) return;
        ev.preventDefault();
        const tabs = Array.from(tablist.querySelectorAll('[role="tab"]'));
        if (!tabs.length) return;
        const idx = Math.max(0, tabs.findIndex((el) => el === document.activeElement || el.getAttribute("aria-selected") === "true"));
        const nextIdx = ev.key === "Home" ? 0 : (ev.key === "End" ? tabs.length - 1 : (idx + (ev.key === "ArrowRight" ? 1 : -1) + tabs.length) % tabs.length);
        const next = tabs[nextIdx];
        if (next) { next.focus(); setTab(next.getAttribute("data-bu-tab")); }
      });
      bar.append(left, tablist);
    } else {
      const titleEl = bar.querySelector("#v9BillingUnifiedTitle");
      if (titleEl) V9.PlotHelp?.attach?.("billing", titleEl);
    }
    if (bar.parentNode !== poolCard || poolCard.firstElementChild !== bar) poolCard.insertBefore(bar, poolCard.firstChild);
    return bar;
  }

  const MODEL_CTRL_SELECTOR = [
    "#v9DailyPoolControls",
    "#v9DailyPoolBidirControls",
    "#v9DailyCostControls",
    "#v9BillingPoolControls",
    '[data-bu-panel="models"]',
    '[data-bu-controls="models"]',
    '[data-bidir-controls="models"]',
    ".v9-daily-pool-controls",
  ].join(", ");

  function isSharedControlEl(el) {
    if (!el || typeof el.getAttribute !== "function") return false;
    return el.getAttribute("data-bu-shared") === "1" || el.id === "v9BillingSharedControls" || el.id === "v9BillingUnifiedControls";
  }

  function hasDirectBidirControls(el) {
    if (!el) return false;
    if (el.classList?.contains?.("v9-bidir-controls") || el.classList?.contains?.("v9-bidir-controls-host")) return true;
    return Array.from(el.children || []).some((ch) => ch.classList?.contains?.("v9-bidir-controls"));
  }

  function reconcileProjectsCard(poolCard, host, scoped) {
    const inHost = host ? Array.from(host.querySelectorAll("#v9HomeProjectsCard")) : [];
    const inPool = Array.from(poolCard.querySelectorAll("#v9HomeProjectsCard"));
    if (scoped) {
      inPool.forEach((el) => el.remove());
      host?.classList?.remove?.("is-bu-hosted");
      return null;
    }
    let activeCard = null;
    if (inHost.length > 0) {
      const fresh = inHost[inHost.length - 1];
      inPool.forEach((el) => el.remove());
      inHost.slice(0, -1).forEach((el) => el.remove());
      const sharedAnchor = Array.from(poolCard.children || []).find((ch) => isSharedControlEl(ch));
      if (sharedAnchor) poolCard.insertBefore(fresh, sharedAnchor);
      else poolCard.appendChild(fresh);
      activeCard = fresh;
    } else if (inPool.length > 0) {
      activeCard = inPool[inPool.length - 1];
      inPool.slice(0, -1).forEach((el) => el.remove());
    }
    if (host) {
      const hasVisibleSibling = Array.from(host.children || []).some((ch) => !ch.hidden && ch.id !== "v9HomeProjectsCard");
      host.classList.toggle("is-bu-hosted", Boolean(activeCard && !hasVisibleSibling));
    }
    return activeCard;
  }

  function syncPanelVisibility(poolCard, effTab, projectsCardArg) {
    if (!poolCard) return;
    const bar = document.getElementById("v9BillingUnifiedBar");
    const modelChart = document.getElementById("v9DailyPoolCostChart");
    const modelWrap = document.getElementById("v9DailyModelTableWrap");
    const projectsCard = projectsCardArg || poolCard.querySelector?.("#v9HomeProjectsCard") || null;

    if (bar && modelChart && bar.querySelectorAll) {
      bar.querySelectorAll(".v9-bidir-controls").forEach((ctrl) => {
        if (modelChart.parentNode === poolCard) poolCard.insertBefore(ctrl, modelChart.nextSibling);
      });
    }

    setHiddenState(modelChart, effTab !== "models");
    setHiddenState(modelWrap, effTab !== "models");
    if (modelWrap) {
      modelWrap.setAttribute("role", "tabpanel");
      modelWrap.setAttribute("aria-labelledby", "v9BuTabModels");
      modelWrap.classList?.toggle?.("has-opp-table", Boolean(modelWrap.querySelector?.(".v9-opp-table")));
      modelWrap.querySelectorAll?.(".v9-bidir-controls")?.forEach?.((ctrl) => setHiddenState(ctrl, false));
    }

    const seenCtrls = new Set();
    const markModelCtrl = (el) => {
      if (!el || seenCtrls.has(el) || isSharedControlEl(el)) return;
      if (bar && (el === bar || bar.contains?.(el))) return;
      if (projectsCard && (el === projectsCard || projectsCard.contains?.(el))) return;
      if (modelWrap && modelWrap.contains?.(el)) return;
      seenCtrls.add(el);
      setHiddenState(el, effTab !== "models");
    };
    poolCard.querySelectorAll?.(MODEL_CTRL_SELECTOR)?.forEach?.(markModelCtrl);
    Array.from(poolCard.children || []).forEach((ch) => {
      if (ch === bar || ch === modelChart || ch === modelWrap || ch === projectsCard) return;
      if (isSharedControlEl(ch)) { setHiddenState(ch, false); return; }
      if (ch.getAttribute?.("data-bu-panel") === "projects" || ch.getAttribute?.("data-bu-controls") === "projects") {
        setHiddenState(ch, effTab !== "projects");
        return;
      }
      if (hasDirectBidirControls(ch)) markModelCtrl(ch);
    });

    if (projectsCard) {
      projectsCard.setAttribute("role", "tabpanel");
      projectsCard.setAttribute("aria-labelledby", "v9BuTabProjects");
      setHiddenState(projectsCard, effTab !== "projects");
      projectsCard.querySelectorAll?.(".v9-bidir-controls")?.forEach?.((ctrl) => setHiddenState(ctrl, false));
    }
  }

  function sync(bundle, actions) {
    if (bundle) lastBundle = bundle;
    if (actions && typeof actions === "object") lastActions = actions;
    const b = bundle || lastBundle || V9.state?.bundle;
    const prefTab = getTab();
    if (V9.state) V9.state.billingTab = prefTab;
    const scoped = Boolean(b?.project_scope), effTab = scoped ? "models" : prefTab;
    const poolCard = document.getElementById("v9BillingDailyPoolCard");
    if (!poolCard) return effTab;
    const host = document.getElementById("v9ClientBillingHost");
    poolCard.classList.add("is-bu-unified");
    const bar = buildUnifiedBar(poolCard);
    const tablist = bar.querySelector(".v9-bu-tabs");
    if (tablist) { tablist.hidden = scoped; if (scoped) tablist.setAttribute("hidden", ""); else tablist.removeAttribute("hidden"); }

    const projectsCard = reconcileProjectsCard(poolCard, host, scoped);
    syncPanelVisibility(poolCard, effTab, projectsCard);
    TABS.forEach((t) => {
      const btn = bar.querySelector(`[data-bu-tab="${t.key}"]`);
      if (!btn) return;
      const active = t.key === effTab;
      btn.setAttribute("aria-selected", active ? "true" : "false");
      btn.setAttribute("tabindex", active ? "0" : "-1");
      btn.classList?.toggle?.("is-active", active);
    });
    if (!host || !host.contains?.(poolCard)) V9.BillingClient?.bindHostEvents?.(poolCard);
    syncMeta(b, effTab);
    return effTab;
  }

  function resizeActiveChart(tabOverride) {
    if (resizeRaf && typeof cancelAnimationFrame === "function") { cancelAnimationFrame(resizeRaf); resizeRaf = 0; }
    const b = lastBundle || V9.state?.bundle;
    const tab = tabOverride || (b?.project_scope ? "models" : getTab());
    const chartId = tab === "projects" ? "v9ProjectCostOverTimeChart" : "v9DailyPoolCostChart";
    const run = () => {
      resizeRaf = 0;
      const chartEl = document.getElementById(chartId);
      if (!chartEl || chartEl.isConnected === false || chartEl.closest?.("[hidden],.is-bu-hidden")) return;
      if (chartEl.clientWidth <= 0 || chartEl.clientHeight <= 0) return;
      try { if (tab === "projects") V9.BillingProjectChart?.resize?.(); else V9.BillingPoolChart?.resize?.(); } catch (_e) {}
      try { window.echarts?.getInstanceByDom?.(chartEl)?.resize?.(); } catch (_e) {}
    };
    if (typeof requestAnimationFrame === "function") {
      let ran = false;
      const id = requestAnimationFrame(() => { ran = true; run(); });
      if (!ran) resizeRaf = id;
    } else run();
  }

  function setTab(nextTab) {
    const t = VALID_TABS.has(normKey(nextTab)) ? normKey(nextTab) : "models";
    if (V9.state) V9.state.billingTab = t;
    lsSet(TAB_KEY, t);
    const b = lastBundle || V9.state?.bundle;
    const effTab = sync(b, lastActions);
    try { if (effTab === "projects") V9.BillingProjectChart?.render?.(b); else V9.BillingPoolChart?.renderDailyPoolCostChart?.(b); } catch (_e) {}
    const poolCard = typeof document !== "undefined" ? document.getElementById("v9BillingDailyPoolCard") : null;
    if (poolCard) syncPanelVisibility(poolCard, effTab, poolCard.querySelector?.("#v9HomeProjectsCard") || null);
    resizeActiveChart(effTab);
    return effTab;
  }

  const init = (b, actions) => sync(b || V9.state?.bundle, actions);
  function reset() {
    if (resizeRaf && typeof cancelAnimationFrame === "function") cancelAnimationFrame(resizeRaf);
    resizeRaf = 0; lastBundle = null; lastActions = null;
    if (typeof document === "undefined") return;
    const metaEl = document.getElementById("v9BillingUnifiedMeta"); if (metaEl) metaEl.textContent = "";
    const poolCard = document.getElementById("v9BillingDailyPoolCard");
    poolCard?.querySelectorAll?.("#v9HomeProjectsCard")?.forEach?.((el) => el.remove?.());
    document.getElementById("v9ClientBillingHost")?.classList?.remove?.("is-bu-hosted");
  }

  const exports = { init, sync, syncMeta, syncPanelVisibility, reset, getTab, setTab, resizeActiveChart, TAB_KEY };
  V9.BillingUnified = exports;
  if (root.V9 && root.V9 !== V9) root.V9.BillingUnified = exports;
})(typeof window !== "undefined" ? window : globalThis);
