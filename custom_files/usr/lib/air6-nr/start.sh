#!/bin/sh
# Air6 universal multi-carrier boot & hot-swap provisioning flow
#  - Every AT command has a hard timeout (never blocks boot or netwatch)
#  - Automatic SoftBank SIMLock (PH-NET PIN / PH-SP PIN) permanent unlock
#  - Full 4-carrier (CMCC / CU / CT / CBN 广电) + HK/MO/TW/JP/Global SIM auto-APN & EDSBP
#  - Excludes N77 on Mainland China (460xx) SIMs so 3.3-3.8GHz C-band always resolves to N78
#  - Preserves user manual enterprise APN on the same SIM; auto-switches on SIM swap
#  - Writes modem RAM tables (FullBand LTE B1/B3/B8/B28/B41/B42 + NR n1/n3/n8/n28/n41 [2496-2690MHz + PA100]/n77/n78/n79 + CA-232 + MML1) once per modem boot
set -u
umask 077
base=/usr/lib/air6-nr
n41_bin=/var/run/.air6_vlt/n41_native_runner
[ -x "$n41_bin" ] || n41_bin="$base/n41_native_runner"
state=/data/air6-nr
worker=/tmp/air6-nr-worker.lock
once=/tmp/air6-nr-attempted
mkdir "$worker" 2>/dev/null || exit 0
trap 'rmdir "$worker" 2>/dev/null' EXIT
mkdir -p "$state" || exit 1
[ -f "$state/boot.log" ] && [ "$(wc -c <"$state/boot.log" 2>/dev/null || echo 0)" -gt 262144 ] && mv -f "$state/boot.log" "$state/boot.log.1"
exec >>"$state/boot.log" 2>&1

log() { logger -t air6-nr "$*"; }

clear_sms_prompt() {
    lua -e 'local n=require("nixio");local s=n.socket("inet","stream");if s then s:setopt("socket","rcvtimeo",1);if s:connect("127.0.0.1",17171) then s:send("\27\r\nAT\r\n");s:recv(256) end;s:close() end' >/dev/null 2>&1 || true
}

kill_stray_mipc() {
    local _p
    for _p in $(ps w 2>/dev/null | awk '/mipc_wan_cli|\/usr\/bin\/atcmd/ && !/awk/ {print $1}'); do
        [ "$_p" = "$$" ] && continue
        kill -9 "$_p" 2>/dev/null || true
    done
}

at() {
    local t txt rc
    t=${2:-15}
    txt=$(timeout -s KILL "$t" mipc_wan_cli --at_cmd "$1" 2>/dev/null | tr -d '\r')
    rc=$?
    if [ "$rc" -eq 137 ] || [ "$rc" -eq 124 ]; then
        kill_stray_mipc
        echo "TIMEOUT $1" >&2
    fi
    if printf '%s\n' "$txt" | grep -q '^> *$'; then
        clear_sms_prompt
        txt=$(timeout -s KILL "$t" mipc_wan_cli --at_cmd "$1" 2>/dev/null | tr -d '\r' || true)
    fi
    printf '%s\n' "$txt"
}

try_auto_pin_unlock() {
    local pin_file=/var/run/.air6_sim_pin raw saved_iccid saved_pin cur_iccid v_out
    [ -f "$pin_file" ] || return 1
    raw=$(head -n 1 "$pin_file" 2>/dev/null | tr -d '\r\n' || true)
    saved_iccid=${raw%%|*}
    saved_pin=${raw#*|}
    case "$saved_pin" in
        [0-9][0-9][0-9][0-9]|[0-9][0-9][0-9][0-9][0-9]|[0-9][0-9][0-9][0-9][0-9][0-9]|[0-9][0-9][0-9][0-9][0-9][0-9][0-9]|[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9]) ;;
        *) rm -f "$pin_file"; return 1 ;;
    esac
    if [ -n "$saved_iccid" ] && [ "$saved_iccid" != "$raw" ]; then
        cur_iccid=$(at "AT+ICCID" 5 | grep -Eo '[0-9]{15,22}' | head -n 1 || true)
        if [ -n "$cur_iccid" ] && [ "$cur_iccid" != "$saved_iccid" ]; then
            log "ICCID changed ($saved_iccid -> $cur_iccid); clearing cached SIM PIN"
            rm -f "$pin_file"
            return 1
        fi
    fi
    log "SIM PIN re-locked (e.g. across CFUN=0/1); re-verifying session SIM PIN..."
    v_out=$(timeout -s KILL 6 mipc_wan_cli --sim_verify_pin "$saved_pin" 2>&1 || true)
    if printf '%s' "$v_out" | grep -qiE "fail|error"; then
        log "Session SIM PIN re-verify failed; clearing cached PIN to protect attempts"
        rm -f "$pin_file"
        return 1
    fi
    sleep 2
    if at "AT+CPIN?" 5 | grep -q "READY"; then
        log "Session SIM PIN re-verified -> SIM READY"
        return 0
    fi
    rm -f "$pin_file"
    return 1
}

wait_sim() { # $1 = seconds
    local i=0 pin_seen=0 cpin_resp
    while [ "$i" -lt "$1" ]; do
        cpin_resp=$(at "AT+CPIN?" 5)
        printf '%s\n' "$cpin_resp" | grep -q "READY" && return 0
        if printf '%s\n' "$cpin_resp" | grep -qE "PH-NET PIN|PH-SP PIN"; then
            log "SoftBank SIMLock detected; executing official SML permanent unlock..."
            rm -f /mnt/vendor/nvdata/md/NVRAM/NVD_DATA/D2A0*
            at 'AT+ESMLCK=0,0,"50603202"' 5 >/dev/null
            at 'AT+ESMLCK=2,0,"50603202"' 5 >/dev/null
            at 'AT+ESMLCK=0,3' 5 >/dev/null
            at 'AT+ESMLCK=2,3' 5 >/dev/null
            sync
            at "AT+CFUN=0" 15 >/dev/null
            at "AT+CFUN=1" 15 >/dev/null
            sleep 2; i=$((i + 2))
            continue
        fi
        if printf '%s\n' "$cpin_resp" | grep -q "SIM PIN"; then
            if try_auto_pin_unlock; then
                return 0
            fi
            pin_seen=$((pin_seen + 1))
            if [ "$pin_seen" -ge 2 ]; then
                log "SIM PIN locked; standing by for user PIN unlock via WebUI"
                return 1
            fi
        elif printf '%s\n' "$cpin_resp" | grep -q "SIM PUK"; then
            log "SIM PUK locked; standing by"
            return 1
        fi
        if [ "$i" -eq 14 ] || [ "$i" -eq 34 ]; then
            if at "AT+CFUN?" 5 | grep -q "+CFUN: *0"; then
                at "AT+EFUN=1" 5 >/dev/null
                at "AT+CFUN=1" 10 >/dev/null
            fi
        fi
        sleep 2; i=$((i + 2))
    done
    return 1
}

