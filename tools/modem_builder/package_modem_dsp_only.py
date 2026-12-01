#!/usr/bin/env python3
"""
SoftBank Air 6 (MT6990 / T830) — Standalone Native V86.P56 Modem + DSP Packager & Verifier

Builds `release_out/Air6_V86.P56_Modem_DSP_Only_<tag>.zip` containing:
  - Iteration 9 native RSA-2048 signed md1img_v86p56.img (80 MiB, 4K-aligned)
  - Matching V86.P56 md1dsp_v86p56.img (6,508,544 B, 4K-aligned)
  - Dedicated MT6990_Air6_Modem_Only_scatter.xml (ONLY md1img_a/b & md1dsp_a/b enabled;
    ALL other partitions including boot/rootfs/misc/nvdata/nvcfg/nvram/preloader strictly disabled)
  - Latest DA_BR.bin (0c6a814e...) + preloader.bin + SPFlashToolV6.exe (locked to Download Only!)
  - Safe SSH flasher (flash_modem_only.sh) + standalone NVRAM/SIMLock unlock script + NVRAM seeds
  - Full automated 6-point cryptographic, alignment, scatter, option.ini, and ZIP CRC verification
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import shutil
import sys
import tempfile
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
REPO_DIR = SCRIPT_DIR.parent.parent
SIGNING_DIR = REPO_DIR / "tools" / "signing"
sys.path.insert(0, str(SIGNING_DIR))

import verify_modem as vm  # noqa: E402

EXPECTED_DA_SHA = "0c6a814ece13542bbdf84275c503a2c5277614c7e692e50ba031c260cc77fe11"
EXPECTED_MD1_SIZE = 83886080
EXPECTED_MD1_SHA = "da4ae1b67fadfcf3c420ad601181801695bc8fbf2fee895f03118a663595f46b"
EXPECTED_DSP_RAW_SIZE = 6507888
EXPECTED_DSP_PAD_SIZE = 6508544
EXPECTED_DSP_RAW_SHA = "3fc795f2e76f3bd59b11ccef1ead005a74c8235be20f41a9c97557df7663427c"
MODEM_PARTITIONS = {"md1img_a", "md1dsp_a", "md1img_b", "md1dsp_b"}


def sha256_path(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for c in iter(lambda: f.read(1048576), b""):
            h.update(c)
    return h.hexdigest().lower()


def build_modem_only_scatter(src_scatter: Path, dst_scatter: Path) -> None:
    tree = ET.parse(src_scatter)
    root = tree.getroot()
    enabled = set()
    for pnode in root.findall(".//partition_index"):
        pname = (pnode.findtext("partition_name") or "").strip()
        fn_el = pnode.find("file_name")
        dl_el = pnode.find("is_download")
        up_el = pnode.find("is_upgradable")
        if pname in ("md1img_a", "md1img_b"):
            fn_el.text = "md1img_v86p56.img"
            dl_el.text = "true"
            if up_el is not None:
                up_el.text = "true"
            enabled.add(pname)
        elif pname in ("md1dsp_a", "md1dsp_b"):
            fn_el.text = "md1dsp_v86p56.img"
            dl_el.text = "true"
            if up_el is not None:
                up_el.text = "true"
            enabled.add(pname)
        elif pname in ("preloader", "preloader_backup"):
            fn_el.text = "preloader.bin"
            dl_el.text = "false"
            if up_el is not None:
                up_el.text = "false"
        else:
            fn_el.text = "NONE"
            dl_el.text = "false"
            if up_el is not None:
                up_el.text = "false"
    assert enabled == MODEM_PARTITIONS, f"Scatter missing modem partitions: {enabled}"
    ET.indent(tree, space="  ")
    tree.write(dst_scatter, encoding="utf-8", xml_declaration=True)


def build_flash_xml(version: str) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8" ?>\n'
        "<flash-mode>\n"
        "    <version>1.0</version>\n"
        "    <project>evb6990_cpe_mt7990_emmc</project>\n"
        "    <dagent>DA_BR.bin</dagent>\n"
        "    <scatter>../MT6990_Air6_Modem_Only_scatter.xml</scatter>\n"
        "    <contact>https://github.com/Angrtoy/openwrt</contact>\n"
        f"    <build_version>Air6_V86.P56_Native_Modem_DSP_Only_{version}</build_version>\n"
        "</flash-mode>\n"
    )


def build_launcher_bat() -> str:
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
        "  echo  SP Flash Tool V6 fails on non-ASCII or space paths!\r\n"
        "  echo  Please extract this folder to C:\\Air6_Modem_DSP_Only and retry.\r\n"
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


def build_guide_txt(tag: str) -> str:
    return (
        "====================================================================\n"
        f" SoftBank Air 6 — 独立原生签名 5G 基带 + DSP 单刷包 ({tag})\n"
        " Iteration 9 V86.P56 (6 LTE + 8 NR 全频段 + n41 2496-2690MHz + CA-218)\n"
        "====================================================================\n"
        "【特点与安全保证】\n"
        "  - 仅刷写 md1img + md1dsp，绝不覆盖 boot / rootfs / 用户数据 / nvdata / IMEI / RF 校准！\n"
        "  - md1img_v86p56.img 与 md1dsp_v86p56.img 均已通过 OpenSSL RSA-2048-PSS 验签及 4K 对齐。\n"
        "  - 配套 SP Flash Tool V6.2124 已锁定隐藏 Format All 与 Firmware Upgrade，仅保留 Download Only。\n\n"
        "--------------------------------------------------------------------\n"
        "方式一：SP Flash Tool V6 线刷（适合任何系统 / 原厂锁 BL 机）\n"
        "--------------------------------------------------------------------\n"
        "1. 将本压缩包解压到纯英文无空格路径（例如 C:\\Air6_Modem_DSP_Only）。\n"
        "2. 首次刷机双击 1_Install_MTK_Driver.bat 安装 MTK 驱动（Win11 需先关闭核心隔离->内存完整性并重启）。\n"
        "3. 双击 2_Start_SPFlashToolV6.bat 启动工具：\n"
        "   - 已自动加载 download_agent\\flash.xml，列表中仅勾选 md1img_a / md1dsp_a / md1img_b / md1dsp_b 共 4 项；\n"
        "   - 默认双槽同步更新（无论你当前在 A 槽还是 B 槽开机均立即生效）；若只想刷 B 槽保留原厂 A 槽，取消勾选 md1img_a 与 md1dsp_a 即可；\n"
        "   - 点击左上角绿色【Download】。\n"
        "4. Air 6 拔掉 12V 电源与 USB 线静置 5 秒 -> 接好电脑与背面白色 USB-A 口 -> 顶住底部 RESET 小孔插电 3 秒松开 -> 出现绿色 Download Ok 后拔 USB 重插电开机。\n\n"
        "--------------------------------------------------------------------\n"
        "方式二：已有 SSH 权限的 OpenWrt / AirOS 路由器直接刷入（免拆免线）\n"
        "--------------------------------------------------------------------\n"
        "将 md1img_v86p56.img、md1dsp_v86p56.img、flash_modem_only.sh（以及可选的 unlock_air6_nvram.sh + nvram/）上传到路由器 /tmp/modem/：\n"
        "  cd /tmp/modem\n"
        "  sh flash_modem_only.sh --dry-run        # 先校验分区表和 SHA-256（不写入）\n"
        "  sh flash_modem_only.sh                  # 刷入当前运行槽位并做 eMMC 回读校验\n"
        "  sh flash_modem_only.sh --slot both      # 或同时刷入 A + B 双槽\n"
        "  # 如果你跑的不是 Angrtoy/openwrt 固件（如原厂/第三方系统），需附带解锁卡槽/网锁/NVRAM：\n"
        "  sh flash_modem_only.sh --unlock-nvram\n"
        "  reboot\n"
        "====================================================================\n"
    )


def verify_staged_package(stage: Path, orig_scatter: Path) -> None:
    print("-> [Verify 1/6] Cryptographic RSA-2048-PSS + MKIMG verification via verify_modem.py ...")
    md1_p = stage / "md1img_v86p56.img"
    dsp_p = stage / "md1dsp_v86p56.img"
    rep_md1 = vm.verify_image(md1_p, reference_path=REPO_DIR / "images/md1img_b.img.gz")
    rep_dsp = vm.verify_image(dsp_p, reference_path=REPO_DIR / "images/md1dsp_b.img.gz")
    assert rep_md1["all_valid"] and rep_dsp["all_valid"]
    assert md1_p.stat().st_size == EXPECTED_MD1_SIZE and sha256_path(md1_p) == EXPECTED_MD1_SHA
    assert dsp_p.stat().st_size == EXPECTED_DSP_PAD_SIZE
    dsp_bytes = dsp_p.read_bytes()
    assert hashlib.sha256(dsp_bytes[:EXPECTED_DSP_RAW_SIZE]).hexdigest() == EXPECTED_DSP_RAW_SHA
    assert not any(dsp_bytes[EXPECTED_DSP_RAW_SIZE:]), "Non-zero bytes in 4K DSP pad tail!"
    print(f"   [OK] md1img_v86p56.img ({EXPECTED_MD1_SIZE:,} B | sha256={EXPECTED_MD1_SHA[:16]}... | RSA-PSS VALID)")
    print(f"   [OK] md1dsp_v86p56.img ({EXPECTED_DSP_PAD_SIZE:,} B | raw={EXPECTED_DSP_RAW_SHA[:16]}... | 4K-aligned | RSA-PSS VALID)")

    print("-> [Verify 2/6] Verifying DA_BR.bin & flash.xml references ...")
    da_dir = stage / "download_agent"
    assert sha256_path(da_dir / "DA_BR.bin") == EXPECTED_DA_SHA
    fxml = ET.parse(da_dir / "flash.xml").getroot()
    dagent_rel = (fxml.findtext("dagent") or "").strip()
    scatter_rel = (fxml.findtext("scatter") or "").strip()
    assert (da_dir / dagent_rel).is_file()
    scatter_p = (da_dir / scatter_rel).resolve()
    assert scatter_p == (stage / "MT6990_Air6_Modem_Only_scatter.xml").resolve()
    print("   [OK] DA_BR.bin SHA-256 & flash.xml paths valid")

    print("-> [Verify 3/6] Cross-auditing scatter XML against original MT6990 partition offsets & safety ...")
    orig_map = {}
    for pnode in ET.parse(orig_scatter).getroot().findall(".//partition_index"):
        orig_map[(pnode.findtext("partition_name") or "").strip()] = (
            (pnode.findtext("linear_start_addr") or "").strip(),
            (pnode.findtext("partition_size") or "").strip(),
        )
    new_tree = ET.parse(scatter_p)
    dl_parts = set()
    for pnode in new_tree.getroot().findall(".//partition_index"):
        pname = (pnode.findtext("partition_name") or "").strip()
        fname = (pnode.findtext("file_name") or "").strip()
        is_dl = (pnode.findtext("is_download") or "").strip().lower() == "true"
        laddr = (pnode.findtext("linear_start_addr") or "").strip()
        psize_s = (pnode.findtext("partition_size") or "").strip()
        assert orig_map[pname] == (laddr, psize_s), f"Partition geometry changed for {pname}!"
        if is_dl:
            dl_parts.add(pname)
            fp = stage / fname
            assert fp.is_file(), f"Missing downloadable image {fname}"
            fsz = fp.stat().st_size
            assert fsz % 4096 == 0, f"{fname} not 4K-aligned!"
            assert fsz <= int(psize_s, 0), f"{fname} overflows {pname}!"
        else:
            if pname in ("preloader", "preloader_backup"):
                assert fname == "preloader.bin" and (stage / "preloader.bin").is_file()
            else:
                assert fname == "NONE", f"Disabled partition {pname} still references {fname}!"
    assert dl_parts == MODEM_PARTITIONS, f"Unexpected downloadable partitions: {dl_parts}"
    print(f"   [OK] Scatter XML 100% geometry-matched; ONLY {sorted(dl_parts)} enabled; all other 43 partitions locked off")

    print("-> [Verify 4/6] Checking SPFlashTool option.ini Download-Only lock ...")
    opt = (stage / "SPFlashTool/option.ini").read_text(encoding="ascii")
    assert "Format_All_Download=false" in opt
    assert "Firmware_Upgrade=false" in opt
    assert "Download_Only=true" in opt
    assert (stage / "SPFlashTool/SPFlashToolV6.exe").is_file()
    print("   [OK] SPFlashToolV6.exe locked to Download_Only=true (Format All & Firmware Upgrade disabled)")


def main() -> None:
    ap = argparse.ArgumentParser(description="Build & verify standalone SoftBank Air 6 Modem+DSP-Only package")
    ap.add_argument("--version", default="26.12.01")
    ap.add_argument("--spft-zip", type=Path, required=True, help="Path to SPFlashTool.zip (V6.2124)")
    ap.add_argument("--out-zip", type=Path, help="Output ZIP path")
    args = ap.parse_args()

    tag = f"v{args.version}"
    root_name = f"Air6_V86.P56_Modem_DSP_Only_{tag}"
    out_zip = args.out_zip or (REPO_DIR / "release_out" / f"{root_name}.zip")
    out_zip.parent.mkdir(parents=True, exist_ok=True)
    orig_scatter = REPO_DIR / "tools/spft/MT6990_AirOS_scatter.xml"

    with tempfile.TemporaryDirectory(prefix="air6-modem-dsp-only-") as td:
        stage = Path(td) / root_name
        da_dir = stage / "download_agent"
        nv_dir = stage / "nvram"
        sp_dir = stage / "SPFlashTool"
        for d in (stage, da_dir, nv_dir, sp_dir):
            d.mkdir(parents=True, exist_ok=True)

        # 1. Extract & 4K-align md1img_b + md1dsp_b
        with gzip.open(REPO_DIR / "images/md1img_b.img.gz", "rb") as fin, (stage / "md1img_v86p56.img").open("wb") as fout:
            shutil.copyfileobj(fin, fout, 1048576)
        with gzip.open(REPO_DIR / "images/md1dsp_b.img.gz", "rb") as fin:
            dsp_raw = fin.read()
        assert len(dsp_raw) == EXPECTED_DSP_RAW_SIZE
        dsp_pad = dsp_raw + b"\x00" * ((-len(dsp_raw)) % 4096)
        (stage / "md1dsp_v86p56.img").write_bytes(dsp_pad)

        # 2. Deploy DA_BR.bin, preloader.bin, flash.xsd, flash.xml & Modem-Only Scatter XML
        shutil.copy2(REPO_DIR / "tools/brom/DA_BR_patched.bin", da_dir / "DA_BR.bin")
        shutil.copy2(REPO_DIR / "tools/brom/preloader.bin", stage / "preloader.bin")
        shutil.copy2(REPO_DIR / "tools/spft/flash.xsd", da_dir / "flash.xsd")
        (da_dir / "flash.xml").write_text(build_flash_xml(tag), encoding="utf-8")
        build_modem_only_scatter(orig_scatter, stage / "MT6990_Air6_Modem_Only_scatter.xml")

        # 3. Unpack SPFlashTool.zip and lock to Download_Only ONLY
        with zipfile.ZipFile(args.spft_zip, "r") as zf:
            zf.extractall(sp_dir)
        opt_p = sp_dir / "option.ini"
        opt_txt = opt_p.read_text(encoding="ascii", errors="ignore")
        opt_txt = (
            opt_txt.replace("Format_All_Download=true", "Format_All_Download=false")
            .replace("Firmware_Upgrade=true", "Firmware_Upgrade=false")
            .replace("Update=true", "Update=false")
        )
        opt_p.write_text(opt_txt, encoding="ascii")
        (stage / "1_Install_MTK_Driver.bat").write_text("@echo off\r\nstart \"\" \"%~dp0SPFlashTool\\Driver.exe\"\r\n", encoding="ascii")
        (stage / "2_Start_SPFlashToolV6.bat").write_text(build_launcher_bat(), encoding="ascii")

        # 4. Copy SSH flasher, standalone NVRAM unlock script & NVRAM seeds
        shutil.copy2(SCRIPT_DIR / "flash_modem_only.sh", stage / "flash_modem_only.sh")
        shutil.copy2(SCRIPT_DIR / "unlock_air6_nvram.sh", stage / "unlock_air6_nvram.sh")
        shutil.copy2(REPO_DIR / "nvdata_patch/NL06_001_patched", nv_dir / "NL06_001_patched")
        shutil.copy2(REPO_DIR / "nvdata_patch/NLCA_001_2cc", nv_dir / "NLCA_001_2cc")
        (stage / "README_必看单刷基带DSP说明.txt").write_text(build_guide_txt(tag), encoding="utf-8")

        # 5. Run automated pre-zip 4-point verification
        verify_staged_package(stage, orig_scatter)

        # 6. Write inner SHA256SUMS.txt & build ZIP + CRC test
        sha_lines = []
        for p in sorted(stage.rglob("*")):
            if p.is_file() and p.name != "SHA256SUMS.txt":
                sha_lines.append(f"{sha256_path(p)}  {p.relative_to(stage).as_posix()}")
        (stage / "SHA256SUMS.txt").write_text("\n".join(sha_lines) + "\n", encoding="utf-8")

        print("-> [Verify 5/6] Packing ZIP & verifying full archive CRC integrity ...")
        with zipfile.ZipFile(out_zip, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for p in sorted(stage.rglob("*")):
                if p.is_file():
                    zf.write(p, arcname=f"{root_name}/" + p.relative_to(stage).as_posix())
        with zipfile.ZipFile(out_zip, "r") as zc:
            assert zc.testzip() is None
            names = set(zc.namelist())
            assert f"{root_name}/md1img_v86p56.img" in names
            assert f"{root_name}/md1dsp_v86p56.img" in names
            assert f"{root_name}/MT6990_Air6_Modem_Only_scatter.xml" in names
            assert f"{root_name}/SPFlashTool/SPFlashToolV6.exe" in names
            assert f"{root_name}/flash_modem_only.sh" in names

        print(f"-> [Verify 6/6] Package ready: {out_zip} ({out_zip.stat().st_size / 1048576:.2f} MiB | sha256={sha256_path(out_zip)})")


if __name__ == "__main__":
    main()
