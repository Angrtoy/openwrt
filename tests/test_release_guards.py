import hashlib
import io
import json
import pathlib
import runpy
import shutil
import subprocess
import tarfile
import tempfile
import unittest


REPO = pathlib.Path(__file__).resolve().parents[1]
OTA = REPO / "custom_files/usr/libexec/air6-ota-update"
OTA_STATE = REPO / "custom_files/usr/lib/air6-ota-state"
LEGACY_OTA_CONFIG = REPO / "custom_files/lib/preinit/79_air6_legacy_ota_config"
TRIAL_GUARD = REPO / "custom_files/etc/init.d/air6-trial-guard"
PACKAGER = REPO / "scripts/package_qwrt_618.py"
TRIAL_FLASH = REPO / "scripts/flash_trial_target.sh"


def shell_function(script, name):
    return name + "() {" + script.split(name + "() {", 1)[1].split("\n}\n", 1)[0] + "\n}\n"


class ActiveSlotTest(unittest.TestCase):
    def test_ssh_trial_requires_known_root_without_boot_slot_conflict(self):
        parser = shell_function(TRIAL_FLASH.read_text(), "trial_active_slot")
        for cmdline, expected in (
            ("root=/dev/mmcblk0p26 bootslot=a", "a"),
            ("root=/dev/mmcblk0p39 ro", "b"),
            ("root=/dev/mmcblk0p26 bootslot=b", ""),
            ("root=/dev/mmcblk0p39 bootslot=a bootslot=b", ""),
            ("root=/dev/mmcblk0p26 root=/dev/mmcblk0p39", ""),
            ("root=/dev/ram0 bootslot=b", ""),
        ):
            with self.subTest(cmdline=cmdline):
                result = subprocess.run(["sh", "-c", parser + "trial_active_slot"],
                                        input=cmdline, text=True, capture_output=True)
                self.assertEqual(result.stdout.strip(), expected)
                self.assertEqual(result.returncode, 0 if expected else 1)

    def test_ssh_trial_checks_partition_reads_and_copy(self):
        sync_pair = shell_function(TRIAL_FLASH.read_text(), "sync_pair")
        stub = """
            grep() { return 1; }
            sha256sum() {
                case "$1" in
                    source) [ "$FAILURE" != source ] || return 1; echo "old source" ;;
                    target)
                        [ "$FAILURE" != target ] || return 1
                        if [ "$FAILURE" = readback ] || [ ! -e "$FIXTURE/wrote" ]; then
                            echo "different target"
                        else
                            echo "old target"
                        fi ;;
                esac
            }
            dd() { touch "$FIXTURE/wrote"; return 0; }
            sync_pair source target fixture
        """
        for failure in ("source", "target", "readback", ""):
            with self.subTest(failure=failure), tempfile.TemporaryDirectory() as directory:
                result = subprocess.run(["sh", "-c", sync_pair + stub], capture_output=True,
                                        text=True, env={"PATH": "/usr/bin:/bin", "FIXTURE": directory,
                                                        "FAILURE": failure})
                self.assertEqual(result.returncode, 1 if failure else 0)
                self.assertEqual((pathlib.Path(directory) / "wrote").exists(),
                                 failure in ("readback", ""))

    def test_requires_unambiguous_kernel_evidence(self):
        parser = shell_function(OTA_STATE.read_text(), "parse_active_slot")
        cases = (
            ("quiet root=/dev/mmcblk0p26 bootslot=a", "a"),
            ("root=/dev/mmcblk0p39 ro", "b"),
            ("root=PARTUUID=1234 bootslot=b", "b"),
            ("root=/dev/mmcblk0p39 bootslot=a", None),
            ("root=/dev/mmcblk0p39 bootslot=c", None),
            ("bootslot=a bootslot=b", None),
            ("root=/dev/ram0 quiet", None),
            ("root=/dev/mmcblk0p260", None),
            ("", None),
        )
        for cmdline, expected in cases:
            with self.subTest(cmdline=cmdline):
                result = subprocess.run(
                    ["sh", "-c", parser + "parse_active_slot"],
                    input=cmdline + "\n",
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 1 if expected is None else 0)
                self.assertEqual(result.stdout.strip(), expected or "")

    def test_unknown_slot_stops_before_ota_job_creation(self):
        cmd_upgrade = shell_function(OTA.read_text(), "cmd_upgrade")
        result = subprocess.run(
            ["sh", "-c", cmd_upgrade + """
                detect_active_slot() { return 1; }
                report_unknown_slot() { echo 'slot unknown'; }
                mkdir() { exit 98; }
                set_job_state() { exit 99; }
                cmd_upgrade --force 1
            """],
            capture_output=True,
            text=True,
            check=True,
        )
        self.assertEqual(result.stdout.strip(), "slot unknown")

    def test_unconfirmed_trial_blocks_start_and_worker(self):
        source = OTA.read_text()
        upgrade = shell_function(source, "cmd_upgrade")
        worker = "run_upgrade_worker() {" + source.split("run_upgrade_worker() {", 1)[1].split(
            "\n\ttrap", 1
        )[0] + "\n\techo worker-progress\n}\n"
        mocks = """
            detect_active_slot() { echo b; }
            air6_trial_pending() { return 0; }
            air6_lock_slot() { exit 98; }
            set_job_state() { echo "state:$1"; }
            report_trial_pending() { echo 'unconfirmed trial'; }
        """
        for call, status, stdout in (
            ("cmd_upgrade --force 1", 0, "unconfirmed trial"),
            ("run_upgrade_worker 1 1 ''", 1, "state:failed"),
        ):
            with self.subTest(call=call):
                result = subprocess.run(
                    ["sh", "-c", upgrade + worker + mocks + call], capture_output=True, text=True,
                )
                self.assertEqual((result.returncode, result.stdout.strip()), (status, stdout))


