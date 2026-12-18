# Passo | Baseline dei requisiti (estratto dalla proposta 0.2)

## 2. Utenti, problema e confini

Passo è un assistente allo studio per ragazzi di 11–19 anni, pensato anche per chi ha difficoltà di attenzione, organizzazione, lettura o gestione degli imprevisti. Il primo caso è uno studente di seconda superiore che studia fisica sul quaderno usando un iPad. Il carico da ridurre comprende la preparazione del genitore, il recupero delle consegne e i richiami per ripartire.

| Persona | Cosa può fare nella prima versione | Limite |
|---|---|---|
| Studente | Conferma gli impegni, sceglie il piano, chiede aiuti e prepara il riepilogo | Mantiene il controllo delle scelte |
| Genitore | Aiuta a inserire il materiale sullo stesso dispositivo, vede il riepilogo mostrato | Nessun accesso remoto automatico |
| Tutor | Prepara esercizi e indizi, valuta la qualità, riceve domande scelte dallo studente | Nessun portale né cronologia personale |
| Docente | È fonte di consegne e materiali | Nessun account o flusso obbligatorio |

Questi sono ruoli d’uso. Sul dispositivo condiviso il prototipo non garantisce separazione tra persone. Segnalare questo limite e proporre una protezione prima di un pilota con dati reali. Passo non fa diagnosi, non attribuisce punteggi di attenzione e non valuta l’idoneità scolastica.

### Due percorsi da progettare insieme

| Priorità | Dimostrazione richiesta | Dati e dipendenze |
|---|---|---|
| P0 · Percorso locale | Agenda, pianificazione, sessione, pause, dieci esercizi di dinamica con indizi curati, formulario di riferimento e riepilogo | Un profilo su un dispositivo. Funziona senza account, modello AI o backend dopo il primo caricamento |
| P1 · Esperimento AI | Importazione di screenshot e pagine, estrazione, recupero di fonti, formulario e indizi generati | Ambiente separato con soli esempi sintetici. Il modello è facoltativo a runtime e sostituibile |
| Oltre la prima validazione | Sincronizzazione, ruoli remoti, più materie con contenuti dedicati, dettatura, condivisione nativa, integrazioni autorizzate con registri e LMS, pagamenti | Da motivare con evidenze del pilota |

P0 e P1 fanno entrambi parte dell’incarico di progettazione. P0 è la prima consegna utilizzabile. P1 misura il valore aggiunto dell’AI. L’agenda può contenere qualsiasi materia fin da P0. Solo fisica ha esercizi guidati. Nessun accesso con credenziali scolastiche, scraping o importazione dell’intero libro.

## 3. Requisiti funzionali verificabili

Ogni riga descrive un comportamento osservabile. Gli identificativi devono ricomparire nel backlog e nei test.

