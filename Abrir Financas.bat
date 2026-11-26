@echo off
chcp 65001 >nul
title Financas
cd /d "%~dp0Aplicativo"
set "VENV=%LOCALAPPDATA%\ControleFinanceiro\.venv"
set "VPY=%VENV%\Scripts\python.exe"
set "CHECK=import sys; sys.exit(0 if sys.version_info >= (3, 12) else 1)"
set "PY="
py -3 -c "%CHECK%" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "%CHECK%" >nul 2>nul && set "PY=python"
if not defined PY goto sem_python

if exist "%VPY%" goto deps
echo Preparando o aplicativo pela primeira vez. Isso leva um minuto...
%PY% -m venv "%VENV%" || goto erro

:deps
fc /b requirements.txt "%VENV%\requirements.installed" >nul 2>nul && goto run
echo Instalando dependencias...
"%VPY%" -m pip install --disable-pip-version-check -q -r requirements.txt || goto erro
copy /y requirements.txt "%VENV%\requirements.installed" >nul

:run
rem Desktop shortcut that opens the app in the background, with the app icon (created once).
powershell -NoProfile -Command "$l = Join-Path ([Environment]::GetFolderPath('Desktop')) ('Finan' + [char]0xE7 + 'as.lnk'); if (-not (Test-Path $l)) { $s = (New-Object -ComObject WScript.Shell).CreateShortcut($l); $s.TargetPath = '%VENV%\Scripts\pythonw.exe'; $s.Arguments = '-m financas.launcher'; $s.WorkingDirectory = '%CD%'; $s.IconLocation = '%CD%\financas\web\static\favicon.ico'; $s.Description = 'Controle financeiro pessoal'; $s.Save() }" >nul 2>nul
if "%~1"=="--console" goto console
rem Runs without a window; stop it from the app menu (Encerrar app).
start "" "%VENV%\Scripts\pythonw.exe" -m financas.launcher
exit /b 0

:console
"%VPY%" -m financas.cli start
if errorlevel 1 goto erro
exit /b 0

:sem_python
echo.
echo Python 3.12 ou mais novo nao esta instalado neste computador.
echo Instale em https://www.python.org/downloads/
echo Na primeira tela do instalador, marque "Add python.exe to PATH".
echo Depois feche esta janela e abra o atalho de novo.
echo.
pause
exit /b 1

:erro
echo.
echo Algo deu errado. Veja a mensagem acima.
pause
exit /b 1
