#!/bin/sh
# Air6 Single B native V86.P56 modem. Preserve calibrated radio firmware.
set -u
umask 077
base=/usr/lib/air6-nr
n41_bin=/var/run/.air6_vlt/n41_native_runner
[ -x "$n41_bin" ] || n41_bin="$base/n41_native_runner"
state=/data/air6-nr
worker=/tmp/air6-nr-worker.lock
once=/tmp/air6-nr-attempted
auto_anchor_file=/tmp/air6-auto-100m.active
rf_policy_lock=/tmp/air6-cell-policy.lock
rf_policy_locked=0
mkdir "$worker" 2>/dev/null || exit 0
trap '[ "$rf_policy_locked" != "1" ] || rf_release_policy_lock; rmdir "$worker" 2>/dev/null' EXIT
mkdir -p "$state" || exit 1
[ -f "$state/boot.log" ] && [ "$(wc -c <"$state/boot.log" 2>/dev/null || echo 0)" -gt 262144 ] && mv -f "$state/boot.log" "$state/boot.log.1"
exec >>"$state/boot.log" 2>&1

log() { logger -t air6-nr "$*"; }

clear_sms_prompt() {
    lua -e 'local n=require("nixio");local s=n.socket("inet","stream");if s then s:setopt("socket","rcvtimeo",1);if s:connect("127.0.0.1",17171) then s:send("\27\r\nAT\r\n");s:recv(256) end;s:close() end' >/dev/null 2>&1 || true
}

at() {
    local t txt rc
    t=${2:-15}
    txt=$(timeout -s KILL "$t" mipc_wan_cli --at_cmd "$1" 2>/dev/null) || { log 'Modem request timed out or failed'; return 0; }
    txt=$(printf '%s' "$txt" | tr -d '\r')
    if printf '%s\n' "$txt" | grep -q '^> *$'; then
        clear_sms_prompt
        txt=$(timeout -s KILL "$t" mipc_wan_cli --at_cmd "$1" 2>/dev/null | tr -d '\r' || true)
    fi
    printf '%s\n' "$txt"
}

rf_at_ok() {
    grep -Eq '^[[:space:]]*OK[[:space:]]*$'
}

rf_lock_readback() {
    at 'AT+EMMCHLCK?' 5 | awk -F, '
        /^[[:space:]]*(ERROR|\+CME ERROR)(:|[[:space:]]|$)/ { error = 1 }
        /^[[:space:]]*\+EMMCHLCK:/ {
            replies++
            sub(/^[[:space:]]*\+EMMCHLCK:[[:space:]]*/, "", $1)
            for (i = 1; i <= 6; i++) {
                sub(/^[[:space:]]*/, "", $i)
                sub(/[[:space:]]*$/, "", $i)
            }
            if ($1 == "0") { value = "0"; next }
            if ($5 == "-1" || $5 == "65535") $5 = ""
            if ($1 != "1" || $2 !~ /^[0-9]+$/ || $4 !~ /^[0-9]+$/ || $4 + 0 <= 0 ||
                ($5 != "" && ($5 !~ /^[0-9]+$/ || $5 + 0 > ($2 == "7" ? 503 : 1007))) ||
                ($6 != "" && $6 !~ /^[0-9]+$/)) next
            value = sprintf("1,%d,%d,%s,%s", $2, $4, $5, $6)
        }
        END {
            if (replies == 1 && !error && value != "") print value
            else if (replies > 0) print "unknown"
        }'
}

rf_auto_lock_matches() {
    # Some modem revisions omit the mode on frequency-only readback.
    case "$1" in "1,11,$2,,2"|"1,11,$2,,") return 0 ;; *) return 1 ;; esac
}

rf_set_auto_anchor() {
    local frequency="$1" reply
    rf_auto_sent=0
    [ "$(rf_lock_readback)" = "0" ] || return 1
    # Record ownership before IPC so a lost acknowledgement or interruption is recoverable.
    (set -C; printf '%s\n' "$frequency" >"$auto_anchor_file") || return 1
    rf_auto_sent=1
    reply=$(at "AT+EMMCHLCK=1,11,0,${frequency},,2" 5)
    rf_auto_lock_matches "$(rf_lock_readback)" "$frequency" || return 1
    if ! printf '%s\n' "$reply" | rf_at_ok; then
        log "Automatic cell lock at $frequency confirmed by modem readback after missing acknowledgement"
    fi
    return 0
}

