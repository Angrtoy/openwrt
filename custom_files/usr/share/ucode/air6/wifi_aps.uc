'use strict';

const OWNER = 'air6-wifi-ap-v1';
const PROFILES = {
	'2g': { section: 'air6_wifi_2g', ifname: 'air6-ap24', encryption: 'psk2+ccmp' },
	'5g': { section: 'air6_wifi_5g', ifname: 'air6-ap5', encryption: 'sae-mixed' },
};
const SECURITY = {
	'psk2': { pmf: '1', key: true, hex: true },
	'psk2+ccmp': { pmf: '1', key: true, hex: true },
	'sae-mixed': { pmf: '1', key: true },
	'sae': { pmf: '2', key: true },
	'owe': { pmf: '2' },
	'none': { pmf: '0' },
};

function single(value, expected) {
	return value == expected || (type(value) == 'array' && length(value) == 1 && value[0] == expected);
}

function is_on(value) {
	return value in [true, '1', 'true', 'on', 'yes'];
}

function valid_text(value, min, max) {
	if (type(value) != 'string' || length(value) < min || length(value) > max) return false;
	for (let i = 0; i < length(value); i++) {
		const byte = ord(value, i);
		if (byte < 32 || byte == 127) return false;
	}
	return true;
}

function valid_key(key, security) {
	return valid_text(key, 8, 63) ||
		(security.hex && type(key) == 'string' && !!match(key, /^[0-9A-Fa-f]{64}$/));
}

function regular(section, radio) {
	return section?.['.type'] == 'wifi-iface' && section.mode == 'ap' &&
		single(section.device, radio) && single(section.network, 'lan') &&
		section.mlo in [null, false, '0', 'false', 'off', 'no'] && !section.mld &&
		!(section.ifname in ['air6-mld', 'air6-5g']);
}

