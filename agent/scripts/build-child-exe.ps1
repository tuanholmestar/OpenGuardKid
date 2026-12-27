<#
.SYNOPSIS
    Builds standalone OpenGuardKids.exe (no Python needed on the Child PC) and
    assembles the ready-to-copy `dist\OpenGuardKids-Child-Installer` bundle.

.DESCRIPTION
    Run on the developer / parent build machine:
      1. Verifies `agent\openguard_kids.spec`, `agent\data\classification_domains.json`,
         and all hardening/rollback scripts in `agent\scripts\`.
      2. Installs `pyinstaller` into `agent\venv` if not already present.
      3. Builds windowless `dist\OpenGuardKids\OpenGuardKids.exe` via PyInstaller.
      4. Assembles `dist\OpenGuardKids-Child-Installer\` containing:
           - `OpenGuardKids\` (`OpenGuardKids.exe` + bundled runtime)
           - `scripts\vm-dns-hardening.ps1`
           - `scripts\harden-acl.ps1`
           - `scripts\harden-firewall-dns.ps1`
           - `scripts\restore-dns.ps1`
           - `Install-OpenGuardKids.ps1` (standalone Child PC installer: copies to
             `C:\Program Files\OpenGuardKids\`, writes public `runtime_env.json`,
             registers elevated Task Scheduler Auto-Start `OpenGuardKidsAgent` with
             zero UAC prompt at logon, applies DoH + NTFS ACL + optional Firewall
             DNS lock, creates Desktop Shortcut, and launches Guardy Pairing Wizard).

.PARAMETER VenvDir
    Path to the Agent Python virtual environment (defaults to `agent\venv`).

.PARAMETER DistRoot
    Output distribution directory (defaults to `<repo>\dist`).

.PARAMETER WorkRoot
    Temporary PyInstaller work directory (defaults to `<repo>\build\pyinstaller`).

.PARAMETER CheckOnly
    Validate prerequisites, spec/data/script paths, and generated installer AST
    without installing PyInstaller or running a full build.

.PARAMETER DryRun
    Alias preview mode equivalent to `-CheckOnly` (prints planned commands and exits 0).

.PARAMETER SkipPyInstallerInstall
    Fail instead of running `pip install pyinstaller` if PyInstaller is missing.

.EXAMPLE
    .\agent\scripts\build-child-exe.ps1 -CheckOnly
    .\agent\scripts\build-child-exe.ps1 -DryRun
    .\agent\scripts\build-child-exe.ps1
#>
[CmdletBinding()]
param(
    [string]$VenvDir = "",
    [string]$DistRoot = "",
    [string]$WorkRoot = "",
    [switch]$CheckOnly,
    [switch]$DryRun,
    [switch]$SkipPyInstallerInstall
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$IsPreview = [bool]($CheckOnly -or $DryRun)

$ScriptsDir = $PSScriptRoot
$AgentDir   = Split-Path -Parent $ScriptsDir
$RepoRoot   = Split-Path -Parent $AgentDir

$ResolvedVenvDir  = if ([string]::IsNullOrWhiteSpace($VenvDir))  { Join-Path $AgentDir "venv" } else { [System.IO.Path]::GetFullPath($VenvDir) }
$ResolvedDistRoot = if ([string]::IsNullOrWhiteSpace($DistRoot)) { Join-Path $RepoRoot "dist" } else { [System.IO.Path]::GetFullPath($DistRoot) }
$ResolvedWorkRoot = if ([string]::IsNullOrWhiteSpace($WorkRoot)) { Join-Path $RepoRoot "build\pyinstaller" } else { [System.IO.Path]::GetFullPath($WorkRoot) }

$SpecPath       = Join-Path $AgentDir "openguard_kids.spec"
$EntryMainPath  = Join-Path $AgentDir "main.py"
$DataJsonPath   = Join-Path $AgentDir "data\classification_domains.json"
$VenvPython     = Join-Path $ResolvedVenvDir "Scripts\python.exe"

$RequiredHelperScripts = @(
    "vm-dns-hardening.ps1",
    "harden-acl.ps1",
    "harden-firewall-dns.ps1",
    "restore-dns.ps1"
)

function Get-ChildInstallerScriptTemplate {
    return @'
<#
.SYNOPSIS
    Standalone Child Windows PC installer for OpenGuard Kids (no Python required).

.DESCRIPTION
    Run as Administrator on the Child's Windows 10/11 PC:
      1. Copies `OpenGuardKids\` to `C:\Program Files\OpenGuardKids\`.
      2. Writes public `runtime_env.json` (`-ServerUrl`, `-PublicKeyB64`, optional
         `-TlsPinsSha256`, `-ChildId`, `-DnsInterface`, `-PollSeconds`).
      3. Registers elevated Windows Task Scheduler Auto-Start at Logon
         (`OpenGuardKidsAgent`, RunLevel Highest, zero UAC popup on reboot).
      4. Applies `vm-dns-hardening.ps1` (disables browser DoH & static IPv6 DNS)
         and `harden-acl.ps1` (protects runtime SQLite/DNS backup/scripts).
      5. Optionally enables `harden-firewall-dns.ps1` (`-EnableFirewallLock`) to
         block direct browser DNS/DoH/DoQ bypasses.
      6. Creates the `OpenGuard Kids` Desktop Shortcut and launches
         `OpenGuardKids.exe` (opens Guardy GUI Pairing Wizard if unpaired).

    Pass `-Uninstall` to cleanly stop the agent, remove the scheduled task,
    revert firewall/DoH/DNS/ACL hardening, and remove the shortcut.
#>
[CmdletBinding()]
param(
    [string]$ServerUrl = "",
    [string]$PublicKeyB64 = "",
    [string]$TlsPinsSha256 = "",
    [string]$ChildId = "",
    [string]$DeviceName = $env:COMPUTERNAME,
    [string]$KeyId = "ed25519-demo-v1",
    [string]$DnsInterface = "",
    [int]$PollSeconds = 5,
    [string]$InstallDir = "C:\Program Files\OpenGuardKids",
    [switch]$EnableFirewallLock,
    [switch]$NoLaunch,
    [switch]$DryRun,
    [switch]$Uninstall
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$TaskName = "OpenGuardKidsAgent"

function Test-IsAdministrator {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    $pr = New-Object Security.Principal.WindowsPrincipal($id)
    return $pr.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Resolve-BundledScriptPath {
    param([Parameter(Mandatory = $true)][string]$FileName)
    foreach ($dir in @(
        (Join-Path $InstallDir "scripts"),
        (Join-Path $PSScriptRoot "scripts"),
        $PSScriptRoot
    )) {
        $cand = Join-Path $dir $FileName
        if (Test-Path -LiteralPath $cand) {
            return $cand
        }
    }
    return (Join-Path (Join-Path $PSScriptRoot "scripts") $FileName)
}

if (-not $DryRun -and -not (Test-IsAdministrator)) {
    Write-Error "Please run Install-OpenGuardKids.ps1 from an Administrator PowerShell window."
    exit 1
}

if ($Uninstall) {
    Write-Host "============================================================" -ForegroundColor Cyan
    Write-Host " OpenGuard Kids -- Child PC Uninstaller & Rollback" -ForegroundColor Cyan
    Write-Host "============================================================" -ForegroundColor Cyan

    if ($DryRun) {
        Write-Host "[Uninstall DryRun] Stop-Process -Name OpenGuardKids -Force"
        Write-Host "[Uninstall DryRun] Unregister-ScheduledTask -TaskName `"$TaskName`" -Confirm:`$false"
        Write-Host "[Uninstall DryRun] harden-firewall-dns.ps1 -Revert"
        Write-Host "[Uninstall DryRun] vm-dns-hardening.ps1 -Revert"
        Write-Host "[Uninstall DryRun] restore-dns.ps1"
        Write-Host "[Uninstall DryRun] harden-acl.ps1 -Revert"
        exit 0
    }

    Get-Process -Name "OpenGuardKids" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
    Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
    & schtasks.exe /Delete /F /TN $TaskName 2>$null | Out-Null

    $fwScript  = Resolve-BundledScriptPath -FileName "harden-firewall-dns.ps1"
    $dohScript = Resolve-BundledScriptPath -FileName "vm-dns-hardening.ps1"
    $dnsScript = Resolve-BundledScriptPath -FileName "restore-dns.ps1"
    $aclScript = Resolve-BundledScriptPath -FileName "harden-acl.ps1"

    if (Test-Path -LiteralPath $fwScript)  { & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $fwScript -Revert }
    if (Test-Path -LiteralPath $dohScript) { & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $dohScript -Revert }
    if (Test-Path -LiteralPath $dnsScript) { & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $dnsScript }
    if (Test-Path -LiteralPath $aclScript) {
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $aclScript -Revert -DataDir (Join-Path $env:LOCALAPPDATA "OpenGuardKids\agent") -ScriptsDir (Join-Path $InstallDir "scripts")
    }

    foreach ($desk in @([Environment]::GetFolderPath("CommonDesktopDirectory"), [Environment]::GetFolderPath("Desktop"))) {
        if ($desk) {
            $lnk = Join-Path $desk "OpenGuard Kids.lnk"
            if (Test-Path -LiteralPath $lnk) { Remove-Item -LiteralPath $lnk -Force -ErrorAction SilentlyContinue }
        }
    }

    Write-Host "[Uninstall] Rollback complete. System DNS, DoH, Firewall, and Task Scheduler restored." -ForegroundColor Green
    exit 0
}

if ([string]::IsNullOrWhiteSpace($ServerUrl)) {
    throw "Parameter -ServerUrl is required (example: -ServerUrl `"https://parent-pc.local:8443`" or `"http://192.168.1.50:8000`")."
}
if ([string]::IsNullOrWhiteSpace($PublicKeyB64)) {
    throw "Parameter -PublicKeyB64 is required (Base64 Ed25519 public key from Parent Host)."
}

