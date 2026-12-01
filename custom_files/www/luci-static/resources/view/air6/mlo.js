'use strict';
'require view';
'require rpc';
'require ui';

const getStatus = rpc.declare({ object: 'luci.air6mlo', method: 'status', expect: {} });
const configure = rpc.declare({ object: 'luci.air6mlo', method: 'configure',
 params: ['ssid', 'encryption', 'key', 'devices', 'modes', 'hidden', 'exclusive'], expect: {} });
const disableMlo = rpc.declare({ object: 'luci.air6mlo', method: 'disable', expect: {} });
const text = value => value == null ? '—' : String(value);
const flag = value => value ? '' : null;

function table(headers, rows) {
 return E('table', { class: 'table' }, [
  E('tr', { class: 'tr table-titles' }, headers.map(h => E('th', { class: 'th' }, h)))
 ].concat(rows.map(row => E('tr', { class: 'tr' }, row.map(v =>
  E('td', { class: 'td' }, text(v)))))));
}

function liveStatus(s) {
 const observed = s.observed || {}, host = s.hostapd || {}, links = host.links || {};
 const kernelLinks = observed.links || [], peers = observed.peers || [];
 const result = [
  E('h3', {}, _('Runtime Status')),
  E('p', {}, _('Config: ') + (s.enabled ? _('Enabled') : s.configured ? _('Saved (not enabled)') : _('Disabled')) +
   _('; Kernel MLD interface: ') + (observed.mld_observed ? _('Observed') : _('Not observed yet'))),
  E('p', {}, _('MLD Address: ') + text(observed.address || host.macaddr) + '; wiphy: ' + text(host.wiphy)),
  E('p', {}, _('Configuration and link readiness do not guarantee a client is using multi-link. Links and clients below reflect live hostapd and kernel state.'))
 ];
 if (Object.keys(links).length)
  result.push(E('h4', {}, _('hostapd Links')), table([_('Link'), 'Radio', _('Link Address'), _('Status')],
   Object.keys(links).map(id => [id, links[id].radio, links[id].macaddr,
    links[id].pending ? _('Applying') : links[id].running ? _('Ready') : _('Not Ready')])));
 if (kernelLinks.length)
  result.push(E('h4', {}, _('Kernel Links')), table([_('Link'), _('Address'), _('Channel / MHz'), _('Width MHz'), _('Power dBm')],
   kernelLinks.map(l => [l.id, l.address, text(l.channel) + ' / ' + text(l.frequency), l.width, l.txpower])));
 if (!kernelLinks.length) result.push(E('p', {}, _('No kernel multi-link state yet; refresh after applying.')));
 result.push(E('h4', {}, _('Associated Clients')));
 if (!peers.length) result.push(E('p', {}, _('No associated clients observed.')));
 for (const peer of peers) {
  result.push(E('p', {}, text(peer.address) + ' — ' +
   (peer.mlo ? _('Kernel reports MLO client, ') + (peer.links || []).length + _(' links') : _('Regular client')) +
   (peer.authorized === true ? _(', authorized') : peer.authorized === false ? _(', unauthorized') : '')));
  if ((peer.links || []).length)
   result.push(table([_('Link'), _('Address'), _('Signal dBm'), _('RX / TX Bytes'), _('RX / TX Bitrate')],
    peer.links.map(l => [l.id, l.address, l.signal,
     text(l.rx_bytes) + ' / ' + text(l.tx_bytes),
     text(l.rx_bitrate) + ' / ' + text(l.tx_bitrate)])));
 }
 return E('div', {}, result);
}

