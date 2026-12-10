@echo off
rem dbcheck.bat -- double-click me when main.py cannot connect to your PostgreSQL.
rem It asks the server three things (SSLRequest, a plaintext startup packet) and then
rem tries asyncpg with each TLS mode, printing which one actually got through.
rem Read-only: it never creates, alters or deletes anything. Passwords are masked.
setlocal
set "ROOT=%~dp0.."
if exist "%ROOT%\.venv\Scripts\python.exe" (
    "%ROOT%\.venv\Scripts\python.exe" "%~dp0dbcheck.py"
) else (
    where py >nul 2>nul
    if errorlevel 1 (
        python "%~dp0dbcheck.py"
    ) else (
        py -3 "%~dp0dbcheck.py"
    )
)
echo.
echo (If it says it cannot find python, run it with the full path:)
echo     D:\PYTHON\python.exe dev\dbcheck.py
echo.
pause
