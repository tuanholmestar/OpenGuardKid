<#
.SYNOPSIS
    Prepare and run OpenGuard Kids Backend for the 2-Machine VirtualBox NAT Demo.

.DESCRIPTION
    1. Loads local gitignored `backend\.env` (if present) and ensures real Ed25519
       policy signing keys are configured (generating local demo keys if unset).
    2. Runs Alembic `upgrade head` migrations cleanly.
    3. Runs `backend/scripts/seed_demo.py` (idempotent Demo Parent, Child, Active Policy)
       and prints the Ed25519 Public Key (B64 + PEM) for the Windows VM Agent.
    4. Starts `uvicorn backend.app.main:app` bound to `127.0.0.1:8000` by default
       (for VirtualBox NAT `10.0.2.2:8000`), or `0.0.0.0:8000` with `-BindAll`.

.PARAMETER BindAll
    Bind uvicorn to 0.0.0.0 instead of 127.0.0.1 (use only on isolated demo LAN/Host-Only).

.PARAMETER Port
    TCP port for uvicorn (default: 8000).

.PARAMETER PythonExe
    Optional explicit path to python.exe containing backend dependencies.

.PARAMETER EnvFile
    Optional path to `.env` file (defaults to gitignored `backend\.env`).

.PARAMETER ResetDb
    Optional switch to back up and recreate the local SQLite database before migrating.

.PARAMETER DryRun
    Run key setup, Alembic upgrade, and demo seeding without launching uvicorn.