class OtaConfigTest(unittest.TestCase):
    def test_seeds_settings_auth_sms_and_both_inert_defaults(self):
        source = OTA.read_text()
        script = "".join(shell_function(source, name) for name in ("verify_seed_path", "seed_preserved_config"))
        fixtures = (
            "config/network", "config/air6_wifi_power", "config/usb_mode", "config/luci-clients",
            "config/wireless", "shadow", "dropbear/authorized_keys", "wind/telephony_state.json",
            "wind/sms_store.json", "wind/sms.db", "wind/sms_ref.seq",
        )
        with tempfile.TemporaryDirectory() as tmp:
            base = pathlib.Path(tmp)
            original, target = base / "etc", base / "upper-etc"
            for name in fixtures:
                path = original / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(name.encode())
            (original / "shadow").chmod(0o600)
            for variant in ("json", "legacy", "copy_error"):
                with self.subTest(variant=variant):
                    if target.exists():
                        shutil.rmtree(target)
                    target.mkdir()
                    if variant == "legacy":
                        (original / "wind/sms_store.json").unlink()
                    prep = "cp() { return 1; }\n" if variant == "copy_error" else ""
                    result = subprocess.run(
                        ["sh", "-c", script + prep + 'seed_preserved_config "$1" "$2"',
                         "test", str(original), str(target)],
                        capture_output=True, text=True,
                    )
                    marker = target / ".air6-ota-preserved-config"
                    if variant == "copy_error":
                        self.assertEqual(result.returncode, 1, result.stderr)
                        self.assertFalse(marker.exists())
                        continue
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertTrue(marker.is_file())
                    self.assertTrue((target / ".qwrt_wifi_mlo_v4").is_file())
                    self.assertEqual((target / "shadow").stat().st_mode & 0o777, 0o600)
                    self.assertEqual((target / "wind/sms.db").is_file(), variant == "legacy")
                    self.assertEqual((target / "wind/sms_store.json").is_file(), variant == "json")
                    for name in fixtures:
                        if not name.startswith("wind/sms_") and name != "wind/sms.db":
                            self.assertEqual((target / name).read_bytes(), (original / name).read_bytes())
                    for name in ("99-zz-air6-qwrt", "zzzz-99-air6-qwrt"):
                        self.assertEqual((target / "uci-defaults" / name).read_text(), "#!/bin/sh\nreturn 0\n")

    def test_legacy_keep_config_markers_require_the_active_trials_upper_seed(self):
        hook = (
            LEGACY_OTA_CONFIG.read_text()
            .replace("/overlay/upper/etc", '"$LEGACY_UPPER"')
            .replace("/etc/", '"$LEGACY_MERGED"/')
            .replace(". /usr/lib/air6-ota-state", '. "$LEGACY_STATE"')
        )
        trial = "ORIG_SLOT='a'\nTRIAL_SLOT='b'\nTRIAL_TIMEOUT_SEC='600'\n"
        variants = (
            ("keep", ("shadow", "config/network", "config/wireless"), trial, trial, "bootslot=b", True, True),
            ("partial", ("shadow",), trial, trial, "bootslot=b", True, False),
            ("clean", (), trial, trial, "bootslot=b", False, False),
            ("no_trial", ("shadow",), None, None, "bootslot=b", False, False),
            ("lower_only", ("shadow",), None, trial, "bootslot=b", False, False),
            ("different_trial", ("shadow",), trial, trial + "changed\n", "bootslot=b", False, False),
            ("wrong_slot", ("shadow",), trial, trial, "bootslot=a", False, False),
            ("unknown_slot", ("shadow",), trial, trial, "bootslot=b root=/dev/mmcblk0p26", False, False),
        )
        for name, files, upper_trial, merged_trial, cmdline, preserve, wifi in variants:
            with self.subTest(variant=name), tempfile.TemporaryDirectory() as tmp:
                base = pathlib.Path(tmp)
                upper, merged = base / "upper", base / "merged"
                (upper / "config").mkdir(parents=True)
                merged.mkdir()
                for root, descriptor in ((upper, upper_trial), (merged, merged_trial)):
                    if descriptor:
                        (root / "air6-trial.conf").write_text(descriptor)
                (merged / "shadow").write_text("fixture for a credential in ROM or overlay")
                for path in files:
                    (upper / path).write_text("fixture")
                state = base / "state"
                state.write_text(OTA_STATE.read_text().replace("</proc/cmdline", '<"$LEGACY_CMDLINE"'))
                cmdline_file = base / "cmdline"
                cmdline_file.write_text(cmdline)
                script = (
                    'LEGACY_UPPER="$1" LEGACY_MERGED="$2" LEGACY_STATE="$3" LEGACY_CMDLINE="$4"\n'
                    'boot_hook_add() { [ "$1" = "preinit_mount_root" ] || exit 1; "$2" "$1"; }\n'
                    + hook
                )
                result = subprocess.run(
                    ["sh", "-c", script, "test", upper, merged, state, cmdline_file],
                    capture_output=True, text=True, check=True,
                )
                self.assertEqual(result.stdout, "")
                self.assertEqual((merged / ".air6-ota-preserved-config").is_file(), preserve)
                self.assertEqual((merged / ".qwrt_wifi_mlo_v4").is_file(), wifi)
                self.assertEqual((merged / "shadow").read_text(), "fixture for a credential in ROM or overlay")

    def test_ota_marker_short_circuits_management_and_theme_defaults(self):
        defaults = REPO / "custom_files/etc/uci-defaults"
        with tempfile.TemporaryDirectory() as tmp:
            marker = pathlib.Path(tmp) / ".air6-ota-preserved-config"
            marker.touch()
            for name in ("30_luci-theme-air6-aurora", "30_luci-theme-argon", "50-dropbear",
                         "50-root-passwd", "90-air6-management", "99-zz-air6-qwrt"):
                with self.subTest(default=name):
                    source = (defaults / name).read_text().replace("/etc/.air6-ota-preserved-config", '"$1"')
                    guard, _, remaining = source.partition('&& exit 0\n')
                    self.assertTrue(remaining)
                    script = guard + "&& exit 0\nexit 99\n"
                    subprocess.run(["sh", "-c", script, "test", marker], check=True)


