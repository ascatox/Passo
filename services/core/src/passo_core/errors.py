"""Errori problem+json senza dati originali (S1-10)."""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from passo_contracts.errors import ErrorCode, Problem, ProblemLocation

log = logging.getLogger("passo.core")

PROBLEM = "application/problem+json"


class ApiError(Exception):
    def __init__(self, status: int, code: ErrorCode, title: str | None = None, **extra: object) -> None:
        super().__init__(code.value)
        self.status = status
        self.code = code
        self.title = title or code.value
        self.extra = extra


def problem_response(status: int, code: ErrorCode, title: str | None = None, **extra: object) -> JSONResponse:
    body = Problem(title=title or code.value, status=status, code=code, **extra)
    return JSONResponse(body.model_dump(mode="json", by_alias=True, exclude_none=True), status_code=status,
                        media_type=PROBLEM)


_STATUS_CODES = {
    401: ErrorCode.UNAUTHENTICATED,
    403: ErrorCode.FORBIDDEN,
    404: ErrorCode.NOT_FOUND,
    405: ErrorCode.NOT_FOUND,
    503: ErrorCode.NOT_READY,
}


def install(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError) -> JSONResponse:
        return problem_response(exc.status, exc.code, exc.title, **exc.extra)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Solo posizione e tipo: mai input, messaggio o contesto (che possono ripetere i dati inviati).
        errors = [ProblemLocation(loc=[str(p) if not isinstance(p, int) else p for p in e.get("loc", ())],
                                  type=str(e.get("type", "invalid"))) for e in exc.errors()]
        log.info("richiesta non valida: %s", ",".join(sorted({e.type for e in errors})))
        return problem_response(422, ErrorCode.VALIDATION_FAILED, "Richiesta non valida", errors=errors)

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = _STATUS_CODES.get(exc.status_code, ErrorCode.INTERNAL)
        return problem_response(exc.status_code, code)

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        # Nessun messaggio dell'eccezione nei log: può contenere valori dei campi.
        log.error("errore non gestito: %s", type(exc).__name__)
        return problem_response(500, ErrorCode.INTERNAL)
