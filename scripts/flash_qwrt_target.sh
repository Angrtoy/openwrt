#!/bin/sh
# ==============================================================================
# SoftBank Air6 — QWRT R26.11.27 Max (Linux 6.18.65) 路由器端双槽原子刷写程序
# 默认后台: http://192.168.1.1 (用户名 root，默认空密码直接登录)
# ==============================================================================
set -eu

ASSUME_YES=0
NO_REBOOT=0
SKIP_BACKUP=0

for arg in "$@"; do
    case "$arg" in
        --yes|-y) ASSUME_YES=1 ;;
        --no-reboot) NO_REBOOT=1 ;;
        --skip-backup) SKIP_BACKUP=1 ;;
        *) echo "Unknown arg: $arg" >&2; exit 1 ;;
    esac
done

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
PKG_DIR="$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)"

echo "=================================================================="
echo " SoftBank Air6 — QWRT R26.11.27 Max 最新内核满血固件 (Linux 6.18.65)"
echo " 默认后台: http://192.168.1.1 (root 默认空密码) | Argon 主题"
echo " 全内置: Air6-Modem / Wi-Fi 7 MLO / TurboACC / PassWall / Nikki / OpenClash / HomeProxy / Lucky / Samba4"
echo "=================================================================="

if [ "$(id -u)" != "0" ]; then
    echo "[FATAL] 必须使用 root 用户执行刷机脚本！" >&2
    exit 1
fi

if ! grep -qx "PARTNAME=qraw" /sys/class/block/mmcblk0p42/uevent 2>/dev/null; then
    echo "[FATAL] 分区表不匹配：mmcblk0p42 != qraw，请确认目标机型为 SoftBank Air Terminal 6 (MT6990)！" >&2
    exit 1
fi
USER_DATA_DEV=""
for _cand_p in 43 44; do
    if grep -qx "PARTNAME=user_data" "/sys/class/block/mmcblk0p${_cand_p}/uevent" 2>/dev/null; then
        USER_DATA_DEV="/dev/mmcblk0p${_cand_p}"
        break
    fi
done
if [ -z "$USER_DATA_DEV" ]; then
    echo "[FATAL] 未找到 PARTNAME=user_data 分区 (p43/p44 均不匹配)，已安全中止！" >&2
    exit 1
fi

if [ ! -f "$PKG_DIR/checksums.sha256" ]; then
    echo "[FATAL] 缺少 $PKG_DIR/checksums.sha256 校验清单！" >&2
    exit 1
fi

echo "-> 正在校验 QWRT 6.18.65 Max 刷机包全部文件 SHA-256 完整性 ..."
(
    cd "$PKG_DIR"
    sha256sum -c checksums.sha256 >/dev/null
)
echo "[OK] 刷机包全量 SHA-256 校验 100% 通过！"

if [ "$ASSUME_YES" != "1" ]; then
    printf "\n即将刷入 QWRT R26.11.27 Max (Linux 6.18.65，保留本机 IMEI/校准/MAC)。输入 YES 继续: "
    read -r ans
    [ "$ans" = "YES" ] || { echo "已取消。"; exit 0; }
fi

stream_gz() {
    base="$1"
    if [ -f "$base" ]; then
        gzip -dc "$base"
    elif [ -f "${base}.part.00" ]; then
        cat "${base}".part.* | gzip -dc
    else
        echo "[FATAL] 找不到镜像文件: $base" >&2
        return 1
    fi
}

if [ "$SKIP_BACKUP" != "1" ]; then
    echo ""
    echo "=== [阶段 1/5] 备份本机唯一 IMEI / 校准 / MAC 分区 ==="
    backup_parent="$(mktemp -d /tmp/air6_flash_backup.XXXXXX)"
    sh "$SCRIPT_DIR/backup_device.sh" "$backup_parent/device"
else
    echo ""
    echo "=== [阶段 1/5] 电脑端已完成本机唯一校准分区备份 ==="
