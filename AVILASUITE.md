# ÁvilaSuite ERP (`avilasuite-erp`) — Guía Operativa Docker

Este repositorio conserva intactos los archivos upstream de `frappe_docker` (`compose.yaml`, `overrides/`, `images/`, `example.env`) y añade dos stacks desacoplados para el dominio `isolated`:

- **`docker-compose.launcher.yml`** → Portal Launcher React/MUI v7 (`apps/launcher`) en `:3001`.
- **`docker-compose.panel.yml`** → Panel Web del Condominio React/MUI v7 (`apps/condo-panel`) en `:3003`.
- **`docker-compose.frappe.yml`** → Stack de Frappe/ERPNext con **MariaDB 11.8**, **Redis 8.6** (`redis-cache` + `redis-queue`), **MinIO** (`minio` + `minio-init`) y **Apache APISIX ERP** (`apisix-erp` con JWKS sin roles) en `:9081`, `:8082`, `:9000` y `:9001`.

## Mapa de puertos locales (sin colisiones en el ecosistema)

| Stack | Servicio | Puerto local | Red Docker |
| :--- | :--- | :--- | :--- |
| `avilasuite-keycloak` | `nginx-central` / `nginx-isolated` | `8080` / `8081` | `avilasuite` |
| `avilasuite-keycloak` | `keycloak-central` / `keycloak-isolated` (`master`) | `8090` / `8091` | `avilasuite` |
| `avilasuite-central` | `apisix` / `panel-web` | `9080` / `3002` | `avilasuite` |
| `avilasuite-erp` (Launcher) | `launcher-web` (Vite HMR) | `3001` | `avilasuite` |
| `avilasuite-erp` (Panel) | `condo-panel-web` (Vite HMR) | `3003` | `avilasuite` |
| `avilasuite-erp` (Frappe) | `apisix-erp` (Gateway JWKS) | `9081` | `avilasuite` + `frappe-internal` |
| `avilasuite-erp` (Frappe) | `frontend` (Nginx Frappe) | `8082` | `avilasuite` + `frappe-internal` |
| `avilasuite-erp` (Frappe) | `minio` (API S3 / Consola web) | `127.0.0.1:9000` / `127.0.0.1:9001` | `frappe-internal` |
| `avilasuite-erp` (Frappe) | `db`, `redis-cache`, `redis-queue`, `backend`, `websocket`, `workers` | *(solo internos)* | `frappe-internal` |

## Prerrequisito: red externa `avilasuite`

```bash
docker network create avilasuite
```

## 1. Levantar Frappe + MariaDB + Redis + MinIO

```bash
# Copiar variables de ejemplo (no subir .env.frappe a Git)
cp .env.frappe.example .env.frappe
# Edita DB_PASSWORD y MINIO_ROOT_PASSWORD en .env.frappe

# Levantar el stack de Frappe construyendo la imagen delgada con condominium_management
docker compose -f docker-compose.frappe.yml --env-file .env.frappe up -d --build

# Verificar estado (configurator y minio-init deben terminar con Exited 0; db/redis/minio healthy)
docker compose -f docker-compose.frappe.yml --env-file .env.frappe ps -a
```

- **Frappe Frontend:** `http://localhost:8082` (enruta por cabecera `Host` para soportar múltiples Sites)
- **Consola MinIO:** `http://127.0.0.1:9001` (buckets privados creados automáticamente: `avilasuite-files` y `avilasuite-backups`)
- **Endpoint S3 interno desde Frappe (`backend`/`workers`):** `http://minio:9000`

### Crear un Site e instalar ERPNext + `condominium_management`

```bash
docker compose -f docker-compose.frappe.yml --env-file .env.frappe \
  exec backend bench new-site condominio1.localhost \
  --mariadb-user-host-login-scope='%' \
  --install-app erpnext

docker compose -f docker-compose.frappe.yml --env-file .env.frappe \
  exec backend bench --site condominio1.localhost install-app condominium_management

docker compose -f docker-compose.frappe.yml --env-file .env.frappe \
  exec backend bench --site condominio1.localhost list-apps
```

### Cambiar imagen base o versión

Ajusta `BASE_FRAPPE_IMAGE`, `FRAPPE_IMAGE` y `FRAPPE_TAG` en `.env.frappe` y reconstruye con `docker compose -f docker-compose.frappe.yml --env-file .env.frappe up -d --build`.

## 2. Levantar el Portal Launcher

Consulta [apps/launcher/README.md](apps/launcher/README.md) o ejecuta:

```bash
docker compose -f docker-compose.launcher.yml up -d --build
```
