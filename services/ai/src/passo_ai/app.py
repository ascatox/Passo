"""passo-ai: servizio privato di estrazione e indizi. Nessuna credenziale DB o Storage.

REPLAY (predefinito): risposte registrate, nessuna spesa. LIVE: AnthropicAdapter, o OpenRouterAdapter con
PASSO_AI_PROVIDER=openrouter, solo con tetto di spesa (D2)."""

from __future__ import annotations

import hmac
import json
import logging
import os
import time
from pathlib import Path
from typing import Annotated

import anthropic
import httpx
from fastapi import Depends, FastAPI, Header, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from passo_contracts.capture import CaptureEnvelope, CaptureRequest
from passo_contracts.errors import ErrorCode, Problem
from passo_contracts.extraction import ExtractRequest, ExtractResponse, Usage
from passo_contracts.formulary import FormularyEnvelope, FormularyRequest
from passo_contracts.hint import HintEnvelope, HintRequest
from passo_contracts.oral import (
    CompareEnvelope,
    CompareRequest,
    ConceptsEnvelope,
    ConceptsRequest,
    OralMeta,
    OralMode,
    validate_compare,
    validate_concepts,
)

from .anthropic_adapter import AnthropicAdapter, ModelConfig
from .budget import LedgerUnavailable, PgSpendCap, SpendCap
from .openrouter_adapter import OpenRouterAdapter
from .openrouter_adapter import load_config as openrouter_config
from .oral_concepts import ENGINE_VERSION, curated_covers, extract_concepts
from .oral_rules import compare
from .replay import AdapterError, ReplayAdapter, Scenario

log = logging.getLogger("passo.ai")

STATUS = {
    ErrorCode.TIMEOUT: 504,
    ErrorCode.INVALID_RESPONSE: 502,
    ErrorCode.BUDGET_EXCEEDED: 429,
    ErrorCode.CASE_INTEGRITY_FAILED: 422,
    ErrorCode.CAPTURE_UNHANDLED: 422,
    ErrorCode.AI_UNAVAILABLE: 503,
}


def _problem(status: int, code: ErrorCode) -> JSONResponse:
    body = Problem(title=code.value, status=status, code=code)
    return JSONResponse(body.model_dump(mode="json", by_alias=True, exclude_none=True), status_code=status,
                        media_type="application/problem+json")


def _default_synthetic() -> Path:
    return Path(__file__).resolve().parents[4] / "synthetic"


def catalog_sha256(synthetic_dir: Path) -> set[str]:
    """Hash ammessi: catalogo dell'app e casi di valutazione (synthetic/extraction). Nient'altro."""
    out: set[str] = set()
    for path in (synthetic_dir / "catalog.json", synthetic_dir / "extraction" / "catalog.json"):
        if path.exists():
            out |= {c["sha256"] for c in json.loads(path.read_text(encoding="utf-8"))["cases"]}
    return out


def material_sha256(synthetic_dir: Path) -> set[str]:
    """Materiali di studio sintetici: le sole fonti che «Ripeti con Passo» può far leggere al fornitore."""
    path = synthetic_dir / "materials" / "materials.json"
    if not path.exists():
        return set()
    return {m["sha256"] for m in json.loads(path.read_text(encoding="utf-8"))["materials"]}


PROVIDERS = {"anthropic": "ANTHROPIC_API_KEY", "openrouter": "OPENROUTER_API_KEY"}


def _check_writable(ledger: Path) -> None:
    """Il registro deve essere scrivibile prima della prima chiamata: altrimenti il tetto non si può garantire
    (su Render, un disco montato senza permessi per l'utente del container)."""
    try:
        ledger.parent.mkdir(parents=True, exist_ok=True)
        probe = ledger.parent / f".scrivibile-{os.getpid()}"
        probe.write_text("ok", encoding="utf-8")
        probe.unlink()
    except OSError as exc:
        raise RuntimeError(f"PASSO_AI_SPEND_LEDGER non scrivibile ({type(exc).__name__}): "
                           "il tetto non è garantito") from None


