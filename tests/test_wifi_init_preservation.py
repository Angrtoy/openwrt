import os
from pathlib import Path
import subprocess
import tempfile
import unittest


SOURCE = Path(__file__).resolve().parents[1] / "custom_files/etc/hotplug.d/ieee80211/99-qwrt-wifi-enable"


class WifiInitPreservation(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "wireless").write_text("config wifi-device 'radio0'\n")
        code = SOURCE.read_text().replace("/etc/config/wireless", '"$FIXTURE/wireless"')
        for marker in (
            ".qwrt_wifi_initialized", ".qwrt_wifi_mlo_v2", ".qwrt_wifi_mlo_v3",
            ".qwrt_wifi_mlo_v4", ".air6-ota-preserved-config", ".qwrt_wifi_reload_pending",
        ):
            code = code.replace(f"/etc/{marker}", '"$FIXTURE/' + marker + '"')
        code = code.replace("/tmp/air6-wifi-defaults.lock", '"$FIXTURE/lock"')
        code = code.replace("/bin/board_detect", "board_detect").replace("/sbin/wifi", "wifi")
        code = code.rsplit("exit 0", 1)[0] + "wait\n"
        self.script = self.root / "hotplug"
        self.script.write_text(code)
        self.executable("sleep", "exit 0")
        self.executable("board_detect", "exit 0")
        self.executable("wifi", """
printf '%s\n' "wifi $1" >> "$FIXTURE/events"
[ "$1" = config ] || [ "$FAIL_APPLY" != 1 ]
""")
        self.executable("uci", """
[ "$1" != -q ] || shift
case "$1 $2" in
    'show wireless')
        printf '%s\n' 'wireless.default_radio0=wifi-iface'
        ;;
    'get wireless.default_radio0.ssid') printf '%s\n' "$EXISTING_SSID" ;;
    'get wireless.default_radio0.encryption') printf '%s\n' none ;;
    'get wireless.default_radio0.disabled') printf '%s\n' 1 ;;
    'get wireless.default_radio0.key') exit 1 ;;
    'get wireless.radio0.band') printf '%s\n' 2g ;;
    'get wireless.radio1.band') printf '%s\n' 5g ;;
    'get wireless.radio2.band') exit 1 ;;
    'batch ') cat >/dev/null; printf '%s\n' batch >> "$FIXTURE/events" ;;
    *) printf '%s\n' "$*" >> "$FIXTURE/events" ;;
esac
""")

    def executable(self, name, body):
        tool = self.root / name
        tool.write_text("#!/bin/sh\n" + body + "\n")
        tool.chmod(0o755)

    def hotplug(self, ssid="OpenWrt", failure="0"):
        env = dict(os.environ, ACTION="add", FIXTURE=str(self.root),
                   PATH=str(self.root) + ":" + os.environ["PATH"],
                   EXISTING_SSID=ssid, FAIL_APPLY=failure)
        subprocess.run(["sh", str(self.script)], env=env, check=True, timeout=8)

    def test_existing_wifi_survives_missing_marker(self):
        self.hotplug(ssid="Owner network")
        self.assertFalse((self.root / "events").exists())

    def test_preserved_ota_skips_first_run(self):
        (self.root / ".air6-ota-preserved-config").touch()
        self.hotplug()
        self.assertFalse((self.root / "events").exists())

    def test_retry_reloads_without_overwriting_again(self):
        self.hotplug(failure="1")
        self.assertTrue((self.root / ".qwrt_wifi_reload_pending").is_file())
        self.assertFalse((self.root / ".qwrt_wifi_mlo_v4").exists())
        log = self.root / "events"
        count = log.read_text().count("batch")
        self.assertGreater(count, 0)
        self.hotplug(ssid="QWRT_MLO")
        self.assertTrue((self.root / ".qwrt_wifi_mlo_v4").is_file())
        self.assertEqual(log.read_text().count("batch"), count)


if __name__ == "__main__":
    unittest.main()
