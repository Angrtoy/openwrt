#!/bin/sh
# ==============================================================================
# SoftBank Air 6 (MT6990 / T830) — Standalone Native V86.P56 Modem + DSP Flasher
#
# Flashes ONLY md1img + md1dsp (NEVER touches boot, rootfs, misc, nvdata, nvcfg,
# nvram, or preloader). Verifies eMMC GPT PARTNAME uevent, pre-flash SHA-256,
# and post-flash eMMC readback SHA-256.
#
# Usage on Air 6 router (SSH / ADB):
#   sh flash_modem_only.sh                    # flash currently active slot (default)
#   sh flash_modem_only.sh --slot b           # flash Slot B (mmcblk0p28 + p29)
#   sh flash_modem_only.sh --slot a           # flash Slot A (mmcblk0p15 + p16)
#   sh flash_modem_only.sh --slot both        # flash both Slot A and Slot B
#   sh flash_modem_only.sh --dry-run          # verify layout & image hashes only (no write)
#   sh flash_modem_only.sh --unlock-nvram     # also run unlock_air6_nvram.sh after flashing
# ==============================================================================
set -eu

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
MD1_IMG="$SCRIPT_DIR/md1img_v86p56.img"
DSP_IMG="$SCRIPT_DIR/md1dsp_v86p56.img"

EXP_MD1_SIZE=83886080
EXP_MD1_SHA="da4ae1b67fadfcf3c420ad601181801695bc8fbf2fee895f03118a663595f46b"
EXP_DSP_RAW_SIZE=6507888
EXP_DSP_PAD_SIZE=6508544
EXP_DSP_RAW_SHA="3fc795f2e76f3bd59b11ccef1ead005a74c8235be20f41a9c97557df7663427c"

SLOT_MODE="active"
DRY_RUN=0
RUN_UNLOCK=0

while [ $# -gt 0 ]; do
	case "$1" in
		--slot) shift; SLOT_MODE="${1:-active}" ;;
		--dry-run) DRY_RUN=1 ;;
		--unlock-nvram) RUN_UNLOCK=1 ;;
		-h|--help)
			sed -n '2,18p' "$0"
			exit 0
			;;
		*)
			echo "ERROR: Unknown option: $1" >&2
			exit 1
			;;
	esac
	shift
done

detect_active_slot() {
	local tok
	for tok in $(cat /proc/cmdline 2>/dev/null); do
		case "$tok" in
			root=/dev/mmcblk0p26|bootslot=a) echo "a"; return 0 ;;
			root=/dev/mmcblk0p39|bootslot=b) echo "b"; return 0 ;;
		esac
	done
	echo "b"
}

fast_read_bytes() {
	local dev="$1" total="$2" mb rem
	mb=$((total / 1048576))
	rem=$((total % 1048576))
	[ "$mb" -gt 0 ] && dd if="$dev" bs=1048576 count="$mb" 2>/dev/null
	[ "$rem" -gt 0 ] && dd if="$dev" bs=1048576 skip="$mb" count=1 2>/dev/null | head -c "$rem"
}

verify_gpt_part() {
	local dev_name="$1" want_part="$2" min_bytes="$3"
	local sys="/sys/class/block/$dev_name"
	if [ ! -f "$sys/uevent" ] || ! grep -qx "PARTNAME=$want_part" "$sys/uevent"; then
		echo "FATAL: /dev/$dev_name is NOT PARTNAME=$want_part! Aborting to protect device." >&2
		exit 1
	fi
	local sectors bytes
	sectors="$(cat "$sys/size")"
	bytes=$((sectors * 512))
	if [ "$bytes" -lt "$min_bytes" ]; then
		echo "FATAL: /dev/$dev_name ($want_part) size $bytes < required $min_bytes" >&2
		exit 1
	fi
}

echo "=== [1/4] Checking SoftBank Air 6 eMMC GPT partition layout ==="
verify_gpt_part mmcblk0p15 md1img_a 83886080
verify_gpt_part mmcblk0p16 md1dsp_a 10485760
verify_gpt_part mmcblk0p28 md1img_b 83886080
verify_gpt_part mmcblk0p29 md1dsp_b 10485760
echo "  [OK] Verified GPT: p15=md1img_a, p16=md1dsp_a, p28=md1img_b, p29=md1dsp_b"

ACTIVE_SLOT="$(detect_active_slot)"
case "$SLOT_MODE" in
	active) TARGET_SLOTS="$ACTIVE_SLOT" ;;
	a|b)    TARGET_SLOTS="$SLOT_MODE" ;;
	both)   TARGET_SLOTS="a b" ;;
	*)      echo "ERROR: Invalid --slot '$SLOT_MODE' (use a, b, both, or active)" >&2; exit 1 ;;
