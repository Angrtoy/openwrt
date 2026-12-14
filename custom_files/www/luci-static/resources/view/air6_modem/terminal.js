'use strict';
'require view';
'require request';
'require rpc';
'require ui';

var QUICK_ATS = [
	'AT+CGMR',
	'AT+EDMFAPP=6,4',
	'AT+EDMFAPP=6,10',
	'AT+EPBSEH?',
	'AT+EMMCHLCK?',
	'AT+ECELL',
	'AT+CGDCONT?',
	'AT+EGMR=0,7'
];

function authHeaders(extra) {
	var h = Object.assign({}, extra || {});
	var sid = (rpc && typeof rpc.getSessionID === 'function') ? rpc.getSessionID() : ((window.L && L.env && L.env.sessionid) || '');
	if (sid && !/^0+$/.test(sid))
		h['Authorization'] = 'Bearer ' + sid;
	return h;
}

function getApi(url, timeoutMs) {
	return request.get(url, {
		headers: authHeaders(),
		timeout: timeoutMs || 10000
	});
}

function postApi(payload) {
	return request.post('/cgi-bin/air6-modem-api', JSON.stringify(payload), {
		headers: authHeaders({ 'Content-Type': 'application/json' }),
		timeout: 30000
	}).then(function(res) {
		var d = {};
		try { d = res.json(); } catch (e) {}
		if (!res.ok || d.ok === false)
			throw new Error(d.error || (_('Operation failed') + ' (' + res.status + ')'));
		return d;
	});
}

function slotCard(title, sub, active, btnText, onSwitch) {
	return E('div', {
		'style': 'flex:1;min-width:260px;padding:14px 16px;border-radius:10px;background:rgba(148,163,184,0.07);border:1px solid ' +
			(active ? 'rgba(16,185,129,0.45)' : 'rgba(148,163,184,0.22)') + ';display:flex;flex-direction:column;justify-content:space-between;gap:10px;'
	}, [
		E('div', {}, [
			E('div', { 'style': 'display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:6px;' }, [
				E('strong', { 'style': 'font-size:14.5px;' }, title),
				E('span', {
					'style': 'display:inline-block;padding:2px 9px;border-radius:999px;font-size:11.5px;font-weight:700;' +
						(active ? 'background:rgba(16,185,129,0.15);color:#10b981;border:1px solid rgba(16,185,129,0.35);' : 'background:rgba(148,163,184,0.14);opacity:0.8;')
				}, active ? _('Active Slot') : _('Standby Slot'))
			]),
			E('div', { 'style': 'font-size:12.5px;opacity:0.78;line-height:1.5;' }, sub)
		]),
		E('div', {}, [
			E('button', {
				'class': 'btn cbi-button ' + (active ? '' : 'cbi-button-apply'),
				'click': onSwitch
			}, btnText)
		])
	]);
}

