# ÁvilaSuite Condominios · Portal Launcher

Portal Launcher SPA del dominio `isolated` (Etapa E3 / tarea `A18`): acceso SSO único para operadores de una compañía gestora sobre `isolated/managers`, catálogo de condominios activos servido desde `avilasuite-central` (`managers-api` vía Apache APISIX + Token Exchange) y gestión de usuarios de la gestora para operadores con rol `user-manager`.

## Prerrequisitos

1. Red Docker externa compartida `avilasuite` creada (`docker network create avilasuite`).
2. `avilasuite-keycloak` levantado (`isolated.localhost:8081` para `isolated/managers` y `central.localhost:8080`).
3. `avilasuite-central` levantado (`http://localhost:9080` con `managers-api` y dominio registrado en `ÁvilaSuite Panel` con el `domain_id` correspondiente al despliegue `isolated`, por defecto `local-domain`).
4. Al menos un usuario creado en `isolated/managers` (desde `http://admin-isolated.localhost:8091/admin/master/console/`, asignándole opcionalmente el rol de realm `user-manager`).

## Inicio rápido en local (Docker Compose con Vite HMR)

Desde la raíz de `avilasuite-erp`:

```bash
# Opcional: personalizar variables copiando el ejemplo
cp apps/launcher/.env.example apps/launcher/.env

# Levantar el Launcher en http://localhost:3001 (red externa avilasuite)
docker compose -f docker-compose.launcher.yml up -d --build
```

- **Launcher SPA (dev HMR):** `http://localhost:3001`
- **Healthcheck:** `GET http://localhost:3001/health` → `200 ok`
- **Imagen de producción (Nginx estático):**
  ```bash
  docker build -f apps/launcher/Dockerfile apps/launcher
  ```

## Comandos de desarrollo local (`pnpm`)

Desde `apps/launcher`:

```bash
corepack pnpm install
corepack pnpm dev
corepack pnpm typecheck
corepack pnpm lint
corepack pnpm test
corepack pnpm build
```
