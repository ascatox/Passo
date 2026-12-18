# Passo

Assistente allo studio per ragazzi di 11–19 anni. Questo repository contiene lo **Sprint 1**
(importazione e conferma delle consegne su campioni sintetici) e la **Fase 2** (login con Supabase Auth
locale e isolamento tra famiglie, profilo e disponibilità, agenda con conflitti tra fonti, ritagli di
evidenza) e la **Fase 3** (planner deterministico del giorno, vista Oggi con piano accettato esplicitamente,
riordino, rifiuto e ripianificazione dopo un ritardo) e la **Fase 4** (studio guidato a passaggi con aiuti curati,
pausa e ripresa anche senza rete, riepilogo selettivo) e la **Fase 5** (materiali sintetici caricati e verificati,
indizio con fonte citata o rifiuto senza evidenza, eliminazione completa) e la **Fase 6a** (verifiche di accessibilità su
tutte le schermate, 20 casi di valutazione con `make eval`, adattatore Anthropic spento finché non c'è un tetto di spesa,
prova generale della demo). In locale tutto gira con estrazione in **replay**: nessuna chiamata a servizi AI a pagamento,
nessuna risorsa cloud. La **Fase 6b** aggiunge lo staging su Render e Supabase ([`render.yaml`](render.yaml),
[`docs/Staging_Render.md`](docs/Staging_Render.md)) e la misura su un modello vero con tetto di spesa
([`docs/Valutazione_modello.md`](docs/Valutazione_modello.md)): entrambi si attivano solo con chiavi e account che
non sono nel repository.

Documenti di progetto in [`docs/`](docs/) (architettura, sprint, contratti, demo, roadmap, revisione)
e in [`design/Guida.md`](design/Guida.md). Rapporti di consegna:
[`docs/Rapporto_Sprint_1.md`](docs/Rapporto_Sprint_1.md), [`docs/Rapporto_Fase_2.md`](docs/Rapporto_Fase_2.md) e
[`docs/Rapporto_Fase_3.md`](docs/Rapporto_Fase_3.md), [`docs/Rapporto_Fase_4.md`](docs/Rapporto_Fase_4.md) e
[`docs/Rapporto_Fase_5.md`](docs/Rapporto_Fase_5.md), [`docs/Rapporto_Fase_6a.md`](docs/Rapporto_Fase_6a.md).

## Avvio rapido

Prerequisiti: Docker con Compose v2 e `make`. Per test e controlli anche [uv](https://docs.astral.sh/uv/) e Node 22.

```bash
make up        # db (supabase/postgres con pgmq), auth (Supabase Auth), core, ai, worker, web
make migrate   # Alembic
make seed      # famiglie e profili di prova, catalogo sintetico, account in Supabase Auth (ripetibile)
open http://localhost:5173
```

Accesso con gli account di prova creati da `make seed` (solo locale, dominio riservato `passo.test`):

| Account | Password | Famiglia | Profilo studente |
|---|---|---|---|
| `profilo-a@passo.test` | `passo-locale-2026` | Famiglia di prova 1 | Profilo A |
| `profilo-b@passo.test` | `passo-locale-2026` | Famiglia di prova 2 | Profilo B |

La password si cambia con `PASSO_DEMO_PASSWORD` in `.env` (poi `make seed`). Le registrazioni sono disattivate.

I servizi partono anche prima della migrazione: `/readyz` del core risponde 503 e il worker non
elabora job finché lo schema non esiste.

| Comando | Cosa fa |
|---|---|
| `make test` | Test Python (unitari e di integrazione su un database effimero `passo_test`) e unit test web |
| `make e2e` | Playwright sullo stack avviato |
| `make check` | Ruff, snapshot dei contratti, tipi TypeScript |
| `make eval` | Valutazione di estrazione e indizi su 20 casi sintetici con il replay (verifica l'harness, nessuna spesa). Report in `var/eval/` |
| `make contracts` | Rigenera snapshot dei contratti, OpenAPI e codici d'errore del web dopo una modifica voluta |
| `make demo-fault FAULT=TIMEOUT CASE=case_7f3a ATTEMPT=1` | Guasto simulato nel replay (solo `PASSO_ENV=local/test`) |
| `make demo-fault-clear` | Rimuove i guasti simulati |
| `make reset-trials HOUSEHOLD=fam-1` | Azzera prove, bozze, agenda, conflitti e job di una famiglia, lasciando il seed |
| `make ipad` | Interfaccia su HTTPS in rete locale per Safari su iPad (contesto sicuro) |
| `make ipad-offline` | Build con service worker su HTTPS in rete locale, per provare la riapertura senza rete su iPad |
| `make c1` | Misura C1 da zero (distrugge il volume locale del database) |

## Struttura

```
apps/web            React + Vite: accesso, viste Importa (manuale e assistita, ritagli), Agenda, Oggi, Studio, Materiali e Profilo
                    Service worker (solo nella build) e IndexedDB per lo studio senza rete (Fase 4)
services/core       FastAPI: API pubblica /v1 (porta 8000) e API interna per il worker (porta 8001, mai pubblicata)
                    Identità da token Supabase, profilo e disponibilità, agenda e conflitti (Fase 2), piani (Fase 3)
                    Sessioni di studio, eventi idempotenti, riepiloghi (Fase 4); contenuti curati in passo_core/content
                    Fonti caricate e verificate, ricerca testuale Postgres, indizio con fonte, eliminazione (Fase 5)
                    Planner e sessione di studio puri e deterministici in passo_core.domain (nessuna AI)
services/ai         FastAPI privato: estrazione e indizi in replay, scenari di guasto da configurazione
services/worker     Consegna dei job da pgmq, tentativi, retry; nessun accesso alle tabelle di famiglia
packages/contracts  Modelli Pydantic, enum ErrorCode, snapshot degli schemi
db                  Migrazioni Alembic (unica autorità), seed e reset
synthetic           Catalogo chiuso: PNG, trascrizioni, replay con riquadri misurati, valori attesi per lo scorer
tests/integration   Test di integrazione (TI01–TI08, permessi, import, guasti, cadute, conferme, prove, agenda, profilo, piani, studio)
```

## Profili e dati

Solo dati sintetici. Famiglie `fam-1` e `fam-2` («Famiglia di prova 1/2»), profili «Profilo A» e
«Profilo B», esempi con ID opachi `case_7f3a` («Esempio A»), `case_9d4e` («Esempio A bis»: la stessa
verifica con un'altra data, per il conflitto T09) e `case_c21b` («Esempio B»).

L'identità è un access token di **Supabase Auth locale** (GoTrue, la stessa immagine della Supabase CLI, in
compose sullo stesso Postgres). Il core verifica firma, `aud`, `iss`, `exp` e `role = authenticated`, poi legge
la membership a ogni richiesta: la famiglia non viene mai dal client e una revoca vale alla richiesta
successiva. `POST /dev/login` dello Sprint 1 non esiste più. `make test` esegue anche i test di login reale se
Supabase Auth risponde su `127.0.0.1:9999` (con `make up`), altrimenti li salta e lo dice.
