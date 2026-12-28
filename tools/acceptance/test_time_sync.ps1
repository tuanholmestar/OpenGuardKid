<#
.SYNOPSIS
    Verify M6 Time Synchronization (monotonic clock, server anchor, clock rollback/forward immunity).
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
    $LogFile = Join-Path $EvidenceDir "time_sync_acceptance.log"
    $PythonExe = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }

    "=== M6 Time Synchronization Acceptance Test ===" | Out-File $LogFile -Encoding utf8
    "Timestamp: $(Get-Date -Format 'o')" | Out-File $LogFile -Append -Encoding utf8

    & $PythonExe -m pytest agent/tests/test_monotonic_clock.py agent/tests/test_completion_audit.py -k "clock or time or monotonic or rollback" -q 2>&1 | Tee-Object -FilePath $LogFile -Append
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