class ModemWriteTest(unittest.TestCase):
    def test_unverified_standby_modem_stops_before_slot_activation(self):
        source = OTA.read_text()
        verify_block = source.split('if ! gzip -dc "$WORK_DIR/md1img_b.img.gz" | dd', 1)[1]
        verify_block = 'if ! gzip -dc "$WORK_DIR/md1img_b.img.gz" | dd' + verify_block.split(
            '\n\t\t\t\t\tota_log "Slot B native modem verified OK', 1
        )[0]
        script = r"""
            WORK_DIR=.
            MODEM_RAW_SZ=5
            MODEM_RAW_SHA=$1
            gzip() { printf 'good\n'; }
            dd() { cat >/dev/null; [ "$FAILURE" != write ]; }
            sync() { [ "$FAILURE" != flush ]; }
            fast_read_bytes() {
                if [ "$FAILURE" = readback ]; then printf 'bad!\n'; else printf 'good\n'; fi
            }
            sha256sum() { shasum -a 256; }
            ota_log() { :; }
            set_job_state() { printf 'job=%s\n' "$1"; }
        """ + verify_block + "\nprintf 'slot may be armed\\n'"
        expected = hashlib.sha256(b"good\n").hexdigest()
        for failure in ("write", "flush", "readback", ""):
            with self.subTest(failure=failure):
                result = subprocess.run(
                    ["sh", "-c", 'FAILURE="$2"\n' + script, "test", expected, failure],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 1 if failure else 0, result.stderr)
                self.assertEqual(result.stdout.strip(), "job=failed" if failure else "slot may be armed")


