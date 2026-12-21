#!/usr/bin/env python3
"""tests/test_v520_wave3_ui.py — v5.2.0 Wave 3 Mobile Row 2 CSS & Demo Project Slug Deep-Link Contracts."""
from __future__ import annotations

from pathlib import Path
import re
import sys

TESTS_DIR = Path(__file__).resolve().parent
if str(TESTS_DIR) not in sys.path:
    sys.path.insert(0, str(TESTS_DIR))

from test_v520_cockpit_ui import V9_DIR, WAVE2_VM_FILES, _run_cockpit_vm  # noqa: E402


def _extract_media_block(css_text: str, media_header: str) -> str:
    """Return the CSS body inside a given @media (...) { ... } block using brace balancing."""
    start = css_text.find(media_header)
    assert start != -1, f"Missing {media_header}"
    brace_open = css_text.find("{", start)
    assert brace_open != -1
    depth = 0
    for idx in range(brace_open, len(css_text)):
        ch = css_text[idx]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return css_text[brace_open + 1 : idx]
    raise AssertionError(f"Unclosed {media_header} block")


def test_v520_wave3_mobile_row2_spacing_css() -> None:
    """Verify Wave 3 mobile Row 2 wrapping, shrinkable controls, unclipped period text, and <=500L/0-!important."""
    css_path = V9_DIR / "v9_cockpit.css"
    css_text = css_path.read_text(encoding="utf-8")
    assert "!important" not in css_text
    assert len(css_text.splitlines()) <= 500

    m679 = _extract_media_block(css_text, "@media (max-width: 679px)")
    row2_bar = re.search(r"#v9Row2Bar\.v9-row2-bar:not\(\.hidden\):not\(\[hidden\]\)\s*\{([^}]*)\}", m679)
    assert row2_bar and "max-block-size: none" in row2_bar.group(1) and "block-size: auto" in row2_bar.group(1)

    row2_right = re.search(r"#v9Row2Right\.v9-row2-right\s*\{([^}]*)\}", m679)
    assert row2_right
    for prop in ("min-inline-size: 0", "flex-wrap: wrap", "row-gap: 4px", "column-gap: 5px"):
        assert prop in row2_right.group(1), f"Missing {prop} in #v9Row2Right.v9-row2-right"

    shrink_rule = re.search(
        r"#v9Row2Right \.v9-analytics-bar-grp,\s*#v9Row2Right \.v9-period-wrap,\s*#v9Row2Right \.v9-period-stepper,\s*"
        r"#v9Row2Right \.va-tb-group \.v9-period-trigger\s*\{([^}]*)\}",
        m679,
    )
    assert shrink_rule and "min-inline-size: 0" in shrink_rule.group(1)

    trig_679 = re.search(r"#v9Row2Right \.va-tb-group \.v9-period-trigger\s*\{([^}]*max-inline-size:\s*none[^}]*)\}", m679)
    assert trig_679, "Expected unclipped .v9-period-trigger with max-inline-size: none in @media (max-width: 679px)"

    trig_txt_679 = re.search(r"#v9Row2Right \.v9-period-trigger-txt\s*\{([^}]*)\}", m679)
    assert trig_txt_679
    for prop in ("max-inline-size: none", "white-space: nowrap"):
        assert prop in trig_txt_679.group(1), f"Missing {prop} in 679px .v9-period-trigger-txt"

    m430 = _extract_media_block(css_text, "@media (max-width: 430px)")
    for block_name, block_css in (("@media (max-width: 679px)", m679), ("@media (max-width: 430px)", m430)):
        for clipped in ("max-inline-size: 84px", "max-inline-size: 78px", "max-inline-size: 116px", "max-inline-size: 106px"):
            assert clipped not in block_css, f"Unexpected clipped rule {clipped} in {block_name}"