lookup_sim_db_apn() {
    # Outputs: apn|auth|user|pass|iptype|roamtype
    local apn_data
    apn_data=$(ql_datacall --apn_provision_by_sim 2>/dev/null || true)
    [ -n "$apn_data" ] || return 1
    (
        . /usr/share/libubox/jshn.sh
        json_load "$apn_data" 2>/dev/null || exit 1
        json_get_var db_apn apn
        json_get_var db_auth auth_type
        json_get_var db_user user
        json_get_var db_pass password
        json_get_var db_proto protocol
        json_get_var db_roam roaming_protocol
        printf '%s|%s|%s|%s|%s|%s\n' \
            "${db_apn:-}" "${db_auth:-0}" "${db_user:-}" "${db_pass:-}" \
            "${db_proto:-3}" "${db_roam:-3}"
    ) 2>/dev/null
}

boot=$(cat /proc/sys/kernel/random/boot_id) || exit 1
boot_dir=$state/$boot
run=$state/$boot${AIR6_RUN_SUFFIX:-}
[ ! -e "$state/disabled" ] && [ ! -e /etc/air6-nr.disabled ] || { log "NR disabled"; exit 0; }
if [ -z "${AIR6_RUN_SUFFIX:-}" ]; then
    [ ! -d "$once" ] && [ ! -f "$boot_dir/completed" ] || exit 0
    mkdir "$once" 2>/dev/null || exit 0
fi
log "flow begin boot=$boot suffix=${AIR6_RUN_SUFFIX:-boot}"

# Prune stale boot journal directories (keep latest 2 previous UUID dirs so /data never fills)
for _old_d in $(ls -1dt "$state"/[0-9a-f]*-[0-9a-f]* 2>/dev/null | tail -n +3); do
    [ "$_old_d" = "$boot_dir" ] && continue
    [ "$_old_d" = "$run" ] && continue
    rm -rf "$_old_d" 2>/dev/null || true
done

# Ensure Linux 6.18 mtk-md-cooling-tx-pwr is unbound before PA100 / n41 activation
if [ -w /sys/bus/platform/drivers/mtk-md-cooling-tx-pwr/unbind ] && [ -e /sys/bus/platform/drivers/mtk-md-cooling-tx-pwr/tx-pwr ]; then
    echo tx-pwr > /sys/bus/platform/drivers/mtk-md-cooling-tx-pwr/unbind 2>/dev/null || true
fi
for _tz in /sys/class/thermal/thermal_zone*; do
    [ -r "$_tz/type" ] && [ -w "$_tz/mode" ] || continue
    case "$(cat "$_tz/type" 2>/dev/null)" in md*) echo disabled > "$_tz/mode" 2>/dev/null || true ;; esac
done

# Wait up to 30s for MD1 CCCI normal state (md1:4), then enable AP software radio with a 10s hard timeout
for _mdw in $(seq 1 15); do
    grep -q "md1:4" /sys/kernel/ccci/boot 2>/dev/null && break
    sleep 2
done
timeout -s KILL 10 mipc_wan_cli --nw_radio_state_set 1 >/dev/null 2>&1 || true

# 0. Shield onboard SoftBank eSIM (Slot 2 / 44100) -> enforce physical Nano-SIM tray (Slot 1), and clear stale cell lock
if at "AT+QUIMSLOT?" 5 | grep -q '+QUIMSLOT: *2'; then
    log "Onboard SoftBank eSIM (QUIMSLOT=2) active; switching permanently to physical Nano-SIM slot (QUIMSLOT=1)"
    at "AT+QUIMSLOT=1" 10 >/dev/null
    rm -f /tmp/air6_modem_cache.json
    sleep 3
fi
at "AT+EMMCHLCK=0" 5 >/dev/null

# 1. Wait for SIM ready; if booting without SIM, exit cleanly (air6-netwatch sim_guard will re-trigger upon insertion)
if ! wait_sim 90; then
    log "SIM not inserted or not ready after 90s; standing by for hot-plug"
    exit 0
fi

imsi=$(at "AT+CIMI" 5 | grep -E '^[0-9]{14,15}$' | head -n 1)
plmn=$(printf '%s' "$imsi" | cut -c1-5)

# 0. Drop a UE-pinned APN profile left behind by a different SIM before doing anything else,
#    so the carrier table below (and the SIM database) take over cleanly after a SIM swap.
pinned_imsi=$(uci -q get network.wan.user_apn_imsi || true)
if [ -n "$pinned_imsi" ] && [ -n "$imsi" ] && [ "$pinned_imsi" != "$imsi" ]; then
    uci -q delete network.wan.user_apn
    uci -q delete network.wan.user_username
    uci -q delete network.wan.user_password
    uci -q delete network.wan.user_auth
    uci -q delete network.wan.user_apn_imsi
    uci -q commit network
    log "dropped pinned APN profile of previous SIM ($pinned_imsi)"
fi

case "$plmn" in
    46000|46002|46004|46007|46008|46013|46020)
        carrier=CMCC; sbp=1; apn=cmnet; auth=0; user=""; pass="" ;;
    46015)
        carrier=CBN;  sbp=1; apn=cbnet; auth=0; user=""; pass="" ;;
    46001|46006|46009|46010)
        carrier=CU;   sbp=2; apn=3gnet; auth=0; user=""; pass="" ;;
    46003|46005|46011|46012)
        carrier=CT;   sbp=3; apn=ctnet; auth=3; user="ctnet@mycdma.cn"; pass="vnet.mobi" ;;
    44020*)
        carrier=SBK;  sbp=50; apn=""; auth=0; user=""; pass="" ;;
    44051)
        # UQ mobile / au (KDDI). The SIM database ships the MVNO row "unod.au-net.ne.jp"
        # (PAP + a per-contract password) which UQ retail SIMs reject with
        # error 1315361 (0x141221); the official retail profile is uqmobile.jp + CHAP.
        carrier=UQ;   sbp=0; apn=uqmobile.jp; auth=3; user="uq@uqmobile.jp"; pass="uq" ;;
    *)
        carrier=GLOBAL; sbp=0; apn=""; auth=0; user=""; pass="" ;;
