# Verify the bundled toolchain and run an isolated Windows build.
param(
    [ValidateSet('build','test','environment')]
    [string]$Action = 'build'
)
$ErrorActionPreference = 'Stop'
$archive = Join-Path $PSScriptRoot 'tools\python.zip'
$digest = (Get-FileHash -LiteralPath $archive -Algorithm SHA256).Hash
if ($digest -ne 'B5AE3DFB898146E447D3758082D0E82A7F0770751898771797B7ED857F6829BD') { throw 'Python archive checksum mismatch.' }
$cache = Join-Path ([IO.Path]::GetTempPath()) ("tb-" + $digest.Substring(0,12))
$marker = Join-Path $cache 'listo'
if (!(Test-Path -LiteralPath $marker)) {
    Add-Type -AssemblyName System.IO.Compression.FileSystem
    if (Test-Path -LiteralPath $cache) { throw 'The build cache is incomplete. Check the extracted Python environment.' }
    [IO.Compression.ZipFile]::ExtractToDirectory($archive,$cache)
    Set-Content -LiteralPath $marker -Value $digest
}
$python = Join-Path $cache 'python.exe'
$original = $env:PATH
Push-Location -LiteralPath $PSScriptRoot
try {
    $env:PATH = (Join-Path $PSScriptRoot 'tools\ffmpeg') + ';' + $original
    & $python -I -B -X utf8 -u (Join-Path $PSScriptRoot 'tools\build.py') $Action
    if ($LASTEXITCODE -ne 0) { throw "Failed step $Action." }
} finally {
    $env:PATH = $original
    Pop-Location
}
