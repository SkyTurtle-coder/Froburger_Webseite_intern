param([switch]$Deploy)
$ErrorActionPreference = 'Stop'
function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe fehlgeschlagen (Exit $LASTEXITCODE)." }
}
$repo = Split-Path -Parent $PSScriptRoot
$commit = 'ae73dc4eb8727ef2e5e4c74db50702527f8cfc0a'
$files = @('accounts/views.py', 'accounts/urls.py', 'templates/registration/help.html', 'static/css/app.css')
$release = 'avf-help-portraits-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
$package = Join-Path $env:TEMP $release
New-Item -ItemType Directory -Path $package | Out-Null
Invoke-Checked git (@('-C', $repo, '-c', 'core.autocrlf=false', 'diff', '--no-ext-diff', '--binary', "--output=$package/help-portraits.patch", "$commit^", $commit, '--') + $files)
$installer = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'help-portraits-install.sh')).Replace("`r`n", "`n")
[IO.File]::WriteAllText("$package/install.sh", $installer, (New-Object System.Text.UTF8Encoding($false)))
$patchHash = (Get-FileHash "$package/help-portraits.patch" -Algorithm SHA256).Hash.ToLowerInvariant()
$scriptHash = (Get-FileHash "$package/install.sh" -Algorithm SHA256).Hash.ToLowerInvariant()
Write-Host "Admin-Profilbilder aus Commit ${commit}: $package"
if (-not $Deploy) { Write-Host 'Nur lokal vorbereitet. Mit -Deploy produktiv installieren.'; return }
$key = Join-Path $env:USERPROFILE '.ssh/id_ed25519'
$target = 'debian@179.237.81.250'
$remote = "/tmp/$release"
Invoke-Checked ssh @('-i', $key, $target, "umask 077; mkdir '$remote'")
Invoke-Checked scp @('-i', $key, "$package/help-portraits.patch", "$package/install.sh", "${target}:$remote/")
$command = 'python3 -c ''import hashlib,sys; sys.exit(hashlib.sha256(open(sys.argv[1], chr(114)+chr(98)).read()).hexdigest() != sys.argv[2])'' ''{0}/install.sh'' ''{1}'' && bash ''{0}/install.sh'' ''{2}'' ''{3}''' -f $remote, $scriptHash, $release, $patchHash
Invoke-Checked ssh @('-t', '-i', $key, $target, $command)
Write-Host 'Admin-Profilbilder erfolgreich installiert.'
