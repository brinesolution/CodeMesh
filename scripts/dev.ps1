$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
Set-Location $root
& "$PSScriptRoot\doctor.ps1"
if ($LASTEXITCODE -ne 0) { throw "Doctor found required local tools missing." }
try { Invoke-RestMethod -Uri "http://127.0.0.1:11434/api/tags" -TimeoutSec 3 | Out-Null }
catch { throw "Ollama is not reachable. Start Ollama before launching CodeMesh." }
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
$uv = (Get-Command uv.exe -ErrorAction Stop).Source
$npm = (Get-Command npm.cmd -ErrorAction Stop).Source
$backend = Start-Process -FilePath $uv -ArgumentList @("run", "uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", "8000") -WorkingDirectory "$root\backend" -WindowStyle Hidden -PassThru
$frontend = Start-Process -FilePath $npm -ArgumentList @("run", "dev", "--", "--host", "127.0.0.1", "--port", "5173") -WorkingDirectory "$root\frontend" -WindowStyle Hidden -PassThru
function Get-StartStamp([int]$ProcessId) { $s = Get-ProcessStartUtc -ProcessId $ProcessId; if ($s) { $s.ToString("o") } else { $null } }
@{
    backend  = @{ pid = $backend.Id;  started = (Get-StartStamp $backend.Id) }
    frontend = @{ pid = $frontend.Id; started = (Get-StartStamp $frontend.Id) }
} | ConvertTo-Json | Set-Content $recordPath
Start-Sleep -Seconds 2
Write-Host "CodeMesh backend: http://127.0.0.1:8000" -ForegroundColor Green
Write-Host "CodeMesh frontend: http://127.0.0.1:5173" -ForegroundColor Green