fi

echo ""
echo "=== [阶段 2/5] 保留本机 NL06_001 并准备 NLCA_001 ==="
TEMP_NV_MNT=""
NV_ROOT="/mnt/vendor/nvdata"
NVDATA_DEV="/dev/mmcblk0p4"
for _uev in /sys/class/block/mmcblk0p*/uevent; do
    if [ -f "$_uev" ] && grep -qx "PARTNAME=nvdata" "$_uev" 2>/dev/null; then
        NVDATA_DEV="/dev/$(basename "$(dirname "$_uev")")"
        break
    fi
done
EXISTING_NV_MNT="$(awk -v d="$NVDATA_DEV" '$1 == d {print $2; exit}' /proc/mounts 2>/dev/null || true)"
if [ -n "$EXISTING_NV_MNT" ]; then
    NV_ROOT="$EXISTING_NV_MNT"
elif ! mount | grep -q " on /mnt/vendor/nvdata "; then
    TEMP_NV_MNT="/tmp/_mnt_nvdata_$$"
    mkdir -p "$TEMP_NV_MNT"
    if mount -t ext4 "$NVDATA_DEV" "$TEMP_NV_MNT" 2>/dev/null; then
        NV_ROOT="$TEMP_NV_MNT"
    fi
fi

CAL_DIR="$NV_ROOT/md/NVRAM/CALIBRAT"
NL06_SEED="$PKG_DIR/nvdata_patch/NL06_001_patched"
if [ -d "$CAL_DIR" ] && [ ! -s "$CAL_DIR/NL06_001" ] && [ -f "$NL06_SEED" ] && [ -s "$NL06_SEED" ]; then
    NL06_TMP=$(mktemp "$CAL_DIR/.NL06_001.XXXXXX")
    if ! cp "$NL06_SEED" "$NL06_TMP" || ! chmod 644 "$NL06_TMP"; then
        rm -f "$NL06_TMP"
        echo "[FATAL] 无法准备 NL06_001 校准种子。" >&2
        exit 1
    fi
    if [ ! -s "$CAL_DIR/NL06_001" ] && ! mv -f "$NL06_TMP" "$CAL_DIR/NL06_001"; then
        rm -f "$NL06_TMP"
        exit 1
    fi
    rm -f "$NL06_TMP"
fi
if [ -d "$NV_ROOT/md/NVRAM/NVD_DATA" ]; then
    cp -f "$PKG_DIR/nvdata_patch/NLCA_001_2cc" "$NV_ROOT/md/NVRAM/NVD_DATA/NLCA_001"
    chmod 644 "$NV_ROOT/md/NVRAM/NVD_DATA/NLCA_001"
    rm -f "$NV_ROOT/md/NVRAM/NVD_DATA/NR11_001" "$NV_ROOT/md/NVRAM/NVD_DATA/D2A0"*
fi

if command -v mipc_wan_cli >/dev/null 2>&1; then
    mipc_wan_cli --at_cmd 'AT+QUIMSLOT=1' >/dev/null 2>&1 || true
    mipc_wan_cli --at_cmd 'AT+ESMLCK=0,0,"50603202"' >/dev/null 2>&1 || true
    mipc_wan_cli --at_cmd 'AT+ESMLCK=2,0,"50603202"' >/dev/null 2>&1 || true
    mipc_wan_cli --at_cmd 'AT+ESMLCK=0,3' >/dev/null 2>&1 || true
    mipc_wan_cli --at_cmd 'AT+ESMLCK=2,3' >/dev/null 2>&1 || true
fi

sync
if [ -n "$TEMP_NV_MNT" ]; then
    umount "$TEMP_NV_MNT" 2>/dev/null || true
    rmdir "$TEMP_NV_MNT" 2>/dev/null || true
fi

