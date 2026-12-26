param([switch]$WithBrowser)

$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $PSScriptRoot
. "$PSScriptRoot\_common.ps1"

try {
    Push-Location "$root\backend"
    try {
        Invoke-Step "Backend lint" { uv run ruff check app tests }
        Invoke-Step "Backend types" { uv run mypy app }
        Invoke-Step "Backend tests" { uv run pytest -q }
    } finally { Pop-Location }

    Push-Location $root
    try {
        Invoke-Step "Evaluation lint" { uv run --project backend ruff check evaluation }
        Invoke-Step "Evaluation tests" { uv run --project backend pytest evaluation -q }
    } finally { Pop-Location }

    Push-Location "$root\frontend"
    try {
        Invoke-Step "Frontend typecheck" { npm run typecheck }
        Invoke-Step "Frontend build" { npm run build }
        Invoke-Step "Frontend tests" { npm test }
    } finally { Pop-Location }

    if ($WithBrowser) {
        Invoke-Step "Browser smoke" { & "$PSScriptRoot\browser-smoke.ps1" }
    }
} catch {
    Write-Host "CodeMesh test suite FAILED: $($_.Exception.Message)" -ForegroundColor Red
    exit 1
}
Write-Host "CodeMesh fast test suite passed." -ForegroundColor Green
exit 0
