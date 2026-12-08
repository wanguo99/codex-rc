$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

# The workflow runs on a disposable Windows host. Use an ordinary local token
# because an elevated token can give SQLite's sidecars a different default owner.
$id = [guid]::NewGuid().ToString('N').Substring(0, 10)
$name = "rc-ci-$id"
$fixture = Join-Path "$env:SystemDrive\Users\Public" "codex-rc-test-$id"
$python = (Get-Command python -ErrorAction Stop).Source
$password = ConvertTo-SecureString (([guid]::NewGuid().ToString('N')) + 'X7!') -AsPlainText -Force
$account = $null
$exitCode = 1
try {
    $account = New-LocalUser -Name $name -Password $password -PasswordNeverExpires
    Add-LocalGroupMember -SID 'S-1-5-32-545' -Member $account
    $credential = [pscredential]::new("$env:COMPUTERNAME\$name", $password)

    New-Item -ItemType Directory -Path $fixture | Out-Null
    Copy-Item -Recurse backend, tests -Destination $fixture
    $scriptPath = Join-Path $fixture 'native-tests.cmd'
    @"
@echo off
set "PYTHONPATH=%CD%\backend;%CD%\tests"
"$python" -W ignore -B -m unittest -q test_windows_platform test_windows_remote_policy test_portable
exit /b %ERRORLEVEL%
"@ | Set-Content -LiteralPath $scriptPath -Encoding ASCII

    $stdout = Join-Path $env:RUNNER_TEMP "codex-rc-test-$id.out"
    $stderr = Join-Path $env:RUNNER_TEMP "codex-rc-test-$id.err"
    $process = Start-Process -FilePath "$env:SystemRoot\System32\cmd.exe" -ArgumentList '/d', '/c', 'native-tests.cmd' `
        -WorkingDirectory $fixture -Credential $credential -LoadUserProfile -PassThru `
        -RedirectStandardOutput $stdout -RedirectStandardError $stderr
    if (-not $process.WaitForExit(120000)) {
        $process.Kill()
        throw 'The Windows native tests exceeded their time budget.'
    }
    $exitCode = $process.ExitCode
    $result = @(Get-Content -LiteralPath $stdout) + @(Get-Content -LiteralPath $stderr)
    $result | Write-Output
    if ($exitCode -ne 0) {
        $summary = (($result -join "`n") -split '(?m)^={30,}\s*$' | Select-Object -First 2) -join "`n"
        $summary = $summary.Replace('%', '%25').Replace("`r", '%0D').Replace("`n", '%0A')
        Write-Output "::error::$summary"
    }
} finally {
    if ($account) {
        Remove-LocalUser -SID $account.SID
    }
    if (Test-Path -LiteralPath $fixture) {
        Remove-Item -LiteralPath $fixture -Recurse -Force
    }
}
exit $exitCode
