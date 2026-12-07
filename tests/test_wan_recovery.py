import json
import os
from pathlib import Path
import re
import subprocess
import tempfile
import unittest


FILES = Path(__file__).resolve().parents[1] / 'custom_files'
HOTPLUG = 'etc/hotplug.d/iface/99-fix-wan-mss-ipv6'
WATCH = 'usr/sbin/air6-netwatch'
REPLAY = 'usr/lib/air6-replay-start'
TURBOACC = 'etc/init.d/turboacc'

MOCK = r'''#!/bin/sh
name=${0##*/}
printf '%s %s\n' "$name" "$*" >> "$FIXTURE/calls"
case "$name:$*" in
    'uci:-q get network.wan.disabled') printf '%s\n' "$DISABLED" ;;
    'uci:-q get network.wan.proto') printf '%s\n' "$WAN_PROTO" ;;
    'uci:-q get network.wan.mtu') printf '%s\n' "$WAN_MTU" ;;
    'uci:-q get network.wan.user_dataroaming') printf '%s\n' "$ROAM_PREFERENCE" ;;
    'uci:-q get network.lan.ipv6') printf '%s\n' "$LAN_IPV6" ;;
    'uci:-q get dhcp.lan.ra') printf '%s\n' "$LAN_RA" ;;
    'uci:-q get dhcp.lan') [ "$DHCP_OWNED" = 1 ] && echo dhcp || exit 1 ;;
    'uci:-q get dhcp.lan.interface') [ "$DHCP_OWNED" = 1 ] && echo lan || exit 1 ;;
    'uci:-q get dhcp.@dnsmasq[0]') echo dnsmasq ;;
    'uci:-q get dhcp.@dnsmasq[0].port') printf '%s\n' "$DNS_PORT" ;;
    'uci:-q get dhcp.@dnsmasq[0].noresolv') echo 1 ;;
    'uci:-q get dhcp.@dnsmasq[0].server') echo '127.0.0.1#6053 /lab.test/192.0.2.53' ;;
    'uci:-q get dhcp.@dnsmasq[0].cachesize') [ -n "$DNS_CACHE" ] && echo "$DNS_CACHE" || exit 1 ;;
    'uci:-q get dhcp.@dnsmasq[0].filter_aaaa') [ -n "$DNS_AAAA" ] && echo "$DNS_AAAA" || exit 1 ;;
    'uci:-q changes dhcp') printf '%s' "$DNS_PENDING_CHANGES" ;;
    'uci:-q set dhcp.'*|'uci:-q commit dhcp') exit 0 ;;
    'uci:-q get network.rf_lock.cell_lock_persist') printf '%s\n' "$LOCK_PERSIST" ;;
    'uci:-q get network.rf_lock.lock_source') printf '%s\n' "$LOCK_SOURCE" ;;
    uci:*) exit 1 ;;
    ubus:*) printf '{"up":%s,"l3_device":"%s"}\n' "$WAN_UP" "$WAN_DEV" ;;
    'ip:-4 addr show dev '*)
        if [ "$RX_ADVANCE" = 1 ]; then
            counter="$FIXTURE/sys/class/net/ccmni2/statistics/rx_packets"
            n=$(cat "$counter")
            printf '%s\n' "$((n + 1))" > "$counter"
        fi
        [ "$ADDR4" != 1 ] || echo 'inet 192.0.2.2/24' ;;
    'ip:-6 addr show dev '*) [ "$ADDR6" != 1 ] || echo 'inet6 2001:db8::2/64' ;;
    'ip:-4 -o addr show dev '*) printf '2: %s inet 192.0.2.2/24\n' "$WAN_DEV" ;;
    'ip:-6 -o addr show dev '*) printf '2: %s inet6 2001:db8::2/64\n' "$WAN_DEV" ;;
    'netstat:-lnu')
        printf 'udp 0 0 0.0.0.0:%s *:*\n' "$DNS_PORT"
        if [ "$DHCP_LISTENS" = 1 ]; then echo 'udp 0 0 0.0.0.0:67 *:*'; fi ;;
    'pidof:dnsmasq') exit 0 ;;
    pidof:*) exit 1 ;;
    'curl:-q -4 '*)
        if [ "$CURL4_FIRST_OK" = 1 ] && [ ! -e "$FIXTURE/first-curl" ]; then
            touch "$FIXTURE/first-curl"
            printf '0.120003'
            exit 0
        fi
        printf '%s' "$CURL4_CONNECT_TIME"
        exit "$CURL4_RESULT" ;;
    'curl:-q -6 '*) printf '%s' "$CURL6_CONNECT_TIME"; exit "$CURL6_RESULT" ;;
    'ping:-4 '*) exit "$PING4_RESULT" ;;
    'ping:-6 '*) exit "$PING6_RESULT" ;;
    ifup:*) exit "$IFUP_RESULT" ;;
    timeout:*--show_sim_status) echo SIM_STATUS_READY ;;
    timeout:*--show_register_status) echo "$REGISTER_STATE" ;;
    timeout:*'EMMCHLCK?')
        if [ -e "$FIXTURE/anchor-release" ]; then
            echo "$ANCHOR_AFTER"
        else
            echo "$ANCHOR_BEFORE"
        fi ;;
    timeout:*EMMCHLCK=0) touch "$FIXTURE/anchor-release"; echo "$ANCHOR_RELEASE_RESULT" ;;
    'nft:list chain inet fw4 mangle_forward'|'nft:list chain inet fw4 mangle_postrouting')
        [ "$NFT_CHAINS" = 1 ] ;;
    'nft:list chain inet fw4 forward_lan') [ "$NFT_CHAINS" = 1 ] ;;
    'ip:link show 464-clatd') exit 1 ;;
    nft:*|lsmod:*|ps:*) exit 1 ;;
esac
'''


class WanRecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        bin_dir = self.root / 'bin'
        bin_dir.mkdir()
        stub = bin_dir / 'mock'
        stub.write_text(MOCK)
        stub.chmod(0o755)
        for name in ('conntrack', 'curl', 'ethtool', 'ifup', 'ip', 'killall', 'logger', 'lsmod',
                     'modprobe', 'netstat', 'nft', 'pidof', 'ping', 'ps', 'reboot',
                     'sleep', 'sync', 'sysctl', 'timeout', 'ubus', 'uci'):
            (bin_dir / name).symlink_to(stub)
        self.env = {
            'PATH': f'{bin_dir}:/usr/bin:/bin', 'FIXTURE': str(self.root),
            'WAN_DEV': 'ccmni2', 'WAN_PROTO': 'ql_datacall', 'WAN_UP': 'false',
            'DISABLED': '0', 'WAN_MTU': '1500', 'DNS_PORT': '5353',
            'ADDR4': '1', 'ADDR6': '1', 'PING4_RESULT': '1', 'PING6_RESULT': '1',
            'CURL4_RESULT': '7', 'CURL6_RESULT': '0', 'CURL4_FIRST_OK': '0',
            'CURL4_CONNECT_TIME': '0.000000', 'CURL6_CONNECT_TIME': '0.000000',
            'IFUP_RESULT': '7', 'TEST_TICKS': '1', 'ANCHOR_RELEASE_RESULT': 'OK',
            'LOCK_PERSIST': '0', 'LOCK_SOURCE': '', 'NFT_CHAINS': '0',
            'DHCP_OWNED': '0', 'DHCP_LISTENS': '1', 'DNS_PENDING_CHANGES': '',
            'DNS_CACHE': '128', 'DNS_AAAA': '0', 'LAN_IPV6': '0', 'LAN_RA': 'disabled',
            'ANCHOR_BEFORE': '+EMMCHLCK: 1,11,0,504990,,2', 'ANCHOR_AFTER': '+EMMCHLCK: 0',
            'RX_ADVANCE': '0',
            'ROAM_PREFERENCE': '1', 'REGISTER_STATE': 'REGISTER_STATE_UNKNOWN',
        }
        self.write('proc/uptime', '300.0 300.0\n')
        self.write('proc/self/stat', f'{os.getpid()} (sh) S 1\n')
        self.write('proc/sys/kernel/random/boot_id', 'test-boot\n')
        self.write('sys/kernel/ccci/boot', 'md1:4\n')
        self.write('sys/class/net/ccmni2/mtu', '1500\n')
        self.write('sys/class/net/br-lan/mtu', '1500\n')
        self.write('sys/class/net/ccmni2/statistics/rx_packets', '10\n')
        self.write('tmp/air6-storage.ready', '')
        self.write('var/run/air6-replay.completed', 'test-boot\n')
        self.write('var/run/air6-replay.ready', 'test-boot\n')
        self.write('etc/init.d/dnsmasq', '#!/bin/sh\nprintf \'dnsmasq %s\\n\' "$*" >> "$FIXTURE/calls"\n')
        (self.root / 'etc/init.d/dnsmasq').chmod(0o755)
        self.write('etc/init.d/mtk_netagent', '#!/bin/sh\nprintf \'netagent %s\\n\' "$*" >> "$FIXTURE/calls"\n')
        (self.root / 'etc/init.d/mtk_netagent').chmod(0o755)
        self.write('usr/lib/air6-nr/start.sh', 'echo provision >> "$FIXTURE/calls"\n')

    def write(self, path, value):
        target = self.root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(value)

    def fixture_paths(self, script):
        # All absolute device, state and service paths go to the temporary fixture.
        return re.sub(r'(?<![\w/])/(sys|proc|tmp|data|var|etc|usr)/',
                      lambda match: f'{self.root}/{match[1]}/', script)

    def run_script(self, filename, expected_exit=0, **settings):
        script = self.fixture_paths((FILES / filename).read_text())
        if filename == WATCH:
            script = script.replace('\nset -u\n', '''
set -u
test_ticks=0
sleep() {
    if [ "$1" = 30 ]; then
        test_ticks=$((test_ticks + 1))
        [ "$test_ticks" -lt "$TEST_TICKS" ] || exit 0
    fi
}
''', 1)
        elif filename == HOTPLUG:
            # Observe the delayed handler without leaving a test subprocess running.
            script += '\nwait\n'
        elif filename == TURBOACC:
            # Source service definitions and test only the dedicated DNS path.
            script += '\napply_dns_defaults "$PROXY_ON" "$CACHE_OPTION" "$AAAA_OPTION"\n'
        call_log = self.root / 'calls'
        call_log.write_text('')
        result = subprocess.run(['/bin/sh', '-c', script], env={**self.env, **settings},
                                capture_output=True, text=True, timeout=7)
        self.assertEqual(result.returncode, expected_exit, result.stderr)
        return call_log.read_text().splitlines()

    def test_hotplug_changes_only_confirmed_cellular_wan_mtu(self):
        cases = [
            ({'INTERFACE': 'lan', 'ACTION': 'ifup', 'DEVICE': 'br-lan'}, False),
            ({'INTERFACE': 'wan', 'ACTION': 'ifup', 'DEVICE': 'ccmni2', 'WAN_DEV': ''}, False),
            ({'INTERFACE': 'wan', 'ACTION': 'ifupdate', 'DEVICE': 'ccmni1'}, False),
            ({'INTERFACE': 'wan', 'ACTION': 'ifup', 'DEVICE': 'br-lan', 'WAN_DEV': 'br-lan'}, False),
            ({'INTERFACE': 'wan', 'ACTION': 'ifdown', 'DEVICE': 'ccmni2'}, False),
            ({'INTERFACE': 'wan', 'ACTION': 'ifupdate', 'DEVICE': 'ccmni2', 'WAN_MTU': '1380'}, False),
            ({'INTERFACE': 'wan', 'ACTION': 'ifupdate', 'DEVICE': 'ccmni2', 'WAN_MTU': '1600'}, False),
            ({'INTERFACE': 'wan', 'ACTION': 'ifup', 'DEVICE': 'ccmni2'}, True),
        ]
        self.write('tmp/.air6_last_wan_sig', 'br-lan|192.0.2.1/24|\n')
        for settings, should_set in cases:
            with self.subTest(settings=settings):
                calls = self.run_script(HOTPLUG, **settings)
                changes = [call for call in calls if call.startswith('ip link set')]
                self.assertEqual(bool(changes), should_set)
                self.assertTrue(all(call == 'ip link set dev ccmni2 mtu 1420' for call in changes))
                self.assertFalse(any(' route del ' in call or ' addr flush ' in call for call in calls))
                self.assertFalse(any(call.startswith('conntrack ') for call in calls))

    def test_mss_recovery_only_targets_cellular_traffic(self):
        calls = self.run_script(HOTPLUG, INTERFACE='lan', ACTION='ifup', NFT_CHAINS='1')
        rules = [call for call in calls if call.startswith('nft insert rule')]
        self.assertEqual(len(rules), 2)
        self.assertTrue(rules[0].startswith('nft insert rule inet fw4 mangle_forward iifname ccmni* '))
        self.assertTrue(rules[1].startswith('nft insert rule inet fw4 mangle_postrouting oifname ccmni* '))

    def test_hotplug_never_creates_unowned_nat64_reject(self):
        calls = self.run_script(HOTPLUG, INTERFACE='wan', ACTION='ifupdate', NFT_CHAINS='1')
        self.assertFalse(any('64:ff9b' in call or '464-clatd' in call for call in calls))

    def test_v6_rotation_preserves_current_ipv4_connections(self):
        self.write('tmp/.air6_last_wan_sig', 'ccmni1|192.0.2.2/24|2001:db8::1/64\n')
        calls = self.run_script(HOTPLUG, INTERFACE='wan', ACTION='ifupdate', DEVICE='ccmni2')
        self.assertEqual([call for call in calls if call.startswith('conntrack ')],
                         ['conntrack -D -f ipv6 -s 2001:db8::1'])

    def test_disabled_or_noncellular_wan_cannot_trigger_modem_recovery(self):
        self.write('sys/kernel/ccci/boot', 'md1:2\n')
        for settings in ({'DISABLED': '1'}, {'WAN_DEV': 'eth0', 'WAN_PROTO': 'dhcp'}):
            with self.subTest(settings=settings):
                calls = self.run_script(WATCH, TEST_TICKS='6', **settings)
                self.assertFalse(any(call.startswith(('reboot ', 'timeout ', 'ps ', 'ifup ')) for call in calls))
                self.assertFalse((self.root / 'tmp/air6-netwatch.state').exists())

    def test_dual_stack_survives_unreachable_ipv4(self):
        calls = self.run_script(WATCH, TEST_TICKS='6')
        state = (self.root / 'tmp/air6-netwatch.state').read_text()
        self.assertIn('status=idle_ok fails=0 dev=ccmni2', state)
        self.assertIn('ipv4_probe=failed ipv6_probe=ok', state)
        self.assertTrue(any(call.startswith('ping -4 -I ccmni2 ') for call in calls))
        self.assertTrue(any(call.startswith('curl -q -6 --interface if!ccmni2 --noproxy * ') for call in calls))
        self.assertFalse(any(call.startswith(('timeout ', 'ifup ')) for call in calls))

    def test_rx_activity_cannot_suppress_periodic_probe_and_recovery(self):
        calls = self.run_script(WATCH, RX_ADVANCE='1', CURL4_FIRST_OK='1',
                                CURL6_RESULT='7', TEST_TICKS='4')
        state = (self.root / 'tmp/air6-netwatch.state').read_text()
        self.assertIn('status=degraded fails=3', state)
        self.assertIn('ipv4_probe=failed ipv6_probe=failed', state)
        self.assertIn('ifup wan', calls)

    def test_tcp_can_confirm_ipv6_only_even_with_tls_validation_error(self):
        calls = self.run_script(WATCH, ADDR4='0', CURL6_RESULT='60',
                                CURL6_CONNECT_TIME='0.001337', TEST_TICKS='4')
        state = (self.root / 'tmp/air6-netwatch.state').read_text()
        self.assertIn('status=idle_ok fails=0', state)
        self.assertIn('ipv4_probe=unconfigured ipv6_probe=ok', state)
        self.assertFalse(any(call.startswith(('curl -q -4 ', 'ping ', 'ifup ')) for call in calls))

    def test_icmp_only_is_visible_but_does_not_trigger_wan_recovery(self):
        calls = self.run_script(WATCH, CURL6_RESULT='7', PING4_RESULT='0', TEST_TICKS='7')
        state = (self.root / 'tmp/air6-netwatch.state').read_text()
        self.assertIn('status=unverified fails=0', state)
        self.assertIn('ipv4_probe=icmp_only ipv6_probe=failed', state)
        self.assertFalse(any(call.startswith(('ifup ', 'timeout ', 'netagent ')) for call in calls))

    def test_probe_binding_errors_do_not_count_as_connectivity_failures(self):
        calls = self.run_script(WATCH, CURL4_RESULT='45', CURL6_RESULT='7', TEST_TICKS='6')
        state = (self.root / 'tmp/air6-netwatch.state').read_text()
        self.assertIn('status=unverified fails=0', state)
        self.assertIn('ipv4_probe=unknown ipv6_probe=failed', state)
        self.assertFalse(any(call.startswith(('ifup ', 'timeout ', 'netagent ')) for call in calls))

    def test_repeated_ipv6_only_failure_never_cycles_radio_or_netagent(self):
        self.write('tmp/air6-auto-100m.active', '504990\n')
        calls = self.run_script(WATCH, ADDR4='0', CURL6_RESULT='7', TEST_TICKS='8')
        state = (self.root / 'tmp/air6-netwatch.state').read_text()
        self.assertIn('ipv4_probe=unconfigured ipv6_probe=failed', state)
        self.assertEqual(calls.count('ifup wan'), 2)
        self.assertTrue(any('EMMCHLCK=0' in call for call in calls))
        self.assertFalse(any('CFUN=' in call or 'COPS=' in call or call.startswith('netagent ') for call in calls))

    def test_watchdog_preserves_wireless_driver_and_bridge_settings(self):
        files = {
            'sys/kernel/debug/ieee80211/phy0/mt76/vow_atf': '1\n',
            'sys/kernel/debug/ieee80211/phy0/mt76/implicit_txbf': '0\n',
            'sys/class/net/air6-mld/brport/multicast_to_unicast': '1\n',
            'sys/class/net/air6-mld/brport/hairpin_mode': '1\n',
        }
        for name, contents in files.items():
            self.write(name, contents)
        self.run_script(WATCH, TEST_TICKS='5')
        self.assertEqual({name: (self.root / name).read_text() for name in files}, files)

    def test_manual_lock_survives_both_data_recovery_stages(self):
        self.write('tmp/air6-auto-100m.active', '504990\n')
        calls = self.run_script(WATCH, CURL6_RESULT='7', TEST_TICKS='6',
                                LOCK_PERSIST='1', LOCK_SOURCE='manual')
        self.assertEqual(calls.count('ifup wan'), 2)
        self.assertFalse(any('--at_cmd' in call for call in calls))
        self.assertTrue((self.root / 'tmp/air6-auto-100m.active').exists())

    def test_only_a_confirmed_automatic_release_can_clear_its_marker(self):
        calls = self.run_script(WATCH, CURL6_RESULT='7', TEST_TICKS='6')
        self.assertFalse(any('EMMCHLCK=0' in call for call in calls))

        anchor = self.root / 'tmp/air6-auto-100m.active'
        self.write('tmp/air6-auto-100m.active', '504990\n')
        calls = self.run_script(WATCH, CURL6_RESULT='7', TEST_TICKS='3',
                                ANCHOR_AFTER='+EMMCHLCK: 1,11,0,504990,,2')
        self.assertTrue(any('EMMCHLCK=0' in call for call in calls))
        self.assertFalse(any('CFUN=' in call for call in calls))
        self.assertTrue(anchor.exists())

        (self.root / 'anchor-release').unlink()
        calls = self.run_script(WATCH, CURL6_RESULT='7', TEST_TICKS='3')
        self.assertTrue(any('EMMCHLCK=0' in call for call in calls))
        self.assertFalse(anchor.exists())

    def test_stale_anchor_marker_never_releases_a_different_active_lock(self):
        self.write('tmp/air6-auto-100m.active', '504990\n')
        calls = self.run_script(WATCH, CURL6_RESULT='7', TEST_TICKS='3',
                                ANCHOR_BEFORE='+EMMCHLCK: 1,11,41,533070,58,2')
        self.assertFalse(any('EMMCHLCK=0' in call for call in calls))
        self.assertFalse((self.root / 'tmp/air6-auto-100m.active').exists())

    def test_same_frequency_with_manual_pci_is_never_released(self):
        self.write('tmp/air6-auto-100m.active', '504990\n')
        calls = self.run_script(WATCH, CURL6_RESULT='7', TEST_TICKS='3',
                                ANCHOR_BEFORE='+EMMCHLCK: 1,11,41,504990,58,2')
        self.assertTrue(any('EMMCHLCK?' in call for call in calls))
        self.assertFalse(any('EMMCHLCK=0' in call for call in calls))

    def test_legacy_missing_lock_type_is_supported_but_explicit_mode_zero_is_preserved(self):
        self.write('tmp/air6-auto-100m.active', '504990\n')
        calls = self.run_script(WATCH, CURL6_RESULT='7', TEST_TICKS='3',
                                ANCHOR_BEFORE='+EMMCHLCK: 1,11,41,504990,,0')
        self.assertFalse(any('EMMCHLCK=0' in call for call in calls))
        calls = self.run_script(WATCH, CURL6_RESULT='7', TEST_TICKS='3',
                                ANCHOR_BEFORE='+EMMCHLCK: 1,11,41,504990,')
        self.assertTrue(any('EMMCHLCK=0' in call for call in calls))
        self.assertFalse((self.root / 'tmp/air6-auto-100m.active').exists())

    def test_recovery_defers_while_cell_policy_writer_is_busy(self):
        self.write('tmp/air6-auto-100m.active', '504990\n')
        lock = self.root / 'tmp/air6-cell-policy.lock'
        self.write('tmp/air6-cell-policy.lock/owner', f'{os.getpid()}\n')
        calls = self.run_script(WATCH, CURL6_RESULT='7', TEST_TICKS='6')
        self.assertFalse(any(call.startswith(('ifup ', 'timeout ')) for call in calls))
        self.assertTrue(lock.is_dir())
        (lock / 'owner').unlink()
        lock.rmdir()
        calls = self.run_script(WATCH, CURL6_RESULT='7', TEST_TICKS='3')
        self.assertIn('ifup wan', calls)
        self.assertFalse(lock.exists())

    def test_recovery_reaps_a_dead_writer_and_an_empty_abandoned_lock(self):
        lock = self.root / 'tmp/air6-cell-policy.lock'
        self.write('tmp/air6-cell-policy.lock/owner', '2147483647\n')
        calls = self.run_script(WATCH, CURL6_RESULT='7', TEST_TICKS='3')
        self.assertIn('ifup wan', calls)
        self.assertFalse(lock.exists())

        lock.mkdir()
        self.run_script(WATCH)
        self.assertTrue(lock.is_dir())
        self.run_script(WATCH, TEST_TICKS='2')
        self.assertFalse(lock.exists())

    def test_dns_settings_and_custom_listener_survive_recovery(self):
        resolver = 'nameserver 192.0.2.53\nnameserver 2001:db8::53\n'
        self.write('tmp/resolv.conf.d/resolv.conf.auto', resolver)
        calls = self.run_script(WATCH, DHCP_LISTENS='0', TEST_TICKS='4') + self.run_script(HOTPLUG, INTERFACE='wan', ACTION='ifup')
        self.assertEqual((self.root / 'tmp/resolv.conf.d/resolv.conf.auto').read_text(), resolver)
        self.assertFalse(any(call.startswith(('uci -q delete dhcp.', 'uci -q set dhcp.',
                                              'uci -q commit dhcp', 'dnsmasq start', 'dnsmasq restart'))
                             for call in calls))

    def test_dns_repair_for_owned_missing_listener_has_cooldown(self):
        calls = self.run_script(WATCH, DHCP_OWNED='1', DHCP_LISTENS='0', TEST_TICKS='4')
        self.assertEqual(calls.count('dnsmasq restart'), 1)

    def test_turboacc_fills_only_unset_enabled_dns_defaults(self):
        options = {'PROXY_ON': '0', 'CACHE_OPTION': '1', 'AAAA_OPTION': '1'}
        self.assertFalse(any(call.startswith('uci -q set ') for call in self.run_script(TURBOACC, **options)))
        calls = self.run_script(TURBOACC, DNS_CACHE='', DNS_AAAA='', **options)
        self.assertEqual([call for call in calls if call.startswith('uci -q set ')],
                         ['uci -q set dhcp.@dnsmasq[0].cachesize=4096',
                          'uci -q set dhcp.@dnsmasq[0].filter_aaaa=1'])
        self.assertEqual(calls.count('uci -q commit dhcp'), 1)
        calls = self.run_script(TURBOACC, DNS_CACHE='', DNS_AAAA='', DNS_PENDING_CHANGES='pending', **options)
        self.assertFalse(any(call.startswith(('uci -q set ', 'uci -q commit ')) for call in calls))

    def test_replay_distinguishes_missing_sim_from_completion_and_ifup_failure(self):
        self.run_script(REPLAY)
        self.assertFalse((self.root / 'var/run/air6-replay.ready').exists())
        status = json.loads((self.root / 'var/run/air6-replay.status.json').read_text())
        self.assertEqual(status, {'boot_id': 'test-boot', 'phase': 'attempted', 'nr_exit': 0, 'wan_start_exit': 7})
        self.assertTrue((self.root / 'var/run/air6-replay.completed').exists())
        self.write('data/air6-nr/test-boot/completed', 'ok\n')
        self.run_script(REPLAY, WAN_UP='true')
        self.assertEqual((self.root / 'var/run/air6-replay.ready').read_text(), 'test-boot\n')

    def test_radio_disabled_boot_skips_provisioning_and_ifup(self):
        calls = self.run_script(REPLAY, DISABLED='1')
        self.assertFalse(any(call.startswith(('provision', 'ifup ')) for call in calls))
        status = json.loads((self.root / 'var/run/air6-replay.status.json').read_text())
        self.assertEqual(status['phase'], 'wan_disabled')
        self.assertIsNone(status['nr_exit'])
        self.assertIsNone(status['wan_start_exit'])

    def test_late_storage_replay_is_retried_once_in_same_boot(self):
        marker = self.root / 'tmp/air6-storage.ready'
        marker.unlink()
        self.run_script(REPLAY, expected_exit=1)
        status_file = self.root / 'var/run/air6-replay.status.json'
        self.assertEqual(json.loads(status_file.read_text())['phase'], 'waiting_storage')
        self.assertFalse((self.root / 'var/run/air6-replay.completed').exists())
        self.assertNotIn('provision', self.run_script(WATCH, TEST_TICKS='3'))

        marker.touch()
        self.write(REPLAY, self.fixture_paths((FILES / REPLAY).read_text()))
        calls = self.run_script(WATCH, TEST_TICKS='2')
        self.assertEqual(calls.count('provision'), 1)
        self.assertEqual(json.loads(status_file.read_text())['phase'], 'attempted')
        self.assertTrue((self.root / 'var/run/air6-replay.completed').exists())

        (self.root / 'var/run/air6-replay.completed').unlink()
        self.write('var/run/air6-replay.storage-pending', 'test-boot\n')
        self.assertNotIn('provision', self.run_script(WATCH, TEST_TICKS='3'))

    def test_roaming_hold_prevents_replay_and_watchdog_from_dialing(self):
        self.write('usr/lib/air6-nr/start.sh',
                   'echo test-boot > "$FIXTURE/var/run/air6-replay.roaming-hold"\n'
                   'mkdir -p "$FIXTURE/data/air6-nr/test-boot"\n'
                   'echo ok > "$FIXTURE/data/air6-nr/test-boot/completed"\n')
        calls = self.run_script(REPLAY, ROAM_PREFERENCE='0')
        self.assertNotIn('ifup wan', calls)
        status = json.loads((self.root / 'var/run/air6-replay.status.json').read_text())
        self.assertEqual(status['phase'], 'roaming_hold')
        calls = self.run_script(WATCH, ROAM_PREFERENCE='0', TEST_TICKS='6', CURL6_RESULT='7')
        state = (self.root / 'tmp/air6-netwatch.state').read_text()
        self.assertIn('status=roaming_hold', state)
        self.assertFalse(any(call.startswith('ifup ') or '--at_cmd' in call for call in calls))
        self.run_script(WATCH, ROAM_PREFERENCE='0', REGISTER_STATE='REGISTER_STATE_HOME')
        self.assertFalse((self.root / 'var/run/air6-replay.roaming-hold').exists())

    def test_sim_hotplug_waits_for_provisioning_completion(self):
        ready = self.root / 'var/run/air6-replay.ready'
        ready.unlink()
        calls = self.run_script(WATCH, TEST_TICKS='4')
        self.assertEqual(calls.count('provision'), 2)
        self.assertFalse(ready.exists())
        self.write('usr/lib/air6-nr/start.sh',
                   'mkdir -p "$FIXTURE/data/air6-nr/test-boot"\n'
                   'echo ok > "$FIXTURE/data/air6-nr/test-boot/completed"\n')
        self.run_script(WATCH, TEST_TICKS='2')
        self.assertEqual(ready.read_text(), 'test-boot\n')


if __name__ == '__main__':
    unittest.main()
