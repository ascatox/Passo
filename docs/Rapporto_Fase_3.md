# Fase 3 · Pianificazione · Rapporto di consegna

18 dicembre 2026 · Implementazione di B11 e B12 (Roadmap, fase 3, stima 4,5 giornate) da parte di un coding
agent in un ambiente Linux temporaneo. Solo locale: nessuna risorsa cloud, nessuna spesa, nessuna chiamata a
servizi AI a pagamento. La pianificazione non usa mai l'AI: il planner è deterministico.

## Ambiente delle prove

| Voce | Valore |
|---|---|
| Sistema | Linux x86_64, Docker 29, Python 3.13 (immagini: 3.12), Node 22 |
| Database | `supabase/postgres:15.8.1.085` in compose |
| Supabase Auth | `supabase/gotrue:v2.186.0` in compose |
| Browser | Chromium di Playwright 1.63, viewport 1024×768, locale it-IT, fuso Europe/Rome |
| Servizi | core, ai, worker e Vite avviati sull'host con gli stessi comandi delle immagini; db e auth in compose |

Come nelle fasi precedenti, le immagini Docker dei servizi Python non si costruiscono qui: `make up` completo
resta verificato dal job `stack` della CI.

## Cosa c'è

| Blocco | Contenuto | Prove |
|---|---|---|
| B11 · Planner | `passo_core.domain.planner`, funzioni pure senza database, orologio né AI. `plan_day`: intervalli disponibili meno indisponibilità e fissati, ordine per scadenza (poi ordine di inserimento) oppure ordine scelto, blocchi divisibili della durata preferita, pause, margine visibile a fine giornata, lavoro residuo esplicito. `replan`: selezione per **stato effettivo** (fatto, in corso, da fare), mai per orario; fine giornata e fissati conservati | `test_planner.py`: 19 casi, scritti prima del codice (commit separato), con i valori attesi della Roadmap |
| B11 · Proprietà | Hypothesis su giorni casuali (300 + 300 esempi): stessi input, stesso output e stesso `inputsHash`; nessuna sovrapposizione; fissati invariati; collocato + residuo = richiesto; almeno una pausa tra due attività; nessuna pausa pendente sparita in silenzio | `test_planner_properties.py` |
| B11 · API | Migrazione `0003_planning` (`app.plan`, `app.plan_block`, RLS forzata, un solo piano attivo e una sola proposta aperta per profilo e giorno). Proposta, ripianificazione, accetta, rifiuta, stato effettivo dei blocchi. Una proposta si applica solo con «Accetta»; se nel frattempo il piano attivo è cambiato, 409 `PLAN_STALE` | `test_planning.py` (8 test), TI01–TI05 estesi ai 7 nuovi percorsi |
| B12 · Oggi | Nuova scheda **Oggi**: tempo disponibile, attività da pianificare (durata e «si può dividere»), blocchi fissati, «Proponi il piano». La proposta mostra ora, durata, motivo dell'ordine, lavoro residuo e conflitti; si riordina con Su e Giù, si accetta o si rifiuta. Nel piano accettato: «Ho finito» con l'ora e «Ripianifica dalle», che mostra **cosa cambia** prima di applicarlo | `plan.test.ts` (5), e2e «B12 · T03 da tastiera» e «B12 · T03b» con axe senza violazioni |

### T03 e T03b

| Caso | Atteso (Roadmap) | Risultato |
|---|---|---|
| T03 | Pausa 16:15–16:20, storia fino alle 16:30, 10 minuti residui | Uguale. Il residuo è proposto per il primo giorno libero entro la scadenza; con scadenza oggi diventa un conflitto di scadenza con i 10 minuti mancanti |
| T03b | Indisponibile 16:20–16:35, inglese fissato 16:35–16:50, fine alle 17: pausa 16:50–16:55, 5 minuti di storia, 15 da recuperare | Uguale. Fissato invariato, margine consumato 10 minuti |
| Blocchi in corso | — | Restano con l'inizio effettivo e la durata prevista; se già oltre, finiscono «ora». Il resto parte dopo |
| Pause impossibili | — | Una pausa pendente senza spazio diventa il conflitto `BREAK_NOT_PLACED`, mai eliminata |
| Lavoro effettivo e fissati | — | Un blocco finito dopo l'inizio di un fissato produce `ACTUAL_OVERLAPS_PINNED`; un fissato su un momento non disponibile produce `PINNED_CONFLICT`; fissati sovrapposti: 422 `PINNED_OVERLAP` |

Gli stessi due casi passano tre volte: nel dominio, attraverso l'API su PostgreSQL e nell'interfaccia da tastiera.

## Esiti delle esecuzioni locali

