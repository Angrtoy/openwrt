"""Guard the release against old geometry and stale r4 sources."""
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import build_air6_spft as spft


class Air6Spft(unittest.TestCase):
    def test_device_fixture(self):
        rows = (ROOT/'tests/air6-r4-probe.txt').read_text().splitlines()
        self.assertEqual(rows[3:47], (spft.ASSETS/'layout.txt').read_text().splitlines())
        self.assertEqual(rows[-2], spft.ROM_SHA+'  -')
        self.assertEqual(rows[-1], 'AIR6-END')
        self.assertEqual(spft.geometry()[27:29], [
            ('air6_b_data', 0x11a08000, 0x21ff0000),
            ('air6_b_meta', 0x339f8000, 65536)])
        self.assertEqual(spft.geometry()[45], ('fh_data', 0x5cb08000, 0xa000000))

    def test_wrong_target(self):
        good = spft.scatter()
        spft.verify_scatter(good)
        for old, new in [(b'0x3c408000', b'0x24408000'),
                         (b'0x20000000', b'0x8000000'),
                         (b'0x66b08000', b'0x5d308000'),
                         (b'rootfs_b.img', b'../wrong.img'),
                         (b'air6_b_meta', b'rootfs_a'),
                         (b'>false<', b'>true<'),
                         (b'SYS41', b'SYS42')]:
            with self.subTest(old=old), self.assertRaises(ValueError):
                spft.verify_scatter(good.replace(old, new, 1))
        with self.assertRaises(ValueError):
            spft.verify_scatter((ROOT/'tools/spft/MT6990_AirOS_scatter.xml').read_bytes())

    def test_only_one_write(self):
        parts = ET.fromstring(spft.scatter()).findall('.//partition_index')
        self.assertEqual([p.findtext('partition_name') for p in parts
                          if p.findtext('file_name') != 'NONE' or p.findtext('is_download') == 'true'],
                         ['rootfs_b'])

    def test_pinned_files(self):
        manifest = (spft.ASSETS/'upper.txt').read_text().splitlines()
        paths = set()
        for line in manifest:
            sha, mode, src, path = line.split()
            self.assertEqual(spft.digest(ROOT/src), sha, src)
            self.assertNotIn(path, paths)
            self.assertIn(mode, ['644', '755'])
            paths.add(path)
        self.assertEqual(len(paths), 43)
        self.assertIn('etc/air6-update.pub', paths)
        self.assertNotIn('etc/config/wireless', paths)
        wifi = (spft.ASSETS/'wifi-defaults.sh').read_text()
        self.assertIn("htmode='EHT160'", wifi)
        self.assertIn("exclusive='0'", wifi)
        self.assertEqual(wifi.count('$wifi_key'), 3)
        self.assertNotIn('12345678', wifi)


if __name__ == '__main__':
    unittest.main()
