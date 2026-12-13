param([string]$OutDir = '', [switch]$NoOpen)
$ErrorActionPreference = 'Stop'
$repo = Split-Path -Parent $PSScriptRoot
if (!$OutDir) { $OutDir = Join-Path $repo 'release_out' }
& python (Join-Path $repo 'unpack_sp_flash.py') --out-dir $OutDir
exit $LASTEXITCODE