esac

# 1a. User-defined APN profile set from LuCI (user_apn / user_username / user_password / user_auth).
# This always wins over the built-in carrier table above and over the SIM database below, so any
# MVNO can be brought up from the web UI without patching this script. The profile is scoped to
# the IMSI it was saved on, so swapping SIM cards falls back to the built-in table.
user_apn=$(uci -q get network.wan.user_apn || true)
user_apn_imsi=$(uci -q get network.wan.user_apn_imsi || true)
if [ -n "$user_apn" ] && { [ -z "$user_apn_imsi" ] || [ "$user_apn_imsi" = "$imsi" ]; }; then
    apn="$user_apn"
    user=$(uci -q get network.wan.user_username || true)
    pass=$(uci -q get network.wan.user_password || true)
    auth=$(uci -q get network.wan.user_auth || true)
    case "$auth" in 0|1|2|3) ;; *) auth=0 ;; esac
    carrier=CUSTOM
else
    user_apn=""
fi

sync_carrier_epbseh() {
    # Dynamically query live MD800 AT+EPBSEH=? capability (8-NR n1/n3/n8/n28/n41/n77/n78/n79 + 6-LTE B1/B3/B8/B28/B41/B42)
    # while excluding N77 on Mainland China 460* SIMs unless user saved an explicit band lock.
    local custom_bands cap_raw cgsm cumts clte cnr want_lte want_nr cur_ep
    custom_bands=$(uci -q get network.rf_lock.nr_bands 2>/dev/null || true)
    [ -z "$custom_bands" ] || return 0
    cap_raw=$(at "AT+EPBSEH=?" 5)
    cgsm=$(printf '%s\n' "$cap_raw" | sed -n 's/.*+EPBSEH:[[:space:]]*"\([^"]*\)","\([^"]*\)","\([^"]*\)","\([^"]*\)".*/\1/p' | head -n 1)
    cumts=$(printf '%s\n' "$cap_raw" | sed -n 's/.*+EPBSEH:[[:space:]]*"\([^"]*\)","\([^"]*\)","\([^"]*\)","\([^"]*\)".*/\2/p' | head -n 1)
    clte=$(printf '%s\n' "$cap_raw" | sed -n 's/.*+EPBSEH:[[:space:]]*"\([^"]*\)","\([^"]*\)","\([^"]*\)","\([^"]*\)".*/\3/p' | head -n 1)
    cnr=$(printf '%s\n' "$cap_raw" | sed -n 's/.*+EPBSEH:[[:space:]]*"\([^"]*\)","\([^"]*\)","\([^"]*\)","\([^"]*\)".*/\4/p' | head -n 1)
    [ -n "$cgsm" ] || cgsm="00000002"
    [ -n "$cumts" ] || cumts="00000080"
    [ -n "$clte" ] || clte="0000008100000300"
    case "$cnr" in
        08000085*|08000085*)
            want_lte="$clte"
            case "$plmn" in
                460*) want_nr="080000850000010000006000" ;;
                *)    want_nr="080000850000010000007000" ;;
            esac
            ;;
        *)
            want_lte="$clte"
            case "$plmn" in
                460*) want_nr="080000040000010000006000" ;;
                *)    want_nr="080000040000010000007000" ;;
            esac
            ;;
    esac
    cur_ep=$(at "AT+EPBSEH?" 5)
    if ! printf '%s\n' "$cur_ep" | grep -iq "\"$want_lte\",\"$want_nr\""; then
        at "AT+EPBSEH=\"$cgsm\",\"$cumts\",\"$want_lte\",\"$want_nr\"" 10 >/dev/null
        log "synced EPBSEH: lte=$want_lte nr=$want_nr (carrier=$carrier)"
    fi
}

case "$plmn" in
    460*) target_nr_epbseh="080000040000010000006000" ;;
    *)    target_nr_epbseh="080000040000010000007000" ;;
esac

# For non-mainland carriers, query /etc/default_apn.json via ql_datacall
# (skipped entirely when the user pinned an APN profile in the UI)
if [ -z "$user_apn" ] && { [ "$carrier" = "GLOBAL" ] || [ "$carrier" = "SBK" ]; }; then
    db_row=$(lookup_sim_db_apn || true)
    if [ -n "$db_row" ]; then
        IFS='|' read -r db_apn db_auth db_user db_pass _ _ <<EOF
$db_row
EOF
        if [ -n "$db_apn" ]; then
            apn="$db_apn"
            auth="${db_auth:-0}"
            user="${db_user:-}"
            pass="${db_pass:-}"
        fi
    fi
fi

last=$(cat "$state/last_imsi" 2>/dev/null || true)
sim_changed=0
if [ -n "$imsi" ] && [ "$imsi" != "$last" ]; then
    sim_changed=1
    log "SIM change detected: ${last:-none} -> $imsi ($carrier, plmn=$plmn)"
    echo "$imsi" >"$state/last_imsi"
    # Clear previous SIM's persistent custom cell lock so swapped SIM starts cleanly
    if uci -q get network.rf_lock >/dev/null 2>&1; then
        uci -q delete network.rf_lock
        uci -q commit network
    fi
fi
log "SIM ready plmn=${plmn:-unknown} carrier=$carrier target_sbp=$sbp target_apn=${apn:-<auto>}"

# 1b. Carrier SBP switch
sbp_changed=0
cur_sbp=$(at "AT+EDSBP?" 5 | sed -n 's/^+EDSBP: *\([0-9]*\).*/\1/p')
if [ -n "$sbp" ] && [ -n "$cur_sbp" ] && [ "$cur_sbp" != "$sbp" ]; then
    at "AT+EDSBP=$sbp" 10 >/dev/null
    sbp_changed=1
    log "carrier profile EDSBP $cur_sbp -> $sbp"
fi

