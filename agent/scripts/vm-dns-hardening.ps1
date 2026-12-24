<#
.SYNOPSIS
    Optional Windows VM DNS hardening helper for reliable OpenGuard Kids Local DNS Proxy demos.

.DESCRIPTION
    Browsers such as Chrome, Edge, and Firefox may use DNS-over-HTTPS (DoH) or IPv6
    resolvers that bypass a local IPv4 UDP DNS proxy on 127.0.0.1:53.
    This helper script (run as Administrator inside the Windows VM):
      - Disables Chrome & Edge DoH via official enterprise policy registry keys
        (DnsOverHttpsMode = "off") and Firefox DoH policy.
      - Clears static IPv6 DNS servers on active adapters so queries use the
        IPv4 local DNS proxy.
      - Flushes the Windows DNS resolver cache.
    Pass `-Revert` to cleanly undo these changes and restore IPv6 DNS to DHCP.

.PARAMETER Revert
    Undo registry policies and reset IPv6 DNS back to DHCP.

.PARAMETER InterfaceName
    Optional specific network adapter alias (e.g. "Ethernet"). If omitted, applies
    to all active (`Up`) adapters.

.EXAMPLE
    .\agent\scripts\vm-dns-hardening.ps1
    .\agent\scripts\vm-dns-hardening.ps1 -InterfaceName "Ethernet"
    .\agent\scripts\vm-dns-hardening.ps1 -Revert
#>
[CmdletBinding()]
param(
    [switch]$Revert,
    [string]$InterfaceName = ""
)

$ErrorActionPreference = "Stop"

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

if (-not (Test-IsAdministrator)) {
    Write-Error "Please run vm-dns-hardening.ps1 from an Administrator PowerShell window."
    exit 1
}

$chromePolicyPath = "HKLM:\SOFTWARE\Policies\Google\Chrome"
$edgePolicyPath   = "HKLM:\SOFTWARE\Policies\Microsoft\Edge"
$ffPolicyPath     = "HKLM:\SOFTWARE\Policies\Mozilla\Firefox\DNSOverHTTPS"

function Get-TargetAdapters {
    param([string]$SingleAdapter = "")
    if ($SingleAdapter -and $SingleAdapter.Trim() -ne "") {
        return @($SingleAdapter.Trim())
    }
    try {
        return @(Get-NetAdapter | Where-Object { $_.Status -eq "Up" } | Select-Object -ExpandProperty Name -Unique)
    } catch {
        return @("Ethernet", "Wi-Fi")
    }
}

$adapters = Get-TargetAdapters -SingleAdapter $InterfaceName

if ($Revert) {
    Write-Host "[VM DNS Hardening] Reverting browser DoH policies..."
    foreach ($path in @($chromePolicyPath, $edgePolicyPath)) {
        if (Test-Path $path) {
            Remove-ItemProperty -Path $path -Name "DnsOverHttpsMode" -ErrorAction SilentlyContinue
        }
    }
    if (Test-Path $ffPolicyPath) {
        Remove-ItemProperty -Path $ffPolicyPath -Name "Enabled" -ErrorAction SilentlyContinue
    }

    foreach ($adapter in $adapters) {
        Write-Host "[VM DNS Hardening] Restoring IPv6 DNS to DHCP on '$adapter'..."
        & netsh interface ipv6 set dnsservers "name=$adapter" source=dhcp | Out-Null
    }

    & ipconfig /flushdns | Out-Null
    Write-Host "[VM DNS Hardening] Reverted cleanly. Restart Chrome/Edge to reload policies."
    exit 0
}

Write-Host "[VM DNS Hardening] Disabling Chrome, Edge, and Firefox DNS-over-HTTPS (DoH) via policy registry..."
foreach ($path in @($chromePolicyPath, $edgePolicyPath)) {
    if (-not (Test-Path $path)) {
        New-Item -Path $path -Force | Out-Null
    }
    New-ItemProperty -Path $path -Name "DnsOverHttpsMode" -Value "off" -PropertyType String -Force | Out-Null
}

if (-not (Test-Path $ffPolicyPath)) {
    New-Item -Path $ffPolicyPath -Force | Out-Null
}
New-ItemProperty -Path $ffPolicyPath -Name "Enabled" -Value 0 -PropertyType DWord -Force | Out-Null

foreach ($adapter in $adapters) {
    Write-Host "[VM DNS Hardening] Clearing static IPv6 DNS servers on '$adapter' so queries use 127.0.0.1:53..."
    & netsh interface ipv6 delete dnsservers "name=$adapter" address=all | Out-Null
}

& ipconfig /flushdns | Out-Null

Write-Host ""
Write-Host "[VM DNS Hardening] Complete!"
Write-Host "  - Restart Chrome / Edge so enterprise DoH policy ('DnsOverHttpsMode = off') takes effect."
Write-Host "  - Verify in browser at chrome://policy or edge://policy."
Write-Host "  - To undo later, run: .\agent\scripts\vm-dns-hardening.ps1 -Revert"