| ID | Fase | Comportamento e criterio di accettazione |
|---|---|---|
| RF01 | P0 | Il profilo permette di impostare durata dei blocchi, pause, testo e visibilità di timer e avanzamento. La configurazione è modificabile e non richiede nome reale o diagnosi. |
| RF02 | P0 | Inserire o correggere materia, tipo, consegna, scadenza, durata stimata, suddivisibilità e riferimenti a pagine o esercizi. Salvare una bozza incompleta. Separare esplicitamente «scadenza sconosciuta» da «nessuna scadenza». |
| RF03 | P0 | Confermare o scartare ogni bozza. Solo gli impegni confermati entrano nel piano. Una data incerta resta visibile tra le informazioni da chiarire. Distinguere giorno della verifica e sessioni per prepararla. |
| RF04 | P0 | Produrre una proposta dagli intervalli disponibili, dalle scadenze, dalle priorità e dalle pause. Mostrare ora iniziale, durata, motivo dell’ordine e lavoro residuo. Accettare, riordinare o rifiutare. |
| RF05 | P0 | Dopo un ritardo, mostrare cosa cambia prima di applicarlo. Conservare completati, blocchi fissati e ora di fine. Non spostare un compito oltre la scadenza senza evidenziare il conflitto. |
| RF06 | P0 | In «Oggi» mostrare una sola azione primaria, Inizia o Riprendi, e il piano modificabile. Per attività non guidate aprire la consegna con pausa e completamento manuale. |
| RF07 | P0 | In «Studio» mostrare un passaggio alla volta, consegna originale accessibile, Ho finito, Pausa e Mi sono bloccato. Dopo chiusura e riapertura recuperare esercizio, passaggio e aiuti già aperti. Il completamento è autodichiarato. |
| RF08 | P0 | Consentire la scelta tra riformulazione, indizio, formula, esempio diverso e richiesta a una persona. Nessuna sequenza obbligatoria. Al prossimo esercizio proporre di riprovare lasciando tutti gli aiuti disponibili. |
| RF09 | P0 | Collegare a una sessione materiale locale autorizzato o una scheda curata. Aprire la pagina di origine dal formulario. Distinguere numero stampato, se noto, e posizione nel file. |
| RF10 | P0 | A fine sessione mostrare attività concluse, attività residue e un’eventuale domanda. Consentire selezione e anteprima per famiglia o tutor sul dispositivo. Nessun invio automatico. Note private escluse per impostazione iniziale. |
| RF11 | P0 | Consentire cancellazione di una fonte e dei suoi derivati, oppure azzeramento del profilo. Mostrare prima l’impatto. Verificare l’assenza dei dati cancellati anche dopo il riavvio. |
| RF12 | P1 | Importare PNG, JPEG e PDF di prova. Da una foto con più consegne produrre bozze separate e modificabili, affiancate all’originale. Gestire immagini illeggibili, file non supportati e duplicati senza perdere le correzioni. |
| RF13 | P1 | Per ogni dato estratto distinguere evidenza testuale, inferenza e valore mancante. Evidenziare date relative, conflitti tra fonti e riferimenti ambigui. Nessuna conferma automatica basata sul punteggio del modello. |
| RF14 | P1 | Cercare solo tra i materiali selezionati per quella materia e sessione. Generare un formulario in bozza con simboli e unità coerenti con il testo. Ogni formula rimanda a una pagina consultabile. Consentire rettifica e approvazione. |
| RF15 | P1 | Inviare al tutor AI il passaggio, l’aiuto richiesto e i soli estratti pertinenti. Mostrare un suggerimento con riferimento alla fonte. Se manca evidenza, indicarlo e offrire materiale curato, richiesta di una pagina o aiuto umano. |
| RF16 | P1 | Con modello indisponibile, risposta invalida o budget esaurito, conservare il lavoro e offrire subito il percorso manuale. Una ripetizione della richiesta non deve duplicare compiti o sessioni. |

### Regole del pianificatore

- Fuso Europe/Rome. Una data senza orario resta una data. Per una verifica a scuola proporre la preparazione entro il giorno precedente, evidenziando l’ipotesi modificabile. Nessuna data ricavata dall’orologio di sistema per frasi come «martedì prossimo» senza contesto.
- Rispettare disponibilità, blocchi fissati e pause. Ordinare i restanti per scadenza, priorità scelta e ordine di inserimento come spareggio stabile. Stimare le durate mancanti solo come proposte da confermare.
- Spezzare solo le attività contrassegnate come divisibili. Se manca tempo, esplicitare minuti mancanti e attività coinvolte. Non eliminare pause o attività in silenzio. Rifiutare una modifica conserva il piano precedente e segnala eventuali conflitti rimasti.
- Stessi dati confermati e stesse preferenze producono lo stesso piano. Il modello linguistico non modifica direttamente agenda o stato di avanzamento.

## 4. Esempio di contratto e fonti

Esempio sintetico di ingresso ricevuto il 10 dicembre 2026 da uno screenshot in italiano.

> Fisica. Martedì 15 dicembre 2026 verifica sui tre principi della dinamica. Ripassare le pagine 125–148. Per gli esercizi 31 e 32 vi comunicherò la scadenza.

