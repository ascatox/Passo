# Specifica tecnica per B01–B07

## Confini locali

React chiama solo passo-core. Core scrive il dominio, avvia i job e restituisce lo stato. Il worker riceve solo un jobId tramite pgmq, ottiene da core i byte consentiti, invoca passo-ai privato e comunica a core il risultato. AI non ha accesso al database. La cartella synthetic è una fonte di test di sola lettura. Il frontend riceve solo PNG e metadati pubblici. I file .replay.json e .txt non sono parte del bundle web. L’adattatore replay usa l’hash per selezionare la risposta sintetica. Non si tratta di una registrazione di un modello reale.

## Persistenza e isolamento

- Schemi applicativi app, ingest, lab. Chiavi UUID. Versione intera crescente sulle bozze. Per famiglia mantieni univoci hash della fonte, chiave operazione e impegno per bozza. Usa chiavi esterne composte con household_id per impedire relazioni tra famiglie. Le bozze manuali hanno source_id nullo e ID proprio.
- In locale prepara due identità fittizie con mapping verificato dal server, mai un household_id stabilito dal browser. Risolvi la membership prima dell’accesso alle tabelle di famiglia con una funzione limitata all’identità autenticata. Senza membership attiva rifiuta la richiesta.
- Ruoli separati per migrazioni, core e worker. RLS forzata e policy di lettura e scrittura. Il ruolo runtime non possiede le tabelle e non ha BYPASSRLS. Imposta il contesto con set_config locale alla transazione. Senza contesto nessuna riga e nessuna scrittura. TI07 deve provare il riuso della stessa connessione dopo commit e rollback.
- Il worker può acquisire soltanto job dalla coda tramite funzioni circoscritte, senza SELECT generale. Per la presa in carico definire un ruolo interno autorizzato alla sola tabella dei job con policy esplicita, funzioni con search_path fisso e EXECUTE revocato a PUBLIC. Assegna un token di tentativo e una scadenza. Core rivalida job, token, famiglia e stato prima di leggere la fonte o salvare i risultati. Non tenere aperta una transazione durante la chiamata AI.

## API pubblica proposta

Prefisso /v1. Errori application/problem+json con code stabile, senza dati originali. 404 per risorsa di un’altra famiglia. Includere esempi validabili in OpenAPI. Le operazioni di creazione richiedono Idempotency-Key per famiglia e operazione. Stesso corpo restituisce la stessa risorsa. Chiave riusata con corpo diverso produce 409.

| Operazione | Dati ed esito |
|---|---|
| GET /catalog | Elenco ID opachi consentiti, nome e anteprima accessibile tramite GET /catalog/{caseId}/image. Nessun path passato dal client. |
| POST /imports | Corpo {"caseId":"A"}. Verifica hash sui byte server prima di accodare. 202 con importId e stato, 422 per caso ignoto o hash difforme. Un import già riuscito restituisce 200 con risultato esistente. |
| GET /imports/{id} | Soltanto lettura. Restituisce stato, eventuali errori e bozze aggiornate. Polling 1 s poi 2 s, stop dopo 90 s con accesso al manuale. Un timeout del browser non crea un secondo job. |
| DELETE /imports/{id} | Annullamento idempotente. Il risultato tardivo non crea bozze. |
| POST /drafts | Inserimento manuale, anche incompleto. Nessun impegno implicito. |
| PATCH /drafts/{id} | Corregge campi e segna provenienza USER. If-Match sulla versione. 412 se obsoleta. |
| POST /drafts/{id}/confirm | Conferma esplicita atomica con creazione di un solo impegno. Se mancano materia, tipo, titolo o scelta della scadenza, 422. UNKNOWN rimane da chiarire nello sprint. |
| POST /drafts/{id}/discard | Scarta la bozza senza creare impegni. |
| POST /trials e PATCH /trials/{id} | Inizio e fine prova, caso, metodo, durata, correzioni, esito, tentativi e costo. |

## Risposte AI e errori

POST privato /internal/v1/extract. Input con jobId, attempt, receivedOn, MIME e byte autorizzati. Restituisce output conforme ai due file replay, con metadati separati per versione schema, modalità, numero tentativo, latenza e consumi. Nessun campo di conferma generato dal modello. Pydantic con extra vietati a ogni livello e unione discriminata su due.value.kind.

- Fino a 20 bozze, slot unici 0–19. kind, subject, title, due, pages ed exercises sono campi con value e basis. EVIDENCE implica valore e almeno una citazione non vuota con page_index valido. INFERENCE richiede valore e inference_note. MISSING richiede null ed elenco evidence vuoto. Le immagini restano da confermare anche se il testo coincide.
- Tipi EXAM, HOMEWORK, STUDY, OTHER. KNOWN implica data ISO valida ed eventuale orario 00:00–23:59. UNKNOWN indica che la data è da chiarire. NONE significa che non è prevista. Questi ultimi due stati vietano data e ora. Pagine positive ordinate, massimo 200 pagine. Esercizi come lista di stringhe.
- Test negativi obbligatori con copie mutate. Includi 29:59, 24:00, 2026-02-30, UNKNOWN con data, KNOWN senza data, EVIDENCE senza citazione, INFERENCE senza nota, MISSING con valore, pagina fuori intervallo, intervallo invertito, status estraneo, slot duplicato, 21 bozze. In caso di invalidità non materializzare bozze parziali.

## Concorrenza e ripresa

QUEUED → RUNNING → READY, FAILED oppure CANCELLED. Creazione e invio pgmq nella stessa transazione. Consentire un solo job attivo per fonte. Retry transitorio fino a tre tentativi con attesa crescente. Se un job è terminale riconsegnato, archiviare il messaggio senza richiamare l’adattatore. Per un nuovo tentativo esplicito dopo errore terminale usare una nuova chiave, collegata all’operazione precedente.

Core salva risultato, bozze e stato READY in un’unica transazione, poi il worker archivia il messaggio. Prima del commit una caduta può ripetere la chiamata. Traccia ogni tentativo, senza presumere costo zero per una futura chiamata reale di esito incerto. Dopo il commit la riconsegna non cambia il risultato. Scarta risposte di tentativi superati o annullati. Nel primo sprint reimportare significa riaprire lo stesso risultato. Non usare il titolo modificabile come identità né fondere documenti simili. Riestrazione forzata e riconciliazione semantica restano successive.
