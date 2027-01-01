local core = require("apisix.core")
local http = require("resty.http")
local resty_lock = require("resty.lock")
local resty_sha256 = require("resty.sha256")
local resty_string = require("resty.string")
local cjson = require("cjson.safe")

local plugin_name = "condo-site-resolver"

local schema = {
    type = "object",
    properties = {
        central_resolve_base_url = { type = "string" },
        cache_ttl = { type = "integer", minimum = 1, default = 120 },
        timeout_ms = { type = "integer", minimum = 500, default = 5000 },
        ssl_verify = { type = "boolean", default = false },
        allow_local_dev_fallback = { type = "boolean", default = false },
        local_dev_fallback_site = { type = "string", default = "" },
        token_source = {
            type = "string",
            enum = { "access_token", "original_subject_token" },
            default = "access_token"
        },
        scope_cache_by_subject = { type = "boolean", default = false },
        skip_cache = { type = "boolean", default = false },
        enable_rest_resource_rewrite = { type = "boolean", default = true }
    },
    required = { "central_resolve_base_url" }
}

local _M = {
    version = 0.1,
    -- Runs after cors (4000), openid-connect (2599), and proxy-rewrite (1008)
    priority = 900,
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
            or status == 404 and "NotFound"
            or "BadGateway",
        code = code,
        message = message
    })
end

local function decode_jwt_payload(jwt)
    local dot1 = string.find(jwt, ".", 1, true)
    if not dot1 then
        return nil
    end
    local dot2 = string.find(jwt, ".", dot1 + 1, true)
    if not dot2 then
        return nil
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
        return nil
    end
    local payload = cjson.decode(decoded)
    if type(payload) ~= "table" then
        return nil
    end
    return payload
end

local function sha256_hex(value)
    local sha = resty_sha256:new()
    sha:update(value)
    return resty_string.to_hex(sha:final())
end

local function sanitize_host(raw)
    if type(raw) ~= "string" then
        return nil
    end
    local host = string.lower(string.gsub(raw, "^%s*(.-)%s*$", "%1"))
    if host == "" or #host > 253 or string.find(host, "..", 1, true) then
        return nil
    end
    if not string.match(host, "^[a-z0-9%.%-]+:?[0-9]*$") then
        return nil
    end
    return host
end

local function apply_resolved_site(ctx, site_name, cache_status)
    ctx.site_cache_status = cache_status
    ctx.var.upstream_host = site_name
    core.request.set_header(ctx, "Host", site_name)
end

local REST_RESOURCE_MAP = {
    owners = {
        param = "owner_id",
        methods = {
            GET = { rpc = "get_owner", upstream_method = nil },
            PUT = { rpc = "update_owner", upstream_method = ngx.HTTP_POST },
            PATCH = { rpc = "update_owner", upstream_method = ngx.HTTP_POST },
            DELETE = { rpc = "delete_owner", upstream_method = ngx.HTTP_POST }
        }
    },
    units = {
        param = "unit_id",
        methods = {
            GET = { rpc = "get_unit", upstream_method = nil },
            PUT = { rpc = "update_unit", upstream_method = ngx.HTTP_POST },
            PATCH = { rpc = "update_unit", upstream_method = ngx.HTTP_POST },
            DELETE = { rpc = "delete_unit", upstream_method = ngx.HTTP_POST }
        }
    }
}

local function apply_rest_resource_rewrite(ctx)
    local req_uri = ctx.var.uri
    if type(req_uri) ~= "string" then
        return nil
    end

    local m = ngx.re.match(req_uri, "^/v1/condo/(owners|units)/([^/]+)$", "jo")
    if not m then
        return nil
    end
    local resource, raw_id = m[1], m[2]
    if not resource or not raw_id or raw_id == "" then
        return nil
    end

    local spec = REST_RESOURCE_MAP[resource]
    local method = ngx.req.get_method()
    local target = spec and spec.methods[method]
    if not target then
        core.response.set_header("Content-Type", "application/json; charset=utf-8")
        return 405, cjson.encode({
            error = "MethodNotAllowed",
            code = "METHOD_NOT_ALLOWED",
            message = "Método HTTP no soportado para este recurso."
        })
    end

    local args = ngx.req.get_uri_args() or {}
    args[spec.param] = raw_id
    ngx.req.set_uri_args(args)
    if target.upstream_method then
        ngx.req.set_method(target.upstream_method)
        if method == "DELETE" then
            core.request.set_header(ctx, "Content-Type", nil)
        end
    end
    ctx.var.upstream_uri = "/api/method/condominium_management.api.v1."
        .. target.rpc
        .. "?"
        .. ngx.encode_args(args)
    return nil
end

local function query_central(conf, api_host, access_token)
    local httpc = http.new()
    httpc:set_timeout(conf.timeout_ms or 5000)

    local base = string.gsub(conf.central_resolve_base_url, "/+$", "")
    local url = base .. "/" .. api_host

    local res, err = httpc:request_uri(url, {
        method = "GET",
        headers = {
            ["Authorization"] = "Bearer " .. access_token,
            ["Accept"] = "application/json"
        },
        ssl_verify = conf.ssl_verify
    })

    if not res then
        core.log.error("condo-site-resolver central HTTP request failed (", url, "): ", err)
        return nil, 502, nil
    end

    if res.status == 200 then
        local data = cjson.decode(res.body)
        if type(data) ~= "table" or type(data.site) ~= "string" or data.site == "" then
            core.log.error("condo-site-resolver invalid JSON payload from Central: ", res.body)
            return nil, 502, nil
        end
        if data.status and data.status ~= "active" then
            return nil, 403, cjson.encode({
                error = "Forbidden",
                code = "CONDOMINIUM_INACTIVE",
                message = "El condominio no se encuentra activo en el Sistema Central."
            })
        end
        return data.site, 200, nil
    end

    if res.status == 401 or res.status == 403 or res.status == 404 then
        return nil, res.status, res.body
    end

    core.log.warn("condo-site-resolver unexpected Central status=", res.status, " host=", api_host)
    return nil, 502, nil
