import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest


WORKER = Path(__file__).resolve().parents[1] / 'custom_files/usr/libexec/air6-usb-apply'
SERVICE = WORKER.parents[2] / 'etc/init.d/air6-usb'
OCP = 'sys/devices/platform/usb_ocp/auto_recover'
ROLE = 'sys/class/usb_role/11201000.usb-role-switch/role'
UDC = 'sys/class/udc/11201000.usb/state'
READY = 'var/run/air6-usb.ready'
MODE = 'usb_mode.config.mode'
NETWORK = 'usb_mode.config.network'
SAVED_OCP = 'usb_mode.config.ocp_autorecover'
MOCK = '''
import json
import os
from pathlib import Path
import sys

root = Path(os.environ['USB_FIXTURE'])
name, *args = sys.argv
saved = root / 'saved.json'
staged = root / 'staged.json'
config = json.loads(saved.read_text())
changes = json.loads(staged.read_text())
if Path(name).name == 'usb-mode':
    ocp = root / 'sys/devices/platform/usb_ocp/auto_recover'
    with (root / 'calls').open('a') as out:
        out.write(json.dumps({'mode': args[0], 'saved': config,
                              'ocp': ocp.read_text().strip() if ocp.exists() else None}) + '\\n')
    if os.environ.get('FAIL_ROLE') == args[0]:
        sys.exit(1)
    if os.environ.get('OCP_RESETS_ON_ROLE') == '1':
        ocp.write_text('1\\n')
    sys.exit(0)

if args[0] == '-q':
    args.pop(0)
op, key = args
if op == 'get':
    value = changes.get(key, config.get(key))
    if value is None:
        sys.exit(1)
    print(value)
elif op == 'set':
    key, value = key.split('=', 1)
    changes[key] = value
    staged.write_text(json.dumps(changes))
elif op == 'delete':
    changes[key] = None
    staged.write_text(json.dumps(changes))
elif op == 'commit':
    flag = root / 'failed-once'
    if os.environ.get('FAIL_COMMIT') == '1' and not flag.exists():
        flag.touch()
        sys.exit(1)
    config.update(changes)
    saved.write_text(json.dumps({k: v for k, v in config.items() if v is not None}))
    staged.write_text('{}')
    if os.environ.get('ATTACH_AFTER_COMMIT') == '1':
        (root / 'sys/class/udc/11201000.usb/state').write_text('configured\\n')
'''


