<#
.SYNOPSIS
    Run M4 Agent resource (CPU/RAM idle & active) and policy propagation benchmark (>=30 samples).
#>
[CmdletBinding()]
param(
    [int]$Samples = 35,
    [string]$OutDir = "docs/evidence"
)

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
Push-Location $RepoRoot
try {
    $PythonExe = if (Test-Path ".\.venv\Scripts\python.exe") { ".\.venv\Scripts\python.exe" } else { "python" }
    & $PythonExe .\tools\acceptance\benchmark_runner.py --samples $Samples --out-dir $OutDir
    exit $LASTEXITCODE
}
finally {
    Pop-Location
}
