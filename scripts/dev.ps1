param(
    [ValidateSet("Start", "Stop", "Status", "Setup")]
    [string]$Action = "Start",
    [switch]$Mock,
    [switch]$NoBrowser,
    [int]$ApiPort = 8000,
    [int]$WebPort = 5173,
    [string]$StateDirectory = ""
)

Set-StrictMode -Version Latest
$ErrorActionPreference = "Stop"

$repoRoot = Split-Path -Parent $PSScriptRoot
$sandboxImage = "repairpilot-sandbox:py314-v1"
$python = Join-Path $repoRoot ".venv\Scripts\python.exe"
if (-not $StateDirectory) {
    $StateDirectory = Join-Path $repoRoot ".run"
}
$stateDirectoryPath = [System.IO.Path]::GetFullPath($StateDirectory)
$statePath = Join-Path $stateDirectoryPath "dev-state.json"
$logDirectory = Join-Path $stateDirectoryPath "logs"
$apiBase = "http://127.0.0.1:$ApiPort"
$webBase = "http://127.0.0.1:$WebPort"

function Assert-Command {
    param([string]$Name)

    if (-not (Get-Command $Name -ErrorAction SilentlyContinue)) {
        throw "Required command '$Name' is not available on PATH."
    }
}

function Assert-File {
    param([string]$Path, [string]$Hint)

    if (-not (Test-Path -LiteralPath $Path -PathType Leaf)) {
        throw "Required file '$Path' is missing. $Hint".Trim()
    }
}

function Invoke-Native {
    param(
        [string]$Label,
        [scriptblock]$Command
    )

    Write-Host "==> $Label"
    $previousPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = "Continue"
        & $Command
        $exitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previousPreference
    }
    if ($exitCode -ne 0) {
        throw "$Label failed with exit code $exitCode."
    }
}

function Test-TcpPort {
    param([int]$Port)

    $client = [System.Net.Sockets.TcpClient]::new()
    try {
        $pending = $client.ConnectAsync("127.0.0.1", $Port)
        return $pending.Wait(400) -and $client.Connected
    }
    catch {
        return $false
    }
    finally {
        $client.Dispose()
    }
}

function Wait-Http {
    param(
        [string]$Uri,
        [int]$TimeoutSeconds,
        [scriptblock]$Validate,
        [System.Diagnostics.Process]$Process = $null,
        [int]$Port = 0,
        [string]$ProcessLabel = "service"
    )

    $deadline = [DateTime]::UtcNow.AddSeconds($TimeoutSeconds)
    while ([DateTime]::UtcNow -lt $deadline) {
        if ($null -ne $Process) {
            $Process.Refresh()
            if ($Process.HasExited -and ($Port -eq 0 -or -not (Test-TcpPort $Port))) {
                throw "$ProcessLabel process exited before readiness."
            }
        }
        try {
            $response = Invoke-WebRequest -UseBasicParsing -Uri $Uri -TimeoutSec 3
            if ($null -eq $Validate -or (& $Validate $response)) {
                return $response
            }
        }
        catch {
            # Service is still starting.
        }
        Start-Sleep -Milliseconds 300
    }
    throw "Timed out waiting for '$Uri'."
}

function Read-State {
    if (-not (Test-Path -LiteralPath $statePath -PathType Leaf)) {
        return $null
    }
    try {
        return Get-Content -LiteralPath $statePath -Raw | ConvertFrom-Json
    }
    catch {
        throw "Managed state '$statePath' is invalid. Run -Action Stop or remove the stale state file."
    }
}

function Get-StateValue {
    param([object]$State, [string]$Name)

    if ($null -eq $State) {
        return $null
    }
    $property = $State.PSObject.Properties[$Name]
    if ($null -eq $property) {
        return $null
    }
    return $property.Value
}

function Save-State {
    param([object]$State)

    New-Item -ItemType Directory -Path $stateDirectoryPath -Force | Out-Null
    $State | ConvertTo-Json -Depth 8 | Set-Content -LiteralPath $statePath -Encoding UTF8
}

