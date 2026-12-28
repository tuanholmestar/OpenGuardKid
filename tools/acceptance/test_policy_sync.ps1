<#
.SYNOPSIS
    Verify Ed25519 Policy Sync, Domain Blocklist propagation, and WebSocket/Polling fallback.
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
    $LogFile = Join-Path $EvidenceDir "policy_sync_acceptance.log"
    $PythonExe = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }

    "=== Policy Sync & WebSocket Acceptance Test ===" | Out-File $LogFile -Encoding utf8
    "Timestamp: $(Get-Date -Format 'o')" | Out-File $LogFile -Append -Encoding utf8

    & $PythonExe -m pytest agent/tests/test_policy_sync_fail_closed.py agent/tests/test_ws_agent_client.py backend/tests/test_agent.py backend/tests/test_completion_domain_ws.py -q 2>&1 | Tee-Object -FilePath $LogFile -Append
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
