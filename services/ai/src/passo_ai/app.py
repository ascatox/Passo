"""passo-ai: servizio privato di estrazione. Nessuna credenziale DB, Storage o fornitore reale nello Sprint 1."""

from __future__ import annotations

import hmac
import logging
import os
from pathlib import Path
from typing import Annotated

from fastapi import Depends, FastAPI, Header, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from passo_contracts.errors import ErrorCode, Problem
from passo_contracts.extraction import ExtractRequest, ExtractResponse
from passo_contracts.hint import HintEnvelope, HintRequest

from .replay import AdapterError, ReplayAdapter, Scenario

log = logging.getLogger("passo.ai")

STATUS = {
    ErrorCode.TIMEOUT: 504,
    ErrorCode.INVALID_RESPONSE: 502,
    ErrorCode.BUDGET_EXCEEDED: 429,
    ErrorCode.CASE_INTEGRITY_FAILED: 422,
}


def _problem(status: int, code: ErrorCode) -> JSONResponse:
    body = Problem(title=code.value, status=status, code=code)
    return JSONResponse(body.model_dump(mode="json", by_alias=True, exclude_none=True), status_code=status,
                        media_type="application/problem+json")


def _default_synthetic() -> Path:
    return Path(__file__).resolve().parents[4] / "synthetic"


def create_app(adapter: ReplayAdapter | None = None, service_token: str | None = None) -> FastAPI:
    env = os.environ.get("PASSO_ENV", "local")
    mode = os.environ.get("PASSO_AI_MODE", "REPLAY")
    if mode != "REPLAY":
        raise RuntimeError("Sprint 1: nessuna chiamata a servizi AI a pagamento. Solo PASSO_AI_MODE=REPLAY.")
    token = service_token if service_token is not None else os.environ.get("PASSO_SERVICE_TOKEN", "")
    if not token:
        raise RuntimeError("PASSO_SERVICE_TOKEN mancante")
    if adapter is None:
        scenario_path = os.environ.get("PASSO_REPLAY_SCENARIO")
        scenario = Scenario(Path(scenario_path) if scenario_path else None, enabled=env in {"local", "test"})
        if scenario_path and not scenario.enabled:
            log.warning("scenario di guasto ignorato: PASSO_ENV=%s", env)
        adapter = ReplayAdapter(Path(os.environ.get("PASSO_SYNTHETIC_DIR", str(_default_synthetic()))), scenario,
                                int(os.environ.get("PASSO_REPLAY_TIMEOUT_DELAY_MS", "0")))

    app = FastAPI(title="Passo ai (privato)", version="0.1.0", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.adapter = adapter

    def service(x_passo_service_token: Annotated[str | None, Header()] = None) -> None:
        if not x_passo_service_token or not hmac.compare_digest(x_passo_service_token, token):
            raise AdapterError(ErrorCode.UNAUTHENTICATED)

    @app.exception_handler(AdapterError)
    async def _adapter_error(_: Request, exc: AdapterError) -> JSONResponse:
        status = 401 if exc.code is ErrorCode.UNAUTHENTICATED else STATUS.get(exc.code, 500)
        log.info("estrazione non riuscita: %s", exc.code.value)
        return _problem(status, exc.code)

    @app.exception_handler(RequestValidationError)
    async def _invalid(_: Request, exc: RequestValidationError) -> JSONResponse:
        return _problem(422, ErrorCode.VALIDATION_FAILED)

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok", "mode": adapter.mode.value}

    @app.post("/internal/v1/extract", response_model=ExtractResponse, dependencies=[Depends(service)])
    async def extract(req: ExtractRequest) -> JSONResponse:
        res = await adapter.extract(req)
        log.info("estrazione completata: %d bozze, tentativo %d", len(res.result.drafts), req.attempt)
        return JSONResponse(res.model_dump(mode="json", by_alias=True))

    @app.post("/internal/v1/hint", response_model=HintEnvelope, dependencies=[Depends(service)])
    async def hint(req: HintRequest) -> JSONResponse:
        """Indizio con fonte (B16). Il contratto vieta richieste senza estratti: senza fonte, nessuna chiamata."""
        res = await adapter.hint(req)
        log.info("indizio: %s, %d estratti", res.output.status.value, len(req.excerpts))
        return JSONResponse(res.model_dump(mode="json"))

    @app.get("/internal/v1/stats", dependencies=[Depends(service)])
    def stats() -> dict:
        """Contatore delle invocazioni dell'adattatore (evidenza C6, C8 e T05: zero indizi senza estratti)."""
        return {"extract_calls": adapter.calls, "hint_calls": adapter.hint_calls, "mode": adapter.mode.value}

    return app
