<#
.SYNOPSIS
    Reversible anti-bypass Windows Defender Firewall DNS/DoH lock for OpenGuard Kids.

.DESCRIPTION
    Prevents browsers (Chrome, Edge, Firefox, Brave, Opera) from bypassing the
    OpenGuard Kids Local DNS Proxy (127.0.0.1:53) via direct external DNS (UDP/TCP 53)
    or encrypted DNS-over-HTTPS / DNS-over-QUIC / DNS-over-TLS (TCP/UDP 443 & 853)
    to well-known public resolvers.

    IMPORTANT WINDOWS FIREWALL DESIGN:
    In Windows Filtering Platform (WFP), outbound Block rules ALWAYS override Allow
    rules unless IPsec OverrideBlockRules is used. Therefore, this script NEVER creates
    an unscoped blanket Block rule on port 53 (which would lock out OpenGuardKids.exe
    and Windows Dnscache). Instead:
      1. Creates explicit Allow rules (`OpenGuardKids-DNS-Allow-Agent*`) on outbound
         UDP/TCP port 53 for `-AgentExePath`.
      2. Scopes EVERY outbound Block rule strictly to detected browser executables
         (`-Program <browser.exe>`), blocking:
           - TCP & UDP ports 443, 853 to public DoH/DoQ/DoT resolver IPs
             (1.1.1.1, 1.0.0.1, 8.8.8.8, 8.8.4.4, 9.9.9.9, 149.112.112.112 + IPv6).
           - Direct UDP & TCP port 53 to all non-loopback addresses (excluding
             127.0.0.0/8 and ::1 so Chromium's built-in stub resolver can still
             query 127.0.0.1:53).

    Pass `-Revert` at any time to cleanly remove all `OpenGuardKids-DNS-*` rules.

.PARAMETER AgentExePath
    Path to the OpenGuard Kids executable (`OpenGuardKids.exe` or `pythonw.exe`).
    Auto-detected if omitted.

.PARAMETER BrowserExePaths
    Optional explicit list of browser executable paths to lock. When omitted,
    auto-detects installed Chrome, Edge, Firefox, Brave, and Opera paths.

.PARAMETER IncludeNslookup
    Optional switch to also block direct external (non-loopback) UDP/TCP 53 queries
    from `nslookup.exe` while still permitting `nslookup` against 127.0.0.1.

.PARAMETER DryRun
    Print exact `New-NetFirewallRule` / `Remove-NetFirewallRule` commands without
    modifying Windows Firewall or requiring Administrator privileges.

.PARAMETER Revert
    Remove all `OpenGuardKids-DNS-*` firewall rules (group `OpenGuardKids-DNS`).

.EXAMPLE
    .\agent\scripts\harden-firewall-dns.ps1 -DryRun
    .\agent\scripts\harden-firewall-dns.ps1
    .\agent\scripts\harden-firewall-dns.ps1 -AgentExePath "C:\Program Files\OpenGuardKids\OpenGuardKids.exe"
    .\agent\scripts\harden-firewall-dns.ps1 -Revert
