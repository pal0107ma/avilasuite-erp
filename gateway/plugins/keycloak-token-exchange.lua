local core = require("apisix.core")
local http = require("resty.http")
local resty_lock = require("resty.lock")
local resty_sha256 = require("resty.sha256")
local resty_string = require("resty.string")
local cjson = require("cjson.safe")

local plugin_name = "keycloak-token-exchange"

local schema = {
    type = "object",
    properties = {
        token_endpoint = { type = "string" },
        client_id = { type = "string", default = "api-gateway-client" },
        client_secret = { type = "string" },
        prod_issuer_pattern = {
            type = "string",
            default = "^https://accounts%.avilasuite%.com/realms/owners$"
        },
        subject_issuer = { type = "string", default = "central-owners" },
        allow_local_dev_issuer = { type = "boolean", default = false },
        local_dev_issuer = {
            type = "string",
            default = "http://central.localhost:8080/realms/owners"
        },
        max_cache_ttl = { type = "integer", minimum = 1, default = 120 },
        min_exp_margin = { type = "integer", minimum = 1, default = 10 },
        timeout_ms = { type = "integer", minimum = 500, default = 5000 },
        ssl_verify = { type = "boolean", default = true }
    },
    required = { "token_endpoint", "client_secret" }
}

local _M = {
    version = 0.1,
    -- Runs in rewrite phase right before openid-connect (2599) and after cors (4000)
    priority = 2600,
    name = plugin_name,
    schema = schema
}

function _M.check_schema(conf)
    return core.schema.check(schema, conf)
end

local function json_error(status, code, message)
    core.response.set_header("Content-Type", "application/json; charset=utf-8")
    return status, cjson.encode({
        error = status == 401 and "Unauthorized"
            or status == 403 and "Forbidden"
            or "BadGateway",
        code = code,
        message = message
    })
end

local function decode_jwt_payload(jwt)
    local dot1 = string.find(jwt, ".", 1, true)
    if not dot1 then
        return nil, "invalid jwt"
    end
    local dot2 = string.find(jwt, ".", dot1 + 1, true)
    if not dot2 then
        return nil, "invalid jwt"
    end
    local payload_b64 = string.sub(jwt, dot1 + 1, dot2 - 1)
    payload_b64 = string.gsub(payload_b64, "-", "+")
    payload_b64 = string.gsub(payload_b64, "_", "/")
    local rem = #payload_b64 % 4
    if rem > 0 then
        payload_b64 = payload_b64 .. string.rep("=", 4 - rem)
    end
    local decoded = ngx.decode_base64(payload_b64)
    if not decoded then
        return nil, "base64 decode failed"
    end
    local payload, err = cjson.decode(decoded)
    if type(payload) ~= "table" then
        return nil, err or "invalid payload json"
    end
    return payload
end

local function sha256_hex(value)
    local sha = resty_sha256:new()
    sha:update(value)
    return resty_string.to_hex(sha:final())
end

local function is_trusted_issuer(conf, iss)
    if type(iss) ~= "string" or iss == "" then
        return false
    end
    if string.match(iss, conf.prod_issuer_pattern) then
        return true
    end
    if conf.allow_local_dev_issuer and iss == conf.local_dev_issuer then
        return true
    end
    return false
end

local function exchange_token(conf, subject_token)
    local httpc = http.new()
    httpc:set_timeout(conf.timeout_ms or 5000)

    local body = ngx.encode_args({
        client_id = conf.client_id or "api-gateway-client",
        client_secret = conf.client_secret,
        grant_type = "urn:ietf:params:oauth:grant-type:token-exchange",
        subject_token_type = "urn:ietf:params:oauth:token-type:access_token",
        subject_token = subject_token,
        subject_issuer = conf.subject_issuer or "central-owners"
    })

    local res, err = httpc:request_uri(conf.token_endpoint, {
        method = "POST",
        body = body,
        headers = {
            ["Content-Type"] = "application/x-www-form-urlencoded"
        },
        ssl_verify = conf.ssl_verify
    })

    if not res then
        core.log.error("erp token-exchange HTTP request failed: ", err)
        return nil, 502, "TOKEN_EXCHANGE_UPSTREAM_ERROR", "No se pudo contactar a Keycloak isolated para Token Exchange."
    end

    if res.status ~= 200 then
        core.log.warn("erp token-exchange rejected by Keycloak (status=", res.status, ")")
        return nil, 401, "TOKEN_EXCHANGE_REJECTED", "Token de propietario inválido, expirado o rechazado en Token Exchange."
    end

    local data, decode_err = cjson.decode(res.body)
    if type(data) ~= "table" or type(data.access_token) ~= "string" or data.access_token == "" then
        core.log.error("erp token-exchange invalid JSON response: ", decode_err)
        return nil, 502, "TOKEN_EXCHANGE_INVALID_RESPONSE", "Respuesta inválida de Keycloak isolated en Token Exchange."
    end

    return data.access_token