function Test-ManagedProcess {
    param([object]$Entry)

    if ($null -eq $Entry -or $null -eq $Entry.pid) {
        return $false
    }
    try {
        $process = Get-Process -Id ([int]$Entry.pid) -ErrorAction Stop
        $recordedStart = [DateTimeOffset]::Parse([string]$Entry.start_time_utc)
        $actualStart = [DateTimeOffset]$process.StartTime.ToUniversalTime()
        return [Math]::Abs(($actualStart - $recordedStart).TotalSeconds) -lt 2
    }
    catch {
        return $false
    }
}

function New-StateEntry {
    param([System.Diagnostics.Process]$Process)

    return [ordered]@{
        pid = $Process.Id
        start_time_utc = $Process.StartTime.ToUniversalTime().ToString("o")
    }
}

function ConvertTo-CmdArgument {
    param([AllowEmptyString()][string]$Value)

    if ($Value -match '[\s"&|<>^]') {
        return '"' + ($Value -replace '"', '""') + '"'
    }
    return $Value
}

function Start-DetachedProcess {
    param(
        [string]$FilePath,
        [string[]]$ArgumentList,
        [string]$WorkingDirectory,
        [string]$StandardOutputPath,
        [string]$StandardErrorPath
    )

    $quotedArguments = @(
        foreach ($argument in $ArgumentList) {
            ConvertTo-CmdArgument $argument
        }
    ) -join " "
    $command = (
        '"{0}" {1} < NUL > "{2}" 2> "{3}"' -f
        $FilePath,
        $quotedArguments,
        $StandardOutputPath,
        $StandardErrorPath
    )
    $startInfo = [System.Diagnostics.ProcessStartInfo]::new()
    $startInfo.FileName = $env:ComSpec
    $startInfo.WorkingDirectory = $WorkingDirectory
    $startInfo.UseShellExecute = $false
    $startInfo.CreateNoWindow = $true
    $startInfo.RedirectStandardInput = $true
    $startInfo.Arguments = '/d /s /c "{0}"' -f $command
    $process = [System.Diagnostics.Process]::Start($startInfo)
    if ($null -eq $process) {
        throw "Could not start detached process '$FilePath'."
    }
    $process.StandardInput.Close()
    return $process
}

function Stop-ManagedProcess {
    param([object]$Entry, [string]$Name)

    if (-not (Test-ManagedProcess $Entry)) {
        Write-Host "$Name is not a verified managed process; leaving it untouched."
        return
    }
    Write-Host "Stopping $Name (PID $($Entry.pid))"
    $previousPreference = $ErrorActionPreference
    try {
        $ErrorActionPreference = "Continue"
        & taskkill.exe /PID ([int]$Entry.pid) /T /F *> $null
        $exitCode = $LASTEXITCODE
    }
    finally {
        $ErrorActionPreference = $previousPreference
    }
    if ($exitCode -ne 0) {
        throw "Could not stop the managed $Name process tree (exit code $exitCode)."
    }
}

function Get-PostgresStatus {
    try {
        $services = docker compose ps --status running --services postgres 2>$null
        if (($services -join "").Trim() -eq "postgres") {
            return "running"
        }
    }
    catch {
        # Docker may be unavailable.
    }
    return "stopped"
}

function Show-Status {
    $state = Read-State
    $backend = Get-StateValue $state "backend"
    $web = Get-StateValue $state "web"
    Write-Host "CodeTurn dev status"
    Write-Host "repository: $repoRoot"
    Write-Host "postgres: $(Get-PostgresStatus)"

    if (Test-ManagedProcess $backend) {
        Write-Host "backend: running (PID $($backend.pid), $(Get-StateValue $state 'api_url'))"
    }
    else {
        Write-Host "backend: stopped"
    }

    if (Test-ManagedProcess $web) {
        Write-Host "web: running (PID $($web.pid), $(Get-StateValue $state 'web_url'))"
    }
    else {
        Write-Host "web: stopped"
    }
}

