@echo off
chcp 65001 >nul
cd /d "%~dp0"
title Nexora - update
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0update.ps1" %*
echo.
pause
