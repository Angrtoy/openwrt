'use strict';
'require view';
'require dom';
'require poll';
'require request';
'require rpc';
'require ui';

var CSS_TEXT = [
	'.air6-wrap { --a6-card: rgba(148,163,184,0.07); --a6-bdr: rgba(148,163,184,0.22); --a6-sub: #64748b; --a6-chip-bg: rgba(148,163,184,0.12); --a6-ok-bg: rgba(16,185,129,0.13); --a6-ok-fg: #047857; --a6-ok-bdr: rgba(16,185,129,0.32); --a6-blue-bg: rgba(59,130,246,0.12); --a6-blue-fg: #1d4ed8; --a6-blue-bdr: rgba(59,130,246,0.30); --a6-warn-bg: rgba(245,158,11,0.14); --a6-warn-fg: #b45309; --a6-warn-bdr: rgba(245,158,11,0.34); --a6-bad-bg: rgba(239,68,68,0.13); --a6-bad-fg: #be123c; --a6-bad-bdr: rgba(239,68,68,0.32); --a6-track: rgba(148,163,184,0.20); font-variant-numeric: tabular-nums; }',
	'.air6-wrap.air6-dark { --a6-card: rgba(255,255,255,0.035); --a6-bdr: rgba(148,163,184,0.18); --a6-sub: #94a3b8; --a6-chip-bg: rgba(255,255,255,0.07); --a6-ok-bg: rgba(16,185,129,0.16); --a6-ok-fg: #34d399; --a6-ok-bdr: rgba(52,211,153,0.32); --a6-blue-bg: rgba(59,130,246,0.18); --a6-blue-fg: #60a5fa; --a6-blue-bdr: rgba(96,165,250,0.34); --a6-warn-bg: rgba(245,158,11,0.18); --a6-warn-fg: #fbbf24; --a6-warn-bdr: rgba(251,191,36,0.34); --a6-bad-bg: rgba(244,63,94,0.18); --a6-bad-fg: #fb7185; --a6-bad-bdr: rgba(251,113,133,0.34); --a6-track: rgba(255,255,255,0.10); }',
	'.air6-kpi-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(235px, 1fr)); gap: 12px; margin-bottom: 14px; }',
	'.air6-kpi-card { background: var(--a6-card); border: 1px solid var(--a6-bdr); border-radius: 10px; padding: 13px 15px; display: flex; flex-direction: column; justify-content: space-between; gap: 8px; }',
	'.air6-kpi-label { font-size: 12px; font-weight: 600; color: var(--a6-sub); display: flex; align-items: center; justify-content: space-between; gap: 6px; }',
	'.air6-pill { display: inline-flex; align-items: center; gap: 4px; padding: 2px 9px; border-radius: 999px; font-size: 11.5px; font-weight: 700; line-height: 1.45; white-space: nowrap; }',
	'.air6-pill-ok { background: var(--a6-ok-bg); color: var(--a6-ok-fg); border: 1px solid var(--a6-ok-bdr); }',
	'.air6-pill-blue { background: var(--a6-blue-bg); color: var(--a6-blue-fg); border: 1px solid var(--a6-blue-bdr); }',
	'.air6-pill-warn { background: var(--a6-warn-bg); color: var(--a6-warn-fg); border: 1px solid var(--a6-warn-bdr); }',
	'.air6-pill-bad { background: var(--a6-bad-bg); color: var(--a6-bad-fg); border: 1px solid var(--a6-bad-bdr); }',
	'.air6-pill-muted { background: var(--a6-chip-bg); color: inherit; border: 1px solid var(--a6-bdr); font-weight: 600; }',
	'.air6-chip { display: inline-flex; align-items: center; gap: 5px; padding: 2.5px 8px; border-radius: 6px; background: var(--a6-chip-bg); border: 1px solid var(--a6-bdr); font-size: 12px; line-height: 1.45; }',
	'.air6-chip-k { color: var(--a6-sub); font-size: 11px; font-weight: 600; }',
	'.air6-mono { font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace; font-size: 12px; }',
	'.air6-copyable { cursor: pointer; transition: border-color 0.15s ease, opacity 0.15s ease; }',
	'.air6-copyable:hover { border-color: var(--a6-blue-fg); opacity: 0.92; }',
	'.air6-sigbars { display: inline-flex; align-items: flex-end; gap: 2.5px; height: 16px; margin-right: 4px; vertical-align: middle; }',
	'.air6-sigbar { width: 3.5px; border-radius: 1.5px; background: var(--a6-track); }',
	'.air6-meter-row { display: flex; flex-direction: column; gap: 3px; }',
	'.air6-meter-top { display: flex; justify-content: space-between; align-items: center; font-size: 12px; }',
	'.air6-meter-track { height: 5px; border-radius: 999px; background: var(--a6-track); overflow: hidden; }',
	'.air6-meter-fill { height: 100%; border-radius: 999px; transition: width 0.35s ease; }',
	'.air6-kv-wrap { display: flex; flex-wrap: wrap; align-items: center; gap: 6px; }',
	'.air6-rate-split { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; }',
	'.air6-rate-box { padding: 7px 9px; border-radius: 8px; background: var(--a6-chip-bg); border: 1px solid var(--a6-bdr); }',
	'.air6-mini-btn { display: inline-flex; align-items: center; padding: 2px 8px; border-radius: 6px; font-size: 11.5px; font-weight: 600; cursor: pointer; background: transparent; border: 1px solid var(--a6-bdr); color: inherit; }'
].join('\n');

