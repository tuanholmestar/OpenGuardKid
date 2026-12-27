<#
.SYNOPSIS
    One-command Child Windows PC / VM installer for OpenGuard Kids Agent.

.DESCRIPTION
    Run as Administrator inside your Child Windows 10/11 VM (VMware, VirtualBox,
    or a second physical Windows PC) after cloning the repository:
      1. Verifies Python 3.11+ and creates agent\venv with all dependencies.
      2. Checks connectivity to the Parent Host Backend (-ServerUrl).
      3. Saves non-secret public runtime settings to
         %LOCALAPPDATA%\OpenGuardKids\agent\runtime_env.json (never stores private keys).
      4. Disables browser DNS-over-HTTPS (DoH) via agent\scripts\vm-dns-hardening.ps1
         so Local DNS filtering works reliably in Chrome, Edge, and Firefox.
      5. Optionally trims unused Windows VM background services (-OptimizeVmRam)
         to save ~1.5-2 GB RAM inside a 4-6 GB virtual machine.
      6. Creates an 'OpenGuard Kids' Desktop Shortcut configured to run windowless
         (pythonw.exe) as Administrator -- no PowerShell window needed afterward!
      7. Launches Guardy Kid Companion, which automatically opens the friendly
         GUI Pairing Wizard if this device is not paired yet.

.PARAMETER ServerUrl
    Parent Host Backend URL reachable from this Child VM/PC.
    Examples:
      - VMware NAT     : http://192.168.x.1:8000
      - VirtualBox NAT : http://10.0.2.2:8000
      - Same PC / LAN  : http://127.0.0.1:8000 or http://192.168.1.50:8000

.PARAMETER PublicKeyB64
    Base64-encoded Ed25519 public key printed by scripts\start-parent-host.ps1
    (or backend\scripts\run-demo.ps1). Required in production mode.

.PARAMETER ChildId
    Optional default Child ID to pre-fill in the GUI Pairing Wizard.

.PARAMETER DeviceName
    Optional friendly device name (defaults to this PC's hostname).

.PARAMETER KeyId
    Ed25519 key ID (default: ed25519-demo-v1).

.PARAMETER DnsInterface
    Optional Windows network adapter name (auto-detected if omitted).

.PARAMETER PollSeconds
    Sync/monitoring interval in seconds (default: 5).

.PARAMETER OptimizeVmRam
    Optional switch for Windows 10/11 VMs: disables Hibernation, SysMain,
    Windows Search indexing, Print Spooler, Xbox/Telemetry bloat to free RAM
    while preserving all OpenGuard Kids services.

.PARAMETER NoLaunch
    Install and create the Desktop shortcut without immediately launching Guardy.

.EXAMPLE
    .\agent\scripts\install-child-agent.ps1 -ServerUrl "http://192.168.189.1:8000" -PublicKeyB64 "<PUB_B64>"
    .\agent\scripts\install-child-agent.ps1 -ServerUrl "http://10.0.2.2:8000" -PublicKeyB64 "<PUB_B64>" -OptimizeVmRam
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory = $true)]
    [string]$ServerUrl,
    [Parameter(Mandatory = $true)]
    [string]$PublicKeyB64,
    [string]$ChildId = "",
    [string]$DeviceName = $env:COMPUTERNAME,
    [string]$KeyId = "ed25519-demo-v1",
    [string]$DnsInterface = "",
    [int]$PollSeconds = 5,
    [switch]$OptimizeVmRam,
    [switch]$NoLaunch
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