rf_clear_auto_anchor() {
    local frequency current reply
    [ -s "$auto_anchor_file" ] || return 1
    frequency=$(head -n 1 "$auto_anchor_file")
    case "$frequency" in ''|*[!0-9]*) return 1 ;; esac
    current=$(rf_lock_readback)
    case "$current" in
        0) rm -f "$auto_anchor_file"; return ;;
        "1,11,$frequency,,2"|"1,11,$frequency,,") ;;
        "") [ "${1:-}" = "just_sent" ] || return 1 ;;
        unknown) return 1 ;;
        1,*) rm -f "$auto_anchor_file"; return 1 ;;
    esac
    reply=$(at 'AT+EMMCHLCK=0' 5)
    current=$(rf_lock_readback)
    case "$current" in
        0)
            if ! printf '%s\n' "$reply" | rf_at_ok; then
                log "Automatic cell lock cleared according to modem readback after missing acknowledgement"
            fi
            rm -f "$auto_anchor_file"
            ;;
        ""|unknown|"1,11,$frequency,,2"|"1,11,$frequency,,") return 1 ;;
        1,*) rm -f "$auto_anchor_file"; return 1 ;;
    esac
}

rf_wait_registration() {
    local attempts="$1" rat="${2:-any}"
    while [ "$attempts" -gt 0 ]; do
        if at 'AT+C5GREG?' 5 | grep -Eq '^\+C5GREG: *[0-9]+,(1|5)(,|$)' ||
           { [ "$rat" = "any" ] && at 'AT+CEREG?' 5 | grep -Eq '^\+CEREG: *[0-9]+,(1|5)(,|$)'; }; then
            return 0
        fi
        attempts=$((attempts - 1))
        [ "$attempts" -eq 0 ] || sleep 2
    done
    return 1
}

rf_release_policy_lock() {
    if [ "$rf_policy_locked" = "1" ] && [ "$(cat "$rf_policy_lock/owner" 2>/dev/null)" = "$$" ]; then
        rm -f "$rf_policy_lock/owner"
        rmdir "$rf_policy_lock" 2>/dev/null || true
    fi
    rf_policy_locked=0
}

wait_sim() { # $1 = seconds
    local i=0 pin_seen=0 cpin_resp
    while [ "$i" -lt "$1" ]; do
        cpin_resp=$(at "AT+CPIN?" 5)
        printf '%s\n' "$cpin_resp" | grep -q "READY" && return 0
        if printf '%s\n' "$cpin_resp" | grep -qE 'PIN|PUK|NOT INSERTED'; then
            log 'SIM absent or locked; waiting for operator'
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

# Wait up to 30s for MD1 CCCI normal state (md1:4), then enable AP software radio with a 10s hard timeout
for _mdw in $(seq 1 15); do
    grep -q "md1:4" /sys/kernel/ccci/boot 2>/dev/null && break
    sleep 2
done
radio_enabled() {
    timeout -s KILL 4 mipc_wan_cli --nw_radio_state_get 2>/dev/null |
        grep -Eq '(^|[^[:alnum:]_])(MIPC_NW_)?RADIO_STATE_ON([^[:alnum:]_]|$)'
}
if [ "${AIR6_RUN_SUFFIX:-}" = -hotplug ]; then
    radio_enabled || exit 1
else
    timeout -s KILL 10 mipc_wan_cli --nw_radio_state_set 1 >/dev/null 2>&1 || true
fi

# 1. Wait for SIM ready; if booting without SIM, exit cleanly (air6-sim-watch will re-trigger upon insertion)
if ! wait_sim 90; then
    log "SIM not inserted or not ready after 90s; standing by for hot-plug"
    exit 0
fi

imsi=""
for _imsi_try in 1 2 3; do
    imsi=$(at "AT+CIMI" 5 | grep -E '^[0-9]{14,15}$' | head -n 1)
    [ -z "$imsi" ] || break
    [ "$_imsi_try" = "3" ] || sleep 1
done
if [ -z "$imsi" ] && { [ -n "$(uci -q get network.wan.user_apn_imsi || true)" ] ||
                        [ -n "$(uci -q get network.wan.manual_apn_imsi || true)" ]; }; then
    log "SIM identity unavailable; deferring provisioning to preserve the existing SIM-specific APN"
    [ -n "${AIR6_RUN_SUFFIX:-}" ] || rmdir "$once" 2>/dev/null || true
    exit 0
fi
[ -n "$imsi" ] || { log "SIM identity pending"; exit 1; }
plmn=$(printf '%s' "$imsi" | cut -c1-5)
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
        carrier=UQ;   sbp=0; apn=uqmobile.jp; auth=3; user="uq@uqmobile.jp"; pass="uq" ;;
    *)
        carrier=GLOBAL; sbp=0; apn=""; auth=0; user=""; pass="" ;;
