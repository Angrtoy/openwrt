import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
START = ROOT / "custom_files/usr/lib/air6-nr/start.sh"
GUARD = ROOT / "custom_files/etc/init.d/air6-md-guard"
FLASH = ROOT / "scripts/flash_qwrt_target.sh"
STANDALONE = ROOT / "tools/modem_builder/unlock_air6_nvram.sh"
MASK = '+EPBSEH: "0","0","0","080000850000010000007000"'

MOCK_AT = r'''
at() {
    local phase signal_seen before after modem_lock frequency
    printf '%s\n' "$1" >>"$RF_TEST_DIR/at.log"
    phase=baseline
    [ ! -f "$RF_TEST_DIR/attempted" ] || phase=candidate
    signal_seen="$RF_TEST_DIR/$phase-signal"
    modem_lock="$RF_TEST_DIR/modem-lock"
    case "$1" in
        "AT+EDMFAPP=6,4")
            if [ "$phase" = candidate ]; then
                before="$CANDIDATE"
                after="$CANDIDATE_AFTER_SIGNAL"
            else
                before="$INITIAL"
                after="$INITIAL_AFTER_SIGNAL"
            fi
            if [ -f "$signal_seen" ]; then
                printf '%s\n' "$after"
            else
                printf '%s\n' "$before"
            fi ;;
        "AT+EDMFAPP=6,10")
            # Switch the identity on every signal query so repeated samples cannot conceal drift.
            if [ -f "$signal_seen" ]; then
                rm "$signal_seen"
            else
                : >"$signal_seen"
            fi
            if [ "$phase" = candidate ]; then
                printf '%s\n' "$CANDIDATE_SIGNAL"
            else
                printf '%s\n' "$BASELINE_SIGNAL"
            fi ;;
        "AT+ECELL") printf '%s\n' "$IDLE_CELL" ;;
        "AT+EPBSEH?") printf '%s\n' "$BAND_MASK" ;;
        "AT+C5GREG?")
            if { [ -f "$RF_TEST_DIR/clear-attempted" ] && [ "$REACQUIRE" = "0" ]; } || [ "$REGISTER_AFTER_SET" = "0" ]; then
                printf '+C5GREG: 2,0\n'
            else
                printf '+C5GREG: 2,1\n'
            fi ;;
        "AT+EMMCHLCK?")
            if [ -f "$modem_lock" ]; then
                if [ "$SET_READBACK_UNKNOWN" = "0" ] || [ ! -f "$RF_TEST_DIR/attempted" ]; then
                    printf '+EMMCHLCK: %s\nOK\n' "$(cat "$modem_lock")"
                fi
            else
                printf '+EMMCHLCK: 0\nOK\n'
            fi ;;
        "AT+EMMCHLCK=0")
            : >"$RF_TEST_DIR/clear-attempted"
            [ "$CLEAR_APPLIED" = "0" ] || rm -f "$modem_lock"
            printf '%s\n' "$CLEAR_ACK" ;;
        "AT+EMMCHLCK=1,"*)
            frequency=$(printf '%s\n' "$1" | cut -d, -f4)
            if [ "$LOCK_SOURCE" != "manual" ] && [ "$(head -n 1 "$auto_anchor_file" 2>/dev/null || true)" != "$frequency" ]; then
                printf 'untracked lock command\n' >>"$RF_TEST_DIR/at.log"
            fi
            : >"$RF_TEST_DIR/attempted"
            if [ "$SET_APPLIED" = "1" ]; then
                printf '%s\n' "${1#*=}" >"$modem_lock"
            fi
            printf '%s\n' "$SET_ACK" ;;
    esac
}
uci() {
    case "$*" in
        '-q get network.rf_lock.cell_lock_persist') [ -z "$LOCK_SOURCE" ] || printf '1\n' ;;
        '-q get network.rf_lock.cell_arfcn') printf '504990\n' ;;
        '-q get network.rf_lock.cell_pci') printf '%s\n' "$LOCK_PCI" ;;
        '-q get network.rf_lock.cell_act') printf '%s\n' "$LOCK_ACT" ;;
        '-q get network.rf_lock.cell_lock_type') printf '%s\n' "$LOCK_TYPE" ;;
        '-q get network.rf_lock.lock_source') printf '%s\n' "$LOCK_SOURCE" ;;
    esac
}
sleep() { :; }
log() { :; }
apn=""
imsi=""
reg=1
applied_persist_lock=0
rf_manual_requested=0
rf_auto100=1
carrier=CMCC
auto_anchor_file="$RF_TEST_DIR/auto.active"
rf_policy_lock="$RF_TEST_DIR/policy.lock"
rf_policy_locked=0
if [ "$SKIP_RESTORE" = "1" ]; then
    mkdir "$rf_policy_lock"
    printf '%s\n' "$$" >"$rf_policy_lock/owner"
    rf_policy_locked=1
fi
'''


