@echo off
setlocal
set "ROOT_DIR=%~dp0"

powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT_DIR%native-host\uninstall.ps1"
if errorlevel 1 (
    echo.
    echo Uninstall failed. Check the error above.
    pause
    exit /b 1
)

echo.
pause