function Invoke-Setup {
    Assert-Command "uv"
    Assert-Command "pnpm"
    Assert-Command "docker"
    Assert-File (Join-Path $repoRoot "pyproject.toml") "Run setup from the CodeTurn repository."
    Assert-File (Join-Path $repoRoot "web\package.json") "The Web workspace is missing."

    Invoke-Native "Synchronize Python dependencies" { uv sync --all-groups }
    Invoke-Native "Install Web dependencies" {
        pnpm --dir (Join-Path $repoRoot "web") install --frozen-lockfile
    }
    Invoke-Native "Validate Compose configuration" {
        docker compose -f (Join-Path $repoRoot "compose.yaml") config --quiet
    }
    Invoke-Native "Start PostgreSQL" {
        docker compose -f (Join-Path $repoRoot "compose.yaml") up -d --wait postgres
    }
    Invoke-Native "Prepare isolated databases" {
        & (Join-Path $PSScriptRoot "ensure-databases.ps1")
    }
    Invoke-Native "Build sandbox image" {
        docker build -t $sandboxImage (Join-Path $repoRoot "docker\sandbox")
    }
    Write-Host "CodeTurn setup complete."
}

function Invoke-Stop {
    $state = Read-State
    if ($null -eq $state) {
        Write-Host "No managed processes."
        return
    }
    Stop-ManagedProcess (Get-StateValue $state "web") "web"
    Stop-ManagedProcess (Get-StateValue $state "backend") "backend"
    Remove-Item -LiteralPath $statePath -Force -ErrorAction SilentlyContinue

    if (Get-Command docker -ErrorAction SilentlyContinue) {
        $previousPreference = $ErrorActionPreference
        try {
            $ErrorActionPreference = "Continue"
            & docker compose -f (Join-Path $repoRoot "compose.yaml") stop postgres *> $null
            $exitCode = $LASTEXITCODE
        }
        finally {
            $ErrorActionPreference = $previousPreference
        }
        if ($exitCode -ne 0) {
            Write-Host "PostgreSQL could not be stopped; managed application processes were still stopped."
        }
    }
}

