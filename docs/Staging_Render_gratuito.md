# Staging sul piano gratuito di Render · guida

> Dal 26 dicembre 2026 database, file e login passano a Neon: segui [Staging_Neon.md](Staging_Neon.md). Qui restano
> valide le parti su Render, AI, sveglia e famiglia vera.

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

Se nel log compare `Failed to connect to database: {:error, :econnrefused}`, la password è giusta: è il pooler di
Supabase che non raggiunge il database. Dalla dashboard di Supabase: progetto non in pausa, poi **Restart project**;
controllare anche status.supabase.com per manutenzioni del pooler nella regione. Con il database giù, passo-ai parte
lo stesso e rifiuta le chiamate a pagamento (`AI_UNAVAILABLE`) finché il registro della spesa non risponde: il
container non cade più in un ciclo di riavvii e torna da solo quando torna il database.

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

Facoltativa: `PASSO_SECRETS_KEY=<openssl rand -hex 32>` cifra le chiavi della trascrizione che le famiglie scrivono in
Profilo (senza, si usa `PASSO_URL_SIGNING_SECRET`; se il segreto cambia, le chiavi vanno scritte di nuovo).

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

## 5. Sveglia e controllo giornaliero (Fase 7a, B25)

Il workflow `.github/workflows/staging.yml` tiene lo staging utilizzabile senza costi (il repository è pubblico, i
minuti di GitHub Actions non si pagano):

| Quando (ora italiana d'inverno) | Cosa fa |
|---|---|
| Lunedì–sabato, 13–21, ogni 10 minuti | Chiama `/readyz`: Render non addormenta il servizio nelle ore di studio |
| Ogni giorno alle 6:17 | Chiama `/readyz` (tocca anche il database: Supabase Free non va in pausa) e, se c'è il segreto, la prova di fumo con `profilo-b` senza chiamate al modello. Se fallisce apre una issue con l'etichetta `staging`, o commenta quella già aperta |

Da fare una volta su GitHub (Settings > Secrets and variables > Actions):

- **Segreto** `PASSO_DEMO_PASSWORD`: la password degli account sintetici. Senza, il controllo giornaliero fa solo
  `/readyz`.
- **Variabile** `PASSO_STAGING_URL` solo se l'indirizzo cambia (predefinito `https://passo-50ab.onrender.com`).

Le 8 ore di sveglia al giorno restano dentro le 750 ore gratuite del workspace di Render. GitHub sospende i
workflow pianificati dopo 60 giorni senza attività nel repository: si riattivano dalla scheda Actions. GitHub può
ritardare le esecuzioni pianificate di qualche minuto: la sveglia lo tollera (15 minuti prima del sonno).

Nell'app, se il servizio dormiva comunque, l'accesso mostra «Passo si sta svegliando» e si apre da solo quando
`/readyz` risponde (al massimo 3 minuti), invece dell'errore «Servizio non disponibile».

Dopo l'unione della Fase 7a servono le migrazioni 0007 (PIN) e 0008 (formulario): rimetti
`PASSO_MIGRATION_DATABASE_URL` su Render per un avvio, aspetta `bootstrap staging: completato` nel log, poi toglila.

## 6. Documenti veri (Fase 7b, decisione D6)

Dopo l'unione della Fase 7b serve la migrazione 0013 (consenso, scadenza dei documenti, «Elimina tutti i miei
dati»): come per 0007 e 0008, rimetti `PASSO_MIGRATION_DATABASE_URL` per un avvio, aspetta
`bootstrap staging: completato`, poi toglila.

L'interruttore «Documenti veri» è spento per ogni famiglia: finché un adulto non lo accende dal Profilo (con la sua
password), lo staging accetta solo i materiali sintetici, come prima. Nessuna variabile nuova su Render.

- **OpenRouter**: ogni richiesta chiede solo endpoint Zero Data Retention (`provider.zdr: true`). Per Sonnet 5.5 sono
  Claude su Google Vertex e su Amazon Bedrock (verificato il 22/12/2026 su `/api/v1/endpoints/zdr`); l'endpoint
  diretto di Anthropic non è ZDR su OpenRouter e resta escluso. Prezzo uguale. Se un giorno nessun endpoint ZDR
  supportasse l'output strutturato, le chiamate fallirebbero con un errore invece di andare altrove: è voluto.