class TrialGuardTest(unittest.TestCase):
    def test_trial_management_accepts_one_service_and_a_usable_lan_address(self):
        health = shell_function(TRIAL_GUARD.read_text(), "trial_management_ready")
        fixture = r'''
            uci() {
                [ "$*" = "-q get network.lan.device" ] || exit 99
                [ -n "$LAN_NAME" ] || return 1
                printf '%s\n' "$LAN_NAME"
            }
            ip() {
                [ "$*" = "-o address show dev $LAN_EXPECTED scope global" ] || exit 99
                printf '%s\n' "$LAN_ADDR"
            }
            pgrep() {
                [ "$1" = "-x" ] || exit 99
                case " $LAN_SERVICES " in *" $2 "*) return 0 ;; esac
                return 1
            }
            LAN_NAME="$1" LAN_EXPECTED="$2" LAN_SERVICES="$3" LAN_ADDR="$4"
            trial_management_ready
        '''
        ipv4 = "2: br-lan inet 192.0.2.5/24 scope global br-lan"
        ipv6 = "3: home.12 inet6 fd00:1234::1/64 scope global"
        for name, lan, expected_lan, service, addresses, healthy in (
            ("LuCI only", "", "br-lan", "uhttpd", ipv4, True),
            ("SSH only", "", "br-lan", "dropbear", ipv4, True),
            ("IPv6-only on configured VLAN", "home.12", "home.12", "dropbear", ipv6, True),
            ("invalid configured name", "port one", "br-lan", "uhttpd", ipv4, True),
            ("no management process", "", "br-lan", "", ipv4, False),
            ("no address", "", "br-lan", "uhttpd dropbear", "", False),
            ("IPv6 link-local", "", "br-lan", "dropbear", "2: br-lan inet6 fe80::1/64 scope link", False),
            ("IPv6 link-local incorrectly marked global", "", "br-lan", "dropbear",
             "2: br-lan inet6 febf::1/64 scope global", False),
            ("IPv4 link-local", "", "br-lan", "dropbear", "2: br-lan inet 169.254.1.1/16 scope global", False),
            ("IPv6 address pending DAD", "home.12", "home.12", "uhttpd", ipv6 + " tentative", False),
            ("IPv6 failed DAD", "home.12", "home.12", "uhttpd", ipv6 + " dadfailed", False),
            ("another usable address", "home.12", "home.12", "dropbear", ipv6 + " deprecated\n" + ipv4, True),
        ):
            with self.subTest(variant=name):
                result = subprocess.run(
                    ["sh", "-c", health + fixture, "test", lan, expected_lan, service, addresses],
                    capture_output=True, text=True,
                )
                self.assertEqual(result.returncode, 0 if healthy else 1, result.stderr)

    def test_operator_commands_stop_on_conflict_busy_or_missing_write_readback(self):
        stubs = r"""
            . "$STATE"
            AIR6_TRIAL_CONFIG=./trial
            AIR6_TRIAL_CONFIRMED=./confirmed
            detect_active_slot() { printf '%s\n' "$CURRENT"; }
            air6_lock_slot() { [ "$CASE" != busy ]; }
            air6_bootctrl_ready() { return 0; }
            dd() { cat > token; }
            sync() { return 0; }
            logger() { return 0; }
            hexdump() {
                case "$*" in
                    *'/dev/mmcblk0p1')
                        if [ "$CASE" = mismatched ]; then
                            printf 'ffffffffffffffffffff'
                        else
                            command hexdump -v -e '1/1 "%02x"' token
                        fi ;;
                    *) command hexdump "$@" ;;
                esac
            }
            air6_queue_reboot() { touch reboot_requested; }
        """
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp)
            (path / "stubs").write_text(stubs)
            for mode in ("confirm", "rollback"):
                code = (REPO / f"custom_files/usr/sbin/qwrt-slot-{mode}").read_text().replace(
                    ". /usr/lib/air6-ota-state", ". ./stubs", 1,
                )
                for case, current, target, success in (
                    ("busy", "b", "a", False),
                    ("mismatched", "b", "a", False),
                    ("conflict", "a", "b", False),
                    ("good", "b", "a", True),
                ):
                    with self.subTest(mode=mode, case=case):
                        for name in ("confirmed", "token", "reboot_requested"):
                            (path / name).unlink(missing_ok=True)
                        (path / "trial").write_text("ORIG_SLOT='a'\nTRIAL_SLOT='b'\nTRIAL_TIMEOUT_SEC='600'\n")
                        result = subprocess.run(
                            ["sh", "-c", code, "test", *([target] if mode == "rollback" else [])],
                            cwd=tmp, env={"STATE": str(OTA_STATE), "CASE": case, "CURRENT": current,
                                          "PATH": "/usr/bin:/bin"}, capture_output=True, text=True,
                        )
                        self.assertEqual(result.returncode, 0 if success else 1, result.stderr)
                        self.assertEqual((path / "confirmed").is_file(), success and mode == "confirm")
                        self.assertEqual((path / "trial").is_file(), not (success and mode == "confirm"))
                        self.assertEqual((path / "reboot_requested").is_file(), success and mode == "rollback")

    def test_fallback_requires_successful_write_flush_and_readback(self):
        source = TRIAL_GUARD.read_text()
        script = "".join(shell_function(source, name) for name in (
            "fallback_token", "verify_orig_fallback", "arm_orig_fallback",
        ))
        script += r"""
            dd() {
                cat > token
                [ "$FAILURE" != write ]
            }
            sync() { [ "$FAILURE" != flush ]; }
            air6_bootctrl_ready() { grep -qx 'PARTNAME=misc' partname; }
            hexdump() {
                case "$*" in
                    *'/dev/mmcblk0p1')
                        if [ "$FAILURE" = readback ]; then
                            printf '00000000000000000000'
                        else
                            command hexdump -v -e '1/1 "%02x"' token
                        fi ;;
                    *) command hexdump "$@" ;;
                esac
            }
            FAILURE=$2
            arm_orig_fallback "$1"
        """
        with tempfile.TemporaryDirectory() as tmp:
            (pathlib.Path(tmp) / "partname").write_text("PARTNAME=misc\n")
            for slot, failure in (("a", ""), ("b", ""), ("a", "write"), ("b", "flush"), ("a", "readback"), ("c", "")):
                with self.subTest(slot=slot, failure=failure):
                    result = subprocess.run(["sh", "-c", script, "test", slot, failure], cwd=tmp)
                    self.assertEqual(result.returncode, 1 if failure or slot == "c" else 0)

    def test_automatic_reboot_requires_fallback_to_still_match(self):
        script = shell_function(TRIAL_GUARD.read_text(), "reboot_to_original") + r"""
            logger() { :; }
            air6_trial_pending() { [ ! -f confirmed ]; }
            air6_lock_slot() { :; }
            air6_unlock_slot() { :; }
            air6_read_trial() { AIR6_TRIAL_ORIG=a; AIR6_TRIAL_SLOT=b; }
            detect_active_slot() { echo b; }
            air6_queue_reboot() { printf 'reboot queued\n'; }
            FALLBACK=$1
            verify_orig_fallback() { [ "$FALLBACK" = ready ]; }
            reboot_to_original a 'health check failed'
        """
        with tempfile.TemporaryDirectory() as tmp:
            for state in ("ready", "changed", "confirmed"):
                with self.subTest(state=state):
                    if state == "confirmed":
                        (pathlib.Path(tmp) / "confirmed").touch()
                    result = subprocess.run(
                        ["sh", "-c", script, "test", state], cwd=tmp, capture_output=True, text=True
                    )
                    self.assertEqual(result.returncode, 1 if state == "changed" else 0)
                    self.assertEqual(result.stdout.strip(), "reboot queued" if state == "ready" else "")


