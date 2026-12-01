'use strict';
'require baseclass';
'require fs';
'require rpc';

var callLuciVersion = rpc.declare({ object: 'luci', method: 'getVersion' });
var callSystemBoard = rpc.declare({ object: 'system', method: 'board' });
var callSystemInfo  = rpc.declare({ object: 'system', method: 'info' });
var callTemp        = rpc.declare({ object: 'luci.temp', method: 'status', expect: {} });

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

function parseCpu(raw) {
	var out = { cores: {}, freq: null };
	if (typeof(raw) != 'string' || raw.trim() == '')
		return out;
	try {
		var d = JSON.parse(raw.trim());
		if (L.isObject(d)) {
			if (L.isObject(d.cores)) out.cores = d.cores;
			if (L.isObject(d.freq) && d.freq.cur > 0) out.freq = d.freq;
		}
	} catch (e) {}
	return out;
}

function fmtFreq(khz) {
	if (!(khz > 0)) return '-';
	if (khz >= 1000000) return '%s GHz'.format(Math.round(khz / 10000) / 100);
	return '%d MHz'.format(Math.round(khz / 1000));
}

function fmtTemp(v) {
	return (v != null && !isNaN(v)) ? '%s °C'.format(v) : '-';
}

return baseclass.extend({
	title: _('System Information'),

	load: function() {
		return Promise.all([
			L.resolveDefault(callSystemBoard(), {}),
			L.resolveDefault(callSystemInfo(), {}),
			L.resolveDefault(callLuciVersion(), { revision: _('unknown'), branch: 'LuCI' }),
			L.resolveDefault(callTemp(), {}),
			L.resolveDefault(fs.read('/tmp/luci-cpu.json'), ''),
			L.resolveDefault(fs.read('/proc/modules'), ''),
			L.resolveDefault(fs.read('/proc/sys/net/ipv4/tcp_congestion_control'), ''),
			L.resolveDefault(fs.read('/proc/sys/net/netfilter/nf_conntrack_count'), '0'),
			L.resolveDefault(fs.read('/proc/sys/net/netfilter/nf_conntrack_max'), '131072'),
			L.resolveDefault(fs.read('/proc/sys/net/core/default_qdisc'), 'fq'),
			L.resolveDefault(fs.stat('/sys/class/net/air6-mld'), null),
			L.resolveDefault(fs.stat('/sys/class/net/ap-mld0'), null)
		]);
	},

	render: function(data) {
		var boardinfo   = data[0] || {},
		    systeminfo  = data[1] || {},
		    luciversion = data[2] || {},
		    temp        = data[3] || {},
		    cpudata     = parseCpu(data[4]),
		    mods        = String(data[5] || ''),
		    cca         = String(data[6] || 'bbrplus').trim(),
		    ctCount     = parseInt(String(data[7] || '0').trim(), 10) || 0,
		    ctMax       = parseInt(String(data[8] || '131072').trim(), 10) || 131072,
		    qdisc       = String(data[9] || 'fq').trim(),
		    mldStat     = data[10] || data[11];

		var dark = detectDark();
		var wrapStyle = 'display:flex;flex-wrap:wrap;gap:6px;align-items:center;';
		var cpu = cpudata.cores, freq = cpudata.freq;
		var datestr = null;
		if (systeminfo.localtime) {
			var date = new Date(systeminfo.localtime * 1000);
			datestr = '%04d-%02d-%02d %02d:%02d:%02d'.format(
				date.getUTCFullYear(), date.getUTCMonth() + 1, date.getUTCDate(),
				date.getUTCHours(), date.getUTCMinutes(), date.getUTCSeconds()
			);
		}

		var freqText = null;
		if (freq) {
			freqText = fmtFreq(freq.cur);
			if (freq.max > freq.cur) freqText += ' / ' + fmtFreq(freq.max);
		}

		var hwnatOk = /\b(hwnat|hw_nat)\b/.test(mods);
		var warpOk  = /\b(mt7996e|mtk_warp)\b/.test(mods);
		var fcOk    = /\bnft_fullcone\b/.test(mods);
		var mloUp   = !!mldStat;

		var accelWrap = E('div', { 'style': wrapStyle }, [
			pill(hwnatOk ? 'MEDHW 5G DMA' : _('Software Forwarding'), hwnatOk ? 'ok' : 'muted', dark),
			warpOk ? pill(mloUp ? _('Wi-Fi 7 MLO Active') : 'MT7990 Wi-Fi 7', mloUp ? 'ok' : 'blue', dark) : '',
			fcOk ? pill('UDP FullCone NAT1', 'blue', dark) : '',
			pill('TCP ' + (cca ? cca.toUpperCase() : 'BBRPLUS') + ' + ' + qdisc.toUpperCase(), 'ok', dark),
			pill(_('Quad-Core SMP IRQ Isolation'), 'muted', dark)
		]);

		var coreKeys = Object.keys(cpu).sort();
		var loadArr = Array.isArray(systeminfo.load)
			? systeminfo.load.map(function(v){ return (v / 65536).toFixed(2); }).join(' / ')
			: '-';
		var cpuWrap = E('div', { 'style': wrapStyle }, [
			chip('Load', loadArr, dark)
		].concat(coreKeys.map(function(k) {
			return chip(k.toUpperCase(), cpu[k] != null ? ('%d%%'.format(cpu[k])) : '-', dark);
		})));

		var wifi = temp.wifi || {};
		var tempWrap = E('div', { 'style': wrapStyle }, [
			pill('CPU ' + fmtTemp(temp.cpu), (temp.cpu > 75) ? 'warn' : 'ok', dark),
			pill(_('5G Modem ') + fmtTemp(temp.modem), (temp.modem > 75) ? 'warn' : 'blue', dark),
			chip('Wi-Fi 7', [fmtTemp(wifi['2.4G']), fmtTemp(wifi['5G']), fmtTemp(wifi['6G'])].join(' / '), dark)
		]);

		var ctPct = Math.min(100, ctCount * 100 / Math.max(1, ctMax));
		var ctBar = E('div', { 'class': 'cbi-progressbar', 'title': '%.1f%%'.format(ctPct), 'style': 'max-width:320px;' }, [
			E('div', { 'style': 'width:%.2f%%'.format(Math.max(1, ctPct)) })
		]);

		var releaseDesc = (L.isObject(boardinfo.release) && boardinfo.release.description)
			? boardinfo.release.description
			: 'QWRT R26.11.27 (MediaTek T830)';

		var fields = [
			_('Hostname / Model'), E('div', { 'style': wrapStyle }, [
				pill(boardinfo.hostname || 'QWRT-Max', 'blue', dark),
				E('strong', {}, boardinfo.model || 'SoftBank Air6 (MediaTek T830 / RG620T BE19000)')
			]),
			_('Processor & Kernel'), E('div', { 'style': wrapStyle }, [
				E('span', { 'style': 'font-weight:600;' }, _('MediaTek MT6990 Quad-Core Cortex-A55')),
				freqText ? chip(_('Freq'), freqText, dark) : '',
				pill('Linux ' + (boardinfo.kernel || '6.18.65'), 'ok', dark)
			]),
			_('Firmware & UI Version'), E('div', { 'style': wrapStyle }, [
				E('span', { 'style': 'font-weight:600;' }, releaseDesc),
				chip(luciversion.branch || 'LuCI', luciversion.revision || '23.05', dark)
			]),
			_('Hardware Acceleration Matrix'), accelWrap,
			_('System Load & CPU Cores'), cpuWrap,
			_('Real-Time Temperatures'), tempWrap,
			_('System Time & Uptime'), E('div', { 'style': wrapStyle }, [
				chip(_('Time'), datestr || '-', dark),
				pill(_('Uptime ') + (systeminfo.uptime ? '%t'.format(systeminfo.uptime) : '-'), 'ok', dark)
			]),
			_('Active Connections'), E('div', { 'style': 'display:flex;align-items:center;gap:10px;flex-wrap:wrap;' }, [
				E('div', { 'style': 'flex:1;min-width:160px;max-width:260px;' }, [ ctBar ]),
				chip('Conntrack', '%d / %d (%.1f%%)'.format(ctCount, ctMax, ctPct), dark)
			])
		];

		var table = E('table', { 'class': 'table' });
		for (var i = 0; i < fields.length; i += 2) {
			table.appendChild(E('tr', { 'class': 'tr' }, [
				E('td', { 'class': 'td left', 'width': '28%', 'style': 'font-weight:600;' }, [ fields[i] ]),
				E('td', { 'class': 'td left' }, [ (fields[i + 1] != null) ? fields[i + 1] : '?' ])
			]));
		}
		return table;
	}
});
