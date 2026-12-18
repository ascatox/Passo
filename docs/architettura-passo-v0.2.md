# Passo · Proposta architetturale 0.2

Versione 0.2 · 18 dicembre 2026 · Autore: Claude (Solution Architect) · Sostituisce la 0.1 per stack e ordine di consegna. La 0.1 resta in `architettura-passo-v0.1.md` come riferimento.

**Legenda di stato.** Ogni scelta è marcata **[C] confermata** (ADR-001 del fondatore), **[P] proposta** (raccomandazione di questo documento, modificabile con motivazione) o **[V] da verificare** (fatto esterno o ipotesi non ancora controllata). Gli ID RF, RN, T vengono dalla baseline 0.1. I nuovi ID sono B (backlog), K (rischi), D (decisioni), T03b, T01' e TI (test di isolamento).

**Vincoli di questa fase [C].** Nessuna generazione dell'applicazione, nessuna risorsa cloud creata, nessuna spesa. Tutto ciò che segue è progetto e piano.

## Contesto in breve (per una nuova conversazione)

Passo è un assistente allo studio per ragazzi di 11–19 anni, anche con difficoltà di attenzione, organizzazione o lettura. Primo caso: studente di seconda superiore, fisica, iPad. Due ipotesi da verificare presto:

1. **Importazione.** Importare una consegna, compreso il tempo di revisione, è più rapido che trascriverla.
2. **Ripresa.** Un ragazzo riprende un esercizio con un indizio attendibile e con meno richiami dell'adulto.

Il fondatore sviluppa da solo con coding agent e conosce Java, Spring Boot, React, AWS, CDK. ADR-001 fissa Python/FastAPI, microservizi, Supabase e un PaaS tra Render e Railway.

## Ipotesi di lavoro

| ID | Ipotesi | Stato |
|----|---------|-------|
| H1 | Le stime sono giornate-persona del fondatore assistito da coding agent: l'agente scrive gran parte del codice, il fondatore specifica, rivede, prova su iPad e integra. Senza agenti le stime crescerebbero di circa il 40%. | [P] |
| H2 | Nessuna disponibilità settimanale presunta. 36 giornate sono un obiettivo da valutare, non una capacità. | [C] |
| H3 | Fino a decisione separata, solo dati sintetici, account di prova adulti e famiglie fittizie. Nessun minore reale ha un account. | [C] |
| H4 | Regione dati UE per Supabase e PaaS (Francoforte o equivalente). | [V] per disponibilità per piano |
| H5 | Volumi per utente attivo/mese: 30 importazioni, 60 richieste di indizio di cui 40 con estratti, 6 formulari, 40 sessioni, ~20 MB di file, ~50 MB di traffico in uscita. | [P] da misurare |
| H6 | Cambio EUR/USD ipotetico 0,95 per convertire i listini in dollari. | [V] |

---

## 1. Sintesi della decisione

### 1.1 Cosa si conserva, si sostituisce, si rimanda

| Elemento della 0.1 | Esito nella 0.2 | Motivo |
|---|---|---|
| React + TypeScript + Vite PWA | **Conservato** [C] come `passo-web` | Stesso front-end, ora client di un'API |
| Logica di dominio in pacchetto TS puro e deterministico | **Sostituito** [P] da modulo Python puro `passo_core.domain` (planner, stati) | ADR-001: backend Python. Il determinismo e i test di proprietà restano (Hypothesis al posto di fast-check) |
| IndexedDB come archivio principale | **Ridimensionato** [P]: solo cache di sessione corrente, contenuti curati, piano di oggi in lettura e coda di eventi di sessione | Fonte di verità ora è PostgreSQL. Nessun journal completo |
| Laboratorio AI su origine e account AWS separati | **Sostituito** [P] da isolamento per famiglia (RLS) + **catalogo chiuso di campioni sintetici verificato lato server** | ADR-001 esclude dipendenze obbligatorie da AWS; il catalogo rende tecnicamente impossibile elaborare foto reali |
| Gateway AI TypeScript su Lambda | **Sostituito** [C] da `passo-ai` FastAPI privato | ADR-001 |
| AI dopo P0 | **Anticipata** [P]: la prima demo è il confronto manuale vs importazione | Raccomandazione di prodotto del brief; il percorso manuale resta confrontabile |
| Schema di estrazione 0.1 | **Corretto** [P] (§3.7): unione discriminata della scadenza, orario valido, evidenze tracciabili, separazione modello/servizio/app | Difetti segnalati nel brief |
| Ripianificazione per orario di inizio | **Corretta** [P] (§3.13): selezione per stato effettivo | Difetto segnalato nel brief |
| Sync multi-dispositivo, ruoli remoti | **Rimandato**. Il server lo rende più facile in futuro | Nessuna evidenza di bisogno |
| pgvector | **Disponibile, non attivato** [P] finché il criterio di §4.4 non lo giustifica | Ricerca testuale prima |
| Export cifrato locale | **Rimandato** | I dati non sono più solo sul dispositivo |

### 1.2 Scelte del fondatore e nuove raccomandazioni

| Tema | Scelta | Stato |
|---|---|---|
| Linguaggio e framework backend | Python 3.12, FastAPI, Pydantic v2 | [C] FastAPI · [P] versioni |
| Architettura | Microservizi; **3 servizi backend all'avvio**: `passo-core`, `passo-ai`, `passo-worker`. `passo-web` è un sito statico | [C] microservizi · [P] numero |
| Database | Supabase PostgreSQL gestito, regione UE | [C] · [V] regione |
| Hosting | Render o Railway; raccomandazione **Render** (§5) | [C] PaaS · [P] scelta, decisione D1 |
| Accesso ai dati | SQLAlchemy 2 (Core + ORM dove utile) con psycopg 3, prepared statement disattivati sul pooler in modalità transazione | [P] |
| Migrazioni | **Alembic come unica autorità** per schemi, estensioni, ruoli, privilegi, policy RLS e bucket | [P] |
| Login | Supabase Auth; FastAPI valida il JWT e ricava permessi dal database a ogni richiesta | [P] |
| Coda | Supabase Queues (pgmq) con tabella `ingest.import_job` come stato autorevole | [P] |
| File | Bucket privato Supabase Storage, URL firmati, verifica lato server | [P] |
| Primo modello | Adattatore Anthropic (SDK Python ufficiale), secondo adattatore di un altro fornitore per confronto, adattatore di replay per test e demo senza spesa | [P] |

### 1.3 Incompatibilità con il percorso locale P0 (dichiarate)

| Requisito | Cosa cambia | Esito |
|---|---|---|
| P0 "funziona senza account, modello AI o backend dopo il primo caricamento" | Servono account e backend per agenda, piano e importazione | **Non soddisfatto.** Offline resta solo la sessione in corso (§3.11) |
| T01 "senza rete configurare, inserire, pianificare" | Il pianificatore gira nel backend | **Sostituito da T01'**: senza rete la sessione corrente e gli indizi curati restano utilizzabili; agenda e piano di oggi in sola lettura; nessuna chiamata AI. Pianificare offline richiederebbe di duplicare il planner in TypeScript (decisione D5) |
| RN03 "P0 locale senza invio di documenti" | I documenti vanno in Supabase Storage | **Sostituito**: solo documenti del catalogo sintetico; nessuna telemetria di terzi; dati in UE [V] |
| RN04 "laboratorio isolato dai dati locali reali" | Un solo ambiente applicativo | **Sostituito**: non esistono dati reali; ogni file è verificato contro il catalogo; isolamento tra famiglie (TI01–TI08) |
| RN06 "ricalcolo di 30 attività entro 2 s" | Dipende dalla rete | **Parziale**: obiettivo ridefinito come p95 ≤ 2 s lato client su rete Wi-Fi domestica, con calcolo server ≤ 200 ms |
| RF09 "materiale locale autorizzato" | Il materiale è caricato nello Storage privato | **Sostituito** da "materiale caricato dal catalogo sintetico" |
| Dispositivo condiviso | Il login è di famiglia, non della persona | **Limite invariato**, protezione proposta in §3.12 |

---

## 2. Architettura

### 2.1 Contesto

```mermaid
flowchart LR
  S([Studente]) -->|usa sull'iPad| WEB
  G([Genitore]) -->|accede e aiuta sullo stesso iPad| WEB
  T([Tutor]) -->|scrive e revisiona i 10 esercizi, offline| CNT[(Contenuti curati<br/>nel repository)]
  F([Fondatore]) -->|prepara il catalogo sintetico| CAT[(Catalogo sintetico<br/>nel repository)]

  subgraph PASSO["Passo (confine di fiducia del sistema)"]
    WEB["passo-web (PWA)"]
    BE["Backend Passo<br/>core · ai · worker"]
    DB[("Supabase UE<br/>Postgres · Auth · Storage · Queues")]
  end
  WEB --> BE --> DB
  CNT --> DB
  CAT --> DB
  BE ==>|"DATI A TERZI: immagini/pagine sintetiche,<br/>testo del passaggio, estratti"| LLM[("Fornitore modello AI<br/>(esterno)")]
```

### 2.2 Servizi e confini di fiducia

```mermaid
flowchart TB
  subgraph Z1["Zona 1 · Dispositivo (non fidato)"]
    W["passo-web<br/>React/Vite PWA<br/>IndexedDB: sessione corrente, contenuti curati, coda eventi"]
  end

  subgraph Z2["Zona 2 · PaaS, rete privata (Render o Railway, UE)"]
    CORE["passo-core (FastAPI, pubblico)<br/>identità, permessi, fonti, bozze, impegni,<br/>piano, sessioni, riepiloghi, ricerca testuale<br/>UNICO scrittore delle tabelle di dominio"]
    AI["passo-ai (FastAPI, privato)<br/>adattatori modello, prompt versionati,<br/>validazione output, contabilità consumi<br/>NESSUNA credenziale DB o Storage"]
    WK["passo-worker (processo Python)<br/>consuma la coda, scarica file autorizzati,<br/>chiama passo-ai, registra risultati e tentativi"]
  end

  subgraph Z3["Zona 3 · Supabase (UE)"]
    AUTH["Auth (JWT)"]
    PG[("PostgreSQL<br/>schemi app, ingest, content, search, lab<br/>RLS forzata · pgmq")]
    ST[("Storage<br/>bucket privato sources")]
  end

  subgraph Z4["Zona 4 · Terze parti"]
    M1[("Fornitore A<br/>(Anthropic)")]
    M2[("Fornitore B<br/>(confronto)")]
  end

  W -->|"HTTPS + JWT"| CORE
  W -->|"login (chiave pubblica)"| AUTH
  W -->|"PUT su URL firmato"| ST
  W -->|"GET su URL firmato 60 s"| ST
  CORE -->|"pooler, modalità transazione<br/>ruolo passo_core, RLS"| PG
  CORE -->|"chiave server Storage<br/>(solo firma e verifica)"| ST
  CORE -->|"rete privata + token servizio<br/>indizi sincroni ≤ 8 s"| AI
  WK -->|"pooler, modalità sessione<br/>ruolo passo_worker, sole funzioni"| PG
  WK -->|"URL firmato da core (60 s)"| ST
  WK -->|"rete privata + token servizio"| AI
  AI ==>|"DATI A TERZI"| M1
  AI ==>|"DATI A TERZI (solo eval)"| M2
```

