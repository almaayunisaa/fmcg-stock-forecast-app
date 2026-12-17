@echo off
setlocal EnableExtensions
title Restock desk (frontend)
cd /d "%~dp0"

echo.
echo [1/3] Checking Node.js...
where node >nul 2>&1 || (
    echo   Node.js not found. Install Node.js 20 or newer ^(LTS^) from nodejs.org, then run this again.
    goto :fail
)
node -e "process.exit(+process.versions.node.split('.')[0] >= 20 ? 0 : 1)"
if errorlevel 1 (
    echo   Node.js 20 or newer is required. Found:
    node -v
    goto :fail
)
node -v

echo.
echo [2/3] Installing packages if needed...
if not exist "node_modules\next" (
    call npm install --no-audit --no-fund
    if errorlevel 1 ( echo   npm install failed. Check your internet connection. & goto :fail )
) else (
    echo   Packages already installed.
)
if not exist ".env.local" (
    copy /y .env.example .env.local >nul
    echo   Created .env.local pointing to http://127.0.0.1:8000
)

echo.
echo [3/3] Starting the app on http://localhost:3000  ^(Ctrl+C to stop^)
echo   The backend must be running too ^(backend\run_backend.bat^).
if not defined NO_BROWSER start "" cmd /c "timeout /t 8 >nul & start http://localhost:3000"
call npm run dev
pause
exit /b 0

:fail
echo.
echo Stopped. Fix the message above and run this file again.
pause
exit /b 1
