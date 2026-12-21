# Misura su un modello vero · procedura (B23b)

18 dicembre 2026 · Decisione D2: chiamate reali autorizzate, tetto di 10 € al mese in tutto, unico utente Antonio.
Di questi, **3 € a questa misura** e 7 € allo staging (`docs/Staging_Render.md`). Solo i 20 casi sintetici del
catalogo e i 3 esercizi di fisica: un file che non è nel catalogo viene rifiutato prima di qualsiasi chiamata.

## Quanto costa

Prezzi in `services/ai/src/passo_ai/models.json`, ricontrollati il 18/12/2026: Sonnet 5.5 2 $ / 10 $ per milione di
token in ingresso / uscita, Haiku 5.5 0,10 $ / 0,50 $. Stima per un giro completo (20 casi più 12 indizi):

| Modello | Stima | Prenotato al massimo |
|---|---|---|
| Sonnet 5.5 | 0,5–1,5 € | circa 2 € (il tetto prenota `max_tokens` interi) |
| Haiku 5.5 | meno di 0,10 € | circa 0,10 € |

Il costo prenotato si libera alla risposta: il registro tiene la spesa vera. Se un giro si ferma per il tetto,
i casi rimanenti risultano `BUDGET_EXCEEDED` nel report e nessuna chiamata parte.

## Dal tuo Mac

```bash
git pull && uv sync
export ANTHROPIC_API_KEY=...                       # chiave dedicata alla misura
export PASSO_AI_BUDGET_EUR=3
export PASSO_AI_SPEND_LEDGER=$PWD/var/eval/spend.json

# 1. Una chiamata sola per vedere che chiave, schema e prezzi funzionano (meno di 0,05 €)
uv run python -m passo_eval --adapter live --model claude-haiku-5-5 --cases ev_01 --no-hints

# 2. I due giri completi
make eval-live MODEL=claude-sonnet-5-5
make eval-live MODEL=claude-haiku-5-5
```

I report vanno in `var/eval/<data>-live-<modello>.md` e `.json`, con modello, versione dei prompt (`extract@1`,
`hint@1`) e commit in testa. Mandami i due `.json` (o incollali nel thread): scrivo io il confronto, la
raccomandazione sul modello (M3) e il rapporto della Fase 6b.

## Con OpenRouter

Stessa misura, stesso tetto, con la chiave di OpenRouter al posto di quella Anthropic. Serve per confrontare anche
modelli di altri fornitori (il «secondo fornitore» della proposta v0.2) con un solo account.

```bash
export OPENROUTER_API_KEY=...
uv run python -m passo_eval --adapter live --provider openrouter --model anthropic/claude-haiku-5.5 --cases ev_01 --no-hints
make eval-live PROVIDER=openrouter MODEL=anthropic/claude-sonnet-5.5
make eval-live PROVIDER=openrouter MODEL=<altro/modello>   # qualsiasi modello con output strutturato
```

- **Nomi dei modelli**: quelli del catalogo di OpenRouter (`anthropic/claude-sonnet-5.5`, con il punto). All'avvio
  l'adattatore legge il catalogo: se il nome non c'è, o il prezzo è dinamico, si ferma senza chiamare nulla.
- **Prezzi**: letti dal catalogo all'avvio, non da `models.json`. Il costo registrato è quello che OpenRouter
  dichiara nella risposta (comprende il suo ricarico).
- **Instradamento**: solo fornitori che supportano l'output strutturato e che non conservano i dati per
  addestramento, a un prezzo non superiore a quello letto all'avvio.
- **PDF**: lettura nativa se il modello la offre, altrimenti l'OCR di OpenRouter (2 $ ogni 1000 pagine), già
  compreso nella prenotazione.
- **Dati**: OpenRouter si aggiunge come intermediario. Oggi passano solo i file del catalogo sintetico.
- **Non provato**: da questo ambiente openrouter.ai non è raggiungibile, quindi l'adattatore è verificato solo con
  risposte simulate. La prima chiamata di prova qui sopra serve anche a questo.

## Cosa misura e cosa no

- **Sì (M1, M3)**: esattezza per campo, omissioni, dati inventati, campi da verificare, latenza p50/p95, costo per
  caso e per consegna corretta; indizi con citazione valida, rifiuti senza fonte corretti, latenza.
- **Esito provvisorio dell'ipotesi 1 (M2)**: dati inventati ≤ 1 su 20 e zero conferme automatiche escono dal
  report. Il confronto dei tempi manuale contro assistito (schema ABBA) richiede una persona davanti all'app: si fa
  con le prove della schermata Importa, contando le correzioni con la regola decisa il 18/12 (un campo che aveva già
  un valore e viene cambiato conta una volta per bozza).
- **Indizi**: 3 esercizi, quindi indicativi (rischio K6). Il timeout dell'indizio è 8 s: se Sonnet lo supera spesso,
  il report lo mostra come `TIMEOUT` e va deciso se alzarlo o usare un modello più rapido per gli indizi.
