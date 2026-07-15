[CmdletBinding()]
param(
    [string]$OutputDirectory = ""
)

$ErrorActionPreference = "Stop"

$ProjectRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$ExtensionRoot = Join-Path $ProjectRoot "extension"
$DistRoot = Join-Path $ExtensionRoot "dist"
$ManifestPath = Join-Path $DistRoot "manifest.json"

if (-not (Test-Path -LiteralPath $ManifestPath)) {
    throw "extension/dist/manifest.json is missing. Run npm run build first."
}

$Manifest = Get-Content -LiteralPath $ManifestPath -Raw -Encoding UTF8 | ConvertFrom-Json
$Version = [string]$Manifest.version
if ($Version -notmatch '^\d+\.\d+\.\d+(\.\d+)?$') {
    throw "Manifest version is invalid: $Version"
}
$PackageManifest = Get-Content -LiteralPath (Join-Path $ExtensionRoot "package.json") -Raw -Encoding UTF8 | ConvertFrom-Json
if ([string]$PackageManifest.version -ne $Version) {
    throw "extension/package.json version must match manifest version $Version."
}

if ([string]::IsNullOrWhiteSpace($OutputDirectory)) {
    $OutputDirectory = Join-Path $ProjectRoot "artifacts"
} elseif (-not [System.IO.Path]::IsPathRooted($OutputDirectory)) {
    $OutputDirectory = Join-Path $ProjectRoot $OutputDirectory
}
$OutputDirectory = [System.IO.Path]::GetFullPath($OutputDirectory)
New-Item -ItemType Directory -Path $OutputDirectory -Force | Out-Null

$TagName = $env:GITHUB_REF_NAME
if ($TagName -and $TagName -match '^v\d') {
    if ($TagName -ne "v$Version") {
        throw "Git tag $TagName does not match manifest version v$Version."
    }
}

function Assert-ZipEntries {
    param(
        [Parameter(Mandatory = $true)][string]$ArchivePath,
        [Parameter(Mandatory = $true)][string[]]$RequiredEntries
    )

    Add-Type -AssemblyName System.IO.Compression.FileSystem
    $Archive = [System.IO.Compression.ZipFile]::OpenRead($ArchivePath)
    try {
        $Entries = @($Archive.Entries | ForEach-Object { $_.FullName.Replace('\', '/') })
        foreach ($RequiredEntry in $RequiredEntries) {
            if ($Entries -notcontains $RequiredEntry) {
                throw "Archive is missing required entry: $RequiredEntry"
            }
        }
    } finally {
        $Archive.Dispose()
    }
}

$ExtensionArchive = Join-Path $OutputDirectory "PromptClarifier-extension-v$Version.zip"
if (Test-Path -LiteralPath $ExtensionArchive) {
    Remove-Item -LiteralPath $ExtensionArchive -Force
}
Compress-Archive -Path (Join-Path $DistRoot "*") -DestinationPath $ExtensionArchive -CompressionLevel Optimal

$ExtensionRequiredEntries = @(
    "manifest.json",
    [string]$Manifest.background.service_worker,
    [string]$Manifest.options_ui.page
)
foreach ($ContentScript in $Manifest.content_scripts) {
    foreach ($ScriptPath in $ContentScript.js) {
        $ExtensionRequiredEntries += [string]$ScriptPath
    }
}
Assert-ZipEntries -ArchivePath $ExtensionArchive -RequiredEntries $ExtensionRequiredEntries

$StagingRoot = Join-Path $OutputDirectory ".package-staging"
$BundleName = "PromptClarifier-v$Version"
$BundleRoot = Join-Path $StagingRoot $BundleName
if (Test-Path -LiteralPath $StagingRoot) {
    Remove-Item -LiteralPath $StagingRoot -Recurse -Force
}

New-Item -ItemType Directory -Path $BundleRoot -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $BundleRoot "backend") -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $BundleRoot "extension") -Force | Out-Null
New-Item -ItemType Directory -Path (Join-Path $BundleRoot "native-host") -Force | Out-Null

Copy-Item -LiteralPath (Join-Path $ProjectRoot "backend\app") -Destination (Join-Path $BundleRoot "backend") -Recurse
foreach ($BackendFile in @("requirements.txt", ".env.example")) {
    Copy-Item -LiteralPath (Join-Path $ProjectRoot "backend\$BackendFile") -Destination (Join-Path $BundleRoot "backend\$BackendFile")
}
Copy-Item -LiteralPath $DistRoot -Destination (Join-Path $BundleRoot "extension") -Recurse

foreach ($NativeFile in @("PromptClarifierNativeHost.cs", "install.ps1", "uninstall.ps1", "verify.ps1")) {
    Copy-Item -LiteralPath (Join-Path $ProjectRoot "native-host\$NativeFile") -Destination (Join-Path $BundleRoot "native-host\$NativeFile")
}
foreach ($RootFile in @(
    ".env.example",
    "README.md",
    "start-dev.ps1"
)) {
    Copy-Item -LiteralPath (Join-Path $ProjectRoot $RootFile) -Destination (Join-Path $BundleRoot $RootFile)
}

# Resolve localized launcher names by stable ASCII markers so Windows PowerShell 5.1
# does not depend on the script file's BOM or the machine's active code page.
$BatchMarkers = @("native-host\install.ps1", "native-host\uninstall.ps1", "-Target backend")
foreach ($Marker in $BatchMarkers) {
    $MatchedBatch = Get-ChildItem -LiteralPath $ProjectRoot -Filter "*.bat" -File | Where-Object {
        (Get-Content -LiteralPath $_.FullName -Raw) -like "*$Marker*"
    } | Select-Object -First 1
    if (-not $MatchedBatch) {
        throw "Cannot find required launcher containing marker: $Marker"
    }
    Copy-Item -LiteralPath $MatchedBatch.FullName -Destination (Join-Path $BundleRoot $MatchedBatch.Name)
}

$BundleArchive = Join-Path $OutputDirectory "PromptClarifier-windows-v$Version.zip"
if (Test-Path -LiteralPath $BundleArchive) {
    Remove-Item -LiteralPath $BundleArchive -Force
}
Compress-Archive -LiteralPath $BundleRoot -DestinationPath $BundleArchive -CompressionLevel Optimal
Assert-ZipEntries -ArchivePath $BundleArchive -RequiredEntries @(
    "$BundleName/extension/dist/manifest.json",
    "$BundleName/backend/app/main.py",
    "$BundleName/native-host/install.ps1"
)

$BundleZip = [System.IO.Compression.ZipFile]::OpenRead($BundleArchive)
try {
    $BatchEntryCount = @($BundleZip.Entries | Where-Object {
        $_.FullName.Replace('\', '/').StartsWith("$BundleName/") -and $_.FullName.EndsWith(".bat")
    }).Count
    if ($BatchEntryCount -lt 3) {
        throw "Windows bundle must contain the install, uninstall, and backend launchers."
    }
} finally {
    $BundleZip.Dispose()
}

Remove-Item -LiteralPath $StagingRoot -Recurse -Force

Write-Host "Extension package: $ExtensionArchive" -ForegroundColor Green
Write-Host "Windows bundle:   $BundleArchive" -ForegroundColor Green
