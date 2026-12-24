# CR-004 · O4 · Riscontro e nuova prova

24 dicembre 2026. Dopo il confronto compare «Com'è andata»: poche righe, una sola azione principale, nessun numero e
nessun voto. Si può ripetere un solo punto, contestare un'osservazione e scegliere che cosa conservare.

## Che cosa fa

- Regole pure in `domain/oral_review.py`: al più tre punti spiegati bene, due priorità (contrasto, parziale rilevante,
  non detto rilevante, da verificare), gli altri consultabili, una prossima domanda.
- «Prova una domanda» e «Ripeti solo questo punto»: un turno nuovo con `conceptId`, si valuta solo quel punto.
  «Prima volta» e «Dopo» restano separati. «Non adesso» non lascia traccia nella prova.
- Contestazione (`PUT .../evidence/{id}/contest`): l'esito resta visibile ma non conta per priorità e domanda. Si può
  rettificare il testo, rifare il confronto, togliere la contestazione o chiudere.
- Chiusura: si conservano gli esiti scelti (tutti spuntati, si possono togliere) con titolo, fonte, pagina, sha, data
  e versione della regola, senza frasi. «Conserva anche le frasi per 30 giorni» è facoltativo. «Non conservare niente»
  è possibile. Le prove concluse si riaprono e si eliminano da «Ripeti». Nessun piano e nessuna attività cambia.

## Scelte da sapere

- La prossima domanda preferisce un punto non detto a uno detto a metà, mentre l'elenco delle priorità fa il
  contrario: così il giorno 1 della CR chiede di Filippi. Le due regole stanno in `_priority` e `_ask_order`.
- Rotta aggiunta, non prevista: `DELETE /v1/oral/turns/{id}`, solo per la risposta a un punto («Scarta»).
- L'API conserva solo ciò che riceve in `keepResults` (vuoto: niente). È la schermata a spuntare tutto.

## Migrazione

`0022_oral_review`: `contested` e `contest_note` su `oral_evidence`, tabella `oral_outcome` (RLS, cancellazione della
famiglia, reset). Senza la 0022 non compare il riscontro (`config.review` falso) e O1, O2 e O3 restano come prima.

## Prove

| Prova | Come | Esito |
|---|---|---|
| Giorno 1 (CR §7) | «Asio» corretto, C1 e C3 spiegati, C2 non detto, C4 parziale, domanda su Filippi | superata con trascrizione di prova |
| OR10 | cinque omissioni: due priorità, le altre consultabili, nessun numero | superata |
| OR11 | si ripete solo la conseguenza di Azio: la prima risposta resta | superata |
| OR12 | contestazione, rettifica, ricalcolo, chiusura senza attività | superata |

File: `services/core/tests/test_oral_review.py`, `tests/integration/test_oral_review.py`,
`apps/web/e2e/cr004-o4-riscontro.spec.ts`. In `cr004-o3-confronto.spec.ts` ora si tocca «Vedi il confronto», perché
davanti c'è il riscontro.

- **Trascrizione di prova:** giorno 1 e le prove OR.
- **Motore vocale vero** (modello locale, voce sintetica con 20 secondi di silenzio): il percorso arriva al
  riscontro. Il motore ha scritto «Azio» giusto ma ha sbagliato altre parole («l'epido», «II»): il secondo
  triumvirato risulta «da completare» e Filippi finisce tra gli «Altri punti», perché le priorità sono due.
  Il testo non è stato corretto a mano in questa prova.
- **A mano:** screenshot a 810×1080, 1080×810, 390×844 e tema scuro in `passo/cr-004-o4/`.

## Limiti

- Il riscontro vale quanto il confronto a regole ([confronto-O3.md](valutazione/confronto-O3.md)): un nome trascritto
  male può far sembrare incompleto un punto detto bene. Serve rileggere il testo prima di confermare.
- Fornitore LIVE mai chiamato. Nessuna prova con voci vere o su un iPad. In WebKit passano le prove di O1–O4 che non
  usano il microfono (il microfono finto esiste solo in Chromium).
- Una volta, nei test, la trascrizione è risultata non disponibile. Causa probabile, non dimostrata: un «non pronto»
  del motore restava valido 10 secondi. Ora si ricontrolla dopo 1 secondo.
