# Interfaccia web: build statica servita da nginx, con proxy verso passo-core sulla stessa origine.
# Il bundle non contiene file .replay.json né trascrizioni: le serve solo il core.
FROM node:22-alpine AS build
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY tsconfig.json vite.config.ts index.html ./
COPY public public
COPY src src
RUN npx tsc --noEmit && npx vite build

FROM nginx:1.27-alpine
# Modello con variabili: l'entrypoint dell'immagine lo scrive in /etc/nginx/conf.d/default.conf all'avvio.
COPY nginx.conf.template /etc/nginx/templates/default.conf.template
# Valori del locale (compose); lo staging li sovrascrive (render.yaml).
ENV PASSO_WEB_PORT=8080 \
    PASSO_CORE_HOST=core \
    PASSO_AUTH_UPSTREAM=http://auth:9999/ \
    PASSO_AUTH_HOST=auth:9999 \
    PASSO_AUTH_APIKEY= \
    NGINX_ENVSUBST_FILTER=^PASSO_
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 8080
