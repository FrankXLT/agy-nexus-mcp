/* SPDX-License-Identifier: Apache-2.0 */
/* AGY-Nexus /web/v9 -- Efficiency Map Projects Actions Column */
(() => {
  "use strict";
  const root = typeof window !== "undefined" ? window : globalThis;
  const V9 = (root.AgyV9 = root.AgyV9 || root.V9 || {});
  if (!root.V9) root.V9 = V9;

  const ESC_MAP = { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" };
  const defaultEsc = (s) => (typeof V9.escHtml === "function" ? V9.escHtml(s) : String(s == null ? "" : s).replace(/[&<>"']/g, (c) => ESC_MAP[c]));
  const actionMap = typeof WeakMap !== "undefined" ? new WeakMap() : null;
  const boundTables = typeof WeakSet !== "undefined" ? new WeakSet() : null;

  const headerHtml = () => '<th scope="col" class="v9-col-actions-sticky">Actions</th>';

  function cellHtml(row, escFn) {
    const esc = typeof escFn === "function" ? escFn : defaultEsc;
    const r = row && typeof row === "object" ? row : {};
    const rawKey = typeof r.key === "string" ? r.key.split("::")[0] : r.key;
    const pid = String(r.project_id || r.entityKey || rawKey || "").trim();
    const isOther = Boolean(r.isOther || r.is_other || r.is_rollup || pid === "__other__" || pid === "__other_projects__");
    if (!pid || isOther) return '<td class="v9-col-actions-sticky"></td>';
    const pname = String(r.project_name || r.label || pid).trim() || pid;
    const escPid = esc(pid), escName = esc(pname);
    const canWs = Boolean(
      r.latest_session_id
      || Number(r.active_sessions ?? r.active_sessions_count ?? 0) > 0
      || Number(r.total_sessions || 0) > 0
      || Number(r.runs || 0) > 0
    );
    return '<td class="v9-col-actions-sticky"><div class="v9-proj-act-grp">'
      + `<button type="button" class="v9-proj-act-btn" data-proj-scope-id="${escPid}" aria-label="Scope Analytics to ${escName}" title="Filter Analytics to this project"><svg width="13" height="13" aria-hidden="true"><use href="#fa-chart-line"></use></svg></button>`
      + `<button type="button" class="v9-proj-act-btn" data-proj-ws-id="${escPid}" aria-label="Open ${escName} in Workspace" title="Open project in Workspace"${canWs ? "" : " disabled"}><svg width="13" height="13" aria-hidden="true"><use href="#fa-folder-open"></use></svg></button>`
      + "</div></td>";
  }

  function resolveActions(explicitActions) {
    const exp = explicitActions && typeof explicitActions === "object" ? explicitActions : {};
    const openProjectAnalytics = exp.openProjectAnalytics || exp.onSelectProject || exp.openProjectScope || V9.openProjectAnalytics || V9.openProjectScope;
    const openProjectScope = exp.openProjectScope || V9.openProjectScope;
    const openProjectWorkspace = exp.openProjectWorkspace || exp.onOpenWorkspace || V9.openProjectWorkspace || (typeof openProjectScope === "function" ? (pid) => openProjectScope(pid, "docs") : undefined);
    return Object.assign({}, exp, { openProjectAnalytics, openProjectScope, openProjectWorkspace });
  }

  function triggerBtn(btn, act) {
    if (!btn || !act) return false;
    const scopeId = btn.getAttribute("data-proj-scope-id");
    if (scopeId) {
      const fn = act.openProjectAnalytics || act.openProjectScope;
      if (typeof fn === "function") fn(scopeId);
      return true;
    }
    const wsId = btn.getAttribute("data-proj-ws-id");
    if (wsId) {
      if (btn.disabled) return true;
      const fn = act.openProjectWorkspace;
      if (typeof fn === "function") fn(wsId);
      return true;
    }
    return false;
  }

  function bind(tableEl, explicitActions) {
    if (!tableEl || typeof tableEl.addEventListener !== "function") return;
    const resolved = resolveActions(explicitActions);
    if (actionMap) actionMap.set(tableEl, resolved);
    if (boundTables && boundTables.has(tableEl)) return;
    if (boundTables) boundTables.add(tableEl);
    const getAct = () => (actionMap && actionMap.get(tableEl)) || resolved;
    tableEl.addEventListener("click", (ev) => {
      const btn = ev.target?.closest?.("[data-proj-scope-id], [data-proj-ws-id]");
      if (!btn || !tableEl.contains(btn)) return;
      ev.stopPropagation?.();
      triggerBtn(btn, getAct());
    });
    tableEl.addEventListener("keydown", (ev) => {
      if (ev.key !== "Enter" && ev.key !== " ") return;
      const btn = ev.target?.closest?.("[data-proj-scope-id], [data-proj-ws-id]");
      if (!btn || !tableEl.contains(btn)) return;
      ev.preventDefault?.();
      ev.stopPropagation?.();
      triggerBtn(btn, getAct());
    });
  }

  V9.SpeedActions = { headerHtml, cellHtml, resolveActions, bind };
})();
