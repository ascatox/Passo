# Fase 5 · Fonti · Rapporto di consegna

18 dicembre 2026 · Implementazione di B15, B16 e B19 (Roadmap, fase 5, stima 6 giornate) da parte di un coding
agent in un ambiente Linux temporaneo. Solo locale: nessuna risorsa cloud, nessuna spesa, nessuna chiamata a
servizi AI a pagamento. L'indizio «dal tuo materiale» passa da `passo-ai` in **replay** (risposte registrate in
`synthetic/hints.replay.json`). Nessun documento privato: si caricano solo i materiali sintetici di
`synthetic/materials/`, generati da `scripts/render_materials.py`.

## Ambiente delle prove

| Voce | Valore |
|---|---|
| Sistema | Linux x86_64, Docker 29, Python 3.13 (immagini: 3.12), Node 22 |
| Database | `supabase/postgres:15.8.1.085` in compose |
| Supabase Auth | `supabase/gotrue:v2.186.0` in compose |
| Browser | Chromium di Playwright, viewport 1024×768, locale it-IT, fuso Europe/Rome |
| Servizi | core, ai e worker avviati sull'host; web con Vite in sviluppo |

Le immagini Docker non si costruiscono qui: `make up` completo resta verificato dal job `stack` della CI.

## Cosa c'è

