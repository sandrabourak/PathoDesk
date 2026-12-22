param([string]$InstallDirectory)

$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$source = Join-Path $root 'keycloak\theme\pathodesk\login'
$generated = Join-Path $root 'local-data\keycloak-theme\pathodesk'
if ($InstallDirectory) {
    $installation = (Resolve-Path -LiteralPath $InstallDirectory).Path
    if (!(Test-Path -LiteralPath (Join-Path $installation 'bin\kc.bat') -PathType Leaf) -or
        !(Test-Path -LiteralPath (Join-Path $installation 'themes') -PathType Container)) {
        throw 'The target must be an existing Keycloak installation with bin\kc.bat and a themes directory.'
    }
}

$files = [ordered]@{}
foreach ($file in Get-ChildItem -LiteralPath $source -Recurse -File) {
    $files[$file.FullName.Substring($source.Length + 1)] = $file.FullName
}
$files['resources\fonts\AtkinsonHyperlegibleNext.woff2'] = Join-Path $root 'frontend\public\fonts\AtkinsonHyperlegibleNext.woff2'
$files['resources\fonts\OFL-Atkinson-Hyperlegible-Next.txt'] = Join-Path $root 'frontend\public\fonts\OFL-Atkinson-Hyperlegible-Next.txt'
$files['resources\img\pathodesk-horizontal.svg'] = Join-Path $root 'frontend\public\brand\pathodesk-horizontal.svg'
foreach ($required in 'theme.properties', 'footer.ftl', 'messages\messages_en.properties',
        'resources\css\pathodesk.css', 'resources\js\pathodesk.js') {
    if (!$files.Contains($required)) { throw "Required PathoDesk theme file missing: $required" }
}
$hashes = @{}
foreach ($key in $files.Keys) {
    if (!(Test-Path -LiteralPath $files[$key] -PathType Leaf)) { throw "Required PathoDesk theme source missing: $key" }
    $hashes[$key] = (Get-FileHash -LiteralPath $files[$key]).Hash
}

function Sync-Theme([string]$Target) {
    $updated = $false
    foreach ($key in $files.Keys) {
        $destination = Join-Path $Target (Join-Path 'login' $key)
        if (!(Test-Path -LiteralPath $destination -PathType Leaf) -or
            (Get-FileHash -LiteralPath $destination).Hash -ne $hashes[$key]) {
            New-Item -ItemType Directory -Force -Path (Split-Path $destination -Parent) | Out-Null
            Copy-Item -LiteralPath $files[$key] -Destination $destination -Force
            if ((Get-FileHash -LiteralPath $destination).Hash -ne $hashes[$key]) {
                throw "PathoDesk theme copy did not match its source: $key"
            }
            $updated = $true
        }
    }
    $obsolete = Join-Path $Target 'login\resources\img\logo-horizontal.svg'
    if (Test-Path -LiteralPath $obsolete -PathType Leaf) {
        Remove-Item -LiteralPath $obsolete
        $updated = $true
    }
    return $updated
}

$null = Sync-Theme $generated
if (!$InstallDirectory) {
    Write-Output $generated
    return
}
$target = Join-Path $installation 'themes\pathodesk'
$updated = Sync-Theme $target
[pscustomobject]@{ Directory = $target; Updated = $updated; LogoHash = $hashes['resources\img\pathodesk-horizontal.svg'] }
