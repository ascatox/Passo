# Sprint 1 · Rapporto di consegna

18 dicembre 2026 · Implementazione B01–B07 con le correzioni per la prima demo di
[`revisione-sprint-1.md`](revisione-sprint-1.md) (S1-01…S1-15). Esecuzione da parte di un coding agent
in un ambiente Linux temporaneo. Nessuna chiamata a servizi AI a pagamento, nessuna risorsa cloud, nessuna spesa.

## Ambiente delle prove

| Voce | Valore |
|---|---|
| Sistema | Linux x86_64, Docker 29.9.3, Python 3.13 (immagini: 3.12), Node 22 |
| Database | `supabase/postgres:15.8.1.085` (PostgreSQL 15.8, pgmq 1.4.4, ruoli `anon` e `authenticated` presenti) |
| Browser | Chromium di Playwright 1.63, viewport 1024×768 e 768×1024, locale it-IT |
| Servizi | core, ai e worker avviati con gli stessi comandi delle immagini (`python -m passo_*`) sull'host; database in compose |

**Limite dell'ambiente.** Qui le immagini Docker dei servizi non si sono potute costruire, perché la
rete della sandbox non raggiungeva i registri dei pacchetti dall'interno della build. `make up` completo
(C1) è stato eseguito nel job `stack` della CI con `scripts/c1.sh`, che allega il registro dei tempi.

## Criteri di chiusura

