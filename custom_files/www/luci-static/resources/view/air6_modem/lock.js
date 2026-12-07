'use strict';
'require view';
'require dom';
'require request';
'require rpc';
'require ui';

// Genuine hardware-calibrated FullBand 5G NR bands on SoftBank Air6 (DRDI Set 8 · SKY58281 · V86.P56 · CA-232)
// Hardware-absent ghost bands (N5 850MHz, N20 800MHz, N40 2300MHz) removed to guarantee 100% real RF operation
var BAND_LIST = [
	{ code: 'N41', desc: '2.6GHz TDD 100MHz Primary (2496-2690MHz Full-Band)' },
	{ code: 'N78', desc: '3.5GHz C-Band 100MHz Primary (3300-3800MHz)' },
	{ code: 'N28', desc: '700MHz Low-Band Coverage & Uplink Boost' },
	{ code: 'N79', desc: '4.9GHz High-Band 100MHz Capacity Layer' },
	{ code: 'N1',  desc: '2.1GHz FDD Wide-Area Capacity Layer' },
	{ code: 'N3',  desc: '1.8GHz FDD Wide-Area Anchor' },
	{ code: 'N8',  desc: '900MHz FDD Deep Indoor Coverage' },
	{ code: 'N77', desc: '3.7GHz Global C-Band (Japan/Overseas)' }
];

var PRESETS = [
	{ name: 'Indoor Stable (n41 + n28)', bands: ['N28', 'N41'] },
	{ name: 'CMCC Full-Band CA (n8 + n28 + n41 + n79)', bands: ['N8', 'N28', 'N41', 'N79'] },
	{ name: 'CU/CT Full-Band CA (n1 + n3 + n8 + n78)', bands: ['N1', 'N3', 'N8', 'N78'] },
	{ name: 'Japan SoftBank / C-Band (n3 + n28 + n77 + n78)', bands: ['N3', 'N28', 'N77', 'N78'] },
	{ name: 'Lock n41 Only (2.6GHz)', bands: ['N41'] },
	{ name: 'Lock n78 Only (3.5GHz)', bands: ['N78'] }
];

var LOCK_CSS = [
	'.air6-bcard { display:flex; align-items:center; gap:8px; padding:9px 12px; border:1px solid rgba(148,163,184,0.25); border-radius:9px; cursor:pointer; background:rgba(148,163,184,0.05); transition:all 0.15s ease; }',
	'.air6-bcard.is-on { border-color:rgba(59,130,246,0.55); background:rgba(59,130,246,0.10); }',
	'.air6-btag { display:inline-block; padding:2px 8px; border-radius:6px; font-weight:800; font-size:12px; font-family:ui-monospace,SFMono-Regular,Menlo,monospace; background:rgba(59,130,246,0.15); color:#2563eb; }',
	'.air6-spill { display:inline-flex; align-items:center; padding:2px 8px; border-radius:999px; font-size:11.5px; font-weight:700; }'
].join('\n');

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
	}).then(function(res) {
		var data = res.json() || {};
		if (!res.ok || data.ok === false) throw new Error(data.error || _('Modem request failed'));
		return data;
	});
}

function postApi(payload) {
	return request.post('/cgi-bin/air6-modem-api', JSON.stringify(payload), {
		headers: authHeaders({ 'Content-Type': 'application/json' }),
		timeout: 45000
	}).then(function(res) {
		var d = {};
		try { d = res.json(); } catch (e) {}
		if (!res.ok || d.ok !== true)
			throw new Error(d.error || (_('Execution failed') + ' (' + res.status + ')'));
		return d;
	});
}

function rsrpBadge(v) {
	if (v == null || !(v < 0)) return E('span', {}, '--');
	var st = v >= -85 ? 'background:rgba(16,185,129,0.15);color:#10b981;'
		: (v >= -98 ? 'background:rgba(59,130,246,0.15);color:#3b82f6;' : 'background:rgba(245,158,11,0.16);color:#f59e0b;');
	return E('span', { 'class': 'air6-spill', 'style': st + 'margin-right:6px;' }, v + ' dBm');
}

