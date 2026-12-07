#!/usr/bin/ucode
'use strict';

import { cursor } from 'uci';
import { connect } from 'ubus';
import { popen, readfile } from 'fs';

const table = 'luci-qos';
const config = 'luci-clients';

function validMac(mac) {
	return match(mac, /^([0-9a-f]{2}:){5}[0-9a-f]{2}$/);
}

function validIpv4(ip) {
	if (!match(ip, /^[0-9]{1,3}(\.[0-9]{1,3}){3}$/)) return false;
	for (let part in split(ip, '.'))
		if (+part > 255) return false;
	return true;
}

function leaseOwners(contents, now) {
	const owners = {};
	for (let line in split(contents || '', '\n')) {
		const fields = split(trim(line), /[[:space:]]+/);
		if (length(fields) < 3 || !match(fields[0], /^[0-9]+$/)) continue;
		const expires = +fields[0], mac = lc(fields[1]), ip = fields[2];
		if ((expires == 0 || expires > now) && validMac(mac) && validIpv4(ip))
			owners[ip] = mac;
	}
	return owners;
}

function build(lan, blocked, leases, neighbors) {
	if (!length(keys(blocked))) return `destroy table inet ${table}\n`;
	const ipv4 = {}, ipv6 = {};
	for (let ip, mac in leases)
		if (blocked[mac]) ipv4[ip] = true;

	for (let n in neighbors) {
		if (type(n) != 'object' || type(n.dst) != 'string' || type(n.lladdr) != 'string') continue;
		const ip = n.dst, mac = lc(n.lladdr);
		if (!blocked[mac] || (n.state && ('FAILED' in n.state || 'INCOMPLETE' in n.state))) continue;
		if (validIpv4(ip)) {
			// A current lease overrides a stale neighbor entry after the address is reassigned.
			if (!(ip in leases)) ipv4[ip] = true;
		}
		else if (match(ip, /^[0-9a-fA-F:]{2,39}$/) && index(ip, ':') >= 0) {
			ipv6[ip] = true;
		}
	}

	let rules = `destroy table inet ${table}
table inet ${table} {
	chain block {
		type filter hook forward priority -10; policy accept;
`;
	for (let mac in sort(keys(blocked)))
		rules += `		iifname "${lan}" ether saddr ${mac} drop\n`;
	for (let ip in sort(keys(ipv4)))
		rules += `		oifname "${lan}" ip daddr ${ip} drop\n`;
	for (let ip in sort(keys(ipv6)))
		rules += `		oifname "${lan}" ip6 daddr ${ip} drop\n`;
	return rules + '\t}\n}\n';
}

function readCommand(cmd) {
	const handle = popen(cmd + ' 2>/dev/null', 'r');
	if (!handle) return null;
	const data = handle.read('all');
	return handle.close() == 0 ? data : null;
}

const c = cursor();
if (!c.load(config)) exit(1);
const blocked = {};
c.foreach(config, 'client', (item) => {
	const mac = lc(item.mac ?? '');
	if (validMac(mac)) blocked[mac] = true;
});
const hasPolicy = length(keys(blocked)) > 0;
const current = readCommand('/usr/sbin/nft list table inet ' + table);
if (!hasPolicy && ARGV[0] == '--refresh' && current == null) exit(0);

let lan = '', neighbors = [];
if (hasPolicy) {
	const bus = connect();
	const state = bus ? bus.call('network.interface.lan', 'status', {}) : null;
	lan = state?.l3_device || c.get('network', 'lan', 'device') || c.get('network', 'lan', 'ifname') || 'br-lan';
	if (!match(lan, /^[A-Za-z0-9_.-]{1,15}$/)) exit(1);
	const data = readCommand('ip -j neigh show dev ' + lan);
	if (data == null) exit(1);
	try { neighbors = json(data); }
	catch (e) { exit(1); }
	if (type(neighbors) != 'array') exit(1);
}
const rules = build(lan, blocked, leaseOwners(readfile('/tmp/dhcp.leases'), time()), neighbors);
const saved = '/var/run/air6-client-policy.nft';
if (hasPolicy && ARGV[0] == '--refresh' && current != null && readfile(saved) == rules) exit(0);

const apply = popen('/usr/sbin/nft -f -', 'w');
if (!apply) exit(1);
const written = apply.write(rules);
const status = apply.close();
if (status != 0 || written != length(rules)) exit(1);
writefile(saved, rules);
