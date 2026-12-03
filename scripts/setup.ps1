<#
.SYNOPSIS
    Cross-Platform PowerShell Setup Wizard for ag-bridge-mcp (Windows / PowerShell 7+)
.DESCRIPTION
    Generates SUBDOMAIN_HASH, PATH_SECRET, HOST_BRIDGE_TOKEN, optional exact UTF-8
    SHA-256 AGY_RECOVERY_PASSWORD_HASH, AGY_RECOVERY_ALLOWED_IPS, AGY_TRUSTED_PROXIES,
    and configurable session/context-window environment variables.
#>
param(
    [string]$Domain = "example.com",
    [string]$RecoveryPassword = "",
    [string]$RecoveryAllowedIps = "",
    [string]$TrustedProxies = "",
    [string]$EnvFile = "$HOME/.config/ag-bridge-mcp/secrets.env",
    [int]$TtlSeconds = 7200,
    [int]$MaxFileChars = 15000,
    [int]$MaxTotalFileChars = 24000,
    [int]$MaxFilesPerCall = 6,
    [int]$MaxDiffChars = 15000,
    [int]$MaxTranscriptTurns = 10,
    [bool]$EnforceModular = $true,
    [int]$TargetFileLines = 500,
    [int]$HardMaxFileLines = 650,
    [switch]$KeepExistingUrls,
    [switch]$Quiet
)

$ErrorActionPreference = "Stop"

function ConvertFrom-SecureStringPlain([Security.SecureString]$Sec) {
    $bstr = [Runtime.InteropServices.Marshal]::SecureStringToBSTR($Sec)
    try {
        return [Runtime.InteropServices.Marshal]::PtrToStringAuto($bstr)
    } finally {
        [Runtime.InteropServices.Marshal]::ZeroFreeBSTR($bstr)
    }
}

if ([string]::IsNullOrEmpty($RecoveryPassword) -and -not [Console]::IsInputRedirected) {
    if ($Domain -eq "example.com") {
        $inputDomain = Read-Host "Enter your base domain [example.com]"
        if (-not [string]::IsNullOrWhiteSpace($inputDomain)) { $Domain = $inputDomain.Trim() }
    }
    $secPass = Read-Host "Enter optional Studio Recovery & Setup Password (leave blank for Passkey-only UI)" -AsSecureString
    $RecoveryPassword = ConvertFrom-SecureStringPlain $secPass
    if (-not [string]::IsNullOrEmpty($RecoveryPassword)) {
        $secConfirm = Read-Host "Confirm Studio Recovery & Setup Password" -AsSecureString
        $ConfirmPlain = ConvertFrom-SecureStringPlain $secConfirm
        if ($RecoveryPassword -cne $ConfirmPlain) {
            Write-Error "Recovery passwords did not match."
            exit 1
        }
        if ([string]::IsNullOrWhiteSpace($RecoveryAllowedIps)) {
            $RecoveryAllowedIps = Read-Host "Allowed IP/CIDR allowlist for recovery password (leave blank for fail-closed Passkey-only) []"
        }
    }
}

if ($Domain -notmatch '^[A-Za-z0-9.-]+$') {
    Write-Error "Invalid Domain '$Domain' (only letters, digits, dots, and hyphens allowed)."
    exit 1
}

if ($RecoveryPassword.StartsWith("nxl_")) {
    Write-Error "Recovery password cannot start with 'nxl_'."
    exit 1
}

$RecoveryAllowedIps = ($RecoveryAllowedIps -replace '[\r\n]', '').Trim()
$TrustedProxies = ($TrustedProxies -replace '[\r\n]', '').Trim()

# Exact UTF-8 SHA-256 hex digest (no normalization) when recovery password is provided
$RecoveryPasswordHash = ""
if (-not [string]::IsNullOrEmpty($RecoveryPassword)) {
    $sha256 = [System.Security.Cryptography.SHA256]::Create()
    try {
        $hashBytes = $sha256.ComputeHash([System.Text.Encoding]::UTF8.GetBytes($RecoveryPassword))
        $RecoveryPasswordHash = ($hashBytes | ForEach-Object { $_.ToString("x2") }) -join ""
    } finally {
        $sha256.Dispose()
    }
}

function New-RandomHex([int]$ByteCount) {
    $bytes = New-Object byte[] $ByteCount
    [System.Security.Cryptography.RandomNumberGenerator]::Fill($bytes)
    return ($bytes | ForEach-Object { $_.ToString("x2") }) -join ""
}

$SubdomainHash = ""
$PathSecret = ""
$HostBridgeToken = ""
if ($KeepExistingUrls -and (Test-Path $EnvFile)) {
    foreach ($line in Get-Content $EnvFile) {
        if ($line -match '^SUBDOMAIN_HASH=(.+)$') { $SubdomainHash = $Matches[1].Trim("'"" ") }
        if ($line -match '^PATH_SECRET=(.+)$') { $PathSecret = $Matches[1].Trim("'"" ") }
        if ($line -match '^HOST_BRIDGE_TOKEN=(.+)$') { $HostBridgeToken = $Matches[1].Trim("'"" ") }
    }
}
if ([string]::IsNullOrEmpty($SubdomainHash)) { $SubdomainHash = New-RandomHex 6 }
if ([string]::IsNullOrEmpty($PathSecret)) { $PathSecret = New-RandomHex 24 }
if ([string]::IsNullOrEmpty($HostBridgeToken)) { $HostBridgeToken = New-RandomHex 32 }

