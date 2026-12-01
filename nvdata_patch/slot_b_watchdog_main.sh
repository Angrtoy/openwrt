#!/bin/sh
log_msg() {
	echo "[slot_b_watchdog] $*" > /dev/kmsg 2>/dev/null
}

rollback_to_slot_a() {
	local ts logdir
	ts=$(date +%Y%m%d_%H%M%S)
	logdir="/data/crash_logs/rollback_b_${ts}"
	mkdir -p "$logdir"
	log_msg "Triggering automatic rollback to Slot A ($1)"
	echo "$1" > "$logdir/reason.txt" 2>/dev/null
	echo 0 > /data/slot_b_fail_count
	if [ -f /data/golden_nv_backup/misc_current_slot_a.bin ]; then
		dd if=/data/golden_nv_backup/misc_current_slot_a.bin of=/dev/mmcblk0p1 bs=4096 conv=fsync 2>/dev/null
		sync
		sleep 2
		reboot -f
	elif [ -f /data/golden_nv_backup/misc_slot_a.bin ]; then
		dd if=/data/golden_nv_backup/misc_slot_a.bin of=/dev/mmcblk0p1 bs=4096 conv=fsync 2>/dev/null
		sync
		sleep 2
		reboot -f
	fi
	exit 1
}

SLOT=$(sed -n "s/.*bootslot=\([ab]\).*/\1/p" /proc/cmdline)
if [ "$SLOT" != "b" ]; then
	exit 0
fi

FAILS=0
[ -f /data/slot_b_fail_count ] && FAILS=$(cat /data/slot_b_fail_count 2>/dev/null || echo 0)
FAILS=$((FAILS + 1))
echo "$FAILS" > /data/slot_b_fail_count
sync

if [ "$FAILS" -ge 2 ]; then
	rollback_to_slot_a "consecutive_boot_failures_${FAILS}"
fi

if [ -x /usr/sbin/rawdata-item ]; then
	CUR_SET=$(/usr/sbin/rawdata-item get 5 2>/dev/null | awk -F= '/^value=/{print $2; found=1} END{if(!found && NR==1) print $0}' | tr -dc '0-9')
	if [ "$CUR_SET" != "8" ]; then
		/usr/sbin/rawdata-item set 5 8 0 >/dev/null 2>&1
	fi
fi

if [ -f /etc/nvmem_11_1.bin ] && [ -e /sys/bus/nvmem/devices/mtk-devinfo0/nvmem ]; then
	mount | grep -q "/etc/nvmem_11_1.bin" || mount --bind /etc/nvmem_11_1.bin /sys/bus/nvmem/devices/mtk-devinfo0/nvmem
fi

if [ ! -f /mnt/vendor/nvcfg/e2p.softbank_air6 ] && [ -f /mnt/vendor/nvcfg/e2p ]; then
	cp -p /mnt/vendor/nvcfg/e2p /mnt/vendor/nvcfg/e2p.softbank_air6
fi

LAN_IP=$(uci -q get network.lan.ipaddr 2>/dev/null)
[ -n "$LAN_IP" ] || LAN_IP="192.168.1.100"

NET_OK=0
for i in $(seq 1 18); do
	sleep 5
	[ -d /sys/class/net/br-lan ] && [ -x /etc/init.d/switch_init ] && /etc/init.d/switch_init start >/dev/null 2>&1 || true
	if ! ip addr show br-lan 2>/dev/null | grep -q "${LAN_IP}/"; then
		ip addr add "${LAN_IP}/24" dev br-lan 2>/dev/null || true
		ip link set br-lan up 2>/dev/null || true
	fi
	if ! pgrep uhttpd >/dev/null 2>&1; then
		/etc/init.d/uhttpd start >/dev/null 2>&1 || true
	fi
	if ip addr show br-lan 2>/dev/null | grep -q "${LAN_IP}/" && pgrep uhttpd >/dev/null 2>&1; then
		NET_OK=1
		break
	fi
done

if [ "$NET_OK" -ne 1 ]; then
	rollback_to_slot_a "lan_or_web_timeout_90s"
fi

echo 0 > /data/slot_b_fail_count
touch /tmp/slot_b_healthy
sync
log_msg "Slot B LAN (${LAN_IP}) and console service healthy."

WIFI_OK=0
for w_i in $(seq 1 8); do
	if [ "$(cat /sys/class/net/ra0/operstate 2>/dev/null)" = "up" ] && [ "$(cat /sys/class/net/rai0/operstate 2>/dev/null)" = "up" ]; then
		WIFI_OK=1
		break
	fi
	sleep 3
done
if [ "$WIFI_OK" -ne 1 ]; then
	/sbin/wifi reload >/dev/null 2>&1
	sleep 5
	[ -x /usr/sbin/mtwifipower-apply ] && /usr/sbin/mtwifipower-apply >/dev/null 2>&1
fi
if ! pidof dnsmasq >/dev/null 2>&1; then
	rm -f /var/etc/dnsmasq.conf.cfg*.* 2>/dev/null || true
	/etc/init.d/dnsmasq start >/dev/null 2>&1 || true
fi
