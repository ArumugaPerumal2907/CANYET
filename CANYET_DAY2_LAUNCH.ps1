[CmdletBinding()]
param(
    [string]$BookId = 'cce9c3d1-9dae-4ad9-9131-512e65552252',
    [int]$TestPage = 3
)

$ErrorActionPreference = 'Stop'
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path

if (-not (Test-Path (Join-Path $Root '.git')) -or
    -not (Test-Path (Join-Path $Root 'frontend\package.json')) -or
    -not (Test-Path (Join-Path $Root 'backend\app\main.py'))) {
    throw "CANYET project root not found: $Root"
}

Push-Location $Root
try {
    Write-Host "`n=== CANYET DAY 2 VALIDATION ===" -ForegroundColor Cyan

    $branch = (& git branch --show-current).Trim()
    if ($LASTEXITCODE -ne 0) { throw 'Unable to read Git branch.' }
    if ($branch -ne 'day2-reading-engine') {
        throw "Expected day2-reading-engine; found $branch"
    }
    Write-Host "[PASS] Git branch: $branch" -ForegroundColor Green

    $Python = Join-Path $Root 'backend\.venv\Scripts\python.exe'
    if (-not (Test-Path $Python)) { throw "Python venv missing: $Python" }

    & $Python -m compileall -q (Join-Path $Root 'backend\app')
    if ($LASTEXITCODE -ne 0) { throw 'Backend compilation failed.' }
    Write-Host '[PASS] Backend Python compilation' -ForegroundColor Green

    Push-Location (Join-Path $Root 'frontend')
    try {
        & npm run build
        if ($LASTEXITCODE -ne 0) { throw 'Frontend build failed.' }
    }
    finally { Pop-Location }
    Write-Host '[PASS] Frontend production build' -ForegroundColor Green

    & git diff --check
    if ($LASTEXITCODE -ne 0) { throw 'Git diff check failed.' }
    Write-Host '[PASS] Git whitespace check' -ForegroundColor Green

    $ignoreChecks = @(
        'backend/data/canyet.db',
        'backend/storage/books/day2-ignore-check.pdf',
        'backend/.env'
    )

    foreach ($path in $ignoreChecks) {
        & git check-ignore -q -- $path
        if ($LASTEXITCODE -ne 0) {
            throw "Runtime/private file is not ignored: $path"
        }
    }
    Write-Host '[PASS] Runtime data and secrets are ignored' -ForegroundColor Green

    Write-Host "`n=== LIVE API TESTS ===" -ForegroundColor Cyan

    $rootApi = Invoke-RestMethod 'http://localhost:8000/' -TimeoutSec 8
    Write-Host '[PASS] FastAPI root' -ForegroundColor Green

    $library = Invoke-RestMethod 'http://localhost:8000/api/books' -TimeoutSec 8
    Write-Host '[PASS] Book library API' -ForegroundColor Green

    $pageUrl = "http://localhost:8000/api/books/$BookId/pages/$TestPage"
    $page = Invoke-RestMethod $pageUrl -TimeoutSec 8
    Write-Host '[PASS] Imported OCR page API' -ForegroundColor Green

    $stateUrl = "http://localhost:8000/api/reader/$BookId/state"
    $state = Invoke-RestMethod $stateUrl -TimeoutSec 8
    Write-Host '[PASS] Persistent reader state API' -ForegroundColor Green

    $pageJson = $page | ConvertTo-Json -Depth 30
    if ($pageJson.Length -lt 100) {
        throw 'OCR page response is unexpectedly small.'
    }

    Write-Host "[INFO] OCR response length: $($pageJson.Length)" -ForegroundColor Gray
    Write-Host '[PASS] Automated validation completed.' -ForegroundColor Green

    Write-Host "`nManual browser checks still required:" -ForegroundColor Yellow
    Write-Host '1. Original CANYET workspace loads.'
    Write-Host '2. Uploaded PDF displays.'
    Write-Host '3. Page 3 OCR text is visible.'
    Write-Host '4. Page navigation persists after refresh.'
    Write-Host '5. Reader notes and bookmarks remain available.'
    Write-Host "`nNo Git files staged, committed or pushed." -ForegroundColor Cyan
}
finally {
    Pop-Location
}
