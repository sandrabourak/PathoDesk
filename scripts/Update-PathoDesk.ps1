param([switch]$NoBrowser)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
. (Join-Path $PSScriptRoot 'Local-PathoDesk.ps1')

function Invoke-UpdateCommand([string]$Label, [string]$Command, [string[]]$Arguments) {
    if (!(Get-Command $Command -CommandType Application -ErrorAction SilentlyContinue)) { throw "$Label requires $Command." }
    $ErrorActionPreference = 'Continue'
    $output = & $Command @Arguments 2>$null
    if ($LASTEXITCODE -ne 0) { throw "$Label failed (exit $LASTEXITCODE)." }
    return $output
}

function Get-UpdateGit([string[]]$Arguments) {
    Invoke-UpdateCommand 'Git preflight' 'git.exe' $Arguments
}

function Assert-CleanCheckout {
    if ((Get-UpdateGit @('branch','--show-current')) -ne 'codex-dev') { throw 'Switch to codex-dev before updating.' }
    if (Get-UpdateGit @('status','--porcelain','--untracked-files=normal')) { throw 'Commit or move local changes before updating.' }
}

function Get-CandidateRevision {
    $null = Get-UpdateGit @('remote','get-url','origin')
    $null = Get-UpdateGit @('fetch','--no-tags','origin','refs/heads/codex-dev:refs/remotes/origin/codex-dev')
    $before = Get-UpdateGit @('rev-parse','HEAD')
    $incoming = Get-UpdateGit @('rev-parse','origin/codex-dev')
    if ((Get-UpdateGit @('merge-base',$before,$incoming)) -ne $before) {
        throw 'Local codex-dev has unexpected commits or has diverged from origin.'
    }
    @{ Before = $before; Incoming = $incoming; Changed = @(Get-UpdateGit @('diff','--name-only',$before,$incoming)) }
}

function Stop-UpdateLauncher {
    $controls = @(Get-PathoDeskControl $root)
    try {
        if ($controls | Where-Object { $_.Entry.mode -ne 'persistent' }) {
            throw 'Save and close any demo or temporary workspace in this checkout before updating.'
        }
        $regular = @($controls | Where-Object { $_.Entry.mode -eq 'persistent' })
        if ($regular.Count -gt 1) { throw 'Stop additional regular PathoDesk launchers before updating.' }
        foreach ($port in @(8000,5173)) {
            if ((Get-PathoDeskListeners $port) -and !($regular | Where-Object { $port -in @($_.Entry.api, $_.Entry.web) })) {
                throw "Port $port is occupied outside the identified regular launcher. Close the other workspace first."
            }
        }
        if (!$regular.Count) { return }
        $running = $regular[0]
        if ((Read-Host 'Save all open PathoDesk edits, then type SAVED to close the regular workspace') -cne 'SAVED') {
            throw 'Update cancelled. The workspace remains open.'
        }
        $null = $running.Event.Set()
        for ($attempt = 0; $attempt -lt 60; $attempt++) {
            if (!(Test-Path -LiteralPath $running.File) -and !(Get-PathoDeskListeners $running.Entry.api) -and
                !(Get-PathoDeskListeners $running.Entry.web)) { return }
            Start-Sleep -Milliseconds 500
        }
        throw 'The identified launcher did not shut down. Close it in its own terminal and retry.'
    } finally { foreach ($control in $controls) { $control.Event.Dispose() } }
}

function Update-Dependencies($Revision) {
    $pythonPending = Join-Path $script:PathoDeskHome 'python-update.pending'
    $frontendPending = Join-Path $script:PathoDeskHome 'frontend-update.pending'
    if ($Revision.Changed -match '^(requirements[^/]*\.txt|pyproject\.toml|poetry\.lock|uv\.lock)$') {
        New-Item -ItemType File -Path $pythonPending -Force | Out-Null
    }
    if ($Revision.Changed -match '^frontend/(package\.json|package-lock\.json|npm-shrinkwrap\.json|\.npmrc)$') {
        New-Item -ItemType File -Path $frontendPending -Force | Out-Null
    }
    Assert-CleanCheckout
    if ((Get-UpdateGit @('rev-parse','HEAD')) -ne $Revision.Before) { throw 'The checkout changed during update preflight.' }
    $null = Invoke-UpdateCommand 'Fast-forward update' 'git.exe' @('merge','--ff-only',$Revision.Incoming)
    $python = Get-PathoDeskPython $root
    if (!$python) {
        $null = Invoke-UpdateCommand 'Python virtual environment' 'python.exe' @('-m','venv','.venv')
        $python = Get-PathoDeskPython $root
    }
    $ready = $true
    try {
        $null = Invoke-UpdateCommand 'Python dependency check' $python @('-c',
            'import alembic, authlib, cryptography, fastapi, httpx, httpx2, joserfc, psycopg, pydantic, sqlalchemy, tzdata, uvicorn')
        $null = Invoke-UpdateCommand 'Python dependency consistency' $python @('-m','pip','check')
    } catch { $ready = $false }
    $pyStatus = 'unchanged'
    $webStatus = 'unchanged'
    $frontendReady = Test-Path -LiteralPath (Join-Path $root 'frontend\node_modules\vite\bin\vite.js')
    if ($frontendReady -and !(Test-Path -LiteralPath $frontendPending)) {
        try { $null = Invoke-UpdateCommand 'Frontend dependency check' 'npm.cmd' @('--prefix','frontend','ls','--depth=0','--json') }
        catch { $frontendReady = $false }
    }
    if (!$ready -or (Test-Path -LiteralPath $pythonPending)) {
        New-Item -ItemType File -Path $pythonPending -Force | Out-Null
        $null = Invoke-UpdateCommand 'Python dependencies' $python @('-m','pip','install','-r','requirements-test.txt')
        Remove-Item -LiteralPath $pythonPending
        $pyStatus = 'installed'
    }
    if ((Test-Path -LiteralPath $frontendPending) -or !$frontendReady) {
        New-Item -ItemType File -Path $frontendPending -Force | Out-Null
        $null = Invoke-UpdateCommand 'Frontend dependencies' 'npm.cmd' @('--prefix','frontend','ci')
        Remove-Item -LiteralPath $frontendPending
        $webStatus = 'installed'
    }
    @{ Python = $python; Summary = "Python $pyStatus, frontend $webStatus" }
}