| Criterio | Stato | Evidenza |
|---|---|---|
| C1 | Superato in CI | Job `stack` (ubuntu-latest, run [50316775303](https://github.com/ascatox/passo/actions/runs/50316775303)): `make up` 73 s a freddo con build delle immagini, `make migrate` 7 s, `make seed` 1 s due volte, totale 82 s, sotto i 10 minuti. Il secondo seed riporta solo righe invariate (sotto). Registro `var/c1-*.log` tra gli artefatti |
| C2 | Superato (Chromium) | e2e `import-assisted.spec.ts`: due bozze accanto all'originale, verifica 15/12/2026, pagine 125–148, esercizi con «Data da chiarire» e `MISSING_DUE_DATE`. Screenshot `test-results/screens/c2-caso-a-1024x768.png` |
| C3 | Superato | Stesso e2e, più `test_c2_c3_c4_t02_single_exam_after_reimport`: titolo corretto, conferma della sola verifica, ricaricamento senza perdita |
| C4 | Superato | Reimport: 200 con lo stesso risultato. Doppio tocco: una sola richiesta e la stessa risposta. Conteggi: 1 fonte, 2 bozze, 1 impegno, titolo invariato. Doppio tocco concorrente a livello API: `test_double_tap_50ms_same_key_one_commitment` |
| C5 | Superato | `test_c5_manual_fallback[TIMEOUT|INVALID_RESPONSE|BUDGET_EXCEEDED]`, e2e `fallback.spec.ts`: modulo manuale operativo, bozza incompleta ripresa, stessa chiave senza job duplicati |
| C6 | Superato | `test_c6_unknown_and_altered_samples_rejected_before_ai`: ID assente, B alterato di un byte e percorso `../A.png` danno 422. Zero messaggi in coda, zero chiamate all'adattatore |
| C7 | Flusso superato, misure da eseguire | `test_trials.py` ed e2e: metodo, modalità, durata attiva e totale, correzioni, omissioni, dati inventati, tentativi, costo (replay = 0, noto) e nessuna latenza di modello. Le prove misurate dal fondatore restano da eseguire (sotto) |
| C8 | Superato | Casi negativi dei contratti (22), TI07, privilegi di default, cadute del worker (2 e 1 invocazioni), annullamento concorrente, canarino assente da risposte e log. Esiti nella CI (job `python`) |

Riepilogo delle esecuzioni locali: **104 test Python** (contratti, scorer, OpenAPI, integrazione su
PostgreSQL), **5 unit test web** (salvataggio automatico, cronometro, chiavi), **8 test e2e Playwright**
su Chromium. Tutti superati.

Output del secondo seed:

```
app.household            inserite=0 aggiornate=0 invariate=2
app.actor                inserite=0 aggiornate=0 invariate=2
app.member               inserite=0 aggiornate=0 invariate=2
lab.synthetic_catalog    inserite=0 aggiornate=0 invariate=2
```

## Correzioni della revisione

| Voce | Come è stata applicata | Test |
|---|---|---|
| S1-01 | API interna su porta 8001 mai pubblicata, header `X-Passo-Service-Token`. `ingest.job_context(job, token)` `SECURITY DEFINER` risolve la famiglia. `complete` è idempotente su (job, tentativo) | `test_internal_*`, `test_complete_is_idempotent_per_attempt` |
| S1-02 | Regola per fonte (attivo 202, READY 200, FAILED/CANCELLED nuovo job con `previousJobId`), indici unici parziali, lock sulla fonte | `test_s1_02_*` (10 POST concorrenti: 1 job, 1 messaggio) |
| S1-03 | «Passa al manuale» annulla l'import e registra `methodSwitched`. Scadenza del job a 80 s, sotto i 90 s del polling | `test_s1_03_*`, e2e `fallback.spec.ts` |
| S1-04 | Scadenza del tentativo = now + vt; `BUSY` se un tentativo valido è in corso; tentativo superato `ABANDONED` con costo ignoto; vt configurabile (2 s nei test) | `test_c8_worker_crash`, `test_s1_04_late_complete_after_abandon_is_409` |
| S1-05 | Scenario solo da file di processo (`make demo-fault`), attivo con `PASSO_ENV=local/test`. Timeout immediato. Un solo `ErrorCode` nello snapshot e nel web. Politica: TIMEOUT 3 tentativi, INVALID_RESPONSE 2, BUDGET_EXCEEDED 1 | `test_c5_manual_fallback`, `test_web_error_codes_in_sync` |
| S1-06 | UNKNOWN → `422 DUE_TO_CLARIFY`. Ordine: idempotenza, stato (409 con `commitmentId`), versione (412), completezza. `POST /drafts/{id}/defer`. Chiusura prova con `409 TRIAL_OPEN_ITEMS` | `test_confirm.py`, `test_c7_assisted_replay_trial` |
| S1-07 | Una PATCH in volo per bozza, modifiche fuse, versione dalla risposta, invio keepalive alla chiusura della pagina | `autosave.test.ts`, e2e S1-07 (20 caratteri, 30 ms, latenza 300 ms: zero 412) |
| S1-08 | `POST /dev/login` → JWT HMAC solo in local/test. Percorso sub → membership → contesto | `test_auth.py` |
| S1-09 | `ALTER DEFAULT PRIVILEGES … REVOKE` e test sui privilegi effettivi per `anon`, `authenticated` e PUBLIC | `test_s1_09_default_privileges` |
| S1-10 | `hide_input_in_errors` ed `extra="forbid"` su tutti i modelli; 422 con solo `loc` e `type`; nessun messaggio di eccezione nei log | `test_errors_never_echo_input`, `test_c8_canary_*`, `test_core_revalidates_envelope_without_leaking` |
| S1-11 | `received_on` nel catalogo (2026-12-10), mai dall'orologio | Seed e contratto `ExtractRequest` |
| S1-12 | Chiavi con `getRandomValues` se `randomUUID` manca; `make ipad` su HTTPS; compose pubblica solo web (e core/db su 127.0.0.1) | `stopwatch.test.ts` (chiavi) |
| S1-13 | Focus sull'intestazione della bozza; radio «Data nota / Data da chiarire / Nessuna scadenza»; annunci solo ai cambi di stato; #BCEDDA solo come fondo con bordo e parola «Confermata»; `touch-action: manipulation` e pulsanti disabilitati in volo | e2e (focus, radio), axe senza violazioni a 1024×768 e 768×1024 |
| S1-14 | `trialId` su import e bozze, `ingest.draft_change`, file `*.expected.json` separati dal replay, scorer deterministico, durata attiva e totale, `transcriptOpened` | `test_scoring.py`, `test_trials.py` |
| S1-15 | Famiglie `fam-1/2`, ID opachi `case_7f3a`/`case_c21b` con etichette «Esempio A/B», `make reset-trials` | `test_s1_15_reset_trials_allows_next_trial` |

Applicati anche, perché costavano poco: L03 (DELETE su READY → 409), L04 (immagine alterata → 410),
L05 (verifica esplicita del contesto), L07 (pgmq verificato nell'immagine), parte di L06 (a 200% di testo il
layout passa a una colonna senza contenuti tagliati).

## Scelte da confermare

- **Correzioni.** Si conta una correzione per campo e per bozza, quando la prima modifica salvata trova
  il campo già compilato. Il salvataggio automatico non gonfia il conteggio, ma nel manuale una
  rettifica di un dato inserito dall'utente non conta come correzione.
- **Byte della fonte.** `POST /internal/v1/jobs/{id}/source` con `{attempt, token}` nel corpo, invece della
  GET con query proposta in S1-01, così il token di tentativo non finisce negli URL e nei log.
- **L02 non applicata.** Resta `MISSING_DUE_DATE` come nel dossier e nel Gherkin. Rinominarla in
  `DUE_DATE_PENDING` ora costa solo `make contracts`, poi diventa una modifica di contratto.
- **Rinvii come da revisione.** Lo scheletro dell'adattatore Anthropic disabilitato e le rifiniture
  grafiche (Oggi.png, Studio.png) non sono in questo sprint. `PASSO_AI_MODE` diverso da `REPLAY` blocca l'avvio.

## Misure (Demo, «Misura»)

| Caso | Metodo | Tempo s | Correzioni | Omissioni | Inventati | Conferme corrette | Tentativi | Costo | Esito |
|---|---|---|---|---|---|---|---|---|---|
| Esempio A | Replay | — | — | — | — | — | — | — | Da eseguire dal fondatore |
| Esempio B | Manuale | — | — | — | — | — | — | — | Da eseguire dal fondatore |

I test automatici dimostrano solo che il flusso registra le misure (Esempio A replay: 1 conferma corretta,
0 omissioni, 0 dati inventati, 1 correzione, 1 tentativo, costo 0). Non sono tempi di una persona.
Anche le prove del fondatore varranno come dimostrazione del flusso e non come evidenza sull'ipotesi:
conosce già i casi (L08). Nessuna stima ottenuta con il replay è un dato sul modello.

## Non provato

- **C1 sul computer del fondatore.** Eseguito solo in CI; in locale `make c1`.
- **WebKit e Safari reale su iPad.** Non eseguiti qui. Il job CI esegue WebKit. La prova su iPad reale
  (`make ipad`, C2–C4, VoiceOver, tastiera virtuale) richiede il dispositivo, e il rapporto dovrà indicare
  il modello e la versione di iPadOS (L11).
- **Porte dalla rete locale.** Il controllo con `nmap` o `curl` verso ai e porta interna va fatto sulla
  macchina con lo stack in compose.
- **Giornate effettive.** Non misurabili per un coding agent in giornate-persona.

## Cosa richiede autorizzazione

Chiamate reali a un modello (costo e tetto di spesa, decisione D2), qualsiasi progetto Supabase ospitato
o deploy su Render/Railway, uso di materiali reali di minori.
