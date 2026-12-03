---
trigger: glob
globs: "tests/**/*.py"
description: Test suite hygiene, mid-wave targeted pytest vs closeout full sweep, MCP Token Gate, and privacy isolation rules.
---

# Test Suite Rules

1. **Canonical Test Runner**
   - Execute Python tests using `uv run --with pytest --with pytest-asyncio pytest`.

2. **Mid-Wave Targeted vs. Closeout Full Sweep**
   - Run targeted single-file `pytest` commands mid-wave to keep feedback tight.
   - Reserve the full `pytest` regression sweep (plus `ag_bridge.py --self-test` and `python3 -m agy_nexus.tools_praxis --self-test`) for closeout via `flash-auditor`.

3. **MCP Token Gate Parity**
   - Maintain MCP Token Gate schema ceiling and description-budget checks across both servers: **Nexus (15 tools)** and **Praxis (13 tools)**.

4. **Hermetic Fixture Isolation**
   - Use isolated `tmp_path` and `monkeypatch` fixtures for all filesystem, env, and database tests; never read or mutate live user directories or `~/.gemini/` state.

5. **Depersonalized Fixtures**
   - Keep fixtures free of real secrets, tokens, email addresses, private LAN IPs/hostnames, or user-specific `/home/...` paths.

6. **Zero-Skip, Mock Purity & Strict Security Assertion Integrity**
   - Never relax, skip, or weaken existing security assertions across regression tests (`test_v261`, `test_v290`, `test_v323`, `test_v325`, `test_v406`, `test_v407`, `test_v408`, `test_v410`, `test_v470`), and keep mocks strictly scoped without bypassing auth contracts.
   - Retired global Deadbolt passphrase tests must verify `nxl_` per-chat lease contracts (1-chat-to-1-lease isolation, zero auto-minted leases, `nxl_` scrubbing), `LEASE_REQUIRED` rejections, and `403 RECOVERY_IP_NOT_ALLOWED` enforcement for non-allowlisted recovery password attempts.
