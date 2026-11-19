param([switch]$Deploy)
$ErrorActionPreference = 'Stop'
function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe fehlgeschlagen (Exit $LASTEXITCODE)." }
}
$repo = Split-Path -Parent $PSScriptRoot
$commit = 'a298f8ff98902bc82ff3c934d74ce42802d22b3b'
$files = @('templates/registration/help.html', 'static/js/help.js', 'static/vendor/hls/hls-1.7.4.light.min.js', 'static/vendor/hls/LICENSE')
$media = Join-Path $repo 'media/public/help-videos/activation-5a707b24e20d-hls-v1'
$checksums = Get-Content (Join-Path $PSScriptRoot 'help-stream-checksums.json') -Raw | ConvertFrom-Json
foreach ($entry in $checksums.PSObject.Properties) {
    if ((Get-FileHash (Join-Path $media $entry.Name) -Algorithm SHA256).Hash.ToLowerInvariant() -ne $entry.Value) { throw "Mediendatei stimmt nicht: $($entry.Name)" }
}
$release = 'avf-help-streaming-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
$package = Join-Path $env:TEMP $release
New-Item -ItemType Directory -Path $package | Out-Null
Invoke-Checked git (@('-C', $repo, '-c', 'core.autocrlf=false', 'diff', '--no-ext-diff', '--binary', "--output=$package/player.patch", "$commit^", $commit, '--') + $files)
$installer = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'help-streaming-install.sh')).Replace("`r`n", "`n")
[IO.File]::WriteAllText("$package/install.sh", $installer, (New-Object System.Text.UTF8Encoding($false)))
Invoke-Checked tar @('-cf', "$package/media.tar", '--exclude=encode.log', '-C', $media, '.')
$mediaHash = (Get-FileHash "$package/media.tar" -Algorithm SHA256).Hash.ToLowerInvariant()
$patchHash = (Get-FileHash "$package/player.patch" -Algorithm SHA256).Hash.ToLowerInvariant()
$scriptHash = (Get-FileHash "$package/install.sh" -Algorithm SHA256).Hash.ToLowerInvariant()
Write-Host "Adaptives Streaming aus Commit ${commit}: $package"
if (-not $Deploy) { Write-Host 'Nur lokal vorbereitet. Mit -Deploy produktiv installieren.'; return }
$key = Join-Path $env:USERPROFILE '.ssh/id_ed25519'
$target = 'debian@179.237.81.250'
$remote = "/tmp/$release"
Invoke-Checked ssh @('-i', $key, $target, "umask 077; mkdir '$remote'")
Invoke-Checked scp @('-i', $key, "$package/player.patch", "$package/install.sh", "$package/media.tar", "${target}:$remote/")
$command = 'python3 -c ''import hashlib,sys; sys.exit(hashlib.sha256(open(sys.argv[1], chr(114)+chr(98)).read()).hexdigest() != sys.argv[2])'' ''{0}/install.sh'' ''{1}'' && bash ''{0}/install.sh'' ''{2}'' ''{3}'' ''{4}''' -f $remote, $scriptHash, $release, $patchHash, $mediaHash
Invoke-Checked ssh @('-t', '-i', $key, $target, $command)
Write-Host 'Adaptives Streaming erfolgreich installiert.'
