'use strict';
'require view';
'require dom';
'require request';
'require rpc';
'require ui';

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
		timeout: timeoutMs || 15000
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
			throw new Error(d.error || (_('SMS operation failed') + ' (' + res.status + ')'));
		return d;
	});
}

function smsPill(text, style) {
	return E('span', {
		'style': 'display:inline-flex;align-items:center;padding:2px 9px;border-radius:999px;font-size:11.5px;font-weight:700;' + style
	}, text);
}

return view.extend({
	load: function() {
		return getApi('/cgi-bin/air6-modem-api?action=sms_list', 15000)
			.then(function(r) { return r.json(); })
			.catch(function() { return { messages: [] }; });
	},

	render: function(initial) {
		var listBox    = E('div', {});
		var phoneInput = E('input', { 'class': 'cbi-input-text', 'type': 'text', 'placeholder': _('Recipient number (e.g. phone number or carrier short code)'), 'style': 'width:260px;font-family:monospace;' });
		var textInput  = E('textarea', { 'class': 'cbi-input-textarea', 'rows': '3', 'style': 'width:100%;max-width:560px;', 'placeholder': _('Enter SMS text (supports Unicode / CJK and multi-part long SMS)...') });

		function renderMessages(msgs) {
			var arr = Array.isArray(msgs) ? msgs : [];
			var tbl = E('table', { 'class': 'table' }, [
				E('tr', { 'class': 'tr table-titles' }, [
					E('th', { 'class': 'th', 'width': '13%' }, _('Status')),
					E('th', { 'class': 'th', 'width': '16%' }, _('Recipient')),
					E('th', { 'class': 'th', 'width': '18%' }, _('Timestamp')),
					E('th', { 'class': 'th' }, _('Message')),
					E('th', { 'class': 'th', 'width': '11%' }, _('Action'))
				])
			]);

			if (arr.length === 0) {
				tbl.appendChild(E('tr', { 'class': 'tr placeholder' }, [
					E('td', { 'class': 'td', 'colspan': '5' }, _('No SMS messages in inbox'))
				]));
			} else {
				arr.forEach(function(m) {
					var isSent = (m.type === 'sent');
					var badge = isSent
						? smsPill(_('Sent'), 'background:rgba(16,185,129,0.14);color:#10b981;border:1px solid rgba(16,185,129,0.3);')
						: (m.read
							? smsPill(_('Read'), 'background:rgba(148,163,184,0.12);border:1px solid rgba(148,163,184,0.22);')
							: smsPill(_('Unread'), 'background:rgba(59,130,246,0.15);color:#3b82f6;border:1px solid rgba(59,130,246,0.34);'));

					tbl.appendChild(E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td' }, badge),
						E('td', { 'class': 'td' }, E('span', {
							'style': 'display:inline-block;padding:2px 8px;border-radius:6px;background:rgba(148,163,184,0.12);font-family:monospace;font-weight:700;'
						}, m.phone || '--')),
						E('td', { 'class': 'td', 'style': 'font-family:monospace;font-size:12px;opacity:0.82;' }, m.timeStr || '--'),
						E('td', { 'class': 'td', 'style': 'white-space:pre-wrap;word-break:break-word;line-height:1.55;' }, m.text || ''),
						E('td', { 'class': 'td' }, [
							E('button', {
								'class': 'btn cbi-button cbi-button-remove',
								'click': ui.createHandlerFn(this, function() {
									return postApi({ action: 'sms_action', subAction: 'delete', id: m.id }).then(function() {
										return reloadList();
									});
								})
							}, _('Delete'))
						])
					]));
				});
			}
			dom.content(listBox, tbl);
		}

		function reloadList() {
			return getApi('/cgi-bin/air6-modem-api?action=sms_list', 15000)
				.then(function(r) { return r.json(); })
				.then(function(d) { renderMessages(d.messages || []); });
		}

		renderMessages((initial && initial.messages) || []);

		return E('div', { 'class': 'cbi-map' }, [
			E('h2', {}, _('5G Native PDU SMS Center')),
			E('div', { 'class': 'cbi-section' }, [
				E('h3', {}, _('Compose New SMS')),
				E('div', { 'class': 'cbi-value' }, [
					E('label', { 'class': 'cbi-value-title' }, _('Recipient Number')),
					E('div', { 'class': 'cbi-value-field' }, [
						phoneInput,
						E('span', { 'style': 'display:inline-flex;gap:6px;margin-left:10px;flex-wrap:wrap;' }, [
							E('button', { 'class': 'btn cbi-button', 'click': function(){ phoneInput.value = '10086'; textInput.value = 'CXLL'; } }, _('CMCC Data Check')),
							E('button', { 'class': 'btn cbi-button', 'click': function(){ phoneInput.value = '10010'; textInput.value = '2082'; } }, _('CU Data Check')),
							E('button', { 'class': 'btn cbi-button', 'click': function(){ phoneInput.value = '10001'; textInput.value = '108'; } }, _('CT Data Check'))
						])
					])
				]),
				E('div', { 'class': 'cbi-value' }, [
					E('label', { 'class': 'cbi-value-title' }, _('Message Body')),
					E('div', { 'class': 'cbi-value-field' }, [ textInput ])
				]),
				E('div', { 'style': 'margin-top:8px;' }, [
					E('button', {
						'class': 'btn cbi-button cbi-button-apply',
						'click': ui.createHandlerFn(this, function() {
							return postApi({
								action: 'sms_action',
								subAction: 'send',
								phone: phoneInput.value.trim(),
								text: textInput.value
							}).then(function(r) {
								textInput.value = '';
								ui.addNotification(null, E('p', r.message || _('SMS sent')), 'info');
								return reloadList();
							}).catch(function(e) { ui.addNotification(null, E('p', e.message), 'danger'); });
						})
					}, _('Send SMS'))
				])
			]),

			E('div', { 'class': 'cbi-section' }, [
				E('div', { 'style': 'display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;flex-wrap:wrap;gap:8px;' }, [
					E('h3', { 'style': 'margin:0;' }, _('Inbox & History')),
					E('div', { 'style': 'display:flex;gap:8px;flex-wrap:wrap;' }, [
						E('button', {
							'class': 'btn cbi-button',
							'click': ui.createHandlerFn(this, function() {
								return postApi({ action: 'sms_action', subAction: 'sync' }).then(function(r) {
									renderMessages(r.messages || []);
									ui.addNotification(null, E('p', r.message || _('Modem SMS synced')), 'info');
								});
							})
						}, _('Sync SIM / Modem SMS')),
						E('button', {
							'class': 'btn cbi-button',
							'click': ui.createHandlerFn(this, function() {
								return postApi({ action: 'sms_action', subAction: 'mark_all_read' }).then(function() { return reloadList(); });
							})
						}, _('Mark All Read')),
						E('button', {
							'class': 'btn cbi-button cbi-button-remove',
							'click': ui.createHandlerFn(this, function() {
								if (!window.confirm(_('Confirm clearing all SMS messages?'))) return;
								return postApi({ action: 'sms_action', subAction: 'delete_all' }).then(function() { return reloadList(); });
							})
						}, _('Delete All'))
					])
				]),
				listBox
			])
		]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