# 1c. Automatic WAN APN & auth sync (defaults to pure IPv4 iptype=1 on Linux 6.18 for 400+ Mbps & zero Clash IPv6 blackholes)
user_roam=$(uci -q get network.wan.user_dataroaming || uci -q get network.wan.dataroaming || true)
[ "$user_roam" = "0" ] || user_roam="1"
wan_iptype=$(uci -q get network.wan.user_iptype 2>/dev/null || echo "3")
case "$wan_iptype" in 1|2|3) ;; *) wan_iptype="3" ;; esac
manual_imsi=$(uci -q get network.wan.manual_apn_imsi || true)
if [ -n "$manual_imsi" ] && [ "$manual_imsi" = "$imsi" ] && [ -n "$(uci -q get network.wan.apn || true)" ]; then
    apn=$(uci -q get network.wan.apn || true)
    if [ "$(uci -q get network.wan.dataroaming || true)" != "$user_roam" ] || [ "$(uci -q get network.wan.iptype || true)" != "$wan_iptype" ] || [ "$(uci -q get network.wan.auto_conf || true)" != "0" ]; then
        uci set network.wan.dataroaming="$user_roam"
        uci set network.wan.iptype="$wan_iptype"
        uci set network.wan.iaiptype="$wan_iptype"
        uci set network.wan.roamingtype="$wan_iptype"
        uci set network.wan.iaroamingtype="$wan_iptype"
        uci set network.wan.delegate='0'
        uci set network.wan.mode='1'
        uci set network.wan.ql_monitor='0'
        uci set network.wan.auto_conf='0'
        uci commit network
    fi
    log "preserving user custom APN ($apn) & dataroaming=$user_roam iptype=$wan_iptype for IMSI $imsi"
else
    if [ -n "$manual_imsi" ] && [ "$manual_imsi" != "$imsi" ]; then
        uci -q delete network.wan.manual_apn_imsi
    fi
    cur_apn=$(uci -q get network.wan.apn || true)
    cur_plmn=$(uci -q get network.wan.plmn || true)
    cur_auth=$(uci -q get network.wan.auth || true)
    cur_user=$(uci -q get network.wan.username || true)
    cur_pass=$(uci -q get network.wan.password || true)
    cur_roam=$(uci -q get network.wan.dataroaming || true)
    cur_iptype=$(uci -q get network.wan.iptype || true)
    if [ "$sim_changed" = "1" ] || [ "$cur_apn" != "$apn" ] || [ "$cur_plmn" != "$plmn" ] || [ "$cur_auth" != "$auth" ] || [ "$cur_user" != "$user" ] || [ "$cur_pass" != "$pass" ] || [ "$cur_roam" != "$user_roam" ] || [ "$cur_iptype" != "$wan_iptype" ]; then
        uci set network.wan.proto='ql_datacall'
        uci set network.wan.device='ccmni'
        uci set network.wan.apn="$apn"
        uci set network.wan.iaapn="$apn"
        uci set network.wan.plmn="$plmn"
        uci set network.wan.auth="$auth"
        uci set network.wan.username="$user"
        uci set network.wan.password="$pass"
        uci set network.wan.iptype="$wan_iptype"
        uci set network.wan.iaiptype="$wan_iptype"
        uci set network.wan.roamingtype="$wan_iptype"
        uci set network.wan.iaroamingtype="$wan_iptype"
        uci set network.wan.delegate='0'
        uci set network.wan.mode='1'
        uci set network.wan.ql_monitor='0'
        uci set network.wan.dataroaming="$user_roam"
        uci set network.wan.mtu='1500'
        uci set network.wan.peerdns='1'
        # UQ/au and user-pinned MVNO profiles must never be re-provisioned from the SIM
        # database, otherwise ql_datacall rewrites them with the wrong "unod.au-net.ne.jp" row.
        case "$carrier" in
            UQ|CUSTOM) uci set network.wan.auto_conf='0' ;;
            *)         uci set network.wan.auto_conf='1' ;;
        esac
        uci set network.wan.auto='0'
        uci commit network
        [ -n "$apn" ] && timeout -s KILL 5 mipc_wan_cli --apn_ia_set "$apn" >/dev/null 2>&1 || true
        log "WAN APN provisioned: carrier=$carrier plmn=$plmn apn='${apn}' auth=$auth iptype=$wan_iptype dataroaming=$user_roam"
    fi
fi

# Always enforce auto=0 (so S20network never races META mode) & ql_monitor=0 (so ql_datacall never tears down active 5G WAN)!
if [ "$(uci -q get network.wan.ql_monitor 2>/dev/null)" != "0" ] || [ "$(uci -q get network.wan.mode 2>/dev/null)" != "1" ] || [ "$(uci -q get network.wan.auto 2>/dev/null)" != "0" ]; then
    uci set network.wan.auto='0'
    uci set network.wan.ql_monitor='0'
    uci set network.wan.mode='1'
    uci commit network
fi

# 1d. Always enforce patched NL06_001, 2CC NLCA_001 & remove SoftBank 1CC/SML locks after ccci_fsd boot restore
rm -f /mnt/vendor/nvdata/md/NVRAM/NVD_DATA/D2A0* /mnt/vendor/nvdata/md/NVRAM/NVD_DATA/NR11_001
nl06_seed=/data/NL06_001_patched
[ -f "$nl06_seed" ] || nl06_seed="$base/NL06_001_patched"
if [ -f "$nl06_seed" ] && [ -d /mnt/vendor/nvdata/md/NVRAM/CALIBRAT ]; then
    nl06_src_md5=$(md5sum "$nl06_seed" 2>/dev/null | awk '{print $1}')
    nl06_cur_md5=$(md5sum /mnt/vendor/nvdata/md/NVRAM/CALIBRAT/NL06_001 2>/dev/null | awk '{print $1}')
    if [ -n "$nl06_src_md5" ] && [ "$nl06_cur_md5" != "$nl06_src_md5" ]; then
        cp -f "$nl06_seed" /mnt/vendor/nvdata/md/NVRAM/CALIBRAT/NL06_001
        chmod 644 /mnt/vendor/nvdata/md/NVRAM/CALIBRAT/NL06_001
        sync
        log "restored CALIBRAT/NL06_001 ($nl06_cur_md5 -> $nl06_src_md5); reloading MD1 NVRAM"
        at "AT+CFUN=1,1" 8 >/dev/null || true
        _mi=0
        while [ "$_mi" -lt 22 ]; do
            sleep 1
            _mi=$((_mi + 1))
            [ "$_mi" -ge 6 ] && grep -q "md1:4" /sys/kernel/ccci/boot 2>/dev/null && break
        done
        sleep 2
        wait_sim 30 || true
    fi
fi
nlca_seed=/data/NLCA_001_2cc
[ -f "$nlca_seed" ] || nlca_seed="$base/NLCA_001_2cc"
if [ -f "$nlca_seed" ] && [ -d /mnt/vendor/nvdata/md/NVRAM/NVD_DATA ]; then
    cp -f "$nlca_seed" /mnt/vendor/nvdata/md/NVRAM/NVD_DATA/NLCA_001
    chmod 644 /mnt/vendor/nvdata/md/NVRAM/NVD_DATA/NLCA_001
