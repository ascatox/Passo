# Staging su Render e Supabase · guida (B22)

> Senza carta di credito, con il piano gratuito di Render: `docs/Staging_Render_gratuito.md` (un solo servizio).

18 dicembre 2026 · Decisioni: D1 Render, D3 Supabase Free per ora, D2 chiamate reali con tetto di 10 € al mese
in tutto (7 € allo staging, 3 € a `make eval-live`). Solo dati sintetici: account `@passo.test`, file del catalogo.

## Com'è fatto

```
iPad (Safari) ── https ──▶ passo-web (nginx, Render, gratuito)
                              ├─ /v1, /readyz ──▶ passo-core :8000 (servizio privato)
                              └─ /auth/v1 ──────▶ Supabase Auth (chiave pubblicabile aggiunta da nginx)
passo-worker (Render) ──▶ passo-core :8001 (API interna, token di servizio) e passo-ai :8100
passo-core ──▶ Supabase Postgres (Session pooler, ruolo passo_core) e bucket privato "sources"
passo-ai (servizio privato, disco da 1 GB per il registro della spesa) ──▶ API Anthropic
```

Cosa cambia rispetto al locale, tutto dietro variabili d'ambiente:

| Pezzo | Locale | Staging |
|---|---|---|
| Verifica dei token | HS256 con segreto condiviso | ES256 dalle chiavi pubbliche (`PASSO_AUTH_JWKS_URL`); HS256 rifiutato |
| File caricati | `LocalBlobStore` su disco | `SupabaseBlobStore`, bucket privato senza policy per anon e authenticated |
| Auth | GoTrue in compose | progetto Supabase; nginx aggiunge l'header `apikey` |
| Indizi | replay | modello vero (`PASSO_AI_MODE=LIVE`, tetto 7 €) |

## Costi al mese

