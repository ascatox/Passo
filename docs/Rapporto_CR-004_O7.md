# CR-004 · O7 · Mappa di ripasso

24 dicembre 2026. Dopo la prova i punti si vedono come mappa o come elenco, con i collegamenti che le fonti
sostengono. Chi l'ha tra i propri strumenti può guardarla anche prima di ripetere. Nessun voto.

## Che cosa fa

- «Vedi la mappa» dal riscontro, dalla schermata del testo e da una prova conclusa. Mai mentre si registra o con una
  domanda in attesa: in «Interrogami» il pulsante diventa «Smetti le domande e vedi la mappa» e salta quella domanda.
- «Mappa» ed «Elenco»: stessi punti, stessi stati (a parole e con una forma), stessi collegamenti scritti, stesse
  azioni. Cambia solo il disegno degli archi. Su telefono si parte dall'elenco.
- Aprendo un punto: la frase della fonte (o «La frase non è stata conservata»), «Apri la pagina», la frase detta
  dallo studente con il numero della risposta, «Ripeti questo punto».
- Profilo: «Posso usare una mappa mentre ripeto». Non si chiede e non si nomina nessuna diagnosi.
- Con la preferenza, in «Aiutami a ripetere» e prima della prima risposta c'è «Guarda la mappa prima di iniziare»:
  nomi sicuri dei punti e collegamenti, senza frasi e senza stati. La prova registra `tools=[MAPPA]`; una risposta
  senza indizi risulta «con uno strumento consentito» (`ALLOWED_TOOLS`), non «con aiuto».

## Scelte da sapere

- **Quando un collegamento si disegna.** Serve che il punto lo dichiari (`links`) e che una stessa persona, un luogo o
  un termine compaia nella frase di entrambi. La riga dice solo quello («le frasi di entrambi nominano Antonio»):
  nessuna causa o conseguenza. Le date non bastano. Se le frasi non ci sono più (prova chiusa senza testo, fonte
  eliminata), non si disegna niente.
- **Solo il materiale curato ha collegamenti.** Le griglie ricavate con le regole non dichiarano `links`: la mappa
  mostra i punti, senza archi.
- **Mappa guardata dopo la prova** non è registrata come strumento, come già la lettura della pagina nel confronto.
- Nella mappa consentita un titolo che contiene la risposta diventa «Punto 4 (pagina 2)».

## Migrazione

`0024_oral_map`: tabella `oral_pref` (RLS, cancellazione della famiglia, reset) e colonna `oral_session.tools`. Ha il
ritorno. Senza la 0024 la mappa dopo la prova c'è lo stesso; mancano preferenza e strumento (rotte 404).

## Prove

| Prova | Come | Esito |
|---|---|---|
| OR19 | punti, due collegamenti, frase, pagina, risposta, «Ripeti»; senza frasi nessun arco | superata |
| OR20 | tastiera; albero di accessibilità identico tra mappa ed elenco, punti chiusi e aperti; testo al 200% | superata |
| OR21 | preferenza, mappa prima di ripetere, «con la mappa», nessun aiuto | superata |

File: `apps/web/e2e/cr004-o7-mappa.spec.ts`, `tests/integration/test_oral_map.py`,
`services/core/tests/test_oral_map.py`.

- **Testo scritto a mano** in tutte le prove O7: la mappa non dipende dalla voce.
- **Browser:** OR19–OR21 in Chromium e WebKit (5 superate). O1–O6 rilanciate in Chromium: 39 superate, 3 saltate
  (motore vero).
- **A mano:** screenshot in `passo/cr-004-o7/`.

## Limiti

- Nessuna prova su iPad, con uno screen reader vero o con uno studente. «Accessibile» qui vuol dire axe senza
  violazioni, tastiera e albero di accessibilità confrontato.
- Il testo al 200% è provato ingrandendo il carattere di base del browser, non con lo zoom di Safari.
- Con molti collegamenti gli archi si sovrappongono: con 7 punti al massimo restano leggibili, ma l'elenco è più
  chiaro.
- Ritocco: su telefono «Ti è servito?» sta su una riga sua, con le due risposte insieme sotto.
