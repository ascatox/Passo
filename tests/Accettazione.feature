# language: it
Funzionalità: Importare consegne sintetiche in Passo

  @C1
  Scenario: Avvio riproducibile
    Dato un database locale effimero vuoto
    Quando avvio i servizi, applico le migrazioni ed eseguo due volte il seed
    Allora esistono due famiglie fittizie e due campioni senza duplicati

  @C2 @C3 @C4 @T02
  Scenario: Una sola verifica dopo la reimportazione
    Dato il caso A in modalità replay
    Quando apro il risultato
    Allora vedo due bozze e zero impegni
    E la verifica scade il 15 dicembre 2026
    E gli esercizi 31 e 32 mostrano UNKNOWN e MISSING_DUE_DATE
    Quando correggo il titolo in "Dinamica da ripassare" e confermo due volte la verifica
    E importo ancora il caso A e ricarico la pagina
    Allora trovo una fonte, due bozze e un solo impegno con il titolo corretto
    E gli esercizi sono ancora da chiarire

  @C5
  Schema dello scenario: Ripiego manuale
    Dato un import con errore "<errore>"
    Quando passo al modulo manuale e salvo una bozza incompleta
    Allora posso riprendere la modifica senza perdere i campi
    E ripetere la richiesta con la stessa chiave non duplica il job
    Esempi:
      | errore           |
      | TIMEOUT          |
      | INVALID_RESPONSE |
      | BUDGET_EXCEEDED  |

  @C6
  Scenario: Controllo dei file prima dell’elaborazione
    Dato un ID assente e una copia del caso B alterata di un byte
    Quando provo a importare ciascun campione
    Allora entrambe le richieste restituiscono 422
    E non esistono messaggi in coda né invocazioni AI per i due tentativi

  @C7
  Scenario: Indicatori distinguibili
    Dato un caso A manuale e un caso B assistito in due prove pulite
    Quando chiudo entrambe le prove lasciando gli esercizi da chiarire
    Allora vedo metodo, durata, correzioni, esito e numero di tentativi
    E il replay ha costo effettivo zero e nessuna latenza di modello attribuita

  @C8 @TI07
  Scenario: Isolamento dei dati
    Dato un collegamento fisico usato in sequenza da due famiglie fittizie
    Quando termino ogni transazione con commit o rollback
    Allora la famiglia successiva vede solo le proprie righe
    E senza contesto non posso leggere né scrivere righe di famiglia

  @C8
  Schema dello scenario: Caduta del worker
    Dato un job in esecuzione
    Quando il worker si interrompe "<punto>" e il messaggio viene riconsegnato
    Allora il job termina con due bozze e nessun impegno
    E il numero totale di invocazioni replay è <numero>
    Esempi:
      | punto                             | numero |
      | dopo risposta e prima del commit | 2      |
      | dopo commit e prima di archive   | 1      |

  @C8
  Scenario: Annullamento concorrente
    Dato un job in attesa della risposta
    Quando annullo il job e successivamente arriva il risultato
    Allora lo stato rimane CANCELLED e non vengono create bozze

  @C8
  Scenario: Validazione e riservatezza
    Dato il catalogo dei casi negativi in docs/Contratti.md
    Quando li eseguo con la stringa CANARY-PASSO-7Q2 in un campo di testo
    Allora nessun risultato non valido diventa bozza
    E i log non contengono la stringa di controllo