echo ""
echo "=== [阶段 3/5] 部署 /data 与纯净 /overlay 运行环境 (2.6GB 完整剩余空间) ==="
install_data_files() {
    target_data="$1"
    mkdir -p "$target_data/golden_nv_backup" "$target_data/crash_logs"
    cp -f "$PKG_DIR/nvdata_patch/NL06_001_patched" "$target_data/NL06_001_patched"
    cp -f "$PKG_DIR/nvdata_patch/NLCA_001_2cc" "$target_data/NLCA_001_2cc"
    cp -f "$PKG_DIR/nvdata_patch/n41_derived_rx.profile" "$target_data/n41_derived_rx.profile"
    cp -f "$PKG_DIR/nvdata_patch/nvmem_11_1.bin" "$target_data/nvmem_11_1.bin"
    cp -f "$PKG_DIR/nvdata_patch/slot_a_watchdog_main.sh" "$target_data/slot_a_watchdog_main.sh"
    cp -f "$PKG_DIR/nvdata_patch/slot_b_watchdog_main.sh" "$target_data/slot_b_watchdog_main.sh"
    chmod 755 "$target_data/slot_a_watchdog_main.sh" "$target_data/slot_b_watchdog_main.sh"
    cp -f "$PKG_DIR/nvdata_patch/golden_nv_backup/misc_slot_a.bin" "$target_data/golden_nv_backup/misc_slot_a.bin"
    cp -f "$PKG_DIR/nvdata_patch/golden_nv_backup/misc_slot_b.bin" "$target_data/golden_nv_backup/misc_slot_b.bin"
    cp -f "$PKG_DIR/nvdata_patch/golden_nv_backup/misc_slot_a.bin" "$target_data/golden_nv_backup/misc_current_slot_a.bin"
    echo 0 > "$target_data/slot_a_fail_count"
    echo 0 > "$target_data/slot_b_fail_count"
    rm -rf "$target_data/air6-nr"
}

OVERLAY_LIVE_SWAP=0
if grep -q "^/dev/loop[0-9]* /overlay ext4 " /proc/mounts; then
    install_data_files "/data"
    rm -rf /overlay/upper_new
    mkdir -p /overlay/upper_new
    stream_gz "$PKG_DIR/overlay/overlay_qwrt.tar.gz" | tar -xpf - -C /overlay/upper_new
    OVERLAY_LIVE_SWAP=1
    echo "  [OK] /overlay/upper_new 纯净 QWRT 6.18.65 层预解压就绪"
else
    umount /data 2>/dev/null || umount -l /data 2>/dev/null || true
    OFF=268435456
    e2fsck -f -y "$USER_DATA_DEV" >/dev/null 2>&1 || true
    if ! resize2fs -f "$USER_DATA_DEV" 65536 >/dev/null 2>&1; then
        echo "[FATAL] user_data 缩容失败，已停止。请检查文件系统和备份。" >&2
        exit 1
    fi
    MNT_DATA="/tmp/_mnt_data_$$"
    mkdir -p "$MNT_DATA"
    mount -t ext4 "$USER_DATA_DEV" "$MNT_DATA"
    install_data_files "$MNT_DATA"
    sync
    umount "$MNT_DATA"
    rmdir "$MNT_DATA"

    LOOPDEV="$(losetup -f)"
    losetup -o "$OFF" "$LOOPDEV" "$USER_DATA_DEV"
    mkfs.ext4 -F -q -b 4096 -O ^orphan_file -L rootfs_data "$LOOPDEV"
    MNT_OV="/tmp/_mnt_ov_$$"
    mkdir -p "$MNT_OV"
    mount -t ext4 "$LOOPDEV" "$MNT_OV"
    mkdir -p "$MNT_OV/upper" "$MNT_OV/work"
    ln -sfn 2 "$MNT_OV/.fs_state"
    stream_gz "$PKG_DIR/overlay/overlay_qwrt.tar.gz" | tar -xpf - -C "$MNT_OV/upper"
    sync
    umount "$MNT_OV"
    rmdir "$MNT_OV"
    losetup -d "$LOOPDEV"
    echo "  [OK] $USER_DATA_DEV (/data + 2.6GB /overlay) 初始化完成！"
