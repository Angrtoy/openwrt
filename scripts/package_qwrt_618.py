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
    ap.add_argument("--version", default="26.12.04")
    ap.add_argument("--build-code", type=int, default=2026120201)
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
                "【核心修复：n41 全频段 TX 频率轴（2496–2690 MHz）+ n78 TX 3×49 PA 结构校准】修正 apply-cal-native 将原厂软银 B41（2535–2655 MHz）按真实 3×49 PA 模式结构体精准映射到 n41 全频段 2496–2690 MHz 发射轴，并彻底修复旧版 derive_tx() 破坏 n78 PA 档位标签的问题；verify-cal-native 同步校验发射轴与 PA 标签并自动自愈",
                "【5G 直播/视频防卡顿补强（QUIC MTU 1420 + 向下 MSS 1360 + DNS CDN 解锁）】当运营商未下发 MTU（v4_mtu=0 退回 1500B）时自动将活跃 ccmni* 限制为 1420 消除 HTTP/3 QUIC 直播流分片黑洞（保留运营商已下发的 1432 等 MTU 及 LAN 1500B）；双向 MSS 1360 改为 1361-65535 只向下钳制不抬高 VPN 小 MSS；dnsmasq min_cache_ttl 改为 0 防止直播 CDN 边缘节点被锁死",
                "【优化 n41 百兆主载波开机锚定】将 auto-100MHz 回测驻网等待从 12 秒延长至 20 秒，降低开机附着 n41（504990）超时误回退到 n28 的概率；清理 ip/inet nft-qos 残留表",
                "【完整保留 v26.12.03 特性】在线 OTA 检查/镜像加速、早期电源红/绿灯与完整原生签名 V86.P56 全频段+CA-218 基带",
            ],
            "en": [
                "Full-Band n41 TX Axis (2496-2690 MHz) & n78 3x49 PA Calibration Fix: upgraded apply-cal-native to interpolate factory B41 (2535-2655 MHz) TX calibration onto the live full-band 2496-2690 MHz n41 axis using the exact 3x49 PA mode layout, fixing n78 PA mode tag corruption with automatic self-healing in verify-cal-native",
                "5G Video/Live Anti-Stall Hardening: automatically caps broken default 1500B cellular WAN MTU to 1420 to prevent HTTP/3 QUIC fragmentation blackholes (preserving carrier-negotiated MTUs like 1432 and 1500B br-lan), restricts bidirectional MSS 1360 clamp to 1361-65535 (VPN-safe), and sets dnsmasq min_cache_ttl=0 for live CDN agility",
                "Improved 100 MHz Primary Carrier Boot Anchor: extended auto-100MHz Mode 2 registration window from 12s to 20s to avoid premature fallback to n28, and cleaned both ip/inet nft-qos tables",
                "Includes all v26.12.03 fixes: WebUI OTA mirror fallback, early boot Power RED/GREEN LED, and native signed V86.P56 full-band + CA-218 modem",
            ],
            "ja": [
                "n41 全帯域 TX 周波数軸（2496–2690 MHz）＆ n78 3×49 PA 構造校正修正：apply-cal-native を更新し、純正 B41（2535–2655 MHz）TX 校正を正確な 3×49 PA 構造で n41 全帯域 2496–2690 MHz へ補間するとともに n78 の PA モードタグ破損を修正（verify-cal-native による自動検証・修復対応）",
                "5G 動画・ライブ配信の途切れ防止強化：キャリア未通知時の 1500B ccmni MTU を自動で 1420 へ制限し HTTP/3 QUIC ブラックホールを解消（1432 等のキャリア指定 MTU と LAN 1500B は維持）、双方向 MSS 1360 クランプを 1361-65535 限定化、dnsmasq min_cache_ttl=0 で CDN 切替を最適化",
                "100MHz プライマリキャリア起動アンカー改善：auto-100MHz 登録待機を 12 秒→20 秒へ延長し n28 への早期フォールバックを低減、ip/inet nft-qos テーブルを確実に削除",
                "v26.12.03 の全機能（WebUI OTA、起動時電源赤→緑 LED、ネイティブ署名 V86.P56 全帯域+CA-218 モデム）を継承",
            ],
        },
        "assets": ota_assets,
    }
    (ota_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"\n[ALL DONE] Release {tag} assets + ota/manifest.json ready in {rel_dir}!")


if __name__ == "__main__":
    main()
