#!/usr/bin/env python3
"""
CLI utility to initialize or rotate ag-bridge-mcp runtime secrets and configurable
session / context-window budgets outside the Git repository (~/.config/ag-bridge-mcp/secrets.env).
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import os
import re
import secrets
import sys
from datetime import datetime, timezone
from pathlib import Path


import hmac


def hash_recovery_password(password: str) -> str:
    """Return exact UTF-8 SHA-256 hex digest for the Studio Recovery & Setup Password."""
    return hashlib.sha256(password.encode("utf-8")).hexdigest()


def _derive_praxis_token(path_secret: str) -> str:
    """Derive deterministic 192-bit local agy-praxis-mcp doorway token."""
    return hmac.new(path_secret.encode("utf-8"), b"agy-praxis-mcp-v1", hashlib.sha256).hexdigest()[:48]


def _read_saved_secrets(env_path: Path) -> dict[str, str]:
    """Read existing URL/token fields when --keep-existing-urls is requested."""
    out: dict[str, str] = {}
    if not env_path.is_file():
        return out
    try:
        for raw in env_path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            for key in ("SUBDOMAIN_HASH", "PATH_SECRET", "HOST_BRIDGE_TOKEN", "AG_BRIDGE_DOMAIN", "AG_BRIDGE_PUBLIC_URL"):
                if line.startswith(f"{key}="):
                    out[key] = line.split("=", 1)[1].strip().strip("'\"")
    except Exception:
        pass
    return out


def main() -> None:
    parser = argparse.ArgumentParser(description="Initialize or rotate ag-bridge-mcp secrets and configuration.")
    parser.add_argument(
        "--recovery-password",
        default="",
        help="Optional Studio Recovery & Setup Password (hashed as UTF-8 SHA-256 into AGY_RECOVERY_PASSWORD_HASH; omit for Passkey-only UI)",
    )
    parser.add_argument(
        "--recovery-allowed-ips",
        default="",
        help="Comma-separated CIDRs/IPs allowed to use recovery password login (default: empty = fail-closed Passkey-only UI)",
    )
    parser.add_argument(
        "--trusted-proxies",
        default="",
        help="Comma-separated trusted reverse-proxy CIDRs/IPs for X-Forwarded-For resolution (default: empty)",
    )
    parser.add_argument(
        "--env-file",
        default=str(Path.home() / ".config/ag-bridge-mcp/secrets.env"),
        help="Target secrets file path (default: ~/.config/ag-bridge-mcp/secrets.env)",
    )
    parser.add_argument("--domain", default=os.getenv("AG_BRIDGE_DOMAIN", "example.com"), help="Base domain (default: example.com)")
    parser.add_argument("--ttl", type=int, default=7200, help="Per-chat lease / Studio session TTL in seconds (default: 7200)")
    parser.add_argument("--max-file-chars", type=int, default=15000, help="Max characters returned per file slice (default: 15000)")
    parser.add_argument("--max-diff-chars", type=int, default=15000, help="Max characters returned per git diff page (default: 15000)")
    parser.add_argument("--enforce-modular", default="true", help="Enforce <=500 line modular architecture standard (default: true)")
    parser.add_argument("--keep-existing-urls", action="store_true", help="Retain existing SUBDOMAIN_HASH, PATH_SECRET, and HOST_BRIDGE_TOKEN when rotating config")
    parser.add_argument("--quiet", action="store_true", help="Do not print generated secret tokens to stdout (only print masked confirmation)")
    args = parser.parse_args()

    env_path = Path(args.env_file).expanduser().resolve()
    recovery_password = args.recovery_password or ""
    recovery_allowed_ips = re.sub(r"[\r\n]", "", args.recovery_allowed_ips or "").strip()
    trusted_proxies = re.sub(r"[\r\n]", "", args.trusted_proxies or "").strip()

    if not recovery_password and sys.stdin.isatty():
        recovery_password = getpass.getpass(
            "Enter optional Studio Recovery & Setup Password (leave blank for Passkey-only UI): "
        )
        if recovery_password:
            if recovery_password != getpass.getpass("Confirm Studio Recovery & Setup Password: "):
                sys.exit("Error: Recovery passwords did not match.")
            if not recovery_allowed_ips:
                recovery_allowed_ips = re.sub(
                    r"[\r\n]",
                    "",
                    input("Enter allowed IP/CIDR allowlist for recovery password (leave blank for fail-closed Passkey-only) []: "),
                ).strip()

    if recovery_password.startswith("nxl_"):
        sys.exit("Error: Recovery password cannot start with 'nxl_'.")
    recovery_hash = hash_recovery_password(recovery_password) if recovery_password else ""

    saved = _read_saved_secrets(env_path) if args.keep_existing_urls else {}
    subdomain_hash = saved.get("SUBDOMAIN_HASH") or secrets.token_hex(6)
    path_secret = saved.get("PATH_SECRET") or secrets.token_hex(24)
    host_bridge_token = saved.get("HOST_BRIDGE_TOKEN") or secrets.token_hex(32)
    saved_domain = saved.get("AG_BRIDGE_DOMAIN", "")
    saved_public_url = saved.get("AG_BRIDGE_PUBLIC_URL", "")

    eff_domain = (args.domain if args.domain != "example.com" or not saved_domain else saved_domain).strip()
    if not re.fullmatch(r"[A-Za-z0-9.-]+", eff_domain):
        sys.exit("Error: Invalid --domain (only letters, digits, dots, and hyphens allowed).")
    if saved_public_url and not re.fullmatch(r"https?://[A-Za-z0-9.-]+(?::\d{1,5})?", saved_public_url):
        saved_public_url = ""
    public_url = saved_public_url or (f"https://ag-{subdomain_hash}.{eff_domain}" if eff_domain and eff_domain != "example.com" else "")

    env_path.parent.mkdir(parents=True, exist_ok=True)
    full_url = f"https://ag-{subdomain_hash}.{eff_domain}/{path_secret}/mcp"
    praxis_tok = _derive_praxis_token(path_secret)
    praxis_url = f"http://127.0.0.1:8765/praxis/{praxis_tok}/mcp"

    ts = datetime.now(timezone.utc).isoformat()
    content = (
        f"# ag-bridge-mcp runtime configuration & secrets (v4.9.5)\n"
        f"# Generated: {ts}\n"
        f"# Gemini Connected Apps URL: {full_url}\n\n"
        f"# --- Perimeter, Lease-Only MCP & Studio Recovery Security ---\n"
        f"SUBDOMAIN_HASH={subdomain_hash}\n"
        f"AG_BRIDGE_DOMAIN={eff_domain}\n"
        f"AG_BRIDGE_PUBLIC_URL={public_url}\n"
        f"PATH_SECRET={path_secret}\n"
        f"HOST_BRIDGE_TOKEN={host_bridge_token}\n"
        f"# Studio Recovery & Setup Password (optional, approved-IP gated; external IPs fail-closed to Passkey-only UI)\n"
        f"# Tip: Instead of AGY_RECOVERY_PASSWORD_HASH, you may set plaintext AGY_RECOVERY_PASSWORD= for quick bootstrap.\n"
        f"AGY_RECOVERY_PASSWORD_HASH={recovery_hash}\n"
        f"AGY_RECOVERY_ALLOWED_IPS={recovery_allowed_ips}\n"
        f"AGY_TRUSTED_PROXIES={trusted_proxies}\n"
        f"TTL_SECONDS={args.ttl}\n"
        f"BIND_HOST=0.0.0.0\n"
        f"BIND_PORT=8765\n"
        f"HOST_BRIDGE_BIND_HOST=127.0.0.1\n"
        f"HOST_BRIDGE_BIND_PORT=8098\n\n"
        f"# --- Context Window & Pagination Budgets ---\n"
        f"MAX_FILE_CHARS={args.max_file_chars}\n"
        f"MAX_TOTAL_FILE_CHARS=24000\n"
        f"MAX_FILES_PER_CALL=6\n"
        f"MAX_DIFF_CHARS={args.max_diff_chars}\n"
        f"MAX_TRANSCRIPT_TURNS=10\n\n"
        f"# --- Modular Architecture & File Hygiene Standards ---\n"
        f"ENFORCE_MODULAR_HYGIENE={args.enforce_modular}\n"
        f"TARGET_FILE_LINES=500\n"
        f"HARD_MAX_FILE_LINES=650\n"
    )

    fd = os.open(env_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(content)
    os.chmod(env_path, 0o600)

    if args.quiet:
        print(f"[+] Secrets file initialized at {env_path} (mode 0600)")
        print(f"[+] Subdomain prefix: ag-{subdomain_hash[:4]}...{subdomain_hash[-4:]}.{eff_domain}")
        print(f"[+] Capability path: /{path_secret[:6]}...{path_secret[-4:]}/mcp")
        print(f"[+] Praxis IDE path: /praxis/{praxis_tok[:6]}...{praxis_tok[-4:]}/mcp")
        if recovery_hash:
            print(f"[+] Recovery SHA-256: {recovery_hash[:8]}...{recovery_hash[-6:]}")
        else:
            print("[+] Recovery Password: disabled (Passkey-only UI)")
        return

    recovery_status = f"{recovery_hash[:12]}...{recovery_hash[-8:]}" if recovery_hash else "disabled (Passkey-only UI)"
    allowed_ips_status = recovery_allowed_ips or "none (external IPs fail-closed to Passkey-only)"

    print("\n" + "=" * 70)
    print(" agy-nexus-mcp & agy-praxis-mcp Secrets Initialized ")
    print("=" * 70)
    print(f"[+] Secrets File:    {env_path} (mode: 600)")
    print(f"[+] Subdomain:       ag-{subdomain_hash}.{eff_domain}")
    print(f"[+] Nexus Cloud URL: {full_url}")
    print(f"[+] Praxis LAN URL:  {praxis_url}")
    print(f"[+] Recovery Hash:   {recovery_status}")
    print(f"[+] Recovery IPs:    {allowed_ips_status}")
    print(f"[+] Trusted Proxies: {trusted_proxies or 'none'}")
    print(f"[+] Session TTL:     {args.ttl}s")
    print(f"[+] File Slice Cap:  {args.max_file_chars} chars (line-range pagination enabled)")
    print(f"[+] Diff Page Cap:   {args.max_diff_chars} chars (offset & per-file pagination enabled)")
    print(f"[+] Modular Hygiene: {args.enforce_modular} (<= 500 lines/file target, ceiling 650L)")
    print("=" * 70 + "\n")


if __name__ == "__main__":
    main()