esac

rf_epbseh_masks() {
    awk -F'"' '
        /^[[:space:]]*(ERROR|\+CME ERROR)(:|[[:space:]]|$)/ { error = 1 }
        /^[[:space:]]*\+EPBSEH:/ {
            replies++
            if (NF != 9 || $1 !~ /^[[:space:]]*\+EPBSEH:[[:space:]]*$/ ||
                $3 !~ /^[[:space:]]*,[[:space:]]*$/ || $5 !~ /^[[:space:]]*,[[:space:]]*$/ ||
                $7 !~ /^[[:space:]]*,[[:space:]]*$/ || $9 !~ /^[[:space:]]*$/) next
            for (i = 2; i <= 8; i += 2) if ($i !~ /^[0-9A-Fa-f]+$/) next
            if (length($2) > 8 || length($4) > 8 || length($6) > 16 || length($8) > 24 ||
                length($6) % 8 || length($8) % 8) next
            value = tolower($2 "," $4 "," $6 "," $8)
        }
        END { if (replies == 1 && !error && value != "") print value }'
}

sync_carrier_epbseh() {
    local custom_bands cap cgsm cumts clte cnr want cur reply
    custom_bands=$(uci -q get network.rf_lock.nr_bands 2>/dev/null || true)
    [ -z "$custom_bands" ] || return 0

    cap=$(at 'AT+EPBSEH=?' 5 | rf_epbseh_masks)
    cur=$(at 'AT+EPBSEH?' 5 | rf_epbseh_masks)
    if [ -z "$cap" ] || [ -z "$cur" ]; then
        log "EPBSEH capability or current masks unconfirmed; preserving current band policy"
        return 1
    fi
    IFS=, read -r cgsm cumts clte cnr <<EOF
$cap
EOF
    if ! printf '%s\n' "$clte" | grep -q '[1-9a-f]' || ! printf '%s\n' "$cnr" | grep -q '[1-9a-f]'; then
        log "EPBSEH returned an empty LTE or NR capability mask; preserving current band policy"
        return 1
    fi
    case "$plmn" in
        460*)
            # Avoid the N77/N78 overlap when N78 is available. Keep N77 on N77-only hardware.
            # They are the two low bits of this digit in the third 32-bit word.
            cnr=$(printf '%s\n' "$cnr" | awk '{
                digit = substr($0, 21, 1)
                value = index("0123456789abcdef", digit) - 1
                if (length($0) >= 24 && value % 4 == 3)
                    $0 = substr($0, 1, 20) substr("0123456789abcdef", value, 1) substr($0, 22)
                print
            }') ;;
    esac
    want="$cgsm,$cumts,$clte,$cnr"
    [ "$cur" != "$want" ] || return 0

    reply=$(at "AT+EPBSEH=\"$cgsm\",\"$cumts\",\"$clte\",\"$cnr\"" 10)
    if [ "$(at 'AT+EPBSEH?' 5 | rf_epbseh_masks)" != "$want" ]; then
        log "EPBSEH write was not confirmed by readback (carrier=$carrier)"
        return 1
    fi
    if ! printf '%s\n' "$reply" | rf_at_ok; then
        log "EPBSEH confirmed by modem readback after missing acknowledgement"
    fi
    log "synced EPBSEH: lte=$clte nr=$cnr (carrier=$carrier)"
}

case "$plmn" in
    460*) target_nr_epbseh="080000040000010000006000" ;;
    *)    target_nr_epbseh="080000040000010000007000" ;;
esac

# For non-mainland carriers, query /etc/default_apn.json via ql_datacall
if [ "$carrier" = "GLOBAL" ] || [ "$carrier" = "SBK" ]; then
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
    log "SIM change detected ($carrier, plmn=$plmn)"
    # Clear previous SIM's persistent custom cell lock so swapped SIM starts cleanly
    if [ -n "$last" ] && uci -q get network.rf_lock >/dev/null 2>&1; then
        uci -q delete network.rf_lock
        uci -q commit network
    fi
fi
log "SIM ready plmn=${plmn:-unknown} carrier=$carrier target_sbp=$sbp target_apn=${apn:-<auto>}"

