'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

function loadView(file, responses) {
	const notifications = [];
	const source = fs.readFileSync(path.join(__dirname, '../custom_files/www/luci-static/resources/view/air6', file), 'utf8');
	function element(tag, attrs = {}, children) {
		if (children === undefined && (Array.isArray(attrs) || typeof attrs === 'string')) {
			children = attrs;
			attrs = {};
		}
		const el = { tag, attrs, children: [].concat(children ?? []), value: attrs.value || '',
			appendChild(child) { this.children.push(child); },
			removeChild(child) { this.children.splice(this.children.indexOf(child), 1); } };
		Object.defineProperty(el, 'firstChild', { get() { return this.children[0]; } });
		return el;
	}
	const view = new Function('view', 'rpc', 'ui', 'E', '_', 'L', source)(
		{ extend: value => value }, { declare: opts => async (...args) => responses[opts.method](...args) },
		{ createHandlerFn: (_, fn) => fn, addNotification: (_, element) => notifications.push(element) },
		element, value => value, { url: value => value });
	return { view, notifications };
}

function find(node, predicate) {
	return predicate(node) ? node : (node.children || []).map(child => find(child, predicate)).find(Boolean);
}

async function run() {
	const power = loadView('wifipower.js', { set: () => ({ ok: false, error: 'busy' }) });
	const powerPage = power.view.render({ level: 3, radios: [] });
	await find(powerPage, el => el.tag === 'button' && el.children[0] === 'lv0').attrs.click();
	assert(find(powerPage, el => el.textContent === 'Saved level: lv3'));
	assert.equal(power.notifications[0].children[0], 'busy');
	const radiosPage = power.view.render({ level: 3, radios: [
		{ radio: 'active', band: '5g', online: true, reported_dbm: 16, ceiling_dbm: 22, shared_phy: true },
		{ radio: 'idle', band: '6g', online: false },
		{ radio: 'off', band: '2g', online: false, disabled: true }
	] });
	const radioRow = band => find(radiosPage, el => el.tag === 'tr' && el.children[0]?.children[0] === band);
	assert.equal(radioRow('5 GHz').children[1].children[0], '16 dBm');
	assert.equal(radioRow('6 GHz').children[1].children[0], 'No active link');
	assert.equal(radioRow('2.4 GHz').children[1].children[0], 'Disabled');

	const initial = { enabled: true, folders: [], current: 'boot-current' };
	const log = loadView('logcontrol.js', {
		control: action => { assert.equal(action, 'snapshot'); return { result: true }; },
		status: () => ({ ...initial, folders: [{ name: initial.current, modified: 1 }] })
	});
	const logPage = log.view.render(initial);
	await find(logPage, el => el.tag === 'button' && el.children[0] === 'Save Now').attrs.click();
	const bootSelect = find(logPage, el => el.tag === 'select');
	assert.equal(bootSelect.value, initial.current);
	assert.equal(bootSelect.children[0].children[0], 'Current Boot');
	console.log('Wi-Fi preference and log snapshot views passed');
}

run().catch(error => { console.error(error); process.exitCode = 1; });
