@echo off
setlocal
title Restock desk launcher
cd /d "%~dp0"

rem Opens two windows: the API (backend) and the app (frontend). Close a window to stop it.
set NO_BROWSER=1
if not defined RUN_TESTS set RUN_TESTS=0
start "Restock API" /D "%~dp0backend" cmd /k run_backend.bat
start "Restock app" /D "%~dp0frontend" cmd /k run_frontend.bat

echo Waiting for the app to start. The first run installs packages and can take a few minutes...
:wait
timeout /t 3 >nul
curl -s -o nul http://localhost:3000 || goto wait
start "" http://localhost:3000
echo Restock desk is open at http://localhost:3000
timeout /t 5 >nul
