---
trigger: glob
globs: "src/**/*.py, host_bridge/**/*.py, scripts/**/*.py"
description: Python backend & host bridge modular size, Lease-Only/LAN isolation, 0600 atomic state, wire budget, and single-symbol AST read rules.
---

# Python Backend & Host Bridge Rules

1. **Modular Size Budget (`<= 500L` Target, `650L` Ceiling, Functions `<= 100L`)**
   - Keep cohesive Python modules in `src/agy_nexus/`, `host_bridge/`, and `scripts/` `<= 500` lines (`650` lines hard split ceiling) and functions/methods `<= 100` lines.
   - Never add new `ag_bridge_*.py` modules or temporary files to the repository root.

2. **Single-Symbol AST Reads First**
   - Before reading full source files, use `ast_slicer` or `polyglot_outline(..., symbol=...)` (alongside `polyglot_map` / `polyglot_search`) to inspect targeted `Lstart-Lend` spans and signatures.

3. **Lease-Only MCP Gate, `nxl_` Scrubbing & Zero-Trust LAN/IP Isolation**
   - Every private `agy-nexus-mcp` tool that reads or mutates session/workspace state must enforce `lease_policy.require_mcp_lease(...)` with an explicit per-chat `nxl_` `lease_token` (rejecting passphrases with `LEASE_REQUIRED`, never auto-minting leases in `send_handoff_and_resume`), and scrub serialized responses/state with `hygiene.scrub_nxl_tokens`.
   - Studio recovery password authentication must gate on `recovery_auth.is_password_login_allowed` (`AGY_RECOVERY_PASSWORD*` + `AGY_RECOVERY_ALLOWED_IPS`, returning `403 RECOVERY_IP_NOT_ALLOWED` off-allowlist so external logins stay Passkey-only).
   - The local `/praxis/{PRAXIS_MCP_TOKEN}/mcp` (and legacy `/polyglot/`) doorway must verify tokens in constant time (`hmac.compare_digest`) and reject (`403`) reverse-proxy headers, browser `Origin` headers, public `Host` domains, or non-private client IPs.

4. **`0600` Atomic State & Path-Traversal Guards**
   - Canonicalize resolved file, archive, and repo paths via `Path.resolve()`, verify `.is_relative_to(...)`, and filter with `is_sensitive_filename()`.
   - Persist runtime indexes, scratch patches, and status files with `0600` permissions (`0700` dirs) under `fcntl.flock` atomic locks.

5. **Wire Budget (`< 20 KB`)**
   - Enforce `within_wire_budget` / `compact_payload_to_wire_budget` (`<= 18.5 KB` inner / `<= 19.8 KB` escaped outer) across all MCP tool responses.

6. **Non-Blocking `asyncio` Execution**
   - Never run blocking synchronous file, SQLite, or subprocess I/O directly on the `asyncio` event loop; offload via `anyio.to_thread.run_sync`.

7. **Depersonalization & Zero Hardcoded Secrets**
   - Never commit hardcoded tokens, hashes, API keys, private LAN hostnames/IPs, real domains, or user-specific home paths (`/home/...`); load runtime secrets exclusively from `AG_BRIDGE_ENV_FILE`.
