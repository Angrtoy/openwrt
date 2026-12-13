param([Parameter(Mandatory)][string]$Zip)
$ErrorActionPreference = 'Stop'
$env:AIR6_CI = '1'
$root = Join-Path $env:RUNNER_TEMP 'Air6 RC3'
Expand-Archive -LiteralPath $Zip -DestinationPath $root
$dir = Join-Path $root 'Air6-r4-SPFT-RC3'
$tool = Join-Path $dir 'SPFlashTool'
$tools = @{
    'SPFlashToolV6.exe' = 'fac077bda44dc5c4468e08b77fddee60c1cc0c397d1102d5de799c7fad4a01d1'
    'Driver.exe' = '9726952e95bc501bc3778203a6d7b38bd68a7e124bbdb5fb6be0452d4397e4b1'
    'flash.dll' = '60b49212892978babe821ed8e539bd77b3a07306a005bf803bb19c91b28a9758'
    'VC_redist.x86.exe' = '3a43e8a55a3f3e4b73d01872c16d47a19dd825756784f4580187309e7d1fcb74'
}
foreach ($file in $tools.Keys) {
    if ((Get-FileHash -LiteralPath "$tool\$file").Hash -ne $tools[$file]) { throw "Unexpected $file" }
}
$settings = Get-Content "$tool\option.ini"
foreach ($line in 'Download_Only=true','Firmware_Upgrade=false','Format_All_Download=false') {
    if ($settings -notcontains $line) { throw "Missing option $line" }
}
if (Test-Path "$tool\history.ini") { throw 'Unexpected pre-existing history' }
$agents = @{
    fiberhome = '5ad390fee9b0ecc9a25b71103cbdc1ef4d9e37ac083f880afc6cd9f44d7ff551'
    softbank = '6a8457da65db561747476bb707eef4e5a42bafb4d8317c42508aca830b407c2b'
    evb6990_cpe_mt7990_emmc = '7e1c23b4e5eb8cb91393ab9da2c891df84434078cccff4258f54d2c5b9a60ed8'
}
function Check-Selection($OutputDir, $Project) {
    $da = Join-Path $OutputDir 'download_agent'
    $history = Get-Content "$tool\history.ini"
    $forward = $da.Replace('\','/')
    if ($history -notcontains "flashxmlHistory=$forward/flash.xml" -or
        $history -notcontains "lastFlashXMLDir=$forward") { throw "Stale XML path $history" }
    [xml]$cfg = Get-Content -Raw "$da\flash.xml"
    if ($cfg.'flash-mode'.project -cne $Project -or $cfg.'flash-mode'.dagent -cne 'DA_BR.bin') {
        throw 'Wrong project or DA filename'
    }
    if ((Get-FileHash -LiteralPath "$da\DA_BR.bin").Hash -ne $agents[$Project]) { throw 'DA mismatch' }
}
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
    $project = @('fiberhome','softbank','evb6990_cpe_mt7990_emmc','evb6990_cpe_mt7990_emmc','softbank')[$i]
    $expected = @($dual512,$dual512,$dual128,$dual128,$single)[$i]
    & "$dir\Start.cmd" ($i+1)
    if ($LASTEXITCODE -ne 0) { throw "Menu failed $edition" }
    if ((Get-FileHash "$out\rootfs.img").Hash -ne $expected) { throw "Wrong system image $edition" }
    Check-Selection $out $project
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
    # Exercise drag and drop with a separate XML and no external files.
    Copy-Item -LiteralPath $scatter -Destination "$root\source.xml"
    Remove-Item -LiteralPath $out -Recurse -Force
    & "$dir\Start.cmd" "$root\source.xml"
    if ($LASTEXITCODE -ne 0) { throw "Match failed $edition" }
    if ((Get-FileHash "$out\rootfs.img").Hash -ne $expected) { throw "Wrong auto match $edition" }
    Check-Selection $out $project
    if ($i -lt 4) { Remove-Item -LiteralPath $out -Recurse -Force }
    Write-Host "PASS $edition manual and XML selection, bundled DA, history path, targets and sizes"
}

# Only on a fresh hosted Windows VM. Never run the driver installer or start a download.
if ($env:GITHUB_ACTIONS -eq 'true' -and $env:RUNNER_ENVIRONMENT -eq 'github-hosted') {
    $proc = Start-Process -FilePath "$tool\SPFlashToolV6.exe" -WorkingDirectory $tool -PassThru
    try {
        Start-Sleep -Seconds 10
        $proc.Refresh()
        if ($proc.HasExited) { throw "Tool exited early: $($proc.ExitCode)" }
        Write-Host "SPFT process running, title [$($proc.MainWindowTitle)]"
        if ($proc.MainWindowTitle -notmatch 'MediaTek.*Flash Tool V6.*6\.2124') {
            throw 'Unexpected SP Flash Tool window'
        }
        # Enumerate 32-bit program libraries from the 32-bit PowerShell host.
        $x86 = "$env:SystemRoot\SysWOW64\WindowsPowerShell\v1.0\powershell.exe"
        $readModules = '(Get-Process -Id ' + $proc.Id + ').Modules | ForEach-Object { $_.ModuleName }'
        $loaded = @(& $x86 -NoProfile -NonInteractive -Command $readModules)
        Write-Host "Loaded program libraries: $($loaded -match '^(flash|imageChecker|Qt5.*|qwindows)\.dll$')"
        foreach ($name in 'flash.dll','Qt5Core.dll','qwindows.dll') {
            if ($loaded -notcontains $name) { throw "Tool did not load $name" }
        }
        Write-Host 'PASS SPFT startup and Qt plugins. No USB device, driver install or write tested.'
    } finally {
        if (!$proc.HasExited) { Stop-Process -Id $proc.Id -Force }
    }
}
