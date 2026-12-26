# Passo · staging su un solo web service gratuito di Render (Fase 6b). Un container con quattro processi:
# nginx (unico ingresso, porta $PORT), passo-core, passo-ai e passo-worker, che si parlano su 127.0.0.1.
# Con PASSO_AUTH_SECRET (database su Neon) se ne aggiunge un quinto: Supabase Auth (GoTrue), stessa versione di compose.
# Né l'API interna del core né passo-ai sono raggiungibili da fuori. Se un processo termina, termina il container
# e Render lo riavvia. Variabili e passi: docs/Staging_Render_gratuito.md.
#   docker build -f docker/staging.Dockerfile -t passo/staging .

FROM node:22-alpine AS web
WORKDIR /web
COPY apps/web/package.json apps/web/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY apps/web/tsconfig.json apps/web/vite.config.ts apps/web/index.html ./
COPY apps/web/public public
COPY apps/web/src src
RUN npx tsc --noEmit && npx vite build

# Base nginx ufficiale (Debian, con envsubst) e Python 3.12 gestito da uv: nessun pacchetto di sistema da installare.
FROM nginx:1.27
COPY --from=ghcr.io/astral-sh/uv:0.11.32 /uv /usr/local/bin/uv
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_INSTALL_DIR=/opt/python \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH \
    PASSO_SYNTHETIC_DIR=/app/synthetic
RUN uv python install 3.12
WORKDIR /app
COPY pyproject.toml uv.lock ./
COPY packages packages
COPY services services
COPY db db
COPY eval eval
RUN uv sync --frozen --no-dev --no-editable --python 3.12 --package passo-core \
    && uv sync --frozen --no-dev --no-editable --inexact --package passo-ai \
    && uv sync --frozen --no-dev --no-editable --inexact --package passo-worker \
    && uv sync --frozen --no-dev --no-editable --inexact --package passo-db \
    && useradd --system --uid 10001 passo
COPY --chown=root:root synthetic /app/synthetic
COPY --from=web /web/dist /usr/share/nginx/html
COPY apps/web/nginx.conf.template /etc/passo/site.conf.template
COPY docker/staging/nginx.conf /etc/passo/nginx.conf
COPY docker/staging/auth-admin.conf /etc/nginx/passo.d/auth-admin.conf
COPY --from=supabase/gotrue:v2.186.0 /usr/local/bin/auth /usr/local/bin/gotrue
COPY --from=supabase/gotrue:v2.186.0 /usr/local/etc/auth/migrations /usr/local/etc/auth/migrations
COPY docker/staging/start.sh /usr/local/bin/passo-staging
USER passo
ENTRYPOINT []
EXPOSE 10000
CMD ["passo-staging"]
