#!/usr/bin/env python3
"""
SoftBank Air 6 — OpenWrt (Linux 6.18.65 · Aurora · EN/JA/ZH · 原生签名 V86.P56 全频段基带 · 在线 A/B OTA)
联发科官方 SP Flash Tool V6.2124 标准线刷包一键生成器 (对齐零报错体系)

特性:
  - 逐一校验全部 21 个双槽签名镜像与 DA_BR.bin (0c6a814e...) SHA-256；
  - 自动 4K 边界对齐 Slot B 基带/DSP 镜像，并交叉核验 scatter XML 全部可写分区大小；
  - 自动解包配套 SPFlashToolV6.exe (V6.2124.00.000) + Driver.exe，锁定隐藏 Format All 防误擦 IMEI；
  - 生成动态自适应路径的 2_Start_SPFlashToolV6.bat（无论解压到哪个纯英文盘符目录均自动预填 flash.xml）。
"""
from __future__ import annotations

import argparse
import hashlib
import os
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO_DIR))
import flash_qwrt as flash  # noqa: E402

EXPECTED_DA_SHA = "0c6a814ece13542bbdf84275c503a2c5277614c7e692e50ba031c260cc77fe11"
BOOT_A_SIZE = 33554432
BOOT_A_SHA = "935569bffafa6657420916019c3b6b079956c9f656bf9a284ba9cde70d194eb0"
BOOT_B_SIZE = 33554432
BOOT_B_SHA = "6327fd035316be19dd6522e9f2c1a2a8770fd3d733075df605eb28e221c135bf"
ROOTFS_SIZE = 88080384
ROOTFS_SHA = "6b164d299b202f38bc5386bd24008dfc17ca4f7de23cfadc27569e8094c3f0a6"
MD1IMG_B_SIZE = 83886080
MD1IMG_B_SHA = "da4ae1b67fadfcf3c420ad601181801695bc8fbf2fee895f03118a663595f46b"


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def choose_out_dir() -> Path:
    if os.name == "nt":
        for drv in [REPO_DIR.drive + "\\", "C:\\", "D:\\"]:
            if not drv or not Path(drv).exists():
                continue
            try:
                if shutil.disk_usage(drv).free >= 900 * 1048576:
                    cand = Path(drv) / "Air6_OpenWrt_SP_Flash"
                    cand.mkdir(parents=True, exist_ok=True)
                    return cand
            except OSError:
                continue
    return REPO_DIR / "SP_Flash_Package"


def build_smart_launcher_bat() -> str:
    return (
        "@echo off\r\n"
        "setlocal EnableDelayedExpansion\r\n"
        "set \"ROOT=%~dp0\"\r\n"
        "if \"%ROOT:~-1%\"==\"\\\" set \"ROOT=%ROOT:~0,-1%\"\r\n"
        "powershell -NoProfile -Command \"if ('%ROOT%' -match '[^\\x21-\\x7E]') { exit 2 }\" >nul 2>&1\r\n"
        "if errorlevel 2 (\r\n"
        "  echo ====================================================================\r\n"
        "  echo  [ERROR] Current folder path contains Chinese characters or spaces:\r\n"
        "  echo          %ROOT%\r\n"
        "  echo  SP Flash Tool V6 C++ XML loader fails on non-ASCII/space paths!\r\n"
        "  echo  Please move this entire folder to C:\\Air6_OpenWrt_SP_Flash and retry.\r\n"
        "  echo ====================================================================\r\n"
        "  pause\r\n"
        "  exit /b 1\r\n"
        ")\r\n"
        "set \"ROOT_FWD=%ROOT:\\=/%\"\r\n"
        "(\r\n"
        "  echo [RecentOpenFile]\r\n"
        "  echo flashxmlHistory=%ROOT_FWD%/download_agent/flash.xml\r\n"
        "  echo lastFlashXMLDir=%ROOT_FWD%/download_agent\r\n"
        ") > \"%ROOT%\\SPFlashTool\\history.ini\"\r\n"
        "start \"\" \"%ROOT%\\SPFlashTool\\SPFlashToolV6.exe\"\r\n"
    )


