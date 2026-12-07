'use strict';

import { create } from 'air6.mlo';

function check(condition, message) {
	if (!condition) die(message);
}

function copy(value) { return json(sprintf('%J', value)); }

function equal_config(actual, expected) {
	check(length(keys(actual)) == length(keys(expected)), 'Unexpected file or section option count');
	for (let key, value in expected)
		check(sprintf('%J', actual[key]) == sprintf('%J', value), 'Unexpected option value: ' + key);
}

function fixture() {
	const section = {
		'.name': 'air6_mlo', '.type': 'wifi-iface', air6_owner: 'air6-mlo-v1', mode: 'ap',
		ifname: 'air6-mld', disabled: '0', device: ['radio0', 'radio1'], mlo: '1', ssid: 'Fixture AP',
		key: 'fixture-test-key', network: ['lan'], encryption: 'sae', ieee80211w: '2',
		macaddr: '02:00:00:00:00:01', disassoc_low_ack: '1', skip_inactivity_poll: '0',
		wpa_group_rekey: '3600', wpa_master_rekey: '1200', multicast_to_unicast: '1', dtim_period: '3',
	};
	const persisted = {
		wireless: {
			air6_mlo: copy(section),
			radio0: {'.name': 'radio0', '.type': 'wifi-device', type: 'mac80211', phy: 'phy0', radio: '0',
				band: '2g', channel: '6', htmode: 'EHT40', disabled: '0'},
			radio1: {'.name': 'radio1', '.type': 'wifi-device', type: 'mac80211', phy: 'phy0', radio: '1',
				band: '5g', channel: '149', htmode: 'EHT80', disabled: '0'},
		},
		air6_mlo: {config: {'.type': 'config', snapshots: '{}', iface_snapshots: '{}', exclusive: '1'}},
	};
	const live = {'air6-mld': {info: '\n MLD with links:\n- link ID 0 link addr 02:00:00:00:00:02\n channel 6 (2437 MHz), width: 20 MHz\n' +
		'- link ID 1 link addr 02:00:00:00:00:03\n channel 149 (5745 MHz), width: 80 MHz'}};
	const board = {wlan: {phy0: {info: {
		radios: [{index: 0, bands: {'2G': true}}, {index: 1, bands: {'5G': true}}],
		bands: {'2G': {eht: true, modes: ['EHT20', 'EHT40']}, '5G': {eht: true, modes: ['EHT80', 'EHT160']}},
	}}}};
	const env = {
		board: () => board, name_in_use: false, fail_commit: false, writes: [], reloads: 0,
		hostapd_status: () => ({}), read_iw: (name) => live[name] || {},
	};
	env.ifname_exists=(name) => name=='air6-5g' && env.name_in_use;
	env.reload=() => { env.reloads++; return 0; };
	function actions() {
		const staged = copy(persisted);
		const c = {
			get: (pkg, name, opt) => opt==null?staged[pkg]?.[name]?.['.type']:staged[pkg]?.[name]?.[opt],
			get_all: (pkg, name) => staged[pkg][name],
			set: (pkg, name, opt, val) => {
				staged[pkg][name] ??= {};
				if (val==null) { val=opt; opt='.type'; }
				push(env.writes, [pkg, name, opt]);
				staged[pkg][name][opt]=val;
				return true;
			},
			delete: (pkg, name, opt) => {
				push(env.writes, [pkg, name, opt]);
				if (opt==null) delete staged[pkg][name];
				else delete staged[pkg][name][opt];
				return true;
			},
			foreach: (pkg, kind, callback) => {
				for (let name, row in staged[pkg])
					if (row['.type']==kind) callback(row);
			},
			reorder: () => true,
			commit: (pkg) => {
				if (env.fail_commit) return false;
				persisted[pkg]=staged[pkg];
				return true;
			},
		};
		return create(c, env);
	}
	return {persisted, section, live, env, actions};
}

function start(f) { return f.actions().configure({operation: 'compare_5g'}); }
function restore(f) { return f.actions().configure({operation: 'restore_mlo'}); }

