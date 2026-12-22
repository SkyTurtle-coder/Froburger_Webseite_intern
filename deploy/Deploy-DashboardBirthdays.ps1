param(
    [Parameter(Mandatory=$true)][string]$Commit,
    [switch]$Deploy
)

$ErrorActionPreference = 'Stop'

function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe fehlgeschlagen (Exit $LASTEXITCODE)." }
}

$repo = Split-Path -Parent $PSScriptRoot
$commitId = git -C $repo rev-parse --verify --end-of-options "${Commit}^{commit}"
if ($LASTEXITCODE -ne 0) { throw 'Geburtstags-Commit nicht gefunden.' }
$files = @(
    'accounts/views.py', 'core/views.py',
    'templates/accounts/profile_detail.html', 'templates/core/dashboard.html',
    'templates/core/dashboard_birthdays.html', 'static/css/dashboard-birthdays.css',
    'static/js/dashboard-birthdays.js'
)
$release = 'avf-dashboard-birthdays-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
$package = Join-Path $env:TEMP $release
New-Item -ItemType Directory -Path $package | Out-Null
$patch = Join-Path $package 'birthdays.patch'
$installer = Join-Path $package 'install.sh'
Invoke-Checked git (@('-C', $repo, '-c', 'core.autocrlf=false', 'diff', '--no-ext-diff',
    '--no-renames', '-U1', "--output=$patch", "$commitId^", $commitId, '--') + $files)
if ((Get-Item -LiteralPath $patch).Length -eq 0) { throw 'Der Commit enthaelt keinen Geburtstags-Patch.' }
$source = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'dashboard-birthdays-install.sh'))
[IO.File]::WriteAllText($installer, $source.Replace("`r`n", "`n"), [Text.UTF8Encoding]::new($false))
$hash = (Get-FileHash -LiteralPath $patch -Algorithm SHA256).Hash.ToLowerInvariant()
Write-Host "Geburtstags-Paket aus Commit ${commitId}: $package"
if (-not $Deploy) { return }

$target = 'debian@179.237.81.250'
$key = Join-Path $env:USERPROFILE '.ssh/id_ed25519'
$remote = "/tmp/$release"
Invoke-Checked ssh @('-i', $key, $target, "umask 077; mkdir '$remote'")
Invoke-Checked scp @('-i', $key, $patch, $installer, "${target}:$remote/")
Invoke-Checked ssh @('-t', '-i', $key, $target, "bash '$remote/install.sh' '$release' '$hash'")
