# Fase 7a · Pronto per l'uso quotidiano · Rapporto

21 dicembre 2026 · Prima parte della Fase 7 («verso il pilota in famiglia»), approvata da Antonio insieme alla
decisione D6 (documenti veri con consenso e cancellazione a 30 giorni, nella parte 7b). Proposta:
https://claude.ai/artifact/UXDb9grTRiBC2u9z8ci9k4. Solo locale e sintetico: nessuna risorsa cloud nuova, nessuna
chiamata a un modello vero in questa fase.

## Cosa c'è

| Blocco | Contenuto | Prove |
|---|---|---|
| B25 · Staging affidabile | `.github/workflows/staging.yml`: sveglia ogni 10 minuti nei pomeriggi da lunedì a sabato, controllo giornaliero (`/readyz`, prova di fumo con `profilo-b` senza modello) che apre o commenta una issue `staging` se fallisce (chiude S3). Nell'app: schermata «Passo si sta svegliando» con attesa di `/readyz` invece dell'errore. `staging_smoke.py --owner` | 3 unit (`wake.test.ts`), 1 e2e. Il workflow gira solo su GitHub: da verificare dopo l'unione (Actions > Staging > Run workflow) |
| Bozza salvata alla chiusura | Difetto trovato in 6a con C5: la modifica in coda dietro un salvataggio in volo si perdeva chiudendo la pagina. Ora resta nella memoria della scheda (sessionStorage, come l'accesso) e si reinvia alla riapertura; si cancella quando il server la conferma e all'uscita | 2 unit (`draftStash.test.ts`) |
| PIN del dispositivo condiviso (§3.12) | PIN di 4–6 cifre per «Note private» e «Domande», impostato nel Profilo. Il core salva solo l'hash (scrypt con sale), 5 errori di fila bloccano per 15 minuti, sblocco per 10 minuti tenuto solo in memoria (ricaricare richiude). PIN dimenticato: si toglie solo cancellando tutte le note private e le domande del profilo (eventi `NOTE_DELETED` aggiunti dal server, revisione della sessione che cresce). Nel riepilogo, con il PIN chiuso, note e domande non compaiono e non si scelgono | 4 integrazione (`test_pin.py`), TI esteso, 1 e2e |
| B20 · Formulario generato in bozza (RF14, T06) | In Studio, «Formulario dal tuo materiale»: dalle sole pagine scelte per la sessione (fino a 6 estratti), il modello propone le formule. Il core controlla ogni voce da sola: frase e formula presenti nell'estratto, simboli presenti nella formula, unità presenti nel materiale, nessun risultato del problema, niente doppioni. Le voci che non reggono si scartano e si contano. Ogni voce ha la pagina apribile; lo studente approva, corregge (torna «da controllare») o scarta. Senza estratti pertinenti nessuna chiamata (T05). Eliminando la fonte le voci spariscono (B19). Consumi in `lab.ai_usage` con operazione `FORMULARY` | 2 contratto, 6 integrazione (`test_formulary.py`), 1 adattatore, TI esteso, 1 e2e |
| Contenuti | Esercizi di fisica da 3 a 10: forza peso, moto rettilineo uniforme (due), moto uniformemente accelerato, densità, pressione, lavoro. Stessa struttura a 4 passaggi con i 4 aiuti curati; ogni esercizio ha l'elenco dei risultati da non mostrare, verificato all'avvio. **In attesa di revisione del tutor** (`reviewedBy` vuoto: l'app lo dice) | `test_content.py` |

Contratti: `PinChange`, `PinUnlock`, `PinUnlocked`, `PinReset`, `PinResetResult`, `StudentProfile.hasPin`, codici
`PIN_WRONG` (403) e `PIN_LOCKED` (429); `FormularyView`, `FormularyEntry`, `FormularyEntryPatch`, `FormularyAsk`,
`DeletionImpact.formularyEntriesRemoved`; contratto privato `passo_contracts.formulary`. Migrazioni `0007_pin` e
`0008_formulary`. Nuovi percorsi: `PUT /v1/profiles/{id}/pin`, `POST .../pin/unlock`, `POST .../pin/reset`,
`POST|GET /v1/sessions/{id}/formulary`, `PATCH /v1/formulary/entries/{id}` (con `If-Match`).

## Prove eseguite

| Suite | Esito |
|---|---|
| Python (`uv run pytest`, Postgres `supabase/postgres:15.8.1.085`) | tutti verdi (5 saltati: richiedono GoTrue o Supabase vero, come prima) |
| Ruff, snapshot dei contratti e dell'OpenAPI | verdi |
| Web: `tsc`, 35 unit test | verdi |
| e2e Playwright, Chromium 1024×768, stack locale (db e Auth in compose, servizi sull'host, Vite) | 25 su 25, di cui 3 nuovi (`e2e/fase7.spec.ts`) |

Non provato qui: WebKit (lo esegue la CI), Safari su iPad, il workflow `staging.yml` (solo su GitHub), il
formulario con il modello vero.

## Scelte da confermare

- **Formulario per sessione.** Legato alla sessione di studio e ai materiali scelti lì (RF14: «per quella materia e
  sessione»). Non c'è ancora un formulario unico per materia che raccolga le voci approvate di più sessioni.
- **Formula copiata dal testo.** Una formula è valida solo se compare scritta così negli estratti (spazi a parte):
  «F = m · a» su un testo con «F = m × a» viene scartata. Più severo del necessario, ma esclude formule inventate.
  Il prompt chiede di copiare simboli e operatori.
- **PIN e API.** La protezione vale per chi usa l'app sull'iPad. Le API restituiscono ancora le note a chi ha il
  token dell'account; nascondere le note anche nelle risposte richiede di cambiare la sincronizzazione offline delle
  sessioni. Offline il PIN non si verifica (serve il core): le note restano chiuse finché torna la rete.
- **Bozza in sessionStorage**, non in localStorage: coerente con l'accesso (Fase 2). Se si chiude la scheda, si
  perde insieme all'accesso.
- **Sveglia 13–21 da lunedì a sabato** (UTC 12–19). In estate diventa 14–22.
- **Set di valutazione B23 fisso** ai tre esercizi di dinamica: i nuovi esercizi non hanno materiale sintetico.

## Cosa serve da Antonio

1. Rivedere e unire la PR (la CI esegue anche WebKit).
2. Su GitHub: segreto `PASSO_DEMO_PASSWORD` per il controllo giornaliero, poi un lancio manuale di «Staging».
3. Su Render, dopo l'unione: un avvio con `PASSO_MIGRATION_DATABASE_URL` per le migrazioni 0007 e 0008, poi
   toglierla.
4. Un revisore per i 10 esercizi (tutor o docente).
5. Quando possibile, la demo su iPad (B24b) e una prova del formulario dal modello vero sullo staging.

Poi la 7b: documenti veri con consenso (D6).
