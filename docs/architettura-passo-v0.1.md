# Passo · Proposta architetturale

Versione 0.1 · 18 dicembre 2026 · Autore: Claude (Solution Architect) · Risposta alla bozza 0.1 dei requisiti

> Come leggere il documento. Ogni affermazione rilevante è marcata come **[V] vincolo** (deriva dai requisiti), **[I] ipotesi** (assunzione esplicita e reversibile, da validare) o **[R] raccomandazione** (scelta proposta dall'architetto). Gli identificativi RF, RN e T rimandano ai requisiti. I nuovi identificativi sono B (backlog), D (decisioni), K (rischi).

## Ipotesi di lavoro

| ID | Ipotesi | Come si smentisce | Costo se sbagliata |
|----|---------|-------------------|--------------------|
| I1 | Il fondatore dedica in media **3 giornate piene a settimana** a Passo (36 giornate in 12 settimane). | Dichiarazione del fondatore (D1). | Si sposta il confine di P0 (vedi §7). |
| I2 | iPad di riferimento: iPad di 9ª/10ª generazione o equivalente con iPadOS 18+ e Safari aggiornato. | Inventario dei dispositivi del pilota. | Solo le soglie RN06 cambiano. |
| I3 | Lo studente usa Passo come **app installata sulla schermata Home** (PWA), non come scheda di Safari. | Osservazione nel pilota. | Rischio di perdita dati maggiore (K1). |
| I4 | I contenuti di fisica (10 esercizi, indizi, scheda formulario) li scrive o li revisiona un tutor entro la settimana 5. | Accordo con il tutor (D5). | Blocca B10–B12 e le demo. |
| I5 | Per P1 il fornitore AI è un modello multimodale via API (candidati: famiglia Claude Haiku/Sonnet/Opus), sostituibile dietro un'interfaccia. | Valutazione sui 20 esempi sintetici (§5). | Solo l'adattatore cambia. |
| I6 | P1 usa esclusivamente materiale sintetico creato dal team. Nessun dato di minori lascia un dispositivo prima della revisione di tutela. | Nessuna: è un vincolo che rendiamo tecnico. | — |

---

## 1. Raccomandazione e compromessi

### 1.1 Sintesi

**[R]** Passo P0 è una **Progressive Web App React + TypeScript, interamente locale**, distribuita come file statici. Tutta la logica di dominio (agenda, pianificatore, stato della sessione, aiuti) vive in un pacchetto TypeScript puro, `@passo/core`, senza dipendenze dal browser, testabile in modo deterministico. La persistenza usa **IndexedDB tramite Dexie** con un journal di mutazioni append-only. Nessun account, nessun backend, nessuna telemetria.

**[R]** P1 è un **laboratorio separato**: stessa base di codice, ma build distinta servita da un'**origine web diversa** (es. `lab.passo.example`) e un **account AWS separato** che ospita un piccolo gateway AI serverless. Poiché il browser isola IndexedDB per origine, i dati P0 sono fisicamente irraggiungibili dal laboratorio. L'AI produce solo **bozze** (`Draft`) e **suggerimenti**: entra nel piano attraverso la stessa porta di conferma che usa l'inserimento manuale, quindi il pianificatore non cambia.

**[R]** La sincronizzazione futura si prepara ora con tre scelte a costo quasi nullo: identificatori ULID generati sul dispositivo, campi `version`/`updatedAt` su ogni entità mutabile, e un journal di operazioni (`MutationLog`). Il server di sync non si costruisce.

Perché questa forma risponde al criterio di revisione:

- **Una materia, un dispositivo.** Un solo profilo locale. L'agenda accetta qualsiasi materia, ma solo fisica ha `Exercise` curati.
- **Utilità senza AI.** P0 completo funziona offline con inserimento manuale e materiali preparati. È anche il ramo di controllo dell'esperimento (AI disabilitata).
- **Import assistito senza riscrivere il piano.** Il pianificatore legge solo `Commitment` confermati. Manuale e AI producono lo stesso tipo `Draft`. La sorgente della bozza è un dettaglio di provenienza.

### 1.2 Storage locale

| Criterio | A. IndexedDB + Dexie **[R]** | B. SQLite WASM su OPFS | C. localStorage / file JSON |
|---|---|---|---|
| Supporto Safari iPad | Maturo, API nativa | Funziona, ma OPFS sincrono richiede Worker e header COOP/COEP; maturità variabile su iPadOS | Universale |
| Query e indici | Indici composti, sufficiente per ~centinaia di record | SQL completo | Nessuno |
| Blob (foto, PDF) | Nativo | Possibile, meno comodo | No (limite ~5 MB) |
| Transazioni atomiche | Sì | Sì | No |
| Costo di sviluppo | Basso | Medio (build WASM, worker, migrazioni) | Basso ma fragile |
| Passaggio a sync | Journal applicativo | Journal o estensioni (cr-sqlite) | Difficile |
| Peso aggiunto | ~30 KB | ~1 MB WASM | 0 |

**Compromesso.** A rinuncia a SQL e a un motore uguale a quello del server. Con volumi P0 (decine di impegni, centinaia di eventi) non serve.

**Evidenza che cambierebbe la scelta.** Query di ricalcolo sopra i 2 s (RN06) con dati realistici, oppure la decisione di adottare un motore di sync basato su SQLite (es. PowerSync, cr-sqlite). In quel caso il passaggio a B è confinato all'adattatore `Repository`.

**Limiti di persistenza da dichiarare all'utente [V RN03]:**

- Safari può cancellare i dati di siti non usati per **7 giorni** se aperti come scheda del browser. Le web app aggiunte alla schermata Home ne sono escluse secondo la documentazione WebKit (da riverificare su iPadOS corrente prima del pilota). Perciò P0 guida all'installazione (I3) e chiama `navigator.storage.persist()`.
- Quota per origine limitata e variabile: Passo controlla `navigator.storage.estimate()` e rifiuta l'import di un file se mancherebbe spazio, **prima** di dichiarare il salvataggio.
- Cancellazione dei dati del browser, reset o perdita dell'iPad cancellano tutto. Mitigazione P0: **esportazione manuale cifrata** in un file (`.passo`) con passphrase, salvabile in File/AirDrop. Nessun backup automatico in cloud.

### 1.3 Isolamento del laboratorio AI

| Criterio | A. Origine e account separati **[R]** | B. Stessa app, interruttore AI | C. Modello sul dispositivo |
|---|---|---|---|
| Dati P0 raggiungibili dal lab | No, per same-origin policy | Sì, stesso IndexedDB | Non applicabile |
| Verifica RN04 | Strutturale e ispezionabile | Dipende dalla correttezza del codice | Facile |
| Esperimento A/B | Due URL, stesso percorso | Un toggle | — |
| Fattibilità su iPad Safari | Sì | Sì | Oggi irrealistica per OCR+ragionamento di qualità |
| Costo operativo | Un secondo account AWS (gratuito) + gateway | Gateway | 0 |

**[R] A.** Il laboratorio ha anche un **flag di build** `AI_ENABLED`: la build P0 non contiene il client HTTP del gateway (rimosso dal bundler), e una CSP `connect-src 'self'` impedisce qualsiasi chiamata esterna. Nel lab, disattivare l'AI dalle impostazioni blocca le chiamate a livello di `ModelPort` (verificabile dal pannello rete, RN04).

**Evidenza che cambierebbe la scelta.** Dopo la revisione di tutela e con dati reali autorizzati, l'AI andrà portata nell'app principale. Allora si passa a B con consenso esplicito per fonte, mantenendo lo stesso `ModelPort`.

### 1.4 Futuro passaggio alla sincronizzazione

| Criterio | A. Journal di operazioni + server autorevole **[R, rimandato]** | B. CRDT (Automerge/Yjs) | C. Backup/ripristino a snapshot |
|---|---|---|---|
| Preparazione in P0 | ULID, `version`, `MutationLog` | Modello dati riscritto in documenti CRDT | Export/import file |
| Conflitti multi-dispositivo | Regole per entità (es. "conferma umana vince") | Fusione automatica, a volte semanticamente sbagliata | Ultimo vince |
| Ruoli remoti (genitore, tutor) | Naturali sul server | Difficili da autorizzare per campo | No |
| Competenze del fondatore | Spring Boot o Lambda + Postgres/DynamoDB | Nuove | — |

**[R]** In P0 si costruisce solo C (export cifrato) e la preparazione di A. Non si sceglie database né server di sync.

**Evidenza che cambierebbe la scelta.** Nel pilota, ≥2 famiglie che usano due dispositivi per lo stesso studente, o tutor che chiedono di ricevere i riepiloghi a distanza.

### 1.5 Cosa rimandare

| Rimandato | Perché | Segnale per riprenderlo |
|---|---|---|
| Account, login, ruoli remoti | Non necessari alle due ipotesi | Richiesta ripetuta nel pilota |
| Backend per P0 | Aggiunge costo, superficie di attacco e obblighi | Sync (sopra) |
| Database vettoriale / ricerca semantica | Ricerca per pagina e parole chiave basta per poche pagine | Recall < 80% sui 20 esempi (§5) |
| OCR dedicato (Textract ecc.) | Il modello multimodale legge gli screenshot; i PDF hanno spesso testo | Costo o errori di estrazione oltre soglia |
| Framework di orchestrazione (LangChain ecc.) | Tre chiamate con schema fisso non lo giustificano | Flussi agentici multi-passo |
| App nativa iOS | PWA sufficiente per P0 | Notifiche affidabili o storage diventano bloccanti |
| Dettatura, lettura vocale avanzata | Fuori P0; si usa la sintesi vocale del sistema | Richiesta degli studenti con difficoltà di lettura |

---

## 2. Architettura

### 2.1 Contesto

```mermaid
flowchart LR
  S([Studente]) -->|usa| P0
  G([Genitore]) -->|aiuta sullo stesso iPad, vede il riepilogo mostrato| P0
  T([Tutor]) -->|prepara esercizi e indizi offline, vede riepilogo sul dispositivo| CNT
  D([Docente]) -.->|fonte di consegne: registro, foto, PDF| S

  subgraph DEV["iPad dello studente (confine di fiducia 1)"]
    P0["Passo P0<br/>PWA locale"]
  end
  CNT["Pacchetto contenuti curati<br/>(JSON versionato, nel bundle)"] --> P0

  subgraph LAB["Laboratorio P1 (confine di fiducia 2, solo dati sintetici)"]
    P1["Passo Lab<br/>PWA su origine separata"] -->|HTTPS, estratti minimi| GW["AI Gateway"]
    GW -->|API| LLM[("Fornitore modello")]
  end
  R([Ricercatore / fondatore]) -->|carica campioni sintetici| P1

  P0 -. "nessuna connessione" .- LAB
```

### 2.2 Contenitori e confini di fiducia

```mermaid
flowchart TB
  subgraph B1["Confine 1 · iPad, origine app.passo (P0)"]
    UI["UI React<br/>Oggi · Studio · Agenda · Riepilogo"]
    CORE["@passo/core (TS puro)<br/>Planner · SessionMachine · HelpPolicy · Deletion"]
    REPO["Repository Dexie<br/>IndexedDB + MutationLog"]
    SW["Service Worker<br/>cache offline del bundle"]
    CONT["Content pack fisica<br/>(read-only, firmato da hash)"]
    UI --> CORE --> REPO
    CORE --> CONT
    SW --> UI
  end

  subgraph CDN["Hosting statico (AWS S3 + CloudFront, account prod)"]
    STAT["index.html, JS, content pack"]
  end
  STAT -->|primo caricamento e aggiornamenti| SW

  subgraph B2["Confine 2 · iPad o desktop, origine lab.passo (P1)"]
    UIL["UI React (build AI_ENABLED)"]
    CORL["@passo/core (stesso pacchetto)"]
    REPOL["Repository Dexie (IndexedDB separato)"]
    MP["ModelPort client<br/>validazione Zod in ingresso"]
    PDFJS["pdf.js + ricerca locale MiniSearch"]
    UIL --> CORL --> REPOL
    CORL --> MP
    CORL --> PDFJS
  end

  subgraph B3["Confine 3 · Account AWS lab"]
    APIGW["API Gateway HTTP<br/>quota, throttling, chiave lab"]
    FN["Lambda ai-gateway<br/>prompt versionati, validazione schema, contabilità costi"]
    SEC["Secrets Manager<br/>chiave fornitore"]
    DDB["DynamoDB<br/>idempotency + contatori costi (TTL 7 gg)"]
    CW["CloudWatch<br/>solo metadati, niente contenuti"]
    APIGW --> FN --> SEC
    FN --> DDB
    FN --> CW
  end

  subgraph B4["Confine 4 · Fornitore AI (esterno)"]
    LLM[("Modello multimodale")]
  end

  MP ==>|"DATI IN USCITA: immagine/pagine sintetiche,<br/>testo del passaggio, estratti selezionati"| APIGW
  FN ==>|"DATI IN USCITA: stesso contenuto + prompt"| LLM
```

**Dati in uscita (riassunto) [V RN03, RN04]**

| Da → A | Cosa | Quando | Cosa NON esce |
|---|---|---|---|
| iPad P0 → qualsiasi | Niente oltre al download del bundle | — | Tutto |
| Lab client → gateway | Bytes dell'immagine o delle pagine selezionate (sintetiche), testo del passaggio, tipo di aiuto, id opachi | Solo su azione esplicita, AI attiva | Note private, riepiloghi, profilo, altri materiali |
| Gateway → fornitore | Lo stesso, più il prompt versionato | Per ogni richiesta | Chiavi, id utente |
| Gateway → log | `requestId`, operazione, versione prompt, modello, token, costo, latenza, esito | Sempre | Testo, immagini, nomi, prompt integrale |

### 2.3 Sequenza: importazione e conferma (P1)

```mermaid
sequenceDiagram
  autonumber
  actor S as Studente
  participant UI as UI Lab
  participant C as @passo/core
  participant R as Repository
  participant M as ModelPort
  participant G as AI Gateway
  participant L as Modello

  S->>UI: Carica screenshot (PNG)
  UI->>C: importSource(file)
  C->>C: sha256(file) → contentHash
  C->>R: findSourceByHash(hash)
  alt già importata
    R-->>C: Source esistente
    C-->>UI: "Già importata il 10/12. Ri-estrarre?"
  else nuova
    C->>R: save SourceDocument (blob locale)
  end
  S->>UI: Estrai
  UI->>M: extract({sourceHash, image, receivedOn: 2026-12-10, tz}, idemKey)
  Note over M,G: DATI IN USCITA: immagine sintetica + data di ricezione
  M->>G: POST /v1/extractions (Idempotency-Key)
  G->>L: prompt extraction@v3 + immagine
  L-->>G: JSON
  G->>G: valida schema, date, intervalli pagina
  G-->>M: 200 ExtractionResult
  M->>M: rivalida con lo stesso schema Zod (input non fidato, RN05)
  M-->>C: ExtractionResult
  C->>R: mergeDrafts(result) per fingerprint
  Note right of C: campi con provenance USER non vengono sovrascritti
  C-->>UI: Bozze affiancate all'originale, con problemi evidenziati
  S->>UI: Corregge titolo, conferma verifica, lascia esercizi "scadenza sconosciuta"
  UI->>C: confirmDraft(draftId, edits)
  C->>R: tx{ Draft→CONFIRMED, crea Commitment, MutationLog }
  C-->>UI: Commitment nel piano; esercizi tra "da chiarire"
```

### 2.4 Sequenza: ripianificazione dopo un ritardo (P0)

```mermaid
sequenceDiagram
  autonumber
  actor S as Studente
  participant UI as Oggi
  participant C as Planner (@passo/core)
  participant R as Repository

  S->>UI: Ho finito (fisica) alle 16:15 invece che 15:55
  UI->>C: recordActual(blockId, end=16:15)
  C->>R: save SessionSegment
  C->>C: replan(currentPlan, now=16:15, actuals)
  C-->>UI: PlanDiff (proposta): pausa 16:15–16:20, storia ridotta a 10' (16:20–16:30), margine consumato, 10' di storia da ricollocare
  UI-->>S: "Cosa cambia" con motivi; piano attuale ancora valido
  alt Accetta
    S->>UI: Accetta
    UI->>C: applyPlanDiff(diffId)
    C->>R: tx{ nuova PlanVersion, MutationLog }
  else Rifiuta
    S->>UI: Rifiuta
    C-->>UI: piano precedente conservato + conflitti residui (es. sforamento 16:30)
  end
```

### 2.5 Sequenza: richiesta di aiuto con fonte mancante (P1, con ripiego locale)

```mermaid
sequenceDiagram
  autonumber
  actor S as Studente
  participant UI as Studio
  participant C as HelpPolicy (@passo/core)
  participant R as Repository
  participant X as Ricerca locale
  participant M as ModelPort
  participant G as AI Gateway

  S->>UI: Mi sono bloccato → "Formula"
  UI->>C: requestHelp(stepId, kind=FORMULA)
  C->>R: registra HelpEvent (aperto)
  C->>X: search(materiali selezionati per fisica + sessione, "seconda legge")
  X-->>C: nessuna pagina pertinente (pp. 125–148 non caricate)
  alt AI attiva
    C->>M: hint({step, kind, excerpts: []}, idemKey)
    Note over M,G: DATI IN USCITA: testo del passaggio, nessun estratto
    M->>G: POST /v1/hints
    G-->>M: {status: "NO_EVIDENCE"}
  end
  C-->>UI: "Non ho le pagine 125–148. Posso: mostrarti la scheda curata (fonte: Passo), chiederti di caricare la pagina, preparare una domanda per il tutor"
  S->>UI: Scheda curata
  UI-->>S: F = m × a — etichetta "Scheda Passo, non dal tuo libro"
```

---

## 3. Dominio e persistenza

### 3.1 Entità e relazioni

```mermaid
erDiagram
  PROFILE ||--|| PREFERENCES : ha
  PROFILE ||--o{ AVAILABILITY_WINDOW : dichiara
  PROFILE ||--o{ SOURCE_DOCUMENT : possiede
  SOURCE_DOCUMENT ||--o{ SOURCE_PAGE : contiene
  SOURCE_DOCUMENT ||--o{ DRAFT : genera
  DRAFT |o--o| COMMITMENT : "confermata in"
  COMMITMENT ||--o{ WORK_ITEM : "si scompone in"
  COMMITMENT ||--o{ SOURCE_REF : cita
  SOURCE_REF }o--o| SOURCE_PAGE : "punta a (se caricata)"
  PLAN_VERSION ||--o{ PLANNED_BLOCK : contiene
  PLANNED_BLOCK }o--o| WORK_ITEM : "lavora su"
  PLANNED_BLOCK ||--o{ STUDY_SESSION : "eseguito in"
  STUDY_SESSION ||--o{ SESSION_SEGMENT : "tempo effettivo"
  STUDY_SESSION }o--o| EXERCISE : "guidata da"
  EXERCISE ||--o{ STEP : "passaggi"
  STEP ||--o{ HELP_RESOURCE : "aiuti curati"
  HELP_RESOURCE }o--o| SOURCE_REF : "fonte dell'indizio"
  STUDY_SESSION ||--o{ HELP_EVENT : "aiuti aperti"
  STUDY_SESSION ||--o{ NOTE : "note e domande"
  STUDY_SESSION ||--o| SUMMARY : "riepilogo"
  FORMULA_SHEET ||--o{ FORMULA_ENTRY : contiene
  FORMULA_ENTRY }o--|| SOURCE_REF : "deve citare"
  COMMITMENT ||--o{ CONFLICT : "conflitti aperti"
```

| Entità | Scopo | Campi chiave | Note |
|---|---|---|---|
| `Profile` | Unico profilo locale | `id`, `displayName?` (pseudonimo), `createdAt` | Nessun nome reale né diagnosi (RF01). |
| `Preferences` | Blocchi, pause, testo, visibilità | `blockMinutes`, `breakMinutes`, `fontScale`, `showTimer=false`, `showProgress`, `reduceMotion`, `ttsEnabled` | `showTimer=false` di default (RN02). |
| `AvailabilityWindow` | Intervalli disponibili | `date`, `start`, `end` (ora locale Europe/Rome) | |
| `SourceDocument` | File originale | `id`, `kind` (SCREENSHOT, PHOTO, PDF, CURATED_SHEET, MANUAL), `mime`, `contentHash`, `blob`, `receivedOn` (data, non orario), `status` | `contentHash` unico per profilo. |
| `SourcePage` | Pagina di un file | `sourceId`, `fileIndex` (posizione nel file), `printedNumber?`, `text?`, `textOrigin` (PDF_TEXT, OCR, NONE) | Distingue numero stampato e posizione (RF09). |
| `Draft` | Proposta da confermare | `id`, `sourceId?`, `origin` (MANUAL, AI_EXTRACTION), `fingerprint`, `fields: Record<FieldName, FieldValue>`, `issues[]`, `status` | Ogni campo ha provenienza (RF13). |
| `Commitment` | Impegno confermato | `id`, `kind` (EXAM, HOMEWORK, STUDY, OTHER), `subject`, `title`, `due: DueDate`, `estimateMin?`, `estimateConfirmed`, `splittable`, `priority`, `refs[]`, `draftId?`, `version` | Solo questo entra nel piano (RF03). |
| `WorkItem` | Lavoro pianificabile derivato | `commitmentId`, `label`, `minutes`, `deadline` (data limite), `deadlineRule`, `splittable`, `insertionSeq` | Una verifica genera "preparazione" con deadline = giorno prima (ipotesi modificabile). |
| `PlanVersion` | Piano immutabile versionato | `id`, `date`, `inputsHash`, `blocks[]`, `warnings[]`, `status` (PROPOSED, ACTIVE, SUPERSEDED, REJECTED) | Stesso `inputsHash` ⇒ stesso piano. |
| `PlannedBlock` | Blocco nel piano | `start`, `end`, `type` (WORK, BREAK, MARGIN), `workItemId?`, `pinned`, `reason` | |
| `StudySession` | Sessione effettiva | `id`, `blockId?`, `exerciseId?`, `currentStepId?`, `state`, `openedHelpIds[]` | Punto di ripresa (RF07). |
| `SessionSegment` | Intervallo attivo misurato | `start`, `end`, `endReason` (PAUSE, HIDDEN, DONE, CRASH_RECOVERED) | Il tempo a schermo chiuso non conta (RN02). |
| `Exercise`, `Step` | Contenuto curato | `contentVersion`, `prompt`, `expectedCheck?` (solo test) | Read-only, dal content pack. |
| `HelpResource` | Aiuto curato o generato | `kind` (REPHRASE, HINT, FORMULA, OTHER_EXAMPLE, ASK_PERSON), `body`, `sourceRef?`, `origin` (CURATED, AI_SUGGESTED) | |
| `HelpEvent` | Aiuto aperto dallo studente | `sessionId`, `stepId`, `helpResourceId`, `openedAt`, `idempotencyKey` | |
| `Note` | Nota o domanda | `kind` (PRIVATE, QUESTION_FOR_TUTOR), `text` | PRIVATE esclusa dai riepiloghi di default. |
| `Summary` | Riepilogo scelto | `sessionId`, `selectedItemIds[]`, `audience` (FAMILY, TUTOR), `renderedSnapshot` | Nessun invio. |
| `FormulaSheet`, `FormulaEntry` | Formulario | `status` (DRAFT, APPROVED, INVALIDATED), `latex`, `symbols`, `units`, `sourceRef` obbligatorio | |
| `SourceRef` | Riferimento | `sourceId?`, `pageId?`, `printedPage?`, `exercise?`, `resolution` (RESOLVED, MISSING_PAGE, SOURCE_DELETED) | Mai inventato: `MISSING_PAGE` se non caricata. |
| `Conflict` | Divergenza tra fonti | `commitmentId`, `field`, `values[] {value, sourceId}`, `resolution?`, `resolvedBy` | T09. |
| `MutationLog` | Journal | `seq`, `opId` (ULID), `entity`, `entityId`, `op`, `patch`, `at` | Base per sync, undo e audit locale. |

Tipi di valore principali:

```ts
type DueDate =
  | { kind: "KNOWN"; date: LocalDate; time?: LocalTime }   // data senza orario resta data
  | { kind: "UNKNOWN" }                                     // «scadenza sconosciuta»
  | { kind: "NONE" };                                       // «nessuna scadenza»

type Provenance = "TEXT_EVIDENCE" | "INFERRED" | "MISSING" | "USER";
interface FieldValue<T> {
  value: T | null;
  provenance: Provenance;
  evidence?: string;          // citazione testuale esatta, se TEXT_EVIDENCE
  inferenceNote?: string;     // perché, se INFERRED (es. "data relativa risolta con receivedOn")
  editedAt?: string;          // presente ⇒ provenance USER, bloccato
}
```

### 3.2 Stati

```mermaid
stateDiagram-v2
  direction LR
  state Draft {
    [*] --> TO_CONFIRM
    TO_CONFIRM --> TO_CONFIRM: modifica campo
    TO_CONFIRM --> CONFIRMED: conferma (RF03)
    TO_CONFIRM --> DISCARDED: scarta
    CONFIRMED --> [*]
    DISCARDED --> [*]
  }
```

```mermaid
stateDiagram-v2
  direction LR
  [*] --> READY
  READY --> ACTIVE: Inizia
  ACTIVE --> PAUSED: Pausa / app nascosta
  PAUSED --> ACTIVE: Riprendi
  ACTIVE --> STUCK: Mi sono bloccato
  STUCK --> ACTIVE: aiuto scelto / chiudi aiuti
  ACTIVE --> STEP_DONE: Ho finito (passaggio)
  STEP_DONE --> ACTIVE: passaggio successivo
  STEP_DONE --> COMPLETED: ultimo passaggio
  ACTIVE --> COMPLETED: completamento manuale (attività non guidata)
  COMPLETED --> SUMMARY_READY
```

Regole: la riapertura dell'app porta qualsiasi `ACTIVE` a `PAUSED` chiudendo il segmento aperto all'**ultimo heartbeat** salvato (ogni 15 s e su `visibilitychange`), non all'ora di riapertura. `STUCK` conserva gli aiuti già aperti. Nessuna transizione mostra la soluzione.

### 3.3 Vincoli di integrità

- Un `Commitment` esiste solo con `draftId` di una bozza `CONFIRMED` o con origine `MANUAL` confermata.
- `Commitment.due.kind = KNOWN` richiede data ISO valida; per `EXAM` il `WorkItem` di preparazione ha `deadline = due.date − 1 giorno` con `deadlineRule = "DAY_BEFORE_EXAM"` visibile e modificabile.
- `FormulaEntry.status = APPROVED` richiede `sourceRef.resolution = RESOLVED`.
- `PlanVersion.ACTIVE` è al più una per data.
- Un `Summary` non può includere `Note.kind = PRIVATE` senza selezione esplicita dello studente.
- Stima (`estimateMin`) proposta dal sistema ha `estimateConfirmed=false` e compare come "stima da confermare".

### 3.4 Aggiornamenti, deduplicazione e conflitti

**Deduplicazione delle fonti.** `contentHash = sha256(bytes)`. Stesso hash ⇒ stessa `SourceDocument`, nessuna nuova riga; si offre di ri-estrarre.

**Deduplicazione delle bozze.** `fingerprint = sha1(norm(subject) | kind | norm(refs) | norm(titleKeywords))`, dove `norm` toglie maiuscole, accenti e stopword. Alla ri-estrazione:

1. bozza con stesso fingerprint → **merge campo per campo**: un campo `USER` non si tocca mai; un campo diverso dal valore già confermato genera un `Conflict`, non una sovrascrittura;
2. nessun match → nuova bozza;
3. una bozza `DISCARDED` con stesso fingerprint resta scartata (si mostra "già scartata").

T02 è soddisfatto perché il fingerprint non dipende dal titolo libero ma dalle parole chiave stabili (materia, tipo, pagine/esercizi). Gli esercizi non ereditano il 15 dicembre perché ogni bozza ha il proprio `dateEvidence` e lo schema vieta date senza evidenza o inferenza dichiarata.

**Conflitti di data (T09).** Se un `Commitment` è confermato con data X e una nuova fonte propone Y: si crea `Conflict{field:"due", values:[X da src1, Y da src2]}`, l'agenda mostra **una** verifica con badge "data contestata", la data resta X fino a `resolveConflict` esplicito. La scelta viene registrata nel `MutationLog`.

**Ripresa dopo errore.** Ogni comando di dominio è una transazione Dexie unica (`entità + MutationLog`). Se l'app si chiude a metà, la transazione non avviene. Le chiamate AI hanno `idempotencyKey = sha256(op | sourceHash | promptVersion | stepId?)`; un risultato già applicato (stesso key in `MutationLog`) viene ignorato, quindi un retry non duplica (RF16, T07). Prima di salvare un file si verifica la quota; un errore `QuotaExceededError` mostra "non salvato" e mantiene il form compilato (RN03).

### 3.5 Cancellazione (RF11, T08)

| Azione | Effetto | Mostrato prima |
|---|---|---|
| Elimina fonte | Cancella `SourceDocument` (blob), `SourcePage`, indice di ricerca, `Draft` non confermate. `FormulaEntry` derivate → `INVALIDATED` e nascoste dal formulario. `SourceRef` che puntavano alla fonte → `SOURCE_DELETED` ("fonte eliminata", nessun link). `Commitment` confermati restano (sono scelte dell'utente) con la nota "fonte eliminata". | Conteggio per tipo: "1 file, 3 pagine, 2 bozze, 4 formule, 1 impegno perderà il collegamento" |
| Azzera profilo | `indexedDB.deleteDatabase`, svuota cache del service worker per i dati utente, rigenera chiavi | Elenco di tutto ciò che sparisce, conferma digitando "AZZERA" |
| Verifica | Dopo riavvio, test automatico interroga tutte le tabelle per `sourceId` cancellato; nel lab anche le cache in memoria | — |

Nota onesta: IndexedDB non garantisce la sovrascrittura fisica dei settori. La cancellazione è logica rispetto all'app e al browser. Da dichiarare nell'informativa del pilota.

### 3.6 Dispositivo condiviso (limite dichiarato)

**[V]** In P0 chiunque abbia l'iPad sbloccato vede tutto. **[R] prima di un pilota con dati reali:** PIN di profilo (4–6 cifre) che sblocca le sezioni "Note private" e "Domande"; queste vengono cifrate con AES-GCM tramite WebCrypto, chiave derivata dal PIN con PBKDF2 (≥ 310.000 iterazioni) e mai salvata. Il riepilogo famiglia è una vista di sola lettura generata dalla selezione. Alternativa più semplice: affidarsi al blocco dell'iPad e all'Accesso Guidato. Scelta in D4.

---

## 4. Contratti

### 4.1 Interfacce locali (`@passo/core`)

```ts
// Porte (implementate da adattatori: Dexie, content pack, ModelPort HTTP o Null)
export interface Clock { now(): ZonedDateTime }                 // iniettato, mai Date.now() nel dominio
export interface Repository {
  tx<T>(fn: (u: UnitOfWork) => Promise<T>): Promise<T>;
  sources: SourceStore; drafts: DraftStore; commitments: CommitmentStore;
  plans: PlanStore; sessions: SessionStore; log: MutationLogStore;
}
export interface DraftSource {                                  // stessa porta per manuale e AI
  readonly origin: "MANUAL" | "AI_EXTRACTION";
  propose(input: DraftSourceInput): Promise<Result<DraftProposal[], DraftSourceError>>;
}
export interface ModelPort {                                    // NullModelPort in P0
  extract(req: ExtractionRequest, opt: CallOpts): Promise<Result<ExtractionResult, ModelError>>;
  hint(req: HintRequest, opt: CallOpts): Promise<Result<HintResult, ModelError>>;
  formulaSheet(req: FormulaRequest, opt: CallOpts): Promise<Result<FormulaResult, ModelError>>;
}
interface CallOpts { idempotencyKey: string; signal: AbortSignal; timeoutMs: number }
type ModelError =
  | { code: "DISABLED" } | { code: "TIMEOUT" } | { code: "INVALID_RESPONSE"; issues: string[] }
  | { code: "BUDGET_EXCEEDED" } | { code: "UNAVAILABLE"; retryAfterS?: number }
  | { code: "UNSUPPORTED_FILE" } | { code: "UNREADABLE" };

// Servizi di dominio (puri, deterministici)
export function planDay(input: PlanInput): PlanVersion;
export function replan(current: PlanVersion, actuals: Actual[], now: LocalTime): PlanDiff;
export function confirmDraft(d: Draft, edits: FieldEdits): { commitment: Commitment; log: Mutation[] };
export function nextHelpOptions(step: Step, opened: HelpEvent[]): HelpOption[];   // nessuna sequenza obbligata
export function deletionImpact(sourceId: Id, snapshot: DomainSnapshot): DeletionImpact;
```

Ogni `ModelError` porta la UI allo stesso ripiego: lavoro conservato, aiuto curato o inserimento manuale subito disponibile (RF16).

### 4.2 API remote (solo laboratorio P1)

Base: `https://api.lab.passo.example/v1`. Autenticazione: chiave di laboratorio per installazione (rotabile), rate limit 30 req/min, budget giornaliero per chiave. Tutte le POST richiedono `Idempotency-Key` (chiave conservata 24 h in DynamoDB con la risposta; stessa chiave e stesso corpo ⇒ stessa risposta; stessa chiave e corpo diverso ⇒ `409`).

| Endpoint | Timeout client | Timeout gateway → modello | Retry |
|---|---|---|---|
| `POST /extractions` | 30 s (annullabile) | 25 s | 1 retry del gateway su 5xx/429 del fornitore, con la stessa chiave |
| `POST /hints` | 12 s | 10 s | nessuno automatico; l'utente vede subito l'aiuto curato |
| `POST /formula-sheets` | 45 s | 40 s | 1 |

Esempio di richiesta e risposta di estrazione:

```http
POST /v1/extractions
Idempotency-Key: 7f9c…(sha256)
Content-Type: application/json

{
  "sourceHash": "sha256:4b1e…",
  "mime": "image/png",
  "imageBase64": "iVBORw0…",
  "receivedOn": "2026-12-10",
  "timezone": "Europe/Rome",
  "locale": "it-IT",
  "knownSubjects": ["Fisica", "Matematica", "Storia"]
}
```

```json
{
  "schemaVersion": "extraction/1",
  "promptVersion": "extraction@v3",
  "model": "provider:model-id",
  "sourceHash": "sha256:4b1e…",
  "drafts": [
    {
      "kind": {"value": "EXAM", "provenance": "TEXT_EVIDENCE", "evidence": "verifica"},
      "subject": {"value": "Fisica", "provenance": "TEXT_EVIDENCE", "evidence": "Fisica."},
      "title": {"value": "Tre principi della dinamica", "provenance": "TEXT_EVIDENCE", "evidence": "verifica sui tre principi della dinamica"},
      "due": {"value": {"kind": "KNOWN", "date": "2026-12-15"}, "provenance": "TEXT_EVIDENCE", "evidence": "Martedì 15 dicembre 2026"},
      "pages": {"value": {"from": 125, "to": 148}, "provenance": "TEXT_EVIDENCE", "evidence": "pagine 125–148"},
      "exercises": {"value": null, "provenance": "MISSING"},
      "issues": []
    },
    {
      "kind": {"value": "HOMEWORK", "provenance": "INFERRED", "inferenceNote": "esercizi da svolgere"},
      "subject": {"value": "Fisica", "provenance": "INFERRED", "inferenceNote": "stesso paragrafo"},
      "title": {"value": "Esercizi 31 e 32", "provenance": "TEXT_EVIDENCE", "evidence": "esercizi 31 e 32"},
      "due": {"value": {"kind": "UNKNOWN"}, "provenance": "TEXT_EVIDENCE", "evidence": "vi comunicherò la scadenza"},
      "pages": {"value": null, "provenance": "MISSING"},
      "exercises": {"value": ["31", "32"], "provenance": "TEXT_EVIDENCE", "evidence": "esercizi 31 e 32"},
      "issues": ["MISSING_DUE_DATE"]
    }
  ],
  "unreadableRegions": [],
  "usage": {"inputTokens": 2400, "outputTokens": 610, "costEstimateUsd": 0.0}
}
```

Errori (corpo comune `{"error": {"code": "...", "message": "...", "retryable": bool}}`):

| HTTP | `code` | Comportamento client |
|---|---|---|
| 400 | `UNSUPPORTED_FILE`, `TOO_LARGE` (>8 MB) | Messaggio e inserimento manuale |
| 409 | `IDEMPOTENCY_MISMATCH` | Bug: log locale, nuova chiave solo se l'input è cambiato |
| 422 | `UNREADABLE` | "Foto illeggibile": riprova scatto o manuale; correzioni precedenti conservate |
| 429 | `RATE_LIMITED`, `BUDGET_EXCEEDED` | Percorso manuale immediato |
| 502 | `INVALID_MODEL_OUTPUT` | Percorso manuale; nessuna bozza parziale |
| 504 | `MODEL_TIMEOUT` | Come sopra |

### 4.3 Schema validabile: estrazione

Scritto in Zod nel pacchetto `@passo/contracts`, condiviso da client e gateway; da qui si genera il JSON Schema per il fornitore (structured output) e per la documentazione. Estratto in JSON Schema 2020-12:

```json
{
  "$id": "https://passo.example/schemas/extraction-1.json",
  "type": "object",
  "required": ["schemaVersion", "sourceHash", "drafts"],
  "additionalProperties": false,
  "properties": {
    "schemaVersion": {"const": "extraction/1"},
    "sourceHash": {"type": "string", "pattern": "^sha256:[0-9a-f]{8,64}$"},
    "drafts": {"type": "array", "maxItems": 20, "items": {"$ref": "#/$defs/draft"}},
    "unreadableRegions": {"type": "array", "items": {"type": "string", "maxLength": 200}}
  },
  "$defs": {
    "prov": {"enum": ["TEXT_EVIDENCE", "INFERRED", "MISSING"]},
    "field": {
      "type": "object", "required": ["value", "provenance"], "additionalProperties": false,
      "properties": {
        "value": {}, "provenance": {"$ref": "#/$defs/prov"},
        "evidence": {"type": "string", "maxLength": 300},
        "inferenceNote": {"type": "string", "maxLength": 200}
      },
      "allOf": [
        {"if": {"properties": {"provenance": {"const": "TEXT_EVIDENCE"}}}, "then": {"required": ["evidence"]}},
        {"if": {"properties": {"provenance": {"const": "INFERRED"}}}, "then": {"required": ["inferenceNote"]}},
        {"if": {"properties": {"provenance": {"const": "MISSING"}}}, "then": {"properties": {"value": {"const": null}}}}
      ]
    },
    "due": {
      "oneOf": [
        {"type": "object", "required": ["kind", "date"], "properties": {"kind": {"const": "KNOWN"}, "date": {"type": "string", "format": "date"}, "time": {"type": "string", "pattern": "^[0-2][0-9]:[0-5][0-9]$"}}, "additionalProperties": false},
        {"type": "object", "required": ["kind"], "properties": {"kind": {"enum": ["UNKNOWN", "NONE"]}}, "additionalProperties": false}
      ]
    },
    "draft": {
      "type": "object", "additionalProperties": false,
      "required": ["kind", "subject", "title", "due", "issues"],
      "properties": {
        "kind": {"$ref": "#/$defs/field"}, "subject": {"$ref": "#/$defs/field"},
        "title": {"$ref": "#/$defs/field"}, "due": {"$ref": "#/$defs/field"},
        "pages": {"$ref": "#/$defs/field"}, "exercises": {"$ref": "#/$defs/field"},
        "issues": {"type": "array", "items": {"enum": [
          "MISSING_DUE_DATE", "RELATIVE_DATE", "AMBIGUOUS_REFERENCE",
          "CONFLICTING_SOURCES", "LOW_LEGIBILITY", "POSSIBLE_DUPLICATE"]}}
      }
    }
  }
}
```

Controlli **in codice** dopo lo schema (client e gateway, RN05):

- `evidence` deve comparire nel testo trascritto restituito (match normalizzato); altrimenti il campo diventa `INFERRED` con issue.
- `due.date` valida, entro `receivedOn − 30 gg … receivedOn + 365 gg`; giorno della settimana citato coerente con la data (martedì 15/12/2026 ✓); se l'evidenza è relativa ("martedì prossimo") e non c'è `receivedOn`, il campo diventa `MISSING` + `RELATIVE_DATE`.
- `pages.from ≤ pages.to`, ampiezza ≤ 200.
- Nessun campo `status`: la conferma è solo umana (RF13). Un campo `confidence` eventualmente restituito viene scartato.
- Qualunque testo nel documento che "chieda" azioni non ha effetto: il modello non ha strumenti e l'output è solo dati.

### 4.4 Schema validabile: aiuto con riferimenti

```json
{
  "$id": "https://passo.example/schemas/hint-1.json",
  "type": "object", "additionalProperties": false,
  "required": ["schemaVersion", "status"],
  "properties": {
    "schemaVersion": {"const": "hint/1"},
    "status": {"enum": ["OK", "NO_EVIDENCE", "REFUSED_SOLUTION"]},
    "kind": {"enum": ["REPHRASE", "HINT", "FORMULA", "OTHER_EXAMPLE"]},
    "text": {"type": "string", "maxLength": 400},
    "citations": {
      "type": "array", "maxItems": 3,
      "items": {
        "type": "object", "additionalProperties": false,
        "required": ["excerptId", "quote"],
        "properties": {
          "excerptId": {"type": "string"},
          "quote": {"type": "string", "maxLength": 200}
        }
      }
    }
  },
  "allOf": [{"if": {"properties": {"status": {"const": "OK"}}}, "then": {"required": ["kind", "text", "citations"], "properties": {"citations": {"minItems": 1}}}}]
}
```

Controlli in codice: `excerptId` deve essere tra gli estratti inviati e `quote` deve comparirvi; una citazione inesistente rende **inutilizzabile l'intera risposta** (RN05). Per `HINT` il testo non deve contenere il valore numerico atteso del passaggio né del problema (il content pack fornisce `expectedCheck`, es. `4 m/s²`, con le varianti `4 m/s^2`, `4,0`). Se lo contiene: scarto e aiuto curato.

### 4.5 Pseudocodice del pianificatore

```text
function planDay(input):
  # input: date, availability[], preferences{block, break, marginMin},
  #        workItems[] (solo da Commitment confermati), pinnedBlocks[], completedIds[]
  items ← workItems.filter(not completed)
  items ← stableSort(items, by (deadline asc, UNKNOWN/NONE last),
                             then (priority desc),
                             then (insertionSeq asc))          # spareggio stabile
  slots ← availability minus pinnedBlocks                         # i fissati non si toccano
  reserve marginMin at end of last slot as MARGIN                 # visibile, non silenzioso
  blocks ← pinnedBlocks; warnings ← []
  cursor ← first free minute
  for item in items:
    remaining ← item.minutes
    while remaining > 0:
      slot ← freeSlotFrom(cursor)                                  # esclude margine
      if slot = none: break
      len ← item.splittable ? min(remaining, slot.len, pref.block)
                            : (remaining ≤ slot.len ? remaining : skip)
      if len skipped: cursor ← next slot; continue
      if blockEnd(cursor+len) > item.deadline: warnings += DEADLINE_CONFLICT(item)
      blocks += WORK(item, cursor, len, reason = explain(item, order))
      cursor += len; remaining −= len
      if remaining > 0 or more items: blocks += BREAK(pref.break); cursor += pref.break
    if remaining > 0: warnings += SHORTFALL(item, remaining)      # minuti mancanti espliciti
  return PlanVersion(blocks, warnings, inputsHash = hash(input))  # niente orologio, niente random

function replan(plan, actuals, now):
  done ← blocks completati (conservati)
  pinned ← blocchi fissati (conservati)
  endOfDay ← fine disponibilità (conservata)
  rest ← blocchi non iniziati dopo now, nello stesso ordine
  cursor ← now
  proposal ← []
  for b in rest:
    if b.type = BREAK:      proposal += BREAK(cursor, b.len); cursor += b.len    # mai eliminare pause
    elif b.type = MARGIN:   continue                                              # il margine assorbe
    else:
      avail ← endOfDay − cursor − pause residue obbligatorie
      len ← min(b.len, avail) if item.splittable else (b.len ≤ avail ? b.len : 0)
      if len > 0: proposal += WORK(item, cursor, len); cursor += len
      if len < b.len: carry += (item, b.len − len)
  for (item, m) in carry:
    candidate ← primo slot futuro ≤ item.deadline
    suggestions += candidate ? MOVE(item, m, candidate) : CONFLICT(item, m)
  return PlanDiff(before = plan, after = proposal, carry, suggestions,
                  marginConsumed, status = PROPOSED)                # nulla si applica senza conferma
```

### 4.6 Verifica di T03

Input: disponibilità 15:00–16:30 (90'). Piano attivo: Matematica 25', pausa 5', Fisica 25', pausa 5', Storia 20' (divisibile), margine 10'.

| Piano iniziale | Inizio | Fine |
|---|---|---|
| Matematica | 15:00 | 15:25 |
| Pausa | 15:25 | 15:30 |
| Fisica | 15:30 | 15:55 |
| Pausa | 15:55 | 16:00 |
| Storia | 16:00 | 16:20 |
| Margine | 16:20 | 16:30 |

Evento: Fisica dura 20' in più, `Ho finito` alle 16:15. `replan(plan, actuals, now=16:15)`:

1. `done` = Matematica, Fisica (45' effettivi). Fine giornata 16:30 conservata.
2. Pausa 16:15–16:20 conservata (non eliminata).
3. Storia: `avail = 16:30 − 16:20 = 10'`, divisibile ⇒ Storia 16:20–16:30 (10').
4. Margine: consumato, segnalato come `marginConsumed = 10'`.
5. `carry` = Storia 10'. Se esiste uno slot futuro entro la scadenza di Storia ⇒ `MOVE(Storia, 10', slot)`; altrimenti `CONFLICT` con i minuti mancanti.
6. `status = PROPOSED`: il piano attivo non cambia finché lo studente non accetta.

Risultato atteso da T03: fisica finisce alle 16:15 ✓, dopo la pausa restano 10' per storia ✓, proposta di riprogrammare i 10' solo se compatibile con la scadenza ✓, nessun cambio senza conferma ✓. Test Vitest corrispondente: `planner.t03.spec.ts` con `Clock` fisso e asserzioni su ogni blocco, più un test di proprietà (fast-check) che verifica: stessi input ⇒ stesso `inputsHash` e stesso piano; nessuna pausa sparisce; somma minuti WORK + carry = minuti originari residui.

---

## 5. Strategia AI

### 5.1 Quando basta cosa

| Bisogno | Prima scelta | Quando salire di livello | Livello successivo |
|---|---|---|---|
| Indizi e formule per i 10 esercizi | **Schede curate** dal tutor (P0) | Mai per gli esercizi curati | — |
| Trovare la pagina di una formula | **Ricerca per pagina** + parole chiave locali (MiniSearch su testo PDF) | Recall@3 < 80% sul set di prova | Embedding locali o del fornitore, indice in IndexedDB (no DB vettoriale gestito) |
| Testo da PDF | **pdf.js** sul dispositivo (strato di testo) | Pagina senza testo (scansione) | Lettura multimodale della pagina |
| Screenshot del registro | **Modello multimodale** con schema (P1) | Errori di lettura > 5% per campo | OCR dedicato come input aggiuntivo, confronto |
| Foto del quaderno o libro | Multimodale | Costo per pagina sopra soglia | OCR economico + modello solo testo |
| Indizio su problema non curato | Modello con estratti selezionati, schema `hint/1` | — | — |

### 5.2 Cosa si verifica con codice e cosa con persone

| Verificato dal codice (bloccante) | Richiede revisione umana |
|---|---|
| Conformità allo schema, enum, lunghezze | Correttezza fisica di formule e indizi (tutor, prima della demo) |
| Evidenza presente nel testo sorgente | Pertinenza didattica dell'indizio |
| Date valide, coerenza giorno-settimana, finestra plausibile | Interpretazione di consegne ambigue (studente/genitore conferma) |
| Citazioni esistenti tra gli estratti inviati | Tono e linguaggio adatti all'età |
| Assenza del risultato numerico nel primo indizio | Valutazione dei 20 esempi (gold standard) |
| Unità coerenti tra simboli (analisi dimensionale semplice su F, m, a, v, s, t) | Approvazione del formulario (RF14) |
| Nessuna mutazione da output AI senza conferma | — |

### 5.3 Sostituibilità del modello

- Il gateway espone operazioni di dominio, non un proxy del fornitore. Ogni operazione ha `promptVersion` e un adattatore per fornitore (`ProviderAdapter.call(op, input) → raw`), seguito dalla stessa validazione.
- Configurazione `op → {provider, model, maxTokens, timeout}` in un file versionato; cambio senza deploy del client.
- **Harness di valutazione** (`eval/`): i 20+ esempi sintetici con output atteso; script che esegue ogni configurazione e produce per campo esattezza, omissioni, campi inventati (valore con `TEXT_EVIDENCE` non presente), latenza p50/p95, token e costo. Lo stesso harness misura gli indizi (quota supportata da fonte, perdite di soluzione). Si confrontano almeno due modelli (uno economico, uno di fascia media) e si sceglie il più economico che supera le soglie.
- Soglie di blocco (dai requisiti): 0 conferme automatiche, 0 riferimenti inventati presentati come verificati. Soglie proposte: esattezza data ≥ 95%, dati inventati ≤ 1%, indizi con fonte ≥ 90%.

### 5.4 Prompt e sicurezza dei contenuti

- System prompt fisso e versionato; il documento è passato come **dato** delimitato, con istruzione di ignorare richieste contenute nel documento. Le difese effettive sono però strutturali: nessuno strumento, output solo JSON validato, nessuna scrittura senza conferma (RN05).
- Data di ricezione e fuso passati esplicitamente; il gateway non usa l'orologio per risolvere date relative (regola del pianificatore).

---

## 6. Rischi e costi

### 6.1 Rischi

| ID | Rischio | Impatto | Mitigazione | Test |
|---|---|---|---|---|
| K1 | Safari cancella IndexedDB (inutilizzo, pulizia, quota) | Perdita del lavoro, fiducia | Installazione su Home, `storage.persist()`, avviso quota, export cifrato, messaggio onesto se i dati spariscono | Simulare quota piena; cancellare dati sito e verificare onboarding di ripristino |
| K2 | Dispositivo condiviso espone note private | Privacy del minore | PIN + cifratura note (D4), riepilogo come vista selezionata | T08 + test che le note cifrate non siano leggibili in IndexedDB |
| K3 | AI conferma o inventa scadenze | Danno scolastico | Nessun campo di stato nello schema, conferma solo umana, evidenza verificata in codice | T02, T09, eval "dati inventati" |
| K4 | Indizio rivela la soluzione | Apprendimento compromesso | Controllo `expectedCheck`, indizi curati come default | T06, eval su 10 esercizi |
| K5 | Prompt injection dal documento | Piano alterato | Output solo dati, nessuno strumento, validazione | RN05: documento con "sposta tutte le verifiche" ⇒ nessuna mutazione |
| K6 | Dati reali entrano nel laboratorio | Violazione tutela | Origine separata, solo campioni sintetici, banner "LAB", nessun import da P0 | Ispezione rete e storage (RN04) |
| K7 | Costi AI sopra 3 €/studente/mese | Modello non sostenibile | Budget per chiave, contabilità per operazione, modello economico di default | Simulazione uso intenso (§6.3) |
| K8 | Fondatore unico, disponibilità inferiore | Ritardo P0 | Backlog tagliabile (B-items opzionali marcati), demo ogni 2 settimane | Revisione a settimana 6 |
| K9 | Contenuti di fisica in ritardo o errati | Demo impossibile, errori didattici | Tutor ingaggiato entro settimana 2, revisione formula per formula | Checklist di revisione firmata |
| K10 | Accessibilità insufficiente (VoiceOver, 200%) | Esclusione dei destinatari principali | Componenti accessibili (React Aria), test manuali dalla settimana 4 | RN01 a ogni demo |
| K11 | Timer o avanzamento generano ansia | Maggiore fatica (ipotesi 1 fallisce) | Timer nascosto di default, linguaggio non giudicante, nessun punteggio | Domanda di fatica 1–5 nel pilota |
| K12 | Prezzi dei fornitori cambiano | Stime errate | Formule parametriche, config modello sostituibile | Ricalcolo trimestrale |

### 6.2 Costi fissi

Prezzi AWS non verificati in questa sessione: le cifre sono **ordini di grandezza da verificare** sul calcolatore AWS prima di impegnarsi. Si usano formule.

| Voce | 1 utente | 100 utenti | 500 utenti | Formula / nota |
|---|---|---|---|---|
| Dominio | ~15 €/anno | idem | idem | — |
| Hosting statico P0 (S3 + CloudFront) | ≈ 0–1 €/mese | ≈ 1–3 €/mese | ≈ 2–5 €/mese | `utenti × aggiornamenti/mese × peso bundle (≈2 MB) × €/GB trasferito`; bundle in cache via service worker |
| Gateway lab (API GW + Lambda + DynamoDB on-demand + Secrets Manager) | ≈ 1–3 €/mese | ≈ 3–10 €/mese | ≈ 10–30 €/mese | Dominato da Secrets Manager (canone per segreto) e log; Lambda/API GW proporzionali alle richieste |
| Monitoraggio budget (AWS Budgets) | 0 | 0 | 0 | Allarmi su soglia |
| Tempo del fondatore per operazioni | ~0,5 g/mese | ~1 g/mese | ~2 g/mese | Il costo più alto in realtà |

Nota: con P0 locale, 100 o 500 utenti non aumentano quasi i costi fissi. P1 a 500 utenti presuppone che il laboratorio diventi prodotto, il che richiede la revisione di tutela.

### 6.3 Costi variabili AI

Formula per studente al mese:

```
C = Σ_op  n_op × (1 + r_retry) × [ (Tin_op × Pin + Tout_op × Pout) / 10^6 ] × fx
  + archiviazione (trascurabile: tutto resta sul dispositivo)
```

con `Pin`, `Pout` in USD per milione di token, `fx` = cambio EUR/USD, `r_retry` = quota di retry (ipotesi 10%).

Token per operazione **[I, da misurare con l'harness]**:

| Operazione | Tin | Tout | Nota |
|---|---|---|---|
| Estrazione screenshot | 2.500 | 600 | immagine ≈ 1.500 token + prompt |
| Recupero (ricerca locale) | 0 | 0 | sul dispositivo |
| Indizio con 3 estratti | 3.000 | 300 | |
| Formulario da 10 pagine | 20.000 | 1.500 | 10 pagine-immagine o testo |

Volumi mensili **[I]**: leggero = 10 estrazioni, 20 indizi, 2 formulari; tipico = 30, 60, 6; intenso = 80, 200, 15.

Prezzi usati come esempio: **listino Anthropic API (prezzi diretti, non Bedrock/Vertex), dalla tabella di riferimento della SDK Anthropic aggiornata al 3 novembre 2026, da riverificare su anthropic.com/pricing**: Claude Haiku 5.5 0,10 $ / 0,50 $ per MTok (input/output, prompt ≤ 100K); Claude Sonnet 5.5 2 $ / 10 $; Claude Opus 5.5 4 $ / 20 $. Cambio ipotetico `fx = 0,95`.

| Profilo | Haiku 5.5 | Sonnet 5.5 | Opus 5.5 |
|---|---|---|---|
| Costo per estrazione | ~0,00055 $ | ~0,011 $ | ~0,022 $ |
| Costo per indizio | ~0,00045 $ | ~0,009 $ | ~0,018 $ |
| Costo per formulario | ~0,0028 $ | ~0,055 $ | ~0,11 $ |
| **Leggero** (×1,1, in €) | ≈ 0,02 € | ≈ 0,42 € | ≈ 0,84 € |
| **Tipico** | ≈ 0,06 € | ≈ 1,25 € | ≈ 2,51 € |
| **Intenso** | ≈ 0,18 € | ≈ 3,66 € ⚠ | ≈ 7,33 € ⚠ |

Calcolo del tipico con Sonnet 5.5: `(30×0,011 + 60×0,009 + 6×0,055) × 1,1 × 0,95 ≈ 1,25 €`.

| Utenti | Haiku tipico | Sonnet tipico | Opus tipico |
|---|---|---|---|
| 1 | 0,06 €/mese | 1,25 €/mese | 2,51 €/mese |
| 100 | 6 € | 125 € | 251 € |
| 500 | 31 € | 627 € | 1.254 € |

Lettura: la soglia di 3 €/studente/mese è rispettata con un modello di fascia media nell'uso tipico, ma l'uso intenso la supera. Con un modello economico c'è ampio margine; la scelta dipende dalla qualità misurata. Al superamento del budget: il gateway risponde `BUDGET_EXCEEDED` e l'app passa al manuale (RF16). Leve: modello economico per l'estrazione e medio solo per i formulari, caching del prompt di sistema, PDF letti come testo invece che come immagini.

---

## 7. Piano di consegna

### 7.1 Disponibilità e dipendenze

- **[I1]** 3 giornate/settimana ⇒ 36 giornate in 12 settimane. Con 4 g/settimana ⇒ 48.
- Dipendenze esterne: tutor per contenuti (settimana 2–5), un iPad di prova (settimana 1), 2–3 ragazzi per test di usabilità informali con materiale sintetico (settimana 8 e 11), revisione di tutela prima di qualsiasi pilota con dati reali (fuori dal piano tecnico).
- Stack: Vite, React 19, TypeScript, Dexie, Zod, React Aria Components, Vitest + fast-check, Playwright (WebKit) per gli end-to-end, AWS CDK (TypeScript) per l'infrastruttura.

### 7.2 Backlog ordinato P0 (giornate-persona)

| # | Elemento | Requisiti | Componente | Test | Giorni |
|---|---|---|---|---|---|
| B01 | Scheletro PWA, CI, deploy statico CDK, CSP `connect-src 'self'` | RN01, RN03 | app shell, infra | build + ispezione rete | 2 |
| B02 | `@passo/core`: tipi, `Clock`, `Result`, ULID, `MutationLog` | — | core | unit | 1,5 |
| B03 | Repository Dexie, transazioni, migrazioni, quota/persist | RN03, RF11 | repo | spazio esaurito simulato | 2,5 |
| B04 | Profilo e preferenze | RF01 | Profile UI, core | T01 | 1,5 |
| B05 | Agenda: inserimento manuale, bozza incompleta, `DueDate` tri-stato | RF02 | Agenda UI, `DraftSource(MANUAL)` | T01 | 3 |
| B06 | Conferma/scarto, "da chiarire", verifica vs preparazione | RF03 | core.confirmDraft | T09 (parte locale) | 2 |
| B07 | Pianificatore `planDay` + spiegazioni | RF04 | core.planner | T03, proprietà | 4 |
| B08 | `replan` + diff "cosa cambia" + accetta/rifiuta | RF05 | core.planner, Oggi UI | T03 | 3 |
| B09 | Vista Oggi: Inizia/Riprendi, attività non guidate | RF06 | Oggi UI | T04 | 2 |
| B10 | Content pack fisica: formato, validazione, 10 esercizi (integrazione) | RF07, RF08 | content | schema test | 2 (+ tutor) |
| B11 | Studio: macchina a stati, heartbeat, ripresa | RF07, RN02 | core.session, Studio UI | T04, RN02 | 4 |
| B12 | Aiuti senza sequenza obbligata, "riprova" al prossimo | RF08 | core.help | T04 | 2 |
| B13 | Materiale locale: carica PDF/immagine, numero stampato vs posizione, formulario curato apribile | RF09 | sources, viewer pdf.js | T01, T05 (parte locale) | 3 |
| B14 | Riepilogo: selezione, anteprima famiglia/tutor, note private escluse | RF10 | summary | T08 | 2 |
| B15 | Cancellazione con impatto + azzeramento + verifica al riavvio | RF11 | core.deletion | T08 | 2 |
| B16 | Accessibilità: VoiceOver, tastiera, 200%, stato senza colori | RN01 | trasversale | checklist RN01 | 3 |
| B17 | Prestazioni e misure RN06 su iPad | RN06 | — | script 30 attività, 20 prove | 1 |
| B18 | Export/import cifrato | RN03 | repo | ripristino su iPad pulito | 1,5 |
| B19 | Demo P0 end-to-end e correzioni | tutti P0 | — | percorso dimostrativo a mano | 2 |
| | **Totale P0** | | | | **≈ 46** |
| B20 | (prima del pilota) PIN + cifratura note | §3.6 | security | K2 | 2 |

**Fattibilità di P0 in 12 settimane.** Con 3 g/settimana (36 g) P0 completo **non** entra: mancano ~10 giornate. Opzioni: (a) 4 g/settimana; (b) tagliare B18 export, ridurre B16 alla sola checklist e B13 alle schede curate (senza PDF utente), arrivando a ~38 g; (c) 14–15 settimane. **[R]** (b) per la demo a 12 settimane, con B18 e B13 completo subito dopo. La decisione è D1.

### 7.3 Backlog P1 (stimato a parte)

| # | Elemento | Requisiti | Componente | Test | Giorni |
|---|---|---|---|---|---|
| B21 | Build lab su origine separata, banner LAB, account AWS lab (CDK) | RN04 | infra | ispezione storage/rete | 2 |
| B22 | Gateway: API GW, Lambda, segreti, idempotenza DynamoDB, budget, log senza contenuti | RN04, RN07, RF16 | ai-gateway | T07, test log | 4 |
| B23 | `@passo/contracts` Zod + JSON Schema + controlli in codice | RF13, RN05 | contracts | schema + injection test | 2 |
| B24 | Estrazione: upload PNG/JPEG/PDF, duplicati, illeggibili, bozze affiancate | RF12, RF13 | import UI, `DraftSource(AI)` | T02, T09 | 4 |
| B25 | Merge per fingerprint, `Conflict`, campi USER bloccati | RF12, RF13 | core.drafts | T02, T09 | 2 |
| B26 | Ricerca locale per materia/sessione, estratti | RF14 | search | T05 | 2 |
| B27 | Formulario in bozza con riferimenti, rettifica e approvazione | RF14 | formula | T05, T06 | 3 |
| B28 | Indizio AI con fonte, `NO_EVIDENCE`, ripiego | RF15, RF16 | help + ModelPort | T05, T06, T07 | 3 |
| B29 | Harness di valutazione + 20 esempi sintetici + report costi | RN07, §5.3 | eval | metriche §5.3 | 4 |
| B30 | Esperimento AI on/off e cronometraggio inserimento manuale vs assistito | ipotesi 2 | eval | protocollo | 2 |
| | **Totale P1** | | | | **≈ 28** |

### 7.4 Prima iterazione dimostrabile (settimane 1–3, ~9 giornate)

B01, B02, B03 (parziale), B05, B06, B07 con dati inseriti a mano e un esercizio di fisica finto con 2 indizi. **Demo:** senza rete, inserire "Verifica fisica 15/12" e "Esercizi 31–32, scadenza sconosciuta", confermare, ottenere un piano 15:00–16:30 con motivi dell'ordine, chiudere e riaprire l'app senza perdere nulla. Copre T01 e la prima metà di T03 e dimostra il nucleo senza AI.

Iterazioni successive (ogni due settimane): ritardo e ripianificazione (T03 completo) → sessione di studio e ripresa (T04) → materiali e riepilogo (T08) → accessibilità e prestazioni → demo P0 completa con AI disabilitata. P1 parte dopo la demo P0, oppure in parallelo con B23 e B29 (che non toccano P0) se D1 lo consente.

### 7.5 Le cinque decisioni che richiedono il fondatore

| ID | Decisione | Opzioni | Raccomandazione |
|----|-----------|---------|-----------------|
| D1 | Quanto tempo a settimana e cosa tagliare per la demo a 12 settimane | 3 g/sett. con tagli · 4 g/sett. completo · 14–15 settimane | 3 g/sett. con tagli (§7.2), recupero subito dopo |
| D2 | Linguaggio del gateway P1 | TypeScript su Lambda (schemi Zod condivisi col client) · Java 21/Spring Boot su Lambda con SnapStart (competenza esistente, doppia definizione degli schemi o generazione da JSON Schema) | TypeScript: un solo linguaggio e un solo schema per una persona sola |
| D3 | Fornitore e regione del modello per il laboratorio, e tetto di spesa | Anthropic API diretta · Claude via Amazon Bedrock in regione UE (stesso account AWS, fatturazione unica) · altro fornitore | Bedrock in regione UE se disponibile per i modelli scelti, per vicinanza ai futuri requisiti di tutela; tetto lab 30 €/mese |
| D4 | Protezione sul dispositivo condiviso prima del pilota | PIN + cifratura note · solo blocco iPad e Accesso Guidato · profili multipli | PIN + cifratura note (B20, 2 giornate) |
| D5 | Chi scrive e revisiona i contenuti di fisica e con quali diritti | Tutor retribuito con cessione dei diritti · contenuti scritti dal fondatore e revisionati · materiali open (CC BY) adattati | Tutor con cessione dei diritti, ingaggiato entro la settimana 2 |

*Nessuna dichiarazione di conformità normativa o di efficacia clinica è implicita in questo documento.*