$CleanServerUrl = $ServerUrl.Trim().TrimEnd("/")
$SourceAppDir   = Join-Path $PSScriptRoot "OpenGuardKids"
$TargetExePath  = Join-Path $InstallDir "OpenGuardKids.exe"
$TargetScripts  = Join-Path $InstallDir "scripts"

if ([string]::IsNullOrWhiteSpace($DnsInterface)) {
    $activeNic = Get-NetAdapter -ErrorAction SilentlyContinue |
        Where-Object { $_.Status -eq "Up" } |
        Select-Object -First 1 -ExpandProperty Name
    $DnsInterface = if ($activeNic) { [string]$activeNic } else { "Ethernet" }
}

$AgentArgs = "--run --enforce --enable-dns-proxy --configure-system-dns --dns-interface `"$DnsInterface`" --tray --gui --poll-seconds $PollSeconds"

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host " OpenGuard Kids -- Standalone Child PC Installer (.exe)" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

if ($DryRun) {
    Write-Host "[Install DryRun] Source bundle   : $SourceAppDir"
    Write-Host "[Install DryRun] Target install  : $InstallDir"
    Write-Host "[Install DryRun] Target exe      : $TargetExePath"
    Write-Host "[Install DryRun] Backend URL     : $CleanServerUrl"
    Write-Host "[Install DryRun] DNS Interface   : $DnsInterface"
    Write-Host "[Install DryRun] Scheduled Task  : $TaskName (AtLogOn, RunLevel Highest)"
    Write-Host "[Install DryRun] Launch command  : `"$TargetExePath`" $AgentArgs"
    Write-Host "[Install DryRun] Firewall lock   : $EnableFirewallLock"
    exit 0
}

