# Offline self-test for the launch/stop/test helper scripts. Starts only throwaway decoy processes.
$ErrorActionPreference = "Stop"
. "$PSScriptRoot\_common.ps1"
$failures = 0
function Assert([bool]$Condition, [string]$Message) {
    if ($Condition) { Write-Host "PASS $Message" -ForegroundColor Green }
    else { Write-Host "FAIL $Message" -ForegroundColor Red; $script:failures++ }
}
$shell = (Get-Process -Id $PID).Path
$tmp = Join-Path ([IO.Path]::GetTempPath()) "codemesh-selftest-$([guid]::NewGuid().ToString('N'))"
New-Item -ItemType Directory -Path $tmp | Out-Null
$decoys = @()
try {
    # 1. Identity helper
    $decoy = Start-Process $shell -ArgumentList "-NoProfile", "-Command", "Start-Sleep 120" -PassThru -WindowStyle Hidden
    $decoys += $decoy
    Start-Sleep -Milliseconds 700
    $start = Get-ProcessStartUtc -ProcessId $decoy.Id
    Assert ($null -ne $start) "start time is readable for a live process"
    Assert (Test-RecordedProcess -ProcessId $decoy.Id -RecordedStartUtc $start.ToString("o")) "matching start time is accepted"
    Assert (-not (Test-RecordedProcess -ProcessId $decoy.Id -RecordedStartUtc "2000-01-01T00:00:00Z")) "mismatched start time (reused PID) is rejected"
    Assert (-not (Test-RecordedProcess -ProcessId $decoy.Id -RecordWrittenUtc ([datetime]"2000-01-01").ToUniversalTime())) "legacy record older than the process is rejected"
    Assert (Test-RecordedProcess -ProcessId $decoy.Id -RecordWrittenUtc (Get-Date).ToUniversalTime().AddMinutes(1)) "legacy record newer than the process is accepted"
    Assert (-not (Test-RecordedProcess -ProcessId 2147483000 -RecordedStartUtc $start.ToString("o"))) "dead PID is rejected"

    # 2. stop.ps1 must leave a mismatched ("reused") PID alone and must stop a verified one
    $record = Join-Path $tmp "record.json"
    @{ backend = @{ pid = $decoy.Id; started = "2000-01-01T00:00:00.0000000Z" } } | ConvertTo-Json | Set-Content $record
    & "$PSScriptRoot\stop.ps1" -RecordPath $record -SkipPortScan | Out-Null
    $decoy.Refresh()
    Assert (-not $decoy.HasExited) "stop.ps1 does not kill a process whose start time does not match the record"
    Assert (-not (Test-Path $record)) "stale record is removed after stop.ps1"

    @{ backend = @{ pid = $decoy.Id; started = $start.ToString("o") } } | ConvertTo-Json | Set-Content $record
    & "$PSScriptRoot\stop.ps1" -RecordPath $record -SkipPortScan | Out-Null
    Start-Sleep -Milliseconds 500
    $decoy.Refresh()
    Assert $decoy.HasExited "stop.ps1 stops a process that matches the record"

    # 3. Invoke-Step fails on nonzero native exit codes
    $threw = $false
    try { Invoke-Step "failing step" { & $shell -NoProfile -Command "exit 7" } } catch { $threw = $true }
    Assert $threw "Invoke-Step throws when a native command exits nonzero"
    $threw = $false
    try { Invoke-Step "passing step" { & $shell -NoProfile -Command "exit 0" } | Out-Null } catch { $threw = $true }
    Assert (-not $threw) "Invoke-Step passes when a native command exits zero"

    # 4. bootstrap.ps1 reports a failed install (stand-in uv and npm; nothing is installed)
    $savedPath = $env:PATH
    try {
        $env:PATH = "$tmp;$env:PATH"
        foreach ($case in @(
            @{ Uv = 3; Npm = 0; Fails = $true; Name = "a failed backend install" },
            @{ Uv = 0; Npm = 4; Fails = $true; Name = "a failed frontend install" },
            @{ Uv = 0; Npm = 0; Fails = $false; Name = "a clean install" }
        )) {
            Set-Content "$tmp\uv.cmd" "@exit /b $($case.Uv)"
            Set-Content "$tmp\npm.cmd" "@exit /b $($case.Npm)"
            $output = & $shell -NoProfile -ExecutionPolicy Bypass -File "$PSScriptRoot\bootstrap.ps1" 2>&1 | Out-String
            $reported = $LASTEXITCODE -ne 0 -and $output -notmatch "Bootstrap complete"
            Assert ($reported -eq $case.Fails) "bootstrap.ps1 reports the truth about $($case.Name)"
        }
    } finally { $env:PATH = $savedPath }

    # 5. Wait-ForUrl tells a server that answers from one that ended
    $port = Get-Random -Minimum 20000 -Maximum 40000
    $server = Start-Process $shell -PassThru -WindowStyle Hidden -ArgumentList "-NoProfile", "-Command", "`$l=[Net.HttpListener]::new();`$l.Prefixes.Add('http://127.0.0.1:$port/');`$l.Start();while(1){`$c=`$l.GetContext();`$c.Response.StatusCode=503;`$c.Response.Close()}"
    $decoys += $server
    Assert (Wait-ForUrl -Url "http://127.0.0.1:$port/" -Process $server -TimeoutSeconds 20) "Wait-ForUrl accepts any answer, also an error status"
    $ended = Start-Process $shell -PassThru -WindowStyle Hidden -ArgumentList "-NoProfile", "-Command", "exit 1"
    $decoys += $ended
    $watch = [Diagnostics.Stopwatch]::StartNew()
    Assert (-not (Wait-ForUrl -Url "http://127.0.0.1:$($port + 1)/" -Process $ended -TimeoutSeconds 30)) "Wait-ForUrl reports a server that ended"
    Assert ($watch.Elapsed.TotalSeconds -lt 20) "Wait-ForUrl does not wait for a server that ended"
} finally {
    foreach ($d in $decoys) { if (-not $d.HasExited) { Stop-Process -Id $d.Id -Force -ErrorAction SilentlyContinue } }
    Remove-Item -LiteralPath $tmp -Recurse -Force -ErrorAction SilentlyContinue
}
if ($failures -gt 0) { Write-Host "$failures self-test check(s) failed." -ForegroundColor Red; exit 1 }
Write-Host "Script self-tests passed." -ForegroundColor Green
exit 0
