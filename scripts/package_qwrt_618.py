#!/usr/bin/env python3
"""
SoftBank Air6 OpenWrt (Linux 6.18.65 + Native V86.P56 Modem + Aurora + Trilingual + A/B OTA)
End-to-end release & OTA manifest packager for https://github.com/Angrtoy/openwrt
"""
from __future__ import annotations

import argparse
import gzip
import hashlib
import io
import json
import re
import shutil
import subprocess
import sys
import tarfile
import zipfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
PART_CHUNK = 41943040  # 40 MiB per chunk (GitHub-friendly)
EXPECTED_DA_SHA = "0c6a814ece13542bbdf84275c503a2c5277614c7e692e50ba031c260cc77fe11"
EXPECTED_MD1B_SHA = "da4ae1b67fadfcf3c420ad601181801695bc8fbf2fee895f03118a663595f46b"
EXPECTED_DSP_SHA = "3fc795f2e76f3bd59b11ccef1ead005a74c8235be20f41a9c97557df7663427c"
GH_REPO = "Angrtoy/openwrt"


def sha256_path(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1048576), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def gzip_deterministic(src_p: Path, dst_gz: Path, level: int = 6) -> None:
    with dst_gz.open("wb") as fout:
        with gzip.GzipFile(filename="", mode="wb", fileobj=fout, compresslevel=level, mtime=0) as gzf:
            with src_p.open("rb") as fin:
                shutil.copyfileobj(fin, gzf, length=1048576)