@unittest.skipUnless(shutil.which("mksquashfs") and shutil.which("unsquashfs"), "needs squashfs-tools")
class ReleaseRootfsTest(unittest.TestCase):
    def test_accepts_matching_rootfs_and_rejects_stale_files_or_version(self):
        verify = runpy.run_path(str(PACKAGER))["verify_rootfs_sources"]
        with tempfile.TemporaryDirectory(prefix="air6-release-test-") as tmp:
            tmp = pathlib.Path(tmp)
            overlay = tmp / "custom_files"
            sources = {
                "etc/air6-ota-version.json": json.dumps({"version": "26.12.06", "buildCode": 2026120203}),
                "www/cgi-bin/air6-modem-api": "modem API fixture\n",
            }
            archive = io.BytesIO()
            with tarfile.open(fileobj=archive, mode="w") as stream:
                for name, content in sources.items():
                    file = overlay / name
                    file.parent.mkdir(parents=True, exist_ok=True)
                    file.write_text(content)
                    data = content.encode()
                    entry = tarfile.TarInfo(name)
                    entry.size = len(data)
                    stream.addfile(entry, io.BytesIO(data))
            rootfs = tmp / "rootfs.img"
            subprocess.run(
                ["mksquashfs", "-", rootfs, "-tar", "-noappend", "-processors", "1"],
                input=archive.getvalue(),
                capture_output=True,
                check=True,
            )
            verify(rootfs, overlay, "26.12.06", 2026120203)
            with self.assertRaisesRegex(SystemExit, "does not match"):
                verify(rootfs, overlay, "26.12.07", 2026120301)
            (overlay / "www/cgi-bin/air6-modem-api").write_text("new modem API fixture\n")
            with self.assertRaisesRegex(SystemExit, "www/cgi-bin/air6-modem-api"):
                verify(rootfs, overlay, "26.12.06", 2026120203)


if __name__ == "__main__":
    unittest.main()
