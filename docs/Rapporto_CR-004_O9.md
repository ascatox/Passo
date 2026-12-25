# CR-004 · O9 · Trascrizione con un modello esterno

24 dicembre 2026. Un adulto sceglie in Profilo quale modello trasforma la voce in testo, con la chiave della famiglia.
**Nessun fornitore vero è mai stato chiamato**: tutto è provato con un fornitore finto.

## Che cosa fa

- **Profilo › Trascrizione della voce:** OpenRouter, OpenAI o Groq (indirizzi fissi nel server), modello, chiave,
  consenso, password dell'adulto. «Salva e prova», «Cambia», «Togli la chiave». Si rivedono solo fornitore, modello,
  ultime quattro cifre e data.
- **Verifica prima di salvare**, con chiamate gratuite: la chiave è accettata, il modello c'è e, con OpenRouter, è
  nell'elenco senza conservazione (ZDR). Se il fornitore non risponde non si salva niente.
- **In «Ripeti»:** «La voce va a <fornitore> per diventare testo. Passo non la conserva.», anche nelle domande (il
  ripasso veloce non passa da «Pronto?»). Nella rilettura niente punti «incerti»: c'è una riga che lo dice. Chiave,
  credito, limite e modello hanno un messaggio semplice; resta la scrittura a mano.

## Scelte da sapere

- La scelta della famiglia precede il motore locale. Con una chiave che non si legge più (segreto cambiato) la
  trascrizione è **spenta**, anche se c'è il motore locale: la chiave va scritta di nuovo o tolta.
- Il blocco sulla voce delle famiglie vere (`PASSO_ORAL_REAL_VOICE`) vale anche qui. La chiave si può preparare, ma
  finché è spento la voce non parte.
- La chiave è cifrata (AES-GCM, chiave derivata con HKDF, legata a famiglia e fornitore) e letta solo al momento della
  chiamata. La voce non parte verso un fornitore diverso da quello scelto quando il segmento è arrivato.
- Anche «Togli la chiave» chiede la password.
- Tre controlli in più: chiave di 16-400 caratteri stampabili; un modello che sembra una chiave (`sk-`, `gsk_`) è
  rifiutato; la chiave salvata si riusa solo se nel frattempo non è cambiata.
- Nuovi codici: `STT_KEY_REJECTED`, `STT_CREDIT`, `STT_LIMIT`, `STT_MODEL`.
- **Fornitore finto:** un piccolo server dentro la prova e2e (porta 8290). Il core lo usa con
  `PASSO_STT_REMOTE_BASE_URL`, che fuori da local/test si ignora. In compose (`compose.ci.yaml`) il core lo raggiunge
  con `host.docker.internal`. In locale serve avviare il core con
  `PASSO_STT_REMOTE_BASE_URL=http://127.0.0.1:8290`. La prova si ferma prima di salvare se il core non dichiara il
  fornitore di prova.

## Privacy

Vedi la nota in [CR-004_Progetto.md](CR-004_Progetto.md). «Non conserva» con OpenRouter è ciò che il fornitore dichiara.
L'informativa per le famiglie vere con il nome del fornitore **non è scritta**.

## Migrazione

`0026_oral_stt`: tabella `app.oral_stt` (RLS, cancellazione della famiglia, reset), con ritorno. Senza, tutto resta come
prima e le rotte danno 404.

## Prove

| Prova | Come | Esito |
|---|---|---|
| forma delle richieste, errori, nessuna chiave nei log, cifratura | `test_oral_stt_remote.py` (MockTransport) | superate |
| password, chiave mai in risposte, log e database, altra famiglia, precedenza, blocco voce vera, erase, 0026 | `test_oral_stt.py` su PostgreSQL | superate |
| Profilo, «Ripeti», 390/810/1080 e scuro, axe | `cr004-o9-trascrizione.spec.ts`, fornitore finto | Chromium 7 su 7; WebKit 6 e 1 saltata (microfono) |
| O1, demo O8, documenti, tema, telefono | Chromium | 20 superate, 1 saltata (motore vero) |
| O1 e O8 | WebKit | 11 superate, 6 saltate |
| pytest completo | una volta | 862 superate, 4 fallite, 1 saltata; le 4 erano elenchi di tabelle nelle prove di migrazione, corretti e rilanciati |
| `make check` | | superato |

Screenshot in `passo/cr-004-o9/` (Chromium).

## Non provato

- Nessuna chiamata a OpenRouter, OpenAI o Groq: forma delle risposte, codici di errore, qualità in italiano, accettazione
  di webm e mp4, lingua di `gpt-transcribe` e permessi delle chiavi limitate vengono dalla specifica, non da una prova.
- La CI con compose (core in contenitore verso il fornitore finto sull'host): provato solo che un contenitore raggiunge
  l'host con `host-gateway`.
- iPad vero, Supabase, Render, voce vera, studenti.