if (-not (Test-Path -LiteralPath (Join-Path $SourceAppDir "OpenGuardKids.exe"))) {
    throw "Bundled application not found at '$SourceAppDir\OpenGuardKids.exe'."
}

# 1. Check Parent Backend health (non-fatal warning if offline right now)
Write-Host "[1/7] Checking Parent Backend at ${CleanServerUrl}/health ..." -ForegroundColor Cyan
try {
    $health = Invoke-RestMethod -Uri "${CleanServerUrl}/health" -TimeoutSec 5
    Write-Host ("      Connected! " + ($health | ConvertTo-Json -Compress)) -ForegroundColor Green
} catch {
    Write-Warning "Could not reach ${CleanServerUrl}/health right now. Continuing installation; verify Parent Backend & LAN firewall before pairing."
}

# 2. Copy standalone OpenGuardKids application & helper scripts to C:\Program Files\OpenGuardKids\
Write-Host "[2/7] Installing application to '$InstallDir'..." -ForegroundColor Cyan
Get-Process -Name "OpenGuardKids" -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
New-Item -ItemType Directory -Path $TargetScripts -Force | Out-Null

Copy-Item -Path (Join-Path $SourceAppDir "*") -Destination $InstallDir -Recurse -Force
foreach ($helper in @("vm-dns-hardening.ps1", "harden-acl.ps1", "harden-firewall-dns.ps1", "restore-dns.ps1")) {
    $srcHelper = Resolve-BundledScriptPath -FileName $helper
    if (Test-Path -LiteralPath $srcHelper) {
        Copy-Item -LiteralPath $srcHelper -Destination (Join-Path $TargetScripts $helper) -Force
    }
}

