FROM node:20.19.0-alpine AS build
WORKDIR /app

RUN corepack enable && corepack prepare pnpm@9.15.4 --activate

COPY package.json pnpm-lock.yaml* ./

RUN pnpm install --frozen-lockfile --network-concurrency 4

COPY . .

ARG VITE_MANAGERS_API_URL=http://localhost:9080/v1/managers
ARG VITE_ALLOW_LOCAL_FALLBACK=false
ARG VITE_ERP_API_URL=http://localhost:9081
ARG VITE_KEYCLOAK_AUTHORITY=http://isolated.localhost:8081/realms/managers
ARG VITE_KEYCLOAK_CLIENT_ID=web-app-client
ARG VITE_PANEL_BASE_URL=http://localhost:3003
ARG VITE_LAUNCHER_BASE_URL=http://localhost:3001

ENV VITE_MANAGERS_API_URL=$VITE_MANAGERS_API_URL \
    VITE_ALLOW_LOCAL_FALLBACK=$VITE_ALLOW_LOCAL_FALLBACK \
    VITE_ERP_API_URL=$VITE_ERP_API_URL \
    VITE_KEYCLOAK_AUTHORITY=$VITE_KEYCLOAK_AUTHORITY \
    VITE_KEYCLOAK_CLIENT_ID=$VITE_KEYCLOAK_CLIENT_ID \
    VITE_PANEL_BASE_URL=$VITE_PANEL_BASE_URL \
    VITE_LAUNCHER_BASE_URL=$VITE_LAUNCHER_BASE_URL

RUN pnpm build

FROM nginx:1.27.4-alpine AS runtime
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /app/dist /usr/share/nginx/html
EXPOSE 80
