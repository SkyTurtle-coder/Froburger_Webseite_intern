param([switch]$Deploy, [switch]$UpdateOnly, [string]$Commit)

$ErrorActionPreference = 'Stop'
function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe fehlgeschlagen (Exit $LASTEXITCODE). Deployment gestoppt." }
}
$root = Split-Path -Parent $PSScriptRoot
if (-not $Commit) { $Commit = if ($UpdateOnly) { 'HEAD' } else { 'feature/forum' } }
$commitId = git -C $root rev-parse --verify --end-of-options "${Commit}^{commit}"
if ($LASTEXITCODE -ne 0) { throw 'Der Forum-Commit wurde nicht gefunden.' }
$baseline = '337c194'
$release = 'avf-forum-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
$package = Join-Path $env:TEMP $release
New-Item -ItemType Directory -Path $package | Out-Null
$shared = @('config/settings.py', 'config/urls.py', 'core/context_processors.py', 'templates/base.html', 'templates/partials/navigation_links.html')
$files = if ($UpdateOnly) {
    @(
        'forum/forms.py', 'forum/views.py', 'static/forum/forum.css', 'static/forum/reader.js',
        'templates/forum/base.html', 'templates/forum/comment.html', 'templates/forum/detail.html',
        'templates/forum/list.html', 'templates/forum/pagination.html'
    )
} else {
    $shared + @('forum', 'templates/forum', 'static/forum', 'static/vendor/pdfjs')
}
$archive = Join-Path $package 'forum.tar.gz'
$before = Join-Path $package 'baseline.tar.gz'
# Git archive applies core.autocrlf to exported text on Windows. Linux merge
# inputs must all use LF, regardless of the developer's checkout settings.
Invoke-Checked git (@('-C', $root, '-c', 'core.autocrlf=false', 'archive', '--format=tar.gz', "--output=$archive", $commitId, '--') + $files)
$mode = 'install'
$beforeHash = '-'
$upload = @($archive)
if ($UpdateOnly) {
    $mode = 'update'
} else {
    Invoke-Checked git (@('-C', $root, '-c', 'core.autocrlf=false', 'archive', '--format=tar.gz', "--output=$before", $baseline, '--') + $shared)
    $beforeHash = (Get-FileHash -LiteralPath $before -Algorithm SHA256).Hash.ToLowerInvariant()
    $upload += $before
}
$script = Join-Path $package 'install.sh'
$source = [System.IO.File]::ReadAllText((Join-Path $PSScriptRoot 'forum-install.sh')).Replace("`r`n", "`n")
[System.IO.File]::WriteAllText($script, $source, (New-Object System.Text.UTF8Encoding($false)))
$settingsHelper = Join-Path $package 'enable_forum.py'
$helperSource = [System.IO.File]::ReadAllText((Join-Path $PSScriptRoot 'enable_forum.py')).Replace("`r`n", "`n")
if (-not $UpdateOnly) {
    [System.IO.File]::WriteAllText($settingsHelper, $helperSource, (New-Object System.Text.UTF8Encoding($false)))
    $upload += $settingsHelper
}
$hash = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash.ToLowerInvariant()
Write-Host "Forum-Paket aus Commit ${commitId}: $archive"
if (-not $Deploy) {
    Write-Host 'Nur vorbereitet. Mit -Deploy wird das Paket installiert.'
    return
}
$key = Join-Path $env:USERPROFILE '.ssh/id_ed25519'
if (-not (Test-Path -LiteralPath $key -PathType Leaf)) { throw "SSH-Schluessel fehlt: $key" }
$target = 'debian@179.237.81.250'
Invoke-Checked ssh @('-i', $key, $target, "umask 077; mkdir /tmp/$release")
Invoke-Checked scp (@('-i', $key) + $upload + @($script, "${target}:/tmp/$release/"))
Invoke-Checked ssh @('-t', '-i', $key, $target, "bash /tmp/$release/install.sh $release $hash $beforeHash $mode")
Write-Host "Forum-Deployment $release erfolgreich."