def build_guide_txt(out_dir: Path, flash_xml: Path) -> str:
    return (
        "====================================================================\n"
        " SoftBank Air 6 — OpenWrt (Linux 6.18.65 · Aurora · EN/JA/ZH · A/B OTA)\n"
        " SP Flash Tool V6.2124 (USB-A 口) 一步线刷说明\n"
        "====================================================================\n"
        "1. 首次线刷请先安装联发科 USB 驱动 (已装过可跳过):\n"
        "   双击运行: 1_Install_MTK_Driver.bat (即 SPFlashTool\\Driver.exe)\n"
        "   * 【Win11 必看提示】Win11 下必须关闭「Windows安全中心 > 设备安全 > 核心隔离详细信息 > 内存完整性」(关闭后重启电脑)，否则无法加载驱动！\n"
        "   * 若提示缺少 VCRUNTIME140.dll，双击 SPFlashTool\\VC_redist.x64.exe 安装即可。\n\n"
        "2. 双击运行: 2_Start_SPFlashToolV6.bat (切勿放在中文路径或含空格桌面目录！)\n"
        f"   * 启动器会自动定位并预填好: {flash_xml}\n"
        "     (若第一行 Download-XML 为空，点击右侧 choose 手动选一次 download_agent\\flash.xml)\n"
        "   * 模式默认选【Download Only】(已自动隐藏危险的 Format All，严禁点击顶栏 Format 页签，100% 保护本机 IMEI/5G校准/MAC！)\n"
        "   * 本包已内置最新 DA_BR.bin (0c6a814e...) 与修复版 scatter 分区表，Download Only 下即可自动无损同步 43/44 分区 GPT；若极少数机器弹窗提示 GPT layout change，下拉框改选【Firmware Upgrade】再点 Download 即可。\n"
        "   * 点击左上角绿色【Download】按钮。\n\n"
        "3. 关键进刷机模式三步手法 (防止电脑 USB 5V 倒灌进不去 BROM):\n"
        "   ① 同时拔掉 Air6 的 12V 电源线 和 背面 USB-A 线，静置 5 秒放空残电！\n"
        "   ② 将 USB-A 双公头刷机线插在电脑主板 USB 口与 Air6 背面白色 USB-A 口之间；\n"
        "   ③ 用取卡针顶住机身底部 RESET 小孔不松手 -> 插上 12V 电源 -> 默数 3 秒松开！\n\n"
        "4. 进度条走完弹出绿色对勾 Download Ok (√) 后:\n"
        "   务必先拔掉背面 USB-A 线并断电 5 秒，再单插 12V 电源开机：\n"
        "   - 指示灯时序    : 通电约 10 秒电源灯亮红灯（启动初始化中）-> 首次约 50-70 秒自动转绿灯并点亮状态/Wi-Fi 灯\n"
        "   - 管理后台 (默认 Aurora 主题): http://192.168.1.1 (用户名 root，密码留空直接登录)\n"
        "   - 界面语言      : 默认 auto 自动跟随浏览器 (完整支持 简体中文 / English / 日本語)\n"
        "   - 在线 A/B OTA  : 后台「系统 -> Air6 固件」一键检查并无损升级至备用槽位\n"
        "   - 默认 Wi-Fi    : QWRT_MLO / QWRT_5G / QWRT_2.4G (密码 12345678)\n"
        "   - 默认基带 (Slot B): 原生 RSA-2048 合法签名 V86.P56 迭代 9 (全频段 + n41 2496-2690MHz + 欧版 PA[15]/ETM[9] + CA-218，零内存注入开机直连)\n"
        "   - 备用兜底 (Slot A): 原厂签名 V109.P23 完整保留\n"
        "====================================================================\n"
    )


