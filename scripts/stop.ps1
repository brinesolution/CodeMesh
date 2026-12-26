param(
    [string]$RecordPath,      # override the process record (used by scripts\selftest.ps1)
    [switch]$SkipPortScan     # do not look for CodeMesh listeners on ports 8000/5173
)

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
. "$PSScriptRoot\_common.ps1"
$record = if ($RecordPath) { $RecordPath } else { "$root\.codemesh-processes.json" }
$ids = [System.Collections.Generic.HashSet[int]]::new()
$skipped = 0

function Add-ProcessTree {
    param([int]$ProcessId, $RootStartUtc)
    if ($ProcessId -le 0 -or -not $ids.Add($ProcessId)) { return }
    Get-CimInstance Win32_Process -Filter "ParentProcessId = $ProcessId" -ErrorAction SilentlyContinue |
        ForEach-Object {
            # A child cannot predate its parent; if it does, the parent PID was reused.
            $childStart = Get-ProcessStartUtc -ProcessId ([int]$_.ProcessId)
            if ($RootStartUtc -and $childStart -and $childStart -lt $RootStartUtc.AddSeconds(-2)) { return }
            Add-ProcessTree -ProcessId ([int]$_.ProcessId) -RootStartUtc $RootStartUtc
        }
}

if (Test-Path $record) {
    $written = (Get-Item -LiteralPath $record).LastWriteTimeUtc
    $processes = $null
    try { $processes = Get-Content -Raw $record | ConvertFrom-Json } catch { Write-Host "Process record is unreadable; ignoring it." -ForegroundColor Yellow }
    foreach ($name in "backend", "frontend") {
        $entry = if ($processes) { ConvertTo-ProcessEntry $processes.$name } else { $null }
        if (-not $entry) { continue }
        if (Test-RecordedProcess -ProcessId $entry.pid -RecordedStartUtc $entry.started -RecordWrittenUtc $written) {
            Add-ProcessTree -ProcessId $entry.pid -RootStartUtc (Get-ProcessStartUtc -ProcessId $entry.pid)
        } elseif (Get-Process -Id $entry.pid -ErrorAction SilentlyContinue) {
            $skipped++
            Write-Host "Skipping PID $($entry.pid) ($name): it is no longer the recorded CodeMesh process." -ForegroundColor Yellow
        }
    }
}

# Start-Process may leave the actual server child running after its launcher exits.
# Recover only CodeMesh processes that still own the documented local ports.
$listeners = if ($SkipPortScan) { @() } else { Get-NetTCPConnection -LocalPort 8000,5173 -State Listen -ErrorAction SilentlyContinue }
foreach ($connection in $listeners) {
    $process = Get-CimInstance Win32_Process -Filter "ProcessId = $($connection.OwningProcess)" -ErrorAction SilentlyContinue
    if ($process.CommandLine -and $process.CommandLine.IndexOf($root, [System.StringComparison]::OrdinalIgnoreCase) -ge 0) {
        Add-ProcessTree -ProcessId ([int]$connection.OwningProcess) -RootStartUtc (Get-ProcessStartUtc -ProcessId ([int]$connection.OwningProcess))
    }
}

foreach ($id in $ids | Sort-Object -Descending) {
    Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
}
# The record only describes processes we launched; once they are stopped or proven stale it is obsolete.
if (Test-Path $record) { Remove-Item -LiteralPath $record -Force -ErrorAction SilentlyContinue }
Write-Host "Stopped $($ids.Count) CodeMesh-owned process(es)$(if ($skipped) { "; left $skipped unrelated process(es) untouched" })." -ForegroundColor Green