def pcc(arfcn, bandwidth, band=41, pci=198):
    return f'+EDMFAPP: 6,4,"NR PCC",{band},{pci},{arfcn},{bandwidth}'


def scc(state, dl_prb):
    return f'+EDMFAPP: 6,4,"NR SCC 1",{state},0,41,198,504990,11,0,4,0,0,0,{dl_prb}'


def ecell(arfcn, signal, pci=198):
    fields = ["1", "11", "000a", "000b", "460", "00", str(pci), str(signal)]
    fields += ["0"] * 7 + [str(arfcn)]
    return "+ECELL: " + ",".join(fields)


def pcc_signal(rsrp):
    return f'+EDMFAPP: 6,10,"NR PCC",12,2,{rsrp}' if rsrp is not None else ""


def run_shell(script, directory, *, check=True, **fixture_values):
    return subprocess.run(
        ["/bin/sh", "-eu", "-c", script],
        check=check,
        env={**os.environ, "RF_TEST_DIR": str(directory), **fixture_values},
        text=True,
        capture_output=True,
    )


def shell_function(source, name):
    return re.search(rf"(?m)^{re.escape(name)}\(\) \{{\n[\s\S]*?^\}}", source)[0]


class AutoRfAnchorTest(unittest.TestCase):
    def run_anchor(
        self,
        candidate="",
        *,
        initial=None,
        baseline_rsrp=-90,
        candidate_rsrp=None,
        initial_after_signal=None,
        candidate_after_signal=None,
        idle="",
        mask=MASK,
        set_ack="OK",
        set_applied=True,
        set_readback_unknown=False,
        clear_ack="OK",
        clear_applied=True,
        reacquire=True,
        initial_lock=None,
        initial_anchor=None,
        lock_source="",
        check_restore=False,
        policy_busy=False,
        register_after_set=True,
        lock_pci="",
        lock_act="11",
        lock_type="2",
    ):
        source = START.read_text()
        helpers = "rf_at_ok()" + source.split("\nrf_at_ok()", 1)[1].split("\ntry_auto_pin_unlock()", 1)[0]
        restore = bool(lock_source or check_restore)
        marker = "# 3. Restore" if restore else "# 3b. Prefer"
        flow = source.split(marker, 1)[1]
        flow = flow[flow.index("\n") :].split('\nlog "registration=$reg"', 1)[0]
        flow += '\nprintf "registration=%s\\n" "$reg" >>"$RF_TEST_DIR/at.log"\n'
        initial = pcc(533070, 8) if initial is None else initial
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            if initial_lock:
                (root / "modem-lock").write_text(initial_lock)
            if initial_anchor:
                (root / "auto.active").write_text(str(initial_anchor) + "\n")
            policy_lock = root / "policy.lock"
            if policy_busy:
                policy_lock.mkdir()
                (policy_lock / "owner").write_text("999999\n")
            run_shell(
                MOCK_AT + helpers + flow,
                root,
                INITIAL=initial,
                INITIAL_AFTER_SIGNAL=initial if initial_after_signal is None else initial_after_signal,
                CANDIDATE=candidate,
                CANDIDATE_AFTER_SIGNAL=candidate if candidate_after_signal is None else candidate_after_signal,
                BASELINE_SIGNAL=pcc_signal(baseline_rsrp),
                CANDIDATE_SIGNAL=pcc_signal(candidate_rsrp),
                IDLE_CELL=idle,
                BAND_MASK=mask,
                SET_ACK=set_ack,
                SET_APPLIED=str(int(set_applied)),
                SET_READBACK_UNKNOWN=str(int(set_readback_unknown)),
                CLEAR_ACK=clear_ack,
                CLEAR_APPLIED=str(int(clear_applied)),
                REACQUIRE=str(int(reacquire)),
                REGISTER_AFTER_SET=str(int(register_after_set)),
                LOCK_SOURCE=lock_source,
                LOCK_PCI=lock_pci,
                LOCK_ACT=lock_act,
                LOCK_TYPE=lock_type,
                SKIP_RESTORE=str(int(not restore)),
            )
            if policy_busy:
                self.assertEqual((policy_lock / "owner").read_text(), "999999\n")
            else:
                self.assertFalse(policy_lock.exists())
            active = root / "auto.active"
            return active.read_text().strip() if active.exists() else None, (root / "at.log").read_text()

    def test_registration_without_bandwidth_or_signal_clears_trial(self):
        for candidate in ("", pcc(504990, 8), pcc(504990, 11, band=78), pcc(533070, 11)):
            with self.subTest(candidate=candidate):
                anchor, commands = self.run_anchor(candidate, candidate_rsrp=-80)
                self.assertIsNone(anchor)
                self.assertIn("AT+EMMCHLCK=0\n", commands)

    def test_candidate_within_six_db_and_absolute_floor_keeps_trial(self):
        for baseline_rsrp, candidate_rsrp in ((-90, -88), (-90, -96), (-102, -108)):
            with self.subTest(baseline=baseline_rsrp, candidate=candidate_rsrp):
                anchor, commands = self.run_anchor(
                    pcc(504990, 11), baseline_rsrp=baseline_rsrp, candidate_rsrp=candidate_rsrp
                )
                self.assertEqual(anchor, "504990")
                self.assertNotIn("AT+EMMCHLCK=0\n", commands)
                self.assertIn("AT+EMMCHLCK=1,", commands)
                before, after = commands.split("AT+EMMCHLCK=1,", 1)
                for stage in (before, after):
                    self.assertIn("AT+EDMFAPP=6,10\n", stage)
                    pcc_before, pcc_after = stage.split("AT+EDMFAPP=6,10\n", 1)
                    self.assertIn("AT+EDMFAPP=6,4\n", pcc_before)
                    self.assertIn("AT+EDMFAPP=6,4\n", pcc_after)

    def test_candidate_that_passes_absolute_floor_but_loses_more_than_six_db_rolls_back(self):
        for baseline_rsrp, candidate_rsrp, candidate_pci in ((-70, -91, 454), (-90, -97, 198)):
            with self.subTest(baseline=baseline_rsrp, candidate=candidate_rsrp, candidate_pci=candidate_pci):
                anchor, commands = self.run_anchor(
                    pcc(504990, 11, pci=candidate_pci), baseline_rsrp=baseline_rsrp, candidate_rsrp=candidate_rsrp
                )
                self.assertIsNone(anchor)
                self.assertIn("AT+EMMCHLCK=1,", commands)
                self.assertIn("AT+EMMCHLCK=0\n", commands)

    def test_ecell_only_does_not_supply_baseline_or_candidate_signal(self):
        anchor, commands = self.run_anchor(
            pcc(504990, 11), baseline_rsrp=None, candidate_rsrp=-88, idle=ecell(533070, 86)
        )
        self.assertIsNone(anchor)
        self.assertNotIn("AT+EMMCHLCK=", commands)

        anchor, commands = self.run_anchor(pcc(504990, 12), idle=ecell(504990, 76))
        self.assertIsNone(anchor)
        self.assertIn("AT+EMMCHLCK=1,", commands)
        self.assertIn("AT+EMMCHLCK=0\n", commands)

    def test_unknown_or_drifting_baseline_skips_trial(self):
        for overrides in (
            {"initial": ""},
            {"baseline_rsrp": 0},
            {"baseline_rsrp": "bad"},
            {"initial_after_signal": ""},
            {"initial_after_signal": pcc(533070, 8, pci=454)},
            {"initial_after_signal": pcc(504990, 8)},
            {"initial_after_signal": pcc(533070, 8, band=78)},
        ):
            with self.subTest(overrides=overrides):
                anchor, commands = self.run_anchor(pcc(504990, 11), candidate_rsrp=-88, **overrides)
                self.assertIsNone(anchor)
                self.assertNotIn("AT+EMMCHLCK=", commands)

    def test_candidate_pcc_identity_drift_rolls_back(self):
        for after in ("", pcc(504990, 11, pci=454), pcc(533070, 8)):
            with self.subTest(after=after):
                anchor, commands = self.run_anchor(
                    pcc(504990, 11), candidate_rsrp=-88, candidate_after_signal=after
                )
                self.assertIsNone(anchor)
                self.assertIn("AT+EMMCHLCK=1,", commands)
                self.assertIn("AT+EMMCHLCK=0\n", commands)

    def test_bad_rsrp_clears_trial(self):
        for candidate_rsrp in (None, 0, -109, "bad"):
            with self.subTest(candidate=candidate_rsrp):
                anchor, commands = self.run_anchor(
                    pcc(504990, 11), baseline_rsrp=-104, candidate_rsrp=candidate_rsrp
                )
                self.assertIsNone(anchor)
                self.assertIn("AT+EMMCHLCK=0\n", commands)

    def test_no_probe_when_mask_unknown_or_current_carrier_already_selected(self):
        for initial, mask in ((pcc(533070, 8), ""), (pcc(533070, 11), MASK), (pcc(504990, 8), MASK)):
            with self.subTest(initial=initial, mask=mask):
                anchor, commands = self.run_anchor(initial=initial, mask=mask)
                self.assertIsNone(anchor)
                self.assertNotIn("AT+EMMCHLCK=", commands)

    def test_running_aggregation_with_allocated_downlink_is_preserved(self):
        initial = pcc(533070, 8) + "\n"
        anchor, commands = self.run_anchor(initial=initial + scc(2, 12))
        self.assertIsNone(anchor)
        self.assertNotIn("AT+EMMCHLCK=", commands)
        for row in (scc(2, 0), scc(1, 12)):
            with self.subTest(row=row):
                anchor, commands = self.run_anchor(pcc(504990, 11), initial=initial + row, candidate_rsrp=-90)
                self.assertEqual(anchor, "504990")
                self.assertIn("AT+EMMCHLCK=1,", commands)

    def test_clear_acknowledgement_without_unlocked_readback_keeps_owner(self):
        for acknowledgement in ("", "ERROR", "OK"):
            with self.subTest(acknowledgement=acknowledgement):
                anchor, commands = self.run_anchor(
                    pcc(504990, 11), baseline_rsrp=-80, candidate_rsrp=-100,
                    clear_ack=acknowledgement, clear_applied=False,
                )
                self.assertEqual(anchor, "504990")
                self.assertIn("AT+EMMCHLCK=0\n", commands)
                self.assertIn("registration=0\n", commands)
                self.assertNotIn("untracked lock command", commands)

    def test_lost_set_acknowledgement_uses_running_lock_readback(self):
        anchor, commands = self.run_anchor(pcc(504990, 11), candidate_rsrp=-90, set_ack="")
        self.assertEqual(anchor, "504990")
        self.assertNotIn("untracked lock command", commands)
        self.assertNotIn("AT+EMMCHLCK=0\n", commands)
        self.assertIn("registration=1\n", commands)

    def test_uncertain_set_readback_attempts_clear_and_keeps_owner_on_failure(self):
        for cleared in (True, False):
            with self.subTest(cleared=cleared):
                anchor, commands = self.run_anchor(
                    pcc(504990, 11), candidate_rsrp=-90, set_ack="", set_readback_unknown=True,
                    clear_ack="", clear_applied=cleared,
                )
                self.assertEqual(anchor, None if cleared else "504990")
                self.assertIn("AT+EMMCHLCK=0\n", commands)
                self.assertNotIn("AT+CFUN=4\n", commands)

    def test_failed_reacquisition_after_verified_clear_does_not_reuse_base_registration(self):
        anchor, commands = self.run_anchor(
            pcc(504990, 11), baseline_rsrp=-80, candidate_rsrp=-100, clear_ack="", reacquire=False,
        )
        self.assertIsNone(anchor)
        self.assertIn("registration=0\n", commands)

    def test_unowned_existing_lock_is_preserved(self):
        anchor, commands = self.run_anchor(
            pcc(504990, 11), candidate_rsrp=-90, initial_lock="1,11,0,533070,198,2",
        )
        self.assertIsNone(anchor)
        self.assertNotIn("AT+EMMCHLCK=", commands)

    def test_stale_automatic_owner_does_not_clear_different_lock(self):
        anchor, commands = self.run_anchor(
            initial_anchor=504990, initial_lock="1,11,0,533070,198,2", check_restore=True,
        )
        self.assertIsNone(anchor)
        self.assertNotIn("AT+EMMCHLCK=", commands)

    def test_stale_owner_does_not_clear_same_frequency_manual_lock(self):
        for lock in (
            "1,11,0,504990,198,2", "1,11,0,504990,0,2", "1,11,0,504990,,0",
            "1,11,0,504990,65535,3", "1,7,0,504990,,2",
        ):
            with self.subTest(lock=lock):
                anchor, commands = self.run_anchor(initial_anchor=504990, initial_lock=lock, check_restore=True)
                self.assertIsNone(anchor)
                self.assertNotIn("AT+EMMCHLCK=", commands)

    def test_known_frequency_only_sentinels_allow_legacy_readback(self):
        for lock in ("1,11,0,504990,-1", "1,11,0,504990,65535,2"):
            with self.subTest(lock=lock):
                anchor, commands = self.run_anchor(
                    initial=pcc(504990, 11), initial_anchor=504990, initial_lock=lock, check_restore=True,
                )
                self.assertIsNone(anchor)
                self.assertIn("AT+EMMCHLCK=0\n", commands)

    def test_busy_policy_owner_is_preserved_without_cell_writes(self):
        anchor, commands = self.run_anchor(
            initial_anchor=504990, initial_lock="1,11,0,504990,,2", check_restore=True, policy_busy=True,
        )
        self.assertEqual(anchor, "504990")
        self.assertNotIn("AT+EMMCHLCK=", commands)
        self.assertNotIn("AT+COPS=0", commands)

    def test_policy_owner_exit_trap_releases_only_its_own_directory(self):
        source = START.read_text()
        trap = next(line for line in source.splitlines() if line.startswith("trap "))
        release = "rf_release_policy_lock()" + source.split("\nrf_release_policy_lock()", 1)[1].split(
            "\ntry_auto_pin_unlock()", 1,
        )[0]
        fixture = r'''
worker="$RF_TEST_DIR/worker.lock"
rf_policy_lock="$RF_TEST_DIR/policy.lock"
rf_policy_locked=1
mkdir "$worker" "$rf_policy_lock"
printf '%s\n' "${FOREIGN_PID:-$$}" >"$rf_policy_lock/owner"
'''
        for foreign in ("", "999999"):
            with self.subTest(foreign=foreign), tempfile.TemporaryDirectory() as tmp:
                root = Path(tmp)
                result = run_shell(fixture + release + "\n" + trap + "\nexit 23\n", root, check=False, FOREIGN_PID=foreign)
                self.assertEqual(result.returncode, 23)
                self.assertFalse((root / "worker.lock").exists())
                self.assertEqual((root / "policy.lock").exists(), bool(foreign))

    def test_saved_automatic_lock_clear_failure_keeps_pending_owner(self):
        anchor, commands = self.run_anchor(
            set_ack="", set_readback_unknown=True, clear_ack="ERROR", clear_applied=False,
            lock_source="auto_100m",
        )
        self.assertEqual(anchor, "504990")
        self.assertEqual(commands.count("AT+EMMCHLCK=1,"), 1)
        self.assertIn("AT+EMMCHLCK=0\n", commands)
        self.assertNotIn("untracked lock command", commands)

    def test_persisted_auto_and_manual_lock_ownership(self):
        for source, expected_anchor in (("auto_100m", "504990"), ("manual", None)):
            with self.subTest(source=source):
                anchor, commands = self.run_anchor(lock_source=source)
                self.assertEqual(anchor, expected_anchor)
                self.assertEqual(commands.count("AT+EMMCHLCK=1,"), 1)
                self.assertNotIn("untracked lock command", commands)

    def test_manual_restore_rejects_same_frequency_with_different_identity(self):
        for lock in ("1,11,0,504990,454,0", "1,11,0,504990,198,2", "1,7,0,504990,198,0",
                     "1,11,0,504990,198", "1,11,0,504990,,0"):
            with self.subTest(lock=lock):
                marker, commands = self.run_anchor(initial_anchor=504990, initial_lock=lock, lock_source="manual",
                    lock_pci="198", lock_type="0", set_applied=False, register_after_set=False)
                self.assertEqual(marker, "504990")
                self.assertIn("AT+EMMCHLCK=1,11,0,504990,198,0", commands)
                self.assertNotIn("AT+EMMCHLCK=0\n", commands)

    def test_manual_restore_confirms_exact_identity_without_set_acknowledgement(self):
        marker, commands = self.run_anchor(initial_anchor=504990, lock_source="manual", lock_pci="0",
            lock_type="0", set_ack="")
        self.assertIsNone(marker)
        self.assertIn("AT+EMMCHLCK=1,11,0,504990,0,0", commands)
        self.assertNotIn("AT+EMMCHLCK=0\n", commands)

    def test_invalid_saved_pci_does_not_turn_into_frequency_only_lock(self):
        for pci in ("504", "bad"):
            with self.subTest(pci=pci):
                marker, commands = self.run_anchor(initial_anchor=504990, lock_source="manual", lock_act="7", lock_pci=pci)
                self.assertEqual(marker, "504990")
                self.assertNotIn("AT+EMMCHLCK=", commands)


