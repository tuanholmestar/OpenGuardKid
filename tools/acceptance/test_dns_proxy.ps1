<#
.SYNOPSIS
    Verify OpenGuard Kids Local DNS Proxy (allowed, blocked domain, subdomain, NT6 allowlist).
.DESCRIPTION
    Runs automated pytest DNS verification by default (safe, does NOT change host DNS settings).
    Pass -LivePort53 on a Windows VM where Agent DNS Proxy is already listening on 127.0.0.1:53
    to also capture real `nslookup` evidence.
#>
[CmdletBinding()]
param(
    [switch]$LivePort53,
    [string]$BlockedDomain = "example.com",
    [string]$AllowedDomain = "vio.edu.vn",
    [string]$OutDir = "docs/evidence"
)

$ErrorActionPreference = "Continue"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Push-Location $RepoRoot

try {
    $EvidenceDir = Join-Path $RepoRoot $OutDir
    New-Item -ItemType Directory -Force -Path $EvidenceDir | Out-Null
    $LogFile = Join-Path $EvidenceDir "dns_proxy_acceptance.log"

    $PythonExe = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }

    "=== DNS Proxy Acceptance Test ===" | Out-File $LogFile -Encoding utf8
    "Timestamp: $(Get-Date -Format 'o')" | Out-File $LogFile -Append -Encoding utf8

    & $PythonExe -m pytest agent/tests/test_dns_proxy.py -q 2>&1 | Tee-Object -FilePath $LogFile -Append
    $exitCode = $LASTEXITCODE

    if ($LivePort53) {
        "`n--- Live VM Port 53 nslookup Check ---" | Out-File $LogFile -Append -Encoding utf8
        foreach ($d in @($AllowedDomain, $BlockedDomain, "sub.$BlockedDomain")) {
            "`n> nslookup $d 127.0.0.1" | Out-File $LogFile -Append -Encoding utf8
            nslookup $d 127.0.0.1 2>&1 | Tee-Object -FilePath $LogFile -Append
        }
    } else {
        "`n[INFO] Skipped live port 53 nslookup (host safety). Re-run with -LivePort53 on lab VM." | Out-File $LogFile -Append -Encoding utf8
    }

    exit $exitCode
}
finally {
    Pop-Location
}
