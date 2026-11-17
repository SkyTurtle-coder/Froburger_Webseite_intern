param([switch]$Execute)
$ErrorActionPreference = 'Stop'
function Invoke-Checked {
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) { throw "$Exe fehlgeschlagen (Exit $LASTEXITCODE)." }
}
if (-not $Execute) {
    Write-Host 'Loescht ausschliesslich Profile 1, 25, 24, 26, 165 und ihre Benutzerkonten. Mit -Execute ausfuehren.'
    return
}
$release = 'avf-remove-tests-' + (Get-Date -Format 'yyyyMMdd-HHmmss')
$package = Join-Path $env:TEMP $release
New-Item -ItemType Directory -Path $package | Out-Null
foreach ($name in @('remove-test-accounts.py', 'remove-test-accounts.sh')) {
    $text = [IO.File]::ReadAllText((Join-Path $PSScriptRoot $name)).Replace("`r`n", "`n")
    [IO.File]::WriteAllText((Join-Path $package $name), $text, (New-Object System.Text.UTF8Encoding($false)))
}
$key = Join-Path $env:USERPROFILE '.ssh/id_ed25519'
$target = 'debian@179.237.81.250'
$remote = "/tmp/$release"
Invoke-Checked ssh @('-i', $key, $target, "mkdir -m 755 '$remote'")
Invoke-Checked scp @('-i', $key, "$package/remove-test-accounts.py", "$package/remove-test-accounts.sh", "${target}:$remote/")
$pythonHash = (Get-FileHash "$package/remove-test-accounts.py" -Algorithm SHA256).Hash.ToLowerInvariant()
$shellHash = (Get-FileHash "$package/remove-test-accounts.sh" -Algorithm SHA256).Hash.ToLowerInvariant()
$command = "chmod 644 '$remote/remove-test-accounts.py' && echo '$pythonHash  $remote/remove-test-accounts.py' | sha256sum -c && echo '$shellHash  $remote/remove-test-accounts.sh' | sha256sum -c && bash '$remote/remove-test-accounts.sh' '$release'"
Invoke-Checked ssh @('-t', '-i', $key, $target, $command)
