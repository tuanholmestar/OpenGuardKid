<#
.SYNOPSIS
    One-command Parent Host launcher for OpenGuard Kids (Backend + Live Dashboard).

.DESCRIPTION
    Works on any Windows 10/11 laptop after cloning the repository:
      1. Finds or creates a local Python virtual environment (.venv) and installs
         backend dependencies if needed.
      2. Installs Dashboard npm packages if dashboard\node_modules is missing.
      3. Runs backend\scripts\run-demo.ps1 -DryRun to provision local Ed25519
         & AES-GCM keys into gitignored backend\.env, migrate SQLite via Alembic,
         and seed the Demo Parent & Demo Child accounts.
      4. Auto-detects your VMware NAT (VMnet8), VirtualBox NAT (10.0.2.2), or LAN IP
         and prints the exact 1-line command to install & pair the Child VM Agent.
      5. Starts the Backend API (port 8000) and Live Parent Dashboard (port 5173).

.PARAMETER VmMode
    Target networking mode for the Child Windows VM / PC:
      - vmware     (default): binds Backend to 0.0.0.0:8000 and auto-detects VMnet8 IP
      - virtualbox          : binds Backend safely to 127.0.0.1:8000 (VM uses 10.0.2.2:8000)
      - lan                 : binds Backend to 0.0.0.0:8000 and prints your Wi-Fi/Ethernet IP

.PARAMETER Port
    Backend TCP port (default: 8000).

.PARAMETER DashboardPort
    Dashboard Vite port (default: 5173).

.PARAMETER PythonExe
    Optional path to an existing python.exe that already has backend dependencies.

.PARAMETER ResetDb
    Optional switch to back up and recreate the local SQLite database cleanly.

.PARAMETER NoBrowser
    Do not automatically open http://localhost:5173 in the browser.

.EXAMPLE
    .\scripts\start-parent-host.ps1
    .\scripts\start-parent-host.ps1 -VmMode virtualbox
    .\scripts\start-parent-host.ps1 -VmMode lan
