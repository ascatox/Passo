# Dopo la prima demo | Proposta di lavoro

La numerazione segue la proposta 0.2. La ripartizione è indicativa. Non avviare lo sprint successivo senza un nuovo mandato.

| Fase | Blocchi e giornate | Totale | Dimostrazione richiesta |
|---|---|---:|---|
| 1 · Importa | B01–B07 | 6 | C1–C8. Distinguere il replay dalle misure AI reali |
| 2 · Identità e agenda | B08 2,5 · B09 1 · B10 2 · B18 0,75 | 6,25 | Due famiglie isolate, scadenze in conflitto, ritagli e preferenze |
| 3 · Pianificazione | B11 3 · B12 1,5 | 4,5 | Piano accettato esplicitamente, T03 e T03b, uso da tastiera |
| 4 · Studio | B13 3 · B14 2 · B17 1,5 | 6,5 | Esercizio 20 N / 5 kg, pausa, ripresa offline, riepilogo selettivo |
| 5 · Fonti | B15 2 · B16 2 · B19 2 | 6 | Indizio con fonte, rifiuto senza evidenza, cancellazione concorrente |
| 6 · Validazione | B21 2 · B22 1,5 · B23 2,25 · B24 1 | 6,75 | Prove accessibilità, valutazione su 20 casi, staging solo se autorizzato e revisione finale |

**Stima base di 36 giornate** con 15% di margine pari a 41,4, arrotondato a 42. B20 formulario automatico è una proposta di reinserimento da 2 giornate. Con B20 la stima diventa 38 giornate, circa 44 con margine. Restano opzionali B18b OCR indipendente e B23b secondo fornitore anche per gli indizi. Il trasferimento dei test di upload dal primo sprint ai successivi richiede una nuova stima dopo la demo. Nessuna previsione di calendario o costo è vincolante.

## Verifiche da non perdere

- B08. TI01–TI05 provano l’isolamento di URL, job, riepiloghi, ricerca e file tra due famiglie. TI06 prova la revoca con token ancora valido. TI07 controlla il contesto dopo commit e rollback. TI08 verifica la stringa canarino nei log.
- B10. Tenere separati eventi simili di fonti diverse. Se l’utente conferma che si tratta dello stesso evento, aprire un conflitto e preservare la data confermata fino a rettifica.
- B11. Scrivere prima i test. T03 deve restituire pausa 16:15–16:20, storia fino alle 16:30 e 10 minuti residui. T03b aggiunge indisponibilità 16:20–16:35 e inglese fissato 16:35–16:50 con termine alle 17. Occorre la pausa 16:50–16:55. Restano 5 minuti per storia e 15 da recuperare. Controllare anche blocchi in corso, pause impossibili, conflitti tra lavoro effettivo e blocchi fissi.
- B13–B17. Un indizio è opzionale. L’aiuto umano resta accessibile. Lo studente decide cosa mostrare. Non contare il tempo a schermo chiuso.
- B15–B19. Ripristinare prove di upload, limite dimensioni e controllo reale del contenuto con file fittizi. Nessun caricamento di documenti privati. Una risposta tardiva non può ripristinare fonti cancellate. Cercare residui anche in note derivate, snapshot e cache.
- B23. Distinguere test di prodotto e confronto tra modelli. Annotare tempi, precisione per campo, omissioni, dati inventati, quota di riferimenti corretti e spesa per consegna corretta. Nessuna stima ottenuta con replay è un dato sul modello.

## Decisioni prima del pilota

Scegliere infrastruttura e regione dopo una prova del carico, confermare autorizzazione e plafond per chiamate reali, concordare le verifiche didattiche con il tutor, valutare tutele per minori e trattamento dei documenti. Se mancano queste condizioni, continuare con il laboratorio sintetico.
