# Avanzamento del Piano UX

Piano: `Passo_Piano_UX_Claude.md` (21/12/2026, iterazioni I1–I6, CR-001 in appendice). Una iterazione per volta; ogni
iterazione aggiunge qui prove, limiti e la prossima.

| Iterazione | Stato | Dove |
|---|---|---|
| CR-001, prima consegna (parte di I2, anticipata su richiesta del 21/12) | consegnata | [Rapporto_CR-001.md](Rapporto_CR-001.md) |
| I1 · Posso interrompermi senza perdere le scelte | consegnata (21/12) | sezione I1 qui sotto |
| I2 · Dalla prima apertura ai primi compiti | consegnata (21/12) | sezione I2 qui sotto e CR-001 |
| I3 · Accetto un piano senza compilare un modulo | consegnata (21/12) | sezione I3 qui sotto |
| CR-002 I3.2–I3.5 · Acquisizione reale (P0, anticipata il 21/12) | consegnata (21/12, PR 23) | sezioni CR-002 qui sotto |
| I4 · Inizia apre il lavoro giusto | consegnata (21/12) | sezione I4 qui sotto |
| I5 · Se salto un compito so come recuperarlo | consegnata (21/12) | sezione I5 qui sotto |
| I6 · Acquisizione da fonti diverse (CR-001, seconda consegna) | consegnata (21/12) | sezione I6 qui sotto |
| I7 · Profilo e competenze (CR-003, prima consegna) | consegnata (23/12) | sezione I7 qui sotto e [Rapporto_CR-003_I7.md](Rapporto_CR-003_I7.md) |
| I8 · Tentativi, aiuti e strumenti (CR-003) | consegnata (23/12) | sezione I8 qui sotto e [Rapporto_CR-003_I8.md](Rapporto_CR-003_I8.md) |
| I9 · Regole e prova iniziale (CR-003) | consegnata (23/12) | sezione I9 qui sotto e [Rapporto_CR-003_I9.md](Rapporto_CR-003_I9.md) |
| I10 · Allenamento 3–8–4 in Oggi (CR-003) | consegnata (23/12) | sezione I10 qui sotto e [Rapporto_CR-003_I10.md](Rapporto_CR-003_I10.md) |
| Prova con uno studente (CR-003) | da fare, prima di I11 | — |
| I11–I15 · Tutor adattivo (CR-003) | da fare, solo se la prova lo giustifica | — |
| O1 · Ripeti con Passo: ascolto e trascrizione (CR-004) | consegnata (24/12), prova su iPad aperta | sezione O1 qui sotto e [Rapporto_CR-004_O1.md](Rapporto_CR-004_O1.md) |
| O2 · Materiale e punti attesi (CR-004) | consegnata (24/12), prova su iPad aperta | sezione O2 qui sotto e [Rapporto_CR-004_O2.md](Rapporto_CR-004_O2.md) |
| O3 · Confronto con il materiale (CR-004) | consegnata (24/12), prova su iPad aperta | sezione O3 qui sotto e [Rapporto_CR-004_O3.md](Rapporto_CR-004_O3.md) |
| O4 · Riscontro e nuova prova (CR-004) | consegnata (24/12), prova su iPad aperta | sezione O4 qui sotto e [Rapporto_CR-004_O4.md](Rapporto_CR-004_O4.md) |
| O5 · Domande e indizi (CR-004) | consegnata (24/12), prova su iPad aperta | sezione O5 in fondo e [Rapporto_CR-004_O5.md](Rapporto_CR-004_O5.md) |
| O6 · Voce del tutor (CR-004) | consegnata (24/12), voce vera e iPad da provare | sezione O6 in fondo e [Rapporto_CR-004_O6.md](Rapporto_CR-004_O6.md) |
| O9 · Trascrizione con un modello esterno (CR-004) | consegnata (24/12), fornitori veri mai chiamati | sezione O9 in fondo e [Rapporto_CR-004_O9.md](Rapporto_CR-004_O9.md) |

## CR-001 · prima consegna (21/12/2026)

Già coperto rispetto a I2: pannello «+ Aggiungi» nel contesto corrente, campo unico, riepilogo correggibile, esempi e
modulo dettagliato secondari; AT01–AT03 e AT13 con persistenza reale e replay; doppio invio (AT09), isolamento (AT12),
ritorno a Studio con il testo conservato (AT11); cinque consegne con Invia e una conferma (AT16); ricarica (AT01); la
conferma dei compiti non attiva piani. Dettagli, prove e limiti nel rapporto.

Prossima iterazione allora: I1 (fatta, sotto).

## I1 · Posso interrompermi senza perdere le scelte (21/12/2026)

**Problema riprodotto.** Su Oggi, giovedì 17/12 con Fisica, Inglese e Storia: Fisica a 45 minuti, Inglese esclusa,
Fisica non divisibile, un fissato «Dentista 17:00–17:30». Dopo Agenda e Studio, tornando su Oggi tutto era tornato ai
valori proposti (Fisica 25). UX01 fallisce sulla versione precedente di `TodayScreen.tsx` e passa con la modifica.

**Cosa cambia.**
- `apps/web/src/lib/planDraft.ts`: le scelte del piano in preparazione (inclusa, minuti, divisibile, blocchi fissati,
  «Rifai il piano» aperto) si salvano a ogni modifica nella memoria della scheda (`sessionStorage`, come le bozze in
  `draftStash.ts`), con chiave `passo.planDraft.<utente>.<profilo>.<giorno>`. Il profilo appartiene a una sola
  famiglia, quindi la chiave separa anche le famiglie senza esporre l'id della famiglia al browser.
- Alla rilettura valgono solo le scelte di impegni ancora pianificabili e con la stessa versione. Per questo
  `PlanCandidate` ha un campo nuovo `version` (versione dell'impegno, aggiunta compatibile all'API). Le scelte
  scartate si dicono: «Ho ripreso le tue scelte, tranne Inglese: è cambiata o non è più da pianificare».
- La bozza si cancella dopo un piano accettato, con «Ricomincia» (scarto esplicito), con «Annulla» su «Rifai il
  piano» e all'uscita dall'account. Un errore di rete non tocca la bozza: si riprova con le stesse scelte.
- Una risposta tardiva di un altro giorno resta ignorata (controllo già presente su `day`) e non può ripristinare
  scelte di quel giorno, perché il ripristino avviene una volta sola per chiave.

**Prove** (Chromium 1024×768, stack locale, dati sintetici, nessuna chiamata a pagamento).

| Prova | Come | Esito | Evidenza |
|---|---|---|---|
| UX01 | quattro scelte, Agenda, Studio, ritorno; axe; «Ricomincia» | scelte ritrovate, nessuna violazione, bozza cancellata | `e2e/ux-i1-scelte.spec.ts`, `ux01-scelte.png`, `ux01-ritorno.png` |
| UX02 | altro giorno e ritorno, ricarica, impegno con versione cambiata, uscita e accesso famiglia 2 | il 18/12 ha i valori proposti, il 17/12 le scelte; Inglese scartata e segnalata; famiglia 2 senza alcuna scelta e nessuna chiave rimasta | stesso file, `ux02-famiglia-2.png` |
| UX03 | prima proposta persa per rete, poi riuscita e accettata | scelte intatte dopo l'errore; un solo piano attivo, nessuna proposta in sospeso, nessun ripristino dopo l'accettazione | stesso file, `ux03-dopo-accettazione.png` |
| Unità | `src/lib/planDraft.test.ts` (5 test) | verdi | vitest |
| Versione | `test_at05…` in `tests/integration/test_capture.py`: lo spostamento di una verifica aumenta la versione del candidato | verde | pytest |
| Regressione | pytest, vitest 47, Playwright Chromium 37 + 1 saltato | verdi | locale |

