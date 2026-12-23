# CR-003 · I10 «Allenamento 3–8–4» · Rapporto

23 dicembre 2026 · Quarta iterazione del tutor adattivo (I7–I15). Revisione di partenza `020e9b9` (I9, PR 33). Tutto in
locale con dati sintetici: nessuna chiamata a un modello, nessun deploy, nessun dato di famiglia.

## Cosa può fare lo studente

In **Oggi**, sotto ai compiti, chi ha scelto un obiettivo trova una proposta breve: «Fisica · Ricavare l'accelerazione ·
circa 15 minuti», con il motivo in una frase. Può iniziare, rimandare o chiedere «Perché questo esercizio?».

L'allenamento ha tre fasi in **Studio**:

| Fase | Durata indicativa | Contenuto |
|---|---|---|
| Ti mostro | 3 minuti | un esempio svolto, con il passaggio chiave |
| Facciamolo insieme | 8 minuti | un esercizio simile, una domanda guida, aiuti su richiesta |
| Adesso prova tu | 4 minuti | un problema nuovo, aiuti chiusi ma disponibili, controllo finale |

Alla fine vede una cosa riuscita, presa da ciò che è registrato, e il passo successivo. Aiuti, formulario, pausa e «Chiudi
per oggi» ci sono sempre. Il timer è nascosto: si apre se lo si vuole. Dopo 15 minuti Passo propone di chiudere, salvare o
continuare, e non interrompe nulla.

## Dove sta nella giornata

| Situazione | Che cosa fa Passo |
|---|---|
| Blocco della stessa materia, non iniziato, di almeno 20 minuti, con un compito che non va finito oggi | usa 15 minuti del blocco e lascia gli altri al compito (25 diventano 15 e 10) |
| Tempo libero nella disponibilità di oggi, pausa compresa | propone quello |
| Giornata piena, oppure compiti da finire oggi | non propone; suggerisce il primo giorno con tempo |
| Compiti confermati ma piano non ancora accettato | non propone: prima i compiti |
| Nessun obiettivo, o prossimo passo previsto per un altro giorno | non mostra nulla |
| Attività aperta | mostra solo «Riprendi» |

Il piano accettato non viene mai scritto. Il blocco non passa a «in corso» e il compito resta da fare.

## Modifiche

