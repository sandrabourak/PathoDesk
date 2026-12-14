# Shared Windows settings and CurrentUser DPAPI credentials.
$script:PathoDeskHome = Join-Path $env:LOCALAPPDATA 'PathoDesk'
$script:PathoDeskDefaults = @{
    PATHODESK_OIDC_ISSUER = 'http://127.0.0.1:8080/realms/pathodesk'
    PATHODESK_OIDC_CLIENT_ID = 'pathodesk-web'
    PATHODESK_KEYCLOAK_ADMIN_CLIENT_ID = ''
    PATHODESK_ENVIRONMENT = 'development'
    PATHODESK_DEVELOPMENT_SUPERADMIN_ID = ''
}
$script:PathoDeskSecrets = @{
    Oidc = 'oidc-client.dpapi'
    Administration = 'keycloak-admin.dpapi'
    Runtime = 'postgresql-app.dpapi'
    Migration = 'postgresql-migrator.dpapi'
    Session = 'session-key.dpapi'
    DemoSession = 'demo-session-key.dpapi'
}

function Initialize-PathoDeskHome {
    New-Item -ItemType Directory -Force -Path $script:PathoDeskHome | Out-Null
    $item = Get-Item -LiteralPath $script:PathoDeskHome
    if ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) { throw 'Use an ordinary local PathoDesk configuration directory.' }
    $owner = [Security.Principal.WindowsIdentity]::GetCurrent().User
    $acl = [Security.AccessControl.DirectorySecurity]::new()
    $acl.SetAccessRuleProtection($true, $false)
    foreach ($identity in @($owner, [Security.Principal.SecurityIdentifier]::new('S-1-5-18'))) {
        $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
            $identity, 'FullControl', 'ContainerInherit,ObjectInherit', 'None', 'Allow'))
    }
    [IO.Directory]::SetAccessControl($script:PathoDeskHome, $acl)
}

function Get-PathoDeskConfig([switch]$Optional) {
    $file = Join-Path $script:PathoDeskHome 'development.json'
    if (!(Test-Path -LiteralPath $file -PathType Leaf)) {
        if ($Optional) { return }
        throw 'Run scripts\Configure-PathoDesk.ps1 before using the updater.'
    }
    try {
        $config = Get-Content -LiteralPath $file -Raw | ConvertFrom-Json
        if ($config -isnot [pscustomobject]) { throw 'Expected a configuration object.' }
        return $config
    }
    catch { throw 'The local PathoDesk configuration is unreadable. Run Configure-PathoDesk.ps1 -Edit.' }
}

function Test-PathoDeskConfig($config) {
    $issuer = [uri]$config.PATHODESK_OIDC_ISSUER
    if (!$issuer.IsAbsoluteUri -or $issuer.Host -notin @('127.0.0.1', 'localhost', '[::1]') -or
        $issuer.AbsolutePath.TrimEnd('/') -ne '/realms/pathodesk' -or
        $issuer.UserInfo -or $issuer.Query -or $issuer.Fragment -or $issuer.Scheme -notin @('http','https')) {
        throw 'Configure the regular loopback Keycloak issuer at /realms/pathodesk.'
    }
    if ($config.PATHODESK_ENVIRONMENT -ne 'development' -or !$config.PATHODESK_OIDC_CLIENT_ID) {
        throw 'Local development requires a Keycloak client ID and the development environment.'
    }
    if ($config.PATHODESK_DEVELOPMENT_SUPERADMIN_ID) {
        $identity = [guid]::Empty
        if (![guid]::TryParseExact($config.PATHODESK_DEVELOPMENT_SUPERADMIN_ID, 'D', [ref]$identity) -or $identity -eq [guid]::Empty) {
            throw 'Enter the permanent PathoDesk user UUID for the Development Superadmin.'
        }
    }
    foreach ($entry in @(
        @{ Directory = $config.KeycloakDirectory; File = 'bin\kc.bat' },
        @{ Directory = $config.PostgreSQLDirectory; File = 'pg_ctl.exe' },
        @{ Directory = $config.PostgreSQLDirectory; File = 'pg_dump.exe' },
        @{ Directory = $config.PostgreSQLDirectory; File = 'pg_restore.exe' }
    )) {
        if (!$entry.Directory -or !(Test-Path -LiteralPath (Join-Path $entry.Directory $entry.File) -PathType Leaf)) {
            throw "Check the local installation path for $($entry.File)."
        }
    }
}