return view.extend({
 load: () => getStatus(),
 render: function(s) {
  if (s.ok === false) return E('div', {}, [E('h2', {}, _('Wi-Fi 7 MLO')), E('p', {}, text(s.error))]);
  const writable = L.hasViewPermission();
  const ssid = E('input', { type: 'text', class: 'cbi-input-text', maxlength: 32, value: s.ssid || '', disabled: flag(!writable) });
  const security = E('select', { class: 'cbi-input-select', disabled: flag(!writable) }, [
   E('option', { value: 'sae', selected: flag(s.encryption != 'owe') }, _('WPA3-SAE (Password)')),
   E('option', { value: 'owe', selected: flag(s.encryption == 'owe') }, _('OWE (Encrypted Open)'))
  ]);
  const key = E('input', { type: 'password', class: 'cbi-input-text', autocomplete: 'new-password', maxlength: 63,
   placeholder: s.has_key ? _('Leave blank to keep current password') : _('8-63 byte password'), disabled: flag(!writable || s.encryption == 'owe') });
  security.addEventListener('change', () => { key.disabled = !writable || security.value == 'owe'; });
  const hidden = E('input', { type: 'checkbox', checked: flag(s.hidden), disabled: flag(!writable) });
  const exclusive = E('input', { type: 'checkbox', checked: flag(s.exclusive !== false), disabled: flag(!writable) });
  const radios = [];
  const radioRows = (s.radios || []).map(r => {
   const selected = Array.isArray(s.devices) ? s.devices.indexOf(r.id) >= 0 : s.devices == r.id;
   const choose = E('input', { type: 'checkbox', checked: flag(selected), disabled: flag(!writable || !r.eligible) });
   const available = r.modes || [];
   const initial = available.indexOf(r.htmode) >= 0 ? r.htmode : available.indexOf('EHT80') >= 0 ? 'EHT80' : available[0];
   const mode = E('select', { class: 'cbi-input-select', disabled: flag(!writable || !r.eligible) },
    available.map(m => E('option', { value: m, selected: flag(m == initial) }, m)));
   radios.push({ data: r, choose: choose, mode: mode });
   return E('tr', { class: 'tr' }, [E('td', { class: 'td' }, choose),
    E('td', { class: 'td' }, text(r.id) + ' / ' + text(r.band)),
    E('td', { class: 'td' }, text(r.phy) + ' / radio ' + text(r.radio)),
    E('td', { class: 'td' }, mode),
    E('td', { class: 'td' }, r.eligible ? _('Eligible') : text(r.reason))]);
  });
  const status = E('div', {}, liveStatus(s));
  const notice = E('p', { role: 'status' });
  const buttons = [];
  function showError(e) { ui.addNotification(null, E('p', {}, text(e)), 'error'); }
  function refresh() {
   return getStatus().then(next => {
    if (next.ok === false) throw new Error(next.error || _('Failed to read status'));
    status.replaceChildren(liveStatus(next));
    key.placeholder = next.has_key ? _('Leave blank to keep current password') : _('8-63 byte password');
   });
  }
  function action(fn) {
   buttons.forEach(b => { b.disabled = true; });
   return fn().then(r => {
    if (!r.ok) throw new Error(r.error || _('Operation failed'));
    key.value = '';
    notice.textContent = r.reloading ? _('Settings saved and Wi-Fi is reloading; click \'Refresh Status\' once reconnected.') : _('Operation completed.');
    for (const warning of r.warnings || []) ui.addNotification(null, E('p', {}, text(warning)));
    return refresh();
   }).catch(e => showError(e.message || e)).finally(() => {
    buttons.forEach(b => { b.disabled = b.dataset.write == '1' && !writable; });
   });
  }
  const save = E('button', { class: 'btn cbi-button-apply', 'data-write': '1', disabled: flag(!writable), click: () => {
   const chosen = radios.filter(r => r.choose.checked);
   if (chosen.length < 2 || chosen.length > 3) { showError(_('Please select two or three native radios.')); return; }
   if (chosen.some(r => !r.data.eligible || r.data.phy != chosen[0].data.phy)) { showError(_('Selected radios must support EHT and belong to the same wiphy.')); return; }
   const modes = {}; chosen.forEach(r => { modes[r.data.id] = r.mode.value; });
   action(() => configure(ssid.value, security.value, security.value == 'sae' ? key.value : '',
    chosen.map(r => r.data.id), modes, hidden.checked, exclusive.checked));
  } }, _('Enable & Save'));
  const off = E('button', { class: 'btn cbi-button-negative', 'data-write': '1', disabled: flag(!writable),
   click: () => action(() => disableMlo()) }, _('Disable & Restore'));
  const update = E('button', { class: 'btn', click: () => {
   update.disabled = true; refresh().catch(e => showError(e.message || e)).finally(() => { update.disabled = false; });
  } }, _('Refresh Status'));
  buttons.push(save, off, update);
  function field(label, control) {
   return E('div', { class: 'cbi-value' }, [E('label', { class: 'cbi-value-title' }, label), E('div', { class: 'cbi-value-field' }, control)]);
  }
  return E('div', {}, [E('h2', {}, _('Wi-Fi 7 MLO')),
   E('p', {}, _('Combine two or three radios on the same wireless chip into a single Wi-Fi 7 MLD (shared SSID & security). Note: Wireless Overview groups multi-band MLO under the first radio; check \'Kernel Links\' below for actual multi-band operation.')),
   field('SSID', ssid), field(_('Security'), security), field(_('Password'), key), field(_('Hide SSID'), hidden),
   field(_('Exclusive Mode (Disable Other APs)'), E('span', {}, [exclusive, ' ', E('span', { class: 'cbi-value-description' }, _('Automatically disables other regular APs and cleans duplicate MLDs when enabling MLO, and restores original Wi-Fi when disabling.'))])),
   E('h3', {}, _('Participating Links')),
   E('table', { class: 'table' }, [E('tr', { class: 'tr table-titles' }, [_('Select'), _('Radio / Band'), _('Native Mapping'), _('EHT Mode'), _('Capability')].map(h => E('th', { class: 'th' }, h)))].concat(radioRows)),
   (s.radios || []).length ? '' : E('p', {}, _('No native radios found yet; verify the wireless driver is loaded.')),
   E('p', {}, _('Disabling removes the MLD created here and restores original regular APs and radio channel widths; changes made on other pages afterward are preserved.')),
   E('div', { class: 'cbi-page-actions' }, [save, ' ', off, ' ', update]), notice, status]);
 },
 handleSave: null, handleSaveApply: null, handleReset: null
});