def live_adapter(env: dict[str, str] | None = None) -> AnthropicAdapter:
    """PASSO_AI_MODE=LIVE (decisione D2): servono chiave, tetto di spesa e registro della spesa.
    Senza uno di questi il servizio non parte, invece di chiamare il fornitore senza limiti."""
    env = dict(os.environ if env is None else env)
    provider = env.get("PASSO_AI_PROVIDER", "anthropic")
    if provider not in PROVIDERS:
        raise RuntimeError("PASSO_AI_PROVIDER ammessi: anthropic (predefinito), openrouter")
    key_name = PROVIDERS[provider]
    if not env.get(key_name):
        raise RuntimeError(f"PASSO_AI_MODE=LIVE con {provider} richiede {key_name}")
    try:
        limit = float(env.get("PASSO_AI_BUDGET_EUR", ""))
    except ValueError:
        limit = 0.0
    if not limit > 0:
        raise RuntimeError("PASSO_AI_MODE=LIVE richiede PASSO_AI_BUDGET_EUR > 0 (tetto mensile in euro)")
    ledger = env.get("PASSO_AI_SPEND_LEDGER")
    spend_db = env.get("PASSO_AI_SPEND_DATABASE_URL")
    if not ledger and not spend_db:
        raise RuntimeError("PASSO_AI_MODE=LIVE richiede PASSO_AI_SPEND_LEDGER o PASSO_AI_SPEND_DATABASE_URL "
                           "(registro della spesa)")
    if spend_db:
        try:
            cap = PgSpendCap(limit, spend_db)
        except LedgerUnavailable:
            # Database giù (es. pooler di Supabase): il servizio parte comunque, ma ogni chiamata a pagamento
            # è rifiutata (AI_UNAVAILABLE) finché il registro non risponde. Così il container dello staging
            # non cade in un ciclo di riavvii e torna da solo quando torna il database.
            log.warning("registro della spesa non raggiungibile all'avvio: niente chiamate LIVE finché non torna")
            cap = PgSpendCap(limit, spend_db, verify=False)
        except Exception as exc:  # permessi o tabella mancante: configurazione sbagliata, meglio fermarsi
            raise RuntimeError(f"registro della spesa nel database non utilizzabile ({type(exc).__name__})") from None
    else:
        _check_writable(Path(ledger))
        cap = SpendCap(limit, Path(ledger))
    synthetic = Path(env.get("PASSO_SYNTHETIC_DIR", str(_default_synthetic())))
    model = env.get("PASSO_AI_MODEL") or None
    capture = env.get("PASSO_AI_CAPTURE_LIVE") == "1"  # CR-001: testo libero al fornitore solo se autorizzato
    # CR-004: pagine e testo detto al fornitore solo se autorizzati a parte, e solo per i materiali sintetici
    oral = material_sha256(synthetic) if env.get("PASSO_AI_ORAL_LIVE") == "1" else None
    if provider == "openrouter":
        headers = {"Authorization": f"Bearer {env[key_name]}", "X-Title": "Passo"}
        with httpx.Client(timeout=15, headers=headers) as http:
            config = openrouter_config(http, override_model=model)
        return OpenRouterAdapter(httpx.AsyncClient(headers=headers), config, cap, catalog_sha256(synthetic),
                                 capture_enabled=capture, oral_sha256=oral)
    config = ModelConfig.load(override_model=model)
    client = anthropic.AsyncAnthropic(api_key=env[key_name])
    return AnthropicAdapter(client, config, cap, catalog_sha256(synthetic), capture_enabled=capture, oral_sha256=oral)


def _rules_meta(started: float) -> OralMeta:
    return OralMeta(mode=OralMode.RULES, engine_version=ENGINE_VERSION,
                    latency_ms=int((time.perf_counter() - started) * 1000),
                    usage=Usage(cost_known=True, cost_eur=0.0))


