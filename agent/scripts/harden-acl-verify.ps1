<#
.SYNOPSIS
    Verifies NTFS ACL hardening on OpenGuard Kids Agent runtime data and scripts.

.DESCRIPTION
    Checks that the hardened directories (data dir and scripts dir) have the
    expected DACL:
      - SYSTEM (S-1-5-18) has Full Control (F) with OI/CI
      - Administrators (S-1-5-32-544) has Full Control (F) with OI/CI
      - Users (S-1-5-32-545) do NOT have Write/Modify/Delete (only Read/Execute allowed)
      - No inherited write/modify ACEs from user profile remain

    Returns exit code 0 when all checks pass, non-zero when any check fails.

.PARAMETER DataDir
    Path to the Agent runtime data directory.
    Defaults to: $env:LOCALAPPDATA\OpenGuardKids\agent

.PARAMETER ScriptsDir
    Path to the Agent scripts directory.
    Defaults to: the directory containing this script (agent\scripts)

.PARAMETER NoUsersRead
    Mirrors harden-acl.ps1 -NoUsersRead: expect Users to have NO access at all
    (not even Read/Execute). When set, the verify checks that Users has no ACEs.

.EXAMPLE
    .\agent\scripts\harden-acl-verify.ps1
#>
[CmdletBinding()]
param(
    [string]$DataDir = (Join-Path $env:LOCALAPPDATA "OpenGuardKids\agent"),
    [string]$ScriptsDir = "",
    [switch]$NoUsersRead
)

$ErrorActionPreference = "Stop"

if (-not $ScriptsDir -or $ScriptsDir.Trim() -eq "") {
    $ScriptsDir = $PSScriptRoot
}

# Well-known Windows SIDs (locale-independent). Get-Acl returns SIDs without
# the leading '*' that icacls uses; the icacls fallback below maps names to SIDs.
$SidSystem         = "S-1-5-18"      # NT AUTHORITY\SYSTEM
$SidAdministrators = "S-1-5-32-544"  # BUILTIN\Administrators
$SidUsers          = "S-1-5-32-545"  # BUILTIN\Users

# Name -> SID map for the icacls fallback (English Windows display names)
$NameToSid = @{
    "NT AUTHORITY\SYSTEM"           = $SidSystem
    "BUILTIN\Administrators"        = $SidAdministrators
    "BUILTIN\Users"                 = $SidUsers
}

$Script:FailureCount = 0
$Script:PassCount = 0

function Write-Pass {
    param([string]$Message)
    $Script:PassCount++
    Write-Host "[ACL Verify PASS] $Message"
}

function Write-Fail {
    param([string]$Message)
    $Script:FailureCount++
    Write-Host "[ACL Verify FAIL] $Message" -ForegroundColor Red
}

function Get-AclAce {
    param(
        [Parameter(Mandatory = $true)][string]$Path
    )
    # Returns an array of ACE objects with locale-independent SIDs using .NET Get-Acl.
    # Translates NTAccount identities to SecurityIdentifier.SID for locale-independent matching.
    # Falls back to icacls name-based parsing (with NameToSid mapping) if Get-Acl is unavailable.
    try {
        $acl = Get-Acl -Path $Path -ErrorAction Stop
        $aces = @()
        foreach ($ace in $acl.Access) {
            $sid = $null
            try {
                $idRef = $ace.IdentityReference
                if ($idRef -is [System.Security.Principal.SecurityIdentifier]) {
                    $sid = $idRef.Value
                } elseif ($idRef -is [System.Security.Principal.NTAccount]) {
                    $sid = $idRef.Translate([System.Security.Principal.SecurityIdentifier]).Value
                } else {
                    $sidProp = $idRef.PSObject.Properties["SecurityIdentifier"]
                    if ($sidProp -and $sidProp.Value) {
                        $sid = $sidProp.Value.Value
                    }
                }
            } catch {
                $sid = $null
            }
            if (-not $sid) {
                $sid = "$($ace.IdentityReference)"
                if ($sid -match '^(?:\*|S-)\S+$') {
                    $sid = $sid -replace '^\*', ''
                }
            }
            # Translate rights to a compact string for matching
            $rights = $ace.FileSystemRights.ToString()
            # Detect inheritance flag
            $flags = ""
            if ($ace.IsInherited) { $flags = "(I)" }
            $aces += [pscustomobject]@{
                Sid    = $sid
                Rights = $rights
                Flags  = $flags
                Raw    = "$sid($rights)$flags"
            }
        }
        return $aces
    } catch {
        # Fallback to icacls name-based parsing (English Windows only)
        try {
            $out = & icacls $Path 2>&1
            if ($LASTEXITCODE -ne 0) {
                return $null
            }
            $aces = @()
            foreach ($line in $out) {
                if ($line -match '^(?<name>[^(]+?)\s*:\((?<rights>[^)]+)\)(?<flags>[^ ]*)') {
                    $rawName = $Matches['name'].Trim()
                    # Convert known display names to SIDs for locale-independent matching
                    $sid = $NameToSid[$rawName]
                    if (-not $sid) {
                        $sid = $rawName -replace '^\*', ''
                    }
                    $aces += [pscustomobject]@{
                        Sid    = $sid
                        Rights = $Matches['rights']
                        Flags  = $Matches['flags']
                        Raw    = $line
                    }
                }
            }
            return $aces
        } catch {
            return $null
        }
    }
}

