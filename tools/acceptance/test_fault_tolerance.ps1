<#
.SYNOPSIS
    Verify M5 Fault Tolerance (offline SQLite outbox, cached policy enforcement, restart recovery).
    Safe for host execution: does NOT disconnect network or kill real system processes.
#>
[CmdletBinding()]
param(
    [string]$OutDir = "docs/evidence"
)

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Push-Location $RepoRoot
try {
    $EvidenceDir = Join-Path $RepoRoot $OutDir
    New-Item -ItemType Directory -Force -Path $EvidenceDir | Out-Null
    $LogFile = Join-Path $EvidenceDir "fault_tolerance_acceptance.log"
    $PythonExe = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }

    "=== M5 Fault Tolerance Acceptance Test ===" | Out-File $LogFile -Encoding utf8
    "Timestamp: $(Get-Date -Format 'o')" | Out-File $LogFile -Append -Encoding utf8

    & $PythonExe -m pytest agent/tests/test_completion_audit.py -k "fault or offline or cache or recovery" -q 2>&1 | Tee-Object -FilePath $LogFile -Append
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
