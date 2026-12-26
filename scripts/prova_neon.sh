#!/usr/bin/env bash
# Lo staging completo in locale, come girerebbe su Render con Neon: container unico con Supabase Auth dentro,
# PostgreSQL 17 senza pgmq e senza superutente, archivio S3 (versitygw) in https. Nessun servizio esterno.
#   scripts/prova_neon.sh            costruisce l'immagine e prova tutto
#   IMAGE=passo/staging scripts/prova_neon.sh   usa un'immagine già costruita
# Usa la rete dell'host (Linux) e le porte 9999, 10000, 55434, 7444, 8000, 8001 e 8100.
set -euo pipefail
cd "$(dirname "$0")/.."
tmp="$(mktemp -d)"
owner="postgresql://neondb_owner:solo-prova-locale@127.0.0.1:55434/neondb"
cleanup() {
  code=$?
  [ "$code" = 0 ] || docker logs prova-staging 2>&1 | tail -60 || true
  docker rm -f prova-staging prova-neon prova-s3 >/dev/null 2>&1 || true
  rm -rf "$tmp"
  exit "$code"
}
trap cleanup EXIT

if [ -z "${IMAGE:-}" ]; then
  IMAGE=passo/staging:prova
  docker build -q -f docker/staging.Dockerfile -t "$IMAGE" .
fi

docker run -d --name prova-neon -e POSTGRES_PASSWORD=solo-prova-locale -p 127.0.0.1:55434:5432 postgres:17 >/dev/null
openssl req -x509 -newkey rsa:2048 -nodes -keyout "$tmp/key.pem" -out "$tmp/cert.pem" -days 2 -subj /CN=localhost \
  -addext subjectAltName=DNS:localhost 2>/dev/null
chmod 755 "$tmp" && chmod 644 "$tmp"/*.pem
docker run -d --name prova-s3 --network host -e ROOT_ACCESS_KEY=prova -e ROOT_SECRET_KEY=solo-prova-locale \
  -v "$tmp:/tls:ro" versity/versitygw:v1.12.0 --port 127.0.0.1:7444 --cert /tls/cert.pem --key /tls/key.pem \
  --region eu-central-1 posix /tmp >/dev/null
until docker exec prova-neon pg_isready -q -h 127.0.0.1 -U postgres; do sleep 0.5; done
# Gli stessi privilegi che Neon dà al proprietario del progetto: niente superutente.
docker exec -i prova-neon psql -q -U postgres -v ON_ERROR_STOP=1 <<'SQL'
CREATE ROLE neondb_owner LOGIN PASSWORD 'solo-prova-locale' CREATEDB CREATEROLE REPLICATION BYPASSRLS;
CREATE DATABASE neondb OWNER neondb_owner;
SQL

start() {
  docker rm -f prova-staging >/dev/null 2>&1 || true
  docker run -d --name prova-staging --network host --memory 512m -v "$tmp:/tls:ro" -e SSL_CERT_FILE=/tls/cert.pem \
    -e PORT=10000 -e PASSO_ENV=staging -e PASSO_AI_MODE=REPLAY \
    -e PASSO_CORE_DATABASE_URL=postgresql://passo_core:prova-core-0123456789abcdef@127.0.0.1:55434/neondb \
    -e PASSO_WORKER_DATABASE_URL=postgresql://passo_worker:prova-worker-0123456789abcdef@127.0.0.1:55434/neondb \
    -e PASSO_AUTH_SECRET=prova-auth-0123456789abcdef0123456789 \
    -e PASSO_URL_SIGNING_SECRET=prova-url-0123456789abcdef0123456789 \
    -e PASSO_BLOB_BACKEND=s3 -e PASSO_S3_ENDPOINT=https://localhost:7444 -e PASSO_S3_REGION=eu-central-1 \
    -e PASSO_S3_ACCESS_KEY_ID=prova -e PASSO_S3_SECRET_ACCESS_KEY=solo-prova-locale \
    -e PASSO_HOUSEHOLD_INVITES=adulto@passo.test "$@" "$IMAGE" >/dev/null
  for _ in $(seq 90); do
    curl -sf -o /dev/null http://127.0.0.1:10000/readyz && return 0
    sleep 1
  done
  echo "lo staging non è pronto" >&2
  return 1
}
expect() { # etichetta, codice atteso, argomenti di curl
  local got; got="$(curl -s -o /dev/null -w '%{http_code}' "${@:3}")"
  [ "$got" = "$2" ] || { echo "NO  $1 · HTTP $got, atteso $2"; exit 1; }
  echo "OK  $1"
}

echo "— primo avvio, con la preparazione del database"
start -e PASSO_MIGRATION_DATABASE_URL="$owner" -e PASSO_DEMO_PASSWORD=prova-demo-0001 \
  -e PASSO_ACCOUNT_EMAIL=Adulto@passo.test -e PASSO_ACCOUNT_PASSWORD=prova-adulto-0001
docker logs prova-staging 2>&1 | grep -q "bootstrap staging: completato"
echo "— secondo avvio, senza i segreti della preparazione"
start
PASSO_STAGING_URL=http://127.0.0.1:10000 PASSO_DEMO_PASSWORD=prova-demo-0001 \
  uv run python scripts/staging_smoke.py --load 5
json='content-type: application/json'
expect "accesso dell'adulto" 200 -H "$json" -d '{"email":"adulto@passo.test","password":"prova-adulto-0001"}' \
  "http://127.0.0.1:10000/auth/v1/token?grant_type=password"
expect "iscrizioni chiuse" 422 -H "$json" -d '{"email":"x@passo.test","password":"prova-altro-0001"}' \
  http://127.0.0.1:10000/auth/v1/signup
expect "amministrazione degli account chiusa" 404 http://127.0.0.1:10000/auth/v1/admin/users
echo "Prova con un Postgres come Neon: tutto a posto"