function Test-IsAdministrator {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $pr = New-Object Security.Principal.WindowsPrincipal($id)
    return $pr.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

if (-not (Test-IsAdministrator)) {
    throw "Please run install-child-agent.ps1 from an Administrator PowerShell window (Right-click Start -> Windows PowerShell (Admin))."
}

$ScriptsDir = $PSScriptRoot
$AgentDir = Split-Path -Parent $ScriptsDir
$RepoRoot = Split-Path -Parent $AgentDir
$CleanServerUrl = $ServerUrl.Trim().TrimEnd("/")

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host " OpenGuard Kids -- Child PC / VM Automated Installer" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# 1. Check Parent Backend reachability
Write-Host "[1/6] Checking Parent Backend at ${CleanServerUrl}/health ..." -ForegroundColor Cyan
try {
    $health = Invoke-RestMethod -Uri "${CleanServerUrl}/health" -TimeoutSec 5
    Write-Host ("      Connected! " + ($health | ConvertTo-Json -Compress)) -ForegroundColor Green
} catch {
    Write-Warning "Could not reach ${CleanServerUrl}/health right now. Installation will continue; verify your Host Backend & Firewall before pairing."
}

# 2. Optional VM RAM optimization (only when -OptimizeVmRam is passed)
if ($OptimizeVmRam) {
    Write-Host "[Opt] Trimming unused Windows VM background services to save RAM..." -ForegroundColor Yellow
    & powercfg -h off 2>$null
    $bloatServices = @(
        "SysMain", "WSearch", "Spooler", "Fax", "DiagTrack", "dmwappushservice",
        "MapsBroker", "XblAuthManager", "XblGameSave", "XboxGipSvc", "XboxNetApiSvc",
        "bthserv", "TabletInputService", "RetailDemo", "WerSvc", "lfsvc", "PhoneSvc"
    )
    foreach ($svc in $bloatServices) {
        if (Get-Service -Name $svc -ErrorAction SilentlyContinue) {
            Stop-Service -Name $svc -Force -ErrorAction SilentlyContinue
            Set-Service -Name $svc -StartupType Disabled -ErrorAction SilentlyContinue
        }
    }
    Write-Host "      VM RAM optimization complete (DNS, Network, Crypto/DPAPI & Tray untouched)." -ForegroundColor Green
}

# 3. Locate Python 3.11+ and set up agent\venv
Write-Host "[2/6] Setting up Agent Python virtual environment..." -ForegroundColor Cyan
$pyExe = $null
foreach ($candidate in @(
    "C:\Program Files\Python311\python.exe",
    "C:\Program Files\Python312\python.exe",
    "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe",
    "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe"
)) {
    if (Test-Path -LiteralPath $candidate) { $pyExe = $candidate; break }
}
if (-not $pyExe) {
    $cmdPy = Get-Command python -ErrorAction SilentlyContinue
    if ($cmdPy -and $cmdPy.Source -notlike "*WindowsApps*") { $pyExe = $cmdPy.Source }
}
if (-not $pyExe) {
    throw "Python 3.11+ was not found. Install Python 3.11+ (with 'Add python.exe to PATH') from https://www.python.org/downloads/ and re-run."
}

$venvDir = Join-Path $AgentDir "venv"
$venvPy = Join-Path $venvDir "Scripts\python.exe"
$venvPyW = Join-Path $venvDir "Scripts\pythonw.exe"
if (-not (Test-Path -LiteralPath $venvPy)) {
    & $pyExe -m venv $venvDir
    if ($LASTEXITCODE -ne 0) { throw "Failed to create agent\venv." }
}
& $venvPy -m pip install --upgrade pip -q
& $venvPy -m pip install -r (Join-Path $AgentDir "requirements.txt")
if ($LASTEXITCODE -ne 0) { throw "Failed to install agent\requirements.txt." }

# 4. Write public runtime_env.json (never stores private keys or tokens)
Write-Host "[3/6] Writing public runtime settings to %LOCALAPPDATA%\OpenGuardKids\agent\runtime_env.json..." -ForegroundColor Cyan
$dataDir = Join-Path $env:LOCALAPPDATA "OpenGuardKids\agent"
New-Item -ItemType Directory -Path $dataDir -Force | Out-Null

$runtimeConfig = [ordered]@{
    OGK_ENV                    = "production"
    OGK_BACKEND_URL            = $CleanServerUrl
    OGK_ED25519_PUBLIC_KEY_PEM = $PublicKeyB64.Trim()
    OGK_ED25519_KEY_ID         = $KeyId.Trim()
    OGK_DEVICE_NAME            = $DeviceName.Trim()
}
if (-not [string]::IsNullOrWhiteSpace($ChildId)) {
    $runtimeConfig["OGK_CHILD_ID"] = $ChildId.Trim()
}
$runtimePath = Join-Path $dataDir "runtime_env.json"
[System.IO.File]::WriteAllText($runtimePath, ($runtimeConfig | ConvertTo-Json -Depth 3), (New-Object System.Text.UTF8Encoding($false)))

# 5. Disable browser DoH & clear static IPv6 DNS so Local DNS Proxy intercepts cleanly
Write-Host "[4/6] Applying browser DoH hardening (vm-dns-hardening.ps1)..." -ForegroundColor Cyan
$dohScript = Join-Path $ScriptsDir "vm-dns-hardening.ps1"
if (Test-Path -LiteralPath $dohScript) {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $dohScript
}

# 6. Create Admin Desktop Shortcut launching windowless pythonw.exe (zero PowerShell console!)
Write-Host "[5/6] Creating Desktop Shortcut 'OpenGuard Kids'..." -ForegroundColor Cyan
if ([string]::IsNullOrWhiteSpace($DnsInterface)) {
    $activeNic = Get-NetAdapter -ErrorAction SilentlyContinue |
        Where-Object { $_.Status -eq "Up" } |
        Select-Object -First 1 -ExpandProperty Name
    $DnsInterface = if ($activeNic) { [string]$activeNic } else { "Ethernet" }
}

$launcherExe = if (Test-Path -LiteralPath $venvPyW) { $venvPyW } else { $venvPy }
$agentArgs = "-m agent.main --run --enforce --enable-dns-proxy --configure-system-dns --dns-interface `"$DnsInterface`" --tray --gui --poll-seconds $PollSeconds"

$desktopDir = [Environment]::GetFolderPath("Desktop")
$lnkPath = Join-Path $desktopDir "OpenGuard Kids.lnk"
$shell = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($lnkPath)
$shortcut.TargetPath = $launcherExe
$shortcut.Arguments = $agentArgs
$shortcut.WorkingDirectory = $RepoRoot
$shortcut.Description = "OpenGuard Kids - Guardy Companion"
$shortcut.Save()

# Set RunAsAdministrator bit in .lnk header so Local DNS Proxy (port 53) works on double-click
$lnkBytes = [System.IO.File]::ReadAllBytes($lnkPath)
$lnkBytes[0x15] = $lnkBytes[0x15] -bor 0x20
[System.IO.File]::WriteAllBytes($lnkPath, $lnkBytes)

Write-Host "      Created shortcut: $lnkPath (adapter: $DnsInterface)" -ForegroundColor Green

# 7. Launch Guardy Companion (auto-opens GUI Pairing Wizard if not yet paired!)
if (-not $NoLaunch) {
    Write-Host "[6/6] Launching OpenGuard Kids Guardy Companion (windowless)..." -ForegroundColor Green
    Start-Process -FilePath $launcherExe -ArgumentList $agentArgs -WorkingDirectory $RepoRoot -WindowStyle Hidden
} else {
    Write-Host "[6/6] -NoLaunch set; double-click 'OpenGuard Kids' on Desktop whenever ready." -ForegroundColor Yellow
}

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host " SETUP COMPLETE! You can close this PowerShell window." -ForegroundColor Green
Write-Host "   - If unpaired, the Guardy GUI Pairing Wizard opens automatically." -ForegroundColor White
Write-Host "   - Enter the 8-character Pairing Code from the Parent Dashboard." -ForegroundColor White
Write-Host "   - Later, just double-click 'OpenGuard Kids' on the Desktop!" -ForegroundColor White
Write-Host "   - To restore Windows DNS anytime: .\agent\scripts\restore-dns.ps1" -ForegroundColor White
Write-Host "============================================================" -ForegroundColor Green
