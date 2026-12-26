$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
. "$PSScriptRoot\_common.ps1"
Write-Host "Bootstrapping CodeMesh dependencies..." -ForegroundColor Cyan
try {
    foreach ($tool in "uv", "npm") {
        if (-not (Get-Command $tool -ErrorAction SilentlyContinue)) { throw "$tool is not installed." }
    }
    Invoke-Step "Backend packages" { uv sync --locked --directory "$root\backend" --dev }
    Push-Location "$root\frontend"
    try { Invoke-Step "Frontend packages" { npm ci } } finally { Pop-Location }
} catch {
    Write-Host "Bootstrap FAILED: $($_.Exception.Message)" -ForegroundColor Red
    Write-Host "Fix the problem above, then run .\scripts\bootstrap.ps1 again. .\scripts\doctor.ps1 checks the required tools." -ForegroundColor Yellow
    exit 1
}
Write-Host "Bootstrap complete. Run .\scripts\doctor.ps1 next." -ForegroundColor Green
exit 0
