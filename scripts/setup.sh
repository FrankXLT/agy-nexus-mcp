#!/usr/bin/env bash
# setup.sh — Cross-Platform Bash Setup Wizard for ag-bridge-mcp (Linux / macOS)
# Generates SUBDOMAIN_HASH, PATH_SECRET, HOST_BRIDGE_TOKEN, optional exact UTF-8
# SHA-256 AGY_RECOVERY_PASSWORD_HASH, AGY_RECOVERY_ALLOWED_IPS, AGY_TRUSTED_PROXIES,
# and configurable session/context-window environment variables with 0600 permissions.

set -euo pipefail

DOMAIN="${AG_BRIDGE_DOMAIN:-example.com}"
ENV_FILE="${HOME}/.config/ag-bridge-mcp/secrets.env"
RECOVERY_PASSWORD=""
RECOVERY_ALLOWED_IPS=""
TRUSTED_PROXIES=""
TTL_SECONDS="7200"
MAX_FILE_CHARS="15000"
MAX_TOTAL_FILE_CHARS="24000"
MAX_FILES_PER_CALL="6"
MAX_DIFF_CHARS="15000"
MAX_TRANSCRIPT_TURNS="10"
ENFORCE_MODULAR_HYGIENE="true"
TARGET_FILE_LINES="500"
HARD_MAX_FILE_LINES="650"
KEEP_URLS="false"
QUIET="false"

usage() {
  cat << 'EOF'
Usage: ./scripts/setup.sh [options]

Options:
  --domain <domain>             Base domain (e.g. yourdomain.com)
  --recovery-password <pw>      Optional Studio Recovery & Setup Password (prompts if omitted; leave empty for Passkey-only UI)
  --recovery-allowed-ips <ips>  Comma-separated CIDRs/IPs allowed for recovery password login (default: empty = fail-closed Passkey-only)
  --trusted-proxies <ips>       Comma-separated trusted reverse-proxy CIDRs/IPs (default: empty)
  --env-file <path>             Output secrets file (default: ~/.config/ag-bridge-mcp/secrets.env)
  --ttl <seconds>               Per-chat lease / Studio session TTL in seconds (default: 7200)
  --max-file-chars <chars>      Max characters returned per file slice (default: 15000)
  --max-diff-chars <chars>      Max characters returned per git diff page (default: 15000)
  --enforce-modular <bool>      Enforce <=500 line modular architecture rule (default: true)
  --keep-existing-urls          Keep existing SUBDOMAIN_HASH, PATH_SECRET, and HOST_BRIDGE_TOKEN when rotating config
  --quiet                       Print masked confirmation only
  -h, --help                    Show this help message
EOF
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --domain) DOMAIN="$2"; shift 2 ;;
    --recovery-password) RECOVERY_PASSWORD="$2"; shift 2 ;;
    --recovery-allowed-ips) RECOVERY_ALLOWED_IPS="$2"; shift 2 ;;
    --trusted-proxies) TRUSTED_PROXIES="$2"; shift 2 ;;
    --env-file) ENV_FILE="$2"; shift 2 ;;
    --ttl) TTL_SECONDS="$2"; shift 2 ;;
    --max-file-chars) MAX_FILE_CHARS="$2"; shift 2 ;;
    --max-diff-chars) MAX_DIFF_CHARS="$2"; shift 2 ;;
    --enforce-modular) ENFORCE_MODULAR_HYGIENE="$2"; shift 2 ;;
    --keep-existing-urls) KEEP_URLS="true"; shift ;;
    --quiet) QUIET="true"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; usage; exit 1 ;;
  esac
done

if [[ -z "${RECOVERY_PASSWORD}" && -t 0 ]]; then
  if [[ "${DOMAIN}" == "example.com" ]]; then
    read -r -p "Enter your base domain [example.com]: " INPUT_DOMAIN
    DOMAIN="${INPUT_DOMAIN:-example.com}"
  fi
  read -r -s -p "Enter optional Studio Recovery & Setup Password (leave blank for Passkey-only UI): " RECOVERY_PASSWORD
  echo ""
  if [[ -n "${RECOVERY_PASSWORD}" ]]; then
    read -r -s -p "Confirm Studio Recovery & Setup Password: " CONFIRM_PASS
    echo ""
    if [[ "${RECOVERY_PASSWORD}" != "${CONFIRM_PASS}" ]]; then
      echo "Error: Recovery passwords did not match." >&2
      exit 1
    fi
    if [[ -z "${RECOVERY_ALLOWED_IPS}" ]]; then
      read -r -p "Allowed IP/CIDR allowlist for recovery password (leave blank for fail-closed Passkey-only) []: " RECOVERY_ALLOWED_IPS
    fi
  fi
  read -r -p "Session / per-chat lease duration in seconds [${TTL_SECONDS}]: " INPUT_TTL
  TTL_SECONDS="${INPUT_TTL:-$TTL_SECONDS}"
