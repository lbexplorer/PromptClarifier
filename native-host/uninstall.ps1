$ErrorActionPreference = "Stop"
$RegistryPath = "HKCU:\Software\Google\Chrome\NativeMessagingHosts\com.promptclarifier.launcher"
$InstallDir = Join-Path $env:LOCALAPPDATA "PromptClarifier\NativeHost"

if (Test-Path -LiteralPath $RegistryPath) {
    Remove-Item -LiteralPath $RegistryPath -Recurse -Force
}
if (Test-Path -LiteralPath $InstallDir) {
    Remove-Item -LiteralPath $InstallDir -Recurse -Force
}

Write-Host "PromptClarifier Windows local enhancement uninstalled." -ForegroundColor Green
