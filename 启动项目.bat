@echo off
setlocal

set "ROOT_DIR=%~dp0"
cd /d "%ROOT_DIR%"

echo [PromptClarifier] Starting backend and frontend...
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT_DIR%start-dev.ps1"

if errorlevel 1 (
    echo.
    echo [PromptClarifier] Startup failed. Check the error message above.
    pause
    exit /b 1
)

echo.
echo [PromptClarifier] Startup command completed.
echo Backend:  http://127.0.0.1:8000
echo Frontend: http://127.0.0.1:5173
pause