function Get-PathoDeskSecretPath([string]$Name) {
    if (!$script:PathoDeskSecrets.ContainsKey($Name)) { throw 'Unknown PathoDesk credential.' }
    Join-Path $script:PathoDeskHome $script:PathoDeskSecrets[$Name]
}

function Set-PathoDeskSecret([string]$Name, [securestring]$Secret) {
    if (!$Secret -or !$Secret.Length) { throw 'Enter a non-empty credential.' }
    ConvertFrom-SecureString -SecureString $Secret | Set-Content -LiteralPath (Get-PathoDeskSecretPath $Name) -Encoding Ascii
}

function Get-PathoDeskSecret([string]$Name, [string]$Prompt) {
    $file = Get-PathoDeskSecretPath $Name
    if (Test-Path -LiteralPath $file -PathType Leaf) {
        try { $secret = ConvertTo-SecureString -String (Get-Content -LiteralPath $file -Raw).Trim() }
        catch { throw "Cannot decrypt the $Name credential as this Windows user. Use the configuration script to replace it." }
    } elseif ($Prompt) {
        $secret = Read-Host $Prompt -AsSecureString
    } else {
        throw "The $Name credential is missing. See docs/gui.md for configuration."
    }
    try { [pscredential]::new('local', $secret).GetNetworkCredential().Password }
    finally { $secret.Dispose() }
}

function Get-PathoDeskPython([string]$Root) {
    @('.local-python\tools\python.exe', '.venv\Scripts\python.exe') |
        ForEach-Object { Join-Path $Root $_ } |
        Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } | Select-Object -First 1
}

function Get-PathoDeskListeners([int]$Port) {
    [Net.NetworkInformation.IPGlobalProperties]::GetIPGlobalProperties().GetActiveTcpListeners() | Where-Object Port -eq $Port
}

function Start-PathoDeskPostgreSQL($Config) {
    if ($Config) {
        $controller = Join-Path $Config.PostgreSQLDirectory 'pg_ctl.exe'
        $services = @(Get-CimInstance Win32_Service | Where-Object {
            $_.PathName -match '^\s*(?:"(?<exe>[^"]+)"|(?<exe>\S+))' -and $Matches.exe -ieq $controller
        })
        if ($services.Count -ne 1) { throw 'Could not identify one PostgreSQL Windows service for the configured binaries.' }
        $service = Get-Service -Name $services[0].Name
        if ($service.Status -ne 'Running') {
            try {
                if ($service.Status -eq 'Stopped') { Start-Service -Name $service.Name }
                $service.WaitForStatus('Running', [TimeSpan]::FromSeconds(30))
            } catch { throw 'Start the configured PostgreSQL service from Windows Services. No elevation was requested.' }
        }
    } elseif (!(Get-Service 'postgresql*' -ErrorAction SilentlyContinue | Where-Object Status -eq Running)) {
        throw 'Start the PostgreSQL Windows service.'
    }
    for ($attempt = 0; $attempt -lt 40; $attempt++) {
        $addresses = @(Get-PathoDeskListeners 5432 | ForEach-Object { $_.Address.ToString() })
        if ($addresses | Where-Object { $_ -notin @('127.0.0.1', '::1') }) { throw 'PostgreSQL must listen only on loopback.' }
        if ('127.0.0.1' -in $addresses) { return }
        Start-Sleep -Milliseconds 250
    }
    throw 'PostgreSQL is not listening on 127.0.0.1:5432.'
}

