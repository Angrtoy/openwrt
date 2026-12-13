const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');

const source = fs.readFileSync(path.join(__dirname, '../custom_files/usr/share/ucode/air6/mlo.uc'), 'utf8');

function section(start, end) {
    const a = source.indexOf(start);
    const b = source.indexOf(end, a);
    assert(a >= 0 && b > a, start);
    return source.slice(a, b);
}

// Adapt only ucode's key/value and value-only loop syntax for the local UCI mock.
const helpers = section(' function restore_ifaces(', ' function observe(').replace(
    'for(let name,rec in saved_if)', 'for(const [name,rec] of Object.entries(saved_if))'
);
const configureIfaces = section('  const legacy=c.get(', '  if(stage && !paused && !exclusive &&').replace(
    'for(let name in other_aps)', 'for(const name of other_aps)'
);
const create = new Function('c', 'push', [
    "const SECTION = 'air6_mlo', LEGACY_MLD = 'mld_ap0', LEGACY_IFNAME = 'ap-mld0';",
    'function type(value) { return typeof value; }',
    helpers,
    'return { configure(exclusive, saved_if) { const warnings = [], paused = false;',
    configureIfaces,
    'return saved_if; }, restore_ifaces };',
].join('\n'));

function fixture(legacyDisabled) {
    const ap = (name, options) => ({ '.name': name, '.type': 'wifi-iface', mode: 'ap', ...options });
    const wireless = {
        mld_ap0: ap('mld_ap0', { ifname: 'ap-mld0', ssid: 'Legacy fixture', disabled: legacyDisabled }),
        normal: ap('normal', { disabled: '0' }),
    };
    const c = {
        get: (_, name, opt) => wireless[name]?.[opt ?? '.type'],
        set: (_, name, opt, value) => { wireless[name][opt] = value; },
        delete: (_, name, opt) => { assert(opt, 'The existing AP must not be deleted'); delete wireless[name][opt]; },
        foreach: (_, kind, callback) => Object.values(wireless).filter(row => row['.type'] === kind).forEach(callback),
    };
    return { wireless, actions: create(c, (arr, value) => arr.push(value)) };
}

for (const initial of [undefined, '0', '1']) {
    const { wireless, actions } = fixture(initial);
    let saved = actions.configure(true, {});
    assert.equal(wireless.mld_ap0.disabled, '1');
    assert.equal(wireless.mld_ap0.ssid, 'Legacy fixture');
    assert.equal(wireless.normal.disabled, '1');

    saved = actions.configure(false, saved);
    assert.equal(wireless.normal.disabled, '0');
    assert.equal(wireless.mld_ap0.disabled, '1');

    saved = actions.configure(false, saved);
    actions.restore_ifaces(saved, []);
    assert.equal(wireless.mld_ap0.disabled, initial);
    assert.equal(wireless.mld_ap0.ssid, 'Legacy fixture');
}
console.log('MLO legacy AP restore fixtures passed');

const viewSource = fs.readFileSync(path.join(__dirname, '../custom_files/www/luci-static/resources/view/air6/mlo.js'), 'utf8');
const liveSource = viewSource.slice(viewSource.indexOf('function bandName('), viewSource.indexOf('return view.extend('));
const renderLive = new Function('E', '_', 'text', 'table', liveSource + '\nreturn liveStatus;')(
    (tag, props, content) => content, value => value, value => value ?? '—', (headers, rows) => ({ headers, rows })
);
const peer = { address: '02:00:00:00:00:01', mlo: false, links: [] };
const paragraph = observed => renderLive({ observed: { ...observed, peers: [peer] } })
    .find(message => typeof message === 'string' && message.startsWith(peer.address));
assert(paragraph({ mld_observed: true }).includes('Client link mode unconfirmed'));
assert(paragraph({ single: { channel: 149, frequency: 5745, width: 80 } }).includes('Single-link client'));
peer.mlo = true;
peer.links = [{ id: 0, band: '2g', channel: 6, ap_width: 20 },
    { id: 1, band: '5g', channel: 149, ap_width: 80, tx_bitrate: '1200.9 MBit/s' }];
peer.tx_bitrate = '6.0 MBit/s';
assert(paragraph({ mld_observed: true }).includes('Kernel reports MLO client, 2 links'));
const detail = renderLive({ observed: { mld_observed: true, peers: [peer] } });
assert(detail.includes('Station RX / TX PHY rate · — / 6.0 MBit/s'));
const linkTable = detail.find(row => row?.headers?.includes('AP Width MHz'));
assert.deepEqual(linkTable.rows[1], [1, undefined, '5 GHz', 149, 80, undefined, '— / —', '— / 1200.9 MBit/s']);
assert.equal(renderLive({ observed: { peers: [{ ...peer, associated: false }] } }).includes('No associated clients observed.'), true);
console.log('MLO client status distinguishes observed single-link and missing link evidence');

const loadView = new Function('_', 'view', 'rpc', 'L', viewSource);
async function permissionFixture(status, grant, routeWritable) {
    const rpc = { declare(options) {
        assert.equal(options.reject, true, 'RPC errors must reach the view');
        return async (...args) => {
            if (options.method === 'status') return status;
            assert.equal(options.method, 'access');
            assert.deepEqual(args, ['ubus', 'luci.air6mlo', 'configure']);
            if (grant instanceof Error) throw grant;
            return grant;
        };
    } };
    return loadView(String, { extend: definition => definition }, rpc,
        { hasViewPermission: () => routeWritable }).load();
}

(async () => {
    const status = { ok: true, access_points: [] };
    assert.equal((await permissionFixture(status, true, null)).writable, true);
    assert.equal((await permissionFixture(status, false, true)).writable, false);
    assert.equal((await permissionFixture(status, new Error('unsupported'), true)).writable, true);
    assert.equal((await permissionFixture(status, new Error('unsupported'), null)).writable, false);
    assert.match((await permissionFixture({ ok: true }, true, true)).error, /older response/);
    assert.match((await permissionFixture(6, true, true)).error, /Could not read/);
    console.log('Wi-Fi editor checks the actual configure grant and reports invalid or older status');
})().catch(error => { console.error(error); process.exitCode = 1; });