fi

echo ""
echo "=== [阶段 4/5] 刷写 A/B 双槽 RSA-PSS 签名 Linux 6.18.65 引导、固件与 qraw ==="
umount /mnt/vendor/mdota 2>/dev/null || umount -l /mnt/vendor/mdota 2>/dev/null || true
umount /mnt/vendor/mdota2 2>/dev/null || umount -l /mnt/vendor/mdota2 2>/dev/null || true

ACTIVE_ROM_DEV="$(awk '$2 == "/rom" && $1 ~ /^\/dev\/mmcblk0p/ {print $1}' /proc/mounts | head -n 1)"
if [ -z "$ACTIVE_ROM_DEV" ]; then
    ACTIVE_ROM_DEV="$(awk '$2 == "/" && $1 ~ /^\/dev\/mmcblk0p/ {print $1}' /proc/mounts | head -n 1)"
fi
if [ -z "$ACTIVE_ROM_DEV" ]; then
    for _tok in $(cat /proc/cmdline 2>/dev/null); do
        case "$_tok" in
            root=/dev/mmcblk0p*) ACTIVE_ROM_DEV="${_tok#root=}"; break ;;
        esac
    done
fi
if [ -z "$ACTIVE_ROM_DEV" ]; then
    for _tok in $(cat /proc/cmdline 2>/dev/null); do
        case "$_tok" in
            bootslot=a) ACTIVE_ROM_DEV="/dev/mmcblk0p26"; break ;;
            bootslot=b) ACTIVE_ROM_DEV="/dev/mmcblk0p39"; break ;;
        esac
    done
fi

fast_read_bytes() {
    dev="$1"; total="$2"
    mb=$((total / 1048576)); rem=$((total % 1048576))
    [ "$mb" -gt 0 ] && dd if="$dev" bs=1048576 count="$mb" 2>/dev/null
    [ "$rem" -gt 0 ] && dd if="$dev" bs=1048576 skip="$mb" count=1 2>/dev/null | head -c "$rem"
}

flash_and_verify() {
    img_name="$1"; raw_size="$2"; exp_sha="$3"; shift 3
    for dev in "$@"; do
        cur_sha="$(fast_read_bytes "$dev" "$raw_size" | sha256sum | awk '{print $1}')"
        if [ "$cur_sha" = "$exp_sha" ]; then
            echo "  [SKIP] $dev ($img_name) SHA-256 已一致"
            continue
        fi
        printf "  [WRITE] %-14s -> %-16s ... " "$img_name" "$dev"
        stream_gz "$PKG_DIR/images/${img_name}.img.gz" | dd of="$dev" bs=1048576 conv=fsync 2>/dev/null
        got_sha="$(fast_read_bytes "$dev" "$raw_size" | sha256sum | awk '{print $1}')"
        if [ "$got_sha" != "$exp_sha" ]; then
            echo "FAILED!"
            echo "[FATAL] $dev 写入校验失败: 期望 $exp_sha 实际 $got_sha" >&2
            exit 1
        fi
        echo "OK"
    done
}

BOOT_A_EXP_SHA="935569bffafa6657420916019c3b6b079956c9f656bf9a284ba9cde70d194eb0"
BOOT_A_SIZE=33554432
BOOT_B_EXP_SHA="6327fd035316be19dd6522e9f2c1a2a8770fd3d733075df605eb28e221c135bf"
BOOT_B_SIZE=33554432

