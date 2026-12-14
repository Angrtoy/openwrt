param([Parameter(Mandatory)][string]$Zip)
$ErrorActionPreference = 'Stop'
$env:AIR6_CI = '1'
$root = Join-Path $env:RUNNER_TEMP 'Air6-r4-SPFT-RC5 (1)'
New-Item -ItemType Directory -Path $root | Out-Null
tar.exe xf $Zip -C $root
if ($LASTEXITCODE) { throw 'ZIP extraction failed' }
$dir = Join-Path $root 'Air6-r4-SPFT-RC5'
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
        $history -notcontains "lastFlashXMLDir=$forward/flash.xml") { throw "Stale XML path $history" }
    foreach ($line in ($history | Where-Object { $_ -match '^(flashxmlHistory|lastFlashXMLDir)=' })) {
        if (!(Test-Path -LiteralPath ($line -split '=',2)[1] -PathType Leaf)) { throw "Not a file: $line" }
    }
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
$dual128 = '9397a993441756310ece92e25434842376d450533bfb17129d76deecdc21d352'
$dual512 = 'f3305d187fa7f4a303b41b761d97c7f2ef45668aec01d8694a4c867acd1ca3ce'
$single = '8cf90351b6fe81e577ac805e471af381ff95a5314c816796faf3353d5552b1ed'
$firmware = Get-Content -Raw "$PSScriptRoot/../tools/air6-spft/firmware.json" | ConvertFrom-Json
$cases = @('Factory','39Wrt','OpenWrt','AirOS','Single','Stock43')
for ($i=0; $i -lt $cases.Count; $i++) {
    $edition = $cases[$i]
    $out = Join-Path $dir "Air6-$edition"
    $project = @('fiberhome','softbank','evb6990_cpe_mt7990_emmc','evb6990_cpe_mt7990_emmc','softbank','fiberhome')[$i]
    $expected = @($dual512,$dual512,$dual128,$dual128,$single,$dual128)[$i]
    & "$dir\Start.cmd" ($i+1)
    if ($LASTEXITCODE -ne 0) { throw "Menu failed $edition" }
    if ((Get-FileHash "$out\rootfs.img").Hash -ne $expected) { throw "Wrong system image $edition" }
    Check-Selection $out $project
    [xml]$flash = Get-Content -Raw "$out\download_agent\flash.xml"
    $scatter = Join-Path "$out\download_agent" $flash.'flash-mode'.scatter
    [xml]$xml = Get-Content -Raw -LiteralPath $scatter
    if ($flash.'flash-mode'.project -cne $xml.root.general.config_version.project) { throw 'Project mismatch' }
    $active = @($xml.root.storage_type.partition_index | Where-Object { $_.is_download -ceq 'true' })
    $targets = 'misc mcf1_a mcf2_a mcf1_b mcf2_b connsys_gnss_a md1img_a md1dsp_a spmfw_a pi_img_a dpm_a medmcu_a sspm_a mcupm_a lk_a tee_a'
    if ($edition -ne 'Single') { $targets += ' boot_a rootfs_a' }
    $targets += ' connsys_gnss_b md1img_b md1dsp_b spmfw_b pi_img_b dpm_b medmcu_b sspm_b mcupm_b lk_b tee_b boot_b rootfs_b qraw user_data'
    if (($active.partition_name -join ' ') -cne $targets) { throw "Wrong write list $edition" }
    foreach ($part in $active) {
        $file = Join-Path $out $part.file_name
        if ((Get-Item $file).Length -ne [long]$part.partition_size) { throw "Bad length $file" }
        if ($part.partition_name -notmatch '^(boot|rootfs)_') {
            $key = $part.file_name
            if ($key -eq 'user_data.img') { $key = "data$([long]$part.partition_size -shr 20).img" }
            if ((Get-FileHash -LiteralPath $file).Hash -ne $firmware.$key) { throw "Wrong $file" }
        }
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
    if ($i -lt 5) { Remove-Item -LiteralPath $out -Recurse -Force }
    Write-Host "PASS $edition manual and XML selection, bundled DA, history path, targets and sizes"
}

# Only on a fresh hosted Windows VM. Never run the driver installer or start a download.
if ($env:GITHUB_ACTIONS -eq 'true' -and $env:RUNNER_ENVIRONMENT -eq 'github-hosted') {
    # Reproduce the original Factory case inside a directory with a duplicate-download suffix.
    & "$dir\Start.cmd" 1
    if ($LASTEXITCODE -ne 0) { throw 'Factory setup failed' }
    Check-Selection "$dir\Air6-Factory" 'fiberhome'
    Add-Type -AssemblyName UIAutomationClient
    Add-Type -AssemblyName UIAutomationTypes
    function Get-ToolWindows($ToolProcess) {
        $desktop = [System.Windows.Automation.AutomationElement]::RootElement
        $windows = $desktop.FindAll([System.Windows.Automation.TreeScope]::Children,
            [System.Windows.Automation.Condition]::TrueCondition)
        foreach ($window in $windows) {
            if ($window.Current.ProcessId -eq $ToolProcess.Id) {
                Write-Host "SPFT window [$($window.Current.Name)] enabled=$($window.Current.IsEnabled)"
                $window.Current.Name
            }
        }
    }
    $history = Get-Content "$tool\history.ini"
    try {
        $history -replace '^(lastFlashXMLDir=.*)/flash.xml$', '$1' | Set-Content -Encoding ASCII "$tool\history.ini"
        $old = Start-Process -FilePath "$tool\SPFlashToolV6.exe" -WorkingDirectory $tool -PassThru
        Start-Sleep -Seconds 8
        $before = @(Get-ToolWindows $old)
        Write-Host "Before fix: $before"
    } finally {
        if ($old -and !$old.HasExited) { Stop-Process -Id $old.Id -Force; $old.WaitForExit() }
        $history | Set-Content -Encoding ASCII "$tool\history.ini"
    }
    $proc = Start-Process -FilePath "$tool\SPFlashToolV6.exe" -WorkingDirectory $tool -PassThru
    try {
        Start-Sleep -Seconds 10
        $proc.Refresh()
        if ($proc.HasExited) { throw "Tool exited early: $($proc.ExitCode)" }
        Write-Host "SPFT process running, title [$($proc.MainWindowTitle)]"
        # V6.2124 may switch the main window to Chinese after reading its settings.
        if ($proc.MainWindowTitle -notmatch 'MediaTek.*Flash Tool V6.*6\.2124|^\u667a\u80fd\u624b\u673a\u4e0b\u8f7d\u5de5\u5177V6$') {
            throw 'Unexpected SP Flash Tool window'
        }
        $after = @(Get-ToolWindows $proc)
        if (!$after.Count -or ($after -match 'Open Flash XML|Warning|Error')) {
            throw "Unexpected SPFT dialogs: $after"
        }
        $main = [System.Windows.Automation.AutomationElement]::FromHandle($proc.MainWindowHandle)
        if (!$main.Current.IsEnabled) { throw 'SPFT main window blocked by a modal dialog' }
        Write-Host 'PASS Factory XML startup with no blocking dialog'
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