# 1b. Carrier SBP switch
sbp_changed=0
sbp_unconfirmed=0
cur_sbp=$(at "AT+EDSBP?" 5 | sed -n 's/^+EDSBP: *\([0-9]*\).*/\1/p')
if [ -n "$sbp" ] && [ -n "$cur_sbp" ] && [ "$cur_sbp" != "$sbp" ]; then
    at "AT+EDSBP=$sbp" 10 >/dev/null
    after_sbp=$(at "AT+EDSBP?" 5 | sed -n 's/^+EDSBP: *\([0-9]*\).*/\1/p')
    if [ "$after_sbp" = "$sbp" ]; then
        sbp_changed=1
        log "carrier profile EDSBP $cur_sbp -> $sbp"
    else
        sbp_unconfirmed=1
        log "Carrier profile EDSBP switch not confirmed by modem readback"
    fi
fi

# 1c. Automatic WAN APN & auth sync (with IMSI-scoped user pinned profile override)
user_roam=$(uci -q get network.wan.user_dataroaming || uci -q get network.wan.dataroaming || true)
[ "$user_roam" = "0" ] || user_roam="1"
wan_iptype=$(uci -q get network.wan.user_iptype 2>/dev/null || echo "3")
case "$wan_iptype" in 1|2|3) ;; *) wan_iptype="3" ;; esac

pinned_apn=$(uci -q get network.wan.user_apn 2>/dev/null || true)
pinned_imsi=$(uci -q get network.wan.user_apn_imsi 2>/dev/null || true)
if [ -n "$pinned_imsi" ] && [ -n "$imsi" ] && [ "$pinned_imsi" != "$imsi" ]; then
    log "SIM changed; dropping previous SIM pinned APN profile"
    for _pk in user_apn user_apn_imsi user_username user_password user_auth user_iptype manual_apn_imsi; do
        uci -q delete "network.wan.$_pk" || true
    done
    uci -q commit network || true
    pinned_apn=""
    pinned_imsi=""
    wan_iptype="3"
fi

if [ -n "$pinned_apn" ] && { [ -z "$pinned_imsi" ] || [ "$pinned_imsi" = "$imsi" ]; }; then
    carrier="CUSTOM"
    apn="$pinned_apn"
    user=$(uci -q get network.wan.user_username 2>/dev/null || true)
    pass=$(uci -q get network.wan.user_password 2>/dev/null || true)
    auth=$(uci -q get network.wan.user_auth 2>/dev/null || echo "0")
    case "$auth" in 0|1|2|3) ;; *) auth="0" ;; esac
fi

manual_imsi=$(uci -q get network.wan.manual_apn_imsi || true)
manual_apn=$(uci -q get network.wan.apn || true)
if [ "$carrier" != "CUSTOM" ] && [ -n "$manual_imsi" ] && [ "$manual_imsi" = "$imsi" ] && [ -n "$manual_apn" ]; then
    apn="$manual_apn"
    user=$(uci -q get network.wan.username 2>/dev/null || true)
    pass=$(uci -q get network.wan.password 2>/dev/null || true)
    auth=$(uci -q get network.wan.auth 2>/dev/null || echo "0")
    case "$auth" in 0|1|2|3) ;; *) auth="0" ;; esac
    if [ "$(uci -q get network.wan.dataroaming || true)" != "$user_roam" ] || [ "$(uci -q get network.wan.iptype || true)" != "$wan_iptype" ] || [ "$(uci -q get network.wan.auto_conf || true)" != "0" ]; then
        uci set network.wan.dataroaming="$user_roam"
        uci set network.wan.iptype="$wan_iptype"
        uci set network.wan.iaiptype="$wan_iptype"
        uci set network.wan.roamingtype="$wan_iptype"
        uci set network.wan.iaroamingtype="$wan_iptype"
        uci set network.wan.auto_conf='0'
        uci set network.wan.delegate='0'
        uci set network.wan.mode='1'
        uci set network.wan.ql_monitor='0'
        uci commit network
    fi
    log "preserving the active SIM's custom APN (auth=$auth dataroaming=$user_roam iptype=$wan_iptype)"
