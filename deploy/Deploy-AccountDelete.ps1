param([switch]$Deploy)
$ErrorActionPreference = 'Stop'

function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe failed (exit $LASTEXITCODE)." }
}

$repo = Split-Path -Parent $PSScriptRoot
$release = 'avf-account-delete-' + (Get-Date -Format 'yyyyMMdd-HHmmss') + '-' + [guid]::NewGuid().ToString('N').Substring(0, 8)
$package = Join-Path $env:TEMP $release
New-Item -ItemType Directory -Path $package | Out-Null
$patch = Join-Path $package 'account-delete.patch'
$tracked = @(
    'accounts/urls.py', 'accounts/views.py', 'documents/models.py',
    'forum/models.py', 'forum/services.py', 'templates/accounts/profile_detail.html',
    'templates/core/dashboard.html', 'templates/documents/document_hub.html',
    'templates/documents/partials/document_tree_document.html', 'templates/documents/spreadsheet_edit.html',
    'templates/forum/comment.html', 'templates/forum/comment_form.html'
)
$added = @(
    'documents/migrations/0005_detach_deleted_accounts.py',
    'forum/migrations/0003_detach_deleted_accounts.py',
    'templates/accounts/profile_confirm_delete.html'
)
$commit = & git -C $repo log -1 --diff-filter=A --format=%H -- 'forum/migrations/0003_detach_deleted_accounts.py'
if ($LASTEXITCODE -ne 0 -or -not $commit) { throw 'Account deletion commit not found.' }
Invoke-Checked git (@('-C', $repo, '-c', 'core.autocrlf=false', 'diff', '--no-ext-diff', "--output=$patch", "$commit^", $commit, '--') + $tracked + $added)
if ((Get-Item -LiteralPath $patch).Length -eq 0) { throw 'Empty deployment patch.' }
Write-Host "Deployment package: $package"
if (-not $Deploy) { return }

$key = Join-Path $env:USERPROFILE '.ssh/id_ed25519'
$target = 'debian@179.237.81.250'
$remote = "/tmp/$release"
$installer = Join-Path $package 'install.sh'
$script = [IO.File]::ReadAllText((Join-Path $PSScriptRoot 'account-delete-install.sh')).Replace("`r`n", "`n")
[IO.File]::WriteAllText($installer, $script)
Invoke-Checked ssh @('-i', $key, $target, "umask 077; mkdir '$remote'")
Invoke-Checked scp @('-i', $key, $patch, $installer, "${target}:$remote/")
Invoke-Checked ssh @('-t', '-i', $key, $target, "bash '$remote/install.sh' '$release'")
