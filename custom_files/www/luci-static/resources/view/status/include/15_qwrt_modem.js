'use strict';
'require baseclass';
'require request';
'require rpc';

function authHeaders(extra) {
	var h = Object.assign({}, extra || {});
	var sid = (rpc && typeof rpc.getSessionID === 'function') ? rpc.getSessionID() : ((window.L && L.env && L.env.sessionid) || '');
	if (sid && !/^0+$/.test(sid))
		h['Authorization'] = 'Bearer ' + sid;
	return h;
}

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
		if (m) return (0.299 * (+m[1]) + 0.587 * (+m[2]) + 0.114 * (+m[3])) < 115;
	} catch (e) {}
	return false;
}

function pill(text, tone, dark) {
	var styles = {
		ok:    dark ? 'background:rgba(16,185,129,0.16);color:#34d399;border:1px solid rgba(52,211,153,0.32);' : 'background:rgba(16,185,129,0.13);color:#047857;border:1px solid rgba(16,185,129,0.32);',
		blue:  dark ? 'background:rgba(59,130,246,0.18);color:#60a5fa;border:1px solid rgba(96,165,250,0.34);' : 'background:rgba(59,130,246,0.12);color:#1d4ed8;border:1px solid rgba(59,130,246,0.30);',
		warn:  dark ? 'background:rgba(245,158,11,0.18);color:#fbbf24;border:1px solid rgba(251,191,36,0.34);' : 'background:rgba(245,158,11,0.14);color:#b45309;border:1px solid rgba(245,158,11,0.34);',
		bad:   dark ? 'background:rgba(244,63,94,0.18);color:#fb7185;border:1px solid rgba(251,113,133,0.34);' : 'background:rgba(239,68,68,0.13);color:#be123c;border:1px solid rgba(239,68,68,0.32);',
		muted: dark ? 'background:rgba(255,255,255,0.07);color:inherit;border:1px solid rgba(148,163,184,0.18);' : 'background:rgba(148,163,184,0.12);color:inherit;border:1px solid rgba(148,163,184,0.24);'
	};
	return E('span', {
		'style': 'display:inline-flex;align-items:center;padding:2px 9px;border-radius:999px;font-weight:700;font-size:11.5px;line-height:1.45;white-space:nowrap;' + (styles[tone] || styles.muted)
	}, text);
}

function chip(label, val, dark) {
	return E('span', {
		'style': 'display:inline-flex;align-items:center;gap:5px;padding:2px 8px;border-radius:6px;font-size:12px;line-height:1.45;' +
			(dark ? 'background:rgba(255,255,255,0.06);border:1px solid rgba(148,163,184,0.18);' : 'background:rgba(148,163,184,0.11);border:1px solid rgba(148,163,184,0.22);')
	}, [
		label ? E('span', { 'style': 'opacity:0.68;font-size:11px;font-weight:600;' }, label) : '',
		E('span', { 'style': 'font-family:ui-monospace,SFMono-Regular,Menlo,monospace;font-weight:600;' }, val)
	]);
}

function sigBars(bars, registered, dark) {
	var n = registered ? Math.max(1, Math.min(5, parseInt(bars, 10) || 4)) : 0;
	var activeCol = n >= 4 ? '#10b981' : (n >= 2 ? '#3b82f6' : '#f59e0b');
	var idleCol = dark ? 'rgba(255,255,255,0.14)' : 'rgba(148,163,184,0.28)';
	return E('span', { 'style': 'display:inline-flex;align-items:flex-end;gap:2px;height:14px;margin-right:2px;' },
		[4, 6.5, 9, 11.5, 14].map(function(h, idx) {
			return E('span', { 'style': 'width:3px;border-radius:1.5px;height:' + h + 'px;background:' + (idx < n ? activeCol : idleCol) + ';' });
		})
	);
}

