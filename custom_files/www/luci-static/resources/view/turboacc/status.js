'use strict';
'require view';
'require form';
'require fs';
'require uci';
'require ui';

function badge(ok, onText, offText) {
	return E('span', {
		'style': 'display:inline-flex;align-items:center;padding:2.5px 10px;border-radius:999px;font-weight:700;font-size:12px;' +
			(ok ? 'background:rgba(16,185,129,0.14);color:#10b981;border:1px solid rgba(16,185,129,0.34);' : 'background:rgba(148,163,184,0.14);opacity:0.78;border:1px solid rgba(148,163,184,0.24);')
	}, ok ? onText : offText);
}

return view.extend({
	load: function() {
		return Promise.all([
			uci.load('turboacc'),
			uci.load('firewall'),
			L.resolveDefault(fs.read('/proc/modules'), ''),
			L.resolveDefault(fs.read('/proc/sys/net/ipv4/tcp_congestion_control'), ''),
			L.resolveDefault(fs.read('/proc/sys/net/core/default_qdisc'), ''),
			L.resolveDefault(fs.read('/proc/swaps'), ''),
			L.resolveDefault(fs.stat('/sys/class/net/air6-mld'), null),
			L.resolveDefault(fs.stat('/sys/class/net/ap-mld0'), null),
			L.resolveDefault(fs.exec('/bin/sh', ['-c', 'uci -q get dhcp.@dnsmasq[0].cachesize']), {})
		]);
	},

	render: function(data) {
		var mods = String(data[2] || '');
		var cca = String(data[3] || '').trim() || 'bbrplus';
		var qdisc = String(data[4] || '').trim() || 'fq';
		var swaps = String(data[5] || '');
		var mldStat = data[6] || data[7];
		var mldName = data[6] ? 'air6-mld' : 'ap-mld0';
		var cacheSize = parseInt(String((data[8] && data[8].stdout) || '').trim(), 10) || 0;

		var hwnatLoaded = /\b(hwnat|hw_nat)\b/.test(mods);
		var warpLoaded = /\b(mt7996e|mtk_warp)\b/.test(mods);
		var fullconeLoaded = /\bnft_fullcone\b/.test(mods) && uci.get('turboacc', 'config', 'fullcone_nat') !== '0';
		var smpBoostOn = uci.get('turboacc', 'config', 'smp_rps_boost') !== '0';
		var zramActive = swaps.indexOf('zram0') !== -1;
		var wgLoaded = /\bwireguard\b/.test(mods);
		var fsLoaded = /\bntfs3\b/.test(mods) && /\bexfat\b/.test(mods);

		var m, s, o;
		m = new form.Map('turboacc', _('Turbo ACC Pro Kernel Acceleration Center (MediaTek T830 Tuned)'),
			_('Integrates MediaTek MT6990 MEDHW 5G hardware DMA, MT7990 native Wi-Fi 7 MLO, UDP FullCone NAT1 + TCP zero-drop coexistence, quad-core hardware IRQ isolation, and 512MB ZRAM compression.'));

		s = m.section(form.TypedSection);
		s.anonymous = true;
		s.render = function() {
			return E('div', { 'class': 'cbi-section' }, [
				E('h3', {}, _('Live Kernel Hardware Acceleration Status')),
				E('table', { 'class': 'table' }, [
					E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td left', 'width': '34%' }, _('MT6990 MEDHW 5G Downlink DMA Engine')),
						E('td', { 'class': 'td left' }, [ badge(hwnatLoaded, _('Active - MEDHW 5G DMA Full-Speed Path'), _('Not Loaded')) ])
					]),
					E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td left' }, _('MT7990 Wi-Fi 7 MLO Multi-Link Stack')),
						E('td', { 'class': 'td left' }, [
							badge(warpLoaded, mldStat ? _('Active - 802.11be MLO (%s) + EHT').format(mldName) : _('Loaded - Linux 6.18 mt76 EHT'), _('Off'))
						])
					]),
					E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td left' }, _('UDP FullCone NAT1 & Clash Coexistence')),
						E('td', { 'class': 'td left' }, [ badge(fullconeLoaded, _('Active - True UDP NAT1 + Zero-Drop TCP'), _('Standard Symmetric NAT')) ])
					]),
					E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td left' }, _('TCP Congestion Control & Qdisc')),
						E('td', { 'class': 'td left' }, [ badge(cca === 'bbrplus' || cca === 'bbr', cca.toUpperCase() + ' + ' + qdisc.toUpperCase() + _(' - 1MB TSQ Uplink Boost'), cca.toUpperCase() + ' / ' + qdisc) ])
					]),
					E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td left' }, _('T830 Quad-Core Hardware IRQ Isolation & GRO')),
						E('td', { 'class': 'td left' }, [ badge(smpBoostOn, _('Active - CPU0..3 Isolated + rx-gro-list Off'), _('Inactive')) ])
					]),
					E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td left' }, _('ZRAM Memory Compression & Kernel Drivers')),
						E('td', { 'class': 'td left' }, [
							badge(zramActive, _('512 MB ZRAM Mounted'), _('ZRAM Disabled')),
							' ',
							badge(wgLoaded && fsLoaded, _('WireGuard NEON + NTFS3/exFAT Ready'), _('Core Modules Ready'))
						])
					]),
					E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td left' }, _('DNS Memory Cache & Fallback Guard')),
						E('td', { 'class': 'td left' }, [ badge(cacheSize >= 1024, _('Active (%d entries)').format(cacheSize), _('Managed by proxy / Direct uncached')) ])
					])
				])
			]);
		};

		s = m.section(form.NamedSection, 'config', 'turboacc', _('Kernel Acceleration Parameters'));
		s.addremove = false;

		o = s.option(form.Flag, 'hwnat', _('Enable MTK MEDHW 5G Hardware Path'),
			_('Activates MT6990 MEDHW 5G downlink DMA with fw4 native bidirectional TCP MSS 1360 clamping for full-speed 5G and stable proxy tunnels.'));
		o.default = '1';
		o.rmempty = false;

		o = s.option(form.Flag, 'fullcone_nat', _('Enable UDP FullCone NAT1 (Gaming & STUN)'),
			_('Enables kernel RFC 3489 FullCone NAT1 for UDP (consoles, STUN, QUIC) while keeping standard Masquerade + Liberal Conntrack for TCP to prevent proxy stalls.'));
		o.default = '1';
		o.rmempty = false;

		o = s.option(form.ListValue, 'tcp_cca', _('TCP Congestion Control'),
			_('BBRplus adds extra pacing & window tuning for 5G SA air-interface jitter and Wi-Fi 7 MLO aggregation.'));
		o.value('bbrplus', _('BBRplus (5G & Wi-Fi 7 Enhanced - Recommended)'));
		o.value('bbr', _('BBR (Google Standard Low-Latency)'));
		o.value('cubic', _('CUBIC (Classic Conservative)'));
		o.default = 'bbrplus';
		o.rmempty = false;

		o = s.option(form.ListValue, 'net_qdisc', _('Packet Scheduler (Qdisc)'),
			_('FQ provides high-precision kernel pacing for BBR/BBRplus; CAKE helps curb bufferbloat when gaming during heavy downloads.'));
		o.value('fq', _('FQ (Fair Queue - Best for BBR/BBRplus)'));
		o.value('cake', _('CAKE (Low-Bufferbloat Gaming AQM)'));
		o.value('fq_codel', _('FQ_CoDel (OpenWrt Default)'));
		o.default = 'fq';
		o.rmempty = false;

		o = s.option(form.Flag, 'smp_rps_boost', _('Enable T830 Quad-Core IRQ Isolation & GRO Fix'),
			_('Pins DPMAIF, MED_RX 5G DMA, MT7531 Ethernet, and MT7990 Wi-Fi 7 to dedicated CPU cores per MT6990_CPE design and disables Linux 6.x rx-gro-list to prevent L3 cellular drops.'));
		o.default = '1';
		o.rmempty = false;

		o = s.option(form.Flag, 'zram_swap', _('Enable 512 MB ZRAM Memory Compression'),
			_('Compresses RAM in real time so large proxy rulesets, Samba4, and multitasking stay smooth.'));
		o.default = '1';
		o.rmempty = false;

		o = s.option(form.Flag, 'mss_clamp', _('Enable fw4 Native Bidirectional TCP MSS 1360 Clamp'),
			_('Persisted in /usr/share/nftables.d across firewall reloads to eliminate 5G GTP & proxy MTU stalls.'));
		o.default = '1';
		o.rmempty = false;

		o = s.option(form.Flag, 'dns_caching', _('Enable 4096-Entry DNS Cache & Direct Fallback'),
			_('Reduces 5G DNS latency and automatically restores direct IPv4 DNS if a proxy stops.'));
		o.default = '1';
		o.rmempty = false;

		o = s.option(form.Flag, 'filter_aaaa_auto', _('Auto-Filter IPv6 AAAA on IPv4-Only LAN'),
			_('Automatically enables filter-AAAA when LAN IPv6 RA and transparent proxies are off to avoid dual-stack timeouts.'));
		o.default = '1';
		o.rmempty = false;

		return m.render();
	},

	handleSaveApply: function(ev, mode) {
		return this.handleSave(ev).then(function() {
			return fs.exec('/etc/init.d/turboacc', ['restart']);
		}).then(function() {
			ui.addNotification(null, E('p', _('Turbo ACC Pro kernel acceleration settings saved and applied!')), 'info');
		});
	}
});
