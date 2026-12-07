param(
    [string]$OutDir = "",
    [switch]$NoOpen
)

$ErrorActionPreference = "Stop"
try {
try { [Console]::OutputEncoding = [System.Text.Encoding]::UTF8 } catch {}

try {
    $Win32Def = @"
using System;
using System.Runtime.InteropServices;
public static class Air6QwrtSpftCon {
    [DllImport("kernel32.dll")] public static extern IntPtr GetStdHandle(int n);
    [DllImport("kernel32.dll")] public static extern bool GetConsoleMode(IntPtr h, out uint m);
    [DllImport("kernel32.dll")] public static extern bool SetConsoleMode(IntPtr h, uint m);
    public static void Fix() {
        IntPtr h = GetStdHandle(-10); uint m;
        if (GetConsoleMode(h, out m)) SetConsoleMode(h, (m & ~0x0040u) | 0x0080u);
    }
}
"@
    if (-not ("Air6QwrtSpftCon" -as [type])) { Add-Type -TypeDefinition $Win32Def -Language CSharp -ErrorAction SilentlyContinue }
    [Air6QwrtSpftCon]::Fix()
} catch {}

$OrigRepoDir = (Resolve-Path (Split-Path -Parent $PSScriptRoot)).Path
$SafePublic = if ($env:PUBLIC -and (Test-Path $env:PUBLIC)) { $env:PUBLIC } else { "C:\Users\Public" }
$WorkRoot = Join-Path $SafePublic ".air6-qwrt-work"
New-Item -ItemType Directory -Force -Path $WorkRoot | Out-Null

$RepoDir = $OrigRepoDir
if ($OrigRepoDir -match '[^\x21-\x7E]') {
    $JuncDir = Join-Path $WorkRoot "spft_repo_link"
    if (Test-Path $JuncDir) {
        cmd.exe /c "rmdir `"$JuncDir`"" >$null 2>&1
        Remove-Item -Recurse -Force $JuncDir -ErrorAction SilentlyContinue
    }
    cmd.exe /c "mklink /J `"$JuncDir`" `"$OrigRepoDir`"" >$null 2>&1
    if (Test-Path (Join-Path $JuncDir "checksums.sha256")) { $RepoDir = $JuncDir }
}

if ([string]::IsNullOrWhiteSpace($OutDir)) {
    $DriveRoot = [IO.Path]::GetPathRoot($OrigRepoDir)
    if (-not $DriveRoot -or $DriveRoot -notmatch '^[A-Za-z]:\\$') { $DriveRoot = "C:\" }
    foreach ($candDrive in @($DriveRoot, "C:\", "D:\")) {
        if (-not (Test-Path $candDrive)) { continue }
        try {
            $di = New-Object IO.DriveInfo($candDrive)
            if ($di.AvailableFreeSpace -ge 900MB) {
                $TestDir = Join-Path $candDrive "Air6_OpenWrt_SP_Flash"
                New-Item -ItemType Directory -Force -Path $TestDir | Out-Null
                $OutDir = $TestDir
                break
            }
        } catch {}
    }
    if ([string]::IsNullOrWhiteSpace($OutDir)) {
        $OutDir = Join-Path $SafePublic "Air6_OpenWrt_SP_Flash"
    }
}

Write-Host "====================================================================" -ForegroundColor Cyan
Write-Host " SoftBank Air 6 OpenWrt (Linux 6.18.65 · Aurora · A/B OTA) SP 线刷包生成器" -ForegroundColor Cyan
Write-Host " 免 Python · 纯英文安全路径防报错 · 4K 对齐 · 原厂锁 BL 机一步直刷" -ForegroundColor Cyan
Write-Host "====================================================================" -ForegroundColor Cyan

$DaDir = Join-Path $OutDir "download_agent"
if (Test-Path -LiteralPath $OutDir) {
    if (-not (Test-Path -LiteralPath $OutDir -PathType Container) -or
        (Get-ChildItem -LiteralPath $OutDir -Force | Select-Object -First 1)) {
        throw "输出目录非空或不可用，请选择新的目录: $OutDir"
    }
} else {
    New-Item -ItemType Directory -Path $OutDir | Out-Null
}
New-Item -ItemType Directory -Path $DaDir | Out-Null

$Images = @(
    @{ Dst = "misc.bin";          Src = "images\misc.img.gz";              Size = 524288;    Sha = "d787764ffd29fff5dc0a6198daeab691014e43f4744fb5232dca37232170d7d4"; Pad4K = $false },
    @{ Dst = "mcf1.img";          Src = "images\mcf1.img.gz";              Size = 8388608;   Sha = "7ef0bd825cd75de652c1a2362bad2354c48bed632924f0d731f8aff8e2e9e36e"; Pad4K = $false },
    @{ Dst = "mcf2.img";          Src = "images\mcf2.img.gz";              Size = 8388608;   Sha = "9d35e93660f1976f21bd119a4475d0c199ec3506c54a125f00264e8a21047dd8"; Pad4K = $false },
    @{ Dst = "connsys_gnss.img";  Src = "images\connsys_gnss.img.gz";      Size = 8388608;   Sha = "094021356d3d9691d183bfc4fd9fce9fe9a2a5a8876dae0cf02c4e2848c7ec92"; Pad4K = $false },
    @{ Dst = "md1img_a.img";      Src = "images\md1img.img.gz";            Size = 83886080;  Sha = "434b0a1ebb729f7a0db84a92a1986c71a3a00587f2c1a8b75fa2d73e3a826caf"; Pad4K = $false },
    @{ Dst = "md1dsp_a.img";      Src = "images\md1dsp.img.gz";            Size = 10485760;  Sha = "dcfd88be7b0c2a75cdaf8168f30ff50b4a8d13d63efe09d194f48136f2f5d1f7"; Pad4K = $false },
    @{ Dst = "md1img_b.img";      Src = "images\md1img_b.img.gz";          Size = 83886080;  Sha = "da4ae1b67fadfcf3c420ad601181801695bc8fbf2fee895f03118a663595f46b"; Pad4K = $true  },
    @{ Dst = "md1dsp_b.img";      Src = "images\md1dsp_b.img.gz";          Size = 6507888;   Sha = "3fc795f2e76f3bd59b11ccef1ead005a74c8235be20f41a9c97557df7663427c"; Pad4K = $true  },
    @{ Dst = "spmfw.img";         Src = "images\spmfw.img.gz";             Size = 1048576;   Sha = "286ac061d308da493e50d3ed362cc6e362a90e5c595c6d5b7e12bc0de917a798"; Pad4K = $false },
    @{ Dst = "pi_img.img";        Src = "images\pi_img.img.gz";            Size = 1048576;   Sha = "7f9b4b1ea6e5fa3b88f81eeae2a4a91a0e3887df38ea3af632c9f6b5599bbfec"; Pad4K = $false },
    @{ Dst = "dpm.img";           Src = "images\dpm.img.gz";               Size = 1048576;   Sha = "c0886660869c93831c21ca8d77d26b7f68f0aa4a8f255157b9bfaa41075a8eec"; Pad4K = $false },
    @{ Dst = "medmcu.img";        Src = "images\medmcu.img.gz";            Size = 1048576;   Sha = "954285d0cdca1c33b654713e313f10e83781d04c0b665a014012f65719c3d2db"; Pad4K = $false },
    @{ Dst = "sspm.img";          Src = "images\sspm.img.gz";              Size = 1048576;   Sha = "05e658564d3a682843bec76ea827d5db4185dabcc43d96616ccdaf3090614e41"; Pad4K = $false },
    @{ Dst = "mcupm.img";         Src = "images\mcupm.img.gz";             Size = 1048576;   Sha = "2c67a4cdcd30a3aa95eeff9fb2c2b1b563c36de4babfc5eda52f2a5f7399d378"; Pad4K = $false },
    @{ Dst = "lk.img";            Src = "images\lk.img.gz";                Size = 1048576;   Sha = "ae3fd4b9dd1b9eaa2860ca9d685d0b3b7138e60fda70a9776ea34622b5de3210"; Pad4K = $false },
    @{ Dst = "tee.img";           Src = "images\tee.img.gz";               Size = 1048576;   Sha = "c32c04c509bb5f601f1ec35006fb848dcbc42d821d994938baaf722dbb4eb0b2"; Pad4K = $false },
    @{ Dst = "boot_a.img";        Src = "images\boot_a.img.gz";            Size = 33554432;  Sha = "935569bffafa6657420916019c3b6b079956c9f656bf9a284ba9cde70d194eb0"; Pad4K = $false },
    @{ Dst = "boot_b.img";        Src = "images\boot_b.img.gz";            Size = 33554432;  Sha = "6327fd035316be19dd6522e9f2c1a2a8770fd3d733075df605eb28e221c135bf"; Pad4K = $false },
    @{ Dst = "rootfs.img";        Src = "images\rootfs.img.gz";            Size = 88080384;  Sha = "6b164d299b202f38bc5386bd24008dfc17ca4f7de23cfadc27569e8094c3f0a6"; Pad4K = $false },
    @{ Dst = "qraw.img";          Src = "images\qraw.img.gz";              Size = 3145728;   Sha = "bcb0495b56d1cb623a08cb7cff26b6ccf5010869567fbbd16000be1b1a2be239"; Pad4K = $false },
    @{ Dst = "userdata_init.img"; Src = "tools\spft\userdata_init.img.gz"; Size = 16777216;  Sha = "378348087a4325f837a042520da18f464ea4720ac0fc4d95b43412ff78a751b4"; Pad4K = $false }
)

function Expand-GzToRaw([string]$RelGz, [string]$OutFile) {
    $Single = Join-Path $RepoDir $RelGz
    $Part0 = "$Single.part.00"
    $ConcatTmp = ""
    if (Test-Path $Single) {
        $GzPath = $Single
    } elseif (Test-Path $Part0) {
        $ConcatTmp = "$OutFile.concat.gz"
        $outFs = [IO.File]::Create($ConcatTmp)
        try {
            $parts = Get-ChildItem -Path (Split-Path -Parent $Part0) -Filter "$(Split-Path -Leaf $RelGz).part.*" | Sort-Object Name
            foreach ($p in $parts) {
                $inFs = [IO.File]::OpenRead($p.FullName)
                try { $inFs.CopyTo($outFs, 1048576) } finally { $inFs.Close() }
            }
        } finally { $outFs.Close() }
        $GzPath = $ConcatTmp
    } else {
        throw "未找到镜像文件: $RelGz"
    }

    try {
        $gzIn = [IO.File]::OpenRead($GzPath)
        try {
            $gzStream = New-Object IO.Compression.GZipStream($gzIn, [IO.Compression.CompressionMode]::Decompress)
            try {
                $rawOut = [IO.File]::Create($OutFile)
                try { $gzStream.CopyTo($rawOut, 1048576) } finally { $rawOut.Close() }
            } finally { $gzStream.Close() }
        } finally { $gzIn.Close() }
    } finally {
        if ($ConcatTmp -and (Test-Path $ConcatTmp)) { Remove-Item -Force $ConcatTmp -ErrorAction SilentlyContinue }
    }
}

Write-Host "`n[1/2] 正在解压并逐一校验双槽签名镜像 (含原生 V86.P56 基带) -> $OutDir ..." -ForegroundColor Yellow
$ShaAlg = [System.Security.Cryptography.SHA256]::Create()

foreach ($im in $Images) {
    $DstFile = Join-Path $OutDir $im.Dst
    Expand-GzToRaw $im.Src $DstFile
    $ActualLen = (Get-Item $DstFile).Length
    if ($ActualLen -ne $im.Size) {
        throw "$($im.Dst) 大小异常: 期望 $($im.Size)，实际 $ActualLen"
    }
    $fs = [IO.File]::OpenRead($DstFile)
    try {
        $gotSha = ([BitConverter]::ToString($ShaAlg.ComputeHash($fs)) -replace '-', '').ToLowerInvariant()
    } finally { $fs.Close() }
    if ($gotSha -ne $im.Sha) {
        throw "$($im.Dst) SHA-256 校验失败！"
    }
    if ($im.Pad4K -and ($ActualLen % 4096 -ne 0)) {
        $PadLen = 4096 - ($ActualLen % 4096)
        $afs = [IO.File]::Open($DstFile, [IO.FileMode]::Append, [IO.FileAccess]::Write)
        try {
            $zeros = New-Object byte[] $PadLen
            $afs.Write($zeros, 0, $PadLen)
        } finally { $afs.Close() }
    }
    Write-Host ("  [OK] {0,-18} ({1,6:N2} MiB | SHA-256 校验通过)" -f $im.Dst, ((Get-Item $DstFile).Length / 1MB)) -ForegroundColor Green
}

Write-Host "`n[2/2] 正在部署最新 DA_BR.bin (0c6a814e...) 与配套 SPFlashToolV6.exe ..." -ForegroundColor Yellow
$ExpectedDaSha = "0c6a814ece13542bbdf84275c503a2c5277614c7e692e50ba031c260cc77fe11"
$DaOut = Join-Path $DaDir "DA_BR.bin"
Copy-Item -Force (Join-Path $RepoDir "tools\brom\DA_BR_patched.bin") $DaOut
$daFs = [IO.File]::OpenRead($DaOut)
try {
    $gotDaSha = ([BitConverter]::ToString($ShaAlg.ComputeHash($daFs)) -replace '-', '').ToLowerInvariant()
} finally { $daFs.Close() }
if ($gotDaSha -ne $ExpectedDaSha) {
    throw "DA_BR.bin SHA-256 校验不匹配 ($gotDaSha)！"
}
Copy-Item -Force (Join-Path $RepoDir "tools\brom\preloader.bin") (Join-Path $OutDir "preloader.bin")
Copy-Item -Force (Join-Path $RepoDir "tools\spft\flash.xml") (Join-Path $DaDir "flash.xml")
Copy-Item -Force (Join-Path $RepoDir "tools\spft\flash.xsd") (Join-Path $DaDir "flash.xsd")
Copy-Item -Force (Join-Path $RepoDir "tools\spft\MT6990_AirOS_scatter.xml") (Join-Path $OutDir "MT6990_AirOS_scatter.xml")

$FlashXml = Join-Path $DaDir "flash.xml"
$WinDir = if ($env:SystemRoot) { $env:SystemRoot } else { "C:\Windows" }
$TarExe = if (Test-Path "$WinDir\Sysnative\tar.exe") { "$WinDir\Sysnative\tar.exe" } elseif (Test-Path "$WinDir\System32\tar.exe") { "$WinDir\System32\tar.exe" } else { "tar.exe" }

$SpToolDir = Join-Path $OutDir "SPFlashTool"
$SpZipSrc = ""
foreach ($zc in @(
    (Join-Path $RepoDir "SPFlashTool.zip"),
    (Join-Path (Split-Path -Parent $OrigRepoDir) "SPFlashTool.zip"),
    (Join-Path $SafePublic ".air6-tools\SPFlashTool.zip")
)) {
    if ($zc -and (Test-Path $zc) -and (Get-Item $zc).Length -gt 30000000) { $SpZipSrc = $zc; break }
}
if (-not $SpZipSrc) {
    $CurlExe = if (Test-Path "$WinDir\Sysnative\curl.exe") { "$WinDir\Sysnative\curl.exe" } elseif (Test-Path "$WinDir\System32\curl.exe") { "$WinDir\System32\curl.exe" } else { "curl.exe" }
    $DlZip = Join-Path $WorkRoot "SPFlashTool.zip"
    Write-Host "`n[工具部署] 正在从 GitHub Releases 获取 SPFlashTool.zip (V6.2124) ..." -ForegroundColor Yellow
    $PrevEAP = $ErrorActionPreference
    $ErrorActionPreference = "Continue"
    try {
        foreach ($su in @(
            "https://github.com/Angrtoy/openwrt/releases/latest/download/SPFlashTool.zip",
            "https://ghfast.top/https://github.com/Angrtoy/openwrt/releases/latest/download/SPFlashTool.zip",
            "https://gh-proxy.com/https://github.com/Angrtoy/openwrt/releases/latest/download/SPFlashTool.zip"
        )) {
            Remove-Item -Force $DlZip -ErrorAction SilentlyContinue
            Write-Host "  -> 尝试下载: $su" -ForegroundColor DarkGray
            try { & $CurlExe -fL --ssl-no-revoke --retry 1 --connect-timeout 8 $su -o $DlZip 2>$null } catch {}
            if ($LASTEXITCODE -eq 0 -and (Test-Path $DlZip) -and (Get-Item $DlZip).Length -gt 30000000) {
                $SpZipSrc = $DlZip
                break
            }
        }
    } finally {
        $ErrorActionPreference = $PrevEAP
    }
}
$SpToolExe = Join-Path $SpToolDir "SPFlashToolV6.exe"
if ($SpZipSrc -and (Test-Path $SpZipSrc)) {
    New-Item -ItemType Directory -Force -Path $SpToolDir | Out-Null
    $PrevEAP2 = $ErrorActionPreference; $ErrorActionPreference = "Continue"; try { & $TarExe -xf $SpZipSrc -C $SpToolDir 2>$null } catch {} finally { $ErrorActionPreference = $PrevEAP2 }
    if (-not (Test-Path $SpToolExe)) {
        Expand-Archive -Path $SpZipSrc -DestinationPath $SpToolDir -Force -ErrorAction SilentlyContinue
    }
    if (Test-Path $SpToolExe) {
        $OptIni = Join-Path $SpToolDir "option.ini"
        if (Test-Path $OptIni) {
            $optTxt = [IO.File]::ReadAllText($OptIni, [System.Text.Encoding]::ASCII)
            $optTxt = $optTxt -replace 'Format_All_Download\s*=\s*true', 'Format_All_Download=false'
            $optTxt = $optTxt -replace 'Firmware_Upgrade\s*=\s*false', 'Firmware_Upgrade=true'
            $optTxt = $optTxt -replace 'Update\s*=\s*true', 'Update=false'
            [IO.File]::WriteAllText($OptIni, $optTxt, [System.Text.Encoding]::ASCII)
        }
        $FlashXmlFwd = $FlashXml -replace '\\', '/'
        $DaDirFwd = $DaDir -replace '\\', '/'
        $HistIni = "[RecentOpenFile]`r`nflashxmlHistory=$FlashXmlFwd`r`nlastFlashXMLDir=$DaDirFwd`r`n"
        [IO.File]::WriteAllText((Join-Path $SpToolDir "history.ini"), $HistIni, [System.Text.Encoding]::ASCII)
        [IO.File]::WriteAllText((Join-Path $OutDir "1_Install_MTK_Driver.bat"), "@echo off`r`nstart `"`" `"%~dp0SPFlashTool\Driver.exe`"`r`n", [System.Text.Encoding]::ASCII)
        $SmartBat = "@echo off`r`nsetlocal EnableDelayedExpansion`r`nset `"ROOT=%~dp0`"`r`nif `"%ROOT:~-1%`"==`"\`" set `"ROOT=%ROOT:~0,-1%`"`r`nset `"ROOT_FWD=%ROOT:\=/%`"`r`n(`r`n  echo [RecentOpenFile]`r`n  echo flashxmlHistory=%ROOT_FWD%/download_agent/flash.xml`r`n  echo lastFlashXMLDir=%ROOT_FWD%/download_agent`r`n) > `"%ROOT%\SPFlashTool\history.ini`"`r`nstart `"`" `"%ROOT%\SPFlashTool\SPFlashToolV6.exe`"`r`n"
        [IO.File]::WriteAllText((Join-Path $OutDir "2_Start_SPFlashToolV6.bat"), $SmartBat, [System.Text.Encoding]::ASCII)
        Write-Host ("  [OK] 已内置解压 SPFlashToolV6.exe (V6.2124.00.000) -> $SpToolExe (已隐藏 Format All)") -ForegroundColor Green
    }
}

$GuideTxt = @"
====================================================================
 SoftBank Air 6 — OpenWrt (Linux 6.18.65 · Aurora · EN/JA/ZH · A/B OTA)
 SP Flash Tool V6.2124 (USB-A 口) 一步线刷说明
====================================================================
1. 首次线刷请先安装联发科 USB 驱动 (已装过可跳过):
   双击运行: $OutDir\1_Install_MTK_Driver.bat
   * 【Win11 必看提示】Win11 下必须关闭「Windows安全中心 > 设备安全 > 核心隔离详细信息 > 内存完整性」(关闭后重启电脑)，否则无法加载驱动！

2. 双击运行: $OutDir\2_Start_SPFlashToolV6.bat (切勿移回中文路径或含空格目录！)
   * 工具已自动预填好: $FlashXml
   * 模式默认选【Download Only】(已隐藏 Format All 保护本机 IMEI/MAC；内置最新 DA_BR.bin 支持自动无损对齐 GPT)
   * 点击左上角绿色【Download】按钮。

3. 进刷机模式三步手法:
   ① 同时拔掉 12V 电源线 和 背面 USB-A 线，静置 5 秒断残电！
   ② 插上电脑与 Air6 背面白色 USB-A 口的双公头刷机线；
   ③ 顶住底部 RESET 小孔插上 12V 电源 3 秒松开 -> 绿勾完成后，务必先拔掉 USB-A 线并断电 5 秒再单插 12V 电源！
      (如原机刷过 44 分区 39Wrt，请改选 Firmware Upgrade 再点 Download)

4. 通电约 10 秒电源灯亮红灯（启动中），首次初始化约 50-70 秒转绿灯并点亮状态/Wi-Fi 灯；
   访问 http://192.168.1.1 (用户名 root，密码留空直接登录，Wi-Fi: QWRT_MLO 密码 12345678)
====================================================================
"@
[IO.File]::WriteAllText((Join-Path $OutDir "README_必看SP线刷三步说明.txt"), $GuideTxt, [System.Text.Encoding]::UTF8)
Write-Host "`n$GuideTxt" -ForegroundColor Cyan

if (-not $NoOpen) {
    $SelectTarget = if (Test-Path (Join-Path $OutDir "2_Start_SPFlashToolV6.bat")) { Join-Path $OutDir "2_Start_SPFlashToolV6.bat" } else { $FlashXml }
    try { Start-Process explorer.exe -ArgumentList "/select,`"$SelectTarget`"" } catch {}
}
Write-Host ""
try { [void](Read-Host "按回车键关闭窗口") } catch {}
} catch {
    Write-Host ""
    Write-Host "====================================================================" -ForegroundColor Red
    Write-Host (" [失败] 生成 SP 线刷包过程中发生错误: " + $_.Exception.Message) -ForegroundColor Red
    Write-Host " 提示: 请勿在压缩包预览窗口中直接双击，先完整解压到本地文件夹再运行！" -ForegroundColor Yellow
    Write-Host "====================================================================" -ForegroundColor Red
    try { [void](Read-Host "按回车键关闭窗口") } catch {}
    exit 1
}
