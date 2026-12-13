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

return view.extend({
	load: function() {
		return getApi('/cgi-bin/air6-modem-api?action=telemetry&force=1', 10000)
			.then(function(r) { return r.json(); })
			.catch(function() { return {}; });
	},

	render: function(data) {
		var m   = (data && data.modem) ? data.modem : {};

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
			E('h2', {}, _('5G AT Console')),

			E('div', { 'class': 'cbi-section' }, [
				E('h3', {}, _('AT Console')),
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
