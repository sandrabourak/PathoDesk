param(
    [switch]$Temporary,
    [switch]$Demo,
    [switch]$UsePasswordFile,
    [switch]$NoBrowser,
    [ValidateRange(1024, 65535)][int]$ApiPort = 8000,
    [ValidateRange(1024, 65535)][int]$WebPort = 5173,
    [ValidateRange(1, 8)][int]$Workers = 2
)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$processVariables = 'PGPASSWORD', 'PATHODESK_DATABASE_ENABLED', 'PATHODESK_DATABASE_URL',
    'PATHODESK_DATABASE_SCHEMA', 'PATHODESK_LAB_TIMEZONE', 'PATHODESK_WEB_ORIGIN', 'PATHODESK_OIDC_CLIENT_SECRET',
    'PATHODESK_API_PORT', 'PATHODESK_WEB_PORT', 'PATHODESK_SESSION_KEY', 'PATHODESK_TEMPORARY_WORKSPACE',
    'PATHODESK_DISPOSABLE_DEMO', 'PATHODESK_KEYCLOAK_ADMIN_CLIENT_SECRET'
$original = @{}
foreach ($key in $processVariables) { $original[$key] = [Environment]::GetEnvironmentVariable($key, 'Process') }
$backend = $null
$frontend = $null
$job = $null
. (Join-Path $PSScriptRoot 'LauncherJob.ps1')

function Wait-LocalServer($process, [string]$url, [string]$label) {
    for ($attempt = 0; $attempt -lt 50; $attempt++) {
        if ($process.HasExited) { throw "$label stopped during startup. Check the launcher logs." }
        try { return Invoke-RestMethod $url -TimeoutSec 2 }
        catch { Start-Sleep -Milliseconds 250 }
    }
    throw "$label did not start or become ready. Check the launcher logs."
}