export function create_aps(c, env) {
	function name_conflict(ifname, owner, live) {
		let conflict = false;
		c.foreach('wireless', 'wifi-iface', (cfg) => {
			if (cfg['.name'] != owner && cfg.ifname == ifname) conflict = true;
		});
		for (let name, radio in live || {}) {
			for (let iface in radio.interfaces || []) {
				if (iface.section != owner && iface.ifname == ifname) conflict = true;
			}
		}
		return conflict;
	}

	function select(band, radios, live) {
		const profile = PROFILES[band];
		const matches = filter(radios || [], (r) => r.band == band &&
			type(r.id) == 'string' && !!match(r.id, /^[A-Za-z0-9_]+$/) &&
			c.get('wireless', r.id) == 'wifi-device');
		if (length(matches) != 1) return { error: 'Expected one configured radio for this band' };
		const radio = matches[0].id;
		const own = c.get_all('wireless', profile.section);
		if (own?.air6_owner == OWNER) {
			if (!regular(own, radio) || own.ifname != profile.ifname ||
			    name_conflict(profile.ifname, profile.section, live))
				return { radio, error: 'Managed access point section or interface conflicts with existing configuration' };
			return { radio, section: profile.section, ap: own };
		}
		const seed_name = 'default_' + radio;
		const seed = c.get_all('wireless', seed_name);
		if (regular(seed, radio) && (!seed.air6_owner || seed.air6_owner == OWNER) &&
		    (!seed.ifname || !name_conflict(seed.ifname, seed_name, live)))
			return { radio, section: seed_name, ap: seed };
		if (own || c.get('wireless', profile.section) || name_conflict(profile.ifname, profile.section, live))
			return { radio, error: 'Access point section or interface name is already in use' };
		return { radio, section: profile.section, ifname: profile.ifname };
	}

	function running(selected, live) {
		for (let iface in live?.[selected.radio]?.interfaces || []) {
			if (iface.section != selected.section || type(iface.ifname) != 'string' ||
			    !match(iface.ifname, /^[A-Za-z0-9_.-]{1,15}$/)) continue;
			return env.ap_status(iface.ifname)?.status == 'ENABLED';
		}
		return false;
	}

	function status(radios, mlo) {
		const live = env.wireless_status() || {};
		const rows = [];
		for (let band, profile in PROFILES) {
			const selected = select(band, radios, live);
			const ap = selected.ap;
			push(rows, {
				band, radio: selected.radio ?? null, available: !selected.error,
				enabled: !!ap && !is_on(ap.disabled), ssid: ap?.ssid || '',
				encryption: ap?.encryption || (ap ? 'none' : profile.encryption),
				has_key: !!(ap?.key || ap?.wpa_psk_file || ap?.sae_password_file || ap?.sae_password),
				hidden: is_on(ap?.hidden), running: !selected.error && running(selected, live),
				radio_disabled: !!selected.radio && is_on(c.get('wireless', selected.radio, 'disabled')),
			});
		}
		return rows;
	}

	function duplicate_mlo_ssid(radio, ssid) {
		let duplicate = false;
		c.foreach('wireless', 'wifi-iface', (cfg) => {
			if (cfg.mode != 'ap' || is_on(cfg.disabled) || cfg.ssid != ssid) return;
			const devices = type(cfg.device) == 'array' ? cfg.device : split(cfg.device || '', /\s+/);
			// Treat the managed single-radio comparison as part of the same AP.
			const mld = is_on(cfg.mlo) || cfg.mld ||
				(cfg['.name'] == 'air6_mlo' && cfg.air6_5g_compare);
			if (mld && index(devices, radio) >= 0) duplicate = true;
		});
		return duplicate;
	}

	function save(a, radios, mlo) {
		if (!(a?.band in ['2g', '5g']) || type(a.enabled) != 'bool' ||
		    (a.hidden != null && type(a.hidden) != 'bool') ||
		    (a.key != null && type(a.key) != 'string') ||
		    (a.encryption != null && type(a.encryption) != 'string'))
			return { ok: false, error: 'An available band and valid access point settings are required' };
		const selected = select(a.band, radios, env.wireless_status());
		if (selected.error) return { ok: false, error: selected.error };
		const ap = selected.ap;
		if (a.enabled && mlo?.enabled && !mlo.comparison && mlo.exclusive)
			return { ok: false, error: 'Turn off exclusive MLO or pause MLO before enabling a standalone access point' };
		if (!ap && !a.enabled && !a.ssid) return { ok: true, requires_wifi_reload: false };

		const ssid = a.ssid ?? ap?.ssid;
		const original_security = ap?.encryption || 'none';
		const encryption = a.encryption ?? (ap ? original_security : PROFILES[a.band].encryption);
		const security = SECURITY[encryption];
		const changed_security = !ap || original_security != encryption;
		const changed_key = !!a.key;
		const advanced_key = ap?.wpa_psk_file || ap?.sae_password_file || ap?.sae_password;
		if ((a.enabled || !ap || a.ssid != null) && !valid_text(ssid, 1, 32))
			return { ok: false, error: 'SSID must be 1–32 bytes without control characters' };
		if ((changed_security || changed_key) && !security)
			return { ok: false, error: 'Select a supported security mode to change authentication' };
		if ((changed_security || changed_key) && advanced_key)
			return { ok: false, error: 'This access point uses advanced key settings. Edit authentication in Wireless settings.' };
		if (changed_key && !security.key)
			return { ok: false, error: 'The selected security mode does not use a password' };
		if (security?.key && (a.enabled || changed_security || changed_key) &&
		    !valid_key(changed_key ? a.key : ap?.key, security) &&
		    !(advanced_key && !changed_security && !changed_key))
			return { ok: false, error: 'Enter a valid password for the selected security mode' };
		if (a.enabled && duplicate_mlo_ssid(selected.radio, ssid))
			return { ok: false, error: 'The MLO or comparison AP already uses this SSID on the same radio' };

		const fields = {};
		if (!ap) {
			fields.air6_owner = OWNER;
			fields.device = selected.radio;
			fields.ifname = selected.ifname;
			fields.mode = 'ap';
			fields.network = 'lan';
		}
		if (ssid != null && ssid != ap?.ssid) fields.ssid = ssid;
		if (!ap || !is_on(ap.disabled) != a.enabled)
			fields.disabled = a.enabled ? '0' : '1';
		if (a.hidden != null && a.hidden != is_on(ap?.hidden))
			fields.hidden = a.hidden ? '1' : '0';
		if (changed_security) {
			fields.encryption = encryption;
			fields.ieee80211w = security.pmf;
			if (!security.key && ap?.key != null) fields.key = null;
		}
		if (changed_key && a.key != ap?.key) fields.key = a.key;
		const enable_radio = a.enabled && is_on(c.get('wireless', selected.radio, 'disabled'));
		if (!length(keys(fields)) && !enable_radio) return { ok: true, requires_wifi_reload: false };

		const failed = { ok: false, error: 'Unable to save standalone wireless settings' };
		if (!ap && !c.set('wireless', selected.section, 'wifi-iface')) return failed;
		for (let name, value in fields) {
			const ok = value == null ? c.delete('wireless', selected.section, name) :
				c.set('wireless', selected.section, name, value);
			if (!ok) return failed;
		}
		if (enable_radio && !c.set('wireless', selected.radio, 'disabled', '0')) return failed;
		if (!c.commit('wireless')) return failed;
		return { ok: true, requires_wifi_reload: true };
	}

	return { status, save };
}