# 3. Write strictly non-secret public runtime_env.json
Write-Host "[3/7] Writing public runtime_env.json..." -ForegroundColor Cyan
$runtimeConfig = [ordered]@{
    OGK_ENV                      = "production"
    OGK_BACKEND_URL              = $CleanServerUrl
    OGK_ED25519_PUBLIC_KEY_PEM   = $PublicKeyB64.Trim()
    OGK_ED25519_KEY_ID           = $KeyId.Trim()
    OGK_DEVICE_NAME              = $DeviceName.Trim()
    OGK_DNS_INTERFACE            = $DnsInterface
    OPENGUARD_AGENT_POLL_SECONDS = [string]$PollSeconds
}
if (-not [string]::IsNullOrWhiteSpace($TlsPinsSha256)) {
    $runtimeConfig["OGK_TLS_PINS_SHA256"] = $TlsPinsSha256.Trim()
}
if (-not [string]::IsNullOrWhiteSpace($ChildId)) {
    $runtimeConfig["OGK_CHILD_ID"] = $ChildId.Trim()
}
$runtimeJson = ($runtimeConfig | ConvertTo-Json -Depth 3)
$utf8NoBom   = New-Object System.Text.UTF8Encoding($false)

$userDataDir    = Join-Path $env:LOCALAPPDATA "OpenGuardKids\agent"
$programDataDir = Join-Path $env:ProgramData "OpenGuardKids\agent"
New-Item -ItemType Directory -Path $userDataDir -Force | Out-Null
New-Item -ItemType Directory -Path $programDataDir -Force | Out-Null

foreach ($rtPath in @(
    (Join-Path $userDataDir "runtime_env.json"),
    (Join-Path $InstallDir "runtime_env.json"),
    (Join-Path $programDataDir "runtime_env.json")
)) {
    [System.IO.File]::WriteAllText($rtPath, $runtimeJson, $utf8NoBom)
}

