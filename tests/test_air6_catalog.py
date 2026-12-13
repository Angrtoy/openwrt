"""Check the prototype release chain against tracked files, never live user data."""
import hashlib
import json
from pathlib import Path
import tarfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
CATALOG = ROOT / 'ota/air6'


def sha(data):
    return hashlib.sha256(data).hexdigest()


class Air6Catalog(unittest.TestCase):
    def test_release_chain(self):
        previous = 2026121301
        for filename in [*sorted((CATALOG / 'history').glob('*.txt')), CATALOG / 'catalog.txt']:
            raw, _, _ = filename.read_bytes().splitlines()
            index = json.loads(raw)
            self.assertEqual(index['fromBuild'], previous)
            self.assertEqual(index['profile'], 'air6-512-v1')
            self.assertGreater(index['buildCode'], previous)
            previous = index['buildCode']
            archive = CATALOG / f'{previous}.tgz'
            self.assertEqual(index['bytes'], archive.stat().st_size)
            self.assertEqual(index['sha256'], sha(archive.read_bytes()))
            with tarfile.open(archive, 'r:gz') as stream:
                contents = {}
                for member in stream:
                    self.assertTrue(member.isfile())
                    self.assertNotIn(member.name, contents)
                    self.assertFalse(member.name.startswith('/'))
                    self.assertNotIn('..', Path(member.name).parts)
                    contents[member.name] = stream.extractfile(member).read()
            for line in contents['SHA256SUMS'].decode().splitlines():
                digest, path = line.split()
                self.assertEqual(sha(contents[path]), digest)
            for line in contents['guards'].decode().splitlines():
                digest, path = line.split()
                self.assertEqual(sha((ROOT / 'custom_files' / path.lstrip('/')).read_bytes()), digest)
            rows = contents['files'].decode().splitlines()
            expected = {'files', 'guards', 'SHA256SUMS'}
            expected.update('payload/' + row.split()[-1] for row in rows)
            self.assertEqual(set(contents), expected)
            self.assertTrue(rows[-1].endswith(' etc/air6-ota-version.json'))
            for row in rows:
                digest, _, _, _, path = row.split()
                self.assertEqual(sha(contents['payload/' + path]), digest)
                if filename.name == 'catalog.txt':
                    source = ROOT / 'profiles/air6' / path
                    if not source.exists():
                        source = ROOT / 'custom_files' / path
                    self.assertEqual(sha(source.read_bytes()), digest)
            version = json.loads(contents['payload/etc/air6-ota-version.json'])
            self.assertEqual(version['buildCode'], previous)
            self.assertEqual(version['version'], index['version'])


if __name__ == '__main__':
    unittest.main()