return view.extend({
	load: function() {
		return Promise.all([
			getApi('/cgi-bin/air6-modem-api?action=telemetry&force=1', 15000).catch(function(e) { return { telemetryError: e.message }; }),
			getApi('/cgi-bin/air6-modem-api?action=cell_scan&mode=fast', 15000).catch(function(e) { return { scanError: e.message }; })
		]);
	},

	render: function(res) {
		var m = (res[0] && res[0].modem) ? res[0].modem : {};
		var scanWrap = (res[1] && res[1].scan) ? res[1].scan : {};
		var lockedSet = {};
		(Array.isArray(m.nrBandsLocked) ? m.nrBandsLocked : []).forEach(function(b) { lockedSet[String(b).toUpperCase()] = true; });
		var supSet = {};
		var supArr = m.nrBandCapabilitiesKnown && Array.isArray(m.nrBandsSupported) ? m.nrBandsSupported : [];
		supArr.forEach(function(b) { supSet[String(b).toUpperCase()] = true; });
		var radioLive = !m.telemetryStale && !m.modemInitializing;
		var bandControlsReady = radioLive && m.nrBandMaskKnown === true && supArr.length > 0;
		var lockControlsReady = radioLive && m.cellLockKnown === true;

		var chkMap = {};
		var cardMap = {};
		var useLte = radioLive && (m.cellLocked ? m.cellLockAct === 7 : m.radioTech === 7);
		var ratSel = E('select', { 'class': 'cbi-input-select', 'name': 'cell-radio-technology' }, [
			E('option', { 'value': '11', 'selected': useLte ? null : '' }, _('5G NR')),
			E('option', { 'value': '7', 'selected': useLte ? '' : null }, _('4G LTE'))
		]);
		var arfcnInput = E('input', { 'class': 'cbi-input-text', 'type': 'text', 'style': 'width:160px;font-family:monospace;', 'placeholder': _('e.g. 504990 / 627264'), 'value': radioLive && m.cellLocked ? (m.cellLockArfcn || '') : (radioLive && m.carrierKnown && m.arfcn != null ? String(m.arfcn) : '') });
		var pciInput = E('input', { 'class': 'cbi-input-text', 'type': 'text', 'style': 'width:140px;font-family:monospace;', 'placeholder': _('Blank = ARFCN only'), 'value': (radioLive && m.cellLocked && !m.cellLockFreqOnly) ? (m.cellLockPci || '') : '' });
		var ltypeSel   = E('select', { 'class': 'cbi-input-select', 'style': 'width:250px;' }, [
			E('option', { 'value': '2', 'selected': m.cellLockType !== 0 ? '' : null }, _('Prefer Primary Carrier + Keep CA (Recommended)')),
			E('option', { 'value': '0', 'selected': m.cellLockType === 0 ? '' : null }, _('Strict Single-Sector Lock (Disables Inter-Freq CA)'))
		]);
		var persistChk = E('input', { 'type': 'checkbox', 'checked': m.cellLockPersist ? '' : null });
		var scanTableBox = E('div', {});
		var lockStateBanner = E('div', {});

		function syncCardStyles() {
			Object.keys(chkMap).forEach(function(k) {
				if (cardMap[k]) {
					if (chkMap[k].checked) cardMap[k].classList.add('is-on');
					else cardMap[k].classList.remove('is-on');
				}
			});
		}

		function updateBanner(modem) {
			var lockKnown = modem && !modem.modemInitializing && !modem.telemetryStale && modem.cellLockKnown === true;
			var locked = lockKnown && modem.cellLocked;
			var txt = !lockKnown
				? ((res[0] && res[0].telemetryError) || _('Modem lock status unavailable'))
				: locked
				? (_('Locked ARFCN ') + modem.cellLockArfcn + (modem.cellLockFreqOnly ? _(' (Auto best PCI)') : (' · PCI ' + modem.cellLockPci)) + (modem.cellLockPersist ? _(' - Persistent across reboot') : ''))
				: _('Free selection mode (unlocked)');
			dom.content(lockStateBanner, E('div', { 'class': 'alert-message ' + (locked ? 'warning' : 'notice') }, [
				E('strong', {}, _('Current Lock Policy: ')), txt
			]));
		}
		updateBanner(res[0] && res[0].modem);

		function syncModem() {
			return getApi('/cgi-bin/air6-modem-api?action=telemetry&force=1', 10000).then(function(d) {
				if (!d.modem) throw new Error(_('Modem lock status unavailable'));
				updateBanner(d.modem);
				var enabled = d.modem.nrBandsLocked || [];
				Object.keys(chkMap).forEach(function(k) {
					chkMap[k].checked = !chkMap[k].disabled && enabled.indexOf(k) >= 0;
				});
				syncCardStyles();
			});
		}

		function fillCell(c, withPci) {
			ratSel.value = String(c.act);
			arfcnInput.value = String(c.arfcn);
			pciInput.value = withPci ? String(c.pci) : '';
		}

		function renderScanList(scanObj) {
			var cells = (scanObj && Array.isArray(scanObj.cells)) ? scanObj.cells : [];
			var tbl = E('table', { 'class': 'table' }, [
				E('tr', { 'class': 'tr table-titles' }, [
					E('th', { 'class': 'th' }, _('Band / Center Freq')),
					E('th', { 'class': 'th' }, _('ARFCN / Bandwidth')),
					E('th', { 'class': 'th' }, _('Physical Cell ID (PCI)')),
					E('th', { 'class': 'th' }, _('RSRP / SINR')),
					E('th', { 'class': 'th' }, _('Cell Status')),
					E('th', { 'class': 'th' }, _('Quick Lock Actions'))
				])
			]);

			if (cells.length === 0) {
				tbl.appendChild(E('tr', { 'class': 'tr placeholder' }, [
					E('td', { 'class': 'td', 'colspan': '6' }, _('Click \'Fast Neighbor Scan\' or \'Full-Band Deep Scan\' above to list nearby 5G/4G cells'))
				]));
			} else {
				cells.forEach(function(c) {
					var live = c.source === 'live';
					var canLock = lockControlsReady && live && (c.act === 7 || c.act === 11)
						&& Number.isInteger(c.arfcn) && c.arfcn > 0 && Number.isInteger(c.pci);
					tbl.appendChild(E('tr', { 'class': 'tr' }, [
						E('td', { 'class': 'td' }, [
							E('span', { 'class': 'air6-btag', 'style': 'margin-right:6px;' }, c.band || 'NR'),
							c.freqMhz > 0 ? E('span', { 'style': 'opacity:0.8;font-size:12px;' }, c.freqMhz + ' MHz') : ''
						]),
						E('td', { 'class': 'td', 'style': 'font-family:monospace;' }, 'ARFCN ' + c.arfcn + (c.bwMhz > 0 ? (' · ' + (c.bwEstimated ? '≈' : '') + c.bwMhz + ' MHz') : '')),
						E('td', { 'class': 'td', 'style': 'font-family:monospace;font-weight:700;' }, 'PCI ' + c.pci),
						E('td', { 'class': 'td' }, [
							rsrpBadge(c.rsrp),
							E('span', { 'style': 'font-family:monospace;font-size:12px;' }, c.sinr != null ? ('SINR ' + c.sinr + ' dB') : '--')
						]),
						E('td', { 'class': 'td' }, live && (c.isServing || c.isScc)
							? E('span', { 'class': 'air6-spill', 'style': 'background:rgba(16,185,129,0.16);color:#10b981;' }, c.isServing ? _('* Serving') : _('Active SCC'))
							: E('span', { 'class': 'air6-spill', 'style': 'background:rgba(148,163,184,0.14);opacity:0.8;' }, live ? _('Neighbor') : _('Earlier scan'))),
						E('td', { 'class': 'td' }, [
							E('button', {
								'class': 'btn cbi-button',
								'disabled': canLock ? null : '',
								'style': 'margin-right:6px;',
								'click': function() {
									fillCell(c, false);
									ui.addNotification(null, E('p', _('Filled ARFCN ') + c.arfcn + _(' (ARFCN only); click \'Apply ARFCN / Cell Lock\' to activate')), 'info');
								}
							}, _('Fill ARFCN')),
							E('button', {
								'class': 'btn cbi-button cbi-button-apply',
								'disabled': canLock ? null : '',
								'click': ui.createHandlerFn(this, function() {
									fillCell(c, true);
									return postApi({
										action: 'set_cell_lock',
										unlock: false,
										act: c.act,
										arfcn: String(c.arfcn),
										pci: String(c.pci),
										lockType: parseInt(ltypeSel.value, 10),
										persist: persistChk.checked
									}).then(function(r) {
										ui.addNotification(null, E('p', r.message || _('Locked target cell')), 'info');
										return syncModem();
									}).catch(function(e) { ui.addNotification(null, E('p', e.message), 'danger'); });
								})
							}, _('Lock This PCI'))
						])
					]));
				});
			}
			dom.content(scanTableBox, tbl);
		}
		renderScanList(scanWrap);

		var bandGrid = E('div', { 'style': 'display:grid;grid-template-columns:repeat(auto-fill,minmax(265px,1fr));gap:8px;margin:10px 0;' });
		BAND_LIST.forEach(function(item) {
			var isSup = bandControlsReady && !!supSet[item.code];
			var cb = E('input', {
				'type': 'checkbox',
				'checked': (isSup && lockedSet[item.code]) ? '' : null,
				'disabled': !isSup ? '' : null,
				'change': syncCardStyles
			});
			chkMap[item.code] = cb;
			var card = E('label', {
				'class': 'air6-bcard' + ((isSup && lockedSet[item.code]) ? ' is-on' : ''),
				'style': !isSup ? 'opacity:0.62;cursor:not-allowed;' : ''
			}, [
				cb,
				E('span', { 'class': 'air6-btag' }, item.code.toLowerCase()),
				E('span', { 'style': 'font-size:12.5px;' }, _(item.desc))
			]);
			cardMap[item.code] = card;
			bandGrid.appendChild(card);
		});

		var presetBtns = E('div', { 'style': 'display:flex;flex-wrap:wrap;gap:8px;margin-bottom:10px;' });
		PRESETS.forEach(function(p) {
			presetBtns.appendChild(E('button', {
				'class': 'btn cbi-button',
				'disabled': !bandControlsReady || !p.bands.every(function(b) { return !!supSet[b]; }) ? '' : null,
				'click': ui.createHandlerFn(this, function() {
					return postApi({ action: 'set_bandlock', reset: false, bands: p.bands }).then(function(r) {
						ui.addNotification(null, E('p', r.message || _('Band preset applied')), 'info');
						return syncModem();
					}).catch(function(e) { ui.addNotification(null, E('p', e.message), 'danger'); });
				})
			}, _(p.name)));
		});

		return E('div', { 'class': 'cbi-map' }, [
			E('style', {}, LOCK_CSS),
			E('h2', {}, _('5G Band Selection & Precision Cell Lock')),
			lockStateBanner,

			E('div', { 'class': 'cbi-section' }, [
				E('h3', {}, _('5G SA Band Mask & Carrier Presets')),
				!bandControlsReady ? E('p', {}, _('Band capabilities or the current mask could not be read. Refresh to try again.')) : '',
				presetBtns,
				bandGrid,
				E('div', { 'style': 'display:flex;gap:10px;margin-top:12px;flex-wrap:wrap;' }, [
					E('button', {
						'class': 'btn cbi-button cbi-button-apply',
						'disabled': !bandControlsReady ? '' : null,
						'click': ui.createHandlerFn(this, function() {
							var picked = Object.keys(chkMap).filter(function(k) { return !chkMap[k].disabled && chkMap[k].checked; });
							if (picked.length === 0) {
								ui.addNotification(null, E('p', _('Please select at least 1 5G band')), 'warning');
								return;
							}
							return postApi({ action: 'set_bandlock', reset: false, bands: picked }).then(function(r) {
								ui.addNotification(null, E('p', r.message || _('5G band mask updated')), 'info');
								return syncModem();
							}).catch(function(e) { ui.addNotification(null, E('p', e.message), 'danger'); });
						})
					}, _('Save & Apply Selected Bands')),
					E('button', {
						'class': 'btn cbi-button cbi-button-reset',
						'disabled': !bandControlsReady ? '' : null,
						'click': ui.createHandlerFn(this, function() {
							return postApi({ action: 'set_bandlock', reset: true, bands: [] }).then(function(r) {
								ui.addNotification(null, E('p', r.message || _('Restored default full-band mask')), 'info');
								window.location.reload();
							}).catch(function(e) { ui.addNotification(null, E('p', e.message), 'danger'); });
						})
					}, _('Restore Default Full-Band'))
				])
			]),

			E('div', { 'class': 'cbi-section' }, [
				E('h3', {}, _('Lock Frequency / Physical Cell (PCI)')),
				E('div', { 'class': 'cbi-value' }, [
					E('label', { 'class': 'cbi-value-title' }, _('Target radio technology')),
					E('div', { 'class': 'cbi-value-field' }, ratSel)
				]),
				E('div', { 'class': 'cbi-value' }, [
					E('label', { 'class': 'cbi-value-title' }, _('Target ARFCN')),
					E('div', { 'class': 'cbi-value-field' }, [ arfcnInput, E('span', { 'style': 'margin-left:8px;opacity:0.72;font-size:12px;' }, _('e.g. n41 504990/533070, n78 627264/633984')) ])
				]),
				E('div', { 'class': 'cbi-value' }, [
					E('label', { 'class': 'cbi-value-title' }, _('Physical Cell ID (LTE 0-503, NR 0-1007)')),
					E('div', { 'class': 'cbi-value-field' }, [ pciInput, E('span', { 'style': 'margin-left:8px;opacity:0.72;font-size:12px;' }, _('Leave blank to lock ARFCN only and attach to strongest PCI')) ])
				]),
				E('div', { 'class': 'cbi-value' }, [
					E('label', { 'class': 'cbi-value-title' }, _('Lock Mode & Persistence')),
					E('div', { 'class': 'cbi-value-field' }, [
						ltypeSel,
						E('label', { 'style': 'margin-left:14px;' }, [ persistChk, ' ', _('Auto-restore lock on boot (with 20s unreachable auto-failsafe)') ])
					])
				]),
				E('div', { 'style': 'display:flex;gap:10px;margin-top:10px;' }, [
					E('button', {
						'class': 'btn cbi-button cbi-button-apply',
						'disabled': lockControlsReady ? null : '',
						'click': ui.createHandlerFn(this, function() {
							return postApi({
								action: 'set_cell_lock',
								unlock: false,
								act: parseInt(ratSel.value, 10),
								arfcn: arfcnInput.value.trim(),
								pci: pciInput.value.trim(),
								lockType: parseInt(ltypeSel.value, 10),
								persist: persistChk.checked
							}).then(function(r) {
								ui.addNotification(null, E('p', r.message || _('Cell lock applied')), 'info');
								return syncModem();
							}).catch(function(e) { ui.addNotification(null, E('p', e.message), 'danger'); });
						})
					}, _('Apply ARFCN / Cell Lock')),
					E('button', {
						'class': 'btn cbi-button cbi-button-reset',
						'disabled': lockControlsReady ? null : '',
						'click': ui.createHandlerFn(this, function() {
							return postApi({ action: 'set_cell_lock', unlock: true }).then(function(r) {
								pciInput.value = '';
								ui.addNotification(null, E('p', r.message || _('Cell lock released; free selection restored')), 'info');
								return syncModem();
							}).catch(function(e) { ui.addNotification(null, E('p', e.message), 'danger'); });
						})
					}, _('Release Cell Lock'))
				])
			]),

			E('div', { 'class': 'cbi-section' }, [
				E('div', { 'style': 'display:flex;justify-content:space-between;align-items:center;margin-bottom:8px;flex-wrap:wrap;gap:8px;' }, [
					E('h3', { 'style': 'margin:0;' }, _('Nearby 5G / 4G Cell Sector Scan')),
					E('div', { 'style': 'display:flex;gap:8px;' }, [
						E('button', {
							'class': 'btn cbi-button',
							'click': ui.createHandlerFn(this, function() {
								return getApi('/cgi-bin/air6-modem-api?action=cell_scan&mode=fast', 20000)
									.then(function(d){ renderScanList(d.scan || {}); })
									.catch(function(e) { ui.addNotification(null, E('p', e.message), 'danger'); });
							})
						}, _('Fast Neighbor Scan (Non-Disruptive)')),
						E('button', {
							'class': 'btn cbi-button cbi-button-action',
							'click': ui.createHandlerFn(this, function() {
								return postApi({ action: 'cell_scan', mode: 'deep' }).then(function(d) {
									renderScanList(d.scan || {});
									ui.addNotification(null, E('p', d.message || _('Full-band deep scan completed')), 'info');
								}).catch(function(e) { ui.addNotification(null, E('p', e.message), 'danger'); });
							})
						}, _('Full-Band Deep Scan (~15s)'))
					])
				]),
				res[1] && res[1].scanError ? E('p', {}, res[1].scanError) : '',
				scanTableBox
			])
		]);
	},

	handleSaveApply: null,
	handleSave: null,
	handleReset: null
});
