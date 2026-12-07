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

function readRuntime() {
	// Only print the selected state, without exposing firewall rules or client addresses.
	return L.resolveDefault(fs.exec('/bin/sh', ['-c', [
		'nft list table inet fw4 2>/dev/null | awk \x27',
		'/^[[:space:]]*table inet fw4 [{]/ { print "firewall=available" }',
		'/^[[:space:]]*flowtable[[:space:]]/ { ft=$2; tables[ft]="software" }',
		'ft && /flags[[:space:]]+offload/ { tables[ft]="hardware" }',
		'ft && /^[[:space:]]*[}]/ { ft="" }',
		'{ for (i=1; i<=NF && $i!="comment"; i++) {',
		'  if ($i=="flow" && $(i+1) ~ /^(add|offload)$/ && $(i+2) ~ /^@/) used[substr($(i+2),2)]=1;',
		'  if ($i=="fullcone") fullcone=1',
		'} }',
		'END { for (t in used) if (t in tables) print "flow=" tables[t] }',
		'END { if (fullcone) print "fullcone_rule=present" }\x27',
		'for i in air6-mld ap-mld0; do [ ! -d "/sys/class/net/$i" ] || { echo "mld=$i"; break; }; done',
		'if [ -r /sys/module/mt7996e/parameters/wed_enable ]; then printf "wed="; cat /sys/module/mt7996e/parameters/wed_enable; fi',
		'if [ -r /sys/block/zram0/disksize ]; then printf "zram_bytes="; cat /sys/block/zram0/disksize; fi',
		'if n=$(uci -q get "dhcp.@dnsmasq[0].cachesize"); then printf "dns_cache=%s\\n" "$n"; fi',
		'awk \x27/MED_RX_IRQ|DPMAIF|mt7996e/ { sub(/:$/, "", $1); print $1, $NF }\x27 /proc/interrupts |',
		'while read -r irq name; do case "$irq" in ""|*[!0-9]*) continue;; esac;',
		'  affinity=$(cat "/proc/irq/$irq/effective_affinity_list" 2>/dev/null);',
		'  if [ -n "$affinity" ]; then printf "irq=%s: CPU %s\\n" "$name" "$affinity";',
		'  else allowed=$(cat "/proc/irq/$irq/smp_affinity_list" 2>/dev/null);',
		'    [ -z "$allowed" ] || printf "irq_requested=%s: CPU %s\\n" "$name" "$allowed"; fi; done'
	].join('\n')]), {});
}

