
$ErrorActionPreference = 'Stop'
$profilePath = [Environment]::GetFolderPath('UserProfile')
if ($profilePath -notmatch '^[A-Za-z]:\\') { exit 1 }
$directory = [IO.FileAttributes]::Directory
$reparse = [IO.FileAttributes]::ReparsePoint
$attributes = [IO.File]::GetAttributes($profilePath)
if (-not ($attributes -band $directory) -or ($attributes -band $reparse)) { exit 1 }
$path = Join-Path $profilePath '.codex'
if ($env:CODEX_HOME -and
    -not [string]::Equals($env:CODEX_HOME, $path, [StringComparison]::OrdinalIgnoreCase)) { exit 1 }
foreach ($segment in @('', 'app-server-control', 'app-server-control.sock')) {
    if ($segment) { $path = Join-Path $path $segment }
    try {
        $attributes = [IO.File]::GetAttributes($path)
    } catch {
        $cause = $_.Exception.GetBaseException()
        if ($cause -is [IO.FileNotFoundException] -or $cause -is [IO.DirectoryNotFoundException]) {
            [Console]::WriteLine('missing')
            exit 0
        }
        exit 1
    }
    if ($segment -eq 'app-server-control.sock' -or
        -not ($attributes -band $directory) -or ($attributes -band $reparse)) { exit 1 }
}
exit 1
