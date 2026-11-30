<#
.SYNOPSIS
    BrowseX Local Startup Script for Windows 11 / PowerShell.
.DESCRIPTION
    Bootstraps Python virtual environment, Playwright Chromium, frontend packages,
    safely checks and resolves lingering BrowseX processes on service ports,
    and concurrently launches the FastAPI backend and React frontend.
    Gracefully cleans up child process trees upon exit (Ctrl+C).
#>

[CmdletBinding()]
param (
    [switch]$SkipInstall = $false,
    [string]$BackendPort = "8000",
    [string]$FrontendPort = "5173"
)

$ErrorActionPreference = "Stop"
$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path

# --- Helper Functions for Scoped Process Management ---

function Get-ProcessProjectInfo {
    param(
        [int]$ProcessId,
        [string]$ProjectDir
    )
    try {
        $proc = Get-CimInstance Win32_Process -Filter "ProcessId = $ProcessId" -ErrorAction Stop
        if (-not $proc) { return $null }
        $cmdLine = if ($proc.CommandLine) { $proc.CommandLine } else { "" }
        $execPath = if ($proc.ExecutablePath) { $proc.ExecutablePath } else { "" }
        $normalizedProjectDir = $ProjectDir.TrimEnd('\').Replace('/', '\')

        $isBrowseX = $false
        if ($cmdLine.IndexOf($normalizedProjectDir, [System.StringComparison]::OrdinalIgnoreCase) -ge 0) {
            $isBrowseX = $true
        } elseif ($execPath.IndexOf($normalizedProjectDir, [System.StringComparison]::OrdinalIgnoreCase) -ge 0) {
            $isBrowseX = $true
        }

        return [PSCustomObject]@{
            ProcessId   = $ProcessId
            Name        = $proc.Name
            CommandLine = $cmdLine
            IsBrowseX   = $isBrowseX
        }
    } catch {
        return $null
    }
}

function Stop-BrowseXProcessTree {
    param([int]$ProcessId)
    if (-not $ProcessId -or $ProcessId -le 0) { return }

    # Attempt tree termination using taskkill /T /F
    try {
        & taskkill.exe /PID $ProcessId /T /F 2>$null | Out-Null
    } catch {}

    # Verify and force-stop if still running
    try {
        $proc = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
        if ($proc -and -not $proc.HasExited) {
            Stop-Process -Id $ProcessId -Force -ErrorAction SilentlyContinue
        }
    } catch {}
}

function Clear-BrowseXPort {
    param(
        [string]$Port,
        [string]$ProjectDir,
        [string]$ServiceName = "Service"
    )
    $connections = Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue
    if (-not $connections) { return }

    $uniquePids = $connections | Select-Object -ExpandProperty OwningProcess -Unique
    foreach ($p in $uniquePids) {
        if (-not $p -or $p -le 4) { continue } # Skip System / Idle processes
        $info = Get-ProcessProjectInfo -ProcessId $p -ProjectDir $ProjectDir
        if ($info -and $info.IsBrowseX) {
            Write-Host "[CLEANUP] Stopping existing BrowseX $ServiceName process on port $Port (PID $p)..." -ForegroundColor Yellow
            Stop-BrowseXProcessTree -ProcessId $p
            Start-Sleep -Milliseconds 600
        } elseif ($info) {
            Write-Error "Port $Port is already in use by external process '$($info.Name)' (PID $p). Please terminate that process or specify a different port."
            exit 1
        }
    }
}

Write-Host "===========================================================" -ForegroundColor Green
Write-Host "   BrowseX - Autonomous Browser Research Agent" -ForegroundColor Green
Write-Host "   Tagline: 'Give it a goal. Let it navigate.'" -ForegroundColor Cyan
Write-Host "===========================================================" -ForegroundColor Green
Write-Host ""

# 1. Environment file checks
$BackendEnv = Join-Path $ScriptDir "backend\.env"
$BackendEnvExample = Join-Path $ScriptDir "backend\.env.example"
if (-not (Test-Path $BackendEnv) -and (Test-Path $BackendEnvExample)) {
    Write-Host "[INIT] Creating backend/.env from backend/.env.example..." -ForegroundColor Yellow
    Copy-Item $BackendEnvExample $BackendEnv
}

$FrontendEnv = Join-Path $ScriptDir "frontend\.env"
$FrontendEnvExample = Join-Path $ScriptDir "frontend\.env.example"
if (-not (Test-Path $FrontendEnv) -and (Test-Path $FrontendEnvExample)) {
    Write-Host "[INIT] Creating frontend/.env from frontend/.env.example..." -ForegroundColor Yellow
    Copy-Item $FrontendEnvExample $FrontendEnv
}

# 2. Locate Python binary (supports Python 3.11+)
$PythonBin = $null
$VenvPython = Join-Path $ScriptDir "backend\.venv\Scripts\python.exe"

if (Test-Path $VenvPython) {
    $PythonBin = $VenvPython
} else {
    $PossiblePythons = @(
        "$env:LOCALAPPDATA\Python\pythoncore-3.14-64\python.exe",
        "$env:LOCALAPPDATA\Python\pythoncore-3.13-64\python.exe",
        "$env:LOCALAPPDATA\Python\pythoncore-3.12-64\python.exe",
        "$env:LOCALAPPDATA\Python\pythoncore-3.11-64\python.exe",
        "$env:LOCALAPPDATA\Python\bin\python.exe"
    )
    foreach ($cand in $PossiblePythons) {
        if (Test-Path $cand) {
            $PythonBin = $cand
            break
        }
    }
    if (-not $PythonBin) {
        $PathPython = Get-Command python -ErrorAction SilentlyContinue
        if ($PathPython) {
            $PythonBin = $PathPython.Source
        }
    }
}

if (-not $PythonBin) {
    Write-Error "Python 3.11+ executable not found. Please ensure Python 3.11 or newer is installed and accessible."
    exit 1
}

$PyVersionCheck = & $PythonBin -c "import sys; print(int(sys.version_info >= (3, 11)))" 2>$null
if ($PyVersionCheck -ne "1") {
    Write-Error "BrowseX requires Python 3.11 or newer. Found at '$PythonBin'."
    exit 1
}

Write-Host "[INFO] Using Python: $PythonBin" -ForegroundColor Gray

# 3. Create venv if missing
if (-not (Test-Path $VenvPython)) {
    Write-Host "[INSTALL] Creating Python virtual environment in backend/.venv..." -ForegroundColor Cyan
    & $PythonBin -m venv (Join-Path $ScriptDir "backend\.venv")
    $PythonBin = $VenvPython
}

# 4. Dependency installation
if (-not $SkipInstall) {
    Write-Host "[INSTALL] Checking backend dependencies..." -ForegroundColor Cyan
    & $PythonBin -m pip install -q -r (Join-Path $ScriptDir "backend\requirements.txt")

    Write-Host "[INSTALL] Ensuring Playwright Chromium is installed..." -ForegroundColor Cyan
    & $PythonBin -m playwright install chromium

    if (-not (Test-Path (Join-Path $ScriptDir "frontend\node_modules"))) {
        Write-Host "[INSTALL] Installing frontend dependencies via npm..." -ForegroundColor Cyan
        Push-Location (Join-Path $ScriptDir "frontend")
        try {
            npm install
        } finally {
            Pop-Location
        }
    }
}

# 5. Pre-flight check: ensure ports are clean and no stale BrowseX processes conflict
Write-Host "[CHECK] Verifying ports $BackendPort and $FrontendPort..." -ForegroundColor Gray
Clear-BrowseXPort -Port $BackendPort -ProjectDir $ScriptDir -ServiceName "Backend"
Clear-BrowseXPort -Port $FrontendPort -ProjectDir $ScriptDir -ServiceName "Frontend (Vite)"

# 6. Launch Backend & Frontend concurrently
Write-Host ""
Write-Host "[START] Launching BrowseX services..." -ForegroundColor Green
Write-Host "  -> Backend API:  http://127.0.0.1:$BackendPort (Docs: http://127.0.0.1:$BackendPort/api/docs)" -ForegroundColor Cyan
Write-Host "  -> Operations:   http://127.0.0.1:$FrontendPort" -ForegroundColor Cyan
Write-Host ""
Write-Host "Press Ctrl+C to terminate all services." -ForegroundColor Yellow
Write-Host ""

$BackendProcess = $null

try {
    $BackendProcess = Start-Process -FilePath $PythonBin `
        -ArgumentList "-m", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", $BackendPort `
        -WorkingDirectory (Join-Path $ScriptDir "backend") `
        -PassThru

    # Allow uvicorn a brief initialization window and verify it hasn't crashed
    Start-Sleep -Milliseconds 1200
    if ($BackendProcess.HasExited) {
        Write-Error "Backend uvicorn process failed to stay running (Exit code: $($BackendProcess.ExitCode)). Check backend logs."
        exit 1
    }

    Push-Location (Join-Path $ScriptDir "frontend")
    try {
        npm run dev -- --host 127.0.0.1 --port $FrontendPort
    } finally {
        Pop-Location
    }
} finally {
    Write-Host ""
    Write-Host "[STOP] Stopping BrowseX services..." -ForegroundColor Yellow
    if ($BackendProcess -and -not $BackendProcess.HasExited) {
        Write-Host "  -> Terminating backend process tree ($($BackendProcess.Id))..." -ForegroundColor Gray
        Stop-BrowseXProcessTree -ProcessId $BackendProcess.Id
    }
    # Clean up any lingering frontend or backend processes on the designated ports
    Clear-BrowseXPort -Port $FrontendPort -ProjectDir $ScriptDir -ServiceName "Frontend (Vite)"
    Clear-BrowseXPort -Port $BackendPort -ProjectDir $ScriptDir -ServiceName "Backend"
    Write-Host "[SHUTDOWN] All BrowseX services stopped cleanly." -ForegroundColor Green
}
