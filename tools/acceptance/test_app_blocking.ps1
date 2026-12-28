<#
.SYNOPSIS
    Verify App Blocking (process name, SHA-256, monitor vs enforcement mode, protected processes).
    Safe for host execution: uses isolated tests without terminating real user apps.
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
    $LogFile = Join-Path $EvidenceDir "app_blocking_acceptance.log"
    $PythonExe = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }

    "=== App Blocking Acceptance Test ===" | Out-File $LogFile -Encoding utf8
    "Timestamp: $(Get-Date -Format 'o')" | Out-File $LogFile -Append -Encoding utf8

    & $PythonExe -m pytest agent/tests/test_process_controller.py agent/tests/test_app_groups.py -q 2>&1 | Tee-Object -FilePath $LogFile -Append
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
