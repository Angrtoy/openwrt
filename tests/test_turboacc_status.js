'use strict';

const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const { execFileSync } = require('node:child_process');

async function run() {
	const source = fs.readFileSync(path.join(__dirname,
		'../custom_files/www/luci-static/resources/view/turboacc/status.js'), 'utf8');
	const display = [];
	let rules = '';
	let loaded = 'hwnat 16384 0 - Live 0x00000000\n';
	const stat = {
		exec: async (cmd, args) => {
			assert.equal(cmd, '/bin/sh');
			const fixture = 'nft() { printf "%s\\n" "$RULES"; }\n';
			const captureOnly = args[1].split('\nfor i in air6-mld')[0];
			return { code: 0, stdout: execFileSync(cmd, ['-c', fixture + captureOnly], {
				env: { ...process.env, RULES: rules }, encoding: 'utf8'
			}) + 'wed=N\nmld=air6-mld\nirq=MED_RX_IRQ: CPU 3\n' };
		},
		read: async name => name === '/proc/modules' ? loaded : null
	};
	class MapView {
		constructor() { this.sections = []; }
		section() {
			const section = { option: () => ({ value() {} }) };
			this.sections.push(section);
			return section;
		}
		render() { return this.sections[0].render(); }
	}
	const view = new Function('view', 'form', 'fs', 'uci', 'L', 'E', '_', source)(
		{ extend: value => value }, { Map: MapView }, stat, { load: async () => {} },
		{ resolveDefault: (promise, fallback) => promise.catch(() => fallback) },
		(tag, attrs, contents) => {
			display.push(...[].concat(contents).filter(value => typeof value === 'string'));
		},
		value => value
	);

	rules = 'table inet fw4 {\n chain forward {\n  accept comment "fullcone flow add @wrong"\n }\n}';
	view.render(await view.load());
	assert(display.includes('Module loaded'));
	assert(display.includes('No forwarding flowtable configured'));
	assert(display.includes('No rules installed'));
	assert(display.includes('WED driver option disabled'));
	assert(display.includes('MED_RX_IRQ: CPU 3'));

	display.length = 0;
	loaded = null;
	rules = 'table inet fw4 {\n flowtable other {\n flags offload;\n }\n flowtable ft {\n }\n' +
		' chain forward {\n flow add @ft\n meta l4proto udp fullcone\n }\n}';
	view.render(await view.load());
	assert(display.includes('Software flowtable installed'));
	assert(display.includes('Rules installed'));
	assert(!display.includes('Module not loaded'));

	display.length = 0;
	rules = rules.replace('flow add @ft', 'flow add @other');
	view.render(await view.load());
	assert(display.includes('Hardware requested by installed flowtable'));
	console.log('TurboACC distinguishes loaded modules, installed flow rules and WED state');
}

run().catch(error => { console.error(error); process.exitCode = 1; });
