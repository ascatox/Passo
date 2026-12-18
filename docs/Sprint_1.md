# Sprint 1 | Importazione e conferma delle consegne

**Capacità indicativa di 6 giornate-persona, senza margine.** Le stime sono obiettivi da aggiornare a fine B03. Il fondatore verifica il risultato e prova l’interfaccia. Il coding agent implementa e allega le evidenze.

## Tre storie utente

| ID | Risultato per chi studia | Verifica |
|---|---|---|
| US01 | Voglio distinguere subito la verifica dagli esercizi che hanno una data ancora da stabilire, guardando la consegna originale. | C2, C3 |
| US02 | Se riprovo l’importazione o manca il servizio, voglio mantenere le modifiche e poter inserire i dati a mano. | C4, C5 |
| US03 | Come sperimentatore voglio confrontare due modalità su casi equivalenti e distinguere una simulazione da un’estrazione reale. | C1, C6, C7, C8 |

## Backlog eseguibile

| ID | gg | Dipendenze | Attività e risultato osservabile | Traccia |
|---|---:|---|---|---|
| B01 | 0,75 | — | Preparare monorepo, comandi Make, immagini separate, controlli di prontezza, CI e schermata iniziale. I servizi partono anche prima della migrazione senza elaborare job. | C1 |
| B02 | 1,00 | B01 | Migrare schemi, ruoli, RLS e pgmq. Caricare due famiglie fittizie e catalogo con seed ripetibile. Verificare due transazioni consecutive sulla stessa connessione. | RN04, TI07, C8 |
| B03 | 0,75 | B01 | Modellare contratti Pydantic e casi negativi. Generare gli schemi, confrontarli con snapshot e validare le risposte A e B. | RF13, RN05, C2, C8 |
| B04 | 1,00 | B03 | Esporre extract privato. Implementare replay, timeout e risposta invalida. Predisporre adattatore Anthropic disabilitato, verificato con trasporto simulato. Registrare esito e modalità. | RF12–13, RN07, C2, C5 |
| B05 | 1,25 | B02, B04 | Selezionare campione autorizzato, creare job e messaggio nella stessa transazione. Implementare worker, polling, annullamento, ripartenza e verifica di integrità. | RF12, RF16, C5, C6, C8 |
| B06 | 1,00 | B05 | Implementare modulo manuale e assistito, confronto con originale, modifiche, conferma selettiva e ripiego manuale. Registrare inizio e fine prova. | RF02–03, RF16, C2, C3, C5, C7 |
| B07 | 0,25 | B06 | Provare reimport e doppio clic, controllare che le difese costruite in B02 e B05 preservino la correzione, chiudere il rapporto. | T02, C4, C7 |

**Controllo a 2,5 giornate.** B01–B03 devono poter migrare un database vuoto e validare i campioni senza chiamate esterne. Se il tempo stringe, rinvia lo scheletro del fornitore live e le rifiniture grafiche. Segnala un eventuale sforamento per gli altri criteri.

## Criteri di chiusura

| ID | Prova | Evidenza minima |
|---|---|---|
| C1 | Con prerequisiti disponibili, make up, make migrate e make seed su clone pulito. Obiettivo inferiore a 10 minuti. | Versioni, tempi a freddo e output del secondo seed |
| C2 | Caso A affiancato a due bozze, verifica 15/12/2026, esercizi con UNKNOWN e MISSING_DUE_DATE. | Screenshot e test UI |
| C3 | Modifica del titolo e conferma della sola verifica. Ricaricamento senza perdita. | Un impegno, una bozza aperta |
| C4 | Seconda importazione dello stesso esempio e doppio clic sulla conferma. | Una fonte, due bozze inclusa la confermata, un impegno, titolo invariato |
| C5 | Timeout e risposta invalida lasciano operativo il modulo manuale. Riprova senza duplicati. | Test di errore e recupero |
| C6 | Campione sconosciuto o contenuto alterato respinto prima dell’AI. | Zero chiamate all’adattatore per entrambi i casi |
| C7 | Prove con modalità diverse, correzioni, tempo, esito e costo correttamente etichettati. | Righe di prova senza testi personali |
| C8 | Contratti negativi, isolamento TI07, crash prima e dopo salvataggio, annullamento e log privi di contenuti. | Esiti CI o locale distinti e test automatici |

## Esperienza su iPad

Usa i colori di Passo, fondo avorio #F9F8F3, testo #192442, azioni #424BC0 e conferme #BCEDDA. Visualizza «Ambiente di prova · Simulazione» in modo permanente. Mostra il documento a sinistra e una bozza espansa alla volta a destra. In verticale consenti di tornare all’originale senza perdere il punto. Una sola azione primaria per bozza. Testo «Data da chiarire» distinto da «Nessuna scadenza». Il cronometro resta invisibile. Prevedi navigazione da tastiera, etichette leggibili, ingrandimento e stato espresso anche a parole.

## Confini della demo

Si usa un catalogo chiuso di PNG sul server. L’upload arbitrario e la prova completa del percorso Storage firmato restano separati. RF12 e TC1–TC4 sono quindi parziali rispetto al progetto 0.2. Preferenze avanzate, stime e divisibilità di RF02, conflitti tra fonti diverse, PDF, login reale, planner, lezioni, autenticazione di produzione, offline e deploy sono successivi. La verifica di isolamento con due identità simulate non equivale a una verifica completa di Auth.