- **172 test Python** (erano 143), compresi i 5 di login reale su Supabase Auth locale. Tutti superati.
- **16 unit test web** (erano 11).
- **15 test e2e Playwright** su Chromium (erano 13), con login reale. axe senza violazioni su proposta e «cosa cambia».
- Ruff, snapshot dei contratti e dell'OpenAPI, tipi TypeScript e build di Vite senza errori.
- Migrazione `0003` provata anche all'indietro: `downgrade 0002_identity_agenda`, `upgrade head`.

## Scelte da confermare

- **Percorsi per profilo.** L'architettura indicava `/plans/{date}`; ho usato `/v1/profiles/{id}/plans/{day}`,
  perché una famiglia può avere più profili. Accetta, rifiuta e stato dei blocchi usano l'id del piano.
- **Durate stimate nel piano.** La durata si sceglie quando si prepara il piano (proposta: un blocco, due per una
  verifica) e resta salvata nel piano, non nell'impegno.
- **Scadenze.** Verifica: la data della preparazione (Fase 2). Compiti e altre consegne con data: il giorno prima.
  Senza data: nessuna scadenza, dopo le attività che scadono.
- **Margine fisso di 10 minuti** a fine giornata, come in T03. Non è ancora una preferenza del profilo.
- **Fissati del giorno.** Si inseriscono nel piano del giorno (lezione, sport). Non sono ricorrenti e non sono
  collegati a un impegno.
- **Pause.** Una pausa ancora «da fare» prima di un blocco completato conta come fatta. Un'indisponibilità
  lunga almeno una pausa vale come pausa; una pausa pendente che non serve più è indicata in «cosa cambia».
- **Residuo.** Proposto per il primo giorno, nelle due settimane successive, con abbastanza tempo libero dalla
  disponibilità settimanale ed entro la scadenza. Non tiene conto dei piani già fatti per quel giorno e non viene
  mai spostato da solo.
- **Ripianificazione sulla disponibilità del piano.** Si usano gli intervalli salvati quando il piano è stato
  proposto. Se la disponibilità cambia, si rifà il piano del giorno («Rifai il piano del giorno»).
- **«In corso».** Il dominio e l'API lo gestiscono; l'interfaccia offre solo «Ho finito». Inizia e Riprendi
  arrivano con la sessione di studio (B13).
- **Formato della data.** Il campo `type="date"` mostra la data nel formato del browser (Chromium di prova:
  12/17/2026). Accanto c'è sempre la data in italiano.
- **Offline.** Invariato (T01', D5): pianificare richiede il backend.

## Non provato

- **WebKit e Safari reale su iPad.** WebKit non è installato in questo ambiente; il job CI lo esegue. I campi
  `type="time"`, il riordino e il focus vanno provati su iPad (`make ipad`) con modello e versione di iPadOS.
- **`make up` con le immagini su questo ambiente.** Da verificare nel job `stack` della CI e con `make c1`.
- **Prove con un vero studente.** Testi, durate proposte e quantità di informazioni nella proposta vanno
  verificati con il tutor (Roadmap, decisioni prima del pilota).
- **Giornate effettive.** Non misurabili per un coding agent in giornate-persona.

## Demo della fase (Roadmap: «Piano accettato esplicitamente, T03 e T03b, uso da tastiera»)

1. `make up migrate seed`, poi accedi come `profilo-a@passo.test`.
2. Profilo: disponibilità del giovedì 15:00–16:30. Agenda o Importa: tre attività senza scadenza (Matematica,
   Fisica, Storia), oppure Esempio A per vedere una verifica con la sua preparazione.
3. Oggi: giorno giovedì 17 dicembre 2026. Matematica e Fisica 25 minuti non divisibili, Storia 20 divisibile.
   «Proponi il piano»: 15:00–16:30 con pause e margine, motivo dell'ordine per ogni blocco.
4. Su e Giù per riordinare, «Rifiuta» per scartare, poi una nuova proposta e «Accetta il piano». Tutto si fa
   con Tab e Invio.
5. «Ho finito» Matematica alle 15:25 e Fisica alle 16:15. «Ripianifica dalle» 16:15, «Mostra cosa cambia»:
   pausa 16:15–16:20, Storia 16:20–16:30, 10 minuti residui. Il piano attivo resta quello di prima finché non
   premi «Accetta le modifiche».
6. T03b: disponibilità 15:00–17:00 con indisponibilità 16:20–16:35 e un blocco fissato «Inglese» 16:35–16:50.
7. Per ripartire: `make reset-trials HOUSEHOLD=fam-1` (cancella anche i piani).

## Cosa richiede autorizzazione

Un progetto Supabase ospitato o un deploy (D1, D3), chiamate reali a un modello (D2), materiali reali di minori.
