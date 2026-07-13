@echo off
setlocal
set "ROOT_DIR=%~dp0"

echo [PromptClarifier] Installing Windows local enhancement...
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT_DIR%native-host\install.ps1"
if errorlevel 1 (
    echo.
    echo Installation failed. Check the error above.
    pause
    exit /b 1
)

echo.
echo Installation complete. Reload PromptClarifier in chrome://extensions once.
pause
