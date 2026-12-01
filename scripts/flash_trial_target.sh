#!/bin/sh
# ==============================================================================
# SoftBank Air6 — QWRT R26.11.27 Max (Linux 6.18.65)
# 备用槽无损试刷程序 (零触碰当前运行槽位、零触碰当前 /overlay，带 LK + 看门狗 + 倒计时三重自动回滚)
# ==============================================================================
set -eu

ASSUME_YES=0
NO_REBOOT=0
TRIAL_MINUTES=5

while [ $# -gt 0 ]; do
    case "$1" in
        --yes|-y) ASSUME_YES=1 ;;
        --no-reboot) NO_REBOOT=1 ;;
        --trial-minutes) shift; TRIAL_MINUTES="${1:-5}" ;;
        --trial-minutes=*) TRIAL_MINUTES="${1#*=}" ;;
        *) echo "Unknown arg: $1" >&2; exit 1 ;;
    esac
    shift
done

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
PKG_DIR="$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)"

if [ "$(id -u)" != "0" ]; then
    echo "[FATAL] 必须以 root 执行！" >&2
    exit 1
fi

if ! grep -qx "PARTNAME=misc" /sys/class/block/mmcblk0p1/uevent 2>/dev/null || \
   ! grep -qx "PARTNAME=boot_a" /sys/class/block/mmcblk0p25/uevent 2>/dev/null || \
   ! grep -qx "PARTNAME=rootfs_a" /sys/class/block/mmcblk0p26/uevent 2>/dev/null || \
   ! grep -qx "PARTNAME=boot_b" /sys/class/block/mmcblk0p38/uevent 2>/dev/null || \
   ! grep -qx "PARTNAME=rootfs_b" /sys/class/block/mmcblk0p39/uevent 2>/dev/null; then
    echo "[FATAL] 分区表校验失败：非 SoftBank Air6 (MT6990) 标准 eMMC 分区！" >&2
    exit 1
fi

# Determine ACTIVE_SLOT from actual mounted root= partition FIRST (handles hybrid bootslot=b + root=p26 safely!)
ACTIVE_SLOT=""
ROOT_PART=""
for _tok in $(cat /proc/cmdline 2>/dev/null); do
    case "$_tok" in
        root=/dev/mmcblk0p26) ROOT_PART="/dev/mmcblk0p26"; ACTIVE_SLOT="a" ;;
        root=/dev/mmcblk0p39) ROOT_PART="/dev/mmcblk0p39"; ACTIVE_SLOT="b" ;;
    esac
done
if [ -z "$ACTIVE_SLOT" ]; then
    for _tok in $(cat /proc/cmdline 2>/dev/null); do
        case "$_tok" in
            bootslot=a) ACTIVE_SLOT="a" ;;
            bootslot=b) ACTIVE_SLOT="b" ;;
        esac
    done
fi

case "$ACTIVE_SLOT" in
    a)
        TARGET_SLOT="b"
        TARGET_BOOT_IMG="boot_b"
        TARGET_BOOT_DEV="/dev/mmcblk0p38"
        TARGET_ROOT_DEV="/dev/mmcblk0p39"
        BOOT_EXP_SHA="6327fd035316be19dd6522e9f2c1a2a8770fd3d733075df605eb28e221c135bf"
        BOOT_SIZE=33554432
        ;;
    b)
        TARGET_SLOT="a"
        TARGET_BOOT_IMG="boot_a"
        TARGET_BOOT_DEV="/dev/mmcblk0p25"
        TARGET_ROOT_DEV="/dev/mmcblk0p26"
        BOOT_EXP_SHA="935569bffafa6657420916019c3b6b079956c9f656bf9a284ba9cde70d194eb0"
        BOOT_SIZE=33554432
        ;;
    *)
        echo "[FATAL] 无法从 /proc/cmdline 识别当前 bootslot (当前值: '$ACTIVE_SLOT')！" >&2
        exit 1
        ;;
