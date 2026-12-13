param(
    [switch]$StartPostgres
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$composeFile = Join-Path $repoRoot "compose.yaml"
$databases = @(
    "repairpilot_dev",
    "repairpilot_test",
    "repairpilot_e2e",
    "repairpilot_eval"
)

if (-not (Get-Command docker -ErrorAction SilentlyContinue)) {
    throw "Required command 'docker' is not available on PATH."
}

if ($StartPostgres) {
    & docker compose -f $composeFile up -d --wait postgres
    if ($LASTEXITCODE -ne 0) {
        throw "PostgreSQL could not be started."
    }
}

foreach ($database in $databases) {
    $exists = & docker compose -f $composeFile exec -T postgres `
        psql -U repairpilot -d postgres -tAc `
        "SELECT 1 FROM pg_database WHERE datname = '$database'"
    if ($LASTEXITCODE -ne 0) {
        throw "Could not inspect PostgreSQL database '$database'."
    }
    if (($exists -join "").Trim() -eq "1") {
        continue
    }
    & docker compose -f $composeFile exec -T postgres `
        createdb -U repairpilot $database
    if ($LASTEXITCODE -ne 0) {
        throw "Could not create PostgreSQL database '$database'."
    }
}

Write-Host "Database profiles ready: $($databases -join ', ')"
