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
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html
EXPOSE 8080
