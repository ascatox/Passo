# Passo · comandi (Sprint 1, Fasi 2–6). Tutto locale tranne i comandi staging-* (B22).
# Prerequisiti: Docker con Compose v2 e make. Per check/test/e2e anche uv e Node 22.
SHELL := /bin/bash
-include .env
export

COMPOSE ?= docker compose
DB_URL  ?= postgresql://postgres:$(or $(PASSO_DB_PASSWORD),postgres)@localhost:$(or $(PASSO_DB_PORT),54322)/postgres
HOUSEHOLD ?= fam-1
FAULT ?= TIMEOUT
CASE ?= *
ATTEMPT ?= *

.PHONY: help up down migrate seed check test test-unit e2e eval eval-live contracts reset-trials demo-fault demo-fault-clear \
        eval-oral voce voce-misura \
        logs ps ipad ipad-offline db-up clean c1 staging-migrate staging-seed staging-smoke prova-neon

help: ## Elenca i comandi
	@grep -hE '^[a-zA-Z0-9_-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-18s %s\n", $$1, $$2}'

up: ## Costruisce le immagini e avvia db, auth (Supabase Auth), core, ai, worker, web
	$(COMPOSE) up -d --build --wait db auth core
	$(COMPOSE) up -d --build ai worker web
	@echo "Interfaccia: http://localhost:$(or $(PASSO_WEB_PORT),5173)  ·  prontezza: curl -s localhost:8000/readyz"

voce: ## CR-004: come up, con la trascrizione locale (passo-stt, Whisper). Il primo avvio scarica il modello
	PASSO_STT_URL=http://stt:8200 $(COMPOSE) --profile voce up -d --build ai worker web stt
	@echo "Interfaccia: http://localhost:$(or $(PASSO_WEB_PORT),5173)"
	@echo "Modello pronto quando ready è true: $(COMPOSE) --profile voce exec stt python -c \
	'import urllib.request as u; print(u.urlopen(\"http://127.0.0.1:8200/healthz\").read())'"

STT_PY ?= uv run --all-packages --extra whisper python

voce-misura: ## CR-004: tracce sintetiche di 1, 3 e 5 minuti sul motore vero, rapporto in docs/valutazione/voce-O1.md
	$(STT_PY) scripts/misura_voce.py $(ARGS)

down: ## Ferma lo stack (i dati restano nel volume)
	$(COMPOSE) --profile voce down

db-up: ## Avvia solo PostgreSQL (per make test)
	$(COMPOSE) up -d --wait db

migrate: ## Applica le migrazioni Alembic
	$(COMPOSE) run --rm --build migrate

seed: ## Famiglie, profili, catalogo e account di prova in Supabase Auth locale (ripetibile)
	$(COMPOSE) run --rm migrate python -m passo_db.seed

reset-trials: ## Azzera prove, bozze, impegni, piani e sessioni di una famiglia: make reset-trials HOUSEHOLD=fam-1
	$(COMPOSE) run --rm migrate python -m passo_db.reset $(HOUSEHOLD)

demo-fault: ## Guasto simulato nel replay: make demo-fault FAULT=TIMEOUT CASE=case_7f3a ATTEMPT=1 (CASE=hint per gli indizi)
	@mkdir -p var/fault
	@echo '$(CASE) $(ATTEMPT) $(FAULT)' >> var/fault/replay-scenario.txt
	@echo "Scenario attivo:" && cat var/fault/replay-scenario.txt

demo-fault-clear: ## Rimuove ogni guasto simulato
	@rm -f var/fault/replay-scenario.txt && echo "Nessun guasto simulato"

check: ## Lint, snapshot dei contratti e controlli del web
	uv run ruff check .
	uv run python -m passo_contracts.snapshot
	cd apps/web && npm run check

test: db-up ## Test unitari e di integrazione (database effimero passo_test)
	PASSO_TEST_DATABASE_URL=$(DB_URL) uv run pytest
	cd apps/web && npm test

test-unit: ## Solo test senza database
	uv run pytest packages services
	cd apps/web && npm test

e2e: ## Test end-to-end Playwright sullo stack avviato (make up migrate seed)
	cd apps/web && PASSO_E2E_DB_URL=$(DB_URL) npx playwright test

eval: ## Valutazione su 20 casi e indizi con il replay (B23): verifica l'harness, nessuna spesa. Report in var/eval
	uv run python -m passo_eval

eval-live: ## Solo dopo D2: chiamate reali con tetto: make eval-live MODEL=claude-haiku-5-5 [PROVIDER=openrouter]
	uv run python -m passo_eval --adapter live $(if $(MODEL),--model $(MODEL)) $(if $(PROVIDER),--provider $(PROVIDER))

eval-oral: ## CR-004: casi e tempi del confronto orale (regole locali, nessuna spesa). Report in var/eval
	uv run python -m passo_eval.oral $(ARGS)

eval-capture: ## CR-002: frasi nuove sull'interpretazione del testo in replay (devono restare non gestite), nessuna spesa
	uv run python -m passo_eval.capture

eval-capture-live: ## Solo con autorizzazione: PASSO_AI_CAPTURE_LIVE=1 make eval-capture-live [MODEL=...] [PROVIDER=openrouter]
	uv run python -m passo_eval.capture --adapter live $(if $(MODEL),--model $(MODEL)) $(if $(PROVIDER),--provider $(PROVIDER))

STAGING_ENV ?= .env.staging
STAGING_RUN = docker run --rm --env-file $(STAGING_ENV) passo/migrate:local

$(STAGING_ENV):
	@echo "Manca $(STAGING_ENV): copia .env.staging.example e riempilo (docs/Staging_Render.md)"; exit 1

staging-migrate: $(STAGING_ENV) ## B22: migrazioni sul database Supabase dello staging (valori in .env.staging)
	$(COMPOSE) build migrate
	$(STAGING_RUN) alembic -c db/alembic.ini upgrade head

staging-seed: $(STAGING_ENV) ## B22: bucket privato, dati e account sintetici nello staging (ripetibile)
	$(COMPOSE) build migrate
	$(STAGING_RUN) python -m passo_db.storage_bucket
	$(STAGING_RUN) python -m passo_db.seed

staging-smoke: ## B22: prova di fumo contro lo staging: make staging-smoke URL=https://... [ARGS="--hint --load 30"]
	PASSO_STAGING_URL=$(URL) uv run python scripts/staging_smoke.py $(ARGS)

prova-neon: ## Staging completo in locale con un Postgres come Neon e un archivio S3 (solo Linux)
	scripts/prova_neon.sh

contracts: ## Rigenera gli snapshot dei contratti e dell'OpenAPI dopo una modifica voluta
	uv run python -m passo_contracts.snapshot --write
	uv run python services/core/tests/test_openapi_snapshot.py
	uv run python scripts/gen_web_types.py

ipad: ## Interfaccia su HTTPS in rete locale per Safari su iPad (contesto sicuro, S1-12)
	cd apps/web && PASSO_HTTPS=1 npx vite --host 0.0.0.0 --port 5443

ipad-offline: ## Build con service worker su HTTPS in rete locale: riapertura di Studio senza rete su iPad (B14)
	cd apps/web && npx vite build && PASSO_HTTPS=1 npx vite preview --host 0.0.0.0 --port 5444

c1: ## Misura C1 da zero: down -v, up, migrate, seed due volte
	./scripts/c1.sh

logs: ## Log dei servizi
	$(COMPOSE) logs -f --tail=100 core ai worker

ps:
	$(COMPOSE) ps

clean: ## Ferma tutto e cancella il volume del database
	$(COMPOSE) --profile voce down -v
