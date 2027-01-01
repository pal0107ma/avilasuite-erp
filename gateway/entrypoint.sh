#!/usr/bin/env bash
set -euo pipefail

export ISOLATED_KEYCLOAK_INTERNAL_URL="${ISOLATED_KEYCLOAK_INTERNAL_URL:-http://keycloak-isolated:8080}"
export ISOLATED_OIDC_REALM="${ISOLATED_OIDC_REALM:-managers}"
export ISOLATED_OIDC_CLIENT_ID="${ISOLATED_OIDC_CLIENT_ID:-api-gateway-client}"
export ISOLATED_OIDC_CLIENT_SECRET="${ISOLATED_OIDC_CLIENT_SECRET:-jwks-offline-only}"
export ERP_GATEWAY_SHARED_SECRET="${ERP_GATEWAY_SHARED_SECRET:-}"
export APISIX_CORS_ALLOW_ORIGINS="${APISIX_CORS_ALLOW_ORIGINS:-http://localhost:3001,http://localhost:3003}"
export APISIX_OIDC_SSL_VERIFY="${APISIX_OIDC_SSL_VERIFY:-false}"
export FRAPPE_UPSTREAM="${FRAPPE_UPSTREAM:-frontend:8080}"
export DEFAULT_FRAPPE_SITE="${DEFAULT_FRAPPE_SITE:-condominio1.localhost}"
export CENTRAL_MANAGERS_RESOLVE_URL="${CENTRAL_MANAGERS_RESOLVE_URL:-http://apisix:9080/v1/managers/condominiums/resolve}"
export CENTRAL_OWNERS_RESOLVE_URL="${CENTRAL_OWNERS_RESOLVE_URL:-http://apisix:9080/v1/owners/condominiums/resolve}"
export ISOLATED_OWNERS_REALM="${ISOLATED_OWNERS_REALM:-owners}"
export ISOLATED_OWNERS_API_GATEWAY_SECRET="${ISOLATED_OWNERS_API_GATEWAY_SECRET:-}"
export CENTRAL_OWNERS_LOCAL_DEV_ISSUER="${CENTRAL_OWNERS_LOCAL_DEV_ISSUER:-http://central.localhost:8080/realms/owners}"
export APISIX_ALLOW_LOCAL_DEV_ISSUER="${APISIX_ALLOW_LOCAL_DEV_ISSUER:-true}"
export APISIX_TOKEN_EXCHANGE_MAX_TTL="${APISIX_TOKEN_EXCHANGE_MAX_TTL:-120}"
export APISIX_INTROSPECTION_INTERVAL="${APISIX_INTROSPECTION_INTERVAL:-0}"
if [ "$APISIX_INTROSPECTION_INTERVAL" = "0" ]; then
  export APISIX_INTROSPECTION_CACHE_IGNORE="true"
else
  export APISIX_INTROSPECTION_CACHE_IGNORE="false"
fi
export SITE_RESOLVE_CACHE_TTL="${SITE_RESOLVE_CACHE_TTL:-120}"
export SITE_RESOLVE_TIMEOUT_MS="${SITE_RESOLVE_TIMEOUT_MS:-5000}"
export ALLOW_LOCAL_DEV_SITE_FALLBACK="${ALLOW_LOCAL_DEV_SITE_FALLBACK:-false}"

if [ -z "$ERP_GATEWAY_SHARED_SECRET" ]; then
  echo "[apisix-erp] ERP_GATEWAY_SHARED_SECRET is required." >&2
  exit 1
fi

yaml_escape() {
  local s="$1"
  s="${s//\\/\\\\}"
  s="${s//\"/\\\"}"
  printf '%s' "$s"
}

DISCOVERY_URL="${ISOLATED_KEYCLOAK_INTERNAL_URL%/}/realms/${ISOLATED_OIDC_REALM}/.well-known/openid-configuration"
OWNERS_DISCOVERY_URL="${ISOLATED_KEYCLOAK_INTERNAL_URL%/}/realms/${ISOLATED_OWNERS_REALM}/.well-known/openid-configuration"
OWNERS_TOKEN_URL="${ISOLATED_KEYCLOAK_INTERNAL_URL%/}/realms/${ISOLATED_OWNERS_REALM}/protocol/openid-connect/token"
OWNERS_INTROSPECT_URL="${ISOLATED_KEYCLOAK_INTERNAL_URL%/}/realms/${ISOLATED_OWNERS_REALM}/protocol/openid-connect/token/introspect"
OUT_FILE="/usr/local/apisix/conf/apisix.yaml"

