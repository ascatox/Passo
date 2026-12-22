# Fase 7b · Documenti veri con consenso · Rapporto

22 dicembre 2026 · Seconda parte della Fase 7 («verso il pilota in famiglia»), avviata da Antonio il 22/12 dopo
CR-001, CR-002 e il Piano UX I1–I6. Decisione D6 presa il 21/12: documenti veri solo per la famiglia, con consenso
e cancellazione a 30 giorni. Proposta: https://claude.ai/artifact/UXDb9grTRiBC2u9z8ci9k4. Sviluppo e prove solo in
locale e con dati sintetici: nessuna chiamata a un modello vero, nessun documento vero usato.

## Cosa c'è

| Blocco della proposta | Contenuto | Prove |
|---|---|---|
| 6 · Caricamento reale con consenso | Interruttore «Documenti veri» per famiglia (Profilo), **spento di default**. Lo accende un adulto dopo la nota informativa (versione `2026-12-22.1`), due consensi espliciti e la sua password: il core accetta solo un token con accesso a password negli ultimi 10 minuti (claim `amr` di Supabase Auth), così una sessione rimasta aperta sull'iPad non basta. Registro solo in aggiunta `app.document_consent` (chi, quando, versione della nota, giorni): nessun nome, nessun contenuto. Con l'interruttore acceso «Materiali» accetta foto (anche HEIC), PNG e PDF veri; il catalogo sintetico resta per prove e CI. Le foto si riducono a 2000 px e si ricodificano nel browser; il core toglie comunque EXIF, XMP, IPTC e commenti dai JPEG e i blocchi di testo e posizione dai PNG prima di conservare. In «Aggiungi», con il fornitore reale, foto e PDF partono solo con l'interruttore acceso e senza metadati | 9 integrazione (`test_documents.py`), 3 unit (`documents.test.ts`), 2 e2e (`fase7b.spec.ts`, anche WebKit) |
| 7 · Conservazione limitata | Ogni documento vero ha `expiresAt` (30 giorni dalla verifica); lo sweeper lo cancella alla scadenza con la stessa cancellazione completa del pulsante «Elimina» (pagine, estratti, indizi, note derivate, collegamenti; gli impegni confermati restano). L'app mostra «si cancella da solo il …». Spegnere l'interruttore cancella subito tutti i documenti veri. **«Elimina tutti i miei dati»** (Profilo): parola ELIMINA e password dell'adulto; in una transazione toglie agenda, piani, sessioni, note, appunti, fonti, prove e registri d'uso della famiglia (funzione `app.erase_household_data`, solo la famiglia della transazione). Restano account, profili e disponibilità | in `test_documents.py`: scadenza, spegnimento, consenso ritirato durante un caricamento, cancellazione totale con l'altra famiglia intatta |
| 8 · Invio al modello con meno dati | OpenRouter con `provider.zdr: true` su ogni richiesta: per Sonnet 5.5 restano Claude su Vertex e su Bedrock (l'endpoint diretto di Anthropic su OpenRouter non è ZDR). Log senza contenuti verificati con documenti veri sintetici (canarino nei metadati della foto e testo del PDF mai nei log) | test dell'adattatore aggiornato, TI08 esteso in `test_documents.py` |
| 9 · Misura sul campo | `scripts/misura_campo.py fam-1 --days 14`: solo numeri (acquisizioni, correzioni, messaggi non interpretati, sessioni, indizi, documenti, chiamate al modello con spesa e latenze). Le due settimane d'uso le fai tu: poi il rapporto come per B23b | eseguito sul database locale |
| OCR di controllo (facoltativo) | Non fatto: le foto vere restano «immagine senza testo» in Materiali (non entrano nella ricerca degli indizi). In «Aggiungi» le legge il modello | — |

Contratti: `DocumentsConsentView`, `DocumentsConsentGrant`, `DocumentsRevokeResult`, `HouseholdErase`,
`HouseholdEraseResult`, `SourceView.real` e `expiresAt`, `UploadRequest.label`; codici `CONSENT_REQUIRED` (403),
`REAUTH_REQUIRED` (403), `NOTICE_OUTDATED` (409). Migrazione `0013_real_documents`. Nuovi percorsi:
`GET /v1/household/documents`, `PUT|DELETE /v1/household/documents/consent`, `POST /v1/household/erase`.

Cambia un comportamento esistente: un file fuori dal catalogo, a interruttore spento, ora risponde 403
`CONSENT_REQUIRED` invece di 422 `NOT_IN_SYNTHETIC_CATALOG` (test TC1 aggiornato).

## Prove eseguite

| Suite | Esito |
|---|---|
| Python (`uv run pytest`, Postgres locale) | tutti verdi, compresi i 9 nuovi |
| Ruff, snapshot dei contratti e dell'OpenAPI | verdi |
| Web: `tsc`, 65 unit test | verdi |
| e2e Chromium (Vite, servizi sull'host) | 69 su 69 (1 saltato come prima) |
| e2e WebKit iPad, solo `fase7b.spec.ts` | 2 su 2 |

## Scelte da confermare

- **Password recente per accendere e per «Elimina tutti i miei dati»**, non per spegnere: spegnere riduce i dati, va
  lasciato facile anche allo studente.
- **Il testo scritto in «Aggiungi» non dipende dall'interruttore**: è già governato da `PASSO_AI_CAPTURE_LIVE`, che
  hai autorizzato a parte. L'interruttore riguarda foto e PDF.
- **Gli allegati di «Aggiungi» non si conservano** (come in CR-002): solo i documenti caricati in «Materiali» restano
  30 giorni.
- **«Elimina tutti i miei dati» lascia profili e disponibilità** (configurazione, non dati prodotti) e il registro
  del consenso (prova di chi ha deciso cosa, senza contenuti). Cancellare l'account resta manuale, da Supabase.

## Decisioni prese

- **Supabase resta a Londra** (`eu-west-2`, Regno Unito, fuori dall'UE) per il periodo di prova dell'MVP: deciso da
  Antonio il 22/12. La proposta diceva «UE»; la nota informativa dice «Londra, Regno Unito».

## Limiti dichiarati

- I PDF veri conservano i propri metadati (autore, programma): si tolgono solo dalle foto.
- Le foto vere in «Materiali» non hanno testo: niente indizi «dal tuo materiale» finché non c'è un OCR.
- La nota informativa è scritta per l'uso in famiglia; non è una valutazione legale. Per un pilota oltre la tua
  famiglia serve una valutazione sulla protezione dei dati dei minori.
- `app.erase_household_data` è `SECURITY DEFINER`: su Supabase vale solo se il ruolo che esegue le migrazioni
  (`postgres`) ignora RLS, come per lo sweeper. Da verificare sullo staging con `profilo-b` dopo la migrazione.

## Cosa serve da te dopo l'unione

1. Un avvio di Render con `PASSO_MIGRATION_DATABASE_URL` per la migrazione 0013 (guida, sezione 6), poi toglila.
2. Prova su staging con `profilo-b`: accendi «Documenti veri», carica una foto **inventata**, spegni, poi «Elimina
   tutti i miei dati».
3. Solo dopo, sul tuo account e con i compiti veri: le due settimane di misura e `scripts/misura_campo.py`.