else
    if [ -n "$imsi" ] && [ -n "$manual_imsi" ] && [ "$manual_imsi" != "$imsi" ]; then
        uci -q delete network.wan.manual_apn_imsi
    fi
    want_autoconf='1'
    if [ "$carrier" = "UQ" ] || [ "$carrier" = "CUSTOM" ]; then
        want_autoconf='0'
    fi
    cur_apn=$(uci -q get network.wan.apn || true)
    cur_plmn=$(uci -q get network.wan.plmn || true)
    cur_auth=$(uci -q get network.wan.auth || true)
    cur_user=$(uci -q get network.wan.username || true)
    cur_pass=$(uci -q get network.wan.password || true)
    cur_roam=$(uci -q get network.wan.dataroaming || true)
    cur_iptype=$(uci -q get network.wan.iptype || true)
    cur_autoconf=$(uci -q get network.wan.auto_conf || true)
    if [ "$sim_changed" = "1" ] || [ "$cur_apn" != "$apn" ] || [ "$cur_plmn" != "$plmn" ] || [ "$cur_auth" != "$auth" ] || [ "$cur_user" != "$user" ] || [ "$cur_pass" != "$pass" ] || [ "$cur_roam" != "$user_roam" ] || [ "$cur_iptype" != "$wan_iptype" ] || [ "$cur_autoconf" != "$want_autoconf" ]; then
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
        uci set network.wan.auto_conf="$want_autoconf"
        uci set network.wan.auto='0'
        uci commit network
        [ -n "$apn" ] && timeout -s KILL 5 mipc_wan_cli --apn_ia_set "$apn" >/dev/null 2>&1 || true
        log "WAN APN provisioned: carrier=$carrier plmn=$plmn apn='${apn}' auth=$auth auto_conf=$want_autoconf iptype=$wan_iptype dataroaming=$user_roam"
    fi
fi

# Always enforce auto=0 (so S20network never races META mode) & ql_monitor=0 (so ql_datacall never tears down active 5G WAN)!
if [ "$(uci -q get network.wan.ql_monitor 2>/dev/null)" != "0" ] || [ "$(uci -q get network.wan.mode 2>/dev/null)" != "1" ] || [ "$(uci -q get network.wan.auto 2>/dev/null)" != "0" ]; then
    uci set network.wan.auto='0'
    uci set network.wan.ql_monitor='0'
    uci set network.wan.mode='1'
    uci commit network
fi

# Native modem is already provisioned. Do not rewrite NVRAM during SIM handling.
printf 'boot=%s state=native_rom_cal profile=V86.P56\n' "$boot" >/tmp/air6_n41_status
# 3. Restore user's persistent cell lock (if enabled for this exact SIM, with 20s unreachable auto-failsafe),
#    otherwise use free automatic registration, re-ensure IA APN after any COPS=2, then bring data up.
if mkdir "$rf_policy_lock" 2>/dev/null; then
    if printf '%s\n' "$$" >"$rf_policy_lock/owner"; then
        rf_policy_locked=1
    else
        rm -f "$rf_policy_lock/owner"
        rmdir "$rf_policy_lock" 2>/dev/null || true
    fi
fi
if [ "$rf_policy_locked" != "1" ]; then
    log "Cell policy is being updated by another process; keeping its selection"
fi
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
pci_limit=1007
[ "$rf_act" != "7" ] || pci_limit=503
applied_persist_lock=0
rf_manual_requested=0
if [ "$rf_policy_locked" = "1" ] && [ "$rf_persist" = "1" ] && [ -n "$rf_arfcn" ] && [ "$rf_arfcn" -gt 0 ] 2>/dev/null \
   && { [ -z "$rf_imsi" ] || [ "$rf_imsi" = "$imsi" ]; }; then
    lock_cmd="AT+EMMCHLCK=1,${rf_act},0,${rf_arfcn},${rf_pci},${rf_ltype}"
    if [ -n "$rf_pci" ] && { ! [ "$rf_pci" -ge 0 ] 2>/dev/null || ! [ "$rf_pci" -le "$pci_limit" ] 2>/dev/null; }; then
        rf_manual_requested=1
        log "Saved cell policy has an invalid PCI; leaving current lock untouched"
    elif [ "$rf_lock_src" = "auto_100m" ]; then
        if [ -f "$auto_anchor_file" ]; then
            rf_clear_auto_anchor || log "Previous automatic lock could not be cleared before restoring the saved preference"
        fi
        if [ "$lock_cmd" != "AT+EMMCHLCK=1,11,0,${rf_arfcn},,2" ]; then
            log "Saved automatic cell policy does not describe an NR Mode 2 frequency-only lock"
        elif rf_set_auto_anchor "$rf_arfcn"; then
            applied_persist_lock=1
        elif [ "$rf_auto_sent" = "1" ]; then
            rf_clear_auto_anchor just_sent || log "Saved automatic lock state unconfirmed; retaining recovery marker if still owned"
        fi
    else
        rf_manual_requested=1
        manual_expected="1,$rf_act,$rf_arfcn,$rf_pci,$rf_ltype"
        manual_reply=$(at "$lock_cmd" 5)
        manual_readback=$(rf_lock_readback)
        if [ "$manual_readback" = "$manual_expected" ]; then
            # A confirmed user selection supersedes automatic ownership.
            rm -f "$auto_anchor_file"
            applied_persist_lock=1
            if ! printf '%s\n' "$manual_reply" | rf_at_ok; then
                log "Saved manual cell lock confirmed by modem readback after missing acknowledgement"
            fi
        else
            log "Saved manual cell lock could not be confirmed; preserving current ownership"
        fi
    fi
    if [ "$applied_persist_lock" = "1" ]; then
        log "restored persistent cell lock: $lock_cmd (source=${rf_lock_src:-manual})"
    fi