| Voce | Costo |
|---|---|
| passo-core, passo-ai, passo-worker (piano più piccolo, 0,5 CPU e 512 MB) | 3 × 7 $ |
| Disco di passo-ai, 1 GB | 0,25 $ |
| passo-web | gratuito (si addormenta dopo 15 minuti senza visite) |
| Supabase Free | 0 (il progetto va in pausa dopo una settimana senza attività, nessun backup) |
| Chiamate al modello | al massimo 7 € (tetto nell'app) |

Totale fisso circa 21 $ al mese, più la spesa del modello. Prezzi di Render letti il 18/12/2026. Dopo la demo si
possono sospendere i tre servizi a pagamento da Render (Settings > Suspend) e smettere di pagarli.

## 1. Progetto Supabase (10 minuti)

1. Nuovo progetto, piano **Free**, regione **Central EU (Frankfurt)**. Annota la password del database.
2. **Project Settings > API Keys**: copia la chiave **pubblicabile** (`sb_publishable_…`) e crea una chiave
   **segreta** (`sb_secret_…`). La segreta va solo nel core su Render e nel tuo `.env.staging`.
3. **Project Settings > JWT Keys**: la chiave in uso deve essere **ECC (P-256)**. Se vedi «Legacy JWT secret»,
   premi «Migrate JWT secret», poi «Rotate keys» per mettere in uso la chiave ES256. Senza questo il core rifiuta
   ogni accesso (HS256 non è ammesso fuori dal locale).
4. **Authentication > Sign In / Providers**: disattiva «Allow new users to sign up». Gli unici account sono quelli
   sintetici creati dal seed.
5. **Project Settings > Data API**: lascia esposto solo lo schema `public` (Passo usa `app`, `ingest`, `lab`, che
   non devono essere esposti). Puoi anche disattivare la Data API: Passo non la usa.
6. **Connect > Session pooler**: copia l'URL (porta 5432, IPv4). Render non raggiunge la connessione diretta, che
   è solo IPv6.

## 2. Database e dati sintetici dal tuo Mac

```bash
cp .env.staging.example .env.staging   # ignorato da git
# riempi i valori; per le tre password dei ruoli: openssl rand -hex 24
make staging-migrate                   # crea schemi, coda pgmq e ruoli passo_core e passo_worker
make staging-seed                      # bucket privato "sources", famiglie, catalogo, account @passo.test
```

Entrambi i comandi si possono ripetere. Annota quanto ci mettono: è il tempo di ripristino da zero (S4).

## 3. Render (15 minuti più la prima build)

1. **New > Blueprint**, repository `ascatox/passo`, ramo `main`. Render legge `render.yaml` e propone quattro
   servizi e il gruppo `passo-internal`.
2. Riempi i valori che chiede (gli altri li genera Render):

| Servizio | Variabile | Valore |
|---|---|---|
| passo-web | `PASSO_AUTH_UPSTREAM` | `https://<ref>.supabase.co/auth/v1/` (con la barra finale) |
| passo-web | `PASSO_AUTH_HOST` | `<ref>.supabase.co` |
| passo-web | `PASSO_AUTH_APIKEY` | la chiave pubblicabile |
| passo-core | `PASSO_CORE_DATABASE_URL` | URL del Session pooler con utente `passo_core.<ref>` e la sua password |
| passo-core | `PASSO_AUTH_JWKS_URL` | `https://<ref>.supabase.co/auth/v1/.well-known/jwks.json` |
| passo-core | `PASSO_AUTH_ISSUER` | `https://<ref>.supabase.co/auth/v1` |
| passo-core | `PASSO_SUPABASE_URL` | `https://<ref>.supabase.co` |
| passo-core | `PASSO_SUPABASE_SECRET_KEY` | la chiave segreta |
| passo-ai | `ANTHROPIC_API_KEY` | una chiave **dedicata allo staging** (vedi sotto) |
| passo-worker | `PASSO_WORKER_DATABASE_URL` | come il core, con utente `passo_worker.<ref>` |

3. Alla fine della build apri l'indirizzo di passo-web (`https://passo-web-….onrender.com`).

Se passo-ai non parte con «PASSO_AI_SPEND_LEDGER non scrivibile», il disco è montato senza permessi per l'utente
del container: dimmelo e lo sistemo (il servizio si ferma apposta invece di chiamare il modello senza tetto).
Per partire subito senza indizi veri, metti `PASSO_AI_MODE=REPLAY` su passo-ai.

Per usare OpenRouter invece dell'API Anthropic: su passo-ai metti `PASSO_AI_PROVIDER=openrouter` e
`OPENROUTER_API_KEY`; i modelli sono nella sezione `openrouter` di `services/ai/src/passo_ai/models.json`.

### Chiave Anthropic e tetto

Crea nella Console Anthropic una chiave per lo staging e una per `make eval-live`, e imposta sul workspace un limite
di spesa mensile intorno a 11 $ come seconda barriera. Il tetto dell'app resta la prima: prenota il costo massimo
prima di ogni chiamata e non chiama se supererebbe i 7 €.

## 4. Prova di fumo

```bash
PASSO_DEMO_PASSWORD=... make staging-smoke URL=https://passo-web-….onrender.com ARGS="--load 30"
PASSO_DEMO_PASSWORD=... make staging-smoke URL=https://passo-web-….onrender.com ARGS="--hint"   # pochi centesimi
```

Controlla prontezza, login con token ES256, isolamento tra le due famiglie (TI01, TI05), caricamento nel bucket,
pagina da URL firmato, 404 dopo l'eliminazione anche con l'URL ancora valido, 120 letture in parallelo attraverso
il pooler (S5) e, con `--hint`, un indizio dal modello vero con la latenza.

Controllo dei log (TI08): in Studio scrivi una nota privata con una parola inventata, poi cercala nei log di
passo-web, passo-core, passo-ai e passo-worker su Render. Non deve comparire da nessuna parte.

## Rotazione dei segreti (S2)

- **URL firmati** (`PASSO_URL_SIGNING_SECRET`): passo-core > Environment > Generate sul valore > Save. Il core
  riparte; i link già emessi (60 s per le pagine, 10 minuti per i caricamenti) smettono di funzionare, niente altro.
- **Token di servizio**: Env Groups > passo-internal > Generate > Save, poi Manual Deploy dei tre servizi privati.
- **Chiave segreta Supabase**: creane una nuova in Supabase, aggiornala su passo-core e in `.env.staging`, poi
  revoca la vecchia.
- **Password dei ruoli**: nuova password in `.env.staging`, `ALTER ROLE passo_core PASSWORD '…'` dal SQL editor di
  Supabase, poi aggiorna l'URL del database su Render.

## Cosa non è ancora coperto

- **Allarmi (S3)**: Render manda email sui deploy falliti (Workspace Settings > Notifications), non sugli errori
  5xx. La Console Anthropic manda avvisi di spesa. Un allarme sui 5xx richiede un servizio di log esterno: da
  decidere se serve per la demo.
- **TI02–TI08 completi contro lo staging**: la suite di isolamento gira sul database locale; contro lo staging c'è
  la prova di fumo. Il controllo del canarino nei log è manuale.
- **Prima esecuzione reale**: le migrazioni su Supabase ospitato, i ruoli attraverso il Session pooler e i permessi
  del disco di Render sono scritti seguendo la documentazione ma non ancora provati.
