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
                                      ('AirOS', 0x2cb08000, 32), ('Stock43', 0x2cb08000, 0xbd4f0000)]:
            with self.subTest(edition=edition):
                data_size = length if edition == 'Stock43' else length << 20
                self.assertEqual(spft.geometry(edition)[-2], ('user_data', user, data_size))
                small = edition in ('OpenWrt', 'AirOS', 'Stock43')
                image_size = (128 if small else 512) << 20
                expected = {'boot_b': (0x22408000 if small else 0x3a408000, 32 << 20),
                            'rootfs_b': (0x24408000 if small else 0x3c408000, image_size)}
                if edition != 'Single':
                    expected.update(boot_a=(0x11a08000, 32 << 20), rootfs_a=(0x13a08000, image_size))
                expected['user_data'] = (user, data_size)
                # Independent sector offsets from the reference GPT. B firmware
                # starts 384 MiB earlier on the two small layouts.
                for row in rows[3:47]:
                    n, name, sector, count = row.split()
                    n = int(n)
                    if n in (1, 7, 8, 9, 10, 42) or 14 <= n <= 24 or 27 <= n <= 37:
                        offset = 384 << 20 if small and n >= 27 else 0
                        if small and n == 42:
                            offset *= 2
                        expected[name] = (int(sector)*512-offset, int(count)*512)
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
                        if name not in ('md1img_b', 'md1dsp_b', 'boot_a', 'boot_b'):
                            target = target.removesuffix('_a').removesuffix('_b')
                        self.assertEqual(part.findtext('file_name'), target+'.img')
                        self.assertEqual(part.findtext('operation_type'), 'UPDATE')
                        self.assertEqual(part.findtext('type'), 'EXT4_IMG' if name.startswith('mcf') or
                                         name == 'user_data' else 'NORMAL_ROM')
                    else:
                        self.assertEqual(part.findtext('file_name'), 'NONE')
                self.assertFalse(expected)

    def test_stock_gpt(self):
        # Independent sector list from the A775 primary GPT, without identifiers.
        observed = []
        for line in (ROOT/'tests/air6-stock43.txt').read_text().splitlines():
            index, name, start, count = line.split()
            self.assertEqual(int(index), len(observed)+1)
            observed.append((name, int(start)*512, int(count)*512))
        self.assertEqual(len(observed), 43)
        self.assertEqual([k for k in spft.EDITIONS if spft.geometry(k)[3:-1] == observed], ['Stock43'])
        self.assertEqual(sum(observed[-1][1:]), 0xe9ff8000)
        self.assertEqual(spft.targets('Stock43'), spft.targets('Factory'))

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
