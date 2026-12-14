'use strict';
'require view';
'require dom';
'require poll';
'require rpc';
'require ui';

var callStatus   = rpc.declare({ object: 'luci.air6firmware', method: 'status', expect: {} });
var callCheck    = rpc.declare({ object: 'luci.air6firmware', method: 'check', params: ['manifest_url'], expect: {} });
var callUpgrade  = rpc.declare({ object: 'luci.air6firmware', method: 'upgrade', params: ['manifest_url', 'keep_config', 'force'], expect: {} });
var callConfirm  = rpc.declare({ object: 'luci.air6firmware', method: 'confirm', expect: {} });
var callRollback = rpc.declare({ object: 'luci.air6firmware', method: 'rollback', expect: {} });

function pickLangVal(obj, fallback) {
	if (!obj || typeof obj !== 'object') return fallback;
	var lang = String((L.env && L.env.lang) || 'en').toLowerCase();
	if (lang.indexOf('ja') === 0 && obj.ja) return obj.ja;
	if (lang.indexOf('zh') === 0 && obj.zh) return obj.zh;
	return obj.en || obj.zh || obj.ja || fallback;
}

function fmtSize(bytes) {
	var n = Number(bytes || 0);
	if (!(n > 0)) return '--';
	return (n / 1048576).toFixed(2) + ' MiB';
}