**Perché 3 servizi backend e non 4 né 1 [P].** `passo-ai` resta separato perché è l'unico che possiede le chiavi dei fornitori e l'unico che invia dati a terzi: un confine piccolo, senza accesso al database, facile da ispezionare (RN04). Il worker è separato perché le estrazioni sono lente e non devono occupare i processi HTTP. Non serve un servizio di autorizzazioni separato: identità e permessi stanno in `passo-core`. Se la gestione di 3 servizi pesa, `passo-ai` può diventare una libreria importata da core e worker senza cambiare i contratti (`AiClient` resta l'interfaccia), al prezzo di portare le chiavi dei fornitori in due processi.

**Proprietà dei dati [P].**

| Dati | Proprietario (scrittura) | Altri accessi |
|---|---|---|
| `app.*` (famiglie, profili, impegni, piani, sessioni, note, riepiloghi) | passo-core | nessuno |
| `ingest.source`, `ingest.draft`, `ingest.conflict` | passo-core | worker: lettura metadati della fonte del proprio job |
| `ingest.import_job`, `ingest.job_attempt`, `ingest.extraction_result` | passo-core crea e annulla; worker solo tramite funzioni `claim_job`, `record_attempt`, `complete_job`, `fail_job` | — |
| `content.*` (esercizi curati) | migrazioni/seed | lettura core |
| `search.*` (chunk, FTS, futuri embedding) | passo-core | — |
| `lab.*` (catalogo sintetico, prove di misura, registro costi) | seed + core; costi scritti da core e worker tramite funzione | — |
| Storage `sources/` | passo-core (firma upload, cancella) | worker: sola lettura via URL firmato chiesto a core |

### 2.3 Flusso: importazione e conferma

```mermaid
sequenceDiagram
  autonumber
  actor U as Studente/Genitore
  participant W as passo-web
  participant C as passo-core
  participant S as Storage
  participant Q as pgmq + import_job
  participant K as passo-worker
  participant A as passo-ai
  participant M as Fornitore modello

  U->>W: Sceglie screenshot (o modulo manuale, cronometro avviato)
  W->>C: POST /v1/sources/uploads {mime, size, sha256}
  C->>C: verifica tipo, dimensione, sha256 ∈ catalogo sintetico
  C-->>W: 201 {sourceId, uploadUrl, expiresAt}
  W->>S: PUT file su URL firmato
  W->>C: POST /v1/sources/{id}/complete
  C->>S: scarica oggetto, ricalcola sha256, magic bytes, dimensione
  alt non nel catalogo o non conforme
    C->>S: elimina oggetto
    C-->>W: 422 NOT_IN_SYNTHETIC_CATALOG (nessuna chiamata AI)
  else conforme
    C-->>W: 200 source READY
  end
  W->>C: POST /v1/imports {sourceId} + Idempotency-Key
  C->>Q: tx{ INSERT import_job QUEUED; pgmq.send(jobId) }
  C-->>W: 202 {importId, status: QUEUED}
  loop polling 1 s, poi 2 s, max 90 s
    W->>C: GET /v1/imports/{id}
  end
  K->>Q: pgmq.read(vt=120) → claim_job(jobId)
  K->>C: GET /internal/v1/sources/{id}/download-url
  K->>S: GET (URL firmato 60 s)
  K->>A: POST /internal/v1/extract {jobId, attempt, bytes, receivedOn}
  Note over A,M: DATI A TERZI: immagine sintetica, data di ricezione
  A->>M: richiesta con schema di output
  M-->>A: JSON
  A->>A: valida schema + controlli in codice
  A-->>K: ExtractionEnvelope (output, metadati, consumi)
  K->>Q: complete_job(jobId, attempt, envelope) rifiutato se annullato o fonte eliminata
  K->>Q: pgmq.archive(msgId)
  W->>C: GET /v1/imports/{id}
  C->>C: materializza bozze (una volta, idempotente) con dedup e conservazione correzioni
  C-->>W: READY + bozze + ritagli di evidenza
  U->>W: corregge il titolo, conferma solo la verifica
  W->>C: POST /v1/drafts/{id}/confirm (If-Match: version)
  C-->>W: Commitment creato; esercizi restano "da chiarire"
```

### 2.4 Flusso: ripianificazione dopo un ritardo

```mermaid
sequenceDiagram
  autonumber
  actor S as Studente
  participant W as passo-web (Oggi)
  participant C as passo-core
  participant P as domain.planner (puro)
  participant D as Postgres

  S->>W: Ho finito (Fisica) alle 16:15
  W->>C: POST /v1/sessions/{id}/events [{eventId, type: BLOCK_DONE, at: 16:15}]
  C->>D: tx{ registra evento, aggiorna stato blocco = DONE, fine effettiva 16:15 }
  W->>C: POST /v1/plans/2026-12-17/replan {now: 16:15}
  C->>D: legge piano attivo, stati effettivi, disponibilità, fissati
  C->>P: replan(plan, states, now)
  P-->>C: PlanProposal (diff, motivi, carry, conflitti)
  C->>D: salva proposta PROPOSED (piano attivo invariato)
  C-->>W: "Cosa cambia"
  alt Accetta
    W->>C: POST /v1/plan-proposals/{id}/accept
    C->>D: tx{ nuova versione ACTIVE, precedente SUPERSEDED }
  else Rifiuta
    W->>C: POST /v1/plan-proposals/{id}/reject
    C-->>W: piano precedente + conflitti residui segnalati
  end
```

### 2.5 Flusso: indizio con fonte e senza fonte

```mermaid
sequenceDiagram
  autonumber
  actor S as Studente
  participant W as passo-web (Studio)
  participant C as passo-core
  participant D as Postgres (FTS)
  participant A as passo-ai
  participant M as Fornitore modello

  S->>W: Mi sono bloccato → Indizio
  W->>W: mostra subito l'indizio curato (da IndexedDB), etichetta "Scheda Passo"
  W->>C: POST /v1/sessions/{id}/help {stepId, kind: HINT, requestId}
  C->>D: registra HelpEvent (idempotente per requestId)
  C->>D: ricerca FTS solo tra le fonti collegate alla sessione e alla materia
  alt estratti pertinenti (punteggio ≥ soglia)
    C->>A: POST /internal/v1/hint {step, kind, excerpts[≤3]} timeout 8 s
    Note over A,M: DATI A TERZI: testo del passaggio + estratti sintetici
    A->>M: richiesta
    M-->>A: JSON
    A->>A: valida: citazioni ∈ estratti inviati, nessun risultato numerico
    A-->>C: HintEnvelope OK
    C-->>W: indizio AI con link alla pagina sorgente
  else nessun estratto pertinente
    Note over C: NESSUNA chiamata al modello
    C-->>W: NO_SOURCE: "Mancano le pagine 125–148. Carica la pagina, usa la scheda curata o prepara una domanda"
  else timeout / errore / budget
    C-->>W: AI_UNAVAILABLE: resta l'indizio curato, progresso intatto
  end
```

---

## 3. Modello dati e contratti

### 3.1 Monorepo, immagini e avvio locale [P]

```
passo/
  apps/web/                 React + Vite + TS, PWA (vite-plugin-pwa), client API generato
  services/core/            FastAPI; passo_core.domain (puro), .api, .repo, .auth
  services/ai/              FastAPI privato; adapters/anthropic.py, adapters/<provider_b>.py, adapters/replay.py
  services/worker/          processo Python; loop pgmq, job sweeper, orphan sweeper
  packages/contracts/       Pydantic v2: modelli condivisi, export JSON Schema, test negativi
  db/                       Alembic: UNICA autorità di migrazione (schemi, estensioni, ruoli, grant, RLS, bucket)
  content/physics/          10 esercizi revisionati (riferimento didattico) + schede formule
  synthetic/extraction/     catalogo per misurare l'estrazione: file, sha256, output atteso
  eval/                     harness di valutazione e confronto adattatori
  deploy/                   render.yaml o railway.json, Dockerfile per servizio
  compose.yaml              avvio locale
```

- **Immagini Docker indipendenti** per core, ai, worker (base `python:3.12-slim`, dipendenze con `uv`, utente non root). Web come sito statico.
- **Avvio locale riproducibile**: `supabase start` (Supabase CLI, Docker) fornisce Postgres, Auth, Storage in locale [V: pgmq disponibile nell'immagine locale]; `docker compose up` avvia core, ai (con `REPLAY` di default, nessuna spesa), worker; `make migrate` esegue Alembic; `make seed` carica contenuti curati, catalogo sintetico e due famiglie fittizie.
- **CI** (GitHub Actions): lint (ruff, mypy, eslint, tsc), unit test, test di proprietà del planner, migrazioni su Postgres effimero e `alembic check`, **test di contratto**: (1) JSON Schema esportato da `packages/contracts` confrontato con lo snapshot versionato, (2) OpenAPI di core e ai confrontati con lo snapshot (diff = revisione obbligatoria), (3) client TS rigenerato senza diff, (4) esempi in `contracts/examples/*.json` validi e `contracts/negative/*.json` invalidi, (5) test di isolamento TI su DB effimero.
- **Deploy indipendenti**: ogni servizio ha la propria pipeline sul PaaS, attivata da modifiche nella propria cartella o in `packages/contracts`. Le migrazioni girano come job pre-deploy di core, mai dai servizi in esecuzione.

### 3.2 Database, ruoli e migrazioni

**Unica autorità [P].** Alembic in `db/`, eseguito con il ruolo `passo_migrator` (proprietario degli schemi applicativi) su connessione in modalità sessione. Gestisce: `CREATE SCHEMA`, `CREATE EXTENSION` (pgmq ora; vector solo dopo il criterio §4.4), ruoli e grant, `ALTER TABLE … ENABLE/FORCE ROW LEVEL SECURITY`, policy, funzioni `SECURITY DEFINER` con `search_path` fisso, `REVOKE ALL ON SCHEMA … FROM anon, authenticated`, creazione del bucket e delle sue policy. Le migrazioni della Supabase CLI non si usano, per evitare due autorità. Gli schemi gestiti da Supabase (`auth`, `storage`) non si modificano, salvo righe di configurazione del bucket.

**Ruoli [P].**

| Ruolo | Login | Bypass RLS | Permessi |
|---|---|---|---|
| `passo_migrator` | sì (solo CI/deploy) | proprietario | DDL |
| `passo_core` | sì | **no** | DML su `app`, `ingest` (eccetto funzioni worker), `search`, `lab`; lettura `content` |
| `passo_worker` | sì | **no** | `EXECUTE` su `ingest.claim_job`, `record_attempt`, `complete_job`, `fail_job`, `lab.record_usage`; `pgmq` read/archive/set_vt sulla coda `extraction` |
| `anon`, `authenticated` (Supabase) | — | — | **nessun accesso** agli schemi applicativi; Data API disattivata per questi schemi |

**Schemi e tabelle principali [P].**

| Schema.tabella | Chiave e campi essenziali | Note |
|---|---|---|
| `app.household` | `id`, `label` (pseudonimo) | Unità di isolamento |
| `app.member` | `household_id`, `auth_user_id`, `role` (ADULT), `revoked_at` | Permessi letti a ogni richiesta |
| `app.student_profile` | `id`, `household_id`, `alias`, preferenze (RF01) | Nessun nome reale, nessuna diagnosi |
| `app.availability` | `profile_id`, `date`, `start`, `end`, `kind` (AVAILABLE, UNAVAILABLE) | |
| `app.commitment` | `id`, `household_id`, `profile_id`, `kind`, `subject`, `title`, `due_kind`, `due_date`, `due_time`, `estimate_min`, `estimate_confirmed`, `splittable`, `priority`, `insertion_seq`, `draft_id`, `version` | CHECK coerente con §3.7 |
| `app.work_item` | `commitment_id`, `minutes`, `deadline`, `deadline_rule` | Preparazione verifica = giorno prima |
| `app.plan` | `id`, `profile_id`, `date`, `version`, `status` (PROPOSED, ACTIVE, SUPERSEDED, REJECTED), `inputs_hash`, `diff_json` | Un solo ACTIVE per data (indice parziale unico) |
| `app.plan_block` | `plan_id`, `seq`, `start`, `end`, `type` (WORK, BREAK, MARGIN, PINNED, UNAVAILABLE), `work_item_id`, `state` (PENDING, IN_PROGRESS, DONE, SKIPPED), `actual_start`, `actual_end` | Stato effettivo, base della ripianificazione |
| `app.study_session` | `id`, `profile_id`, `block_id`, `exercise_id`, `current_step`, `state`, `opened_help[]` | Punto di ripresa |
| `app.session_event` | `event_id` (UUID dal client, PK), `session_id`, `type`, `at`, `payload` | Idempotenza della coda offline |
| `app.help_event` | `request_id` (PK), `session_id`, `step_id`, `kind`, `origin` (CURATED, AI), `outcome` | |
| `app.note` | `id`, `session_id`, `kind` (PRIVATE, QUESTION), `body` | |
| `app.summary` | `id`, `session_id`, `audience`, `selected_ids[]`, `snapshot_json` | Nessun invio |
| `ingest.source` | `id`, `household_id`, `sha256`, `mime`, `size`, `catalog_id`, `status` (PENDING_UPLOAD, READY, REJECTED, DELETED), `deleted_at` | UNIQUE (`household_id`, `sha256`) WHERE status ≠ DELETED |
| `ingest.source_page` | `source_id`, `file_index`, `printed_number`, `text`, `text_origin` (DOCUMENT_TEXT, OCR, NONE) | RF09 |
| `ingest.import_job` | `id`, `household_id`, `source_id`, `idempotency_key`, `status`, `attempts`, `max_attempts`=3, `deadline_at`, `cancel_requested` | UNIQUE (`household_id`, `idempotency_key`) |
| `ingest.job_attempt` | `job_id`, `attempt`, `started_at`, `ended_at`, `outcome`, `provider`, `model`, `input_tokens`, `output_tokens`, `cost_usd`, `cost_known` | Contabilità tentativi |
| `ingest.extraction_result` | `job_id` (PK), `attempt`, `envelope_json`, `created_at` | Scritto solo da `complete_job` |
| `ingest.draft` | `id`, `household_id`, `source_id`, `slot_key`, `origin` (MANUAL, AI), `fields_json`, `user_edited[]`, `status`, `possible_duplicate_of`, `version` | UNIQUE (`source_id`, `slot_key`) |
| `ingest.conflict` | `commitment_id`, `field`, `values_json`, `resolution`, `resolved_at` | T09 |
| `content.exercise`, `content.step`, `content.help_resource` | `content_version`, `expected_check` (solo test) | Riferimento didattico, distinto dal catalogo |
| `search.chunk` | `id`, `household_id`, `source_page_id`, `text`, `tsv` (`to_tsvector('italian', text)`), indice GIN | §4.4 |
| `lab.synthetic_catalog` | `sha256` (PK), `label`, `expected_ref`, `purpose` (EXTRACTION_EVAL, DEMO) | Catalogo chiuso |
| `lab.import_trial` | `id`, `household_id`, `case_id`, `method` (MANUAL, ASSISTED), `order_index`, `opened_at`, `confirmed_at`, `corrections`, `omissions`, `invented`, `cost_usd` | Misure §4.6 |
| `lab.ai_usage` | `id`, `operation` (EXTRACT, RETRIEVE, HINT, FORMULA, RETRY), `household_id`, `tokens`, `cost_usd`, `at` | RN07 |

### 3.3 Connessioni

**Rete del PaaS e Supabase [V, fonti in §5.5].** La connessione diretta di Supabase richiede IPv6 o il componente aggiuntivo IPv4 (circa 4 $/mese, solo piano Pro). Render non supporta IPv6 in uscita. Railway lo supporta se attivato per servizio. Il pooler condiviso Supavisor è IPv4: porta 6543 in modalità transazione, porta 5432 in modalità sessione. In modalità transazione i prepared statement non sono supportati.

**Scelta [P].**

| Processo | Connessione | Motivo |
|---|---|---|
| passo-core | Supavisor **transazione** (6543), psycopg 3 con `prepare_threshold=None` | Richieste brevi, contesto RLS impostato con `SET LOCAL`, quindi valido solo nella transazione |
| passo-worker | Supavisor **sessione** (5432) | Processo lungo, poche connessioni |
| Alembic | Supavisor **sessione** (5432); diretta solo con IPv6 o IPv4 add-on | DDL e lock |
| passo-ai | nessuna | Nessun accesso al DB |

**Dimensionamento, esempio numerico.** Ipotesi: progetto Supabase su compute Micro, limiti dichiarati nel listino: 60 connessioni dirette, 200 client del pooler [V, §5.5]. Le connessioni usate internamente da Supabase (Auth, Storage, monitoraggio) sono stimate in 20 [V].

| Voce | Formula | Valore |
|---|---|---|
| core: repliche × processi × (pool + overflow) | 2 × 2 × (4 + 2) | 24 client pooler (transazione) |
| worker: repliche × processi × (pool + overflow) | 1 × 1 × (2 + 1) | 3 client pooler (sessione) |
| migrazioni | 1 job × 2 | 2 client pooler (sessione) |
| sviluppo/amministrazione (psql, Studio) | margine | 5 |
| **Client del pooler** | 24 + 3 + 2 + 5 | **34 ≤ 200** |
| Connessioni server: pool di Supavisor per modalità transazione | da configurare [V default] | 15 |
| Connessioni server: modalità sessione (1:1) | 3 + 2 | 5 |
| Interne Supabase | ipotesi | 20 |
| **Connessioni server al Postgres** | 15 + 5 + 20 | **40 ≤ 60** (margine 20, 33%) |

Regola: alzare repliche o pool solo ricalcolando questa tabella; un allarme se le connessioni server superano l'80% del limite.

### 3.4 Autorizzazioni e contesto utente

**Login [P].** `passo-web` usa Supabase Auth (email + password o magic link) con la sola chiave pubblica. Gli account sono di adulti di famiglie fittizie (H3).

**Validazione in FastAPI [P].** Middleware `auth` in core:

1. Legge `Authorization: Bearer <jwt>`. Verifica firma con le chiavi pubbliche del progetto (JWKS, cache 10 min) [V: chiavi di firma asimmetriche attive sul progetto; altrimenti segreto condiviso HS256 conservato solo in core], `aud`, `iss`, `exp`.
2. Ricava `auth_user_id = sub`. Non usa claim personalizzati per i permessi.
3. A ogni richiesta legge `app.member` per `auth_user_id` con `revoked_at IS NULL` e ricava `household_id`. Revoca efficace alla richiesta successiva, indipendente dalla scadenza del token.
4. Costruisce `RequestContext(user_id, household_id, profile_ids, request_id)`.

**Propagazione nella transazione [P].** Ogni unità di lavoro di core apre una transazione e come prima istruzione esegue:

```sql
SELECT set_config('passo.household_id', :household_id, true),   -- true = solo questa transazione
       set_config('passo.actor_id', :user_id, true);
```

Le policy, su tabelle con `FORCE ROW LEVEL SECURITY`, sono del tipo:

```sql
CREATE POLICY household_isolation ON app.commitment
  USING (household_id = app.current_household())
  WITH CHECK (household_id = app.current_household());
-- app.current_household() = nullif(current_setting('passo.household_id', true), '')::uuid
```

Se il valore manca, la funzione restituisce NULL e la policy non restituisce righe: **errore chiuso**. Le policy si applicano ai ruoli `passo_core` e `passo_worker`, che non hanno `BYPASSRLS` e non sono proprietari delle tabelle.

**Riuso delle connessioni.** `set_config(..., true)` e `SET LOCAL` decadono a fine transazione, quindi il pooler in modalità transazione non trasferisce il contesto. Difese aggiuntive: nessuna query fuori da una transazione con contesto (il repository rifiuta una sessione senza `RequestContext`); test TI07 che alterna su **una sola connessione fisica** richieste di due famiglie e verifica che una query senza contesto restituisca zero righe.

**Job asincroni.** Il job registra `household_id` e `actor_id` alla creazione. Il worker, in `claim_job`, imposta lo stesso contesto dalla riga del job; le funzioni `SECURITY DEFINER` verificano che il job appartenga al contesto impostato. Il worker non accetta `household_id` dal messaggio di coda (contiene solo `jobId`).

**Ricerca.** La ricerca testuale (e in futuro vettoriale) gira in core dentro la stessa transazione con contesto: la policy su `search.chunk` filtra per famiglia, e la query filtra in più per `source_id` collegati alla sessione (RF14). Con pgvector si useranno ricerca esatta o filtro pre-indice per famiglia, per evitare che un indice approssimato restituisca pochi risultati dopo il filtro.

**Errori.** Una risorsa di un'altra famiglia restituisce `404 NOT_FOUND`, non `403`, per non confermare l'esistenza dell'ID.

### 3.5 File

**Bucket [P].** Bucket privato `sources`, percorso `{household_id}/{source_id}/original` e `/page-{n}.png`. Nessuna policy Storage per `anon` o `authenticated`: solo core, con la chiave server, firma URL. Alternativa fuori Supabase: qualsiasi storage compatibile S3 con URL prefirmati.

**Caricamento.**

1. `POST /v1/sources/uploads {mime, size, sha256}`: core rifiuta subito tipi diversi da PNG, JPEG, PDF, dimensioni > 10 MB, PDF dichiarati > 20 pagine, e **sha256 non presente in `lab.synthetic_catalog`**. Crea `source` PENDING_UPLOAD e restituisce un URL firmato di caricamento per quel solo percorso [V: durata configurabile dell'URL di upload firmato in Supabase; se non accorciabile, il rischio è contenuto perché l'oggetto è inutilizzabile fino alla verifica].
2. Il client carica.
3. `POST /v1/sources/{id}/complete`: core scarica l'oggetto, **ricalcola** sha256 (il valore dichiarato non è fidato), controlla magic bytes, dimensione, numero di pagine; se qualcosa non corrisponde elimina l'oggetto e marca REJECTED. Solo dopo, READY.
4. Lettura: URL firmati GET da 60 s, emessi da core dopo il controllo di appartenenza.

**Caricamenti incompleti e orfani.** Sweeper nel worker ogni ora: `source` PENDING_UPLOAD più vecchie di 2 h → elimina oggetto e riga; oggetti nel bucket senza riga READY (listing per prefisso) → eliminati; job su fonti DELETED → annullati.

**Test del catalogo chiuso.** TC1: caricare una foto qualsiasi (non nel catalogo) → `422 NOT_IN_SYNTHETIC_CATALOG` già al passo 1, nessun oggetto creato, nessuna chiamata ad `passo-ai`. TC2: dichiarare lo sha256 di un file del catalogo ma caricare un altro file → passo 3 rifiuta e cancella. TC3: file del catalogo → accettato. TC4: il registro di `passo-ai` mostra zero richieste durante TC1 e TC2. Dati usati nel test: immagini generate al volo dal test, mai foto reali.

### 3.6 Coda e worker

**Confronto [P].**

| Criterio | Supabase Queues / pgmq **[P]** | Redis (Render Key Value / Railway Redis) + worker |
|---|---|---|
| Servizi aggiuntivi | Nessuno | Uno, ~10 $/mese su Render [V §5.5] |
| Atomicità con lo stato | `INSERT import_job` + `pgmq.send` nella stessa transazione | Serve un outbox o si accettano job persi |
| Visibilità e retry | `read(vt)`, `set_vt`, `read_ct` | Da costruire (es. RQ, arq, Celery) |
| Ispezione | SQL | Strumenti Redis |
| Throughput | Ampiamente sufficiente per centinaia di job/ora | Superiore, non necessario |
| Fuori da Supabase | Estensione pgmq installabile su Postgres autonomo, oppure tabella con `FOR UPDATE SKIP LOCKED` | Invariato |

**Stato autorevole.** Il messaggio contiene solo `{"jobId": "...", "v": 1}`. Lo stato vive in `ingest.import_job`: QUEUED → RUNNING → SUCCEEDED | FAILED_PERMANENT | CANCELLED.

**Ciclo del worker.**

```text
loop:
  msgs ← pgmq.read('extraction', vt=120, qty=1)
  for m in msgs:
    job ← claim_job(m.jobId)               # imposta contesto RLS dalla riga del job
    if job.status in (SUCCEEDED, CANCELLED, FAILED_PERMANENT) or job.result_exists:
        pgmq.archive(m.id); continue       # redelivery dopo crash: nessun nuovo lavoro
    if job.cancel_requested or source.status = DELETED:
        mark CANCELLED; pgmq.archive(m.id); continue
    if m.read_ct > job.max_attempts:
        fail_job(job, 'MAX_ATTEMPTS'); pgmq.archive(m.id); continue   # fallimento definitivo
    attempt ← record_attempt(job, started)  # riga job_attempt, cost_known=false
    try:
      env ← ai.extract(job, attempt, timeout=60s)
      record_attempt(job, attempt, usage=env.usage, cost_known=true)
      outcome ← complete_job(job, attempt, env)   # transazione: rifiuta se annullato/fonte eliminata
      pgmq.archive(m.id)
    except Retryable:                        # timeout, 429, 5xx
      record_attempt(job, attempt, outcome=RETRYABLE)
      pgmq.set_vt(m.id, backoff(m.read_ct))  # 10 s, 40 s, 160 s
    except Permanent:                        # output invalido dopo 1 retry, file illeggibile
      fail_job(job, code); pgmq.archive(m.id)
```

**Crash dopo la chiamata AI e prima della conferma del messaggio.**

| Punto del crash | Cosa succede alla riconsegna (scaduto `vt`) | Costo |
|---|---|---|
| Dopo risposta del modello, prima di `complete_job` | Il job non ha risultato: nuovo tentativo, nuova chiamata | Pagato due volte. Il tentativo orfano resta con `cost_known=false`; il report costi lo stima dai token medi e lo conta come RETRY (RN07) |
| Dopo `complete_job`, prima di `archive` | `job.result_exists` = vero: archivia e basta | Nessuno |
| Durante `complete_job` | Transazione non committata: come il primo caso | Come il primo caso |

Per ridurre il doppio pagamento si potrebbe far scrivere a `passo-ai` una cache di risultati per `(jobId, attempt)`; non lo propongo ora perché darebbe ad `passo-ai` uno stato e un accesso al DB.

**Deduplicazione.** Idempotency-Key del client: UNIQUE (`household_id`, `idempotency_key`), la seconda POST restituisce lo stesso job. Un `extraction_result` per job (PK `job_id`). Materializzazione delle bozze una sola volta per job (`ingest.draft` UNIQUE (`source_id`, `slot_key`)).

**Annullamento.** `DELETE /v1/imports/{id}` imposta `cancel_requested` e lo stato CANCELLED se ancora QUEUED. Se RUNNING, il worker controlla prima della chiamata e `complete_job` rifiuta dopo. La UI torna subito al modulo manuale.

**Contabilità dei tentativi.** Ogni riga di `job_attempt` riporta esito, modello, token e costo; `lab.ai_usage` aggrega per operazione (EXTRACT, HINT, FORMULA, RETRY).

### 3.7 Contratti tipizzati: un'unica definizione

**Fonte unica [P].** Modelli Pydantic v2 in `packages/contracts` (`extra="forbid"` ovunque). Da qui: JSON Schema per il fornitore (output strutturato) e per la documentazione, OpenAPI di core e ai, client TypeScript per `passo-web` (openapi-typescript). Tre livelli separati:

| Livello | Chi lo produce | Contenuto |
|---|---|---|
| `ModelExtraction` | Il modello | Solo i dati letti: bozze, campi, evidenze |
| `ExtractionEnvelope` | `passo-ai` | `ModelExtraction` validato + metadati del servizio: versione schema, versione prompt, fornitore, modello, consumi, latenza, esito dei controlli in codice |
| `DraftView` | `passo-core` | Stato assegnato dall'app: id, `status`, `version`, `verification`, `userEdited`, `possibleDuplicateOf` |

```python
# packages/contracts/passo_contracts/extraction.py  (estratto)
HHMM = Annotated[str, StringConstraints(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")]

class DueKnown(StrictModel):
    kind: Literal["KNOWN"]
    date: date                      # ISO 8601, data senza orario resta data
    time: HHMM | None = None

class DueUnknown(StrictModel):      # «scadenza sconosciuta»
    kind: Literal["UNKNOWN"]

class DueNone(StrictModel):         # «nessuna scadenza»
    kind: Literal["NONE"]

DueDate = Annotated[DueKnown | DueUnknown | DueNone, Field(discriminator="kind")]

class BBox(StrictModel):            # coordinate normalizzate 0..1 sulla pagina
    x: confloat(ge=0, le=1); y: confloat(ge=0, le=1)
    w: confloat(gt=0, le=1); h: confloat(gt=0, le=1)

class Evidence(StrictModel):
    page_index: conint(ge=0)        # posizione nel file, non numero stampato
    quote: constr(min_length=1, max_length=300)
    bbox: BBox | None = None

class Field_[T](StrictModel):
    basis: Literal["EVIDENCE", "INFERENCE", "MISSING"]
    value: T | None
    evidence: list[Evidence] = []
    inference_note: constr(max_length=200) | None = None
    # validatori: EVIDENCE ⇒ value non nullo e ≥1 evidence
    #             INFERENCE ⇒ value non nullo e inference_note
    #             MISSING ⇒ value nullo, evidence vuota

class PageRange(StrictModel):
    from_: conint(ge=1) = Field(alias="from"); to: conint(ge=1)   # validatore: from ≤ to, ampiezza ≤ 200

class ModelDraft(StrictModel):
    slot: conint(ge=0, le=19)       # posizione nella fonte, stabile tra estrazioni
    kind: Field_[Literal["EXAM", "HOMEWORK", "STUDY", "OTHER"]]
    subject: Field_[constr(max_length=60)]
    title: Field_[constr(max_length=120)]
    due: Field_[DueDate]
    pages: Field_[PageRange]
    exercises: Field_[list[constr(max_length=10)]]
    issues: list[Literal["RELATIVE_DATE", "AMBIGUOUS_REFERENCE", "LOW_LEGIBILITY", "MISSING_DUE_DATE"]] = []

class ModelExtraction(StrictModel):
    drafts: conlist(ModelDraft, max_length=20)
```

Nota: `due` con `basis = EVIDENCE` e `value.kind = UNKNOWN` è lecito (il testo dice "vi comunicherò la scadenza"); `MISSING` significa che il testo non dice nulla.

**Esempio valido di `ExtractionEnvelope`** (fonte sintetica del 10/12/2026):

```json
{
  "schemaVersion": "extraction-envelope/2",
  "jobId": "0b6f0f8e-3c1a-4c2e-9a51-3f4f3c1d2e10",
  "attempt": 1,
  "service": {"promptVersion": "extract@4", "provider": "anthropic", "model": "claude-sonnet-5-5", "latencyMs": 6120},
  "usage": {"inputTokens": 2480, "outputTokens": 790, "costUsd": 0.01286},
  "checks": {"schema": "PASS", "dates": "PASS", "pageRanges": "PASS", "quotesInDocumentText": "NOT_APPLICABLE_IMAGE"},
  "output": {
    "drafts": [
      {
        "slot": 0,
        "kind": {"basis": "EVIDENCE", "value": "EXAM", "evidence": [{"page_index": 0, "quote": "verifica", "bbox": {"x": 0.31, "y": 0.12, "w": 0.09, "h": 0.04}}]},
        "subject": {"basis": "EVIDENCE", "value": "Fisica", "evidence": [{"page_index": 0, "quote": "Fisica.", "bbox": {"x": 0.05, "y": 0.12, "w": 0.08, "h": 0.04}}]},
        "title": {"basis": "EVIDENCE", "value": "Tre principi della dinamica", "evidence": [{"page_index": 0, "quote": "sui tre principi della dinamica", "bbox": {"x": 0.41, "y": 0.12, "w": 0.4, "h": 0.04}}]},
        "due": {"basis": "EVIDENCE", "value": {"kind": "KNOWN", "date": "2026-12-15", "time": null}, "evidence": [{"page_index": 0, "quote": "Martedì 15 dicembre 2026", "bbox": {"x": 0.14, "y": 0.12, "w": 0.17, "h": 0.04}}]},
        "pages": {"basis": "EVIDENCE", "value": {"from": 125, "to": 148}, "evidence": [{"page_index": 0, "quote": "pagine 125–148", "bbox": {"x": 0.2, "y": 0.17, "w": 0.15, "h": 0.04}}]},
        "exercises": {"basis": "MISSING", "value": null, "evidence": []},
        "issues": []
      },
      {
        "slot": 1,
        "kind": {"basis": "INFERENCE", "value": "HOMEWORK", "evidence": [], "inference_note": "esercizi assegnati da svolgere"},
        "subject": {"basis": "INFERENCE", "value": "Fisica", "evidence": [], "inference_note": "stesso paragrafo della verifica di fisica"},
        "title": {"basis": "EVIDENCE", "value": "Esercizi 31 e 32", "evidence": [{"page_index": 0, "quote": "esercizi 31 e 32", "bbox": {"x": 0.12, "y": 0.22, "w": 0.15, "h": 0.04}}]},
        "due": {"basis": "EVIDENCE", "value": {"kind": "UNKNOWN"}, "evidence": [{"page_index": 0, "quote": "vi comunicherò la scadenza", "bbox": {"x": 0.3, "y": 0.22, "w": 0.25, "h": 0.04}}]},
        "pages": {"basis": "MISSING", "value": null, "evidence": []},
        "exercises": {"basis": "EVIDENCE", "value": ["31", "32"], "evidence": [{"page_index": 0, "quote": "esercizi 31 e 32", "bbox": {"x": 0.12, "y": 0.22, "w": 0.15, "h": 0.04}}]},
        "issues": ["MISSING_DUE_DATE"]
      }
    ]
  }
}
```

**`DraftView` assegnato da core** (dopo la correzione del titolo):

```json
{
  "id": "d-7f3c",
  "sourceId": "src-demo-01",
  "slotKey": "src-demo-01#0",
  "status": "TO_CONFIRM",
  "version": 3,
  "userEdited": ["title"],
  "fields": {"title": {"value": "Verifica: principi della dinamica", "basis": "USER"}},
  "verification": {"due": "NEEDS_HUMAN", "title": "HUMAN_EDITED", "pages": "NEEDS_HUMAN"},
  "possibleDuplicateOf": null
}
```

**Test negativi obbligatori** (`contracts/negative/`): `due.kind = "KNOWN"` senza `date`; `due.kind = "UNKNOWN"` con `date`; `time = "29:59"`, `"24:00"`, `"9:5"`; `date = "2026-02-30"`; campo sconosciuto (`status`, `confidence`) a qualunque livello; `basis = "EVIDENCE"` senza evidence; `basis = "MISSING"` con valore; `pages.from > pages.to`; `bbox.w = 0`; 21 bozze; `slot` duplicato.

**Controlli in codice dopo lo schema** (in `passo-ai` e di nuovo in core, RN05): date nell'intervallo `receivedOn − 30 gg … + 365 gg`; giorno della settimana citato coerente con la data; data relativa senza `receivedOn` → `MISSING` + `RELATIVE_DATE`; `page_index` < numero di pagine del file; citazioni nel testo del documento quando esiste uno strato di testo (§3.8).

### 3.8 Evidenze: cosa prova cosa

Una citazione presente nella trascrizione fatta dallo stesso modello non dimostra che la lettura sia giusta. Quindi l'app distingue la **base** dichiarata dal modello e la **verifica** assegnata dall'app:

| Origine del testo | Come si ottiene | Cosa può verificare il codice | Stato di verifica assegnato |
|---|---|---|---|
| `DOCUMENT_TEXT` | Strato di testo del PDF estratto in modo deterministico (pypdf/pdfminer) | La citazione esiste nella pagina indicata | `CODE_MATCHED` (la citazione c'è; l'interpretazione resta da confermare) |
| `OCR` | OCR indipendente dal modello (Tesseract `ita`) sul ritaglio | Concordanza tra citazione del modello e OCR | `OCR_AGREES` o `OCR_DISAGREES` |
| `MODEL_READING` | Lettura multimodale del modello | Niente | `NEEDS_HUMAN` |
| Inferenza | Ragionamento del modello | Solo coerenza formale | `NEEDS_HUMAN` |

- Ogni campo mostra **accanto il ritaglio** dell'immagine (dal `bbox`, allargato del 20%) o la pagina intera se `bbox` manca o è incoerente. Il numero di pagina mostrato è `page_index + 1` ("pagina 1 del file"), distinto dal numero stampato.
- Ambiguità (due date possibili, riferimento a "la prossima settimana") → issue visibile e campo vuoto in attesa di scelta.
- **Responsabilità**: la conferma è dell'utente. L'app non marca mai "verificato" un campo `MODEL_READING`. OCR di controllo nel backlog come opzionale (B18b, rinviato): senza, tutti i campi di immagini sono `NEEDS_HUMAN`.

### 3.9 Duplicati: tre livelli separati

| Livello | Identità | Comportamento |
|---|---|---|
| File | `sha256` del contenuto per famiglia | Stesso file ⇒ stessa `source`. Nessuna nuova riga |
| Operazione | `Idempotency-Key` per job; `(job_id)` per risultato; `(source_id, slot_key)` per bozza | Retry e doppio clic non duplicano |
| Equivalenza semantica | `semantic_key = norm(subject) | kind | due | pages | exercises` | **Solo segnalazione**: `possible_duplicate_of`, badge "forse già presente", scelta all'utente. Nessuna fusione automatica |

**Ri-estrazione dello stesso file** (T02): stessa `source`, nuovo job (l'utente lo ha chiesto) o nessun job (se il risultato esiste, si propone di riusarlo). Le bozze si abbinano per `slot_key = source_id#slot`. Se il modello cambia l'ordine degli slot, l'abbinamento è confermato solo se anche `kind` e almeno uno tra `pages` ed `exercises` coincidono; altrimenti nuova bozza con `possible_duplicate_of`. I campi in `user_edited` non vengono mai sovrascritti; un valore nuovo diverso da uno confermato genera `ingest.conflict` (T09), non una modifica. Bozze scartate restano scartate.

**Due verifiche simili** (stessa materia, date diverse, fonti diverse): mai fuse. Se l'utente indica che sono la stessa, si crea un conflitto sulla data e resta un solo impegno con la data già confermata (T09).

**Effetto sulle misure.** Le prove di confronto registrano `case_id`; una prova su un caso con duplicato preesistente viene marcata ed esclusa dalle medie, così un titolo corretto in precedenza non falsa il tempo.

### 3.10 Cancellazione

**Elimina fonte** (`DELETE /v1/sources/{id}`, con `?dryRun=true` per l'impatto):

1. Transazione in core: `source.status = DELETED`, `deleted_at` (resta solo un tombstone con id, famiglia, sha256 per bloccare ri-creazioni tardive); elimina `source_page`, `search.chunk`, bozze non confermate, `extraction_result`; `import_job` → CANCELLED; formule derivate → INVALIDATED; riferimenti → `SOURCE_DELETED`; impegni confermati restano con nota "fonte eliminata".
2. Dopo il commit: cancellazione dell'oggetto Storage; in caso di errore lo sweeper riprova.
3. **Worker in esecuzione**: se ha già chiamato il modello, `complete_job` trova la fonte DELETED e scarta il risultato; il tentativo resta in contabilità senza contenuti. Una risposta tardiva non può ricreare dati.
4. **Cache**: IndexedDB del client riceve un evento di invalidazione al successivo sync; il service worker non mette in cache file utente (solo bundle e contenuti curati).
5. **Log**: non contengono contenuti per costruzione (§3.12).

**Cosa resta e per quanto [V].**

| Luogo | Permanenza dopo la cancellazione |
|---|---|
| Backup giornalieri Supabase (piano Pro) | Fino a 7 giorni (retention del piano); con PITR, per la finestra PITR |
| Piano Free | Nessun backup incluso [V]: la cancellazione è definitiva, ma non c'è ripristino |
| Oggetti Storage nei backup | Da verificare se i backup del DB includono gli oggetti |
| Fornitore AI | Secondo i suoi termini di conservazione dei dati via API [V prima di qualsiasi dato reale] |
| Tombstone | Indefinito, senza contenuti |

**T08 esteso.** (a) Nota privata e domanda assenti dal riepilogo famiglia. (b) Avviare un'estrazione, bloccare il worker dopo la risposta del modello (punto di iniezione nei test), eliminare la fonte, sbloccare: nessuna bozza creata, `extraction_result` assente, job CANCELLED. (c) Dopo la cancellazione: zero righe con quel `source_id` in tutte le tabelle tranne il tombstone, oggetto Storage assente, ricerca FTS senza risultati per una stringa canarino presente nella fonte, URL firmato precedente che restituisce 404 dopo la scadenza.

### 3.11 Offline

**Cosa tiene IndexedDB [P]:** contenuti curati di fisica (10 esercizi, indizi, schede), la sessione in corso (esercizio, passaggio, aiuti aperti), il piano di oggi in sola lettura, una **coda di eventi di sessione** (Pausa, Riprendi, Ho finito, aiuto aperto, nota) con `eventId` UUID. Nessun journal completo; l'agenda non si modifica offline.

| Situazione | Come si riconosce | Cosa resta utilizzabile | Recupero |
|---|---|---|---|
| Modello indisponibile (timeout, errore, budget) | core risponde `AI_UNAVAILABLE` | Tutto tranne import assistito e indizi AI: modulo manuale, indizi curati, piano | Nessuno necessario; un nuovo tentativo usa la stessa chiave idempotente |
| Backend irraggiungibile, rete presente | `fetch` fallisce verso core, risponde altro (es. pagina di prova) | Sessione in corso, indizi curati, piano di oggi in lettura | Eventi in coda; invio al ritorno, il server deduplica per `eventId` |
| Nessuna rete | `navigator.onLine = false` e fetch fallito | Come sopra | Come sopra |
| Sessione scaduta (JWT) | 401 | Come sopra finché non si rientra | Rinnovo token, poi invio coda |

Il ripristino non conta come studio il tempo a schermo chiuso: il client invia `PAUSE` su `visibilitychange` e, se il processo viene ucciso, il server chiude il segmento all'ultimo heartbeat ricevuto (RN02).

### 3.12 Log e dispositivo condiviso

**Log senza contenuti [P].** Logging strutturato JSON con allowlist di campi: `request_id`, `route`, `status`, `latency_ms`, `household_hash` (HMAC), `job_id`, `operation`, `model`, `tokens`, `cost_usd`, `error_code`. Gli handler di eccezione non stampano corpi di richiesta. Test: le fonti sintetiche contengono la stringa canarino `CANARY-PASSO-7Q2`; un test end-to-end raccoglie i log di tutti i servizi e fallisce se la trova (TI08).

**Dispositivo condiviso [P, prima di un pilota reale].** Il login è dell'adulto. Proposta: PIN di 4–6 cifre per aprire "Note private" e "Domande", verificato da core (hash Argon2 per profilo), con sblocco per 10 minuti; riepilogo famiglia come vista di sola lettura della selezione. Non richiesto per la demo con dati sintetici.

### 3.13 Pianificatore: correzione della ripianificazione

**Difetto 0.1.** Selezionare "i blocchi con inizio futuro" alle 16:15 fa sparire la pausa delle 15:55 e storia delle 16:00, perché il loro orario previsto è passato anche se non sono stati eseguiti.

**Correzione [P].** Si seleziona per **stato effettivo** (`DONE`, `IN_PROGRESS`, `PENDING`), non per orario. Si costruisce una linea del tempo di intervalli liberi e si ricolloca in ordine il lavoro non eseguito.

```text
function replan(plan, now, availability, unavailable[], pinned[], prefs):
  done      ← blocks where state = DONE                       # conservati con orari effettivi
  pinnedB   ← blocks where type = PINNED                      # conservati, mai spostati
  pending   ← blocks where state = PENDING and type ∈ {WORK, BREAK}, in seq order
  dayEnd    ← availability.end                                # conservato
  cursor    ← max(now, max(done.actual_end))
  free      ← intervals [cursor, dayEnd] minus unavailable minus pinnedB   # disgiunti, ordinati
  out ← []; carry ← []; lastWasWork ← last done/pinned block ends at cursor and is WORK
  for b in pending:
    if b.type = BREAK:
      if lastWasWork: s ← place(free, b.minutes)              # mai eliminata
                      if s: out += BREAK(s); lastWasWork ← false
      continue
    if lastWasWork: s ← place(free, prefs.break); if s: out += BREAK(s)
    if b.item.splittable:
      while b.remaining > 0 and (s ← nextFree(free)):
        len ← min(b.remaining, s.len)
        out += WORK(b.item, s.start, len); consume(free, len); b.remaining −= len
        lastWasWork ← true
        if b.remaining > 0 and s exhausted and next interval follows a pinned block:
           insert BREAK after pinned if gap < prefs.break       # pausa dopo un fissato
    else:
      s ← firstFreeOfLength(free, b.minutes)
      if s: out += WORK(b.item, s.start, b.minutes); consume(free); lastWasWork ← true
      else b.remaining unchanged
    if b.remaining > 0: carry += (b.item, b.remaining)
  margin ← free left at end of day → MARGIN; marginConsumed ← original.margin − margin
  for (item, m) in carry:
    slot ← first future day slot with end ≤ item.deadline
    suggestions += slot ? MOVE(item, m, slot) : DEADLINE_CONFLICT(item, m)
  assert noOverlap(done ∪ pinnedB ∪ out)                      # invarianti
  assert Σ work(out) + Σ carry = Σ remaining(pending WORK)   # nessun minuto perso
  assert count(BREAK in out) ≥ count(pending BREAK placeable) # nessuna pausa sparita in silenzio
  return Proposal(after = done ∪ pinnedB ∪ out, carry, suggestions, marginConsumed, status = PROPOSED)
```

Regola delle pause: una pausa è richiesta tra due blocchi di lavoro (inclusi i fissati) se lo spazio tra loro è inferiore a `prefs.break`; un intervallo indisponibile di almeno `prefs.break` minuti vale come pausa. Le pause già in piano non si eliminano mai: se non c'è spazio, compaiono nell'elenco dei conflitti.

**T03 riprodotto.** Disponibilità 15:00–16:30. Piano: Matematica 15:00–15:25, pausa 15:25–15:30, Fisica 15:30–15:55, pausa 15:55–16:00, Storia (divisibile) 16:00–16:20, margine 16:20–16:30. Fisica termina alle 16:15.

| Passo | Valore |
|---|---|
| `done` | Matematica (15:00–15:25), pausa (15:25–15:30), Fisica (15:30–16:15) |
| `pending` | pausa (5'), Storia (20') — selezionate per stato, benché previste prima delle 16:15 |
| `free` | [16:15, 16:30] = 15' |
| Pausa | 16:15–16:20 |
| Storia | 16:20–16:30 (10') |
| `carry` | Storia 10' → proposta di riprogrammazione solo se esiste uno slot entro la scadenza |
| Margine consumato | 10' |
| Conti | lavoro 10 + carry 10 = 20 residui ✓ · nessuna sovrapposizione ✓ · pause 1/1 ✓ · nessun cambio senza conferma ✓ |

**T03b (nuovo).** Disponibilità 15:00–17:00, intervallo indisponibile 16:20–16:35, Inglese **fissato** 16:35–16:50. Piano iniziale: Matematica 15:00–15:25, pausa 15:25–15:30, Fisica 15:30–15:55, pausa 15:55–16:00, Storia 16:00–16:20, [indisponibile 16:20–16:35], Inglese fissato 16:35–16:50, margine 16:50–17:00. Fisica termina alle 16:15.

| Passo | Valore |
|---|---|
| `free` | [16:15, 16:20] e [16:50, 17:00] (indisponibile e fissato esclusi) |
| Pausa pendente | 16:15–16:20 |
| Storia | Nessuno spazio tra 16:20 e 16:50 (indisponibile + fissato). Dopo Inglese serve una pausa (spazio 0 < 5'): pausa 16:50–16:55, Storia 16:55–17:00 (5') |
| `carry` | Storia 15' |
| Margine consumato | 10' (16:50–17:00 usato da pausa + storia) |
| Conti | lavoro 5 + carry 15 = 20 ✓ · nessuna sovrapposizione con indisponibile e fissato ✓ · fissato invariato ✓ · pause 2 (1 pendente + 1 dopo il fissato) ✓ |

Test: `test_replan_t03`, `test_replan_t03b`, più test di proprietà Hypothesis su piani casuali che verificano le tre asserzioni e il determinismo (stessi input ⇒ stesso `inputs_hash` e stesso output).

### 3.14 Interfacce REST

Errori in formato RFC 9457 (`application/problem+json`) con `code` stabile. Tutte le POST che creano risorse accettano `Idempotency-Key` (conservata 24 h). Le modifiche usano `If-Match: <version>` (412 se cambiata).

**passo-core (pubblico, `/v1`)**

| Metodo e percorso | Scopo | Risposte principali | Requisiti |
|---|---|---|---|
| `POST /sources/uploads` | Prenota un caricamento | 201, 413 TOO_LARGE, 415 UNSUPPORTED_TYPE, 422 NOT_IN_SYNTHETIC_CATALOG | RF12 |
| `POST /sources/{id}/complete` | Verifica oggetto | 200 READY, 422 HASH_MISMATCH, 422 UNREADABLE | RF12 |
| `GET /sources/{id}/pages/{n}/url` | URL firmato 60 s | 200, 404 | RF09 |
| `DELETE /sources/{id}?dryRun=` | Impatto o cancellazione | 200 `DeletionImpact`, 204 | RF11 |
| `POST /imports` | Avvia estrazione asincrona | 202 `{importId, status}` | RF12, RF16 |
| `GET /imports/{id}` | Stato + bozze | 200 QUEUED/RUNNING/READY/FAILED/CANCELLED | RF12, RF13 |
| `DELETE /imports/{id}` | Annulla | 202 | RN06 |
| `POST /drafts` | Bozza manuale | 201 | RF02 |
| `PATCH /drafts/{id}` | Modifica campi | 200, 412 | RF02 |
| `POST /drafts/{id}/confirm` · `/discard` | Conferma o scarta | 200 `Commitment`, 409 CONFLICT_OPEN | RF03 |
| `POST /conflicts/{id}/resolve` | Rettifica esplicita | 200 | T09 |
| `GET /plans/{date}` | Piano attivo | 200 | RF04 |
| `POST /plans/{date}/proposals` | Nuova proposta | 201 `PlanProposal` | RF04 |
| `POST /plans/{date}/replan` | Ripianifica dopo ritardo | 201 `PlanProposal` | RF05 |
| `POST /plan-proposals/{id}/accept` · `/reject` | Decide | 200 | RF04, RF05 |
| `POST /sessions` · `GET /sessions/{id}` | Avvia, riprende | 201, 200 | RF06, RF07 |
| `POST /sessions/{id}/events` | Batch di eventi (offline) | 200 `{accepted, duplicates}` | RF07, RN02 |
| `POST /sessions/{id}/help` | Aiuto | 200 `HelpResponse` | RF08, RF15 |
| `POST /summaries` · `GET /summaries/{id}/preview` | Riepilogo | 201, 200 | RF10 |
| `POST /trials` · `PATCH /trials/{id}` | Misure confronto | 201, 200 | Ipotesi 1 |

**passo-ai (privato, `/internal/v1`, token di servizio su rete privata)**

| Metodo e percorso | Input | Output | Timeout | Errori |
|---|---|---|---|---|
| `POST /extract` | `{jobId, attempt, mime, bytesB64, pageCount, documentText?: [{pageIndex, text}], receivedOn, timezone}` | `ExtractionEnvelope` | 60 s | 422 UNREADABLE, 502 INVALID_MODEL_OUTPUT, 503 PROVIDER_UNAVAILABLE, 504 PROVIDER_TIMEOUT, 429 BUDGET_EXCEEDED |
| `POST /hint` | `{requestId, step: {id, prompt}, kind, excerpts: [{excerptId, pageRef, text}] (1–3), forbidden: ["4 m/s²", ...]}` | `HintEnvelope` | 8 s | come sopra |
| `GET /health` | — | `{providers: {...}}` | 2 s | — |

`HintEnvelope.output`: `{status: OK | REFUSED_SOLUTION, text ≤ 400, citations: [{excerptId, quote}] (≥1 se OK)}`. Controlli: `excerptId` tra quelli inviati, `quote` contenuta nell'estratto, nessuna stringa di `forbidden` (con varianti di formato) nel testo. Una citazione inesistente rende la risposta inutilizzabile (RN05).

**Messaggio di coda** `extraction`: `{"jobId": "uuid", "v": 1}`.

**Esempio di `HelpResponse` (fonte assente, T05)**:

```json
{
  "requestId": "h-21b7",
  "curated": {"kind": "HINT", "text": "Quale grandezza si misura in newton?", "provenance": "PASSO_CURATED", "label": "Scheda Passo, non dal tuo libro"},
  "ai": {"status": "NO_SOURCE", "missing": [{"printedPages": {"from": 125, "to": 148}, "reason": "PAGES_NOT_UPLOADED"}]},
  "actions": ["UPLOAD_PAGE", "SHOW_CURATED", "ASK_TUTOR"]
}
```

### 3.15 Uscita da Supabase

| Dipendenza Supabase | Alternativa con PostgreSQL autonomo | Impatto |
|---|---|---|
| PostgreSQL gestito | Qualsiasi Postgres 15+ (Neon, RDS, Crunchy, autogestito) | Basso: Alembic ricrea tutto; dump/restore |
| Supavisor | PgBouncer in modalità transazione | Basso: stessa configurazione psycopg |
| Auth (GoTrue) | Keycloak, Ory, Auth0, Cognito; la validazione JWT in core cambia solo JWKS e issuer | Medio: migrazione utenti (hash password esportabili [V]) |
| Storage | S3, R2, MinIO con URL prefirmati | Basso: interfaccia `BlobStore` in core |
| Queues (pgmq) | Estensione pgmq installata, o tabella con `SKIP LOCKED` | Basso |
| pgvector | Estensione standard | Nullo |
| Backup | pgBackRest / snapshot del fornitore | Da progettare |

Le dipendenze da Supabase sono confinate in tre adattatori di core (`SupabaseAuthVerifier`, `SupabaseBlobStore`, `PgmqQueue`) e in una migrazione marcata `supabase_only` (bucket).

---

## 4. Strategia AI

### 4.1 Cosa fa l'AI e cosa no

| Operazione | Modalità | Chi decide |
|---|---|---|
| Estrazione consegne da screenshot/PDF | Asincrona (worker → passo-ai) | Lo studente o il genitore confermano ogni bozza |
| Indizio su un passaggio | Sincrona, ≤ 8 s, solo con estratti pertinenti | Lo studente sceglie se usarlo; l'indizio curato è sempre visibile prima |
| Formulario da pagine | Asincrona | Rinviata dopo l'MVP (taglio, §6.1) |
| Pianificazione | **Mai AI**: planner deterministico | — |

### 4.2 Adattatori [P]

```python
class ModelAdapter(Protocol):
    name: str
    async def extract(self, req: ExtractRequest, *, timeout_s: float) -> RawModelResult: ...
    async def hint(self, req: HintRequest, *, timeout_s: float) -> RawModelResult: ...
# RawModelResult = testo JSON grezzo + usage + latenza; la validazione è comune e fuori dall'adattatore
```

| Adattatore | Ruolo | Note |
|---|---|---|
| `AnthropicAdapter` | **Primo, funzionante** | SDK Python ufficiale `anthropic`; output strutturato vincolato allo JSON Schema esportato da `packages/contracts`; immagini e PDF come blocchi di contenuto. Modello di partenza per qualità: Claude Sonnet 5.5; candidato economico: Claude Haiku 5.5 (confronto in eval) [V prezzi §5.5] |
| `ProviderBAdapter` | **Secondo, per confronto** | Un altro fornitore multimodale con output strutturato (scelta del fornitore in sede di eval; listino da verificare). Usato solo dall'harness `eval/`, non in produzione |
| `ReplayAdapter` | Test, CI, demo senza spesa | Restituisce risposte registrate per sha256 del catalogo; simula timeout, JSON invalido, budget esaurito |

Configurazione `operation → adapter, model, max_tokens, timeout` in un file versionato letto da `passo-ai`; cambio modello senza toccare core o worker. Il prompt è versionato (`extract@4`) e registrato in ogni envelope.

### 4.3 Dati inviati a terzi

Solo da `passo-ai`. Estrazione: bytes del file del catalogo, testo del PDF se esiste, data di ricezione, fuso. Indizio: testo del passaggio, tipo di aiuto, 1–3 estratti di pagine sintetiche, stringhe vietate. Mai: id di famiglia o utente, note, riepiloghi, alias. Prima di qualsiasi dato reale: verifica dei termini di conservazione e della regione di elaborazione del fornitore [V].

### 4.4 Ricerca: testo prima, vettori dopo

**Ora [P].** PostgreSQL full-text search con configurazione `italian` su `search.chunk` (un chunk per pagina o per paragrafo da ~500 caratteri), più ricerca esatta su numeri di pagina, esercizio e simboli (pg_trgm o espressioni regolari). Filtri obbligatori: famiglia (RLS), fonti collegate alla sessione, materia. Soglia di pertinenza calibrata sul set di prova; sotto soglia ⇒ `NO_SOURCE` e nessuna chiamata al modello.

**pgvector: disponibile, non attivo.** L'estensione è disponibile su Supabase [V]; la migrazione che la crea è scritta ma non applicata finché non scatta il criterio.

**Criterio per introdurre gli embedding.** Set di 30 domande derivate dai passaggi dei 10 esercizi, con la pagina corretta annotata dal tutor. Si introducono se FTS ha recall@3 < 80% **e** un modello di embedding, sullo stesso set, migliora di almeno 10 punti senza peggiorare la precisione dei rifiuti (domande senza pagina pertinente).

**Quando si introducono.**

| Aspetto | Scelta |
|---|---|
| Modello | Multilingue con buona resa in italiano, scelto con lo stesso harness; preferibilmente lo stesso fornitore già autorizzato per evitare un nuovo trasferimento dati |
| Dimensione | Fissata dal modello; colonna `vector(N)` in tabella `search.chunk_embedding(chunk_id, model_id, embedding)`; una tabella o partizione per `model_id` |
| Reindicizzazione | Job in coda `embedding` per chunk; cambio modello = nuova tabella popolata in background, poi cambio del puntatore attivo; la vecchia si elimina |
| Indice | Ricerca esatta per famiglia finché i chunk per famiglia sono < 10.000; HNSW solo oltre, con filtro per famiglia prima dell'ordinamento |
| Controllo delle fonti | Ogni risultato porta `source_page_id`; la cancellazione di una fonte elimina i suoi embedding nella stessa transazione; nessun embedding senza chunk |

### 4.5 Verifiche in codice e revisione umana

| In codice (bloccante) | Persone |
|---|---|
| Schema, enum, campi sconosciuti, date, orari | Correttezza fisica degli indizi e dei 10 esercizi (tutor) |
| Coerenza giorno della settimana, finestra plausibile | Conferma di ogni bozza (studente/genitore) |
| Citazioni nel testo del PDF; citazioni dell'indizio negli estratti inviati | Lettura dei campi `NEEDS_HUMAN` accanto al ritaglio |
| Nessun risultato numerico vietato nel primo indizio | Etichettatura del set di valutazione |
| Nessuna mutazione di agenda o piano da output AI | Revisione dei casi di dati inventati |

### 4.6 Misure: protocollo di confronto e qualità

**Separazione dei materiali [P].** `content/physics/` (10 esercizi revisionati) è il riferimento didattico e non si usa per misurare l'estrazione. `synthetic/extraction/` (≥ 20 casi: date esplicite e relative, più materie, foto sfocate, duplicati, conflitti di data, consegne multiple, un PDF con testo e uno scansionato) serve solo alle misure.

**Confronto manuale vs assistito (ipotesi 1).**

- Coppie di casi equivalenti (stessa struttura, contenuto diverso), es. caso A3 manuale e A3' assistito.
- Ordine alternato per partecipante e per coppia (schema ABBA) per neutralizzare l'apprendimento.
- Per ogni prova (`lab.import_trial`): tempo dall'apertura della vista fino all'ultima conferma o scarto; numero di correzioni di campo; omissioni (campi o consegne attese mancanti); dati inventati (valori con base EVIDENCE non presenti nel documento); costo AI di tutti i tentativi.
- **Costo per consegna confermata** = Σ costo dei tentativi della prova / numero di impegni confermati corretti.
- Esito positivo provvisorio: mediana del tempo assistito < mediana manuale, con zero conferme automatiche e dati inventati ≤ 1 per 20 casi.

**Qualità dell'estrazione (harness `eval/`).** Per adattatore e modello: esattezza per campo, omissioni, dati inventati, quota di campi `NEEDS_HUMAN`, latenza p50/p95, costo per caso. Blocco della prova se il sistema conferma da solo o presenta come verificato un riferimento inventato.

**Indizi (ipotesi 2).** Quota di indizi AI con citazione valida; quota di risposte `NO_SOURCE` corrette; zero soluzioni anticipate sui 10 esercizi; latenza p95 ≤ 8 s.

---

## 5. Costi e operatività

Prezzi in USD come pubblicati dai fornitori; conversione con H6. Nessuna spesa in questa fase: le cifre servono a decidere.

### 5.1 Ipotesi di carico

| Grandezza | Per utente attivo/mese | 1 utente | 100 | 500 |
|---|---|---|---|---|
| Richieste API core | ~3.000 | 3 k | 300 k | 1,5 M |
| Job di estrazione | 30 | 30 | 3.000 | 15.000 |
| Indizi AI chiamati | 40 | 40 | 4.000 | 20.000 |
| Storage file cumulato | 20 MB | 0,02 GB | 2 GB | 10 GB |
| Traffico in uscita (app + file) | 50 MB | 0,05 GB | 5 GB | 25 GB |
| Righe DB | trascurabile (< 50 MB per 500 utenti) | | | |

### 5.2 Infrastruttura: Render e Railway a parità di carico

Stessi 3 servizi backend + sito statico + Supabase. Profilo di risorse per servizio stimato: core 0,25 GB / 0,1 vCPU medi, ai 0,2 GB / 0,05 vCPU, worker 0,2 GB / 0,05 vCPU [P, da misurare].

| Voce | Render 1 | Render 100 | Render 500 | Railway 1 | Railway 100 | Railway 500 |
|---|---|---|---|---|---|---|
| Piano workspace | Hobby 0 $ | 0 $ | 0 $ | Hobby 5 $, scalati dall'uso | (incluso) | (incluso) |
| passo-core | 7 $ (512 MB, < 1 CPU) | 7 $ | 14 $ (2 istanze) | ~4,5 $ | ~5,5 $ | ~11 $ (2 repliche) |
| passo-ai (privato) | 7 $ | 7 $ | 7 $ | ~2,5 $ | ~3 $ | ~4 $ |
| passo-worker | 7 $ | 7 $ | 7 $ | ~2,5 $ | ~3 $ | ~5 $ |
| passo-web statico | 0 $ [V] | 0 $ | 0 $ | ~0,5 $ (container minimo) | ~0,5 $ | ~1 $ |
| Traffico in uscita | incluso 5 GB | incluso | (25−5) × 0,15 = 3 $ | 0,05 $/GB ≈ 0 | 0,25 $ | 1,25 $ |
| **Totale PaaS** | **21 $** | **21 $** | **31 $** | **~10 $** | **~12 $** | **~22 $** |
| Coda pgmq | 0 $ | 0 $ | 0 $ | 0 $ | 0 $ | 0 $ |
| (Alternativa Redis) | +10 $ Key Value | +10 $ | +10 $ | +~2 $ uso | +~2 $ | +~3 $ |

Formula Railway: `max(5, Σ_servizi (RAM_GB × 10 + vCPU × 20) + egress_GB × 0,05)` $/mese. Formula Render: `Σ istanze × prezzo istanza + max(0, egress_GB − 5) × 0,15` $/mese.

**Supabase (uguale per entrambi).**

| | 1 utente | 100 | 500 |
|---|---|---|---|
| Piano | Free 0 $ (pausa dopo 1 settimana di inattività, nessun backup [V]) oppure Pro 25 $ | Pro 25 $ (compute Micro coperto dal credito di 10 $) | Pro 25 $ + eventuale Small (15 $ − 10 $ di credito = +5 $) |
| Storage file | incluso (1 GB Free / 100 GB Pro) | incluso | incluso (10 GB) |
| Egress | incluso | incluso | incluso (25 GB ≤ 250 GB) |
| MAU Auth | inclusi | inclusi | inclusi |
| IPv4 add-on | non necessario (pooler) | — | — |
| **Totale** | **0–25 $** | **25 $** | **25–30 $** |

**Costi fissi e marginali.** Fissi: servizi PaaS (Render 21 $, Railway ~10 $ a vuoto) e piano Supabase (0 o 25 $). Marginali: AI per utente (§5.3), traffico oltre le quote, repliche aggiuntive oltre ~300 utenti attivi [P]. Fino a 500 utenti l'infrastruttura pesa meno di 0,15 $/utente; l'AI domina.

### 5.3 AI

Formula per utente attivo/mese:

```
C_ai = Σ_op n_op × (1 + r_retry) × (Tin_op × Pin + Tout_op × Pout) / 10^6 × fx
```

Token stimati [P, da misurare]: estrazione 2.500 in / 800 out (l'output include i riquadri); indizio 3.000 / 300; formulario 20.000 / 1.500. `r_retry` = 10%. Volumi: leggero 10 estrazioni, 15 indizi, 2 formulari; tipico 30 / 40 / 6; intenso 80 / 150 / 15.

Prezzi (listino API Anthropic, USD per milione di token input/output, tabella di riferimento dell'SDK aggiornata al 3 novembre 2026 [V su pagina prezzi ufficiale]): Haiku 5.5 0,10 / 0,50; Sonnet 5.5 2 / 10; Opus 5.5 4 / 20.

| Per operazione | Haiku 5.5 | Sonnet 5.5 | Opus 5.5 |
|---|---|---|---|
| Estrazione | 0,00065 $ | 0,013 $ | 0,026 $ |
| Indizio | 0,00045 $ | 0,009 $ | 0,018 $ |
| Formulario | 0,00275 $ | 0,055 $ | 0,11 $ |

| Profilo (€/utente/mese) | Haiku 5.5 | Sonnet 5.5 | Opus 5.5 |
|---|---|---|---|
| Leggero | 0,02 | 0,39 | 0,78 |
| Tipico | 0,06 | 1,13 | 2,26 |
| Intenso | 0,17 | 3,36 ⚠ | 6,72 ⚠ |

Esempio, tipico con Sonnet: `(30 × 0,013 + 40 × 0,009 + 6 × 0,055) × 1,1 × 0,95 = 1,13 €`. Il formulario pesa il 30% del costo tipico e nell'MVP è rinviato.

Il secondo fornitore va calcolato con la stessa formula dopo aver verificato il suo listino. Superata la soglia di budget, `passo-ai` risponde `BUDGET_EXCEEDED` e l'app passa al manuale (RF16).

### 5.4 Totale mensile indicativo (uso tipico, Sonnet 5.5, in €)

| | 1 utente | 100 | 500 |
|---|---|---|---|
| Render + Supabase | 20 (Free) / 44 (Pro) | 44 | 58 |
| Railway + Supabase | 10 (Free) / 33 (Pro) | 35 | 49 |
| AI | 1 | 113 | 565 |
| **Totale Render** | **21–45** | **157** | **623** |
| **Totale Railway** | **11–34** | **148** | **614** |

Con Haiku 5.5, se la qualità regge, l'AI a 500 utenti scende a circa 28 €/mese.

**Operatività per una persona [P].** Deploy da Git con migrazione pre-deploy; health check su tutti i servizi; allarmi su errori 5xx, job FAILED_PERMANENT, connessioni > 80%, costo AI giornaliero oltre budget; backup gestiti da Supabase (Pro); un runbook di una pagina (ripristino, rotazione chiavi, svuotare la coda). Stima: 0,5–1 giornata/mese fino a 100 utenti.

### 5.5 Fonti verificate

Consultate il 18 dicembre 2026 (copie delle pagine datate 16–18 dicembre 2026). Le pagine non riportano una data di aggiornamento propria.

| Fatto | Fonte |
|---|---|
| Supabase: Free 0 $, Pro da 25 $ con 10 $ di credito compute; Micro 10 $ (1 GB, 60 dirette / 200 pooler), Small 15 $ (90 / 400), Medium 60 $ (120 / 600); disco 8 GB poi 0,125 $/GB; Storage 100 GB poi 0,0213 $/GB; egress 250 GB poi 0,09 $/GB; 100.000 MAU; backup giornalieri 7 giorni su Pro; PITR 100 $/mese per 7 giorni; progetti Free in pausa dopo 1 settimana | [supabase.com/pricing](https://supabase.com/pricing.md) |
| Supabase: connessione diretta IPv6 salvo add-on IPv4; pooler condiviso IPv4; pooler dedicato da Pro | [Connection pooling and limits](https://supabase.com/docs/guides/database/connecting-to-postgres/pooling-and-limits) |
| Supabase: add-on IPv4 0,0055 $/ora (~4 $/mese, da Pro); Render solo IPv4; porte 5432 sessione e 6543 transazione | [IPv4 and IPv6 compatibility](https://supabase.com/docs/guides/troubleshooting/supabase--your-network-ipv4-and-ipv6-compatibility-cHe3BP) |
| pgmq: `send`, `read(vt)`, `pop` (at-most-once), `archive`, `delete`, `set_vt`, `read_ct` | [Supabase PGMQ](https://supabase.com/docs/guides/queues/pgmq) |
| Render: Hobby 0 $ + compute, 5 GB inclusi poi 0,15 $/GB; Pro 25 $; istanze 512 MB 7 $, 2 GB 25 $; Key Value 256 MB 10 $; disco 0,25 $/GB; rete privata su tutti i piani | [render.com/pricing](https://render.com/pricing) |
| Render: worker non disponibili sul piano gratuito | [Render compute plans](https://render.com/docs/compute-plans) |
| Render: nessun IPv6 in uscita; pooler in modalità transazione consigliato, sessione per i worker; prepared statement da disattivare (`prepare_threshold=None` in psycopg 3) | [Render: connect to Supabase](https://render.com/articles/how-to-connect-a-render-service-to-supabase-postgres) |
| Railway: Free 0 $ con 5 $ di uso; Hobby 5 $ con 5 $ inclusi; Pro 20 $ con 20 $ inclusi; RAM 10 $/GB/mese, CPU 20 $/vCPU/mese, egress 0,05 $/GB, volumi 0,15 $/GB | [Railway pricing plans](https://docs.railway.com/pricing/plans) |
| Railway: IPv6 in uscita attivabile per servizio; IP statici in uscita su Pro | [Railway outbound networking](https://docs.railway.com/networking/outbound-networking) |
| Prezzi modelli Claude | Tabella di riferimento dell'SDK Anthropic aggiornata al 3 novembre 2026; da riverificare su [anthropic.com/pricing](https://www.anthropic.com/pricing) |

Da verificare prima di decidere: sito statico gratuito e spin-down su Render, regioni UE disponibili per piano su tutti e tre i fornitori, durata degli URL firmati di upload Supabase, disponibilità di pgmq nella Supabase CLI locale, chiavi JWT asimmetriche sul progetto, backup inclusi nel piano Free, connessioni interne di Supabase.

### 5.6 Raccomandazione PaaS [P, decisione D1]

**Render**, per costo fisso noto in anticipo, servizi privati espliciti per `passo-ai`, guida ufficiale per Supabase e blueprint `render.yaml`. Railway costa circa 9–11 $/mese in meno e permette IPv6 verso la connessione diretta, ma la fattura dipende dall'uso. Le immagini Docker sono identiche: si cambia fornitore in meno di una giornata.

---

## 6. Backlog e tracciabilità

### 6.1 Backlog ordinato (giornate-persona, H1)

| ID | Elemento | Requisiti | Servizio | Test | Dipende da | gg |
|---|---|---|---|---|---|---|
| **Iterazione 1 (prima demo)** | | | | | | |
| B01 | Monorepo, `compose.yaml`, Supabase CLI locale, CI base (lint, unit) | — | tutti | CI verde | — | 0,75 |
| B02 | Alembic baseline: ruoli, schemi `ingest`/`lab`/`app` minimi, RLS forzata con famiglia demo, pgmq, seed catalogo | RN04, RN05 | db | TI07 (contesto assente ⇒ 0 righe) | B01 | 1,0 |
| B03 | `packages/contracts`: estrazione, DueDate, esempi validi, test negativi, export schema | RF13, RN05 | contracts | test negativi §3.7 | B01 | 0,75 |
| B04 | `passo-ai /extract`: AnthropicAdapter + ReplayAdapter, controlli in codice, consumi | RF12, RF13, RN07 | ai | T02 (replay), RN05 injection | B03 | 1,0 |
| B05 | Upload con catalogo chiuso, job + pgmq, worker, polling, annullamento base | RF12, RF16 | core, worker | TC1–TC4, T07 (parte job) | B02, B04 | 1,25 |
| B06 | UI Importa: screenshot accanto a bozze, modifica, conferma singola, "da chiarire"; modulo manuale con cronometro; ripiego se il modello non risponde | RF02, RF03, RF12, RF16 | web, core | demo 1, T07 | B05 | 1,0 |
| B07 | Dedup su reimport con conservazione della correzione; registrazione prova | RF12, RF13 | core | T02 | B06 | 0,25 |
| | **Subtotale iterazione 1** | | | | | **6,0** |
| **MVP** | | | | | | |
| B08 | Login Supabase, validazione JWT, membership, revoca; TI01–TI08 | RN04 | web, core | TI01–TI08 | B02 | 2,5 |
| B09 | Profilo, preferenze, disponibilità | RF01 | web, core | T01' | B08 | 1,0 |
| B10 | Agenda completa: DueDate tri-stato, conferma/scarto, preparazione verifica, conflitti | RF02, RF03 | web, core | T09 | B07 | 2,0 |
| B11 | Planner `plan_day` + `replan` per stato, invarianti, Hypothesis | RF04, RF05 | core.domain | T03, T03b | B10 | 3,0 |
| B12 | Vista Oggi, "cosa cambia", accetta/rifiuta | RF05, RF06 | web, core | T03 (UI) | B11 | 1,5 |
| B13 | Contenuti fisica + Studio (macchina a stati, ripresa, aiuti senza sequenza) | RF07, RF08 | web, core, content | T04 | B08 + tutor | 3,0 |
| B14 | Offline: service worker, IndexedDB, coda eventi, heartbeat | RN02, RF07 | web, core | T01', RN02 | B13 | 2,0 |
| B15 | Fonti a pagine, numero stampato vs posizione, viewer con URL firmato, FTS | RF09, RF14 (ricerca) | web, core | T05 (parte), recall FTS | B05 | 2,0 |
| B16 | Indizio AI con estratti, nessuna chiamata senza fonte, ripiego curato | RF15, RF16 | core, ai | T05, T06 (indizio), T07 | B13, B15 | 2,0 |
| B17 | Riepilogo selettivo, note private escluse | RF10 | web, core | T08 (a) | B13 | 1,5 |
| B18 | Evidenze: ritagli dal bbox accanto ai campi | RF13 | web, core | verifica visiva su 20 casi | B06 | 0,75 |
| B19 | Cancellazione completa, sweeper, tombstone, worker in corsa | RF11 | core, worker | T08 (b, c) | B15, B16 | 2,0 |
| B21 | Accessibilità: VoiceOver, tastiera, 200%, stato senza colori | RN01 | web | checklist RN01 | B12, B13 | 2,0 |
| B22 | Deploy staging sul PaaS scelto, segreti, log senza contenuti, allarmi, canarino | RN04, RN07 | tutti | TI08 | B08 | 1,5 |
| B23 | Harness eval: 20 casi, secondo adattatore (solo estrazione), report costi | RN07, ipotesi 1 | eval, ai | metriche §4.6 | B04 | 2,25 |
| B24 | Prova generale della demo MVP e correzioni | tutti | tutti | percorso §7.3 | tutti | 1,0 |
| | **Subtotale MVP (dopo i tagli)** | | | | | **30,0** |
| | **Totale** | | | | | **36,0** |
| **Tagliati (rinviati)** | | | | | | |
| B20 | Formulario generato in bozza con approvazione | RF14, T06 | core, ai | T06 completo | B15 | 2,0 |
| B18b | OCR di controllo (Tesseract) sui ritagli | RF13 | worker | OCR_AGREES | B18 | 0,75 |
| B23b | Secondo adattatore anche per gli indizi | — | ai, eval | — | B23 | 0,25 |
| | **Totale senza tagli** | | | | | **39,0** |

**Verifica dei totali.** Iterazione 1: 0,75 + 1,0 + 0,75 + 1,0 + 1,25 + 1,0 + 0,25 = 6,0. MVP: 2,5 + 1,0 + 2,0 + 3,0 + 1,5 + 3,0 + 2,0 + 2,0 + 2,0 + 1,5 + 0,75 + 2,0 + 2,0 + 1,5 + 2,25 + 1,0 = 30,0. Totale 36,0. Tagli: 2,0 + 0,75 + 0,25 = 3,0, totale senza tagli 39,0.

**Lettura onesta.** 36 giornate non includono margine. Con un margine del 15% per imprevisti, revisione del codice prodotto dagli agenti e prove su iPad, la stima realistica è **41 giornate** (36 × 1,15 = 41,4) con i tagli, circa **45** senza. La decisione D4 riguarda questo.

**Impatto dei tagli.** RF14 diventa parziale: ricerca tra le pagine sì, formulario generato no; il formulario mostrato è la scheda curata con riferimento apribile. T06 parziale: indizio con fonte e senza risultato numerico sì; formula generata no. Senza OCR di controllo, ogni campo letto da immagine resta `NEEDS_HUMAN`.

### 6.2 Stato dei requisiti

| ID | Stato | Dove | Nota |
|---|---|---|---|
| RF01 | Coperto | B09 | |
| RF02 | Coperto | B06, B10 | |
| RF03 | Coperto | B06, B10 | |
| RF04 | Coperto online | B11, B12 | Offline: sola lettura (T01') |
| RF05 | Coperto | B11, B12 | Correzione per stato, T03b |
| RF06 | Coperto | B12 | |
| RF07 | Coperto | B13, B14 | Ripresa anche offline |
| RF08 | Coperto | B13 | |
| RF09 | **Sostituito** | B15 | Materiale caricato nello Storage dal catalogo, non locale |
| RF10 | Coperto | B17 | Anteprima sul dispositivo, nessun invio; dati salvati sul server |
| RF11 | Coperto, con limite | B19 | Permanenza fino a 7 giorni nei backup Pro, dichiarata |
| RF12 | Coperto per il catalogo | B05–B07 | Foto reali rifiutate per progetto |
| RF13 | Coperto | B03, B04, B07, B18 | Evidenze con ritaglio; nessuna verifica automatica di letture da immagine |
| RF14 | **Parziale** | B15 | Formulario generato rinviato (B20) |
| RF15 | Coperto | B16 | |
| RF16 | Coperto | B05, B06, B16 | |
| RN01 | Coperto | B21 | |
| RN02 | Coperto | B14 | |
| RN03 | **Sostituito** | B05, B22 | Nessuna telemetria di terzi; documenti solo sintetici su Supabase UE |
| RN04 | **Sostituito** | B02, B05, B08, B22 | Catalogo chiuso + isolamento tra famiglie + log senza contenuti |
| RN05 | Coperto | B03, B04, B16 | |
| RN06 | **Parziale** | B14, B11 | Apertura sessione da cache ≤ 1 s; ripianificazione p95 ≤ 2 s con rete |
| RN07 | Coperto | B04, B23 | |
| T01 | **Sostituito da T01'** | B09, B14 | Pianificazione offline non disponibile (D5) |
| T02 | Coperto | B07 | |
| T03 | Coperto + T03b | B11, B12 | |
| T04 | Coperto | B13 | |
| T05 | Coperto | B15, B16 | |
| T06 | **Parziale** | B16 | Formula generata rinviata |
| T07 | Coperto | B05, B16 | |
| T08 | Coperto, esteso | B17, B19 | Include worker in corsa |
| T09 | Coperto | B10 | |

### 6.3 Test di isolamento con due famiglie fittizie

Famiglie `Rossi-FAKE` e `Bianchi-FAKE`, ciascuna con un account adulto, un profilo, una fonte del catalogo, un job, un riepilogo e chunk di ricerca con parole uniche.

| Test | Azione con il token di Rossi | Atteso |
|---|---|---|
| TI01 | `GET /v1/sources/{id_bianchi}/pages/1/url` | 404, nessun URL emesso |
| TI02 | `GET /v1/imports/{job_bianchi}` | 404 |
| TI03 | `GET /v1/summaries/{id_bianchi}/preview` | 404 |
| TI04 | Ricerca con le parole uniche di Bianchi | Zero risultati |
| TI05 | Accesso diretto al bucket con la chiave pubblica e il percorso di Bianchi | Negato |
| TI06 | Revocare la membership di Rossi, poi qualsiasi richiesta con token ancora valido | 403 alla richiesta successiva |
| TI07 | Su una sola connessione fisica: richiesta Rossi, richiesta Bianchi, query senza contesto | Nessun dato incrociato; senza contesto 0 righe |
| TI08 | Percorso completo con fonti contenenti `CANARY-PASSO-7Q2` | Stringa assente da tutti i log |

---

## 7. Prima iterazione, rischi e decisioni

### 7.1 Iterazione 1 (6 giornate): criteri di completamento

Ambiente: **solo locale** (Supabase CLI + Docker), famiglia demo con token di sviluppo, `ReplayAdapter` di default. Chiamate reali al modello solo se D2 le autorizza, con dati del catalogo.

| # | Criterio verificabile |
|---|---|
| C1 | `make up && make migrate && make seed` da un clone pulito porta l'ambiente pronto in meno di 10 minuti |
| C2 | Lo screenshot sintetico del 10/12 compare accanto a due bozze; la verifica ha data 15/12 con citazione; gli esercizi hanno "scadenza sconosciuta" e la issue `MISSING_DUE_DATE` |
| C3 | Correggo il titolo, confermo solo la verifica: un `Commitment`; gli esercizi restano nella lista "da chiarire" |
| C4 | Reimportando lo stesso file: nessuna nuova fonte, nessuna nuova bozza, titolo corretto conservato (T02) |
| C5 | Con l'adattatore in modalità timeout: messaggio chiaro, modulo manuale subito disponibile, nessun job duplicato al nuovo tentativo |
| C6 | Un'immagine non del catalogo viene rifiutata prima di qualsiasi chiamata AI (TC1, TC2) |
| C7 | Le prove manuale e assistita registrano tempo, correzioni e costo in `lab.import_trial` |
| C8 | CI verde: test negativi del contratto, TI07, test del worker con crash simulato dopo la risposta del modello |

**Dimostrabile dopo 6 giornate:** il confronto manuale/assistito su un caso, dedup, ripiego manuale, catalogo chiuso, contabilità costi.
**Non ancora:** login reale e isolamento completo (B08), pianificazione (B11), studio e indizi (B13, B16), offline (B14), ritagli di evidenza (B18), cancellazione completa (B19), deploy (B22), accessibilità (B21).

### 7.2 Primo incarico per un coding agent

> Implementa B01–B03 nel monorepo descritto in §3.1. Vincoli: Python 3.12, FastAPI, Pydantic v2 con `extra="forbid"`, SQLAlchemy 2 + psycopg 3 (`prepare_threshold=None`), Alembic come unica autorità di migrazione (ruoli `passo_migrator`, `passo_core`, `passo_worker`; RLS forzata con `app.current_household()`; estensione pgmq). Scrivi `packages/contracts` esattamente come §3.7, con gli esempi di §3.7 in `contracts/examples/` e i casi negativi elencati in `contracts/negative/`. Criteri: CI verde; `alembic upgrade head` e `downgrade base` puliti su Postgres effimero; test TI07; esportazione JSON Schema confrontata con lo snapshot. Non creare risorse cloud, non usare chiavi di fornitori.

### 7.3 Dimostrazione completa dell'MVP

Due pagine sintetiche di fisica collegate alla sessione → piano proposto e accettato → apertura del problema 20 N / 5 kg → richiesta di indizio: con pagina pertinente indizio AI con link alla pagina; con pagine 125–148 assenti nessuna chiamata e scheda curata etichettata "Scheda Passo" → consultazione della fonte → Pausa, chiusura, riapertura, Riprendi sullo stesso passaggio e aiuto → Ho finito → riepilogo selettivo senza nota privata.

### 7.4 Rischi principali

| ID | Rischio | Impatto | Mitigazione | Test |
|---|---|---|---|---|
| K1 | Fuga di contesto RLS tra famiglie con il pooler | Esposizione di dati | `set_config(..., true)`, errore chiuso, nessun `BYPASSRLS`, repository che rifiuta sessioni senza contesto | TI07, TI01–TI05 |
| K2 | Una foto reale entra nel sistema | Violazione dei vincoli di tutela | Catalogo chiuso con hash ricalcolato lato server | TC1–TC4 |
| K3 | Il modello inventa scadenze o riferimenti | Danno scolastico, sfiducia | Schema senza stato, evidenze con ritaglio, `NEEDS_HUMAN`, conferma solo umana | T02, T09, eval |
| K4 | Doppio pagamento o job bloccati dopo crash | Costi, attesa | Stato in `import_job`, `read_ct`, max 3 tentativi, contabilità `cost_known` | Test crash del worker |
| K5 | 36 giornate senza margine | Demo MVP in ritardo | Tagli dichiarati, iterazioni con demo, D4 | Revisione dopo B12 |
| K6 | Contenuti di fisica in ritardo | Blocca B13 e la demo completa | Tutor ingaggiato prima di B13 | Checklist del tutor |
| K7 | Supabase Free in pausa o senza backup durante la demo | Demo non disponibile, perdita dati sintetici | Seed riproducibile; Pro per lo staging (D3) | Ripristino da seed |
| K8 | Esperienza offline peggiore del P0 locale | Ipotesi 2 penalizzata | Sessione e indizi curati in cache; T01' | T01', RN02 |
| K9 | Uso intenso con Sonnet oltre 3 €/mese | Sostenibilità | Budget per famiglia, Haiku se la qualità regge, formulario rinviato | Report costi B23 |
| K10 | Rete PaaS ↔ Supabase (IPv4/IPv6, pooler) instabile | Errori intermittenti | Pooler documentato, prepared statement off, retry di connessione | Test di carico leggero su staging |

### 7.5 Decisioni residue (massimo cinque)

| ID | Decisione | Cambia | Opzioni | Raccomandazione |
|---|---|---|---|---|
| D1 | PaaS | Costo fisso, rete | Render (~21 $/mese fisso) · Railway (~10 $/mese a uso) | Render |
| D2 | Chiamate reali al modello in sviluppo e demo | Spesa, dati a terzi | Solo replay fino all'MVP · chiamate reali su catalogo sintetico con tetto (es. 20 €/mese) | Chiamate reali con tetto, solo dal catalogo, per misurare davvero l'ipotesi 1 |
| D3 | Piano Supabase per lo staging | 25 $/mese, backup, disponibilità | Free (pausa, nessun backup) · Pro | Free in locale e iterazione 1; Pro dal deploy di staging (B22) |
| D4 | Perimetro rispetto alle 36 giornate | Tempi | 36 gg con tagli e senza margine · ~41 gg con tagli e margine · ~45 gg senza tagli | ~41 gg con tagli e margine |
| D5 | Pianificazione offline | Tempi, duplicazione logica | Accettare T01' · portare il planner in TypeScript sul client (+3 gg, due implementazioni da tenere allineate) | Accettare T01' e rivalutare dopo il pilota |

*Nessuna dichiarazione di conformità normativa o di efficacia clinica è implicita in questo documento.*
