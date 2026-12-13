"""Independent checks for SP Flash Tool image geometry and offline selection."""
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import build_air6_spft as spft


class Air6Spft(unittest.TestCase):
    def test_layout(self):
        rows = (ROOT/'tests/air6-r4-probe.txt').read_text().splitlines()
        self.assertEqual(rows[3:47], (spft.ASSETS/'layout.txt').read_text().splitlines())
        self.assertEqual(rows[-2], spft.ROM_SHA+'  -')
        self.assertEqual(spft.geometry('Single')[27:29], [
            ('air6_b_data', 0x11a08000, 0x21ff0000), ('air6_b_meta', 0x339f8000, 65536)])
        for edition, user, length in [('Factory', 0x66b08000, 1536), ('Single', 0x66b08000, 1536),
                                      ('39Wrt', 0x5d308000, 1536), ('OpenWrt', 0x2cb08000, 128),
                                      ('AirOS', 0x2cb08000, 32)]:
            with self.subTest(edition=edition):
                self.assertEqual(spft.geometry(edition)[-2], ('user_data', user, length << 20))
                small = edition in ('OpenWrt', 'AirOS')
                image_size = (128 if small else 512) << 20
                expected = {'boot_b': (0x22408000 if small else 0x3a408000, 32 << 20),
                            'rootfs_b': (0x24408000 if small else 0x3c408000, image_size)}
                if edition != 'Single':
                    expected.update(boot_a=(0x11a08000, 32 << 20), rootfs_a=(0x13a08000, image_size))
                parts = ET.fromstring(spft.scatter(edition)).findall('.//partition_index')
                self.assertEqual(len(parts), 47 if small else 48)
                for i, part in enumerate(parts):
                    self.assertEqual(part.get('name'), 'SYS'+str(i))
                    name = part.findtext('partition_name')
                    on = name in expected
                    self.assertEqual(part.findtext('is_download'), str(on).lower())
                    self.assertEqual(part.findtext('is_upgradable'), str(on).lower())
                    if on:
                        self.assertEqual(part.findtext('region'), 'EMMC_USER')
                        start, size = expected.pop(name)
                        for key in ('linear_start_addr','physical_start_addr'):
                            self.assertEqual(int(part.findtext(key), 0), start)
                        self.assertEqual(int(part.findtext('partition_size'), 0), size)
                        target = 'rootfs' if name.startswith('rootfs') else name
                        self.assertEqual(part.findtext('file_name'), target+'.img')
                    else:
                        self.assertEqual(part.findtext('file_name'), 'NONE')
                self.assertFalse(expected)

    def test_offline(self):
        cmd = (spft.ASSETS/'Start.cmd').read_text().lower()
        for term in ('adb.exe', 'read-host', 'get-filehash', 'probe.sh', 'python', 'reset'):
            self.assertNotIn(term, cmd)
        for edition in spft.EDITIONS:
            self.assertIn('model='+edition.lower(), cmd)
            root = ET.fromstring(spft.flash(edition))
            self.assertEqual(root.findtext('dagent'), 'DA_BR.bin')
            self.assertEqual(root.findtext('scatter'), '../MT6990_openwrt_scatter.xml')


if __name__ == '__main__':
    unittest.main()
