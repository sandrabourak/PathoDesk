$ErrorActionPreference = 'Stop'
$root = Split-Path $PSScriptRoot -Parent
$target = Join-Path $root 'local-data\keycloak-theme\pathodesk'
$source = Join-Path $root 'keycloak\theme\pathodesk\login'
New-Item -ItemType Directory -Force "$target\login\resources\fonts", "$target\login\resources\img" | Out-Null
Copy-Item "$source\theme.properties" "$target\login"
Copy-Item "$source\resources\css" "$target\login\resources" -Recurse -Force
Copy-Item "$root\frontend\public\fonts\AtkinsonHyperlegibleNext.woff2" "$target\login\resources\fonts"
Copy-Item "$root\frontend\public\fonts\OFL-Atkinson-Hyperlegible-Next.txt" "$target\login\resources\fonts"
Copy-Item "$root\frontend\public\brand\logo-horizontal.svg" "$target\login\resources\img"
Write-Output $target
