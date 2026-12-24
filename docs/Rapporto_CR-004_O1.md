# CR-004 · O1 · Ascolto libero e trascrizione

24 dicembre 2026. Da Studio fino al testo confermato. Il confronto con il materiale non c'è ancora (O2–O4) e la
schermata lo dice.

## Che cosa fa

- **Scelta.** Materia (proposte quelle in agenda) e argomento facoltativo. Nessun materiale scelto da solo.
- **Pronto.** Dice dove si trascrive, che cosa resta e che, chiudendo la pagina prima della conferma, la registrazione
  va persa. Il microfono si chiede solo dopo «Inizia a ripetere».
- **In ascolto, in pausa, interrotto.** La pausa chiude il segmento e spegne il microfono. Pagina in secondo piano,
  traccia persa, muto per più di 3 secondi, errore o un pannello sopra la schermata fermano tutto: serve «Riprendi».
  Il silenzio non fa niente. A 10 minuti per parte avvisa e poi mette in pausa. Il tempo è nascosto.
- **Revisione.** Riascolto accanto al testo, punti incerti del motore, nomi, date e negazioni evidenziati e letti anche
  dal lettore di schermo, «Il microfono ha capito male», «Non ho capito questo punto», «Conferma testo».
- **Dopo.** «Voglio correggere la mia risposta» crea una nuova risposta collegata. «Chiudi» o «Ricomincia», con
  «Conserva il testo per 30 giorni» spento all'inizio.

## Avvio, spegnimento, ripristino

- Avvio con trascrizione: `make voce`, poi `make migrate` e `make seed`. Variabili e formati in
  [Sviluppo.md](Sviluppo.md#trascrizione-locale).
- Formati scelti dal browser, il primo che si può registrare e riascoltare: `audio/webm;codecs=opus`, `audio/mp4`,
  `audio/webm`, `audio/ogg`. Serve un contesto sicuro (HTTPS o `localhost`); per l'iPad `make ipad`.
- Spegnimento: `PASSO_ORAL=0` sul core. Senza trascrizione: `PASSO_STT_URL` vuota.
- Ripristino: `alembic downgrade 0018` toglie le tabelle `oral_*` (i testi ancora conservati si perdono).

## Scelte da confermare

- L'audio parte solo con «Ho finito», non a ogni pausa: chi scarta prima non ha mandato niente.
- Con un esercizio aperto, aprire «Ripeti con Passo» lo mette in pausa, perché il tempo non conti due attività.
- «Ripeti» sta in alto in Studio quando non c'è un esercizio aperto, in fondo quando c'è.
- Uscendo da Studio con lavoro non confermato si chiede prima, con il microfono già spento. Il testo già salvato sul
  server resta 24 ore e si ritrova in «Prove a metà».
- Lo scarto di una correzione non ancora salvata lascia la risposta già confermata. Se la correzione è già sul
  server, «Scarta» elimina tutta la prova (non c'è un'operazione per un turno solo).
- L'evidenziazione di nomi, date e negazioni è a regole semplici: aiuta a rileggere, non è completa.

## Prove

Esiti OR01–OR03 e conteggi nella sezione O1 di [UX_progress.md](UX_progress.md).

- **Replay** (la maggior parte): il testo viene da uno scenario, l'audio non è ascoltato dal motore.
- **Motore vero** (Whisper small int8, CPU, voce pico2wave): OR01 da browser con 36 s di traccia, testo dopo 4–5 s.
  Ha scritto «triunvirato» invece di «triumvirato» e «vince» invece di «vinse»: la revisione serve. Si ripete con
  `PASSO_E2E_STT_LOCAL=1` e passo-stt in `LOCAL`.
- **Misure** su tracce di 1, 3 e 5 minuti: [voce-O1.md](valutazione/voce-O1.md) (10,7 s, 61 s, 148 s su 4 core;
  errore sulle parole 6–10%; errori su alcuni nomi). I tempi di analisi non esistono ancora.
- **A mano**: solo gli screenshot, controllati a 810×1080, 1080×810 e 390×844, chiaro e scuro.

## Non provato

- Safari su iPad e app dalla schermata Home nelle due orientazioni; cambio app, blocco schermo, chiamata, perdita di
  rete e permesso revocato su un dispositivo vero. In Chromium il passaggio in secondo piano è simulato.
- WebKit di Playwright (non installato in locale). In CI le prove con il microfono si saltano in WebKit, con il motivo;
  le parti di testo restano attive.
- `compose.ci.yaml`: la configurazione è valida, ma l'immagine non si è costruita qui (rete di Docker). Da verificare
  alla prima esecuzione della CI.
- Voci vere, rumore, accenti, microfono di iPad. Le famiglie vere restano senza trascrizione
  (`PASSO_ORAL_REAL_VOICE=0`) finché le tutele non sono riviste.
