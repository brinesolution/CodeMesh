$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
& "$PSScriptRoot\doctor.ps1"
if ($LASTEXITCODE -ne 0) { throw "Doctor found required local tools missing." }
try { Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 3 | Out-Null }
catch { Write-Host "Ollama is not running yet. CodeMesh starts, but it cannot answer until you start Ollama." -ForegroundColor Yellow }
. "$PSScriptRoot\_common.ps1"
$recordPath = "$root\.codemesh-processes.json"
if (Test-Path $recordPath) {
    # Only refuse to launch when a recorded process is genuinely still running; a stale record is discarded.
    $written = (Get-Item -LiteralPath $recordPath).LastWriteTimeUtc
    $recorded = $null
    try { $recorded = Get-Content -Raw $recordPath | ConvertFrom-Json } catch { }
    $alive = @("backend", "frontend" | ForEach-Object { ConvertTo-ProcessEntry $recorded.$_ } |
        Where-Object { $_ -and (Test-RecordedProcess -ProcessId $_.pid -RecordedStartUtc $_.started -RecordWrittenUtc $written) })
    if ($alive.Count -gt 0) { Write-Host "CodeMesh is already running; run .\scripts\stop.ps1 first." -ForegroundColor Yellow; exit 1 }
    Remove-Item -LiteralPath $recordPath -Force
    Write-Host "Removed stale CodeMesh process record." -ForegroundColor Yellow
}
foreach ($port in 8000, 5173) {
    $owner = Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $owner) { continue }
    $program = (Get-Process -Id $owner.OwningProcess -ErrorAction SilentlyContinue).ProcessName
    Write-Host "Port $port is already used by $program (process $($owner.OwningProcess)). If that is CodeMesh, run .\scripts\stop.ps1; otherwise close it, then try again." -ForegroundColor Red
    exit 1
}
$uv = (Get-Command uv.exe -ErrorAction Stop).Source
$npm = (Get-Command npm.cmd -ErrorAction Stop).Source
# The windows are hidden, so keep what the servers print. cmd does the redirecting: with
# Start-Process -RedirectStandardOutput the servers would hold on to this script's own output.
$logs = New-Item -ItemType Directory -Force "$root\.codemesh-logs"
function Start-Server([string]$Name, [string]$Command, [string]$Folder) {
    $line = "/d /s /c `"$Command > `"$logs\$Name.log`" 2>&1`""
    Start-Process -FilePath $env:ComSpec -ArgumentList $line -WorkingDirectory $Folder -WindowStyle Hidden -PassThru
}
$backend = Start-Server "backend" "`"$uv`" run uvicorn app.main:app --host 127.0.0.1 --port 8000" "$root\backend"
# --strictPort: on another port the browser would not be allowed to call the backend.
$frontend = Start-Server "frontend" "`"$npm`" run dev -- --host 127.0.0.1 --port 5173 --strictPort" "$root\frontend"
function Get-StartStamp([int]$ProcessId) { $s = Get-ProcessStartUtc -ProcessId $ProcessId; if ($s) { $s.ToString("o") } else { $null } }
@{
    backend  = @{ pid = $backend.Id;  started = (Get-StartStamp $backend.Id) }
    frontend = @{ pid = $frontend.Id; started = (Get-StartStamp $frontend.Id) }
} | ConvertTo-Json | Set-Content $recordPath
Write-Host "Waiting for the servers to answer..." -ForegroundColor Cyan
foreach ($server in @(
    @{ Name = "backend"; Url = "http://127.0.0.1:8000/api/v1/health"; Process = $backend },
    @{ Name = "frontend"; Url = "http://127.0.0.1:5173/"; Process = $frontend }
)) {
    if (Wait-ForUrl -Url $server.Url -Process $server.Process) { continue }
    Write-Host "The CodeMesh $($server.Name) did not start. The end of $logs\$($server.Name).log:" -ForegroundColor Red
    Get-Content "$logs\$($server.Name).log" -Tail 15 -ErrorAction SilentlyContinue | Write-Host
    & "$PSScriptRoot\stop.ps1"
    exit 1
}
Write-Host "CodeMesh is ready: http://127.0.0.1:5173" -ForegroundColor Green
Write-Host "Backend: http://127.0.0.1:8000  Logs: $logs  Stop: .\scripts\stop.ps1"
exit 0
