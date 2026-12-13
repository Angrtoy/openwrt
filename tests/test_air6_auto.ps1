# The only physical action tested here is in a GitHub VM with no USB hardware.
$ErrorActionPreference='Stop'
if ($env:GITHUB_ACTIONS -ne 'true' -or $env:RUNNER_ENVIRONMENT -ne 'github-hosted') {
    throw 'Hosted Windows test only'
}
function Require-EmptyUsb {
    if (Get-CimInstance Win32_PnPEntity | Where-Object DeviceID -like 'USB\VID*') { throw 'Need isolated VM' }
}
Require-EmptyUsb
$dir=Join-Path $env:RUNNER_TEMP 'Air6 RC4 (1)'
New-Item -ItemType Directory $dir | Out-Null
tar.exe xf out/Air6-RC4-Auto-Full.zip -C $dir
if ($LASTEXITCODE) { throw 'extract full' }
$dir=Join-Path $dir 'Air6-RC4-Auto'
$exe=Join-Path $dir 'Air6-Auto.exe'
$launcher=Start-Process -FilePath $exe -WorkingDirectory $dir -PassThru
try {
    Start-Sleep 3
    $launcher.Refresh()
    Write-Host "Window [$($launcher.MainWindowTitle)]"
    if ($launcher.HasExited -or $launcher.MainWindowTitle -notlike 'Air6*RC4') { throw 'GUI failed' }
} finally { if(!$launcher.HasExited) {Stop-Process -Id $launcher.Id -Force; $launcher.WaitForExit()} }
[void][Reflection.Assembly]::LoadFrom($exe)
$a=New-Object Air6($dir,[Action[string]]{param($s) Write-Host $s})
$original=Join-Path $dir 'files\firmware\misc.img'
Move-Item $original "$original.save"
try {
    [IO.File]::WriteAllText($original,'broken')
    $blocked=$false
    try { $a.Prepare('Factory') } catch { $blocked=$true }
    if (!$blocked -or (Test-Path "$dir\Auto-Factory\download_agent\flash.xml")) {throw 'Tampered file accepted'}
    Write-Host 'PASS damaged misc.img rejected'
} finally {
    Remove-Item $original
    Move-Item "$original.save" $original
}
foreach ($model in '39Wrt','OpenWrt','AirOS','Single','Factory') {
    $a.Prepare($model)
    [xml]$xml=Get-Content -LiteralPath (Join-Path $a.Output 'MT6990_openwrt_scatter.xml') -Raw
    $active=@($xml.root.storage_type.partition_index | Where-Object is_download -eq 'true')
    $count=if ($model -eq 'Single') {30} else {32}
    if ($active.Count -ne $count) { throw 'Unexpected target count' }
    foreach ($part in $active) {
        if ($part.partition_name -match '^(raw|qraw|protect|nv|seccfg|pgpt|sgpt|preloader|air6_b)') {throw 'Protected target'}
        if ((Get-Item -LiteralPath (Join-Path $a.Output $part.file_name)).Length -ne [long]$part.partition_size) {throw 'Bad length'}
    }
    Write-Host "PASS $model $count writes, protected partitions excluded"
    if ($model -ne 'Factory') {Remove-Item -LiteralPath $a.Output -Recurse -Force}
}
Require-EmptyUsb
$proc=$a.Open()
try {
    $a.Arm($proc)
    Write-Host 'PASS Factory entered USB wait on empty VM'
} finally {
    $proc.Refresh()
    Write-Host "Window after download request [$($proc.MainWindowTitle)]"
    if(!$proc.HasExited) { Stop-Process -Id $proc.Id -Force; $proc.WaitForExit() }
}
Remove-Item $dir -Recurse -Force -ErrorAction SilentlyContinue
tar.exe xf rc4.zip
tar.exe xf out/Air6-RC4-Auto-Launcher.zip -C Air6-r4-SPFT-RC4
if ((Get-FileHash Air6-r4-SPFT-RC4/Air6-Auto.exe).Hash -ne (Get-FileHash out/Air6-Auto.exe).Hash) {throw 'Launcher hash'}
$b=New-Object Air6((Resolve-Path Air6-r4-SPFT-RC4).Path,[Action[string]]{param($s) Write-Host $s})
$b.Prepare('Factory')
Write-Host 'PASS launcher update installed on original RC4'
