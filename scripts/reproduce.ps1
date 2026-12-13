param(
    [ValidateSet("Check", "Dependencies", "Smoke", "Baseline")]
    [string]$Mode = "Dependencies",
    [switch]$SkipInstall,
    [switch]$SkipSandboxBuild
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$sandboxImage = "repairpilot-sandbox:py314-v1"
$defaultDatabaseUrl = "postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/repairpilot_test"

function Assert-Command {
    param([string]$Name)

    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Required command '$Name' is not available on PATH."
    }
}

function Assert-File {
    param([string]$Path)

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "Required file '$Path' is missing."
    }
}

function Invoke-Native {
    param(
        [string]$Label,
        [scriptblock]$Command
    )

    Write-Host "==> $Label"
    & $Command
    if ($LASTEXITCODE -ne 0) {
        throw "$Label failed with exit code $LASTEXITCODE."
    }
}

Push-Location $repoRoot
try {
    Write-Host "CodeTurn repository: $repoRoot"
    Write-Host "Mode: $Mode"

    foreach ($command in @("uv", "pnpm", "docker", "git", "powershell")) {
        Assert-Command $command
    }
    foreach ($file in @("pyproject.toml", "uv.lock", "compose.yaml", "web/package.json")) {
        Assert-File (Join-Path $repoRoot $file)
    }

    Invoke-Native "Validate Compose configuration" { docker compose config --quiet }
    Invoke-Native "Check Docker daemon" { docker info --format "{{.ServerVersion}}" }

    if (-not (Test-Path -LiteralPath (Join-Path $repoRoot ".venv/Scripts/python.exe"))) {
        Write-Host "Python environment is not installed yet; Dependencies mode will create it."
    }
    & docker image inspect $sandboxImage *> $null
    if ($LASTEXITCODE -ne 0) {
        Write-Host "Sandbox image '$sandboxImage' is not present yet; Dependencies mode will build it."
    }

    if ($Mode -eq "Check") {
        Write-Host "preflight ok"
        return
    }

    if (-not $SkipInstall) {
        Invoke-Native "Synchronize Python dependencies" { uv sync --all-groups }
        Invoke-Native "Install Web dependencies" { pnpm --dir web install --frozen-lockfile }
    }

    Invoke-Native "Start PostgreSQL" { docker compose up -d --wait postgres }
    Invoke-Native "Prepare isolated databases" {
        & (Join-Path $PSScriptRoot "ensure-databases.ps1")
    }
    if (-not $SkipSandboxBuild) {
        Invoke-Native "Build sandbox image" { docker build -t $sandboxImage docker/sandbox }
    }

    if (-not $env:CODETURN_DATABASE_URL) {
        $env:CODETURN_DATABASE_URL = $defaultDatabaseUrl
    }
    Invoke-Native "Apply database migrations" { uv run alembic upgrade head }

    if ($Mode -eq "Dependencies") {
        Write-Host "Local dependencies are ready."
        return
    }

    Invoke-Native "Run focused request-path test" {
        uv run pytest tests/integration/api/test_t01_request_path.py -q -m integration
    }
    if ($Mode -eq "Smoke") {
        Write-Host "Request-path smoke check passed."
        return
    }

    Invoke-Native "Run Ruff" { uv run ruff check src tests }
    Invoke-Native "Run ty" { uv run ty check src/codeturn }
    Invoke-Native "Run Pyright" {
        uv run pyright --pythonpath .venv\Scripts\python.exe src/codeturn
    }
    Invoke-Native "Check import contracts" { uv run lint-imports }
    Invoke-Native "Run backend fast tests" {
        uv run pytest tests/unit tests/contract tests/component -q
    }
    Invoke-Native "Run backend integration tests" {
        uv run pytest tests/integration -q -m integration
    }
    Invoke-Native "Check migrations" { uv run alembic check }
    Invoke-Native "Lint Web" { pnpm --dir web lint }
    Invoke-Native "Test Web" { pnpm --dir web test }
    Invoke-Native "Build Web" { pnpm --dir web build }
    Invoke-Native "Run browser E2E" { pnpm --dir web test:e2e }
    Write-Host "Baseline verification passed."
}
finally {
    Pop-Location
}