esac

# ROOTFS_SIZE MUST be 64 KiB (65536) aligned so it matches fstools rootdisk_driver offset to the exact byte!
ROOTFS_EXP_SHA="4418787be6a6b9bcea1ff4c7535a6dab9d48b0f6439f88e1fefa0ad30f9f73ec"
ROOTFS_SIZE=88080384

if [ -n "$ROOT_PART" ] && [ "$ROOT_PART" = "$TARGET_ROOT_DEV" ]; then
    echo "[FATAL] 目标分区 $TARGET_ROOT_DEV 正是当前根分区 ($ROOT_PART)，安全拦截！" >&2
    exit 1
fi
if grep -q "^${TARGET_ROOT_DEV} " /proc/mounts; then
    echo "[FATAL] 目标槽位分区 ${TARGET_ROOT_DEV} 当前处于挂载状态，安全中止！" >&2
    exit 1
fi

BOOTCTRL_HEX="$(hexdump -v -s 2048 -n 32 -e '1/1 "%02x"' /dev/mmcblk0p1)"
if [ "${#BOOTCTRL_HEX}" != "64" ] || [ "$(printf '%s' "$BOOTCTRL_HEX" | cut -c 9-20)" != "424341420102" ]; then
    echo "[FATAL] misc 分区 BACB 引导控制块格式异常 ($BOOTCTRL_HEX)，安全中止！" >&2
    exit 1
fi

echo "======================================================================"
echo " SoftBank Air6 — A/B 备用槽无损试刷模式 (三重自动回滚保护)"
echo "  - 当前运行槽位 : Slot $(echo "$ACTIVE_SLOT" | tr 'ab' 'AB') (100% 保持原样不触碰，含原 /overlay)"
echo "  - 目标试刷槽位 : Slot $(echo "$TARGET_SLOT" | tr 'ab' 'AB') ($TARGET_BOOT_DEV + $TARGET_ROOT_DEV)"
echo "  - 自动回滚机制 : [1] LK 硬件引导计数回滚 + [2] 90秒网络/后台自检回滚 + [3] ${TRIAL_MINUTES}分钟未确认自动回滚"
echo "======================================================================"

if [ "$ASSUME_YES" != "1" ]; then
    printf "\n确认仅将 QWRT 6.18.65 刷入备用槽 Slot %s 并开启自动回滚保护？输入 YES 继续: " "$(echo "$TARGET_SLOT" | tr 'ab' 'AB')"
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

fast_read_bytes() {
    dev="$1"; total="$2"
    mb=$((total / 1048576)); rem=$((total % 1048576))
    [ "$mb" -gt 0 ] && dd if="$dev" bs=1048576 count="$mb" 2>/dev/null
    [ "$rem" -gt 0 ] && dd if="$dev" bs=1048576 skip="$mb" count=1 2>/dev/null | head -c "$rem"
}