var DYN_MAP = {
	'已注册 (本地网络)': 'Registered (Home)',
	'已注册 (漫游)': 'Registered (Roaming)',
	'搜网中': 'Searching',
	'未注册': 'Not Registered',
	'就绪': 'Ready',
	'正常': 'Normal',
	'已激活': 'Active',
	'待机': 'Standby',
	'未插卡': 'No SIM',
	'自动匹配': 'Auto',
	'待分配': 'Pending',
	'中国移动': 'China Mobile',
	'中国联通': 'China Unicom',
	'中国电信': 'China Telecom',
	'中国广电': 'China Broadnet',
	'4x4 MIMO (4流满血)': '4x4 MIMO (4-Stream Full)',
	'4x4 就绪 (空闲待命)': '4x4 Ready (Idle)',
	'4x4 就绪 (空闲 RI=1)': '4x4 Ready (Idle RI=1)',
	'辅载波已激活并发': 'SCC Active (Aggregating)',
	'辅载波已配待命 (流量唤醒)': 'SCC Configured (Traffic Wake)',
	'辅载波并发传输中': 'SCC Transmitting',
	'SIM 卡已锁 PIN': 'SIM PIN Locked',
	'SIM 卡已锁 PUK': 'SIM PUK Locked'
};
function trDyn(s) {
	var v = (s == null) ? '' : String(s);
	return DYN_MAP[v] ? _(DYN_MAP[v]) : v;
}

function detectDark() {
	try {
		if (document.documentElement.getAttribute('data-darkmode') === 'true') return true;
		var bg = window.getComputedStyle(document.body).backgroundColor || '';
		var m = bg.match(/(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/);
		if (m) {
			var lum = (0.299 * (+m[1]) + 0.587 * (+m[2]) + 0.114 * (+m[3]));
			return lum > 0 && lum < 115;
		}
	} catch (e) {}
	return false;
}

function copyText(text, label) {
	if (!text || text === '--' || text === '待分配' || text === _('Pending')) return;
	var done = function() {
		ui.addNotification(null, E('p', _('Copied ') + (label || '') + ': ' + text), 'info');
	};
	if (navigator.clipboard && navigator.clipboard.writeText) {
		navigator.clipboard.writeText(text).then(done).catch(function() {});
		return;
	}
	var ta = document.createElement('textarea');
	ta.value = text;
	ta.style.position = 'fixed';
	ta.style.opacity = '0';
	document.body.appendChild(ta);
	ta.select();
	try { document.execCommand('copy'); done(); } catch (e) {}
	document.body.removeChild(ta);
}

function maskMid(str, head, tail) {
	var s = String(str || '');
	if (s.length <= (head + tail)) return s || '--';
	return s.slice(0, head) + '••••••' + s.slice(s.length - tail);
}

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
		timeout: 25000
	}).then(function(res) {
		var d = {};
		try { d = res.json(); } catch (e) {}
		if (!res.ok || d.ok === false)
			throw new Error(d.error || (_('Request failed') + ' (' + res.status + ')'));
		return d;
	});
}

function pillEl(text, tone) {
	return E('span', { 'class': 'air6-pill air6-pill-' + (tone || 'muted') }, text);
}

function kvChip(k, v, mono, copyLabel) {
	var valStr = (v != null && v !== '') ? String(v) : '--';
	var attrs = { 'class': 'air6-chip' + (copyLabel ? ' air6-copyable' : '') };
	if (copyLabel) {
		attrs.title = _('Click to copy ') + copyLabel;
		attrs.click = function() { copyText(valStr, copyLabel); };
	}
	return E('span', attrs, [
		k ? E('span', { 'class': 'air6-chip-k' }, k) : '',
		E('span', { 'class': mono ? 'air6-mono' : '' , 'style': 'font-weight:600;' }, valStr)
	]);
}

function signalBarsEl(bars, registered) {
	var n = registered ? Math.max(1, Math.min(5, parseInt(bars, 10) || 4)) : 0;
	var color = n >= 4 ? '#10b981' : (n >= 2 ? '#3b82f6' : '#f59e0b');
	var heights = [5, 8, 11, 13.5, 16];
	return E('span', { 'class': 'air6-sigbars' }, heights.map(function(h, idx) {
		return E('span', {
			'class': 'air6-sigbar',
			'style': 'height:' + h + 'px;' + (idx < n ? ('background:' + color + ';') : '')
		});
	}));
}