fi

if [[ ! "${DOMAIN}" =~ ^[A-Za-z0-9.-]+$ ]]; then
  echo "Error: Invalid domain '${DOMAIN}' (only letters, digits, dots, and hyphens allowed)." >&2
  exit 1
fi

if [[ "${RECOVERY_PASSWORD}" == nxl_* ]]; then
  echo "Error: Recovery password cannot start with 'nxl_'." >&2
  exit 1
fi

RECOVERY_ALLOWED_IPS="$(printf '%s' "${RECOVERY_ALLOWED_IPS}" | tr -d '\r\n' | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')"
TRUSTED_PROXIES="$(printf '%s' "${TRUSTED_PROXIES}" | tr -d '\r\n' | sed 's/^[[:space:]]*//;s/[[:space:]]*$//')"

# Exact UTF-8 SHA-256 hex digest (no normalization) when recovery password is provided
RECOVERY_PASSWORD_HASH=""
if [[ -n "${RECOVERY_PASSWORD}" ]]; then
  if command -v sha256sum >/dev/null 2>&1; then
    RECOVERY_PASSWORD_HASH="$(printf '%s' "${RECOVERY_PASSWORD}" | sha256sum | awk '{print $1}')"
  elif command -v shasum >/dev/null 2>&1; then
    RECOVERY_PASSWORD_HASH="$(printf '%s' "${RECOVERY_PASSWORD}" | shasum -a 256 | awk '{print $1}')"
  else
    RECOVERY_PASSWORD_HASH="$(printf '%s' "${RECOVERY_PASSWORD}" | openssl dgst -sha256 | awk '{print $NF}')"
  fi
fi

gen_hex() {
  local bytes="$1"
  if command -v openssl >/dev/null 2>&1; then
    openssl rand -hex "${bytes}"
  else
    od -An -N "${bytes}" -tx1 /dev/urandom | tr -d ' \n'
  fi
}

SUBDOMAIN_HASH=""
PATH_SECRET=""
HOST_BRIDGE_TOKEN=""
if [[ "${KEEP_URLS}" == "true" && -f "${ENV_FILE}" ]]; then
  SUBDOMAIN_HASH="$(grep -E '^SUBDOMAIN_HASH=' "${ENV_FILE}" | head -n1 | cut -d= -f2- | tr -d "'\" " || true)"
  PATH_SECRET="$(grep -E '^PATH_SECRET=' "${ENV_FILE}" | head -n1 | cut -d= -f2- | tr -d "'\" " || true)"
  HOST_BRIDGE_TOKEN="$(grep -E '^HOST_BRIDGE_TOKEN=' "${ENV_FILE}" | head -n1 | cut -d= -f2- | tr -d "'\" " || true)"
fi

[[ -z "${SUBDOMAIN_HASH}" ]] && SUBDOMAIN_HASH="$(gen_hex 6)"
[[ -z "${PATH_SECRET}" ]] && PATH_SECRET="$(gen_hex 24)"
[[ -z "${HOST_BRIDGE_TOKEN}" ]] && HOST_BRIDGE_TOKEN="$(gen_hex 32)"

mkdir -p "$(dirname "${ENV_FILE}")"
FULL_URL="https://ag-${SUBDOMAIN_HASH}.${DOMAIN}/${PATH_SECRET}/mcp"
PUBLIC_URL=""
if [[ "${DOMAIN}" != "example.com" ]]; then
  PUBLIC_URL="https://ag-${SUBDOMAIN_HASH}.${DOMAIN}"
fi
TS_UTC="$(date -u +"%Y-%m-%dT%H:%M:%SZ")"

