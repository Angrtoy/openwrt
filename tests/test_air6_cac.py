"""Exercise the MLO readiness gate without hardware or touching any device."""
from pathlib import Path
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
GUARD = ROOT / 'profiles/air6/usr/sbin/air6-mlo-cac'


class Readiness(unittest.TestCase):
    def ready(self, ap='ENABLED', band='160', port='3'):
        source = GUARD.read_text()
        helpers = source[source.index('enabled() {'):source.index('# One radio restart')]
        helpers = helpers.replace('[ -d /sys/class/net/br-lan/brif/air6-mld ]', 'true')
        helpers = helpers.replace('cat /sys/class/net/air6-mld/brport/state', 'echo "$port"')
        sample = """
        ubus() {
            case "$2" in
                hostapd.air6-mld) echo ENABLED;;
                hostapd.phy0.1-ap1) echo "$ap";;
            esac
        }
        jsonfilter() { cat; }
        iw() {
            case "$2" in
                '') echo "Interface phy0.1-ap1";;
                air6-mld) echo 'channel 6 (2437 MHz), width: 20 MHz'
                          echo "channel 36 (5180 MHz), width: $band MHz";;
                phy0.1-ap1) echo "channel 36 (5180 MHz), width: 160 MHz";;
            esac
        }
        mld_ready
        """
        return subprocess.run(['sh', '-c', helpers+sample],
                              env=dict(ap=ap, band=band, port=port)).returncode == 0

    def test_both_links_and_forwarding(self):
        self.assertTrue(self.ready())
        self.assertFalse(self.ready(ap='DFS'))
        self.assertFalse(self.ready(ap=''))
        self.assertFalse(self.ready(port='0'))
        self.assertFalse(self.ready(band='80'))

    def test_native_start(self):
        script = GUARD.read_text()
        self.assertNotIn('uci set wireless', script)
        self.assertNotIn('uci commit wireless', script)
        self.assertIn('if mld_ready; then', script)
        self.assertIn('report incomplete', script)


if __name__ == '__main__':
    unittest.main()