function rsrpMeta(v) {
	if (!(v < 0)) return { pct: 0, tone: 'muted', tag: '--', color: '#94a3b8' };
	var pct = Math.max(6, Math.min(100, Math.round(((v + 125) / 60) * 100)));
	if (v >= -80) return { pct: pct, tone: 'ok', tag: _('Excellent'), color: '#10b981' };
	if (v >= -92) return { pct: pct, tone: 'blue', tag: _('Good'), color: '#3b82f6' };
	if (v >= -102) return { pct: pct, tone: 'warn', tag: _('Fair'), color: '#f59e0b' };
	return { pct: pct, tone: 'bad', tag: _('Weak'), color: '#ef4444' };
}

function sinrMeta(v) {
	if (v == null || isNaN(v)) return { pct: 0, tone: 'muted', tag: '--', color: '#94a3b8' };
	var pct = Math.max(6, Math.min(100, Math.round(((v + 5) / 38) * 100)));
	if (v >= 20) return { pct: pct, tone: 'ok', tag: _('Excellent'), color: '#10b981' };
	if (v >= 12) return { pct: pct, tone: 'blue', tag: _('Good'), color: '#3b82f6' };
	if (v >= 3)  return { pct: pct, tone: 'warn', tag: _('Fair'), color: '#f59e0b' };
	return { pct: pct, tone: 'bad', tag: _('Congested'), color: '#ef4444' };
}

function rsrqMeta(v) {
	if (v == null || isNaN(v)) return { pct: 0, tone: 'muted', tag: '--', color: '#94a3b8' };
	var pct = Math.max(6, Math.min(100, Math.round(((v + 20) / 16) * 100)));
	if (v >= -10.5) return { pct: pct, tone: 'ok', tag: _('A'), color: '#10b981' };
	if (v >= -14)   return { pct: pct, tone: 'blue', tag: _('B'), color: '#3b82f6' };
	if (v >= -17)   return { pct: pct, tone: 'warn', tag: _('C'), color: '#f59e0b' };
	return { pct: pct, tone: 'bad', tag: _('D'), color: '#ef4444' };
}

function meterRow(name, valStr, meta) {
	return E('div', { 'class': 'air6-meter-row' }, [
		E('div', { 'class': 'air6-meter-top' }, [
			E('span', { 'style': 'color:var(--a6-sub);font-weight:600;' }, name),
			E('span', { 'style': 'display:inline-flex;align-items:center;gap:6px;' }, [
				E('strong', { 'class': 'air6-mono' }, valStr),
				meta.tag !== '--' ? pillEl(meta.tag, meta.tone) : ''
			])
		]),
		E('div', { 'class': 'air6-meter-track' }, [
			E('div', { 'class': 'air6-meter-fill', 'style': 'width:' + meta.pct + '%;background:' + meta.color + ';' })
		])
	]);
}

