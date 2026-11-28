# Restarts ONLY the Location Processor (Windows equivalent of `docker compose restart location-processor`)
$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $RootDir "backend"
$DataDir = Join-Path $RootDir "data"
$DbPath = Join-Path $DataDir "control_room.db"
$PidFile = Join-Path $DataDir "demo_pids.json"
$PythonExe = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $PidFile)) {
    Write-Error "Demo is not running via start_demo.ps1 (missing $PidFile)."
}

$pids = Get-Content $PidFile | ConvertFrom-Json
$oldPid = [int]$pids.location_processor

if ($oldPid) {
    $p = Get-Process -Id $oldPid -ErrorAction SilentlyContinue
    if ($p) {
        taskkill /PID $oldPid /T /F | Out-Null
        Write-Host "Stopped old location_processor (PID $oldPid). Queued events remain in SQLite." -ForegroundColor Yellow
    }
}

Start-Sleep -Milliseconds 600

$env:DATABASE_PATH = $DbPath
$env:PROCESSOR_HOST = "127.0.0.1"
$env:PROCESSOR_PORT = "8001"

$procLogOut = Join-Path $DataDir "location_processor.out.log"
$procLogErr = Join-Path $DataDir "location_processor.err.log"

$newProc = Start-Process -FilePath $PythonExe -ArgumentList "-m", "app.location_processor" `
    -WorkingDirectory $BackendDir -WindowStyle Hidden `
    -RedirectStandardOutput $procLogOut -RedirectStandardError $procLogErr -PassThru

$pids.location_processor = $newProc.Id
$pids | ConvertTo-Json | Set-Content -Path $PidFile

Write-Host "Restarted location_processor (PID $($newProc.Id)) in NORMAL mode." -ForegroundColor Green
