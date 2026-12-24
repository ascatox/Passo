# CR-004 · O5 · Domande e indizi

24 dicembre 2026. Oltre ad «Ascoltami», che resta predefinita, ci sono «Aiutami a ripetere» e «Interrogami». Passo
interviene con una domanda o un indizio, sempre scritti. Nessun voto.

## Che cosa fa

- «Interrogami»: parte da «Raccontami…», poi una domanda alla volta sui punti non ancora spiegati, con il motivo in
  parole. La successiva arriva solo dopo «Ho finito» e il testo confermato.
- «Prova una domanda» e «Ripeti solo questo punto» passano dalle stesse regole, in tutte le modalità.
- «Salta»: nessun errore, e quel punto non torna subito. Dopo due risposte sullo stesso punto si propone di passare
  oltre.
- Indizi a tre livelli, uno alla volta. Si salvano separati richiesta, apertura e uso dichiarato. Usato: «Con un
  indizio». Aperto senza risposta: «non so se l'hai usato». Livello 3: esposizione guidata, e quel punto non viene
  richiesto di nuovo nella stessa prova.
- La risposta a una domanda aggiorna il «Dopo», mai il «Prima volta».

## Scelte da sapere

- **Il tutor non entra nel confronto.** La domanda è un turno `TUTOR` senza segmenti; il confronto accetta solo turni
  dello studente. Al motore va la domanda come contesto (che cosa è chiesto), come in O4, mai come testo detto.
- **Indizi e «Ascoltami».** Sulla risposta libera di «Ascoltami» non ce ne sono mai. Dopo il riscontro, sulla domanda
  di un punto («Prova una domanda») si possono chiedere, anche se la prova era iniziata in «Ascoltami»: è la coda
  della demo del giorno 1.
- **Domande sicure.** Ogni domanda si controlla in automatico: se contiene un elemento che chiede, si scarta e se ne
  usa una generica. Il controllo ha trovato una domanda curata che svelava la risposta («pax augustea»): riscritta.
- Nell'elenco degli indizi un titolo che contiene la risposta diventa «Punto 4 (pagina 2)».
- La domanda di partenza non si salta: senza una prima risposta non ci sarebbe un «Prima volta».
- La domanda successiva e il riscontro usano le stesse regole, quindi un punto già ripetuto una volta può essere
  richiesto una seconda, con una domanda diversa.
- Rotte: `POST …/sessions/{id}/next` (con `conceptId` facoltativo), `POST …/turns/{id}/skip`,
  `POST …/turns/{id}/hints`, `PUT …/turns/{id}/hints/{hintId}` (`used` e `opened`). Ripetere una richiesta non crea
  niente in più.

## Migrazione

`0023_oral_questions`: modalità `COACH` e `ASK`, colonne su `oral_turn` e `oral_outcome`, tabella `oral_hint` (RLS,
cancellazione della famiglia, reset). Il ritorno indietro elimina domande e indizi. Senza la 0023 le modalità nuove
non compaiono e le rotte rispondono 404.

## Prove

| Prova | Come | Esito |
|---|---|---|
| OR13 | «Interrogami»: Filippi, poi la successiva solo dopo la conferma | superata, testo scritto |
| OR14 | demo giorno 1: «Pensa a Bruto e Cassio», usato, C2 con aiuto, omissione conservata, C4 parziale | superata, testo scritto |
| OR15 | salto e chiusura | superata, testo scritto |
| Voce e indizio | indizio chiesto mentre registra, in «Aiutami a ripetere» | superata, trascrizione di prova, solo Chromium |

File: `services/core/tests/test_oral_ask.py`, `tests/integration/test_oral_questions.py`,
`apps/web/e2e/cr004-o5-domande.spec.ts`, `apps/web/e2e/oral-helpers.ts`. Aggiornati alle tabelle e modalità nuove
`test_oral.py` e i test di ritorno indietro delle migrazioni; `test_ti.py` copre le quattro rotte.

- **Trascrizione di prova:** solo il caso con la voce. Le altre prove O5 usano il testo scritto a mano.
- **Motore vocale vero:** non riprovato in O5.
- **WebKit:** passano le prove di O1–O5 che non usano il microfono.
- **A mano:** screenshot a 810×1080, 1080×810, 390×844 e tema scuro in `passo/cr-004-o5/`.

## Limiti

- Nessuna prova su iPad, con voci vere o con uno studente.
- Chi apre «Vedi il confronto» legge la frase della pagina prima di ripetere il punto: non è contato come aiuto.
- I titoli dei punti, nel riscontro, possono contenere la risposta (per esempio «Il titolo di Augusto»).
- Un punto saltato può tornare più avanti nella stessa prova, dopo altre domande.
- La proposta della variante «un altro giorno» è solo scritta: il ripasso a distanza arriva in O8.
- Senza indizi curati se ne ricavano tre dal passo della fonte: sono poveri.