function Test-PathoDeskDiscovery([uri]$Issuer) {
    try {
        $metadata = Invoke-RestMethod "$($Issuer.AbsoluteUri.TrimEnd('/'))/.well-known/openid-configuration" -TimeoutSec 2 -MaximumRedirection 0
        return $metadata.issuer -ceq $Issuer.AbsoluteUri.TrimEnd('/')
    } catch { return $false }
}

function Start-PathoDeskKeycloak([uri]$Issuer, $Config) {
    if (Test-PathoDeskDiscovery $Issuer) {
        if (Get-PathoDeskListeners $Issuer.Port | Where-Object { $_.Address.ToString() -notin @('127.0.0.1','::1') }) {
            throw 'The configured Keycloak port must listen only on loopback.'
        }
        return
    }
    if (!$Config -or $Issuer.Port -ne 8080 -or $Issuer.Scheme -ne 'http' -or $Issuer.Host -notin @('127.0.0.1','localhost')) {
        throw 'Keycloak realm discovery failed. Start the existing Keycloak installation and verify the configured issuer.'
    }
    if (Get-PathoDeskListeners 8080) { throw 'Port 8080 is occupied and does not serve the configured Keycloak realm.' }
    $kc = Join-Path $Config.KeycloakDirectory 'bin\kc.bat'
    Start-Process -FilePath $kc -ArgumentList 'start-dev --http-host=127.0.0.1 --http-port=8080' `
        -WorkingDirectory $Config.KeycloakDirectory -WindowStyle Hidden | Out-Null
    for ($attempt = 0; $attempt -lt 60; $attempt++) {
        if (Test-PathoDeskDiscovery $Issuer) { return }
        Start-Sleep -Seconds 1
    }
    throw 'Keycloak did not serve the configured realm. Check the existing Keycloak installation.'
}

function Save-PathoDeskEnvironment([string[]]$Names) {
    $snapshot = @{}
    foreach ($key in $Names) { $snapshot[$key] = [Environment]::GetEnvironmentVariable($key, 'Process') }
    return $snapshot
}

function Restore-PathoDeskEnvironment($Snapshot) {
    foreach ($key in $Snapshot.Keys) { [Environment]::SetEnvironmentVariable($key, $Snapshot[$key], 'Process') }
}

function New-PathoDeskControl([string]$Root, [string]$Mode, [int]$ApiPort, [int]$WebPort) {
    $token = [guid]::NewGuid().ToString('N')
    $process = Get-Process -Id $PID
    $file = Join-Path $script:PathoDeskHome "launcher-$PID-$token.json"
    $event = [Threading.EventWaitHandle]::new($false, 'ManualReset', "Local\PathoDesk-Stop-$token")
    try {
        @{ root = $Root; mode = $Mode; pid = $PID; started = $process.StartTime.ToUniversalTime().Ticks.ToString()
           token = $token; api = $ApiPort; web = $WebPort } |
            ConvertTo-Json | Set-Content -LiteralPath "$file.tmp" -Encoding UTF8
        Move-Item -LiteralPath "$file.tmp" -Destination $file
    } catch { $event.Dispose(); throw }
    return @{ File = $file; Event = $event }
}

function Get-PathoDeskControl([string]$Root) {
    foreach ($file in Get-ChildItem -LiteralPath $script:PathoDeskHome -Filter 'launcher-*.json' -File -ErrorAction SilentlyContinue) {
        try {
            $entry = Get-Content -LiteralPath $file.FullName -Raw | ConvertFrom-Json
            if ($entry.root -ine $Root -or $entry.token -notmatch '^[a-f0-9]{32}$' -or
                $file.Name -ne "launcher-$($entry.pid)-$($entry.token).json") { continue }
            $owner = Get-Process -Id $entry.pid -ErrorAction Stop
            if ($owner.ProcessName -notin @('powershell','pwsh') -or $owner.StartTime.ToUniversalTime().Ticks.ToString() -ne $entry.started) { continue }
            $event = [Threading.EventWaitHandle]::OpenExisting("Local\PathoDesk-Stop-$($entry.token)")
            [pscustomobject]@{ Entry = $entry; Event = $event; Process = $owner; File = $file.FullName }
        } catch { continue }
    }
}