echo ""
echo "=== [1/5] 同步备用槽底层引导与签名基带分区 (仅写入空闲备用槽，当前运行槽 100% 零触碰) ==="
sync_pair() {
    src_dev="$1"; dst_dev="$2"; label="$3"
    if ! grep -q "^${dst_dev} " /proc/mounts; then
        s_sha="$(sha256sum "$src_dev" | awk '{print $1}')"
        d_sha="$(sha256sum "$dst_dev" | awk '{print $1}')"
        if [ "$s_sha" != "$d_sha" ]; then
            dd if="$src_dev" of="$dst_dev" bs=1048576 conv=fsync 2>/dev/null
            echo "  [SYNC] $label ($src_dev -> $dst_dev)"
        fi
    fi
}
if [ "$TARGET_SLOT" = "b" ]; then
    sync_pair /dev/mmcblk0p7 /dev/mmcblk0p9 mcf1_b
    sync_pair /dev/mmcblk0p8 /dev/mmcblk0p10 mcf2_b
    sync_pair /dev/mmcblk0p14 /dev/mmcblk0p27 connsys_gnss_b
    if [ -f "$PKG_DIR/images/md1img_b.img.gz" ] && [ -f "$PKG_DIR/images/md1dsp_b.img.gz" ]; then
        cur_m_sha="$(fast_read_bytes /dev/mmcblk0p28 83886080 | sha256sum | awk '{print $1}')"
        if [ "$cur_m_sha" != "da4ae1b67fadfcf3c420ad601181801695bc8fbf2fee895f03118a663595f46b" ]; then
            stream_gz "$PKG_DIR/images/md1img_b.img.gz" | dd of=/dev/mmcblk0p28 bs=1048576 conv=fsync 2>/dev/null
            got_m_sha="$(fast_read_bytes /dev/mmcblk0p28 83886080 | sha256sum | awk '{print $1}')"
            [ "$got_m_sha" = "da4ae1b67fadfcf3c420ad601181801695bc8fbf2fee895f03118a663595f46b" ] || { echo "[FATAL] md1img_b Native V86.P56 校验失败" >&2; exit 1; }
            echo "  [WRITE] md1img_b (Native V86.P56 Iter9 FullBand+CA218) -> /dev/mmcblk0p28 OK"
        fi
        cur_d_sha="$(fast_read_bytes /dev/mmcblk0p29 6507888 | sha256sum | awk '{print $1}')"
        if [ "$cur_d_sha" != "3fc795f2e76f3bd59b11ccef1ead005a74c8235be20f41a9c97557df7663427c" ]; then
            stream_gz "$PKG_DIR/images/md1dsp_b.img.gz" | dd of=/dev/mmcblk0p29 bs=1048576 conv=fsync 2>/dev/null
            got_d_sha="$(fast_read_bytes /dev/mmcblk0p29 6507888 | sha256sum | awk '{print $1}')"
            [ "$got_d_sha" = "3fc795f2e76f3bd59b11ccef1ead005a74c8235be20f41a9c97557df7663427c" ] || { echo "[FATAL] md1dsp_b V86.P56 校验失败" >&2; exit 1; }
            echo "  [WRITE] md1dsp_b (V86.P56 2026/07/07) -> /dev/mmcblk0p29 OK"
        fi
    else
        sync_pair /dev/mmcblk0p15 /dev/mmcblk0p28 md1img_b
        sync_pair /dev/mmcblk0p16 /dev/mmcblk0p29 md1dsp_b
    fi
    sync_pair /dev/mmcblk0p17 /dev/mmcblk0p30 spmfw_b
    sync_pair /dev/mmcblk0p18 /dev/mmcblk0p31 pi_img_b
    sync_pair /dev/mmcblk0p19 /dev/mmcblk0p32 dpm_b
    sync_pair /dev/mmcblk0p20 /dev/mmcblk0p33 medmcu_b
    sync_pair /dev/mmcblk0p21 /dev/mmcblk0p34 sspm_b
    sync_pair /dev/mmcblk0p22 /dev/mmcblk0p35 mcupm_b
    sync_pair /dev/mmcblk0p23 /dev/mmcblk0p36 lk_b
    sync_pair /dev/mmcblk0p24 /dev/mmcblk0p37 tee_b
else
    sync_pair /dev/mmcblk0p9 /dev/mmcblk0p7 mcf1_a
    sync_pair /dev/mmcblk0p10 /dev/mmcblk0p8 mcf2_a
    sync_pair /dev/mmcblk0p27 /dev/mmcblk0p14 connsys_gnss_a
    sync_pair /dev/mmcblk0p28 /dev/mmcblk0p15 md1img_a
    sync_pair /dev/mmcblk0p29 /dev/mmcblk0p16 md1dsp_a
    sync_pair /dev/mmcblk0p30 /dev/mmcblk0p17 spmfw_a
    sync_pair /dev/mmcblk0p31 /dev/mmcblk0p18 pi_img_a
    sync_pair /dev/mmcblk0p32 /dev/mmcblk0p19 dpm_a
    sync_pair /dev/mmcblk0p33 /dev/mmcblk0p20 medmcu_a
    sync_pair /dev/mmcblk0p34 /dev/mmcblk0p21 sspm_a
    sync_pair /dev/mmcblk0p35 /dev/mmcblk0p22 mcupm_a
    sync_pair /dev/mmcblk0p36 /dev/mmcblk0p23 lk_a
    sync_pair /dev/mmcblk0p37 /dev/mmcblk0p24 tee_a
