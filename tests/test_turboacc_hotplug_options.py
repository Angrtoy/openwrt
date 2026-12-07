from pathlib import Path
import re
import subprocess
import tempfile
import unittest


FILES = Path(__file__).resolve().parents[1] / 'custom_files'
IFACE = FILES / 'etc/hotplug.d/iface/99-fix-wan-mss-ipv6'
NET = FILES / 'etc/hotplug.d/net/20-air6-smp-gro'
INIT = FILES / 'etc/init.d/turboacc'
MOCK = '''#!/bin/sh
name=${0##*/}
printf '%s %s\n' "$name" "$*" >> "$FIXTURE/calls"
case "$name:$*" in
    'uci:-q get turboacc.config.mss_clamp')
        [ -n "$MSS" ] && printf '%s\n' "$MSS" ;;
    'uci:-q get turboacc.config.smp_rps_boost')
        [ -n "$STEERING" ] && printf '%s\n' "$STEERING" ;;
    'uci:-q get network.wan.disabled') printf '%s\\n' "$WAN_DISABLED" ;;
    'ubus:call network.interface.wan status') printf '{"l3_device": "%s"}\\n' "$WAN_DEVICE" ;;
    'nft:list chain inet fw4 '*) cat "$FIXTURE/$5" ;;
    'nft:insert rule inet fw4 '*) printf '%s\n' "$*" >> "$FIXTURE/$5" ;;
    flock:*) [ "$LOCK_BUSY" = 0 ] ;;
    lsmod:*) echo 'hwnat 1 0' ;;
    *) exit 0 ;;
esac
'''


class TurboaccHotplugOptionTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        stub = self.write('bin/mock', MOCK)
        stub.chmod(0o755)
        for name in ('ethtool', 'flock', 'ip', 'lsmod', 'modprobe', 'nft', 'pidof', 'sleep',
                     'sysctl', 'taskset', 'ubus', 'uci'):
            (self.root / 'bin' / name).symlink_to(stub)
        (self.root / 'var/run').mkdir(parents=True)
        self.write('mangle_forward', '')
        self.write('mangle_postrouting', '')
        (self.root / 'etc/init.d').mkdir(parents=True)
        self.write('sys/class/net/ccmni2/tx_queue_len', '100\n')
        self.write('sys/class/net/ccmni2/queues/rx-0/rps_cpus', '2\n')
        self.write('sys/class/net/ccmni2/queues/rx-0/rps_flow_cnt', '32\n')

    def write(self, name, contents):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(contents)
        return path

    def run_script(self, target=IFACE, **settings):
        event = re.sub(r'(?<![\w/])/(sys|proc|var|tmp|etc|usr)/',
                       lambda match: f'{self.root}/{match[1]}/', target.read_text())
        if target == INIT:
            event += '\nbalance_t830_irqs_and_rps\n'
        elif target == NET:
            event = event.removesuffix('exit 0\n')
        event += '\nwait\n'
        self.write('calls', '')
        env = {'PATH': f'{self.root}/bin:/usr/bin:/bin', 'FIXTURE': str(self.root),
               'ACTION': 'ifup', 'INTERFACE': 'lan', 'MSS': '', 'STEERING': '',
               'LOCK_BUSY': '0', 'WAN_DISABLED': '1', 'WAN_DEVICE': 'ccmni2'}
        result = subprocess.run(['/bin/sh', '-c', event], env={**env, **settings}, text=True,
                                capture_output=True, timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)
        return (self.root / 'calls').read_text().splitlines()

    def test_wan_immediate_and_delayed_hotplug_never_insert_when_mss_is_off(self):
        for mss in ('0', 'off', 'false', 'no', 'disabled'):
            with self.subTest(mss=mss):
                calls = self.run_script(INTERFACE='wan', ACTION='ifupdate', MSS=mss)
                self.assertEqual(calls.count('uci -q get turboacc.config.mss_clamp'), 2)
                self.assertFalse(any(line.startswith('nft ') for line in calls))

    def test_installing_owned_mss_rules_is_idempotent_and_keeps_unrelated_rule(self):
        existing = 'oifname "wg0" tcp option maxseg size set 1360 comment "Guest VPN"\n'
        self.write('mangle_postrouting', existing)
        calls = self.run_script()
        rules = [line for line in calls if line.startswith('nft insert rule')]
        self.assertEqual(len(rules), 2)
        self.assertIn('mangle_forward iifname ccmni*', rules[0])
        self.assertIn('mangle_postrouting oifname ccmni*', rules[1])
        for rule in rules:
            self.assertNotIn('nfproto', rule)
            self.assertIn('tcp flags & ( syn | rst ) == syn', rule)
            self.assertIn('tcp option maxseg size 1361-65535 tcp option maxseg size set 1360', rule)
        self.assertTrue((self.root / 'mangle_postrouting').read_text().startswith(existing))
        self.assertFalse(any(line.startswith('nft insert rule') for line in self.run_script(MSS='1')))

    def test_hotplug_skips_runtime_repair_while_firewall_lock_is_held(self):
        calls = self.run_script(LOCK_BUSY='1')
        self.assertIn('flock -xn 9', calls)
        self.assertFalse(any(line.startswith('nft ') for line in calls))

    def test_gro_and_steering_opt_out_applies_to_both_hotplug_paths(self):
        queue = self.root / 'sys/class/net/ccmni2/queues/rx-0/rps_cpus'
        cases = (
            (IFACE, {'INTERFACE': 'wan', 'WAN_DISABLED': '0', 'DEVICE': 'ccmni2'}, '2\n'),
            (NET, {'INTERFACE': 'ccmni2', 'ACTION': 'add'}, '6\n'),
        )
        for path, event, enabled_mask in cases:
            with self.subTest(path=path):
                queue.write_text('2\n')
                disabled = self.run_script(path, STEERING='0', **event)
                self.assertEqual(queue.read_text(), '2\n')
                self.assertFalse(any(line.startswith('ethtool ') for line in disabled))
                enabled = self.run_script(path, STEERING='1', **event)
                self.assertEqual(queue.read_text(), enabled_mask)
                self.assertIn('ethtool -K ccmni2 rx-gro-list off', enabled)

    def test_steering_leaves_wifi_bridge_options_alone(self):
        settings = {
            'sys/class/net/air6-mld/brport/multicast_to_unicast': '1\n',
            'sys/class/net/air6-mld/brport/hairpin_mode': '1\n',
            'sys/kernel/debug/ieee80211/phy0/mt76/vow_atf': '1\n',
            'sys/kernel/debug/ieee80211/phy0/mt76/implicit_txbf': '0\n',
        }
        for target, action in ((IFACE, 'ifup'), (NET, 'add'), (INIT, 'boot')):
            with self.subTest(target=target):
                for name, value in settings.items():
                    self.write(name, value)
                calls = self.run_script(target, ACTION=action, INTERFACE='air6-mld', STEERING='1')
                for name, value in settings.items():
                    self.assertEqual((self.root / name).read_text(), value)
                if target == INIT:
                    self.assertEqual([call for call in calls if call.startswith('ethtool ')],
                                     ['ethtool -K ccmni2 rx-gro-list off'])
                else:
                    self.assertFalse(any(call.startswith('ethtool ') for call in calls))

    def test_single_and_multi_link_aps_use_the_same_queue_settings(self):
        for interface in ('air6-mld', 'air6-5g'):
            with self.subTest(interface=interface):
                initial = self.write(f'sys/class/net/{interface}/tx_queue_len', '100\n')
                rps = self.write(f'sys/class/net/{interface}/queues/rx-0/rps_cpus', '0\n')
                self.run_script(NET, ACTION='add', INTERFACE=interface, STEERING='1')
                self.assertEqual(initial.read_text().strip(), '2000')
                self.assertEqual(rps.read_text().strip(), '6')

    def test_wan_gro_reconnect_uses_only_the_current_cellular_interface(self):
        other_queue = self.write('sys/class/net/ccmni3/queues/rx-0/rps_cpus', '1\n')
        cases = (
            ({'ACTION': 'ifupdate', 'DEVICE': 'ccmni2'}, ['ethtool -K ccmni2 rx-gro-list off']),
            ({'ACTION': 'ifupdate', 'DEVICE': 'ccmni3'}, []),
            ({'ACTION': 'ifdown', 'DEVICE': 'ccmni2'}, []),
        )
        for event, expected in cases:
            with self.subTest(event=event):
                calls = self.run_script(IFACE, INTERFACE='wan', WAN_DISABLED='0', STEERING='1', **event)
                self.assertEqual([call for call in calls if call.startswith('ethtool ')], expected)
                self.assertEqual(other_queue.read_text(), '1\n')

    def test_ethernet_affinity_uses_hwirq_and_ignores_interrupt_counts(self):
        self.write('proc/interrupts', '''           CPU0       CPU2       CPU3
 101:      43209          0          0  GICv3  440 Edge     15100000.ethernet
 102:          0      44032          0  GICv3  432 Level    15100000.ethernet
 103:          0          0          0  GICv3  432 Level    15100000.ethernet
 104:        440          0          0  GICv3      Level    15100000.ethernet
 105:          0          0          0  GICv3  440 Level    mt7996e
 106:          0          0          0  GICv3  440 Level    unrelated
''')
        self.write('sys/kernel/irq/102/hwirq', 'unavailable\n')
        self.write('sys/kernel/irq/103/hwirq', '440\n')
        paths = {irq: self.write(f'proc/irq/{irq}/smp_affinity', 'f\n') for irq in range(101, 107)}
        self.run_script(INIT)
        self.assertEqual({irq: path.read_text().strip() for irq, path in paths.items()},
                         {101: '8', 102: '2', 103: '8', 104: '2', 105: '4', 106: 'f'})


if __name__ == '__main__':
    unittest.main()