(
  umask 077
  cat > "${ENV_FILE}" << EOF
# ag-bridge-mcp runtime configuration & secrets (v4.9.4)
# Generated: ${TS_UTC}
# Gemini Connected Apps URL: ${FULL_URL}

# --- Perimeter, Lease-Only MCP & Studio Recovery Security ---
SUBDOMAIN_HASH=${SUBDOMAIN_HASH}
AG_BRIDGE_DOMAIN=${DOMAIN}
AG_BRIDGE_PUBLIC_URL=${PUBLIC_URL}
PATH_SECRET=${PATH_SECRET}
HOST_BRIDGE_TOKEN=${HOST_BRIDGE_TOKEN}
# Studio Recovery & Setup Password (optional, approved-IP gated; external IPs fail-closed to Passkey-only UI)
# Tip: Instead of AGY_RECOVERY_PASSWORD_HASH, you may set plaintext AGY_RECOVERY_PASSWORD= for quick bootstrap.
AGY_RECOVERY_PASSWORD_HASH=${RECOVERY_PASSWORD_HASH}
AGY_RECOVERY_ALLOWED_IPS=${RECOVERY_ALLOWED_IPS}
AGY_TRUSTED_PROXIES=${TRUSTED_PROXIES}
TTL_SECONDS=${TTL_SECONDS}
BIND_HOST=0.0.0.0
BIND_PORT=8765
HOST_BRIDGE_BIND_HOST=127.0.0.1
HOST_BRIDGE_BIND_PORT=8098

# --- Context Window & Pagination Budgets ---
MAX_FILE_CHARS=${MAX_FILE_CHARS}
MAX_TOTAL_FILE_CHARS=${MAX_TOTAL_FILE_CHARS}
MAX_FILES_PER_CALL=${MAX_FILES_PER_CALL}
MAX_DIFF_CHARS=${MAX_DIFF_CHARS}
MAX_TRANSCRIPT_TURNS=${MAX_TRANSCRIPT_TURNS}

# --- Modular Architecture & File Hygiene Standards ---
ENFORCE_MODULAR_HYGIENE=${ENFORCE_MODULAR_HYGIENE}
TARGET_FILE_LINES=${TARGET_FILE_LINES}
HARD_MAX_FILE_LINES=${HARD_MAX_FILE_LINES}
EOF
)

chmod 600 "${ENV_FILE}"

if [[ "${QUIET}" == "true" ]]; then
  echo "[+] Secrets initialized at ${ENV_FILE} (mode 0600)"
  if [[ -n "${RECOVERY_PASSWORD_HASH}" ]]; then
    echo "[+] Recovery SHA-256: ${RECOVERY_PASSWORD_HASH:0:8}...${RECOVERY_PASSWORD_HASH: -6}"
  else
    echo "[+] Recovery Password: disabled (Passkey-only UI)"
  fi
  exit 0
fi

echo ""
echo "======================================================================"
echo " ag-bridge-mcp Configuration & Secrets Initialized "
echo "======================================================================"
echo "[+] Secrets File:      ${ENV_FILE} (chmod 600)"
echo "[+] Subdomain Host:    ag-${SUBDOMAIN_HASH}.${DOMAIN}"
echo "[+] Gemini MCP URL:    ${FULL_URL}"
if [[ -n "${RECOVERY_PASSWORD_HASH}" ]]; then
  echo "[+] Recovery SHA-256:  ${RECOVERY_PASSWORD_HASH:0:12}...${RECOVERY_PASSWORD_HASH: -8}"
else
  echo "[+] Recovery Password: disabled (Passkey-only UI)"
fi
echo "[+] Recovery IPs:      ${RECOVERY_ALLOWED_IPS:-none (external IPs fail-closed to Passkey-only)}"
echo "[+] Trusted Proxies:   ${TRUSTED_PROXIES:-none}"
echo "[+] Session TTL:       ${TTL_SECONDS}s"
echo "[+] File Slice Cap:    ${MAX_FILE_CHARS} chars/file (line-range pagination enabled)"
echo "[+] Diff Page Cap:     ${MAX_DIFF_CHARS} chars/page (offset & per-file pagination enabled)"
echo "[+] Modular Hygiene:   ${ENFORCE_MODULAR_HYGIENE} (<= ${TARGET_FILE_LINES} lines/file target)"
echo "======================================================================"
echo "Next Steps:"
echo "  1. Route DNS / Proxy:  ag-${SUBDOMAIN_HASH}.${DOMAIN} -> http://<host>:8765"
echo "  2. Start Container:    docker compose --env-file ${ENV_FILE} up -d"
echo "  3. In Google Gemini Connected Apps, add Custom MCP URL:"
echo "     ${FULL_URL}"
echo "======================================================================"