fi
echo "  [OK] 备用槽底层引导链校验通过"

echo ""
echo "=== [2/5] 写入并回读校验备用槽 RSA-PSS 签名内核 ($TARGET_BOOT_IMG -> $TARGET_BOOT_DEV) ==="
stream_gz "$PKG_DIR/images/${TARGET_BOOT_IMG}.img.gz" | dd of="$TARGET_BOOT_DEV" bs=1048576 conv=fsync 2>/dev/null
got_bsha="$(fast_read_bytes "$TARGET_BOOT_DEV" "$BOOT_SIZE" | sha256sum | awk '{print $1}')"
if [ "$got_bsha" != "$BOOT_EXP_SHA" ]; then
    echo "[FATAL] $TARGET_BOOT_DEV 回读校验失败 (期望 $BOOT_EXP_SHA, 实际 $got_bsha)！当前槽位未受任何影响。" >&2
    exit 1
fi
echo "  [OK] $TARGET_BOOT_DEV SHA-256 100% 校验通过"

echo ""
echo "=== [3/5] 写入并回读校验备用槽 QWRT 6.18.65 RootFS ($TARGET_ROOT_DEV) ==="
stream_gz "$PKG_DIR/images/rootfs.img.gz" | dd of="$TARGET_ROOT_DEV" bs=65536 conv=fsync 2>/dev/null
got_rsha="$(dd if="$TARGET_ROOT_DEV" bs=65536 count=$((ROOTFS_SIZE / 65536)) 2>/dev/null | sha256sum | awk '{print $1}')"
if [ "$got_rsha" != "$ROOTFS_EXP_SHA" ]; then
    echo "[FATAL] $TARGET_ROOT_DEV 回读校验失败 (期望 $ROOTFS_EXP_SHA, 实际 $got_rsha)！当前槽位未受任何影响。" >&2
    exit 1
fi
echo "  [OK] $TARGET_ROOT_DEV SHA-256 100% 校验通过"

echo ""
echo "=== [4/5] 在 $TARGET_ROOT_DEV 原生 rootdisk 偏移 ($ROOTFS_SIZE) 创建私有隔离 /overlay ==="
SEED_DIR="/tmp/_trial_seed_$$"
OV_IMG="/tmp/_trial_ov_$$.ext4"
rm -rf "$SEED_DIR" "$OV_IMG"
mkdir -p "$SEED_DIR/upper/etc" "$SEED_DIR/work"
ln -sfn 2 "$SEED_DIR/.fs_state"
TRIAL_SEC=$((TRIAL_MINUTES * 60))
cat > "$SEED_DIR/upper/etc/air6-trial.conf" <<EOF
ORIG_SLOT='$ACTIVE_SLOT'
TRIAL_SLOT='$TARGET_SLOT'
SAVED_BOOTCTRL_HEX='$BOOTCTRL_HEX'
TRIAL_TIMEOUT_SEC='$TRIAL_SEC'
EOF

# Method A: mke2fs -d (pure userspace, works without losetup on both 6.18 and modern 5.15!)
if /usr/sbin/mke2fs -t ext4 -F -q -b 4096 -O ^orphan_file -L rootfs_data -d "$SEED_DIR" "$OV_IMG" 9216 2>/dev/null; then
    :
