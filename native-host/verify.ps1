$ErrorActionPreference = "Stop"
$NativeHostDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$OutputPath = Join-Path $env:TEMP "PromptClarifierNativeHost.verify.exe"

try {
    if (Test-Path -LiteralPath $OutputPath) {
        Remove-Item -LiteralPath $OutputPath -Force
    }
    Add-Type `
        -Path (Join-Path $NativeHostDir "PromptClarifierNativeHost.cs") `
        -OutputAssembly $OutputPath `
        -OutputType ConsoleApplication
    if (-not (Test-Path -LiteralPath $OutputPath)) {
        throw "Native host executable was not generated."
    }

    [scriptblock]::Create((Get-Content -LiteralPath (Join-Path $NativeHostDir "install.ps1") -Raw)) | Out-Null
    [scriptblock]::Create((Get-Content -LiteralPath (Join-Path $NativeHostDir "uninstall.ps1") -Raw)) | Out-Null
    Write-Host "Native host executable and installer scripts verified."
}
finally {
    if (Test-Path -LiteralPath $OutputPath) {
        Remove-Item -LiteralPath $OutputPath -Force
    }
}
