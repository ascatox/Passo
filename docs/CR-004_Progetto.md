# CR-004 «Ripeti con Passo» · Progetto tecnico

24 dicembre 2026 · Vale per le iterazioni O1–O8, una PR per iterazione, da unire in ordine. Partenza: `debd4bc`.
Descrive le scelte comuni; esiti e limiti stanno in [UX_progress.md](UX_progress.md) e nei rapporti `Rapporto_CR-004_O*.md`.

## Principi

1. **L'audio non tocca mai disco, database, log o coda offline.** Sta nella memoria della scheda finché si conferma o si
   scarta, e nella memoria del core solo mentre viene trascritto. La voce resta sul computer che ospita Passo, salvo che
   un adulto scelga un modello esterno in Profilo (O9): allora va a quel fornitore.
2. **Nessun risultato finto.** Senza motore di trascrizione restano riascolto e testo scritto a mano. Il replay esiste solo
   con `PASSO_ENV=local|test` e si riconosce nell'interfaccia.
3. **Il silenzio non chiude nulla.** Un turno finisce solo con «Ho finito».
4. **Vale solo il testo confermato.** Ogni modifica aumenta la revisione e invalida ciò che si fondava sulla precedente.
5. **Il core verifica, il motore propone.** Ogni osservazione cita concetto, fonte e, se serve, le parole dello studente. Se
   un riscontro manca, l'esito scende a «Da verificare».
6. **Il codice può andare online prima delle migrazioni.** `oral.ready(cur)` controlla con `to_regclass`/colonne; se manca
   qualcosa la funzione si spegne da sola e il resto resta com'è. Mai `SELECT *` su tabelle che cambiano.
7. **Niente dita puntate.** Nessun voto, percentuale, classifica, penalità per pause, accento o esitazioni.

## Attivazione

| Variabile | Dove | Predefinito | Effetto |
|---|---|---|---|
| `PASSO_ORAL` | core | attiva solo in locale e nei test | `1` accende la funzione, `0` la spegne ovunque |
| `PASSO_STT_URL` | core | vuota | indirizzo di passo-stt; vuota = solo riascolto e testo a mano |
| `PASSO_STT_LABEL` | core | «questo computer» | dove avviene la trascrizione, mostrato prima di registrare |
| `PASSO_ORAL_REAL_VOICE` | core | `0` | le famiglie vere possono far trascrivere la voce (anche con un modello esterno); spenta finché le tutele non sono riviste |
| `PASSO_SECRETS_KEY` | core | vuota | dal O9: segreto (almeno 32 caratteri) che cifra le chiavi delle famiglie; vuota = si usa `PASSO_URL_SIGNING_SECRET` |
| `PASSO_STT_REMOTE_TIMEOUT_S` | core | `120` | attesa massima del fornitore esterno di trascrizione |
| `PASSO_STT_REMOTE_BASE_URL` | core | vuota | solo local/test: fornitore finto per le prove; fuori dal locale si ignora |
| `PASSO_STT_MODE` | stt | `LOCAL` | `LOCAL` (faster-whisper) oppure `REPLAY` (solo local/test) |
| `PASSO_STT_MODEL` | stt | `small` | nome o cartella del modello Whisper in formato CTranslate2 |
| `PASSO_AI_ORAL_LIVE` | ai | `0` | dal O3: confronto con il fornitore a pagamento. Spento, nessuna chiamata |
| `PASSO_ORAL_AI_TIMEOUT_S` | core | `30` | attesa massima del confronto |

`GET /v1/features` riporta `oral` (falso se spenta o se manca la migrazione). In staging la funzione resta spenta.

## Componenti

- **`services/stt` (passo-stt)**, nuovo servizio privato sulla porta 8200, con `X-Passo-Service-Token`. Unico endpoint utile
  `POST /internal/v1/transcribe` (corpo = byte audio, `Content-Type` = formato), risposta `{pieces:[{startMs,endMs,text,
  uncertain:[{from,to}]}], language, model, mode, elapsedMs, durationMs}`. Adattatori `WhisperTranscriber` (import pigro di
  faster-whisper, extra opzionale `whisper`, `av<17`) e `ReplayTranscriber`. Un lavoro per volta. Audio solo in memoria.
- **Core** `passo_core/oral.py` (e moduli `oral_*.py`): stato, permessi, revisioni, citazioni. `domain/oral.py` contiene
  regole pure. La trascrizione parte in un piccolo pool di thread: `PUT` del segmento risponde 202 e il client rilegge la
  sessione. Non si usa pgmq perché il messaggio potrebbe portare solo un ID e l'audio andrebbe salvato da qualche parte.
