param(
    [switch]$InitDb
)

$ErrorActionPreference = "Stop"

$RootDir = $PSScriptRoot
$BackendDir = Join-Path $RootDir "backend"
$FrontendDir = Join-Path $RootDir "frontend"
$EnvFile = Join-Path $RootDir ".env"
$EnvExample = Join-Path $RootDir ".env.example"
$DbFile = Join-Path $BackendDir "veridesk_dev.db"

Write-Host "=== VeriDesk AI — Local One-Command Runner ===" -ForegroundColor Cyan

# 1. Ensure .env exists
if (-not (Test-Path $EnvFile) -and (Test-Path $EnvExample)) {
    Copy-Item $EnvExample $EnvFile
    Write-Host "[setup] Created .env from .env.example (default AI_PROVIDER_MODE=mock)." -ForegroundColor Yellow
}

# 2. Ensure backend venv + dependencies
$PyExe = Join-Path $BackendDir ".venv\Scripts\python.exe"
if (-not (Test-Path $PyExe)) {
    Write-Host "[setup] Creating backend virtual environment and installing requirements..." -ForegroundColor Yellow
    Push-Location $BackendDir
    python -m venv .venv
    & $PyExe -m pip install -r requirements.txt
    Pop-Location
}

# 3. Ensure frontend node_modules
$NodeModules = Join-Path $FrontendDir "node_modules"
if (-not (Test-Path $NodeModules)) {
    Write-Host "[setup] Installing frontend npm packages..." -ForegroundColor Yellow
    Push-Location $FrontendDir
    cmd.exe /c "npm install"
    Pop-Location
}

# 4. Run Alembic migrations + idempotent seeder only when DB is missing/empty or -InitDb is passed
if ($InitDb -or -not (Test-Path $DbFile) -or ((Get-Item $DbFile).Length -eq 0)) {
    Write-Host "[db] Initializing database schema & demo seed data (first run on OneDrive may take ~15s)..." -ForegroundColor Cyan
    Push-Location $BackendDir
    & $PyExe -m alembic upgrade head
    & $PyExe -m app.seed
    Pop-Location
}
else {
    Write-Host "[db] Existing veridesk_dev.db found — skipping migration/seed (pass -InitDb to re-check)." -ForegroundColor DarkGray
}

# 5. Start API, Worker, and Frontend
$procs = @()
try {
    Write-Host "[start] Launching FastAPI API on http://127.0.0.1:8000 ..." -ForegroundColor Green
    $apiProc = Start-Process -FilePath $PyExe `
        -ArgumentList "-m", "uvicorn", "app.main:app", "--reload", "--host", "127.0.0.1", "--port", "8000" `
        -WorkingDirectory $BackendDir `
        -NoNewWindow -PassThru
    $procs += $apiProc

    Write-Host "[start] Launching Async Evaluation Worker (app.worker) ..." -ForegroundColor Green
    $workerProc = Start-Process -FilePath $PyExe `
        -ArgumentList "-m", "app.worker" `
        -WorkingDirectory $BackendDir `
        -NoNewWindow -PassThru
    $procs += $workerProc

    Write-Host "[start] Launching Vite Frontend on http://127.0.0.1:5173 ..." -ForegroundColor Green
    $uiProc = Start-Process -FilePath "cmd.exe" `
        -ArgumentList "/c", "npm run dev -- --host 127.0.0.1 --port 5173" `
        -WorkingDirectory $FrontendDir `
        -NoNewWindow -PassThru
    $procs += $uiProc

    Write-Host ""
    Write-Host "VeriDesk AI is running!" -ForegroundColor Cyan
    Write-Host "  Frontend UI : http://127.0.0.1:5173"
    Write-Host "  API Swagger : http://127.0.0.1:8000/docs"
    Write-Host "  Demo Pass   : DemoPass123!"
    Write-Host "Press Ctrl+C to stop all services cleanly." -ForegroundColor Yellow
    Write-Host ""

    while ($true) {
        Start-Sleep -Seconds 2
        if ($apiProc.HasExited -or $workerProc.HasExited -or $uiProc.HasExited) {
            Write-Host "[warn] A service process exited unexpectedly. Shutting down remaining services..." -ForegroundColor Red
            break
        }
    }
}
finally {
    Write-Host ""
    Write-Host "[stop] Stopping API, Worker, and Frontend..." -ForegroundColor Yellow
    foreach ($p in $procs) {
        if ($p -and -not $p.HasExited) {
            cmd.exe /c "taskkill /F /T /PID $($p.Id) >nul 2>&1"
        }
    }
    Write-Host "[stop] All VeriDesk AI services stopped." -ForegroundColor Green
}
