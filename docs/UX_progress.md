# Avanzamento del Piano UX

Piano: `Passo_Piano_UX_Claude.md` (21/12/2026, iterazioni I1–I6, CR-001 in appendice). Una iterazione per volta; ogni
iterazione aggiunge qui prove, limiti e la prossima.

| Iterazione | Stato | Dove |
|---|---|---|
| CR-001, prima consegna (parte di I2, anticipata su richiesta del 21/12) | consegnata | [Rapporto_CR-001.md](Rapporto_CR-001.md) |
| I1 · Posso interrompermi senza perdere le scelte | consegnata (21/12) | sezione I1 qui sotto |
| I2 · Dalla prima apertura ai primi compiti | prossima; da completare: i tre stati di Oggi (nessun compito, solo bozze, compiti confermati) e UX04 | — |
| I3 · Accetto un piano senza compilare un modulo | da fare | — |
| I4 · Inizia apre il lavoro giusto | da fare | — |
| I5 · Se salto un compito so come recuperarlo | da fare | — |
| I6 · Acquisizione da fonti diverse (CR-001, seconda consegna) | da fare: allegati, dettatura, AT04 con screenshot, AT06, AT07, AT14 | — |

## CR-001 · prima consegna (21/12/2026)

Già coperto rispetto a I2: pannello «+ Aggiungi» nel contesto corrente, campo unico, riepilogo correggibile, esempi e
modulo dettagliato secondari; AT01–AT03 e AT13 con persistenza reale e replay; doppio invio (AT09), isolamento (AT12),
ritorno a Studio con il testo conservato (AT11); cinque consegne con Invia e una conferma (AT16); ricarica (AT01); la
conferma dei compiti non attiva piani. Dettagli, prove e limiti nel rapporto.

Prossima iterazione allora: I1 (fatta, sotto).

## I1 · Posso interrompermi senza perdere le scelte (21/12/2026)

**Problema riprodotto.** Su Oggi, giovedì 17/12 con Fisica, Inglese e Storia: Fisica a 45 minuti, Inglese esclusa,
Fisica non divisibile, un fissato «Dentista 17:00–17:30». Dopo Agenda e Studio, tornando su Oggi tutto era tornato ai
valori proposti (Fisica 25). UX01 fallisce sulla versione precedente di `TodayScreen.tsx` e passa con la modifica.

**Cosa cambia.**
- `apps/web/src/lib/planDraft.ts`: le scelte del piano in preparazione (inclusa, minuti, divisibile, blocchi fissati,
  «Rifai il piano» aperto) si salvano a ogni modifica nella memoria della scheda (`sessionStorage`, come le bozze in
  `draftStash.ts`), con chiave `passo.planDraft.<utente>.<profilo>.<giorno>`. Il profilo appartiene a una sola
  famiglia, quindi la chiave separa anche le famiglie senza esporre l'id della famiglia al browser.
- Alla rilettura valgono solo le scelte di impegni ancora pianificabili e con la stessa versione. Per questo
  `PlanCandidate` ha un campo nuovo `version` (versione dell'impegno, aggiunta compatibile all'API). Le scelte
  scartate si dicono: «Ho ripreso le tue scelte, tranne Inglese: è cambiata o non è più da pianificare».
- La bozza si cancella dopo un piano accettato, con «Ricomincia» (scarto esplicito), con «Annulla» su «Rifai il
  piano» e all'uscita dall'account. Un errore di rete non tocca la bozza: si riprova con le stesse scelte.
- Una risposta tardiva di un altro giorno resta ignorata (controllo già presente su `day`) e non può ripristinare
  scelte di quel giorno, perché il ripristino avviene una volta sola per chiave.

**Prove** (Chromium 1024×768, stack locale, dati sintetici, nessuna chiamata a pagamento).

| Prova | Come | Esito | Evidenza |
|---|---|---|---|
| UX01 | quattro scelte, Agenda, Studio, ritorno; axe; «Ricomincia» | scelte ritrovate, nessuna violazione, bozza cancellata | `e2e/ux-i1-scelte.spec.ts`, `ux01-scelte.png`, `ux01-ritorno.png` |
| UX02 | altro giorno e ritorno, ricarica, impegno con versione cambiata, uscita e accesso famiglia 2 | il 18/12 ha i valori proposti, il 17/12 le scelte; Inglese scartata e segnalata; famiglia 2 senza alcuna scelta e nessuna chiave rimasta | stesso file, `ux02-famiglia-2.png` |
| UX03 | prima proposta persa per rete, poi riuscita e accettata | scelte intatte dopo l'errore; un solo piano attivo, nessuna proposta in sospeso, nessun ripristino dopo l'accettazione | stesso file, `ux03-dopo-accettazione.png` |
| Unità | `src/lib/planDraft.test.ts` (5 test) | verdi | vitest |
| Versione | `test_at05…` in `tests/integration/test_capture.py`: lo spostamento di una verifica aumenta la versione del candidato | verde | pytest |
| Regressione | pytest, vitest 47, Playwright Chromium 37 + 1 saltato | verdi | locale |

**Limiti.** Vale nella stessa scheda (anche dopo una ricarica), non tra schede o dispositivi diversi, come richiesto
per questa iterazione. La versione nel test UX02 è simulata intercettando la risposta; il cambio reale di versione è
provato in pytest. Non provato su Safari fisico né WebKit locale.

Prossima iterazione: **I2** (i tre stati di Oggi e UX04).
