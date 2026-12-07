'use strict';

import { create_aps } from 'air6.wifi_aps';

function check(condition, message) {
	if (!condition) die(message);
}

function copy(value) { return json(sprintf('%J', value)); }

const radios = [{ id: 'radio4', band: '2g' }, { id: 'radio8', band: '5g' }];
const shared = {
	'.type': 'wifi-iface', mode: 'ap', network: 'lan', ssid: 'Same name',
	disabled: '1', encryption: 'psk2+ccmp', key: 'fixture_password', ieee80211w: '0',
};

function fixture() {
	const f = {
		stored: {
			radio4: { '.type': 'wifi-device', disabled: '1', channel: '6', htmode: 'EHT20', txpower: '16' },
			radio8: { '.type': 'wifi-device', disabled: '0', channel: '149', htmode: 'EHT80' },
			default_radio4: { ...shared, device: ['radio4'], network: ['lan'], dtim_period: '3' },
			default_radio8: { ...shared, device: 'radio8' },
			other_guest: { '.type': 'wifi-iface', mode: 'ap', network: 'guest', device: 'radio8', ssid: 'Guest' },
		},
		events: [], live: {}, host: {}, commits: 0, fail_set: null, fail_commit: false,
	};
	function service() {
		const state = copy(f.stored);
		const c = {
			get: (_pkg, s, opt) => opt == null ? state[s]?.['.type'] : state[s]?.[opt],
			get_all: (_pkg, s) => state[s],
			foreach: (_pkg, kind, callback) => {
				for (let name, section in state) {
					if (section['.type'] == kind) callback({ ...section, '.name': name });
				}
			},
			set: (_pkg, s, opt, value) => {
				if (opt == f.fail_set) return false;
				if (value == null) {
					state[s] = { '.type': opt };
				} else {
					state[s][opt] = value;
				}
				return true;
			},
			delete: (_pkg, s, opt) => {
				delete state[s][opt];
				return true;
			},
			commit: (pkg) => {
				f.commits++;
				check(pkg == 'wireless', 'Wrong UCI package');
				if (f.fail_commit) return false;
				f.stored = state;
				return true;
			},
		};
		return create_aps(c, {
			wireless_status: () => f.live,
			ap_status: (ifname) => {
				push(f.events, ifname);
				return f.host[ifname];
			},
		});
	}
	f.save = (form, mlo) => service().save(form, radios, mlo || {});
	f.status = () => service().status(radios, {});
	return f;
}

{
	const f = fixture(), original_guest = sprintf('%J', f.stored.other_guest);
	let status = f.status();
	check(length(status) == 2 && status[0].band == '2g' && status[1].band == '5g', 'Expected both bands');
	check(status[0].available && status[0].has_key && status[0].radio_disabled &&
		!status[0].enabled && !status[0].running && status[0].key == null, 'Only expose key presence');
	const started = f.save({ band: '2g', enabled: true, ssid: '中文无线', encryption: 'psk2+ccmp', key: '', hidden: true });
	check(started.ok && started.requires_wifi_reload && f.commits == 1, 'One wireless commit required');
	check(f.stored.default_radio4.hidden == '1' && f.stored.default_radio4.dtim_period == '3' &&
		f.stored.default_radio4.ieee80211w == '0' && f.stored.default_radio4.key == shared.key,
		'Unchanged authentication and unrelated AP fields must be preserved');
	check(f.stored.radio4.disabled == '0' && f.stored.radio4.channel == '6' && f.stored.radio4.txpower == '16',
		'Enabling may only reenable the backing radio');
	check(sprintf('%J', f.stored.other_guest) == original_guest, 'Unrelated AP modified');
	f.live.radio4 = { interfaces: [{ section: 'default_radio4', ifname: 'phy0.0-ap0' }] };
	f.host['phy0.0-ap0'] = { status: 'ENABLED' };
	check(f.status()[0].running && f.events[0] == 'phy0.0-ap0', 'Expect running only from the matching BSS');
	check(f.save({ band: '2g', enabled: false }).ok && f.stored.radio4.disabled == '0', 'Stopping an AP must leave radio up');
	check(!f.status()[0].enabled && f.status()[0].running, 'Saved disabled and live enabled may differ');
	f.host['phy0.0-ap0'].status = 'ACS';
	check(!f.status()[0].running, 'An AP still selecting its channel is not enabled');
}

{
	const f=fixture();
	f.stored.default_radio4.network = 'guest';
	const original = sprintf('%J', f.stored.default_radio4);
	check(f.save({ band: '2g', enabled: true, ssid: '2 GHz', encryption: 'owe' }).ok, 'Create own AP next to guest');
	check(sprintf('%J', f.stored.default_radio4) == original &&
		f.stored.air6_wifi_2g.ifname == 'air6-ap24' && f.stored.air6_wifi_2g.ieee80211w == '2' &&
		f.stored.air6_wifi_2g.key == null && f.stored.air6_wifi_2g.network == 'lan', 'Safe owned OWE defaults');
	f.stored.default_radio4.network = 'lan';
	check(f.status()[0].ssid == '2 GHz', 'Existing owned section must stay selected');
}

