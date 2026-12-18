# Passo · Revisione dello Sprint 1

18 dicembre 2026 · Revisore: Claude (Solution Architect) · Oggetto: dossier "Passo | Dossier per Claude in chat" (Architettura, Sprint_1, Contratti, Guida, Demo, Roadmap, Accettazione.feature, campioni A e B, Baseline)

**Tipo di revisione.** Lettura del dossier, senza repository: non ho eseguito codice, migrazioni né test. I test indicati qui sotto sono quelli attesi, da scrivere ed eseguire nello sprint. Ho controllato solo ciò che si può verificare dal testo (§4).

## Esito in breve

Lo sprint è coerente con la proposta 0.2, e su tre punti la migliora: il catalogo per ID senza upload, il core come unico scrittore anche dei risultati del worker, e la GET di stato senza effetti collaterali. Per arrivare alla prima demo servono però 15 correzioni (S1-01…S1-15). La maggior parte sono regole da fissare prima di scrivere il codice, e costano poco.

Le più importanti:

- **Endpoint interni del worker.** Gli endpoint con cui il worker parla al core non sono specificati.
- **«Passa al manuale».** Se l'estrazione arriva dopo, l'utente si trova la verifica due volte.
- **Prove su iPad reale.** Su `http://` in rete locale le funzioni che richiedono un contesto sicuro non sono disponibili.
- **Misure.** Le misure di C7 non si possono calcolare, perché mancano il collegamento prova→bozze e un testo atteso separato dal replay.

Lavoro aggiuntivo netto stimato: circa 0,9 giornate. Si compensa rinviando lo scheletro dell'adattatore Anthropic e le rifiniture grafiche, come il dossier già prevede in caso di ritardo. Il totale resta intorno a 6 giornate senza margine (§3).

Formato di ogni voce: **Requisito** · **Caso riproducibile** · **Modifica minima** · **Test atteso**.

---

## 1. Blocchi della prima demo

### API e transazioni

**S1-01 · Endpoint interni del core per il worker non specificati**
- **Requisito:** C5, C8, RN04; Contratti "il worker ottiene da core i byte consentiti… comunica a core il risultato".
- **Caso:** la tabella API elenca solo `/v1`. Per implementare B05 l'agente deve inventare due endpoint e la loro autenticazione. Due rischi concreti. (a) Gli endpoint vengono montati sullo stesso router pubblico, e da Safari si può chiamare il completamento di un job con un risultato arbitrario. (b) Il core, per sapere a quale famiglia appartiene il job, legge `import_job` senza contesto e la RLS restituisce zero righe: il worker riceve 404 e il job resta RUNNING.
- **Modifica minima:**
  - `GET /internal/v1/jobs/{jobId}/source?attempt=&token=` restituisce i byte verificati e il MIME.
  - `POST /internal/v1/jobs/{jobId}/complete` con `{attempt, token, envelope}` risponde `200 {status}` (idempotente su `(jobId, attempt)`), `409 ATTEMPT_SUPERSEDED`, `409 JOB_CANCELLED`.
  - Router interno su una porta separata, non pubblicata verso l'host, con header `X-Passo-Service-Token`.
  - Il core risolve la famiglia con una funzione `SECURITY DEFINER` `ingest.job_context(job_id, token)`, che restituisce `household_id` solo se il token del tentativo è valido e non scaduto. Poi imposta il contesto.
- **Test:** una chiamata alla porta pubblica su `/internal/...` restituisce 404. Senza token di servizio: 401. Con un token di tentativo scaduto: 409 e nessuna bozza. Lo stesso `complete` inviato due volte restituisce 200 e una sola materializzazione.

**S1-02 · `POST /imports`: comportamento per stato del job precedente non definito**
- **Requisito:** RF16, C4, C5; Contratti "un solo job attivo per fonte", "import già riuscito → 200", "nuovo tentativo con nuova chiave".
- **Caso:** caso A importato, il job finisce CANCELLED (o FAILED per BUDGET_EXCEEDED), l'utente riprova con una nuova chiave. Il testo non dice se si crea un nuovo job, se si risponde 200 con nulla, o 409. Con due schede aperte, due chiavi diverse possono creare due job QUEUED per la stessa fonte se il controllo è solo applicativo.
- **Modifica minima:** regola esplicita per fonte.

  | Ultimo job | Risposta |
  |---|---|
  | QUEUED o RUNNING | 202 con lo stesso job, qualunque chiave |
  | READY | 200 con il risultato esistente, prova marcata «risultato preesistente» |
  | FAILED o CANCELLED | 202 con nuovo job e `previous_job_id` |

  Più due indici unici parziali: `(source_id) WHERE status IN ('QUEUED','RUNNING')` e `(source_id) WHERE status = 'READY'`. Le violazioni vanno intercettate e trasformate nella risposta della tabella.
