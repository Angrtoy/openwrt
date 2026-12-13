[CmdletBinding()]
param([switch]$VerifyOnly)

Set-StrictMode -Version Latest
$ErrorActionPreference = 'Stop'
$here = $PSScriptRoot
$data = Join-Path $here 'payload'
$hashes = @{
# FILE_HASHES
}

function Check-File([string]$Path,[string]$Digest) {
    $item = Get-Item -LiteralPath $Path -Force
    if ($item.PSIsContainer -or ($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -or
        (Get-FileHash -LiteralPath $Path -Algorithm SHA256).Hash -ne $Digest) {
        throw "Wrong file or SHA-256: $Path"
    }
}

function Check-Package {
    if ($here -cnotmatch '^[A-Za-z]:\\[A-Za-z0-9_\\.-]+$' -or $here.Length -gt 120) {
        throw 'Extract to a short local ASCII path without spaces, e.g. C:\Air6'
    }
    if ($hashes.Count -ne 6 -or @(Get-ChildItem -LiteralPath $data -Force).Count -ne 6) {
        throw 'Incomplete package or extra files in payload.'
    }
    foreach ($name in $hashes.Keys) {
        Check-File (Join-Path $data $name) $hashes[$name]
    }
    if ((Get-Item -LiteralPath "$data\rootfs_b.img").Length -ne 536870912) { throw 'Wrong image size' }
    [xml]$flash = Get-Content -Raw -LiteralPath "$data\flash.in"
    [xml]$scatter = Get-Content -Raw -LiteralPath "$data\scatter.in"
    $config = $flash.'flash-mode'
    if ($config.scatter -cne '../MT6990_openwrt_scatter.xml' -or $config.dagent -cne 'DA_BR.bin' -or
        $config.project -cne 'softbank' -or $scatter.root.general.config_version.project -cne $config.project) {
        throw 'Wrong flash.xml project or relative path'
    }
    $parts = @($scatter.root.storage_type.partition_index)
    $rows = @(Get-Content -LiteralPath "$data\layout.txt")
    if ($parts.Count -ne 48 -or $rows.Count -ne 44) { throw 'Wrong partition count' }
    for ($i=0; $i -lt 48; $i++) {
        $p = $parts[$i]
        if ($p.name -cne "SYS$i") { throw "Bad index $i" }
        if ($i -ge 3 -and $i -le 46) {
            $n,$label,$start,$count = $rows[($i-3)].Split(' ')
            if ([int]$n -ne ($i-2) -or $label -cne $p.partition_name -or
                $p.region -cne 'EMMC_USER' -or [long]$p.linear_start_addr -ne (512*[long]$start) -or
                [long]$p.physical_start_addr -ne (512*[long]$start) -or
                [long]$p.partition_size -ne (512*[long]$count)) { throw "Bad geometry at SYS$i" }
        }
        if ($i -eq 41) {
            if ($p.partition_name -cne 'rootfs_b' -or $p.file_name -cne 'rootfs_b.img' -or
                [long]$p.linear_start_addr -ne 1010860032 -or [long]$p.partition_size -ne 536870912 -or
                $p.type -cne 'NORMAL_ROM' -or $p.operation_type -cne 'UPDATE' -or
                $p.is_download -cne 'true' -or $p.is_upgradable -cne 'true') { throw 'Wrong target' }
        } elseif ($p.file_name -cne 'NONE' -or $p.is_download -cne 'false' -or $p.is_upgradable -cne 'false') {
            throw "Unexpected write to SYS$i"
        }
    }
}

function Check-Device([string[]]$Lines) {
    $expected = @('bootslot=b','root=/dev/mmcblk0p39','air6_b_data') +
        @(Get-Content -LiteralPath "$data\layout.txt") + @(
        'da4ae1b67fadfcf3c420ad601181801695bc8fbf2fee895f03118a663595f46b  /dev/mmcblk0p28',
        'f02d9822a2198d26f2571abe9c8f92b69787a9baed66bc6fc70106dd22a2cf0f  /dev/mmcblk0p29',
        '6327fd035316be19dd6522e9f2c1a2a8770fd3d733075df605eb28e221c135bf  /dev/mmcblk0p38',
        '6b164d299b202f38bc5386bd24008dfc17ca4f7de23cfadc27569e8094c3f0a6  -',
        'AIR6-END')
    if ($Lines.Count -ne $expected.Count) { throw 'Incomplete USB read or incompatible device. STOP.' }
    for ($i=0; $i -lt $expected.Count; $i++) {
        if ($Lines[$i] -cne $expected[$i]) { throw "Device mismatch at check $($i+1). STOP." }
    }
}

function Write-Package([string]$Agent,[string]$AgentHash) {
    $target = Join-Path $here 'READY'
    $stage = Join-Path $here ('checking-' + [guid]::NewGuid().ToString('N'))
    if (Test-Path -LiteralPath $target) { throw 'Old READY folder. Extract into a NEW empty folder.' }
    try {
        $da = Join-Path $stage 'download_agent'
        New-Item -ItemType Directory -Path $da -Force | Out-Null
        $names = @{'rootfs_b.img'='rootfs_b.img';'scatter.in'='MT6990_openwrt_scatter.xml';
                   'flash.xsd'='download_agent\flash.xsd';'flash.in'='download_agent\flash.xml'}
        foreach ($src in $names.Keys) {
            $dest = Join-Path $stage $names[$src]
            Copy-Item -LiteralPath (Join-Path $data $src) -Destination $dest
            Check-File $dest $hashes[$src]
        }
        Copy-Item -LiteralPath $Agent -Destination "$da\DA_BR.bin"
        Check-File "$da\DA_BR.bin" $AgentHash
        [IO.Directory]::Move($stage,$target)
    } finally {
        if (Test-Path -LiteralPath $stage) { Remove-Item -LiteralPath $stage -Recurse -Force }
    }
    Write-Host "Prepared $target\download_agent\flash.xml"
    Write-Host 'Download Only / rootfs_b only. No device writes performed.'
}

Check-Package
Write-Host 'PASS: package integrity, layout and single write target. No device checked yet.'
if ($VerifyOnly) { return }
if (Test-Path -LiteralPath "$here\READY") { throw 'Existing READY is stale. Use a fresh extraction.' }
$agent = Join-Path $here 'vendor\DA_BR.bin'
$adb = Join-Path $here 'platform-tools\adb.exe'
if (!(Test-Path -LiteralPath $agent) -or !(Test-Path -LiteralPath $adb)) {
    throw 'Need authorized vendor\DA_BR.bin and platform-tools\adb.exe. See README.txt.'
}
$sha = (Read-Host 'Enter the trusted SHA256 from the Air6 DA supplier').Trim()
if ($sha -notmatch '^[0-9a-f]{64}$') { throw 'Invalid vendor SHA256' }
Check-File $agent $sha
Write-Host 'Checking the only connected device. This may take a minute.'
$probe = [IO.File]::ReadAllText("$data\probe.sh").Trim()
$answer = @(& $adb shell $probe)
if ($LASTEXITCODE -ne 0) { throw 'ADB failed. Check USB, authorization and device count.' }
Check-Device $answer
Write-Host 'PASS: current device matches. Reinstalling resets system settings and Wi-Fi.'
if ((Read-Host 'Type RESET to prepare files for THIS device only') -cne 'RESET') { throw 'Cancelled' }
Write-Package $agent $sha
