<#
.SYNOPSIS
    Emergency standalone DNS rollback script for OpenGuard Kids Windows Agent.

.DESCRIPTION
    Restores original Windows IPv4 and IPv6 DNS servers (including DHCP mode)
    from `dns_backup.json` if present. If no backup file exists, if `-ForceDhcp`
    is specified, or if the backup file cannot be parsed, resets active network
    adapters to DHCP DNS and flushes the Windows DNS resolver cache.

.PARAMETER BackupPath
    Path to the JSON DNS backup created by WindowsDNSConfigurator.
    Defaults to: $env:LOCALAPPDATA\OpenGuardKids\agent\dns_backup.json

.PARAMETER InterfaceName
    Optional specific adapter alias (e.g. "Ethernet" or "Wi-Fi") to reset when
    falling back to DHCP mode.

.PARAMETER ForceDhcp
    Ignore `dns_backup.json` and reset active adapters directly to DHCP DNS.

.EXAMPLE
    .\agent\scripts\restore-dns.ps1
    .\agent\scripts\restore-dns.ps1 -ForceDhcp
    .\agent\scripts\restore-dns.ps1 -InterfaceName "Ethernet" -ForceDhcp
#>
[CmdletBinding()]
param(
    [string]$BackupPath = (Join-Path $env:LOCALAPPDATA "OpenGuardKids\agent\dns_backup.json"),
    [string]$InterfaceName = "",
    [switch]$ForceDhcp
)

$ErrorActionPreference = "Continue"

