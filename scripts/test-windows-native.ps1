param(
    [string]$Executable,
    [string]$Replacement,
    [string]$ReleaseManifest,
    [ValidateSet('source', 'destination')][string]$RecoveryPhase,
    [string]$Transfer,
    [switch]$PolicyOnly
)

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
$other = $null
$holder = $null
$finish = Join-Path $fixture 'holder-finished'
$exitCode = 1

function Start-FixtureProcess($Script, $Credential) {
    $out = Join-Path $env:RUNNER_TEMP "codex-rc-$id-$Script.out"
    $err = Join-Path $env:RUNNER_TEMP "codex-rc-$id-$Script.err"
    $child = Start-Process -FilePath "$env:SystemRoot\System32\cmd.exe" -ArgumentList '/d', '/c', $Script `
        -WorkingDirectory $fixture -Credential $Credential -LoadUserProfile -PassThru `
        -RedirectStandardOutput $out -RedirectStandardError $err
    return @{ Process = $child; Output = $out; Errors = $err }
}

function Wait-FixtureProcess($Child, $Budget, [switch]$Quiet) {
    if (-not $Child.Process.WaitForExit($Budget)) {
        $Child.Process.Kill()
        throw 'The Windows native fixture exceeded its time budget.'
    }
    $result = @(Get-Content -LiteralPath $Child.Output) + @(Get-Content -LiteralPath $Child.Errors)
    if (-not $Quiet -or $Child.Process.ExitCode -ne 0) { $result | Write-Output }
    if ($Child.Process.ExitCode -ne 0) {
        $summary = (($result -join "`n") -split '(?m)^={30,}\s*$' | Select-Object -First 2) -join "`n"
        $summary = $summary.Replace('%', '%25').Replace("`r", '%0D').Replace("`n", '%0A')
        Write-Output "::error::$summary"
        throw 'The Windows native fixture failed.'
    }
}