function Get-UpdateDatabaseRevision([string]$Python) {
    $ErrorActionPreference = 'Continue'
    $result = & $Python -m scripts.inspect_development_migration 2>$null
    if ($LASTEXITCODE -ne 0) {
        try { $message = ($result | ConvertFrom-Json).error } catch { $message = $null }
        if ($message) { throw $message }
        throw 'Could not verify the local migration revision and database identity.'
    }
    return ($result | ConvertFrom-Json)
}

function Update-DevelopmentDatabase([string]$Python, $Config) {
    $grantPending = Join-Path $script:PathoDeskHome 'restricted-grants.pending'
    $keys = 'PGPASSWORD','PGHOSTADDR','PGOPTIONS','PGSERVICE','PGSERVICEFILE',
        'PATHODESK_DATABASE_URL','PATHODESK_DATABASE_SCHEMA','PATHODESK_DATABASE_APP_ROLE'
    $snapshot = Save-PathoDeskEnvironment $keys
    try {
        foreach ($key in $keys) { [Environment]::SetEnvironmentVariable($key, $null, 'Process') }
        $env:PATHODESK_DATABASE_URL = 'postgresql+psycopg://pathodesk_migrator@127.0.0.1:5432/pathodesk'
        $env:PATHODESK_DATABASE_SCHEMA = 'pathodesk'
        $env:PATHODESK_DATABASE_APP_ROLE = 'pathodesk_app'
        $env:PGPASSWORD = Get-PathoDeskSecret Migration
        $state = Get-UpdateDatabaseRevision $Python
        Write-Host "Database revision $($state.current), repository head $($state.head)."
        $archive = $null
        if ($state.current -ne $state.head) {
            if ($state.current -notmatch '^[A-Za-z0-9_]+$') { throw 'Cannot safely name the backup for this revision.' }
            $backups = Join-Path $env:USERPROFILE 'PathoDesk-Backups'
            New-Item -ItemType Directory -Force -Path $backups | Out-Null
            $archive = Join-Path $backups "pathodesk-$(Get-Date -Format yyyyMMdd-HHmmssfff)-$($state.current)-$([guid]::NewGuid().ToString('N')).dump"
            Write-Host "Backup archive: $archive"
            $null = Invoke-UpdateCommand 'Create PostgreSQL backup' (Join-Path $Config.PostgreSQLDirectory 'pg_dump.exe') @(
                '-Fc','--no-password','-h','127.0.0.1','-p','5432','-U','pathodesk_migrator','-d','pathodesk','-f',$archive
            )
            if (!(Test-Path -LiteralPath $archive -PathType Leaf) -or (Get-Item -LiteralPath $archive).Length -le 0) {
                throw 'The backup archive is missing or empty. Migration was not started.'
            }
            $null = Invoke-UpdateCommand 'Verify PostgreSQL backup' (Join-Path $Config.PostgreSQLDirectory 'pg_restore.exe') @('-l',$archive)
            New-Item -ItemType File -Path $grantPending -Force | Out-Null
            $null = Invoke-UpdateCommand 'Apply Alembic migration' $Python @('-m','alembic','upgrade','head')
            $updated = Get-UpdateDatabaseRevision $Python
            if ($updated.current -ne $state.head) { throw 'The migrated database did not reach the expected revision.' }
        }
        if (Test-Path -LiteralPath $grantPending) {
            try { $null = Invoke-UpdateCommand 'Reapply restricted grants' $Python @('-m','pathodesk.db_grants') }
            catch { throw 'Check the migration-owner privilege and application role provisioning, then reapply grants with PATHODESK_DATABASE_APP_ROLE=pathodesk_app and python -m pathodesk.db_grants.' }
            Remove-Item -LiteralPath $grantPending
            Write-Host 'Restricted application grants reapplied.'
        }
        @{ Before = $state.current; Current = $state.head; Archive = $archive }
    } finally { Restore-PathoDeskEnvironment $snapshot }
}

