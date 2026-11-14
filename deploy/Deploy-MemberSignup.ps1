param([switch]$Deploy)
$ErrorActionPreference = 'Stop'
function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe fehlgeschlagen (Exit $LASTEXITCODE)." }
}
$repo = Split-Path -Parent $PSScriptRoot
$commit = '9cfa9c9'
# Accepted server states: progressive lock (d6699d9), public participant list (a6485d7)
# or escalating PIN lock (be58f36).
$baseline = 'd6699d9'
$previous = 'a6485d7'
$previous2 = 'be58f36'
$release = 'avf-member-signup-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
$package = Join-Path $env:TEMP $release
$remote = "/tmp/$release"
New-Item -ItemType Directory -Path $package | Out-Null
$files = @('events/models.py', 'events/views.py', 'events/public_views.py', 'events/forms.py', 'events/signing.py', 'events/member_signup.py', 'templates/events/public_event_detail.html')
$additions = @('events/migrations/0014_signup_pin_penalty_level.py')
Invoke-Checked git (@('-C', $repo, '-c', 'core.autocrlf=false', 'archive', '--format=tar.gz', "--output=$package/new.tar.gz", $commit, '--') + $files + $additions)
Invoke-Checked git (@('-C', $repo, '-c', 'core.autocrlf=false', 'archive', '--format=tar.gz', "--output=$package/base.tar.gz", $baseline, '--') + $files)
Invoke-Checked git (@('-C', $repo, '-c', 'core.autocrlf=false', 'archive', '--format=tar.gz', "--output=$package/previous.tar.gz", $previous, '--') + $files)
Invoke-Checked git (@('-C', $repo, '-c', 'core.autocrlf=false', 'archive', '--format=tar.gz', "--output=$package/previous2.tar.gz", $previous2, '--') + $files + $additions)
$source = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'member-signup-install.sh')).Replace("`r`n", "`n")
[IO.File]::WriteAllText("$package/install.sh", $source, (New-Object System.Text.UTF8Encoding($false)))
$newHash = (Get-FileHash "$package/new.tar.gz" -Algorithm SHA256).Hash.ToLowerInvariant()
$baseHash = (Get-FileHash "$package/base.tar.gz" -Algorithm SHA256).Hash.ToLowerInvariant()
$previousHash = (Get-FileHash "$package/previous.tar.gz" -Algorithm SHA256).Hash.ToLowerInvariant()
$previous2Hash = (Get-FileHash "$package/previous2.tar.gz" -Algorithm SHA256).Hash.ToLowerInvariant()
$scriptHash = (Get-FileHash "$package/install.sh" -Algorithm SHA256).Hash.ToLowerInvariant()
Write-Host "Paket aus Commit ${commit}: $package"
if (-not $Deploy) { Write-Host 'Nur vorbereitet. Mit -Deploy installieren; danach WordPress deployen.'; return }
$key = Join-Path $env:USERPROFILE '.ssh/id_ed25519'
$target = 'debian@179.237.81.250'
Invoke-Checked ssh @('-i', $key, $target, "umask 077; mkdir '$remote'")
Invoke-Checked scp @('-i', $key, "$package/new.tar.gz", "$package/base.tar.gz", "$package/previous.tar.gz", "$package/previous2.tar.gz", "$package/install.sh", "${target}:$remote/")
$command = 'python3 -c ''import hashlib,sys; sys.exit(hashlib.sha256(open(sys.argv[1], chr(114)+chr(98)).read()).hexdigest() != sys.argv[2])'' ''{0}/install.sh'' ''{1}'' && bash ''{0}/install.sh'' ''{2}'' ''{3}'' ''{4}'' ''{5}'' ''{6}''' -f $remote, $scriptHash, $release, $newHash, $baseHash, $previousHash, $previous2Hash
Invoke-Checked ssh @('-t', '-i', $key, $target, $command)
Write-Host 'Backend mit Sperranzeige (Restversuche) installiert. Jetzt auch das aktualisierte WordPress-Paket deployen.'
