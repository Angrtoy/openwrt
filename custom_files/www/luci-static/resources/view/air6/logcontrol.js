'use strict';
'require view'; 'require rpc'; 'require ui';

var status = rpc.declare({ object: 'luci.air6logs', method: 'status' }),
    control = rpc.declare({ object: 'luci.air6logs', method: 'control', params: [ 'action' ] }),
    read = rpc.declare({ object: 'luci.air6logs', method: 'read', params: [ 'boot', 'kind' ] });

return view.extend({
	load: function() { return status(); },
	render: function(initial) {
		var info = E('p'), on = E('input', { type: 'checkbox' }), boot = E('select'),
		    kind = E('select', {}, [ E('option', { value: 'system' }, _('System Log')),
		        E('option', { value: 'kernel' }, _('Kernel Log')) ]),
		    text = E('textarea', { readonly: 'readonly', rows: 22,
		        style: 'width:100%;font-family:monospace;white-space:pre;' });

		function update(data) {
			var selected = boot.value, folders = data.folders || [];
			info.textContent = _('Auto-save on boot: ') + (data.enabled ? _('Enabled') : _('Disabled')) +
				_('; available records: ') + folders.length;
			on.checked = !!data.enabled;
			while (boot.firstChild) boot.removeChild(boot.firstChild);
			folders.slice().sort(function(a, b) {
				return b.modified - a.modified;
			}).forEach(function(item) {
				boot.appendChild(E('option', { value: item.name }, item.name === data.current ?
					_('Current Boot') : new Date(item.modified * 1000).toLocaleString()));
			});
			if (folders.some(function(item) { return item.name === selected; }))
				boot.value = selected;
			else if (folders.some(function(item) { return item.name === data.current; }))
				boot.value = data.current;
		}

		function failure(error) { ui.addNotification(null, E('p', {}, error.message), 'error'); }
		function action(name) {
			return control(name).then(function(result) {
				return status().then(function(data) {
					update(data);
					if (!result.result) throw Error(result.error || _('Log operation incomplete'));
					ui.addNotification(null, E('p', {}, _('Done')));
				});
			}).catch(failure);
		}

		update(initial);
		return E('div', { class: 'cbi-map' }, [
			E('h2', {}, _('Log Control')),
			E('p', {}, _('Current boot logs are kept in RAM. Save Now refreshes the snapshot.')),
			info,
			E('div', { class: 'cbi-section' }, [
				E('label', {}, [ on, _(' Auto-save on boot') ]),
				E('button', { class: 'btn cbi-button', click: ui.createHandlerFn(this, function() {
					return action(on.checked ? 'enable' : 'disable');
				}) }, _('Apply')),
				E('button', { class: 'btn cbi-button', click: ui.createHandlerFn(this, function() {
					return action('snapshot');
				}) }, _('Save Now'))
			]),
			E('div', { class: 'cbi-section' }, [ boot, kind,
				E('button', { class: 'btn cbi-button', click: ui.createHandlerFn(this, function() {
					return read(boot.value, kind.value).then(function(result) {
						if (result.error) throw Error(result.error);
						text.value = result.text || '';
					}).catch(failure);
				}) }, _('Read Log')),
				E('button', { class: 'btn cbi-button', click: function() {
					var url = URL.createObjectURL(new Blob([ text.value ], { type: 'text/plain;charset=utf-8' })),
					    link = E('a', { href: url, download: boot.value + '-' + kind.value + '.txt' });
					link.click();
					setTimeout(function() { URL.revokeObjectURL(url); }, 1000);
				} }, _('Download Log')), text
			]),
			E('p', {}, [ E('a', { href: L.url('admin/status/logs/syslog') }, _('Live System Log')), ' · ',
				E('a', { href: L.url('admin/status/logs/dmesg') }, _('Live Kernel Log')) ])
		]);
	},
	handleSave: null, handleSaveApply: null, handleReset: null
});