- **Test:** 10 `POST /imports` concorrenti con chiavi diverse sul caso A producono 1 job e 1 messaggio pgmq. Dopo un CANCELLED, una nuova chiave produce un nuovo job collegato al precedente.

**S1-03 · «Passa al manuale» con estrazione ancora in corso crea doppioni**
- **Requisito:** RF16 ("una ripetizione non deve duplicare compiti"), C5, misura C7; Guida "Elaborazione → Passa al manuale"; polling interrotto a 90 s.
- **Caso:** il replay è configurato con TIMEOUT al tentativo 1 e successo al 2 (backoff crescente). Dopo 5 s l'utente sceglie «Passa al manuale», inserisce e conferma la verifica. Al secondo tentativo il core materializza due bozze AI e la verifica compare due volte: l'utente può confermarla di nuovo e ottenere due impegni. In più la somma di tre tentativi con timeout e backoff può superare i 90 s del polling, quindi il job diventa READY quando l'interfaccia ha già smesso di guardarlo.
- **Modifica minima:**
  - Nello Sprint 1 «Passa al manuale» esegue `DELETE /imports/{id}` (annullamento) e registra nella prova `method_switched=true`.
  - Scadenza complessiva del job `deadline_at = created_at + 80 s`, inferiore ai 90 s del polling. Oltre la scadenza il job diventa FAILED (`DEADLINE_EXCEEDED`) senza nuovi tentativi.
- **Test:** replay TIMEOUT poi OK, clic su manuale a 5 s: job CANCELLED, zero bozze AI, un solo impegno. Replay sempre TIMEOUT: FAILED entro 80 s e messaggio «Puoi continuare a mano» prima dei 90 s.

**S1-04 · Visibilità del messaggio e scadenza del tentativo non allineate**
- **Requisito:** C8 (Gherkin "Caduta del worker": 2 invocazioni prima del commit, 1 dopo).
- **Caso:** se il `vt` di pgmq (ad esempio 120 s) è diverso dalla scadenza del token di tentativo, la riconsegna può arrivare mentre il tentativo 1 è ancora valido, e la presa in carico fallisce senza regola. Oppure la scadenza del token è più lunga del `vt`, e un secondo worker esegue in parallelo. In CI, con `vt` di 120 s, il test di caduta impiega minuti.
- **Modifica minima:** `attempt.deadline = now + vt`. La presa in carico concede un nuovo token solo se non c'è un tentativo RUNNING o se la sua scadenza è passata. Il tentativo superato diventa ABANDONED con `cost_known=false`. Il `vt` si configura (`PASSO_QUEUE_VT_S`, 2 s in test).
- **Test:** i due esempi del Gherkin con `vt` = 2 s, in meno di 15 s complessivi. Il tentativo 1 risulta ABANDONED e il suo `complete` tardivo riceve 409.

**S1-05 · Iniezione dei guasti del replay non definita; codici d'errore non unificati**
- **Requisito:** C5 (TIMEOUT, INVALID_RESPONSE, BUDGET_EXCEEDED), C7 ("replay senza latenza di modello"), RN05.
- **Caso:** il replay sceglie la risposta per hash, quindi il caso A risponde sempre bene. Per provocare un errore l'implementazione più rapida è un parametro passato dal client (`?fault=TIMEOUT`), cioè l'utente controllerebbe il servizio AI. Inoltre la 0.2 usava `INVALID_MODEL_OUTPUT` mentre il Gherkin usa `INVALID_RESPONSE`.
- **Modifica minima:**
  - `passo-ai` legge uno scenario solo da configurazione di processo: file `REPLAY_SCENARIO` con righe `(caseId, attempt) → OK | TIMEOUT | INVALID_RESPONSE | BUDGET_EXCEEDED`. Si imposta con `make demo-fault FAULT=...`, ed è attivo solo se `PASSO_ENV=local|test`.
  - I timeout simulati non dormono: restituiscono subito l'errore di timeout, con un ritardo massimo configurabile.
  - Un solo enum `ErrorCode` in `packages/contracts`, usato da ai, core, worker e web.
  - Politica per errore: TIMEOUT si ripete; INVALID_RESPONSE è definitivo dopo 1 ripetizione; BUDGET_EXCEEDED è subito definitivo.