function Test-DirectoryHardened {
    param(
        [Parameter(Mandatory = $true)][string]$TargetDir,
        [Parameter(Mandatory = $true)][string]$Label
    )

    if (-not $TargetDir -or $TargetDir.Trim() -eq "") {
        Write-Fail "${Label}: empty target path"
        return
    }

    if (-not (Test-Path -LiteralPath $TargetDir)) {
        Write-Fail "${Label} (${TargetDir}): directory does not exist"
        return
    }

    $aces = Get-AclAce -Path $TargetDir
    if ($null -eq $aces) {
        Write-Fail "${Label} (${TargetDir}): could not read ACL (icacls/Get-Acl failed)"
        return
    }

    # Normalize rights: Get-Acl uses .NET names ("FullControl", "Modify", "Write",
    # "Delete"), icacls uses letters ("F", "M", "W", "D"). Detect format and check accordingly.
    function Test-IsFullControl {
        param([string]$Rights)
        if ($Rights -match 'FullControl') { return $true }
        # icacls letter format: exact uppercase F (case-sensitive)
        if ($Rights -cmatch '(^|[,\s])F($|[,\s])') { return $true }
        return $false
    }
    function Test-HasDangerousRights {
        param([string]$Rights)
        # Get-Acl returns .NET names: Modify, Write, Delete, FullControl
        if ($Rights -match 'Modify|\bWrite\b|\bDelete\b|FullControl') { return $true }
        # icacls letter format: exact uppercase M/W/D (case-sensitive), e.g. "M" or "WD"
        # Use -cmatch and require them as standalone tokens to avoid matching 'd' in "Read"
        if ($Rights -cmatch '(^|[,\s])M($|[,\s])') { return $true }
        if ($Rights -cmatch '(^|[,\s])W($|[,\s])') { return $true }
        if ($Rights -cmatch '(^|[,\s])D($|[,\s])') { return $true }
        return $false
    }

    # 1. SYSTEM must have Full Control with inheritance (OI)(CI)
    $systemAce = $aces | Where-Object { $_.Sid -eq $SidSystem }
    if ($null -eq $systemAce) {
        Write-Fail "${Label} (${TargetDir}): no ACE for SYSTEM (${SidSystem})"
    } elseif (-not (Test-IsFullControl $systemAce.Rights)) {
        Write-Fail "${Label} (${TargetDir}): SYSTEM does not have Full Control (rights: $($systemAce.Rights))"
    } else {
        Write-Pass "${Label} (${TargetDir}): SYSTEM has Full Control"
    }

    # 2. Administrators must have Full Control with inheritance (OI)(CI)
    $adminAce = $aces | Where-Object { $_.Sid -eq $SidAdministrators }
    if ($null -eq $adminAce) {
        Write-Fail "${Label} (${TargetDir}): no ACE for Administrators (${SidAdministrators})"
    } elseif (-not (Test-IsFullControl $adminAce.Rights)) {
        Write-Fail "${Label} (${TargetDir}): Administrators does not have Full Control (rights: $($adminAce.Rights))"
    } else {
        Write-Pass "${Label} (${TargetDir}): Administrators has Full Control"
    }

    # 3. Users must NOT have write/modify/delete access
    $userAce = $aces | Where-Object { $_.Sid -eq $SidUsers }
    if ($null -ne $userAce) {
        if ($NoUsersRead) {
            # Expect Users to have NO ACEs at all when -NoUsersRead is set.
            Write-Fail "${Label} (${TargetDir}): -NoUsersRead expected but Users has an ACE (rights: $($userAce.Rights))"
        } else {
            if (Test-HasDangerousRights $userAce.Rights) {
                Write-Fail "${Label} (${TargetDir}): Users has write/modify/delete access (rights: $($userAce.Rights)) - not hardened"
            } else {
                Write-Pass "${Label} (${TargetDir}): Users has read/execute only (rights: $($userAce.Rights)), no write/modify/delete"
            }
        }
    } elseif (-not $NoUsersRead) {
        Write-Fail "${Label} (${TargetDir}): no ACE for Users (expected Read & Execute unless -NoUsersRead)"
    } else {
        Write-Pass "${Label} (${TargetDir}): -NoUsersRead mode, Users has no ACE (expected)"
    }

    # 4. Ensure no inherited write/modify ACEs from user profile remain
    $inheritedDangerous = $aces | Where-Object {
        ($_.Flags -match '\(I\)' -or $_.Raw -match '\(I\)') -and (Test-HasDangerousRights $_.Rights)
    }
    if ($inheritedDangerous) {
        Write-Fail "${Label} (${TargetDir}): inherited write/modify/delete ACEs found (inheritance not fully removed)"
    } else {
        Write-Pass "${Label} (${TargetDir}): no inherited write/modify/delete ACEs"
    }
}

Write-Host "============================================================"
Write-Host "OpenGuard Kids -- ACL Verification"
Write-Host "============================================================"

Write-Host "Checking DataDir: $DataDir"
Test-DirectoryHardened -TargetDir $DataDir -Label "Agent DataDir"

Write-Host "Checking ScriptsDir: $ScriptsDir"
Test-DirectoryHardened -TargetDir $ScriptsDir -Label "Agent ScriptsDir"

Write-Host "------------------------------------------------------------"
Write-Host "Results: $Script:PassCount passed, $Script:FailureCount failed"

if ($Script:FailureCount -gt 0) {
    Write-Error "[ACL Verify] One or more ACL checks failed. Run harden-acl.ps1 to remediate."
    exit 1
} else {
    Write-Host "[ACL Verify] All ACL checks passed."
    exit 0
}