end

function _M.rewrite(conf, ctx)
    -- Anti-spoofing: never trust client-supplied gateway/identity headers.
    ngx.req.clear_header("X-Avila-Gateway-Secret")
    ngx.req.clear_header("X-Avila-Auth-Realm")
    ngx.req.clear_header("X-Userinfo")
    ngx.req.clear_header("X-Access-Token")
    ngx.req.clear_header("X-Id-Token")

    local auth_header = core.request.header(ctx, "Authorization")
    if type(auth_header) ~= "string" then
        return json_error(401, "MISSING_AUTHORIZATION", "Se requiere cabecera Authorization Bearer.")
    end

    local subject_token = string.match(auth_header, "^[Bb]earer%s+(.+)$")
    if not subject_token or subject_token == "" then
        return json_error(401, "INVALID_AUTHORIZATION", "Formato de token Bearer inválido.")
    end

    local incoming_payload = decode_jwt_payload(subject_token)
    if not incoming_payload then
        return json_error(401, "MALFORMED_JWT", "El token Bearer no es un JWT válido.")
    end

    local now = ngx.time()
    if type(incoming_payload.exp) == "number" and incoming_payload.exp <= now then
        return json_error(401, "TOKEN_EXPIRED", "El token Bearer ha expirado.")
    end

    if not is_trusted_issuer(conf, incoming_payload.iss) then
        return json_error(401, "UNTRUSTED_ISSUER", "El issuer del token no corresponde al realm central/owners.")
    end

    if incoming_payload.email_verified ~= true or type(incoming_payload.email) ~= "string" or incoming_payload.email == "" then
        return json_error(403, "EMAIL_NOT_VERIFIED", "Debes verificar tu correo electrónico antes de acceder al condominio.")
    end

    -- Preserve original central/owners JWT for condo-site-resolver to call Central owners-api.
    ctx.original_subject_token = subject_token

    local cache = ngx.shared.token_exchange_cache
    local cache_key = sha256_hex(subject_token)

    if cache then
        local cached_token = cache:get(cache_key)
        if cached_token then
            ctx.te_cache_status = "HIT"
            ngx.req.set_header("Authorization", "Bearer " .. cached_token)
            return
        end
    end

    local lock, lock_err = resty_lock:new("token_exchange_locks", {
        exptime = 10,
        timeout = 5
    })
    local locked = false
    if lock then
        local elapsed, err = lock:lock(cache_key)
        if elapsed then
            locked = true
        else
            core.log.warn("failed to acquire erp token-exchange lock: ", err)
        end
    else
        core.log.warn("failed to initialize erp resty.lock: ", lock_err)
    end

    local function release_lock()
        if locked and lock then
            local ok, uerr = lock:unlock()
            if not ok then
                core.log.warn("failed to release erp token-exchange lock: ", uerr)
            end
            locked = false
        end
    end

    if cache then
        local cached_after_lock = cache:get(cache_key)
        if cached_after_lock then
            release_lock()
            ctx.te_cache_status = "HIT"
            ngx.req.set_header("Authorization", "Bearer " .. cached_after_lock)
            return
        end
    end

    local exchanged_token, err_status, err_code, err_msg = exchange_token(conf, subject_token)
    if not exchanged_token then
        release_lock()
        return json_error(err_status, err_code, err_msg)
    end

    local exchanged_payload = decode_jwt_payload(exchanged_token)
    local margin = conf.min_exp_margin or 10
    local max_ttl = conf.max_cache_ttl or 120
    local ttl = max_ttl

    if type(incoming_payload.exp) == "number" then
        ttl = math.min(ttl, incoming_payload.exp - now - margin)
    end
    if exchanged_payload and type(exchanged_payload.exp) == "number" then
        ttl = math.min(ttl, exchanged_payload.exp - now - margin)
    end

    if cache and ttl >= 1 then
        local ok, set_err = cache:set(cache_key, exchanged_token, ttl)
        if not ok then
            core.log.warn("failed to cache erp exchanged token: ", set_err)
        end
    end

    release_lock()
    ctx.te_cache_status = "MISS"
    ngx.req.set_header("Authorization", "Bearer " .. exchanged_token)
end

function _M.header_filter(_conf, ctx)
    if ctx.te_cache_status then
        core.response.set_header("X-Token-Exchange-Cache", ctx.te_cache_status)
    end
end

return _M