flash_and_verify mcf1         8388608   7ef0bd825cd75de652c1a2362bad2354c48bed632924f0d731f8aff8e2e9e36e /dev/mmcblk0p7  /dev/mmcblk0p9
flash_and_verify connsys_gnss 8388608   094021356d3d9691d183bfc4fd9fce9fe9a2a5a8876dae0cf02c4e2848c7ec92 /dev/mmcblk0p14 /dev/mmcblk0p27
flash_and_verify mcf2         8388608   9d35e93660f1976f21bd119a4475d0c199ec3506c54a125f00264e8a21047dd8 /dev/mmcblk0p8  /dev/mmcblk0p10
flash_and_verify md1img       83886080  434b0a1ebb729f7a0db84a92a1986c71a3a00587f2c1a8b75fa2d73e3a826caf /dev/mmcblk0p15
flash_and_verify md1dsp       10485760  dcfd88be7b0c2a75cdaf8168f30ff50b4a8d13d63efe09d194f48136f2f5d1f7 /dev/mmcblk0p16
flash_and_verify md1img_b     83886080  da4ae1b67fadfcf3c420ad601181801695bc8fbf2fee895f03118a663595f46b /dev/mmcblk0p28
flash_and_verify md1dsp_b     6507888   3fc795f2e76f3bd59b11ccef1ead005a74c8235be20f41a9c97557df7663427c /dev/mmcblk0p29
flash_and_verify spmfw        1048576   286ac061d308da493e50d3ed362cc6e362a90e5c595c6d5b7e12bc0de917a798 /dev/mmcblk0p17 /dev/mmcblk0p30
flash_and_verify pi_img       1048576   7f9b4b1ea6e5fa3b88f81eeae2a4a91a0e3887df38ea3af632c9f6b5599bbfec /dev/mmcblk0p18 /dev/mmcblk0p31
flash_and_verify dpm          1048576   c0886660869c93831c21ca8d77d26b7f68f0aa4a8f255157b9bfaa41075a8eec /dev/mmcblk0p19 /dev/mmcblk0p32
flash_and_verify medmcu       1048576   954285d0cdca1c33b654713e313f10e83781d04c0b665a014012f65719c3d2db /dev/mmcblk0p20 /dev/mmcblk0p33
flash_and_verify sspm         1048576   05e658564d3a682843bec76ea827d5db4185dabcc43d96616ccdaf3090614e41 /dev/mmcblk0p21 /dev/mmcblk0p34
flash_and_verify mcupm        1048576   2c67a4cdcd30a3aa95eeff9fb2c2b1b563c36de4babfc5eda52f2a5f7399d378 /dev/mmcblk0p22 /dev/mmcblk0p35
flash_and_verify lk           1048576   ae3fd4b9dd1b9eaa2860ca9d685d0b3b7138e60fda70a9776ea34622b5de3210 /dev/mmcblk0p23 /dev/mmcblk0p36
flash_and_verify tee          1048576   c32c04c509bb5f601f1ec35006fb848dcbc42d821d994938baaf722dbb4eb0b2 /dev/mmcblk0p24 /dev/mmcblk0p37
flash_and_verify boot_a       "$BOOT_A_SIZE" "$BOOT_A_EXP_SHA" /dev/mmcblk0p25
flash_and_verify boot_b       "$BOOT_B_SIZE" "$BOOT_B_EXP_SHA" /dev/mmcblk0p38
flash_and_verify qraw         3145728   bcb0495b56d1cb623a08cb7cff26b6ccf5010869567fbbd16000be1b1a2be239 /dev/mmcblk0p42

ROOTFS_EXP_SHA="6b164d299b202f38bc5386bd24008dfc17ca4f7de23cfadc27569e8094c3f0a6"
ROOTFS_SIZE=88080384
DEFERRED_ROM_DEV=""

