'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');

const source = fs.readFileSync('custom_files/www/luci-static/resources/view/status/include/15_qwrt_modem.js', 'utf8');
const posts = [];
const context = {
	baseclass: { extend: value => value },
	view: { extend: value => value },
	dom: { content: (node, children) => { node.children = children; } },
	E: (tag, attrs, content) => {
		const props = attrs && typeof attrs === 'object' ? attrs : {};
		const children = typeof attrs === 'string' ? attrs : content;
		const selected = tag === 'select' && children?.find(child => child.props.selected != null);
		return {
			tag, props, children, value: props.value ?? selected?.props?.value ?? '', checked: props.checked != null,
			classList: { add() {}, remove() {} },
			appendChild(child) { this.children = [].concat(this.children ?? [], child); }
		};
	},
	L: { url: path => path },
	request: {
		get: async () => ({ ok: false, json: () => ({ ok: false, error: 'Sign in again' }) }),
		post: async (_, body) => {
			posts.push(JSON.parse(body));
			return { ok: true, json: () => ({ ok: true }) };
		}
	},
	rpc: { getSessionID: () => '' },
	poll: { add() {} },
	ui: { createHandlerFn: (_, handler) => handler, addNotification() {} },
	_: value => value
};
const view = vm.runInNewContext('(() => {' + source + '})()', context);
const lockSource = fs.readFileSync('custom_files/www/luci-static/resources/view/air6_modem/lock.js', 'utf8');
const lockView = vm.runInNewContext('(() => {' + lockSource + '})()', context);
const overviewSource = fs.readFileSync('custom_files/www/luci-static/resources/view/air6_modem/overview.js', 'utf8');
const overview = vm.runInNewContext('(() => {' + overviewSource + '})()', context);

function textOf(node) {
	if (typeof node === 'string') return node;
	if (node == null) return '';
	if (Array.isArray(node)) return node.map(textOf).join(' ');
	return textOf(node.children);
}

function nodesOf(node, tag) {
	if (node == null || typeof node === 'string') return [];
	if (Array.isArray(node)) return node.flatMap(child => nodesOf(child, tag));
	return (node.tag === tag ? [node] : []).concat(nodesOf(node.children, tag));
}

const primary = { role: 'PCC', band: 'n41', bwMhz: 100, arfcn: 504990, pci: 198, active: true };
const secondary = { role: 'SCC1', band: 'n41', bwMhz: 60, arfcn: 533070, pci: 198, active: false, sccState: 1 };
const sample = { modem: { registered: true, badge: '5G SA', carriers: [primary, secondary], caTotalBwMhz: 100 } };
assert.match(textOf(view.render(sample)), /5G SA/);
assert.doesNotMatch(textOf(view.render(sample)), /2CC CA/);

secondary.active = true;
secondary.sccState = 2;
sample.modem.caTotalBwMhz = 160;
assert.match(textOf(view.render(sample)), /2CC CA · 160 MHz/);
assert.doesNotMatch(textOf(view.render(sample)), /CA-232|CA-218/);

sample.modem.modemInitializing = true;
assert.doesNotMatch(textOf(view.render(sample)), /2CC CA/);
sample.modem.modemInitializing = false;
Object.assign(sample.modem, { telemetryStale: true, sampleAgeSeconds: 45, rsrp: -70, rsrq: -12, sinr: 7 });
const stale = textOf(view.render(sample));
assert.match(stale, /Modem sample age · 45 s/);
assert.match(stale, /RSRP -- .*SINR -- .*RSRQ --/);
assert.doesNotMatch(stale, /2CC CA|504990|-70 dBm/);
const unknownState = { modem: { telemetryStale: true, operator: 'Older operator', drdiSet: 8, dlMbps: 2500, ulMbps: 1 }, system: {} };
for (const rendered of [view.render(unknownState), overview.render(unknownState)]) {
	assert.doesNotMatch(textOf(rendered), /Older operator|2500 Mbps|DRDI Set 8|Slot B|MSS 1360/);
}
const lte = textOf(overview.render({ modem: { registered: true, badge: '4G LTE', radioTech: 7, drdiSet: 0, rateKnown: true, dlMbps: 0 } }));
assert.match(lte, /LTE secondary carrier status unavailable/);
assert.match(lte, /DRDI Set 0/);
assert.match(lte, /0 Mbps/);

(async () => {
	assert.match(textOf(view.render(await view.load())), /Sign in again/);
	const unknownLock = textOf(lockView.render(await lockView.load()));
	assert.match(unknownLock, /Sign in again/);
	assert.doesNotMatch(unknownLock, /Free selection mode/);
	assert.match(unknownLock, /Band capabilities or the current mask could not be read/);
	const lock = lockView.render([
		{ modem: { cellLockKnown: true } },
		{ scan: { cells: [
			{ act: 7, band: 'B3', arfcn: 1600, pci: 2, source: 'live' },
			{ act: 11, band: 'n41', arfcn: 504990, pci: 198, source: 'cached' }
		] } }
	]);
	const buttons = nodesOf(lock, 'button');
	const fill = buttons.filter(node => textOf(node) === 'Fill ARFCN');
	assert.equal(fill[0].props.disabled, null);
	assert.equal(fill[1].props.disabled, '');
	assert.match(textOf(lock), /Earlier scan/);
	fill[0].props.click();
	await buttons.find(node => textOf(node) === 'Apply ARFCN / Cell Lock').props.click();
	assert.equal(posts.at(-1).act, 7);
	assert.equal(posts.at(-1).arfcn, '1600');
	assert.equal(posts.at(-1).pci, '');
	const mobile = overview.render({ modem: { apn: 'operator.apn', configuredApn: '', apnPinned: false, dataRoaming: true } });
	const roam = nodesOf(mobile, 'input').find(node => node.props.type === 'checkbox');
	const apn = nodesOf(mobile, 'input').find(node => /Leave blank for auto/.test(node.props.placeholder || ''));
	const save = nodesOf(mobile, 'button').find(node => textOf(node) === 'Save APN & Roaming');
	assert.equal(apn.value, '');
	roam.checked = false;
	await save.props.click();
	assert.deepEqual(posts.at(-1), { action: 'set_mobile', subAction: 'roaming', dataRoaming: false });
	apn.value = 'manual.apn';
	await save.props.click();
	assert.equal(posts.at(-1).subAction, 'apn');
	assert.equal(posts.at(-1).apn, 'manual.apn');
	assert.equal(posts.at(-1).dataRoaming, undefined);
	console.log('Air6 dashboard and band lock status fixtures passed');
})().catch(error => {
	console.error(error);
	process.exitCode = 1;
});
