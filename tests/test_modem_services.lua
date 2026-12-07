-- Lua 5.1. All filesystem, AT, audio and IPC operations use fixtures.
local f = assert(io.open("custom_files/www/cgi-bin/air6-modem-api"))
local source = f:read("*a"):gsub("^#![^\n]*\n", "")
f:close()
local router = assert(source:find("-- Request Router & Background CLI Entrypoint", 1, true))
local tx = assert(source:match("(local function utf8_to_u16_units.-)\n%-%- ====.-Native Firmware Subscription"))
local load_services = assert(loadstring(source:sub(1, router - 1) .. tx .. [[
RF_LOCK.mipc_trim = function(cmd) return fixture.mipc[cmd] or "" end
deactivate_voice_audio_path = function() fixture.audio_stopped = fixture.audio_stopped + 1 end
read_amixer_enum_on = function() return true end
return { sms = SMS, sync = sync_modem_sms, send = send_sms_via_atcid,
         build_pdus = build_sms_submit_pdus, atomic = write_file_atomic,
         summary = get_telephony_summary_fast, status = collect_telephony_status, rf = RF_LOCK }
]]))

local fixture = {
    files = {}, documents = {}, sent = {}, audio_stopped = 0,
    mipc = {}, serial = 0, locked = false, lock_held = false, sync_status = 0,
}
local sms_path = "/etc/wind/sms_store.json"
local mm = {
    ["luci.jsonc"] = {
        stringify = function(doc)
            fixture.serial = fixture.serial + 1
            local name = "test-doc-" .. fixture.serial
            fixture.documents[name] = doc
            return name
        end,
        parse = function(name) return fixture.documents[name] end,
    },
    ["luci.model.uci"] = {},
    ["luci.sys"] = { exec = function() return fixture.clcc or "" end },
    nixio = {
        getpid = function() return 5 end,
        nanosleep = function() end,
        open = function(_, mode, permissions)
            assert(mode == "w" and permissions == "600")
            local owns = false
            return {
                lock = function()
                    if fixture.locked or fixture.lock_held then return false end
                    fixture.lock_held, owns = true, true
                    return true
                end,
                close = function() if owns then fixture.lock_held = false end end,
            }
        end,
        socket = function()
            assert(fixture.lock_held)
            local reply
            return {
                setopt = function() return true end,
                connect = function() return true end,
                send = function(_, value)
                    fixture.sent[#fixture.sent + 1] = value
                    reply = value == "AT+CMGL=4\r\n" and fixture.inbox or "\r\nOK\r\n"
                    return #value
                end,
                recv = function() local value = reply; reply = nil; return value end,
                close = function() end,
            }
        end,
        fs = {
            stat = function(path) return fixture.files[path] and {} or nil end,
            access = function() return false end,
            chmod = function() return true end,
        },
    },
}
local mock_io = { open = function(path, mode)
    if mode == "w" then
        return {
            write = function(_, contents)
                if path == sms_path .. ".tmp.5" and fixture.fault == "write" then return nil end
                fixture.files[path] = contents
                return true
            end,
            close = function() return path ~= sms_path .. ".tmp.5" or fixture.fault ~= "close" end,
        }
    end
    if fixture.files[path] then return { read = function() return fixture.files[path] end, close = function() end } end
end }
local mock_os = {
    getenv = function() return nil end,
    time = function() return 1700000000 end,
    execute = function(cmd) return cmd == "sync" and fixture.sync_status or 0 end,
    remove = function(path) fixture.files[path] = nil end,
    rename = function(src, dst)
        if dst == sms_path and fixture.fault == "rename" then return nil end
        if dst ~= sms_path or fixture.fault ~= "stale" then fixture.files[dst] = fixture.files[src] end
        fixture.files[src] = nil
        return true
    end,
}
local env = setmetatable({ require = function(name) return assert(mm[name], name) end,
    io = mock_io, os = mock_os, fixture = fixture }, { __index = _G })
local service = setfenv(load_services, env)()
local function deletion_sent()
    for _, cmd in ipairs(fixture.sent) do if cmd:find("AT+CMGD=", 1, true) then return true end end
    return false
end
fixture.inbox = "+CMGL: 7,0,,20\r\n00000A912143658709000842101080000000020041\r\nOK\r\n"
for _, fault in ipairs({ "write", "close", "rename", "stale" }) do
    fixture.documents.previous = { messages = {}, nextId = 1 }
    fixture.files[sms_path], fixture.fault, fixture.sent = "previous", fault, {}
    local count, ok = service.sync(true)
    assert(count == 0 and not ok and not deletion_sent() and fixture.files[sms_path] == "previous", fault)
    assert(not fixture.lock_held and not fixture.files[sms_path .. ".tmp.5"])
end
fixture.sent, fixture.fault, fixture.sync_status = {}, nil, 1
local count, ok = service.sync(true)
assert(count == 1 and not ok and not deletion_sent())
assert(service.sms.read_store().messages[1].text == "A")
fixture.sent, fixture.sync_status = {}, 0
count, ok = service.sync(true)
assert(count == 0 and ok and deletion_sent())

fixture.locked, fixture.sent = true, {}
local sent, _, _, _, code = service.send("100", "content")
assert(not sent and code == 409 and #fixture.sent == 0 and fixture.locked)
fixture.locked = false
local pdus = assert(service.build_pdus("100", string.rep("a", 66) .. "😀" .. string.rep("b", 4)))
assert(#pdus == 2 and not pdus[1].pdu:match("D83D$") and pdus[2].pdu:find("D83DDE00", 1, true))

-- Use the flag path defined by the application to exercise both branches.
fixture.files[assert(source:match('local VOICE_ACTIVE_FLAG = "([^"]+)"'))] = "1"
assert(not service.summary().callStatusKnown and fixture.audio_stopped == 0)
assert(not service.status(true).callStatusKnown and fixture.audio_stopped == 0)
fixture.mipc["--get_call_status"] = "result:0,count:0"
assert(service.summary().callStatusKnown and fixture.audio_stopped == 1)

local rf = service.rf
assert(rf.ims_pdp_contexts("") == nil and rf.ims_active_contexts("ERROR") == nil)
assert(rf.ims_pdp_contexts('+CGDCONT: 3, broken\nOK') == nil)
local names, saved = { internet = true }, { imsApn = "ims" }
local ctx = assert(rf.ims_pdp_contexts('+CGDCONT: 1,"IP","internet"\nOK'))
local active = assert(rf.ims_active_contexts('+CGACT: 1,1\n+CGACT: 3,1\nOK'))
assert(rf.ims_choose_cid(ctx, active, saved, names, "ims") == 4)
for cid = 3, 8 do ctx[cid] = { apn = "used", pdp = "IPV4V6" } end
assert(rf.ims_choose_cid(ctx, active, saved, names, "ims") == nil)
ctx[1].apn = "ims"
assert(rf.ims_choose_cid(ctx, active, saved, names, "ims") == nil)
assert(rf.sim_pin_state("+CPIN: SIM PIN2\nOK") ~= "SIM PIN")
assert(rf.sim_pin_state("+CPIN: SIM PIN\nERROR") == "")
local sim = "8900000000000000001"
assert(rf.sim_pin_iccid("+ICCID: " .. sim .. "\nOK") == sim)
assert(rf.sim_pin_iccid("+CME ERROR: " .. sim .. "\nOK") == nil)
print("Air6 SMS persistence, locking, multipart, call status, IMS CID and SIM identity fixtures passed")
