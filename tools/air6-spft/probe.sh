set -e
cd /sys/class/block
grep -qx softbank,air6 /tmp/sysinfo/board_name
test $(uname -r) = 6.18.65
grep -qx 7634944 mmcblk0/size
grep -qx 512 mmcblk0/queue/logical_block_size
grep -qx B/p39 /etc/air6-b-migration
grep -qx 88080384 loop0/loop/offset
tr ' ' '\n' </proc/cmdline | grep -E '^(root=|bootslot=)' | sort
test ! -e /tmp/air6-ota-reboot-pending
test ! -e /tmp/air6_ota.lock
blkid -s LABEL -o value /dev/mmcblk0p25
set -- mmcblk0p*
test $# = 44
for i in $(seq 1 44); do
 d=mmcblk0p$i
 echo $i $(sed -n 's/^PARTNAME=//p' $d/uevent) $(cat $d/start $d/size)
done
sha256sum /dev/mmcblk0p28 /dev/mmcblk0p29 /dev/mmcblk0p38
dd if=/dev/mmcblk0p39 bs=1048576 count=84 2>/dev/null | sha256sum
echo AIR6-END
