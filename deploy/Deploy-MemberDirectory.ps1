param([switch]$Deploy, [switch]$LargerAvatars, [switch]$AlignRows, [switch]$RowDividers)

$ErrorActionPreference = 'Stop'
if (([int]$LargerAvatars.IsPresent + [int]$AlignRows.IsPresent + [int]$RowDividers.IsPresent) -gt 1) { throw 'Bitte die einzelnen Design-Updates separat ausfuehren.' }
function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe fehlgeschlagen (Exit $LASTEXITCODE)." }
}

$release = 'avf-members-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
$package = Join-Path $env:TEMP $release
New-Item -ItemType Directory -Path $package | Out-Null
foreach ($name in @('member-directory.patch', 'member-directory-install.sh')) {
    $sourceName = $name
    if ($LargerAvatars -and $name -eq 'member-directory.patch') { $sourceName = 'member-avatar-size.patch' }
    if ($AlignRows -and $name -eq 'member-directory.patch') { $sourceName = 'member-row-alignment.patch' }
    if ($RowDividers -and $name -eq 'member-directory.patch') { $sourceName = 'member-row-dividers.patch' }
    $source = [IO.File]::ReadAllText((Join-Path $PSScriptRoot $sourceName)).Replace("`r`n", "`n")
    [IO.File]::WriteAllText((Join-Path $package $name), $source, (New-Object System.Text.UTF8Encoding($false)))
}
$patchHash = (Get-FileHash (Join-Path $package 'member-directory.patch') -Algorithm SHA256).Hash.ToLowerInvariant()
$installerHash = (Get-FileHash (Join-Path $package 'member-directory-install.sh') -Algorithm SHA256).Hash.ToLowerInvariant()
Write-Host "Gezieltes Mitgliederlisten-Paket: $package"
if (-not $Deploy) {
    Write-Host 'Nur vorbereitet. Mit -Deploy hochladen und installieren.'
    return
}
$key = Join-Path $env:USERPROFILE '.ssh/id_ed25519'
if (-not (Test-Path -LiteralPath $key -PathType Leaf)) { throw "SSH-Schluessel fehlt: $key" }
$target = 'debian@179.237.81.250'
Invoke-Checked ssh @('-i', $key, $target, "umask 077; mkdir /tmp/$release")
Invoke-Checked scp @('-i', $key, (Join-Path $package 'member-directory.patch'), (Join-Path $package 'member-directory-install.sh'), "${target}:/tmp/$release/")
Invoke-Checked ssh @('-t', '-i', $key, $target, "printf '%s  %s\n' '$installerHash' '/tmp/$release/member-directory-install.sh' | sha256sum --check --status && bash /tmp/$release/member-directory-install.sh $release $patchHash")
Write-Host 'Mitgliederliste erfolgreich aktualisiert.'