try {
    $account = New-LocalUser -Name $name -Password $password -PasswordNeverExpires
    Add-LocalGroupMember -SID 'S-1-5-32-545' -Member $account
    $credential = [pscredential]::new("$env:COMPUTERNAME\$name", $password)

    New-Item -ItemType Directory -Path $fixture | Out-Null
    if ($RecoveryPhase) {
        if (-not $Transfer) { throw 'The synthetic recovery transfer path is required.' }
        Copy-Item -Recurse backend -Destination $fixture
        Copy-Item scripts/platform-recovery-rehearsal.py -Destination $fixture
        if ($RecoveryPhase -eq 'destination') {
            Copy-Item -LiteralPath $Transfer -Destination (Join-Path $fixture 'recovery-packet.json')
        }
        @"
@echo off
set "PYTHONPATH=%CD%\backend"
"$python" -W ignore -B platform-recovery-rehearsal.py $RecoveryPhase recovery-packet.json
exit /b %ERRORLEVEL%
"@ | Set-Content -LiteralPath (Join-Path $fixture 'recovery.cmd') -Encoding ASCII
        $child = Start-FixtureProcess 'recovery.cmd' $credential
        Wait-FixtureProcess $child 120000 -Quiet:($RecoveryPhase -eq 'source')
        if ($RecoveryPhase -eq 'source') {
            Copy-Item -LiteralPath $child.Output -Destination $Transfer
        }
        exit 0
    }
    Copy-Item -Recurse backend, tests -Destination $fixture
    Copy-Item scripts/windows-state-isolation.py -Destination $fixture
    if ($Executable) {
        Copy-Item -LiteralPath $Executable -Destination (Join-Path $fixture 'codex-rc.exe')
        Copy-Item scripts/portable-bundle-smoke.py -Destination $fixture
    }
    $upgradeArguments = ''
    if ($Replacement) {
        if (-not $Executable -or -not $ReleaseManifest) { throw 'Both builds and the release manifest are required.' }
        Copy-Item -LiteralPath $Replacement -Destination (Join-Path $fixture 'codex-rc-new.exe')
        Copy-Item -LiteralPath $ReleaseManifest -Destination (Join-Path $fixture 'release.json')
        $upgradeArguments = '--replacement codex-rc-new.exe --manifest release.json'
    }
    $scriptPath = Join-Path $fixture 'native-tests.cmd'
    @"
@echo off
set "PYTHONPATH=%CD%\backend;%CD%\tests"
"$python" -B -c "from codex_rc.platform import host; print('Account state location:', host.default_state_directory())"
"$python" -W ignore -B -m unittest -q test_windows_platform test_windows_remote_policy test_desktop_service test_portable test_self_enrollment.EnrollmentTests.test_remote_directory_is_preserved_and_reauthorized_at_creation test_self_enrollment.EnrollmentTests.test_windows_targets_on_the_new_host_cannot_reuse_saved_credentials
exit /b %ERRORLEVEL%
"@ | Set-Content -LiteralPath $scriptPath -Encoding ASCII

    Wait-FixtureProcess (Start-FixtureProcess 'native-tests.cmd' $credential) 120000
    if ($PolicyOnly) { exit 0 }

    if ($Executable) {
        @"
@echo off
set "PYTHONPATH=%CD%\backend"
"$python" -W ignore -B portable-bundle-smoke.py codex-rc.exe $upgradeArguments
exit /b %ERRORLEVEL%
"@ | Set-Content -LiteralPath (Join-Path $fixture 'bundle-smoke.cmd') -Encoding ASCII
        Wait-FixtureProcess (Start-FixtureProcess 'bundle-smoke.cmd' $credential) 180000
    }

    $otherName = "rc-acl-$id"
    $otherPassword = ConvertTo-SecureString (([guid]::NewGuid().ToString('N')) + 'A8!') -AsPlainText -Force
    $other = New-LocalUser -Name $otherName -Password $otherPassword -PasswordNeverExpires
    Add-LocalGroupMember -SID 'S-1-5-32-545' -Member $other
    $otherCredential = [pscredential]::new("$env:COMPUTERNAME\$otherName", $otherPassword)

    @"
@echo off
set "PYTHONPATH=%CD%\backend"
"$python" -B windows-state-isolation.py hold "codex-rc-owner-$id" "$finish"
exit /b %ERRORLEVEL%
"@ | Set-Content -LiteralPath (Join-Path $fixture 'hold.cmd') -Encoding ASCII
    $holder = Start-FixtureProcess 'hold.cmd' $credential
    $deadline = [datetime]::UtcNow.AddSeconds(25)
    do {
        if ($holder.Process.HasExited) {
            Wait-FixtureProcess $holder 1000
            throw 'The fixture account stopped before releasing its state path.'
        }
        $ownerState = Get-Content -LiteralPath $holder.Output -TotalCount 1
        if ($ownerState) { break }
        Start-Sleep -Milliseconds 200
    } while ([datetime]::UtcNow -lt $deadline)
    if (-not $ownerState) { throw 'The fixture account did not initialize its private state.' }
    @"
@echo off
set "PYTHONPATH=%CD%\backend"
"$python" -B windows-state-isolation.py verify "codex-rc-observer-$id" "$ownerState"
exit /b %ERRORLEVEL%
"@ | Set-Content -LiteralPath (Join-Path $fixture 'verify.cmd') -Encoding ASCII
    Wait-FixtureProcess (Start-FixtureProcess 'verify.cmd' $otherCredential) 35000
    New-Item -ItemType File -Path $finish | Out-Null
    Wait-FixtureProcess $holder 5000
    $exitCode = 0
} finally {
    if ($holder -and -not $holder.Process.HasExited) {
        if (-not (Test-Path -LiteralPath $finish)) { New-Item -ItemType File -Path $finish | Out-Null }
        if (-not $holder.Process.WaitForExit(5000)) { $holder.Process.Kill() }
    }
    if ($other) {
        Remove-LocalUser -SID $other.SID
    }
    if ($account) {
        Remove-LocalUser -SID $account.SID
    }
    if (Test-Path -LiteralPath $fixture) {
        Remove-Item -LiteralPath $fixture -Recurse -Force
    }
}
exit $exitCode
