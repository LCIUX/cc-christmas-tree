# push.ps1 -- push this repository to GitHub (LCIUX/cc-christmas-tree)
#
# Run it by double clicking push.bat, or from PowerShell:
#   powershell -NoProfile -ExecutionPolicy Bypass -File deploy\push.ps1
#
# It stores NO credentials. Git asks you to sign in the first time
# (Git Credential Manager opens a browser window for github.com).
# Works on both Windows PowerShell 5.1 and PowerShell 7.

$ErrorActionPreference = 'Continue'
$ProgressPreference    = 'SilentlyContinue'

$root   = Split-Path -Parent $PSScriptRoot
$owner  = 'LCIUX'
$repo   = 'cc-christmas-tree'
$branch = 'main'
$url    = 'https://github.com/' + $owner + '/' + $repo + '.git'

Set-Location $root
Write-Host ''
Write-Host ('folder : ' + $root)
Write-Host ('target : ' + $url)
Write-Host ''

$git = Get-Command git -ErrorAction SilentlyContinue
if (-not $git) {
    Write-Host 'ERROR: git is not in PATH. Install Git for Windows, then run this again.'
    Read-Host 'Press Enter to close'
    exit 1
}

# --- origin: add it, or point it at the right place --------------------------
$remotes = @(& git remote 2>&1)
if ($remotes -contains 'origin') {
    & git remote set-url origin $url
} else {
    & git remote add origin $url
}
Write-Host ('origin : ' + (& git remote get-url origin))

# --- branch must exist locally ----------------------------------------------
& git rev-parse --verify ("refs/heads/" + $branch) > $null 2>&1
if ($LASTEXITCODE -ne 0) {
    Write-Host ('ERROR: local branch "' + $branch + '" not found. Current branches:')
    & git branch
    Read-Host 'Press Enter to close'
    exit 1
}
$count = (& git rev-list --count $branch 2>&1)
Write-Host ('branch : ' + $branch + '  (' + $count + ' commit(s))')

# --- tell the user about anything uncommitted, but do not stop for it --------
$dirty = @(& git status --porcelain 2>&1)
if ($dirty.Count -gt 0) {
    Write-Host ''
    Write-Host ('NOTE: ' + $dirty.Count + ' uncommitted change(s) will NOT be pushed. First few:')
    foreach ($line in ($dirty | Select-Object -First 6)) { Write-Host ('      ' + $line) }
}

# --- push -------------------------------------------------------------------
Write-Host ''
Write-Host 'Pushing... (a browser window may open for GitHub sign-in)'
& git push -u origin ($branch + ':' + $branch)
$code = $LASTEXITCODE

Write-Host ''
if ($code -eq 0) {
    Write-Host ('DONE  ->  ' + $url)
    Write-Host ('        https://github.com/' + $owner + '/' + $repo)
} else {
    Write-Host ('FAILED, git exit code ' + $code)
    Write-Host 'Usual causes:'
    Write-Host '  1. not signed in / the token has no write access to this repo'
    Write-Host '  2. the remote repo is not empty, so the histories do not match'
    Write-Host 'For case 2, only if you really want to overwrite the remote:'
    Write-Host ('  git push -u --force origin ' + $branch)
}
Read-Host 'Press Enter to close'
exit $code
