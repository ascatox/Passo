# Fase 6b · Staging e misure con il modello vero · Rapporto

21 dicembre 2026 · Parte della Fase 6 che richiede risorse reali (decisioni D1 Render, D2 chiamate vere con tetto di
10 €/mese, D3 Supabase Free). B22 staging, B23b misure con il modello vero, B24b demo da staging.

## B22 · Staging

| Voce | Valore |
|---|---|
| Indirizzo | https://passo-50ab.onrender.com |
| Render | un solo web service **gratuito** (Frankfurt): nginx, passo-core, passo-ai e passo-worker nello stesso container (`docker/staging.Dockerfile`) |
| Supabase | progetto Free, Session pooler eu-west-2; Auth con chiavi ES256 (JWKS); bucket privato `sources` |
| Modello | `PASSO_AI_MODE=LIVE` tramite OpenRouter, `anthropic/claude-sonnet-5.5`, tetto 7 €/mese nel database (`ai.spend_month`) |
| Guida | `docs/Staging_Render_gratuito.md` |

Prova di fumo (`scripts/staging_smoke.py --hint --load 30`), 21/12: tutto passato. Login dei due profili con token
ES256; isolamento tra famiglie su `/v1/me` e sulle fonti (TI01, TI05); caricamento nel bucket privato, URL firmato,
eliminazione con URL ancora valido che risponde 404; indizio dal modello vero con due citazioni corrette (3 s);
120 richieste in 5 s (S5).

Problemi incontrati e correzioni:

| Problema | Correzione |
|---|---|
| Ruoli del database assenti (migrazioni mai lanciate, Antonio senza Mac): i tentativi falliti hanno fatto scattare il blocco del pooler (`ECIRCUITBREAKER`) | PR #10: con `PASSO_MIGRATION_DATABASE_URL` il container esegue migrazioni, ruoli, bucket e dati sintetici all'avvio |
| I servizi, ripartiti comunque, tenevano vivo il blocco | PR #11: nginx parte subito, il resto solo dopo il bootstrap riuscito, nuovo tentativo ogni 10 minuti |
| Il core si fermava con `PASSO_AI_MODE=LIVE` (controllo rimasto dalla Fase 2) | PR #12: il core accetta REPLAY o LIVE; il modello lo chiama solo passo-ai |
| Login: `PASSO_AUTH_APIKEY` mancante, poi password demo diversa da quella attesa | Configurazione su Render |

## B23b · Sonnet 5.5 e Haiku 5.5 a confronto

20 casi sintetici di estrazione e 24 richieste di indizio (`make eval-live PROVIDER=openrouter`), 21/12. Rapporti
completi in `docs/valutazione/`.

**Primo giro: tutte le estrazioni rifiutate.** L'API rifiutava lo schema dell'estrazione («compiled grammar is too
large»), con entrambi i modelli e con ogni fornitore di OpenRouter (Anthropic, Vertex, Azure): l'errore viene
dall'output strutturato di Anthropic, quindi avrebbe colpito anche l'adattatore diretto. Gli indizi funzionavano.
Correzione nell'adattatore: lo schema chiesto al modello non ha `bbox` nelle evidenze (il modello non dà coordinate
affidabili, il contratto le ammette assenti) e `inference_note` è una stringa semplice, vuota quando non serve; la
risposta torna alla forma del contratto prima della validazione. Il contratto non cambia.

**Falso allarme nel giudice.** Su ev_12 Sonnet ha citato «pagine 60-72» da un testo con «60–72» (trattino lungo): la
valutazione lo contava come riferimento inventato e bloccava la prova. Il confronto delle citazioni ora ignora le
varianti tipografiche di trattini e apostrofi; ev_12 rilanciato da solo: nessun blocco.

| Misura | Sonnet 5.5 | Haiku 5.5 |
|---|---|---|
| Risposte valide | 20 su 20 | 20 su 20 |
| Esattezza dei campi | 99,2% | 99,2% |
| Consegne corrette | 25 su 26 | 25 su 26 |
| Omissioni | 1 (ev_15, un esercizio) | 0 |
| **Dati inventati** | **0** | **1** (ev_15, un esercizio) |
| Campi da verificare | 19% | 17% |
| Latenza estrazione p50 / p95 | 4,2 / 6,9 s | 6,5 / 12,8 s |
| Costo per caso | 0,0185 € | 0,0014 € |
| Indizi con citazione valida | 12 su 12 | 12 su 12 |
| Rifiuti senza fonte corretti | 12 su 12 | 12 su 12 |
| Risultati anticipati | 0 | 0 |
| Latenza indizio p50 / p95 | 2,0 / 2,4 s | 1,2 / 4,1 s |

Spesa reale dei giri (dal contatore della chiave OpenRouter): circa 0,45 €.

### Raccomandazione (M3)

- **Estrazione: Sonnet 5.5.** Qualità quasi uguale, ma Haiku ha inventato un esercizio (al limite del criterio ≤ 1)
  mentre Sonnet ne ha omesso uno: per Passo un dato inventato è peggio di uno mancante, perché lo studente rischia di
  non accorgersene. Sonnet è anche più rapido qui (p95 6,9 s contro 12,8 s). Il costo resta piccolo: con 7 €/mese
  sono circa 370 importazioni.
- **Indizi: Sonnet 5.5 per ora.** Le misure automatiche sono pari; la qualità didattica degli indizi non la misurano
  e va giudicata dal tutor sui 10 esercizi revisionati (§4.6). Haiku resta l'alternativa se il costo degli indizi
  crescesse: basta cambiare `models.json`.
- Limite: 20 casi sintetici e 3 esercizi non revisionati; un caso di differenza non è statisticamente significativo.

## B24b · Demo da staging

Da fare da Antonio sull'iPad: percorso di `docs/Demo.md` e, se possibile, `docs/Checklist_VoiceOver.md` su
https://passo-50ab.onrender.com.

## Aperti

- Togliere `PASSO_MIGRATION_DATABASE_URL` da Render dopo ogni bootstrap riuscito.
- La chiave OpenRouter usata per il confronto è stata scritta in chat: va revocata e, se serve, ricreata.
- S3 (avvisi sui 5xx) resta aperto.
