$ErrorActionPreference = 'SilentlyContinue'
$appDir = Split-Path $PSScriptRoot -Parent
$url = 'http://localhost:3456'
$healthUrl = "$url/api/health"

function Test-ServerUp {
  try {
    $res = Invoke-RestMethod -Uri $healthUrl -TimeoutSec 1
    return ($res -and $res.ok -eq $true)
  } catch {
    return $false
  }
}

if (-not (Test-ServerUp)) {
  Start-Process -FilePath 'cmd.exe' -ArgumentList '/c "title Freelance Radar Server & node server.js"' -WorkingDirectory $appDir -WindowStyle Minimized

  for ($i = 0; $i -lt 32; $i++) {
    Start-Sleep -Milliseconds 250
    if (Test-ServerUp) { break }
  }
}

Start-Process $url
