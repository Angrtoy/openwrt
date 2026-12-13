'use strict';
'require view';
'require rpc';
'require ui';

const getStatus = rpc.declare({ object: 'luci.air6mlo', method: 'status', reject: true, expect: { '': {} } });
const configure = rpc.declare({ object: 'luci.air6mlo', method: 'configure',
 params: ['ssid', 'encryption', 'key', 'devices', 'modes', 'hidden', 'exclusive', 'operation', 'band', 'enabled'],
 reject: true, expect: { '': {} } });
const text = value => value == null ? '—' : String(value);
const canConfigure = rpc.declare({ object: 'session', method: 'access',
 params: ['scope', 'object', 'function'], reject: true, expect: { access: false } });

function validateStatus(result) {
 if (result?.ok !== true) throw new Error(result?.error || _('Could not read Wi-Fi settings.'));
 if (!Array.isArray(result.access_points)) throw new Error(_('The Wi-Fi settings service returned an older response. Refresh this page.'));
 return result;
}

function table(headers, rows) {
 return E('table', { class: 'table' }, [
  E('tr', { class: 'tr table-titles' }, headers.map(h => E('th', { class: 'th' }, h)))
 ].concat(rows.map(row => E('tr', { class: 'tr' }, row.map(v =>
  E('td', { class: 'td' }, text(v)))))));
}

function bandName(band) {
 return ({ '2g': '2.4 GHz', '5g': '5 GHz', '6g': '6 GHz' })[band] || text(band);
}

function liveStatus(s) {
 const observed = s.observed || {}, host = s.hostapd || {}, links = host.links || {};
 const kernelLinks = observed.links || [], peers = (observed.peers || []).filter(peer => peer.associated !== false);
 const result = [
  E('h3', {}, _('Runtime Status')),
  E('p', {}, _('Config: ') + ((s.mlo_enabled ?? (s.enabled && !s.comparison)) ? _('Enabled') : s.configured ? _('Saved (not enabled)') : _('Disabled')) +
   _('; Kernel MLD interface: ') + (observed.mld_observed ? _('Observed') :
    s.comparison_live ? _('Inactive in 5 GHz comparison') : _('Not observed yet'))),
  E('p', {}, _('Active AP: ') + text(s.active_ifname) + '; wiphy: ' + text(observed.wiphy ?? host.wiphy) +
   (observed.mld_observed ? _('; MLD Address: ') + text(observed.address || host.macaddr) : '')),
 ];
 if (Object.keys(links).length)
  result.push(E('h4', {}, _('hostapd Links')), table([_('Link'), 'Radio', _('Link Address'), _('Status')],
   Object.keys(links).map(id => [id, links[id].radio, links[id].macaddr,
    links[id].pending ? _('Applying') : links[id].running ? _('Ready') : _('Not Ready')])));
 if (kernelLinks.length)
  result.push(E('h4', {}, _('Kernel Links')), table([_('Link'), _('Address'), _('Band'), _('Channel / MHz'), _('Width MHz'), _('Power dBm')],
   kernelLinks.map(l => [l.id, l.address, bandName(l.band), text(l.channel) + ' / ' + text(l.frequency), l.width, l.txpower])));
 if (observed.single)
  result.push(E('p', {}, _('Single-link AP channel / frequency / width: ') +
   observed.single.channel + ' / ' + observed.single.frequency + ' MHz / ' + observed.single.width + ' MHz'));
 else if (!kernelLinks.length) result.push(E('p', {}, _('No kernel multi-link state yet; refresh after applying.')));
 if (s.comparison) {
  const detail=s.comparison_ready ? _('5 GHz comparison active with the original frequency and channel width.') :
   s.comparison_live ? _('5 GHz comparison active with a different frequency or channel width.') :
   _('5 GHz comparison saved. A Wi-Fi reload is required to activate it.');
  result.push(E('p', {}, detail));
 } else if (s.comparison_live) {
  result.push(E('p', {}, _('MLO settings restored. A Wi-Fi reload is required to activate them.')));
 }
 result.push(E('h4', {}, _('Associated Clients')));
 if (!peers.length) result.push(E('p', {}, _('No associated clients observed.')));
 for (const peer of peers) {
  const linkStatus = peer.mlo ? _('Kernel reports MLO client, ') + (peer.links || []).length + _(' links')
   : observed.single ? _('Single-link client') : _('Client link mode unconfirmed');
  result.push(E('p', {}, text(peer.address) + ' — ' + linkStatus +
   (peer.authorized === true ? _(', authorized') : peer.authorized === false ? _(', unauthorized') : '')));
  if (peer.rx_bitrate || peer.tx_bitrate)
   result.push(E('p', {}, _('Station RX / TX PHY rate') + ' · ' + text(peer.rx_bitrate) + ' / ' + text(peer.tx_bitrate)));
  if ((peer.links || []).length)
   result.push(table([_('Link'), _('Address'), _('Band'), _('Channel'), _('AP Width MHz'), _('Signal dBm'),
    _('RX / TX Bytes'), _('RX / TX PHY rate')],
    peer.links.map(l => [l.id, l.address, bandName(l.band), l.channel, l.ap_width, l.signal,
     text(l.rx_bytes) + ' / ' + text(l.tx_bytes),
     text(l.rx_bitrate) + ' / ' + text(l.tx_bitrate)])));
 }
 return E('div', {}, result);
}

