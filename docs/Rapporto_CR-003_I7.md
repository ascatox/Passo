# CR-003 · I7 «Profilo e competenze» · Rapporto

23 dicembre 2026 · Prima iterazione del tutor adattivo (I7–I15), avviata da Antonio il 23/12. Revisione di partenza
`12c33a0` (`main` dopo la PR 31): coincide con la revisione citata nella CR. Tutto in locale con dati sintetici: nessuna
chiamata a un modello, nessun deploy, nessun dato di famiglia.

## Cosa può fare lo studente

In **Studio** apre «Cosa sto imparando», chiuso all'inizio e facoltativo. Trova tre competenze di Fisica, ciascuna con
descrizione, ciò che è utile sapere prima e un esercizio. Ne sceglie una come obiettivo. La scelta resta salvata: dopo
una ricarica, o da un altro dispositivo, compare in Studio. «Inizia» apre l'esercizio collegato.

| Competenza | Esercizio | Stato didattico |
|---|---|---|
| Ricavare l'accelerazione | `fis-newton-01` · 20 N, 5 kg | sperimentale |
| Ricavare la massa | `fis-newton-03` · 30 N, 6 m/s² | sperimentale |
| Calcolare la forza | `fis-newton-02` · 2 kg, 3 m/s² | sperimentale |
| Riconoscere la forza risultante | nessuno, non si può scegliere | prerequisito |
| Controllare le unità di misura | nessuno, non si può scegliere | prerequisito |

«Sperimentale» vuol dire che un tutor non ha ancora rivisto il contenuto (`reviewedBy` è vuoto in `fisica.json`).

## Modifiche

- **Catalogo** `services/core/src/passo_core/content/competenze.json`: ID stabile, versione, prerequisiti ed esercizio
  scritti a mano. Alla prima lettura si controllano ID unici, prerequisiti noti e senza cicli, esercizio esistente
  della stessa materia, una sola abilità principale per esercizio.
- **Core** `passo_core/learning.py` e tre percorsi: `GET /v1/profiles/{id}/learning`, `PUT` e `DELETE
  /v1/profiles/{id}/learning/goal`. Nuovo codice d'errore `UNKNOWN_SKILL` (422). OpenAPI, contratti e tipi web aggiornati.
- **Database**, migrazione `0015_learning_goal`: una tabella, un obiettivo per profilo, RLS forzata per famiglia.
  «Elimina tutti i miei dati» e `make reset-trials` cancellano anche l'obiettivo.
- **Web** `components/LearningPanel.tsx`, dentro `StudyScreen`. L'esercizio parte con la sessione di studio già
  esistente: pausa, aiuti, ripresa offline e riepilogo sono quelli di prima.

## Scelte da confermare

- **Tre competenze, non dieci.** Ho mappato i tre esercizi sulla seconda legge della dinamica, il tema del pilota. Gli
  altri sette restano nell'elenco di Studio senza competenza.
- **«Esercizio già aperto»** compare al posto di «Da provare» quando l'esercizio è stato aperto. È un fatto, non un
  giudizio: dire «Da provare» a chi l'ha già svolto sarebbe falso. Gli esiti arrivano con I8.
- **L'esercizio dell'obiettivo è fuori dal piano**: non fa avanzare nessun compito di scuola.
- **Un solo lavoro aperto alla volta**, come prima. Se ce n'è già uno, l'obiettivo rimanda a quello.
- **L'obiettivo non sta sul dispositivo**: senza rete non si vede e non si cambia. Un esercizio già iniziato continua.

## Procedura demo

1. `make up migrate seed`, poi apri `localhost:5173` e accedi con `profilo-a@passo.test`.
2. Studio › «Cosa sto imparando» › «Scegli come obiettivo» su «Ricavare l'accelerazione».
3. Ricarica la pagina: sotto «Studio» c'è «Obiettivo: Ricavare l'accelerazione».
4. Riapri «Cosa sto imparando» e premi «Inizia»: la consegna è «Una forza risultante di 20 N agisce su un corpo di 5 kg».
5. Esci ed entra con `profilo-b@passo.test`: nessun obiettivo.

## Prove di accettazione

| Prova | Cosa verifica | Esito | Dove |
|---|---|---|---|
| AL01 | profilo nuovo: solo il catalogo, nessuna soluzione, tutto «Da provare» | superato | `test_al01_new_profile_sees_catalog_without_results_or_estimates` |
| AL01 | scelta, doppio invio, ricarica, esercizio esatto | superato | `test_al01_goal_is_saved_and_its_exercise_starts`, e2e AL01 |
| AL02 | un'altra famiglia riceve 404 in lettura, scrittura e cancellazione; RLS prova anche il ruolo del core | superato | `test_al02_*`, `test_ti.py` |
| AL02 | cambio account: vista pulita, nulla nella memoria della scheda, scelta ritrovata al ritorno | superato | e2e AL02 |
| AL03 | compito di Fisica con obiettivo di Fisica: resta sul libro e non segna la competenza | superato | `test_al03_physics_homework_stays_on_the_book_even_with_a_physics_goal`, e2e AL03 |
| AL03 | da 0014 a 0015, ritorno a 0014, di nuovo 0015, con sessioni, piano e compiti già presenti: tutte le righe identiche | superato | `test_al03_migration_and_rollback_keep_existing_data` |

Interfaccia, in Chromium: axe senza violazioni, scelta da tastiera, focus dopo ogni azione, nessuno scorrimento
orizzontale a 810×1080, 1080×810 e 390×844 e con testo al 200%, scelta fallita senza rete e riprovata. Una nota scritta
a metà resta dov'è mentre si guardano le competenze.

## Regressione

| Comando | Esito |
|---|---|
| `make check` | superato |
| pytest completo (con Supabase Auth locale), i comandi di `make test` in due parti parallele | 408 superati |
| vitest | 65 superati |
| Playwright Chromium su server di sviluppo | 76 superati, 1 saltato (B14 offline, solo sulla build) |
| Playwright Chromium sulla build: I7, I4 e fase 4 | 12 superati, compreso B14 offline |
| `make eval` (replay, nessuna spesa) | superato |
| Playwright WebKit | non eseguito in locale; lo esegue la CI della PR |
| Safari su iPad e telefono veri, VoiceOver | non eseguito |
| Prova con uno studente | non eseguita, prevista dopo I10 |

## Limiti

- Passo non sa ancora se la risposta è giusta, né con quale aiuto: è I8. Non propone il passo successivo: è I9.
- I contenuti non sono stati rivisti da un tutor.
- Il profilo mostrato è il primo della famiglia, come nel resto dell'app.
- Se un'abilità viene tolta dal catalogo, l'obiettivo che la indicava non si mostra più.

## Attivazione e ripristino

Prima di usare la funzione su un ambiente già avviato serve la migrazione `0015`. Finché manca, le competenze
rispondono 503 e il resto di Studio funziona (provato nello stesso test di AL03).

Ripristino: `alembic -c db/alembic.ini downgrade 0014_real_household` e codice della revisione `12c33a0`. Si perdono solo
gli obiettivi scelti.

Prossima iterazione: **I8 · Tentativi, aiuti e strumenti**. Non iniziata.