def test_v520_wave3_demo_project_slug_deeplink(tmp_path: Path) -> None:
    """Verify ?project=agy-nexus-mcp (and mixed case) resolves canonical UUID, Row 1/Row 2 chrome, and Docs bucket."""
    body = r"""
(async () => {
  const canonicalId = "f1378431-5b09-4545-a48c-ac5c67c04fd3";
  const bLower = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0, "agy-nexus-mcp");
  const bMixed = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0, "AGY-NEXUS-MCP");
  V9.state.bundle = bLower;
  V9.state.soloProject = "agy-nexus-mcp";
  V9.state.selectedProjectId = "agy-nexus-mcp";
  const chrome = V9.CockpitNav.syncChrome({ view: "analytics" });
  const pickerLabel = elems.v9ProjectPickerText.textContent;
  const repoLink = elems.v9Row2RepoLink;
  const repoInfo = {
    hidden: Boolean(repoLink.hidden || repoLink.classList.contains("hidden")),
    href: repoLink.getAttribute("href") || "",
    provider: repoLink.getAttribute("data-provider") || "",
    text: repoLink.textContent.trim(),
  };
  const badgeCounts = {
    handoffs: elems.v9BadgeHandoffs.getAttribute("data-count"),
    handoffsHidden: elems.v9BadgeHandoffs.classList.contains("hidden"),
    relays: elems.v9BadgeRelays.getAttribute("data-count"),
    relaysHidden: elems.v9BadgeRelays.classList.contains("hidden"),
    docs: elems.v9BadgeDocs.getAttribute("data-count"),
    docsHidden: elems.v9BadgeDocs.classList.contains("hidden"),
  };
  V9.state.cockpitView = "docs";
  await V9.Workspace.initWorkspace(false);
  const bucketCid = V9.state.bucket?.conversation_id || "";
  const hasDocHtml = Boolean(elems.v9DocContent.innerHTML.trim());
  const bQuiet = V9.DemoAdapter.getDemoStatsBundle("month", "to_date", 0, "quiet-ui-skills");
  const quietNotesWithStub = {
    ...(V9.state.notesData || {}),
    project_statuses: [
      { project_id: "demo-proj-quiet-ui-skills", slug: "quiet-ui-skills", project_name: "Quiet UI Skills", unread_relays: 2 },
      ...((V9.state.notesData && Array.isArray(V9.state.notesData.project_statuses)) ? V9.state.notesData.project_statuses : []),
    ],
  };
  const quietWsTree = V9.state.wsTree ? JSON.parse(JSON.stringify(V9.state.wsTree)) : { projects: [] };
  const qProj = (quietWsTree.projects || []).find((p) => p.slug === "quiet-ui-skills");
  if (qProj) qProj.capture_count = Math.max(Number(qProj.capture_count || 0), 3);
  else (quietWsTree.projects = quietWsTree.projects || []).push({ project_id: "696506de-5df1-41da-9b5c-03c2e1b9128c", slug: "quiet-ui-skills", project_name: "Quiet UI Skills", capture_count: 3, sessions: [] });
  V9.state.bundle = bQuiet;
  V9.state.wsTree = quietWsTree;
  V9.state.notesData = quietNotesWithStub;
  V9.state.soloProject = "quiet-ui-skills";
  V9.state.selectedProjectId = "quiet-ui-skills";
  const quietChrome = V9.CockpitNav.syncChrome({ view: "analytics" });
  const quietDirectCounts = V9.CockpitNav.computeBadgeCounts(bQuiet, quietWsTree, quietNotesWithStub, "quiet-ui-skills");
  const quietRepoInfo = {
    hidden: Boolean(repoLink.hidden || repoLink.classList.contains("hidden")),
    href: repoLink.getAttribute("href") || "",
    provider: repoLink.getAttribute("data-provider") || "",
  };
  console.log(JSON.stringify({
    canonicalId,
    lowerScopePid: bLower?.project_scope?.project_id || "",
    lowerBillPid: bLower?.project_billing?.project_id || "",
    mixedScopePid: bMixed?.project_scope?.project_id || "",
    mixedBillPid: bMixed?.project_billing?.project_id || "",
    pickerLabel,
    chrome,
    repoInfo,
    badgeCounts,
    bucketCid,
    hasDocHtml,
    quietScopePid: bQuiet?.project_scope?.project_id || "",
    quietChrome,
    quietDirectCounts,
    quietRepoInfo,
    quietPickerLabel: elems.v9ProjectPickerText.textContent,
  }));
})();
"""
    out = _run_cockpit_vm(tmp_path, "v520_wave3_slug_deeplink.cjs", body, extra_files=WAVE2_VM_FILES)
    cid = "f1378431-5b09-4545-a48c-ac5c67c04fd3"
    assert out["lowerScopePid"] == cid and out["lowerBillPid"] == cid
    assert out["mixedScopePid"] == cid and out["mixedBillPid"] == cid
    assert out["pickerLabel"] == "AGY Nexus MCP"
    assert out["chrome"]["scoped"] is True
    assert not out["repoInfo"]["hidden"] and out["repoInfo"]["provider"] == "github"
    assert "agy-nexus-mcp" in out["repoInfo"]["href"].lower()
    assert out["badgeCounts"]["docsHidden"] is False and int(out["badgeCounts"]["docs"]) > 0
    assert (not out["badgeCounts"]["handoffsHidden"]) or (not out["badgeCounts"]["relaysHidden"])
    assert out["bucketCid"] and out["hasDocHtml"]
    q_cid = "696506de-5df1-41da-9b5c-03c2e1b9128c"
    assert out["quietScopePid"] == q_cid
    assert out["quietChrome"]["scoped"] is True
    assert out["quietChrome"]["project_id"] == q_cid
    assert not out["quietChrome"]["project_id"].startswith("demo-proj-")
    assert out["quietChrome"]["counts"]["docs"] > 0
    assert out["quietDirectCounts"]["docs"] > 0
    assert out["quietPickerLabel"] == "Quiet UI Skills"
    assert not out["quietRepoInfo"]["hidden"] and out["quietRepoInfo"]["provider"] == "github"
    assert "quiet-ui-skills" in out["quietRepoInfo"]["href"].lower()

