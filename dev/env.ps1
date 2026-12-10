# env.ps1 -- load backend\.env into the CURRENT PowerShell session.
#
# Why: backend\core\config.py reads os.environ only -- it never opens .env.
# So "python -m backend.cli queue" fails with a missing DATABASE_URL unless the
# variables are in the session. Dot-source this file first (dots and space matter):
#
#   . .\dev\env.ps1
#   .venv\Scripts\python.exe -m backend.cli queue
#   .venv\Scripts\python.exe -m backend.cli stats
#
# It only sets variables for this window; closing the window clears them.

$ErrorActionPreference = 'Continue'

$root = Split-Path -Parent $PSScriptRoot
$file = Join-Path $root 'backend\.env'

if (-not (Test-Path $file)) {
    Write-Host 'backend\.env not found. Run dev\start.bat once (it generates the file).'
    exit 1
}

$set = 0
foreach ($line in (Get-Content -Path $file -Encoding UTF8)) {
    $t = $line.Trim()
    if ($t -eq '' -or $t.StartsWith('#')) { continue }
    if (-not $t.Contains('=')) { continue }
    $pair = $t -split '=', 2
    $name = $pair[0].Trim()
    $value = $pair[1].Trim().Trim('"').Trim("'")
    Set-Item -Path ('Env:' + $name) -Value $value
    $set = $set + 1
}
Write-Host ('loaded ' + $set + ' variable(s) from backend\.env')
if ($env:DATABASE_URL) { Write-Host ('DATABASE_URL host: ' + $env:DATABASE_URL) }