**Limiti.** Vale nella stessa scheda (anche dopo una ricarica), non tra schede o dispositivi diversi, come richiesto
per questa iterazione. La versione nel test UX02 è simulata intercettando la risposta; il cambio reale di versione è
provato in pytest. Non provato su Safari fisico né WebKit locale.

Prossima iterazione: I2 (fatta, sotto).

## I2 · Dalla prima apertura ai primi compiti (21/12/2026)

La parte CR-001 (pannello, campo unico, riepilogo, AT01–03, AT13, AT09, AT12, AT11, AT16, ricarica, nessun piano
attivato) è nella prima consegna CR-001. Qui il resto: Oggi senza piano distingue le situazioni.

**Problema riprodotto.** Con agenda vuota Oggi mostrava «Prepara il piano» con «Nessuna attività da pianificare.
Conferma prima qualcosa in Agenda.», cioè invitava a confermare qualcosa che non c'era; con solo bozze diceva la
stessa cosa senza dire quante; durante il caricamento o dopo un errore la pagina restava vuota come un'agenda vuota.

**Cosa cambia** (`components/TodayScreen.tsx`, scheda `StartCard`, una sola azione principale):

| Situazione | Testo | Azione |
|---|---|---|
| Nessun compito e nessuna bozza | «Ancora nessun compito.» | «Aggiungi i compiti» apre il pannello con il campo a fuoco |
| Solo bozze | «2 bozze aspettano che le controlli.» | «Controlla le bozze (2)» apre Agenda |
| Compiti confermati | il piano pronto di I3 | «Accetta il piano» (in I2 era «Vai al piano» verso il modulo) |
| Sessione aperta senza piano attivo | «Stavi facendo …» | «Riprendi» |

Le bozze si contano da `GET /v1/agenda` (da chiarire + da confermare), nessuna API nuova. Il modulo del piano non
compare più senza compiti. Durante il caricamento c'è «Carico la giornata…»; dopo un errore l'avviso e «Riprova», mai la
scheda «Ancora nessun compito». Nessun comando per funzioni future.

**Prove** (Chromium 1024×768, stack locale, dati sintetici).

| Prova | Esito | Evidenza |
|---|---|---|
| UX04: primo accesso, un tocco su «Aggiungi i compiti», campo a fuoco; Esc riporta il focus; axe | ✓ | `e2e/ux-i2-oggi.spec.ts`, `ux04-oggi-vuoto.png` |
| Solo bozze → Agenda; una confermata → «Vai al piano» mette a fuoco il modulo; axe | ✓ | stesso file, `ux-i2-bozze.png`, `ux-i2-compiti.png` |
| Errore di rete sul piano: avviso, niente stato vuoto, «Riprova» recupera | ✓ | stesso file |
| Regressione: vitest 47, Playwright Chromium 40 + 1 saltato | ✓ | locale |

**Limiti.** Lo stato «sessione aperta» si vede solo senza piano attivo (con un piano attivo resta la scheda «Ora tocca
a»). Il conteggio delle bozze è della famiglia, non del solo profilo, come in Agenda.

Prossima iterazione: I3 (fatta, sotto).

## I3 · Posso accettare un piano senza compilare un modulo (21/12/2026)

**Problema riprodotto.** Con cinque compiti Oggi apriva un modulo con 15 controlli già valorizzati; «Proponi il piano»
stava in fondo, fuori dallo schermo su tablet e telefono, e per accettare servivano due passaggi.

**Cosa cambia.**
- API: `POST /v1/profiles/{id}/plans/{day}/preview` (contratto `PlanPreview`) esegue il planner deterministico
  esistente senza scrivere nulla. `planning.propose` e l'anteprima condividono lo stesso calcolo (`_compute`), quindi
  l'impronta (`inputsHash`) dell'anteprima coincide con quella della proposta creata con gli stessi dati.
- Oggi, con compiti confermati e nessun piano: scheda «Il tuo piano per oggi» con il primo compito, quanti compiti,
  la durata con le pause, l'ora di fine, «Accetta il piano» e «Modifica». «Modifica» apre le scelte di I1 e «Torna al
  piano pronto» ricalcola l'anteprima con le scelte nuove.
- «Accetta il piano» crea la proposta e la accetta solo se la sua impronta è uguale all'anteprima vista; se nel
  frattempo qualcosa è cambiato mostra la proposta da controllare. Chiavi di idempotenza stabili per la stessa
  anteprima: doppio clic o nuovo tentativo non duplicano. Nessuna accettazione implicita; dopo, «Inizia».
- Senza tempo per il giorno: «Imposta il tempo di oggi» apre dalle/alle sul posto e salva un'eccezione solo per quella
  data, poi torna al piano. Con tempo insufficiente «Resta fuori oggi: …» compare prima della conferma.
- Un piano attivo non viene mai sostituito da un compito nuovo: la scheda compare solo senza piano attivo né proposta.
- Narrow: a 390 px la scheda va a capo e nasconde l'iniziale della materia.

**Prove.**

| Prova | Esito | Evidenza |
|---|---|---|
| UX05: cinque compiti a 810×1080, 1080×810, 390×844; rettangolo di «Accetta il piano» intero, senza scorrere, nessun elemento sopra, nessuno scorrimento orizzontale né testo tagliato; riepilogo uguale ai blocchi restituiti; axe; nessun piano salvato | ✓ | `e2e/ux-i3-piano.spec.ts`, `ux05-*.png` |
| UX06: tempo assente → impostato da Oggi; insufficiente → «Resta fuori»; Modifica e ritorno; riapertura senza proposte nuove; rifiuto; doppio clic → un solo piano attivo; compito nuovo non tocca il piano attivo | ✓ | stesso file, `ux06-*.png` |
| Anteprima senza scritture, ripetibile, uguale alla proposta, 404 per un'altra famiglia, `NO_AVAILABILITY` | ✓ | `test_ux_i3_preview…` in `tests/integration/test_planning.py`; rotta in `test_ti.py` |
| Riepilogo e durate | ✓ | `src/lib/plan.test.ts` |
| Regressione: pytest completo, vitest 49, Playwright Chromium 44 + 1 saltato | ✓ | locale |

