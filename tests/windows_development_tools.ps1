param([string]$Scenario, [string]$Sandbox)

$ErrorActionPreference = 'Stop'
$project = Split-Path $PSScriptRoot -Parent
$env:LOCALAPPDATA = $Sandbox
$env:USERPROFILE = $Sandbox
. (Join-Path $project 'scripts\Update-PathoDesk.ps1')

function Assert($Condition, [string]$Message) {
    if (!$Condition) { throw $Message }
}

function Assert-Failure([scriptblock]$Action, [string]$Pattern) {
    try { & $Action | Out-Null }
    catch {
        Assert ($_.Exception.Message -like $Pattern) "Unexpected error: $($_.Exception.Message)"
        return
    }
    throw "Expected a failure matching $Pattern"
}

Initialize-PathoDeskHome
switch ($Scenario) {
    'configuration' {
        Assert-Failure { Get-PathoDeskConfig } '*Configure-PathoDesk*'
        foreach ($file in 'bin\kc.bat','pg_ctl.exe','pg_dump.exe','pg_restore.exe') {
            $path = Join-Path $Sandbox $file
            New-Item -ItemType Directory -Force -Path (Split-Path $path) | Out-Null
            New-Item -ItemType File -Path $path | Out-Null
        }
        $env:PATHODESK_OIDC_ISSUER = 'http://127.0.0.1:8080/realms/pathodesk'
        $env:PATHODESK_OIDC_CLIENT_ID = 'fixture-client'
        $env:PATHODESK_KEYCLOAK_ADMIN_CLIENT_ID = 'fixture-admin'
        $env:PATHODESK_DEVELOPMENT_SUPERADMIN_ID = [guid]::NewGuid().ToString()
        $env:KeycloakDirectory = $Sandbox
        $env:PostgreSQLDirectory = $Sandbox
        $global:PathoDeskTestPrompts = 0
        function Read-Host($Prompt, [switch]$AsSecureString) {
            Assert $AsSecureString "Unexpected public prompt: $Prompt"
            $global:PathoDeskTestPrompts++
            ConvertTo-SecureString "synthetic-credential-$global:PathoDeskTestPrompts" -AsPlainText -Force
        }
        Set-PathoDeskSecret Session (ConvertTo-SecureString 'synthetic-session-key' -AsPlainText -Force)
        $configure = Join-Path $project 'scripts\Configure-PathoDesk.ps1'
        & $configure
        Assert ($global:PathoDeskTestPrompts -eq 4) "Expected four hidden prompts on initial setup, saw $global:PathoDeskTestPrompts."
        & $configure
        Assert ($global:PathoDeskTestPrompts -eq 4) 'Persisted configuration should suppress prompts.'
        & $configure -ReplaceCredential Runtime
        Assert ($global:PathoDeskTestPrompts -eq 5) 'Replace only the selected credential.'
        Assert ((Get-PathoDeskSecret Runtime) -eq 'synthetic-credential-5') 'DPAPI replacement did not round-trip.'
        Assert ((Get-PathoDeskSecret Session) -eq 'synthetic-session-key') 'Configuration changed the session key.'
        Assert (!(Get-Content (Get-PathoDeskSecretPath Runtime) -Raw).Contains('synthetic-credential')) 'Plaintext credential on disk.'
        $config = Get-PathoDeskConfig
        Assert ($config.PATHODESK_DEVELOPMENT_SUPERADMIN_ID -eq $env:PATHODESK_DEVELOPMENT_SUPERADMIN_ID) 'Wrong Superadmin UUID.'
        $config.PATHODESK_DEVELOPMENT_SUPERADMIN_ID = 'invalid'
        Assert-Failure { Test-PathoDeskConfig $config } '*permanent PathoDesk user UUID*'
    }
    'git' {
        $repo = Join-Path $Sandbox 'origin'
        $clone = Join-Path $Sandbox 'checkout'
        function Run-Git([string[]]$Arguments) {
            $null = Invoke-UpdateCommand 'Fixture Git' 'git.exe' $Arguments
        }
        Run-Git @('init','-b','codex-dev',$repo)
        Run-Git @('-C',$repo,'-c','user.name=Synthetic','-c','user.email=synthetic@example.invalid','commit','--allow-empty','-m','Initial')
        Run-Git @('clone',$repo,$clone)
        Run-Git @('-C',$repo,'-c','user.name=Synthetic','-c','user.email=synthetic@example.invalid','commit','--allow-empty','-m','Remote change')
        Push-Location $clone
        try {
            Assert-CleanCheckout
            $candidate = Get-CandidateRevision
            Assert ($candidate.Before -ne $candidate.Incoming) 'Expected a fetched update.'
            Run-Git @('merge','--ff-only',$candidate.Incoming)
            Assert ((Get-CandidateRevision).Before -eq $candidate.Incoming) 'Fast-forward did not reach origin.'
            Set-Content -LiteralPath 'unsaved.txt' -Value 'local content'
            Assert-Failure { Assert-CleanCheckout } '*Commit or move*'
            Assert ((Get-Content 'unsaved.txt') -eq 'local content') 'Dirty working tree was changed.'
            Run-Git @('-c','user.name=Synthetic','-c','user.email=synthetic@example.invalid','commit','--allow-empty','-m','Local change')
            Run-Git @('-C',$repo,'-c','user.name=Synthetic','-c','user.email=synthetic@example.invalid','commit','--allow-empty','-m','Another remote change')
            Assert-Failure { Get-CandidateRevision } '*unexpected commits or has diverged*'
        } finally { Pop-Location }
    }
    'dependencies' {
        $root = $Sandbox
        $vite = Join-Path $root 'frontend\node_modules\vite\bin\vite.js'
        New-Item -ItemType Directory -Force -Path (Split-Path $vite) | Out-Null
        New-Item -ItemType File -Path $vite | Out-Null
        $script:operations = @()
        function Get-PathoDeskPython { 'fixture-python' }
        function Assert-CleanCheckout {}
        function Get-UpdateGit { 'before' }
        function Invoke-UpdateCommand($Label, $Command, $Arguments) { $script:operations += $Label }
        $unchanged = Update-Dependencies @{ Before = 'before'; Incoming = 'incoming'; Changed = @('README.md') }
        Assert ($unchanged.Summary -eq 'Python unchanged, frontend unchanged') 'Unchanged dependencies should be skipped.'
        $changed = Update-Dependencies @{ Before = 'before'; Incoming = 'incoming'; Changed = @('requirements-db.txt','frontend/package-lock.json') }
        Assert ($changed.Summary -eq 'Python installed, frontend installed') 'Changed manifests should install both dependency sets.'
        Assert ('Python dependencies' -in $script:operations -and 'Frontend dependencies' -in $script:operations) 'Install commands were not invoked.'
    }
    'migration' {
        $script:current = 'before'
        $script:failure = ''
        $script:operations = @()
        $env:PGPASSWORD = 'original-test-process-value'
        function Get-PathoDeskSecret($Name) { Assert ($Name -eq 'Migration') 'Wrong credential requested.'; 'migration-test-value' }
        function Get-UpdateDatabaseRevision { @{ current = $script:current; head = 'after' } }
        function Invoke-UpdateCommand($Label, $Command, $Arguments) {
            Assert ($env:PGPASSWORD -eq 'migration-test-value') 'Missing process-scoped migration credential.'
            $script:operations += $Label
            if ($Label -eq $script:failure) { throw "$Label failed" }
            if ($Label -eq 'Create PostgreSQL backup') { Set-Content -LiteralPath $Arguments[-1] -Value 'synthetic archive' }
            if ($Label -eq 'Apply Alembic migration') { $script:current = 'after' }
        }
        $config = @{ PostgreSQLDirectory = $Sandbox }
        $script:current = 'after'
        Assert (!(Update-DevelopmentDatabase fixture-python $config).Archive) 'Head should skip backup.'
        Assert (!$script:operations.Count) 'Head should skip migration and grants.'
        $script:current = 'before'
        $script:failure = 'Verify PostgreSQL backup'
        Assert-Failure { Update-DevelopmentDatabase fixture-python $config } '*Verify PostgreSQL backup*'
        Assert ('Apply Alembic migration' -notin $script:operations) 'Backup failure must stop the migration.'
        $script:failure = 'Apply Alembic migration'
        Assert-Failure { Update-DevelopmentDatabase fixture-python $config } '*Apply Alembic migration*'
        Assert ('Reapply restricted grants' -notin $script:operations) 'Failed migration should not apply grants.'
        Assert ($env:PGPASSWORD -eq 'original-test-process-value') 'Failed migration leaked its credential.'
        $script:failure = ''
        $result = Update-DevelopmentDatabase fixture-python $config
        Assert ($result.Current -eq 'after' -and (Test-Path -LiteralPath $result.Archive)) 'Successful migration or backup missing.'
        Assert ('Reapply restricted grants' -in $script:operations) 'Successful migration did not reconcile grants.'
        Assert ($env:PGPASSWORD -eq 'original-test-process-value') 'Successful migration leaked its credential.'
    }
    'ownership' {
        $control = New-PathoDeskControl $project persistent 19800 19573
        try {
            $owners = @(Get-PathoDeskControl $project)
            Assert ($owners.Count -eq 1 -and $owners[0].Entry.pid -eq $PID) 'Could not validate launcher identity.'
            Assert (@(Get-PathoDeskControl $Sandbox).Count -eq 0) 'Different checkouts must stay isolated.'
            $null = $owners[0].Event.Set()
            $owners[0].Event.Dispose()
            Assert ($control.Event.WaitOne(0)) 'Control did not signal the launcher.'
        } finally { $control.Event.Dispose() }
    }
    'services' {
        $script:discovery = $true
        $script:started = $false
        $script:occupied = $false
        function Test-PathoDeskDiscovery($Issuer) { $script:discovery }
        function Get-PathoDeskListeners($Port) {
            if ($Port -eq 5432) { [pscustomobject]@{ Address = [ipaddress]'127.0.0.1' } }
            if ($Port -eq 8080 -and $script:occupied) { [pscustomobject]@{ Port = 8080 } }
        }
        function Start-Process($FilePath, $ArgumentList, $WorkingDirectory, $WindowStyle) {
            Assert ($ArgumentList -eq 'start-dev --http-host=127.0.0.1 --http-port=8080') 'Unexpected Keycloak command.'
            $script:started = $true
            $script:discovery = $true
        }
        $config = @{ KeycloakDirectory = $Sandbox; PostgreSQLDirectory = $Sandbox }
        $issuer = [uri]'http://127.0.0.1:8080/realms/pathodesk'
        Start-PathoDeskKeycloak $issuer $config
        Assert (!$script:started) 'Healthy Keycloak was restarted.'
        $script:discovery = $false
        $script:occupied = $true
        Assert-Failure { Start-PathoDeskKeycloak $issuer $config } '*8080 is occupied*'
        $script:occupied = $false
        Assert-Failure { Start-PathoDeskKeycloak $issuer $null } '*discovery failed*'
        Start-PathoDeskKeycloak $issuer $config
        Assert $script:started 'Unoccupied local Keycloak did not start.'

        $script:serviceStarted = $false
        function Get-CimInstance($ClassName) {
            [pscustomobject]@{ Name = 'fixture-postgresql'; PathName = ('"{0}" runservice' -f (Join-Path $Sandbox 'pg_ctl.exe')) }
        }
        function Get-Service($Name) {
            $service = [pscustomobject]@{ Name = $Name; Status = 'Stopped' }
            $service | Add-Member ScriptMethod WaitForStatus { Assert $script:serviceStarted 'PostgreSQL was not started before waiting.' }
            $service
        }
        function Start-Service($Name) { $script:serviceStarted = $true }
        Start-PathoDeskPostgreSQL $config
        Assert $script:serviceStarted 'Configured stopped service did not start.'
    }
    'keycloak-theme' {
        $build = Join-Path $project 'scripts\Build-KeycloakTheme.ps1'
        Assert-Failure { & $build -InstallDirectory $Sandbox } '*existing Keycloak installation*'
        New-Item -ItemType Directory -Path (Join-Path $Sandbox 'bin'), (Join-Path $Sandbox 'themes') | Out-Null
        New-Item -ItemType File -Path (Join-Path $Sandbox 'bin\kc.bat') | Out-Null
        $images = Join-Path $Sandbox 'themes\pathodesk\login\resources\img'
        New-Item -ItemType Directory -Force -Path $images | Out-Null
        $legacy = Join-Path $images 'logo-horizontal.svg'
        $logo = Join-Path $images 'pathodesk-horizontal.svg'
        Set-Content -LiteralPath $legacy -Value 'obsolete'
        Set-Content -LiteralPath $logo -Value 'stale'
        $result = & $build -InstallDirectory $Sandbox
        $canonical = Join-Path $project 'frontend\public\brand\pathodesk-horizontal.svg'
        Assert ($result.Updated -and $result.LogoHash -eq (Get-FileHash -LiteralPath $canonical).Hash) 'Canonical logo was not deployed.'
        Assert ((Get-FileHash -LiteralPath $logo).Hash -eq $result.LogoHash) 'Deployed logo is stale.'
        Assert (!(Test-Path -LiteralPath $legacy)) 'Obsolete logo still present.'
        Assert ((Get-Content -LiteralPath (Join-Path $result.Directory 'login\footer.ftl') -Raw).Contains('/img/pathodesk-horizontal.svg')) 'Deployed footer references the wrong logo.'
        $written = (Get-Item -LiteralPath $logo).LastWriteTimeUtc
        Assert (!(& $build -InstallDirectory $Sandbox).Updated) 'Identical files should not be redeployed.'
        Assert ((Get-Item -LiteralPath $logo).LastWriteTimeUtc -eq $written) 'Unchanged logo was rewritten.'
        Remove-Item -LiteralPath $logo
        function Get-PathoDeskListeners([int]$Port) { Assert ($Port -eq 8080) 'Wrong issuer port'; 'fixture' }
        $warnings = @(Update-KeycloakTheme @{ KeycloakDirectory = $Sandbox; PATHODESK_OIDC_ISSUER = 'http://127.0.0.1:8080/realms/pathodesk' } 3>&1)
        Assert ($warnings -match 'fresh browser session') 'No verification guidance for a running provider.'
        Assert ((Get-FileHash -LiteralPath $logo).Hash -eq $result.LogoHash) 'Missing logo was not restored.'
    }
    'restart-gate' {
        $script:started = $false
        function Assert-CleanCheckout {}
        function Get-PathoDeskConfig { @{ PATHODESK_KEYCLOAK_ADMIN_CLIENT_ID = '' } }
        function Test-PathoDeskConfig($Config) {}
        function Get-CandidateRevision { @{ Before = 'before'; Incoming = 'incoming' } }
        function Stop-UpdateLauncher {}
        function Update-Dependencies($Revision) { @{ Python = 'fixture-python'; Summary = 'unchanged' } }
        function Update-KeycloakTheme($Config) {}
        function Start-PathoDeskPostgreSQL($Config) {}
        function Update-DevelopmentDatabase($Python, $Config) { throw 'Synthetic migration failure' }
        function Start-UpdatedPathoDesk { $script:started = $true }
        foreach ($name in 'Session','Oidc','Runtime','Migration') {
            Set-PathoDeskSecret $name (ConvertTo-SecureString 'synthetic-only' -AsPlainText -Force)
        }
        Assert-Failure { Invoke-PathoDeskUpdate } '*Synthetic migration failure*'
        Assert (!$script:started) 'Failed migration started the application.'
    }
    'child-environment' {
        $env:PGPASSWORD = 'synthetic-migration-only'
        $env:PATHODESK_OIDC_CLIENT_SECRET = 'synthetic-client-secret'
        $env:PATHODESK_KEYCLOAK_ADMIN_CLIENT_SECRET = 'synthetic-admin-secret'
        $env:PATHODESK_SESSION_KEY = 'synthetic-session-key'
        function Start-Process($FilePath, $ArgumentList, $WindowStyle, [switch]$PassThru, $WorkingDirectory,
                              $RedirectStandardOutput, $RedirectStandardError) {
            Assert (!$env:PGPASSWORD -and !$env:PATHODESK_OIDC_CLIENT_SECRET -and
                    !$env:PATHODESK_KEYCLOAK_ADMIN_CLIENT_SECRET -and !$env:PATHODESK_SESSION_KEY) 'Launcher inherited credentials.'
            Assert ($ArgumentList -notmatch 'synthetic-') 'Secret in child command arguments.'
            New-Item -ItemType File -Path (Join-Path $script:PathoDeskHome 'launcher-9876-fixture.json.ready') | Out-Null
            [pscustomobject]@{ Id = 9876; HasExited = $false }
        }
        Start-UpdatedPathoDesk
        Assert ($env:PGPASSWORD -eq 'synthetic-migration-only') 'Caller environment was not restored.'
    }
    default { throw "Unknown scenario $Scenario" }
}
