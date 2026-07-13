[CmdletBinding()]
param(
    [ValidateSet("all", "backend", "frontend")]
    [string]$Target = "all",

    [switch]$SkipInstall,
    [switch]$DryRun,

    [switch]$Hidden,

    [switch]$Managed,

    [string]$PidFile = "",

    [ValidateRange(1, 1440)]
    [int]$IdleMinutes = 20
)

$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $RootDir "backend"
$FrontendDir = Join-Path $RootDir "frontend"
$VenvPython = Join-Path $BackendDir ".venv\Scripts\python.exe"
$NodeModulesDir = Join-Path $FrontendDir "node_modules"

function Write-DevLog {
    param([string]$Message)
    Write-Host "[start-dev] $Message"
}

function Invoke-DevStep {
    param(
        [string]$Message,
        [scriptblock]$Step
    )

    Write-DevLog $Message
    if (-not $DryRun) {
        & $Step
    }
}

function Resolve-DevShell {
    $pwsh = Get-Command "pwsh" -ErrorAction SilentlyContinue
    if ($pwsh) {
        return $pwsh.Source
    }

    $powershell = Get-Command "powershell" -ErrorAction SilentlyContinue
    if ($powershell) {
        return $powershell.Source
    }

    throw "PowerShell executable was not found."
}

function Test-BackendDependencies {
    if (-not (Test-Path -LiteralPath $VenvPython)) {
        return $false
    }

    & $VenvPython -c "import fastapi, langgraph, langsmith, uvicorn, pydantic, dotenv" *> $null
    return $LASTEXITCODE -eq 0
}

function Ensure-BackendReady {
    if (-not (Test-Path -LiteralPath $BackendDir)) {
        throw "Backend directory not found: $BackendDir"
    }

    if (-not (Test-Path -LiteralPath $VenvPython)) {
        if ($SkipInstall) {
            throw "Backend virtual environment is missing. Run without -SkipInstall to create it."
        }

        Invoke-DevStep "Creating backend virtual environment" {
            Push-Location $BackendDir
            try {
                python -m venv .venv
            }
            finally {
                Pop-Location
            }
        }
    }

    if (-not $SkipInstall -and -not (Test-BackendDependencies)) {
        Invoke-DevStep "Installing backend dependencies" {
            Push-Location $BackendDir
            try {
                & $VenvPython -m pip install -r requirements.txt
            }
            finally {
                Pop-Location
            }
        }
    }
}

function Ensure-FrontendReady {
    if (-not (Test-Path -LiteralPath $FrontendDir)) {
        throw "Frontend directory not found: $FrontendDir"
    }

    if (-not $SkipInstall -and -not (Test-Path -LiteralPath $NodeModulesDir)) {
        Invoke-DevStep "Installing frontend dependencies" {
            Push-Location $FrontendDir
            try {
                npm install
            }
            finally {
                Pop-Location
            }
        }
    }
}

function Start-DevTerminal {
    param(
        [string]$Name,
        [string]$WorkingDirectory,
        [string]$Command
    )

    $shell = Resolve-DevShell
    $safeDirectory = $WorkingDirectory.Replace("'", "''")
    $safeName = $Name.Replace("'", "''")

    # Run services in separate terminals so backend and frontend logs stay readable.
    $terminalCommand = "`$Host.UI.RawUI.WindowTitle = '$safeName'; Set-Location -LiteralPath '$safeDirectory'; $Command"

    if ($DryRun) {
        Write-DevLog "Would start $Name in $WorkingDirectory"
        Write-DevLog "Command: $Command"
        return
    }

    $shellArguments = if ($Hidden) {
        @("-NoProfile", "-Command", $terminalCommand)
    }
    else {
        @("-NoExit", "-Command", $terminalCommand)
    }
    $windowStyle = if ($Hidden) { "Hidden" } else { "Normal" }
    Start-Process -FilePath $shell -ArgumentList $shellArguments -WindowStyle $windowStyle | Out-Null
    Write-DevLog "Started $Name"
}

function Start-Backend {
    Ensure-BackendReady
    if ($Managed -and [string]::IsNullOrWhiteSpace($PidFile)) {
        throw "Managed backend mode requires -PidFile."
    }

    $backendCommand = if ($Managed) {
        $safePidFile = $PidFile.Replace("'", "''")
        $idleSeconds = $IdleMinutes * 60
        "& '.\.venv\Scripts\python.exe' -m app.managed_server --host 127.0.0.1 --port 8000 --idle-seconds $idleSeconds --pid-file '$safePidFile'"
    }
    else {
        "& '.\.venv\Scripts\python.exe' -m uvicorn app.main:app --reload --host 127.0.0.1 --port 8000"
    }
    Start-DevTerminal `
        -Name "PromptClarifier Backend" `
        -WorkingDirectory $BackendDir `
        -Command $backendCommand
}

function Start-Frontend {
    Ensure-FrontendReady
    Start-DevTerminal `
        -Name "PromptClarifier Frontend" `
        -WorkingDirectory $FrontendDir `
        -Command "npm run dev"
}

switch ($Target) {
    "backend" {
        Start-Backend
    }
    "frontend" {
        Start-Frontend
    }
    "all" {
        Start-Backend
        Start-Frontend
    }
}

Write-DevLog "Done. Backend: http://127.0.0.1:8000, frontend: http://127.0.0.1:5173"