function Start-UpdatedPathoDesk {
    $arguments = '-NoProfile -ExecutionPolicy RemoteSigned -File "{0}"' -f (Join-Path $PSScriptRoot 'Start-PathoDesk.ps1')
    if ($NoBrowser) { $arguments += ' -NoBrowser' }
    $secrets = Save-PathoDeskEnvironment @('PGPASSWORD','PATHODESK_OIDC_CLIENT_SECRET','PATHODESK_KEYCLOAK_ADMIN_CLIENT_SECRET','PATHODESK_SESSION_KEY')
    try {
        foreach ($key in $secrets.Keys) { [Environment]::SetEnvironmentVariable($key, $null, 'Process') }
        $process = Start-Process -FilePath powershell.exe -ArgumentList $arguments -WindowStyle Hidden -PassThru `
            -WorkingDirectory $root -RedirectStandardOutput (Join-Path $script:PathoDeskHome 'launcher.log') `
            -RedirectStandardError (Join-Path $script:PathoDeskHome 'launcher-error.log')
    } finally { Restore-PathoDeskEnvironment $secrets }
    for ($attempt = 0; $attempt -lt 240; $attempt++) {
        if ($process.HasExited) { throw 'The launcher failed. Check launcher-error.log in the local PathoDesk configuration directory.' }
        if (Get-ChildItem -LiteralPath $script:PathoDeskHome -Filter "launcher-$($process.Id)-*.json.ready" -File) { return }
        Start-Sleep -Milliseconds 500
    }
    $controls = @(Get-PathoDeskControl $root)
    try {
        foreach ($control in $controls) {
            if ($control.Entry.pid -eq $process.Id) { $null = $control.Event.Set() }
        }
    } finally { foreach ($control in $controls) { $control.Event.Dispose() } }
    throw 'The launcher did not confirm readiness in time. Check the local launcher logs before retrying.'
}

function Update-KeycloakTheme($Config) {
    $theme = & (Join-Path $PSScriptRoot 'Build-KeycloakTheme.ps1') -InstallDirectory $Config.KeycloakDirectory
    if (!$theme.Updated) {
        Write-Host 'Keycloak theme already matches the checked-out sources.'
        return
    }
    Write-Host "PathoDesk theme synchronized at $($theme.Directory)."
    if (Get-PathoDeskListeners ([uri]$Config.PATHODESK_OIDC_ISSUER).Port) {
        Write-Warning 'Keycloak is already running. Verify both login and logout branding in a fresh browser session. If the provider still serves the old theme, restart the configured Keycloak instance when it is safe to interrupt sessions.'
    }
}

function Invoke-PathoDeskUpdate {
    Initialize-PathoDeskHome
    $stage = 'Updater lock'
    $lock = $null
    Push-Location $root
    try {
        try {
            $lock = [IO.File]::Open((Join-Path $script:PathoDeskHome 'update.lock'), 'OpenOrCreate', 'ReadWrite', 'None')
        } catch { throw 'Another PathoDesk updater is running or the update lock is unavailable.' }
        $stage = 'Preflight'
        Assert-CleanCheckout
        $config = Get-PathoDeskConfig
        Test-PathoDeskConfig $config
        if ($env:PATHODESK_ENVIRONMENT -and $env:PATHODESK_ENVIRONMENT -ne 'development') {
            throw 'The updater is available only in the local development environment.'
        }
        $needed = @('Session','Oidc','Runtime','Migration')
        if ($config.PATHODESK_KEYCLOAK_ADMIN_CLIENT_ID) { $needed += 'Administration' }
        foreach ($name in $needed) {
            if (!(Test-Path -LiteralPath (Get-PathoDeskSecretPath $name) -PathType Leaf)) {
                throw "The $name credential is missing. Run scripts\Configure-PathoDesk.ps1."
            }
        }
        $revision = Get-CandidateRevision
        Write-Host "Git: $($revision.Before) -> $($revision.Incoming)"
        $stage = 'Workspace shutdown'
        Stop-UpdateLauncher
        $stage = 'Source and dependency update'
        $dependencies = Update-Dependencies $revision
        Write-Host "Dependencies: $($dependencies.Summary)."
        $stage = 'Keycloak theme synchronization'
        Update-KeycloakTheme $config
        $stage = 'Database readiness, backup and migration'
        Start-PathoDeskPostgreSQL $config
        $database = Update-DevelopmentDatabase $dependencies.Python $config
        Write-Host "Database: $($database.Before) -> $($database.Current)."
        if (!$database.Archive) { Write-Host 'Backup and migration skipped. Database already at head.' }
        $stage = 'Launcher readiness'
        Start-UpdatedPathoDesk
        Write-Host 'Ready: PostgreSQL, Keycloak, backend and frontend.'
    } catch { throw ('{0}: {1}' -f $stage, $_.Exception.Message) }
    finally {
        if ($lock) { $lock.Dispose() }
        Pop-Location
    }
}

if ($MyInvocation.InvocationName -ne '.') { Invoke-PathoDeskUpdate }
