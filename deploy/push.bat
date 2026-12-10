@echo off
rem push.bat -- double-click me to push this repository to GitHub.
rem The real work is in push.ps1 (no credentials are stored anywhere here).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0push.ps1"
