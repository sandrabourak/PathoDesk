$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$target = Join-Path $root 'local-data\keycloak-theme\pathodesk'
$source = Join-Path $root 'keycloak\theme\pathodesk\login'
New-Item -ItemType Directory -Force "$target\login" | Out-Null
Get-ChildItem -LiteralPath $source | ForEach-Object {
    Copy-Item -LiteralPath $_.FullName -Destination "$target\login" -Recurse -Force
}
New-Item -ItemType Directory -Force "$target\login\resources\fonts", "$target\login\resources\img" | Out-Null
Copy-Item "$root\frontend\public\fonts\AtkinsonHyperlegibleNext.woff2" "$target\login\resources\fonts"
Copy-Item "$root\frontend\public\fonts\OFL-Atkinson-Hyperlegible-Next.txt" "$target\login\resources\fonts"
Copy-Item "$root\frontend\public\brand\pathodesk-horizontal.svg" "$target\login\resources\img"
Write-Output $target
