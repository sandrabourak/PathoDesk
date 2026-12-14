param(
    [switch]$Edit,
    [ValidateSet('Oidc','Administration','Runtime','Migration')][string[]]$ReplaceCredential = @()
)

$ErrorActionPreference = 'Stop'
. (Join-Path $PSScriptRoot 'Local-PathoDesk.ps1')
$root = Split-Path $PSScriptRoot -Parent
Initialize-PathoDeskHome
try { $previous = Get-PathoDeskConfig -Optional }
catch {
    if (!$Edit) { throw }
    $previous = $null
}

function Read-LocalSetting([string]$Name, [string]$Label, [string]$Default, [switch]$Optional) {
    $current = if ($previous) { $previous.$Name } else { [Environment]::GetEnvironmentVariable($Name, 'Process') }
    if (!$Edit -and ($current -or ($Optional -and $previous))) { return $current }
    if (!$current) { $current = $Default }
    $answer = Read-Host "$Label [$current]"
    if ($Optional -and $answer -eq '-') { return '' }
    if ($answer) { return $answer.Trim() }
    return $current
}

$config = [pscustomobject][ordered]@{
    PATHODESK_OIDC_ISSUER = Read-LocalSetting 'PATHODESK_OIDC_ISSUER' 'Local Keycloak issuer' $script:PathoDeskDefaults.PATHODESK_OIDC_ISSUER
    PATHODESK_OIDC_CLIENT_ID = Read-LocalSetting 'PATHODESK_OIDC_CLIENT_ID' 'Keycloak application client ID' $script:PathoDeskDefaults.PATHODESK_OIDC_CLIENT_ID
    PATHODESK_KEYCLOAK_ADMIN_CLIENT_ID = Read-LocalSetting 'PATHODESK_KEYCLOAK_ADMIN_CLIENT_ID' 'Keycloak administration client ID (optional, - to clear)' '' -Optional
    PATHODESK_ENVIRONMENT = 'development'
    PATHODESK_DEVELOPMENT_SUPERADMIN_ID = Read-LocalSetting 'PATHODESK_DEVELOPMENT_SUPERADMIN_ID' 'Permanent PathoDesk Superadmin UUID (optional, - to clear)' '' -Optional
    KeycloakDirectory = Read-LocalSetting 'KeycloakDirectory' 'Keycloak installation directory' (Join-Path $root 'local-data\keycloak-26.8.2\keycloak-26.8.2')
    PostgreSQLDirectory = Read-LocalSetting 'PostgreSQLDirectory' 'PostgreSQL binary directory' 'C:\Program Files\PostgreSQL\19\bin'
}
Test-PathoDeskConfig $config
$config.KeycloakDirectory = (Resolve-Path -LiteralPath $config.KeycloakDirectory).Path
$config.PostgreSQLDirectory = (Resolve-Path -LiteralPath $config.PostgreSQLDirectory).Path
if (!(Test-Path -LiteralPath (Get-PathoDeskSecretPath Session) -PathType Leaf)) {
    throw 'The existing browser session key is missing. Follow the session-key setup in docs/authentication.md.'
}

$credentials = [ordered]@{ Oidc = 'Keycloak application client secret'; Administration = 'Keycloak administration client secret'
    Runtime = 'PostgreSQL pathodesk_app password'; Migration = 'PostgreSQL pathodesk_migrator password' }
foreach ($name in $credentials.Keys) {
    if ($name -eq 'Administration' -and !$config.PATHODESK_KEYCLOAK_ADMIN_CLIENT_ID -and $name -notin $ReplaceCredential) { continue }
    if ($name -notin $ReplaceCredential -and (Test-Path -LiteralPath (Get-PathoDeskSecretPath $name))) { continue }
    $secret = Read-Host $credentials[$name] -AsSecureString
    try { Set-PathoDeskSecret $name $secret }
    finally { $secret.Dispose() }
}
$config | ConvertTo-Json | Set-Content -LiteralPath (Join-Path $script:PathoDeskHome 'development.json') -Encoding UTF8
Write-Host 'Local PathoDesk development settings are ready.'
