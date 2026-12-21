#!/bin/sh
# Avvio dei quattro processi dello staging gratuito. Se uno termina, termina tutto (Render riavvia il container).
set -eu

export PASSO_CORE_HOST=127.0.0.1 PASSO_AI_HOST=127.0.0.1
export PASSO_AI_URL=http://127.0.0.1:8100 PASSO_CORE_INTERNAL_URL=http://127.0.0.1:8001
export PASSO_WEB_PORT="${PORT:-10000}"
mkdir -p /tmp/nginx
# Token di servizio solo interno al container: se non è dato, se ne genera uno a ogni avvio.
if [ -z "${PASSO_SERVICE_TOKEN:-}" ]; then
  PASSO_SERVICE_TOKEN="$(python -c 'import secrets; print(secrets.token_urlsafe(32))')"
  export PASSO_SERVICE_TOKEN
fi

envsubst '${PASSO_WEB_PORT} ${PASSO_CORE_HOST} ${PASSO_AUTH_UPSTREAM} ${PASSO_AUTH_HOST} ${PASSO_AUTH_APIKEY}' \
  < /etc/passo/site.conf.template | sed 's#access_log /var/log/nginx/access.log#access_log /dev/stdout#' \
  > /tmp/nginx/site.conf

# Solo se c'è PASSO_MIGRATION_DATABASE_URL: migrazioni, bucket e dati sintetici (ripetibile, non blocca l'avvio).
if [ -n "${PASSO_MIGRATION_DATABASE_URL:-}" ]; then
  python -m passo_db.staging_bootstrap || true
fi

python -m passo_ai & ai=$!
python -m passo_core & core=$!
python -m passo_worker & worker=$!
nginx -e /dev/stderr -c /etc/passo/nginx.conf -g 'daemon off;' & web=$!

trap 'kill $ai $core $worker $web 2>/dev/null' TERM INT
# Attende il primo processo che termina, poi ferma gli altri.
while kill -0 $ai && kill -0 $core && kill -0 $worker && kill -0 $web; do sleep 2; done 2>/dev/null
echo "un processo dello staging è terminato: arresto del container" >&2
kill $ai $core $worker $web 2>/dev/null || true
exit 1
