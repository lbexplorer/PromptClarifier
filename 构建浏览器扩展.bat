@echo off
setlocal
set "ROOT_DIR=%~dp0"
cd /d "%ROOT_DIR%"

where npm >nul 2>nul
if errorlevel 1 (
    echo [PromptClarifier] Node.js and npm are required to build from source.
    echo Download Node.js 18 or later from https://nodejs.org/
    if not "%PROMPTCLARIFIER_NONINTERACTIVE%"=="1" pause
    exit /b 1
)

echo [PromptClarifier] Preparing browser extension...
pushd "%ROOT_DIR%extension"
if not exist "node_modules" (
    echo [1/3] Installing extension dependencies...
    call npm ci
    if errorlevel 1 goto :failed
)

echo [2/3] Building and verifying extension...
call npm run build
if errorlevel 1 goto :failed
popd

echo [3/3] Creating distributable packages...
powershell -NoProfile -ExecutionPolicy Bypass -File "%ROOT_DIR%extension\scripts\package-extension.ps1"
if errorlevel 1 goto :failed_root

echo.
echo [PromptClarifier] Build completed.
echo Chrome unpacked extension: %ROOT_DIR%extension\dist
echo ZIP packages: %ROOT_DIR%artifacts
if not "%PROMPTCLARIFIER_NONINTERACTIVE%"=="1" start "" "%ROOT_DIR%extension\dist"
if not "%PROMPTCLARIFIER_NONINTERACTIVE%"=="1" pause
exit /b 0

:failed
popd
:failed_root
echo.
echo [PromptClarifier] Build failed. Check the error above.
if not "%PROMPTCLARIFIER_NONINTERACTIVE%"=="1" pause
exit /b 1