return view.extend({
	load: function() {
		return getApi('/cgi-bin/air6-modem-api?action=telemetry&force=1', 10000)
			.then(function(r) { return r.json(); })
			.catch(function() { return {}; });
	},

	render: function(data) {
		var sys = (data && data.system) ? data.system : {};
		var m   = (data && data.modem) ? data.modem : {};
		var isSlotA = String(sys.activeSlot || 'Slot B').indexOf('A') !== -1;

		var cmdInput = E('input', { 'class': 'cbi-input-text', 'type': 'text', 'value': 'AT+EDMFAPP=6,4', 'style': 'width:320px;font-family:monospace;' });
		var outPre   = E('pre', { 'style': 'background:#0f172a;color:#e2e8f0;padding:14px;border-radius:10px;border:1px solid rgba(148,163,184,0.2);min-height:160px;max-height:420px;overflow:auto;font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12.5px;line-height:1.5;' }, _('Click a quick AT command above or \'Send AT Command\' to inspect raw MD800 modem output...'));
		var imeiInput = E('input', { 'class': 'cbi-input-text', 'type': 'text', 'style': 'width:240px;font-family:monospace;', 'placeholder': _('15-digit IMEI'), 'value': m.imei || '' });

		function runAt(cmd) {
			cmdInput.value = cmd;
			return postApi({ action: 'at_cmd', cmd: cmd }).then(function(r) {
				outPre.textContent = '$ ' + cmd + '\n' + (r.output || r.result || 'OK');
			}).catch(function(e) {
				outPre.textContent = '$ ' + cmd + '\nERROR: ' + e.message;
			});
		}

		var quickBar = E('div', { 'style': 'display:flex;flex-wrap:wrap;gap:6px;margin-bottom:10px;' });
		QUICK_ATS.forEach(function(q) {
			quickBar.appendChild(E('button', {
				'class': 'btn cbi-button',
				'style': 'font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-size:12px;',
				'click': ui.createHandlerFn(this, function() { return runAt(q); })
			}, q));
		});

		return E('div', { 'class': 'cbi-map' }, [
			E('h2', {}, _('5G AT Console, Dual A/B System Slots & IMEI Maintenance')),

			E('div', { 'class': 'cbi-section' }, [
				E('h3', {}, _('MD800 Baseband Interactive AT Console')),
				quickBar,
				E('div', { 'style': 'display:flex;gap:8px;margin-bottom:10px;flex-wrap:wrap;' }, [
					cmdInput,
					E('button', {
						'class': 'btn cbi-button cbi-button-apply',
						'click': ui.createHandlerFn(this, function() { return runAt(cmdInput.value.trim()); })
					}, _('Send AT Command'))
				]),
				outPre
			]),

			E('div', { 'class': 'cbi-section' }, [
				E('h3', {}, _('Dual A/B System Partition Switch')),
				E('div', { 'style': 'display:flex;gap:12px;flex-wrap:wrap;margin-top:8px;' }, [
					slotCard(
						_('Slot B - QWRT Primary System'),
						_('Runs QWRT R26.11.27 Max (Linux 6.18.65 + MT7990 Wi-Fi 7 MLO + Native RSA-2048 V86.P56 Full-Band & CA-218 Modem).'),
						!isSlotA,
						!isSlotA ? _('Reboot Current Slot B') : _('Switch to Slot B & Reboot'),
						ui.createHandlerFn(this, function() {
							if (!window.confirm(_('Switch boot target to Slot B (QWRT Linux 6.18.65) and reboot immediately?'))) return;
							return postApi({ action: 'system_maint', subAction: 'switch_slot', slot: 'b' }).then(function(r) {
								ui.addNotification(null, E('p', r.message || _('Switching to Slot B and rebooting...')), 'info');
							}).catch(function(e) { ui.addNotification(null, E('p', e.message), 'danger'); });
						})
					),
					slotCard(
						_('Slot A - Rescue / Fallback System'),
						_('Preserved independently on eMMC Slot A (Stock V109.P23 signed baseband) as a clean hardware fallback.'),
						isSlotA,
						isSlotA ? _('Reboot Current Slot A') : _('Switch to Slot A & Reboot'),
						ui.createHandlerFn(this, function() {
							if (!window.confirm(_('Switch boot target to Slot A fallback system and reboot immediately?'))) return;
							return postApi({ action: 'system_maint', subAction: 'switch_slot', slot: 'a' }).then(function(r) {
								ui.addNotification(null, E('p', r.message || _('Switching to Slot A and rebooting...')), 'info');
							}).catch(function(e) { ui.addNotification(null, E('p', e.message), 'danger'); });
						})
					)
				])
			]),

			E('div', { 'class': 'cbi-section' }, [
				E('h3', {}, _('Device IMEI Inspection & Factory Restore')),
				E('div', { 'class': 'cbi-value' }, [
					E('label', { 'class': 'cbi-value-title' }, _('Device IMEI (Factory backup: ') + (m.origImei || m.imei || '--') + ')'),
					E('div', { 'class': 'cbi-value-field' }, [
						imeiInput, ' ',
						E('button', {
							'class': 'btn cbi-button cbi-button-save',
							'style': 'margin-left:8px;',
							'click': ui.createHandlerFn(this, function() {
								return postApi({ action: 'set_mobile', subAction: 'imei', imei: imeiInput.value.trim() }).then(function(r) {
									ui.addNotification(null, E('p', r.message || _('IMEI updated')), 'info');
								}).catch(function(e) { ui.addNotification(null, E('p', e.message), 'danger'); });
							})
						}, _('Write IMEI')),
						' ',
						E('button', {
							'class': 'btn cbi-button',
							'click': ui.createHandlerFn(this, function() {
								return postApi({ action: 'set_mobile', subAction: 'restore_imei' }).then(function(r) {
									ui.addNotification(null, E('p', r.message || _('Restored factory backup IMEI')), 'info');
								}).catch(function(e) { ui.addNotification(null, E('p', e.message), 'danger'); });
							})
						}, _('Restore Factory IMEI'))
					])
				])
			])
		]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