# 4. Register elevated Windows Task Scheduler Auto-Start at Logon (zero UAC popup!)
Write-Host "[4/7] Registering elevated Task Scheduler Auto-Start ('$TaskName')..." -ForegroundColor Cyan
try {
    $action    = New-ScheduledTaskAction -Execute $TargetExePath -Argument $AgentArgs -WorkingDirectory $InstallDir
    $trigger   = New-ScheduledTaskTrigger -AtLogOn
    $currentId = [Security.Principal.WindowsIdentity]::GetCurrent().Name
    $principal = New-ScheduledTaskPrincipal -UserId $currentId -LogonType Interactive -RunLevel Highest
    $settings  = New-ScheduledTaskSettingsSet `
        -AllowStartIfOnBatteries `
        -DontStopIfGoingOnBatteries `
        -ExecutionTimeLimit ([TimeSpan]::Zero) `
        -MultipleInstances IgnoreNew `
        -StartWhenAvailable
    Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger $trigger -Principal $principal -Settings $settings -Force | Out-Null
} catch {
    $trCmd = "`"$TargetExePath`" $AgentArgs"
    & schtasks.exe /Create /F /TN $TaskName /SC ONLOGON /RL HIGHEST /TR $trCmd | Out-Null
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to register scheduled task '$TaskName'."
    }
}

# 5. Apply browser DoH hardening, NTFS ACL protection, and optional Firewall DNS lock
Write-Host "[5/7] Applying DNS/DoH & NTFS ACL hardening..." -ForegroundColor Cyan
$dohInstalled = Join-Path $TargetScripts "vm-dns-hardening.ps1"
if (Test-Path -LiteralPath $dohInstalled) {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $dohInstalled
}

$aclInstalled = Join-Path $TargetScripts "harden-acl.ps1"
if (Test-Path -LiteralPath $aclInstalled) {
    & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $aclInstalled -Force -DataDir $userDataDir -ScriptsDir $TargetScripts
}

if ($EnableFirewallLock) {
    Write-Host "      Enabling anti-bypass Windows Firewall DNS/DoH lock..." -ForegroundColor Cyan
    $fwInstalled = Join-Path $TargetScripts "harden-firewall-dns.ps1"
    if (Test-Path -LiteralPath $fwInstalled) {
        & powershell.exe -NoProfile -ExecutionPolicy Bypass -File $fwInstalled -AgentExePath $TargetExePath
    }
}

# 6. Create Desktop Shortcut (`OpenGuard Kids.lnk`) with RunAsAdministrator bit
Write-Host "[6/7] Creating 'OpenGuard Kids' Desktop Shortcut..." -ForegroundColor Cyan
$desktopDir = [Environment]::GetFolderPath("CommonDesktopDirectory")
if ([string]::IsNullOrWhiteSpace($desktopDir) -or -not (Test-Path -LiteralPath $desktopDir)) {
    $desktopDir = [Environment]::GetFolderPath("Desktop")
}
$lnkPath  = Join-Path $desktopDir "OpenGuard Kids.lnk"
$shell    = New-Object -ComObject WScript.Shell
$shortcut = $shell.CreateShortcut($lnkPath)
$shortcut.TargetPath       = $TargetExePath
$shortcut.Arguments        = $AgentArgs
$shortcut.WorkingDirectory = $InstallDir
$shortcut.IconLocation     = "$TargetExePath,0"
$shortcut.Description      = "OpenGuard Kids - Guardy Companion"
$shortcut.Save()

$lnkBytes = [System.IO.File]::ReadAllBytes($lnkPath)
$lnkBytes[0x15] = $lnkBytes[0x15] -bor 0x20
[System.IO.File]::WriteAllBytes($lnkPath, $lnkBytes)

