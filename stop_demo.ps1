# Stops all local demo processes started by start_demo.ps1
$RootDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$PidFile = Join-Path $RootDir "data\demo_pids.json"

if (-not (Test-Path $PidFile)) {
    Write-Host "No running demo PID file found at $PidFile." -ForegroundColor Yellow
    exit 0
}

$pids = Get-Content $PidFile | ConvertFrom-Json
foreach ($prop in $pids.PSObject.Properties) {
    $procId = [int]$prop.Value
    try {
        $p = Get-Process -Id $procId -ErrorAction SilentlyContinue
        if ($p) {
            # Kill process tree (important for cmd.exe -> vite/node)
            taskkill /PID $procId /T /F | Out-Null
            Write-Host "Stopped $($prop.Name) (PID $procId)"
        }
    } catch {
        # Ignore already-exited processes
    }
}

Remove-Item -Path $PidFile -Force -ErrorAction SilentlyContinue
Write-Host "Demo stopped cleanly." -ForegroundColor Green
