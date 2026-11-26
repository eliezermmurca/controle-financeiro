@echo off
rem Double-click to install or update Financas for this Windows user (no admin needed).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0instalador\instalar.ps1" %*
if errorlevel 1 pause
