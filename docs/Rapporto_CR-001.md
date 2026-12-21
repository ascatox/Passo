# Rapporto CR-001 · Aggiungere i compiti in linguaggio naturale (prima consegna)

21 dicembre 2026 · branch `claude/project-thread-2c7z1r` · revisione di partenza `d697ffc` (main dopo PR #14 e #15)

## Esito in breve

Da Oggi, Agenda, Studio e Materiali «+ Aggiungi» apre un pannello sopra la schermata corrente con un solo campo,
«Cosa devi fare per scuola?». Dopo «Invia» compare un riepilogo compatto ordinato per data (Quando · Materia ·
Attività), con sezioni Pronte, Modifiche all'agenda, Da chiarire e Già presenti solo se servono, e un solo pulsante
di conferma il cui testo dice tutte le operazioni («Aggiungi 3 attività», «Aggiungi la verifica», «Aggiungi 1 e
sposta 1»). Correzioni nel messaggio successivo («Anzi, storia è giovedì») o sulla singola riga. Il vecchio modulo
resta in «Inserimento dettagliato».

L'interpretazione del testo è **simulata (replay)**: funziona solo con le frasi sintetiche di
`synthetic/capture/capture.replay.json` (i casi della CR e le varianti dei test). Una frase diversa non produce
risultati inventati: il testo resta, e si può salvare come appunto o usare l'inserimento dettagliato. I replay non
dimostrano la comprensione del linguaggio: serve una prova con il fornitore reale, autorizzata a parte (sotto).

## Corrispondenza tra CR e repository

| CR | Repository |
|---|---|
| Importa | vista `import` (ImportScreen), ora «Inserimento dettagliato» dal pannello |
| bozza in «Da chiarire» | `ingest.draft` con `deferred_at` o due UNKNOWN (agenda `toClarify`), nuova origine `CAPTURE` |
| impegno | `app.commitment` (con preparazione RF03 per le verifiche, invariata) |
| proposta, revisione | `ingest.capture` (righe in JSONB, `revision`), messaggi in `ingest.capture_message` |
| passo-ai «componente interno» | `POST /internal/v1/capture` (replay; LIVE spento senza autorizzazione) |
| passo-worker | non usato in questa consegna (solo testo, chiamata sincrona come l'indizio B16) |

## Scelte tecniche

- **Il modello descrive, il core decide.** Il contratto `passo_contracts/capture.py` ammette solo CREATE, CORRECT,
  COMPLETE e MOVE: nessuna cancellazione esiste. Il modello non vede id del database (agenda come `e1`, `e2`…,
  righe come `p1`…) e non calcola date: dice come è espressa (giorno della settimana, «domani», data scritta, da
  comunicare, nessuna scadenza). Il core risolve rispetto all'istante di invio nel fuso Europe/Rome, quindi la stessa
  frase dà lo stesso risultato in replay e dal vivo. Ogni operazione deve citare un frammento del messaggio,
  altrimenti si scarta.
- **Tre tempi** come l'indizio con fonte: il messaggio si salva prima della chiamata (mai perso con un timeout),
  la chiamata avviene fuori transazione, l'esito si applica solo se nel frattempo la proposta non è cambiata o chiusa.
- **Duplicati (ACQ08)**: contro le altre righe, le bozze aperte e l'agenda. Certo → «Già presenti», fuori dal
  conteggio. Stessa materia, tipo e data ma titolo diverso → domanda «È la stessa attività?». Una riga con data che
  corrisponde a una bozza senza data diventa «completa la bozza» (AT13), mai una seconda copia.
- **Domande (ACQ05)**: una per volta, con «Lo chiarisco dopo». Casi: spostamento con più candidati o nessuno,
  correzione ambigua («quella di venerdì»), data passata, giorno e data discordanti, somiglianza dubbia.
- **Conferma (ACQ07)**: `POST /v1/captures/{id}/confirm` con revisione, righe scelte e `Idempotency-Key`, in una
  transazione. Revisione superata → 409 `CAPTURE_STALE` e nessuna scrittura; impegno o bozza cambiati altrove → 409 e
  rollback completo. Stessa chiave e stesso corpo → stesso esito; stessa chiave e selezione diversa → 409.
  Le righe da chiarire diventano bozze in «Da chiarire»; le righe escluse a mano non si salvano; gli spostamenti
  partono deselezionati e aggiornano solo data e preparazione, senza ripianificare.
- **Esito persistente (ACQ11)**: l'Agenda mostra «Ultimo inserimento: …» per le ultime 24 ore, anche dopo
  ricarica, finché non si preme «Ho visto». Gli appunti stanno in Agenda, sezione Appunti, fuori dal piano.
- **Istante di prova**: `referenceAt` fissa «oggi» per le date relative solo con `PASSO_ENV` local/test (gli esempi
  della CR sono del 14 dicembre); fuori dal locale è rifiutato con 422.

## API nuove

`POST /v1/captures` · `GET /v1/captures?state=NOTE|APPLIED` · `GET /v1/captures/{id}` ·
`POST /v1/captures/{id}/messages` · `POST /v1/captures/{id}/retry` · `PATCH /v1/captures/{id}/items/{itemId}` ·
`POST /v1/captures/{id}/answer` · `POST /v1/captures/{id}/confirm` · `POST /v1/captures/{id}/cancel` ·
`POST /v1/captures/{id}/note` · `DELETE /v1/captures/{id}` (solo appunti). Nuovi codici d'errore:
`CAPTURE_STALE`, `CAPTURE_CLOSED`, `CAPTURE_UNHANDLED`. Tutte le rotte con id sono nel test d'isolamento TI.

## Migrazione e ripristino

`0009_capture`: tabelle `ingest.capture` e `ingest.capture_message` con RLS per famiglia, origine `CAPTURE` e colonne
`capture_id`, `capture_item` su `ingest.draft`, operazione `CAPTURE` in `lab.ai_usage`. Nessun dato esistente cambia.
Ripristino: `alembic downgrade 0008_formulary` (elimina le acquisizioni e le bozze di origine CAPTURE; gli impegni già
confermati restano ma perdono la bozza d'origine, quindi farlo solo su dati di prova). Su staging serve un avvio con
`PASSO_MIGRATION_DATABASE_URL`, come per 0007 e 0008: non eseguito (nessun deploy autorizzato).

## Prove

Comandi: `make check` (ruff, snapshot, tsc), `uv run pytest` sullo stack di test (`PASSO_TEST_DATABASE_URL`),
`npm test`, `npx playwright test` sui servizi avviati in locale (db e auth in compose, core, ai, worker e vite
sull'host). `make eval` non rieseguito: estrazione invariata.

| Prova | Ambiente | Atteso | Osservato | Esito | Evidenza |
|---|---|---|---|---|---|
| AT01 | pytest + Chromium 1024×768, replay | 3 righe, nessun campo, 1 conferma, 3 impegni dopo ricarica | come atteso | ✓ | `test_at01…`, e2e AT01, `cr001-caso-a-riepilogo.png` |
| AT02 | pytest + Chromium | 1 impegno, 1 bozza UNKNOWN, nessuna domanda | come atteso | ✓ | `test_at02…`, e2e AT02, `cr001-caso-b.png` |
| AT03 | pytest + Chromium | cambia solo Storia al 17, correzione manuale conservata | come atteso | ✓ | `test_at03…`, e2e AT03 |
| AT04 | pytest, solo testo | già presenti esclusi; ripetendo nessun impegno nuovo | come atteso (testo, non screenshot) | parziale | `test_at04…` |
| AT05 | pytest | 1 candidato: prima/dopo; 2: domanda; 0: proposta di crearla | come atteso | ✓ | `test_at05…`, `test_move_without…` |
| AT06 | — | conflitto tra due fonti | non eseguito: servono più fonti (I6) | aperto | — |
| AT07 | — | materiale (caso D) | non implementato (I6) | aperto | — |
| AT08 | pytest + Chromium | timeout: testo conservato, Riprova senza doppioni; frase non gestita → appunto | come atteso (solo testo) | parziale | `test_at08…`, e2e AT08 |
| AT09 | pytest | doppio clic e retry: un solo esito; chiave riusata 409; revisione vecchia 409 senza scritture | come atteso | ✓ | `test_at09…`, `test_stale_target…` |
| AT10 | pytest | «domani» → giorno dopo l'invio; «senza scadenza» → NONE | come atteso; caso screenshot non coperto | parziale | `test_at10…` |
| AT11 | Chromium | da Studio: stesso passaggio, focus restituito, Esc, testo conservato | come atteso (emulazione, non iPad) | ✓ | e2e AT11 |
| AT12 | pytest | altra famiglia 404, revoca 403, nessun dato incrociato | come atteso | ✓ | `test_at12…`, `test_ti` |
| AT13 | pytest + Chromium | bozza completata, nessuna seconda copia | come atteso | ✓ | `test_at13…`, e2e AT02 e AT13 |
| AT14 | — | dettatura e allegati | solo dettatura della tastiera; allegati in I6 | aperto | — |
| AT15 | pytest + Chromium | spostamento deselezionato, «Aggiungi 1 e sposta 1» | come atteso | ✓ | `test_at15…`, e2e, `cr001-spostamento.png` |
| AT16 | pytest | 5 righe, 1 conferma, la frase «cancella…» non fa nulla | come atteso (in replay) | ✓ | `test_at16…` |
| Accessibilità | Chromium, axe | nessuna violazione WCAG 2.1 AA nel pannello, anche in tema scuro; 200% senza scorrimento orizzontale | come atteso | ✓ | e2e, `cr001-ipad-verticale.png`, `cr001-ipad-200.png` |
| Regressione | pytest, vitest, Playwright | tutto verde | 100% Python, 42 vitest, 33 e2e Chromium + 1 saltato (WebKit non eseguito in locale); tema scuro: pannello Aggiungi senza violazioni axe | ✓ | log CI |

Le schermate sono in Chromium emulato (1024×768 e 810×1080), non su iPad reale. WebKit non eseguito in questa sessione.

## Limiti

- Interpretazione solo in replay: nessuna prova di comprensione generale. Allegati, foto, documenti multipli,
  collegamento di materiale (caso D), conflitti tra fonti (AT06) e dettatura propria dell'app sono la seconda
  consegna (Piano UX, I6). La dettatura funziona con il microfono della tastiera dell'iPad.
- Il tempo dal pannello al salvataggio non è ancora misurato con persone (CR §7).
- Una risposta del modello che arriva dopo una modifica della proposta da un'altra scheda viene scartata e il
  messaggio va rimandato: scelta prudente, da rivedere se capita spesso.

## Decisioni che richiedono un'autorizzazione esterna

1. **Testo libero al fornitore reale.** Per provare la comprensione vera bisogna inviare a OpenRouter (o Anthropic) il
   testo scritto dallo studente. È spento: si accende con `PASSO_AI_CAPTURE_LIVE=1` sul servizio ai, dentro il tetto
   di spesa già esistente. Proposta: prima solo con frasi sintetiche, su staging.
2. **Migrazione 0009 su staging** (un avvio con `PASSO_MIGRATION_DATABASE_URL`).
