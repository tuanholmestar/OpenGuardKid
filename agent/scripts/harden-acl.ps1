<#
.SYNOPSIS
    Hardens NTFS ACL permissions on OpenGuard Kids Agent runtime data and scripts.

.DESCRIPTION
    Protects `dns_backup.json`, the local SQLite cache/outbox database
    (`openguard-agent.sqlite3` + WAL/SHM files), pairing metadata, and helper
    PowerShell scripts (`agent\scripts\`) against tampering by a Standard Windows
    user account.

    Uses `icacls` with locale-independent well-known Windows SIDs:
      - NT AUTHORITY\SYSTEM   (*S-1-5-18)     : Full Control (OI)(CI)F
      - BUILTIN\Administrators (*S-1-5-32-544): Full Control (OI)(CI)F
      - BUILTIN\Users         (*S-1-5-32-545) : Read & Execute only (OI)(CI)RX
                                                (or omitted when -NoUsersRead is set)

    Removes inherited user-profile write/modify ACEs (`/inheritance:r`) so a
    Standard user cannot overwrite `dns_backup.json`, tamper with cached policies
    in SQLite, or modify administrative recovery scripts.

.PARAMETER DataDir
    Path to the Agent runtime data directory.
    Defaults to: $env:LOCALAPPDATA\OpenGuardKids\agent

.PARAMETER ScriptsDir
    Path to the Agent scripts directory.
    Defaults to: the directory containing this script (`agent\scripts`).

.PARAMETER NoUsersRead
    Omit Read-only (`RX`) access for `BUILTIN\Users` so only `SYSTEM` and
    `Administrators` have any access to the hardened directories.

.PARAMETER DryRun
    Print the exact `icacls` commands that would be executed without modifying
    the filesystem or requiring Administrator elevation.

.PARAMETER Revert
    Re-enable NTFS inheritance (`/inheritance:e`) and reset ACLs (`/reset /T`)
    on target directories back to their inherited defaults.

.EXAMPLE
    .\agent\scripts\harden-acl.ps1 -DryRun
    .\agent\scripts\harden-acl.ps1
    .\agent\scripts\harden-acl.ps1 -DataDir "C:\ProgramData\OpenGuardKids\agent"
    .\agent\scripts\harden-acl.ps1 -Revert
#>
[CmdletBinding()]
param(
    [string]$DataDir = (Join-Path $env:LOCALAPPDATA "OpenGuardKids\agent"),
    [string]$ScriptsDir = "",
    [switch]$NoUsersRead,
    [switch]$DryRun,
    [switch]$Revert,
    [switch]$Force
)

$ErrorActionPreference = "Stop"

if (-not $ScriptsDir -or $ScriptsDir.Trim() -eq "") {
    $ScriptsDir = $PSScriptRoot
}

# Well-known Windows SIDs (locale-independent across all Windows languages)
$SidSystem         = "*S-1-5-18"     # NT AUTHORITY\SYSTEM
$SidAdministrators = "*S-1-5-32-544" # BUILTIN\Administrators
$SidUsers          = "*S-1-5-32-545" # BUILTIN\Users

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Invoke-IcaclsCommand {
    param(
        [Parameter(Mandatory = $true)][string[]]$Arguments
    )

    $display = "icacls " + (($Arguments | ForEach-Object {
        if ($_ -match "\s") { "`"$_`"" } else { $_ }
    }) -join " ")

    if ($DryRun) {
        Write-Host "[ACL DryRun] $display"
        return $true
    }

    Write-Host "[ACL] Executing: $display"
    & icacls @Arguments | Out-Null
    if ($LASTEXITCODE -ne 0) {
        Write-Warning "[ACL] icacls exited with code $LASTEXITCODE for: $display"
        return $false
    }
    return $true
}

