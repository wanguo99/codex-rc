param(
    [Parameter(Mandatory)][string]$BundleDir,
    [Parameter(Mandatory)][string]$OutputDir
)
$ErrorActionPreference = 'Stop'

$command = Get-Command ISCC.exe -ErrorAction SilentlyContinue
if ($command) {
    $iscc = $command.Source
} else {
    $iscc = @($env:ProgramFiles, ${env:ProgramFiles(x86)}) |
        ForEach-Object { Join-Path $_ 'Inno Setup 6/ISCC.exe' } |
        Where-Object { Test-Path -LiteralPath $_ -PathType Leaf } |
        Select-Object -First 1
}
if (-not $iscc) { throw 'Inno Setup 6 is required on this Windows runner.' }

$version = (Get-Content -Raw frontend/package.json | ConvertFrom-Json).version
New-Item -ItemType Directory -Force -Path $OutputDir | Out-Null
& $iscc "/DBundleDir=$(Resolve-Path $BundleDir)" "/O$(Resolve-Path $OutputDir)" "/DAppVersion=$version" packaging/windows/codex-rc.iss
if ($LASTEXITCODE -ne 0) { throw 'Installer build failed.' }