return view.extend({
	load: function() {
		return callStatus();
	},

	render: function(initial) {
		var self = this;
		var st = initial || {};
		var trialBox = E('div', {});
		var infoBox = E('div', {});
		var remoteBox = E('div', {});
		var progressBox = E('div', {});
		var urlInput = E('input', {
			'type': 'text',
			'class': 'cbi-input-text',
			'style': 'width:100%;max-width:560px;font-family:monospace;',
			'value': st.manifestUrl || 'https://raw.githubusercontent.com/Angrtoy/openwrt/main/ota/manifest.json'
		});
		var keepChk = E('input', { 'type': 'checkbox', 'checked': 'checked' });
		var lastCheck = null;
		function canUpgrade(d) {
			return d.upgradeEnabled !== false && !d.trialActive && !d.running && /^[ab]$/.test(d.activeSlot);
		}

		function renderTrial(d) {
			if (!d.trialActive) {
				dom.content(trialBox, E('span'));
				return;
			}
			dom.content(trialBox, E('div', {
				'class': 'alert-message warning',
				'style': 'display:flex;align-items:center;justify-content:space-between;gap:12px;flex-wrap:wrap;margin-bottom:14px;'
			}, [
				E('div', {}, [
					E('strong', {}, _('A/B OTA Trial Mode Active')),
					E('div', { 'style': 'margin-top:4px;font-size:12.5px;' },
						_('Confirm this trial or roll back before starting another upgrade.'))
				]),
				E('div', { 'style': 'display:flex;gap:8px;flex-wrap:wrap;' }, [
					E('button', {
						'class': 'btn cbi-button cbi-button-apply',
						'click': ui.createHandlerFn(self, function() {
							return callConfirm().then(function(r) {
								if (!r || !r.ok) throw new Error((r && r.error) || _('Operation failed'));
								ui.addNotification(null, E('p', {}, _('New firmware slot permanently confirmed!')), 'info');
								return refreshStatus();
							}).catch(function(e) { ui.addNotification(null, E('p', {}, e.message), 'danger'); });
						})
					}, _('Confirm & Lock New Slot')),
					E('button', {
						'class': 'btn cbi-button cbi-button-negative',
						'click': ui.createHandlerFn(self, function() {
							if (!window.confirm(_('Roll back to the previous slot and reboot now?'))) return;
							return callRollback().then(function(r) {
								if (!r || !r.ok) throw new Error((r && r.error) || _('Operation failed'));
								ui.addNotification(null, E('p', {}, _('Rolling back to previous slot and rebooting...')), 'warning');
							}).catch(function(e) { ui.addNotification(null, E('p', {}, e.message), 'danger'); });
						})
					}, _('Rollback to Previous Slot'))
				])
			]));
		}

		function renderInfo(d) {
			var slotStatus = d.activeSlot && d.targetSlot
				? 'Slot ' + d.activeSlot.toUpperCase() + ' → Slot ' + d.targetSlot.toUpperCase()
				: _('Unknown active slot. OTA is unavailable.');
			var rows = [
				[_('Current Firmware Version'), 'v' + (d.version || '--') + ' (Build ' + (d.buildCode || '--') + ')'],
				[_('Linux Kernel & Board'), 'Linux ' + (d.kernel || '6.18.65') + ' / ' + (d.board || 'SoftBank Air6')],
				[_('Active / Standby OTA Slot'), slotStatus],
				[_('Baseband Runtime State'), d.modemStatus || _('Unavailable')],
				[_('OTA Repository'), E('a', { 'href': 'https://github.com/' + (d.repo || 'Angrtoy/openwrt'), 'target': '_blank', 'rel': 'noopener' }, 'github.com/' + (d.repo || 'Angrtoy/openwrt'))]
			];
			dom.content(infoBox, E('table', { 'class': 'table' }, rows.map(function(r) {
				return E('tr', { 'class': 'tr' }, [
					E('td', { 'class': 'td left', 'width': '28%', 'style': 'font-weight:600;' }, r[0]),
					E('td', { 'class': 'td left', 'style': 'font-family:monospace;' }, r[1])
				]);
			})));
		}

		function renderRemote(chk) {
			if (!chk) {
				dom.content(remoteBox, E('p', { 'style': 'opacity:0.75;' }, _('Click "Check for Updates" to query the latest release from GitHub (with automatic mirror fallback).')));
				return;
			}
			if (!chk.ok || !/^[ab]$/.test(chk.targetSlot)) {
				dom.content(remoteBox, E('div', { 'class': 'alert-message danger' }, chk.error || _('Failed to check for updates')));
				return;
			}
			var rem = chk.remote || {};
			var asset = rem.targetAsset || {};
			var title = pickLangVal(rem.title, 'v' + (rem.version || ''));
			var notes = pickLangVal(rem.changelog, []);
			if (!Array.isArray(notes)) notes = [String(notes)];
			var isNew = !!chk.updateAvailable;

			dom.content(remoteBox, E('div', { 'style': 'border:1px solid rgba(148,163,184,0.28);border-radius:10px;padding:14px 16px;margin-top:10px;' }, [
				E('div', { 'style': 'display:flex;justify-content:space-between;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:8px;' }, [
					E('strong', { 'style': 'font-size:15px;' }, title),
					E('span', {
						'style': 'padding:2px 10px;border-radius:999px;font-weight:700;font-size:12px;' +
							(isNew ? 'background:rgba(16,185,129,0.16);color:#10b981;border:1px solid rgba(16,185,129,0.35);'
								: 'background:rgba(59,130,246,0.14);color:#3b82f6;border:1px solid rgba(59,130,246,0.3);')
					}, isNew ? _('New Update Available') : _('Up to Date'))
				]),
				E('p', { 'style': 'font-size:12.5px;opacity:0.82;font-family:monospace;margin:4px 0 8px 0;' },
					'v' + rem.version + ' (Build ' + rem.buildCode + ') · ' + (rem.releasedAt || '') +
					' · ' + _('Target') + ': Slot ' + chk.targetSlot.toUpperCase() +
					' · ' + fmtSize(asset.size) + ' · ' + _('Source') + ': ' + (chk.mirrorUsed || 'direct')),
				notes.length ? E('ul', { 'style': 'margin:6px 0 12px 18px;line-height:1.6;' }, notes.map(function(ln) {
					return E('li', {}, ln);
				})) : '',
				E('div', { 'style': 'display:flex;align-items:center;gap:12px;flex-wrap:wrap;margin-top:8px;' }, [
					E('label', { 'style': 'display:inline-flex;align-items:center;gap:6px;' }, [
						keepChk,
						E('span', {}, _('Keep current router configuration'))
					]),
					E('button', {
						'class': 'btn cbi-button ' + (isNew ? 'cbi-button-apply' : 'cbi-button-action'),
						'disabled': canUpgrade(st) ? null : 'disabled',
						'click': ui.createHandlerFn(self, function() {
							if (!canUpgrade(st) || st.targetSlot !== chk.targetSlot) return refreshStatus();
							var msg = isNew
								? _('Download and flash v%s to standby Slot %s, then reboot with 10-minute auto-rollback protection?').format(rem.version, chk.targetSlot.toUpperCase())
								: _('Reinstall v%s onto standby Slot %s and reboot with 10-minute auto-rollback protection?').format(rem.version, chk.targetSlot.toUpperCase());
							if (!window.confirm(msg)) return;
							return callUpgrade(urlInput.value.trim(), keepChk.checked, !isNew).then(function(r) {
								if (!r || !r.ok) throw new Error((r && r.error) || _('Failed to start OTA upgrade'));
								ui.addNotification(null, E('p', {}, _('Online A/B OTA upgrade started in background. Do not power off.')), 'info');
								return refreshStatus();
							}).catch(function(e) { ui.addNotification(null, E('p', {}, e.message), 'danger'); });
						})
					}, isNew ? _('Start Online A/B OTA Upgrade') : _('Reinstall to Standby Slot'))
				])
			]));
		}

		function renderProgress(d) {
			var job = d.job || {};
			if (!d.running && (!job.state || job.state === 'idle') && !d.log) {
				dom.content(progressBox, E('span'));
				return;
			}
			var pct = Math.max(0, Math.min(100, Number(job.progress || 0)));
			var tone = job.state === 'failed' ? 'danger' : (job.state === 'rebooting' || job.state === 'done' ? 'notice' : 'warning');
			dom.content(progressBox, E('div', { 'class': 'cbi-section' }, [
				E('h3', {}, _('Live OTA Upgrade Progress')),
				E('div', { 'class': 'alert-message ' + tone }, [
					E('strong', {}, String(job.state || 'running').toUpperCase() + ' (' + pct + '%) — '),
					E('span', {}, job.error || job.message || '')
				]),
				E('div', { 'class': 'cbi-progressbar', 'title': pct + '%', 'style': 'margin:8px 0;' }, [
					E('div', { 'style': 'width:' + pct + '%;' })
				]),
				d.log ? E('pre', { 'style': 'background:#0f172a;color:#e2e8f0;padding:12px;border-radius:8px;max-height:280px;overflow:auto;font-size:12px;line-height:1.5;' }, d.log) : ''
			]));
		}

		function refreshStatus() {
			return callStatus().then(function(d) {
				if (!d) return;
				var upgradeChanged = canUpgrade(st) !== canUpgrade(d) || st.targetSlot !== d.targetSlot;
				st = d;
				renderTrial(d);
				renderInfo(d);
				renderProgress(d);
				if (upgradeChanged) renderRemote(lastCheck);
			}).catch(function() {});
		}

		renderTrial(st);
		renderInfo(st);
		renderRemote(lastCheck);
		renderProgress(st);

		poll.add(function() { return refreshStatus(); }, 3);

		var checkBtn = E('button', {
			'class': 'btn cbi-button cbi-button-apply',
			'click': ui.createHandlerFn(self, function() {
				return callCheck(urlInput.value.trim()).then(function(r) {
					lastCheck = r;
					renderRemote(r);
				}).catch(function(e) {
					renderRemote({ ok: false, error: e.message || String(e) });
				});
			})
		}, _('Check for Updates'));

		return E('div', { 'class': 'cbi-map' }, [
			E('h2', {}, _('Air6 Firmware & Online A/B OTA')),
			E('div', { 'class': 'cbi-map-descr' },
				_('Zero-brick A/B online updater for SoftBank Air6. Downloads verified signed images to the inactive standby slot and arms automatic hardware & network rollback.')),
			trialBox,
			E('div', { 'class': 'cbi-section' }, [
				E('h3', {}, _('Current Firmware & Slot Status')),
				infoBox
			]),
			E('div', { 'class': 'cbi-section' }, [
				E('h3', {}, _('Online OTA Update Source')),
				E('div', { 'class': 'cbi-value' }, [
					E('label', { 'class': 'cbi-value-title' }, _('Manifest URL')),
					E('div', { 'class': 'cbi-value-field', 'style': 'display:flex;gap:8px;flex-wrap:wrap;align-items:center;' }, [
						urlInput,
						checkBtn
					])
				]),
				remoteBox
			]),
			progressBox
		]);
	},

	handleSave: null,
	handleSaveApply: null,
	handleReset: null
});