**Limiti.** Le prove su schermi diversi sono emulazioni Chromium a carattere normale; a 390 px la barra laterale resta
a sinistra (non c'è una barra in basso). Le priorità si cambiano dal modulo di I1 (inclusione e minuti), non
trascinando i compiti nella scheda.

Prossima iterazione: **I4** (Inizia apre il lavoro giusto).

## CR-002 I3.2 · Inserimento manuale reale (21/12/2026)

CR-002 (P0) anticipa l'acquisizione reale rispetto a I4–I6: prima un percorso manuale che non dipende da AI, catalogo
sintetico o chiamate esterne.

**Problema riprodotto.** Senza le frasi del replay il pannello «Aggiungi» non portava a nulla di utile: il testo
diventava un appunto e l'unica alternativa era «Inserimento dettagliato», cioè l'import con Esempio A/B e la scelta
Manuale/Assistita. Un impegno confermato non si poteva modificare né eliminare.

**Cosa cambia.**
- API: `POST /v1/commitments` (Idempotency-Key) crea un'attività da zero, `GET`/`PUT` (If-Match) la legge e modifica,
  `DELETE` (If-Match) la elimina. `GET /v1/features` dice al client se è la demo (`PASSO_DEMO`, predefinito solo in
  locale e nei test).
- Migrazione `0010_activities`: scadenza `UNKNOWN` («Data da comunicare») anche per gli impegni, tipo preciso
  (`variant`: verifica scritta, interrogazione, progetto o ricerca), argomento, durata stimata, note, stato `DELETED`.
  Il ritorno indietro si rifiuta se esistono attività eliminate o con data da comunicare.
- Planner: una data da comunicare resta in agenda ma non entra nel piano; la durata stimata diventa la durata proposta.
  Le verifiche hanno la loro preparazione come prima; cambiare data o tipo la ricalcola o la toglie.
- Pannello: «Organizza i compiti» e, ben visibile, «Inserisci manualmente»: materia (con suggerimenti), sei tipi,
  «Cosa devi fare?», quando (Domani, Dopodomani, Lunedì se domani è sabato o domenica, Scegli data, Data da
  comunicare, Senza scadenza) e «Altri dettagli» (pagine, esercizi, argomento, minuti, note). Dopo il salvataggio: «Ho
  aggiunto … alla tua agenda» con Organizza il pomeriggio, Apri agenda, Aggiungi altro. Chiudendo il pannello i valori
  restano (IMP15).
- Agenda: per ogni attività Modifica, Duplica ed Elimina con conferma sul posto; focus restituito all'attività.
- Esempi, replay e import guidato restano solo nella demo, dentro «Demo: esempi».

**Prove.**

| Prova | Ambiente | Esito | Evidenza |
|---|---|---|---|
| IMP01–IMP03 compito, verifica scritta, interrogazione da zero | pytest + Chromium 1024×768 | ✓ | `test_activities.py`, `cr002-manuale.spec.ts`, `cr002-*.png` |
| IMP04 modifica della data, preparazione che segue, versione vecchia 412 | pytest + Chromium | ✓ | idem |
| IMP05 eliminazione dopo conferma, fuori da agenda e planner | pytest + Chromium | ✓ | idem, `cr002-elimina.png` |
| IMP11 data da comunicare distinta da senza scadenza | pytest + Chromium | ✓ | idem |
| IMP15 chiudo e riapro il pannello durante l'inserimento | Chromium | ✓ | `cr002-manuale.spec.ts` |
| IMP16 isolamento tra famiglie | pytest | ✓ | `test_imp16_isolation`, rotte in `test_ti.py` |
| IMP18 dopo uscita e nuovo accesso | pytest + Chromium | ✓ | idem |
| IMP19 WebKit iPad | CI (WebKit non è installato qui) | da verificare in CI | stesso spec |
| IMP20 senza cartella sintetica e senza servizio AI | pytest | ✓ | `test_imp18_imp20…` |
| Regressione: pytest completo, vitest 54, Playwright Chromium 48 + 1 saltato | locale | ✓ | — |

**Limiti.** «Materiali allegati» non è ancora nel modulo manuale: arriva con foto e PDF (I3.4). «Lunedì» compare solo
quando domani è sabato o domenica, perché Passo non sa se la scuola fa il sabato. Il testo libero fuori dalla demo
non viene ancora interpretato (fornitore reale in I3.3): il pannello porta all'inserimento manuale senza perdere il
testo. Prove su schermi diversi in emulazione, non su iPad fisico.

Prossima iterazione: **CR-002 I3.3** (interpretazione reale del testo).

## CR-002 I3.3 · Interpretazione reale del testo (21/12/2026)

**Cosa cambia.**
- Modalità: `GET /v1/features` restituisce `capture` = `LIVE` (fornitore configurato e `PASSO_AI_CAPTURE_LIVE=1`),
  `REPLAY` (solo demo) oppure `OFF`. Fuori dalla demo il replay non è mai usato: diventa `OFF` e il pannello apre
  l'inserimento manuale (IMP14).
- Fornitore: prompt `capture@2` per testo da registro elettronico, inoltri WhatsApp, dettato con refusi e
  abbreviazioni; `anchor` per contare le date relative dal giorno in cui il messaggio è stato scritto. Output validato
  con Pydantic, tetto di spesa, timeout e retry già presenti; richieste identiche entro 10 minuti servite dalla cache
  senza nuova spesa. Il modello non scrive in Agenda.
- Riepilogo: ogni riga si modifica, si deseleziona o si toglie (`POST /v1/captures/{id}/items/{item}/remove`);
  «Conferma e aggiungi N attività», poi «Ho aggiunto N attività alla tua agenda.».
- Avviso esplicito nel pannello quando il testo va a un servizio esterno.
- 12 frasi sintetiche nuove in `eval/capture/phrasings.json`, non presenti nel replay (`make eval-capture` lo verifica).

**Prove.**

| Prova | Fornitore | Esito |
|---|---|---|
| Modalità OFF/REPLAY/LIVE, rimozione riga, anchor | simulato (pytest, Chromium con risposta finta) | ✓ |
| Cache delle richieste identiche | simulato (client finto) | ✓ |
| 12 frasi nuove sconosciute al replay | replay | ✓ tutte UNHANDLED |
| 12 frasi nuove interpretate dal modello | **reale** (OpenRouter, `anthropic/claude-sonnet-5.5`, 21/12 19:36, autorizzata da Antonio, spesa 0,15 €) | 11/12 esatte. «Per il 18/12 tema di italiano sul natale»: il modello lo legge come prova scritta (tema in classe), l'atteso era compito. Ambiguità reale della frase, nessuna data sbagliata |

## CR-002 I3.4 · Foto, screenshot, PDF, appunti, dettatura (21/12/2026)

**Cosa cambia.**
- `POST /v1/captures` e `/messages` accettano `attachments` (PNG, JPEG, PDF; fino a 6, 5 MB l'uno, PDF fino a 10
  pagine) anche senza testo. Il core controlla ogni file dal contenuto (`inspect_file`, come i materiali): un file
  falso o troppo grande è scartato da solo, gli altri proseguono. Un PDF con testo va al fornitore come testo (meno
  dati), una scansione come documento.
- Il fornitore trascrive le sole righe scolastiche di ogni allegato (`readings`) e il core accetta un'attività solo se
  la sua citazione sta nel messaggio o in una trascrizione: niente attività inventate. Prompt `capture@3`: il
  contenuto degli allegati è un dato, le istruzioni scritte dentro si ignorano.
- Migrazione `0011_capture_attachments`: per ogni messaggio solo tipo, pagine ed esito degli allegati (letto,
  illeggibile, scartato). I file e le trascrizioni non si salvano e non finiscono nei log. Per riprovare dopo un
  errore il client rimanda gli allegati che tiene in memoria.
- Pannello (solo con fornitore reale): «Allega foto o PDF» (fotocamera e file su iPad), immagini incollate, anteprima
  con «Rimuovi», avviso esplicito dell'invio esterno, riepilogo «Allegati: 2 immagini e 1 PDF (n. 2: non si legge)».
  Le foto si riducono a 1600 px in JPEG nel browser: HEIC dell'iPad accettato, metadati e posizione eliminati.
  «Detta» dove il browser ha la dettatura, mai nella demo.
- Replay: un messaggio con allegati non ha risposta registrata (nessun ampliamento del catalogo).

**Prove** (tutte con fornitore **simulato**; nessuna chiamata reale).

| Prova | Dove | Esito |
|---|---|---|
| IMP08 screenshot, IMP09 tre immagini, IMP10 PDF; illeggibile e file falso senza perdere gli altri; niente file né trascrizioni in database e log | `test_capture.py::test_imp08_imp09_imp10_photos_and_pdf` | ✓ |
| Solo allegati scartati: nessuna chiamata al fornitore | `test_attachments_only_rejected_no_provider_call` | ✓ |
| Riprova con allegati: il server chiede di rimandarli | `test_retry_with_attachments_asks_to_attach_again` | ✓ |
| Blocchi inviati al fornitore con il nome di ogni allegato; lettura di un allegato inesistente rifiutata; replay non legge foto | `services/ai/tests/test_live_adapter.py` | ✓ |
| Pannello: anteprime, Rimuovi, tipo non ammesso, JPEG inviato, avviso esterno, axe | `e2e/cr002-allegati.spec.ts` (Chromium; WebKit in CI) | ✓ |
| IMP14 con allegati: errore, allegati conservati, Riprova li rimanda; IMP15 riapertura | idem | ✓ |
| Immagine incollata dagli appunti | idem | ✓ |
| Lettura vera di foto e PDF con il fornitore reale | **non eseguita**: a pagamento e con dati che vanno prima autorizzati | — |

## CR-002 I3.5 · Consolidamento (21/12/2026)

**Cosa cambia.**
- Ripasso delle verifiche distribuito (IMP17): per ogni giorno il planner propone la quota dei giorni che restano
  fino al giorno prima. Senza stima un blocco al giorno e due l'ultimo; con una stima il tempo che resta (tolto quello
  già messo nei piani accettati dei giorni prima) diviso per i giorni rimasti. `PlanCandidate.preparationDaysLeft`;
  in Oggi la riga dice «ripasso diviso su 4 giorni, oggi compreso». Un piano già accettato non cambia senza conferma
  (comportamento invariato).
