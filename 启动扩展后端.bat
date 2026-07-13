@echo off
setlocal

set "ROOT_DIR=%~dp0"
cd /d "%ROOT_DIR%"

echo [PromptClarifier Extension] Starting backend...
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT_DIR%start-dev.ps1" -Target backend

if errorlevel 1 (
    echo.
    echo [PromptClarifier Extension] Backend startup failed. Check the error message above.
    pause
    exit /b 1
)

echo.
echo [PromptClarifier Extension] Backend startup command completed.
echo Backend: http://127.0.0.1:8000
echo Keep the backend terminal open while using the Chrome extension.
