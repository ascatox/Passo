# CR-004 · Migrazioni, accensione e ritorno

Guida unica per portare un database da `0018_training` all'ultima versione (`0026_oral_stt`) in un solo avvio.

## Che cosa si applica

| Migrazione | Che cosa aggiunge |
|---|---|
| `0019_oral` | prove, turni e segmenti |
| `0020_oral_concepts` | materiale scelto e punti attesi |
| `0021_oral_evidence` | confronto |
| `0022_oral_review` | contestazioni ed esiti conservati |
| `0023_oral_questions` | domande e indizi |
| `0024_oral_map` | preferenza della mappa e strumenti usati |
| `0025_oral_memory` | memoria tra le prove, ripasso in agenda, condivisioni, modalità `QUICK` |
| `0026_oral_stt` | fornitore, modello e chiave cifrata della trascrizione esterna |

Tutte aggiungono tabelle, colonne o valori ammessi e hanno il ritorno. Le righe che c'erano alla 0018 non cambiano.

## Prima

1. Fai una copia del database (su Supabase Free le copie non sono garantite: scaricane una tu).
2. Controlla la versione: `SELECT version_num FROM alembic_version;` deve dare `0018_training`.
3. Lascia `PASSO_ORAL` non impostata. Il codice nuovo sul database vecchio funziona, con la funzione spenta.

## Applicare

**Su Render** (vedi [Staging_Render_gratuito.md](Staging_Render_gratuito.md)): pubblica il codice, rimetti
`PASSO_MIGRATION_DATABASE_URL` per un avvio, aspetta `bootstrap staging: completato` nel log, poi **toglila**.

**Da un computer**, con la stringa dell'utente `postgres`:

```bash
PASSO_MIGRATION_DATABASE_URL=postgresql://... uv run alembic -c db/alembic.ini upgrade head
```

**Verifica:** `SELECT version_num FROM alembic_version;` dà `0026_oral_stt`.

## Accendere e spegnere

- Accendere: `PASSO_ORAL=1` su core, poi riavvio. In locale e nei test è già accesa se la variabile è vuota.
- Spegnere: `PASSO_ORAL=0` (o togli la variabile fuori dal locale) e riavvia. I dati restano; le rotte di «Ripeti con
  Passo» rispondono 404. Gli impegni già messi in agenda restano impegni normali.
- Voce: un adulto accende la trascrizione in **Profilo › Trascrizione della voce**, con la chiave di OpenRouter, OpenAI
  o Groq. `passo-stt` (`PASSO_STT_URL`) resta facoltativo: serve solo per trascrivere sul computer che ospita Passo. Se
  ci sono tutti e due vale la scelta della famiglia. Senza nessuno restano riascolto e testo a mano. La voce di una
  famiglia vera si trascrive solo con anche `PASSO_ORAL_REAL_VOICE=1`.
- `PASSO_SECRETS_KEY` (facoltativa) cifra le chiavi salvate. Se cambia (lei, o `PASSO_URL_SIGNING_SECRET` quando manca),
  le chiavi vanno scritte di nuovo.

## Tornare a 0018_training

Prima spegni (`PASSO_ORAL=0`). **Il ritorno cancella tutti i dati di «Ripeti con Passo»** (prove, memoria,
condivisioni, chiavi della trascrizione). Gli impegni in agenda creati dal ripasso restano.

```bash
PASSO_MIGRATION_DATABASE_URL=postgresql://... uv run alembic -c db/alembic.ini downgrade 0018_training
```

Poi controlla `alembic_version`. Attenzione su Render: il container, se trova `PASSO_MIGRATION_DATABASE_URL`, riporta
il database all'ultima versione a ogni avvio. Quindi il ritorno si fa da un computer, con la variabile tolta da
Render.

## Cosa è provato

`tests/integration/test_oral_memory.py`, su PostgreSQL locale con dati (agenda e piano accettato): da 0018 a head (ora
0026) in un comando, ritorno a 0018 e di nuovo su, righe di prima identiche, `erase_household_data` senza tabelle orali
dopo il ritorno. `test_oral_stt.py`: da 0025 a 0026 e ritorno; senza la 0026 tutto resta come prima. **Non provato** su
Supabase né su Render.

## Prima del pilota

- Applicare le migrazioni sullo staging e rifare la demo lì (vedi [Demo.md](Demo.md)).
- Provare la trascrizione esterna con una chiave vera e voce sintetica: nessun fornitore è mai stato chiamato.
  (`passo-stt` non è nel container gratuito di Render.)
- Prova su iPad vero: microfono, voce del tutor, eco, interruzioni, tastiera, VoiceOver.
- Prova con voci vere di ragazzi, con il consenso della famiglia: finora solo voce sintetica e testo scritto.
- Informativa per la famiglia: che cosa si conserva, per quanto, chi vede i riepiloghi.
- Far rivedere da un docente il materiale curato e le frasi del riscontro.