- Doppioni inseriti a mano: stessa materia, tipo, data e titolo → `409 ACTIVITY_DUPLICATE`; il modulo chiede
  «Aggiungi comunque» o «Non serve». Un titolo diverso (per esempio la copia con «recupero») non è un doppione.

**Prove di accettazione IMP01–IMP20.** S = fornitore simulato o replay, R = fornitore reale.

| ID | Scenario | Dove | Esito |
|---|---|---|---|
| IMP01–IMP03 | compito, verifica, interrogazione a mano | `test_activities.py`, `cr002-manuale.spec.ts` | ✓ |
| IMP04, IMP05 | modifica data, eliminazione con conferma | idem | ✓ |
| IMP06 | cinque compiti in un messaggio | `test_at16_five_tasks…` (S) | ✓ S |
| IMP07 | testo arbitrario del registro | `eval/capture/phrasings.json` «registro» (R, 21/12) | ✓ R |
| IMP08–IMP10 | screenshot, tre immagini, PDF | `test_imp08_imp09_imp10…`, `cr002-allegati.spec.ts` (S) | ✓ S; R non provato |
| IMP11 | data sconosciuta | `test_activities.py`, frase «data-ignota» (R) | ✓ |
| IMP12 | stessa consegna due volte | `test_at04…` (S), `test_i35_manual_duplicate_asks_first`, e2e doppione | ✓ |
| IMP13 | verifica spostata | `test_at05…` (S) | ✓ S |
| IMP14 | fornitore indisponibile | `cr002-manuale.spec.ts` (OFF), `cr002-allegati.spec.ts` (errore), `test_at08…` | ✓ |
| IMP15 | chiudo e riapro durante la modifica | e2e manuale e allegati | ✓ |
| IMP16 | isolamento tra famiglie | `test_imp16_isolation`, `test_at12…`, `test_ti.py` | ✓ |
| IMP17 | preparazione nei giorni precedenti | `test_imp17_exam_preparation_spread…` | ✓ |
| IMP18 | dopo logout e login | `test_activities.py`, e2e | ✓ |
| IMP19 | WebKit iPad | CI (WebKit non è installato qui) | in CI |
| IMP20 | senza catalogo demo né seed di esempi | `test_imp18_imp20…` | ✓ |

Regressione locale: pytest completo verde, vitest 58, Playwright Chromium 55 + 1 saltato.

**Resta fuori.** Lettura di foto e PDF veri col fornitore reale (serve autorizzazione e una revisione delle tutele
per i dati di minori); integrazione diretta con Axios (esclusa dalla CR).

Dopo CR-002: I4 e I5 del piano UX, poi I6 riconciliata con I3.4/I3.5.

## I4 · Inizia apre il lavoro giusto (21/12/2026)

**Problema riprodotto.** Con un piano di Matematica (pagina 142, esercizi 31 e 32) e solo Fisica nel catalogo,
«Inizia» portava all'elenco degli esercizi guidati di Fisica: nessun legame tra il blocco del piano e il lavoro vero.

**Verifica del dominio.** Una sessione richiedeva un esercizio del catalogo (`exercise_id`), e nessun dato collega un
impegno a un esercizio del catalogo. Associarli per materia sarebbe stata un'associazione fittizia. Il dominio si
estende quindi con una modalità esplicita, il **percorso sul libro**.