{
	const f=fixture();
	const result=start(f);
	check(result.ok && result.requires_wifi_reload, '5 GHz should stage without an automatic reload');
	const w=f.persisted.wireless, cfg=w.air6_mlo;
	check(length(f.env.writes)==4 && f.env.reloads==0, 'Only three AP options and the metadata should be staged');
	for (let write in f.env.writes)
		check(write[0]=='wireless' && write[1]=='air6_mlo' && write[2] in ['device','ifname','mlo','air6_5g_compare'],
			'Comparison writes must be scoped to the managed AP');
	check(cfg.ifname=='air6-5g' && cfg.device=='radio1' && cfg.mlo==null, 'Expected a normal AP on radio1');
	check(w.radio1.channel=='149' && w.radio1.htmode=='EHT80', 'Comparison must keep radio channel and width');
	for (let key, value in f.section)
		if (!(key in ['device','ifname','mlo'])) check(sprintf('%J', cfg[key])==sprintf('%J',value), 'Unrelated AP option changed');
	check(f.actions().status().active_ifname=='air6-mld' && !f.actions().status().comparison_live,
		'Old active AP must remain observable while the changes are only staged');
	check(!f.actions().configure({}).ok && !f.actions().disable().ok, 'Legacy edits must not overwrite comparison metadata');

	delete f.live['air6-mld'];
	f.live['air6-5g']={info: '\n type AP\n channel 149 (5745 MHz), width: 80 MHz'};
	check(f.actions().status().comparison_ready, 'Expected matching active 5 GHz comparison');
	f.live['air6-5g'].info=replace(f.live['air6-5g'].info,'width: 80','width: 40');
	check(f.actions().status().comparison_live && !f.actions().status().comparison_ready,
		'An active comparison on a different width must not appear matched');
	cfg.disassoc_low_ack='0';
	const reverted=restore(f);
	check(reverted.ok && reverted.requires_wifi_reload, 'Restoring an active comparison requires a Wi-Fi reload');
	const expected=copy(f.section);
	expected.disassoc_low_ack='0';
	equal_config(f.persisted.wireless.air6_mlo,expected);
	check(f.actions().status().active_ifname=='air6-5g' && f.env.reloads==0,
		'Restoring settings must not claim that the existing AP was reloaded');
}

{
	const f=fixture();
	check(start(f).ok, 'Initial staging failed');
	const canceled=restore(f);
	check(canceled.ok && !canceled.requires_wifi_reload, 'Canceling an unapplied comparison requires no reload');
	equal_config(f.persisted.wireless.air6_mlo,f.section);
}

{
	const f=fixture();
	f.env.fail_commit=true;
	check(!start(f).ok, 'Failed UCI commit must not return success');
	equal_config(f.persisted.wireless.air6_mlo,f.section);
	f.env.fail_commit=false;
	check(start(f).ok, 'Initial staging failed');
	const before=copy(f.persisted.wireless.air6_mlo);
	f.env.fail_commit=true;
	check(!restore(f).ok, 'Failed UCI rollback commit must not return success');
	equal_config(f.persisted.wireless.air6_mlo,before);
	f.env.fail_commit=false;
	f.persisted.wireless.air6_mlo.device='operator_changed';
	check(!restore(f).ok && f.persisted.wireless.air6_mlo.device=='operator_changed',
		'Restore must preserve external edits to managed options');
}

for (let failure in ['interface name', 'duplicate SSID', 'automatic channel', 'width mismatch']) {
	const f=fixture();
	const w=f.persisted.wireless;
	if (failure=='interface name') f.env.name_in_use=true;
	if (failure=='duplicate SSID') w.other={'.name':'other','.type':'wifi-iface',mode:'ap',ssid:f.section.ssid};
	if (failure=='automatic channel') w.radio1.channel='auto';
	if (failure=='width mismatch') w.radio1.htmode='EHT160';
	check(!start(f).ok && length(f.env.writes)==0, 'Comparison preflight missed ' + failure);
}