elif [ "$rf_policy_locked" = "1" ] && [ -f "$auto_anchor_file" ]; then
    rf_clear_auto_anchor || log "Previous automatic lock state unconfirmed; retaining recovery marker if still owned"
fi
[ -n "$apn" ] && timeout -s KILL 5 mipc_wan_cli --apn_ia_set "$apn" >/dev/null 2>&1 || true
if [ "$rf_policy_locked" = "1" ] && ! rf_wait_registration 1; then at "AT+COPS=0" 20 >/dev/null; fi
reg=0
max_wait=30
[ "$applied_persist_lock" = "1" ] && max_wait=10
if rf_wait_registration "$max_wait"; then reg=1; fi
if [ "$reg" = "0" ] && [ "$applied_persist_lock" = "1" ]; then
    log "persistent cell lock ($rf_arfcn/${rf_pci:-any}) unreachable at boot; trying unlocked registration"
    if [ "$rf_lock_src" = "auto_100m" ]; then
        rf_clear_auto_anchor && applied_persist_lock=0
    else
        manual_readback=$(rf_lock_readback)
        if [ "$manual_readback" = "$manual_expected" ]; then
            at 'AT+EMMCHLCK=0' 5 >/dev/null
            manual_readback=$(rf_lock_readback)
        fi
        if [ "$manual_readback" = "0" ]; then
            rm -f "$auto_anchor_file"
            applied_persist_lock=0
        fi
    fi
    if [ "$applied_persist_lock" = "0" ]; then
        at "AT+COPS=0" 20 >/dev/null
        if rf_wait_registration 20; then reg=1; fi
    else
        log "persistent cell lock could not be verified as cleared"
    fi
fi