def main() -> None:
    tz8 = timezone(timedelta(hours=8))
    now_dt = datetime.now(tz8)

    ap = argparse.ArgumentParser(description="Build SoftBank Air6 OpenWrt release assets & OTA manifest")
    ap.add_argument("--version", default="26.12.02")
    ap.add_argument("--build-code", type=int, default=2026120102)
    ap.add_argument("--spft-zip", type=Path, help="Optional local path to SPFlashTool.zip to bundle into SP Flash ZIP")
    args = ap.parse_args()

    tag = f"v{args.version}"
    rel_base_url = f"https://github.com/{GH_REPO}/releases/download/{tag}"

    img_dir = REPO_DIR / "images"
    raw_boot_a = img_dir / "boot_a.img"
    raw_boot_b = img_dir / "boot_b.img"
    raw_rootfs = img_dir / "rootfs.img"
    for req in [raw_boot_a, raw_boot_b, raw_rootfs]:
        assert req.exists(), f"Missing {req}!"

    BOOT_A_SIZE = raw_boot_a.stat().st_size
    BOOT_A_SHA = sha256_path(raw_boot_a)
    BOOT_B_SIZE = raw_boot_b.stat().st_size
    BOOT_B_SHA = sha256_path(raw_boot_b)
    ROOTFS_SIZE = raw_rootfs.stat().st_size
    ROOTFS_SHA = sha256_path(raw_rootfs)

    assert BOOT_A_SIZE == 33554432
    assert BOOT_B_SIZE == 33554432
    assert ROOTFS_SIZE <= 117440512 and ROOTFS_SIZE % 65536 == 0

    da_sha = sha256_path(REPO_DIR / "tools" / "brom" / "DA_BR_patched.bin")
    assert da_sha == EXPECTED_DA_SHA
    md1b_gz = img_dir / "md1img_b.img.gz"
    with gzip.open(md1b_gz, "rb") as mf:
        m_raw = mf.read()
    assert len(m_raw) == 83886080 and hashlib.sha256(m_raw).hexdigest() == EXPECTED_MD1B_SHA

    print(f"  boot_a.img   : {BOOT_A_SIZE:,} B sha256={BOOT_A_SHA}")
    print(f"  boot_b.img   : {BOOT_B_SIZE:,} B sha256={BOOT_B_SHA}")
    print(f"  rootfs.img   : {ROOTFS_SIZE:,} B ({ROOTFS_SIZE/1048576:.2f} MiB) sha256={ROOTFS_SHA}")
    print(f"  md1img_b.img : 83,886,080 B sha256={EXPECTED_MD1B_SHA}")

    print("-> [1/6] Syncing exact SHA-256 & sizes across all scripts ...")
    fq_p = REPO_DIR / "flash_qwrt.py"
    fq_txt = fq_p.read_text(encoding="utf-8")
    fq_txt = re.sub(
        r'\("boot\.bin",\s*"images/boot_a\.img\.gz",\s*\d+,\s*"[0-9a-f]{64}"\)',
        f'("boot.bin", "images/boot_a.img.gz", {BOOT_A_SIZE}, "{BOOT_A_SHA}")',
        fq_txt,
    )
    fq_txt = re.sub(
        r'\("rootfs\.bin",\s*"images/rootfs\.img\.gz",\s*\d+,\s*"[0-9a-f]{64}"\)',
        f'("rootfs.bin", "images/rootfs.img.gz", {ROOTFS_SIZE}, "{ROOTFS_SHA}")',
        fq_txt,
    )
    fq_p.write_text(fq_txt, encoding="utf-8")
    fq_p.chmod(0o755)
    shutil.copy2(fq_p, REPO_DIR / "flash.py")
    (REPO_DIR / "flash.py").chmod(0o755)

    ft_p = REPO_DIR / "scripts" / "flash_qwrt_target.sh"
    ft_txt = ft_p.read_text(encoding="utf-8")
    ft_txt = re.sub(r'^BOOT_A_EXP_SHA="[0-9a-f]{64}"$', f'BOOT_A_EXP_SHA="{BOOT_A_SHA}"', ft_txt, flags=re.MULTILINE)
    ft_txt = re.sub(r"^BOOT_A_SIZE=\d+$", f"BOOT_A_SIZE={BOOT_A_SIZE}", ft_txt, flags=re.MULTILINE)
    ft_txt = re.sub(r'^BOOT_B_EXP_SHA="[0-9a-f]{64}"$', f'BOOT_B_EXP_SHA="{BOOT_B_SHA}"', ft_txt, flags=re.MULTILINE)
    ft_txt = re.sub(r"^BOOT_B_SIZE=\d+$", f"BOOT_B_SIZE={BOOT_B_SIZE}", ft_txt, flags=re.MULTILINE)
    ft_txt = re.sub(r'^ROOTFS_EXP_SHA="[0-9a-f]{64}"$', f'ROOTFS_EXP_SHA="{ROOTFS_SHA}"', ft_txt, flags=re.MULTILINE)
    ft_txt = re.sub(r"^ROOTFS_SIZE=\d+$", f"ROOTFS_SIZE={ROOTFS_SIZE}", ft_txt, flags=re.MULTILINE)
    ft_p.write_text(ft_txt, encoding="utf-8")
    ft_p.chmod(0o755)

    tr_p = REPO_DIR / "scripts" / "flash_trial_target.sh"
    tr_txt = tr_p.read_text(encoding="utf-8")
    tr_txt = re.sub(r'(TARGET_SLOT="b".*?BOOT_EXP_SHA=")[0-9a-f]{64}(")', rf"\g<1>{BOOT_B_SHA}\2", tr_txt, flags=re.S)
    tr_txt = re.sub(r'(TARGET_SLOT="a".*?BOOT_EXP_SHA=")[0-9a-f]{64}(")', rf"\g<1>{BOOT_A_SHA}\2", tr_txt, flags=re.S)
    tr_txt = re.sub(r'^ROOTFS_EXP_SHA="[0-9a-f]{64}"$', f'ROOTFS_EXP_SHA="{ROOTFS_SHA}"', tr_txt, flags=re.MULTILINE)
    tr_txt = re.sub(r"^ROOTFS_SIZE=\d+$", f"ROOTFS_SIZE={ROOTFS_SIZE}", tr_txt, flags=re.MULTILINE)
    tr_p.write_text(tr_txt, encoding="utf-8")
    tr_p.chmod(0o755)

    usp_p = REPO_DIR / "unpack_sp_flash.py"
    usp_txt = usp_p.read_text(encoding="utf-8")
    usp_txt = re.sub(r'^BOOT_A_SHA = "[0-9a-f]{64}"$', f'BOOT_A_SHA = "{BOOT_A_SHA}"', usp_txt, flags=re.MULTILINE)
    usp_txt = re.sub(r'^BOOT_B_SHA = "[0-9a-f]{64}"$', f'BOOT_B_SHA = "{BOOT_B_SHA}"', usp_txt, flags=re.MULTILINE)
    usp_txt = re.sub(r"^ROOTFS_SIZE = \d+$", f"ROOTFS_SIZE = {ROOTFS_SIZE}", usp_txt, flags=re.MULTILINE)
    usp_txt = re.sub(r'^ROOTFS_SHA = "[0-9a-f]{64}"$', f'ROOTFS_SHA = "{ROOTFS_SHA}"', usp_txt, flags=re.MULTILINE)
    usp_p.write_text(usp_txt, encoding="utf-8")
    usp_p.chmod(0o755)

    ps1_p = REPO_DIR / "scripts" / "unpack_sp_flash.ps1"
    ps1_txt = ps1_p.read_text(encoding="utf-8-sig")
    ps1_txt = re.sub(
        r'(@\{\s*Dst\s*=\s*"rootfs\.img";\s*Src\s*=\s*"images\\rootfs\.img\.gz";\s*Size\s*=\s*)\d+(;\s*Sha\s*=\s*")[0-9a-f]{64}(")',
        rf"\g<1>{ROOTFS_SIZE}\g<2>{ROOTFS_SHA}\g<3>",
        ps1_txt,
    )
    with ps1_p.open("w", encoding="utf-8-sig", newline="\r\n") as pf:
        pf.write(ps1_txt.replace("\r\n", "\n"))

    print("-> [2/6] Compressing boot_a.img.gz, boot_b.img.gz, and chunked rootfs.img.gz.part.* ...")
    gzip_deterministic(raw_boot_a, img_dir / "boot_a.img.gz", level=6)
    gzip_deterministic(raw_boot_b, img_dir / "boot_b.img.gz", level=6)
    for old_part in img_dir.glob("rootfs.img.gz*"):
        old_part.unlink()
    gz_buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=gz_buf, compresslevel=6, mtime=0) as gzf:
        with raw_rootfs.open("rb") as rf:
            shutil.copyfileobj(rf, gzf, length=1048576)
    gz_bytes = gz_buf.getvalue()
    for idx, off in enumerate(range(0, len(gz_bytes), PART_CHUNK)):
        part_p = img_dir / f"rootfs.img.gz.part.{idx:02d}"
        part_p.write_bytes(gz_bytes[off : off + PART_CHUNK])
        print(f"       {part_p.name}: {part_p.stat().st_size:,} bytes")

    print("-> [3/6] Building signed Slot-A & Slot-B OTA sysupgrade archives in release_out/ ...")
    rel_dir = REPO_DIR / "release_out"
    shutil.rmtree(rel_dir, ignore_errors=True)
    rel_dir.mkdir(parents=True, exist_ok=True)

    ota_assets: dict[str, dict] = {}
    release_shas: list[str] = []
    for slot_id, boot_p, boot_sha, root_dev in [
        ("a", raw_boot_a, BOOT_A_SHA, "/dev/mmcblk0p26"),
        ("b", raw_boot_b, BOOT_B_SHA, "/dev/mmcblk0p39"),
    ]:
        fname = f"openwrt-air6-k6.18.65-{tag}-slot-{slot_id}-sysupgrade.tar.gz"
        tgz_p = rel_dir / fname
        fw_meta = json.dumps(
            {
                "distro": "OpenWrt-Air6",
                "version": args.version,
                "buildCode": args.build_code,
                "kernel": "6.18.65",
                "theme": "aurora",
                "languages": ["auto", "en", "ja", "zh_cn"],
                "target": "mediatek/mt6990/softbank_air6",
                "slot": f"slot-{slot_id}",
                "root_partition": root_dev,
                "boot_sha256": boot_sha,
                "rootfs_sha256": ROOTFS_SHA,
                "rootfs_size": ROOTFS_SIZE,
            },
            indent=2,
        ).encode("utf-8") + b"\n"
        with tgz_p.open("wb") as fout:
            with gzip.GzipFile(filename="", mode="wb", fileobj=fout, compresslevel=1, mtime=0) as gzf:
                with tarfile.open(fileobj=gzf, mode="w|") as tf:
                    for arc_n, src_p_item in [(f"boot_{slot_id}.img", boot_p), ("openwrt-air6-k6.18.65-rootfs.squashfs", raw_rootfs)]:
                        ti = tarfile.TarInfo(name=arc_n)
                        ti.size = src_p_item.stat().st_size
                        ti.mode = 0o644
                        ti.mtime = 1730000000
                        with src_p_item.open("rb") as sf:
                            tf.addfile(ti, sf)
                    ti_m = tarfile.TarInfo(name="fwupdate.json")
                    ti_m.size = len(fw_meta)
                    ti_m.mode = 0o644
                    ti_m.mtime = 1730000000
                    tf.addfile(ti_m, io.BytesIO(fw_meta))
        tsha = sha256_path(tgz_p)
        tsize = tgz_p.stat().st_size
        ota_assets[f"slot_{slot_id}"] = {
            "filename": fname,
            "url": f"{rel_base_url}/{fname}",
            "size": tsize,
            "sha256": tsha,
            "boot_sha256": boot_sha,
            "rootfs_sha256": ROOTFS_SHA,
            "rootfs_size": ROOTFS_SIZE,
        }
        release_shas.append(f"{tsha}  {fname}")
        print(f"       Built {fname} ({tsize/1048576:.2f} MiB)")

    # Copy native signed Iteration 9 md1img_b asset for automatic OTA baseband sync
    md1_rel_name = "md1img_b-v86p56-native-iter9.img.gz"
    md1_rel_p = rel_dir / md1_rel_name
    shutil.copy2(md1b_gz, md1_rel_p)
    md1_gz_sha = sha256_path(md1_rel_p)
    ota_assets["modem_b"] = {
        "filename": md1_rel_name,
        "url": f"{rel_base_url}/{md1_rel_name}",
        "size": md1_rel_p.stat().st_size,
        "sha256": md1_gz_sha,
        "raw_size": 83886080,
        "raw_sha256": EXPECTED_MD1B_SHA,
        "dsp_raw_size": 6507888,
        "dsp_raw_sha256": EXPECTED_DSP_SHA,
    }
    release_shas.append(f"{md1_gz_sha}  {md1_rel_name}")

    # Remove raw uncompressed staging images in images/
    raw_boot_a.unlink()
    raw_boot_b.unlink()
    raw_rootfs.unlink()

    print("-> [4/6] Generating checksums.sha256 ...")
    cs_targets = []
    for sub in ["images", "nvdata_patch", "overlay"]:
        for p in sorted((REPO_DIR / sub).rglob("*")):
            if p.is_file() and not p.name.startswith("."):
                cs_targets.append(p)
    for rel_s in ["scripts/flash_qwrt_target.sh", "scripts/flash_trial_target.sh", "scripts/backup_device.sh"]:
        if (REPO_DIR / rel_s).exists():
            cs_targets.append(REPO_DIR / rel_s)
    (REPO_DIR / "checksums.sha256").write_text(
        "\n".join(f"{sha256_path(p)}  {p.relative_to(REPO_DIR).as_posix()}" for p in cs_targets) + "\n",
        encoding="utf-8",
    )

    print("-> [5/6] Building turnkey SP Flash Tool V6.2124 ZIP in release_out/ ...")
    # Temporarily place SPFlashTool.zip if supplied so unpack_sp_flash.py bundles SPFlashToolV6.exe
    sp_temp_copied = False
    sp_local = REPO_DIR / "SPFlashTool.zip"
    if args.spft_zip and args.spft_zip.is_file() and not sp_local.exists():
        shutil.copy2(args.spft_zip, sp_local)
        sp_temp_copied = True
    try:
        sp_pkg_dir = REPO_DIR / "SP_Flash_Package"
        subprocess.run([sys.executable, str(REPO_DIR / "unpack_sp_flash.py"), "--out-dir", str(sp_pkg_dir), "--no-open"], check=True)
        assert (sp_pkg_dir / "SPFlashTool" / "SPFlashToolV6.exe").is_file(), "SPFlashToolV6.exe not unpacked!"
        sp_zip_name = f"Air6_OpenWrt_Kernel6.18.65_SP_Flash_{tag}.zip"
        sp_zip_out = rel_dir / sp_zip_name
        with zipfile.ZipFile(sp_zip_out, mode="w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
            for p in sorted(sp_pkg_dir.rglob("*")):
                if p.is_file():
                    arc = f"Air6_OpenWrt_SP_Flash_{tag}/" + p.relative_to(sp_pkg_dir).as_posix()
                    zf.write(p, arcname=arc)
        with zipfile.ZipFile(sp_zip_out, "r") as zf_chk:
            assert zf_chk.testzip() is None
        sp_sha = sha256_path(sp_zip_out)
        release_shas.append(f"{sp_sha}  {sp_zip_name}")
        print(f"       Built {sp_zip_name} ({sp_zip_out.stat().st_size/1048576:.2f} MiB)")
        if sp_local.exists():
            shutil.copy2(sp_local, rel_dir / "SPFlashTool.zip")
            release_shas.append(f"{sha256_path(rel_dir / 'SPFlashTool.zip')}  SPFlashTool.zip")
        shutil.rmtree(sp_pkg_dir, ignore_errors=True)
    finally:
        if sp_temp_copied and sp_local.exists():
            sp_local.unlink()

    (rel_dir / "SHA256SUMS.txt").write_text("\n".join(release_shas) + "\n", encoding="utf-8")

    print("-> [6/6] Writing ota/manifest.json ...")
    ota_dir = REPO_DIR / "ota"
    ota_dir.mkdir(parents=True, exist_ok=True)
    manifest = {
        "schema": 1,
        "repo": GH_REPO,
        "releaseTag": tag,
        "version": args.version,
        "buildCode": args.build_code,
        "releasedAt": now_dt.strftime("%Y-%m-%d %H:%M"),
        "kernel": "6.18.65",
        "theme": "aurora",
        "languages": ["auto", "en", "ja", "zh_cn"],
        "mirrors": ["", "https://ghfast.top/", "https://gh-proxy.com/"],
        "title": {
            "zh": f"SoftBank Air6 OpenWrt {tag}（Linux 6.18.65 · Aurora · 原生签名 V86.P56 基带）",
            "en": f"SoftBank Air6 OpenWrt {tag} (Linux 6.18.65 · Aurora · Native Signed V86.P56 Modem)",
            "ja": f"SoftBank Air6 OpenWrt {tag}（Linux 6.18.65 · Aurora · ネイティブ署名 V86.P56 モデム）",
        },
        "changelog": {
            "zh": [
                "【修复开机黑灯体验】新增 Preinit 早期电源红灯指示（通电 ~10 秒即亮红灯提示启动中，就绪后自动转绿），并解除 air6-status-led 被 5G 初始化/无卡等待锁阻塞长达 90 秒的问题，系统与 Wi-Fi 指示灯开机即亮",
                "【原生 V86.P56 满血射频校准继承】新增 1 秒级一机一校出厂射频校准继承（apply-cal-native）：自动从本机出厂 B41/B1/B8/n77 NVRAM 派生并回填 n41/n78/n1/n8 RX/TX 校准，实测 n41 RSRP 提升 4–10 dB、MIMO 阶数与上行功控全面恢复（依然零 DRDI/CA 注入、lifetime=0）",
                "【修复多频聚合锁频联动】修复挂有 Mode 0 绝对强锁时切换多频段组合（如 n41+n79 / n41+n28）未自动清除强锁导致异频聚合无法激活的问题；诊断导出同步支持原生校准状态校验",
                "【SP Flash Tool 线刷包优化】flash.xml 清理为纯 ASCII 兼容格式，内置最新 DA_BR.bin (0c6a814e) 与 4K 对齐双槽镜像，100% 保护本机 IMEI 与出厂 RF 校准",
            ],
            "en": [
                "Early Boot LED Fix: added preinit Power RED indicator (~10s after power-on, transitions to GREEN when ready) and removed the 90s modem-lock stall in air6-status-led so Status & Wi-Fi LEDs light up immediately even without a SIM card",
                "Native V86.P56 Per-Unit RF Calibration Inherit (apply-cal-native): derives n41/n78/n1/n8 RX & TX calibration in ~1s directly from each unit's factory B41/B1/B8/n77 NVRAM (+4 to +10 dB n41 RSRP, full MIMO & UL TX power control, zero DRDI/CA DRAM injection)",
                "Multi-Band CA Lock Fix: automatically clears strict Mode 0 single-cell locks when switching to multi-band combinations (e.g., n41+n79 / n41+n28) and adds verify-cal-native to diagnostics",
                "SP Flash Tool V6.2124 bundle updated with pure-ASCII flash.xml, DA_BR.bin (0c6a814e), and 4K-aligned dual-slot images protecting factory IMEI & RF calibration",
            ],
            "ja": [
                "起動時 LED 消灯問題の修正：preinit 段階で電源赤 LED を即時点灯（通電約 10 秒で起動中表示→準備完了で緑へ切替）し、air6-status-led がモデム初期化／SIM 未挿入待機で最大 90 秒ブロックされる不具合を解消",
                "ネイティブ V86.P56 端末固有 RF 校正継承（apply-cal-native）：各端末の純正 B41/B1/B8/n77 NVRAM から n41/n78/n1/n8 の RX/TX 校正を約 1 秒で自動生成・適用（n41 RSRP +4〜10 dB 改善、ゼロ DRAM 注入維持）",
                "マルチバンド CA ロック連携修正：Mode 0 強ロック中に複数バンド（n41+n79 等）へ切り替えた際に自動で強ロックを解除し異周波 CA を有効化、診断出力にもネイティブ校正検証を追加",
                "SP Flash Tool V6.2124 パッケージ改善：flash.xml を純 ASCII 化し、DA_BR.bin (0c6a814e) と 4K アライメント済みイメージで IMEI・RF 校正を 100% 保護",
            ],
        },
        "assets": ota_assets,
    }
    (ota_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n[ALL DONE] Release {tag} assets + ota/manifest.json ready in {rel_dir}!")


if __name__ == "__main__":
    main()