return view.extend({
 load: async function() {
  try {
   const initial = validateStatus(await getStatus());
   let writable;
   try {
    writable = await canConfigure('ubus', 'luci.air6mlo', 'configure');
   } catch {
    // Some LuCI versions restrict session.access. Use the route ACL in that case.
    writable = L.hasViewPermission() === true;
   }
   return { initial, writable };
  } catch (error) {
   return { error: error.message || error };
  }
 },
 render: function({ initial, writable, error }) {
  const pageTitle = _('Air6 Wi-Fi Settings');
  if (error) return E('div', {}, [E('h2', {}, pageTitle), E('p', { class: 'alert-message error' }, _(text(error)))]);
  const status = E('div');
  const notice = E('p', { role: 'status' });
  const comparisonStatus = E('p');
  const coexistStatus = E('p');
  const widthHint = E('p');
  const applyHint = E('p');
  let latest = initial;
  let busy = false;
  const protectedModes = ['psk2+ccmp', 'psk2', 'sae-mixed', 'sae'];
  const securityOptions = {
   'psk2+ccmp': _('WPA2 Personal (AES)'),
   psk2: _('WPA2 Personal'),
   'sae-mixed': _('WPA2/WPA3 Personal'),
   sae: _('WPA3 Personal'),
   owe: _('OWE (encrypted, no password)'),
   none: _('Open (no encryption)')
  };

  function field(label, control) {
   return E('div', { class: 'cbi-value' }, [
    E('label', { class: 'cbi-value-title', for: control.id }, label),
    E('div', { class: 'cbi-value-field' }, control)
   ]);
  }

  function button(label, click, primary = false) {
   return E('button', { type: 'button', class: 'btn' + (primary ? ' cbi-button-apply' : ''), click: click }, label);
  }

  function editor(id, title, supported, submit) {
   const enabled = E('input', { id: id + '-enabled', type: 'checkbox' });
   const ssid = E('input', { id: id + '-ssid', type: 'text', class: 'cbi-input-text', maxlength: 32 });
   const security = E('select', { id: id + '-security', class: 'cbi-input-select' });
   const key = E('input', { id: id + '-key', type: 'password', class: 'cbi-input-text', autocomplete: 'new-password',
    maxlength: id == 'mlo' ? 63 : 64 });
   const hidden = E('input', { id: id + '-hidden', type: 'checkbox' });
   const badge = E('p', { role: 'status' });
   const extra = E('div');
   const save = button(_('Save'), () => submit(form));
   const controls = [enabled, ssid, security, key, hidden];
   let baseline;
   let available = false;
   function values() {
    return JSON.stringify(controls.map(control => control.type == 'checkbox' ? control.checked : control.value));
   }
   const form = {
    enabled, ssid, security, key, hidden, extra, controls,
    dirty: () => baseline !== undefined && baseline !== values(),
    markSaved: () => { key.value = ''; baseline = values(); },
    sync: (data, preserveDraft) => {
     available = !!data.available;
     badge.textContent = data.message;
     key.placeholder = data.has_key ? _('Leave blank to keep the saved password') : '';
     if (preserveDraft) return;
     enabled.checked = !!data.enabled;
     ssid.value = data.ssid || '';
     hidden.checked = !!data.hidden;
     const current = data.encryption || supported[0];
     const options = supported.includes(current) ? supported : [current, ...supported];
     security.replaceChildren(...options.map(value => E('option', { value: value },
      supported.includes(value) ? securityOptions[value] : _('Current setting: ') + value)));
     security.value = current;
     form.markSaved();
    },
    update: () => {
     const locked = busy || !writable || !available;
     for (const control of controls) control.disabled = locked;
     key.disabled = locked || !protectedModes.includes(security.value);
     save.disabled = locked || !form.dirty();
    },
    node: E('section', { class: 'cbi-section' }, [E('h3', {}, title), badge,
     field(_('Enabled'), enabled), field(_('Network name (SSID)'), ssid),
     field(_('Security'), security), field(_('Password'), key),
     field(_('Hide SSID'), hidden), extra,
     E('div', { class: 'cbi-section-actions' }, save)])
   };
   return form;
  }

  function send(operation, form, band, devices = [], modes = {}, exclusive = false) {
   const encryption = form?.security.value || '';
   const password = protectedModes.includes(encryption) ? form.key.value : '';
   return configure(form?.ssid.value || '', encryption, password, devices, modes, !!form?.hidden.checked,
    exclusive, operation, band || '', !!form?.enabled.checked);
  }

  const accessPoints = ['2g', '5g'].map((band, index) => ({ band,
   editor: editor('ap-' + band, ['2.4 GHz', '5 GHz'][index], Object.keys(securityOptions), form =>
    act(() => send('save_ap', form, band), form))
  }));
  const mlo = editor('mlo', _('MediaTek Wi-Fi 7 MLO'), ['sae', 'owe'], saveMlo);
  const exclusive = E('input', { id: 'mlo-exclusive', type: 'checkbox' });
  const radios = [];
  function modeOptions(modes) {
   return [E('option', { value: '' }, _('Select EHT mode')),
    ...(modes || []).map(value => E('option', { value: value }, value))];
  }
  const radioRows = (initial.radios || []).map(radio => {
   const label = bandName(radio.band);
   const choose = E('input', { type: 'checkbox', 'aria-label': label });
   const mode = E('select', { class: 'cbi-input-select', 'aria-label': label + ' ' + _('EHT mode') },
    modeOptions(radio.modes));
   const savedMode = E('td', { class: 'td' });
   const hardwareModes = E('td', { class: 'td' });
   const availability = E('td', { class: 'td' });
   radios.push({ radio, choose, mode, savedMode, hardwareModes, availability });
   mlo.controls.push(choose, mode);
   return E('tr', { class: 'tr' }, [E('td', { class: 'td' }, choose), E('td', { class: 'td' }, label),
    savedMode, hardwareModes, E('td', { class: 'td' }, mode), availability]);
  });
  mlo.controls.push(exclusive);
  const endComparison = button(_('End 5 GHz comparison and keep MLO off'), () => saveMlo(mlo));
  mlo.extra.append(comparisonStatus, endComparison, field(_('Exclusive MLO'), exclusive), coexistStatus,
   E('details', {}, [E('summary', {}, _('MLO radios and channel widths')),
    E('div', { style: 'overflow-x: auto' }, E('table', { class: 'table' }, [E('tr', { class: 'tr table-titles' },
     [_('Select'), _('Band'), _('Saved radio channel / mode'), _('Hardware EHT modes'), _('MLO EHT mode'), _('Availability')]
      .map(header => E('th', { class: 'th' }, header)))].concat(radioRows))), widthHint]));

  function saveMlo(form) {
   const chosen = radios.filter(row => row.choose.checked);
   if (form.enabled.checked && (chosen.length < 2 || chosen.length > 3 ||
       chosen.some(row => !row.radio.eligible || row.radio.phy != chosen[0].radio.phy))) {
    showError(_('Choose two or three available radios on the same wireless chip.'));
    return;
   }
   if (form.enabled.checked && chosen.some(row => !row.mode.value)) {
    showError(_('Choose a supported EHT mode for each selected radio.'));
    return;
   }
   const modes = Object.fromEntries(chosen.filter(row => row.mode.value).map(row => [row.radio.id, row.mode.value]));
   act(() => send('save_mlo', form, '', chosen.map(row => row.radio.id), modes, exclusive.checked), form);
  }

  const compare = button('', () => act(() => send(latest.comparison ? 'restore_mlo' : 'compare_5g')));
  const refreshButton = button(_('Refresh Status'), () => act(() => refresh(), null, 'refresh'));
  const apply = button(_('Apply Wi-Fi'), () => {
   ui.showModal(_('Apply Wi-Fi settings?'), [
    E('p', {}, _('Wi-Fi clients may disconnect briefly when the saved settings are applied.')),
    E('div', { class: 'right' }, [button(_('Cancel'), () => ui.hideModal()), ' ',
     button(_('Apply Wi-Fi'), () => {
      ui.hideModal();
      act(() => send('apply_wifi'), null, 'apply');
     }, true)])
   ]);
  }, true);
  const editors = accessPoints.map(ap => ap.editor).concat(mlo);
  for (const form of editors) {
   for (const control of form.controls) {
    control.addEventListener('input', updateControls);
    control.addEventListener('change', updateControls);
   }
  }

  function sync(next) {
   latest = next;
   for (const { band, editor: ap } of accessPoints) {
    const data = (next.access_points || []).find(point => point.band == band) || {};
    const saved = data.enabled ? _('Saved: enabled.') : _('Saved: off.');
    const live = data.running ? _(' On air.') : _(' Off air.');
    const message = !data.available ? _('This radio is not available here.') : saved + live +
     (data.radio_disabled ? _(' The radio is off.') : '');
    ap.sync({ ...data, message }, ap.dirty());
   }
   const enabled = next.mlo_enabled ?? (next.enabled && !next.comparison);
   const preserveMlo = mlo.dirty();
   for (const row of radios) {
    const current = (next.radios || []).find(radio => radio.id == row.radio.id);
    if (current) {
     if (!preserveMlo && String(current.modes) != String(row.radio.modes)) {
      row.mode.replaceChildren(...modeOptions(current.modes));
     }
     if (!preserveMlo) row.radio = current;
    }
    row.savedMode.textContent = text(current?.channel) + ' / ' + text(current?.htmode);
    row.hardwareModes.textContent = text((current?.hardware_modes || current?.modes || []).join(', ') || null);
    row.availability.textContent = current?.eligible ? _('Available') : _(text(current?.reason));
   }
   if (!preserveMlo) {
    const selected = Array.isArray(next.devices) ? [...next.devices] : String(next.devices || '').split(/\s+/).filter(Boolean);
    const defaults = ['2g', '5g'].map(band => radios.find(row => row.radio.band == band && row.radio.eligible));
    if (!selected.length && !next.configured && defaults.every(Boolean) && defaults[0].radio.phy == defaults[1].radio.phy) {
     selected.push(...defaults.map(row => row.radio.id));
    }
    for (const { radio, choose, mode } of radios) {
     choose.checked = selected.includes(radio.id);
     const choices = radio.modes || [];
     const fallback = radio.default_mode === undefined ? choices[0] : radio.default_mode;
     mode.value = [next.modes?.[radio.id], radio.htmode, fallback]
      .find(value => choices.includes(value)) || '';
    }
    exclusive.checked = next.exclusive !== false;
   }
   const running = !!next.observed?.mld_observed;
   const mloMessage = (enabled ? _('Saved: enabled.') : _('Saved: paused.')) +
    (running ? _(' MLO on air.') : _(' MLO off air.'));
   mlo.sync({ ...next, enabled, available: next.configured || radios.some(row => row.radio.eligible), message: mloMessage }, preserveMlo);
   comparisonStatus.hidden = !(next.comparison || next.comparison_live);
   comparisonStatus.textContent = next.comparison_live ?
    _('The running 5 GHz comparison uses the MLO network name and security settings.') :
    _('The 5 GHz comparison is saved. Save MLO as enabled or restore it below to return to MLO.');
   status.replaceChildren(liveStatus(next));
   updateControls();
  }

  function updateControls() {
   for (const form of editors) form.update();
   for (const row of radios) {
    if (!row.radio.eligible) row.choose.disabled = true;
    if (row.choose.disabled || !row.choose.checked) row.mode.disabled = true;
   }
   widthHint.hidden = !radios.some(({ radio, choose, mode }) => choose.checked && mode.value &&
    Number(mode.value.slice(3)) > Number(String(radio.htmode || '').match(/[0-9]+/)?.[0]));
   widthHint.textContent = _('Before applying a wider mode, verify that the channel supports it in Network > Wireless. Access points on the same radio share its channel width.');
   const dirty = editors.some(form => form.dirty());
   apply.disabled = busy || !writable || dirty;
   applyHint.textContent = dirty ? _('Save your edits before applying Wi-Fi.') :
    _('Saving stores your settings. Apply Wi-Fi when you want to activate them.');
   coexistStatus.textContent = _('Clear Exclusive MLO and save to use MLO alongside the separate 2.4 GHz or 5 GHz networks.');
   compare.disabled = busy || !writable || mlo.dirty() || !(latest.comparison || latest.comparison_available);
   compare.textContent = latest.comparison ? _('Save MLO restoration') :
    _('Save 5 GHz comparison');
   endComparison.hidden = !latest.comparison;
   endComparison.disabled = busy || !writable || mlo.dirty() || !latest.comparison;
   refreshButton.disabled = busy;
  }

  function showError(error) {
   ui.addNotification(null, E('p', {}, _(text(error.message || error))), 'error');
  }

  async function refresh() {
   sync(validateStatus(await getStatus()));
  }

  async function act(request, editor, kind = 'save') {
   if (busy) return;
   busy = true;
   updateControls();
   try {
    const result = await request();
    if (kind == 'refresh') return;
    if (!result?.ok) throw new Error(result?.error || _('Operation failed.'));
    if (editor) editor.markSaved();
    for (const warning of result.warnings || []) ui.addNotification(null, E('p', {}, _(text(warning))));
    if (kind == 'apply') {
     notice.textContent = _('Wi-Fi reload requested. Refresh status after reconnecting.');
     return;
    }
    notice.textContent = _('Settings saved.');
    try { await refresh(); } catch (error) { showError(error); }
   } catch (error) {
    showError(error);
   } finally {
    busy = false;
    updateControls();
   }
  }

  sync(initial);
  return E('div', { class: 'cbi-map' }, [E('h2', {}, pageTitle),
   writable ? '' : E('p', { class: 'alert-message warning' }, _('This login can only view Wi-Fi settings. Sign in with an account that can edit them.')),
   E('div', { style: 'display: grid; grid-template-columns: repeat(auto-fit, minmax(min(100%, 22rem), 1fr)); gap: 1rem' },
    accessPoints.map(ap => ap.editor.node)), mlo.node,
   E('div', { class: 'cbi-page-actions' }, [apply, ' ', refreshButton]), applyHint, notice,
   E('details', { class: 'cbi-section' }, [E('summary', {}, _('Diagnostics and live status')),
    E('p', {}, _('The 5 GHz comparison keeps the MLO network name and security and uses its 5 GHz radio settings.')),
    compare, status])]);
 },
 handleSave: null, handleSaveApply: null, handleReset: null
});
