# Fase 2 · Identità e agenda · Rapporto di consegna

18 dicembre 2026 · Implementazione di B08, B09, B10 e B18 (Roadmap, fase 2, stima 6,25 giornate) da parte di
un coding agent in un ambiente Linux temporaneo. Solo locale: nessuna risorsa cloud, nessun progetto Supabase
ospitato, nessuna spesa, nessuna chiamata a servizi AI a pagamento (l'estrazione resta in replay).

## Ambiente delle prove

| Voce | Valore |
|---|---|
| Sistema | Linux x86_64, Docker 29.9.3, Python 3.13 (immagini: 3.12), Node 22 |
| Database | `supabase/postgres:15.8.1.085` in compose, come nello Sprint 1 |
| Supabase Auth | `supabase/gotrue:v2.186.0` in compose, sullo stesso Postgres (schema `auth` dell'immagine) |
| Browser | Chromium di Playwright 1.63, viewport 1024×768 e 768×1024, locale it-IT |
| Servizi | core, ai e worker avviati sull'host con gli stessi comandi delle immagini; db e auth in compose |

**Limite dell'ambiente, invariato.** Le immagini Docker dei servizi Python non si costruiscono qui (la build non
raggiunge PyPI). `make up` completo con le immagini resta verificato dal job `stack` della CI (`scripts/c1.sh`),
che ora avvia anche Supabase Auth e crea gli account con `make seed`.

## Cosa c'è

| Blocco | Contenuto | Prove |
|---|---|---|
| B08 · Login Supabase | Servizio `auth` (GoTrue) in compose; `make seed` crea due account di prova con gli stessi id degli attori; il core verifica firma HS256, `aud`, `iss`, `exp`, `role = authenticated`, poi legge la membership a ogni richiesta (`app.resolve_member`). Schermata di accesso, uscita con revoca della sessione, rinnovo del token prima della scadenza. `POST /dev/login` rimosso | `test_auth.py` (10 token non validi, chiavi anon e service_role rifiutate, claim inventati ignorati, revoca), `test_supabase_live.py` (login, refresh e logout reali su GoTrue), e2e «B08» |
| B08 · TI01–TI08 | Vedi tabella sotto | `test_ti.py`, `test_isolation.py`, `test_auth.py` |
| B09 · Profilo e disponibilità | `app.student_profile` (pseudonimo, durata blocco 10–60, pausa 3–20, dimensione del testo, timer, avanzamento) e `app.availability` (fasce settimanali ed eccezioni per data, a passi di 5 minuti). Nessuna disponibilità presunta. Disponibilità effettiva di un giorno (`GET …/availability/{data}`) già pronta per il planner B11. Modifiche con `If-Match` | `test_profiles.py`, `services/core/tests/test_availability.py`, e2e «B09» |
| B10 · Agenda | Vista Agenda: impegni confermati ordinati per scadenza, «Da chiarire o confermare» con le stesse schede di Importa, fonte di provenienza. Preparazione della verifica (RF03) entro il giorno prima, modificabile, mai dopo la verifica, riallineata quando la data cambia | `test_agenda.py`, e2e «B10» |
| B10 · T09 | Impegni dello stesso tipo e materia da fonti diverse sono **segnalati come simili, mai fusi**. «Sì, è la stessa»: resta l'impegno confermato per primo, l'altro passa a `MERGED`; se le date differiscono si apre `ingest.conflict` e vale la data già confermata finché l'utente non sceglie. «No, sono diverse» non li ripropone. Richieste concorrenti: un solo conflitto | `test_t09_*`, `test_concurrent_same_as_creates_one_conflict`, e2e «T09» |
| B18 · Ritagli (L01) | `bbox` facoltativo nelle evidenze (contratto `2026-12-18.2`); riquadri dei replay misurati con la stessa impaginazione che disegna le PNG (`scripts/render_synthetic.py --bbox`, `--check`); pagina della fonte servita dal core solo alla famiglia proprietaria; ritaglio allargato del 20% accanto a ogni campo EVIDENCE, pagina intera se il riquadro manca | `test_evidence.py` (casi negativi, riquadri con inchiostro, PNG identiche), `crop.test.ts`, e2e «B18» |

Nuovo campione sintetico: **Esempio A bis** (`case_9d4e`), la stessa verifica di Esempio A con data
mercoledì 16 dicembre, per mostrare T09 con due fonti reali del catalogo. Il piè di pagina contiene la stringa
canarino `CANARY-PASSO-7Q2` per TI08.

### Test di isolamento

| TI | Stato | Come |
|---|---|---|
| TI01 pagine della fonte | Superato | `GET /v1/sources/{id}/pages/1` di un'altra famiglia: 404, nessun byte PNG |
| TI02 job | Superato | `GET` e `DELETE /v1/imports/{id}`: 404 |
| TI03 riepiloghi | Non applicabile ancora | I riepiloghi arrivano con B17. `test_every_scoped_route_is_covered` fallisce finché un nuovo percorso con ID non entra nella tabella dei controlli |
| TI04 ricerca | Non applicabile ancora | Come TI03, con B15 |
| TI05 file | Adattato | Non c'è ancora un bucket: i file escono solo dal core dopo il controllo di appartenenza (TI01). Va ripetuto con lo storage in B15/B19 |
| TI06 revoca | Superato | Membership revocata con token valido ancora un'ora: 403 alla richiesta successiva su 5 percorsi, sia con token costruiti sia con un token vero di GoTrue |
| TI07 stessa connessione | Superato | Invariato dallo Sprint 1 |
| TI08 canarino | Superato | Percorso completo con Esempio A bis (worker, ai, core, conferma, conflitto, rettifica, profilo, richieste respinte): stringa assente dai log |

Oltre ai TI: **20 percorsi** con un identificativo di famiglia (bozze, impegni, conflitti, prove, profili,
disponibilità, preparazione) chiamati dalla famiglia 2 con ID della famiglia 1 e corpi validi: tutti 404, stato
della famiglia 1 identico prima e dopo.

## Esiti delle esecuzioni locali

- **143 test Python** (erano 104): contratti, scorer, OpenAPI, disponibilità, integrazione su PostgreSQL, 5 test
  di login reale su Supabase Auth locale. Tutti superati, nessuno saltato.
- **11 unit test web** (erano 5): salvataggio automatico, cronometro, chiavi, date in italiano, ritagli.
- **13 test e2e Playwright** su Chromium (erano 8), con login reale dal modulo: gli 8 dello Sprint 1 più 5
  della fase 2. axe senza violazioni su accesso, Agenda (simili e conflitto), Profilo e ritagli.
- Ruff, snapshot dei contratti, tipi TypeScript e build di Vite senza errori.
- Migrazione `0002` provata anche all'indietro: `upgrade head`, `downgrade 0001_initial`, `upgrade head`.

## Scelte da confermare

- **Supabase Auth senza Supabase CLI.** Il mandato diceva «Supabase CLI locale per Auth». Ho usato la stessa
  immagine di Auth della CLI (`supabase/gotrue`) dentro compose, sul Postgres già presente, invece di
  `supabase start`, che avvierebbe un secondo Postgres e una decina di container. Effetto: un solo comando
  (`make up`), una sola base dati, stesse API `/auth/v1` di un progetto Supabase. Se preferisci la CLI, il core
  non cambia: bastano `PASSO_AUTH_JWT_SECRET` e `PASSO_AUTH_ISSUER` del progetto locale.
- **HS256 con segreto condiviso.** È la configurazione di Supabase Auth in locale. Per un progetto ospitato
  (dopo D3) si passa alle chiavi asimmetriche con JWKS [V], cambiando solo `auth.verify_token`.
- **Id fissi.** `app.actor.id` coincide con `auth.users.id` (il `sub`). Gli account di prova hanno gli id del
  seed. Nessuna chiave esterna verso lo schema `auth`, che resta di Supabase.
- **Regola «stesso impegno».** Resta quello confermato per primo, anche se l'utente parte dal secondo. La
  rettifica può tenere la data o prendere quella dell'altra fonte; non c'è ancora una terza data libera (si può
  sempre correggere dopo dalla scheda, quando esisterà la modifica degli impegni).
- **Simili.** Stesso tipo e stessa materia (maiuscole e spazi ignorati), fonti diverse. Esempio B (verifica di
  Fisica del 17/12, altro argomento) viene quindi proposto come simile a Esempio A: l'utente risponde «No, sono
  diverse». Restringere al titolo simile ridurrebbe i falsi allarmi ma anche le segnalazioni utili.
- **Preparazione.** Una sola per verifica, solo con data nota; entro il giorno prima (`DAY_BEFORE`) oppure
  scelta (`CUSTOM`). Durata e suddivisione restano a B11.
- **Guida grafica.** Il selettore di Importa ora offre tre esempi (A, A bis, B), non solo A e B. Aggiunte le
  schede Importa, Agenda, Profilo e il pulsante Esci nell'intestazione.
- **Ancora aperte dallo Sprint 1:** L02 (`MISSING_DUE_DATE`), regola di conteggio delle correzioni, endpoint
  interno in POST.

## Non provato

- **`make up` con le immagini su questo ambiente** (sopra). Da verificare nel job `stack` della CI e con
  `make c1` sul tuo computer.
- **WebKit e Safari reale su iPad.** Il job CI esegue WebKit; il login, l'Agenda e i campi `type="time"` e
  `type="date"` vanno provati su iPad (`make ipad`) con modello e versione di iPadOS (L11).
- **Verifica visiva su 20 casi (B18).** Il catalogo ha 3 casi: i riquadri sono verificati in automatico
  (inchiostro dentro il riquadro, immagini identiche) e a occhio sugli screenshot, non su 20 casi.
- **Giornate effettive.** Non misurabili per un coding agent in giornate-persona.

## Demo della fase (Roadmap: «Due famiglie isolate, scadenze in conflitto, ritagli e preferenze»)

1. `make up migrate seed`, poi accedi come `profilo-a@passo.test` (password nel README).
2. Importa · Assistita · Esempio A: accanto a ogni campo c'è il ritaglio del documento. Conferma la verifica.
3. Importa · Esempio A bis: conferma la verifica del 16/12.
4. Agenda: due verifiche e «Simile a…». «Sì, è la stessa»: resta il 15/12 con il conflitto aperto; ricarica, è
   ancora il 15/12; «Usa mercoledì 16 dicembre 2026»: data e preparazione si aggiornano.
5. Profilo: blocchi da 20 minuti, testo grande, una fascia il lunedì 15–17.
6. Esci e accedi come `profilo-b@passo.test`: agenda vuota, nessun dato della famiglia 1.
7. Per ripartire: `make reset-trials HOUSEHOLD=fam-1`. Per azzerare anche preferenze e disponibilità:
   `PASSO_MIGRATION_DATABASE_URL=postgresql://postgres:postgres@localhost:54322/postgres uv run python -m passo_db.reset fam-1 --profili`.

## Cosa richiede autorizzazione

Un progetto Supabase ospitato o un deploy (D1, D3), chiamate reali a un modello (D2), materiali reali di minori.
