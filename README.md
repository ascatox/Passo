# Passo

Assistente allo studio per ragazzi di 11–19 anni. Questo repository contiene lo **Sprint 1**:
importazione e conferma delle consegne su campioni sintetici, solo in locale, con estrazione in
**replay** (nessuna chiamata a servizi AI a pagamento, nessuna risorsa cloud).

Documenti di progetto in [`docs/`](docs/) (architettura, sprint, contratti, demo, roadmap, revisione)
e in [`design/Guida.md`](design/Guida.md). Il rapporto di consegna è in
[`docs/Rapporto_Sprint_1.md`](docs/Rapporto_Sprint_1.md).

## Avvio rapido

Prerequisiti: Docker con Compose v2 e `make`. Per test e controlli anche [uv](https://docs.astral.sh/uv/) e Node 22.

```bash
make up        # db (supabase/postgres con pgmq), core, ai, worker, web
make migrate   # Alembic
make seed      # due famiglie di prova, due profili, catalogo sintetico (ripetibile)
open http://localhost:5173
```

I servizi partono anche prima della migrazione: `/readyz` del core risponde 503 e il worker non
elabora job finché lo schema non esiste.

| Comando | Cosa fa |
|---|---|
| `make test` | Test Python (unitari e di integrazione su un database effimero `passo_test`) e unit test web |
| `make e2e` | Playwright sullo stack avviato |
| `make check` | Ruff, snapshot dei contratti, tipi TypeScript |
| `make contracts` | Rigenera snapshot dei contratti, OpenAPI e codici d'errore del web dopo una modifica voluta |
| `make demo-fault FAULT=TIMEOUT CASE=case_7f3a ATTEMPT=1` | Guasto simulato nel replay (solo `PASSO_ENV=local/test`) |
| `make demo-fault-clear` | Rimuove i guasti simulati |
| `make reset-trials HOUSEHOLD=fam-1` | Azzera prove, bozze, impegni e job di una famiglia, lasciando il seed |
| `make ipad` | Interfaccia su HTTPS in rete locale per Safari su iPad (contesto sicuro) |
| `make c1` | Misura C1 da zero (distrugge il volume locale del database) |

## Struttura

```
apps/web            React + Vite: vista Importa, modalità manuale e assistita
services/core       FastAPI: API pubblica /v1 (porta 8000) e API interna per il worker (porta 8001, mai pubblicata)
services/ai         FastAPI privato: estrazione in replay, scenari di guasto da configurazione
services/worker     Consegna dei job da pgmq, tentativi, retry; nessun accesso alle tabelle di famiglia
packages/contracts  Modelli Pydantic, enum ErrorCode, snapshot degli schemi
db                  Migrazioni Alembic (unica autorità), seed e reset
synthetic           Catalogo chiuso: PNG, trascrizioni, replay e valori attesi per lo scorer
tests/integration   Test di integrazione (isolamento, permessi, import, guasti, cadute, conferme, prove)
```

## Profili e dati

Solo dati sintetici. Famiglie `fam-1` e `fam-2` («Famiglia di prova 1/2»), profili «Profilo A» e
«Profilo B», esempi con ID opachi `case_7f3a` («Esempio A») e `case_c21b` («Esempio B»).
L'identità demo è un JWT emesso dal core con `POST /dev/login`, attivo solo con `PASSO_ENV=local|test`.
