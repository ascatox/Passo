# Staging su Neon e Render, senza Supabase ospitato · guida

26 dicembre 2026. Supabase gratuito ammette due progetti attivi e Passo sarebbe il terzo. Questa variante mette il
database e i file su Neon (piano gratuito, Francoforte) e tiene il login nel container di Render. Si parte da zero:
nessun dato da copiare. Il progetto Supabase di Passo non serve più ai servizi, ma non va eliminato per farla funzionare.

```
iPad ── https ──▶ web service gratuito di Render
                    nginx ─┬─ /v1, /readyz ─▶ passo-core
                           └─ /auth/v1 ─────▶ Supabase Auth (GoTrue, open source) nel container
                    core, worker, ai, auth ─▶ Neon Postgres
                    core ───────────────────▶ Neon Object Storage (S3, bucket privato)
```

| Prima (Supabase ospitato) | Ora |
|---|---|
| Postgres con `pgmq` | Neon Postgres. `pgmq` non c'è: la migrazione 0001 installa lo script SQL ufficiale (1.5.1) nello schema `pgmq` |
| Supabase Auth ospitata | Lo stesso programma, nel container, con i dati nello schema `auth` di Neon (ruolo `passo_auth`, che vede solo quello) |
| Supabase Storage | `PASSO_BLOB_BACKEND=s3` |

Il codice continua a funzionare anche con Supabase: decide solo la presenza di `PASSO_AUTH_SECRET` e di
`PASSO_BLOB_BACKEND`.

## 1. Neon (dal browser, anche da iPad)

1. **Progetto**: nome `passo`, Postgres **17**, regione **AWS Europe (Frankfurt)**. La regione non si cambia dopo, e
   a Londra l'archivio dei file non c'è.
2. **Database**: apri **Connect**, **spegni «Connection pooling»** e copia la stringa. È quella del proprietario
   (`neondb_owner`): serve solo al primo avvio.
3. **File**: apri **Object storage** e crea il bucket `sources`, **Private**. Poi **Connect › Storage › Parameters
   only**: copia `AWS_ENDPOINT_URL_S3`, `AWS_REGION`, `AWS_ACCESS_KEY_ID` e `AWS_SECRET_ACCESS_KEY` (permessi di lettura
   e scrittura).

## 2. Stringhe casuali

Generale con il gestore di password: **solo lettere e cifre, almeno 40 caratteri**, tutte diverse. Servono per
`<pw-core>`, `<pw-worker>`, `<pw-ai>`, `PASSO_AUTH_SECRET` e `PASSO_URL_SIGNING_SECRET`. Mai in chat né nel repository.

## 3. Render › Environment

`<host>` è l'indirizzo nella stringa di Neon, senza `-pooler` (finisce con `.aws.neon.tech`).

```
PASSO_ENV=staging
PASSO_CORE_DATABASE_URL=postgresql://passo_core:<pw-core>@<host>/neondb?sslmode=require
PASSO_WORKER_DATABASE_URL=postgresql://passo_worker:<pw-worker>@<host>/neondb?sslmode=require
PASSO_AUTH_SECRET=<stringa casuale>
PASSO_BLOB_BACKEND=s3
PASSO_S3_ENDPOINT=<AWS_ENDPOINT_URL_S3>
PASSO_S3_REGION=<AWS_REGION>
PASSO_S3_ACCESS_KEY_ID=<AWS_ACCESS_KEY_ID>
PASSO_S3_SECRET_ACCESS_KEY=<AWS_SECRET_ACCESS_KEY>
PASSO_STORAGE_BUCKET=sources
PASSO_URL_SIGNING_SECRET=<stringa casuale>
PASSO_HOUSEHOLD_INVITES=<la tua email>
PASSO_AI_MODE=REPLAY
```

**Togli** le variabili del vecchio progetto: `PASSO_AUTH_JWKS_URL`, `PASSO_AUTH_ISSUER`, `PASSO_AUTH_UPSTREAM`,
`PASSO_AUTH_HOST`, `PASSO_AUTH_APIKEY`, `PASSO_SUPABASE_URL`, `PASSO_SUPABASE_SECRET_KEY`.

