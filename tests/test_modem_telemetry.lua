-- Run with Lua 5.1 from the repository root. All modem, filesystem and UCI I/O is mocked.
local file = assert(io.open("custom_files/www/cgi-bin/air6-modem-api"))
local source = file:read("*a"):gsub("^#![^\n]*\n", "")
file:close()
local router = assert(source:find("-- Request Router & Background CLI Entrypoint", 1, true))
local load_modem = assert(loadstring(source:sub(1, router - 1) .. [[
ensure_registration_and_wan = function() return true end
return {
	collect = collect_modem_cached,
	parseServing = RF_LOCK.parse_ecell_serving,
	readWan = RF_LOCK.read_cellular_wan,
	getSpeed = get_realtime_wan_and_speed,
	getSystem = get_system_summary,
	getWifi = get_wifi_and_stations,
	getClients = get_clients,
	getNetCounters = read_proc_net_counters,
	planLan = RF_LOCK.plan_lan_update,
	saveLan = RF_LOCK.save_lan_update,
	ledgerDelta = RF_LOCK.wan_ledger_delta,
	at = at_cmd,
	parseCarrier = RF_LOCK.parse_edmfapp_carrier,
	applyRestriction = RF_LOCK.apply_band_restriction,
	writeMask = apply_epbseh_idempotent,
	isNrRegistered = check_nr_sa_reg_once,
	resolveSpectrum = resolve_cell_spectrum,
	scan = sample_live_cells_once,
	switch = RF_LOCK.switch_to_preferred_target,
}
]]))

local default_caps = '+EPBSEH: "00000002","00000080","0000008100000300","080000850000010000007000"'
local default_mask = '+EPBSEH: "00000002","00000080","0000008100000300","080000040000010000007000"'
local pcc = '+EDMFAPP: 6,4,"NR PCC",41,198,504990,11,11,2,1,2,3,159,18,9,19,25,0,0,23,19358'
local scc_active = '+EDMFAPP: 6,4,"NR SCC 1",2,0,41,198,533070,8,255,2,255,3,255,162,255,18,255,0,0,255,11687'
local scc_idle = '+EDMFAPP: 6,4,"NR SCC 1",1,0,41,198,533070,8,,,,,,0,,,,,,,0'
local ecell = '+ECELL: 1,11,0,0,0,0,198,80,0,0,0,0,70,0,41,504990'
local signal = '+EDMFAPP: 6,10,"NR PCC",12,2,-89,0,0,0,7\n+EDMFAPP: 6,10,"NR SCC 1",9,2,-103,0,0,0,4'
local policy_dir = "/tmp/air6-cell-policy.lock"
local cache_path = "/tmp/air6_modem_cache.json"
local case

local function reset(overrides)
	case = {
		filedata = { ["/sys/kernel/ccci/boot"] = "md1:4" },
		reg = "REGISTER_STATE_HOME",
		caps = default_caps,
		mask = default_mask,
		edmf = "",
		edmfReads = 0,
		commands = {},
		dirs = {},
		writes = {},
	}
	for k, v in pairs(overrides or {}) do case[k] = v end
end

