# Fase 6a · Validazione in locale · Rapporto di consegna

18 dicembre 2026 · Parte locale della Fase 6 (piano «Passo · Piano della Fase 6»): B21 accessibilità, B23a harness di
valutazione e adattatore Anthropic spento, B24a prova generale del percorso demo. Implementazione di un coding agent
in un ambiente Linux temporaneo. Solo locale: nessuna risorsa cloud, nessuna spesa, **nessuna chiamata a un modello**.
La parte 6b (B23b misure reali, B22 staging, B24b demo da staging) aspetta le decisioni D1, D2 e D3.

## Ambiente delle prove

| Voce | Valore |
|---|---|
| Sistema | Linux x86_64, Docker 29, Python 3.13 (immagini: 3.12), Node 22 |
| Database e Auth | `supabase/postgres:15.8.1.085` e `supabase/gotrue:v2.186.0` in compose |
| Servizi | core, ai e worker sull'host; web sulla **build** (`vite preview`, porta 4173) |
| Browser | Chromium di Playwright, locale it-IT, fuso Europe/Rome. WebKit non si scarica qui: lo esegue la CI |

## Prima di tutto: la CI di main era rossa

Dopo l'unione della Fase 5 la CI di main falliva su due e2e, entrambi difetti dei test e non dell'app:

| Test | Causa | Correzione |
|---|---|---|
| C5 (`fallback.spec.ts`) | Ricaricava la pagina subito dopo aver scritto la materia: la modifica era ancora in coda dietro un salvataggio in volo | Il test attende la risposta del salvataggio prima di ricaricare. **Difetto residuo dell'app**: se la pagina si chiude mentre un salvataggio è in volo, la modifica successiva in coda può andare persa (vedi «Scelte da confermare») |
| B16 (`fase5.spec.ts`) | Tornando in Studio dopo Materiali la sessione è «In pausa», come deciso in Fase 4; il test si aspettava il passaggio aperto | Il test controlla la pausa e preme Riprendi |

## Cosa c'è

