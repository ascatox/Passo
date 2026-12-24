# CR-004 · O6 · Voce del tutor

24 dicembre 2026. Le domande e gli indizi si possono anche ascoltare. Il testo resta sempre scritto. Nessuna
migrazione e nessuna modifica al server.

## Che cosa fa

- «Ascolta», «Ferma», «Riascolta» sulla domanda e sugli indizi già aperti. Riascoltare non crea turni né aiuti.
- «Leggi le domande ad alta voce»: spenta all'inizio, salvata sul dispositivo (`localStorage`).
- Solo la sintesi vocale del dispositivo, con voci italiane `localService`. Mai voci di rete: il testo non esce.
- Senza una voce adatta compare una riga e tutto continua per iscritto.

## Scelte da sapere

- **Voce e microfono.** Prima di `getUserMedia` la voce si annulla, si aspetta la fine (al massimo 1 secondo se
  l'evento non arriva) e poi 0,3 secondi. Lo stesso margine vale se la voce è finita da sola. Mentre il microfono è
  in uso i pulsanti sono spenti. Finita la voce il microfono non si riaccende.
- «Pausa» o «Scarta» premuti mentre la voce si sta spegnendo annullano l'apertura del microfono.
- Cambio schermata, pannello sopra, pagina nascosta: la voce si ferma.
- **Safari:** voci caricate in ritardo (evento e tre ricontrolli, fino a 3 secondi); se la fine non arriva, dopo un
  tempo largo si va avanti. **Chrome:** testi lunghi letti a pezzi di circa 160 caratteri. Sono rimedi a difetti noti,
  provati solo con un sintetizzatore finto.

## Prove

| Prova | Come | Esito |
|---|---|---|
| OR16 | ordine degli eventi: parla, annulla, fine, microfono (almeno 0,3 s dopo) | superata, voce e microfono finti |
| OR16 col motore vero | traccia con la sola risposta: il testo non contiene la domanda | superata, vedi sotto |
| OR17 | ferma e riascolta: turni e indizi invariati | superata, voce finta |
| OR18 | senza sintetizzatore e con sole voci di rete: due risposte per iscritto | superata |

File: `apps/web/src/lib/oral/voice.test.ts`, `apps/web/e2e/cr004-o6-voce.spec.ts`.

- **Sintetizzatore finto:** tutte le prove della voce. Registra quando parla e quando si ferma, non emette suono.
- **Motore vocale vero** (Whisper small in locale, traccia pico2wave di 5 secondi): ha scritto «42 avanti Cristo
  Antonio e Ottaviano sconfisse Robruto e Cassio.». La domanda non c'è. Due parole sono sbagliate.
- **Che cosa non dimostra:** la traccia finta contiene solo la risposta, quindi la prova non misura l'eco della voce
  nel microfono. Quello si controlla solo su un dispositivo.
- **Browser:** O1–O6 in Chromium 39 superate e 3 saltate (motore vero, lanciata a parte solo quella di O6). In WebKit
  29 superate e 13 saltate (microfono finto o motore vero).
- **A mano:** screenshot a 810×1080, 1080×810, 390×844 e tema scuro in `passo/cr-004-o6/`.

## Limiti

- Nessuna voce vera ascoltata. Non so come suonano le voci italiane di iPad né se «a.C.» viene letto bene.
- Su iOS la prima lettura può richiedere un tocco: la lettura automatica potrebbe non partire. «Ascolta» resta.
- Se il dispositivo dichiara locale una voce che usa la rete, l'app non può accorgersene.