{
	const f=fixture();
	const save=f.actions().configure({ssid:f.section.ssid, encryption:'sae', devices:['radio0','radio1'],
		modes:{radio0:'EHT40',radio1:'EHT80'}, hidden:false, exclusive:false});
	const cfg=f.persisted.wireless.air6_mlo;
	check(save.ok && save.reloading && f.env.reloads==1 && cfg.mlo=='1', 'Normal MLO API behavior changed');
	for (let key in ['network','disassoc_low_ack','skip_inactivity_poll','wpa_group_rekey','wpa_master_rekey',
	                 'multicast_to_unicast','dtim_period','macaddr','key'])
		check(sprintf('%J',cfg[key])==sprintf('%J',f.section[key]), 'Normal MLO save reset ' + key);
}

function save_profile(f, enabled, ssid, exclusive, mode) {
	return f.actions().configure({operation:'save_mlo', enabled, ssid, encryption:'sae',
		devices:['radio0','radio1'], modes:{radio0:'EHT40',radio1:mode || 'EHT80'}, hidden:false, exclusive});
}

{
	const f=fixture();
	check(start(f).ok, 'Expected a retained 5 GHz comparison');
	delete f.live['air6-mld'];
	f.live['air6-5g']={info: '\n type AP\n channel 149 (5745 MHz), width: 80 MHz'};
	const expected=copy(f.persisted);
	f.env.fail_commit=true;
	check(!save_profile(f,true,'New MLO',false).ok, 'A failed commit must be reported');
	equal_config(f.persisted.wireless.air6_mlo,expected.wireless.air6_mlo);
	equal_config(f.persisted.air6_mlo.config,expected.air6_mlo.config);
	f.env.fail_commit=false;
	const save=save_profile(f,true,'New MLO',false);
	const status=f.actions().status();
	check(save.ok && save.requires_wifi_reload && f.env.reloads==0, 'Saving MLO must not reload Wi-Fi');
	check(status.mlo_enabled && !status.comparison && status.comparison_live && status.active_ifname=='air6-5g',
		'Independent saved and active states must survive editing from 5 GHz comparison');
	check(status.ssid=='New MLO' && f.persisted.wireless.air6_mlo.key==f.section.key, 'Password was not preserved');
}

{
	const f=fixture();
	f.persisted.air6_mlo.config.exclusive='1';
	check(start(f).ok, 'Expected a retained 5 GHz comparison');
	f.persisted.wireless.extra={'.name':'extra','.type':'wifi-iface',mode:'ap',device:'radio0',ssid:'Extra'};
	check(!restore(f).ok, 'Exclusive MLO must not silently take over a newly enabled standalone AP');
	check(save_profile(f,true,'MLO',false).ok && f.persisted.wireless.extra.disabled!='1',
		'Explicit coexistence save must preserve the newly enabled AP');
}

{
	const f=fixture();
	f.persisted.wireless.radio1.disabled='1';
	check(save_profile(f,true,'New MLO',false,'EHT160').ok, 'Enabling a disabled MLO radio should work');
	f.persisted.wireless.standalone={'.name':'standalone','.type':'wifi-iface',device:['radio1'],mode:'ap',ssid:'Standalone'};
	const paused=save_profile(f,false,'Rename paused MLO',false,'EHT160');
	const status=f.actions().status();
	check(paused.ok && status.configured && !status.mlo_enabled && status.ssid=='Rename paused MLO',
		'Paused profile must retain its editable settings');
	check(f.persisted.wireless.radio1.disabled=='0', 'Pausing MLO must not disable a running standalone radio');
	check(f.persisted.wireless.radio1.htmode=='EHT80' && status.modes.radio1=='EHT160', 'Saved widths must stay separate from current radio widths');
	check(f.persisted.wireless.air6_mlo.key==f.section.key && f.env.reloads==0, 'Pausing must retain the key and defer reload');
}

{
	const f=fixture();
	f.persisted.wireless.standalone={'.name':'standalone','.type':'wifi-iface',device:'radio1',mode:'ap',ssid:'Shared'};
	check(!save_profile(f,true,'Shared',false).ok, 'MLO and a coexisting standalone AP must use distinguishable names');
	check(f.persisted.wireless.air6_mlo.ssid==f.section.ssid && f.env.reloads==0, 'Name conflict must not change or reload Wi-Fi');
}

print('Native MLO comparison, status, failure, restore and normal-save fixtures passed\n');
