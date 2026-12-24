# CR-003 · I9 «Regole e prova iniziale» · Rapporto

23 dicembre 2026 · Terza iterazione del tutor adattivo (I7–I15). Revisione di partenza `b6b2e57` (I8, PR 33). Tutto in
locale con dati sintetici: nessuna chiamata a un modello, nessun deploy, nessun dato di famiglia.

## Cosa può fare lo studente

In «Cosa sto imparando» la competenza scelta, o già provata, mostra **«Il prossimo passo»**: una proposta sola, con il
motivo. La proposta dipende dalle prove fatte e da come ci è arrivato.

- **Prova iniziale.** Senza prove precedenti propone due domande brevi, della stessa difficoltà, una alla volta. Si può
  saltare o chiudere a metà.
- **Un errore riconoscibile.** Se il risultato corrisponde a un errore tipico, Passo chiede: «Può essere andata così: hai
  moltiplicato la forza per la massa?». Conta solo se lo studente conferma.
- **Rivedi.** Da «Le mie prove» si corregge una risposta o si dice com'è andata. La proposta si ricalcola subito.

Il giorno proposto è un suggerimento: l'esercizio si può sempre fare subito.

## Le regole

Funzione pura in `passo_core/domain/adapt.py`. Si applica la prima regola pertinente.

| N. | Evidenza | Proposta | Quando |
|---|---|---|---|
| 1 | ultima risposta da sistemare o dati contraddittori | chiarire, oppure una breve verifica | subito |
| 2 | nessuna prova | prova iniziale; se saltata, l'esercizio a passaggi | subito |
| 3 | stesso errore confermato in due delle ultime tre prove, ultima compresa, in giorni diversi | spiegazione diversa, domanda su un prerequisito, stesso livello | dopo 1 giorno |
| 4 | ultima risposta errata o parziale | esercizio diverso, stesso livello | dopo 1 giorno |
| 5 | giusta con un aiuto | variante con aiuti chiusi ma disponibili | dopo 1 giorno |
| 6 | giusta, aiuti non indicati | chiedere come, oppure una breve verifica | subito |
| 7 | riuscite autonome consecutive in almeno due giorni | una sfida, contata a parte; al livello massimo un'altra situazione | dopo 3 o 7 giorni |
| 8 | prima riuscita autonoma | variante in un altro giorno | dopo 1 giorno |

Una sfida non riuscita lascia il livello com'è. Il livello superiore si consolida con due riuscite autonome in giorni
diversi.

## Modifiche

- **Contenuti**: 20 esercizi brevi in `content/varianti.json` (10 varianti e 6 sfide sulle tre competenze, 4 domande sui
  due prerequisiti). Non compaiono nell'elenco di Studio. Errori tipici e spiegazioni alternative scritti a mano.
- **Core**: `domain/adapt.py`, decisioni in `learning.py`, `PUT /v1/profiles/{id}/learning/skills/{skill}/check`.
- **Database**, migrazione `0017_adaptation`: tabella `app.skill_check` (prova iniziale iniziata o saltata) e conferma
  dell'errore sul tentativo. Le proposte non si salvano, quindi non possono restare indietro rispetto ai dati.
- **Web**: `NextStep.tsx`, `PastAttempt.tsx`, domanda sull'errore in `AttemptCard.tsx`.
- **Correzione a I8**: «0.004 m/s²» veniva letto anche come 4 e risultava giusto. Ora è errato.

## Scelte da confermare

- **Riuscite autonome consecutive**: la CR dice «due ultime prove in giorni distinti». Qui basta che la serie copra due
  giorni. Così un esercizio in più nello stesso giorno non fa perdere la sfida.
- **Sfida dopo 3 giorni**, non subito: segue gli intervalli 1, 3, 7 della CR. Lo studente può anticiparla.
- **Per un nuovo obiettivo la prova iniziale viene prima dell'esercizio di I7**, che si apre saltandola.

## Prove di accettazione