#>
[CmdletBinding()]
param(
    [string]$AgentExePath = "",
    [string[]]$BrowserExePaths = @(),
    [switch]$IncludeNslookup,
    [switch]$DryRun,
    [switch]$Revert
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$FirewallGroup = "OpenGuardKids-DNS"
$RulePrefix    = "OpenGuardKids-DNS-"

# Well-known public DoH / DoQ / DoT resolver IPs (Cloudflare, Google, Quad9)
$PublicDohResolverIps = @(
    "1.1.1.1",
    "1.0.0.1",
    "8.8.8.8",
    "8.8.4.4",
    "9.9.9.9",
    "149.112.112.112",
    "2606:4700:4700::1111",
    "2606:4700:4700::1001",
    "2001:4860:4860::8888",
    "2001:4860:4860::8844",
    "2620:fe::fe",
    "2620:fe::9"
)

# All non-loopback IPv4 + IPv6 ranges (excludes 127.0.0.0/8 and ::1 so 127.0.0.1:53 works)
$NonLoopbackRemoteAddresses = @(
    "0.0.0.0-126.255.255.255",
    "128.0.0.0-255.255.255.255",
    "2000::/3",
    "fc00::/7",
    "fe80::/10"
)

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Resolve-DefaultAgentExePath {
    param([string]$ExplicitPath = "")

    if (-not [string]::IsNullOrWhiteSpace($ExplicitPath)) {
        return [System.IO.Path]::GetFullPath($ExplicitPath.Trim())
    }

    $scriptsDir = $PSScriptRoot
    $parentDir  = Split-Path -Parent $scriptsDir

    $candidates = @(
        "C:\Program Files\OpenGuardKids\OpenGuardKids.exe",
        (Join-Path $parentDir "OpenGuardKids.exe"),
        (Join-Path $parentDir "venv\Scripts\pythonw.exe"),
        (Join-Path $parentDir "venv\Scripts\python.exe")
    )

    foreach ($candidate in $candidates) {
        if ($candidate -and (Test-Path -LiteralPath $candidate -ErrorAction SilentlyContinue)) {
            return [System.IO.Path]::GetFullPath($candidate)
        }
    }

    return "C:\Program Files\OpenGuardKids\OpenGuardKids.exe"
}

function Get-DetectedBrowserExePaths {
    param([string[]]$ExplicitPaths = @())

    $found = New-Object System.Collections.Generic.List[string]
    $seen  = @{}

    if ($ExplicitPaths -and $ExplicitPaths.Count -gt 0) {
        foreach ($raw in $ExplicitPaths) {
            if (-not [string]::IsNullOrWhiteSpace($raw)) {
                $full = [System.IO.Path]::GetFullPath($raw.Trim())
                $key  = $full.ToLowerInvariant()
                if (-not $seen.ContainsKey($key)) {
                    $seen[$key] = $true
                    $found.Add($full)
                }
            }
        }
        return $found.ToArray()
    }

    $pf    = $env:ProgramFiles
    $pfx86 = ${env:ProgramFiles(x86)}
    $local = $env:LOCALAPPDATA

    $candidateList = New-Object System.Collections.Generic.List[string]
    foreach ($base in @($pf, $pfx86, $local)) {
        if ([string]::IsNullOrWhiteSpace($base)) { continue }
        $candidateList.Add((Join-Path $base "Google\Chrome\Application\chrome.exe"))
        $candidateList.Add((Join-Path $base "Microsoft\Edge\Application\msedge.exe"))
        $candidateList.Add((Join-Path $base "Mozilla Firefox\firefox.exe"))
        $candidateList.Add((Join-Path $base "BraveSoftware\Brave-Browser\Application\brave.exe"))
        $candidateList.Add((Join-Path $base "Opera\opera.exe"))
        $candidateList.Add((Join-Path $base "Opera GX\opera.exe"))
        $candidateList.Add((Join-Path $base "Programs\Opera\opera.exe"))
        $candidateList.Add((Join-Path $base "Programs\Opera GX\opera.exe"))
    }

    # Also check per-user AppData\Local across C:\Users\* when readable (catches child profile installs)
    $usersRoot = Join-Path $env:SystemDrive "Users"
    if (Test-Path -LiteralPath $usersRoot -ErrorAction SilentlyContinue) {
        $userDirs = @(Get-ChildItem -LiteralPath $usersRoot -Directory -ErrorAction SilentlyContinue)
        foreach ($uDir in $userDirs) {
            try {
                $uLocal = Join-Path $uDir.FullName "AppData\Local"
                if (-not (Test-Path -LiteralPath $uLocal -ErrorAction SilentlyContinue)) { continue }
                $candidateList.Add((Join-Path $uLocal "Google\Chrome\Application\chrome.exe"))
                $candidateList.Add((Join-Path $uLocal "BraveSoftware\Brave-Browser\Application\brave.exe"))
                $candidateList.Add((Join-Path $uLocal "Mozilla Firefox\firefox.exe"))
                $candidateList.Add((Join-Path $uLocal "Programs\Opera\opera.exe"))
                $candidateList.Add((Join-Path $uLocal "Programs\Opera GX\opera.exe"))
            } catch {
                continue
            }
        }
    }

    foreach ($cand in $candidateList) {
        try {
            if ($cand -and (Test-Path -LiteralPath $cand -ErrorAction SilentlyContinue)) {
                $full = [System.IO.Path]::GetFullPath($cand)
                $key  = $full.ToLowerInvariant()
                if (-not $seen.ContainsKey($key)) {
                    $seen[$key] = $true
                    $found.Add($full)
                }
            }
        } catch {
            continue
        }
    }

    if ($found.Count -eq 0 -and $DryRun) {
        Write-Host "[Firewall DryRun] Note: no installed browsers detected on disk; previewing canonical browser paths."
        foreach ($fallback in @(
            "C:\Program Files\Google\Chrome\Application\chrome.exe",
            "C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            "C:\Program Files\Mozilla Firefox\firefox.exe"
        )) {
            $found.Add($fallback)
        }
    }

    return $found.ToArray()
}

function Format-PsArrayLiteral {
    param([string[]]$Values)
    $quoted = $Values | ForEach-Object { "`"$_`"" }
    return "@(" + ($quoted -join ", ") + ")"
}

function Invoke-RemoveOpenGuardFirewallRules {
    $cmdGroup = "Remove-NetFirewallRule -Group `"$FirewallGroup`" -ErrorAction SilentlyContinue"
    $cmdName  = "Get-NetFirewallRule -Name `"${RulePrefix}*`" -ErrorAction SilentlyContinue | Remove-NetFirewallRule"

    if ($DryRun) {
        Write-Host "[Firewall DryRun] $cmdGroup"
        Write-Host "[Firewall DryRun] $cmdName"
        return
    }

    Remove-NetFirewallRule -Group $FirewallGroup -ErrorAction SilentlyContinue | Out-Null
    $existing = @(Get-NetFirewallRule -Name "${RulePrefix}*" -ErrorAction SilentlyContinue)
    if ($existing.Count -gt 0) {
        $existing | Remove-NetFirewallRule -ErrorAction SilentlyContinue | Out-Null
    }
}

function Invoke-AddOpenGuardFirewallRule {
    param(
        [Parameter(Mandatory = $true)][string]$Name,
        [Parameter(Mandatory = $true)][string]$DisplayName,
        [Parameter(Mandatory = $true)][ValidateSet("Allow", "Block")][string]$Action,
        [Parameter(Mandatory = $true)][string]$Program,
        [Parameter(Mandatory = $true)][ValidateSet("UDP", "TCP")][string]$Protocol,
        [Parameter(Mandatory = $true)][string[]]$RemotePort,
        [string[]]$RemoteAddress = @(),
        [string]$ProtectedAgentExe = ""
    )

    if ([string]::IsNullOrWhiteSpace($Program) -or $Program.Trim() -eq "*" -or $Program.Trim().ToLowerInvariant() -eq "any") {
        throw "Refusing to create unscoped firewall rule '$Name': -Program must be an explicit executable path."
    }

    if ($Action -eq "Block" -and -not [string]::IsNullOrWhiteSpace($ProtectedAgentExe)) {
        if ($Program.Trim().ToLowerInvariant() -eq $ProtectedAgentExe.Trim().ToLowerInvariant()) {
            throw "Refusing to create Block rule '$Name' targeting the OpenGuard Kids Agent executable ($ProtectedAgentExe)."
        }
    }

    $portText = if ($RemotePort.Count -eq 1) { $RemotePort[0] } else { Format-PsArrayLiteral -Values $RemotePort }
    $addrPart = ""
    if ($RemoteAddress -and $RemoteAddress.Count -gt 0) {
        $addrPart = " -RemoteAddress " + (Format-PsArrayLiteral -Values $RemoteAddress)
    }

    $preview = (
        "New-NetFirewallRule -Name `"$Name`" -DisplayName `"$DisplayName`" " +
        "-Group `"$FirewallGroup`" -Direction Outbound -Action $Action " +
        "-Program `"$Program`" -Protocol $Protocol -RemotePort $portText" +
        $addrPart + " -Profile Any -Enabled True"
    )

    if ($DryRun) {
        Write-Host "[Firewall DryRun] $preview"
        return
    }

    $ruleParams = @{
        Name        = $Name
        DisplayName = $DisplayName
        Group       = $FirewallGroup
        Direction   = "Outbound"
        Action      = $Action
        Program     = $Program
        Protocol    = $Protocol
        RemotePort  = $RemotePort
        Profile     = "Any"
        Enabled     = "True"
    }
    if ($RemoteAddress -and $RemoteAddress.Count -gt 0) {
        $ruleParams["RemoteAddress"] = $RemoteAddress
    }

    New-NetFirewallRule @ruleParams | Out-Null
}

Write-Host "============================================================"
Write-Host "OpenGuard Kids -- Anti-Bypass Windows Firewall DNS/DoH Lock"
Write-Host "============================================================"

if (-not $DryRun -and -not (Test-IsAdministrator)) {
    Write-Error "harden-firewall-dns.ps1 requires Administrator privileges (or pass -DryRun to preview commands)."
    exit 1
}

if ($Revert) {
    Write-Host "[Firewall] Removing all '$FirewallGroup' ($RulePrefix*) firewall rules..."
    Invoke-RemoveOpenGuardFirewallRules
    if ($DryRun) {
        Write-Host "[Firewall DryRun] Revert preview complete."
    } else {
        Write-Host "[Firewall] Reverted cleanly: all '$FirewallGroup' rules removed."
    }
    exit 0
}

$ResolvedAgentExe = Resolve-DefaultAgentExePath -ExplicitPath $AgentExePath
$Browsers = @(Get-DetectedBrowserExePaths -ExplicitPaths $BrowserExePaths)

Write-Host "[Firewall] Agent DNS Proxy executable : $ResolvedAgentExe"
Write-Host "[Firewall] Scoped browser executables : $($Browsers.Count)"

# Clean any prior OpenGuardKids-DNS rules before re-applying idempotently
Invoke-RemoveOpenGuardFirewallRules

# 1. Explicit Outbound Allow on UDP & TCP port 53 for OpenGuard Kids Local DNS Proxy
Invoke-AddOpenGuardFirewallRule `
    -Name "OpenGuardKids-DNS-Allow-Agent" `
    -DisplayName "OpenGuard Kids - Allow Agent Local DNS Proxy (UDP 53)" `
    -Action "Allow" `
    -Program $ResolvedAgentExe `
    -Protocol "UDP" `
    -RemotePort @("53")

Invoke-AddOpenGuardFirewallRule `
    -Name "OpenGuardKids-DNS-Allow-Agent-TCP53" `
    -DisplayName "OpenGuard Kids - Allow Agent Local DNS Proxy (TCP 53)" `
    -Action "Allow" `
    -Program $ResolvedAgentExe `
    -Protocol "TCP" `
    -RemotePort @("53")

# 2. Scoped per-browser Outbound Block rules (DoH/DoQ/DoT 443/853 + non-loopback UDP/TCP 53)
$slugCounts = @{}
foreach ($browserExe in $Browsers) {
    $baseSlug = ([System.IO.Path]::GetFileNameWithoutExtension($browserExe) -replace "[^A-Za-z0-9_-]", "").ToLowerInvariant()
    if ([string]::IsNullOrWhiteSpace($baseSlug)) {
        $baseSlug = "browser"
    }
    if ($slugCounts.ContainsKey($baseSlug)) {
        $slugCounts[$baseSlug] = $slugCounts[$baseSlug] + 1
        $slug = "${baseSlug}-$($slugCounts[$baseSlug])"
    } else {
        $slugCounts[$baseSlug] = 1
        $slug = $baseSlug
    }

    Invoke-AddOpenGuardFirewallRule `
        -Name "OpenGuardKids-DNS-Block-DoH-TCP443-$slug" `
        -DisplayName "OpenGuard Kids - Block Browser DoH/DoT TCP 443/853 ($slug)" `
        -Action "Block" `
        -Program $browserExe `
        -Protocol "TCP" `
        -RemotePort @("443", "853") `
        -RemoteAddress $PublicDohResolverIps `
        -ProtectedAgentExe $ResolvedAgentExe

    Invoke-AddOpenGuardFirewallRule `
        -Name "OpenGuardKids-DNS-Block-DoQ-UDP443-$slug" `
        -DisplayName "OpenGuard Kids - Block Browser DoQ/DoH3 UDP 443/853 ($slug)" `
        -Action "Block" `
        -Program $browserExe `
        -Protocol "UDP" `
        -RemotePort @("443", "853") `
        -RemoteAddress $PublicDohResolverIps `
        -ProtectedAgentExe $ResolvedAgentExe

    Invoke-AddOpenGuardFirewallRule `
        -Name "OpenGuardKids-DNS-Block-Direct-UDP53-$slug" `
        -DisplayName "OpenGuard Kids - Block Browser Direct External DNS UDP 53 ($slug)" `
        -Action "Block" `
        -Program $browserExe `
        -Protocol "UDP" `
        -RemotePort @("53") `
        -RemoteAddress $NonLoopbackRemoteAddresses `
        -ProtectedAgentExe $ResolvedAgentExe

    Invoke-AddOpenGuardFirewallRule `
        -Name "OpenGuardKids-DNS-Block-Direct-TCP53-$slug" `
        -DisplayName "OpenGuard Kids - Block Browser Direct External DNS TCP 53 ($slug)" `
        -Action "Block" `
        -Program $browserExe `
        -Protocol "TCP" `
        -RemotePort @("53") `
        -RemoteAddress $NonLoopbackRemoteAddresses `
        -ProtectedAgentExe $ResolvedAgentExe
}

# 3. Optional nslookup.exe direct external DNS lock (still allows `nslookup <domain> 127.0.0.1`)
if ($IncludeNslookup) {
    $nslookupExe = Join-Path $env:SystemRoot "System32\nslookup.exe"
    if ($DryRun -or (Test-Path -LiteralPath $nslookupExe)) {
        Invoke-AddOpenGuardFirewallRule `
            -Name "OpenGuardKids-DNS-Block-Direct-UDP53-nslookup" `
            -DisplayName "OpenGuard Kids - Block nslookup Direct External DNS UDP 53" `
            -Action "Block" `
            -Program $nslookupExe `
            -Protocol "UDP" `
            -RemotePort @("53") `
            -RemoteAddress $NonLoopbackRemoteAddresses `
            -ProtectedAgentExe $ResolvedAgentExe

        Invoke-AddOpenGuardFirewallRule `
            -Name "OpenGuardKids-DNS-Block-Direct-TCP53-nslookup" `
            -DisplayName "OpenGuard Kids - Block nslookup Direct External DNS TCP 53" `
            -Action "Block" `
            -Program $nslookupExe `
            -Protocol "TCP" `
            -RemotePort @("53") `
            -RemoteAddress $NonLoopbackRemoteAddresses `
            -ProtectedAgentExe $ResolvedAgentExe
    }
}

if ($DryRun) {
    Write-Host "[Firewall DryRun] Preview complete (no firewall rules were modified)."
} else {
    Write-Host "[Firewall] Anti-bypass DNS/DoH firewall lock active (group '$FirewallGroup')."
    Write-Host "[Firewall] To revert anytime: .\agent\scripts\harden-firewall-dns.ps1 -Revert"
}
exit 0