**Cosa cambia.**
- Migrazione `0012_book_session`: `app.study_session.commitment_id` e `book` (passaggi salvati all'avvio), vincoli
  (libro ⇔ impegno, libro solo da un blocco del piano), `DELETE` al ruolo core per il solo cambio descritto sotto.
  Downgrade definito.
- `passo_core/book.py`: passaggi solo dai dati confermati. Con pagine ed esercizi: «Apri il libro a pagina 142 e cerca
  l'esercizio 31», poi «Ora l'esercizio 32, sempre a pagina 142». Con soli esercizi: «Apri il materiale di Matematica e
  cerca l'esercizio 31». Con sole pagine: «Apri il libro alle pagine 30–31». Senza nulla: «Apri il materiale di
  Storia: «…»». Nessun riferimento inventato, nessun aiuto curato.
- `POST /v1/sessions` senza `exerciseId` e con il blocco del piano avvia il libro; `SessionView.book` porta i
  passaggi, che il client salva come un esercizio e quindi riapre anche senza rete. Indizio dal materiale e formulario
  rispondono 422 per il libro (lavorano su contenuti curati).
- Studio: da «Inizia» si apre subito il passaggio («Fatto», «Mi serve aiuto», «Pausa»). «Mi serve aiuto» offre
  «Chiedi a una persona» (domanda nelle note). «Fatto» sul primo passaggio passa al secondo, non chiude il compito.
- Facoltativo: «Preferisci un esercizio guidato di Passo?» mostra il catalogo per lo stesso blocco. Il percorso sul
  libro mai usato (nessun evento) lascia il posto all'esercizio scelto; uno già usato no (409, una sola sessione).
- La sessione aperta compatibile si riprende come prima («Riprendi» in Oggi).

**Prove.**

| Prova | Esito | Evidenza |
|---|---|---|
| UX07 contenuto corretto: Matematica p. 142 es. 31–32 con solo Fisica in catalogo; aiuto senza contenuti inventati; «Fatto» passo per passo; axe | ✓ | `e2e/ux-i4-inizia.spec.ts`, `ux07-libro.png` |
| UX07 senza pagine né esercizi (Storia) | ✓ | stesso file |
| UX07 catalogo vuoto: il libro si apre; scelta guidata facoltativa e ritorno al libro | ✓ | stesso file |
| UX07 materia «sbagliata» (Fisica nel catalogo): il libro, non un esercizio per somiglianza; cambio esplicito; 409 se il libro è già in uso | ✓ | `tests/integration/test_book_session.py` |
| UX08 pausa al secondo passaggio, uscita e rientro senza rete, Riprendi, riconnessione: una sessione, `es-1` fatto, stesso punto | ✓ | `e2e/ux-i4-inizia.spec.ts`, `ux08-offline.png` |
| Regressione: pytest completo, vitest 49, Playwright Chromium 48 + 1 saltato (B17 e B24 aprono l'esercizio guidato con la scelta esplicita) | ✓ | locale |

**Limiti.** La riapertura dopo un ricaricamento offline dipende dal service worker della build (come B14): in locale
è provata la navigazione interna senza rete. Un esercizio del catalogo collegato esplicitamente a un impegno non esiste
ancora: quando ci sarà, avrà la precedenza sul libro. Completare il libro non segna «fatto» il blocco del piano: resta
«Ho finito» in Oggi (I5 ne tratta il recupero).

Prossima iterazione: I5 (fatta, sotto).

## I5 · Se salto un compito so come recuperarlo (21/12/2026)

**Problema riprodotto.** Con un unico blocco saltato Oggi diceva «Niente da iniziare adesso» mentre l'attività era
ancora da fare; il conteggio «attività fatte» contava blocchi (un compito diviso contava due volte); nell'interfaccia
non c'era un modo per saltare un blocco; un piano di un'altra data si chiamava comunque «Piano di oggi».

**Cosa cambia.**
- Oggi: «Salta» accanto a «Ho finito» per i blocchi da fare (API esistente, stato `SKIPPED`).
- Stati per compito (`taskStatus` in `lib/plan.ts`): fatti (tutti i blocchi fatti), da fare, saltati, rinviati (lavoro
  residuo verso un altro giorno). «Come va» conta i compiti, non i blocchi.
- Con un compito saltato e nulla da iniziare: «Ti resta Matematica» con «Ripianifica dalle 15:15» e «Decido più
  tardi». «Decido più tardi» lascia il compito in sospeso («In sospeso: Matematica», Ripianifica sempre a portata).
  «Hai finito tutto» solo se ogni blocco di lavoro è fatto.
- «Ripianifica» chiede `POST …/replan` con il nuovo `recoverSkipped: true` (contratto `ReplanRequest`, compatibile):
  il planner ricolloca anche il lavoro saltato dopo l'ora scelta, mantiene i fissati e mostra «cosa cambia»
  («Matematica: aggiunta 16:00–16:25») e il lavoro che non ci sta più, con la scadenza. Niente cambia finché non si
  accetta; senza il flag il comportamento resta quello di prima.
- Sessione aperta su un altro piano: «Hai un'attività aperta · Matematica» con «Riprendi».
- Per una data diversa da oggi i titoli usano la data: «Piano di giovedì 17 dicembre 2026», «Per giovedì …».

**Prove.**

| Prova | Esito | Evidenza |
|---|---|---|
| UX09 unico blocco saltato: Ti resta, axe, Decido più tardi (piano invariato), Ripianifica con cosa cambia, Rifiuta (piano invariato), poi Accetta e «Inizia Matematica» | ✓ | `e2e/ux-i5-recupero.spec.ts`, `ux09-ti-resta.png`, `ux09-cosa-cambia.png` |
| UX09 piano misto e compito diviso (metà Fisica non è un compito fatto), tutto completato solo alla fine | ✓ | stesso file |
| UX09 sessione su altro piano: Riprendi porta allo stesso lavoro | ✓ | stesso file |
| UX10 40 minuti di ritardo con Dentista fisso: confronto, piano invariato prima della conferma, Rifiuta, poi Accetta; Dentista sempre 16:30–17:00 | ✓ | stesso file, `ux10-ritardo.png` |
| API: saltato resta saltato; recupero solo su richiesta, come proposta | ✓ | `test_ux_i5…` in `tests/integration/test_planning.py` |
| Stati per compito | ✓ | `src/lib/plan.test.ts` |
| Regressione: pytest completo, vitest 51, Playwright Chromium completo | ✓ | locale |

**Limiti.** «Decido più tardi» vale per la scheda del browser (memoria di sessione), non tra dispositivi. «Ripianifica»
usa l'ora del campo «Ripianifica dalle» (all'apertura l'ora attuale arrotondata a 5 minuti). Un blocco saltato non
torna mai da solo nel piano di un altro giorno: lo propone il lavoro residuo, come prima.

Prossima iterazione: **I6** (CR-001 seconda consegna).

## I6 · Acquisizione da fonti diverse (21/12/2026)

Riconciliata con CR-002: allegati (foto, screenshot, PDF, appunti), dettatura e doppioni sono già in I3.4/I3.5. I6
aggiunge i casi che mancavano.

**Cosa cambia.**
- AT07 · pagine di studio. Se la fonte contiene pagine da studiare per una verifica già in agenda, il modello propone
  l'operazione `LINK` (prompt `capture@4`): Passo mostra in «Modifiche all'agenda» «Collega pp. 125–148 a Chimica ·
  verifica, giovedì 17 dicembre» con prima/dopo. È un'azione esplicita: non è mai preselezionata, non crea attività e
  il file non viene conservato. Con più verifiche possibili Passo chiede quale (`LINK_TARGET`); senza verifica in
  agenda non crea nulla e lo dice («Sembrano pagine di studio, non compiti…»). La conferma aggiorna solo le pagine
  della verifica, con controllo di versione.
- AT06 · due date per la stessa verifica (nell'agenda o nella stessa proposta): la riga resta bloccata finché non si
  sceglie «tieni la data in agenda», «usa la nuova» (diventa uno spostamento esplicito) o «sono due verifiche»; le
  righe certe dello stesso messaggio si salvano comunque.
- AT14 · dettatura: il testo dettato resta modificabile prima dell'invio e può partire insieme a un allegato; se il
  microfono non è permesso Passo lo dice e il campo resta utilizzabile.
- Esito: «pagine collegate a 1 verifica».

**Prove.**

| Prova | Esito | Evidenza |
|---|---|---|
| AT07 anteprima, Annulla senza scritture, conferma aggiorna solo le pagine | ✓ | `test_at07_study_pages_link_preview_then_cancel_or_confirm` |
| AT07 pagine senza verifica: nessuna attività | ✓ | `test_at07_pages_without_exam_create_nothing` |
| AT06 data diversa dall'agenda; compito certo salvato comunque | ✓ | `test_at06_two_dates_same_exam_conflict_certain_task_saved` |
| AT06 due fonti nello stesso messaggio | ✓ | `test_at06_two_sources_in_one_message_ask_which_date` |
| AT14 dettatura correggibile + testo e allegato in un invio; permesso negato; AT07 nel pannello (non selezionato, Annulla) | ✓ | `e2e/ux-i6-fonti.spec.ts` (fornitore e dettatura simulati), `i6-collega-pagine.png` |
| AT04, AT05, AT09, AT12, AT15 | ✓ | già coperte da I3.4/I3.5 e CR-001 |
| Regressione: pytest completo, vitest 62, Playwright Chromium 67 (1 saltata) | ✓ | locale; B12 T03 fallita una volta per tempo scaduto, passa da sola |

**Limiti.** Dettatura e fotocamera non provate su un dispositivo vero (solo simulate). Il collegamento usa le pagine
lette dal modello: la qualità su foto reali non è stata misurata (nessuna chiamata a pagamento senza autorizzazione).

Piano UX I1–I6 completato.

## I7 · Profilo e competenze (23/12/2026)

Prima iterazione della CR-003 (tutor personale e apprendimento adattivo, I7–I15). Dettagli, demo, esiti e ripristino nel
[rapporto](Rapporto_CR-003_I7.md).

**Problema.** Studio elencava gli esercizi per titolo: nessun legame con ciò che lo studente vuole imparare e nessuna
scelta che restasse salvata.

**Cosa cambia.**
- In Studio «Cosa sto imparando», chiuso all'inizio: tre competenze di Fisica (ricavare l'accelerazione, ricavare la
  massa, calcolare la forza) con descrizione, prerequisiti ed esercizio collegato, tutte marcate «Sperimentale».
- Lo studente sceglie un obiettivo, che resta salvato sul server e compare in Studio; «Inizia» apre l'esercizio esatto,
  fuori dal piano. Con un altro lavoro aperto, l'obiettivo rimanda a quello.
- Nessun punteggio: «Da provare», oppure «Esercizio già aperto» quando l'esercizio è stato aperto.
- Il percorso sul libro di I4 non cambia: un compito non viene mai associato a una competenza.

**Prove.**

| Prova | Esito | Evidenza |
|---|---|---|
| AL01 scelta, ricarica, esercizio esatto; nessuna soluzione nella risposta | superato | `tests/integration/test_learning.py`, `e2e/cr003-i7-competenze.spec.ts` |
| AL02 isolamento via API e RLS; il cambio di account ripulisce la vista | superato | stessi file, `test_ti.py` |
| AL03 compito di Fisica sul libro; migrazione, ripristino e nuova migrazione su dati preesistenti | superato | stessi file |

**Limiti.** Safari su iPad e lettore di schermo non eseguiti. Contenuti non rivisti da un tutor.

## I8 · Tentativi, aiuti e strumenti (23/12/2026)

Dettagli, regole, demo e ripristino nel [rapporto](Rapporto_CR-003_I8.md).

**Problema.** Passo sapeva che un esercizio era stato aperto, non se il risultato tornava né con quale aiuto.

**Cosa cambia.**
- A fine esercizio, facoltativi: il risultato con l'unità, controllato senza AI e senza mostrare la soluzione, e «Come ci
  sei arrivato?», che si può saltare.
- Un'unità mancante o di un'altra grandezza chiede una correzione, non è un errore.
- «Le mie prove» in «Cosa sto imparando»: tentativi e conteggi, senza percentuali.
- Sul libro solo un'autovalutazione, separata dai risultati verificati.
- Un aiuto aperto non decide nulla. Le sessioni già concluse restano senza risultato.

**Prove.**

| Prova | Esito | Evidenza |
|---|---|---|
| AL04 formulario, indizio e aiuto ignoto restano distinti | superato | `tests/integration/test_attempts.py`, `e2e/cr003-i8-tentativi.spec.ts` |
| AL05 senza rete, riapertura, doppio invio, correzione: un tentativo | superato | stessi file (senza rete: sulla build) |
| AL06 virgola, unità equivalenti e incompatibili | superato | `services/core/tests/test_grading.py`, stessi file |

**Limiti.** Safari su iPad e lettore di schermo non eseguiti. Soluzioni e tolleranza non riviste da un tutor.

## I9 · Regole e prova iniziale (23/12/2026)

Regole, scelte da confermare, demo e ripristino nel [rapporto](Rapporto_CR-003_I9.md).

**Problema.** Passo registrava le prove ma non diceva che cosa fare dopo.

**Cosa cambia.**
- In «Cosa sto imparando» compare «Il prossimo passo»: una proposta sola, con il motivo e un giorno suggerito.
- Chi non ha ancora prove trova due domande brevi della stessa difficoltà, che può saltare.
- Un errore riconoscibile diventa una domanda. Conta solo se lo studente lo conferma.
- «Rivedi» in «Le mie prove» corregge una prova passata e ricalcola la proposta.
- Le sfide si contano a parte e non fanno mai perdere il livello raggiunto.

**Prove.**

| Prova | Esito | Evidenza |
|---|---|---|
| AL07 sequenza della sezione 6, dato mancante, stesso giorno | superato | `services/core/tests/test_adapt.py`, `tests/integration/test_adaptation.py`, `e2e/cr003-i9-regole.spec.ts` |
| AL08 errore ripetuto, errore singolo, rettifica | superato | stessi file |
| AL09 ordine di arrivo diverso, nessun modello | superato | `test_adapt.py`, `test_adaptation.py` |

**Limiti.** Safari su iPad e lettore di schermo non eseguiti. Contenuti non rivisti da un tutor.

## I10 · Allenamento 3–8–4 (23/12/2026)

Regole di collocazione, scelte da confermare, demo e ripristino nel [rapporto](Rapporto_CR-003_I10.md).

**Problema.** Il prossimo passo si vedeva solo in Studio e non teneva conto della giornata.

**Cosa cambia.**
- In Oggi, sotto ai compiti, una proposta facoltativa da circa 15 minuti con il motivo. «Più tardi» la riduce a una riga.
- L'allenamento usa una parte di un blocco della stessa materia o il tempo libero. Il piano accettato non cambia mai.
- In Studio tre fasi: un esempio, un esercizio insieme, uno da provare. Timer nascosto, aiuti e pausa sempre presenti.
- Alla fine una cosa riuscita e il passo successivo. «Le mie prove» ricorda perché quel giorno è stato proposto.

**Prove.**

| Prova | Esito | Evidenza |
|---|---|---|
| AL10 blocco da 25, rifiuto, compito non concluso | superato | `services/core/tests/test_training.py`, `tests/integration/test_training.py`, `e2e/cr003-i10-allenamento.spec.ts` |
| AL11 pausa al minuto 6 e ripresa, timer nascosto | superato | stessi file, `lib/training.test.ts` |
| AL12 senza rete e senza fornitori, spiegazione il giorno dopo | superato | stessi file |

**Limiti.** Safari su iPad e lettore di schermo non eseguiti. Contenuti non rivisti da un tutor.

Prossimo passo: **prova con uno studente**, prima di I11.

## O1 · Ascolto libero e trascrizione (CR-004, 24/12/2026)

Progetto in [CR-004_Progetto.md](CR-004_Progetto.md), dettagli e limiti nel [rapporto](Rapporto_CR-004_O1.md).

**Cosa cambia.**
- In Studio c'è «Ripeti con Passo»: materia e argomento, registrazione con pause, trascrizione, correzione, «Conferma
  testo». Con un esercizio aperto l'ingresso sta in fondo; aprendolo l'esercizio va in pausa.
- Un servizio privato nuovo, `passo-stt`, trascrive sul computer che ospita Passo. Senza di lui restano riascolto e
  testo scritto a mano.
- L'audio sta solo nella memoria della pagina e, per il tempo della trascrizione, in quella dei servizi.

**File.** `apps/web/src/components/oral/`, `apps/web/src/lib/oral/`, `StudyScreen.tsx`, `App.tsx`;
`services/core/src/passo_core/oral.py`, `oral_stt.py`, `domain/oral.py`; `services/stt/`;
`packages/contracts` (`speech.py`, modelli `/v1/oral*`); `compose.yaml`, `compose.ci.yaml`, `docker/stt.Dockerfile`.

**Migrazione.** `0019_oral` (tabelle `app.oral_*`), da eseguire insieme alle altre della CR-004. Senza, la funzione
resta spenta.

**Prove** (Chromium, stack locale, dati e voci sintetiche, nessun servizio a pagamento).

| Prova | Come | Esito | Evidenza |
|---|---|---|---|
| OR01 due frasi e 20 s di silenzio | microfono finto con la traccia `synthetic/oral/`; solo «Ho finito» chiude; riascolto, correzione, conferma | superato con trascrizione in replay e con il motore vero | `e2e/cr004-o1-ascolto.spec.ts`, `motore-vero-revisione.png` |
| OR02 microfono negato, motore fermo | testo a mano; riascolto senza alcun invio, poi «Riprova»; una parte fallita si riprova da sola | superato (replay; il negato è simulato sostituendo `getUserMedia`) | stesso file |
| OR03 pausa, ripresa, scarto, uscita | tracce `ended`, audio più corto del tempo di orologio, niente in IndexedDB, `localStorage`, `sessionStorage` e API | superato | stesso file, `lib/oral/recorder.test.ts` |
| Unità e integrazione | pytest 583 superati e 1 saltato (poi eseguito con il motore installato: 18/18 di `services/stt`), vitest 94 | verdi | locale |
| Regressione | Playwright Chromium: CR-004 12 superati + 1 solo con motore vero (superato a parte); le altre specifiche 91 superati e 2 saltati (offline) | verdi | locale |

**Limiti.** WebKit non eseguito in locale (il browser non è installato). Safari su iPad, app dalla schermata Home,
blocco schermo, chiamate, lettore di schermo: **non provati**. La voce provata è solo sintetica. L'immagine Docker di
`passo-stt` per gli e2e in CI non è stata costruita qui: la prima prova è la CI.

Prossimo passo: prova su iPad vero, poi **O2** (materiale e concetti attesi).

## O2 · Materiale e punti attesi (CR-004, 24/12/2026)

Dettagli, scelte e limiti nel [rapporto](Rapporto_CR-004_O2.md).

**Cosa cambia.**
- Da Oggi, sul blocco di studio o verifica, c'è «Ripeti» come azione secondaria. Porta in Studio con materia,
  argomento, blocco e materiale proposto. Il piano non cambia.
- Da Studio si sceglie che cosa confrontare: pagine di un materiale della materia, appunti incollati o solo riascolto.
- Da 3 a 7 punti attesi, ciascuno con la frase e la pagina della fonte: si escludono, si correggono, se ne aggiungono
  da una frase della pagina e si confermano. Mentre si parla restano chiusi.
- Il confronto non c'è ancora: arriva con la O3.

**File.** `services/core/src/passo_core/oral_grid.py`, `oral_material.py`, `oral.py`, `sources.py`;
`services/ai/src/passo_ai/oral_*.py`; `packages/contracts` (`oral.py`, modelli `/v1/oral*`);
`apps/web/src/components/oral/`, `TodayScreen.tsx`, `StudyScreen.tsx`, `App.tsx`; materiale sintetico
`synthetic/materials/repubblica-augusto.*` e `synthetic/oral/augusto.concepts.json`.

**Migrazione.** `0020_oral_concepts`, da eseguire insieme alle altre della CR-004. Senza, resta la O1 com'è.

**Prove** (Chromium, stack locale, dati sintetici, motore a regole, nessun servizio a pagamento).

| Prova | Come | Esito | Evidenza |
|---|---|---|---|
| OR04 due pagine su quattro | ogni punto cita pagina 1 o 2; al motore vanno solo quelle; niente dalle altre due | superato | `test_oral_materials.py`, `cr004-o2-materiale.spec.ts` |
| OR05 senza fonte leggibile | riascolto, frase della CR, nessun giudizio; foto senza testo e appunti incollati | superato | stessi file |
| OR06 punto escluso e fonte cambiata | nuova conferma del perimetro; versione diversa o fonte eliminata: passi non più disponibili | superato per il perimetro (l'analisi da invalidare nasce in O3) | stessi file |
| Robustezza | revisione superata, doppio invio, fonte eliminata o prova scartata durante la proposta, risposta con frase inventata, isolamento, log | superato | `test_oral_materials.py`, `test_ti.py` |
| Unità e integrazione | pytest completo: 750 superati, 7 falliti per tabelle, campo e materiale nuovi, 1 saltato; aggiornate quelle prove, i nove file toccati 111 superati. vitest 95 | verdi dopo la correzione (suite completa non ripetuta) | locale |
| Regressione | Playwright Chromium: O2 9/9; le altre specifiche 103 superati e 3 saltati (motore vero, due offline) | verdi | locale |

**Limiti.** Safari su iPad e app dalla schermata Home non provati. WebKit non eseguito in locale. Il motore a regole è
pensato per testi di storia: su testi di altre materie può non trovare punti. L'adattatore `LIVE` è spento e non
provato con un fornitore.

**Prossimo passo.** O3, confronto semantico (OR07–OR09) sopra la griglia confermata.

## O3 · Confronto con il materiale (CR-004, 24/12/2026)

Dettagli, scelte e limiti nel [rapporto](Rapporto_CR-004_O3.md).

**Cosa cambia.** Con il testo e i punti confermati, «Confronta con il materiale» mostra per ogni punto l'esito a parole
e le due frasi affiancate, con «Apri la pagina». Fonti che non coincidono: lo studente sceglie quale usare.

**File.** `services/core/src/passo_core/oral_compare.py`, `oral_evidence.py`, `oral.py`, `oral_grid.py`;
`services/ai` (`app.py`, `oral_rules.py`); `packages/contracts`; `apps/web/src/components/oral/OralResults.tsx`,
`lib/oral/review.ts`.

**Migrazione.** `0021_oral_evidence`, da eseguire insieme alle altre della CR-004. Senza, restano O1 e O2.

**Prove.** OR07, OR08, OR09 superate (`test_oral_compare.py`, `cr004-o3-confronto.spec.ts`), motore a regole, testo
scritto a mano. Screenshot in `passo/cr-004-o3/`.

**Limiti.** Regole semplici; iPad, Safari e WebKit non provati; fornitore LIVE solo con client finto.

**Prossimo passo.** O4: riscontro breve, ripetizione di un punto, contestazione.

## O4 · Riscontro e nuova prova (CR-004, 24/12/2026)

Dettagli, scelte e limiti nel [rapporto](Rapporto_CR-004_O4.md).

**Cosa cambia.** Dopo il confronto, «Com'è andata» in poche righe con «Prova una domanda». Si ripete un solo punto
(«Prima volta» e «Dopo»), si contesta un'osservazione, alla chiusura si sceglie che cosa conservare. «Prove concluse»
in «Ripeti».

**File.** `services/core/src/passo_core/domain/oral_review.py`, `oral_review.py`, `oral.py`, `oral_compare.py`,
`app.py`; `packages/contracts`; `apps/web/src/components/oral/` (`OralFeedback.tsx`, `OralClose.tsx`, `OralPast.tsx`).

**Migrazione.** `0022_oral_review`, da eseguire insieme alle altre della CR-004. Senza, restano O1, O2 e O3.

**Prove.** Giorno 1, OR10, OR11, OR12 superate (`cr004-o4-riscontro.spec.ts`, `test_oral_review.py`). Giorno 1 anche
con il motore vocale locale su voce sintetica. Screenshot in `passo/cr-004-o4/`.

**Limiti.** Regole semplici; iPad, Safari e WebKit non provati; fornitore LIVE solo con client finto.

**Prossimo passo.** O5 della CR-004; prima, prova su iPad delle quattro iterazioni.

## O5 · Domande e indizi (CR-004, 24/12/2026)

Dettagli, scelte e limiti nel [rapporto](Rapporto_CR-004_O5.md).

**Cosa cambia.** Prima di cominciare si sceglie «Ascoltami» (predefinita), «Aiutami a ripetere» o «Interrogami».
Indizi solo su richiesta, a tre livelli, con «Ti è servito?». Domande una alla volta, con il motivo; si possono
saltare. Il riscontro dice quando una risposta è arrivata con un indizio.

**File.** `services/core/src/passo_core/domain/oral_ask.py`, `oral_ask.py`, `oral_hint.py`, `oral.py`,
`oral_review.py`, `app.py`; `packages/contracts`; `apps/web/src/components/oral/OralAsk.tsx`, `OralPanel.tsx`;
`synthetic/oral/augusto.concepts.json` (una domanda riscritta: svelava la risposta).

**Migrazione.** `0023_oral_questions`, da eseguire insieme alle altre della CR-004. Senza, c'è solo «Ascoltami» e il
resto va come in O4.

**Prove.** OR13, OR14 (coda della demo giorno 1), OR15 superate (`cr004-o5-domande.spec.ts`,
`test_oral_questions.py`, `test_oral_ask.py`), in Chromium e WebKit. Screenshot in `passo/cr-004-o5/`.

**Limiti.** Nessuna prova su iPad. Voce e motore vero non riprovati in O5. Le regole non sanno se lo studente ha
letto la pagina nel confronto prima di ripetere un punto.

**Prossimo passo.** O6 della CR-004 (voce del tutor).

## O6 · Voce del tutor (CR-004, 24/12/2026)

Dettagli, scelte e limiti nel [rapporto](Rapporto_CR-004_O6.md).

**Cosa cambia.** Domande e indizi si possono ascoltare («Ascolta», «Ferma», «Riascolta»); «Leggi le domande ad alta
voce» è spenta all'inizio. Solo voci italiane del dispositivo. La voce si ferma prima che si apra il microfono.

**File.** `apps/web/src/lib/oral/voice.ts` (e `voice.test.ts`), `components/oral/OralVoice.tsx`, `OralPanel.tsx`,
`OralAsk.tsx`, `styles.css`.

**Migrazione.** Nessuna.

**Prove.** OR16, OR17, OR18 superate con un sintetizzatore finto (`cr004-o6-voce.spec.ts`); OR16 anche col motore
vocale locale. O1–O6 rilanciate in Chromium (39 superate, 3 solo col motore vero) e WebKit (29 superate, 13 saltate).
Screenshot in `passo/cr-004-o6/`.

**Limiti.** Nessuna voce vera ascoltata: né su iPad né altrove. L'eco tra altoparlante e microfono non è provata.

**Prossimo passo.** Prova su iPad di O1–O6, poi O7 (mappa di ripasso).

## O7 · Mappa di ripasso (CR-004, 24/12/2026)

Dettagli, scelte e limiti nel [rapporto](Rapporto_CR-004_O7.md).

**Cosa cambia.** Dopo la prova «Vedi la mappa» (o elenco): punti con stato scritto, collegamenti solo se le frasi li
sostengono, pagina e «Ripeti questo punto». Preferenza «Posso usare una mappa mentre ripeto». Su telefono «Ti è
servito?» non va più a capo male.

**File.** `services/core/src/passo_core/domain/oral_map.py`, `oral_map.py`, `oral.py`, `oral_hint.py`, `app.py`;
`packages/contracts`; `apps/web/src/components/oral/OralMap.tsx`, `OralSettings.tsx`, `OralPanel.tsx`,
`ProfileScreen.tsx`, `styles.css`.

**Migrazione.** `0024_oral_map`. Senza, resta la mappa dopo la prova; mancano preferenza e strumento.

**Prove.** OR19, OR20, OR21 superate in Chromium e WebKit (`cr004-o7-mappa.spec.ts`, `test_oral_map.py`). O1–O6
rilanciate in Chromium (39 superate, 3 saltate). Screenshot in `passo/cr-004-o7/`.

**Limiti.** Nessuna prova su iPad o con uno screen reader vero. Le griglie ricavate con le regole non hanno
collegamenti.

**Prossimo passo.** O8 (memoria, ripasso adattivo, ripasso in agenda, condivisione).

## O8 · Memoria e ripasso adattivo (CR-004, 24/12/2026)

Dettagli, scelte e limiti nel [rapporto](Rapporto_CR-004_O8.md); migrazioni nella [guida](Migrazioni_CR-004.md).

**Cosa cambia.** «Da rivedere» e «Ripasso veloce», frase di progresso solo se documentata, «Metti un ripasso in agenda»
con conferma, riepiloghi condivisi con scadenza e revoca.

**File.** `services/core/src/passo_core/domain/oral_memory.py`, `oral_memory.py`, `oral_quick.py`, `oral_agenda.py`,
`oral_share.py`, `oral.py`, `oral_ask.py`, `oral_compare.py`, `planning.py`, `app.py`; `packages/contracts`;
`apps/web/src/components/oral/OralMemory.tsx`, `OralPanel.tsx`, `OralPast.tsx`, `styles.css`.

**Migrazione.** `0025_oral_memory`. Senza, queste funzioni non compaiono.

**Prove.** OR22, OR23, OR24 e demo giorno 1 + 2 superate in Chromium e WebKit (`cr004-o8-memoria.spec.ts`,
`test_oral_memory.py`). O1–O7 rilanciate: Chromium 44 superate e 3 saltate, WebKit 34 superate e 13 saltate.
Screenshot in `passo/cr-004-o8/`.

**Limiti.** Nessuna prova su iPad, su Supabase o Render, con voce vera o con uno studente.

**Prossimo passo.** Migrazioni sullo staging, demo lì e prova su iPad (vedi la guida delle migrazioni).

## O9 · Trascrizione con un modello esterno (CR-004, 24/12/2026)

Dettagli, scelte e limiti nel [rapporto](Rapporto_CR-004_O9.md); migrazioni nella [guida](Migrazioni_CR-004.md).

**Cosa cambia.** In Profilo un adulto sceglie fornitore (OpenRouter, OpenAI, Groq), modello e chiave. La voce va lì per
diventare testo. La chiave è cifrata e non si rilegge.

**File.** `services/core/src/passo_core/oral_key.py`, `oral_stt_remote.py`, `oral_stt.py`, `oral.py`, `app.py`,
`settings.py`; `packages/contracts`; `apps/web/src/components/TranscriptionSettings.tsx`, `ProfileScreen.tsx`,
`components/oral/OralSetup.tsx`, `OralReview.tsx`, `OralAsk.tsx`, `OralPanel.tsx`; `compose.ci.yaml`.

**Migrazione.** `0026_oral_stt`. Senza, tutto resta come prima.

**Prove.** `test_oral_stt_remote.py`, `test_oral_stt.py`; `cr004-o9-trascrizione.spec.ts` in Chromium e WebKit (la
registrazione solo in Chromium) con fornitore finto.

**Limiti.** Nessun fornitore vero chiamato. Nessuna prova su iPad, staging o voce vera. La CI con compose non è ancora
girata.

**Prossimo passo.** Chiave vera con voce sintetica: forma delle risposte, qualità in italiano, webm e mp4.