| Blocco | Contenuto | Prove |
|---|---|---|
| B15 · Caricamento | Tre passi: prenotazione (tipo, dimensione e sha256 dichiarati), invio dei byte a un URL firmato valido 10 minuti, verifica. Si accettano solo file del **catalogo sintetico** (scopo `MATERIAL`): fuori catalogo il rifiuto arriva prima di creare qualsiasi oggetto. Alla verifica: hash e dimensione reali, tipo dai primi byte e non dalla dichiarazione, struttura PNG/JPEG/PDF leggibile, al massimo 20 pagine e 10 MB. Un file che non passa viene cancellato subito. Pagine con posizione nel file e numero stampato distinti (RF09). Al posto del bucket privato di Storage un `LocalBlobStore` su disco, dietro la stessa interfaccia | `test_sources.py` (15 test, tra cui file finto con hash dichiarato di un materiale vero, corpo oltre 10 MB rifiutato con 413 senza scrivere nulla, token firmato e scaduto, URL di pagina che smette di funzionare dopo l'eliminazione anche se non è scaduto), `test_inspect_file.py` (6), e2e «B15» |
| B16 · Ricerca | Migrazione `0005_sources`: `search.chunk` con `tsvector` italiano e indice GIN, nessun pgvector. Si cerca solo nei materiali scelti per la sessione (RF14). Pertinenza: almeno due termini curati del passaggio trovati nell'estratto | `test_fts_recall_at_3_on_annotated_questions`: richiamo a 3 almeno 80% sulle domande annotate |
| B16 · Indizio con fonte | `POST /v1/sessions/{id}/help`: senza estratti pertinenti **nessuna chiamata al modello** e motivo esplicito (nessun materiale scelto, immagine senza testo, niente di pertinente, pagine del compito mancanti). Con estratti: da 1 a 3 inviati a `passo-ai`; il core scarta la risposta se la citazione non compare parola per parola nell'estratto o se contiene il risultato (RN05). Accanto c'è sempre l'aiuto curato, etichettato «Scheda Passo, non dal tuo libro». In Studio: «Indizio dal tuo materiale» tra gli aiuti, citazione con pagina stampata, «Apri la pagina» con la frase evidenziata, «Salva nelle note», «Riprova» se il servizio non risponde | `test_hints.py` (7 test: T05, T06, T07, RN05), e2e «B16» con axe senza violazioni |
| B19 · Eliminazione | `DELETE /v1/sources/{id}?dryRun=true` mostra prima cosa sparisce (pagine, estratti, indizi, note salvate da un indizio, riepiloghi che le contengono, bozze, import in corso). Poi in una transazione: fonte ridotta a lapide senza etichetta, pagine, estratti, indizi, note derivate, riepiloghi, bozze e chiavi di idempotenza che le citano; file rimosso dopo il commit e, se qualcosa va storto, dallo spazzino che gira dal worker. Gli impegni già confermati restano con «fonte eliminata» | `test_deletion.py` (8 test: T08b risultato del worker dopo l'eliminazione, T08c nessun residuo cercando un canarino in tutte le tabelle e nei file, indizio che arriva dopo l'eliminazione, nota offline tardiva che cita la fonte), e2e «B19» con controllo di IndexedDB |

### Le prove della Roadmap

| Prova | Risultato |
|---|---|
| Indizio con fonte | Sul passaggio «Trova i dati» con la scheda di dinamica scelta: indizio con la citazione «La forza si misura in newton (N).», Scheda sintetica, pagina stampata 125, pagina 1 del file. La pagina si apre con la frase evidenziata. Il risultato 4 m/s² non compare |
| Rifiuto senza evidenza | Senza materiali scelti, con la pagina fotografata (solo immagine) o con appunti di storia: nessuna chiamata al modello (il contatore di `passo-ai` resta fermo), motivo scritto, Scheda Passo accanto con la sua etichetta |
| Cancellazione concorrente | Un indizio o un risultato di import che arriva dopo l'eliminazione non ricrea nulla; una nota salvata offline che cita la fonte eliminata viene scartata all'invio; dopo l'eliminazione il canarino `CANARIO-FONTE-5K9` non è in nessuna tabella, nei riepiloghi, nelle chiavi di idempotenza, nel disco dei file né in IndexedDB |
| Caricamento | File finto `compito.pdf` rifiutato con messaggio chiaro; file con l'hash di un materiale vero ma byte diversi rifiutato e cancellato; dimensione e pagine oltre il limite rifiutate |

## Esiti delle esecuzioni locali

- **230 test Python** passati, 5 saltati (erano 196): 15 sul caricamento, 7 sugli indizi, 8 sull'eliminazione, 6
  sull'ispezione dei file, TI03 su tutte le nuove rotte, isolamento esteso allo schema `search`.
- **30 unit test web** (erano 27): note derivate che tengono le fonti, scelta della vista più recente.
- **e2e Playwright**: 2 test nuovi, passati entrambi. Sull'intera suite contro Vite 17 su 19 al primo giro
  (uno saltato perché offline richiede la build); i due falliti (B12 T03 e B17) dipendono dall'ordine di caricamento
  di Oggi, difetto già noto della Fase 4 corretto nella PR 5, e passano ripetuti. Non ho rieseguito la suite
  contro la build.
- Ruff, snapshot dei contratti e dell'OpenAPI, tipi TypeScript e build di Vite senza errori.

## Scelte da confermare

- **Solo catalogo sintetico.** Il caricamento accetta soltanto i tre materiali di prova; un file vero viene
  rifiutato prima di essere scritto. Per accettare file reali serve una decisione su consenso e conservazione.
- **Pertinenza.** Un estratto conta se contiene almeno due termini curati del passaggio (in `fisica.json`); la
  ricerca usa OR tra i termini e ordina con `ts_rank_cd`. Semplice e spiegabile, da rivedere con più contenuti.
- **Visualizzatore PDF.** Mostra il testo estratto della pagina con la citazione evidenziata, più il link al file;
  niente rendering del PDF nella pagina.
- **Conservazione dopo l'eliminazione.** Le righe di contabilità dei job restano e puntano alla lapide senza
  etichetta. Le chiavi di idempotenza che citano dati eliminati vengono cancellate: ripetere la stessa richiesta la
  esegue di nuovo.
- **Spazzino.** Lo esegue il core su richiesta del worker, all'avvio e ogni ora: prenotazioni scadute (2 ore) e
  file rimasti senza fonte.
- **Segreto degli URL firmati.** Variabile a parte, `PASSO_URL_SIGNING_SECRET`, non riusata da altri segreti.
- **Testo dell'indizio.** Non va nella cache del dispositivo: offline l'indizio dal materiale non si apre, gli aiuti
  della Scheda Passo sì.

## Non verificato

- Safari su iPad e WebKit di Playwright.
- Immagini Docker e `make up` completo (lo verifica la CI).
- Un modello reale: le risposte sono registrate. Il controllo della citazione e del risultato è nel core e vale
  anche per un modello vero, ma la qualità degli indizi non è misurata.
- Supabase Storage vero: il blob store locale ne imita l'interfaccia, non le policy.