return view.extend({
	load: function() {
		return Promise.all([
			uci.load('turboacc'),
			uci.load('firewall'),
			L.resolveDefault(fs.read('/proc/modules'), null),
			L.resolveDefault(fs.read('/proc/sys/net/ipv4/tcp_congestion_control'), null),
			L.resolveDefault(fs.read('/proc/sys/net/core/default_qdisc'), null),
			L.resolveDefault(fs.read('/proc/swaps'), null),
			readRuntime()
		]);
	},

	render: function(data) {
		var mods = String(data[2] || '');
		var cca = String(data[3] || '').trim();
		var qdisc = String(data[4] || '').trim();
		var swaps = String(data[5] || '');
		var runtime = String((data[6] && data[6].stdout) || '').trim().split(/\r?\n/);
		var mld = runtime.find(line => line.startsWith('mld='));
		var hwnatLoaded = /\b(hwnat|hw_nat)\b/.test(mods);
		var hardwareFlow = runtime.includes('flow=hardware');
		var flowRules = hardwareFlow || runtime.includes('flow=software');
		var firewallRead = runtime.includes('firewall=available');
		var fullconeRules = runtime.includes('fullcone_rule=present');
		var wedOn = runtime.includes('wed=Y') || runtime.includes('wed=1');
		var wedOff = runtime.includes('wed=N') || runtime.includes('wed=0');
		var irqSummary = runtime.filter(line => line.startsWith('irq=')).map(line => line.slice(4)).join(', ');
		var irqRequested = runtime.filter(line => line.startsWith('irq_requested=')).map(line => line.slice(14)).join(', ');
		var zramActive = /^\/dev\/zram0\s/m.test(swaps);
		var zramBytes = Number((runtime.find(line => line.startsWith('zram_bytes=')) || '').split('=')[1]);
		var cacheSize = Number((runtime.find(line => line.startsWith('dns_cache=')) || '').split('=')[1] || NaN);
		var unknown = _('Unavailable');

		var m = new form.Map('turboacc', _('Turbo ACC Pro'));
		var s, o;

		s = m.section(form.TypedSection);
		s.anonymous = true;
		s.render = function() {
			return E('div', { 'class': 'cbi-section' }, [
				E('h3', {}, _('Live Kernel Hardware Acceleration Status')),
				E('table', { 'class': 'table' }, [
					E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td left', 'width': '34%' }, _('MediaTek Hardware NAT Module')),
						E('td', { 'class': 'td left' }, [ badge(hwnatLoaded, _('Module loaded'), data[2] == null ? unknown : _('Module not loaded')) ])
					]),
					E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td left' }, _('Firewall Flow Offload Rules')),
						E('td', { 'class': 'td left' }, [
							badge(flowRules, hardwareFlow ? _('Hardware requested by installed flowtable') : _('Software flowtable installed'),
								firewallRead ? _('No forwarding flowtable configured') : unknown)
						])
					]),
					E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td left' }, _('Wi-Fi MLO Interface / WED')),
						E('td', { 'class': 'td left' }, [
							badge(mld, mld ? _('Interface present') + ' (' + mld.slice(4) + ')' : '', data[6]?.code === 0 ? _('Interface not detected') : unknown), ' ',
							badge(wedOn, _('WED driver option enabled'), wedOff ? _('WED driver option disabled') : unknown)
						])
					]),
					E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td left' }, _('FullCone NAT Rules')),
						E('td', { 'class': 'td left' }, [ badge(fullconeRules, _('Rules installed'), firewallRead ? _('No rules installed') : unknown) ])
					]),
					E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td left' }, _('TCP Congestion Control & Qdisc')),
						E('td', { 'class': 'td left' }, (cca ? cca.toUpperCase() : unknown) + ' / ' + (qdisc || unknown))
					]),
					E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td left' }, _('Effective IRQ CPU Affinity')),
						E('td', { 'class': 'td left' }, [irqSummary || unknown,
							irqRequested ? E('div', {}, _('Requested affinity only') + ' (' + irqRequested + ')') : ''])
					]),
					E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td left' }, _('ZRAM Swap')),
						E('td', { 'class': 'td left' }, [
							badge(zramActive, zramBytes > 0 ? Math.round(zramBytes / 1048576) + ' MiB' : _('Swap active'),
								data[5] == null ? unknown : _('Swap inactive'))
						])
					]),
					E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td left' }, _('Configured DNS Cache Entries')),
						E('td', { 'class': 'td left' }, Number.isFinite(cacheSize) ? String(cacheSize) : _('Not explicitly configured'))
					])
				])
			]);
		};

		s = m.section(form.NamedSection, 'config', 'turboacc', _('Kernel Acceleration Parameters'));
		s.addremove = false;

		o = s.option(form.Flag, 'hwnat', _('Load MediaTek Hardware NAT at Service Start'),
			_('The cellular interface may also load this module during startup. Firewall flow offload has separate settings.'));
		o.default = '1';
		o.rmempty = false;

		o = s.option(form.Flag, 'fullcone_nat', _('Enable UDP FullCone NAT'),
			_('Installs FullCone rules for UDP. TCP uses masquerading.'));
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

		o = s.option(form.Flag, 'smp_rps_boost', _('Apply T830 IRQ, RPS and GRO Settings'),
			_('The kernel reports effective IRQ affinity in the table above.'));
		o.default = '1';
		o.rmempty = false;

		o = s.option(form.Flag, 'zram_swap', _('Enable ZRAM Swap'),
			_('Compresses RAM in real time so large proxy rulesets, Samba4, and multitasking stay smooth.'));
		o.default = '1';
		o.rmempty = false;

		o = s.option(form.Flag, 'mss_clamp', _('Enable fw4 Native Bidirectional TCP MSS 1360 Clamp'),
			_('Persisted in /usr/share/nftables.d across firewall reloads to eliminate 5G GTP & proxy MTU stalls.'));
		o.default = '1';
		o.rmempty = false;

		o = s.option(form.Flag, 'dns_caching', _('Default to a 4096-Entry DNS Cache'),
			_('Sets a cache size when dnsmasq has no size configured and the proxy is off.'));
		o.default = '1';
		o.rmempty = false;

		o = s.option(form.Flag, 'filter_aaaa_auto', _('Default to AAAA Filtering on IPv4-Only LAN'),
			_('Sets an initial filter only when LAN IPv6 and router advertisements are off, the proxy is off, and dnsmasq has no setting.'));
		o.default = '1';
		o.rmempty = false;

		return m.render();
	},

	handleSaveApply: function(ev, mode) {
		return this.handleSave(ev).then(function() {
			return fs.exec('/etc/init.d/turboacc', ['restart']);
		}).then(function(result) {
			if (!result || result.code !== 0)
				throw new Error(_('Turbo ACC settings were saved but the service restart failed'));
			ui.addNotification(null, E('p', _('Turbo ACC Pro kernel acceleration settings saved and applied!')), 'info');
		});
	}
});
