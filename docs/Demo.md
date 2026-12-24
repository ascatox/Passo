# Prima demo | Protocollo e rapporto

1. Da clone pulito annota versioni, rete e tempi. Dopo l’implementazione esegui make up, make migrate, make seed due volte, make check, make test e make e2e. Annota l’URL locale e verifica il banner di simulazione.
2. Usa la famiglia fittizia A. Seleziona il caso A in modalità assistita. Verifica accanto all’originale il 15 dicembre e le pagine 125–148. Correggi il titolo in «Dinamica da ripassare». Conferma solo la verifica. Lascia gli esercizi da chiarire e termina la prova.
3. Reimporta A fuori dalla misurazione. Ricarica la pagina. Verifica i conteggi C4. Prova a confermare da una scheda con versione ormai superata. Attendi 412 per modifica obsoleta, oppure l’esito originale se si ripete la medesima chiave.
4. Su dati puliti usa B a mano. Il risultato atteso è una verifica il 17 dicembre 2026, pagine 81–104 ed esercizi 17 e 18 da chiarire. Ripeti invertendo ordine e metodo con un nuovo partecipante fittizio o un ambiente di test separato.
5. Simula timeout, annullamento e caduta del worker. Allega output dei test e screenshot senza segreti. Distingui Safari reale su iPad da WebKit emulato.

## Misura

Avvia il tempo quando la fonte diventa visibile prima dell’estrazione. Ferma con «Termina prova» dopo aver confermato, scartato o lasciato esplicitamente da chiarire ogni elemento. Includi revisione e attesa, escludi prove con risultato preesistente indicando il motivo. Una correzione è un campo già compilato la cui modifica viene salvata. Registra omissioni e dati inventati rispetto al testo di riferimento anche nel manuale. Se nessuna consegna corretta viene confermata, il costo unitario è non calcolabile. Le due prove dimostrano il flusso. Per valutare un modello servono chiamate effettive autorizzate e almeno 20 casi sintetici distinti.

| Caso | Metodo | Tempo s | Correzioni | Omissioni | Inventati | Conferme corrette | Tentativi | Costo | Esito |
|---|---|---|---|---|---|---|---|---|---|
| A | Replay | — | — | — | — | — | — | — | Da eseguire |
| B | Manuale | — | — | — | — | — | — | — | Da eseguire |

## Rapporto di consegna

| Criterio | Stato iniziale | Evidenza da collegare |
|---|---|---|
| C1 | Da eseguire | Registro avvio |
| C2 | Da eseguire | Screenshot |
| C3 | Da eseguire | Test conferma |
| C4 | Da eseguire | Conteggi T02 |
| C5 | Da eseguire | Esito simulazioni |
| C6 | Da eseguire | Contatori chiamate |
| C7 | Da eseguire | Prove registrate |
| C8 | Da eseguire | Output test e isolamento |

Riporta anche versione del codice, ambiente, giornate effettive, difetti aperti e cosa richiede autorizzazione. Non assegnare un esito positivo ai criteri non provati.

## CR-004 · «Ripeti con Passo»: giorno 1 e giorno 2

Solo dati sintetici. La funzione è accesa in locale e nei test; negli altri ambienti è spenta finché non si mette
`PASSO_ORAL=1`. La stessa storia gira in automatico: `apps/web/e2e/cr004-o8-memoria.spec.ts`, prova «demo CR-004».

**Prima di iniziare.** `make up`, `make migrate`, `make seed`, poi avvia l'app. Accedi come famiglia di prova A e
carica `synthetic/materials/repubblica-augusto.pdf` da «Materiali». Senza il motore vocale si scrive il testo a mano:
tutti i passi funzionano lo stesso.

**Giorno 1**

1. Studio, «Apri «Ripeti con Passo»», materia «Storia», «Avanti».
2. «Scegli il materiale», pagine 1 e 2, «Usa questo materiale».
3. «Scrivo il testo a mano» e incolla: «Nel 43 avanti Cristo Antonio, Lepido e Ottaviano si unirono nel secondo
   triumvirato. Nel 31 avanti Cristo Ottaviano vinse contro Antonio e Cleopatra ad Azio. Poi Ottaviano diventò il più
   potente.» Poi «Rileggi e conferma», «Conferma testo».
4. «Controlla i punti attesi», «Confermo questi punti», «Torna indietro», «Confronta con il materiale».
5. «Prova una domanda» (Filippi). «Mi serve un indizio», «Sì, l'ho usato». «Scrivo la risposta»: «Nel 42 a.C. Antonio
   e Ottaviano sconfissero Bruto e Cassio.»
6. Se compare un'altra domanda, «Basta così». «Chiudi per oggi», «Salva e chiudi».

**Giorno 2.** In una demo dal vivo si sposta indietro di un giorno la memoria (solo sul database locale di prova):

```sql
UPDATE app.oral_result SET day = day - 1, created_at = created_at - interval '1 day';
```

1. Riapri «Ripeti con Passo». In «Da rivedere» ci sono Filippi e il titolo di Augusto. «Ripasso veloce».
2. La domanda su Filippi è diversa da quella di ieri. «Scrivo la risposta» con la stessa frase: compare «Ieri ti è
   servito un indizio. Oggi hai ricostruito la battaglia di Filippi da solo.»
3. Sull'altra domanda, «Salta»: il punto resta aperto, senza errore. «Salva e chiudi».
4. «Metti un ripasso in agenda»: guarda l'anteprima, poi «Conferma». In Agenda c'è un solo impegno.
5. «Prove concluse», apri la prova di ieri, «Prepara un riepilogo», «Vedi l'anteprima», «Condividi». Con «Mostra»
   l'adulto lo legge su questo dispositivo; con «Revoca» il contenuto si cancella.

**Cosa dire a chi guarda.** Nessun voto. Il confronto è fatto con regole su materiale curato. La trascrizione, se
accesa, va provata a parte: in questa demo il testo è scritto a mano.