- **Test:** una richiesta pubblica con parametri sconosciuti viene ignorata o restituisce 422, senza effetto sullo scenario. Con `PASSO_ENV=staging` lo scenario non viene caricato. Lo snapshot dei contratti contiene l'enum.

**S1-06 · Conferma: scadenza UNKNOWN, ordine dei controlli, «Lascia da chiarire»**
- **Requisito:** RF02, RF03, C3, C4; Contratti "Se mancano… scelta della scadenza, 422. UNKNOWN rimane da chiarire"; Demo passo 3 (412 o esito originale).
- **Caso 1:** confermando gli esercizi (UNKNOWN) un'implementazione risponde 422, un'altra crea un impegno senza data: il testo consente entrambe.
- **Caso 2:** doppio tocco su «Conferma verifica» con la stessa chiave: la prima richiesta incrementa la versione, la seconda ha `If-Match` vecchio e riceve 412 invece dell'esito originale. Il Gherkin C4 diventa instabile.
- **Caso 3:** «Lascia da chiarire» non corrisponde a nessuna API, quindi il server non può sapere che ogni elemento è stato deciso (condizione di fine prova).
- **Modifica minima:**
  - (a) Nello Sprint 1 si conferma solo con `due.kind ∈ {KNOWN, NONE}`. Con UNKNOWN la risposta è `422 DUE_TO_CLARIFY`.
  - (b) Ordine dei controlli in `confirm`: prima la chiave di idempotenza (stessa chiave e stesso corpo: risposta memorizzata), poi lo stato (bozza già CONFIRMED con chiave diversa: `409 DRAFT_ALREADY_DECIDED` con l'id dell'impegno), poi la versione (412).
  - (c) `POST /drafts/{id}/defer`: la bozza resta TO_CONFIRM con `deferred_at`. La vista «Da chiarire» la mostra.
  - (d) `PATCH /trials/{id}` di chiusura rifiuta la chiusura (`409 TRIAL_OPEN_ITEMS`) se restano bozze della prova non confermate, scartate o rinviate.
- **Test:** il Gherkin C4 con doppio tocco a 50 ms produce 1 impegno e due risposte 200 identiche. Una conferma da una scheda vecchia con chiave nuova riceve 412 o 409, come da tabella. Una conferma con UNKNOWN riceve 422 e nessun impegno.

