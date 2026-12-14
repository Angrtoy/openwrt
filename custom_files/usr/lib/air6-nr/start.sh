#!/bin/sh
# Air6 universal multi-carrier boot & hot-swap provisioning flow
#  - Every AT command has a hard timeout (never blocks boot or netwatch)
#  - Automatic SoftBank SIMLock (PH-NET PIN / PH-SP PIN) permanent unlock
#  - Full 4-carrier (CMCC / CU / CT / CBN 广电) + HK/MO/TW/JP/Global SIM auto-APN & EDSBP
#  - Prefers N78 over overlapping N77 on Mainland China (460xx) SIMs when both are supported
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

try_auto_pin_unlock() {
    local pin_file=/var/run/.air6_sim_pin raw saved_iccid saved_pin cur_iccid reply v_out
    [ -f "$pin_file" ] || return 1
    raw=$(head -n 1 "$pin_file" 2>/dev/null | tr -d '\r\n' || true)
    saved_iccid=${raw%%|*}
    saved_pin=${raw#*|}
    if ! printf '%s\n' "$raw" | grep -qE '^[0-9]{15,22}\|[0-9]{4,8}$'; then
        rm -f "$pin_file"
        return 1
    fi
    reply=$(at 'AT+CPIN?' 5)
    printf '%s\n' "$reply" | rf_at_ok || return 1
    printf '%s\n' "$reply" | grep -qE '^[[:space:]]*\+CPIN:[[:space:]]*SIM PIN[[:space:]]*$' || return 1
    reply=$(at 'AT+ICCID' 5)
    printf '%s\n' "$reply" | rf_at_ok || return 1
    cur_iccid=$(printf '%s\n' "$reply" | sed -nE 's/^[[:space:]]*(\+ICCID:[[:space:]]*)?"?([0-9]{15,22})"?[[:space:]]*$/\2/p' | sort -u)
    [ -n "$cur_iccid" ] || return 1
    if [ "$cur_iccid" != "$saved_iccid" ]; then
        log "SIM identity changed or is ambiguous; clearing cached SIM PIN"
        rm -f "$pin_file"
        return 1
    fi
    log "SIM PIN re-locked (e.g. across CFUN=0/1); re-verifying session SIM PIN..."
    v_out=$(timeout -s KILL 6 mipc_wan_cli --sim_verify_pin "$saved_pin" 2>&1 || true)
    if printf '%s' "$v_out" | grep -qiE "fail|error"; then
        log "Session SIM PIN re-verify failed; clearing cached PIN to protect attempts"
        rm -f "$pin_file"
        return 1
    fi
    sleep 2
    reply=$(at 'AT+CPIN?' 5)
    if printf '%s\n' "$reply" | rf_at_ok && printf '%s\n' "$reply" | grep -qE '^[[:space:]]*\+CPIN:[[:space:]]*READY[[:space:]]*$'; then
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

# Wait up to 30s for MD1 CCCI normal state (md1:4), then enable AP software radio with a 10s hard timeout
for _mdw in $(seq 1 15); do
    grep -q "md1:4" /sys/kernel/ccci/boot 2>/dev/null && break
    sleep 2
done
timeout -s KILL 10 mipc_wan_cli --nw_radio_state_set 1 >/dev/null 2>&1 || true

# 0. Shield onboard SoftBank eSIM (Slot 2 / 44100) -> enforce physical Nano-SIM tray (Slot 1)
if at "AT+QUIMSLOT?" 5 | grep -q '+QUIMSLOT: *2'; then
    log "Onboard SoftBank eSIM (QUIMSLOT=2) active; switching permanently to physical Nano-SIM slot (QUIMSLOT=1)"
    at "AT+QUIMSLOT=1" 10 >/dev/null
    rm -f /tmp/air6_modem_cache.json
    sleep 3
fi
# 1. Wait for SIM ready; if booting without SIM, exit cleanly (air6-netwatch sim_guard will re-trigger upon insertion)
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

# 1d. Always enforce patched NL06_001, 2CC NLCA_001 & remove SoftBank 1CC/SML locks after ccci_fsd boot restore
rm -f /mnt/vendor/nvdata/md/NVRAM/NVD_DATA/D2A0* /mnt/vendor/nvdata/md/NVRAM/NVD_DATA/NR11_001
nl06_seed=/data/NL06_001_patched
cal_dir=/mnt/vendor/nvdata/md/NVRAM/CALIBRAT
[ -s "$nl06_seed" ] || nl06_seed="$base/NL06_001_patched"
if [ -f "$nl06_seed" ] && [ -s "$nl06_seed" ] && [ -d "$cal_dir" ]; then
    nl06_src_md5=$(md5sum "$nl06_seed" 2>/dev/null | awk '{print $1}')
    nl06_cur_md5=$(md5sum "$cal_dir/NL06_001" 2>/dev/null | awk '{print $1}')
    if [ -n "$nl06_src_md5" ] && [ "$nl06_cur_md5" != "$nl06_src_md5" ]; then
        if nl06_tmp=$(mktemp "$cal_dir/.NL06_001.XXXXXX"); then
            if cp -f "$nl06_seed" "$nl06_tmp" && chmod 644 "$nl06_tmp" && mv -f "$nl06_tmp" "$cal_dir/NL06_001"; then
                sync
                [ -x /usr/sbin/nv-ensure ] && /usr/sbin/nv-ensure 57349 >/dev/null 2>&1 || true
                log "restored CALIBRAT/NL06_001 (${nl06_cur_md5:-missing} -> $nl06_src_md5); reloading MD1 NVRAM"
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
            rm -f "$nl06_tmp"
        fi
    fi
fi
nlca_seed=/data/NLCA_001_2cc
nlca_target=/mnt/vendor/nvdata/md/NVRAM/NVD_DATA/NLCA_001

rf_valid_ca_seed() {
    # Both shipped 2CC templates use the same 3,328-byte format.
    [ -f "$1" ] && [ "$(wc -c <"$1")" -eq 3328 ]
}

rf_install_ca_seed() {
    local seed="$1" target="$2" tmp
    [ -d "${target%/*}" ] && [ ! -L "$target" ] || return 1
    [ ! -e "$target" ] || [ -f "$target" ] || return 1
    if [ -s "$target" ]; then
        # Existing records may contain board-specific data. Format migrations need explicit provenance.
        rf_valid_ca_seed "$target"
        return
    fi
    rf_valid_ca_seed "$seed" || return 1
    tmp=$(mktemp "${target%/*}/.NLCA_001.XXXXXX") || return 1
    if cp "$seed" "$tmp" && rf_valid_ca_seed "$tmp" && cmp -s "$seed" "$tmp" && chmod 644 "$tmp" &&
       [ ! -s "$target" ] && [ ! -L "$target" ] && mv -f "$tmp" "$target" && cmp -s "$seed" "$target"; then
        return 0
    fi
    rm -f "$tmp"
    return 1
}

if ! rf_valid_ca_seed "$nlca_seed"; then nlca_seed="$base/NLCA_001_2cc"; fi
ca_seed_ready=0
if rf_install_ca_seed "$nlca_seed" "$nlca_target"; then
    ca_seed_ready=1
else
    log "CA template unavailable, existing format is unknown, or write unconfirmed"
fi

# Persistent modem NVRAM provisioning (runs on first boot AND whenever carrier SBP or SIM changes)
rf_provision_modem_nv() {
    local confirmed=1 feat
    at 'AT+EGMC=1,"NR_CAP_UPDATE",0' 10 | rf_at_ok || confirmed=0
    for feat in SBP_NR_CA SBP_NR_UL_CA SBP_NR_DL_2CC SBP_NR_DL_3CC SBP_NR_DL_4CC \
        SBP_NR_FR1_DL_CA SBP_NR_INTRA_BAND_CA SBP_NR_INTER_BAND_CA SBP_NR_CA_SUPPORT \
        SBP_NR_SRS_TX_SWITCH SBP_NR_UL_MIMO SBP_NR_DL_4X4_MIMO SBP_NR_VONR \
        SBP_LTE_CA SBP_CA_SUPPORT SBP_ELTE_CA SBP_ENDC SBP_NR_SA_CA SBP_DISABLE_NR_CA_RESTRICT; do
        at "AT+ESBP=5,\"$feat\",1" 5 | rf_at_ok || confirmed=0
    done
    at 'AT+ESBP=5,"SBP_NR_CA_MAX_CC_FR1_NUM",4' 5 | rf_at_ok || confirmed=0
    at 'AT+ECASW=1' 5 | rf_at_ok || confirmed=0
    at 'AT+ECAINFO=1' 5 | rf_at_ok || confirmed=0
    sync_carrier_epbseh || confirmed=0
    if [ -x /usr/sbin/nv-ensure ]; then
        /usr/sbin/nv-ensure 57349 >/dev/null 2>&1 || confirmed=0
    fi
    [ "$confirmed" = "1" ]
}

nv_provisioned="$state/.modem_nv_provisioned_v5"
if [ ! -f "$nv_provisioned" ] || [ "$sbp_changed" = "1" ] || [ "$sim_changed" = "1" ] || [ "$sbp_unconfirmed" = "1" ]; then
    log "running persistent modem NVRAM provisioning (CA/MIMO/EPBSEH, sbp_changed=$sbp_changed)"
    if rm -f "$nv_provisioned" && [ "$sbp_unconfirmed" = "0" ] && rf_provision_modem_nv && [ "$ca_seed_ready" = "1" ] &&
       touch "$state/.modem_nv_provisioned_v1" "$state/.modem_nv_provisioned_v2" \
             "$state/.modem_nv_provisioned_v3" "$state/.modem_nv_provisioned_v4" "$nv_provisioned" && sync; then
        log "Modem provisioning commands acknowledged and completion marker saved"
    else
        rm -f "$nv_provisioned" || true
        log "Modem provisioning incomplete; completion marker not recorded"
    fi
    rm -f /mnt/vendor/nvdata/md/NVRAM/NVD_DATA/NR11_001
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
if [ "$rf_policy_locked" = "1" ]; then at "AT+COPS=0" 20 >/dev/null; fi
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
   [ ! -e "$auto_anchor_file" ] && [ "$rf_auto100" != "0" ]; then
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
    if printf '%s\n' "$wan_registration" | grep -Eq '(^|[^[:alnum:]_])(REGISTER_STATE_ROAMING|ROAMING)([^[:alnum:]_]|$)'; then
        roaming_confirmed=1
    elif printf '%s\n' "$wan_registration" | grep -Eq '(^|[^[:alnum:]_])(REGISTER_STATE_HOME|HOME)([^[:alnum:]_]|$)'; then
        rm -f "$roaming_hold"
    fi
else
    rm -f "$roaming_hold"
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
rm -f /mnt/vendor/nvdata/md/NVRAM/NVD_DATA/NR11_001 /tmp/air6_modem_cache.json

mkdir -p "$boot_dir" "$run"
printf "ok\n" >"$boot_dir/completed"
printf "ok\n" >"$run/completed"
sync
log "flow completed boot=$boot carrier=$carrier"