def verify_scatter_alignment(out_dir: Path, scatter_xml: Path) -> None:
    tree = ET.parse(scatter_xml)
    checked = 0
    for pnode in tree.findall(".//partition_index"):
        pname = (pnode.findtext("partition_name") or "").strip()
        fname = (pnode.findtext("file_name") or "").strip()
        is_dl = (pnode.findtext("is_download") or "").strip().lower() == "true"
        psize = int((pnode.findtext("partition_size") or "0").strip(), 0)
        if pname in ("nvdata", "nvcfg", "protect1", "protect2", "seccfg", "expdb"):
            assert not is_dl, f"CRITICAL SAFETY VIOLATION: {pname} MUST have is_download=false!"
        if not is_dl:
            continue
        fp = out_dir / fname
        assert fp.is_file(), f"Scatter references missing file: {fname} (partition {pname})"
        fsz = fp.stat().st_size
        assert fsz % 4096 == 0, f"SPFT alignment error: {fname} size {fsz} is NOT 4096-byte aligned!"
        if psize > 0:
            assert fsz <= psize, f"Partition overflow: {fname} ({fsz}) > {pname} partition_size ({psize})"
        checked += 1
    print(f"  [OK] Scatter XML cross-audit passed ({checked} downloadable images all 4K-aligned & within bounds; nvdata/nvcfg/IMEI PROTECTED)")


