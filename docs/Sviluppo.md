# Passo · Guida per chi sviluppa

Avvio in locale, configurazione dell'AI, architettura e test. Per capire che cosa fa Passo e per chi, parti dal
[README](../README.md).

La demo locale usa solo dati sintetici e risposte AI preregistrate (*replay*): non servono chiavi API, servizi cloud o
chiamate a pagamento.

## Prova Passo in locale

Servono Git, Docker con Compose v2 e Make. Dalla radice di un clone esistente puoi partire da `make up`.

```bash
git clone https://github.com/ascatox/passo.git
cd passo
make up
make migrate
make seed
```

Apri [localhost:5173](http://localhost:5173) e accedi con **`profilo-a@passo.test`** e password **`passo-locale-2026`**.

### Aggiungere i propri compiti

Apri **+ Aggiungi** e scegli **Inserisci manualmente**: materia, tipo (compito, verifica scritta, interrogazione,
studio, progetto o ricerca, altro), cosa fare e quando (Domani, Dopodomani, una data, *Data da comunicare* o *Senza
scadenza*). Pagine, esercizi, argomento, durata stimata e note sono in **Altri dettagli**. L'attività entra subito in
**Agenda**, dove si modifica, si duplica o si elimina, e nel piano di **Oggi**. Non servono AI né esempi.
Una verifica genera il ripasso nei giorni prima (un blocco al giorno, due l'ultimo, oppure la durata stimata divisa
sui giorni che restano). Se inserisci due volte la stessa attività, Passo chiede prima di aggiungerla di nuovo.

### Scrivere i compiti in una frase (fornitore AI reale)

Con un fornitore configurato, **Organizza i compiti** interpreta il testo libero (anche copiato dal registro o da
WhatsApp, con abbreviazioni e refusi), mostra il riepilogo «Ho trovato N attività» e salva solo dopo **Conferma e
aggiungi N attività**. Il modello non scrive mai in Agenda da solo: propone, il core risolve le date in Europe/Rome e
lo studente conferma. Senza fornitore il pannello apre direttamente l'inserimento manuale.

Il fornitore si accende **solo sul servizio ai**, con variabili lato server (mai nel browser):

| Variabile | Valore |
| --- | --- |
| `PASSO_AI_MODE` | `LIVE` |
| `PASSO_AI_PROVIDER` | `anthropic` (con `ANTHROPIC_API_KEY`) oppure `openrouter` (con `OPENROUTER_API_KEY`) |
| `PASSO_AI_MODEL` | facoltativo, altrimenti il modello dell'operazione `capture` in `services/ai/src/passo_ai/models.json` |
| `PASSO_AI_BUDGET_EUR` | tetto mensile di spesa; oltre il tetto non parte nessuna chiamata |
| `PASSO_AI_SPEND_LEDGER` o `PASSO_AI_SPEND_DATABASE_URL` | dove registrare la spesa |
| `PASSO_AI_CAPTURE_LIVE` | `1` per abilitare l'interpretazione del testo libero |

Con il fornitore attivo il pannello offre anche **Allega foto o PDF** (diario, lavagna, screenshot del registro,
circolari; fotocamera o file dell'iPad; al massimo 6 per messaggio, PDF fino a 10 pagine e 5 MB) e accetta immagini
incollate. Le foto si riducono nel browser e perdono i metadati (posizione compresa). Il core controlla ogni file dal
contenuto: uno illeggibile viene segnalato senza perdere gli altri. I file vanno al fornitore e **non vengono
conservati**: si salvano solo tipo ed esito. Dove il browser la offre c'è anche **Detta** (servizio vocale del
browser; mai nella demo).

Sul core `PASSO_DEMO=0` toglie gli esempi dal pannello. Il pannello avvisa che il testo va a un servizio esterno.
Le richieste identiche entro 10 minuti non vengono ripetute. Nei log non finiscono né testi né credenziali.
**Prima di inviare testi reali di minori vanno riviste le misure di tutela.**

Per misurare il fornitore su 12 frasi sintetiche nuove (non presenti nel replay): `make eval-capture` controlla che il
replay non le conosca; `PASSO_AI_CAPTURE_LIVE=1 make eval-capture-live` le invia davvero al fornitore (**a pagamento**,
rapporto in `var/eval/`).

### La prima prova con gli esempi (demo)

Nella demo (`PASSO_DEMO=1`, attiva da sola in locale) il pannello mostra anche **Demo: esempi** con le frasi e l'import
guidato dagli esempi sintetici. Fuori dalla demo questi esempi non compaiono.

1. Apri **Aggiungi**, poi **Demo: esempi** › **Esempi guidati da foto**, scegli **Assistita** e apri **Esempio A**.
2. Confronta le due bozze con l’originale. Correggi il titolo della verifica in *Dinamica da ripassare*.
3. Conferma solo la verifica e lascia gli esercizi da chiarire. Termina la prova e apri **Agenda**.
4. Importa di nuovo lo stesso esempio. Controlla che il titolo corretto sia rimasto e che la verifica compaia una volta sola.

Per provare un conflitto, apri **Esempio A bis**. La stessa verifica compare con una data diversa. Per fermare i servizi conservando i dati locali, esegui `make down`.

<details>
<summary>Account di prova, catalogo e avvio dei servizi</summary>

`make seed` è ripetibile. Crea due famiglie separate su Supabase Auth locale. Gli account usano il dominio riservato `passo.test` e la stessa password di prova. Per cambiarla imposta `PASSO_DEMO_PASSWORD` in `.env` e ripeti `make seed`. Le registrazioni sono disattivate.

| Account locale | Famiglia | Profilo |
| --- | --- | --- |
| `profilo-a@passo.test` | Famiglia di prova 1 · `fam-1` | Profilo A |
| `profilo-b@passo.test` | Famiglia di prova 2 · `fam-2` | Profilo B |

Il catalogo contiene Esempio A (`case_7f3a`), A bis (`case_9d4e`, conflitto T09) e B (`case_c21b`, utile per la prova manuale).

Prima di `make migrate` i servizi possono essere avviati, ma `/readyz` del core risponde 503 e il worker attende lo schema. Controlla lo stato con `make ps` e i log con `make logs`.

</details>

## Trascrizione locale

«Ripeti con Passo» (CR-004) può trascrivere la voce con **passo-stt**, un servizio privato che usa Whisper sul
computer che ospita Passo. L'audio resta in memoria, non va a fornitori esterni e nei log finiscono solo conteggi e
tempi. Senza il servizio restano il riascolto e il testo scritto a mano.

### Avvio

```bash
make voce      # come make up, con il servizio stt (profilo Compose «voce»); poi make migrate e make seed
make down      # ferma tutto, stt compreso
```

`make up` da solo non avvia stt e lascia `PASSO_STT_URL` vuota. Al primo avvio il modello `small` (circa 500 MB) si
**scarica da Hugging Face** nel volume `sttmodels`: serve la rete, e l'audio non c'entra. Finché il modello non è
caricato `GET /healthz` risponde con `ready: false`. Per usare una cartella già pronta, in formato CTranslate2:

```bash
PASSO_STT_MODEL_DIR=/percorso/del/modello PASSO_STT_MODEL=/var/passo/model make voce
```

Senza Docker, dalla radice del repository (l'extra `whisper` non si installa con `uv sync --frozen`):

```bash
PASSO_SERVICE_TOKEN=dev-only-service-token-0123456789 uv run --all-packages --extra whisper python -m passo_stt
PASSO_STT_URL=http://127.0.0.1:8200 …   # nell'ambiente del core
```

### Variabili

| Variabile | Servizio | Predefinito | Effetto |
| --- | --- | --- | --- |
| `PASSO_STT_URL` | core | vuota | indirizzo di stt; vuota = niente trascrizione (`make voce` la imposta) |
| `PASSO_STT_LABEL` | core | «questo computer» (anche se vuota) | dove avviene la trascrizione, mostrato prima di registrare |
| `PASSO_STT_MODE` | stt | `LOCAL` | `REPLAY` = testi registrati, solo con `PASSO_ENV` `local` o `test` |
| `PASSO_STT_MODEL` | stt | `small` | nome o cartella del modello Whisper (CTranslate2) |
| `PASSO_STT_THREADS` | stt | `0` | thread del motore; `0` lascia la scelta a CTranslate2 |
| `PASSO_STT_SCENARIO` | stt | nessuno | file JSON dei testi del replay |
| `PASSO_STT_HOST`, `PASSO_STT_PORT` | stt | `127.0.0.1`, `8200` | dove ascolta; non va mai pubblicata |
| `PASSO_SERVICE_TOKEN` | core e stt | obbligatorio | intestazione `X-Passo-Service-Token` |

### Formati e limiti

`audio/webm` (opus), `audio/mp4` (AAC, Safari), `audio/ogg` e `audio/wav`, al massimo 12 MB e 10 minuti per
segmento (con un minuto di margine). Un lavoro alla volta, quattro in attesa, 10 minuti di tempo massimo, attesa
compresa: oltre, `503 STT_UNAVAILABLE`. Audio non leggibile: `422 AUDIO_UNREADABLE`. La trascrizione è fedele
(italiano, nessun suggerimento sul contenuto, filtro della voce contro le invenzioni nel silenzio). Le parole con
probabilità sotto 0,5 arrivano come intervalli «da ricontrollare», senza percentuali. Tempi ed errori misurati su
voce sintetica: [voce-O1](valutazione/voce-O1.md), da rifare con `make voce-misura`.

### Replay e prove

Lo scenario si rilegge a ogni chiamata. Sceglie per impronta SHA-256 dei byte, poi per `X-Passo-Segment-Ord`, poi
`default`; se non trova nulla risponde 503, non inventa testo.

```json
{"segments": [{"text": "Ad Azio vinse Ottaviano.", "uncertain": ["Azio"], "outcome": "OK", "delayMs": 0}],
 "bySha": {}, "default": {"outcome": "UNAVAILABLE"}}
```

Per le prove end-to-end con il motore vero serve un Python con l'extra e un modello sul disco, per esempio:

```bash
uv venv /tmp/sttvenv && uv pip install --python /tmp/sttvenv/bin/python -e packages/contracts -e "services/stt[whisper]"
PASSO_STT_MODE=LOCAL PASSO_STT_MODEL=/percorso/del/modello /tmp/sttvenv/bin/python -m passo_stt
```

Il test facoltativo con il motore vero (`services/stt/tests`) si salta se manca l'extra o `PASSO_STT_MODEL`.

### Un computer separato (passo futuro, non fatto)

Usare un altro computer, per esempio un Mac mini, per la trascrizione **non è oggi un uso previsto**. Prima servono:
autenticazione vera tra i due computer (non il token di sviluppo), cifratura del trasporto (TLS), limiti di
richiesta e dimensione, e la destinazione mostrata a chi registra (`PASSO_STT_LABEL`). Non pubblicare la porta 8200.

### Spegnimento

`make down` ferma anche stt. Per tenere lo stack ma spegnere la trascrizione riavvia con `make up` e
`docker compose --profile voce stop stt`: con `PASSO_STT_URL` vuota restano riascolto e testo a mano.

## Architettura

**Il piano e la progressione dello studio seguono regole deterministiche.** L’AI interviene nell’estrazione delle consegne e nella produzione di indizi. Questo permette di verificare separatamente il comportamento del planner e la qualità delle risposte del modello.

| Componente | Responsabilità |
| --- | --- |
| [Web](../apps/web/) | React, TypeScript e Vite. IndexedDB e service worker nella build per la ripresa offline. |
| [Core](../services/core/) | FastAPI. Agenda, profili, planner, sessioni, eventi idempotenti e ricerca testuale PostgreSQL sulle fonti. API pubblica `/v1` sulla porta 8000 e API interna per il worker sulla 8001. |
| [Worker](../services/worker/) | Elabora i job dalla coda pgmq e gestisce i tentativi successivi senza accedere alle tabelle delle famiglie. |
| [AI](../services/ai/) | Servizio FastAPI privato per estrazione, indizi e simulazione dei guasti. |
| [STT](../services/stt/) | Servizio FastAPI privato di trascrizione locale (Whisper), facoltativo. |
| [Contratti](../packages/contracts/) | Modelli Pydantic, codici di errore e snapshot degli schemi. |
| [Database](../db/) | PostgreSQL, migrazioni Alembic, dati iniziali e reset. |
| [Dati sintetici](../synthetic/) | Documenti, trascrizioni, risposte registrate e risultati attesi per le valutazioni. |

**Isolamento tra famiglie.** Il core verifica il token di Supabase Auth e controlla a ogni richiesta a quale famiglia appartiene l’utente. La famiglia viene ricavata sul server. Una revoca ha effetto dalla richiesta successiva.

## Test e valutazione

Per i controlli di sviluppo servono anche [uv](https://docs.astral.sh/uv/) e Node.js 22. Per le prove end-to-end avvia prima lo stack con migrazioni e dati di prova.

| Comando | Verifica |
| --- | --- |
| `make check` | Ruff, snapshot dei contratti e tipi TypeScript |
| `make test` | Test Python, [integrazione](../tests/integration/) su database effimero `passo_test` e test unitari web |
| `make e2e` | Percorsi utente con Playwright |
| `make eval` | Estrazione e indizi su 20 casi sintetici in replay. Rapporti in `var/eval/` |

Il replay rende ripetibili le prove. Per misurare l’accuratezza di un modello reale segui la [procedura di valutazione con limite di spesa](Valutazione_modello.md). I test di login reale vengono saltati con avviso se Supabase Auth locale non risponde su `127.0.0.1:9999`.

<details>
<summary>Prove su iPad, simulazione dei guasti e manutenzione</summary>

| Comando | Effetto |
| --- | --- |
| `make ipad` | Avvia l’interfaccia in HTTPS sulla rete locale per Safari su iPad. |
| `make ipad-offline` | Prepara la build con service worker per provare la riapertura di Studio senza rete. |
| `make demo-fault FAULT=TIMEOUT CASE=case_7f3a ATTEMPT=1` | Simula un timeout nel replay locale o di test. |
| `make demo-fault-clear` | Rimuove i guasti simulati. |
| `make contracts` | Rigenera gli snapshot, OpenAPI e i codici di errore dopo una modifica intenzionale. |
| `make reset-trials HOUSEHOLD=fam-1` | **Cancella** prove, bozze, impegni, piani e sessioni della famiglia indicata, mantenendo i dati iniziali. |
| `make c1` | **Elimina il volume locale del database** e misura l’avvio da zero. |

</details>

## Documentazione

- [Protocollo della demo](Demo.md) · [Guida all’interfaccia](../design/Guida.md) · [Tutti i documenti di progetto](./)
- [Staging gratuito su Render](Staging_Render_gratuito.md) · [Staging con più servizi](Staging_Render.md) · [Configurazione Render](../render.yaml) · [Valutazione del modello](Valutazione_modello.md)

<details>
<summary>Rapporti di sviluppo per fase</summary>

1. [Importazione e conferma delle consegne](Rapporto_Sprint_1.md)
2. [Identità, profili e agenda](Rapporto_Fase_2.md)
3. [Pianificazione della giornata](Rapporto_Fase_3.md)
4. [Studio guidato e ripresa offline](Rapporto_Fase_4.md)
5. [Materiali e indizi con fonti](Rapporto_Fase_5.md)
6. [Accessibilità, valutazione e prova generale della demo](Rapporto_Fase_6a.md)
7. [Ambiente di prova online e misure con il modello reale](Rapporto_Fase_6b.md)
8. [Uso quotidiano: PIN, formulario, esercizi](Rapporto_Fase_7a.md)
9. [Documenti veri con consenso](Rapporto_Fase_7b.md)
10. [Compiti in linguaggio naturale](Rapporto_CR-001.md) e [avanzamento del piano UX](UX_progress.md)
11. [Tutor adattivo, I7: competenze e obiettivo](Rapporto_CR-003_I7.md)
12. [Tutor adattivo, I8: tentativi, aiuti e strumenti](Rapporto_CR-003_I8.md)
13. [Tutor adattivo, I9: regole e prova iniziale](Rapporto_CR-003_I9.md)
14. [Tutor adattivo, I10: allenamento 3–8–4 in Oggi](Rapporto_CR-003_I10.md)

</details>
