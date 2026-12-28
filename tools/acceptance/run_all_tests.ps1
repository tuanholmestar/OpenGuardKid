<#
.SYNOPSIS
    Run all automated OpenGuard Kids test suites (Agent, Backend, Dashboard) and log results.
.EXAMPLE
    .\tools\acceptance\run_all_tests.ps1
#>
[CmdletBinding()]
param(
    [string]$OutDir = "docs/evidence"
)

$ErrorActionPreference = "Continue"
$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Push-Location $RepoRoot

try {
    $EvidenceDir = Join-Path $RepoRoot $OutDir
    New-Item -ItemType Directory -Force -Path $EvidenceDir | Out-Null
    $LogFile = Join-Path $EvidenceDir "test_suite_results.log"

    $PythonExe = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" }
                 elseif (Test-Path ".\agent\venv\Scripts\python.exe") { ".\agent\venv\Scripts\python.exe" }
                 else { "python" }

    "=== OpenGuard Kids Automated Test Run ===" | Out-File -FilePath $LogFile -Encoding utf8
    "Timestamp: $(Get-Date -Format 'o')" | Out-File -FilePath $LogFile -Append -Encoding utf8
    "Python: $PythonExe" | Out-File -FilePath $LogFile -Append -Encoding utf8

    $Failures = 0

    Write-Host "[1/3] Running Agent tests..." -ForegroundColor Cyan
    "`n--- AGENT TESTS ---" | Out-File -FilePath $LogFile -Append -Encoding utf8
    & $PythonExe -m pytest agent/tests -q 2>&1 | Tee-Object -FilePath $LogFile -Append
    if ($LASTEXITCODE -ne 0) { $Failures++ }

    Write-Host "[2/3] Running Backend tests..." -ForegroundColor Cyan
    "`n--- BACKEND TESTS ---" | Out-File -FilePath $LogFile -Append -Encoding utf8
    & $PythonExe -m pytest backend/tests -q 2>&1 | Tee-Object -FilePath $LogFile -Append
    if ($LASTEXITCODE -ne 0) { $Failures++ }

    Write-Host "[3/3] Running Dashboard tests..." -ForegroundColor Cyan
    "`n--- DASHBOARD TESTS ---" | Out-File -FilePath $LogFile -Append -Encoding utf8
    & node --test dashboard/tests/dashboard.test.mjs dashboard/tests/dashboard.real.test.mjs 2>&1 | Tee-Object -FilePath $LogFile -Append
    if ($LASTEXITCODE -ne 0) { $Failures++ }

    Write-Host "`nLog saved to: $LogFile" -ForegroundColor Green
    if ($Failures -gt 0) {
        Write-Error "$Failures test suite(s) failed."
        exit 1
    }
    exit 0
}
finally {
    Pop-Location
}
