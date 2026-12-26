function Get-ProcessStartUtc {
    param([int]$ProcessId)
    $proc = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
    if (-not $proc) { return $null }
    try { return $proc.StartTime.ToUniversalTime() } catch { return $null }
}

function Test-RecordedProcess {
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
    param($Value)
    if ($null -eq $Value) { return $null }
    if ($Value -is [int] -or $Value -is [long] -or $Value -is [string] -or $Value -is [double]) {
        return [pscustomobject]@{ pid = [int]$Value; started = $null }
    }
    if ($Value.pid) { return [pscustomobject]@{ pid = [int]$Value.pid; started = $Value.started } }
    return $null
}

function Wait-ForUrl {
    param([string]$Url, [System.Diagnostics.Process]$Process, [int]$TimeoutSeconds = 60)
    $deadline = (Get-Date).AddSeconds($TimeoutSeconds)
    while ((Get-Date) -lt $deadline) {
        try {
            Invoke-WebRequest -Uri $Url -TimeoutSec 5 -UseBasicParsing | Out-Null
            return $true
        } catch {
            if ($_.Exception.Response) { return $true }
        }
        if ($Process -and $Process.HasExited) { return $false }
        Start-Sleep -Milliseconds 300
    }
    return $false
}

function Invoke-Step {
    param([string]$Name, [scriptblock]$Command)
    Write-Host "==> $Name" -ForegroundColor Cyan
    $global:LASTEXITCODE = 0
    & $Command
    if ($LASTEXITCODE -ne 0) { throw "$Name failed with exit code $LASTEXITCODE." }
}
