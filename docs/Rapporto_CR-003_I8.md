# CR-003 · I8 «Tentativi, aiuti e strumenti» · Rapporto

23 dicembre 2026 · Seconda iterazione del tutor adattivo (I7–I15). Revisione di partenza `33e853a` (`main` dopo la
PR 32, I7). Tutto in locale con dati sintetici: nessuna chiamata a un modello, nessun deploy, nessun dato di famiglia.

## Cosa può fare lo studente

Alla fine di un esercizio di Fisica può scrivere il risultato e premere «Controlla». Passo legge numero e unità e dice
se torna, senza mostrare la soluzione. Può riprovare, correggere un errore di battitura o saltare tutto.

Poi, solo se manca, compare «Come ci sei arrivato?»: da solo, con il formulario, con un suggerimento, passo dopo passo,
oppure «Salta». In «Cosa sto imparando», una competenza già provata mostra «Le mie prove»: date, risposte, esiti e
conteggi, senza percentuali.

Con un compito sul libro Passo non ha la soluzione: lo studente può solo dire com'è andata. Resta un'autovalutazione,
indicata come non verificata e mai contata tra i risultati.

## Regole

| Caso | Che cosa succede |
|---|---|
| «4 m/s²», «4,0 m/s^2», «4 N/kg», «400 cm/s²» | stessa risposta, giusta; resta salvata come è stata scritta |
| «4» o «4 kg» quando serve un'accelerazione | non è un errore: si chiede di sistemare l'unità |
| «4 km/s²» | giusta in parte: il numero torna, l'unità no |
| Arrotondamento entro l'1% (59 N per 58,8 N) | giusta |
| Indizio aperto e chiuso | non decide nulla: conta solo ciò che lo studente dichiara |
| «Da solo» insieme a un aiuto usato (via API) | autonomia sconosciuta, «da chiarire» |
| «Ho scritto male» | corregge lo stesso tentativo; le versioni precedenti restano negli eventi |
| «Riprova» | nuovo tentativo, visibile nello storico; nei conteggi vale il primo valutato |
| Stesso invio ripetuto | stesso risultato, nessun doppione |
| Stesso identificativo con contenuto diverso | non sovrascrive; la risposta del server lo segnala (`diverged`) |

## Modifiche

- **Correzione** `passo_core/domain/grading.py`: funzione senza AI. Le soluzioni sono nel campo `solution` dei 10
  esercizi in `fisica.json` e non escono mai dal server.
- **Tentativi**: nuovo evento `ATTEMPT_SAVED` nella coda che già gestisce pausa e note, quindi funziona senza rete.
- **Database**, migrazione `0016_attempts`: tabella `app.attempt`, ricavata dagli eventi, con isolamento per famiglia.
  Si cancella con la sessione, quindi anche con «Elimina tutti i miei dati».
- **API**: `GET /v1/profiles/{id}/learning/skills/{skill}` per lo storico; `attempts` nella sessione di studio; voce
  «Risultato» nel riepilogo, mai selezionata all'inizio.
- **Web**: `AttemptCard.tsx` nel riepilogo, `SkillHistoryPanel.tsx` nelle competenze.

## Prove di accettazione

| Prova | Cosa verifica | Esito | Dove |
|---|---|---|---|
| AL04 | stesso risultato con formulario, indizio e aiuto ignoto: tre osservazioni diverse | superato | `test_al04_same_result_three_different_observations` |
| AL04 | l'indizio aperto e chiuso non assegna una categoria | superato | `test_al04_only_what_the_student_declares_counts`, e2e AL04 |
| AL05 | senza rete: pausa, chiusura, risposta, riapertura, correzione, ritorno della rete. Un solo tentativo | superato | e2e AL05 sulla build |
| AL05 | doppio tocco e doppio invio contemporaneo; la correzione aggiorna i conteggi una volta | superato | e2e AL05, `test_al05_*` |
| AL06 | virgola, unità equivalenti, grandezza incompatibile, valore originale conservato | superato | `test_grading.py`, `test_al06_*`, e2e AL06 |
| Compatibilità | da 0015 a 0016, ritorno, di nuovo 0016: righe identiche, nessuna vecchia sessione diventa una risposta giusta | superato | `test_migration_0016_and_rollback_keep_old_sessions_without_results` |
| Isolamento | un'altra famiglia riceve 404; RLS senza contesto non restituisce righe | superato | `test_history_is_isolated_and_erased_with_the_household`, `test_ti.py` |

La prova del doppio tocco ha trovato un difetto durante lo sviluppo (due tentativi invece di uno), corretto.

Interfaccia in Chromium: axe senza violazioni, nessuno scorrimento orizzontale a 810×1080, 1080×810 e 390×844.

## Regressione

| Comando | Esito |
|---|---|
| `make check` | superato |
| pytest completo (con Supabase Auth locale) | 466 superati |
| vitest | 67 superati |
| Playwright Chromium su server di sviluppo, completo | 81 superati, 2 saltati (prove senza rete, solo sulla build) |
| Playwright Chromium sulla build: I8, I7, I4 e fase 4 | 18 superati, comprese le prove senza rete |
| `make eval` (replay, nessuna spesa) | superato |
| Playwright WebKit | non eseguito in locale; lo esegue la CI della PR |
| Safari su iPad e telefono veri, VoiceOver | non eseguito |
| Prova con uno studente | non eseguita, prevista dopo I10 |

## Limiti

- Le unità riconosciute sono quelle dei 10 esercizi (lunghezza, massa, tempo, forza, energia, pressione, volume).
- Si corregge il risultato finale, non il procedimento. Le espressioni («20/5») non si calcolano.
- Le soluzioni e la tolleranza dell'1% non sono state riviste da un tutor.
- Fase, livello e famiglia di esercizi della CR non sono registrati: servono alla proposta del passo successivo (I9).
- Un esercizio senza competenza collegata salva il tentativo, ma il suo storico non si vede ancora.

## Attivazione e ripristino

Servono le migrazioni `0015` e `0016`, applicabili insieme con un solo avvio. **Senza, il codice può già andare online**:
esercizi, pausa, note e riepilogo funzionano come prima e la domanda sul risultato non compare. Provato con il database
fermo alla 0014 e alla 0015.

Ripristino: `alembic -c db/alembic.ini downgrade 0015_learning_goal` e codice della revisione `33e853a`. Si perdono solo
i tentativi.

## Procedura demo

1. `make up migrate seed`, poi `localhost:5173` con `profilo-a@passo.test`.
2. Studio › «Inizia» su «Forza e massa: trova l'accelerazione» › «Ho finito l'esercizio».
3. Scrivi `4`: chiede l'unità. Scrivi `4 kg`: dice che misura un'altra grandezza. Scrivi `4,0 N/kg`: è giusta.
4. Rispondi a «Come ci sei arrivato?», poi apri «Cosa sto imparando» › «Le mie prove».

Prossima iterazione: **I9**. Non iniziata.