def create_app(adapter: ReplayAdapter | AnthropicAdapter | None = None, service_token: str | None = None) -> FastAPI:
    env = os.environ.get("PASSO_ENV", "local")
    mode = os.environ.get("PASSO_AI_MODE", "REPLAY")
    if mode not in {"REPLAY", "LIVE"}:
        raise RuntimeError("PASSO_AI_MODE ammessi: REPLAY (predefinito) o LIVE (solo con tetto di spesa, D2)")
    token = service_token if service_token is not None else os.environ.get("PASSO_SERVICE_TOKEN", "")
    if not token:
        raise RuntimeError("PASSO_SERVICE_TOKEN mancante")
    if adapter is None and mode == "LIVE":
        adapter = live_adapter()
        log.warning("passo-ai in modalità LIVE: chiamate reali con tetto di %s €", adapter.cap.limit_eur)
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
        # capture: LIVE (fornitore reale autorizzato), REPLAY (frasi sintetiche, solo demo e test) oppure OFF.
        return {"status": "ok", "mode": adapter.mode.value, "capture": adapter.capture_mode}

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

    @app.post("/internal/v1/formulary", response_model=FormularyEnvelope, dependencies=[Depends(service)])
    async def formulary(req: FormularyRequest) -> JSONResponse:
        """Formulario in bozza (B20). Come per l'indizio, il contratto vieta richieste senza estratti."""
        res = await adapter.formulary(req)
        log.info("formulario: %d voci proposte, %d estratti", len(res.output.items), len(req.excerpts))
        return JSONResponse(res.model_dump(mode="json"))

    @app.post("/internal/v1/capture", response_model=CaptureEnvelope, dependencies=[Depends(service)])
    async def capture(req: CaptureRequest) -> JSONResponse:
        """Interpretazione di un messaggio (CR-001): operazioni tipizzate, mai scritture. Nei log solo conteggi."""
        res = await adapter.capture(req)
        log.info("acquisizione: %d operazioni proposte", len(res.output.ops))
        return JSONResponse(res.model_dump(mode="json"))

    def _live(allowed: bool, shas: set[str]) -> bool:
        """Il fornitore solo se acceso, autorizzato dal core e per i materiali ammessi; altrimenti le regole."""
        sources = getattr(adapter, "oral_sources", None)
        return bool(allowed and getattr(adapter, "oral_enabled", False) and sources is not None and shas <= sources)

    @app.post("/internal/v1/oral/concepts", response_model=ConceptsEnvelope, dependencies=[Depends(service)])
    async def oral_concepts(req: ConceptsRequest) -> JSONResponse:
        """Concetti attesi dalle sole pagine ricevute (CR-004 O2): regole locali, salvo LIVE autorizzato
        (PASSO_AI_ORAL_LIVE=1). La griglia curata ha la precedenza: per le sue pagine non si chiama nessuno.
        Se il fornitore fallisce si risponde con l'errore, senza ripiegare sulle regole."""
        started = time.perf_counter()
        live = _live(req.allow_provider, {p.source_sha for p in req.pages}) and not curated_covers(req)
        if live:
            res = await adapter.oral_concepts(req)
        else:
            output = await run_in_threadpool(lambda: validate_concepts(extract_concepts(req), req))
            res = ConceptsEnvelope(output=output, meta=_rules_meta(started))
        log.info("concetti: %d da %d pagine (%s)", len(res.output.concepts), len(req.pages), res.meta.mode.value)
        return JSONResponse(res.model_dump(mode="json"))

    @app.post("/internal/v1/oral/compare", response_model=CompareEnvelope, dependencies=[Depends(service)])
    async def oral_compare(req: CompareRequest) -> JSONResponse:
        """Confronto tra testo confermato e griglia (CR-004 O3). Nei log solo conteggi, mai il testo."""
        started = time.perf_counter()
        if _live(req.allow_provider, {r.source_sha for c in req.concepts for r in c.refs}):
            res = await adapter.oral_compare(req)
        else:
            output = await run_in_threadpool(lambda: validate_compare(compare(req), req))
            res = CompareEnvelope(output=output, meta=_rules_meta(started))
        log.info("confronto: %d concetti, %d turni (%s)", len(req.concepts), len(req.turns), res.meta.mode.value)
        return JSONResponse(res.model_dump(mode="json"))

    @app.get("/internal/v1/stats", dependencies=[Depends(service)])
    def stats() -> dict:
        """Contatore delle invocazioni dell'adattatore (evidenza C6, C8 e T05: zero indizi senza estratti)."""
        return {"extract_calls": adapter.calls, "hint_calls": adapter.hint_calls,
                "formulary_calls": adapter.formulary_calls, "capture_calls": adapter.capture_calls,
                "mode": adapter.mode.value}

    return app