for rdev in /dev/mmcblk0p26 /dev/mmcblk0p39; do
    if [ "$rdev" = "$ACTIVE_ROM_DEV" ]; then
        cur_rsha="$(fast_read_bytes "$rdev" "$ROOTFS_SIZE" | sha256sum | awk '{print $1}')"
        if [ "$cur_rsha" = "$ROOTFS_EXP_SHA" ]; then
            echo "  [SKIP] $rdev (active rootfs) SHA-256 已一致"
        else
            DEFERRED_ROM_DEV="$rdev"
        fi
    else
        flash_and_verify rootfs "$ROOTFS_SIZE" "$ROOTFS_EXP_SHA" "$rdev"
    fi
done

echo ""
echo "=== [阶段 5/5] 写入引导控制分区 (misc) 并执行原子切换 ==="
RAMROOT="/tmp/_ramroot_$$"
mkdir -p "$RAMROOT"
cp -f /bin/busybox "$RAMROOT/busybox"
chmod 755 "$RAMROOT/busybox"
USE_MUSL_RUNNER=0
if [ -f /lib/libc.so ]; then
    cp -f /lib/libc.so "$RAMROOT/libc.so"
    chmod 755 "$RAMROOT/libc.so"
    [ -f /lib/libgcc_s.so.1 ] && cp -f /lib/libgcc_s.so.1 "$RAMROOT/libgcc_s.so.1"
    USE_MUSL_RUNNER=1
fi

ram_bb() {
    if [ "$USE_MUSL_RUNNER" = "1" ]; then
        "$RAMROOT/libc.so" --library-path "$RAMROOT" "$RAMROOT/busybox" "$@"
    else
        "$RAMROOT/busybox" "$@"
    fi
}

RAW_ROOTFS_TMP=""
if [ -n "$DEFERRED_ROM_DEV" ]; then
    RAW_ROOTFS_TMP="/tmp/_qwrt618_rootfs_$$.raw"
    stream_gz "$PKG_DIR/images/rootfs.img.gz" > "$RAW_ROOTFS_TMP"
    got_tmp_sha="$(ram_bb sha256sum "$RAW_ROOTFS_TMP" | ram_bb awk '{print $1}')"
    [ "$got_tmp_sha" = "$ROOTFS_EXP_SHA" ] || { echo "[FATAL] QWRT 6.18.65 rootfs SHA-256 异常: $got_tmp_sha" >&2; exit 1; }
fi

flash_and_verify misc 524288 d787764ffd29fff5dc0a6198daeab691014e43f4744fb5232dca37232170d7d4 /dev/mmcblk0p1

if [ "$OVERLAY_LIVE_SWAP" = "1" ]; then
    ram_bb rm -rf /overlay/upper_old
    ram_bb mv /overlay/upper /overlay/upper_old
    ram_bb mv /overlay/upper_new /overlay/upper
    ram_bb rm -rf /overlay/upper_old /overlay/work
    ram_bb mkdir -p /overlay/work
    ram_bb ln -sfn 2 /overlay/.fs_state
fi

if [ -n "$DEFERRED_ROM_DEV" ]; then
    ram_bb dd if="$RAW_ROOTFS_TMP" of="$DEFERRED_ROM_DEV" bs=65536 conv=fsync 2>/dev/null
    got_rom_sha="$(ram_bb dd if="$DEFERRED_ROM_DEV" bs=65536 count="$((ROOTFS_SIZE / 65536))" 2>/dev/null | ram_bb sha256sum | ram_bb awk '{print $1}')"
    if [ "$got_rom_sha" != "$ROOTFS_EXP_SHA" ]; then
        echo "[FATAL] 延后写入的 rootfs 回读不符，保留暂存镜像，未安排重启。" >&2
        exit 1
    fi
    ram_bb rm -f "$RAW_ROOTFS_TMP"
fi

ram_bb sync
echo "[SUCCESS] SoftBank Air6 QWRT R26.11.27 Max (Linux 6.18.65) 满血固件刷入全部完成！"
echo "          重启后请访问 http://192.168.1.1 (用户名 root，密码留空直接登录)"
if [ "$NO_REBOOT" != "1" ]; then
    ram_bb sleep 3
    ram_bb reboot -f
fi