#>
[CmdletBinding()]
param(
    [switch]$BindAll,
    [int]$Port = 8000,
    [string]$PythonExe = "",
    [string]$EnvFile = "",
    [switch]$ResetDb,
    [switch]$DryRun
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$ScriptsDir = $PSScriptRoot
$BackendDir = Split-Path -Parent $ScriptsDir
$RepoRoot = Split-Path -Parent $BackendDir
if ([string]::IsNullOrWhiteSpace($EnvFile)) {
    $EnvFile = Join-Path $BackendDir ".env"
}

function Import-DotEnv {
    param([string]$Path, [switch]$Overwrite)
    if (-not (Test-Path -LiteralPath $Path)) {
        return
    }
    foreach ($rawLine in Get-Content -LiteralPath $Path -Encoding UTF8) {
        $line = $rawLine.Trim()
        if ([string]::IsNullOrWhiteSpace($line) -or $line.StartsWith("#")) {
            continue
        }
        $eqIdx = $line.IndexOf("=")
        if ($eqIdx -lt 1) {
            continue
        }
        $key = $line.Substring(0, $eqIdx).Trim()
        $val = $line.Substring($eqIdx + 1).Trim().Trim('"').Trim("'")
        $existing = [Environment]::GetEnvironmentVariable($key, "Process")
        if ($Overwrite -or [string]::IsNullOrWhiteSpace($existing)) {
            [Environment]::SetEnvironmentVariable($key, $val, "Process")
        }
    }
}

function Resolve-BackendPython {
    param([string]$Requested)
    $candidates = @()
    if (-not [string]::IsNullOrWhiteSpace($Requested)) {
        $candidates += $Requested
    }
    if (-not [string]::IsNullOrWhiteSpace($env:OGK_PYTHON)) {
        $candidates += $env:OGK_PYTHON
    }
    $candidates += @(
        (Join-Path $RepoRoot ".venv\Scripts\python.exe"),
        (Join-Path $BackendDir ".venv\Scripts\python.exe"),
        (Join-Path $BackendDir "venv\Scripts\python.exe"),
        (Join-Path $RepoRoot "agent\venv\Scripts\python.exe"),
        "python"
    )

    foreach ($cand in $candidates) {
        $cmd = Get-Command $cand -ErrorAction SilentlyContinue
        if ($null -eq $cmd) {
            continue
        }
        $exePath = $cmd.Source
        try {
            & $exePath -c "import fastapi, sqlalchemy, alembic, uvicorn, cryptography" 2>$null
            if ($LASTEXITCODE -eq 0) {
                return $exePath
            }
        } catch {
            continue
        }
    }
    throw "Could not find a Python interpreter with backend dependencies (fastapi, sqlalchemy, alembic, uvicorn, cryptography). Pass -PythonExe <path\to\python.exe> or activate your backend venv first."
}

$BindHost = "127.0.0.1"
if ($BindAll) {
    $BindHost = "0.0.0.0"
}

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host " OpenGuard Kids -- Backend Demo Launcher" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

$Python = Resolve-BackendPython -Requested $PythonExe
Write-Host "[1/5] Using Python      : $Python" -ForegroundColor Gray

# 1. Load gitignored backend/.env if present
Import-DotEnv -Path $EnvFile

if ($ResetDb) {
    $defaultDb = Join-Path $BackendDir "data\openguard_kids.db"
    if ([string]::IsNullOrWhiteSpace($env:DATABASE_URL) -and (Test-Path -LiteralPath $defaultDb)) {
        $stamp = Get-Date -Format "yyyyMMdd_HHmmss"
        $backupDb = "$defaultDb.bak.$stamp"
        Write-Host "[ResetDb] Backing up existing DB to $backupDb" -ForegroundColor Yellow
        Move-Item -LiteralPath $defaultDb -Destination $backupDb -Force
        foreach ($suffix in @("-wal", "-shm")) {
            if (Test-Path -LiteralPath "$defaultDb$suffix") {
                Remove-Item -LiteralPath "$defaultDb$suffix" -Force
            }
        }
    }
}

Push-Location $RepoRoot
try {
    # 2. Ensure real Ed25519 keys, AES-GCM encryption key & event blind index key exist in process env (and gitignored backend/.env)
    if ([string]::IsNullOrWhiteSpace($env:POLICY_ED25519_PRIVATE_KEY_B64) -or [string]::IsNullOrWhiteSpace($env:POLICY_ED25519_PUBLIC_KEY_B64) -or [string]::IsNullOrWhiteSpace($env:OGK_AES_GCM_KEY) -or [string]::IsNullOrWhiteSpace($env:OGK_EVENT_SUBJECT_BLIND_INDEX_KEY)) {
        Write-Host "[2/5] Provisioning local demo Ed25519, AES-GCM & blind-index keys into gitignored backend\.env..." -ForegroundColor Yellow
        & $Python -m backend.scripts.seed_demo --keys-only --env-file $EnvFile | Out-Null
        if ($LASTEXITCODE -ne 0) {
            throw "Failed to generate local demo keys."
        }
        Import-DotEnv -Path $EnvFile -Overwrite
    } else {
        Write-Host "[2/5] Real Ed25519, AES-GCM & blind-index keys detected in environment." -ForegroundColor Green
    }

    if ([string]::IsNullOrWhiteSpace($env:OGK_AES_GCM_KEY)) {
        throw "OGK_AES_GCM_KEY is still unset after key provisioning."
    }

    if ([string]::IsNullOrWhiteSpace($env:OGK_EVENT_SUBJECT_BLIND_INDEX_KEY)) {
        throw "OGK_EVENT_SUBJECT_BLIND_INDEX_KEY is still unset after key provisioning."
    }

    if ([string]::IsNullOrWhiteSpace($env:POLICY_SIGNING_KEY_ID)) {
        $env:POLICY_SIGNING_KEY_ID = "ed25519-demo-v1"
    }

    # 3. Reconcile legacy unstamped create_all SQLite DB (if any), then run Alembic upgrade head
    Write-Host "[3/5] Running Alembic schema migrations (upgrade head)..." -ForegroundColor Cyan
    $rawStamp = & $Python -m backend.scripts.seed_demo --check-alembic-stamp
    if ($LASTEXITCODE -ne 0) {
        throw "Pre-migration database inspection failed."
    }
    $stampTarget = ([string]$rawStamp).Trim()

    Push-Location $BackendDir
    try {
        if (-not [string]::IsNullOrWhiteSpace($stampTarget)) {
            Write-Host "      Detected unstamped existing schema; stamping Alembic revision '$stampTarget'..." -ForegroundColor Yellow
            & $Python -m alembic -c alembic.ini stamp $stampTarget
            if ($LASTEXITCODE -ne 0) {
                throw "Alembic stamp '$stampTarget' failed."
            }
        }
        & $Python -m alembic -c alembic.ini upgrade head
        if ($LASTEXITCODE -ne 0) {
            throw "Alembic 'upgrade head' failed."
        }
    } finally {
        Pop-Location
    }

    # 4. Run idempotent demo seed & print public key for VM Agent
    Write-Host "[4/5] Seeding Demo Parent, Demo Child & Active Policy (Ed25519 verified)..." -ForegroundColor Cyan
    & $Python -m backend.scripts.seed_demo --env-file $EnvFile
    if ($LASTEXITCODE -ne 0) {
        throw "Demo seed script failed."
    }

    Write-Host ""
    Write-Host "============================================================" -ForegroundColor Green
    Write-Host " Backend Ready: http://${BindHost}:${Port}" -ForegroundColor Green
    if ($BindAll) {
        Write-Host " WARNING: Bound to 0.0.0.0 (-BindAll). Ensure firewall restricts untrusted networks." -ForegroundColor Yellow
    } else {
        Write-Host " VirtualBox NAT VM Agent URL: http://10.0.2.2:${Port}" -ForegroundColor Green
    }
    Write-Host " Demo Login: parent@openguardkid.com / OGK@PhuHuynh2026" -ForegroundColor Green
    Write-Host "============================================================" -ForegroundColor Green

    if ($DryRun) {
        Write-Host "[5/5] DryRun enabled -- skipping uvicorn startup." -ForegroundColor Yellow
        exit 0
    }

    # 5. Start uvicorn
    Write-Host "[5/5] Starting uvicorn backend.app.main:app on ${BindHost}:${Port}..." -ForegroundColor Cyan
    & $Python -m uvicorn backend.app.main:app --host $BindHost --port $Port
    exit $LASTEXITCODE
} finally {
    Pop-Location
}