$parentDir = Split-Path -Parent $EnvFile
if (-not (Test-Path $parentDir)) { New-Item -ItemType Directory -Path $parentDir -Force | Out-Null }

$FullUrl = "https://ag-$SubdomainHash.$Domain/$PathSecret/mcp"
$PublicUrl = if ($Domain -ne "example.com") { "https://ag-$SubdomainHash.$Domain" } else { "" }
$TsUtc = (Get-Date).ToUniversalTime().ToString("yyyy-MM-ddTHH:mm:ssZ")
$EnforceStr = if ($EnforceModular) { "true" } else { "false" }

$Content = @"
# ag-bridge-mcp runtime configuration & secrets (v4.9.3)
# Generated: $TsUtc
# Gemini Connected Apps URL: $FullUrl

# --- Perimeter, Lease-Only MCP & Studio Recovery Security ---
SUBDOMAIN_HASH=$SubdomainHash
AG_BRIDGE_DOMAIN=$Domain
AG_BRIDGE_PUBLIC_URL=$PublicUrl
PATH_SECRET=$PathSecret
HOST_BRIDGE_TOKEN=$HostBridgeToken
# Studio Recovery & Setup Password (optional, approved-IP gated; external IPs fail-closed to Passkey-only UI)
# Tip: Instead of AGY_RECOVERY_PASSWORD_HASH, you may set plaintext AGY_RECOVERY_PASSWORD= for quick bootstrap.
AGY_RECOVERY_PASSWORD_HASH=$RecoveryPasswordHash
AGY_RECOVERY_ALLOWED_IPS=$RecoveryAllowedIps
AGY_TRUSTED_PROXIES=$TrustedProxies
TTL_SECONDS=$TtlSeconds
BIND_HOST=0.0.0.0
BIND_PORT=8765
HOST_BRIDGE_BIND_HOST=127.0.0.1
HOST_BRIDGE_BIND_PORT=8098

# --- Context Window & Pagination Budgets ---
MAX_FILE_CHARS=$MaxFileChars
MAX_TOTAL_FILE_CHARS=$MaxTotalFileChars
MAX_FILES_PER_CALL=$MaxFilesPerCall
MAX_DIFF_CHARS=$MaxDiffChars
MAX_TRANSCRIPT_TURNS=$MaxTranscriptTurns

# --- Modular Architecture & File Hygiene Standards ---
ENFORCE_MODULAR_HYGIENE=$EnforceStr
TARGET_FILE_LINES=$TargetFileLines
HARD_MAX_FILE_LINES=$HardMaxFileLines
"@

if (-not (Test-Path $EnvFile)) { New-Item -ItemType File -Path $EnvFile -Force | Out-Null }
if ($IsLinux -or $IsMacOS) { chmod 600 $EnvFile } else { icacls $EnvFile /inheritance:r /grant:r "$($env:USERNAME):(R,W)" | Out-Null }
Set-Content -Path $EnvFile -Value $Content -Encoding UTF8
if ($IsLinux -or $IsMacOS) { chmod 600 $EnvFile }

if (-not $Quiet) {
    $RecoveryDisplay = if ($RecoveryPasswordHash) { "$($RecoveryPasswordHash.Substring(0,12))...$($RecoveryPasswordHash.Substring($RecoveryPasswordHash.Length-8))" } else { "disabled (Passkey-only UI)" }
    $AllowedIpsDisplay = if (-not [string]::IsNullOrWhiteSpace($RecoveryAllowedIps)) { $RecoveryAllowedIps } else { "none (external IPs fail-closed to Passkey-only)" }
    $ProxiesDisplay = if (-not [string]::IsNullOrWhiteSpace($TrustedProxies)) { $TrustedProxies } else { "none" }

    Write-Host ""
    Write-Host "======================================================================"
    Write-Host " ag-bridge-mcp Configuration & Secrets Initialized "
    Write-Host "======================================================================"
    Write-Host "[+] Secrets File:      $EnvFile"
    Write-Host "[+] Subdomain Host:    ag-$SubdomainHash.$Domain"
    Write-Host "[+] Gemini MCP URL:    $FullUrl"
    Write-Host "[+] Recovery SHA-256:  $RecoveryDisplay"
    Write-Host "[+] Recovery IPs:      $AllowedIpsDisplay"
    Write-Host "[+] Trusted Proxies:   $ProxiesDisplay"
    Write-Host "[+] Session TTL:       ${TtlSeconds}s"
    Write-Host "[+] File Slice Cap:    ${MaxFileChars} chars/file (line-range pagination enabled)"
    Write-Host "[+] Diff Page Cap:     ${MaxDiffChars} chars/page (offset & per-file pagination enabled)"
    Write-Host "[+] Modular Hygiene:   $EnforceStr (<= $TargetFileLines lines/file target)"
    Write-Host "======================================================================"
}