for (let conflict in ['section', 'ifname', 'active ifname']) {
	const f = fixture();
	f.stored.default_radio8.air6_owner = 'unrelated';
	if (conflict == 'section') f.stored.air6_wifi_5g = { '.type': 'other' };
	if (conflict == 'ifname') f.stored.other_guest.ifname = 'air6-ap5';
	if (conflict == 'active ifname') f.live.radio8 = { interfaces: [{ section: 'other_guest', ifname: 'air6-ap5' }] };
	check(!f.status()[1].available, 'Reserved AP collision should be unavailable');
	check(!f.save({ band: '5g', enabled: true, ssid: '5 GHz', encryption: 'none' }).ok && !f.commits,
		'AP collision must not overwrite a foreign section or interface');
}

{
	const f = fixture();
	const same = (band) => ({ band, enabled: true, ssid: 'Same name', encryption: 'psk2+ccmp' });
	const exclusive = { enabled: true, comparison: false, exclusive: true };
	check(!f.save(same('5g'), exclusive).ok && f.commits == 0, 'Respect MLO exclusive mode');
	f.stored.air6_mlo = { '.type': 'wifi-iface', mode: 'ap', device: 'radio8', ssid: 'Same name', air6_5g_compare: '{}' };
	const comparison = { enabled: true, comparison: true, exclusive: true };
	check(!f.save(same('5g'), comparison).ok && f.commits == 0, 'Reject colliding comparison SSID on same radio');
	check(f.save(same('2g'), comparison).ok && f.commits == 1, 'Allow independent 2.4 while comparing at 5 GHz');
	f.stored.air6_mlo.mlo = '1';
	f.stored.air6_mlo.device = ['radio4', 'radio8'];
	delete f.stored.air6_mlo.air6_5g_compare;
	check(!f.save(same('5g'), { enabled: true, exclusive: false }).ok && f.commits == 1, 'Reject native MLO SSID collision');
	f.stored.air6_mlo.disabled = '1';
	check(f.save(same('5g')).ok && f.commits == 2, 'Independent regular APs can use the same SSID');
	check(f.save(same('5g')).requires_wifi_reload == false && f.commits == 2, 'No-op save should not commit');
}

{
	const f = fixture();
	const save = (encryption, key, ssid) => f.save({ band:'5g', enabled:true, encryption, key, ssid });
	const raw_psk = sprintf('%064d', 1);
	check(!save('wpa3', 'bad_new_mode', 'SSID').ok && !save('sae', raw_psk, 'SSID').ok && !f.commits,
		'Reject unsupported security and reject raw PSKs for SAE');
	check(!save('sae-mixed', 'short', 'SSID').ok && !save('psk2', 'foo\npassword', 'SSID').ok &&
		!save('psk2', 'fixture_password', 'bad\rssid').ok && !f.commits, 'Reject invalid text');
	check(save('psk2', raw_psk, 'SSID').ok && f.stored.default_radio8.ieee80211w == '1', '64 hex digits for WPA2');
	check(save('sae', 'fixture_password', 'SSID').ok && f.stored.default_radio8.ieee80211w == '2', 'Require SAE PMF');
	check(save('sae-mixed', '', 'SSID').ok && f.stored.default_radio8.ieee80211w == '1', 'Preserve passphrase in mixed mode');
	check(!save('none', 'unused_key', 'SSID').ok && save('none', '', 'SSID').ok &&
		f.stored.default_radio8.key == null && f.stored.default_radio8.ieee80211w == '0', 'No hidden password in open mode');
	f.stored.default_radio8.encryption = 'wpa2';
	f.stored.default_radio8.auth_server_addr = '192.0.2.1';
	check(save('wpa2', '', 'Keep enterprise').ok && f.stored.default_radio8.auth_server_addr == '192.0.2.1',
		'Unchanged existing security can preserve advanced settings');
}

{
	const f = fixture();
	f.fail_set = 'ssid';
	check(!f.save({ band: '2g', enabled: true, ssid: 'Replace SSID' }).ok &&
		f.commits == 0 && f.stored.default_radio4.ssid == shared.ssid, 'A staging error must stop before commit');
	f.fail_set = null;
	f.fail_commit = true;
	check(!f.save({ band: '2g', enabled: true, ssid: 'Replace SSID' }).ok &&
		f.stored.default_radio4.ssid == shared.ssid && f.stored.radio4.disabled == '1', 'Commit failure reported and state preserved');
}

print('Standalone Wi-Fi profiles, ownership, validation, status and save tests passed\n');
