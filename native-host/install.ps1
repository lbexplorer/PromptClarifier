[CmdletBinding()]
param(
    [string]$ExtensionId = "bfknkbhipfbnjfepikpphcgbcoffhiec"
)

$ErrorActionPreference = "Stop"

if ($ExtensionId -notmatch '^[a-p]{32}$') {
    throw "ExtensionId must be the 32-character Chrome extension id."
}

$NativeHostDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$ProjectRoot = Split-Path -Parent $NativeHostDir
$InstallDir = Join-Path $env:LOCALAPPDATA "PromptClarifier\NativeHost"
$HostExe = Join-Path $InstallDir "PromptClarifierNativeHost.exe"
$HostManifest = Join-Path $InstallDir "com.promptclarifier.launcher.json"
$SourceFile = Join-Path $NativeHostDir "PromptClarifierNativeHost.cs"
$RegistryPath = "HKCU:\Software\Google\Chrome\NativeMessagingHosts\com.promptclarifier.launcher"

New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null

if (Test-Path -LiteralPath $HostExe) {
    Remove-Item -LiteralPath $HostExe -Force
}

# Compile a small fixed-purpose host so Chrome never receives a general command runner.
Add-Type -Path $SourceFile -OutputAssembly $HostExe -OutputType ConsoleApplication
$Utf8WithoutBom = New-Object System.Text.UTF8Encoding($false)
[System.IO.File]::WriteAllText((Join-Path $InstallDir "project-root.txt"), $ProjectRoot, $Utf8WithoutBom)

$ManifestData = [ordered]@{
    name = "com.promptclarifier.launcher"
    description = "PromptClarifier Windows local backend launcher"
    path = $HostExe
    type = "stdio"
    allowed_origins = @("chrome-extension://$ExtensionId/")
}
[System.IO.File]::WriteAllText($HostManifest, ($ManifestData | ConvertTo-Json -Depth 3), $Utf8WithoutBom)

New-Item -Path $RegistryPath -Force | Out-Null
Set-Item -Path $RegistryPath -Value $HostManifest

Write-Host ""
Write-Host "PromptClarifier Windows local enhancement installed." -ForegroundColor Green
Write-Host "Extension ID: $ExtensionId"
Write-Host "Native host: $HostExe"
Write-Host "Please reload the extension once in chrome://extensions."
