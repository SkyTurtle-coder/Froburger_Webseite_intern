param([switch]$Deploy)
$ErrorActionPreference = 'Stop'
function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe fehlgeschlagen (Exit $LASTEXITCODE)." }
}
$repo = Split-Path -Parent $PSScriptRoot
$commit = 'ed73e2d33022e45d0774a8f9589cd658d4e7035e'
$files = @('templates/registration/help.html', 'static/css/app.css', 'static/js/help.js', 'static/images/help/activation-poster.svg')
$video = Join-Path $repo 'media/public/help-videos/konto-aktivieren.83aec8b5405e.mp4'
if ((Get-FileHash $video -Algorithm SHA256).Hash.ToLowerInvariant() -ne '83aec8b5405e3db70e77364743249be3f83592640ab4ec01f2ca670b27b41720') { throw 'Videodatei stimmt nicht mit der freigegebenen Version ueberein.' }
$release = 'avf-help-video-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
$package = Join-Path $env:TEMP $release
New-Item -ItemType Directory -Path $package | Out-Null
Invoke-Checked git (@('-C', $repo, '-c', 'core.autocrlf=false', 'diff', '--no-ext-diff', '--binary', "--output=$package/help-video.patch", 'a8fd1e09b49943cdd045544a00278f8557cefb4a', $commit, '--') + $files)
$installer = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'help-video-install.sh')).Replace("`r`n", "`n")
[IO.File]::WriteAllText("$package/install.sh", $installer, (New-Object System.Text.UTF8Encoding($false)))
$patchHash = (Get-FileHash "$package/help-video.patch" -Algorithm SHA256).Hash.ToLowerInvariant()
$scriptHash = (Get-FileHash "$package/install.sh" -Algorithm SHA256).Hash.ToLowerInvariant()
Write-Host "Hilfe-Video aus Commit ${commit}: $package"
if (-not $Deploy) { Write-Host 'Nur lokal vorbereitet. Mit -Deploy produktiv installieren.'; return }
$key = Join-Path $env:USERPROFILE '.ssh/id_ed25519'
$target = 'debian@179.237.81.250'
$remote = "/tmp/$release"
Invoke-Checked ssh @('-i', $key, $target, "umask 077; mkdir '$remote'")
Invoke-Checked scp @('-i', $key, "$package/help-video.patch", "$package/install.sh", $video, "${target}:$remote/")
$command = 'python3 -c ''import hashlib,sys; sys.exit(hashlib.sha256(open(sys.argv[1], chr(114)+chr(98)).read()).hexdigest() != sys.argv[2])'' ''{0}/install.sh'' ''{1}'' && bash ''{0}/install.sh'' ''{2}'' ''{3}''' -f $remote, $scriptHash, $release, $patchHash
Invoke-Checked ssh @('-t', '-i', $key, $target, $command)
Write-Host 'Hilfe-Video erfolgreich installiert.'
