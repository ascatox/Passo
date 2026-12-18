# Passo | Sintesi operativa della proposta 0.2 e della revisione

Documento consolidato per implementazione. Le decisioni del fondatore sono Python e FastAPI, microservizi, PostgreSQL gestito da Supabase e futuro hosting su un PaaS come Railway o Render. La configurazione qui sotto è il punto di partenza per il prototipo.

## Componenti

| Componente | Proprietà | Accessi ammessi |
|---|---|---|
| apps/web | Stato UI, navigazione e accessibilità | Core pubblico locale. In futuro login Supabase e file autorizzati |
| services/core | Famiglie, autorizzazioni, documenti, bozze, impegni, sessioni e prove | Postgres, catalogo, comandi interni, futuro Storage |
| services/worker | Consegna dei job, tentativi e retry | Funzioni DB limitate, core interno, AI privata |
| services/ai | Adattatori, prompt, verifica output e metadati dei consumi | Fixture replay. Nessuna credenziale DB, Storage o fornitore reale nello sprint |
| packages/contracts | Modelli Pydantic, OpenAPI ed esempi condivisi | Nessuna dipendenza dai servizi |
| db | Migrazioni Alembic e seed | Supabase CLI locale, pgmq e ruoli separati |

## Sequenza di riferimento

```mermaid
sequenceDiagram
    participant UI as Web
    participant C as Core
    participant D as Postgres
    participant W as Worker
    participant A as AI
    UI->>C: Avvia import per ID di catalogo
    C->>D: Salva fonte e job, accoda nella stessa transazione
    C-->>UI: 202 e importId
    W->>D: Acquisisci job e token di tentativo
    W->>C: Richiedi fonte autorizzata
    C-->>W: Byte verificati
    W->>A: Estrai in modalità replay
    A-->>W: Dati e metadati separati
    W->>C: Completa con token e risultato
    C->>D: Valida e salva bozze e stato READY
    C-->>W: Commit confermato
    W->>D: Archivia messaggio
    UI->>C: Leggi stato e bozze
    UI->>C: Conferma solo la verifica
```

## Decisioni che correggono la versione precedente

- Il client sceglie solo un ID di catalogo. Il server risolve il percorso attraverso una tabella chiusa e verifica l’hash prima di inviare i byte al servizio AI. Nessun caricamento libero nella demo. La futura creazione del bucket passa dall’API Storage. Il backup dei file va pianificato separatamente da quello del DB.
- La GET di stato è priva di effetti collaterali. La procedura di completamento controlla validità del tentativo, revoca e cancellazione nella stessa transazione che rende disponibili le bozze. Un job con esito READY non viene rielaborato a ogni aggiornamento della pagina.
- La membership si risolve a partire dall’identità verificata prima di entrare nel contesto famiglia. Il worker usa un percorso di acquisizione circoscritto. Non fidarsi di una famiglia fornita dal client. Applicare isolamento anche alle tabelle figlie e ai risultati.
- Un vincolo univoco impedisce di creare due impegni dalla stessa bozza. Aggiungere controlli sulle versioni. Non scambiare una scadenza sconosciuta con la mancanza deliberata di scadenza.
- Il planner futuro è Python deterministico. T03b deve tenere conto del lavoro fissato tra due intervalli liberi. Il solo elenco degli intervalli liberi non basta a stabilire se occorre una pausa.
- Nessun accesso a servizi AI a pagamento nello Sprint 1. Le prove con risposte registrate misurano il flusso. Per decidere il modello occorrono esempi separati, latenza vera, costi e qualità su almeno 20 casi sintetici.

## Dati e transizioni minime

| Entità logica | Campi e vincoli da preservare |
|---|---|
| app.member | actor, household, revoca. Identità demo locali controllate dal server |
| ingest.source | UUID, household, sha256, catalog_id. Unica per hash e famiglia |
| ingest.import_job | UUID, household, source, stato, chiave idempotente, impronta richiesta, tentativo corrente e scadenza |
| ingest.job_attempt | Job, progressivo, inizio, fine, modalità, esito e consumo noto o ignoto |
| ingest.draft | UUID, famiglia, origine, fonte opzionale, slot, campi, correzioni, versione e stato |
| app.commitment | UUID, famiglia, bozza univoca, titolo, tipo, materia, scadenza, pagine ed esercizi |
| lab.import_trial | Caso, famiglia, metodo, ordine, durata, correzioni, omissioni, dati inventati e costo |

Bozza iniziale TO_CONFIRM. Una decisione porta a CONFIRMED o DISCARDED. «Da chiarire» è una vista delle bozze aperte con campi mancanti o dubbi. Un salvataggio manuale incompleto non produce impegni. L’utente deve poter correggere la data e poi confermare.

## Evoluzione

Supabase Auth e Storage, RLS completa per ruoli remoti e deploy sono successivi. La sessione corrente potrà restare in cache con coda di eventi idempotenti. Agenda e piano saranno in lettura offline. Non promettere il vecchio P0 interamente offline. Ricerca per pagina e full-text prima degli embedding. Valutare pgvector se su 30 domande annotate il recupero nei primi tre risultati scende sotto l’80% e i vettori migliorano di almeno 10 punti senza aumentare i falsi positivi.
