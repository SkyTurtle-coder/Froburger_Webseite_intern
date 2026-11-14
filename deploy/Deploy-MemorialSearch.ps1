param([switch]$Deploy)

$ErrorActionPreference = 'Stop'
function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe fehlgeschlagen (Exit $LASTEXITCODE)." }
}

$release = 'avf-memorial-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
$package = Join-Path $env:TEMP $release
New-Item -ItemType Directory -Path $package | Out-Null
foreach ($name in @('memorial-search.patch', 'memorial-search-install.sh')) {
    $sourceName = $name
    $source = [IO.File]::ReadAllText((Join-Path $PSScriptRoot $sourceName)).Replace("`r`n", "`n")
    [IO.File]::WriteAllText((Join-Path $package $name), $source, (New-Object System.Text.UTF8Encoding($false)))
}
$patchHash = (Get-FileHash (Join-Path $package 'memorial-search.patch') -Algorithm SHA256).Hash.ToLowerInvariant()
$installerHash = (Get-FileHash (Join-Path $package 'memorial-search-install.sh') -Algorithm SHA256).Hash.ToLowerInvariant()
Write-Host "Gezieltes Totentafel-Suchpaket: $package"
if (-not $Deploy) {
    Write-Host 'Nur vorbereitet. Mit -Deploy hochladen und installieren.'
    return
}
$key = Join-Path $env:USERPROFILE '.ssh/id_ed25519'
if (-not (Test-Path -LiteralPath $key -PathType Leaf)) { throw "SSH-Schluessel fehlt: $key" }
$target = 'debian@179.237.81.250'
Invoke-Checked ssh @('-i', $key, $target, "umask 077; mkdir /tmp/$release")
Invoke-Checked scp @('-i', $key, (Join-Path $package 'memorial-search.patch'), (Join-Path $package 'memorial-search-install.sh'), "${target}:/tmp/$release/")
Invoke-Checked ssh @('-t', '-i', $key, $target, "printf '%s  %s\n' '$installerHash' '/tmp/$release/memorial-search-install.sh' | sha256sum --check --status && bash /tmp/$release/memorial-search-install.sh $release $patchHash")
Write-Host 'Totentafel-Suche erfolgreich installiert.'