- **Lettura di foto e PDF in «Aggiungi»**: con `PASSO_AI_CAPTURE_LIVE=1` gli allegati partono verso il modello solo
  se la famiglia ha acceso i documenti veri; altrimenti l'app spiega che serve il consenso. Il testo scritto resta
  com'era.
- **Cancellazione a 30 giorni**: la fa lo sweeper (all'avvio e ogni ora). Sul piano gratuito il servizio dorme: un
  documento scaduto si cancella al primo risveglio dopo la scadenza (la sveglia pomeridiana lo garantisce ogni giorno
  di scuola).
- **Dove restano i file**: Supabase Storage del progetto, regione `eu-west-2` (Londra, Regno Unito: fuori dall'UE,
  con decisione di adeguatezza). Le copie di sicurezza del piano Free di Supabase non sono garantite né configurabili.

## 7. Famiglia vera: uscire dalla simulazione

Le famiglie del seed (`profilo-a`, `profilo-b`) restano di prova: solo lì compaiono la scritta «Ambiente di prova ·
Simulazione», gli esempi di «Aggiungi» e i materiali sintetici. Una famiglia vera la crea l'adulto al primo accesso,
senza dati di esempio. Tutto dal browser, anche da iPad:

1. **Migrazione 0014**: rimetti `PASSO_MIGRATION_DATABASE_URL` per un avvio, aspetta `bootstrap staging: completato`,
   poi toglila.
2. **Account dell'adulto** (Supabase > Authentication > Users > Add user > Create new user): la tua email e una
   password nuova dal gestore di password, con **Auto Confirm User** attivo. Email e password non vanno né nel
   repository né in chat.
3. **Iscrizioni chiuse** (consigliato; Authentication > Sign In / Providers): disattiva «Allow new users to sign
   up». Anche se restassero aperte, senza invito un account nuovo non entra.
4. **Invito** (Render > Environment): `PASSO_HOUSEHOLD_INVITES` = la stessa email. Più adulti: separale con virgole.
5. **Primo accesso**: apri l'app, accedi con la tua email. Compare «Crea la tua famiglia»: nome della famiglia e come
   chiamare lo studente (basta un soprannome). Si entra in Oggi con l'agenda vuota.

Poi, se servono: AI vera con `PASSO_AI_MODE=LIVE` e, per «Aggiungi», `PASSO_AI_CAPTURE_LIVE=1`; foto e PDF veri da
Profilo > «Documenti veri». Nella famiglia vera, con l'AI in replay «Aggiungi» apre direttamente l'inserimento
manuale: il replay capisce solo le frasi di esempio. `PASSO_DEMO` può restare a 1: vale solo per le famiglie di prova.

## 8. Competenze e obiettivo (CR-003 I7)

**Migrazione 0015**: come per la 0014, rimetti `PASSO_MIGRATION_DATABASE_URL` per un avvio, aspetta `bootstrap staging:
completato`, poi toglila. Finché manca, «Cosa sto imparando» mostra un errore con «Riprova»; il resto dell'app funziona.

## 9. Tentativi (CR-003 I8)

**Migrazione 0016**: stessa procedura; si può applicare insieme alla 0015 con un solo avvio. Finché manca, gli esercizi
funzionano come prima e la domanda sul risultato non compare.

## 10. Prossimo passo (CR-003 I9)

**Migrazione 0017**: stessa procedura, insieme alla 0015 e alla 0016 con un solo avvio. Finché manca, gli esercizi
funzionano come prima, senza la domanda sul risultato e senza «Il prossimo passo».

## 11. Allenamento in Oggi (CR-003 I10)

**Migrazione 0018**: stessa procedura, insieme alle 0015, 0016 e 0017 con un solo avvio. Va fatta prima della prova con uno
studente. Finché manca, Oggi e Studio funzionano come prima, senza la proposta di allenamento.