function Invoke-Start {
    foreach ($command in @("docker", "git", "uv")) {
        Assert-Command $command
    }
    Assert-Command "pnpm"
    Assert-File $python "Run 'start.cmd setup' first."
    Assert-File (Join-Path $repoRoot ".env") "Copy .env.example to .env and configure it."
    Assert-File (Join-Path $repoRoot "compose.yaml") "Compose configuration is missing."
    Assert-File (Join-Path $repoRoot "web\package.json") "Web workspace is missing."

    New-Item -ItemType Directory -Path $logDirectory -Force | Out-Null
    $loadedState = Read-State
    $state = [ordered]@{
        backend = Get-StateValue $loadedState "backend"
        web = Get-StateValue $loadedState "web"
        api_url = Get-StateValue $loadedState "api_url"
        web_url = Get-StateValue $loadedState "web_url"
    }

    if (-not (Test-ManagedProcess $state.backend) -and (Test-TcpPort $ApiPort)) {
        throw "API port $ApiPort is already in use by another process."
    }
    if (-not (Test-ManagedProcess $state.web) -and (Test-TcpPort $WebPort)) {
        throw "Web port $WebPort is already in use by another process."
    }

    Invoke-Native "Check Docker daemon" { docker info --format "{{.ServerVersion}}" }
    Invoke-Native "Start PostgreSQL" {
        docker compose -f (Join-Path $repoRoot "compose.yaml") up -d --wait postgres
    }
    Invoke-Native "Prepare isolated databases" {
        & (Join-Path $PSScriptRoot "ensure-databases.ps1")
    }
    & docker image inspect $sandboxImage *> $null
    if ($LASTEXITCODE -ne 0) {
        throw "Sandbox image '$sandboxImage' is missing. Run 'start.cmd setup' first."
    }

    if (-not $env:CODETURN_DATABASE_URL) {
        if ($env:CODETURN_DEV_DATABASE_URL) {
            $env:CODETURN_DATABASE_URL = $env:CODETURN_DEV_DATABASE_URL
        }
        else {
            $env:CODETURN_DATABASE_URL = (
                "postgresql+asyncpg://repairpilot:repairpilot@127.0.0.1:5433/repairpilot_dev"
            )
        }
    }
    if (-not $env:CODETURN_DATABASE_URL.EndsWith("/repairpilot_dev")) {
        throw "Development startup requires a CODETURN_DATABASE_URL ending in /repairpilot_dev."
    }
    $env:CODETURN_HOST = "127.0.0.1"
    $env:CODETURN_PORT = [string]$ApiPort
    if ($Mock) {
        $env:CODETURN_MODEL_PROVIDER = "mock"
    }

    Invoke-Native "Apply database migrations" {
        & $python -m alembic -c (Join-Path $repoRoot "alembic.ini") upgrade head
    }

    $startedBackendProcess = $null
    $startedWebProcess = $null
    try {
    if (-not (Test-ManagedProcess $state.backend)) {
        $backendStdout = Join-Path $logDirectory "backend.out.log"
        $backendStderr = Join-Path $logDirectory "backend.err.log"
        $startedBackendProcess = Start-DetachedProcess `
            -FilePath $python `
            -ArgumentList @(
                "-m", "uvicorn", "codeturn.composition:create_api_app",
                "--factory", "--host", "127.0.0.1", "--port", [string]$ApiPort
            ) `
            -WorkingDirectory $repoRoot `
            -StandardOutputPath $backendStdout `
            -StandardErrorPath $backendStderr
        $state.backend = New-StateEntry $startedBackendProcess
        $state.api_url = $apiBase
        Save-State $state
    }

    Wait-Http `
        "$apiBase/api/v1/health/ready" `
        90 `
        $null `
        -Process $startedBackendProcess `
        -Port $ApiPort `
        -ProcessLabel "backend" | Out-Null

    if (-not (Test-ManagedProcess $state.web)) {
        $pnpmCommand = Get-Command "pnpm.cmd" -ErrorAction SilentlyContinue
        if (-not $pnpmCommand) {
            $pnpmCommand = Get-Command "pnpm" -ErrorAction Stop
        }
        $env:VITE_API_TARGET = $apiBase
        $webStdout = Join-Path $logDirectory "web.out.log"
        $webStderr = Join-Path $logDirectory "web.err.log"
        $startedWebProcess = Start-DetachedProcess `
            -FilePath $pnpmCommand.Source `
            -ArgumentList @(
                "--dir", (Join-Path $repoRoot "web"),
                "dev", "--host", "127.0.0.1", "--port", [string]$WebPort,
                "--strictPort"
            ) `
            -WorkingDirectory (Join-Path $repoRoot "web") `
            -StandardOutputPath $webStdout `
            -StandardErrorPath $webStderr
    }

    Wait-Http `
        $webBase `
        60 `
        { param($response) $response.StatusCode -eq 200 } `
        -Process $startedWebProcess `
        -Port $WebPort `
        -ProcessLabel "web" | Out-Null
    if ($null -ne $startedWebProcess) {
        $state.web = New-StateEntry $startedWebProcess
        $state.web_url = $webBase
    }
    Save-State $state
    }
    catch {
        if ($null -ne $startedWebProcess) {
            Stop-ManagedProcess (New-StateEntry $startedWebProcess) "web"
        }
        if ($null -ne $startedBackendProcess) {
            Stop-ManagedProcess (New-StateEntry $startedBackendProcess) "backend"
        }
        if ($null -eq $loadedState) {
            Remove-Item -LiteralPath $statePath -Force -ErrorAction SilentlyContinue
        }
        else {
            Save-State $loadedState
        }
        throw
    }

    Write-Host "CodeTurn is ready."
    Write-Host "Web: $webBase"
    Write-Host "API: $apiBase"
    Write-Host "Health: $apiBase/api/v1/health/ready"
    Write-Host "Logs: $logDirectory"
    if (-not $NoBrowser) {
        Start-Process $webBase | Out-Null
    }
}

Push-Location $repoRoot
try {
    switch ($Action) {
        "Start" { Invoke-Start }
        "Stop" { Invoke-Stop }
        "Status" { Show-Status }
        "Setup" { Invoke-Setup }
    }
}
finally {
    Pop-Location
}
