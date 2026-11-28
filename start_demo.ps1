# One-command local launcher for Live Parcel Delivery Control Room (Windows PowerShell)
$ErrorActionPreference = "Stop"

$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BackendDir = Join-Path $RootDir "backend"
$FrontendDir = Join-Path $RootDir "frontend"
$DataDir = Join-Path $RootDir "data"
$DbPath = Join-Path $DataDir "control_room.db"
$PidFile = Join-Path $DataDir "demo_pids.json"
$PythonExe = Join-Path $BackendDir ".venv\Scripts\python.exe"

if (-not (Test-Path $PythonExe)) {
    Write-Error "Backend virtual environment not found at $PythonExe. Run setup first."
}

New-Item -ItemType Directory -Force -Path $DataDir | Out-Null

# Stop any previous demo processes tracked in $PidFile
if (Test-Path $PidFile) {
    & (Join-Path $RootDir "stop_demo.ps1")
}

# Preflight check: ensure demo ports are free
$busyPorts = Get-NetTCPConnection -LocalPort 8000, 8001, 5173 -State Listen -ErrorAction SilentlyContinue |
    Select-Object -ExpandProperty LocalPort -Unique
if ($busyPorts) {
    $portList = ($busyPorts | Sort-Object) -join ", "
    Write-Error "Port(s) $portList already in use. Stop existing terminal processes before running start_demo.ps1."
}

$env:DATABASE_PATH = $DbPath
$env:PROCESSOR_HOST = "127.0.0.1"
$env:PROCESSOR_PORT = "8001"
$env:PROCESSOR_URL = "http://127.0.0.1:8001"
$env:API_HOST = "0.0.0.0"
$env:API_PORT = "8000"

$procLogOut = Join-Path $DataDir "location_processor.out.log"
$procLogErr = Join-Path $DataDir "location_processor.err.log"
$simLogOut = Join-Path $DataDir "gps_simulator.out.log"
$simLogErr = Join-Path $DataDir "gps_simulator.err.log"
$apiLogOut = Join-Path $DataDir "delivery_api.out.log"
$apiLogErr = Join-Path $DataDir "delivery_api.err.log"
$uiLogOut = Join-Path $DataDir "frontend.out.log"
$uiLogErr = Join-Path $DataDir "frontend.err.log"

$proc = Start-Process -FilePath $PythonExe -ArgumentList "-m", "app.location_processor" `
    -WorkingDirectory $BackendDir -WindowStyle Hidden `
    -RedirectStandardOutput $procLogOut -RedirectStandardError $procLogErr -PassThru

$sim = Start-Process -FilePath $PythonExe -ArgumentList "-m", "app.gps_simulator" `
    -WorkingDirectory $BackendDir -WindowStyle Hidden `
    -RedirectStandardOutput $simLogOut -RedirectStandardError $simLogErr -PassThru

$api = Start-Process -FilePath $PythonExe -ArgumentList "-m", "uvicorn", "app.delivery_api:app", "--host", "0.0.0.0", "--port", "8000" `
    -WorkingDirectory $BackendDir -WindowStyle Hidden `
    -RedirectStandardOutput $apiLogOut -RedirectStandardError $apiLogErr -PassThru

$ui = Start-Process -FilePath "cmd.exe" -ArgumentList "/c", "npm run dev" `
    -WorkingDirectory $FrontendDir -WindowStyle Hidden `
    -RedirectStandardOutput $uiLogOut -RedirectStandardError $uiLogErr -PassThru

$pids = @{
    location_processor = $proc.Id
    gps_simulator      = $sim.Id
    delivery_api       = $api.Id
    frontend           = $ui.Id
}
$pids | ConvertTo-Json | Set-Content -Path $PidFile

Write-Host "Waiting for Delivery API and Location Processor to become healthy..." -ForegroundColor Cyan
$ready = $false
for ($i = 0; $i -lt 30; $i++) {
    try {
        $health = Invoke-RestMethod -Uri "http://127.0.0.1:8000/health" -TimeoutSec 2
        if ($health.components.location_processor.alive -eq $true) {
            $ready = $true
            break
        }
    } catch {
        Start-Sleep -Milliseconds 500
    }
    Start-Sleep -Milliseconds 500
}

$lanIps = Get-NetIPAddress -AddressFamily IPv4 -ErrorAction SilentlyContinue |
    Where-Object { $_.IPAddress -ne "127.0.0.1" -and $_.PrefixOrigin -ne "WellKnown" } |
    Select-Object -ExpandProperty IPAddress

Write-Host ""
if ($ready) {
    Write-Host "Live Parcel Delivery Control Room is RUNNING!" -ForegroundColor Green
} else {
    Write-Host "Services started; check logs in $DataDir if health is still warming up." -ForegroundColor Yellow
}
Write-Host "  Control Room UI : http://localhost:5173"
Write-Host "  Delivery API    : http://localhost:8000/health"
Write-Host "  Prometheus      : http://localhost:8000/metrics"
if ($lanIps) {
    foreach ($ip in $lanIps) {
        Write-Host "  LAN (for Outlaw): http://${ip}:8000/health  |  http://${ip}:8000/metrics" -ForegroundColor Cyan
    }
}
Write-Host ""
Write-Host "Commands:"
Write-Host "  Restart only processor : .\restart_processor.ps1"
Write-Host "  Stop all services      : .\stop_demo.ps1"
