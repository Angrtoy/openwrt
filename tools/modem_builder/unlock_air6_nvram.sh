#!/bin/sh
# ==============================================================================
# SoftBank Air 6 (MT6990 / T830) — Standalone Modem Unlock & NVRAM Provisioner
#
# Use this script ONLY when flashing our native V86.P56 md1img_b + md1dsp_b
# onto stock or third-party firmware that does NOT include air6-md-guard/start.sh.
# (Not needed if you flashed the full Angrtoy/openwrt firmware — it runs automatically!)
#
# What it unlocks on the router (without touching IMEI or factory RF calibration):
#   1. Switches onboard SoftBank eSIM (QUIMSLOT=2) -> physical Nano-SIM (QUIMSLOT=1)
#   2. Clears SoftBank SIMLock (D2A0* + AT+ESMLCK) and 1CC cap (NR11_001)
#   3. Seeds missing CALIBRAT/NL06_001 & NVD_DATA/NLCA_001 without replacing existing records
#   4. Enables 5G SA 2CC-4CC CA / UL CA / 4x4 MIMO (AT+ESBP) & full-band AT+EPBSEH
# ==============================================================================
set -u

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"

at() {
	timeout -s KILL "${2:-10}" mipc_wan_cli --at_cmd "$1" 2>/dev/null | tr -d '\r'
}

echo "=== [1/4] Checking MD1 state & switching physical Nano-SIM slot ==="
if ! grep -q "md1:4" /sys/kernel/ccci/boot 2>/dev/null; then
	echo "[WARN] MD1 is not in ready state (md1:4) yet; waiting 10s..."
	sleep 10
fi
if at "AT+QUIMSLOT?" 5 | grep -q '+QUIMSLOT: *2'; then
	echo "  -> Switching QUIMSLOT 2 (SoftBank eSIM) -> 1 (Physical Nano-SIM)"
	at "AT+QUIMSLOT=1" 10 >/dev/null
	sleep 3
fi
at "AT+EMMCHLCK=0" 5 >/dev/null

echo "=== [2/4] Removing SoftBank SIMLock & 1CC NVRAM restrictions ==="
rm -f /mnt/vendor/nvdata/md/NVRAM/NVD_DATA/D2A0* /mnt/vendor/nvdata/md/NVRAM/NVD_DATA/NR11_001 2>/dev/null || true
if at "AT+CPIN?" 5 | grep -qE "PH-NET PIN|PH-SP PIN"; then
	echo "  -> SoftBank SIMLock detected; applying permanent SML unlock..."
	at 'AT+ESMLCK=0,0,"50603202"' 5 >/dev/null
	at 'AT+ESMLCK=2,0,"50603202"' 5 >/dev/null
	at 'AT+ESMLCK=0,3' 5 >/dev/null
	at 'AT+ESMLCK=2,3' 5 >/dev/null
	sync
	at "AT+CFUN=0" 15 >/dev/null
	at "AT+CFUN=1" 15 >/dev/null
	sleep 3
fi

echo "=== [3/4] Provisioning NL06_001 & NLCA_001 (if bundled alongside script) ==="
seed_missing_nv_record() {
	local target="$1" name="$2" expected_size="$3" cand tmp
	[ -d "${target%/*}" ] || return 0
	if [ -e "$target" ] || [ -L "$target" ]; then
		echo "  -> Preserved existing ${target##*/}"
		return 0
	fi
	for cand in "$SCRIPT_DIR/nvram/$name" "$SCRIPT_DIR/../nvram/$name" "$SCRIPT_DIR/../../nvdata_patch/$name"; do
		[ -f "$cand" ] && [ "$(wc -c <"$cand")" -eq "$expected_size" ] || continue
		tmp=$(mktemp "${target%/*}/.${target##*/}.XXXXXX") || return 1
		if cp "$cand" "$tmp" && cmp -s "$cand" "$tmp" && chmod 644 "$tmp" && ln -T "$tmp" "$target"; then
			rm -f "$tmp"
			echo "  -> Installed missing ${target##*/}"
			return 0
		fi
		rm -f "$tmp"
		if [ -e "$target" ] || [ -L "$target" ]; then
			echo "  -> Preserved existing ${target##*/}"
			return 0
		fi
		echo "  -> Could not seed missing ${target##*/}" >&2
		return 1
	done
	return 0
}
seed_missing_nv_record /mnt/vendor/nvdata/md/NVRAM/CALIBRAT/NL06_001 NL06_001_patched 17380 || exit 1
seed_missing_nv_record /mnt/vendor/nvdata/md/NVRAM/NVD_DATA/NLCA_001 NLCA_001_2cc 3328 || exit 1
sync || exit 1

echo "=== [4/4] Enabling 5G SA CA (2CC-4CC) & full-band AT+EPBSEH ==="
imsi="$(at "AT+CIMI" 5 | grep -E '^[0-9]{14,15}$' | head -n 1 || true)"
plmn="$(printf '%s' "$imsi" | cut -c1-5)"
case "$plmn" in
	46000|46002|46004|46007|46008|46013|46015|46020) sbp=1 ;;
	46001|46006|46009|46010) sbp=2 ;;
	46003|46005|46011|46012) sbp=3 ;;
	44020*) sbp=50 ;;
	*) sbp=0 ;;
esac
at "AT+EDSBP=$sbp" 10 >/dev/null
at 'AT+EGMC=1,"NR_CAP_UPDATE",0' 10 >/dev/null
for feat in SBP_NR_CA SBP_NR_UL_CA SBP_NR_DL_2CC SBP_NR_DL_3CC SBP_NR_DL_4CC \
	SBP_NR_FR1_DL_CA SBP_NR_INTRA_BAND_CA SBP_NR_INTER_BAND_CA SBP_NR_CA_SUPPORT \
	SBP_NR_SRS_TX_SWITCH SBP_NR_UL_MIMO SBP_NR_DL_4X4_MIMO SBP_NR_VONR \
	SBP_LTE_CA SBP_CA_SUPPORT SBP_ELTE_CA SBP_ENDC SBP_NR_SA_CA SBP_DISABLE_NR_CA_RESTRICT; do
	at "AT+ESBP=5,\"$feat\",1" 5 >/dev/null
done
at 'AT+ESBP=5,"SBP_NR_CA_MAX_CC_FR1_NUM",4' 5 >/dev/null
at 'AT+ECASW=1' 5 >/dev/null
at 'AT+ECAINFO=1' 5 >/dev/null
case "$plmn" in
	460*) at 'AT+EPBSEH="00000002","00000080","0800008500000300","080000850000010000006000"' 10 >/dev/null ;;
	*)    at 'AT+EPBSEH="00000002","00000080","0800008500000300","080000850000010000007000"' 10 >/dev/null ;;
esac
rm -f /mnt/vendor/nvdata/md/NVRAM/NVD_DATA/NR11_001 2>/dev/null || true
sync

echo "=== Done! Current baseband capability ==="
at "AT+CGMR" 5
at "AT+EPBSEH=?" 5
at "AT+EPBSEH?" 5
echo "Please reboot the router (or run AT+CFUN=1,1) for NVRAM changes to fully apply."
