<#
.SYNOPSIS
    Run M4 DNS latency benchmark (without Agent vs with Agent LocalDNSProxy, >=30 samples).
#>
[CmdletBinding()]
param(
    [int]$Samples = 35,
    [string]$Upstream = "1.1.1.1",
    [string]$AllowedDomain = "example.org",
    [string]$BlockedDomain = "example.com",
    [string]$OutDir = "docs/evidence"
)

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Push-Location $RepoRoot
try {
    $PythonExe = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }
    & $PythonExe .\tools\acceptance\benchmark_runner.py --samples $Samples --upstream $Upstream --allowed-domain $AllowedDomain --blocked-domain $BlockedDomain --out-dir $OutDir
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