return view.extend({
	load: function() {
		return getApi('/cgi-bin/air6-modem-api?action=telemetry&force=1', 10000)
			.then(function(r) { return r.json(); })
			.catch(function() { return {}; });
	},

	render: function(initial) {
		var container = E('div', { 'class': 'cbi-map air6-wrap' + (detectDark() ? ' air6-dark' : '') }, [
			E('style', {}, CSS_TEXT)
		]);
		var kpiBox    = E('div', {});
		var statusBox = E('div', {});
		var caBox     = E('div', {});
		var warnBox   = E('div', {});
		var showPrivacy = false;
		var lastData  = initial || {};

		var initialModem = (initial && initial.modem) ? initial.modem : {};
		var apnInput  = E('input', { 'class': 'cbi-input-text', 'type': 'text', 'style': 'width:240px;', 'placeholder': _('Leave blank for auto (cmnet/3gnet/ctnet/cbnet)'), 'value': (initialModem.apn && initialModem.apn !== '自动匹配') ? initialModem.apn : '' });
		var apnUserInput = E('input', { 'class': 'cbi-input-text', 'type': 'text', 'style': 'width:220px;margin-right:6px;', 'placeholder': _('Username (optional)'), 'value': initialModem.apnUser || '' });
		var apnPassInput = E('input', { 'class': 'cbi-input-password', 'type': 'password', 'style': 'width:220px;margin-right:6px;', 'placeholder': _('Password (blank = keep current)'), 'autocomplete': 'new-password' });
		var apnAuthSel = E('select', { 'class': 'cbi-input-select', 'style': 'width:230px;' }, [
			E('option', { 'value': '3', 'selected': (String(initialModem.apnAuth || '3') === '3') ? '' : null }, _('PAP or CHAP (auto, recommended)')),
			E('option', { 'value': '2', 'selected': String(initialModem.apnAuth) === '2' ? '' : null }, _('CHAP only')),
			E('option', { 'value': '1', 'selected': String(initialModem.apnAuth) === '1' ? '' : null }, _('PAP only')),
			E('option', { 'value': '0', 'selected': String(initialModem.apnAuth) === '0' ? '' : null }, _('None'))
		]);
		var apnPdpSel = E('select', { 'class': 'cbi-input-select', 'style': 'width:160px;' }, [
			E('option', { 'value': 'IPV4V6', 'selected': (String(initialModem.pdpType || 'IPV4V6').toUpperCase() === 'IPV4V6') ? '' : null }, 'IPv4/IPv6'),
			E('option', { 'value': 'IP', 'selected': String(initialModem.pdpType || '').toUpperCase() === 'IP' ? '' : null }, 'IPv4'),
			E('option', { 'value': 'IPV6', 'selected': String(initialModem.pdpType || '').toUpperCase() === 'IPV6' ? '' : null }, 'IPv6')
		]);
		var apnAuthPrefilled = false;
		var ratSelect = E('select', { 'class': 'cbi-input-select', 'style': 'width:260px;' }, [
			E('option', { 'value': '21', 'selected': (initialModem.ratCode == 21 || !initialModem.ratCode) ? '' : null }, _('5G SA/NSA + 4G Auto (Recommended)')),
			E('option', { 'value': '19', 'selected': initialModem.ratCode == 19 ? '' : null }, _('5G NR Standalone Only (NR Only)')),
			E('option', { 'value': '3',  'selected': initialModem.ratCode == 3  ? '' : null }, _('4G LTE Only'))
		]);
		var roamChk = E('input', { 'type': 'checkbox', 'checked': initialModem.dataRoaming !== false ? '' : null });
		var pinInput = E('input', { 'class': 'cbi-input-password', 'type': 'password', 'placeholder': _('4-8 digit SIM PIN'), 'style': 'width:170px;margin-right:8px;' });

		function renderLive(data) {
			lastData = data || {};
			if (detectDark()) container.classList.add('air6-dark');
			else container.classList.remove('air6-dark');

			var m = (data && data.modem) ? data.modem : {};
			var sys = (data && data.system) ? data.system : {};
			var carriers = Array.isArray(m.carriers) ? m.carriers : [];
			var activeBands = {};
			if (m.band && m.band !== '--') activeBands[String(m.band).toUpperCase()] = 'PCC';
			carriers.forEach(function(c) {
				if (c.band) activeBands[String(c.band).toUpperCase()] = c.role || 'CC';
			});

			// First telemetry may land after render(): seed the APN auth fields exactly once
			if (!apnAuthPrefilled && m.apn) {
				apnUserInput.value = m.apnUser || '';
				if (['0', '1', '2', '3'].indexOf(String(m.apnAuth)) >= 0)
					apnAuthSel.value = String(m.apnAuth);
				var pt = String(m.pdpType || '').toUpperCase();
				if (pt === 'IP' || pt === 'IPV6' || pt === 'IPV4V6')
					apnPdpSel.value = pt;
				apnAuthPrefilled = true;
			}

			var sccs = carriers.slice(1);
			var weakScc = null;
			for (var i = 0; i < sccs.length; i++) {
				var c = sccs[i];
				if (c.rsrp < 0 && c.rsrp <= -100 && (m.rsrp <= 0 || (m.rsrp - c.rsrp) >= 6 || c.rsrp <= -103)) {
					weakScc = c;
					break;
				}
			}

			if (weakScc) {
				var locked = Array.isArray(m.nrBandsLocked) && m.nrBandsLocked.length > 0
					? m.nrBandsLocked.map(function(b){ return b.toUpperCase(); })
					: carriers.map(function(x){ return x.band.toUpperCase(); });
				var keepBands = locked.filter(function(b, idx){ return locked.indexOf(b) === idx && b !== weakScc.band.toUpperCase(); });
				if (keepBands.length === 0 && m.band && m.band !== '--') keepBands = [m.band.toUpperCase()];

				dom.content(warnBox, E('div', {
					'class': 'alert-message warning',
					'style': 'display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;'
				}, [
					E('div', {}, [
						E('strong', {}, _('Weak SCC Jitter Alert: detected ') + weakScc.band + ' (' + weakScc.rsrp + ' dBm)' + _(' splitting traffic')),
						E('div', { 'style': 'font-size:12.5px;margin-top:4px;' },
							_('Weak edge secondary carriers often trigger HARQ retransmissions. Removing this band indoors can improve stability.'))
					]),
					keepBands.length > 0 ? E('button', {
						'class': 'btn cbi-button cbi-button-apply',
						'click': ui.createHandlerFn(this, function() {
							return postApi({ action: 'set_bandlock', reset: false, bands: keepBands }).then(function(r) {
								ui.addNotification(null, E('p', r.message || _('Removed weak band and re-attached')), 'info');
								return refreshNow(true);
							}).catch(function(e) { ui.addNotification(null, E('p', e.message), 'danger'); });
						})
					}, _('Remove ') + weakScc.band + ' (' + _('keep ') + keepBands.join('+').toLowerCase() + ')') : ''
				]));
			} else {
				dom.content(warnBox, E('span'));
			}

			// Top 4 KPI Cards
			var rm = rsrpMeta(m.rsrp);
			var sm = sinrMeta(m.sinr);
			var qm = rsrqMeta(m.rsrq);
			var modeBadge = carriers.length >= 2
				? pillEl(carriers.length + _('CC CA') + ' · ' + (m.caTotalBwMhz || m.bwMhz || 0) + ' MHz', 'ok')
				: pillEl(m.registered ? (m.badge || '5G SA') : (trDyn(m.simStatus) || _('Not Registered')), m.registered ? 'ok' : 'warn');

			dom.content(kpiBox, E('div', { 'class': 'air6-kpi-grid' }, [
				// Card 1: Operator & Serving Cell
				E('div', { 'class': 'air6-kpi-card' }, [
					E('div', { 'class': 'air6-kpi-label' }, [
						E('span', {}, _('Carrier & Network Mode')),
						modeBadge
					]),
					E('div', { 'style': 'display:flex;align-items:center;gap:8px;margin:2px 0;' }, [
						signalBarsEl(m.signalBars, !!m.registered),
						E('span', { 'style': 'font-size:18px;font-weight:800;letter-spacing:-0.01em;' }, trDyn(m.operatorShort || m.operator) || _('No SIM'))
					]),
					E('div', { 'class': 'air6-kv-wrap' }, [
						pillEl(trDyn(m.regStateText) || _('Waiting to Attach'), m.registered ? 'blue' : 'muted'),
						(m.band && m.band !== '--') ? kvChip('', m.band + (m.bwMhz ? (' · ' + m.bwMhz + 'MHz') : ''), true) : '',
						m.pci != null ? kvChip('PCI', m.pci, true) : ''
					])
				]),

				// Card 2: Signal Meters
				E('div', { 'class': 'air6-kpi-card' }, [
					E('div', { 'class': 'air6-kpi-label' }, [
						E('span', {}, _('Air-Interface Signal Quality')),
						m.arfcn ? E('span', { 'class': 'air6-mono' }, 'ARFCN ' + m.arfcn) : ''
					]),
					E('div', { 'style': 'display:flex;flex-direction:column;gap:6px;' }, [
						meterRow('RSRP', m.rsrp < 0 ? (m.rsrp + ' dBm') : '--', rm),
						meterRow('SINR', m.sinr != null ? (m.sinr + ' dB') : '--', sm),
						meterRow('RSRQ', m.rsrq != null ? (m.rsrq + ' dB') : '--', qm)
					])
				]),

				// Card 3: Throughput & Traffic
				E('div', { 'class': 'air6-kpi-card' }, [
					E('div', { 'class': 'air6-kpi-label' }, [
						E('span', {}, _('Live Throughput & Traffic')),
						pillEl(_('Total ') + (m.totalGb != null ? m.totalGb : 0) + ' GB', 'blue')
					]),
					E('div', { 'class': 'air6-rate-split' }, [
						E('div', { 'class': 'air6-rate-box' }, [
							E('div', { 'style': 'font-size:11px;color:var(--a6-sub);' }, '↓ ' + _('Live Downlink')),
							E('div', { 'style': 'font-size:16px;font-weight:800;margin-top:1px;' }, (m.dlMbps != null ? m.dlMbps : 0) + ' Mbps'),
							E('div', { 'style': 'font-size:11px;color:var(--a6-sub);' }, _('Peak ') + (m.peakDlMbps || 0) + ' M')
						]),
						E('div', { 'class': 'air6-rate-box' }, [
							E('div', { 'style': 'font-size:11px;color:var(--a6-sub);' }, '↑ ' + _('Live Uplink')),
							E('div', { 'style': 'font-size:16px;font-weight:800;margin-top:1px;' }, (m.ulMbps != null ? m.ulMbps : 0) + ' Mbps'),
							E('div', { 'style': 'font-size:11px;color:var(--a6-sub);' }, _('Peak ') + (m.peakUlMbps || 0) + ' M')
						])
					]),
					E('div', { 'style': 'font-size:11.5px;color:var(--a6-sub);display:flex;justify-content:space-between;' }, [
						E('span', {}, _('DL Total ') + (m.rxGb != null ? m.rxGb : 0) + ' GB'),
						E('span', {}, _('UL Total ') + (m.txGb != null ? m.txGb : 0) + ' GB')
					])
				]),

				// Card 4: Cellular WAN Interface & IP
				E('div', { 'class': 'air6-kpi-card' }, [
					E('div', { 'class': 'air6-kpi-label' }, [
						E('span', {}, _('Cellular WAN Interface')),
						E('span', { 'class': 'air6-kv-wrap' }, [
							pillEl(m.wanIface || 'ccmni1', m.wanIpv4 ? 'ok' : 'muted'),
							kvChip('APN', m.apn || 'auto', true)
						])
					]),
					E('div', { 'style': 'display:flex;flex-direction:column;gap:6px;margin:2px 0;' }, [
						kvChip('IPv4', m.wanIpv4 || _('Pending'), true, 'WAN IPv4'),
						E('span', {
							'class': 'air6-chip air6-copyable',
							'style': 'max-width:100%;overflow:hidden;',
							'title': m.wanIpv6 ? (_('Click to copy IPv6: ') + m.wanIpv6) : '',
							'click': function() { if (m.wanIpv6) copyText(m.wanIpv6, 'WAN IPv6'); }
						}, [
							E('span', { 'class': 'air6-chip-k' }, 'IPv6'),
							E('span', { 'class': 'air6-mono', 'style': 'font-weight:600;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;' }, m.wanIpv6 || _('Disabled / IPv4 Only'))
						])
					]),
					E('div', { 'style': 'font-size:11.5px;color:var(--a6-sub);display:flex;justify-content:space-between;' }, [
						E('span', {}, 'PDP: ' + (m.pdpType || 'IPV4V6')),
						E('span', {}, 'MTU: ' + (m.wanMtu || 1432) + ' · MSS 1360')
					])
				])
			]));

			// Band pills
			var bandList = Array.isArray(m.nrBandsLocked) ? m.nrBandsLocked : [];
			var bandEls = bandList.length > 0 ? bandList.map(function(b) {
				var code = String(b).toUpperCase();
				var role = activeBands[code];
				if (role === 'PCC')
					return pillEl(code.toLowerCase() + ' ● ' + _('PCC'), 'ok');
				if (role)
					return pillEl(code.toLowerCase() + ' ● ' + _('SCC'), 'blue');
				return pillEl(code.toLowerCase(), 'muted');
			}) : [ pillEl('--', 'muted') ];
			bandEls.push(E('a', {
				'href': L.url('admin/modem/lock'),
				'style': 'font-size:12px;font-weight:600;margin-left:6px;text-decoration:none;'
			}, _('Band / Cell Lock ->')));

			var pccMimo = (carriers[0] && carriers[0].mimo) ? carriers[0].mimo : '4x4 MIMO';
			var imsiDisp = showPrivacy ? (m.imsi || '--') : maskMid(m.imsi, 6, 4);
			var iccidDisp = showPrivacy ? (m.iccid || '--') : maskMid(m.iccid, 6, 4);
			var imeiDisp = showPrivacy ? (m.imei || '--') : maskMid(m.imei, 6, 3);

			var lteList = Array.isArray(m.lteBandsSupported) && m.lteBandsSupported.length > 0 ? m.lteBandsSupported : ['B1', 'B8', 'B41', 'B42'];
			var lteEls = lteList.map(function(b) { return pillEl(String(b), 'muted'); });
			var rfEngineBadge = m.fullbandActive
				? pillEl(_('FullBand 8NR+6LTE - Native CA-218 Active'), 'ok')
				: pillEl(_('n41 Full-Band - Stable Mode'), 'blue');

			var stRows = [
				[_('Serving Cell Details'), E('div', { 'class': 'air6-kv-wrap' }, [
					kvChip('gNB ID', m.gnbId || '--', true, 'gNB ID'),
					kvChip('TAC', m.tacHex ? (m.tacHex + (m.tacDec ? (' (' + m.tacDec + ')') : '')) : '--', true),
					kvChip('Cell ID', m.cellHex || '--', true, 'Cell ID'),
					pillEl(trDyn(pccMimo), 'blue')
				])],
				[_('Active 5G NR Band Mask'), E('div', { 'class': 'air6-kv-wrap' }, bandEls)],
				[_('4G LTE Anchors & RF Engine'), E('div', { 'class': 'air6-kv-wrap' }, lteEls.concat([ rfEngineBadge ]))],
				[_('SIM Card Identity'), E('div', { 'class': 'air6-kv-wrap' }, [
					pillEl(m.simReady ? _('SIM Ready') : (trDyn(m.simStatus) || _('Not Detected')), m.simReady ? 'ok' : 'warn'),
					kvChip('IMSI', imsiDisp, true),
					m.imsi ? E('button', { 'class': 'air6-mini-btn', 'click': function() { copyText(m.imsi, 'IMSI'); } }, _('Copy IMSI')) : '',
					kvChip('ICCID', iccidDisp, true),
					m.iccid ? E('button', { 'class': 'air6-mini-btn', 'click': function() { copyText(m.iccid, 'ICCID'); } }, _('Copy ICCID')) : '',
					E('button', {
						'class': 'air6-mini-btn',
						'click': function() { showPrivacy = !showPrivacy; renderLive(lastData); }
					}, showPrivacy ? _('Hide Full Numbers') : _('Show Full Numbers'))
				])],
				[_('Device IMEI & Active Slot'), E('div', { 'class': 'air6-kv-wrap' }, [
					kvChip('IMEI', imeiDisp, true),
					m.imei ? E('button', { 'class': 'air6-mini-btn', 'click': function() { copyText(m.imei, 'IMEI'); } }, _('Copy IMEI')) : '',
					pillEl((sys.activeSlot || 'Slot B') + (sys.kernel ? (' · ' + sys.kernel) : ''), 'blue'),
					pillEl('DRDI Set ' + (m.drdiSet || 8) + ' · SKY58281', 'muted')
				])]
			];

			var stTable = E('table', { 'class': 'table' });
			stRows.forEach(function(r) {
				stTable.appendChild(E('tr', { 'class': 'tr' }, [
					E('td', { 'class': 'td left', 'width': '24%', 'style': 'font-weight:600;' }, r[0]),
					E('td', { 'class': 'td left' }, [ r[1] ])
				]));
			});
			dom.content(statusBox, stTable);

			var caTable = E('table', { 'class': 'table' }, [
				E('tr', { 'class': 'tr table-titles' }, [
					E('th', { 'class': 'th' }, _('Component Role')),
					E('th', { 'class': 'th' }, _('Serving Band')),
					E('th', { 'class': 'th' }, _('Bandwidth / ARFCN')),
					E('th', { 'class': 'th' }, _('Physical Cell ID (PCI)')),
					E('th', { 'class': 'th' }, _('MIMO Layers')),
					E('th', { 'class': 'th' }, _('Carrier Signal (RSRP / SINR)')),
					E('th', { 'class': 'th' }, _('CA Status'))
				])
			]);

			if (carriers.length === 0) {
				caTable.appendChild(E('tr', { 'class': 'tr placeholder' }, [
					E('td', { 'class': 'td', 'colspan': '7' }, _('No active carriers or modem is in idle standby'))
				]));
			} else {
				carriers.forEach(function(c, idx) {
					var isPcc = (idx === 0 || c.role === 'PCC');
					var crm = rsrpMeta(c.rsrp);
					var csm = sinrMeta(c.sinr);
					caTable.appendChild(E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td' }, pillEl(isPcc ? _('PCC Primary') : (c.role || _('SCC Secondary')), isPcc ? 'blue' : 'ok')),
						E('td', { 'class': 'td' }, pillEl(c.band || '--', 'ok')),
						E('td', { 'class': 'td' }, E('div', { 'class': 'air6-kv-wrap' }, [
							kvChip(_('BW'), (c.bwMhz || 0) + ' MHz', true),
							kvChip('ARFCN', c.arfcn || '--', true)
						])),
						E('td', { 'class': 'td' }, kvChip('PCI', c.pci != null ? c.pci : '--', true)),
						E('td', { 'class': 'td' }, pillEl(trDyn(c.mimo) || '4x4 MIMO', 'muted')),
						E('td', { 'class': 'td' }, E('div', { 'class': 'air6-kv-wrap' }, [
							pillEl(c.rsrp < 0 ? (c.rsrp + ' dBm') : '--', crm.tone),
							pillEl(c.sinr != null ? ('SINR ' + c.sinr + ' dB') : '--', csm.tone)
						])),
						E('td', { 'class': 'td' }, pillEl(trDyn(c.status) || _('Active'), c.active !== false ? 'ok' : 'warn'))
					]));
				});
			}
			dom.content(caBox, caTable);
		}

		function refreshNow(force) {
			return getApi('/cgi-bin/air6-modem-api?action=telemetry' + (force ? '&force=1' : ''), 10000)
				.then(function(r) { return r.json(); })
				.then(function(d) { renderLive(d); });
		}

		renderLive(initial || {});
		poll.add(function() { return refreshNow(false); }, 4);

		container.appendChild(E('div', { 'style': 'display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:10px;margin-bottom:10px;' }, [
			E('h2', { 'style': 'margin:0;' }, _('5G Cellular')),
			E('div', { 'style': 'display:flex;gap:8px;flex-wrap:wrap;' }, [
				E('button', {
					'class': 'btn cbi-button',
					'click': ui.createHandlerFn(this, function() { return refreshNow(true); })
				}, _('Refresh Modem Status')),
				E('button', {
					'class': 'btn cbi-button cbi-button-apply',
					'click': ui.createHandlerFn(this, function() {
						return postApi({ action: 'set_mobile', subAction: 'redial' }).then(function(r) {
							ui.addNotification(null, E('p', r.message || _('Cellular redial triggered')), 'info');
							return refreshNow(true);
						}).catch(function(e) { ui.addNotification(null, E('p', e.message), 'danger'); });
					})
				}, _('Redial Cellular WAN'))
			])
		]));

		container.appendChild(warnBox);
		container.appendChild(kpiBox);

		container.appendChild(E('div', { 'class': 'cbi-section' }, [
			E('h3', {}, _('Serving Cell & Device Identity')),
			statusBox
		]));

		container.appendChild(E('div', { 'class': 'cbi-section' }, [
			E('h3', {}, _('PCC / SCC Carrier Aggregation Table')),
			caBox
		]));

		container.appendChild(E('div', { 'class': 'cbi-section' }, [
			E('h3', {}, _('Network Mode, APN & Roaming')),
			E('div', { 'class': 'cbi-value' }, [
				E('label', { 'class': 'cbi-value-title' }, _('Preferred Network Mode')),
				E('div', { 'class': 'cbi-value-field' }, [
					ratSelect, ' ',
					E('button', {
						'class': 'btn cbi-button cbi-button-apply',
						'style': 'margin-left:8px;',
						'click': ui.createHandlerFn(this, function() {
							return postApi({ action: 'set_mobile', subAction: 'rat', ratCode: parseInt(ratSelect.value, 10) }).then(function(r) {
								ui.addNotification(null, E('p', r.message || _('Network mode switched')), 'info');
								return refreshNow(true);
							}).catch(function(e) { ui.addNotification(null, E('p', e.message), 'danger'); });
						})
					}, _('Apply Mode'))
				])
			]),
			E('div', { 'class': 'cbi-value' }, [
				E('label', { 'class': 'cbi-value-title' }, _('Access Point Name (blank = auto)')),
				E('div', { 'class': 'cbi-value-field' }, [
					apnInput, ' ', apnPdpSel
				])
			]),
			E('div', { 'class': 'cbi-value' }, [
				E('label', { 'class': 'cbi-value-title' }, _('APN Authentication (optional)')),
				E('div', { 'class': 'cbi-value-field' }, [
					apnUserInput, apnPassInput, apnAuthSel,
					E('div', { 'style': 'font-size:11.5px;color:var(--a6-sub);margin-top:4px;' },
						_('Needed by MVNO SIMs whose operator rejects the built-in SIM database, e.g. UQ mobile / au: APN uqmobile.jp, user uq@uqmobile.jp, password uq, PAP or CHAP.'))
				])
			]),
			E('div', { 'class': 'cbi-value' }, [
				E('label', { 'class': 'cbi-value-title' }, ' '),
				E('div', { 'class': 'cbi-value-field' }, [
					E('button', {
						'class': 'btn cbi-button cbi-button-save',
						'click': ui.createHandlerFn(this, function() {
							return postApi({
								action: 'set_mobile',
								subAction: 'apn',
								apn: apnInput.value.trim(),
								pdpType: apnPdpSel.value,
								username: apnUserInput.value.trim(),
								password: apnPassInput.value,
								authType: apnAuthSel.value,
								dataRoaming: roamChk.checked
							}).then(function(r) {
								apnPassInput.value = '';
								ui.addNotification(null, E('p', r.message || _('APN configuration saved')), 'info');
								return refreshNow(true);
							}).catch(function(e) { ui.addNotification(null, E('p', e.message), 'danger'); });
						})
					}, _('Save APN & Roaming')),
					' ',
					E('span', { 'style': 'font-size:11.5px;color:var(--a6-sub);margin-left:8px;' },
						_('Saved as a pinned profile: it survives reboot and SIM re-insert, and is used before the built-in operator table.'))
				])
			]),
			E('div', { 'class': 'cbi-value' }, [
				E('label', { 'class': 'cbi-value-title' }, _('Allow Data Roaming')),
				E('div', { 'class': 'cbi-value-field' }, [ roamChk ])
			]),
			E('div', { 'class': 'cbi-value' }, [
				E('label', { 'class': 'cbi-value-title' }, _('Unlock SIM PIN (if enabled)')),
				E('div', { 'class': 'cbi-value-field' }, [
					pinInput,
					E('button', {
						'class': 'btn cbi-button',
						'click': ui.createHandlerFn(this, function() {
							return postApi({ action: 'set_mobile', subAction: 'pin', pin: pinInput.value.trim(), disablePinLock: true }).then(function(r) {
								pinInput.value = '';
								ui.addNotification(null, E('p', r.message || _('SIM PIN unlocked')), 'info');
								return refreshNow(true);
							}).catch(function(e) { ui.addNotification(null, E('p', e.message), 'danger'); });
						})
					}, _('Unlock SIM PIN'))
				])
			])
		]));

		return container;
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
