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
        expose_headers: "Content-Disposition,X-Site-Resolve-Cache"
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

#END
EOF

echo "[apisix-erp] Generated ${OUT_FILE} (dynamic site discovery via ${CENTRAL_MANAGERS_RESOLVE_URL}, ttl=${SITE_RESOLVE_CACHE_TTL}s, fallback=${ALLOW_LOCAL_DEV_SITE_FALLBACK})"
exec /docker-entrypoint.sh docker-start