fi

# Persistent modem NVRAM provisioning (runs on first boot AND whenever carrier SBP or SIM changes)
if [ ! -f "$state/.modem_nv_provisioned_v5" ] || [ "$sbp_changed" = "1" ] || [ "$sim_changed" = "1" ]; then
    log "running persistent modem NVRAM provisioning (CA/MIMO/EPBSEH, sbp_changed=$sbp_changed)"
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
    sync_carrier_epbseh
    [ -x /usr/sbin/nv-ensure ] && /usr/sbin/nv-ensure 57349 >/dev/null 2>&1 || true
    rm -f /mnt/vendor/nvdata/md/NVRAM/NVD_DATA/NR11_001
    touch "$state/.modem_nv_provisioned_v1" "$state/.modem_nv_provisioned_v2" "$state/.modem_nv_provisioned_v3" "$state/.modem_nv_provisioned_v4" "$state/.modem_nv_provisioned_v5"
    sync
fi

saved_erat=$(at "AT+ERAT?" 5 | awk -F, '/^\+ERAT:/ {gsub(/ /,"",$3);gsub(/ /,"",$4);print $3 "," $4}')
printf '%s\n' "$saved_erat" | grep -Eq '^[0-9]+,[0-9]+$' || saved_erat="21,128"

# 2. Native V86.P56 full-band ROM fast path (zero DRAM injection) or fallback to RAM injection on stock/Slot A
n41_status_file="/tmp/air6_n41_status"
epb_cap=$(at 'AT+EPBSEH=?' 5 | grep '^+EPBSEH:' | head -n 1)
if ! "$n41_bin" verify-normal "$state/current" >/dev/null 2>&1 && printf '%s' "$epb_cap" | grep -qi '"0800008500000300","080000850000010000007000"'; then
    md_prof=$(at 'AT+CGMR' 5 | grep -Eo 'V[0-9]+\.P[0-9]+' | head -n 1)
    [ -n "$md_prof" ] || md_prof="V86.P56"
    rm -f "$state/current"
    cal_rc=0
    if "$n41_bin" verify-cal-native >/dev/null 2>&1; then
        log "native fullband+CA modem ROM active ($md_prof, PA15+ETM9+CA218); per-unit RF cal already active"
    else
        log "native fullband+CA modem ROM active ($md_prof); inheriting same-unit factory RF cal (n41/n78/n1/n8 + B3/B28)"
        ifdown wan >/dev/null 2>&1 || true
        ql_datacall --data_call_deact 1 >/dev/null 2>&1 || true
        at "AT+COPS=2" 20 >/dev/null
        at "AT+CFUN=0" 30 >/dev/null
        for _cf in 1 2 3 4 5 6; do
            if at "AT+CFUN?" 5 | grep -Eq '^\+CFUN: *0([^0-9]|$)'; then break; fi
            [ "$_cf" = "3" ] && at "AT+CFUN=0" 20 >/dev/null
            sleep 1
        done
        cal_rc=1
        for _ac in 1 2 3; do
            "$n41_bin" apply-cal-native >/dev/null 2>&1 && { cal_rc=0; break; } || cal_rc=$?
            [ "$cal_rc" = "60" ] && sleep 2 || break
        done
        at "AT+EMETACFG=0" 10 >/dev/null || true
        at "AT+CFUN=1" 30 >/dev/null
        wait_sim 30 || true
        if [ "$cal_rc" = "0" ]; then
            for _vc in 1 2 3; do
                "$n41_bin" verify-cal-native >/dev/null 2>&1 && { cal_rc=0; break; } || cal_rc=$?
                [ "$cal_rc" = "60" ] && sleep 2 || break
            done
        fi
        log "native ROM per-unit RF cal inherit finished (cal_rc=$cal_rc)"
    fi
    if ! at "AT+CFUN?" 5 | grep -Eq '^\+CFUN: *1([^0-9]|$)'; then
        at "AT+CFUN=1" 30 >/dev/null
        wait_sim 30 || true
    fi
    at 'AT+ECASW=1' 5 >/dev/null
    at 'AT+ECAINFO=1' 5 >/dev/null
    sync_carrier_epbseh
    at "AT+ESBP=1,1533,1,1" 10 >/dev/null
    printf 'boot=%s state=native_rom_cal arch=NATIVE_CA218_FULLBAND profile=%s verify_rc=%s carrier=%s ts=%s\n' "$boot" "$md_prof" "$cal_rc" "$carrier" "$(date '+%Y-%m-%d_%H:%M:%S')" >"$n41_status_file"
elif [ -L "$state/current" ] && "$n41_bin" verify-normal "$state/current" >/dev/null 2>&1; then
    md_prof="V86.P56"
    [ -f "$state/current/md_profile" ] && md_prof=$(tr -d '\000\r\n' <"$state/current/md_profile" 2>/dev/null || echo "V86.P56")
    log "modem RAM tables already verified active ($md_prof, FullBand CA-237 + MML1)"
    sync_carrier_epbseh
    printf 'boot=%s state=already_active arch=CA237_FULLBAND profile=%s verify_rc=0 carrier=%s ts=%s\n' "$boot" "$md_prof" "$carrier" "$(date '+%Y-%m-%d_%H:%M:%S')" >"$n41_status_file"
    if [ "$sbp_changed" = "1" ] || [ "$sim_changed" = "1" ]; then
        at "AT+COPS=2" 20 >/dev/null
        at "AT+ERAT=3,0" 10 >/dev/null
        "$n41_bin" refresh-ca "$state/current" >/dev/null 2>&1 || log "refresh-ca warning"
        at "AT+ERAT=$saved_erat" 10 >/dev/null
        at "AT+ESBP=1,1533,1,1" 10 >/dev/null
    fi
elif [ -L "$state/current" ] && [ -f "$state/current/accepted.bin" ] && "$n41_bin" upgrade-ca "$state/current" >/dev/null 2>&1; then
    md_prof="V86.P56"
    [ -f "$state/current/md_profile" ] && md_prof=$(tr -d '\000\r\n' <"$state/current/md_profile" 2>/dev/null || echo "V86.P56")
    log "upgraded active modem RAM tables in-place to FullBand CA-237 + MML1 ($md_prof)"
    sync_carrier_epbseh
    at "AT+COPS=2" 20 >/dev/null
    at "AT+ERAT=3,0" 10 >/dev/null
    "$n41_bin" refresh-ca "$state/current" >/dev/null 2>&1 || log "refresh-ca warning"
    at "AT+ERAT=$saved_erat" 10 >/dev/null
    at "AT+ESBP=1,1533,1,1" 10 >/dev/null
    verify_rc=0
    "$n41_bin" verify-normal "$state/current" >/dev/null 2>&1 || verify_rc=$?
    printf 'boot=%s state=upgraded arch=CA237_FULLBAND profile=%s verify_rc=%s carrier=%s ts=%s\n' "$boot" "$md_prof" "$verify_rc" "$carrier" "$(date '+%Y-%m-%d_%H:%M:%S')" >"$n41_status_file"