class Air6UsbTransactionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.write(OCP, '1\n')
        self.write(ROLE, 'device\n')
        self.write(UDC, 'not attached\n')
        self.write(READY, 'device\n')
        self.write('var/run/air6-usb-apply.json', '{"state":"running"}')
        self.lock = self.root / 'var/run/air6-usb-apply.lock'
        self.lock.mkdir()
        self.baseline = {'usb_mode.config': 'config', MODE: 'device', NETWORK: 'ecm'}
        self.write('saved.json', json.dumps(self.baseline))
        self.write('staged.json', '{}')
        self.write('calls', '')
        mock = self.write('bin/uci', f'#!{sys.executable}\n' + MOCK)
        mock.chmod(0o755)
        usb_mode = self.root / 'usr/sbin/usb-mode'
        usb_mode.parent.mkdir(parents=True)
        usb_mode.symlink_to(mock)
        self.write('bin/sleep', '#!/bin/sh\nexit 0\n').chmod(0o755)

    def write(self, name, contents):
        target = self.root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(contents)
        return target

    def apply(self, *arguments, **settings):
        script = re.sub(r'(?<![\w/])/(sys|var|usr)/',
                        lambda match: f'{self.root}/{match[1]}/', WORKER.read_text())
        env = {'PATH': f'{self.root}/bin:/usr/bin:/bin', 'USB_FIXTURE': str(self.root)}
        result = subprocess.run(['/bin/sh', '-c', script, 'usb-apply', *arguments],
                                env={**env, **settings}, capture_output=True, text=True, timeout=6)
        self.assertEqual(self.lock.exists(), arguments[0] == '--ocp-only')
        job = json.loads((self.root / 'var/run/air6-usb-apply.json').read_text())
        calls = [json.loads(line) for line in (self.root / 'calls').read_text().splitlines()]
        return result.returncode, job, calls

    def test_saves_and_reads_back_overcurrent_before_role_switch(self):
        rc, job, calls = self.apply('host', 'rndis', '0', OCP_RESETS_ON_ROLE='1')
        self.assertEqual((rc, job['state']), (0, 'success'))
        self.assertEqual(calls, [{'mode': 'host', 'ocp': '0', 'saved': {
            **self.baseline, MODE: 'host', NETWORK: 'rndis', SAVED_OCP: '0',
        }}])
        self.assertEqual((self.root / OCP).read_text(), '0\n')

    def test_commit_error_rolls_back_live_and_saved_overcurrent_without_switching(self):
        rc, job, calls = self.apply('host', 'rndis', '0', FAIL_COMMIT='1')
        self.assertEqual((rc, job['state'], calls), (1, 'failed', []))
        self.assertEqual((self.root / OCP).read_text(), '1\n')
        self.assertEqual(json.loads((self.root / 'saved.json').read_text()), self.baseline)

    def test_role_failure_rolls_back_mode_protocol_and_overcurrent(self):
        rc, job, calls = self.apply('host', 'rndis', '0', FAIL_ROLE='host')
        self.assertEqual((rc, job['state']), (1, 'failed'))
        self.assertEqual([call['mode'] for call in calls], ['host', 'device'])
        self.assertEqual(calls[1]['saved'], self.baseline)
        self.assertEqual((self.root / OCP).read_text(), '1\n')

    def test_host_switch_rechecks_attached_computer_after_saving(self):
        rc, job, calls = self.apply('host', 'rndis', '0', ATTACH_AFTER_COMMIT='1')
        self.assertEqual((rc, job['state'], calls), (1, 'failed', []))
        self.assertEqual((self.root / OCP).read_text(), '1\n')
        self.assertEqual(json.loads((self.root / 'saved.json').read_text()), self.baseline)

    def test_unavailable_overcurrent_blocks_a_combined_request(self):
        (self.root / OCP).unlink()
        rc, job, calls = self.apply('host', 'rndis', '0')
        self.assertEqual((rc, job['state'], calls), (1, 'failed', []))
        self.assertEqual(json.loads((self.root / 'saved.json').read_text()), self.baseline)

    def test_service_restores_only_a_saved_valid_overcurrent_setting(self):
        script = SERVICE.read_text().replace(f'/{OCP}', str(self.root / OCP))
        for saved, expected in (('0', '0\n'), ('unknown', '1\n'), (None, '1\n')):
            with self.subTest(saved=saved):
                self.write(OCP, '1\n')
                config = dict(self.baseline)
                if saved is not None:
                    config[SAVED_OCP] = saved
                self.write('saved.json', json.dumps(config))
                result = subprocess.run(['/bin/sh', '-c', script + '\nrestore_usb_ocp'],
                                        env={'PATH': f'{self.root}/bin:/usr/bin:/bin',
                                             'USB_FIXTURE': str(self.root)}, capture_output=True,
                                        text=True, timeout=6)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual((self.root / OCP).read_text(), expected)

    def test_legacy_role_request_works_without_overcurrent_support(self):
        (self.root / OCP).unlink()
        rc, job, calls = self.apply('host', 'ecm')
        self.assertEqual((rc, job['state']), (0, 'success'))
        self.assertEqual(calls, [{'mode': 'host', 'ocp': None, 'saved': {**self.baseline, MODE: 'host'}}])

    def test_ocp_only_and_legacy_overcurrent_never_switch_role(self):
        rc, job, calls = self.apply('device', 'ecm', '0')
        self.assertEqual((rc, job['state'], calls), (0, 'success', []))
        self.assertEqual((self.root / OCP).read_text(), '0\n')
        self.lock.mkdir()
        rc, job, calls = self.apply('--ocp-only', '1')
        self.assertEqual((rc, job['state'], calls), (0, 'success', []))
        self.assertEqual((self.root / OCP).read_text(), '1\n')


if __name__ == '__main__':
    unittest.main()