class BandProvisionTest(unittest.TestCase):
    valid = '+EPBSEH: "00000002", "00000080", "0800008500000301", "08000085000001000000F00F"\nOK'
    current = '+EPBSEH: "00000002","00000080","0800008500000301","08000085000001000000f00f"\nOK'
    expected = 'AT+EPBSEH="00000002","00000080","0800008500000301","08000085000001000000e00f"'

    def run_policy(self, *, cap=None, current=None, apply=True, ack="OK", country="46000",
                   custom="", provision=False, old_marker=False, fail_flag=False, seed_ready=True):
        source = START.read_text()
        helpers = "\n".join(shell_function(source, fn) for fn in ("rf_at_ok", "rf_epbseh_masks", "sync_carrier_epbseh"))
        if provision:
            flow = source.split("# Persistent modem NVRAM provisioning", 1)[1].split("\nsaved_erat=", 1)[0]
            flow = flow[flow.index("\n"):].replace("/usr/sbin/nv-ensure", '"$RF_TEST_DIR/nv-ensure"')
            flow = flow.replace("/mnt/vendor/nvdata/md/NVRAM/NVD_DATA/NR11_001", '"$RF_TEST_DIR/old-ca"')
        else:
            flow = '\nif sync_carrier_epbseh; then echo success; else echo failure; fi\n'
        fixture = r'''
state="$RF_TEST_DIR"
carrier=CMCC
sbp_changed=0
sim_changed=1
sbp_unconfirmed=0
ca_seed_ready="$MOCK_SEED_READY"
log() { printf '%s\n' "$*"; }
uci() { printf '%s\n' "$CUSTOM_BANDS"; }
sync() { :; }
at() {
    printf '%s\n' "$1" >>"$RF_TEST_DIR/at.log"
    case "$1" in
        'AT+EPBSEH=?') printf '%s\n' "$CAP_REPLY" ;;
        'AT+EPBSEH?')
            if [ -f "$RF_TEST_DIR/new-mask" ]; then
                printf '+EPBSEH: %s\nOK\n' "$(cat "$RF_TEST_DIR/new-mask")"
            else
                printf '%s\n' "$CURRENT_REPLY"
            fi ;;
        'AT+EPBSEH='*)
            [ "$APPLY_MASK" = "0" ] || printf '%s\n' "${1#*=}" >"$RF_TEST_DIR/new-mask"
            printf '%s\n' "$MASK_ACK" ;;
        'AT+ECASW=1') if [ "$FAIL_FLAG" = "0" ]; then echo OK; else echo ERROR; fi ;;
        *) echo OK ;;
    esac
}
'''
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            marker = path / ".modem_nv_provisioned_v5"
            if old_marker:
                marker.touch()
            result = run_shell(fixture + helpers + flow, path, CAP_REPLY=self.valid if cap is None else cap,
                CURRENT_REPLY=self.current if current is None else current, APPLY_MASK=str(int(apply)), MASK_ACK=ack,
                plmn=country, CUSTOM_BANDS=custom, FAIL_FLAG=str(int(fail_flag)), MOCK_SEED_READY=str(int(seed_ready)))
            log = path / "at.log"
            return marker.exists(), log.read_text().splitlines() if log.exists() else [], result.stdout

    def test_incomplete_capability_or_current_policy_does_not_write(self):
        for args in ({"cap": "ERROR"}, {"cap": self.valid + "\nERROR"},
                     {"cap": self.valid.replace("00F00F", "00000X")}, {"current": ""}):
            with self.subTest(args=args):
                _, commands, output = self.run_policy(**args)
                self.assertEqual(commands, ["AT+EPBSEH=?", "AT+EPBSEH?"])
                self.assertIn("failure", output)

    def test_confirmed_policy_preserves_non_n77_bits_and_foreign_policy(self):
        _, commands, output = self.run_policy(ack="")
        self.assertEqual(commands, ["AT+EPBSEH=?", "AT+EPBSEH?", self.expected, "AT+EPBSEH?"])
        self.assertIn("success", output)
        self.assertIn("confirmed by modem readback", output)
        for args in ({"country": "44020"},
                     {"cap": self.valid.replace("F00F", "D00F"), "current": self.current.replace("f00f", "d00f")}):
            with self.subTest(args=args):
                _, commands, output = self.run_policy(**args)
                self.assertEqual(commands, ["AT+EPBSEH=?", "AT+EPBSEH?"])
                self.assertIn("success", output)

    def test_user_mask_is_preserved_without_query_or_write(self):
        _, commands, output = self.run_policy(custom="N41")
        self.assertEqual(commands, [])
        self.assertIn("success", output)

    def test_completion_marker_requires_confirmed_mask_ca_seed_and_feature_ack(self):
        for change in ({"apply": False, "ack": "ERROR"}, {"apply": False, "ack": "OK"},
                       {"fail_flag": True}, {"seed_ready": False}, {"cap": "ERROR"}):
            with self.subTest(change=change):
                completed, _, output = self.run_policy(provision=True, old_marker=True, **change)
                self.assertFalse(completed)
                self.assertIn("completion marker not recorded", output)
        completed, commands, output = self.run_policy(provision=True, ack="")
        self.assertTrue(completed)
        self.assertIn(self.expected, commands)
        self.assertIn("completion marker saved", output)