return baseclass.extend({
	title: _('5G SA Cellular Network'),

	load: function() {
		return request.get('/cgi-bin/air6-modem-api?action=telemetry', {
			timeout: 4000,
			headers: authHeaders()
		}).then(function(res) {
			try { return res.json(); } catch (e) { return {}; }
		}).catch(function() { return {}; });
	},

	render: function(data) {
		var m = (data && data.modem) ? data.modem : null;
		if (!m) {
			return E('div', { 'class': 'alert-message notice' }, _('Loading 5G modem telemetry...'));
		}

		var dark = detectDark();
		var wf = (data && data.wifi) ? data.wifi : {};
		var carriers = Array.isArray(m.carriers) ? m.carriers : [];
		var caBadge = (carriers.length >= 2)
			? pill(carriers.length + _('CC CA') + ' · ' + (m.caTotalBwMhz || 0) + ' MHz', 'ok', dark)
			: (m.registered ? pill(m.badge || '5G SA', 'ok', dark) : pill(trDyn(m.simStatus) || _('Standby'), 'warn', dark));

		var ccWrap = E('div', { 'style': 'display:flex;flex-wrap:wrap;gap:6px;align-items:center;' });
		if (carriers.length > 0) {
			carriers.forEach(function(c, idx) {
				var isPcc = (idx === 0 || c.role === 'PCC');
				ccWrap.appendChild(pill(isPcc ? 'PCC' : (c.role || 'SCC'), isPcc ? 'blue' : 'ok', dark));
				ccWrap.appendChild(chip(c.band || 'NR', (c.bwMhz || 0) + 'MHz · PCI ' + (c.pci != null ? c.pci : '--') + (c.arfcn ? (' · ' + c.arfcn) : ''), dark));
			});
		} else if (m.band && m.band !== '--') {
			ccWrap.appendChild(chip(m.band, 'ARFCN ' + (m.arfcn || '--') + ' · PCI ' + (m.pci != null ? m.pci : '--'), dark));
		} else {
			ccWrap.appendChild(pill(_('Waiting for cell attach'), 'muted', dark));
		}

		var rsrpTone = m.rsrp >= -80 ? 'ok' : (m.rsrp >= -95 ? 'blue' : (m.rsrp < 0 ? 'warn' : 'muted'));
		var sinrTone = m.sinr >= 20 ? 'ok' : (m.sinr >= 10 ? 'blue' : (m.sinr != null ? 'warn' : 'muted'));
		var rsrqTone = m.rsrq >= -11 ? 'ok' : (m.rsrq >= -15 ? 'blue' : (m.rsrq != null ? 'warn' : 'muted'));

		var wrapStyle = 'display:flex;flex-wrap:wrap;gap:6px;align-items:center;';
		var fields = [
			_('Carrier & Real-Time Speed'), E('div', { 'style': wrapStyle }, [
				sigBars(m.signalBars, !!m.registered, dark),
				E('strong', { 'style': 'margin-right:2px;' }, trDyn(m.operator) || _('No SIM')),
				caBadge,
				pill(trDyn(m.regStateText || ''), 'muted', dark),
				chip('↓', (m.dlMbps || 0) + ' Mbps', dark),
				chip('↑', (m.ulMbps || 0) + ' Mbps', dark)
			]),
			_('Active Carrier Topology'), ccWrap,
			_('Radio Signal Quality'), E('div', { 'style': wrapStyle }, [
				pill('RSRP ' + (m.rsrp < 0 ? (m.rsrp + ' dBm') : '--'), rsrpTone, dark),
				pill('SINR ' + (m.sinr != null ? (m.sinr + ' dB') : '--'), sinrTone, dark),
				pill('RSRQ ' + (m.rsrq != null ? (m.rsrq + ' dB') : '--'), rsrqTone, dark)
			]),
			_('Cellular Data Connection'), E('div', { 'style': wrapStyle }, [
				pill(m.wanIface || 'ccmni1', m.wanIpv4 ? 'ok' : 'muted', dark),
				chip('APN', m.apn || 'auto', dark),
				chip('IPv4', m.wanIpv4 || '-', dark),
				m.wanIpv6 ? chip('IPv6', m.wanIpv6, dark) : ''
			]),
			_('RF & Wireless Synergy'), E('div', { 'style': wrapStyle }, [
				pill('DRDI Set ' + (m.drdiSet || 8) + ' · ' + (m.fullbandActive ? 'CA-232 (8NR+6LTE)' : 'SKY58281 PA100'), 'ok', dark),
				wf.mloEnabled ? pill('Wi-Fi 7 MLO (' + (wf.mloSsid || 'QWRT_MLO') + ')', 'blue', dark) : '',
				E('a', { 'href': L.url('admin/modem/overview'), 'style': 'font-weight:700;margin-left:4px;text-decoration:none;' }, _('5G Cellular & Cell Lock Center ->'))
			])
		];

		var table = E('table', { 'class': 'table' });
		for (var i = 0; i < fields.length; i += 2) {
			table.appendChild(E('tr', { 'class': 'tr' }, [
				E('td', { 'class': 'td left', 'width': '28%', 'style': 'font-weight:600;' }, [ fields[i] ]),
				E('td', { 'class': 'td left' }, [ fields[i + 1] ])
			]));
		}
		return table;
	}
});