else
    mkdir -p "$run" /tmp/air6-b3-apply.lock
    rm -rf "$run/native" "$run/native.log"
    ln -sfn "$run/native" "$state/current"
    # Guarantee zero stray mipc_wan_cli (running via ld-musl-aarch64) holds /dev/ttyCMIPC6 before entering META mode
    kill_stray_mipc
    sleep 1
    ifdown wan >/dev/null 2>&1 || true
    ql_datacall --data_call_deact 1 >/dev/null 2>&1 || true
    at "AT+COPS=2" 20 >/dev/null
    at "AT+CFUN=0" 30 >/dev/null
    cfun_settled=0
    for _cf in 1 2 3 4 5 6; do
        if at "AT+CFUN?" 5 | grep -Eq '^\+CFUN: *0([^0-9]|$)'; then
            cfun_settled=1
            break
        fi
        [ "$_cf" = "3" ] && at "AT+CFUN=0" 20 >/dev/null
        sleep 1
    done
    apply_rc=1
    for _try in 1 2; do
        kill_stray_mipc
        [ ! -f "$run/native/modem_restart_required" ] && rm -rf "$run/native"
        if "$n41_bin" apply-rf-off "$base/n41_derived_rx.profile" "$run/native" >>"$run/native.log" 2>&1; then
            apply_rc=0
            break
        else
            apply_rc=$?
        fi
        fail_code=$(hexdump -e '1/4 "%d"' "$run/native/failure_code.bin" 2>/dev/null || true)
        log "apply-rf-off attempt $_try failed (rc=$apply_rc fail_code=${fail_code:-none} cfun_settled=$cfun_settled)"
        if [ "$_try" = "1" ] && [ "$cfun_settled" = "0" ]; then
            kill_stray_mipc
            at "AT+EMETACFG=0" 10 >/dev/null || true
            at "AT+CFUN=0" 20 >/dev/null
            sleep 2
            at "AT+CFUN?" 5 | grep -Eq '^\+CFUN: *0([^0-9]|$)' && cfun_settled=1
        else
            break
        fi
    done
    rmdir /tmp/air6-b3-apply.lock 2>/dev/null || true
    if [ "$apply_rc" != "0" ]; then
        fail_code=$(hexdump -e '1/4 "%d"' "$run/native/failure_code.bin" 2>/dev/null || true)
        printf 'boot=%s state=apply_fail arch=CA237_FULLBAND apply_rc=%s fail_code=%s cfun_settled=%s carrier=%s ts=%s\n' "$boot" "$apply_rc" "${fail_code:-unknown}" "$cfun_settled" "$carrier" "$(date '+%Y-%m-%d_%H:%M:%S')" >"$n41_status_file"
        log "apply-rf-off warning (rc=$apply_rc fail_code=${fail_code:-unknown}); cleaning failed journal and restoring stock radio"
        rm -f "$state/current"
        rm -rf "$run/native"
        kill_stray_mipc
        sleep 1
        at "AT+EMETACFG=0" 10 >/dev/null
        at "AT+CFUN=1" 30 >/dev/null
        wait_sim 20 || true
        [ -n "$apn" ] && timeout -s KILL 5 mipc_wan_cli --apn_ia_set "$apn" >/dev/null 2>&1 || true
        at "AT+COPS=0" 20 >/dev/null
        ifup wan >/dev/null 2>&1 || true
        exit 0
    fi
    at "AT+CFUN=1" 30 >/dev/null
    wait_sim 30 || true
    at "AT+COPS=2" 20 >/dev/null
    at 'AT+ECASW=1' 5 >/dev/null
    at 'AT+ECAINFO=1' 5 >/dev/null
    sync_carrier_epbseh
    at "AT+ERAT=3,0" 10 >/dev/null
    "$n41_bin" refresh-ca "$run/native" >>"$run/native.log" 2>&1 || log "refresh-ca warning"
    at "AT+ERAT=$saved_erat" 10 >/dev/null
    at "AT+ESBP=1,1533,1,1" 10 >/dev/null
    verify_rc=0
    "$n41_bin" verify-normal "$run/native" >>"$run/native.log" 2>&1 || { verify_rc=$?; log "verify-normal warning (rc=$verify_rc)"; }
    "$n41_bin" release-lifetime "$run/native" >>"$run/native.log" 2>&1 || true
    md_prof="V86.P56"
    [ -f "$run/native/md_profile" ] && md_prof=$(tr -d '\000\r\n' <"$run/native/md_profile" 2>/dev/null || echo "V86.P56")
    printf 'boot=%s state=applied arch=CA237_FULLBAND profile=%s verify_rc=%s cfun_settled=%s carrier=%s ts=%s\n' "$boot" "$md_prof" "$verify_rc" "$cfun_settled" "$carrier" "$(date '+%Y-%m-%d_%H:%M:%S')" >"$n41_status_file"
fi

# 3. Restore user's persistent cell lock (if enabled for this exact SIM, with 20s unreachable auto-failsafe),
#    otherwise use free automatic registration, re-ensure IA APN after any COPS=2, then bring data up.
rf_persist=$(uci -q get network.rf_lock.cell_lock_persist || true)
rf_imsi=$(uci -q get network.rf_lock.imsi || true)
rf_arfcn=$(uci -q get network.rf_lock.cell_arfcn || true)
rf_pci=$(uci -q get network.rf_lock.cell_pci || true)
rf_ltype=$(uci -q get network.rf_lock.cell_lock_type || true)
rf_act=$(uci -q get network.rf_lock.cell_act || true)
rf_lock_src=$(uci -q get network.rf_lock.lock_source || true)
rf_auto100=$(uci -q get network.rf_lock.auto_prefer_100m || true)
[ "$rf_ltype" = "0" ] || rf_ltype="2"
[ "$rf_act" = "7" ] || rf_act="11"
applied_persist_lock=0
rm -f /tmp/air6-auto-100m.active
if [ "$rf_persist" = "1" ] && [ -n "$rf_arfcn" ] && [ "$rf_arfcn" -gt 0 ] 2>/dev/null \
   && { [ -z "$rf_imsi" ] || [ "$rf_imsi" = "$imsi" ]; }; then
    if [ -n "$rf_pci" ] && [ "$rf_pci" -ge 0 ] 2>/dev/null && [ "$rf_pci" -le 1007 ] 2>/dev/null; then
        lock_cmd="AT+EMMCHLCK=1,${rf_act},0,${rf_arfcn},${rf_pci},${rf_ltype}"
    else
        lock_cmd="AT+EMMCHLCK=1,${rf_act},0,${rf_arfcn},,${rf_ltype}"
    fi
    if at "$lock_cmd" 5 | grep -q "OK"; then
        applied_persist_lock=1
        [ "$rf_lock_src" = "auto_100m" ] && printf '%s\n' "$rf_arfcn" >/tmp/air6-auto-100m.active
        log "restored persistent cell lock: $lock_cmd (source=${rf_lock_src:-manual})"
    else
        at "AT+EMMCHLCK=0" 5 >/dev/null
    fi
