<p align="center">
  <img src="apps/web/public/passo.svg" width="80" height="80" alt="">
</p>

<h1 align="center">Passo</h1>

<p align="center">
  <strong>Da dove comincio? E se mi fermo, da dove riparto?</strong><br>
  Un assistente per organizzare i compiti e studiare un passo alla volta, dagli 11 ai 19 anni.
</p>

<p align="center">
  <a href="#prova-passo-in-locale">Avvio rapido</a> ·
  <a href="#aggiungere-i-propri-compiti">Aggiungere i compiti</a> ·
  <a href="#la-prima-prova-con-gli-esempi-demo">Demo guidata</a> ·
  <a href="#architettura">Architettura</a> ·
  <a href="#documentazione">Documentazione</a>
</p>

## Un pomeriggio con Passo

Sul registro c’è una verifica di fisica per il 15 dicembre. Nella stessa comunicazione ci sono anche gli esercizi 31 e 32. Per quando? Il docente deve ancora dirlo.

Passo separa le due consegne e mostra allo studente cosa può già confermare.

| Materia | Attività | Scadenza | Cosa fare |
| --- | --- | --- | --- |
| Fisica | Verifica sulla dinamica · pp. 125–148 | 15 dicembre | Conferma in agenda |
| Fisica | Esercizi 31 e 32 | Da comunicare | Lascia in bozza |

La data della verifica resta associata solo alla verifica. Lo studente può confrontare le bozze con l’originale, correggerle e decidere cosa entra in agenda.

**E quando cambia il programma?** Se l’allenamento finisce tardi, lo studente può vedere come cambierebbe il piano prima di accettarlo. Se interrompe un esercizio guidato, può riprenderlo dal passaggio raggiunto.

> **Stato del progetto** · Prototipo in sviluppo. La demo locale usa solo dati sintetici e risposte AI preregistrate (*replay*). Si può provare senza chiavi API, servizi cloud o chiamate a pagamento. Usa esclusivamente i materiali di prova.

## Come funziona

| Vista | Domanda dello studente | Cosa offre Passo |
| --- | --- | --- |
| **Agenda** | «Quale data è giusta?» | Confronto tra fonti, segnalazione dei conflitti e conferma delle attività. |
| **Oggi** | «Cosa riesco a fare prima di uscire?» | Un piano modificabile con blocchi di lavoro, pause e impegni fissi. |
| **Studio** | «Mi sono bloccato. Come vado avanti?» | Esercizi a passaggi, indizi, formulario e ripresa della sessione anche senza rete per i contenuti già disponibili. |
| **Materiali** | «Dove lo trovo negli appunti?» | Indizi con riferimento alla fonte. Se manca un riscontro, Passo lo segnala. |

## Prova Passo in locale

Servono Git, Docker con Compose v2 e Make. Dalla radice di un clone esistente puoi partire da `make up`.

```bash
git clone https://github.com/ascatox/Passo.git
cd Passo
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

## Architettura

**Il piano e la progressione dello studio seguono regole deterministiche.** L’AI interviene nell’estrazione delle consegne e nella produzione di indizi. Questo permette di verificare separatamente il comportamento del planner e la qualità delle risposte del modello.

| Componente | Responsabilità |
| --- | --- |
| [Web](apps/web/) | React, TypeScript e Vite. IndexedDB e service worker nella build per la ripresa offline. |
| [Core](services/core/) | FastAPI. Agenda, profili, planner, sessioni, eventi idempotenti e ricerca testuale PostgreSQL sulle fonti. API pubblica `/v1` sulla porta 8000 e API interna per il worker sulla 8001. |
| [Worker](services/worker/) | Elabora i job dalla coda pgmq e gestisce i tentativi successivi senza accedere alle tabelle delle famiglie. |
| [AI](services/ai/) | Servizio FastAPI privato per estrazione, indizi e simulazione dei guasti. |
| [Contratti](packages/contracts/) | Modelli Pydantic, codici di errore e snapshot degli schemi. |
| [Database](db/) | PostgreSQL, migrazioni Alembic, dati iniziali e reset. |
| [Dati sintetici](synthetic/) | Documenti, trascrizioni, risposte registrate e risultati attesi per le valutazioni. |

**Isolamento tra famiglie.** Il core verifica il token di Supabase Auth e controlla a ogni richiesta a quale famiglia appartiene l’utente. La famiglia viene ricavata sul server. Una revoca ha effetto dalla richiesta successiva.

## Test e valutazione

Per i controlli di sviluppo servono anche [uv](https://docs.astral.sh/uv/) e Node.js 22. Per le prove end-to-end avvia prima lo stack con migrazioni e dati di prova.

| Comando | Verifica |
| --- | --- |
| `make check` | Ruff, snapshot dei contratti e tipi TypeScript |
| `make test` | Test Python, [integrazione](tests/integration/) su database effimero `passo_test` e test unitari web |
| `make e2e` | Percorsi utente con Playwright |
| `make eval` | Estrazione e indizi su 20 casi sintetici in replay. Rapporti in `var/eval/` |

Il replay rende ripetibili le prove. Per misurare l’accuratezza di un modello reale segui la [procedura di valutazione con limite di spesa](docs/Valutazione_modello.md). I test di login reale vengono saltati con avviso se Supabase Auth locale non risponde su `127.0.0.1:9999`.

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

- [Protocollo della demo](docs/Demo.md) · [Guida all’interfaccia](design/Guida.md) · [Tutti i documenti di progetto](docs/)
- [Staging su Render e Supabase](docs/Staging_Render.md) · [Configurazione Render](render.yaml) · [Valutazione del modello](docs/Valutazione_modello.md)

<details>
<summary>Rapporti di sviluppo per fase</summary>

1. [Importazione e conferma delle consegne](docs/Rapporto_Sprint_1.md)
2. [Identità, profili e agenda](docs/Rapporto_Fase_2.md)
3. [Pianificazione della giornata](docs/Rapporto_Fase_3.md)
4. [Studio guidato e ripresa offline](docs/Rapporto_Fase_4.md)
5. [Materiali e indizi con fonti](docs/Rapporto_Fase_5.md)
6. [Accessibilità, valutazione e prova generale della demo](docs/Rapporto_Fase_6a.md)

</details>