| Prova | Cosa verifica | Esito | Dove |
|---|---|---|---|
| AL07 | sequenza della sezione 6: 3/3 giuste, 2/3 autonome, una con formulario, poi la sfida | superato | `test_al07_section_6_*`, e2e AL07 |
| AL07 | dato mancante il giorno 2: 1/2 autonome note, 1 mancante, nessuna sfida | superato | `test_al07_section_6_from_saved_attempts` |
| AL07 | due riuscite nello stesso giorno non sbloccano la sfida | superato | `test_al07_missing_autonomy_and_same_day_*` |
| AL08 | stesso errore in due giorni: spiegazione diversa; un errore solo no; la rettifica ricalcola | superato | `test_al08_*`, e2e AL08 |
| AL09 | 300 storie casuali in ordine diverso e con ripetizioni: stesso risultato; nessuna spesa AI registrata | superato | `test_al09_*` |
| Tabella | 24 casi parametrizzati sulle regole e sulla sfida | superato | `test_rule_table` |
| Prova iniziale | due domande, salto, ripetizione, ricarica | superato | `test_initial_check_*`, e2e |
| Isolamento | un'altra famiglia riceve 404; nessuna soluzione nella risposta | superato | `test_decisions_and_checks_are_isolated_*`, `test_ti.py` |
| Compatibilità | da 0016 a 0017, ritorno, di nuovo 0017 | superato | `test_migration_0017_and_rollback` |

Interfaccia in Chromium: axe senza violazioni, nessuno scorrimento orizzontale a 810×1080, 1080×810 e 390×844.

## Regressione

| Comando | Esito |
|---|---|
| `make check` | superato |
| pytest completo (con Supabase Auth locale), in due parti parallele | 505 superati |
| vitest | 69 superati |
| Playwright Chromium su server di sviluppo, completo | 85 superati, 2 saltati (prove senza rete, solo sulla build) |
| Playwright Chromium sulla build: I7, I8, I9, I4 e fase 4 | 22 superati, comprese le prove senza rete |
| `make eval` (replay, nessuna spesa) | superato |
| Playwright WebKit | non eseguito in locale; lo esegue la CI della PR |
| Safari su iPad e telefono veri, VoiceOver | non eseguito |
| Prova con uno studente | non eseguita, prevista dopo I10 |

Due prove e2e di I7 e I8 sono state adattate al nuovo percorso: saltare la prova iniziale e la domanda sull'errore.

## Limiti

- La proposta si vede solo in «Cosa sto imparando». In Oggi arriva con I10.
- Serve la rete per leggere la proposta e per rivedere una prova passata.
- Esercizi, errori tipici e spiegazioni non sono stati rivisti da un tutor.
- La spiegazione facoltativa dello studente dopo la prima riuscita (regola 8) non è richiesta: non c'è ancora dove usarla.
- Le verifiche in agenda non anticipano ancora il giorno proposto: è I13.

## Attivazione e ripristino

Servono le migrazioni `0015`, `0016` e `0017`, applicabili insieme con un solo avvio. Senza, il codice può già andare
online: gli esercizi funzionano come prima, senza proposta e senza domanda sul risultato. Vale anche se manca solo la
`0017`.

Ripristino: `alembic -c db/alembic.ini downgrade 0016_attempts` e codice della revisione `b6b2e57`. Si perdono solo le
scelte sulla prova iniziale; tentativi e risposte restano.

## Procedura demo

1. `make up migrate seed`, poi `localhost:5173` con `profilo-a@passo.test`.
2. Studio › «Cosa sto imparando» › scegli «Ricavare l'accelerazione» › «Inizia la prova».
3. Rispondi `54 m/s²`, conferma l'errore ipotizzato e di' «Da solo». «Vedi il prossimo passo» porta alla domanda 2.
4. Rispondi `7 m/s²`, «Da solo». La proposta diventa «una prova in un altro giorno».
5. Apri «Le mie prove» › «Rivedi» e cambia una risposta: la proposta si ricalcola.

Le sequenze su più giorni sono nelle prove e2e AL07 e AL08, che spostano indietro le date delle prove sintetiche.

Prossima iterazione: **I10 · Allenamento 3–8–4**. Non iniziata.
