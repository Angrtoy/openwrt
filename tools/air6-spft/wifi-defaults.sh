#!/bin/sh
# Auto-initialize QWRT Wi-Fi 7 (MT7990 / mt7996e) BE19000 + True Multi-Link Operation (MLO) AP
# v4: 5GHz-Anchored Dual-Band MLO + IEEE 802.11be RNR Beacon Discovery + Universal 2.4G WPA2-CCMP
[ "$ACTION" = "add" ] || exit 0
[ -f /etc/.qwrt_wifi_mlo_v4 ] && exit 0
[ -f /etc/.air6-ota-preserved-config ] && [ -s /etc/config/wireless ] && exit 0

# mac80211 leaves disabled OpenWrt AP placeholders on a clean boot.
# Leave every other existing AP configuration under the owner's control.
has_existing_ap() {
	local saved sec ssid encryption
	saved="$(uci -q show wireless 2>/dev/null)" || { [ -s /etc/config/wireless ]; return; }
	for sec in $(printf '%s\n' "$saved" | sed -n 's/^wireless\.\([^.=]*\)=wifi-iface$/\1/p'); do
		case "$sec" in
			default_radio[0-9]*) ;;
			*) return 0 ;;
		esac
		ssid="$(uci -q get "wireless.$sec.ssid")"
		encryption="$(uci -q get "wireless.$sec.encryption")"
		[ "$ssid" = "OpenWrt" ] || return 0
		[ "$encryption" = "none" ] || [ "$encryption" = "owe" ] || return 0
		[ "$(uci -q get "wireless.$sec.disabled")" = "1" ] || return 0
		[ -z "$(uci -q get "wireless.$sec.key")" ] || return 0
	done
	return 1
}

apply_factory_wifi() {
	/sbin/wifi reload >/dev/null 2>&1 || /sbin/wifi up >/dev/null 2>&1 || return 1
	touch /etc/.qwrt_wifi_initialized /etc/.qwrt_wifi_mlo_v2 /etc/.qwrt_wifi_mlo_v3 /etc/.qwrt_wifi_mlo_v4 || return 1
	rm -f /etc/.qwrt_wifi_reload_pending
}

(
	sleep 2
	init_lock=/tmp/air6-wifi-defaults.lock
	mkdir "$init_lock" 2>/dev/null || exit 0
	trap 'rmdir "$init_lock"' EXIT
	trap 'exit 1' HUP INT TERM
	[ -f /etc/.qwrt_wifi_mlo_v4 ] && exit 0
	[ -f /etc/.air6-ota-preserved-config ] && [ -s /etc/config/wireless ] && exit 0
	if [ -f /etc/.qwrt_wifi_reload_pending ]; then
		apply_factory_wifi
		exit $?
	fi
	has_existing_ap && exit 0
	/bin/board_detect 2>/dev/null || true
	/sbin/wifi config 2>/dev/null || true
	grep -q "config wifi-device" /etc/config/wireless 2>/dev/null || exit 0
	has_existing_ap && exit 0

	# Do not mark a partially enumerated multi-radio board as initialized.
	for band in 2g 5g; do
		uci -q show wireless | grep -q "\.band='$band'$" || exit 0
	done

	# A fresh install uses a unique password. Read it over the wired LAN.
	wifi_key="$(dd if=/dev/urandom bs=16 count=1 2>/dev/null | hexdump -v -e '1/1 "%02x"')"
	[ "${#wifi_key}" = 32 ] || exit 1
	r2g=""
	r5g=""
	for r in 0 1 2; do
		band="$(uci -q get wireless.radio${r}.band 2>/dev/null || true)"
		[ -n "$band" ] || continue
		case "$band" in
			2g)
				r2g="radio${r}"
				uci -q batch <<EOF
set wireless.radio${r}.country='CN'
set wireless.radio${r}.channel='6'
set wireless.radio${r}.htmode='EHT20'
set wireless.radio${r}.noscan='0'
set wireless.radio${r}.txpower='20'
set wireless.radio${r}.cell_density='0'
set wireless.radio${r}.disabled='0'
set wireless.default_radio${r}.ssid='QWRT_2.4G'
set wireless.default_radio${r}.encryption='psk2+ccmp'
set wireless.default_radio${r}.ieee80211w='0'
set wireless.default_radio${r}.key='$wifi_key'
set wireless.default_radio${r}.ocv='0'
set wireless.default_radio${r}.rnr='1'
set wireless.default_radio${r}.ieee80211k='1'
set wireless.default_radio${r}.bss_transition='1'
set wireless.default_radio${r}.disassoc_low_ack='0'
set wireless.default_radio${r}.skip_inactivity_poll='1'
set wireless.default_radio${r}.wpa_group_rekey='86400'
set wireless.default_radio${r}.wpa_master_rekey='86400'
set wireless.default_radio${r}.multicast_to_unicast='0'
set wireless.default_radio${r}.disabled='0'
EOF
				;;
			5g)
				r5g="radio${r}"
				uci -q batch <<EOF