La verifica e gli esercizi hanno scadenze distinte. L’esempio mostra due bozze, non un modello dati definitivo.

```json
{
  "sourceId": "src-demo-01",
  "drafts": [
    {
      "kind": "EXAM",
      "subject": "Fisica",
      "title": "Tre principi della dinamica",
      "dueDate": "2026-12-15",
      "dateEvidence": "Martedì 15 dicembre 2026",
      "pages": {"from": 125, "to": 148},
      "status": "TO_CONFIRM"
    },
    {
      "kind": "HOMEWORK",
      "subject": "Fisica",
      "title": "Esercizi 31 e 32",
      "dueDate": null,
      "dateEvidence": null,
      "issues": ["MISSING_DUE_DATE"],
      "status": "TO_CONFIRM"
    }
  ]
}
```

**Distinguere due fonti di verità.** Il registro e le comunicazioni documentano cosa è stato assegnato. Le pagine e le schede revisionate sostengono le spiegazioni. Il riferimento a pagina 125 non significa che Passo ne possieda il contenuto. Se manca la pagina, proporre di caricarla. Se due consegne divergono, mostrare entrambe e registrare la scelta dell’utente. Una nuova estrazione non sovrascrive una correzione manuale.

**Caso didattico di riferimento.** Una forza risultante di 20 N agisce su un corpo di 5 kg. Al passaggio «Trova i dati» chiedere di scrivere massa e forza con le unità. Alla richiesta di un indizio proporre «Quale grandezza si misura in newton?». Se lo studente chiede la formula e la scheda la contiene, mostrare F = m × a. Un esempio diverso può usare 12 N e 3 kg. Il risultato del problema originale, 4 m/s², serve come controllo per i test e non compare nel primo indizio.

## 5. Vincoli di qualità e protezione dei dati

| ID | Vincolo | Verifica proposta |
|---|---|---|
| RN01 | Web app in italiano, Safari su iPad e browser desktop. Layout leggibile in verticale e orizzontale, tastiera e touch, focus visibile, testo al 200%, stato comprensibile senza colori. | Percorrere una sessione con tastiera e VoiceOver. Verificare assenza di contenuti tagliati. Valutare lettura vocale locale con alternativa testuale. |
| RN02 | Timer nascosto per impostazione iniziale, pause libere, nessuna penalità. Il ripristino non presume che il tempo passato a schermo chiuso sia tempo di studio. | Chiudere durante una pausa e riaprire il giorno dopo. |
| RN03 | P0 locale senza telemetria di terzi o invio di documenti. Esplicitare limiti di persistenza, quota, cancellazione del browser e perdita del dispositivo. | Ispezionare rete e archivi. Simulare assenza di rete e spazio esaurito, senza dichiarare salvati dati persi. |
| RN04 | P1 isolato dai dati locali reali. Solo campioni sintetici autorizzati per l’esperimento. Chiavi dei fornitori fuori dal client. Nessun testo scolastico, foto, nome o prompt integrale nei log. | Tracciare cosa lascia il dispositivo. Verificare che disattivare l’AI blocchi le chiamate e che i dati P0 non siano raggiungibili dal laboratorio. |
| RN05 | Documenti e risposte AI sono input non fidati. Validare struttura, date e riferimenti, ignorare istruzioni incorporate nelle pagine e impedire azioni autonome. | Un documento che chiede di modificare il piano non produce mutazioni. Una pagina citata inesistente rende la risposta inutilizzabile. |
| RN06 | Obiettivi provvisori su iPad di riferimento da specificare. Apertura di una sessione locale già caricata entro 1 s e ricalcolo di 30 attività entro 2 s nel 95% delle prove. | Descrivere dispositivo, numero di prove e metodo. Durante l’elaborazione AI consentire annullamento e alternativa manuale. |
| RN07 | Contabilizzare separatamente estrazione, recupero, generazione, eventuali retry e archiviazione. Soglia esplorativa di 3 €/studente/mese per l’AI. | Simulare uso leggero, tipico e intenso con volumi dichiarati. Evidenziare costo per operazione e impatto del superamento della soglia. |

