@echo off
setlocal EnableExtensions
title Inventory API
cd /d "%~dp0"

rem ==== Settings (change if needed) ====================================
if not defined PORT set PORT=8000
if not defined ALLOWED_ORIGINS set ALLOWED_ORIGINS=http://localhost:3000
rem Run tests before starting? 1 = yes, 0 = no
if not defined RUN_TESTS set RUN_TESTS=1
rem ===================================================================

echo.
echo [1/5] Checking Python...
set "PY="
where py >nul 2>&1 && set "PY=py -3"
if not defined PY ( where python >nul 2>&1 && set "PY=python" )
if not defined PY (
    echo   Python not found. Install Python 3.11 or newer from python.org
    echo   and tick "Add python.exe to PATH" during install.
    goto :fail
)
%PY% -c "import sys; sys.exit(0 if sys.version_info >= (3, 11) else 1)"
if errorlevel 1 (
    echo   Python 3.11 or newer is required. Found:
    %PY% --version
    goto :fail
)
%PY% --version

echo.
echo [2/5] Preparing virtual environment (.venv)...
if not exist ".venv\Scripts\python.exe" (
    %PY% -m venv .venv
    if errorlevel 1 ( echo   Could not create .venv & goto :fail )
)
set "VPY=.venv\Scripts\python.exe"

rem Reinstall only when requirements changed since the last successful install
set "NEED_INSTALL=1"
if exist ".venv\installed.txt" (
    fc /b requirements-dev.txt ".venv\installed-dev.txt" >nul 2>&1 && fc /b requirements.txt ".venv\installed.txt" >nul 2>&1 && set "NEED_INSTALL=0"
)
if "%NEED_INSTALL%"=="1" (
    echo   Installing packages, first run takes a few minutes...
    "%VPY%" -m pip install --upgrade pip -q
    "%VPY%" -m pip install -r requirements-dev.txt -q
    if errorlevel 1 ( echo   pip install failed. Check your internet connection. & goto :fail )
    copy /y requirements.txt ".venv\installed.txt" >nul
    copy /y requirements-dev.txt ".venv\installed-dev.txt" >nul
) else (
    echo   Packages already installed.
)

echo.
echo [3/5] Checking data tables...
set "MISSING="
for %%F in (policy_current.parquet projection.parquet forecast.parquet shap_sku.parquet sku_params.parquet suppliers.parquet stores.parquet backtest_policies.parquet lt_support.npy lt_prob.npy engine_config.json) do (
    if not exist "data\%%F" set "MISSING=1" & echo   missing: data\%%F
)
if not defined MISSING (
    echo   All tables present.
    goto :tests
)
echo.
echo   Some tables are missing. Paste the path to outputs\policy\tables from the notebook,
set "SRC="
set /p "SRC=  or press Enter to cancel: "
if not defined SRC goto :fail
set "SRC=%SRC:"=%"
"%VPY%" scripts\copy_tables.py "%SRC%"
if errorlevel 1 goto :fail

:tests
if not exist ".env" (
    copy /y .env.example .env >nul
    echo   Created .env from .env.example. Put your GROQ_API_KEY or GEMINI_API_KEY in it for /chat.
)
findstr /r /c:"^GROQ_API_KEY=..*" /c:"^GEMINI_API_KEY=..*" /c:"^LLM_CHAIN=ollama" .env >nul || echo   Note: no LLM key in .env, so /chat will return 503. Everything else works.

echo.
if "%RUN_TESTS%"=="1" (
    echo [4/5] Running tests...
    "%VPY%" -m pytest -q
    if errorlevel 1 (
        echo.
        echo   Some tests failed. If only test_optimize_agrees_with_notebook failed,
        echo   the tables come from the old notebook: re-run inventory_policy_fixed.ipynb.
        choice /c YN /m "  Start the server anyway"
        if errorlevel 2 goto :fail
    )
) else (
    echo [4/5] Tests skipped ^(RUN_TESTS=0^).
)

echo.
echo [5/5] Starting the API on http://127.0.0.1:%PORT%  ^(Ctrl+C to stop^)
netstat -ano | findstr /r /c:":%PORT% .*LISTENING" >nul && (
    echo   Port %PORT% is already in use. Close the other program or set PORT to another number.
    goto :fail
)
if not defined NO_BROWSER start "" cmd /c "timeout /t 5 >nul & start http://127.0.0.1:%PORT%/docs"
"%VPY%" -m uvicorn app.main:app --host 127.0.0.1 --port %PORT%
echo.
echo Server stopped.
pause
exit /b 0

:fail
echo.
echo Stopped. Fix the message above and run this file again.
pause
exit /b 1