else
    # Method B fallback: mount -o loop (for older 5.15 e2fsprogs without -d)
    dd if=/dev/zero of="$OV_IMG" bs=1048576 count=36 2>/dev/null
    mkfs.ext4 -F -q -b 4096 -O ^orphan_file -L rootfs_data "$OV_IMG"
    MNT_TMP="/tmp/_mnt_tov_$$"
    mkdir -p "$MNT_TMP"
    mount -t ext4 -o loop "$OV_IMG" "$MNT_TMP"
    cp -a "$SEED_DIR"/. "$MNT_TMP"/
    sync
    umount "$MNT_TMP"
    rmdir "$MNT_TMP"
fi

dd if="$OV_IMG" of="$TARGET_ROOT_DEV" bs=65536 seek=$((ROOTFS_SIZE / 65536)) conv=fsync 2>/dev/null
rm -rf "$SEED_DIR" "$OV_IMG"

# Verify ext4 magic (0x53ef at superblock offset 1080) AND SquashFS lower-layer SHA-256!
EXT4_MAGIC="$(hexdump -v -s $((ROOTFS_SIZE + 1080)) -n 2 -e '1/1 "%02x"' "$TARGET_ROOT_DEV")"
[ "$EXT4_MAGIC" = "53ef" ] || { echo "[FATAL] 备用槽 rootdisk 偏移处 ext4 魔数校验失败 ($EXT4_MAGIC)！" >&2; exit 1; }
got_rsha2="$(dd if="$TARGET_ROOT_DEV" bs=65536 count=$((ROOTFS_SIZE / 65536)) 2>/dev/null | sha256sum | awk '{print $1}')"
[ "$got_rsha2" = "$ROOTFS_EXP_SHA" ] || { echo "[FATAL] RootFS 前缀二次校验异常！" >&2; exit 1; }
echo "  [OK] 36 MiB 私有隔离 /overlay 精确对齐 rootdisk 偏移 ($ROOTFS_SIZE)，原系统 /overlay 零触碰！"

echo ""
echo "=== [5/5] 写入 misc 单次试跑引导令牌 (LK TRY=1 自动兜底回退 Slot $(echo "$ACTIVE_SLOT" | tr 'ab' 'AB')) ==="
if [ "$TARGET_SLOT" = "b" ]; then
    printf '\016\000\001\000\000\017\001\000\000\000' | dd of=/dev/mmcblk0p1 bs=1 seek=2060 count=10 conv=notrunc,fsync 2>/dev/null
    EXP_SUB="0e000100000f01000000"
else
    printf '\017\001\000\000\000\016\000\001\000\000' | dd of=/dev/mmcblk0p1 bs=1 seek=2060 count=10 conv=notrunc,fsync 2>/dev/null
    EXP_SUB="0f010000000e00010000"
fi
sync
GOT_SUB="$(hexdump -v -s 2060 -n 10 -e '1/1 "%02x"' /dev/mmcblk0p1)"
if [ "$GOT_SUB" != "$EXP_SUB" ]; then
    echo "[FATAL] misc 引导令牌回读不匹配 ($GOT_SUB != $EXP_SUB)！" >&2
    exit 1
fi

echo "[SUCCESS] 备用槽 Slot $(echo "$TARGET_SLOT" | tr 'ab' 'AB') 单次试刷令牌已就绪！"
echo "  - 重启后可插网线或连 Wi-Fi (QWRT_5G / QWRT_2.4G，密码 12345678) 访问 http://192.168.1.1 (root 免密)；"
echo "  - 若内核异常、90秒内后台未就绪、断电重启、或 ${TRIAL_MINUTES} 分钟内未执行确认，将自动无损回滚至 Slot $(echo "$ACTIVE_SLOT" | tr 'ab' 'AB')！"

if [ "$NO_REBOOT" != "1" ]; then
    sync
    ubus call system reboot >/dev/null 2>&1 || ( sleep 2; reboot ) </dev/null >/dev/null 2>&1 &
fi