function Protect-DirectoryAcl {
    param(
        [Parameter(Mandatory = $true)][string]$TargetDir,
        [Parameter(Mandatory = $true)][string]$Label,
        [bool]$CreateIfMissing = $false
    )

    if (-not $TargetDir -or $TargetDir.Trim() -eq "") {
        return $true
    }

    $resolvedTarget = $TargetDir.Trim()
    $exists = Test-Path -LiteralPath $resolvedTarget

    if (-not $exists) {
        if ($Revert) {
            if (-not $DryRun) {
                Write-Host "[ACL] Skipping $Label ($resolvedTarget): path does not exist."
                return $true
            }
        } elseif ($CreateIfMissing) {
            if ($DryRun) {
                Write-Host "[ACL DryRun] New-Item -ItemType Directory -Path `"$resolvedTarget`" -Force"
            } else {
                New-Item -ItemType Directory -Path $resolvedTarget -Force | Out-Null
                $exists = $true
            }
        } else {
            Write-Warning "[ACL] Skipping $Label ($resolvedTarget): directory not found."
            return $false
        }
    }

    if ($Revert) {
        Write-Host "[ACL] Reverting ACLs on $Label ($resolvedTarget) to inherited defaults..."
        $ok1 = Invoke-IcaclsCommand -Arguments @($resolvedTarget, "/inheritance:e", "/C")
        $ok2 = Invoke-IcaclsCommand -Arguments @($resolvedTarget, "/reset", "/T", "/C", "/Q")
        return ($ok1 -and $ok2)
    }

    Write-Host "[ACL] Hardening $Label ($resolvedTarget)..."
    $grantArgs = @(
        $resolvedTarget,
        "/inheritance:r",
        "/grant:r",
        "${SidSystem}:(OI)(CI)F",
        "${SidAdministrators}:(OI)(CI)F"
    )
    if (-not $NoUsersRead) {
        $grantArgs += "${SidUsers}:(OI)(CI)RX"
    }
    $grantArgs += "/C"

    $okRoot = Invoke-IcaclsCommand -Arguments $grantArgs

    # Reset any explicit ACEs on child files (dns_backup.json, *.sqlite3, *.ps1)
    # so they cleanly inherit ONLY the hardened root directory DACL.
    $childWildcard = Join-Path $resolvedTarget "*"
    $hasChildren = $DryRun -or ($exists -and @(Get-ChildItem -LiteralPath $resolvedTarget -Force -ErrorAction SilentlyContinue).Count -gt 0)
    $okChildren = $true
    if ($hasChildren) {
        $okChildren = Invoke-IcaclsCommand -Arguments @($childWildcard, "/reset", "/T", "/C", "/Q")
    }

    if (-not $DryRun -and $exists) {
        Write-Host "[ACL] Resulting DACL for ${Label}:"
        & icacls $resolvedTarget
    }

    return ($okRoot -and $okChildren)
}

Write-Host "============================================================"
Write-Host "OpenGuard Kids -- Agent Data & Script NTFS ACL Hardening"
Write-Host "============================================================"

if (-not $DryRun -and -not (Test-IsAdministrator)) {
    Write-Error "harden-acl.ps1 must be run from an elevated Administrator PowerShell session (or pass -DryRun to preview commands)."
    exit 1
}

# Explicit confirmation for destructive ACL changes (unless -Force for automation,
# or -DryRun/-Revert which do not apply new ACLs).
if (-not $DryRun -and -not $Revert -and -not $Force) {
    if (-not [Environment]::UserInteractive) {
        Write-Error "[ACL] Refusing to apply ACL changes non-interactively without -Force."
        exit 1
    }
    $answer = Read-Host "This modifies NTFS ACLs on the agent data/scripts directories. Type APPLY to continue"
    if ($answer -cne "APPLY") {
        Write-Host "[ACL] Aborted by user."
        exit 0
    }
}

$dataOk = Protect-DirectoryAcl -TargetDir $DataDir -Label "Agent DataDir" -CreateIfMissing $true
$scriptsOk = Protect-DirectoryAcl -TargetDir $ScriptsDir -Label "Agent ScriptsDir" -CreateIfMissing $false

if (-not ($dataOk -and $scriptsOk)) {
    Write-Error "[ACL] One or more ACL operations reported an error."
    exit 1
}

if ($DryRun) {
    Write-Host "[ACL DryRun] Preview complete (no filesystem permissions were modified)."
} elseif ($Revert) {
    Write-Host "[ACL] Reverted ACLs on DataDir and ScriptsDir to inherited defaults."
} else {
    Write-Host "[ACL] Hardening complete: only SYSTEM and Administrators have write/modify access."
}
exit 0