# 3b. Prefer a 100 MHz primary carrier only when comparable live samples support it.
rf_pcc_identity() {
    awk -F, '
        /^\+EDMFAPP:/ && $2 == 4 && $3 ~ /^ *"NR PCC" *$/ {
            for (i = 4; i <= 7; i++) {
                gsub(/[[:space:]"]/, "", $i)
                if ($i !~ /^[0-9]+$/) exit
            }
            if ($4 + 0 > 0 && $5 + 0 <= 1007 && $6 + 0 > 0)
                printf "%d,%d,%d,%d\n", $4, $5, $6, $7
            exit
        }'
}

rf_pcc_rsrp() {
    local reference="$1" rsrp observed
    [ -n "$reference" ] || return 1
    rsrp=$(at "AT+EDMFAPP=6,10" 5 | awk -F, '
        /^\+EDMFAPP:/ && $2 == 10 && $3 ~ /^ *"NR PCC" *$/ {
            gsub(/[[:space:]"]/, "", $6)
            if ($6 ~ /^-[0-9]+$/ && $6 + 0 >= -140 && $6 + 0 <= -40)
                printf "%d\n", $6
            exit
        }')
    [ -n "$rsrp" ] || return 1
    # The signal row has no PCI or ARFCN, so bracket it with identical PCC readings.
    observed=$(at "AT+EDMFAPP=6,4" 5 | rf_pcc_identity)
    [ "$observed" = "$reference" ] || return 1
    printf '%s\n' "$rsrp"
}

if [ "$rf_policy_locked" = "1" ] && [ "$reg" = "1" ] && [ "$applied_persist_lock" = "0" ] && [ "$rf_manual_requested" = "0" ] &&
   [ ! -e "$auto_anchor_file" ] && [ "$rf_auto100" = "1" ]; then
    pref100_arfcn=""
    pref100_band=""
    case "$carrier" in
        CMCC|CBN) pref100_arfcn="504990"; pref100_band="41" ;;
        CU)       pref100_arfcn="633984"; pref100_band="78" ;;
        CT)       pref100_arfcn="627264"; pref100_band="78" ;;
    esac
    if [ -n "$pref100_arfcn" ]; then
        carrier_snapshot=$(at "AT+EDMFAPP=6,4" 5)
        pcc_identity=$(printf '%s\n' "$carrier_snapshot" | rf_pcc_identity)
        pcc_arfcn=$(printf '%s\n' "$pcc_identity" | cut -d, -f3)
        pcc_bwc=$(printf '%s\n' "$pcc_identity" | cut -d, -f4)
        # NR SCC rows encode DL state in field 4 and DL PRB allocation in field 15.
        scc_traffic=$(printf '%s\n' "$carrier_snapshot" | awk -F, '
            /^\+EDMFAPP:/ && $2 == 4 && $3 ~ /^ *"NR SCC [0-9]+" *$/ &&
            $4 == 2 && $8 ~ /^ *[0-9]+ *$/ && $8 > 0 && $15 ~ /^ *[0-9]+ *$/ && $15 > 0 {
                print 1; exit
            }')
        cur_nr_hex=$(at "AT+EPBSEH?" 5 | awk -F'"' '/\+EPBSEH:/ {print tolower($8); exit}')
        band_allowed=0
        if [ "$pref100_band" = "41" ]; then
            ch=$(printf '%s' "$cur_nr_hex" | awk '{print substr($0,14,1)}')
            case "$ch" in 1|3|5|7|9|b|d|f) band_allowed=1 ;; esac
        elif [ "$pref100_band" = "78" ]; then
            ch=$(printf '%s' "$cur_nr_hex" | awk '{print substr($0,21,1)}')
            case "$ch" in 2|3|6|7|a|b|e|f) band_allowed=1 ;; esac
        fi
        if [ "$band_allowed" = "1" ] && [ -n "$pcc_identity" ]; then
            if [ "$scc_traffic" = "1" ]; then
                log "auto-100MHz: secondary carrier is carrying downlink traffic; keeping current selection"
            elif [ "$pcc_bwc" = "11" ] || [ "$pcc_bwc" = "12" ]; then
                log "auto-100MHz: already on a measured 100 MHz PCC ($pcc_arfcn); keeping current selection"
            elif [ "$pcc_arfcn" = "$pref100_arfcn" ]; then
                log "auto-100MHz: candidate $pref100_arfcn already selected without a measured 100 MHz bandwidth; skipping lock"
            elif ! baseline_rsrp=$(rf_pcc_rsrp "$pcc_identity"); then
                log "auto-100MHz: serving PCC signal could not be verified; keeping current selection"
            else
                min_candidate_rsrp=$((baseline_rsrp - 6))
                log "auto-100MHz: PCC $pcc_arfcn at $baseline_rsrp dBm; testing candidate $pref100_arfcn"
                if rf_set_auto_anchor "$pref100_arfcn"; then
                    reg=0
                    at "AT+CFUN=4" 10 >/dev/null
                    sleep 1
                    at "AT+CFUN=1" 15 >/dev/null
                    pref_reg=0
                    sleep 2
                    if rf_wait_registration 10 nr; then pref_reg=1; fi
                    pref_ok=0
                    new_arfcn=""
                    new_band=""
                    new_bwc=""
                    new_rsrp=""
                    if [ "$pref_reg" = "1" ]; then
                        new_pcc=$(at "AT+EDMFAPP=6,4" 5 | rf_pcc_identity)
                        new_band=$(printf '%s\n' "$new_pcc" | cut -d, -f1)
                        new_arfcn=$(printf '%s\n' "$new_pcc" | cut -d, -f3)
                        new_bwc=$(printf '%s\n' "$new_pcc" | cut -d, -f4)
                        if [ "$new_arfcn" = "$pref100_arfcn" ] && [ "$new_band" = "$pref100_band" ] &&
                           { [ "$new_bwc" = "11" ] || [ "$new_bwc" = "12" ]; }; then
                            if new_rsrp=$(rf_pcc_rsrp "$new_pcc") &&
                               [ "$new_rsrp" -ge -108 ] && [ "$new_rsrp" -ge "$min_candidate_rsrp" ]; then
                                pref_ok=1
                            fi
                        fi
                    fi
                    if [ "$pref_ok" = "1" ] && rf_auto_lock_matches "$(rf_lock_readback)" "$pref100_arfcn"; then
                        reg=1
                        log "auto-100MHz: anchored on $pref100_arfcn (rsrp=$new_rsrp dBm, 100 MHz PCC)"
                    else
                        log "auto-100MHz: candidate $pref100_arfcn rejected (reg=$pref_reg arfcn=${new_arfcn:-?} bwc=${new_bwc:-?} rsrp=${new_rsrp:-?} baseline=$baseline_rsrp); clearing trial lock"
                        if rf_clear_auto_anchor just_sent; then
                            at "AT+CFUN=4" 10 >/dev/null
                            sleep 1
                            at "AT+CFUN=1" 15 >/dev/null
                            sleep 2
                            if rf_wait_registration 10; then reg=1; fi
                        else
                            log "auto-100MHz: trial lock clear unconfirmed; leaving recovery marker if still owned"
                        fi
                    fi
                elif [ "$rf_auto_sent" = "1" ]; then
                    reg=0
                    if rf_clear_auto_anchor just_sent; then
                        if rf_wait_registration 10; then reg=1; fi
                    else
                        log "auto-100MHz: lock setup and clear unconfirmed; leaving recovery marker if still owned"
                    fi
                fi
            fi
        else
            log "auto-100MHz: skipped (band_allowed=$band_allowed pcc_arfcn=${pcc_arfcn:-none} carrier=$carrier)"
        fi
    fi
fi
rf_release_policy_lock
log "registration=$reg"
at 'AT+CPMS="MT","MT","MT"' 5 >/dev/null
at 'AT+CMGF=0' 5 >/dev/null
at 'AT+CIREG=2' 5 >/dev/null
if ! grep -q '"imsUserDisabled"[[:space:]]*:[[:space:]]*true' /etc/wind/telephony_state.json 2>/dev/null; then
    timeout -s KILL 5 mipc_wan_cli --ims_set_config 3 >/dev/null 2>&1 || true
fi
if [ -x /www/cgi-bin/air6-modem-api ]; then
    /usr/bin/lua /www/cgi-bin/air6-modem-api --sync-sms >/dev/null 2>&1 || true
elif [ -x /www/cgi-bin/air6-api ]; then
    /usr/bin/lua /www/cgi-bin/air6-api --sync-sms >/dev/null 2>&1 || true
fi
ql_datacall --check_ia "${apn:-}" "$wan_iptype" "$wan_iptype" "${user:-}" "${pass:-}" "${auth:-0}" "0xfffdffff" "$user_roam" >/dev/null 2>&1 || true
roaming_hold=/var/run/air6-replay.roaming-hold
roaming_confirmed=0
if [ "$user_roam" = "0" ]; then
    wan_registration=$(timeout -s KILL 5 mipc_wan_cli --show_register_status 2>/dev/null || true)
    if printf '%s\n' "$wan_registration" | grep -Eq '(^|[^[:alnum:]_])((MIPC_NW_)?REGISTER_STATE_)?ROAMING([^[:alnum:]_]|$)'; then
        roaming_confirmed=1
    elif printf '%s\n' "$wan_registration" | grep -Eq '(^|[^[:alnum:]_])((MIPC_NW_)?REGISTER_STATE_)?HOME([^[:alnum:]_]|$)'; then
        rm -f "$roaming_hold"
    fi
else
    rm -f "$roaming_hold"
fi
[ "$(uci -q get network.wan.disabled)" != 1 ] || exit 0
if [ "${AIR6_RUN_SUFFIX:-}" = -hotplug ]; then
    radio_enabled || exit 1
    [ "$(at "AT+CIMI" 5 | grep -E '^[0-9]{14,15}$' | head -n1)" = "$imsi" ] || exit 1
    if [ "$user_roam" = 0 ] && [ "$roaming_confirmed" = 0 ]; then
        printf '%s\n' "$wan_registration" | grep -Eq '(^|[^[:alnum:]_])((MIPC_NW_)?REGISTER_STATE_)?HOME([^[:alnum:]_]|$)' || exit 1
    fi
fi
if [ "$roaming_confirmed" = "1" ]; then
    log "Data roaming is disabled by user while registered on ROAMING network; keeping WAN data down"
    printf '%s\n' "$boot" >"$roaming_hold"
    ql_datacall --data_call_deact 1 >/dev/null 2>&1 || true
    ifdown wan >/dev/null 2>&1 || true
elif [ "$(cat "$roaming_hold" 2>/dev/null || true)" != "$boot" ]; then
    ifdown wan >/dev/null 2>&1 || true
    sleep 1
    /etc/init.d/mtk_netagent restart >/dev/null 2>&1 || true
    sleep 1
    ifup wan >/dev/null 2>&1 || true
fi
sleep 2
rm -f /tmp/air6_modem_cache.json

mkdir -p "$boot_dir" "$run"
if [ "$sim_changed" = 1 ]; then
    printf '%s\n' "$imsi" >"$state/last_imsi.new" && mv "$state/last_imsi.new" "$state/last_imsi" || exit 1
fi
printf "ok\n" >"$boot_dir/completed"
printf "ok\n" >"$run/completed"
sync
log "flow completed boot=$boot carrier=$carrier"