- **Core**: `domain/training.py` (dove sta l'allenamento, funzione pura), `training.py`, `GET` e `PUT
  /v1/profiles/{id}/training/{giorno}`, `POST …/start`. L'allenamento è una sessione di studio con tre passaggi, quindi
  pausa, ripresa, coda senza rete e doppi invii sono quelli già provati.
- **Regole**: sceglie l'esercizio la politica di I9, senza modifiche. Per i conteggi e per le regole vale solo «Adesso prova
  tu». L'esempio non è un tentativo; le risposte di «Facciamolo insieme» restano nello storico, mai contate.
- **Contenuti**: tre esempi svolti in `content/competenze.json`. Il catalogo rifiuta un esempio che contiene il risultato di
  un esercizio della stessa competenza.
- **Database**, migrazione `0018_training`: testi dell'allenamento sulla sessione, fase sul tentativo, tabella
  `app.training_decision` con una scelta al giorno e la copia del motivo mostrato.
- **Web**: `TrainingCard.tsx` in Oggi, `TrainingSession.tsx` in Studio, `lib/training.ts`. «Le mie prove» elenca gli
  allenamenti con il perché.

## Scelte da confermare

- **Un compito da finire oggi non cede minuti.** Quasi tutti i compiti per domani sono in questo caso: l'allenamento va nel
  tempo libero, oppure aspetta.
- **Una proposta al giorno.** Dopo «Più tardi» resta una riga, «Fallo ora», fino a fine giornata.
- **«Chiudi per oggi» conclude l'allenamento.** Non resta aperto a coprire i compiti. Per riprenderlo si usa «Pausa».
- **L'esempio non usa i numeri della sezione 6** (12 N, 3 kg): il risultato, 4 m/s², è anche la soluzione di due esercizi
  della stessa competenza. Usa 27 N e 3 kg.

Resta aperta la scelta di I9 sulla sfida: serie autonoma su almeno due giorni, invece delle «ultime due prove».

## Prove di accettazione

| Prova | Cosa verifica | Esito | Dove |
|---|---|---|---|
| AL10 | 15 minuti in un blocco da 25, 10 residui, piano identico dopo rifiuto, avvio e fine | superato | `test_al10_*`, e2e AL10 |
| AL10 | il compito resta «da fare» a fine allenamento | superato | `test_al10_the_accepted_plan_never_changes`, e2e AL10 |
| AL11 | pausa al minuto 6, ripresa dopo un'ora: stesso esercizio, aiuto aperto, 6 minuti contati | superato | `test_al11_*`, `training.test.ts`, e2e AL11 |
| AL11 | timer nascosto, aiuti in ogni fase | superato | e2e AL11 |
| AL12 | ciclo concluso senza rete e senza fornitori; corretto una volta al ritorno | superato | `test_al12_*`, e2e AL12 |
| AL12 | il giorno dopo si legge il motivo di ieri e la proposta nuova cita la prova di ieri | superato | stessi |
| Isolamento | un'altra famiglia riceve 404; nessuna soluzione nella risposta | superato | `test_other_families_*`, `test_ti.py` |
| Doppio invio | un solo allenamento; proposta cambiata o attività aperta rifiutate | superato | `test_start_is_idempotent_*` |
| Compatibilità | da 0017 a 0018, ritorno, di nuovo 0018 | superato | `test_migration_0018_and_rollback` |

Nelle prove il giorno dopo si ottiene spostando indietro le date dei dati sintetici. Axe senza violazioni in chiaro e in
scuro, nessuno scorrimento orizzontale a 810×1080, 1080×810 e 390×844.

## Regressione

| Comando | Esito |
|---|---|
| `make check` | superato |
| pytest completo (con Supabase Auth locale), in due parti parallele | 530 superati |
| vitest | 72 superati |
| Playwright Chromium su server di sviluppo, completo | 90 superati, 2 saltati (prove senza rete, solo sulla build) |
| Playwright Chromium sulla build: I7–I10, I4 e fase 4 | 28 superati, comprese le prove senza rete |
| `make eval` (replay, nessuna spesa) | superato |
| Playwright WebKit | non eseguito in locale; lo esegue la CI della PR |
| Safari su iPad e telefono veri, VoiceOver | non eseguito |
| Prova con uno studente | non eseguita |

## Limiti

- Per iniziare serve la rete; per finire no.
- L'indizio dal proprio materiale non è offerto nell'allenamento: ci sono gli aiuti curati e il formulario.
- Solo tre competenze di Fisica. Esempi ed esercizi non sono stati rivisti da un tutor.
- I minuti delle fasi sono indicativi: Passo non fa avanzare la fase da solo.

## Attivazione e ripristino

Servono le migrazioni da `0015` a `0018`, applicabili insieme con un solo avvio. Senza, il codice può già andare online: Oggi
e Studio funzionano come prima, senza allenamento.

Ripristino: `alembic -c db/alembic.ini downgrade 0017_adaptation` e codice della revisione `020e9b9`. **Si perdono gli
allenamenti fatti**, con le loro risposte; il resto rimane.

## Procedura demo

1. `make up migrate seed`, poi `localhost:5173` con `profilo-a@passo.test`.
2. Studio › «Cosa sto imparando» › scegli «Ricavare l'accelerazione».
3. Aggiungi un compito di Fisica per la settimana prossima, dai a oggi mezz'ora di tempo e accetta il piano.
4. In Oggi leggi «Perché questo esercizio?», poi «Inizia». «Più tardi» lascia il piano com'è.
5. Fai le tre fasi, prova «Pausa» e «Riprendi», poi «Ho finito». Torna a Oggi: il compito è ancora lì.

## Prima di I11: la prova con uno studente

La CR chiede di fermarsi qui. Le iterazioni I11–I15 partono solo se la prova sul campo lo giustifica. Servono le quattro
migrazioni sullo staging e, meglio, la revisione di un tutor sugli esercizi.