else
    at "AT+EMMCHLCK=0" 5 >/dev/null
fi
[ -n "$apn" ] && timeout -s KILL 5 mipc_wan_cli --apn_ia_set "$apn" >/dev/null 2>&1 || true
at "AT+COPS=0" 20 >/dev/null
reg=0
max_wait=30
[ "$applied_persist_lock" = "1" ] && max_wait=10
for i in $(seq 1 "$max_wait"); do
    if at "AT+C5GREG?" 5 | grep -Eq '^\+C5GREG: *[0-9]+,(1|5)(,|$)' ||
       at "AT+CEREG?" 5 | grep -Eq '^\+CEREG: *[0-9]+,(1|5)(,|$)'; then
        reg=1; break
    fi
    sleep 2
done
if [ "$reg" = "0" ] && [ "$applied_persist_lock" = "1" ]; then
    log "persistent cell lock ($rf_arfcn/${rf_pci:-any}) unreachable at boot -> auto-unlocking failsafe"
    at "AT+EMMCHLCK=0" 5 >/dev/null
    rm -f /tmp/air6-auto-100m.active
    at "AT+COPS=0" 20 >/dev/null
    for i in $(seq 1 20); do
        if at "AT+C5GREG?" 5 | grep -Eq '^\+C5GREG: *[0-9]+,(1|5)(,|$)' ||
           at "AT+CEREG?" 5 | grep -Eq '^\+CEREG: *[0-9]+,(1|5)(,|$)'; then
            reg=1; break
        fi
        sleep 2
    done
fi