Prima di usare materiali reali di minori con servizi esterni, richiedere una revisione dedicata di finalità, autorizzazioni, diritti sui materiali, ruoli, conservazione, cancellazione e condizioni dei fornitori. Disegnare fin da ora i confini dei dati. Nessuna dichiarazione di conformità o efficacia clinica è implicita nella bozza.

## 6. Scenari di accettazione prioritari

| Test | Dato / quando | Risultato atteso | Requisiti |
|---|---|---|---|
| T01 | Senza rete, configurare blocchi da 25 minuti, inserire fisica e aprire la scheda locale | Piano e indizi utilizzabili. Nessuna richiesta a servizi AI | RF01, RF02, RF04, RF09 |
| T02 | Importare due volte la fonte di esempio dopo aver cambiato il titolo | Due bozze in totale. Titolo corretto conservato. Gli esercizi non ereditano il 15 dicembre | RF03, RF12, RF13 |
| T03 | Disponibilità 15:00–16:30. Matematica 25 min, pausa 5, fisica 25, pausa 5, storia divisibile 20, margine 10. Fisica dura 20 min in più | Finisce alle 16:15. Dopo la pausa restano 10 min per storia. Proporre di riprogrammare gli altri 10 solo se compatibile con la scadenza. Nessun cambio senza conferma | RF04, RF05 |
| T04 | Alla fase 2 aprire un indizio, mettere in pausa e chiudere | «Riprendi» riapre la fase 2 con lo stesso aiuto. Nessuna soluzione anticipata | RF06, RF07, RF08 |
| T05 | Il registro cita un capitolo assente e lo studente chiede un formulario | Segnalare le pagine mancanti. Nessuna attribuzione inventata. Offrire una scheda curata chiaramente distinta | RF09, RF14, RF15 |
| T06 | Caricare una scheda sintetica con F = m × a, chiedere un formulario e un indizio | Formula coerente, riferimento apribile alla pagina corretta, primo aiuto senza esito numerico del problema | RF14, RF15 |
| T07 | Il modello va in timeout a metà sessione | Indizio locale ancora disponibile, progresso intatto, nessun duplicato al nuovo tentativo | RF08, RF16 |
| T08 | Scrivere una nota privata e una domanda al tutor. Mostrare il riepilogo famiglia. Eliminare poi la fonte | Nota e domanda assenti dal riepilogo famiglia. Originale, estratti, indice e contenuti derivati eliminati o invalidati secondo la politica descritta. Nessun riferimento ingannevole | RF10, RF11 |
| T09 | Due screenshot danno date diverse alla stessa verifica | Mostrare il conflitto, mantenere la data già confermata fino a rettifica esplicita, evitare due verifiche in agenda | RF03, RF13 |

### Validazione prima di estendere il prodotto

- **Qualità AI.** Preparare almeno 20 esempi sintetici con correzione attesa, inclusi date relative, più materie, foto sfocate e duplicati. Misurare esattezza per campo, omissioni, dati inventati, tempo totale di revisione e quota di indizi supportati dalla fonte. Far controllare le formule da un tutor. Bloccare la prova se il sistema conferma scadenze da solo o inventa riferimenti presentati come verificati.
- **Utilità.** Ipotesi di pilota locale con cinque famiglie e due tutor dopo le verifiche di tutela. Una settimana di osservazione e tre di utilizzo su carichi comparabili. Registrare volontariamente minuti di preparazione e assistenza, riprese autonome, fatica da 1 a 5 e desiderio di continuare. Confrontare anche il tempo di inserimento manuale e assistito usando materiale sintetico.
- **Decisione.** Considerare un secondo pilota se almeno tre ragazzi vogliono proseguire e nelle stesse famiglie cala l’affiancamento senza aumento della fatica riferita. Se l’importazione richiede più tempo del manuale, rivederla prima di ampliare il canale. Il campione orienta il design e non dimostra efficacia.