esac
echo "  [INFO] Currently booted slot: Slot $ACTIVE_SLOT -> Target slot(s): $TARGET_SLOTS"

echo "=== [2/4] Verifying local md1img & md1dsp SHA-256 before flashing ==="
[ -f "$MD1_IMG" ] || { echo "ERROR: Missing $MD1_IMG" >&2; exit 1; }
[ -f "$DSP_IMG" ] || { echo "ERROR: Missing $DSP_IMG" >&2; exit 1; }

md1_sz="$(wc -c < "$MD1_IMG" | tr -d ' ')"
md1_sha="$(sha256sum "$MD1_IMG" | awk '{print $1}')"
if [ "$md1_sz" != "$EXP_MD1_SIZE" ] || [ "$md1_sha" != "$EXP_MD1_SHA" ]; then
	echo "FATAL: md1img_v86p56.img verification FAILED (size=$md1_sz sha=$md1_sha)" >&2
	exit 1
fi
echo "  [OK] md1img_v86p56.img ($md1_sz B | SHA-256 $md1_sha)"

dsp_sz="$(wc -c < "$DSP_IMG" | tr -d ' ')"
dsp_raw_sha="$(head -c "$EXP_DSP_RAW_SIZE" "$DSP_IMG" | sha256sum | awk '{print $1}')"
if [ "$dsp_sz" != "$EXP_DSP_PAD_SIZE" ] && [ "$dsp_sz" != "$EXP_DSP_RAW_SIZE" ]; then
	echo "FATAL: md1dsp_v86p56.img unexpected size $dsp_sz" >&2
	exit 1
fi
if [ "$dsp_raw_sha" != "$EXP_DSP_RAW_SHA" ]; then
	echo "FATAL: md1dsp_v86p56.img raw payload SHA-256 FAILED ($dsp_raw_sha)" >&2
	exit 1
fi
echo "  [OK] md1dsp_v86p56.img ($dsp_sz B | payload SHA-256 $dsp_raw_sha)"

if [ "$DRY_RUN" = "1" ]; then
	echo "=== [DRY-RUN OK] All GPT & image integrity checks passed; zero bytes written ==="
	exit 0
fi

flash_one_slot() {
	local slot="$1" md_dev dsp_dev got_md got_dsp
	if [ "$slot" = "a" ]; then
		md_dev="/dev/mmcblk0p15"
		dsp_dev="/dev/mmcblk0p16"
	else
		md_dev="/dev/mmcblk0p28"
		dsp_dev="/dev/mmcblk0p29"
	fi
	echo "=== [3/4] Flashing & verifying Slot $slot ($md_dev + $dsp_dev) ==="
	dd if="$MD1_IMG" of="$md_dev" bs=1048576 conv=fsync 2>/dev/null
	dd if="$DSP_IMG" of="$dsp_dev" bs=4096 conv=fsync 2>/dev/null
	sync
	got_md="$(fast_read_bytes "$md_dev" "$EXP_MD1_SIZE" | sha256sum | awk '{print $1}')"
	got_dsp="$(fast_read_bytes "$dsp_dev" "$EXP_DSP_RAW_SIZE" | sha256sum | awk '{print $1}')"
	if [ "$got_md" != "$EXP_MD1_SHA" ]; then
		echo "FATAL: $md_dev readback SHA-256 mismatch ($got_md != $EXP_MD1_SHA)" >&2
		exit 1
	fi
	if [ "$got_dsp" != "$EXP_DSP_RAW_SHA" ]; then
		echo "FATAL: $dsp_dev readback SHA-256 mismatch ($got_dsp != $EXP_DSP_RAW_SHA)" >&2
		exit 1
	fi
	echo "  [OK] Slot $slot readback verified 100% ($md_dev & $dsp_dev)"
}

for s in $TARGET_SLOTS; do
	flash_one_slot "$s"
done

if [ "$RUN_UNLOCK" = "1" ] && [ -f "$SCRIPT_DIR/unlock_air6_nvram.sh" ]; then
	echo "=== [4/4] Running standalone NVRAM / SIMLock / CA unlock script ==="
	sh "$SCRIPT_DIR/unlock_air6_nvram.sh"
else
	echo "=== [4/4] Done! ==="
fi

echo "SUCCESS: Native V86.P56 Modem + DSP flashed and readback-verified."
echo "Reboot the router now (reboot) to load the new baseband."
