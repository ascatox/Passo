# Staging sul piano gratuito di Render · guida

21 dicembre 2026 · Variante senza carta di credito della guida `docs/Staging_Render.md`. Il piano gratuito di Render
offre solo web service pubblici: niente servizi privati, worker né dischi, e i servizi gratuiti non ricevono
traffico dalla rete interna. Per questo lo staging gratuito è **un solo web service** con quattro processi nello
stesso container (`docker/staging.Dockerfile`):

```
iPad ── https ──▶ passo-staging (web service gratuito, porta $PORT)
                    nginx ─┬─ /v1, /readyz ─▶ passo-core 127.0.0.1:8000
                           └─ /auth/v1 ─────▶ Supabase Auth
                    passo-worker ─▶ passo-core 127.0.0.1:8001 e passo-ai 127.0.0.1:8100
                    passo-core, passo-worker, passo-ai ─▶ Supabase (Session pooler)
```

API interna del core e passo-ai restano raggiungibili solo dentro il container. Il registro della spesa del modello
sta nel database (tabella `ai.spend_month`, ruolo `passo_ai` che vede solo quella), così il tetto regge anche
quando il servizio si addormenta.

Limiti del gratuito: il servizio si addormenta dopo 15 minuti senza visite e al risveglio impiega circa un minuto;
512 MB di memoria (il container ne usa circa 180 a riposo); 750 ore al mese per tutto il workspace, che bastano per
un servizio sempre acceso. Supabase Free va in pausa dopo una settimana senza attività.

## 1. Supabase e database

Senza Mac (anche da iPad): il container prepara da solo il database al primo avvio se trova
`PASSO_MIGRATION_DATABASE_URL`, la stringa dell'utente `postgres` di Supabase via Session pooler:

```
PASSO_MIGRATION_DATABASE_URL=postgresql://postgres.<ref>:<password del database>@<host-pooler>:5432/postgres
PASSO_DEMO_PASSWORD=<password degli account sintetici>
```

All'avvio esegue, in modo ripetibile: migrazioni, creazione dei ruoli `passo_core`, `passo_worker`, `passo_ai` con
le password prese dalle stringhe `PASSO_*_DATABASE_URL`, bucket privato `sources`, dati sintetici e account
sintetici in Supabase Auth. Nel log di Render cerca `bootstrap staging: completato`. Poi **togli**
`PASSO_MIGRATION_DATABASE_URL` da Render: la password dell'amministratore non deve restare nel servizio.
Rimettila solo quando servono nuove migrazioni.

Finché la preparazione non riesce, nginx risponde ma core, ai e worker restano fermi e il tentativo si ripete ogni
10 minuti (`PASSO_BOOTSTRAP_RETRY_S`). Così non si tiene attivo il blocco del pooler di Supabase, che scatta dopo
troppi accessi falliti (`ECIRCUITBREAKER`) e si scioglie da solo dopo qualche minuto senza tentativi.

In alternativa dal Mac, come nei passi 1 e 2 di `docs/Staging_Render.md` (con in più `PASSO_AI_DB_PASSWORD`):

```bash
make staging-migrate
make staging-seed
```

## 2. Render · New > Web Service

| Campo | Valore |
|---|---|
| Source | repository `ascatox/passo`, ramo `main` |
| Name | `passo-staging` |
| Language / Runtime | **Docker** (non Python: con Docker non serve lo Start Command) |
| Region | Frankfurt (EU Central) |
| Root Directory | vuoto |
| Dockerfile Path | `./docker/staging.Dockerfile` |
| Docker Build Context Directory | `.` |
| Docker Command | vuoto |
| Instance Type | **Free** |
| Health Check Path (Advanced) | `/` |
| Auto-Deploy | On Commit (o «After CI checks pass») |

## 3. Variabili d'ambiente

In Environment > Add from .env incolla questo blocco, poi sostituisci i valori `SOSTITUISCI`:

```
PASSO_ENV=staging
PASSO_CORE_DATABASE_URL=postgresql://passo_core.<ref>:<PASSO_CORE_DB_PASSWORD>@<host-pooler>:5432/postgres
PASSO_WORKER_DATABASE_URL=postgresql://passo_worker.<ref>:<PASSO_WORKER_DB_PASSWORD>@<host-pooler>:5432/postgres
PASSO_AUTH_JWKS_URL=https://<ref>.supabase.co/auth/v1/.well-known/jwks.json
PASSO_AUTH_ISSUER=https://<ref>.supabase.co/auth/v1
PASSO_AUTH_UPSTREAM=https://<ref>.supabase.co/auth/v1/
PASSO_AUTH_HOST=<ref>.supabase.co
PASSO_AUTH_APIKEY=SOSTITUISCI_sb_publishable
PASSO_BLOB_BACKEND=supabase
PASSO_SUPABASE_URL=https://<ref>.supabase.co
PASSO_SUPABASE_SECRET_KEY=SOSTITUISCI_sb_secret
PASSO_STORAGE_BUCKET=sources
PASSO_URL_SIGNING_SECRET=<openssl rand -hex 32>
PASSO_AI_MODE=REPLAY
```

Parti con `PASSO_AI_MODE=REPLAY`: indizi registrati, nessuna spesa. Quando lo staging funziona, per l'indizio vero
(B24b) aggiungi:

```
PASSO_AI_MODE=LIVE
PASSO_AI_BUDGET_EUR=7
PASSO_AI_SPEND_DATABASE_URL=postgresql://passo_ai.<ref>:<PASSO_AI_DB_PASSWORD>@<host-pooler>:5432/postgres
ANTHROPIC_API_KEY=SOSTITUISCI_chiave_anthropic
```

oppure, con OpenRouter, `PASSO_AI_PROVIDER=openrouter` e `OPENROUTER_API_KEY` al posto della chiave Anthropic.
Se la chiave o il registro mancano, passo-ai non parte e con lui tutto il container: nei log di Render compare il
motivo.

`PASSO_SERVICE_TOKEN` non serve: i processi si parlano dentro il container e il token si genera a ogni avvio.

## 4. Prova di fumo

```bash
PASSO_DEMO_PASSWORD=... make staging-smoke URL=https://passo-staging.onrender.com ARGS="--load 10"
```

Provata in locale l'immagine completa (build, avvio dei quattro processi, login, isolamento, caricamento, URL
firmati, eliminazione, import dal worker): tutto passa tranne il controllo ES256, che in locale usa HS256.