set wireless.radio${r}.country='CN'
set wireless.radio${r}.channel='36'
set wireless.radio${r}.htmode='EHT160'
set wireless.radio${r}.txpower='22'
set wireless.radio${r}.cell_density='0'
set wireless.radio${r}.disabled='0'
set wireless.default_radio${r}.ssid='QWRT_5G'
set wireless.default_radio${r}.encryption='sae-mixed'
set wireless.default_radio${r}.ieee80211w='1'
set wireless.default_radio${r}.key='$wifi_key'
set wireless.default_radio${r}.ocv='0'
set wireless.default_radio${r}.rnr='1'
set wireless.default_radio${r}.ieee80211k='1'
set wireless.default_radio${r}.bss_transition='1'
set wireless.default_radio${r}.disassoc_low_ack='0'
set wireless.default_radio${r}.skip_inactivity_poll='1'
set wireless.default_radio${r}.wpa_group_rekey='86400'
set wireless.default_radio${r}.wpa_master_rekey='86400'
set wireless.default_radio${r}.multicast_to_unicast='0'
set wireless.default_radio${r}.disabled='0'
EOF
				;;
			6g)
				uci -q set wireless.radio${r}.country='CN' 2>/dev/null || true
				uci -q set wireless.default_radio${r}.disabled='1' 2>/dev/null || true
				;;
		esac
	done

	# Configure Unified Native IEEE 802.11be Wi-Fi 7 MLO MLD AP (managed by Air6 MLO LuCI page; keep the independent APs during CAC)
	if [ -n "$r2g" ] && [ -n "$r5g" ]; then
		uci -q delete wireless.mld_ap0 2>/dev/null || true
		uci -q delete wireless.air6_mlo 2>/dev/null || true
		uci -q set wireless.air6_mlo='wifi-iface'
		uci -q set wireless.air6_mlo.air6_owner='air6-mlo-v1'
		uci -q add_list wireless.air6_mlo.device="$r2g"
		uci -q add_list wireless.air6_mlo.device="$r5g"
		uci -q set wireless.air6_mlo.network='lan'
		uci -q set wireless.air6_mlo.mode='ap'
		uci -q set wireless.air6_mlo.ifname='air6-mld'
		uci -q set wireless.air6_mlo.mlo='1'
		uci -q set wireless.air6_mlo.ssid='QWRT_MLO'
		uci -q set wireless.air6_mlo.encryption='sae'
		uci -q set wireless.air6_mlo.ieee80211w='2'
		uci -q set wireless.air6_mlo.sae_pwe='2'
		uci -q set wireless.air6_mlo.ocv='0'
		uci -q set wireless.air6_mlo.rnr='1'
		uci -q set wireless.air6_mlo.ieee80211k='1'
		uci -q set wireless.air6_mlo.bss_transition='1'
		uci -q set wireless.air6_mlo.disassoc_low_ack='0'
		uci -q set wireless.air6_mlo.skip_inactivity_poll='1'
		uci -q set wireless.air6_mlo.wpa_group_rekey='86400'
		uci -q set wireless.air6_mlo.wpa_master_rekey='86400'
		uci -q set wireless.air6_mlo.multicast_to_unicast='0'
		uci -q set wireless.air6_mlo.hidden='0'
		uci -q set wireless.air6_mlo.key="$wifi_key"
		uci -q set wireless.air6_mlo.disabled='0'
		uci -q reorder wireless.air6_mlo=0
		uci -q set air6_mlo.config='config'
		uci -q set air6_mlo.config.enabled='1'
		uci -q set air6_mlo.config.exclusive='0'
		uci -q set air6_mlo.config.snapshots='{}'
		uci -q set air6_mlo.config.iface_snapshots='{}'
		uci -q commit air6_mlo || exit 1
	fi

	uci -q commit wireless || exit 1
	touch /etc/.qwrt_wifi_reload_pending || exit 1
	sync
	apply_factory_wifi
) </dev/null >/dev/null 2>&1 &
exit 0