local function mock_exec(command)
	if case.wifi_exec and (command:match("^iw dev ") or command:match("^iwinfo ")) then
		case.wifi_calls[#case.wifi_calls + 1] = command
		return case.wifi_exec[command:gsub(" 2>/dev/null$", "")] or ""
	end
	if command:find("--show_sim_status", 1, true) then return case.sim or "SIM_STATUS_READY" end
	if command:find("--nw_radio_state_get", 1, true) then return case.radio or "RADIO_STATE_ON" end
	if command:find("--nw_show_register_rat", 1, true) then return case.rat or "5G SA" end
	if command:find("--show_register_status", 1, true) then return case.reg end
	if command:find("--nw_get_signal", 1, true) then return "RSRP=-88" end
	if command:find("network.interface.wan status", 1, true) then return case.netifd and "NETIFD" or "" end
	if command:find("ip addr show", 1, true) then return case.ip_addr or "" end
	local at = command:match("/usr/bin/atcmd '([^']+)'")
	if at then case.commands[#case.commands + 1] = at end
	if at and case.smsBusy then return ">" end
	if at == "AT+EDMFAPP=6,4" then
		case.edmfReads = case.edmfReads + 1
		return case.edmfReads == 1 and case.edmf or (case.edmfAfter or case.edmf)
	end
	if at == "AT+EDMFAPP=6,10" then return case.signal or "" end
	if at == "AT+ECELL" then return case.ecell or ecell end
	if at == "AT+EMMCHLCK?" then return case.cellPolicy or "+EMMCHLCK: 0" end
	if at == "AT+C5GREG?" then return case.nrReg or "" end
	if at == "AT+EPBSEH=?" then return case.caps end
	if at == "AT+EPBSEH?" then return case.mask end
	if at and (at:match("^AT%+EPBSEH=") or at:match("^AT%+EMMCHLCK=")) then
		case.writes[#case.writes + 1] = at
		local payload = at:match("^AT%+EPBSEH=(.+)")
		if payload and case.applyMask then case.mask = "+EPBSEH: " .. payload end
		local policy = at:match("^AT%+EMMCHLCK=(.+)")
		if policy and case.applyCell then case.cellPolicy = "+EMMCHLCK: " .. policy end
		return case.writeAck or ""
	end
	return ""
end

local mock_modules = {
	["luci.sys"] = { exec = mock_exec },
	["luci.jsonc"] = { stringify = function() return "{}" end, parse = function(value)
		if value == "NETIFD" then return case.netifd end
		if value == "NETBASE" then return case.netbase end
		if value == "LEDGER" then return case.ledger end
		if value == "WIFI" then return case.wifi_cached end
		if value == "CACHE" then
			local copy = {}
			for k, v in pairs(case.cached) do copy[k] = v end
			return copy
		end
	end },
	["luci.model.uci"] = { cursor = function() return { get = function() return nil end } end },
	nixio = {
		socket = function() error("Read-only AT poll attempted to clear a prompt") end,
		getpid = function() return 5 end,
		open = function(_, mode, permissions)
			assert(mode == "w" and permissions == "600")
			return { lock = function() return not case.sampleBusy end, close = function() end }
		end,
		fs = {
			stat = function(path) return case.wifi_paths and case.wifi_paths[path] end,
			dir = function(path)
				local names = case.wifi_dirs and case.wifi_dirs[path]
				if not names then return nil end
				local index = 0
				return function() index = index + 1; return names[index] end
			end,
			access = function(path) return path == "/usr/bin/atcmd" end,
			mkdir = function(path)
				if case.dirs[path] then return false end
				case.dirs[path] = true
				return true
			end,
			rmdir = function(path) case.dirs[path] = nil return true end,
		},
	},
}
local mock_io = {
	open = function(path, mode)
		if mode == "w" then
			return { write = function(_, content) case.filedata[path] = content; return true end, close = function() return true end }
		end
		if case.filedata[path] then
			return { read = function() return case.filedata[path] end, close = function() end }
		end
	end,
}
local mock_os = {
	getenv = function() return nil end,
	time = function() return 100 end,
	date = os.date,
	rename = function(old, new)
		if not case.filedata[old] then return nil end
		case.filedata[new], case.filedata[old] = case.filedata[old], nil
		return true
	end,
	remove = function(path) case.filedata[path] = nil return true end,
	execute = function(cmd)
		if case.exec then return case.exec(cmd) end
		return 0
	end,
}
setfenv(load_modem, setmetatable({
	require = function(name) return assert(mock_modules[name], "Unexpected module " .. name) end,
	io = mock_io,
	os = mock_os,
}, { __index = _G }))
local modem = load_modem()

reset()
local idle = modem.collect(true)
assert(idle.registered and idle.bandNum == 41 and idle.arfcn == 504990 and idle.pci == 198)
assert(idle.caCount == 1 and idle.carriers[1].bwEstimated and idle.badge == "5G SA")
assert(idle.rsrp == -76 and idle.signalSource == "ecell" and idle.carriers[1].mimo == nil)
assert(not table.concat(case.commands, "\n"):find("AT+C5GREG=", 1, true))

reset({ edmf = scc_idle .. "\n" .. pcc })
local standby = modem.collect(true)
assert(standby.carriers[1].role == "PCC" and standby.carriers[2].sccState == 1)
assert(not standby.carriers[2].active and standby.carriers[2].rsrp == nil)
assert(standby.caCount == 1 and standby.caTotalBwMhz == 100 and standby.badge == "5G SA")

reset({ edmf = scc_active .. "\n" .. pcc, signal = signal })
local active = modem.collect(true)
assert(active.carriers[2].active and active.carriers[2].sccState == 2)
assert(active.caCount == 2 and active.caTotalBwMhz == 160 and active.badge == "5G SA")
assert(active.rsrp == -89 and active.sinr == 7 and active.carriers[2].rsrp == -103)
assert(active.carrierSignalCoherent and active.signalSource == "edmfapp" and active.sampledAt == 100)

reset({ edmf = pcc, edmfAfter = pcc:gsub("198,504990", "454,533070"), signal = signal })
local changed = modem.collect(true)
assert(changed.arfcn == 533070 and changed.pci == 454 and changed.rsrp == nil and changed.sinr == nil)
assert(not changed.carrierSignalCoherent and changed.cellHex == nil)

reset({ edmf = pcc .. "\n" .. scc_active, edmfAfter = pcc .. "\n" .. scc_active:gsub("198,533070", "454,533070"),
	signal = signal })
local changed_scc = modem.collect(true)
assert(changed_scc.rsrp == -89 and changed_scc.carriers[2].pci == 454 and changed_scc.carriers[2].rsrp == nil)

reset({ edmf = pcc, ecell = "", signal = "" })
local missing = modem.collect(true)
assert(missing.registered and missing.rsrp == nil and missing.rsrq == nil and missing.sinr == nil)
assert(missing.signalBars == 0 and missing.carrierKnown)

reset({ cached = active })
case.filedata[cache_path] = "CACHE"
case.cached.sampledAt = 54
local stale = modem.collect(false)
assert(stale.telemetryStale and stale.sampleAgeSeconds == 46 and not stale.nrBandMaskKnown)
case.cached.sampledAt = 95
case.sampleBusy = true
local busy = modem.collect(true)
assert(busy.telemetryStale and busy.sampleAgeSeconds == 5 and #case.commands == 0)

reset({ edmf = pcc .. "\n" .. scc_active, ecell = "", signal = "" })
local scan = modem.scan("live", true)
assert(scan["11:504990:198"].isServing and scan["11:533070:198"].isScc)
assert(scan["11:533070:198"].rsrp == nil and scan["11:533070:198"].rsrq == nil)
assert(scan["11:533070:198"].gnbId == nil)

reset({ cellPolicy = "+EMMCHLCK: 1,11,0,533070,,2", edmf = pcc, nrReg = "+C5GREG: 2,1", applyCell = true })
local saved = false
local accepted = modem.switch(504990, nil, {}, 2, 11, function() saved = case.dirs[policy_dir] end)
assert(accepted)
assert(saved and not case.dirs[policy_dir] and case.filedata[policy_dir .. "/owner"] == nil)

reset({ cellPolicy = "+EMMCHLCK: 1,11,0,533070,,2", edmf = pcc })
saved = false
local applied, rolled_back = modem.switch(504990, nil, {}, 2, 11, function() saved = true end)
assert(not applied and rolled_back and not saved and case.cellPolicy == "+EMMCHLCK: 1,11,0,533070,,2")

reset({ edmf = pcc:gsub("41,198,504990,11", "28,0,152650,3") })
local n28 = modem.collect(true)
assert(n28.band == "n28" and n28.pci == 0 and n28.bwMhz == 20 and not n28.carriers[1].bwEstimated)
assert(modem.parseCarrier("NR PCC", "41,,504990,11") == nil)
assert(modem.parseCarrier("OTHER PCC", "41,198,504990,11") == nil)

reset({ edmf = pcc, reg = "REGISTER_STATE_SEARCHING", caps = "", mask = "" })
local searching = modem.collect(true)
assert(not searching.registered and searching.caCount == 0 and searching.band == "--")
assert(not searching.nrBandCapabilitiesKnown and #searching.nrBandsSupported == 0)
assert(not searching.nrBandMaskKnown and #searching.nrBandsLocked == 0)
local valid, _, _, _, code = modem.applyRestriction({ "N41" }, searching)
assert(not valid and code == 503 and #case.writes == 0)

reset()
valid, _, _, _, code = modem.applyRestriction({ "bad" }, {})
assert(not valid and code == 400 and #case.writes == 0)
valid = modem.writeMask("000000000000010000000000", false, true, true, true)
assert(not valid and #case.writes == 1)

local nr_n41_only = "000000000000010000000000"
reset({ writeAck = "OK" })
valid = modem.writeMask(nr_n41_only, false, true, true, true)
assert(not valid and #case.writes == 1, "An acknowledgement cannot substitute for mask readback")

local lte_mask = "0000000100000000"
reset({ mask = default_mask:gsub("0000008100000300", lte_mask), writeAck = "OK", applyMask = true })
valid = modem.writeMask(nr_n41_only, false, true, true, true)
assert(valid and case.mask:find(lte_mask, 1, true) and case.mask:find(nr_n41_only, 1, true))
local previous_mask = "080000140000010000007000"
valid = modem.writeMask(previous_mask, false, true, true, true, true)
assert(valid and case.mask:find(previous_mask, 1, true), "Restoring a mask must preserve bits outside the selectable band list")

reset({ nrReg = "+C5GREG: 2,10" })
assert(not modem.isNrRegistered())
reset({ nrReg = '+C5GREG: 2,5,"DEAD","BEEF"' })
assert(modem.isNrRegistered())
local lte = modem.resolveSpectrum(7, 3, 1600, -1)
assert(lte.band == "B3" and lte.freqMhz == 1845 and lte.bwMhz == 0)
local unknown = modem.resolveSpectrum(7, 0, 9000, -1)
assert(unknown.band == "LTE" and unknown.bandNum == 0 and unknown.freqMhz == 0)

reset({sim = "", radio = "", reg = "", rat = ""})
local timeout = modem.collect(true)
assert(timeout.telemetryStale and timeout.simReady == nil and timeout.radioOn == nil and timeout.registered == nil)
assert(timeout.ratCode == nil and timeout.drdiSet == nil and timeout.pdpType == nil and timeout.badge == nil)
reset({cached = timeout})
case.filedata[cache_path] = "CACHE"
assert(modem.collect(false).telemetryStale)
reset({sim = "SIM_STATUS_NOT_INSERT", radio = "RADIO_STATE_OFF"})
local disconnected = modem.collect(true)
assert(not disconnected.telemetryStale and disconnected.radioOn == false and disconnected.simReady == false)
reset({rat = "5G NSA"})
assert(modem.collect(true).badge == "5G NSA")
reset({rat = "5G"})
assert(modem.collect(true).badge == "5G NR")
assert(modem.parseServing('+ECELL: 1,7,1,1,0,0,34,80,45,0,0,0,70,0,3,', 7) == nil)
assert(modem.parseServing('+ECELL: 1,7,1,1,0,0,34,80,45,0,0,0,70,0,1,0', 7).arfcn == 0)
reset({smsBusy = true})
assert(modem.at("AT+CGDCONT?") == "" and #case.commands == 1)

local links = [[
3: ccmni2: <POINTOPOINT,UP> mtu 1432
    inet 192.0.2.20/24
    inet6 2001:db8:2::20/64 scope global dynamic
4: ccmni3: <POINTOPOINT,UP> mtu 1470
    inet 198.51.100.10/24
5: eth0.7: <UP> mtu 1500
    inet6 2001:db8:7::20/64 scope global dynamic
]]
reset({netifd = {up = true, l3_device = "ccmni3"}, ip_addr = links})
local wan = modem.readWan()
assert(wan.iface == "ccmni3" and wan.ipv4 == "198.51.100.10/24" and wan.ipv6 == nil and wan.mtu == 1470)
reset({ip_addr = links})
assert(modem.readWan().iface == nil, "ambiguous links must not substitute for the active WAN")
reset({ip_addr = '4: ccmni3: <POINTOPOINT,UP> mtu 1432\n    inet6 2001:db8:3::20/64 scope global'})
assert(modem.readWan().iface == "ccmni3" and modem.readWan().ipv6 == "2001:db8:3::20/64")
case.netifd = {up = false}
assert(modem.readWan().iface == nil)

reset({netifd = {up = true, l3_device = "ccmni2"}, ip_addr = links, netbase = {
	rateVersion = 2, mono = 99, iface = "ccmni2", counters = {rx = 250000000, tx = 1}, rateAt = 99, lastDl = 87.5,
}})
case.filedata["/tmp/air6_net_prev.json"] = "NETBASE"
case.filedata["/proc/uptime"] = "100.00 1"
case.filedata["/proc/net/dev"] = "ccmni2: 250000000 1 0 0 0 0 0 0 1 1"
local speed = modem.getSpeed()
assert(speed.rateKnown and speed.dlMbps == 0 and speed.peakDlMbps == 0)
case.netbase.mono = 1
local old_speed = modem.getSpeed()
assert(not old_speed.rateKnown and old_speed.dlMbps == 0)
case.netbase.rateVersion, case.netbase.peakDl = nil, 10000
case.ledger = {
	version = 1, lastBootId = "boot_default", totalRx = 2000, totalTx = 550,
	cycleRx = 1800, cycleTx = 450, plan = {quotaGb = 37, billingDay = 16},
	daily = {previous = {rx = 1000, tx = 200, peakDl = 10000, peakUl = 2000}},
	hourly = {previous = {rx = 500, tx = 100, peakDl = 10000, peakUl = 2000}},
}
case.filedata["/tmp/air6_traffic_live.json"] = "LEDGER"
local migrated = modem.getSpeed()
assert(not migrated.rateKnown and migrated.peakDlMbps == 0 and #migrated.history == 0)
assert(case.ledger.version == 2 and case.ledger.daily.previous.peakDl == 0 and case.ledger.hourly.previous.peakUl == 0)
assert(case.ledger.daily.previous.rx == 1000 and case.ledger.hourly.previous.tx == 100)
assert(case.ledger.totalRx == 2000 and case.ledger.cycleRx == 1800 and case.ledger.plan.quotaGb == 37 and case.ledger.plan.billingDay == 16)
local ledger = {lastBootId = "boot", lastWanCounters = {ccmni2 = {rx = 1000, tx = 500}, ccmni3 = {rx = 900, tx = 400}}}
local delta_rx, delta_tx = modem.ledgerDelta(ledger, {wanRx = 1020, wanTx = 500, wanCounters = {ccmni2 = {rx = 1020, tx = 500}}}, "boot")
assert(delta_rx == 20 and delta_tx == 0)
delta_rx, delta_tx = modem.ledgerDelta(ledger, {wanRx = 0, wanTx = 0}, "boot")
assert(delta_rx == 0 and delta_tx == 0 and ledger.lastWanCounters.ccmni2.rx == 1020)

reset()
case.filedata["/proc/cmdline"] = "root=/dev/mmcblk0p39 bootslot=a"
assert(modem.getSystem({}).activeSlot == nil and modem.getSystem({}).distro == nil)
case.filedata["/proc/cmdline"] = "root=/dev/mmcblk0p26"
assert(modem.getSystem({}).activeSlot == "Slot A")

local config = { network = {ipaddr = "192.0.2.1", netmask = "255.255.255.0"}, dhcp = {start = "100", limit = "150"} }
local commits = 0
local uci = {
	get = function(_, package, _, key) return config[package][key] end,
	set = function(_, package, _, key, value) config[package][key] = value; return true end,
	delete = function(_, package, _, key) config[package][key] = nil; return true end,
	commit = function() commits = commits + 1; return true end,
}
assert(modem.planLan(uci, {ipaddr = "999.0.0.1"}) == nil)
assert(modem.planLan(uci, {netmask = "255.0.255.0"}) == nil)
assert(modem.planLan(uci, {netmask = "255.255.255.128"}) == nil)
assert(modem.planLan(uci, {ipaddr = "192.0.2.100"}) == nil)
assert(commits == 0 and config.network.ipaddr == "192.0.2.1")
local lan = assert(modem.planLan(uci, {dhcpStart = 120, dhcpLimit = 20}))
local reloads = {}
case.exec = function(cmd)
	reloads[#reloads + 1] = cmd
	return #reloads == 1 and 256 or 0
end
local applied_lan, restored = modem.saveLan(uci, lan)
assert(not applied_lan and restored and #reloads == 4 and commits == 2)
assert(reloads[1]:find("dnsmasq", 1, true) and reloads[2]:find("odhcpd", 1, true))
assert(config.dhcp.start == "100" and config.dhcp.limit == "150")
case.exec = nil
assert(modem.saveLan(uci, lan) and config.dhcp.start == "120" and config.dhcp.limit == "20")

local mode_handler = assert(source:match('\telseif sub == "mode" then(.-)\n\telseif sub == "select_node" then'))
local run_mode = assert(loadstring("return function(body, u, auth_hdr, cn_port)\n" .. mode_handler .. "\nend"))
local function switch_mode(failure)
	local observed, stored, mode_commits, response = "rule", "rule", 0, nil
	local config_store = {
		get = function() return stored end,
		set = function(_, _, _, _, value) stored = value; return true end,
		commit = function()
			mode_commits = mode_commits + 1
			return failure ~= "commit" or mode_commits > 1
		end,
	}
	local run = setfenv(run_mode, setmetatable({
		os = {exit = function() error("responded", 0) end},
		send_json = function(code) response = code end,
		invalidate_mihomo_cache = function() end,
		sh_quote = function(value) return value end,
		jsonc = {stringify = function(x) return x.mode end, parse = function(x) return {mode = x} end},
		exec_trim = function(command)
			if not command:find("-X PATCH", 1, true) then return observed end
			local mode = assert(command:match("%-d (%w+) http"))
			if mode == "direct" and failure == "http" then return "503" end
			if mode ~= "direct" or failure ~= "readback" then observed = mode end
			return "204"
		end,
	}, {__index = _G}))
	local ok, error_code = pcall(run(), {mode = "direct"}, config_store, "header", "9090")
	assert(ok or error_code == "responded", error_code)
	return response, observed, stored, mode_commits
end
for _, failure in ipairs({"http", "readback", "commit"}) do
	local code, current, saved, calls = switch_mode(failure)
	assert(code ~= 200 and current == "rule" and saved == "rule")
	if failure ~= "commit" then assert(calls == 0) end
end
local code, observed, stored, committed = switch_mode()
assert(code == 200 and observed == "direct" and stored == "direct" and committed == 1)

local phone = "02:00:00:00:00:11"
local phone_no_rates = "02:00:00:00:00:22"
local not_associated = "02:00:00:00:00:33"
local cache_file = "/tmp/air6_wifi_assoc_cache.json"
local function wireless_uci(config)
	return {
		get = function(_, package, section, option)
			assert(package == "wireless")
			local settings = config[section]
			return settings and (option == nil and "configured" or settings[option])
		end,
		foreach = function(_, package) assert(package == "dhcp") end,
	}
end
local function wifi_case(paths, commands)
	reset({ wifi_paths = paths, wifi_exec = commands, wifi_calls = {} })
	case.filedata["/tmp/dhcp.leases"] = ("500 %s 192.0.2.10 phone *\n500 %s 192.0.2.11 tablet *\n500 %s 192.0.2.12 old *\n")
		:format(phone, phone_no_rates, not_associated)
end

local native = wireless_uci({
	radio0 = {},
	radio1 = {htmode = "EHT80"},
	default_radio1 = {disabled = "1", key = "default-fixture-key", encryption = "sae-mixed"},
	air6_mlo = {ifname = "air6-5g", device = "radio1", key = "managed-fixture-key", encryption = "owe"},
})
local single_info = [[
Interface air6-5g
	wiphy 0
	type AP
	ssid test
	channel 149 (5745 MHz), width: 80 MHz, center1: 5775 MHz
	txpower 16.00 dBm
]]
wifi_case({["/sys/class/net/air6-5g"] = {}, [cache_file] = {mtime = 99}}, {
	["iw dev air6-5g info"] = single_info,
	["iw dev air6-5g station dump"] = (
		"Station %s (on air6-5g)\n signal: -43 [-43, -51] dBm\n tx bitrate: 1200.9 MBit/s EHT-MCS 11\n associated: yes\n"
		.. "Station %s (on air6-5g)\n associated: yes\n"
		.. "Station %s (on air6-5g)\n associated: no\n"):format(phone, phone_no_rates, not_associated),
})
case.filedata[cache_file] = "WIFI"
case.wifi_cached = {assoc = {[phone] = {iface = "ra0", txMbps = 1201}}}
local wifi, stations = modem.getWifi(native)
assert(#case.wifi_calls == 2 and not wifi.mloEnabled)
assert(wifi.bands.b5g.iface == "air6-5g" and wifi.bands.b5g.enabled and wifi.bands.b5g.assocCount == 2)
assert(wifi.bands.b5g.channel == "149" and wifi.bands.b5g.txpower == 16)
assert(wifi.bands.b5g.encryption == "owe" and wifi.bands.b5g.key == nil)
assert(wifi.mloSsid == nil and wifi.maxPhyMbps == 1200.9 and stations[not_associated] == nil)
local clients, wifi_count, wired_count = modem.getClients(native, stations)
assert(wifi_count == 2 and wired_count == 0)
assert(clients[1].iface == "air6-5g (5GHz)" and clients[1].badge == "5GHz Wi-Fi")
assert(clients[1].phyTxMbps == 1200.9 and clients[1].phyRxMbps == nil and clients[1].rssi == "-43 dBm")
assert(clients[2].phyTxMbps == nil and clients[2].phyRxMbps == nil and clients[2].rssi == nil)
wifi = modem.getWifi(wireless_uci({radio0 = {}, air6_mlo = {ifname = "air6-mld"}}), true)
assert(wifi.bands.b5g.iface == "air6-5g" and wifi.bands.b5g.encryption == nil)

local mld_info = [[
Interface air6-mld
	wiphy 0
	type AP
	MLD with links:
	channel 6 (2437 MHz), width: 20 MHz, center1: 2437 MHz
	channel 149 (5745 MHz), width: 80 MHz, center1: 5775 MHz
]]
wifi_case({["/sys/class/net/air6-mld"] = {}, ["/sys/class/net/phy0.1-ap0"] = {}}, {
	["iw dev air6-mld info"] = mld_info,
	["iw dev air6-mld station dump"] = (
		"Station %s (on air6-mld)\n rx bitrate: 428.5 MBit/s\n tx bitrate: 1247 MBit/s\n"
		.. " Link 0:\n tx bitrate: 11 MBit/s\n Link 1:\n tx bitrate: 960 MBit/s\n"
		.. "Station %s (on air6-mld)\n associated: yes\n"):format(phone, phone_no_rates),
	["iw dev phy0.1-ap0 info"] = single_info,
	["iw dev phy0.1-ap0 station dump"] = ("Station %s (on phy0.1-ap0)\n tx bitrate: 1900 MBit/s\n"):format(phone),
})
local debugfs = "/sys/kernel/debug/ieee80211/phy0/netdev:air6-mld/stations/" .. phone_no_rates
case.wifi_dirs = {[debugfs] = {"link-0", "link-1", "link-2"}}
case.filedata[debugfs .. "/link-0/addr"] = "02:00:00:00:01:22\n"
case.filedata[debugfs .. "/link-1/addr"] = "02:00:00:00:02:22\n"
case.filedata[debugfs .. "/link-2/addr"] = "invalid\n"
wifi, stations = modem.getWifi(native, true)
clients, wifi_count = modem.getClients(native, stations)
assert(wifi.mloEnabled and wifi.maxPhyMbps == 1247 and wifi_count == 2)
assert(clients[1].iface == "air6-mld" and clients[1].badge == "Wi-Fi MLO")
assert(clients[1].phyTxMbps == 1247 and clients[1].phyRxMbps == 428.5)
assert(clients[2].badge == "Wi-Fi MLO" and clients[2].phyTxMbps == nil)
case.filedata[debugfs .. "/link-1/addr"] = nil
wifi, stations = modem.getWifi(native, true)
clients = modem.getClients(native, stations)
assert(clients[2].badge == "Wi-Fi")

local legacy = wireless_uci({MT7990_1_2 = {}, rai0 = {}})
wifi_case({["/sys/class/net/rai0"] = {}}, {
	["iwinfo rai0 assoclist"] = ("%s  -59 dBm / -92 dBm\n RX: 195.0 MBit/s, TX: 2400.0 MBit/s\n"):format(phone),
})
wifi, stations = modem.getWifi(legacy, true)
clients = modem.getClients(legacy, stations)
assert(clients[1].iface == "rai0 (5GHz)" and clients[1].badge == "5GHz Wi-Fi")
assert(clients[1].phyTxMbps == 2400 and clients[1].phyRxMbps == 195 and wifi.bands.b5g.assocCount == 1)

local function netdev(name, rx, rxp, tx, txp)
	return ("%s: %d %d 0 0 0 0 0 0 %d %d 0 0 0 0 0 0\n"):format(name, rx, rxp, tx, txp)
end
local vendor = netdev("ra0", 600, 6, 700, 7) .. netdev("rai0", 800, 8, 900, 9)
case.filedata["/proc/net/dev"] = vendor
local traffic = modem.getNetCounters()
assert(traffic.wifiUl == 1400 and traffic.wifiDl == 1600)
case.filedata["/proc/net/dev"] = vendor
	.. netdev("air6-mld", 100, 1, 200, 2) .. netdev("air6-mld-link0", 100, 1, 200, 2)
	.. netdev("phy0.1-ap0", 300, 3, 400, 4) .. netdev("br-lan", 400, 4, 600, 6)
	.. netdev("air6-mld", 100, 1, 200, 2)
traffic = modem.getNetCounters()
assert(traffic.wifiUl == 400 and traffic.wifiDl == 600)
assert(traffic.wifiUlPkts == 4 and traffic.wifiDlPkts == 6)
case.filedata["/proc/net/dev"] = netdev("air6-5g", 800, 8, 1000, 10)
traffic = modem.getNetCounters()
assert(traffic.wifiUl == 800 and traffic.wifiDl == 1000)

print("Air6 modem telemetry and band validation fixtures passed")