**S1-07 · Salvataggio automatico e `If-Match` producono 412 spuri**
- **Requisito:** C3 ("ricaricamento senza perdita"), RF02.
- **Caso:** su iPad il titolo viene salvato a ogni pausa di digitazione. Due PATCH partono con la stessa versione, la seconda riceve 412 e l'interfaccia mostra «modifica obsoleta» durante una normale digitazione. Al ricaricamento manca l'ultima parola.
- **Modifica minima:** sul client una sola PATCH in volo per bozza, con le modifiche successive accodate e fuse. La versione si aggiorna dalla risposta. Il 412 si mostra solo se la versione del server è cambiata per una causa esterna (un'altra scheda).
- **Test:** e2e che digita 20 caratteri con 30 ms tra i tasti e latenza di rete simulata di 300 ms: zero 412, titolo completo dopo il ricaricamento.

### Permessi

**S1-08 · Identità demo: meccanismo non definito**
- **Requisito:** RN04, TI07; Architettura "identità demo locali controllate dal server, mai un household_id stabilito dal browser".
- **Caso:** senza login reale, la scorciatoia naturale è un header `X-Demo-Actor: famiglia-B` scelto dal browser, che di fatto equivale a scegliere la famiglia lato client.
- **Modifica minima:**
  - `POST /dev/login {actor}` restituisce un JWT firmato HMAC dal core. È attivo solo con `PASSO_ENV=local|test`, altrimenti 404.
  - Il core verifica questo token con lo stesso percorso del futuro token Supabase: `sub`, poi membership, poi contesto.
  - Gli attori sono quelli del seed, non stringhe libere.
- **Test:** con `PASSO_ENV=staging`, `/dev/login` restituisce 404. Un token alterato riceve 401. Un token valido di un attore con membership revocata riceve 403. TI07 invariato.

**S1-09 · Privilegi di default non verificati (PUBLIC, anon, authenticated)**
- **Requisito:** RN04, C8; Contratti "EXECUTE revocato a PUBLIC".
- **Caso:** in PostgreSQL le funzioni nuove sono eseguibili da PUBLIC per default. Su Supabase i ruoli `anon` e `authenticated` esistono anche in locale. Una funzione `SECURITY DEFINER` dimenticata senza `REVOKE` diventa chiamabile da chiunque abbia una connessione.
- **Modifica minima:** nella migrazione iniziale `ALTER DEFAULT PRIVILEGES … REVOKE EXECUTE ON FUNCTIONS FROM PUBLIC` per gli schemi `app`, `ingest`, `lab`. Più un test SQL che elenca i privilegi effettivi.
- **Test:** `has_function_privilege` e `has_table_privilege` risultano falsi per `anon`, `authenticated` e `PUBLIC` su ogni oggetto di `app`, `ingest`, `lab`. Il test fallisce se si aggiunge un oggetto senza revoca.

**S1-10 · Gli errori di validazione ripetono l'input e fanno trapelare il canarino**
- **Requisito:** C8 ("log privi di contenuti", stringa `CANARY-PASSO-7Q2`); Contratti "errori senza dati originali".
- **Caso:** FastAPI risponde a un corpo invalido con un 422 il cui `detail[].input` contiene il valore inviato. `str(ValidationError)` di Pydantic include `input_value`. Un `logger.exception` sull'envelope invalido del replay scrive quindi il canarino nei log, e il test C8 "Validazione e riservatezza" fallisce, oppure passa solo se nessuno guarda la risposta.
- **Modifica minima:** `model_config = ConfigDict(hide_input_in_errors=True, extra="forbid")` su tutti i modelli dei contratti. Un gestore di `RequestValidationError` che restituisce problem+json con solo `loc` e `type`. Il logging degli errori del modello senza messaggio dell'eccezione, solo codice e campo.
- **Test:** l'esecuzione dei casi negativi con il canarino in un campo testo non lo trova in nessuna risposta HTTP né nei log di core, ai e worker.

### Contratti e dati

**S1-11 · `receivedOn` dei casi di catalogo non ha una fonte**
- **Requisito:** regole del pianificatore ("nessuna data dall'orologio di sistema"), RF13; Contratti "Input con… receivedOn".
- **Caso:** `extract` richiede `receivedOn`, ma il catalogo non ha un campo per la data. L'implementazione userà `date.today()` e i controlli di finestra delle date cambieranno esito a seconda del giorno in cui si esegue la CI.
- **Modifica minima:** colonna `received_on DATE NOT NULL` in `lab.synthetic_catalog`, con valore 2026-12-10 per A e B (corrisponde a «Pubblicato il 10 dicembre 2026»).
- **Test:** i controlli delle date sono deterministici: con l'orologio di sistema spostato al 2027, A e B producono lo stesso esito.

### Esperienza su iPad

**S1-12 · Su iPad reale la demo locale non è in un contesto sicuro**
- **Requisito:** RN01, demo passo 5 ("distingui Safari reale su iPad da WebKit emulato"), C4 (chiavi di idempotenza generate dal client).
- **Caso:** l'iPad apre `http://192.168.x.x:5173`, che non è un contesto sicuro. `crypto.randomUUID()` non esiste e la generazione della `Idempotency-Key` va in errore al primo «Apri esempio». In più, per raggiungere il portatile i servizi vengono avviati su `0.0.0.0`: se le porte di `passo-ai` e del router interno sono pubblicate, sono raggiungibili da tutta la rete locale.
- **Modifica minima:** in dev si serve il web su HTTPS con certificato locale (mkcert e Vite `server.https`) e un proxy verso il core sulla stessa origine, che evita anche CORS. In alternativa le chiavi si generano con `crypto.getRandomValues`. Nel `compose.yaml` si pubblicano solo web e core, mai ai né le porte interne.
- **Test:** Safari su iPad reale completa C2–C4. `nmap` o `curl` dalla rete locale verso le porte di ai e interne risultano rifiutati. Il rapporto indica il modello di iPad e la versione di iPadOS.

**S1-13 · Dettagli di interfaccia che rompono il flusso su iPad o con VoiceOver**
- **Requisito:** RN01, Guida ("focus sul titolo", «Data da chiarire» distinto da «Nessuna scadenza», "stato espresso a parole"), C2.
- **Casi:**
  - Spostare il focus sul **campo** titolo dentro il gesto «bozza successiva» fa aprire la tastiera virtuale, che copre metà schermo in orizzontale (768 px di altezza), e la pagina scorre.
  - Senza un controllo esplicito, la scadenza UNKNOWN viene resa come campo data vuoto, indistinguibile da NONE.
  - Con il polling ogni 1–2 s, una regione `aria-live` sullo stato viene annunciata da VoiceOver a ogni risposta.
  - Il colore conferme #BCEDDA ha contrasto 1,21:1 sul fondo avorio #F9F8F3 e 1,29:1 con testo bianco (calcolo in §4).
  - Il doppio tocco su un pulsante in Safari iOS può zoomare invece di confermare.
- **Modifica minima:**
  - Il focus va sull'**intestazione** della bozza (`tabindex="-1"`), non sull'input.
  - Per la scadenza, gruppo di radio «Data nota / Data da chiarire / Nessuna scadenza», con la data visibile solo nel primo caso.
  - Si annunciano solo i cambi di stato, deduplicati.
  - #BCEDDA si usa solo come fondo con testo #192442 (11,85:1), più bordo #192442 o icona e parola «Confermata».
  - `touch-action: manipulation` sui pulsanti, e pulsante disabilitato mentre la richiesta è in volo.
- **Test:** controllo a 1024×768 e 768×1024 con VoiceOver: un solo annuncio per cambio di stato, nessuna tastiera aperta passando alla bozza successiva. Test axe: nessuna violazione di contrasto. Il test UI di C2 verifica che il testo «Data da chiarire» sia presente come etichetta.

### Misure

**S1-14 · Le misure di C7 non sono calcolabili come specificate**
- **Requisito:** C7, protocollo Demo "Misura", lab.import_trial.
- **Casi:**
  - Nessuna API collega bozze e import a una prova, quindi il server non può contare le correzioni né verificare che la prova sia chiusa (S1-06d).
  - «Omissioni» e «dati inventati» richiedono un testo atteso per campo, ma l'unico riferimento strutturato è il file di replay. Confrontare il replay con sé stesso dà sempre zero, e nel manuale non c'è nulla con cui confrontare.
  - Se l'iPad si blocca durante una prova, la durata include il tempo a schermo spento.
  - La Guida prevede un testo alternativo del documento con la trascrizione (`.txt`): nella prova manuale permette di copiare e incollare, cosa impossibile con uno screenshot reale. La prova manuale risulta più veloce del vero, oppure diventa inaccessibile se la trascrizione viene tolta.
- **Modifica minima:**
  - `trialId` in `POST /imports` e `POST /drafts`, salvato sulla bozza. Una tabella `ingest.draft_change(draft_id, field, had_value, at)` per contare le correzioni, cioè le modifiche salvate a un campo che aveva già un valore.
  - File `synthetic/A.expected.json` e `B.expected.json`, distinti dal replay, con i valori attesi per campo. Uno scorer deterministico abbina le bozze agli elementi attesi per `kind` e `exercises`/`pages` e calcola conferme corrette, omissioni e dati inventati, sia per l'assistito sia per il manuale.
  - Durata misurata dal client con orologio monotono, più gli intervalli `visibilitychange`: si registrano `duration_active_ms` e `duration_wall_ms`.
  - La trascrizione resta disponibile dietro «Mostra testo del documento». Il suo uso viene registrato in `transcript_opened`, e le prove in cui è stata aperta si analizzano a parte.
- **Test:** due prove (A replay, B manuale) producono righe complete senza testi personali. Lo scorer applicato al replay A con il titolo corretto dà conferme corrette = 1, omissioni = 0, inventati = 0. Una bozza manuale con data errata viene contata come dato inventato o errore di campo. Una prova con blocco schermo di 60 s ha `duration_active_ms` ≈ `duration_wall_ms` − 60.000.

**S1-15 · Nomi in collisione e stato pulito per le prove alternate**
- **Requisito:** C1, C7, Demo passi 2–4, Guida "Profilo A e Profilo B".
- **Caso:**
  - «Caso A», «famiglia fittizia A» e «Profilo A» usano la stessa lettera: nel rapporto «A manuale» è ambiguo.
  - Il Gherkin C7 prevede A manuale e B assistito, la Demo l'ordine inverso: va bene come alternanza, ma servono quattro prove pulite.
  - Il seed crea solo due famiglie. Dopo «A assistito» nella famiglia 1, un «A manuale» nella stessa famiglia trova la fonte esistente e viene escluso come «risultato preesistente».
  - `caseId: "A"` contraddice gli «ID opachi».
- **Modifica minima:**
  - Famiglie `fam-1`/`fam-2` (etichette «Famiglia di prova 1/2»), profili «Profilo A/B» restano solo etichette di interfaccia, casi con ID opachi (es. `case_7f3a`) ed etichetta «Esempio A/B».
  - `make reset-trials HOUSEHOLD=fam-1` cancella prove, bozze, impegni, job e fonti di quella famiglia e lascia intatto il seed. In alternativa, un seed parametrico con N famiglie di prova.
- **Test:** il seed eseguito due volte non produce duplicati (C1). Dopo `reset-trials` la stessa famiglia può eseguire la prova successiva senza esclusione. Il rapporto non contiene la parola «A» senza il prefisso «Esempio» o «Profilo».

---

## 2. Interventi successivi (non bloccano la prima demo)

| ID | Requisito | Caso | Modifica minima | Test atteso |
|---|---|---|---|---|
| L01 | RF13, B18 (Roadmap fase 2) | I replay non hanno `bbox`: i ritagli di evidenza non si possono dimostrare in replay | Aggiungere `bbox` ai replay A e B, misurati sulle PNG, oppure dimostrare B18 solo con chiamate reali autorizzate | Il ritaglio mostra la frase citata per ogni campo EVIDENCE |
| L02 | RF02, Architettura "non scambiare UNKNOWN con NONE" | La issue `MISSING_DUE_DATE` convive con `basis: EVIDENCE` e `due.kind: UNKNOWN`: il nome suggerisce `basis: MISSING` | Rinominare in `DUE_DATE_PENDING`. Costa zero **prima** del congelamento dello snapshot in B03, poi diventa una modifica di contratto | Snapshot e Gherkin aggiornati insieme |
| L03 | RF16 | `DELETE /imports/{id}` su un job READY ha effetto non definito | Rispondere `409 JOB_ALREADY_READY`; su CANCELLED rispondere 200 (idempotente) | Tre casi coperti |
| L04 | C6, RN05 | `GET /catalog/{caseId}/image` serve il file anche se il suo hash è alterato: l'utente vede un'immagine diversa da quella rifiutata | Stesso controllo hash dell'import, con risposta `410 CASE_INTEGRITY_FAILED` | Con un byte alterato, sia l'immagine sia l'import vengono rifiutati |
| L05 | TI07 | `set_config(..., true)` eseguito in autocommit vale solo per quell'istruzione: le query successive vedono zero righe (errore chiuso ma silenzioso, difficile da diagnosticare) | Il repository verifica `current_setting('passo.household_id', true)` all'inizio di ogni unità di lavoro e solleva un'eccezione se manca | Test che apre una sessione in autocommit e ottiene un'eccezione esplicita |
| L06 | RN01 | Banner «Simulazione» e intestazione fissi al 200% di zoom in orizzontale (768 px) lasciano poco spazio verticale | Banner non fisso oltre il 150% di zoom, compatto ma sempre visibile in testa | Screenshot a 200%, 1024×768, senza contenuti tagliati |
| L07 | C1 | La disponibilità di pgmq nell'immagine locale della Supabase CLI non è verificata | Controllarla nella prima mezza giornata. Se manca, usare un'immagine Postgres con pgmq solo per i test, mantenendo le stesse migrazioni | `make migrate` crea la coda su clone pulito |
| L08 | Demo, Misura | Il solo partecipante disponibile (il fondatore) conosce i casi: l'effetto di apprendimento rende i tempi non confrontabili | Dichiarare nel rapporto che i tempi della demo dimostrano il flusso, non l'ipotesi. Le misure vere richiedono partecipanti diversi e casi equivalenti non visti | Il rapporto C7 riporta «non valido come evidenza» |
| L09 | RF12, Roadmap B15–B19 | Upload libero e TC1–TC4 rimossi dallo sprint: RF12 è parziale | Già previsto in Roadmap. Stimare il ripristino (circa 1 giornata) dopo la demo | TC1–TC4 ripristinati con file fittizi |
| L10 | Roadmap fase 6, B23 | Il confronto tra modelli richiede chiamate reali: senza decisione su autorizzazione e tetto di spesa la fase 6 non parte | Decisione prima della fase 6 (era D2 nella 0.2) | — |
| L11 | Playwright vs Safari | WebKit di Playwright non riproduce tastiera virtuale, VoiceOver, zoom di pagina e contesto sicuro di Safari su iPad | Un passaggio manuale su dispositivo reale in ogni demo, con modello e versione di iPadOS nel rapporto | Voce dedicata nel rapporto |

---

## 3. Impatto sulla stima dello sprint

| Voce | Già nelle stime B01–B07? | Lavoro aggiuntivo |
|---|---|---|
| S1-01, S1-02, S1-04, S1-06, S1-07, S1-08, S1-09, S1-11 | Sì: chiariscono cosa costruire in B02, B05, B06 | ~0 (riducono il rischio di rifacimenti) |
| S1-03 annullamento su «manuale» e scadenza del job | In parte | 0,1 |
| S1-05 scenari di guasto e enum unico | In parte | 0,1 |
| S1-10 errori senza input | No | 0,05 |
| S1-12 HTTPS locale e porte | No | 0,1 |
| S1-13 dettagli iPad | In parte | 0,15 |
| S1-14 collegamento prove, file attesi, scorer, tempo attivo | No | 0,3 |
| S1-15 nomi e reset delle prove | No | 0,1 |
| **Totale aggiuntivo** | | **≈ 0,9** |
| Compensazione: rinvio dello scheletro dell'adattatore Anthropic disabilitato (B04) e delle rifiniture grafiche, già indicati nel dossier come primo taglio | | −0,75 |
| **Effetto netto** | | **≈ +0,15 → circa 6 giornate, sempre senza margine** |

Raccomandazione per il controllo a 2,5 giornate: oltre a «migrare un database vuoto e validare i campioni», devono già esistere S1-08 (identità demo), S1-09 (test dei privilegi) e S1-10 (errori senza input). Sono le parti che, aggiunte dopo, costano di più.

---

## 4. Cosa ho verificato e cosa no

**Verificato sul testo del dossier (calcolo o confronto):**
- 15/12/2026 è martedì, 17/12/2026 è giovedì, 10/12/2026 è giovedì: coerenti con le trascrizioni.
- Tutte le citazioni (`quote`) di `A.replay.json` e `B.replay.json` compaiono nei rispettivi `.txt`. Entrambi i replay rispettano le regole di Contratti (EVIDENCE con valore e citazione, INFERENCE con nota, MISSING nullo e senza evidenze, slot unici). Sono JSON validi.
- Totali della Roadmap: 6 + 6,25 + 4,5 + 6,5 + 6 + 6,75 = 36. 36 × 1,15 = 41,4. Con B20, 38 e circa 44 con margine. Corretti.
- Rapporti di contrasto WCAG calcolati sui colori della Guida: #192442 su #F9F8F3 = 14,39:1; bianco su #424BC0 = 7,0:1; #424BC0 su #F9F8F3 = 6,58:1; #192442 su #BCEDDA = 11,85:1; bianco su #BCEDDA = 1,29:1; #BCEDDA su #F9F8F3 = 1,21:1.
- T03b nella Roadmap (pausa 16:50–16:55, 5 minuti di storia, 15 da recuperare) coincide con la proposta 0.2.

**Non verificato (richiede il repository o un dispositivo):** qualsiasi comportamento runtime, inclusi i tempi di C1, la disponibilità di pgmq nella CLI locale (L07), il comportamento di Safari su iPad (S1-12, S1-13, L11) e i messaggi d'errore effettivi della versione di FastAPI/Pydantic che verrà installata (S1-10: il comportamento descritto è quello documentato di Pydantic v2 e FastAPI e va confermato con un test).

**Coerenza con la proposta 0.2.** Lo sprint si discosta dalla 0.2 in tre punti, tutti in meglio:
- Il worker non scrive nel database e consegna il risultato al core.
- Gli import partono da un ID di catalogo invece che da un upload libero.
- La GET di stato non ha effetti collaterali: nella 0.2 la materializzazione avveniva alla prima lettura, ed è giusto averla tolta.

Nessuna voce di questa revisione aggiunge servizi o cambia stack.