def main() -> None:
    ap = argparse.ArgumentParser(description="生成 SoftBank Air6 QWRT 6.18.65 Max SP Flash Tool V6.2124 标准线刷包")
    ap.add_argument("--out-dir", type=Path, help="输出目录 (务必使用纯英文无空格路径)")
    ap.add_argument("--no-open", action="store_true", help="完成后不自动弹窗打开目录")
    args = ap.parse_args()

    flash.print_banner()
    flash.verify_local_repo_checksums()

    out_dir = args.out_dir.resolve() if args.out_dir else choose_out_dir()
    da_dir = out_dir / "download_agent"
    out_dir.mkdir(parents=True, exist_ok=True)
    if any(out_dir.iterdir()):
        raise SystemExit(f"输出目录非空，请选择新的目录: {out_dir}")
    da_dir.mkdir()

    images = [
        ("misc.bin",          "images/misc.img.gz",            524288,        "d787764ffd29fff5dc0a6198daeab691014e43f4744fb5232dca37232170d7d4", False),
        ("mcf1.img",          "images/mcf1.img.gz",            8388608,       "7ef0bd825cd75de652c1a2362bad2354c48bed632924f0d731f8aff8e2e9e36e", False),
        ("mcf2.img",          "images/mcf2.img.gz",            8388608,       "9d35e93660f1976f21bd119a4475d0c199ec3506c54a125f00264e8a21047dd8", False),
        ("connsys_gnss.img",  "images/connsys_gnss.img.gz",    8388608,       "094021356d3d9691d183bfc4fd9fce9fe9a2a5a8876dae0cf02c4e2848c7ec92", False),
        ("md1img_a.img",      "images/md1img.img.gz",          83886080,      "434b0a1ebb729f7a0db84a92a1986c71a3a00587f2c1a8b75fa2d73e3a826caf", False),
        ("md1dsp_a.img",      "images/md1dsp.img.gz",          10485760,      "dcfd88be7b0c2a75cdaf8168f30ff50b4a8d13d63efe09d194f48136f2f5d1f7", False),
        ("md1img_b.img",      "images/md1img_b.img.gz",        MD1IMG_B_SIZE, MD1IMG_B_SHA, True),
        ("md1dsp_b.img",      "images/md1dsp_b.img.gz",        6507888,       "3fc795f2e76f3bd59b11ccef1ead005a74c8235be20f41a9c97557df7663427c", True),
        ("spmfw.img",         "images/spmfw.img.gz",           1048576,       "286ac061d308da493e50d3ed362cc6e362a90e5c595c6d5b7e12bc0de917a798", False),
        ("pi_img.img",        "images/pi_img.img.gz",          1048576,       "7f9b4b1ea6e5fa3b88f81eeae2a4a91a0e3887df38ea3af632c9f6b5599bbfec", False),
        ("dpm.img",           "images/dpm.img.gz",             1048576,       "c0886660869c93831c21ca8d77d26b7f68f0aa4a8f255157b9bfaa41075a8eec", False),
        ("medmcu.img",        "images/medmcu.img.gz",          1048576,       "954285d0cdca1c33b654713e313f10e83781d04c0b665a014012f65719c3d2db", False),
        ("sspm.img",          "images/sspm.img.gz",            1048576,       "05e658564d3a682843bec76ea827d5db4185dabcc43d96616ccdaf3090614e41", False),
        ("mcupm.img",         "images/mcupm.img.gz",           1048576,       "2c67a4cdcd30a3aa95eeff9fb2c2b1b563c36de4babfc5eda52f2a5f7399d378", False),
        ("lk.img",            "images/lk.img.gz",              1048576,       "ae3fd4b9dd1b9eaa2860ca9d685d0b3b7138e60fda70a9776ea34622b5de3210", False),
        ("tee.img",           "images/tee.img.gz",             1048576,       "c32c04c509bb5f601f1ec35006fb848dcbc42d821d994938baaf722dbb4eb0b2", False),
        ("boot_a.img",        "images/boot_a.img.gz",          BOOT_A_SIZE,   BOOT_A_SHA, False),
        ("boot_b.img",        "images/boot_b.img.gz",          BOOT_B_SIZE,   BOOT_B_SHA, False),
        ("rootfs.img",        "images/rootfs.img.gz",          ROOTFS_SIZE,   ROOTFS_SHA, False),
        ("qraw.img",          "images/qraw.img.gz",            3145728,       "bcb0495b56d1cb623a08cb7cff26b6ccf5010869567fbbd16000be1b1a2be239", False),
        ("userdata_init.img", "tools/spft/userdata_init.img.gz", 16777216,    "378348087a4325f837a042520da18f464ea4720ac0fc4d95b43412ff78a751b4", False),
    ]

    print(f"\n[1/3] 正在解压并校验双槽签名镜像 (含迭代 9 原生 V86.P56 基带) -> {out_dir} ...")
    for dst_name, rel_gz, exp_sz, exp_sha, pad4k in images:
        dst_p = out_dir / dst_name
        flash.extract_gzip_or_parts(rel_gz, dst_p)
        actual_sz = dst_p.stat().st_size
        actual_sha = sha256_file(dst_p)
        if actual_sz != exp_sz or actual_sha != exp_sha:
            raise RuntimeError(f"{dst_name} 校验失败！size={actual_sz}/{exp_sz} sha={actual_sha}/{exp_sha}")
        if pad4k and (actual_sz % 4096 != 0):
            with dst_p.open("ab") as f:
                f.write(b"\x00" * (4096 - (actual_sz % 4096)))
        print(f"  [OK] {dst_name:18s} ({dst_p.stat().st_size / 1048576:6.2f} MiB | 4K-aligned)")

    print("\n[2/3] 正在部署最新 DA_BR.bin (0c6a814e...) 与修复版 Scatter XML ...")
    shutil.copy2(REPO_DIR / "tools" / "brom" / "DA_BR_patched.bin", da_dir / "DA_BR.bin")
    if sha256_file(da_dir / "DA_BR.bin") != EXPECTED_DA_SHA:
        raise RuntimeError("DA_BR.bin SHA-256 校验失败！")
    shutil.copy2(REPO_DIR / "tools" / "brom" / "preloader.bin", out_dir / "preloader.bin")
    shutil.copy2(REPO_DIR / "tools" / "spft" / "flash.xml", da_dir / "flash.xml")
    shutil.copy2(REPO_DIR / "tools" / "spft" / "flash.xsd", da_dir / "flash.xsd")
    scatter_out = out_dir / "MT6990_AirOS_scatter.xml"
    shutil.copy2(REPO_DIR / "tools" / "spft" / "MT6990_AirOS_scatter.xml", scatter_out)
    verify_scatter_alignment(out_dir, scatter_out)

    print("\n[3/3] 正在解包配套 SPFlashToolV6.exe (V6.2124.00.000) 并固化防误擦配置 ...")
    flash_xml = da_dir / "flash.xml"
    sp_zip = REPO_DIR / "SPFlashTool.zip"
    if not sp_zip.exists():
        # Auto-fetch SPFlashTool.zip from GitHub Releases (with mirror fallback) if not bundled locally
        import urllib.request
        cache_zip = Path.home() / ".air6-tools" / "SPFlashTool.zip"
        cache_zip.parent.mkdir(parents=True, exist_ok=True)
        if cache_zip.exists() and cache_zip.stat().st_size > 30_000_000:
            sp_zip = cache_zip
        else:
            for url in [
                "https://github.com/Angrtoy/openwrt/releases/latest/download/SPFlashTool.zip",
                "https://ghfast.top/https://github.com/Angrtoy/openwrt/releases/latest/download/SPFlashTool.zip",
                "https://gh-proxy.com/https://github.com/Angrtoy/openwrt/releases/latest/download/SPFlashTool.zip",
            ]:
                try:
                    print(f"  -> 正在下载 SPFlashTool.zip ({url}) ...")
                    urllib.request.urlretrieve(url, cache_zip)
                    if cache_zip.exists() and cache_zip.stat().st_size > 30_000_000:
                        sp_zip = cache_zip
                        break
                except Exception:
                    cache_zip.unlink(missing_ok=True)
    if sp_zip.exists():
        sp_dir = out_dir / "SPFlashTool"
        sp_dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(sp_zip, "r") as zf:
            zf.extractall(sp_dir)
        opt_ini = sp_dir / "option.ini"
        if opt_ini.exists():
            txt = opt_ini.read_text(encoding="ascii", errors="ignore")
            txt = (
                txt.replace("Format_All_Download=true", "Format_All_Download=false")
                .replace("Firmware_Upgrade=false", "Firmware_Upgrade=true")
                .replace("Update=true", "Update=false")
            )
            opt_ini.write_text(txt, encoding="ascii")
        fxml_fwd = str(flash_xml).replace("\\", "/")
        dadir_fwd = str(da_dir).replace("\\", "/")
        (sp_dir / "history.ini").write_text(
            f"[RecentOpenFile]\r\nflashxmlHistory={fxml_fwd}\r\nlastFlashXMLDir={dadir_fwd}\r\n",
            encoding="ascii",
        )
        (out_dir / "1_Install_MTK_Driver.bat").write_text(
            "@echo off\r\nstart \"\" \"%~dp0SPFlashTool\\Driver.exe\"\r\n",
            encoding="ascii",
        )
        (out_dir / "2_Start_SPFlashToolV6.bat").write_text(build_smart_launcher_bat(), encoding="ascii")
        print(f"  [OK] SPFlashToolV6.exe  (V6.2124.00.000 已解包至 {sp_dir}，已隐藏 Format All)")

    (out_dir / "README_必看SP线刷三步说明.txt").write_text(build_guide_txt(out_dir, flash_xml), encoding="utf-8")
    if (REPO_DIR / "README.md").exists():
        shutil.copy2(REPO_DIR / "README.md", out_dir / "SP刷机教程_README.md")

    sha_lines = []
    for p in sorted(out_dir.rglob("*")):
        if p.is_file() and p.name != "SHA256SUMS.txt":
            rel = p.relative_to(out_dir).as_posix()
            sha_lines.append(f"{sha256_file(p)}  {rel}")
    (out_dir / "SHA256SUMS.txt").write_text("\n".join(sha_lines) + "\n", encoding="utf-8")

    print("\n==========================================================================")
    print(" [完成] SoftBank Air 6 OpenWrt (Linux 6.18.65 · Aurora · A/B OTA) SP 线刷包已就绪！")
    print(f"  - 输出目录    : {out_dir}")
    print(f"  - 引导配置    : {flash_xml}")
    print(f"  - 启动工具    : {out_dir / '2_Start_SPFlashToolV6.bat'}")
    print("==========================================================================")
    if os.name == "nt" and not args.no_open:
        sel = out_dir / "2_Start_SPFlashToolV6.bat" if (out_dir / "2_Start_SPFlashToolV6.bat").exists() else flash_xml
        subprocess.Popen(["explorer.exe", f"/select,{sel}"])


if __name__ == "__main__":
    main()