$listeners = [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners()
if ($ApiPort -eq $WebPort) { throw 'Choose distinct backend and frontend ports.' }
foreach ($port in @($ApiPort, $WebPort)) {
    if ($listeners | Where-Object Port -eq $port) {
        throw "Port $port is already in use. Stop the old PathoDesk terminals or choose another port."
    }
}

$python = @('.local-python\tools\python.exe', '.venv\Scripts\python.exe') |
    ForEach-Object { Join-Path $root $_ } | Where-Object { Test-Path -LiteralPath $_ } | Select-Object -First 1
if (!$python) { throw 'Install the Python environment using the setup commands in docs/gui.md.' }
$node = (Get-Command node.exe).Source
$vite = Join-Path $root 'frontend\node_modules\vite\bin\vite.js'
if (!(Test-Path -LiteralPath $vite)) { throw 'Run npm.cmd --prefix frontend ci before starting PathoDesk.' }
$logs = Join-Path $root 'local-data'
New-Item -ItemType Directory -Force -Path $logs | Out-Null

Push-Location $root
try {
    $env:PATHODESK_API_PORT = [string]$ApiPort
    $env:PATHODESK_WEB_PORT = [string]$WebPort
    $env:PATHODESK_TEMPORARY_WORKSPACE = '0'
    $env:PATHODESK_DISPOSABLE_DEMO = '0'
    if ($Demo -and $Temporary) { throw 'Choose Demo or Temporary as separate workspaces.' }
    if ($Temporary) {
        if ($PSBoundParameters.ContainsKey('Workers') -and $Workers -ne 1) {
            throw 'The dedicated temporary workspace requires exactly one worker.'
        }
        $Workers = 1
        $env:PATHODESK_TEMPORARY_WORKSPACE = '1'
    }
    if (!$env:PATHODESK_SESSION_KEY) {
        $keyFile = Join-Path $env:LOCALAPPDATA 'PathoDesk\session-key.dpapi'
        if (!(Test-Path -LiteralPath $keyFile)) { throw 'Create the protected browser session key using docs/authentication.md.' }
        $secret = ConvertTo-SecureString -String (Get-Content -LiteralPath $keyFile -Raw).Trim()
        try { $env:PATHODESK_SESSION_KEY = [pscredential]::new('session', $secret).GetNetworkCredential().Password }
        finally { $secret.Dispose() }
    }
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    $env:PATHODESK_WEB_ORIGIN = "http://127.0.0.1:$WebPort"
    if (!$env:PATHODESK_OIDC_ISSUER -or !$env:PATHODESK_OIDC_CLIENT_ID) {
        throw 'Configure the local Keycloak issuer and client ID using docs/gui.md.'
    }
    $issuerUri = [uri]$env:PATHODESK_OIDC_ISSUER
    if (!$issuerUri.IsAbsoluteUri -or $issuerUri.Host -notin @('127.0.0.1', 'localhost', '[::1]')) {
        throw 'Use an exact loopback Keycloak issuer in the local development launcher.'
    }
    if (!$env:PATHODESK_OIDC_CLIENT_SECRET) {
        $secret = Read-Host 'Local Keycloak PathoDesk client secret' -AsSecureString
        try { $env:PATHODESK_OIDC_CLIENT_SECRET = [pscredential]::new('oidc', $secret).GetNetworkCredential().Password }
        finally { $secret.Dispose() }
    }
    if ($env:PATHODESK_KEYCLOAK_ADMIN_CLIENT_ID -and !$env:PATHODESK_KEYCLOAK_ADMIN_CLIENT_SECRET) {
        $secret = Read-Host 'Local Keycloak account administration client secret' -AsSecureString
        try { $env:PATHODESK_KEYCLOAK_ADMIN_CLIENT_SECRET = [pscredential]::new('administration', $secret).GetNetworkCredential().Password }
        finally { $secret.Dispose() }
    }
    $loopback = @($listeners | Where-Object Port -eq 5432 | ForEach-Object { $_.Address.ToString() })
    $services = @(Get-Service 'postgresql*' -ErrorAction SilentlyContinue | Where-Object Status -eq Running)
    if (!$services.Count -or '127.0.0.1' -notin $loopback -or
        ($loopback | Where-Object { $_ -notin @('127.0.0.1', '::1') })) {
        throw 'Start the PostgreSQL Windows service and check that port 5432 listens only on loopback.'
    }
    $env:PATHODESK_DATABASE_ENABLED = '1'
    $databaseName = 'pathodesk'
    $databaseRole = 'pathodesk_app'
    if ($Demo) {
        if ($issuerUri.AbsolutePath -ne '/realms/pathodesk-demo') { throw 'Use the separate pathodesk-demo Keycloak realm.' }
        $databaseName = 'pathodesk_demo'
        $databaseRole = 'pathodesk_demo_app'
        $env:PATHODESK_DISPOSABLE_DEMO = '1'
    }
    $env:PATHODESK_DATABASE_URL = "postgresql+psycopg://${databaseRole}@127.0.0.1:5432/$databaseName"
    $env:PATHODESK_DATABASE_SCHEMA = $databaseName
    $env:PATHODESK_LAB_TIMEZONE = 'Europe/Berlin'
    if (!$UsePasswordFile) {
        $secret = Read-Host "Password for the local PostgreSQL $databaseRole role" -AsSecureString
        try { $env:PGPASSWORD = [pscredential]::new($databaseRole, $secret).GetNetworkCredential().Password }
        finally { $secret.Dispose() }
    }
    $preflight = & $python -m pathodesk.local_startup
    if ($LASTEXITCODE -ne 0) {
        if ($preflight) { throw "Persistent storage was not started. $preflight" }
        throw 'Persistent storage was not started. Check the Python environment and application database configuration.'
    }
    $current = $preflight | ConvertFrom-Json
    Write-Host "Existing PostgreSQL records: $($current.patients) patients, $($current.cases) cases, $($current.specimens) specimens, $($current.drafts) drafts."
    $jobName = 'Local\PathoDesk-' + [guid]::NewGuid().ToString('N')
    $job = [PathoDeskLauncherJob]::Create($jobName)
    $childScript = Join-Path $PSScriptRoot 'launcher_child.py'
    $backend = Start-Process -FilePath $python -ArgumentList ('"{0}" "{1}" "{2}" -m uvicorn pathodesk.api:app --workers {3} --no-access-log --host 127.0.0.1 --port {4}' -f $childScript, $jobName, $python, $Workers, $ApiPort) `
        -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logs "backend-$ApiPort.log") `
        -RedirectStandardError (Join-Path $logs "backend-$ApiPort-error.log")
    Remove-Item Env:PGPASSWORD -ErrorAction SilentlyContinue
    $api = "http://127.0.0.1:$ApiPort"
    Remove-Item Env:PATHODESK_OIDC_CLIENT_SECRET, Env:PATHODESK_SESSION_KEY, Env:PATHODESK_KEYCLOAK_ADMIN_CLIENT_SECRET -ErrorAction SilentlyContinue
    $health = Wait-LocalServer $backend "$api/api/health/ready" 'Backend'
    if ($health.database -ne 'ready' -or $health.persistent_api_storage -ne 'postgresql') {
        throw 'The backend did not confirm PostgreSQL and authentication readiness.'
    }
    $frontend = Start-Process -FilePath $python -ArgumentList ('"{0}" "{1}" "{2}" "{3}" --bypass-lock' -f $childScript, $jobName, $node, $vite) -WorkingDirectory (Join-Path $root 'frontend') `
        -WindowStyle Hidden -PassThru -RedirectStandardOutput (Join-Path $logs "frontend-$WebPort.log") `
        -RedirectStandardError (Join-Path $logs "frontend-$WebPort-error.log")
    $url = "http://127.0.0.1:$WebPort/"
    $null = Wait-LocalServer $frontend $url 'Frontend'
    if ($Temporary) { $url += '?storage=temporary' }
    Write-Host "PathoDesk is running at $url"
    Write-Host 'Keep this terminal open. Press Ctrl+C to stop both local servers.'
    if (!$NoBrowser) { Start-Process $url }
    while (!$frontend.HasExited -and !$backend.HasExited) { Start-Sleep -Milliseconds 500 }
    throw 'A local server stopped. Check local-data for startup logs.'
} finally {
    if ($job) { $job.Dispose() }
    foreach ($key in $processVariables) { [Environment]::SetEnvironmentVariable($key, $original[$key], 'Process') }
    Pop-Location
}