# 3b. Safe 5G-A 100MHz primary carrier preference (Mode 2 frequency-only + strict signal & reachability rollback).
#     Avoids getting trapped on 60MHz load-balance layers (e.g. CMCC 533070) where 2CC/3CC CA rarely triggers.
#     Falls back to AT+ECELL whenever MD800 is in RRC_IDLE right after attach (when EDMFAPP=6,4 returns empty).
if [ "$reg" = "1" ] && [ "$applied_persist_lock" = "0" ] && [ "$rf_auto100" != "0" ]; then
    pref100_arfcn=""
    pref100_band=""
    case "$carrier" in
        CMCC|CBN) pref100_arfcn="504990"; pref100_band="41" ;;
        CU)       pref100_arfcn="633984"; pref100_band="78" ;;
        CT)       pref100_arfcn="627264"; pref100_band="78" ;;
    esac
    if [ -n "$pref100_arfcn" ]; then
        pcc_line=$(at "AT+EDMFAPP=6,4" 5 | grep '"NR PCC"' | head -n 1 || true)
        pcc_arfcn=$(printf '%s\n' "$pcc_line" | awk -F, '{gsub(/[ "]/,"",$6); print $6}')
        pcc_bwc=$(printf '%s\n' "$pcc_line" | awk -F, '{gsub(/[ "]/,"",$7); print $7}')
        if [ -z "$pcc_arfcn" ]; then
            ecell_line=$(at "AT+ECELL" 5 | grep '+ECELL:' | head -n 1 || true)
            pcc_act=$(printf '%s\n' "$ecell_line" | awk -F, '{gsub(/[ "]/,"",$2); print $2}')
            if [ "$pcc_act" = "11" ]; then
                pcc_arfcn=$(printf '%s\n' "$ecell_line" | awk -F, '{gsub(/[ "]/,"",$16); print $16}')
                pcc_bwc=""
            fi
        fi
        cur_nr_hex=$(at "AT+EPBSEH?" 5 | awk -F'"' '/\+EPBSEH:/ {print tolower($8); exit}')
        band_allowed=1
        if [ -n "$cur_nr_hex" ]; then
            if [ "$pref100_band" = "41" ]; then
                ch=$(printf '%s' "$cur_nr_hex" | awk '{print substr($0,14,1)}')
                case "$ch" in 1|3|5|7|9|b|d|f) ;; *) band_allowed=0 ;; esac
            elif [ "$pref100_band" = "78" ]; then
                ch=$(printf '%s' "$cur_nr_hex" | awk '{print substr($0,21,1)}')
                case "$ch" in 2|3|6|7|a|b|e|f) ;; *) band_allowed=0 ;; esac
            fi
        fi
        if [ "$band_allowed" = "1" ] && [ -n "$pcc_arfcn" ]; then
            is_already_100=0
            if [ "$pcc_arfcn" = "$pref100_arfcn" ]; then
                is_already_100=1
            elif [ -n "$pcc_bwc" ] && [ "$pcc_bwc" -ge 11 ] 2>/dev/null; then
                is_already_100=1
            elif [ "$pref100_band" = "41" ] && [ "$pcc_arfcn" -ge 499200 ] 2>/dev/null && [ "$pcc_arfcn" -le 526999 ] 2>/dev/null; then
                is_already_100=1
            elif [ "$pref100_band" = "78" ] && [ "$pcc_arfcn" -ge 620000 ] 2>/dev/null && [ "$pcc_arfcn" -le 640000 ] 2>/dev/null; then
                is_already_100=1
            fi
            if [ "$is_already_100" = "1" ]; then
                if at "AT+EMMCHLCK=1,11,0,${pcc_arfcn},,2" 5 | grep -q "OK"; then
                    printf '%s\n' "$pcc_arfcn" >/tmp/air6-auto-100m.active
                    log "auto-100MHz: already on 100MHz PCC ($pcc_arfcn, bwc=${pcc_bwc:-ecell}); anchored Mode 2 frequency-only"
                fi
            else
                log "auto-100MHz: PCC $pcc_arfcn (bwc=${pcc_bwc:-ecell}) < 100MHz -> testing carrier anchor $pref100_arfcn (Mode 2)"
                if at "AT+EMMCHLCK=1,11,0,${pref100_arfcn},,2" 5 | grep -q "OK"; then
                    at "AT+CFUN=4" 10 >/dev/null
                    sleep 1
                    at "AT+CFUN=1" 15 >/dev/null
                    pref_reg=0
                    for _pi in 1 2 3 4 5 6 7 8 9 10; do
                        sleep 2
                        if at "AT+C5GREG?" 5 | grep -Eq '^\+C5GREG: *[0-9]+,(1|5)(,|$)'; then
                            pref_reg=1; break
                        fi
                    done
                    pref_ok=0
                    new_arfcn=""
                    new_rsrp=""
                    if [ "$pref_reg" = "1" ]; then
                        new_pcc=$(at "AT+EDMFAPP=6,4" 5 | grep '"NR PCC"' | head -n 1 || true)
                        new_arfcn=$(printf '%s\n' "$new_pcc" | awk -F, '{gsub(/[ "]/,"",$6); print $6}')
                        new_rsrp=$(at "AT+EDMFAPP=6,10" 5 | grep '"NR PCC"' | head -n 1 | awk -F, '{gsub(/[ "]/,"",$6); print $6}')
                        if [ -z "$new_arfcn" ] || [ -z "$new_rsrp" ]; then
                            ec2=$(at "AT+ECELL" 5 | grep '+ECELL:' | head -n 1 || true)
                            ec2_act=$(printf '%s\n' "$ec2" | awk -F, '{gsub(/[ "]/,"",$2); print $2}')
                            if [ "$ec2_act" = "11" ]; then
                                [ -z "$new_arfcn" ] && new_arfcn=$(printf '%s\n' "$ec2" | awk -F, '{gsub(/[ "]/,"",$16); print $16}')
                                if [ -z "$new_rsrp" ]; then
                                    ec2_s1=$(printf '%s\n' "$ec2" | awk -F, '{gsub(/[ "]/,"",$8); print $8}')
                                    if [ -n "$ec2_s1" ] && [ "$ec2_s1" -ge 0 ] 2>/dev/null && [ "$ec2_s1" -lt 255 ] 2>/dev/null; then
                                        new_rsrp=$((ec2_s1 - 156))
                                    fi
                                fi
                            fi
                        fi
                        if [ -z "$new_arfcn" ] || [ "$new_arfcn" = "$pref100_arfcn" ]; then
                            if [ -z "$new_rsrp" ] || [ "$new_rsrp" -ge -108 ] 2>/dev/null; then
                                pref_ok=1
                            fi
                        fi
                    fi
                    if [ "$pref_ok" = "1" ]; then
                        printf '%s\n' "$pref100_arfcn" >/tmp/air6-auto-100m.active
                        log "auto-100MHz: anchored on $pref100_arfcn (rsrp=${new_rsrp:-ok} dBm, Mode 2 CA-friendly)"
                    else
                        log "auto-100MHz: $pref100_arfcn unavailable or weak (reg=$pref_reg arfcn=${new_arfcn:-?} rsrp=${new_rsrp:-?}) -> rolling back to EMMCHLCK=0"
                        at "AT+EMMCHLCK=0" 5 >/dev/null
                        rm -f /tmp/air6-auto-100m.active
                        at "AT+CFUN=4" 10 >/dev/null
                        sleep 1
                        at "AT+CFUN=1" 15 >/dev/null
                        for _ri in 1 2 3 4 5 6 7 8 9 10; do
                            sleep 2
                            if at "AT+C5GREG?" 5 | grep -Eq '^\+C5GREG: *[0-9]+,(1|5)(,|$)' ||
                               at "AT+CEREG?" 5 | grep -Eq '^\+CEREG: *[0-9]+,(1|5)(,|$)'; then
                                break
                            fi
                        done
                    fi
                fi
            fi
        else
            log "auto-100MHz: skipped (band_allowed=$band_allowed pcc_arfcn=${pcc_arfcn:-none} carrier=$carrier)"
        fi
    fi
fi
log "registration=$reg"
at 'AT+CPMS="MT","MT","MT"' 5 >/dev/null
at 'AT+CMGF=0' 5 >/dev/null
at 'AT+CIREG=2' 5 >/dev/null
if ! grep -q '"imsUserDisabled"[[:space:]]*:[[:space:]]*true' /etc/wind/telephony_state.json 2>/dev/null; then
    timeout -s KILL 5 mipc_wan_cli --ims_set_config 3 >/dev/null 2>&1 || true
fi
[ -x /www/cgi-bin/air6-api ] && /usr/bin/lua /www/cgi-bin/air6-api --sync-sms >/dev/null 2>&1 || true
ql_datacall --check_ia "${apn:-}" "$wan_iptype" "$wan_iptype" "${user:-}" "${pass:-}" "${auth:-0}" "0xfffdffff" "$user_roam" >/dev/null 2>&1 || true
if [ "$user_roam" = "0" ] && timeout -s KILL 5 mipc_wan_cli --show_register_status 2>/dev/null | grep -q "ROAMING"; then
    log "Data roaming is disabled by user while registered on ROAMING network; keeping WAN data down"
    ql_datacall --data_call_deact 1 >/dev/null 2>&1 || true
    ifdown wan >/dev/null 2>&1 || true
else
    ifdown wan >/dev/null 2>&1 || true
    sleep 1
    /etc/init.d/mtk_netagent restart >/dev/null 2>&1 || true
    sleep 1
    ifup wan >/dev/null 2>&1 || true
fi
sleep 2
if [ -f "$nlca_seed" ] && [ -d /mnt/vendor/nvdata/md/NVRAM/NVD_DATA ]; then
    cp -f "$nlca_seed" /mnt/vendor/nvdata/md/NVRAM/NVD_DATA/NLCA_001
    chmod 644 /mnt/vendor/nvdata/md/NVRAM/NVD_DATA/NLCA_001
fi
rm -f /mnt/vendor/nvdata/md/NVRAM/NVD_DATA/NR11_001 /tmp/air6_modem_cache.json

mkdir -p "$boot_dir" "$run"
printf "ok\n" >"$boot_dir/completed"
printf "ok\n" >"$run/completed"
sync
log "flow completed boot=$boot carrier=$carrier"
