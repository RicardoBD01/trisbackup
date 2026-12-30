# Bootstrap an isolated Windows build without installing Python system-wide.
param(
    [ValidateSet('environment','test','smoke','run','build')]
    [string]$Action = 'build',
    [string]$CacheDir = (Join-Path $env:LOCALAPPDATA 'TrisBackupBuild'),
    [string]$Language
)
$ErrorActionPreference = 'Stop'
if (-not [Environment]::Is64BitOperatingSystem) { throw 'Windows x64 is required.' }
$CacheDir = [IO.Path]::GetFullPath($CacheDir)
[IO.Directory]::CreateDirectory($CacheDir) | Out-Null
$sha = '51ce1061f62891598a63d3adefd55d4e6381ac82f2d2dbc7fe352511789831da'
$url = 'https://github.com/astral-sh/python-build-standalone/releases/download/20261215/cpython-3.12.16%2B20261215-x86_64-pc-windows-msvc-install_only_stripped.tar.gz'
$runtime = Join-Path $CacheDir ('cpython-' + $sha.Substring(0,12))
$python = Join-Path $runtime 'python\python.exe'
$archive = "$runtime.tar.gz"
if (!(Test-Path -LiteralPath $python -PathType Leaf)) {
    if (!(Test-Path -LiteralPath $archive -PathType Leaf)) {
        Write-Host 'Downloading standalone CPython 3.12.16 for Windows x64'
        $download = "$archive.$PID.part"
        & "$env:SystemRoot\System32\curl.exe" --disable --fail --location --proto '=https' --retry 3 --max-time 300 --output $download $url
        if ($LASTEXITCODE -ne 0) { throw 'Python download failed.' }
        if ((Get-FileHash -LiteralPath $download -Algorithm SHA256).Hash -ne $sha) { throw 'Python checksum mismatch.' }
        Move-Item -LiteralPath $download -Destination $archive
    }
    if ((Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash -ne $sha) { throw "Invalid archive: $archive" }
    $stage = "$runtime.$([guid]::NewGuid().ToString('N'))"
    [IO.Directory]::CreateDirectory($stage) | Out-Null
    & "$env:SystemRoot\System32\tar.exe" -xzf $archive -C $stage
    if ($LASTEXITCODE -ne 0) { throw 'Python extraction failed.' }
    [IO.Directory]::Move($stage, $runtime)
}
& $python -I -B -X utf8 -u (Join-Path $PSScriptRoot 'tools\bootstrap.py') $Action $CacheDir $sha $Language
if ($LASTEXITCODE -ne 0) { throw "Failed step $Action." }
