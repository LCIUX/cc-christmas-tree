# start.ps1 -- run the whole site locally: PostgreSQL + FastAPI + static site.
#
# Double-click start.bat, or from a terminal:
#   powershell -NoProfile -ExecutionPolicy Bypass -File dev\start.ps1
#
# What it does:
#   1. picks a Python that pgserver supports (3.9-3.12, 64-bit) and creates .venv
#   2. pip install -r backend\requirements.txt + pgserver   (skipped when unchanged)
#   3. runs main.py --open  (embedded PostgreSQL, uvicorn on :8080, site on :8765)
#
# In PyCharm you can skip this script: point the project interpreter at .venv and run
# main.py. To pass flags, call it with the venv python directly, e.g.
#   .venv\Scripts\python.exe main.py --reset
#
# Needs no admin rights. backend\.env (git-ignored) is the only place secrets live.
# Console text here is ASCII: Windows PowerShell 5.1 reads .ps1 as the system codepage.

$ErrorActionPreference = 'Continue'
$ProgressPreference    = 'SilentlyContinue'

$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
$venv  = Join-Path $root '.venv'
$pyexe = Join-Path $venv 'Scripts\python.exe'

Write-Host ''
Write-Host ('folder : ' + $root)

function Probe($exe, $argv) {
    # -> hashtable with ok / ver / bits, for one candidate interpreter
    $r = @{ ok = $false; ver = ''; bits = 0; exe = $exe; argv = $argv }
    if (-not (Get-Command $exe -ErrorAction SilentlyContinue)) { return $r }
    $out = & $exe @argv -c "import sys,struct;print('%d.%d %d' % (sys.version_info[0], sys.version_info[1], struct.calcsize('P')*8))" 2>&1
    if ($LASTEXITCODE -ne 0) { return $r }
    $parts = ('' + ($out | Select-Object -Last 1)).Trim() -split ' '
    if ($parts.Count -lt 2) { return $r }
    $r.ok = $true; $r.ver = $parts[0]; $r.bits = [int]$parts[1]
    return $r
}

if (-not (Test-Path $pyexe)) {
    $cands = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        $pypath = (Get-Command py).Source
        foreach ($flag in @('-3.12', '-3.11', '-3.10', '-3.9', '-3')) {
            $cands += , @($pypath, @($flag))
        }
    }
    foreach ($name in @('python', 'python3')) {
        if (Get-Command $name -ErrorAction SilentlyContinue) {
            $cands += , @((Get-Command $name).Source, @())
        }
    }

    $good = $null
    $any = $null
    foreach ($c in $cands) {
        $p = Probe $c[0] $c[1]
        if (-not $p.ok) { continue }
        if (-not $any) { $any = $p }
        $minor = [int](($p.ver -split '\.')[1])
        Write-Host ('found  : python ' + $p.ver + ' (' + $p.bits + '-bit)  ' + $c[0] + ' ' + ($c[1] -join ' '))
        if ($p.bits -eq 64 -and $minor -ge 9 -and $minor -le 12) { $good = $p; break }
    }

    if (-not $good) {
        Write-Host ''
        Write-Host 'No usable interpreter found for the embedded PostgreSQL.'
        Write-Host 'pgserver only has wheels for CPython 3.9-3.12 (64-bit) and no source'
        Write-Host 'distribution, so Python 3.13+ cannot provide it at all.'
        Write-Host ''
        Write-Host '  Option A (least friction): install Python 3.12 and re-run this file:'
        Write-Host '      winget install -id Python.Python.3.12'
        Write-Host ''
        Write-Host '  Option B: use your own PostgreSQL, no pgserver needed:'
        if ($any) { Write-Host ('      (your python is ' + $any.ver + ' - fine for the backend itself)') }
        Write-Host '      winget install -id PostgreSQL.PostgreSQL'
        Write-Host '      then put one line into backend\.env :'
        Write-Host '      DATABASE_URL=postgresql://postgres:PASSWORD@127.0.0.1:5432/giftwall'
        Write-Host '      and run main.py from PyCharm (main.py creates the database).'
        Read-Host 'Press Enter to close'
        exit 1
    }

    Write-Host ('python : ' + $good.ver + ' (' + $good.bits + '-bit)  ->  ' + $good.exe + ' ' + ($good.argv -join ' '))
    Write-Host 'creating .venv ...'
    & $good.exe @($good.argv) -m venv $venv
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path $pyexe)) {
        Write-Host 'ERROR: "python -m venv" failed. See the message above.'
        Read-Host 'Press Enter to close'
        exit 1
    }
}
Write-Host ('venv   : ' + $pyexe)

# --- dependencies (only when requirements changed) --------------------------
$stamp = Join-Path $venv '.deps.stamp'
$req = Join-Path $root 'backend\requirements.txt'
$need = -not (Test-Path $stamp)
if (-not $need) {
    $need = (Get-Item $req).LastWriteTime -gt (Get-Item $stamp).LastWriteTime
}
if ($need) {
    Write-Host 'installing backend requirements + pgserver (first run downloads ~60 MB) ...'
    & $pyexe -m pip install --upgrade pip
    & $pyexe -m pip install -r $req pgserver
    if ($LASTEXITCODE -ne 0) {
        Write-Host 'ERROR: pip install failed (network, proxy, or a mirror without pgserver).'
        Write-Host 'Retry once against the official index:'
        Write-Host ('    & "' + $pyexe + '" -m pip install -r backend\requirements.txt pgserver -i https://pypi.org/simple')
        Read-Host 'Press Enter to close'
        exit 1
    }
    Set-Content -Path $stamp -Value (Get-Date -Format 's')
} else {
    Write-Host 'deps   : ok (stamp matches requirements.txt)'
}

# --- up ---------------------------------------------------------------------
Write-Host ''
& $pyexe 'main.py' '--open'
$code = $LASTEXITCODE
Write-Host ''
if ($code -ne 0) { Write-Host ('main.py exited with code ' + $code) }
Read-Host 'Press Enter to close'
exit $code
