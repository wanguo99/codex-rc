param([Parameter(Mandatory)][string]$Installer)

$ErrorActionPreference = 'Stop'
$directory = Join-Path $env:RUNNER_TEMP ("codex-rc-setup-" + [guid]::NewGuid().ToString('N'))
$setup = Start-Process -FilePath (Resolve-Path $Installer) -ArgumentList @(
    '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART', "/DIR=`"$directory`""
) -Wait -PassThru
if ($setup.ExitCode -ne 0) { throw "Installer failed with exit code $($setup.ExitCode)." }
$executable = Join-Path $directory 'codex-rc-desktop.exe'
$uninstaller = Join-Path $directory 'unins000.exe'
if (-not (Test-Path -LiteralPath $executable)) { throw 'No installed control window executable.' }

$manager = Start-Process -FilePath $executable -PassThru
try {
    $deadline = [DateTime]::UtcNow.AddSeconds(70)
    do {
        Start-Sleep -Milliseconds 400
        $manager.Refresh()
        if ($manager.HasExited) { throw "The control window exited with code $($manager.ExitCode)." }
        # The single-file bootloader and its GUI child have the same executable path.
        $window = Get-Process -Name 'codex-rc-desktop' -ErrorAction SilentlyContinue |
            Where-Object { $_.Path -eq $executable -and $_.MainWindowTitle -like 'Codex RC*' } |
            Select-Object -First 1
    } until ($window -or [DateTime]::UtcNow -gt $deadline)
    if (-not $window) { throw 'The installed Codex RC control window did not appear.' }
    if (-not $window.CloseMainWindow() -or -not $manager.WaitForExit(15000)) {
        throw 'The idle control window did not shut down.'
    }
    if ($manager.ExitCode -ne 0) { throw 'The idle control window returned a failure.' }
} finally {
    if (-not $manager.HasExited) { $manager.Kill($true) }
}

$removal = Start-Process -FilePath $uninstaller -ArgumentList '/VERYSILENT', '/SUPPRESSMSGBOXES', '/NORESTART' -Wait -PassThru
if ($removal.ExitCode -ne 0 -or (Test-Path -LiteralPath $executable)) { throw 'Uninstall failed.' }