# 7. Launch OpenGuardKids.exe (opens Guardy GUI Pairing Wizard automatically if unpaired!)
if (-not $NoLaunch) {
    Write-Host "[7/7] Launching OpenGuardKids.exe..." -ForegroundColor Green
    Start-Process -FilePath $TargetExePath -ArgumentList $AgentArgs -WorkingDirectory $InstallDir
} else {
    Write-Host "[7/7] -NoLaunch specified; start 'OpenGuard Kids' from the Desktop or reboot." -ForegroundColor Yellow
}

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host " INSTALLATION COMPLETE!" -ForegroundColor Green
Write-Host "   - Installed exe  : $TargetExePath" -ForegroundColor White
Write-Host "   - Auto-start task: $TaskName (AtLogOn, Highest privileges, zero UAC prompt)" -ForegroundColor White
Write-Host "   - If unpaired, Guardy GUI Pairing Wizard opens automatically." -ForegroundColor White
Write-Host "   - Rollback anytime: .\Install-OpenGuardKids.ps1 -Uninstall" -ForegroundColor White
Write-Host "============================================================" -ForegroundColor Green
'@
}

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host " OpenGuard Kids -- Standalone Child .EXE Packager" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# 1. Verify required source files & scripts
Write-Host "[1/4] Checking packaging prerequisites..." -ForegroundColor Cyan
foreach ($requiredFile in @($EntryMainPath, $SpecPath, $DataJsonPath)) {
    if (-not (Test-Path -LiteralPath $requiredFile)) {
        throw "Required source file missing: $requiredFile"
    }
    Write-Host "      Found: $requiredFile"
}

foreach ($scriptName in $RequiredHelperScripts) {
    $scriptFullPath = Join-Path $ScriptsDir $scriptName
    if (-not (Test-Path -LiteralPath $scriptFullPath)) {
        throw "Required helper script missing: $scriptFullPath"
    }
    Write-Host "      Found helper script: $scriptFullPath"
}

# Validate generated Install-OpenGuardKids.ps1 syntax via PowerShell 5.1 AST Parser
$InstallerContent = Get-ChildInstallerScriptTemplate
$tokens = $null
$parseErrors = $null
[System.Management.Automation.Language.Parser]::ParseInput($InstallerContent, [ref]$tokens, [ref]$parseErrors) | Out-Null
if ($parseErrors -and $parseErrors.Count -gt 0) {
    $errMsg = ($parseErrors | ForEach-Object { $_.ToString() }) -join "; "
    throw "Generated Install-OpenGuardKids.ps1 failed AST validation: $errMsg"
}
Write-Host "      Validated Install-OpenGuardKids.ps1 AST syntax (0 errors)."

$BuiltAppDir   = Join-Path $ResolvedDistRoot "OpenGuardKids"
$BuiltExePath  = Join-Path $BuiltAppDir "OpenGuardKids.exe"
$BundleDir     = Join-Path $ResolvedDistRoot "OpenGuardKids-Child-Installer"
$BundleAppDir  = Join-Path $BundleDir "OpenGuardKids"
$BundleScripts = Join-Path $BundleDir "scripts"
$BundleInstall = Join-Path $BundleDir "Install-OpenGuardKids.ps1"

$HasVenvPython = Test-Path -LiteralPath $VenvPython -ErrorAction SilentlyContinue
$HasPyInstaller = $false
if ($HasVenvPython) {
    & $VenvPython -c "import importlib.util, sys; sys.exit(0 if importlib.util.find_spec('PyInstaller') else 1)"
    if ($LASTEXITCODE -eq 0) {
        $HasPyInstaller = $true
    }
}

