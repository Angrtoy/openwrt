local f = assert(io.open("custom_files/www/cgi-bin/air6-modem-api"))
local source = f:read("*a")
f:close()
local handler = assert(source:match('\telseif sub == "apn" then\n(.-)\n\telseif sub == "pin" then'))

local function request(body, current_sim, saved_sim, modem)
    modem = modem or {}
    local config = { user_apn_imsi = saved_sim, user_password = "fixture", user_dataroaming = "1" }
    config.disabled = modem.disabled and "1" or nil
    local calls, writes = 0, 0
    local status
    local exit = {}
    local env = {
        body = body,
        u = {
            get = function(_, _, _, key) return not key and {} or config[key] end,
            set = function(_, _, _, key, value) writes = writes + 1; config[key] = value end,
            delete = function(_, _, _, key) writes = writes + 1; config[key] = nil end,
            commit = function() writes = writes + 1 end,
        },
        trim = function(s) return (s:gsub("^%s+", ""):gsub("%s+$", "")) end,
        at_cmd = function(cmd)
            calls = calls + 1
            if cmd == "AT+CIMI" then return current_sim end
            if cmd == "AT+CGDCONT?" then return modem.contexts or "OK" end
            if cmd:match("^AT%+CGDCONT=") then return modem.apply or "OK" end
            return "OK"
        end,
        RF_LOCK = { mipc_exec = function() calls = calls + 1 end },
        sh_quote = function(value) return value end,
        sys = { exec = function() calls = calls + 1 end },
        os = {
            execute = function() calls = calls + 1 end,
            exit = function() error(exit) end,
        },
        invalidate_modem_cache = function() end,
        collect_modem_cached = function() return {} end,
        send_json = function(code) status = code end,
    }
    local fn = assert(loadstring(handler))
    local ok, err = pcall(setfenv(fn, setmetatable(env, { __index = _G })))
    assert(ok or err == exit, err)
    return status, writes, calls, config
end

local sim = "001010000000001"
local other_sim = "001010000000002"
local status, writes, calls, config = request({ apn = "invalid name", dataRoaming = false }, sim, sim)
assert(status == 400 and writes == 0 and calls == 0 and config.user_dataroaming == "1")

status, writes, calls, config = request({ apn = "valid.apn", dataRoaming = false }, "ERROR", sim)
assert(status == 503 and writes == 0 and calls == 1 and config.user_apn_imsi == sim)

local valid = { apn = "valid.apn", username = "subscriber", authType = "PAP", password = "", dataRoaming = false }
status, writes, calls, config = request(valid, sim, sim)
assert(status == 200 and writes > 0 and config.user_password == "fixture" and config.user_dataroaming == "0")

status, writes, calls, config = request(valid, sim, other_sim)
assert(status == 200 and writes > 0 and config.user_password == "" and config.user_apn_imsi == sim)

status, writes, calls, config = request({ apn = "auto" }, "", sim)
assert(status == 200 and writes > 0 and config.user_apn_imsi == nil and config.auto_conf == "1")

status, writes, calls, config = request(valid, sim, sim, { apply = "ERROR" })
assert(status == 502 and writes == 0 and calls == 3 and config.user_dataroaming == "1")

status, writes, calls = request(valid, sim, sim, { contexts = '+CGDCONT: 1,"IPV4V6","ims"\n+CGDCONT: 2,"IP","sos"\nOK' })
assert(status == 409 and writes == 0 and calls == 2)

status, writes, calls = request(valid, sim, sim, { disabled = true })
assert(status == 409 and writes == 0 and calls == 0)

status, writes, calls, config = request({ apn = "auto" }, "", sim, { disabled = true })
assert(status == 200 and writes > 0 and calls == 0 and config.auto_conf == "1")
print("9 APN profile regression cases passed")
