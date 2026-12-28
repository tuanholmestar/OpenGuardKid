<#
.SYNOPSIS
    VM-ONLY Lab Helper for M1 Wireshark Capture and M3 Bypass Verification.
.DESCRIPTION
    Run this script INSIDE your isolated Windows Lab VM (never on your personal host PC)
    when OpenGuard Kids Agent is running with --enable-dns-proxy --configure-system-dns.
    By default this script is READ-ONLY and only runs non-destructive diagnostic probes.
#>
[CmdletBinding()]
param(
    [string]$BlockedDomain = "example.com",
    [string]$AllowedDomain = "vio.edu.vn",
    [string]$OutDir = "docs/evidence/vm_lab"
)

$ErrorActionPreference = "Continue"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Push-Location $RepoRoot
try {
    $LabDir = Join-Path $RepoRoot $OutDir
    New-Item -ItemType Directory -Force -Path $LabDir | Out-Null
    $LogFile = Join-Path $LabDir "vm_m1_m3_probe.log"

    "=== OpenGuard Kids VM Lab Probe (M1 + M3) ===" | Out-File $LogFile -Encoding utf8
    "Timestamp: $(Get-Date -Format 'o')" | Out-File $LogFile -Append -Encoding utf8
    "Wireshark Display Filter (M1): dns && (dns.qry.name contains `"$BlockedDomain`" || dns.qry.name contains `"$AllowedDomain`")" | Out-File $LogFile -Append -Encoding utf8

    "`n[1] Check DNS Proxy Listener (UDP 53):" | Out-File $LogFile -Append -Encoding utf8
    Get-NetUDPEndpoint -LocalPort 53 -ErrorAction SilentlyContinue | Format-Table -AutoSize | Out-String | Out-File $LogFile -Append -Encoding utf8

    "`n[2] M1 Allowed Domain Probe ($AllowedDomain via 127.0.0.1):" | Out-File $LogFile -Append -Encoding utf8
    nslookup $AllowedDomain 127.0.0.1 2>&1 | Out-File $LogFile -Append -Encoding utf8

    "`n[3] M1 Blocked Domain Probe ($BlockedDomain & sub.$BlockedDomain via 127.0.0.1):" | Out-File $LogFile -Append -Encoding utf8
    nslookup $BlockedDomain 127.0.0.1 2>&1 | Out-File $LogFile -Append -Encoding utf8
    nslookup "sub.$BlockedDomain" 127.0.0.1 2>&1 | Out-File $LogFile -Append -Encoding utf8

    "`n[4] M3 Bypass Check #1 - Direct External DNS (1.1.1.1) when firewall lock active:" | Out-File $LogFile -Append -Encoding utf8
    nslookup $BlockedDomain 1.1.1.1 2>&1 | Out-File $LogFile -Append -Encoding utf8

    "`n[5] M3 Bypass Check #2 - DoH Endpoint Resolution via Agent DNS (dns.google):" | Out-File $LogFile -Append -Encoding utf8
    nslookup dns.google 127.0.0.1 2>&1 | Out-File $LogFile -Append -Encoding utf8

    "`n[6] Check Active OpenGuard Firewall Rules (read-only):" | Out-File $LogFile -Append -Encoding utf8
    Get-NetFirewallRule -DisplayName "OpenGuard*" -ErrorAction SilentlyContinue | Select-Object DisplayName, Enabled, Direction, Action | Format-Table -AutoSize | Out-String | Out-File $LogFile -Append -Encoding utf8

    Write-Host "VM Lab probe log written to: $LogFile" -ForegroundColor Green
    Write-Host "To capture PCAP with tshark (if installed): tshark -i `"Npcap Loopback Adapter`" -f `"udp port 53`" -w $LabDir\m1_dns_capture.pcapng" -ForegroundColor Yellow
}
finally {
    Pop-Location
}
