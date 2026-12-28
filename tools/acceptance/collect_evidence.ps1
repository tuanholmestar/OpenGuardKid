<#
.SYNOPSIS
    Collect all automated acceptance evidence (environment metadata, git state, test suites, M4 benchmarks).
    Safe for host execution: does NOT modify host network, firewall, or Windows security settings.
#>
[CmdletBinding()]
param(
    [int]$BenchmarkSamples = 35,
    [string]$OutDir = "docs/evidence"
)

$ErrorActionPreference = "Continue"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Push-Location $RepoRoot
try {
    $EvidenceDir = Join-Path $RepoRoot $OutDir
    New-Item -ItemType Directory -Force -Path $EvidenceDir | Out-Null

    $MetaFile = Join-Path $EvidenceDir "environment_snapshot.json"
    $Meta = [ordered]@{
        timestamp_utc = (Get-Date).ToUniversalTime().ToString("o")
        branch        = (git rev-parse --abbrev-ref HEAD 2>$null)
        commit        = (git rev-parse --short HEAD 2>$null)
        os            = [System.Environment]::OSVersion.VersionString
        powershell    = $PSVersionTable.PSVersion.ToString()
        computer_arch = $env:PROCESSOR_ARCHITECTURE
    }
    $Meta | ConvertTo-Json -Depth 4 | Out-File -FilePath $MetaFile -Encoding utf8

    Write-Host "[1/2] Running automated test suites..." -ForegroundColor Cyan
    & (Join-Path $PSScriptRoot "run_all_tests.ps1") -OutDir $OutDir
    $testExit = $LASTEXITCODE

    Write-Host "[2/2] Running M4 benchmarks ($BenchmarkSamples samples)..." -ForegroundColor Cyan
    & (Join-Path $PSScriptRoot "benchmark_dns.ps1") -Samples $BenchmarkSamples -OutDir $OutDir
    $benchExit = $LASTEXITCODE

    Write-Host "`nEvidence collected in: $EvidenceDir" -ForegroundColor Green
    if ($testExit -ne 0 -or $benchExit -ne 0) {
        exit 1
    }
    exit 0
}
finally {
    Pop-Location
}
