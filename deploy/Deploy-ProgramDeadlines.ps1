param([switch]$Deploy)
$ErrorActionPreference = 'Stop'
function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe fehlgeschlagen (Exit $LASTEXITCODE)." }
}
$repo = Split-Path -Parent $PSScriptRoot
$commit = 'd9d41e4f18ac9994a3961fcc6eccd3b492bf515d'
$files = @('events/models.py', 'events/forms.py', 'events/public_views.py', 'events/signup_deadlines.py', 'events/migrations/0016_signup_column_deadline.py')
$release = 'avf-program-deadlines-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
$package = Join-Path $env:TEMP $release
New-Item -ItemType Directory -Path $package | Out-Null
Invoke-Checked git (@('-C', $repo, '-c', 'core.autocrlf=false', 'diff', '--no-ext-diff', '--binary', "--output=$package/program-deadlines.patch", "$commit^", $commit, '--') + $files)
$installer = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'program-deadlines-install.sh')).Replace("`r`n", "`n")
[IO.File]::WriteAllText("$package/install.sh", $installer, (New-Object System.Text.UTF8Encoding($false)))
$patchHash = (Get-FileHash "$package/program-deadlines.patch" -Algorithm SHA256).Hash.ToLowerInvariant()
$scriptHash = (Get-FileHash "$package/install.sh" -Algorithm SHA256).Hash.ToLowerInvariant()
Write-Host "Teilprogramm-Fristen aus Commit ${commit}: $package"
if (-not $Deploy) { Write-Host 'Nur lokal vorbereitet. Mit -Deploy produktiv installieren.'; return }
$key = Join-Path $env:USERPROFILE '.ssh/id_ed25519'
$target = 'debian@179.237.81.250'
$remote = "/tmp/$release"
Invoke-Checked ssh @('-i', $key, $target, "umask 077; mkdir '$remote'")
Invoke-Checked scp @('-i', $key, "$package/program-deadlines.patch", "$package/install.sh", "${target}:$remote/")
$command = 'python3 -c ''import hashlib,sys; sys.exit(hashlib.sha256(open(sys.argv[1], chr(114)+chr(98)).read()).hexdigest() != sys.argv[2])'' ''{0}/install.sh'' ''{1}'' && bash ''{0}/install.sh'' ''{2}'' ''{3}''' -f $remote, $scriptHash, $release, $patchHash
Invoke-Checked ssh @('-t', '-i', $key, $target, $command)
Write-Host 'Teilprogramm-Fristen erfolgreich installiert.'