function Test-IsAdministrator {
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    $principal = New-Object Security.Principal.WindowsPrincipal($identity)
    return $principal.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Restore-FamilyDns {
    param(
        [Parameter(Mandatory = $true)][string]$Adapter,
        [Parameter(Mandatory = $true)][ValidateSet("ipv4", "ipv6")][string]$Family,
        [bool]$IsDhcp = $true,
        [string[]]$Servers = @()
    )

    if ($IsDhcp) {
        & netsh interface $Family set dnsservers "name=$Adapter" source=dhcp | Out-Null
        return ($LASTEXITCODE -eq 0)
    }

    $cleanServers = @($Servers | Where-Object { $_ -and $_.Trim() -ne "" -and $_ -ne "127.0.0.1" -and $_ -ne "::1" })
    if ($cleanServers.Count -eq 0) {
        & netsh interface $Family delete dnsservers "name=$Adapter" address=all | Out-Null
        return ($LASTEXITCODE -eq 0)
    }

    & netsh interface $Family set dnsservers "name=$Adapter" source=static "address=$($cleanServers[0])" register=primary validate=no | Out-Null
    if ($LASTEXITCODE -ne 0) {
        return $false
    }

    for ($i = 1; $i -lt $cleanServers.Count; $i++) {
        $index = $i + 1
        & netsh interface $Family add dnsservers "name=$Adapter" "address=$($cleanServers[$i])" "index=$index" validate=no | Out-Null
        if ($LASTEXITCODE -ne 0) {
            return $false
        }
    }
    return $true
}

function Reset-AdaptersToDhcp {
    param([string]$SingleAdapter = "")

    $targets = @()
    if ($SingleAdapter -and $SingleAdapter.Trim() -ne "") {
        $targets = @($SingleAdapter.Trim())
    } else {
        try {
            $targets = @(
                Get-NetAdapter -ErrorAction Stop |
                    Where-Object { $_.Status -eq "Up" -and $_.HardwareInterface -eq $true -or ($_.Status -eq "Up" -and $_.Name -match "Ethernet|Wi-Fi|WLAN") } |
                    Select-Object -ExpandProperty Name -Unique
            )
            if ($targets.Count -eq 0) {
                $targets = @(Get-NetAdapter -ErrorAction Stop | Where-Object { $_.Status -eq "Up" } | Select-Object -ExpandProperty Name -Unique)
            }
        } catch {
            Write-Warning "Get-NetAdapter unavailable; falling back to common adapter names ('Ethernet', 'Wi-Fi')."
            $targets = @("Ethernet", "Wi-Fi")
        }
    }

    $allOk = $true
    foreach ($adapter in $targets) {
        Write-Host "[DNS Restore] Resetting '$adapter' (IPv4 + IPv6) to DHCP..."
        try {
            Set-DnsClientServerAddress -InterfaceAlias $adapter -ResetServerAddresses -ErrorAction Stop
        } catch {
            $v4Ok = Restore-FamilyDns -Adapter $adapter -Family "ipv4" -IsDhcp $true
            $v6Ok = Restore-FamilyDns -Adapter $adapter -Family "ipv6" -IsDhcp $true
            if (-not ($v4Ok -and $v6Ok)) {
                Write-Warning "[DNS Restore] Failed to reset '$adapter' via netsh."
                $allOk = $false
            }
        }
    }
    return $allOk
}

Write-Host "============================================================"
Write-Host "OpenGuard Kids — Emergency Windows DNS Rollback"
Write-Host "============================================================"

if (-not (Test-IsAdministrator)) {
    Write-Warning "This script should be run from an Administrator PowerShell window so DNS changes succeed."
}

$restoredFromBackup = $false
if (-not $ForceDhcp -and (Test-Path -LiteralPath $BackupPath)) {
    Write-Host "[DNS Restore] Found backup file: $BackupPath"
    try {
        $backup = Get-Content -LiteralPath $BackupPath -Raw -Encoding UTF8 | ConvertFrom-Json -ErrorAction Stop
        if ($null -ne $backup -and $null -ne $backup.adapters -and $backup.adapters.Count -gt 0) {
            $allOk = $true
            foreach ($entry in $backup.adapters) {
                $adapterName = [string]$entry.interface_name
                if (-not $adapterName) { continue }
                Write-Host "[DNS Restore] Restoring '$adapterName' (IPv4 DHCP=$($entry.ipv4_dhcp), IPv6 DHCP=$($entry.ipv6_dhcp))..."
                $v4Ok = Restore-FamilyDns -Adapter $adapterName -Family "ipv4" -IsDhcp ([bool]$entry.ipv4_dhcp) -Servers @($entry.ipv4_servers)
                $v6Ok = Restore-FamilyDns -Adapter $adapterName -Family "ipv6" -IsDhcp ([bool]$entry.ipv6_dhcp) -Servers @($entry.ipv6_servers)
                if (-not ($v4Ok -and $v6Ok)) {
                    Write-Warning "[DNS Restore] Partial failure restoring '$adapterName'; resetting to DHCP."
                    $fallbackOk = Reset-AdaptersToDhcp -SingleAdapter $adapterName
                    if (-not $fallbackOk) { $allOk = $false }
                }
            }
            if ($allOk) {
                Remove-Item -LiteralPath $BackupPath -Force -ErrorAction SilentlyContinue
                Write-Host "[DNS Restore] Original DNS settings restored and backup file removed."
                $restoredFromBackup = $true
            }
        } else {
            Write-Warning "[DNS Restore] Backup file had no adapter entries; falling back to DHCP reset."
        }
    } catch {
        Write-Warning "[DNS Restore] Could not parse backup file ($($_.Exception.Message)); falling back to DHCP reset."
    }
}

if (-not $restoredFromBackup) {
    Reset-AdaptersToDhcp -SingleAdapter $InterfaceName | Out-Null
    if ($ForceDhcp -and (Test-Path -LiteralPath $BackupPath)) {
        Remove-Item -LiteralPath $BackupPath -Force -ErrorAction SilentlyContinue
    }
}

Write-Host "[DNS Restore] Flushing Windows DNS resolver cache..."
& ipconfig /flushdns | Out-Null

Write-Host "`n[DNS Restore] Current active adapter DNS servers:"
try {
    Get-DnsClientServerAddress -ErrorAction Stop |
        Where-Object { $_.ServerAddresses.Count -gt 0 } |
        Format-Table InterfaceAlias, AddressFamily, ServerAddresses -AutoSize
} catch {
    & netsh interface ipv4 show dnsservers
}

Write-Host "[DNS Restore] Done."
