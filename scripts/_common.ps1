# Shared helpers for CodeMesh launch/stop/test scripts. Dot-source; do not run directly.

function Get-ProcessStartUtc {
    param([int]$ProcessId)
    $proc = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    if (-not $proc) { return $null }
    try { return $proc.StartTime.ToUniversalTime() } catch { return $null }
}

function Test-RecordedProcess {
    <#
      True only when the live process with this PID is the one that was recorded.
      A reused PID always belongs to a process that started after the original
      one died, so a start-time mismatch (or, for legacy records without a start
      time, a start after the record was written) means "not ours".
    #>
    param(
        [int]$ProcessId,
        $RecordedStartUtc,
        $RecordWrittenUtc,
        [double]$ToleranceSeconds = 2
    )
    $actual = Get-ProcessStartUtc -ProcessId $ProcessId
    if ($null -eq $actual) { return $false }
    if ($RecordedStartUtc) {
        $expected = ([datetime]$RecordedStartUtc).ToUniversalTime()
        return [math]::Abs(($actual - $expected).TotalSeconds) -le $ToleranceSeconds
    }
    if ($RecordWrittenUtc) {
        return $actual -le ([datetime]$RecordWrittenUtc).ToUniversalTime().AddSeconds($ToleranceSeconds)
    }
    return $false
}

function ConvertTo-ProcessEntry {
    # Accepts the current {pid,started} shape and the legacy bare-PID shape.
    param($Value)
    if ($null -eq $Value) { return $null }
    if ($Value -is [int] -or $Value -is [long] -or $Value -is [string] -or $Value -is [double]) {
        return [pscustomobject]@{ pid = [int]$Value; started = $null }
    }
    if ($Value.pid) { return [pscustomobject]@{ pid = [int]$Value.pid; started = $Value.started } }
    return $null
}

function Wait-ForUrl {
    # True once the URL answers; false when its process ends first or the time runs out.
    param([string]$Url, [System.Diagnostics.Process]$Process, [int]$TimeoutSeconds = 60)
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            Invoke-WebRequest -Uri $Url -TimeoutSec 5 -UseBasicParsing | Out-Null
            return $true
        } catch {
            # An error status is still an answer: the server is up.
            if ($_.Exception.Response) { return $true }
        }
        if ($Process -and $Process.HasExited) { return $false }
        Start-Sleep -Milliseconds 300
    }
    return $false
}

function Invoke-Step {
    # Run a native command block and fail loudly on a nonzero exit code.
    param([string]$Name, [scriptblock]$Command)
    Write-Host "==> $Name" -ForegroundColor Cyan
    $global:LASTEXITCODE = 0
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$Name failed with exit code $LASTEXITCODE." }
}