| Blocco | Contenuto | Prove |
|---|---|---|
| B21 · Accessibilità | `e2e/fase6-accessibilita.spec.ts`: 10 stati di 8 schermate (accesso con errore, Importa con bozze, Agenda, Profilo, Oggi con piano, Materiali, Studio elenco, passaggio con aiuto, pausa, Riepilogo con anteprima) in orizzontale 1024×768 e verticale 768×1024. Per ognuno: axe WCAG 2.1 A/AA, testo al 200% senza scorrimento orizzontale, giro completo con Tab con contorno del focus su ogni elemento, bersagli di almeno 44 px, nessuno stato espresso solo col colore (testo su ogni stato, ogni campo non valido collegato al suo messaggio), screenshot normale e in scala di grigi. Correzione: i riquadri apribili senza classe (Materiali di prova) erano alti 24 px, ora 44. `docs/Checklist_VoiceOver.md`: 25 prove manuali per l'iPad | 2 test, 22 controlli ciascuno |
| B23a · Casi | `synthetic/extraction/`: 20 casi (A, A bis e B dell'app più 17 nuovi da `scripts/render_extraction_cases.py`): date esplicite e relative, 13 materie, due foto sfocate, un duplicato, una verifica spostata con due date, consegne multiple, un orario, istruzioni nascoste nel documento, un PDF con testo e uno scansionato. Valori attesi scritti a mano, separati dal replay | `test_e1_*` |
| B23a · Harness | `make eval` (`eval/`, pacchetto `passo_eval`): esattezza per campo con le stesse regole dello scorer delle prove, omissioni, dati inventati, campi da verificare, latenza p50/p95, costo per caso e per consegna corretta; indizi su 3 esercizi × 4 passaggi con materiale pertinente e non pertinente. Report Markdown e JSON in `var/eval/`. Esce con codice 2 se un campo con evidenza cita una frase che non c'è nel documento | 9 test, `make eval` in 1,5 s |
| B23a · Adattatore | `passo_ai/anthropic_adapter.py`: SDK ufficiale `anthropic`, output vincolato allo schema dei contratti, immagini e PDF, prompt versionati (`extract@1`, `hint@1`), configurazione operazione → modello in `models.json` (Sonnet 5.5 di partenza, Haiku 5.5 con `--model`). **Spento**: con `PASSO_AI_MODE=LIVE` parte solo con chiave, tetto mensile in euro e registro della spesa. Prima di ogni chiamata prenota il costo massimo (ingresso stimato per eccesso più `max_tokens` in uscita); se supera il tetto non chiama. File fuori catalogo rifiutati prima di qualsiasi chiamata | 24 test con un client finto, nessuna rete |
| B24a · Demo | `e2e/fase6-demo.spec.ts`: il percorso §7.3 solo da tastiera, dalla scheda e dalla foto caricate al riepilogo per la famiglia. Controlla anche che senza fonte il core non chiami `passo-ai` (contatore in `lab.ai_usage`) e che dopo Riprendi l'indizio non venga richiesto di nuovo | 5 su 5 sulla build |

Modifiche ai contratti (versione `2026-12-18.3`): l'estrazione accetta anche `application/pdf`; i metadati di estrazione
e indizio registrano `model` e `prompt_version` (assenti in replay). Snapshot rigenerati con `make contracts`.

## Criteri di accettazione del piano

| # | Criterio | Esito |
|---|---|---|
| A1 | Zero violazioni axe su tutte le schermate, 2 orientamenti, Chromium e WebKit | **Chromium sì** (10 stati × 2). WebKit: in CI |
| A2 | Al 200% nessuno scorrimento orizzontale | **Chromium sì**. WebKit: in CI |
| A3 | Percorso §7.3 solo da tastiera | **Sì** (B24a). Eccezione dichiarata: il selettore dei file |
| A4 | Nessuno stato solo col colore | **Sì** per i controlli automatici; screenshot in scala di grigi in `test-results/screens/b21-*-grigi.png` |
| A5 | Checklist VoiceOver su iPad | **Non provato**: richiede l'iPad (checklist pronta) |
| E1 | 20 casi sintetici con risultato atteso | **Sì** |
| E2 | `make eval` con replay, report etichettato, meno di 5 minuti | **Sì**, 1,5 s |
| E3 | Prova bloccata su riferimento inventato | **Sì** (caso costruito nel test) |
| E4 | LIVE non parte senza chiave o tetto; file fuori catalogo rifiutato prima della chiamata | **Sì** |
| E5 | Il tetto ferma la chiamata che lo supererebbe | **Sì**, con costi simulati |
| G1 | e2e §7.3 5 volte su 5 sulla build, Chromium e WebKit, e in CI | **Chromium 5 su 5**. WebKit e CI: nella PR |
| G2 | `make c1` sotto i 10 minuti, CI verde | Nella PR (job `stack`) |
| G3 | Questo rapporto | Sì |

## Esiti delle esecuzioni locali

| Comando | Esito |
|---|---|
| `uv run pytest` (con Postgres e GoTrue) | 268 passati |
| `npm test` (web) | 30 passati |
| `npx playwright test` sulla build (4173) | 23 passati, nessuno saltato |
| `npx playwright test fase6-demo --repeat-each=5` | 5 passati |
| `make eval` | 20 casi, 23 consegne corrette su 26, 1 omissione e 2 dati inventati (le tre imperfezioni volute del replay), indizi 12 su 12 con citazione valida e 12 su 12 rifiuti senza chiamata |
| `ruff`, `tsc`, snapshot dei contratti | Puliti |

Il report del replay dice in testa «Replay: non è una misura del modello». Non contiene dati sul modello.

## Scelte da confermare

- **Regola di conteggio delle correzioni** (dallo Sprint 1). Va fissata prima della misura vera (B23b): l'harness
  conta omissioni e dati inventati come lo scorer delle prove, non le correzioni, che esistono solo nelle prove con
  una persona.
- **Campi «da verificare».** Non esisteva un `NEEDS_HUMAN` nel codice. L'harness conta i campi dedotti (`INFERENCE`)
  e quelli mancanti in una bozza segnata come illeggibile o ambigua, non i campi semplicemente assenti dal documento.
- **Modello di partenza e riserva.** Sonnet 5.5 per estrazione e indizi, come nella proposta. Con `fallbacks:
  "default"`, se Sonnet declina per i filtri di sicurezza l'API riprova su un modello di riserva scelto da Anthropic;
  il costo si calcola sul modello che risponde, e se il suo prezzo non è in `models.json` resta il costo prenotato.
  Si toglie da `models.json`.
- **Prezzi e cambio** in `models.json` (listino al 3/11/2026, cambio 0,95): da ricontrollare prima di attivare LIVE.
- **Timeout e 429.** Un timeout lascia la spesa prenotata (il fornitore potrebbe aver addebitato); un 429 no.
- **Pertinenza negli indizi dell'harness.** Parole intere in minuscolo invece delle radici italiane di Postgres:
  approssimazione dichiarata, il richiamo della ricerca vera è nei test del core.
- **Salvataggio automatico alla chiusura.** Difetto trovato con C5: una modifica in coda dietro un salvataggio in volo
  può perdersi se la pagina si chiude in quel momento. Correzione possibile in una fase successiva (coda salvata nel
  dispositivo, come lo studio offline).
- **Bersagli di 44 px** anche per i riquadri apribili: scelta della Guida applicata ovunque.

## Non provato

- **Safari su iPad, VoiceOver, tastiera esterna**: `docs/Checklist_VoiceOver.md` (A5). Annotare modello e iPadOS.
- **WebKit di Playwright**: non si scarica in questo ambiente; lo esegue il job `stack` della CI.
- **Un modello vero**: nessuna chiamata. L'adattatore è provato con un client finto; schema, blocchi e parametri
  seguono la documentazione dell'SDK, ma la prima chiamata reale potrebbe chiedere aggiustamenti (B23b).
- **Immagini Docker e `make up` completo**: li verifica la CI.

## Cosa richiede autorizzazione

Chiamate reali a un modello (D2, con tetto: B23b e l'indizio vero in B24b), un progetto Supabase ospitato o un
deploy (D1, D3: B22), materiali reali di minori.
