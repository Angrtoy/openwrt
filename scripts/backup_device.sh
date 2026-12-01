#!/bin/sh
# ==============================================================================
# SoftBank Air6 (MT6990 / RG620T) 刷机前本机唯一校准与身份完整备份脚本
# 用法 (在目标路由器 SSH 中执行):
#   sh backup_device.sh [备份保存目录]
#
# 警告: 备份出的 nvdata / nvcfg / nvram 含有本机硬件 HUK 加密的 IMEI (NV0S_000)
#       以及本机出厂射频校准 (NL05_003) 和 MAC 地址 (e2p)，仅限本机救砖恢复使用，
#       严禁刷入其它机器（否则会触发 CME ERROR: 6666 基带崩溃循环）！
# ==============================================================================
set -eu

BACKUP_DIR="${1:-/tmp/air6_factory_backup_$(date +%Y%m%d_%H%M%S)}"
mkdir -p "$BACKUP_DIR"

echo "============================================================"
echo " SoftBank Air6 本机唯一 NVRAM / IMEI / 射频校准备份工具"
echo " 输出目录: $BACKUP_DIR"
echo "============================================================"

if [ "$(id -u)" != "0" ]; then
    echo "[ERROR] 请使用 root 权限运行此脚本！" >&2
    exit 1
fi

INFO_FILE="$BACKUP_DIR/device_identity_info.txt"
{
    echo "=== Backup Time ==="
    date
    echo ""
    echo "=== Kernel & Cmdline ==="
    uname -a
    cat /proc/cmdline
    echo ""
    echo "=== Network Interfaces & Factory MACs ==="
    ip link show
    echo ""
    echo "=== Partition Layout ==="
    grep -H . /sys/class/block/mmcblk0p*/uevent 2>/dev/null || cat /proc/partitions
    echo ""
    if command -v rawdata-item >/dev/null 2>&1; then
        echo "=== qraw rawdata-item info ==="
        rawdata-item info 2>&1 || true
        echo ""
    fi
    if command -v mipc_wan_cli >/dev/null 2>&1; then
        echo "=== Modem Identity & Version ==="
        for cmd in "ATI" "AT+CGMR" "AT+CGSN" "AT+EGMR=0,7" "AT+ERFIDX?" "AT+EDSBP?" "AT+EPBSEH?"; do
            echo "--- $cmd ---"
            mipc_wan_cli --at_cmd "$cmd" 2>&1 || true
        done
    fi
} > "$INFO_FILE" 2>&1

dump_gz() {
    part_dev="$1"
    out_name="$2"
    if [ -b "$part_dev" ]; then
        echo "-> 正在备份 $part_dev -> $out_name ..."
        dd if="$part_dev" bs=1048576 2>/dev/null | gzip -c > "$BACKUP_DIR/$out_name"
    else
        echo "[WARN] 未找到分区设备 $part_dev，跳过。"
    fi
}

# 核心唯一分区备份:
# p1  = misc (A/B 引导槽位控制)
# p3  = nvcfg (含本机 Wi-Fi e2p MAC 与校准)
# p4  = protect1 (SIM/Modem 保护区 1)
# p5  = protect2 (SIM/Modem 保护区 2)
# p6  = nvdata (含 HUK 加密 NVD_IMEI 及出厂 5G 校准 NL05_003 / B41 LID)
# p41 = nvram (出厂底层二进制 NVRAM 备份区)
# p42 = qraw (本机原始硬件配置描述区)
dump_gz /dev/mmcblk0p1  misc_orig.img.gz
dump_gz /dev/mmcblk0p3  nvcfg_orig.img.gz
dump_gz /dev/mmcblk0p4  protect1_orig.img.gz
dump_gz /dev/mmcblk0p5  protect2_orig.img.gz
dump_gz /dev/mmcblk0p6  nvdata_orig.img.gz
dump_gz /dev/mmcblk0p41 nvram_orig.img.gz
dump_gz /dev/mmcblk0p42 qraw_orig.img.gz

if [ -d /mnt/vendor/nvdata/md/NVRAM ]; then
    echo "-> 正在归档挂载态 /mnt/vendor/nvdata/md/NVRAM 文件树 ..."
    tar -czf "$BACKUP_DIR/nvdata_files_tree.tar.gz" -C /mnt/vendor/nvdata . 2>/dev/null || true
fi

if [ -d /mnt/vendor/nvcfg ]; then
    tar -czf "$BACKUP_DIR/nvcfg_files_tree.tar.gz" -C /mnt/vendor/nvcfg . 2>/dev/null || true
fi

(
    cd "$BACKUP_DIR"
    sha256sum ./* > sha256sums.txt 2>/dev/null || true
)
sync

echo ""
echo "[OK] 本机备份完成！文件列表："
ls -lh "$BACKUP_DIR"
echo ""
echo "请务必在电脑端执行以下命令将此备份拉回电脑妥善保存："
echo "  scp -r root@<路由器IP>:$BACKUP_DIR ./"