Solo per il primo avvio aggiungi:

```
PASSO_MIGRATION_DATABASE_URL=<stringa del proprietario copiata da Neon>
PASSO_DEMO_PASSWORD=<password dei profili di prova>
PASSO_ACCOUNT_EMAIL=<la tua email>
PASSO_ACCOUNT_PASSWORD=<la tua password per Passo, almeno 12 caratteri>
```

`PASSO_DEMO_PASSWORD` deve essere uguale al segreto omonimo di GitHub Actions, che la usa per il controllo giornaliero.

## 4. Primo avvio

1. Riattiva il servizio su Render e pubblica l'ultima versione di `main`.
2. Aspetta nel log `bootstrap staging: completato`. Applica tutte le migrazioni, comprese 0019–0026 di «Ripeti con
   Passo», e crea ruoli, account e dati sintetici.
3. **Togli** `PASSO_MIGRATION_DATABASE_URL`, `PASSO_ACCOUNT_EMAIL`, `PASSO_ACCOUNT_PASSWORD` e `PASSO_DEMO_PASSWORD`.
4. Accedi con la tua email: compare «Crea la tua famiglia».
5. Actions › Staging › Run workflow: esegue la prova di fumo.

Poi, se serve l'AI vera: come in [Staging_Render_gratuito.md](Staging_Render_gratuito.md) §3, con
`PASSO_AI_SPEND_DATABASE_URL=postgresql://passo_ai:<pw-ai>@<host>/neondb?sslmode=require`. Aggiungila insieme a
`PASSO_MIGRATION_DATABASE_URL` per un avvio, così la password del ruolo si allinea. Per «Ripeti con Passo»:
`PASSO_ORAL=1` ([Migrazioni_CR-004.md](Migrazioni_CR-004.md)).

## Dopo

- **Nuovo account o password dimenticata**: non c'è più il pannello di Supabase. Rimetti per un avvio
  `PASSO_MIGRATION_DATABASE_URL`, `PASSO_ACCOUNT_EMAIL` e `PASSO_ACCOUNT_PASSWORD`: crea l'account o ne cambia la password.
- **Nuove migrazioni**: come prima, `PASSO_MIGRATION_DATABASE_URL` per un avvio.
- **`PASSO_AUTH_SECRET`** non va cambiata senza motivo: chiude tutte le sessioni e richiede un avvio con
  `PASSO_MIGRATION_DATABASE_URL`. Gli account restano.
- **Consumo**: il worker legge la coda ogni secondo, quindi Neon resta acceso finché Render è sveglio. A 0,25 CU le 8 ore
  di sveglia da lunedì a sabato fanno circa 52 CU-ore al mese, su 100 gratuite (stima, da controllare in Neon dopo una
  settimana). Un servizio sempre acceso ne userebbe circa 180: non aggiungere altre sveglie. Tieni il massimo
  dell'autoscaling a 0,25 CU.

## Da chiarire prima dei documenti veri

La documentazione di Neon dice che la cancellazione di un file è «soft» e non dice quando i byte spariscono
([S3 compatibility](https://neon.com/docs/storage/s3-compatibility), letto il 26/12/2026). Per Passo il file non esiste
più subito, ma può restare una copia tecnica. La nota per l'adulto ora lo dice (versione `2026-12-26.1`). Va chiesto a
Neon quanto dura. Anche il database conserva 6 ore di storia nel piano gratuito.

## Cosa è provato

`scripts/prova_neon.sh`, in locale e in CI: immagine vera dello staging con 512 MB, PostgreSQL 17 senza `pgmq` e con un
proprietario non superutente, archivio S3 (versitygw) in https; preparazione, secondo avvio senza segreti, accesso,
isolamento, caricamento, eliminazione, iscrizioni e amministrazione chiuse. Memoria misurata: circa 220 MB.
**Non provato**: Neon vero e Render.
