'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const source = fs.readFileSync(path.join(__dirname, '../custom_files/www/luci-static/resources/view/usbmode/index.js'), 'utf8');

function setup(options = {}, refusal = null) {
	const calls = [], errors = [];
	const rpc = { declare(spec) {
		return (...args) => {
			calls.push([spec.method, ...args]);
			return Promise.resolve(spec.method === 'set_ocp' && refusal ? { result: false, error: refusal } :
				{ result: true, pending: spec.method === 'set_mode' });
		};
	} };
	const ui = { addNotification(_, view) { errors.push(view); } };
	const view = new Function('view', 'rpc', 'ui', 'E', '_', source)({ extend: x => x }, rpc, ui,
		(_, __, text) => text, text => text);
	const state = { mode: { value: 'host' }, net: { value: 'rndis' }, ocp: { checked: false }, btn: {},
		current: { supported: true, combined_apply: true, ocp_present: true, autorecover: '1', ...options },
		update(next) { this.current = next; } };
	return { calls, errors, apply: view.apply.bind(state), state };
}

async function test() {
	const combined = setup();
	await combined.apply();
	assert.deepEqual(combined.calls, [['set_mode', 'host', 'rndis', '0']]);
	assert.equal(combined.state.current.operation.state, 'running');
	assert(combined.state.btn.disabled);

	const unavailable = setup({ ocp_present: false });
	await unavailable.apply();
	assert.deepEqual(unavailable.calls, [['set_mode', 'host', 'rndis', '']]);

	const legacy = setup({ combined_apply: false });
	await legacy.apply();
	assert.deepEqual(legacy.calls, [['set_ocp', '0'], ['set_mode', 'host', 'rndis']]);

	const refused = setup({ combined_apply: false }, 'OCP write failed');
	await refused.apply();
	assert.deepEqual(refused.calls, [['set_ocp', '0']]);
	assert.deepEqual(refused.errors, ['OCP write failed']);

	const unsafe = setup({ combined_apply: false, role: 'device', udc_state: 'configured' });
	await unsafe.apply();
	assert.deepEqual(unsafe.calls, []);
	assert.equal(unsafe.errors.length, 1);
	console.log('USB combined and legacy LuCI request paths passed');
}

test().catch(error => { console.error(error); process.exitCode = 1; });