- **Trascrizione esterna (O9)**: `passo_core/oral_stt_remote.py` (OpenRouter, OpenAI, Groq, indirizzi fissi, un solo
  tentativo) e `oral_key.py` (tabella `app.oral_stt`, chiave cifrata AES-GCM). La scelta è della famiglia, precede il
  motore locale e si imposta in Profilo con la password dell'adulto. La chiamata la fa il core, non passo-ai.
- **`services/ai`**: dal O2, operazioni `oral_*`. Il motore predefinito è a **regole locali** (`oral_rules.py`), senza
  rete e senza costi, prudente: nel dubbio «Da verificare». `LIVE` è un adattatore facoltativo sopra lo stesso contratto.
- **Web** `components/oral/*`, `lib/oral/*`: registratore isolato (`recorder.ts`), stato della prova, schermate. `StudyScreen`
  e `TodayScreen` ricevono solo un punto d'ingresso.

## Dati

Tabelle `app.oral_*` con RLS per famiglia come le altre; ogni tabella nuova va in `app.erase_household_data()`,
`passo_db/reset.py` e `test_ti.py`. Migrazioni additive `0019`…, ciascuna con il suo `.down.sql`.

- `oral_session` (id dal client, profilo, materia, argomento, modalità, blocco del piano facoltativo, stato, revisione,
  secondi attivi, scadenza, scelta sul testo). `DISCARDED` è una lapide senza contenuti: un ID scartato non si riusa.
- `oral_turn` (id dal client, ordine, ruolo `STUDENT|TUTOR`, stato `OPEN|CLOSED|CONFIRMED`, revisione, revisione confermata,
  `corrects_turn_id`).
- `oral_segment` (id dal client, ordine, intervallo, formato, `sha256`, stato `PENDING|RUNNING|DONE|FAILED|MANUAL`, token del
  tentativo, testo, incertezze, `unresolved`). Mai i byte.

Una sessione scade 24 ore dopo l'ultima attività; lo sweeper del worker cancella testi e segmenti scaduti. Alla chiusura il
testo si elimina, salvo scelta esplicita «Conserva il testo» (30 giorni, cancellabile prima).

## Regole di concorrenza

- ID idempotenti per sessione, turno e segmento: ripetere lo stesso invio non crea un secondo lavoro.
- Ogni scrittura sul testo porta la revisione; se è superata, `412` come nel resto dell'app e la modifica resta nel client.
- La trascrizione scrive solo se il token del tentativo è ancora quello e la sessione non è scartata: una risposta tardiva
  non cambia nulla.
- Un segmento `RUNNING` oltre il limite (riavvio del core) si legge come `FAILED` e si può rimandare.

## Iterazioni e PR

| | Consegna | Prove |
|---|---|---|
| O1 | registrazione, trascrizione locale, revisione e conferma | OR01–OR03 |
| O2 | materiale, pagine, griglia di 3–7 concetti, ingresso da Oggi | OR04–OR06 |
| O3 | confronto con le regole locali, verifica delle citazioni | OR07–OR09 |
| O4 | riscontro, nuova prova su un punto, contestazione | OR10–OR12 |
| O5 | «Interrogami» e «Aiutami a ripetere», indizi | OR13–OR15 |
| O6 | voce del tutor sul dispositivo | OR16–OR18 |
| O7 | mappa di ripasso e lista equivalente | OR19–OR21 |
| O8 | «Ripasso veloce», ripasso in agenda, condivisione | OR22–OR24 |
| O9 | trascrizione con un modello esterno scelto in Profilo | `test_oral_stt*.py`, `cr004-o9-trascrizione` |

## Privacy della trascrizione esterna (O9)

- Parte solo il segmento audio, dopo «Ho finito», senza testi né nomi. Passo non lo conserva.
- Con OpenRouter si chiedono solo endpoint che dichiarano di non conservare i dati (ZDR) e senza raccolta. Con OpenAI e
  Groq la conservazione segue le condizioni del fornitore, e la schermata lo dice. È ciò che il fornitore dichiara:
  Passo non può verificarlo.
- La voce può contenere nomi e fatti personali. Per le famiglie vere resta spenta finché non si accende
  `PASSO_ORAL_REAL_VOICE=1`: prima serve l'informativa con il nome del fornitore.
- Il consenso (chi e quando) resta solo finché c'è la chiave: non è un registro storico come quello dei documenti.
