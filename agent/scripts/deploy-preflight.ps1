<#
.SYNOPSIS
    OpenGuard Kids deployment preflight: verify the child Windows account is a
    standard (non-Administrator) account and optionally harden/verify the agent
    data/scripts ACLs.

.DESCRIPTION
    Step 1 (always, read-only): verify the configured child account exists and is
    NOT a member of the local Administrators group. The check is SID-based and
    locale-independent (the Administrators group name is resolved from its
    well-known SID S-1-5-32-544, and membership is compared by SID). If the account
    is an Administrator or cannot be determined, the preflight fails with remediation
    instructions. It never modifies the current user and never silently removes
    privileges from an existing account.

    Step 2 (only with -ApplyAcl -Force): harden the agent data/scripts directories
    with harden-acl.ps1 and verify with harden-acl-verify.ps1. By default the
    preflight is CHECKS-ONLY and performs NO ACL changes, so it is safe to run on a
    development machine.

.PARAMETER ChildAccount
    The configured child Windows account name. Defaults to $env:OPENGUARD_CHILD_ACCOUNT.

.PARAMETER DataDir
    Agent runtime data directory. Defaults to %LOCALAPPDATA%\OpenGuardKids\agent.

.PARAMETER ScriptsDir
    Agent scripts directory. Defaults to this script's directory (agent\scripts).

.PARAMETER ApplyAcl
    Actually apply ACL hardening (requires -Force as well).

.PARAMETER Force
    Allow non-interactive ACL application (automation). Without -Force, applying
    ACLs still requires interactive confirmation via harden-acl.ps1.

.EXAMPLE
    .\agent\scripts\deploy-preflight.ps1 -ChildAccount "child1"

.EXAMPLE
    .\agent\scripts\deploy-preflight.ps1 -ChildAccount "child1" -ApplyAcl -Force
#>
[CmdletBinding()]
param(
    [string]$ChildAccount = $env:OPENGUARD_CHILD_ACCOUNT,
    [string]$DataDir = (Join-Path $env:LOCALAPPDATA "OpenGuardKids\agent"),
    [string]$ScriptsDir = $PSScriptRoot,
    [switch]$ApplyAcl,
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$script:failures = @()

function Write-Pass([string]$Message) { Write-Host "[PREFLIGHT PASS] $Message" }
function Write-Fail([string]$Message) {
    Write-Host "[PREFLIGHT FAIL] $Message" -ForegroundColor Red
    $script:failures += $Message
}

function Resolve-ChildSid([string]$Account) {
    try {
        $nt = New-Object System.Security.Principal.NTAccount($Account)
        return $nt.Translate([System.Security.Principal.SecurityIdentifier]).Value
    } catch {
        return $null
    }
}

# --- Step 1: child account must NOT be in the local Administrators group ---
if (-not $ChildAccount) {
    Write-Fail "No child account configured (provide -ChildAccount or set OPENGUARD_CHILD_ACCOUNT)."
} else {
    $childSid = Resolve-ChildSid $ChildAccount
    if (-not $childSid) {
        Write-Fail "Child account '$ChildAccount' could not be resolved (does it exist?)."
    } else {
        $adminGroupSid = "S-1-5-32-544"  # BUILTIN\Administrators (locale-independent)
        $adminGroupName = $null
        try {
            $adminGroupName = (New-Object System.Security.Principal.SecurityIdentifier($adminGroupSid)).Translate([System.Security.Principal.NTAccount]).Value
        } catch { }
        $adminMembers = @()
        if ($adminGroupName) {
            try {
                $adminMembers = Get-LocalGroupMember -Group $adminGroupName -ErrorAction Stop | ForEach-Object { $_.SID.Value }
            } catch {
                Write-Fail "Could not enumerate local Administrators group members."
            }
        }
        if ($adminMembers -contains $childSid) {
            Write-Fail "Child account '$ChildAccount' ($childSid) is a member of the local Administrators group. It must be a standard account. Remediation: create/use a standard (non-admin) child account for the agent; do not modify the current user or silently remove privileges from an existing account."
        } else {
            Write-Pass "Child account '$ChildAccount' ($childSid) is not a local Administrator."
        }
    }
}

# --- Step 2: optional ACL hardening/verification (explicit & confirmed) ---
if ($ApplyAcl) {
    if (-not $Force) {
        Write-Fail "-ApplyAcl requires -Force (or interactive confirmation) to apply ACL changes."
    } else {
        if (-not (Test-Path -LiteralPath $DataDir)) { Write-Fail "DataDir not found: $DataDir" }
        if (-not (Test-Path -LiteralPath $ScriptsDir)) { Write-Fail "ScriptsDir not found: $ScriptsDir" }
        if ($script:failures.Count -eq 0) {
            & (Join-Path $PSScriptRoot "harden-acl.ps1") -DataDir $DataDir -ScriptsDir $ScriptsDir -Force
            if ($LASTEXITCODE -ne 0) { Write-Fail "harden-acl.ps1 failed to apply ACL hardening." }
            & (Join-Path $PSScriptRoot "harden-acl-verify.ps1") -DataDir $DataDir -ScriptsDir $ScriptsDir
            if ($LASTEXITCODE -ne 0) { Write-Fail "harden-acl-verify.ps1 reported ACL problems." }
            else { Write-Pass "Agent ACLs hardened and verified." }
        }
    }
} else {
    Write-Host "[PREFLIGHT] ACL hardening skipped (checks-only). Re-run with -ApplyAcl -Force to apply and verify."
}

if ($script:failures.Count -gt 0) {
    Write-Host "`n[PREFLIGHT] FAILED with $($script:failures.Count) issue(s)."
    exit 1
}
Write-Host "`n[PREFLIGHT] All checks passed."
exit 0