if ($IsPreview) {
    Write-Host ""
    Write-Host "[Build DryRun / CheckOnly] Prerequisites validated!" -ForegroundColor Green
    Write-Host "  - Venv Python     : $VenvPython (present=$HasVenvPython)"
    Write-Host "  - PyInstaller     : installed=$HasPyInstaller"
    Write-Host "  - PyInstaller Spec: $SpecPath"
    Write-Host "  - Build Command   : `"$VenvPython`" -m PyInstaller --noconfirm --clean --distpath `"$ResolvedDistRoot`" --workpath `"$ResolvedWorkRoot`" `"$SpecPath`""
    Write-Host "  - Built Exe       : $BuiltExePath"
    Write-Host "  - Installer Bundle: $BundleDir"
    Write-Host "      * $BundleAppDir\OpenGuardKids.exe"
    Write-Host "      * $BundleInstall"
    foreach ($s in $RequiredHelperScripts) {
        Write-Host "      * $BundleScripts\$s"
    }
    exit 0
}

if (-not $HasVenvPython) {
    throw "Agent virtual environment Python not found at '$VenvPython'. Create agent\venv first (python -m venv agent\venv; .\agent\venv\Scripts\pip install -r agent\requirements.txt)."
}

# 2. Ensure PyInstaller is installed inside agent\venv
Write-Host "[2/4] Ensuring PyInstaller is installed in '$ResolvedVenvDir'..." -ForegroundColor Cyan
if (-not $HasPyInstaller) {
    if ($SkipPyInstallerInstall) {
        throw "PyInstaller is not installed in '$ResolvedVenvDir' and -SkipPyInstallerInstall was set."
    }
    & $VenvPython -m pip install pyinstaller
    if ($LASTEXITCODE -ne 0) {
        throw "Failed to install pyinstaller into '$ResolvedVenvDir'."
    }
}

# 3. Run PyInstaller using agent\openguard_kids.spec
Write-Host "[3/4] Building windowless OpenGuardKids.exe with PyInstaller..." -ForegroundColor Cyan
New-Item -ItemType Directory -Path $ResolvedDistRoot -Force | Out-Null
New-Item -ItemType Directory -Path $ResolvedWorkRoot -Force | Out-Null

Push-Location $RepoRoot
try {
    & $VenvPython -m PyInstaller --noconfirm --clean --distpath $ResolvedDistRoot --workpath $ResolvedWorkRoot $SpecPath
    if ($LASTEXITCODE -ne 0) {
        throw "PyInstaller build failed with exit code $LASTEXITCODE."
    }
} finally {
    Pop-Location
}

if (-not (Test-Path -LiteralPath $BuiltExePath)) {
    throw "Expected built executable was not produced at '$BuiltExePath'."
}

# 4. Assemble ready-to-copy dist\OpenGuardKids-Child-Installer\ folder
Write-Host "[4/4] Assembling Child PC installer bundle at '$BundleDir'..." -ForegroundColor Cyan
if (Test-Path -LiteralPath $BundleDir) {
    Remove-Item -LiteralPath $BundleDir -Recurse -Force
}
New-Item -ItemType Directory -Path $BundleDir -Force | Out-Null
New-Item -ItemType Directory -Path $BundleAppDir -Force | Out-Null
New-Item -ItemType Directory -Path $BundleScripts -Force | Out-Null

Copy-Item -Path (Join-Path $BuiltAppDir "*") -Destination $BundleAppDir -Recurse -Force
foreach ($scriptName in $RequiredHelperScripts) {
    Copy-Item -LiteralPath (Join-Path $ScriptsDir $scriptName) -Destination (Join-Path $BundleScripts $scriptName) -Force
}

$utf8NoBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText($BundleInstall, $InstallerContent, $utf8NoBom)

Write-Host ""
Write-Host "============================================================" -ForegroundColor Green
Write-Host " BUILD COMPLETE!" -ForegroundColor Green
Write-Host "   - Standalone Exe : $BuiltExePath" -ForegroundColor White
Write-Host "   - Ready Bundle   : $BundleDir" -ForegroundColor White
Write-Host "   - Copy '$BundleDir' to the Child Windows PC and run (Admin):" -ForegroundColor White
Write-Host "     .\Install-OpenGuardKids.ps1 -ServerUrl `"https://<PARENT_IP>:8443`" -PublicKeyB64 `"<PUB_KEY_B64>`" -EnableFirewallLock" -ForegroundColor Yellow
Write-Host "============================================================" -ForegroundColor Green
exit 0