class CaTemplateTest(unittest.TestCase):
    def run_seed(self, initial, override, fallback, *, standalone=False, copy_failure=False, race=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            target = root / "NLCA_001"
            bundled = root / "bundled"
            bundled.mkdir()
            override_path = root / "override"
            if initial is not None:
                target.write_bytes(initial)
            if override is not None:
                override_path.write_bytes(override)
            if fallback is not None:
                (bundled / "NLCA_001_2cc").write_bytes(fallback)
            fixture = r'''
log() { printf '%s\n' "$*"; }
cp() {
    printf 'copy\n' >>"$RF_TEST_DIR/ops"
    if [ "$COPY_FAILURE" = "1" ]; then printf 'partial' >"$2"; return 1; fi
    command cp "$@"
}
ln() {
    [ "$1" = "-T" ] || return 1
    if [ "$RACE" = "1" ]; then printf 'concurrent' >"$3"; fi
    [ ! -e "$3" ] && [ ! -L "$3" ] && command ln "$2" "$3"
}
'''
            if standalone:
                seed_dir = bundled / "nvram"
                seed_dir.mkdir()
                if fallback is not None:
                    (bundled / "NLCA_001_2cc").rename(seed_dir / "NLCA_001_2cc")
                flow = shell_function(STANDALONE.read_text(), "seed_missing_nv_record")
                flow += '\nseed_missing_nv_record "$RF_TEST_DIR/NLCA_001" NLCA_001_2cc 3328\n'
            else:
                source = START.read_text()
                flow = source.split("\nnlca_seed=", 1)[1].split("\n# Persistent modem NVRAM provisioning", 1)[0]
                flow = "nlca_seed=" + flow.replace("/data/NLCA_001_2cc", '"$RF_TEST_DIR/override"').replace(
                    "/mnt/vendor/nvdata/md/NVRAM/NVD_DATA/NLCA_001", '"$RF_TEST_DIR/NLCA_001"')
            result = run_shell(fixture + flow, root, check=False, base=str(bundled), SCRIPT_DIR=str(bundled),
                COPY_FAILURE=str(int(copy_failure)), RACE=str(int(race)))
            calls = root / "ops"
            self.assertFalse(list(root.glob(".NLCA_001.*")))
            return (target.read_bytes() if target.exists() else None, calls.read_text().count("copy") if calls.exists() else 0,
                    result)

    def test_boot_falls_back_from_empty_override_and_preserves_existing_records(self):
        seed = b"a" * 3328
        self.assertEqual(self.run_seed(b"", b"", seed)[:2], (seed, 1))
        self.assertEqual(self.run_seed(b"original", b"", seed)[:2], (b"original", 0))
        self.assertEqual(self.run_seed(seed, b"", seed)[:2], (seed, 0))
        self.assertEqual(self.run_seed(b"b" * 3328, b"", seed)[:2], (b"b" * 3328, 0))
        self.assertEqual(self.run_seed(None, b"", b"too short")[:2], (None, 0))

    def test_boot_respects_failed_copy_and_has_only_one_install_site(self):
        self.assertEqual(self.run_seed(b"", b"a" * 3328, None, copy_failure=True)[:2], (b"", 1))
        source = START.read_text()
        self.assertEqual(source.count('rf_install_ca_seed "$nlca_seed" "$nlca_target"'), 1)

    def test_standalone_does_not_replace_existing_or_concurrently_created_records(self):
        seed = b"a" * 3328
        for existing in (b"", b"unit-specific"):
            self.assertEqual(self.run_seed(existing, None, seed, standalone=True)[:2], (existing, 0))
        self.assertEqual(self.run_seed(None, None, seed, standalone=True)[:2], (seed, 1))
        self.assertEqual(self.run_seed(None, None, seed, standalone=True, race=True)[:2], (b"concurrent", 1))


class CalibrationSeedTest(unittest.TestCase):
    def run_seed_flow(self, source, existing, seed, *, fallback=None, fail_copy=False):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            board = root / "nvdata/md/NVRAM/CALIBRAT"
            board.mkdir(parents=True)
            target = board / "NL06_001"
            if existing is not None:
                target.write_bytes(existing)
            if source == GUARD:
                flow = source.read_text().split("\tlocal nl06_seed=", 1)[1].split("\n\tlocal nlca_seed=", 1)[0]
                flow = "guard() {\n\tlocal nl06_seed=" + flow + "\n}\nguard\n"
                flow = flow.replace("/data/NL06_001_patched", '"$RF_TEST_DIR/seed"')
                flow = flow.replace("/usr/lib/air6-nr/NL06_001_patched", '"$RF_TEST_DIR/fallback"')
                flow = flow.replace("/mnt/vendor/nvdata", '"$RF_TEST_DIR/nvdata"')
                seed_path = root / "seed"
            elif source == START:
                flow = source.read_text().split("\nnl06_seed=", 1)[1].split("\nnlca_seed=", 1)[0]
                flow = 'base="$RF_TEST_DIR"\nat() { :; }\nlog() { :; }\nsync() { :; }\nsleep() { :; }\nwait_sim() { :; }\nnl06_seed=' + flow
                flow = flow.replace("/data/NL06_001_patched", '"$RF_TEST_DIR/seed"')
                flow = flow.replace("$base/NL06_001_patched", "$base/fallback")
                flow = flow.replace("/mnt/vendor/nvdata", '"$RF_TEST_DIR/nvdata"')
                flow = flow.replace("/sys/kernel/ccci/boot", '"$RF_TEST_DIR/mock-boot"')
                (root / "mock-boot").write_text("md1:4\n")
                seed_path = root / "seed"
            else:
                flow = source.read_text().split("\nCAL_DIR=", 1)[1].split('\nif [ -d "$NV_ROOT/md/NVRAM/NVD_DATA" ]', 1)[0]
                flow = 'NV_ROOT="$RF_TEST_DIR/nvdata"\nPKG_DIR="$RF_TEST_DIR"\nCAL_DIR=' + flow
                seed_path = root / "nvdata_patch/NL06_001_patched"
                seed_path.parent.mkdir()
            if seed is not None:
                seed_path.write_bytes(seed)
            if fallback is not None:
                (root / "fallback").write_bytes(fallback)
            if fail_copy:
                flow = 'cp() { printf "partial" >"$2"; return 1; }\n' + flow
            result = run_shell(flow, root, check=not fail_copy)
            if fail_copy:
                self.assertEqual(result.returncode, 1 if source == FLASH else 0)
                self.assertEqual(list(board.glob(".NL06_001.*")), [])
            return target.read_bytes() if target.exists() else None

    def test_nonempty_board_calibration_survives_all_paths(self):
        for source in (GUARD, START, FLASH):
            with self.subTest(source=source.name):
                self.assertEqual(self.run_seed_flow(source, b"\x00\xfforig", b"other"), b"\x00\xfforig")

    def test_missing_or_empty_calibration_uses_nonempty_seed(self):
        for source in (GUARD, START, FLASH):
            for existing in (None, b""):
                with self.subTest(source=source.name, existing=existing):
                    self.assertEqual(self.run_seed_flow(source, existing, b"\x00seed"), b"\x00seed")
                    self.assertEqual(self.run_seed_flow(source, existing, b""), existing)
        self.assertEqual(self.run_seed_flow(GUARD, None, b"", fallback=b"fallback"), b"fallback")

    def test_copy_failure_never_leaves_a_partial_board_calibration(self):
        for source in (GUARD, START, FLASH):
            with self.subTest(source=source.name):
                self.assertIsNone(self.run_seed_flow(source, None, b"\x00seed", fail_copy=True))


class ApnIdentityTest(unittest.TestCase):
    def run_identity(self, *, identity="ERROR", bound_option=""):
        flow = START.read_text().split('\nimsi=""', 1)[1].split("\nplmn=", 1)[0]
        mocks = r'''
at() { printf '%s\n' "$FIXTURE_IDENTITY"; }
uci() {
    if [ "$*" = "-q get network.wan.$BOUND_OPTION" ] && [ -n "$BOUND_OPTION" ]; then
        printf 'fixture-identity\n'
    fi
}
sleep() { :; }
log() { printf '%s\n' "$*"; }
once="$RF_TEST_DIR/once"
mkdir "$once"
'''
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            result = run_shell(
                mocks + 'imsi=""' + flow + "\nprintf 'continued\\n'\n",
                root,
                FIXTURE_IDENTITY=identity,
                BOUND_OPTION=bound_option,
                AIR6_RUN_SUFFIX="",
            )
            return result.stdout, (root / "once").exists()

    def test_unavailable_identity_defers_manual_and_pinned_profiles(self):
        for option in ("user_apn_imsi", "manual_apn_imsi"):
            with self.subTest(option=option):
                output, one_shot = self.run_identity(bound_option=option)
                self.assertIn("deferring provisioning", output)
                self.assertNotIn("fixture-identity", output)
                self.assertNotIn("continued", output)
                self.assertFalse(one_shot)

    def test_confirmed_identity_and_unbound_legacy_profiles_can_continue(self):
        self.assertEqual(self.run_identity(identity="999990000000001", bound_option="user_apn_imsi"), ("continued\n", True))
        self.assertEqual(self.run_identity(), ("continued\n", True))


class RoamingHoldTest(unittest.TestCase):
    def run_hold(self, registration, *, allowed=False, held=False):
        source = START.read_text()
        flow = "roaming_hold=" + source.split("\nroaming_hold=", 1)[1].split("\nsleep 2\n", 1)[0]
        flow = flow.replace("/var/run/air6-replay.roaming-hold", '"$RF_TEST_DIR/roaming-hold"')
        flow = flow.replace("/etc/init.d/mtk_netagent", "netagent")
        mocks = r'''
boot=fixture-boot
user_roam="$ROAM_ALLOWED"
timeout() { printf '%s\n' "$REGISTRATION"; }
sleep() { :; }
log() { :; }
ql_datacall() { :; }
ifdown() { printf 'ifdown\n' >>"$RF_TEST_DIR/wan.log"; }
ifup() { printf 'ifup\n' >>"$RF_TEST_DIR/wan.log"; }
netagent() { :; }
'''
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            marker = root / "roaming-hold"
            if held:
                marker.write_text("fixture-boot\n")
            run_shell(mocks + flow, root, ROAM_ALLOWED=str(int(allowed)), REGISTRATION=registration)
            commands = root / "wan.log"
            return marker.read_text() if marker.exists() else "", commands.read_text() if commands.exists() else ""

    def test_roaming_without_permission_sets_hold_and_does_not_raise_wan(self):
        self.assertEqual(self.run_hold("registr=REGISTER_STATE_ROAMING"), ("fixture-boot\n", "ifdown\n"))

    def test_existing_hold_persists_through_unknown_registration(self):
        self.assertEqual(self.run_hold("registr=REGISTER_STATE_UNKNOWN", held=True), ("fixture-boot\n", ""))

    def test_confirmed_home_or_granted_permission_releases_hold(self):
        self.assertEqual(self.run_hold("registr=REGISTER_STATE_HOME", held=True), ("", "ifdown\nifup\n"))
        self.assertEqual(self.run_hold("registr=REGISTER_STATE_ROAMING", allowed=True, held=True), ("", "ifdown\nifup\n"))


if __name__ == "__main__":
    unittest.main()