#>
[CmdletBinding()]
param(
    [ValidateSet("vmware", "virtualbox", "lan")]
    [string]$VmMode = "vmware",
    [int]$Port = 8000,
    [int]$DashboardPort = 5173,
    [string]$PythonExe = "",
    [switch]$ResetDb,
    [switch]$NoBrowser
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$RepoRoot = Split-Path -Parent $PSScriptRoot
$BackendDir = Join-Path $RepoRoot "backend"
$DashboardDir = Join-Path $RepoRoot "dashboard"
$RunDemoScript = Join-Path $BackendDir "scripts\run-demo.ps1"
$BackendEnvFile = Join-Path $BackendDir ".env"

function Resolve-OrCreate-BackendPython {
    param([string]$Requested)

    $candidates = @()
    if (-not [string]::IsNullOrWhiteSpace($Requested)) { $candidates += $Requested }
    if (-not [string]::IsNullOrWhiteSpace($env:OGK_PYTHON)) { $candidates += $env:OGK_PYTHON }
    $candidates += @(
        (Join-Path $RepoRoot ".venv\Scripts\python.exe"),
        (Join-Path $BackendDir ".venv\Scripts\python.exe"),
        (Join-Path $BackendDir "venv\Scripts\python.exe")
    )

    foreach ($cand in $candidates) {
        if (-not (Test-Path -LiteralPath $cand)) { continue }
        & $cand -c "import fastapi, sqlalchemy, alembic, uvicorn, cryptography, websockets" 2>$null
        if ($LASTEXITCODE -eq 0) { return $cand }
    }

    # Find base Python 3.11+ and create repo-local .venv
    $basePy = $null
    foreach ($cmdName in @("py", "python")) {
        $cmd = Get-Command $cmdName -ErrorAction SilentlyContinue
        if ($cmd) { $basePy = $cmd.Source; break }
    }
    if (-not $basePy) {
        throw "Python 3.11+ was not found on PATH. Install Python 3.11+ from https://www.python.org/downloads/ first."
    }

    $venvDir = Join-Path $RepoRoot ".venv"
    $venvPy = Join-Path $venvDir "Scripts\python.exe"
    if (-not (Test-Path -LiteralPath $venvPy)) {
        Write-Host "[Setup] Creating local Python virtual environment at $venvDir ..." -ForegroundColor Yellow
        if ($basePy -like "*\py.exe") {
            & $basePy -3 -m venv $venvDir
        } else {
            & $basePy -m venv $venvDir
        }
        if ($LASTEXITCODE -ne 0) { throw "Failed to create Python virtual environment." }
    }

    Write-Host "[Setup] Installing backend Python dependencies (first run takes ~30-60s)..." -ForegroundColor Yellow
    & $venvPy -m pip install --upgrade pip -q
    & $venvPy -m pip install -r (Join-Path $BackendDir "requirements.txt")
    if ($LASTEXITCODE -ne 0) { throw "Failed to install backend/requirements.txt." }
    return $venvPy
}

function Resolve-ChildBackendUrl {
    param([string]$Mode, [int]$PortNum)

    if ($Mode -eq "virtualbox") {
        return "http://10.0.2.2:${PortNum}"
    }
    if ($Mode -eq "vmware") {
        $vmnet8 = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
            Where-Object { $_.InterfaceAlias -like "*VMnet8*" } |
            Select-Object -First 1
        if ($vmnet8 -and $vmnet8.IPAddress) {
            return "http://$($vmnet8.IPAddress):${PortNum}"
        }
    }

    $lan = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
        Where-Object {
            $_.IPAddress -notlike "127.*" -and
            $_.IPAddress -notlike "169.254.*" -and
            $_.InterfaceAlias -notlike "*Loopback*"
        } |
        Select-Object -First 1
    if ($lan -and $lan.IPAddress) {
        return "http://$($lan.IPAddress):${PortNum}"
    }
    return "http://127.0.0.1:${PortNum}"
}

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host " OpenGuard Kids -- Parent Host Launcher (Mode: $VmMode)" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# 1. Ensure Backend Python environment
$Python = Resolve-OrCreate-BackendPython -Requested $PythonExe
Write-Host "[1/4] Backend Python : $Python" -ForegroundColor Green

# 2. Ensure Dashboard node_modules
if (-not (Test-Path -LiteralPath (Join-Path $DashboardDir "node_modules"))) {
    if (-not (Get-Command npm -ErrorAction SilentlyContinue)) {
        throw "Node.js / npm was not found on PATH. Install Node.js 20+ from https://nodejs.org/ first."
    }
    Write-Host "[2/4] Installing Dashboard dependencies (npm ci)..." -ForegroundColor Yellow
    Push-Location $DashboardDir
    try {
        npm ci
        if ($LASTEXITCODE -ne 0) { throw "npm ci failed in dashboard/." }
    } finally {
        Pop-Location
    }
} else {
    Write-Host "[2/4] Dashboard dependencies already installed." -ForegroundColor Green
}

# 3. Provision keys, run Alembic upgrade head, and seed demo accounts
Write-Host "[3/4] Preparing database, Ed25519 keys, AES-GCM key, and demo seed..." -ForegroundColor Cyan
$dryArgs = @("-NoProfile", "-ExecutionPolicy", "Bypass", "-File", $RunDemoScript, "-DryRun", "-Port", "$Port", "-PythonExe", $Python)
if ($ResetDb) { $dryArgs += "-ResetDb" }
$seedOutput = & powershell.exe @dryArgs 2>&1
if ($LASTEXITCODE -ne 0) {
    $seedOutput | ForEach-Object { Write-Host $_ }
    throw "Backend preparation failed."
}

$pubKeyB64 = ""
$keyId = "ed25519-demo-v1"
$childId = ""
if (Test-Path -LiteralPath $BackendEnvFile) {
    foreach ($line in Get-Content -LiteralPath $BackendEnvFile -Encoding UTF8) {
        if ($line -match '^POLICY_ED25519_PUBLIC_KEY_B64=(.+)$') { $pubKeyB64 = $Matches[1].Trim().Trim('"').Trim("'") }
        if ($line -match '^POLICY_SIGNING_KEY_ID=(.+)$') { $keyId = $Matches[1].Trim().Trim('"').Trim("'") }
    }
}
foreach ($line in $seedOutput) {
    if ($line -match 'OGK_CHILD_ID\s*=\s*"([^"]+)"') { $childId = $Matches[1] }
}

$childBackendUrl = Resolve-ChildBackendUrl -Mode $VmMode -PortNum $Port
$useBindAll = ($VmMode -ne "virtualbox")

# 4. Launch Backend and Live Parent Dashboard windows
Write-Host "[4/4] Starting Backend API and Live Parent Dashboard..." -ForegroundColor Cyan

$beCmd = "& `"$RunDemoScript`" -Port $Port -PythonExe `"$Python`""
if ($useBindAll) { $beCmd += " -BindAll" }
Start-Process powershell.exe -ArgumentList @("-NoExit", "-ExecutionPolicy", "Bypass", "-Command", $beCmd)

$feCmd = "Set-Location -LiteralPath `"$DashboardDir`"; `$env:VITE_USE_MOCK='false'; npm run dev -- --host 127.0.0.1 --port $DashboardPort"
Start-Process powershell.exe -ArgumentList @("-NoExit", "-ExecutionPolicy", "Bypass", "-Command", $feCmd)

Start-Sleep -Seconds 3
if (-not $NoBrowser) {
    Start-Process "http://localhost:${DashboardPort}" -ErrorAction SilentlyContinue
}

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host " PARENT HOST READY!" -ForegroundColor Green
Write-Host "   Parent Dashboard : http://localhost:${DashboardPort}" -ForegroundColor White
Write-Host "   Demo Login       : parent@openguardkid.com / OGK@PhuHuynh2026" -ForegroundColor White
Write-Host "   Child VM URL     : $childBackendUrl" -ForegroundColor White
Write-Host "============================================================" -ForegroundColor Green
Write-Host ""
Write-Host "Copy and run this ONE command as Administrator inside your Child Windows VM:" -ForegroundColor Yellow
$childCmd = ".\agent\scripts\install-child-agent.ps1 -ServerUrl `"$childBackendUrl`" -PublicKeyB64 `"$pubKeyB64`" -KeyId `"$keyId`""
if (-not [string]::IsNullOrWhiteSpace($childId)) {
    $childCmd += " -ChildId `"$childId`""
}
Write-Host "  $childCmd" -ForegroundColor Cyan
Write-Host ""
if ($VmMode -eq "vmware") {
    Write-Host "TIP (VMware): If the Child VM cannot reach $childBackendUrl, allow TCP $Port from your VMnet8 subnet in Windows Firewall:" -ForegroundColor Gray
    Write-Host "  New-NetFirewallRule -DisplayName 'OpenGuardKids-VMware-$Port' -Direction Inbound -Protocol TCP -LocalPort $Port -RemoteAddress 192.168.0.0/16 -Action Allow" -ForegroundColor Gray
}
if ($VmMode -eq "virtualbox") {
    Write-Host "TIP (VirtualBox 7): Make sure your VM has NAT loopback enabled while powered off:" -ForegroundColor Gray
    Write-Host "  VBoxManage modifyvm `"<YourVMName>`" --nat-localhostreachable1 on" -ForegroundColor Gray
}
