# ÁvilaSuite — Panel Web del Condominio (`apps/condo-panel`)

SPA administrativa en React 18 + Vite 6 + TypeScript + MUI v7 que consume la API financiera y de RRHH/LOTTT de `condominium_management` a través de **Apache APISIX ERP** (`:9081`) autenticado por JWT Bearer vía **JWKS** (`keycloak-isolated`, realm `managers`).

## Descubrimiento dinámico contra `avilasuite-central`

Un único build/contenedor sirve todos los `panel-<idpanel>.avilasuite.com` de la gestora sin archivos de configuración estáticos:

1. Tras iniciar sesión SSO, `CondoDiscoveryContext` consulta `GET ${VITE_MANAGERS_API_URL}/condominiums/resolve/${window.location.host}` con el Bearer JWT del usuario.
2. `avilasuite-central` valida que la gestora (`domain_id`) y el condominio estén activos y devuelve `{ id, name, rif, panel_url, api_base, site }`, almacenado en React Context y `sessionStorage`.
3. Todas las peticiones ERP se dirigen a `${api_base}/v1/condo/*`, donde el plugin Lua `condo-site-resolver.lua` en `apisix-erp` resuelve y cachea (`lua_shared_dict`, 120 s) el `site` interno hacia Frappe `frontend:8080`.

## Desarrollo local

```bash
# Desde avilasuite-erp/
docker compose -f docker-compose.panel.yml up -d --build
```

- Panel web: `http://localhost:3003`
- Healthcheck: `http://localhost:3003/health`
- Gateway APISIX ERP: `http://localhost:9081/v1/condo/*`
