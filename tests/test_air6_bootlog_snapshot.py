from pathlib import Path
import re
import subprocess
import tempfile
import unittest


ARCHIVER = Path(__file__).resolve().parents[1] / 'custom_files/usr/sbin/air6-bootlog'
BOOT_ID = 'a2345678-1234-1234-1234-123456789abc'
MOCK = '''#!/bin/sh
case "${0##*/}" in
    dmesg) echo "$KERNEL" ;;
    timeout)
        if [ "$WAIT_FOR_LOGD" = 1 ] && [ ! -f "$ROOT/logd-ready" ]; then
            touch "$ROOT/logd-ready"
            exit 1
        fi
        [ "$SYSTEM_FAILURE" != 1 ] || exit 1
        echo "$SYSTEM" ;;
    cp)
        case "$COPY_MODE" in
            fail) exit 1 ;;
            corrupt) echo bad-archive > "$3" ;;
            *) /bin/cp "$@" ;;
        esac ;;
    sync) [ "$SYNC_FAILURE" != 1 ] ;;
    *) exit 0 ;;
esac
'''


class BootLogSnapshotTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        stub = self.write('bin/mock', MOCK)
        stub.chmod(0o755)
        for name in ('cp', 'dmesg', 'flock', 'mount', 'sleep', 'sync', 'timeout'):
            (self.root / 'bin' / name).symlink_to(stub)
        self.write('proc/sys/kernel/random/boot_id', BOOT_ID + '\n')
        self.write('proc/mounts', 'pstore /sys/fs/pstore pstore rw 0 0\nubi /data ubifs rw 0 0\n')
        self.ram = self.root / 'tmp/air6-bootlogs' / ('boot-' + BOOT_ID)
        self.archive = self.root / 'data/air6-bootlogs' / ('pstore-' + BOOT_ID) / 'dmesg-ramoops-0'

    def write(self, name, contents):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents)
        return path

    def capture(self, manual=False, **settings):
        shell = re.sub(r'(?<![\w/])/(sys|proc|tmp|data)/',
                       lambda match: f'{self.root}/{match[1]}/', ARCHIVER.read_text())
        # Mountpoint comparisons refer to the text in the mocked /proc/mounts.
        shell = shell.replace(f"' {self.root}/sys/fs/pstore '", "' /sys/fs/pstore '")
        env = {'PATH': f'{self.root}/bin:/usr/bin:/bin', 'ROOT': str(self.root),
               'KERNEL': 'kernel log', 'SYSTEM': 'system log', 'SYSTEM_FAILURE': '0',
               'WAIT_FOR_LOGD': '0', 'COPY_MODE': '', 'SYNC_FAILURE': '0'}
        argv = ['/bin/sh', '-c', shell, 'bootlog'] + (['--once'] if manual else [])
        return subprocess.run(argv, env={**env, **settings}, text=True, capture_output=True, timeout=5)

    def test_absent_logd_is_retried_and_manual_snapshot_refreshes_done_record(self):
        first = self.capture(WAIT_FOR_LOGD='1')
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertTrue((self.root / 'logd-ready').exists())
        self.assertTrue((self.ram / '.done').exists())
        self.assertEqual(self.capture(SYSTEM='ignored').returncode, 0)
        self.assertEqual((self.ram / 'system.txt').read_text(), 'system log\n')
        self.assertEqual(self.capture(manual=True, SYSTEM='fresh snapshot').returncode, 0)
        self.assertEqual((self.ram / 'system.txt').read_text(), 'fresh snapshot\n')
        self.assertEqual(self.capture(manual=True, SYSTEM_FAILURE='1').returncode, 1)
        self.assertEqual((self.ram / 'system.txt').read_text(), 'fresh snapshot\n')

    def test_copy_corruption_or_flush_failure_preserves_pstore_for_retry(self):
        src = self.write('sys/fs/pstore/dmesg-ramoops-0', 'recorded crash\n')
        for failure in ({'COPY_MODE': 'fail'}, {'COPY_MODE': 'corrupt'}, {'SYNC_FAILURE': '1'}):
            with self.subTest(failure=failure):
                self.assertEqual(self.capture(**failure).returncode, 1)
                self.assertEqual(src.read_text(), 'recorded crash\n')
                self.assertFalse((self.ram / '.done').exists())
        self.assertEqual(self.capture().returncode, 0)
        self.assertEqual(self.archive.read_text(), 'recorded crash\n')
        self.assertFalse(src.exists())
        self.assertTrue((self.ram / '.done').exists())

    def test_unmounted_data_keeps_pstore_while_ram_logs_still_refresh(self):
        src = self.write('sys/fs/pstore/dmesg-ramoops-0', 'recorded crash\n')
        self.write('proc/mounts', 'pstore /sys/fs/pstore pstore rw 0 0\n')
        self.assertEqual(self.capture().returncode, 1)
        self.assertTrue(src.exists())
        self.assertFalse(self.archive.exists())
        self.assertTrue((self.ram / 'kernel.txt').exists())
        self.assertFalse((self.ram / '.done').exists())


if __name__ == '__main__':
    unittest.main()
