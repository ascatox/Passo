# Checklist RN01 · VoiceOver e Safari su iPad (B21)

Da compilare a mano su un iPad reale: i test automatici (`e2e/fase6-accessibilita.spec.ts`) girano su Chromium e,
in CI, su WebKit di Playwright, che **non** equivale a Safari su iPad e non usa VoiceOver.

**Preparazione.** `make up && make migrate && make seed`, poi `make ipad` (HTTPS in rete locale). Su iPad:
Impostazioni › Accessibilità › VoiceOver attivo; per la tastiera, una tastiera esterna con «Accesso completo da
tastiera». Account `profilo-a@passo.test`. Annota modello dell'iPad, versione di iPadOS e di Safari (L11).

| Voce | Valore |
|---|---|
| iPad (modello) | |
| iPadOS / Safari | |
| Data e chi ha provato | |
| Commit provato | |

Esito: **OK**, **Difetto** (descrivi cosa si sente o si vede, e la modifica attesa) oppure **Non provato**.

## 1. In tutte le schermate

| # | Prova | Esito | Note |
|---|---|---|---|
| G1 | Il primo elemento letto dopo un cambio di scheda è il titolo della schermata (Importa, Agenda, Oggi, Studio, Materiali, Profilo) | | |
| G2 | «Vai al contenuto» è raggiungibile e porta al titolo | | |
| G3 | Le schede dell'intestazione dicono quale è quella attuale («pagina corrente») | | |
| G4 | Con il testo più grande (Impostazioni › Schermo › Dimensioni testo, e zoom del browser al 200%) nessun testo è tagliato e non serve scorrere in orizzontale | | |
| G5 | In verticale e in orizzontale tutti i comandi sono raggiungibili | | |
| G6 | Con la tastiera esterna il contorno del focus si vede sempre | | |
| G7 | Nessuna informazione è data solo dal colore (provare anche Impostazioni › Accessibilità › Filtri colore › Scala di grigi) | | |

## 2. Per schermata

| # | Schermata | Prova | Esito | Note |
|---|---|---|---|---|
| S1 | Accesso | Con password sbagliata VoiceOver legge l'errore subito, e i due campi risultano non validi | | |
| S2 | Importa | Aperto l'esempio A in modalità assistita, VoiceOver annuncia «Sto leggendo la consegna» e poi le bozze pronte | | |
| S3 | Importa | Ogni campo di una bozza ha la sua etichetta; un campo «da verificare» lo dice a voce, non solo col bordo | | |
| S4 | Importa | Il ritaglio dell'evidenza ha un testo alternativo con la frase letta | | |
| S5 | Agenda | Conflitto tra due date e «simile» si capiscono a voce | | |
| S6 | Profilo | Le fasce di disponibilità si aggiungono e tolgono da tastiera; i campi ora (`type="time"`) si compilano con VoiceOver | | |
| S7 | Oggi | Il campo Giorno: VoiceOver legge la data in italiano accanto al campo | | |
| S8 | Oggi | Ogni blocco del piano dice orario, attività, durata e stato (in corso, fatto) | | |
| S9 | Oggi | Dopo «Mostra cosa cambia» il focus va al riquadro e la modifica è letta | | |
| S10 | Studio | All'inizio dell'esercizio il focus è sul titolo del passaggio | | |
| S11 | Studio | «Mi sono bloccato» elenca gli aiuti; l'aiuto aperto viene letto con l'etichetta «Scheda Passo» | | |
| S12 | Studio | Pausa: il focus va su «Riprendi»; il punto di ripresa viene letto | | |
| S13 | Studio | Nessun timer o conto alla rovescia viene letto | | |
| S14 | Studio | Indizio dal materiale: citazione, pagina stampata e «Apri la pagina» leggibili; la frase evidenziata viene indicata | | |
| S15 | Riepilogo | Le caselle dicono cosa contengono; l'anteprima è letta per intero e non contiene la nota privata | | |
| S16 | Materiali | Il caricamento annuncia l'esito (verificato o rifiutato con il motivo) | | |
| S17 | Materiali | «Elimina» mostra prima l'anteprima dell'impatto, con il focus sul titolo | | |
| S18 | Senza rete | Il messaggio «senza rete» viene letto quando la rete cade e quando torna | | |

## 3. Difetti trovati

| # | Schermata | Cosa succede | Cosa ci si aspetta | Bloccante per la demo? |
|---|---|---|---|---|
| | | | | |
