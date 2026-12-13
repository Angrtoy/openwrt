param([Parameter(Mandatory)][string]$Zip)
$ErrorActionPreference = 'Stop'
$env:AIR6_CI = '1'
$root = Join-Path $env:RUNNER_TEMP 'Air6 RC2'
Expand-Archive -LiteralPath $Zip -DestinationPath $root
$dir = Join-Path $root 'Air6-r4-SPFT-RC2'
$boot = @{
    'boot_a.img' = '935569bffafa6657420916019c3b6b079956c9f656bf9a284ba9cde70d194eb0'
    'boot_b.img' = '6327fd035316be19dd6522e9f2c1a2a8770fd3d733075df605eb28e221c135bf'
}
$dual128 = 'd9eb59e63569df9080ee09ff78315267492d96dc070211943444ff7bc85a8f58'
$dual512 = '65645aa72e66b41e59175ab07e7a0bfec6fec2c0140a0ae5e769574311ff8500'
$single = 'ce1c1c834646f02c712320b7c79cc823172a43f34aa0c39c800fc7b5a1fca529'
$cases = @('Factory','39Wrt','OpenWrt','AirOS','Single')
for ($i=0; $i -lt $cases.Count; $i++) {
    $edition = $cases[$i]
    $out = Join-Path $dir "Air6-$edition"
    $expected = @($dual512,$dual512,$dual128,$dual128,$single)[$i]
    & "$dir\Start.cmd" ($i+1)
    if ($LASTEXITCODE -ne 0) { throw "Menu failed $edition" }
    if ((Get-FileHash "$out\rootfs.img").Hash -ne $expected) { throw "Wrong system image $edition" }
    [xml]$flash = Get-Content -Raw "$out\download_agent\flash.xml"
    $scatter = Join-Path "$out\download_agent" $flash.'flash-mode'.scatter
    [xml]$xml = Get-Content -Raw -LiteralPath $scatter
    if ($flash.'flash-mode'.project -cne $xml.root.general.config_version.project) { throw 'Project mismatch' }
    $active = @($xml.root.storage_type.partition_index | Where-Object { $_.is_download -ceq 'true' })
    $targets = 'boot_a rootfs_a boot_b rootfs_b'
    if ($edition -eq 'Single') { $targets = 'boot_b rootfs_b' }
    if (($active.partition_name -join ' ') -cne $targets) { throw "Wrong write list $edition" }
    foreach ($part in $active) {
        $file = Join-Path $out $part.file_name
        if ((Get-Item $file).Length -ne [long]$part.partition_size) { throw "Bad length $file" }
        if ($part.partition_name -like 'boot_*' -and (Get-FileHash $file).Hash -ne $boot[$part.file_name]) {
            throw "Wrong kernel $edition"
        }
    }
    # Exercise drag and drop with a separate XML and a harmless stand-in for the user's DA.
    Copy-Item -LiteralPath $scatter -Destination "$root\source.xml"
    Remove-Item -LiteralPath $out -Recurse -Force
    [IO.File]::WriteAllText("$dir\DA_BR.bin",'CI path test only')
    & "$dir\Start.cmd" "$root\source.xml"
    if ($LASTEXITCODE -ne 0) { throw "Match failed $edition" }
    if ((Get-FileHash "$out\rootfs.img").Hash -ne $expected) { throw "Wrong auto match $edition" }
    if ((Get-Content "$out\download_agent\DA_BR.bin") -ne 'CI path test only') { throw 'DA path failed' }
    Remove-Item -LiteralPath "$dir\DA_BR.bin" -Force
    Remove-Item -LiteralPath $out -Recurse -Force
    Write-Host "PASS $edition manual and XML selection, hash, targets and sizes"
}