cat <<EOF > "$OUT_FILE"
routes:
  - id: erp-gateway-health
    uri: /health
    methods:
      - GET
    plugins:
      proxy-rewrite:
        uri: /api/method/ping
        host: "$(yaml_escape "$DEFAULT_FRAPPE_SITE")"
    upstream:
      type: roundrobin
      nodes:
        "$(yaml_escape "$FRAPPE_UPSTREAM")": 1

  - id: erp-condo-ai-api
    uris:
      - /v1/condo/ai_*
    methods:
      - GET
      - POST
      - OPTIONS
    plugins:
      cors:
        allow_origins: "$(yaml_escape "$APISIX_CORS_ALLOW_ORIGINS")"
        allow_methods: "GET,POST,OPTIONS"
        allow_headers: "Authorization,Content-Type"
        expose_headers: "Content-Disposition,Content-Type,Content-Length,X-Site-Resolve-Cache"
        max_age: 600
        allow_credential: true
      openid-connect:
        client_id: "$(yaml_escape "$ISOLATED_OIDC_CLIENT_ID")"
        client_secret: "$(yaml_escape "$ISOLATED_OIDC_CLIENT_SECRET")"
        discovery: "$(yaml_escape "$DISCOVERY_URL")"
        bearer_only: true
        use_jwks: true
        realm: "$(yaml_escape "$ISOLATED_OIDC_REALM")"
        set_access_token_header: true
        set_userinfo_header: false
        set_id_token_header: false
        ssl_verify: ${APISIX_OIDC_SSL_VERIFY}
      limit-count:
        count: 30
        time_window: 60
        key_type: "var"
        key: "http_x_access_token"
        policy: "local"
        rejected_code: 429
        rejected_msg: '{"error":"TooManyRequests","code":"AI_RATE_LIMIT_EXCEEDED","message":"Demasiadas consultas al asistente de IA. Espera un momento e intenta nuevamente."}'
      proxy-rewrite:
        regex_uri:
          - "^/v1/condo/(.*)$"
          - "/api/method/condominium_management.api.v1.\$1"
        headers:
          set:
            X-Avila-Gateway-Secret: "$(yaml_escape "$ERP_GATEWAY_SHARED_SECRET")"
            X-Avila-Auth-Realm: "managers"
          remove:
            - Authorization
            - Cookie
      condo-site-resolver:
        central_resolve_base_url: "$(yaml_escape "$CENTRAL_MANAGERS_RESOLVE_URL")"
        cache_ttl: ${SITE_RESOLVE_CACHE_TTL}
        timeout_ms: ${SITE_RESOLVE_TIMEOUT_MS}
        ssl_verify: ${APISIX_OIDC_SSL_VERIFY}
        allow_local_dev_fallback: ${ALLOW_LOCAL_DEV_SITE_FALLBACK}
        local_dev_fallback_site: "$(yaml_escape "$DEFAULT_FRAPPE_SITE")"
    upstream:
      type: roundrobin
      pass_host: pass
      timeout:
        connect: 10
        send: 120
        read: 120
      nodes:
        "$(yaml_escape "$FRAPPE_UPSTREAM")": 1

  - id: erp-condo-api-dynamic
    uris:
      - /v1/condo/*
    methods:
      - GET
      - POST
      - PUT
      - PATCH
      - DELETE
      - OPTIONS
    plugins:
      cors:
        allow_origins: "$(yaml_escape "$APISIX_CORS_ALLOW_ORIGINS")"
        allow_methods: "GET,POST,PUT,PATCH,DELETE,OPTIONS"
        allow_headers: "Authorization,Content-Type"
        expose_headers: "Content-Disposition,Content-Type,Content-Length,X-Site-Resolve-Cache"
        max_age: 600
        allow_credential: true
      openid-connect:
        client_id: "$(yaml_escape "$ISOLATED_OIDC_CLIENT_ID")"
        client_secret: "$(yaml_escape "$ISOLATED_OIDC_CLIENT_SECRET")"
        discovery: "$(yaml_escape "$DISCOVERY_URL")"
        bearer_only: true
        use_jwks: true
        realm: "$(yaml_escape "$ISOLATED_OIDC_REALM")"
        set_access_token_header: true
        set_userinfo_header: false
        set_id_token_header: false
        ssl_verify: ${APISIX_OIDC_SSL_VERIFY}
      proxy-rewrite:
        regex_uri:
          - "^/v1/condo/(.*)$"
          - "/api/method/condominium_management.api.v1.\$1"
        headers:
          set:
            X-Avila-Gateway-Secret: "$(yaml_escape "$ERP_GATEWAY_SHARED_SECRET")"
            X-Avila-Auth-Realm: "managers"
          remove:
            - Authorization
            - Cookie
      condo-site-resolver:
        central_resolve_base_url: "$(yaml_escape "$CENTRAL_MANAGERS_RESOLVE_URL")"
        cache_ttl: ${SITE_RESOLVE_CACHE_TTL}
        timeout_ms: ${SITE_RESOLVE_TIMEOUT_MS}
        ssl_verify: ${APISIX_OIDC_SSL_VERIFY}
        allow_local_dev_fallback: ${ALLOW_LOCAL_DEV_SITE_FALLBACK}
        local_dev_fallback_site: "$(yaml_escape "$DEFAULT_FRAPPE_SITE")"
    upstream:
      type: roundrobin
      pass_host: pass
      nodes:
        "$(yaml_escape "$FRAPPE_UPSTREAM")": 1
EOF

if [ -n "$ISOLATED_OWNERS_API_GATEWAY_SECRET" ] && [[ "$ISOLATED_OWNERS_API_GATEWAY_SECRET" != replace-with-* ]]; then
cat <<EOF >> "$OUT_FILE"

  - id: erp-owners-verify-membership
    uris:
      - /v1/owners/verify-membership
    methods:
      - GET
      - OPTIONS
    plugins:
      cors:
        allow_origins: "*"
        allow_methods: "GET,OPTIONS"
        allow_headers: "Authorization,Content-Type"
        expose_headers: "X-Site-Resolve-Cache,X-Token-Exchange-Cache"
        max_age: 600
        allow_credential: false
      limit-count:
        count: 20
        time_window: 60
        key_type: "var"
        key: "http_x_userinfo"
        policy: "local"
        rejected_code: 429
        rejected_msg: '{"error":"TooManyRequests","code":"RATE_LIMIT_EXCEEDED","message":"Demasiadas verificaciones de pertenencia. Intenta nuevamente en un minuto."}'
      keycloak-token-exchange:
        token_endpoint: "$(yaml_escape "$OWNERS_TOKEN_URL")"
        client_id: "$(yaml_escape "$ISOLATED_OIDC_CLIENT_ID")"
        client_secret: "$(yaml_escape "$ISOLATED_OWNERS_API_GATEWAY_SECRET")"
        subject_issuer: "central-owners"
        allow_local_dev_issuer: ${APISIX_ALLOW_LOCAL_DEV_ISSUER}
        local_dev_issuer: "$(yaml_escape "$CENTRAL_OWNERS_LOCAL_DEV_ISSUER")"
        max_cache_ttl: ${APISIX_TOKEN_EXCHANGE_MAX_TTL}
        min_exp_margin: 10
        timeout_ms: ${SITE_RESOLVE_TIMEOUT_MS}
        ssl_verify: ${APISIX_OIDC_SSL_VERIFY}
      openid-connect:
        client_id: "$(yaml_escape "$ISOLATED_OIDC_CLIENT_ID")"
        client_secret: "$(yaml_escape "$ISOLATED_OWNERS_API_GATEWAY_SECRET")"
        discovery: "$(yaml_escape "$OWNERS_DISCOVERY_URL")"
        introspection_endpoint: "$(yaml_escape "$OWNERS_INTROSPECT_URL")"
        introspection_endpoint_auth_method: "client_secret_basic"
        introspection_interval: ${APISIX_INTROSPECTION_INTERVAL}
        introspection_cache_ignore: ${APISIX_INTROSPECTION_CACHE_IGNORE}
        bearer_only: true
        use_jwks: false
        realm: "$(yaml_escape "$ISOLATED_OWNERS_REALM")"
        set_access_token_header: true
        set_userinfo_header: true
        set_id_token_header: false
        ssl_verify: ${APISIX_OIDC_SSL_VERIFY}
      proxy-rewrite:
        uri: "/api/method/condominium_management.api.owners.verify_membership"
        headers:
          set:
            X-Avila-Gateway-Secret: "$(yaml_escape "$ERP_GATEWAY_SHARED_SECRET")"
            X-Avila-Auth-Realm: "owners"
          remove:
            - Authorization
            - Cookie
      condo-site-resolver:
        central_resolve_base_url: "$(yaml_escape "$CENTRAL_OWNERS_RESOLVE_URL")"
        token_source: "original_subject_token"
        scope_cache_by_subject: true
        skip_cache: true
        enable_rest_resource_rewrite: false
        cache_ttl: ${SITE_RESOLVE_CACHE_TTL}
        timeout_ms: ${SITE_RESOLVE_TIMEOUT_MS}
        ssl_verify: ${APISIX_OIDC_SSL_VERIFY}
        allow_local_dev_fallback: ${ALLOW_LOCAL_DEV_SITE_FALLBACK}
        local_dev_fallback_site: "$(yaml_escape "$DEFAULT_FRAPPE_SITE")"
    upstream:
      type: roundrobin
      pass_host: pass
      nodes:
        "$(yaml_escape "$FRAPPE_UPSTREAM")": 1

  - id: erp-owners-api-dynamic
    uris:
      - /v1/owners/*
    methods:
      - GET
      - POST
      - OPTIONS
    plugins:
      cors:
        allow_origins: "*"
        allow_methods: "GET,POST,OPTIONS"
        allow_headers: "Authorization,Content-Type"
        expose_headers: "Content-Disposition,Content-Type,Content-Length,X-Site-Resolve-Cache,X-Token-Exchange-Cache"
        max_age: 600
        allow_credential: false
      limit-count:
        count: 120
        time_window: 60
        key_type: "var"
        key: "http_x_userinfo"
        policy: "local"
        rejected_code: 429
        rejected_msg: '{"error":"TooManyRequests","code":"RATE_LIMIT_EXCEEDED","message":"Límite de solicitudes excedido. Intenta nuevamente en un momento."}'
      keycloak-token-exchange:
        token_endpoint: "$(yaml_escape "$OWNERS_TOKEN_URL")"
        client_id: "$(yaml_escape "$ISOLATED_OIDC_CLIENT_ID")"
        client_secret: "$(yaml_escape "$ISOLATED_OWNERS_API_GATEWAY_SECRET")"
        subject_issuer: "central-owners"
        allow_local_dev_issuer: ${APISIX_ALLOW_LOCAL_DEV_ISSUER}
        local_dev_issuer: "$(yaml_escape "$CENTRAL_OWNERS_LOCAL_DEV_ISSUER")"
        max_cache_ttl: ${APISIX_TOKEN_EXCHANGE_MAX_TTL}
        min_exp_margin: 10
        timeout_ms: ${SITE_RESOLVE_TIMEOUT_MS}
        ssl_verify: ${APISIX_OIDC_SSL_VERIFY}
      openid-connect:
        client_id: "$(yaml_escape "$ISOLATED_OIDC_CLIENT_ID")"
        client_secret: "$(yaml_escape "$ISOLATED_OWNERS_API_GATEWAY_SECRET")"
        discovery: "$(yaml_escape "$OWNERS_DISCOVERY_URL")"
        introspection_endpoint: "$(yaml_escape "$OWNERS_INTROSPECT_URL")"
        introspection_endpoint_auth_method: "client_secret_basic"
        introspection_interval: ${APISIX_INTROSPECTION_INTERVAL}
        introspection_cache_ignore: ${APISIX_INTROSPECTION_CACHE_IGNORE}
        bearer_only: true
        use_jwks: false
        realm: "$(yaml_escape "$ISOLATED_OWNERS_REALM")"
        set_access_token_header: true
        set_userinfo_header: true
        set_id_token_header: false
        ssl_verify: ${APISIX_OIDC_SSL_VERIFY}
      proxy-rewrite:
        regex_uri:
          - "^/v1/owners/(.*)$"
          - "/api/method/condominium_management.api.owners.\$1"
        headers:
          set:
            X-Avila-Gateway-Secret: "$(yaml_escape "$ERP_GATEWAY_SHARED_SECRET")"
            X-Avila-Auth-Realm: "owners"
          remove:
            - Authorization
            - Cookie
      condo-site-resolver:
        central_resolve_base_url: "$(yaml_escape "$CENTRAL_OWNERS_RESOLVE_URL")"
        token_source: "original_subject_token"
        scope_cache_by_subject: true
        skip_cache: true
        enable_rest_resource_rewrite: false
        cache_ttl: ${SITE_RESOLVE_CACHE_TTL}
        timeout_ms: ${SITE_RESOLVE_TIMEOUT_MS}
        ssl_verify: ${APISIX_OIDC_SSL_VERIFY}
        allow_local_dev_fallback: ${ALLOW_LOCAL_DEV_SITE_FALLBACK}
        local_dev_fallback_site: "$(yaml_escape "$DEFAULT_FRAPPE_SITE")"
    upstream:
      type: roundrobin
      pass_host: pass
      nodes:
        "$(yaml_escape "$FRAPPE_UPSTREAM")": 1
EOF
  OWNERS_STATUS="enabled (Token Exchange -> ${ISOLATED_OWNERS_REALM}, resolve=${CENTRAL_OWNERS_RESOLVE_URL})"
else
  OWNERS_STATUS="disabled (set ISOLATED_OWNERS_API_GATEWAY_SECRET to enable /v1/owners/*)"
  echo "[apisix-erp] WARNING: ISOLATED_OWNERS_API_GATEWAY_SECRET not configured; /v1/owners/* routes skipped." >&2
fi

printf '\n#END\n' >> "$OUT_FILE"

echo "[apisix-erp] Generated ${OUT_FILE} (managers resolve=${CENTRAL_MANAGERS_RESOLVE_URL}, owners=${OWNERS_STATUS}, ttl=${SITE_RESOLVE_CACHE_TTL}s, fallback=${ALLOW_LOCAL_DEV_SITE_FALLBACK})"
exec /docker-entrypoint.sh docker-start
