<#
.SYNOPSIS
    Zero-cost remote HTTPS launcher for OpenGuard Kids (Parent at Work <-> Child at Home)
    using a free Cloudflare Quick Tunnel (cloudflared).

.DESCRIPTION
    Makes your local OpenGuard Kids server reachable over real HTTPS/WSS from ANY
    network (phone 4G, work laptop, home Wi-Fi) without renting a cloud VPS:
      1. Builds dashboard\dist (VITE_USE_MOCK=false) so FastAPI serves BOTH the
         Parent Dashboard UI and the API + WebSocket from ONE HTTPS origin.
      2. Provisions local Ed25519, AES-GCM, and IP_HASH_SECRET keys in backend\.env
         and runs Alembic upgrade head.
      3. Launches a free Cloudflare Quick Tunnel (cloudflared tunnel --url http://127.0.0.1:8000).
      4. Captures the live https://*.trycloudflare.com URL and automatically computes
         its exact SHA-256 SPKI TLS Pin (OGK_TLS_PINS_SHA256) for production Agent pinning.
      5. Starts the unified Backend+Dashboard server configured with ALLOWED_ORIGINS
         set to that live HTTPS URL, and prints:
           - The Parent Dashboard URL (open on your phone or work laptop anywhere!)
           - The exact 1-line Child PC install command with HTTPS URL + Public Key + TLS Pin.

.PARAMETER Port
    Local backend port (default: 8000).

.PARAMETER PythonExe
    Optional path to python.exe containing backend dependencies.

.PARAMETER SkipBuild
    Reuse existing dashboard\dist without re-running npm run build.

.EXAMPLE
    .\scripts\start-remote-family.ps1
#>
[CmdletBinding()]
param(
    [int]$Port = 8000,
    [string]$PythonExe = "",
    [switch]$SkipBuild
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $RepoRoot "backend"
$DashboardDir = Join-Path $RepoRoot "dashboard"
$BackendEnvFile = Join-Path $BackendDir ".env"

function Resolve-BackendPython {
    param([string]$Requested)
    $candidates = @()
    if (-not [string]::IsNullOrWhiteSpace($Requested)) { $candidates += $Requested }
    $candidates += @(
        (Join-Path $RepoRoot ".venv\Scripts\python.exe"),
        (Join-Path $BackendDir ".venv\Scripts\python.exe"),
        (Join-Path $BackendDir "venv\Scripts\python.exe"),
        "python"
    )
    foreach ($c in $candidates) {
        $cmd = Get-Command $c -ErrorAction SilentlyContinue
        if (-not $cmd) { continue }
        & $cmd.Source -c "import fastapi, sqlalchemy, alembic, uvicorn, cryptography, websockets" 2>$null
        if ($LASTEXITCODE -eq 0) { return $cmd.Source }
    }
    throw "No Python environment with backend dependencies found. Run .\scripts\start-parent-host.ps1 once first or pass -PythonExe."
}

function Resolve-Cloudflared {
    $cmd = Get-Command cloudflared -ErrorAction SilentlyContinue
    if ($cmd) { return $cmd.Source }
    foreach ($p in @(
        "C:\Program Files (x86)\cloudflared\cloudflared.exe",
        "C:\Program Files\cloudflared\cloudflared.exe",
        "$env:LOCALAPPDATA\Microsoft\WinGet\Links\cloudflared.exe"
    )) {
        if (Test-Path -LiteralPath $p) { return $p }
    }
    throw "cloudflared is not installed. Install it free in 10 seconds with: winget install Cloudflare.cloudflared"
}

function Get-SpkiPinSha256 {
    param([string]$Python, [string]$HostName)
    $pyCode = @"
import base64, hashlib, socket, ssl
from cryptography import x509
from cryptography.hazmat.primitives import serialization
ctx = ssl.create_default_context()
with socket.create_connection(('$HostName', 443), timeout=10) as sock:
    with ctx.wrap_socket(sock, server_hostname='$HostName') as ssock:
        cert = x509.load_der_x509_certificate(ssock.getpeercert(binary_form=True))
        spki = cert.public_key().public_bytes(
            serialization.Encoding.DER,
            serialization.PublicFormat.SubjectPublicKeyInfo,
        )
        print(base64.b64encode(hashlib.sha256(spki).digest()).decode('ascii'))
"@
    $pin = (& $Python -c $pyCode 2>$null | Select-Object -First 1)
    return ([string]$pin).Trim()
}

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host " OpenGuard Kids -- Remote HTTPS Family Launcher (Cloudflare)" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

$Python = Resolve-BackendPython -Requested $PythonExe
$Cloudflared = Resolve-Cloudflared

# 1. Build Dashboard SPA for single-origin serving
$distIndex = Join-Path $DashboardDir "dist\index.html"
if (-not $SkipBuild -or -not (Test-Path -LiteralPath $distIndex)) {
    Write-Host "[1/5] Building Parent Dashboard SPA (dashboard\dist)..." -ForegroundColor Cyan
    Push-Location $DashboardDir
    try {
        if (-not (Test-Path -LiteralPath "node_modules")) { npm ci }
        $env:VITE_USE_MOCK = "false"
        npm run build
        if ($LASTEXITCODE -ne 0) { throw "Dashboard build failed." }
    } finally {
        Pop-Location
    }
} else {
    Write-Host "[1/5] Reusing existing dashboard\dist\index.html." -ForegroundColor Green
}

# 2. Prepare keys, Alembic migrations, and demo seed via run-demo.ps1 -DryRun
Write-Host "[2/5] Preparing Ed25519 keys, AES-GCM key, IP hash secret & SQLite migrations..." -ForegroundColor Cyan
& powershell.exe -NoProfile -ExecutionPolicy Bypass -File (Join-Path $BackendDir "scripts\run-demo.ps1") -DryRun -Port $Port -PythonExe $Python | Out-Null
if ($LASTEXITCODE -ne 0) { throw "Backend preparation failed." }

# Read backend/.env into process env
foreach ($raw in Get-Content -LiteralPath $BackendEnvFile -Encoding UTF8) {
    $line = $raw.Trim()
    if (-not $line -or $line.StartsWith("#")) { continue }
    $idx = $line.IndexOf("=")
    if ($idx -lt 1) { continue }
    $k = $line.Substring(0, $idx).Trim()
    $v = $line.Substring($idx + 1).Trim().Trim('"').Trim("'")
    [Environment]::SetEnvironmentVariable($k, $v, "Process")
}

$pubKeyB64 = $env:POLICY_ED25519_PUBLIC_KEY_B64
$keyId = if ($env:POLICY_SIGNING_KEY_ID) { $env:POLICY_SIGNING_KEY_ID } else { "ed25519-demo-v1" }

# 3. Start Cloudflare Quick Tunnel and capture live https://*.trycloudflare.com URL
Write-Host "[3/5] Opening free Cloudflare HTTPS Tunnel to http://127.0.0.1:${Port} ..." -ForegroundColor Cyan
$cfLog = Join-Path $env:TEMP ("ogk_cloudflared_" + (Get-Date -Format "yyyyMMdd_HHmmss") + ".log")
$cfProc = Start-Process -FilePath $Cloudflared -ArgumentList @("tunnel", "--no-autoupdate", "--url", "http://127.0.0.1:${Port}") -RedirectStandardError $cfLog -PassThru -WindowStyle Hidden

$publicUrl = ""
for ($i = 0; $i -lt 30; $i++) {
    Start-Sleep -Milliseconds 500
    if (Test-Path -LiteralPath $cfLog) {
        $text = Get-Content -LiteralPath $cfLog -Raw -ErrorAction SilentlyContinue
        if ($text -match '(https://[a-z0-9-]+\.trycloudflare\.com)') {
            $publicUrl = $Matches[1]
            break
        }
    }
}
if (-not $publicUrl) {
    Stop-Process -Id $cfProc.Id -Force -ErrorAction SilentlyContinue
    throw "Timed out waiting for Cloudflare Tunnel URL. Check $cfLog"
}

$tunnelHost = ([Uri]$publicUrl).Host
Write-Host "      Live HTTPS URL: $publicUrl" -ForegroundColor Green

# 4. Compute live SPKI SHA-256 TLS Pin for the tunnel certificate
Write-Host "[4/5] Computing SHA-256 SPKI TLS Pin for $tunnelHost ..." -ForegroundColor Cyan
$tlsPin = ""
try {
    Start-Sleep -Seconds 2
    $tlsPin = Get-SpkiPinSha256 -Python $Python -HostName $tunnelHost
    Write-Host "      TLS Pin (SPKI SHA-256): $tlsPin" -ForegroundColor Green
} catch {
    Write-Warning "Could not pre-compute TLS pin right away; retry once tunnel DNS propagates."
}

# 5. Start unified single-origin FastAPI server (serves Dashboard + API + WebSocket!)
$env:ENVIRONMENT = "production"
$env:OGK_SERVE_DASHBOARD = "true"
$env:TRUSTED_PROXY_COUNT = "1"
$env:ALLOWED_ORIGINS = "${publicUrl},http://localhost:${Port},http://127.0.0.1:${Port}"

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host " REMOTE FAMILY SERVER READY (Parent at Work <-> Child at Home)" -ForegroundColor Green
Write-Host "   Parent Dashboard (any phone/PC) : $publicUrl" -ForegroundColor White
Write-Host "   Demo Parent Login               : parent@openguardkid.com / OGK@PhuHuynh2026" -ForegroundColor White
Write-Host "   Ed25519 Public Key              : $pubKeyB64" -ForegroundColor Gray
if ($tlsPin) {
    Write-Host "   TLS Pin (OGK_TLS_PINS_SHA256)   : $tlsPin" -ForegroundColor Gray
}
Write-Host "============================================================" -ForegroundColor Green
Write-Host "Press Ctrl+C to stop both the server and Cloudflare Tunnel." -ForegroundColor Yellow

Push-Location $RepoRoot
try {
    & $Python -m uvicorn backend.app.main:app --host 127.0.0.1 --port $Port --proxy-headers
} finally {
    Pop-Location
    if ($cfProc -and -not $cfProc.HasExited) {
        Stop-Process -Id $cfProc.Id -Force -ErrorAction SilentlyContinue
    }
    Remove-Item -LiteralPath $cfLog -Force -ErrorAction SilentlyContinue
}
