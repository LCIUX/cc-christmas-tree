# start.ps1 -- run the whole site locally: embedded PostgreSQL + FastAPI + static site.
#
# Double-click start.bat, or from a terminal:
#   powershell -NoProfile -ExecutionPolicy Bypass -File dev\start.ps1
#
# What it does:
#   1. finds Python (py -3 / python) and creates .venv in the repo root if missing
#   2. pip install -r backend\requirements.txt  + pgserver   (skipped when unchanged)
#   3. runs main.py (repo root) with --open, which starts everything and opens the page
#
# In PyCharm you can skip this script entirely: select .venv as the interpreter and
# run main.py. To pass flags, call it with the venv python directly:
#   .venv\Scripts\python.exe main.py --reset
#
# This script needs no admin rights and stores no secrets beyond backend\.env
# (git-ignored). Console text is ASCII: Windows consoles are cp936 by default.

$ErrorActionPreference = 'Continue'
$ProgressPreference    = 'SilentlyContinue'

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$venv = Join-Path $root '.venv'
$pyexe = Join-Path $venv 'Scripts\python.exe'

Write-Host ''
Write-Host ('folder : ' + $root)

# --- 1. interpreter ---------------------------------------------------------
if (-not (Test-Path $pyexe)) {
    $hostPy = $null
    $hostArgs = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $hostPy = (Get-Command py).Source
        $hostArgs = @('-3')
    } elseif (Get-Command python -ErrorAction SilentlyContinue) {
        $hostPy = (Get-Command python).Source
    } elseif (Get-Command python3 -ErrorAction SilentlyContinue) {
        $hostPy = (Get-Command python3).Source
    }
    if (-not $hostPy) {
        Write-Host 'ERROR: Python was not found in PATH.'
        Write-Host 'Install it (3.10 or newer) and tick "Add python.exe to PATH":'
        Write-Host '    winget install -id Python.Python.3.12'
        Write-Host 'Then run this script again.'
        Read-Host 'Press Enter to close'
        exit 1
    }
    Write-Host ('python : ' + $hostPy)
    Write-Host 'creating .venv ...'
    & $hostPy @hostArgs -m venv $venv
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $pyexe)) {
        Write-Host 'ERROR: "python -m venv" failed. See the message above.'
        Read-Host 'Press Enter to close'
        exit 1
    }
}
Write-Host ('venv   : ' + $pyexe)

# --- 2. dependencies (only when requirements changed) ----------------------
$stamp = Join-Path $venv '.deps.stamp'
$req = Join-Path $root 'backend\requirements.txt'
$need = -not (Test-Path $stamp)
if (-not $need) {
    $need = (Get-Item $req).LastWriteTime -gt (Get-Item $stamp).LastWriteTime
}
if ($need) {
    Write-Host 'installing backend requirements + pgserver (first run takes a minute) ...'
    & $pyexe -m pip install --upgrade pip
    & $pyexe -m pip install -r $req pgserver
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'ERROR: pip install failed. Network or proxy problem?'
        Read-Host 'Press Enter to close'
        exit 1
    }
    Set-Content -Path $stamp -Value (Get-Date -Format 's')
} else {
    Write-Host 'deps   : ok (stamp matches requirements.txt)'
}

# --- 3. up -----------------------------------------------------------------
Write-Host ''
& $pyexe 'main.py' '--open'
$code = $LASTEXITCODE
Write-Host ''
if ($code -ne 0) { Write-Host ('dev server exited with code ' + $code) }
Read-Host 'Press Enter to close'
exit $code