end

function _M.rewrite(conf, ctx)
    local resolve_token
    if conf.token_source == "original_subject_token" then
        resolve_token = ctx.original_subject_token
    else
        resolve_token = core.request.header(ctx, "X-Access-Token")
    end

    if type(resolve_token) ~= "string" or resolve_token == "" then
        return json_error(401, "MISSING_ACCESS_TOKEN", "Falta token JWT verificado en el gateway.")
    end

    if conf.enable_rest_resource_rewrite ~= false then
        local rest_status, rest_body = apply_rest_resource_rewrite(ctx)
        if rest_status then
            return rest_status, rest_body
        end
    end

    local api_host = sanitize_host(ctx.var.http_host)
    if not api_host then
        return json_error(400, "INVALID_HOST", "Cabecera Host inválida.")
    end

    if conf.skip_cache then
        local resolved_site, status, passthrough_body = query_central(conf, api_host, resolve_token)
        if resolved_site then
            apply_resolved_site(ctx, resolved_site, "BYPASS")
            return
        end
        if status == 401 or status == 403 or status == 404 then
            core.response.set_header("Content-Type", "application/json; charset=utf-8")
            return status, passthrough_body or cjson.encode({
                error = "Forbidden",
                code = "CONDOMINIUM_RESOLUTION_REJECTED",
                message = "El condominio no está autorizado o no existe en el Sistema Central."
            })
        end
        if conf.allow_local_dev_fallback and type(conf.local_dev_fallback_site) == "string" and conf.local_dev_fallback_site ~= "" then
            core.log.warn("condo-site-resolver Central unavailable (skip_cache); using local_dev_fallback_site=", conf.local_dev_fallback_site)
            apply_resolved_site(ctx, conf.local_dev_fallback_site, "DEV_FALLBACK")
            return
        end
        return json_error(
            502,
            "CENTRAL_DISCOVERY_UNAVAILABLE",
            "No se pudo resolver el Site del condominio contra el Sistema Central."
        )
    end

    local payload = decode_jwt_payload(resolve_token)
    local iss = (payload and type(payload.iss) == "string" and payload.iss) or "unknown"
    local sub = (payload and type(payload.sub) == "string" and payload.sub) or "unknown"

    local cache = ngx.shared.condo_site_cache
    local cache_scope = conf.scope_cache_by_subject and (iss .. "|" .. sub .. "|" .. api_host)
        or (iss .. "|" .. api_host)
    local cache_key = sha256_hex(cache_scope)

    if cache then
        local cached_site = cache:get(cache_key)
        if type(cached_site) == "string" and cached_site ~= "" then
            apply_resolved_site(ctx, cached_site, "HIT")
            return
        end
    end

    local lock, lock_err = resty_lock:new("condo_site_locks", {
        exptime = 10,
        timeout = 5
    })
    local locked = false
    if lock then
        local elapsed, err = lock:lock(cache_key)
        if elapsed then
            locked = true
        else
            core.log.warn("condo-site-resolver lock acquire failed: ", err)
        end
    else
        core.log.warn("condo-site-resolver lock init failed: ", lock_err)
    end

    local function release_lock()
        if locked and lock then
            local ok, uerr = lock:unlock()
            if not ok then
                core.log.warn("condo-site-resolver lock unlock failed: ", uerr)
            end
            locked = false
        end
    end

    if cache then
        local cached_after_lock = cache:get(cache_key)
        if type(cached_after_lock) == "string" and cached_after_lock ~= "" then
            release_lock()
            apply_resolved_site(ctx, cached_after_lock, "HIT")
            return
        end
    end

    local resolved_site, status, passthrough_body = query_central(conf, api_host, resolve_token)
    if resolved_site then
        if cache then
            local ttl = conf.cache_ttl or 120
            local ok, set_err = cache:set(cache_key, resolved_site, ttl)
            if not ok then
                core.log.warn("condo-site-resolver cache set failed: ", set_err)
            end
        end
        release_lock()
        apply_resolved_site(ctx, resolved_site, "MISS")
        return
    end

    release_lock()

    if status == 401 or status == 403 or status == 404 then
        core.response.set_header("Content-Type", "application/json; charset=utf-8")
        return status, passthrough_body or cjson.encode({
            error = "Forbidden",
            code = "CONDOMINIUM_RESOLUTION_REJECTED",
            message = "El condominio no está autorizado o no existe en el Sistema Central."
        })
    end

    if conf.allow_local_dev_fallback and type(conf.local_dev_fallback_site) == "string" and conf.local_dev_fallback_site ~= "" then
        core.log.warn("condo-site-resolver Central unavailable; using local_dev_fallback_site=", conf.local_dev_fallback_site)
        apply_resolved_site(ctx, conf.local_dev_fallback_site, "DEV_FALLBACK")
        return
    end

    return json_error(
        502,
        "CENTRAL_DISCOVERY_UNAVAILABLE",
        "No se pudo resolver el Site del condominio contra el Sistema Central."
    )
end

function _M.header_filter(_conf, ctx)
    if ctx.site_cache_status then
        core.response.set_header("X-Site-Resolve-Cache", ctx.site_cache_status)
    end
end

return _M
