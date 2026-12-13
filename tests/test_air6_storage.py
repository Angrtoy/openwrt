"""Exercise the actual init script against temporary paths and simulated mounts."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1]/'tools/air6-spft/air6-storage'


@unittest.skipUnless(shutil.which('hexdump') and shutil.which('sh'), 'requires POSIX sh and hexdump')
class Storage(unittest.TestCase):
    def scenario(self, missing='', cmdline='root=/dev/mmcblk0p39', eeprom=True):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for name in ('tmp/sysinfo', 'mnt/vendor/nvcfg', 'proc'):
                (root/name).mkdir(parents=True)
            (root/'tmp/sysinfo/board_name').write_text('softbank,air6')
            (root/'proc/cmdline').write_text(cmdline)
            (root/'proc/mounts').touch()
            if eeprom:
                (root/'mnt/vendor/nvcfg/e2p').write_bytes(bytes.fromhex('9079')+bytes(7678))
            script = SCRIPT.read_text()
            for folder in ('tmp', 'mnt', 'proc', 'data'):
                script = script.replace(' /'+folder, ' ./'+folder).replace('"/'+folder, '"./'+folder)
                script = script.replace('=/'+folder, '=./'+folder).replace('>/'+folder, '>./'+folder)
            # Never perform any mounts or link block devices in this test.
            script += """
discover() { :; }
link_partition() { :; }
readlink() { echo "$2"; }
mount_existing() { [ "$1" != "$missing" ]; }
mount() { [ "$2" = tmpfs ] && echo tmpfs > simulated; }
logger() { :; }
sleep() { :; }
missing=$1
start
"""
            subprocess.run(['sh', '-c', script, 'test', missing], cwd=root, check=False)
            return ((root/'tmp/air6-storage.ready').exists(),
                    (root/'tmp/air6-wifi/mt7990_eeprom.bin').exists(),
                    (root/'simulated').exists(),
                    (root/'tmp/air6-storage.state').read_text())

    def test_data_failure(self):
        result = self.scenario('user_data')
        self.assertEqual(result[:3], (True, True, True))
        self.assertIn('slot=b eeprom=ready data=tmpfs', result[3])

    def test_wifi_independent(self):
        for part in ('nvdata', 'protect1', 'protect2', 'mcf1', 'mcf2'):
            self.assertEqual(self.scenario(part)[:2], (False, True))
        self.assertEqual(self.scenario('nvcfg')[:2], (False, False))
        self.assertEqual(self.scenario(eeprom=False)[:2], (True, False))

    def test_slot(self):
        self.assertIn('slot=a ', self.scenario(cmdline='root=/dev/mmcblk0p26')[3])
        for line in ('root=/dev/mmcblk0p26 bootslot=b', ''):
            self.assertEqual(self.scenario(cmdline=line)[:2], (False, True))


if __name__ == '__main__':
    unittest.main()
