"""passo-core: API pubblica /v1 (porta pubblica) e API interna per il worker (porta separata)."""


import hashlib
import logging
import time
from collections.abc import Awaitable, Callable
from contextlib import asynccontextmanager, contextmanager
from datetime import date
from datetime import time as day_time
from typing import Annotated, Literal
from uuid import UUID

import httpx
from fastapi import Body, Depends, FastAPI, Header, Query, Request, Response
from fastapi.responses import JSONResponse, PlainTextResponse
from starlette.concurrency import run_in_threadpool

from passo_contracts.api import (
    ActivityCreate,
    ActivityUpdate,
    Agenda,
    AgendaItem,
    AvailabilityPut,
    AvailabilityView,
    BlockProgress,
    CaptureAnswer,
    CaptureConfirm,
    CaptureCreate,
    CaptureItemPatch,
    CaptureMessageIn,
    CaptureRevision,
    CaptureView,
    CatalogItem,
    Commitment,
    CompleteRequest,
    CompleteResponse,
    ConfirmResult,
    ConflictResolve,
    ConflictView,
    DeletionImpact,
    DistinctRequest,
    DocumentsConsentGrant,
    DocumentsConsentView,
    DocumentsRevokeResult,
    DraftCreate,
    DraftPatch,
    DraftView,
    EffectiveAvailability,
    Exercise,
    ExerciseSummary,
    Features,
    FormularyAsk,
    FormularyEntry,
    FormularyEntryPatch,
    FormularyView,
    HelpRequest,
    HelpResponse,
    HouseholdCreate,
    HouseholdErase,
    HouseholdEraseResult,
    ImportCreate,
    ImportView,
    LearningGoalPut,
    LearningView,
    MaterialItem,
    Me,
    OralActive,
    OralCompareRequest,
    OralConceptAdd,
    OralConceptPatch,
    OralConfig,
    OralConfirm,
    OralContest,
    OralFinish,
    OralGridConfirm,
    OralGridPropose,
    OralHintPut,
    OralHintRequest,
    OralMaterials,
    OralMaterialsPut,
    OralMemoryView,
    OralNext,
    OralProfileSettings,
    OralQuickStart,
    OralReviewCreate,
    OralReviewLink,
    OralReviewPreview,
    OralSessionCreate,
    OralSessionView,
    OralShare,
    OralShareCreate,
    OralShareDraft,
    OralShareExpiry,
    OralShareSnapshot,
    OralSttPut,
    OralSttView,
    OralTextPut,
    OralToolUse,
    OralTurnClose,
    OralTurnCreate,
    PageLink,
    PinChange,
    PinReset,
    PinResetResult,
    PinUnlock,
    PinUnlocked,
    PlanDay,
    PlanPreview,
    PlanRequest,
    PlanView,
    PreparationPatch,
    ProfilePatch,
    ReplanRequest,
    SameAsRequest,
    SameAsResult,
    SearchResult,
    SessionEventsIn,
    SessionEventsResult,
    SessionSourcesPut,
    SessionStart,
    SessionView,
    SkillCheckPut,
    SkillHistory,
    SourcePayload,
    SourceView,
    StudentProfile,
    SummaryItem,
    SummaryRequest,
    SummaryView,
    TrainingOffer,
    TrainingPut,
    TrainingStart,
    TrialClose,
    TrialCreate,
    TrialSwitch,
    TrialView,
    UploadRequest,
    UploadTicket,
)
from passo_contracts.errors import ErrorCode, Problem
from passo_contracts.speech import MAX_AUDIO_BYTES, base_media_type

from . import (
    activities,
    agenda,
    auth,
    capture,
    catalog,
    content,
    documents,
    drafts,
    formulary,
    hints,
    household,
    idempotency,
    imports,
    internal,
    learning,
    oral,
    oral_agenda,
    oral_ask,
    oral_compare,
    oral_evidence,
    oral_grid,
    oral_key,
    oral_map,
    oral_material,
    oral_memory,
    oral_quick,
    oral_review,
    oral_share,
    oral_stt,
    oral_stt_remote,
    pins,
    planning,
    profiles,
    sources,
    study,
    training,
    trials,
)
from .blobs import blob_store
from .db import Database, Principal, resolve_membership
from .errors import ApiError, install
from .settings import Settings

log = logging.getLogger("passo.core")

ERRORS = {code: {"model": Problem, "content": {"application/problem+json": {}}} for code in (401, 403, 404, 409, 410,
                                                                                             412, 413, 415, 422,
                                                                                             428, 503)}
PIN_ERRORS = {**ERRORS, 429: ERRORS[403]}


def _json(model, status: int = 200, headers: dict | None = None) -> JSONResponse:
    content = model if isinstance(model, dict | list) else model.model_dump(mode="json", by_alias=True)
    return JSONResponse(content, status_code=status, headers=headers)


def _etag(version: int) -> dict[str, str]:
    return {"ETag": f'"{version}"'}


def _access_log(app: FastAPI, name: str) -> None:
    access = logging.getLogger(f"passo.{name}.access")

    @app.middleware("http")
    async def _log(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        t0 = time.monotonic()
        response = await call_next(request)
        route = request.scope.get("route")
        path = getattr(route, "path", "-")  # modello del percorso, mai query string né corpo
        access.info("%s %s %d %.0fms", request.method, path, response.status_code, (time.monotonic() - t0) * 1000)
        return response


def _lifespan(settings: Settings, db: Database | None, owns_db: bool, jobs: oral_stt.Transcriber | None = None):
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        if owns_db and db is not None:
            db.open()
        yield
        if jobs is not None:
            jobs.close()  # prima del database: un lavoro in corso non scrive più
        if owns_db and db is not None:
            db.close()

    return lifespan


def create_public_app(settings: Settings | None = None, db: Database | None = None, *,
                      ai: httpx.Client | None = None, hint_hooks: hints.HintHooks | None = None,
                      stt: httpx.Client | None = None, oral_hooks: oral_compare.OralHooks | None = None,
                      stt_remote: httpx.Client | None = None) -> FastAPI:
    settings = settings or Settings()
    settings.validate()
    owns = db is None
    db = db or Database(settings.database_url)
    blobs = blob_store(settings)
    ai = ai or httpx.Client(base_url=settings.ai_url)
    hint_hooks = hint_hooks or hints.HintHooks()
    oral_hooks = oral_hooks or oral_compare.OralHooks()
    stt = stt or httpx.Client(base_url=settings.stt_url or "http://127.0.0.1:8200")
    stt_remote = stt_remote or oral_stt_remote.client_for(settings)

    def stt_credentials(job: oral_stt.Job) -> tuple[str, str] | None:
        """Chiave della famiglia, letta solo adesso e solo se chi parla ne fa ancora parte."""
        try:
            with db.tx() as cur:
                ctx = resolve_membership(cur, job.user_id)
        except ApiError:
            return None
        if ctx.household_id != job.household_id:
            return None
        with db.job_tx(job.household_id) as cur:
            return oral_key.secret(cur, settings, job.household_id, job.remote)

    jobs = oral_stt.Transcriber(settings, stt,
                                lambda job, result, error: oral.store_result(db, settings, job, result, error),
                                remote=stt_remote, credentials=stt_credentials)
    app = FastAPI(title="Passo core", version="0.5.0", lifespan=_lifespan(settings, db, owns, jobs),
                  description="API pubblica di Passo (Fase 5). Errori application/problem+json con code stabile.")
    app.state.settings = settings
    app.state.db = db
    app.state.blobs = blobs
    app.state.oral_jobs = jobs
    install(app)
    _access_log(app, "core")

    Auth = Annotated[Principal, Depends(auth.principal)]
    IdemKey = Annotated[str | None, Header(alias="Idempotency-Key")]
    IfMatch = Annotated[str | None, Header(alias="If-Match")]

    @app.get("/healthz", include_in_schema=False)
    def healthz() -> dict:
        return {"status": "ok"}

    @app.get("/readyz", include_in_schema=False)
    def readyz() -> JSONResponse:
        try:
            with db.tx() as cur:
                cur.execute("SELECT to_regprocedure('ingest.enqueue_job(uuid)') IS NOT NULL AS migrated")
                migrated = cur.fetchone()["migrated"]
                cur.execute("SELECT count(*) AS n FROM lab.synthetic_catalog") if migrated else None
                seeded = bool(migrated and cur.fetchone()["n"])
        except ApiError:
            return JSONResponse({"status": "database non raggiungibile"}, status_code=503)
        if not migrated:
            return JSONResponse({"status": "migrazioni non applicate"}, status_code=503)
        return JSONResponse({"status": "ok", "seeded": seeded, "env": settings.env})

    @app.get("/v1/me", response_model=Me, tags=["identità"], responses=ERRORS)
    def me(p: Auth) -> JSONResponse:
        """Famiglia e profili dell'account. Senza famiglia: 403 HOUSEHOLD_MISSING se l'adulto è invitato a crearla
        (PASSO_HOUSEHOLD_INVITES), altrimenti 403 FORBIDDEN."""
        try:
            with db.household_tx(p) as (cur, ctx):
                return _json(Me(household_label=ctx.household_label, profiles=profiles.list_all(cur),
                                synthetic=ctx.synthetic))
        except ApiError as exc:
            if exc.code is ErrorCode.FORBIDDEN:
                raise household.missing(settings, p) from None
            raise

    @app.post("/v1/household", response_model=Me, status_code=201, tags=["identità"], responses=ERRORS)
    def create_household(p: Auth, body: HouseholdCreate) -> JSONResponse:
        """Prima famiglia vera dell'adulto invitato: famiglia, adulto e un profilo studente, senza dati di esempio.
        403 FORBIDDEN se l'email del token non è in PASSO_HOUSEHOLD_INVITES; 409 HOUSEHOLD_EXISTS se c'è già."""
        household.create(db, settings, p, body)
        with db.household_tx(p) as (cur, ctx):
            return _json(Me(household_label=ctx.household_label, profiles=profiles.list_all(cur),
                            synthetic=ctx.synthetic), 201)

    # --- profilo e disponibilità (B09) ------------------------------------------------

    @app.get("/v1/profiles", response_model=list[StudentProfile], tags=["profilo"], responses=ERRORS)
    def list_profiles(p: Auth) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            return _json([x.model_dump(mode="json", by_alias=True) for x in profiles.list_all(cur)])

    @app.get("/v1/profiles/{profile_id}", response_model=StudentProfile, tags=["profilo"], responses=ERRORS)
    def get_profile(p: Auth, profile_id: UUID) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            v = profiles.get(cur, profile_id)
        return _json(v, headers=_etag(v.version))

    @app.patch("/v1/profiles/{profile_id}", response_model=StudentProfile, tags=["profilo"], responses=ERRORS)
    def patch_profile(p: Auth, profile_id: UUID, body: ProfilePatch, if_match: IfMatch = None) -> JSONResponse:
        version = drafts.parse_if_match(if_match, required=True)
        with db.household_tx(p) as (cur, _):
            v = profiles.patch(cur, profile_id, body, version)
        return _json(v, headers=_etag(v.version))

    # --- PIN del dispositivo condiviso (Fase 7a) ---------------------------------------

    @app.put("/v1/profiles/{profile_id}/pin", status_code=204, tags=["profilo"], responses=PIN_ERRORS)
    def change_pin(p: Auth, profile_id: UUID, body: PinChange) -> Response:
        with db.household_tx(p) as (cur, _):
            outcome = pins.change(cur, profile_id, body)
        if outcome.error:  # dopo il commit: il tentativo fallito resta contato
            raise outcome.error
        return Response(status_code=204)

    @app.post("/v1/profiles/{profile_id}/pin/unlock", response_model=PinUnlocked, tags=["profilo"],
              responses=PIN_ERRORS)
    def unlock_pin(p: Auth, profile_id: UUID, body: PinUnlock) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            outcome = pins.unlock(cur, profile_id, body.pin)
        if outcome.error:
            raise outcome.error
        return _json(pins.unlocked(outcome))

    @app.post("/v1/profiles/{profile_id}/pin/reset", response_model=PinResetResult, tags=["profilo"],
              responses=ERRORS)
    def reset_pin(p: Auth, profile_id: UUID, body: PinReset) -> JSONResponse:
        with db.household_tx(p) as (cur, ctx):
            return _json(pins.reset(cur, ctx.household_id, profile_id))

    @app.get("/v1/profiles/{profile_id}/availability", response_model=AvailabilityView, tags=["profilo"],
             responses=ERRORS)
    def get_availability(p: Auth, profile_id: UUID) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            v = profiles.get_availability(cur, profile_id)
        return _json(v, headers=_etag(v.version))

    @app.put("/v1/profiles/{profile_id}/availability", response_model=AvailabilityView, tags=["profilo"],
             responses=ERRORS)
    def put_availability(p: Auth, profile_id: UUID, body: AvailabilityPut, if_match: IfMatch = None) -> JSONResponse:
        version = drafts.parse_if_match(if_match, required=True)
        with db.household_tx(p) as (cur, ctx):
            v = profiles.put_availability(cur, ctx.household_id, profile_id, body.slots, version)
        return _json(v, headers=_etag(v.version))

    @app.get("/v1/profiles/{profile_id}/availability/{day}", response_model=EffectiveAvailability,
             tags=["profilo"], responses=ERRORS)
    def effective_availability(p: Auth, profile_id: UUID, day: date) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            return _json(profiles.effective(cur, profile_id, day))

    # --- catalogo ---------------------------------------------------------------

    @app.get("/v1/catalog", response_model=list[CatalogItem], tags=["catalogo"])
    def list_catalog() -> list[CatalogItem]:
        with db.tx() as cur:
            cases = catalog.list_cases(cur)
        return [CatalogItem(case_id=c.id, label=c.label, image_url=f"/v1/catalog/{c.id}/image",
                            transcript_url=f"/v1/catalog/{c.id}/transcript", pages=c.page_count) for c in cases]

    @app.get("/v1/catalog/{case_id}/image", tags=["catalogo"], responses=ERRORS, response_class=Response)
    def catalog_image(case_id: str) -> Response:
        with db.tx() as cur:
            case = catalog.get_case(cur, case_id, status_if_unknown=404)
        data = catalog.verified_bytes(settings.synthetic_dir, case, status=410)  # L04
        return Response(data, media_type=case.mime, headers={"Cache-Control": "no-store"})

    @app.get("/v1/catalog/{case_id}/transcript", tags=["catalogo"], responses=ERRORS,
             response_class=PlainTextResponse)
    def catalog_transcript(case_id: str) -> PlainTextResponse:
        with db.tx() as cur:
            case = catalog.get_case(cur, case_id, status_if_unknown=404)
        catalog.verified_bytes(settings.synthetic_dir, case, status=410)
        return PlainTextResponse(catalog.transcript(settings.synthetic_dir, case))

    @app.get("/v1/sources/{source_id}/pages/{page}", tags=["fonti"], responses=ERRORS, response_class=Response)
    def source_page(p: Auth, source_id: UUID, page: int) -> Response:
        """Immagine di una fonte importata dal catalogo (B18, TI01), per i ritagli di evidenza. Fonte di un'altra
        famiglia o eliminata: 404, nessun byte. Le fonti caricate si aprono con un URL firmato (…/url)."""
        with db.household_tx(p) as (cur, _):
            cur.execute("SELECT catalog_id FROM ingest.source WHERE id = %s AND status = 'READY' "
                        "AND origin = 'CATALOG'", (source_id,))
            row = cur.fetchone()
            if row is None:
                raise ApiError(404, ErrorCode.NOT_FOUND)
            case = catalog.get_case(cur, row["catalog_id"], status_if_unknown=404)
        if not 1 <= page <= case.page_count:
            raise ApiError(404, ErrorCode.NOT_FOUND)
        data = catalog.verified_bytes(settings.synthetic_dir, case, status=410)  # PNG di una pagina (catalogo)
        return Response(data, media_type=case.mime, headers={"Cache-Control": "private, no-store"})

    # --- fonti (B15, B19) ---------------------------------------------------------

    @app.get("/v1/materials", response_model=list[MaterialItem], tags=["fonti"])
    def list_materials() -> JSONResponse:
        """Materiali sintetici del catalogo chiuso: gli unici file che si possono caricare come fonti."""
        with db.tx() as cur:
            return _json([m.model_dump(mode="json", by_alias=True) for m in sources.materials(cur)])

    @app.get("/v1/materials/{material_id}/file", tags=["fonti"], responses=ERRORS, response_class=Response)
    def material_file(material_id: str) -> Response:
        with db.tx() as cur:
            data, mime, name = sources.material_bytes(cur, settings, material_id)
        return Response(data, media_type=mime, headers={"Cache-Control": "no-store",
                                                        "Content-Disposition": f'attachment; filename="{name}"'})

    @app.get("/v1/sources", response_model=list[SourceView], tags=["fonti"], responses=ERRORS)
    def list_sources(p: Auth) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            return _json([v.model_dump(mode="json", by_alias=True) for v in sources.list_all(cur)])

    @app.post("/v1/sources/uploads", response_model=UploadTicket, status_code=201, tags=["fonti"], responses=ERRORS)
    def reserve_upload(p: Auth, body: UploadRequest, key: IdemKey = None) -> JSONResponse:
        """Passo 1: tipo, dimensione e sha256 dichiarati. Fuori dal catalogo sintetico: 422 subito, nessun
        oggetto creato. Lo stesso file già caricato restituisce la fonte esistente (200)."""
        key = idempotency.require_key(key)
        payload = body.model_dump(mode="json", by_alias=True)
        with db.household_tx(p) as (cur, ctx):
            def run() -> tuple[int, dict]:
                status, ticket = sources.reserve(cur, settings, ctx.household_id, body)
                return status, ticket.model_dump(mode="json", by_alias=True)

            status, content_, replay = idempotency.run(cur, ctx.household_id, "sources.reserve", key, payload, run)
            if replay and content_["uploadUrl"]:  # URL firmato nuovo: quello memorizzato può essere scaduto
                content_ = sources._ticket(settings, cur, sources._row(cur, UUID(content_["source"]["id"]),
                                                                       live_only=False)).model_dump(
                    mode="json", by_alias=True)
        return _json(content_, status)

    @app.put("/v1/uploads/{token}", status_code=204, tags=["fonti"], responses=ERRORS, response_class=Response)
    async def put_upload(token: str, request: Request) -> Response:
        """Passo 2: byte del file su URL firmato (senza credenziali). Oltre 10 MB: 413, letto a blocchi."""
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > settings.max_upload_bytes:
            raise ApiError(413, ErrorCode.TOO_LARGE, "Il file supera 10 MB")
        data = bytearray()
        async for chunk in request.stream():
            data += chunk
            if len(data) > settings.max_upload_bytes:
                raise ApiError(413, ErrorCode.TOO_LARGE, "Il file supera 10 MB")
        await run_in_threadpool(sources.receive, db, settings, blobs, token, bytes(data))
        return Response(status_code=204)

    @app.post("/v1/sources/{source_id}/complete", response_model=SourceView, tags=["fonti"], responses=ERRORS)
    def complete_upload(p: Auth, source_id: UUID) -> JSONResponse:
        """Passo 3: il server ricalcola sha256 e dimensione, legge tipo, struttura, pagine e testo. Se qualcosa
        non corrisponde elimina l'oggetto e la fonte resta REJECTED con il codice del controllo."""
        with db.household_tx(p) as (cur, ctx):
            done = sources.complete(cur, settings, blobs, ctx.household_id, source_id)
        if done.error is not None:
            raise done.error
        return _json(done.view)

    @app.get("/v1/sources/{source_id}", response_model=SourceView, tags=["fonti"], responses=ERRORS)
    def get_source(p: Auth, source_id: UUID) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            return _json(sources.get(cur, source_id))

    @app.get("/v1/sources/{source_id}/pages/{page}/url", response_model=PageLink, tags=["fonti"], responses=ERRORS)
    def page_url(p: Auth, source_id: UUID, page: int) -> JSONResponse:
        """Pagina n (posizione nel file, da 1) con numero stampato e testo, e URL firmato valido 60 s (RF09)."""
        with db.household_tx(p) as (cur, ctx):
            return _json(sources.page_link(cur, settings, ctx.household_id, source_id, page))

    @app.get("/v1/files/{token}", tags=["fonti"], responses=ERRORS, response_class=Response)
    def signed_file(token: str) -> Response:
        """URL firmato. La fonte si ricontrolla a ogni richiesta: dopo l'eliminazione 404 anche prima della
        scadenza. Mai in cache (né del browser né del service worker)."""
        data, mime = sources.file_bytes(db, settings, blobs, token)
        return Response(data, media_type=mime, headers={"Cache-Control": "private, no-store"})

    @app.delete("/v1/sources/{source_id}", response_model=DeletionImpact, tags=["fonti"], responses=ERRORS)
    def delete_source(p: Auth, source_id: UUID,
                      dry_run: Annotated[bool, Query(alias="dryRun")] = False) -> Response:
        """Con dryRun=true mostra l'impatto senza cambiare nulla (RF11). Senza: elimina fonte e derivati,
        annulla i job in corso, lascia un tombstone senza contenuti; 204."""
        with db.household_tx(p) as (cur, ctx):
            impact = sources.delete(cur, ctx.household_id, source_id, dry_run=dry_run, recompute=study.recompute)
            hh = ctx.household_id
        if dry_run:
            return _json(impact)
        sources.drop_blob(db, blobs, hh, source_id)  # dopo il commit; se fallisce riprova lo sweeper
        return Response(status_code=204)

    # --- documenti veri con consenso (Fase 7b, D6) ------------------------------

    @app.get("/v1/household/documents", response_model=DocumentsConsentView, tags=["documenti"], responses=ERRORS)
    def documents_view(p: Auth) -> JSONResponse:
        """Stato dell'interruttore «Documenti veri» della famiglia: spento finché un adulto non lo accende."""
        live = capture.capture_mode(settings, ai) == "LIVE"
        with db.household_tx(p) as (cur, _):
            return _json(documents.view(cur, ai_live=live))

    @app.put("/v1/household/documents/consent", response_model=DocumentsConsentView, tags=["documenti"],
             responses=ERRORS)
    def documents_grant(p: Auth, body: DocumentsConsentGrant) -> JSONResponse:
        """Consenso dell'adulto alla versione in vigore della nota informativa. Serve un accesso con password negli
        ultimi 10 minuti (403 REAUTH_REQUIRED); nota cambiata nel frattempo: 409 NOTICE_OUTDATED."""
        live = capture.capture_mode(settings, ai) == "LIVE"
        with db.household_tx(p) as (cur, ctx):
            documents.grant(cur, ctx.household_id, p, body)
            return _json(documents.view(cur, ai_live=live))

    @app.delete("/v1/household/documents/consent", response_model=DocumentsRevokeResult, tags=["documenti"],
                responses=ERRORS)
    def documents_revoke(p: Auth) -> JSONResponse:
        """Spegne l'interruttore: i documenti veri si cancellano subito, con tutto ciò che ne deriva (B19)."""
        with db.household_tx(p) as (cur, ctx):
            hh = ctx.household_id
            ids = documents.revoke(cur, hh, p, delete_source=lambda sid: sources.delete(
                cur, hh, sid, dry_run=False, recompute=study.recompute))
        for sid in ids:
            sources.drop_blob(db, blobs, hh, sid)
        return _json(DocumentsRevokeResult(sources_deleted=len(ids)))

    @app.post("/v1/household/erase", response_model=HouseholdEraseResult, tags=["documenti"], responses=ERRORS)
    def household_erase(p: Auth, body: HouseholdErase) -> JSONResponse:
        """«Elimina tutti i miei dati»: agenda, piani, sessioni, note, appunti, fonti, prove e registri d'uso
        della famiglia. Restano account, profili e disponibilità. Serve la password dell'adulto da poco."""
        with db.household_tx(p) as (cur, ctx):
            hh = ctx.household_id
            rows, ids = documents.erase(cur, hh, p)
        for sid in ids:
            blobs.delete(hh, sid)  # se non riesce, lo sweeper trova l'oggetto senza fonte e lo toglie
        return _json(HouseholdEraseResult(rows_deleted=rows, sources_deleted=len(ids)))

    # --- import -----------------------------------------------------------------

    @app.post("/v1/imports", response_model=ImportView, status_code=202, tags=["import"], responses=ERRORS)
    def create_import(p: Auth, body: ImportCreate, key: IdemKey = None) -> JSONResponse:
        key = idempotency.require_key(key)
        payload = body.model_dump(mode="json", by_alias=True)
        with db.household_tx(p) as (cur, ctx):
            def run() -> tuple[int, dict]:
                status, v = imports.create(cur, settings, ctx.household_id, body.case_id, body.trial_id, key,
                                           idempotency.fingerprint(payload))
                return status, v.model_dump(mode="json", by_alias=True)

            status, content, _ = idempotency.run(cur, ctx.household_id, "imports.create", key, payload, run)
        return _json(content, status)

    @app.get("/v1/imports/{import_id}", response_model=ImportView, tags=["import"], responses=ERRORS)
    def get_import(p: Auth, import_id: UUID) -> JSONResponse:
        # Sola lettura: nessun effetto collaterale, nessuna rielaborazione.
        with db.household_tx(p) as (cur, _):
            return _json(imports.view(cur, import_id))

    @app.delete("/v1/imports/{import_id}", response_model=ImportView, tags=["import"], responses=ERRORS)
    def cancel_import(p: Auth, import_id: UUID) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            return _json(imports.cancel(cur, import_id))

    # --- bozze ------------------------------------------------------------------

    @app.post("/v1/drafts", response_model=DraftView, status_code=201, tags=["bozze"], responses=ERRORS)
    def create_draft(p: Auth, body: DraftCreate, key: IdemKey = None) -> JSONResponse:
        key = idempotency.require_key(key)
        payload = body.model_dump(mode="json", by_alias=True)
        with db.household_tx(p) as (cur, ctx):
            status, content, _ = idempotency.run(
                cur, ctx.household_id, "drafts.create", key, payload,
                lambda: (201, drafts.dump_view(drafts.create_manual(cur, ctx.household_id, body.trial_id,
                                                                     body.fields))))
        return _json(content, status, _etag(content["version"]))

    @app.get("/v1/drafts", response_model=list[DraftView], tags=["bozze"], responses=ERRORS)
    def list_drafts(p: Auth, view: Literal["all", "to_clarify"] = "all",
                    trial_id: Annotated[UUID | None, Query(alias="trialId")] = None) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            items = [drafts.to_view(r) for r in drafts.list_rows(cur, trial_id=trial_id)]
        if view == "to_clarify":
            items = [d for d in items if d.to_clarify]
        return _json([drafts.dump_view(d) for d in items])

    @app.get("/v1/drafts/{draft_id}", response_model=DraftView, tags=["bozze"], responses=ERRORS)
    def get_draft(p: Auth, draft_id: UUID) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            v = drafts.to_view(drafts.get_row(cur, draft_id))
        return _json(v, headers=_etag(v.version))

    @app.patch("/v1/drafts/{draft_id}", response_model=DraftView, tags=["bozze"], responses=ERRORS)
    def patch_draft(p: Auth, draft_id: UUID, body: DraftPatch, if_match: IfMatch = None) -> JSONResponse:
        version = drafts.parse_if_match(if_match, required=True)
        with db.household_tx(p) as (cur, ctx):
            v = drafts.patch(cur, ctx.household_id, draft_id, body, version)
        return _json(v, headers=_etag(v.version))

    def _decision(p: Principal, draft_id: UUID, op: str, key: str | None, if_match: str | None,
                  fn: Callable, *, if_match_required: bool) -> JSONResponse:
        key = idempotency.require_key(key)
        with db.household_tx(p) as (cur, ctx):
            # S1-06b: prima l'idempotenza (risposta memorizzata), poi stato, versione e completezza.
            def run() -> tuple[int, dict]:
                version = drafts.parse_if_match(if_match, required=if_match_required)
                return 200, fn(cur, ctx, version)

            status, content, _ = idempotency.run(cur, ctx.household_id, f"drafts.{op}:{draft_id}", key, {}, run)
        version = content["draft"]["version"] if "draft" in content else content["version"]
        return _json(content, status, _etag(version))

    @app.post("/v1/drafts/{draft_id}/confirm", response_model=ConfirmResult, tags=["bozze"], responses=ERRORS)
    def confirm_draft(p: Auth, draft_id: UUID, key: IdemKey = None, if_match: IfMatch = None) -> JSONResponse:
        def op(cur, ctx, version):
            d, c = drafts.confirm(cur, ctx.household_id, draft_id, version)
            return ConfirmResult(draft=d, commitment=c).model_dump(mode="json", by_alias=True)

        return _decision(p, draft_id, "confirm", key, if_match, op, if_match_required=True)

    @app.post("/v1/drafts/{draft_id}/discard", response_model=DraftView, tags=["bozze"], responses=ERRORS)
    def discard_draft(p: Auth, draft_id: UUID, key: IdemKey = None, if_match: IfMatch = None) -> JSONResponse:
        return _decision(p, draft_id, "discard", key, if_match,
                         lambda cur, ctx, v: drafts.dump_view(drafts.discard(cur, draft_id, v)),
                         if_match_required=False)

    @app.post("/v1/drafts/{draft_id}/defer", response_model=DraftView, tags=["bozze"], responses=ERRORS)
    def defer_draft(p: Auth, draft_id: UUID, key: IdemKey = None, if_match: IfMatch = None) -> JSONResponse:
        return _decision(p, draft_id, "defer", key, if_match,
                         lambda cur, ctx, v: drafts.dump_view(drafts.defer(cur, draft_id, v)),
                         if_match_required=False)

    # --- acquisizione in linguaggio naturale (CR-001) ------------------------------------

    @app.post("/v1/captures", response_model=CaptureView, status_code=201, tags=["acquisizione"], responses=ERRORS)
    def create_capture(p: Auth, body: CaptureCreate) -> JSONResponse:
        """Primo messaggio: testo libero e/o foto, screenshot e PDF (i file non si conservano). Restituisce la
        proposta (righe, una domanda, avvisi). Nessuna scrittura in agenda. Se l'interpretazione non riesce il
        messaggio resta salvato (FAILED o UNHANDLED) per riprovare o salvarlo come appunto."""
        return _json(capture.create(db, settings, ai, p, body.text, body.reference_at, body.attachments), 201)

    @app.get("/v1/captures", response_model=list[CaptureView], tags=["acquisizione"], responses=ERRORS)
    def list_captures(p: Auth, state: Literal["NOTE", "APPLIED"] = "NOTE",
                      limit: Annotated[int, Query(ge=1, le=50)] = 20) -> JSONResponse:
        """NOTE: appunti salvati. APPLIED: esiti delle ultime 24 ore, il più recente per primo (ACQ11)."""
        with db.household_tx(p) as (cur, _):
            return _json([v.model_dump(mode="json", by_alias=True) for v in capture.list_captures(cur, state, limit)])

    @app.get("/v1/captures/{capture_id}", response_model=CaptureView, tags=["acquisizione"], responses=ERRORS)
    def get_capture(p: Auth, capture_id: UUID) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            return _json(capture.view(cur, capture_id))

    @app.post("/v1/captures/{capture_id}/messages", response_model=CaptureView, tags=["acquisizione"],
              responses=ERRORS)
    def capture_message(p: Auth, capture_id: UUID, body: CaptureMessageIn) -> JSONResponse:
        """Messaggio successivo: correzioni («anzi storia è giovedì») o altre attività. Aumenta la revisione."""
        return _json(capture.add_message(db, settings, ai, p, capture_id, body.revision, body.text,
                                                 body.attachments))

    @app.post("/v1/captures/{capture_id}/retry", response_model=CaptureView, tags=["acquisizione"], responses=ERRORS)
    def capture_retry(p: Auth, capture_id: UUID, body: CaptureRevision) -> JSONResponse:
        """Riprova l'ultimo messaggio non interpretato, senza ricopiarlo."""
        return _json(capture.retry(db, settings, ai, p, capture_id, body.revision))

    @app.patch("/v1/captures/{capture_id}/items/{item_id}", response_model=CaptureView, tags=["acquisizione"],
               responses=ERRORS)
    def capture_patch_item(p: Auth, capture_id: UUID, item_id: str, body: CaptureItemPatch) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            return _json(capture.patch_item(cur, capture_id, item_id, body))

    @app.post("/v1/captures/{capture_id}/items/{item_id}/remove", response_model=CaptureView, tags=["acquisizione"],
              responses=ERRORS)
    def capture_remove_item(p: Auth, capture_id: UUID, item_id: str, body: CaptureRevision) -> JSONResponse:
        """Toglie una riga dalla proposta (aumenta la revisione). L'agenda non cambia."""
        with db.household_tx(p) as (cur, _):
            return _json(capture.remove_item(cur, capture_id, item_id, body.revision))

    @app.post("/v1/captures/{capture_id}/answer", response_model=CaptureView, tags=["acquisizione"],
              responses=ERRORS)
    def capture_answer(p: Auth, capture_id: UUID, body: CaptureAnswer) -> JSONResponse:
        """Risposta alla domanda mostrata, o LATER («Lo chiarisco dopo»)."""
        with db.household_tx(p) as (cur, _):
            return _json(capture.answer(cur, capture_id, body))

    @app.post("/v1/captures/{capture_id}/confirm", response_model=CaptureView, tags=["acquisizione"],
              responses=ERRORS)
    def capture_confirm(p: Auth, capture_id: UUID, body: CaptureConfirm, key: IdemKey = None) -> JSONResponse:
        """Conferma unica delle righe selezionate, in una transazione. Revisione superata: 409 CAPTURE_STALE e nessuna
        scrittura. Stessa chiave e stesso corpo: stesso esito; stessa chiave e selezione diversa: 409."""
        key = idempotency.require_key(key)
        payload = {"revision": body.revision, "selectedIds": sorted(set(body.selected_ids))}
        with db.household_tx(p) as (cur, ctx):
            status, content, _ = idempotency.run(
                cur, ctx.household_id, f"captures.confirm:{capture_id}", key, payload,
                lambda: (200, capture.confirm(cur, ctx.household_id, capture_id, body)
                         .model_dump(mode="json", by_alias=True)))
        return _json(content, status)

    @app.post("/v1/captures/{capture_id}/cancel", response_model=CaptureView, tags=["acquisizione"],
              responses=ERRORS)
    def capture_cancel(p: Auth, capture_id: UUID) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            return _json(capture.cancel(cur, capture_id))

    @app.post("/v1/captures/{capture_id}/note", response_model=CaptureView, tags=["acquisizione"], responses=ERRORS)
    def capture_note(p: Auth, capture_id: UUID) -> JSONResponse:
        """«Salva come appunto»: il testo resta consultabile, non entra né in agenda né nel piano."""
        with db.household_tx(p) as (cur, _):
            return _json(capture.save_note(cur, capture_id))

    @app.delete("/v1/captures/{capture_id}", status_code=204, tags=["acquisizione"], responses=ERRORS,
                response_class=Response)
    def capture_delete(p: Auth, capture_id: UUID) -> Response:
        with db.household_tx(p) as (cur, _):
            capture.delete_note(cur, capture_id)
        return Response(status_code=204)

    @app.get("/v1/commitments", response_model=list[Commitment], tags=["agenda"], responses=ERRORS)
    def list_commitments(p: Auth) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            return _json([c.model_dump(mode="json", by_alias=True) for c in agenda.list_commitments(cur)])

    # --- «Ripeti con Passo» (CR-004 O1) ----------------------------------------------
    # Funzione spenta o migrazione mancante: 404 ovunque. Le risposte contengono testi dello studente: non si
    # salvano in ingest.idempotency, a rendere ripetibili gli invii bastano gli ID scelti dal client.

    @contextmanager
    def oral_tx(p: Principal):
        with db.household_tx(p) as (cur, ctx):
            if not (settings.oral and oral.ready(cur)):
                raise ApiError(404, ErrorCode.NOT_FOUND)
            yield cur, ctx

    def oral_json(view, status: int = 200) -> JSONResponse:
        return _json(view, status, {"Cache-Control": "private, no-store"})

    @app.get("/v1/oral/config", response_model=OralConfig, tags=["ripeti"], responses=ERRORS)
    def oral_config(p: Auth) -> JSONResponse:
        engine = jobs.engine() if settings.oral else None
        with oral_tx(p) as (cur, ctx):
            return oral_json(oral.config(settings, engine, ctx.synthetic, oral_material.ready(cur),
                                         oral_evidence.ready(cur), oral_review.ready(cur), oral_ask.ready(cur),
                                         oral_map.ready(cur), oral_memory.ready(cur),
                                         family=oral_key.family(cur, settings, ctx.household_id),
                                         remote_settings=oral_key.ready(cur)))

    @app.post("/v1/oral/sessions", response_model=OralSessionView, status_code=201, tags=["ripeti"],
              responses=ERRORS)
    def create_oral(p: Auth, body: OralSessionCreate) -> JSONResponse:
        """Nuova prova. Non cambia il piano né l'impegno. Stesso ID e stesso corpo: 200 con la stessa prova."""
        with oral_tx(p) as (cur, ctx):
            status, v = oral.create(cur, settings, ctx.household_id, body)
        return oral_json(v, status)

    @app.get("/v1/oral/sessions/{session_id}", response_model=OralSessionView, tags=["ripeti"], responses=ERRORS)
    def get_oral(p: Auth, session_id: UUID) -> JSONResponse:
        with oral_tx(p) as (cur, _):
            oral.expire(cur, session_id)  # resta anche se poi si risponde 410
        with oral_tx(p) as (cur, _):
            return oral_json(oral.view(cur, settings, session_id))

    @app.get("/v1/profiles/{profile_id}/oral", response_model=list[OralSessionView], tags=["ripeti"],
             responses=ERRORS)
    def list_oral(p: Auth, profile_id: UUID, open_only: Annotated[bool, Query(alias="open")] = False) -> JSONResponse:
        with oral_tx(p) as (cur, _):
            items = oral.list_for(cur, settings, profile_id, open_only)
        return oral_json([v.model_dump(mode="json", by_alias=True) for v in items])

    @app.post("/v1/oral/sessions/{session_id}/turns", response_model=OralSessionView, status_code=201,
              tags=["ripeti"], responses=ERRORS)
    def create_oral_turn(p: Auth, session_id: UUID, body: OralTurnCreate) -> JSONResponse:
        with oral_tx(p) as (cur, ctx):
            v = oral.add_turn(cur, settings, ctx.household_id, session_id, body)
        return oral_json(v, 201)

    # --- trascrizione con un modello esterno (CR-004 O9) -----------------------------
    # La scelta è della famiglia; la cambia l'adulto con la password inserita da poco. La chiave non torna mai.

    @contextmanager
    def oral_stt_tx(p: Principal):
        with oral_tx(p) as (cur, ctx):
            if not oral_key.ready(cur):
                raise ApiError(404, ErrorCode.NOT_FOUND)
            yield cur, ctx

    @app.get("/v1/household/oral-stt", response_model=OralSttView, tags=["ripeti"], responses=ERRORS)
    def get_oral_stt(p: Auth) -> JSONResponse:
        with oral_stt_tx(p) as (cur, ctx):
            return oral_json(oral_key.view(cur, settings, ctx.household_id, ctx.synthetic))

    @app.put("/v1/household/oral-stt", response_model=OralSttView, tags=["ripeti"], responses=ERRORS)
    def put_oral_stt(p: Auth, body: OralSttPut) -> JSONResponse:
        """Verifica la chiave e il modello presso il fornitore (chiamate gratuite), poi salva."""
        with oral_stt_tx(p) as (cur, ctx):
            documents.require_recent_password(p)
            choice = oral_key.choose(cur, settings, ctx.household_id, body)
        # Fuori dalla transazione: il fornitore può essere lento.
        oral_stt_remote.check(stt_remote, settings, choice.provider, choice.model, choice.key)
        with oral_stt_tx(p) as (cur, ctx):
            oral_key.save(cur, settings, ctx.household_id, p, choice)
            return oral_json(oral_key.view(cur, settings, ctx.household_id, ctx.synthetic))

    @app.delete("/v1/household/oral-stt", response_model=OralSttView, tags=["ripeti"], responses=ERRORS)
    def delete_oral_stt(p: Auth) -> JSONResponse:
        with oral_stt_tx(p) as (cur, ctx):
            documents.require_recent_password(p)
            oral_key.remove(cur, ctx.household_id)
            return oral_json(oral_key.view(cur, settings, ctx.household_id, ctx.synthetic))

    @app.put("/v1/oral/turns/{turn_id}/segments/{segment_id}", response_model=OralSessionView, status_code=202,
             tags=["ripeti"], responses=ERRORS)
    async def put_oral_segment(p: Auth, turn_id: UUID, segment_id: UUID, request: Request,
                               ord_: Annotated[int, Query(alias="ord", ge=0, lt=oral.MAX_SEGMENTS)] = 0,
                               started_ms: Annotated[int, Query(alias="startedMs", ge=0, le=86_400_000)] = 0,
                               duration_ms: Annotated[int, Query(alias="durationMs", ge=0, le=605_000)] = 0,
                               ) -> JSONResponse:
        """Byte di un segmento audio (webm, mp4, ogg, wav; massimo 12 MB). L'audio resta in memoria solo finché è
        trascritto. Stesso ID e stessi byte: nessun secondo lavoro, salvo dopo un errore."""

        def check() -> None:
            with oral_tx(p) as (cur, _):
                oral.check_turn(cur, turn_id)

        await run_in_threadpool(check)  # turno di un'altra famiglia o prova chiusa: nessun byte letto
        content_type = request.headers.get("content-type", "")
        if base_media_type(content_type) is None:
            raise ApiError(415, ErrorCode.UNSUPPORTED_TYPE, "Formato audio non supportato")
        declared = request.headers.get("content-length")
        if declared and declared.isdigit() and int(declared) > MAX_AUDIO_BYTES:
            raise ApiError(413, ErrorCode.TOO_LARGE, "Il segmento supera 12 MB")
        data = bytearray()
        async for chunk in request.stream():
            data += chunk
            if len(data) > MAX_AUDIO_BYTES:
                raise ApiError(413, ErrorCode.TOO_LARGE, "Il segmento supera 12 MB")
        if not data:
            raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Segmento vuoto")
        audio = bytes(data)
        del data

        def accept() -> OralSessionView:
            engine = jobs.engine()
            reserved: list[bool] = []

            def reserve() -> bool:
                reserved.append(jobs.reserve())
                return reserved[-1]

            try:
                with oral_tx(p) as (cur, ctx):
                    family = oral_key.family(cur, settings, ctx.household_id)
                    sid, token = oral.start_segment(
                        cur, settings, ctx, turn_id, segment_id, ord_=ord_, started_ms=started_ms,
                        duration_ms=duration_ms, mime=base_media_type(content_type),
                        sha256=hashlib.sha256(audio).hexdigest(), engine=engine, reserve=reserve, family=family)
            except BaseException:
                if True in reserved:
                    jobs.release()
                raise
            if token is not None:  # dopo il commit: il thread trova la riga
                jobs.submit(oral_stt.Job(p.user_id, ctx.household_id, segment_id, token, ord_, content_type, audio,
                                         remote=family.provider if family else None, duration_ms=duration_ms))
            with oral_tx(p) as (cur, _):
                return oral.view(cur, settings, sid)

        return oral_json(await run_in_threadpool(accept), 202)

    @app.delete("/v1/oral/turns/{turn_id}", response_model=OralSessionView, tags=["ripeti"], responses=ERRORS)
    def delete_oral_turn(p: Auth, turn_id: UUID) -> JSONResponse:
        """Scarta la risposta a una domanda su un punto (CR-004 O4). Il resto della prova resta."""
        with oral_tx(p) as (cur, _):
            return oral_json(oral.remove_point_turn(cur, settings, turn_id))

    @app.post("/v1/oral/turns/{turn_id}/close", response_model=OralSessionView, tags=["ripeti"], responses=ERRORS)
    def close_oral_turn(p: Auth, turn_id: UUID, body: OralTurnClose) -> JSONResponse:
        with oral_tx(p) as (cur, _):
            return oral_json(oral.close_turn(cur, settings, turn_id, body.segments))

    @app.put("/v1/oral/turns/{turn_id}/text", response_model=OralSessionView, tags=["ripeti"], responses=ERRORS)
    def put_oral_text(p: Auth, turn_id: UUID, body: OralTextPut) -> JSONResponse:
        with oral_tx(p) as (cur, ctx):
            return oral_json(oral.put_text(cur, settings, ctx.household_id, turn_id, body))

    @app.post("/v1/oral/turns/{turn_id}/confirm", response_model=OralSessionView, tags=["ripeti"], responses=ERRORS)
    def confirm_oral_turn(p: Auth, turn_id: UUID, body: OralConfirm) -> JSONResponse:
        with oral_tx(p) as (cur, _):
            return oral_json(oral.confirm(cur, settings, turn_id, body.revision))

    @app.post("/v1/oral/sessions/{session_id}/active", response_model=OralSessionView, tags=["ripeti"],
              responses=ERRORS)
    def oral_active(p: Auth, session_id: UUID, body: OralActive) -> JSONResponse:
        with oral_tx(p) as (cur, _):
            return oral_json(oral.active(cur, settings, session_id, body.seconds))

    @app.post("/v1/oral/sessions/{session_id}/finish", response_model=OralSessionView, tags=["ripeti"],
              responses=ERRORS)
    def finish_oral(p: Auth, session_id: UUID, body: OralFinish) -> JSONResponse:
        with oral_tx(p) as (cur, _):
            return oral_json(oral.finish(cur, settings, session_id, body.keep_text, body.keep_results))

    @app.post("/v1/oral/sessions/{session_id}/discard", status_code=204, tags=["ripeti"], responses=ERRORS,
              response_class=Response)
    def discard_oral(p: Auth, session_id: UUID) -> Response:
        with oral_tx(p) as (cur, _):
            oral.remove(cur, session_id, completed_too=False)
        return Response(status_code=204)

    @app.delete("/v1/oral/sessions/{session_id}", status_code=204, tags=["ripeti"], responses=ERRORS,
                response_class=Response)
    def delete_oral(p: Auth, session_id: UUID) -> Response:
        with oral_tx(p) as (cur, _):
            oral.remove(cur, session_id, completed_too=True)
        return Response(status_code=204)

    # --- domande e indizi (CR-004 O5): servono la 0023 -----------------------------------

    @app.post("/v1/oral/sessions/{session_id}/next", response_model=OralSessionView, tags=["ripeti"],
              responses=ERRORS)
    def next_oral_question(p: Auth, session_id: UUID, body: OralNext) -> JSONResponse:
        """Una domanda del tutor. Stesso requestId: la stessa domanda."""
        with oral_tx(p) as (cur, _):
            oral_ask.require(cur)
            return oral_json(oral.next_question(cur, settings, session_id, body))

    @app.post("/v1/oral/turns/{turn_id}/skip", response_model=OralSessionView, tags=["ripeti"], responses=ERRORS)
    def skip_oral_question(p: Auth, turn_id: UUID) -> JSONResponse:
        with oral_tx(p) as (cur, _):
            oral_ask.require(cur)
            return oral_json(oral.skip_question(cur, settings, turn_id))

    @app.post("/v1/oral/turns/{turn_id}/hints", response_model=OralSessionView, tags=["ripeti"], responses=ERRORS)
    def request_oral_hint(p: Auth, turn_id: UUID, body: OralHintRequest) -> JSONResponse:
        """Il livello successivo (1-3) per un punto. Stesso requestId: lo stesso indizio."""
        with oral_tx(p) as (cur, _):
            oral_ask.require(cur)
            return oral_json(oral.request_hint(cur, settings, turn_id, body))

    @app.put("/v1/oral/turns/{turn_id}/hints/{hint_id}", response_model=OralSessionView, tags=["ripeti"],
             responses=ERRORS)
    def put_oral_hint(p: Auth, turn_id: UUID, hint_id: UUID, body: OralHintPut) -> JSONResponse:
        with oral_tx(p) as (cur, _):
            oral_ask.require(cur)
            return oral_json(oral.put_hint(cur, settings, turn_id, hint_id, body))

    # --- materiale e punti attesi (CR-004 O2): servono la 0020 --------------------------

    @app.get("/v1/profiles/{profile_id}/oral-settings", response_model=OralProfileSettings, tags=["ripeti"],
             responses=ERRORS)
    def get_oral_settings(p: Auth, profile_id: UUID) -> JSONResponse:
        with oral_tx(p) as (cur, _):
            oral_map.require(cur)
            return oral_json(oral_map.settings_of(cur, profile_id))

    @app.put("/v1/profiles/{profile_id}/oral-settings", response_model=OralProfileSettings, tags=["ripeti"],
             responses=ERRORS)
    def put_oral_settings(p: Auth, profile_id: UUID, body: OralProfileSettings) -> JSONResponse:
        with oral_tx(p) as (cur, ctx):
            oral_map.require(cur)
            return oral_json(oral_map.put_settings(cur, ctx.household_id, profile_id, body))

    @app.post("/v1/oral/sessions/{session_id}/tools", response_model=OralSessionView, tags=["ripeti"],
              responses=ERRORS)
    def use_oral_tool(p: Auth, session_id: UUID, body: OralToolUse) -> JSONResponse:
        with oral_tx(p) as (cur, _):
            oral_map.require(cur)
            return oral_json(oral.use_map(cur, settings, session_id))

    # --- memoria, ripasso veloce, agenda e condivisione (CR-004 O8): serve la 0025 ---------------------------------

    def body_of(view):
        return view.model_dump(mode="json", by_alias=True)

    @app.get("/v1/profiles/{profile_id}/oral-memory", response_model=OralMemoryView, tags=["ripeti"],
             responses=ERRORS)
    def oral_memory_view(p: Auth, profile_id: UUID) -> JSONResponse:
        with oral_tx(p) as (cur, _):
            oral_memory.require(cur)
            return oral_json(oral_memory.view(cur, profile_id))

    @app.post("/v1/oral/quick", response_model=OralSessionView, tags=["ripeti"], responses=ERRORS)
    def start_oral_quick(p: Auth, body: OralQuickStart) -> JSONResponse:
        with oral_tx(p) as (cur, ctx):
            oral_memory.require(cur)
            pending = oral_quick.prepare(cur, ctx.household_id, body, ctx.synthetic)
            if pending is None:
                return oral_json(oral.view(cur, settings, body.id))
        envelope = oral_grid.ask(settings, ai, pending)  # fuori transazione
        with oral_tx(p) as (cur, ctx):
            oral_memory.require(cur)
            oral_quick.store(cur, settings, ctx.household_id, body, pending, envelope)
            return oral_json(oral.view(cur, settings, body.id))

    @app.get("/v1/oral/sessions/{session_id}/review-preview", response_model=OralReviewPreview, tags=["ripeti"],
             responses=ERRORS)
    def preview_oral_review(p: Auth, session_id: UUID) -> JSONResponse:
        with oral_tx(p) as (cur, _):
            oral_memory.require(cur)
            return oral_json(oral_agenda.preview(cur, session_id))

    @app.post("/v1/oral/reviews", response_model=OralReviewLink, status_code=201, tags=["ripeti"], responses=ERRORS)
    def create_oral_review(p: Auth, body: OralReviewCreate) -> JSONResponse:
        with oral_tx(p) as (cur, ctx):
            oral_memory.require(cur)
            status, link = oral_agenda.create(cur, ctx.household_id, body)
        return oral_json(link, status)

    @app.post("/v1/oral/shares/preview", response_model=OralShareSnapshot, tags=["ripeti"], responses=ERRORS)
    def preview_oral_share(p: Auth, body: OralShareDraft) -> JSONResponse:
        with oral_tx(p) as (cur, _):
            oral_memory.require(cur)
            return oral_json(oral_share.snapshot(cur, body))

    @app.post("/v1/oral/shares", response_model=OralShare, status_code=201, tags=["ripeti"], responses=ERRORS)
    def create_oral_share(p: Auth, body: OralShareCreate) -> JSONResponse:
        with oral_tx(p) as (cur, ctx):
            oral_memory.require(cur)
            status, share = oral_share.create(cur, ctx.household_id, body)
        return oral_json(share, status)

    @app.get("/v1/profiles/{profile_id}/oral-shares", response_model=list[OralShare], tags=["ripeti"],
             responses=ERRORS)
    def list_oral_shares(p: Auth, profile_id: UUID) -> JSONResponse:
        with oral_tx(p) as (cur, _):
            oral_memory.require(cur)
            return oral_json([body_of(s) for s in oral_share.listing(cur, profile_id)])

    @app.get("/v1/oral/shares/{share_id}", response_model=OralShare, tags=["ripeti"], responses=ERRORS)
    def get_oral_share(p: Auth, share_id: UUID) -> JSONResponse:
        with oral_tx(p) as (cur, _):
            oral_memory.require(cur)
            oral_share.expire(cur, share_id)  # resta anche se poi si risponde 410
        with oral_tx(p) as (cur, _):
            return oral_json(oral_share.get(cur, share_id))

    @app.put("/v1/oral/shares/{share_id}/revoke", response_model=OralShare, tags=["ripeti"], responses=ERRORS)
    def revoke_oral_share(p: Auth, share_id: UUID) -> JSONResponse:
        with oral_tx(p) as (cur, _):
            oral_memory.require(cur)
            return oral_json(oral_share.revoke(cur, share_id))

    @app.put("/v1/oral/shares/{share_id}/expiry", response_model=OralShare, tags=["ripeti"], responses=ERRORS)
    def expire_oral_share(p: Auth, share_id: UUID, body: OralShareExpiry) -> JSONResponse:
        with oral_tx(p) as (cur, _):
            oral_memory.require(cur)
            return oral_json(oral_share.set_expiry(cur, share_id, body.days))

    @app.get("/v1/oral/materials", response_model=OralMaterials, tags=["ripeti"], responses=ERRORS)
    def oral_materials(p: Auth, profile_id: Annotated[UUID, Query(alias="profileId")],
                       subject: Annotated[str, Query(min_length=1, max_length=80)],
                       plan_id: Annotated[UUID | None, Query(alias="planId")] = None,
                       block_seq: Annotated[int | None, Query(alias="blockSeq", ge=1)] = None) -> JSONResponse:
        with oral_tx(p) as (cur, _):
            oral_grid.require(cur)
            return oral_json(oral_grid.materials(cur, profile_id, subject, plan_id, block_seq))

    @app.put("/v1/oral/sessions/{session_id}/materials", response_model=OralSessionView, tags=["ripeti"],
             responses=ERRORS)
    def put_oral_materials(p: Auth, session_id: UUID, body: OralMaterialsPut) -> JSONResponse:
        with oral_tx(p) as (cur, ctx):
            oral_grid.require(cur)
            return oral_json(oral_grid.put_materials(cur, settings, ctx.household_id, session_id, body))

    @app.post("/v1/oral/sessions/{session_id}/concepts", response_model=OralSessionView, tags=["ripeti"],
              responses=ERRORS)
    def propose_oral_concepts(p: Auth, session_id: UUID, body: OralGridPropose) -> JSONResponse:
        with oral_tx(p) as (cur, ctx):
            oral_grid.require(cur)
            pending = oral_grid.prepare(cur, session_id, body.request_id, ctx.synthetic)
            if pending is None:
                return oral_json(oral.view(cur, settings, session_id))
        envelope = oral_grid.ask(settings, ai, pending)  # fuori transazione
        with oral_tx(p) as (cur, ctx):  # accesso ricontrollato
            oral_grid.require(cur)
            return oral_json(oral_grid.store(cur, settings, ctx.household_id, session_id, pending, envelope))

    @app.post("/v1/oral/sessions/{session_id}/grid/concepts", response_model=OralSessionView, status_code=201,
              tags=["ripeti"], responses=ERRORS)
    def add_oral_concept(p: Auth, session_id: UUID, body: OralConceptAdd) -> JSONResponse:
        with oral_tx(p) as (cur, ctx):
            oral_grid.require(cur)
            return oral_json(oral_grid.add(cur, settings, ctx.household_id, session_id, body), 201)

    @app.patch("/v1/oral/sessions/{session_id}/concepts/{concept_id}", response_model=OralSessionView,
               tags=["ripeti"], responses=ERRORS)
    def patch_oral_concept(p: Auth, session_id: UUID, concept_id: str, body: OralConceptPatch) -> JSONResponse:
        with oral_tx(p) as (cur, _):
            oral_grid.require(cur)
            return oral_json(oral_grid.patch(cur, settings, session_id, concept_id, body))

    @app.post("/v1/oral/sessions/{session_id}/grid/confirm", response_model=OralSessionView, tags=["ripeti"],
              responses=ERRORS)
    def confirm_oral_grid(p: Auth, session_id: UUID, body: OralGridConfirm) -> JSONResponse:
        with oral_tx(p) as (cur, _):
            oral_grid.require(cur)
            return oral_json(oral_grid.confirm(cur, settings, session_id, body.grid_revision))

    # --- confronto con il materiale (CR-004 O3): serve la 0021 --------------------------

    @app.post("/v1/oral/sessions/{session_id}/compare", response_model=OralSessionView, tags=["ripeti"],
              responses=ERRORS)
    def compare_oral(p: Auth, session_id: UUID, body: OralCompareRequest) -> JSONResponse:
        """Confronta i turni confermati con i punti confermati. Stesso requestId: nessuna seconda chiamata."""
        with oral_tx(p) as (cur, ctx):
            oral_compare.require(cur)
            pending = oral_compare.prepare(cur, settings, ctx, session_id, body)
            if pending is None:
                return oral_json(oral.view(cur, settings, session_id))
        answer = oral_compare.ask(settings, ai, pending)  # fuori transazione
        oral_hooks.after_compare(body.request_id)
        with oral_tx(p) as (cur, ctx):  # accesso ricontrollato
            oral_compare.require(cur)
            return oral_json(oral_compare.store(cur, settings, ctx.household_id, session_id, pending, answer))

    @app.put("/v1/oral/sessions/{session_id}/evidence/{evidence_id}/contest", response_model=OralSessionView,
             tags=["ripeti"], responses=ERRORS)
    def contest_oral(p: Auth, session_id: UUID, evidence_id: UUID, body: OralContest) -> JSONResponse:
        """Contesta (o no) un'osservazione: resta visibile, ma non pesa sul riscontro."""
        with oral_tx(p) as (cur, _):
            oral_review.require(cur)
            oral._open(cur, session_id)
            oral_review.contest(cur, session_id, evidence_id, body.contested, body.note)
            oral._touch(cur, session_id)
            return oral_json(oral.view(cur, settings, session_id))

    # --- attività inserite a mano (CR-002 I3.2) ------------------------------------

    @app.get("/v1/features", response_model=Features, tags=["agenda"])
    def features() -> JSONResponse:
        on = False
        if settings.oral:
            try:
                with db.tx() as cur:
                    on = oral.ready(cur)
            except ApiError:  # database fermo: il resto delle informazioni si mostra comunque
                on = False
        return _json(Features(demo=settings.demo, capture=capture.capture_mode(settings, ai), oral=on))

    @app.post("/v1/commitments", response_model=Commitment, status_code=201, tags=["agenda"], responses=ERRORS)
    def create_activity(p: Auth, body: ActivityCreate, key: IdemKey = None) -> JSONResponse:
        """Nuova attività inserita a mano, subito in agenda (e nel planner se ha una data o nessuna scadenza).
        Stessa chiave e stesso corpo: la stessa attività, mai un doppione."""
        key = idempotency.require_key(key)
        payload = body.model_dump(mode="json", by_alias=True)
        with db.household_tx(p) as (cur, ctx):
            status, content, _ = idempotency.run(
                cur, ctx.household_id, "commitments.create", key, payload,
                lambda: (201, activities.create(cur, ctx.household_id, body).model_dump(mode="json", by_alias=True)))
        return _json(content, status, _etag(content["version"]))

    @app.get("/v1/commitments/{commitment_id}", response_model=Commitment, tags=["agenda"], responses=ERRORS)
    def get_activity(p: Auth, commitment_id: UUID) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            c = activities.get(cur, commitment_id)
        return _json(c, headers=_etag(c.version))

    @app.put("/v1/commitments/{commitment_id}", response_model=Commitment, tags=["agenda"], responses=ERRORS)
    def update_activity(p: Auth, commitment_id: UUID, body: ActivityUpdate, if_match: IfMatch = None) -> JSONResponse:
        """Modifica di un'attività in agenda (If-Match obbligatorio): la preparazione segue la nuova data."""
        version = drafts.parse_if_match(if_match, required=True)
        with db.household_tx(p) as (cur, ctx):
            c = activities.update(cur, ctx.household_id, commitment_id, body, version)
        return _json(c, headers=_etag(c.version))

    @app.delete("/v1/commitments/{commitment_id}", status_code=204, tags=["agenda"], responses=ERRORS,
                response_class=Response)
    def delete_activity(p: Auth, commitment_id: UUID, if_match: IfMatch = None) -> Response:
        """Elimina un'attività dopo la conferma nel client: esce da agenda e prossimi piani."""
        version = drafts.parse_if_match(if_match, required=True)
        with db.household_tx(p) as (cur, _):
            activities.delete(cur, commitment_id, version)
        return Response(status_code=204)

    # --- agenda e conflitti (B10, T09) ----------------------------------------------

    @app.get("/v1/agenda", response_model=Agenda, tags=["agenda"], responses=ERRORS)
    def get_agenda(p: Auth) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            return _json(agenda.build(cur))

    @app.patch("/v1/commitments/{commitment_id}/preparation", response_model=AgendaItem, tags=["agenda"],
               responses=ERRORS)
    def patch_preparation(p: Auth, commitment_id: UUID, body: PreparationPatch,
                          if_match: IfMatch = None) -> JSONResponse:
        version = drafts.parse_if_match(if_match, required=True)
        with db.household_tx(p) as (cur, _):
            return _json(agenda.patch_preparation(cur, commitment_id, body.deadline, version))

    @app.post("/v1/commitments/{commitment_id}/same-as", response_model=SameAsResult, tags=["agenda"],
              responses=ERRORS)
    def same_as(p: Auth, commitment_id: UUID, body: SameAsRequest, key: IdemKey = None) -> JSONResponse:
        key = idempotency.require_key(key)
        payload = body.model_dump(mode="json", by_alias=True)
        with db.household_tx(p) as (cur, ctx):
            status, content, _ = idempotency.run(
                cur, ctx.household_id, f"commitments.same-as:{commitment_id}", key, payload,
                lambda: (200, agenda.same_as(cur, ctx.household_id, commitment_id, body.other_id)
                         .model_dump(mode="json", by_alias=True)))
        return _json(content, status)

    @app.post("/v1/commitments/{commitment_id}/distinct", response_model=AgendaItem, tags=["agenda"],
              responses=ERRORS)
    def distinct(p: Auth, commitment_id: UUID, body: DistinctRequest) -> JSONResponse:
        with db.household_tx(p) as (cur, ctx):
            return _json(agenda.distinct(cur, ctx.household_id, commitment_id, body.other_id))

    @app.get("/v1/conflicts", response_model=list[ConflictView], tags=["agenda"], responses=ERRORS)
    def list_conflicts(p: Auth) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            return _json([c.model_dump(mode="json", by_alias=True) for c in agenda.list_conflicts(cur)])

    @app.get("/v1/conflicts/{conflict_id}", response_model=ConflictView, tags=["agenda"], responses=ERRORS)
    def get_conflict(p: Auth, conflict_id: UUID) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            return _json(agenda.get_conflict(cur, conflict_id))

    @app.post("/v1/conflicts/{conflict_id}/resolve", response_model=ConflictView, tags=["agenda"], responses=ERRORS)
    def resolve_conflict(p: Auth, conflict_id: UUID, body: ConflictResolve, key: IdemKey = None) -> JSONResponse:
        key = idempotency.require_key(key)
        payload = body.model_dump(mode="json", by_alias=True)
        with db.household_tx(p) as (cur, ctx):
            status, content, _ = idempotency.run(
                cur, ctx.household_id, f"conflicts.resolve:{conflict_id}", key, payload,
                lambda: (200, agenda.resolve(cur, ctx.household_id, conflict_id, body.choice)
                         .model_dump(mode="json", by_alias=True)))
        return _json(content, status)

    # --- pianificazione (B11, B12) ---------------------------------------------------

    def _idem(p: Principal, op: str, key: str | None, body: dict, fn: Callable) -> JSONResponse:
        key = idempotency.require_key(key)
        with db.household_tx(p) as (cur, ctx):
            status, content, _ = idempotency.run(cur, ctx.household_id, op, key, body,
                                                 lambda: fn(cur, ctx))
        return _json(content, status, _etag(content["version"]))

    @app.get("/v1/profiles/{profile_id}/plans/{day}", response_model=PlanDay, tags=["piano"], responses=ERRORS)
    def get_plan_day(p: Auth, profile_id: UUID, day: date) -> JSONResponse:
        """Disponibilità del giorno, piano attivo, proposta aperta e attività da pianificare."""
        with db.household_tx(p) as (cur, _):
            return _json(planning.day_view(cur, profile_id, day))

    @app.post("/v1/profiles/{profile_id}/plans/{day}/proposals", response_model=PlanView, status_code=201,
              tags=["piano"], responses=ERRORS)
    def propose_plan(p: Auth, profile_id: UUID, day: date, body: PlanRequest, key: IdemKey = None) -> JSONResponse:
        """Nuova proposta (RF04). Il piano attivo non cambia finché la proposta non è accettata."""
        payload = body.model_dump(mode="json", by_alias=True)
        return _idem(p, f"plans.propose:{profile_id}:{day}", key, payload, lambda cur, ctx: (
            201, planning.propose(cur, ctx.household_id, profile_id, day, body).model_dump(mode="json",
                                                                                         by_alias=True)))

    @app.post("/v1/profiles/{profile_id}/plans/{day}/preview", response_model=PlanPreview, tags=["piano"],
              responses=ERRORS)
    def preview_plan(p: Auth, profile_id: UUID, day: date, body: PlanRequest) -> JSONResponse:
        """Anteprima senza scritture (Piano UX I3): nessuna proposta salvata, si può chiedere a ogni apertura."""
        with db.household_tx(p) as (cur, _):
            return _json(planning.preview(cur, profile_id, day, body))

    @app.post("/v1/profiles/{profile_id}/plans/{day}/replan", response_model=PlanView, status_code=201,
              tags=["piano"], responses=ERRORS)
    def replan_day(p: Auth, profile_id: UUID, day: date, body: ReplanRequest, key: IdemKey = None) -> JSONResponse:
        """Dopo un ritardo (RF05): proposta con «cosa cambia», calcolata sugli stati effettivi."""
        payload = body.model_dump(mode="json", by_alias=True)
        return _idem(p, f"plans.replan:{profile_id}:{day}", key, payload, lambda cur, ctx: (
            201, planning.replan(cur, ctx.household_id, profile_id, day, body.now,
                                 recover_skipped=body.recover_skipped).model_dump(mode="json", by_alias=True)))

    @app.get("/v1/plans/{plan_id}", response_model=PlanView, tags=["piano"], responses=ERRORS)
    def get_plan(p: Auth, plan_id: UUID) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            v = planning.view(cur, plan_id)
        return _json(v, headers=_etag(v.version))

    @app.post("/v1/plans/{plan_id}/accept", response_model=PlanView, tags=["piano"], responses=ERRORS)
    def accept_plan(p: Auth, plan_id: UUID, key: IdemKey = None) -> JSONResponse:
        """Conferma esplicita: la proposta diventa il piano attivo, il precedente resta in storico."""
        return _idem(p, f"plans.accept:{plan_id}", key, {}, lambda cur, ctx: (
            200, planning.accept(cur, plan_id).model_dump(mode="json", by_alias=True)))

    @app.post("/v1/plans/{plan_id}/reject", response_model=PlanView, tags=["piano"], responses=ERRORS)
    def reject_plan(p: Auth, plan_id: UUID, key: IdemKey = None) -> JSONResponse:
        """Rifiuto: resta il piano attivo, la proposta passa a REJECTED."""
        return _idem(p, f"plans.reject:{plan_id}", key, {}, lambda cur, ctx: (
            200, planning.reject(cur, plan_id).model_dump(mode="json", by_alias=True)))

    @app.patch("/v1/plans/{plan_id}/blocks/{seq}", response_model=PlanView, tags=["piano"], responses=ERRORS)
    def block_progress(p: Auth, plan_id: UUID, seq: int, body: BlockProgress,
                       if_match: IfMatch = None) -> JSONResponse:
        """Stato effettivo di un blocco del piano attivo: base della ripianificazione."""
        version = drafts.parse_if_match(if_match, required=True)
        with db.household_tx(p) as (cur, _):
            v = planning.progress(cur, plan_id, seq, body, version)
        return _json(v, headers=_etag(v.version))

    # --- studio (B13, B14, B17) -------------------------------------------------

    @app.get("/v1/study/exercises", response_model=list[ExerciseSummary], tags=["studio"], responses=ERRORS)
    def list_exercises(p: Auth) -> JSONResponse:
        """Esercizi curati disponibili (contenuti «Scheda Passo»)."""
        return _json([e.model_dump(mode="json", by_alias=True) for e in content.summaries()])

    @app.get("/v1/study/exercises/{exercise_id}", response_model=Exercise, tags=["studio"], responses=ERRORS)
    def get_exercise(p: Auth, exercise_id: str) -> JSONResponse:
        """Consegna, passaggi e aiuti curati. Il client li conserva per lo studio offline. Mai il risultato."""
        return _json(content.exercise(exercise_id))

    # --- competenze e obiettivo (CR-003 I7) ----------------------------------------

    @app.get("/v1/profiles/{profile_id}/learning", response_model=LearningView, tags=["competenze"],
             responses=ERRORS)
    def get_learning(p: Auth, profile_id: UUID) -> JSONResponse:
        """«Cosa sto imparando»: abilità, esercizio collegato e obiettivo del profilo. Nessun punteggio."""
        with db.household_tx(p) as (cur, _):
            return _json(learning.view(cur, profile_id))

    @app.get("/v1/profiles/{profile_id}/learning/skills/{skill_id}", response_model=SkillHistory,
             tags=["competenze"], responses=ERRORS)
    def get_skill_history(p: Auth, profile_id: UUID, skill_id: str) -> JSONResponse:
        """Storico dei tentativi su un'abilità, con conteggi sul primo tentativo valutato di ogni prova."""
        with db.household_tx(p) as (cur, _):
            h = learning.history(cur, profile_id, skill_id)
            return _json(h.model_copy(update={"trainings": training.records(cur, profile_id, skill_id)}))

    @app.put("/v1/profiles/{profile_id}/learning/skills/{skill_id}/check", response_model=LearningView,
             tags=["competenze"], responses=ERRORS)
    def put_skill_check(p: Auth, profile_id: UUID, skill_id: str, body: SkillCheckPut) -> JSONResponse:
        """Inizia, salta o chiude la prova iniziale di un'abilità (CR-003 I9). Facoltativa e ripetibile."""
        with db.household_tx(p) as (cur, ctx):
            return _json(learning.set_check(cur, ctx.household_id, profile_id, skill_id, body.active))

    @app.put("/v1/profiles/{profile_id}/learning/goal", response_model=LearningView, tags=["competenze"],
             responses=ERRORS)
    def put_learning_goal(p: Auth, profile_id: UUID, body: LearningGoalPut) -> JSONResponse:
        """Sceglie l'obiettivo, uno per profilo. Ripetere la stessa scelta non cambia nulla. 422 UNKNOWN_SKILL se
        l'abilità non è in catalogo; 422 VALIDATION_FAILED se non ha ancora un esercizio."""
        with db.household_tx(p) as (cur, ctx):
            return _json(learning.set_goal(cur, ctx.household_id, profile_id, body.skill_id))

    @app.delete("/v1/profiles/{profile_id}/learning/goal", response_model=LearningView, tags=["competenze"],
                responses=ERRORS)
    def delete_learning_goal(p: Auth, profile_id: UUID) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            return _json(learning.clear_goal(cur, profile_id))

    @app.get("/v1/profiles/{profile_id}/training/{day}", response_model=TrainingOffer, tags=["competenze"],
             responses=ERRORS)
    def get_training(p: Auth, profile_id: UUID, day: date, now: day_time | None = None) -> JSONResponse:
        """Allenamento proposto dentro Oggi (CR-003 I10): uno al giorno, senza scritture. NONE se non c'è niente."""
        with db.household_tx(p) as (cur, _):
            return _json(training.offer(cur, profile_id, day, now))

    @app.put("/v1/profiles/{profile_id}/training/{day}", response_model=TrainingOffer, tags=["competenze"],
             responses=ERRORS)
    def put_training(p: Auth, profile_id: UUID, day: date, body: TrainingPut) -> JSONResponse:
        """«Più tardi». Il piano resta com'è. Ripetere la stessa scelta non cambia nulla."""
        with db.household_tx(p) as (cur, ctx):
            return _json(training.postpone(cur, ctx.household_id, profile_id, day, body.now))

    @app.post("/v1/profiles/{profile_id}/training/{day}/start", response_model=SessionView, status_code=201,
              tags=["competenze"], responses=ERRORS)
    def start_training(p: Auth, profile_id: UUID, day: date, body: TrainingStart,
                       key: IdemKey = None) -> JSONResponse:
        """Inizia l'allenamento mostrato. 409 TRAINING_STALE se nel frattempo la proposta è cambiata."""
        key = idempotency.require_key(key)
        payload = {"profileId": str(profile_id), "day": str(day), "exerciseId": body.exercise_id}
        with db.household_tx(p) as (cur, ctx):
            status, content_, _ = idempotency.run(
                cur, ctx.household_id, "training.start", key, payload,
                lambda: (201, training.start(cur, ctx.household_id, profile_id, day, body.exercise_id,
                                             body.now).model_dump(mode="json", by_alias=True)))
        return _json(content_, status)

    @app.post("/v1/sessions", response_model=SessionView, status_code=201, tags=["studio"], responses=ERRORS)
    def start_session(p: Auth, body: SessionStart, key: IdemKey = None) -> JSONResponse:
        """Inizia (RF06, RF07). Dal piano accettato il blocco passa a «in corso». Una sola sessione aperta."""
        key = idempotency.require_key(key)
        payload = body.model_dump(mode="json", by_alias=True)
        with db.household_tx(p) as (cur, ctx):
            status, content_, _ = idempotency.run(
                cur, ctx.household_id, "sessions.start", key, payload,
                lambda: (201, study.start(cur, ctx.household_id, body).model_dump(mode="json", by_alias=True)))
        return _json(content_, status)

    @app.get("/v1/profiles/{profile_id}/sessions", response_model=list[SessionView], tags=["studio"],
             responses=ERRORS)
    def list_sessions(p: Auth, profile_id: UUID, open: bool = False) -> JSONResponse:  # noqa: A002
        with db.household_tx(p) as (cur, _):
            return _json([s.model_dump(mode="json", by_alias=True)
                          for s in study.list_for_profile(cur, profile_id, open)])

    @app.get("/v1/sessions/{session_id}", response_model=SessionView, tags=["studio"], responses=ERRORS)
    def get_session(p: Auth, session_id: UUID) -> JSONResponse:
        """Punto di ripresa: esercizio, passaggio e aiuti già aperti (RF07)."""
        with db.household_tx(p) as (cur, _):
            return _json(study.view(cur, session_id))

    @app.post("/v1/sessions/{session_id}/events", response_model=SessionEventsResult, tags=["studio"],
              responses=ERRORS)
    def session_events(p: Auth, session_id: UUID, body: SessionEventsIn) -> JSONResponse:
        """Lotto di eventi, anche dalla coda offline (B14). Idempotente per eventId: un duplicato non conta."""
        with db.household_tx(p) as (cur, ctx):
            return _json(study.add_events(cur, ctx.household_id, session_id, body.events))

    @app.put("/v1/sessions/{session_id}/sources", response_model=SessionView, tags=["studio"], responses=ERRORS)
    def put_session_sources(p: Auth, session_id: UUID, body: SessionSourcesPut) -> JSONResponse:
        """Materiali scelti per la sessione (RF14): ricerca e indizi guardano solo questi."""
        with db.household_tx(p) as (cur, ctx):
            sources.set_session_sources(cur, ctx.household_id, session_id, body.source_ids)
            return _json(study.view(cur, session_id))

    @app.get("/v1/sessions/{session_id}/search", response_model=SearchResult, tags=["studio"], responses=ERRORS)
    def search_session(p: Auth, session_id: UUID, q: Annotated[str, Query(max_length=200)] = "") -> JSONResponse:
        """Ricerca testuale tra le pagine dei soli materiali della sessione (TI04: solo la propria famiglia)."""
        with db.household_tx(p) as (cur, _):
            return _json(sources.search(cur, session_id, q))

    @app.post("/v1/sessions/{session_id}/help", response_model=HelpResponse, tags=["studio"], responses=ERRORS)
    def ask_help(p: Auth, session_id: UUID, body: HelpRequest) -> JSONResponse:
        """Indizio dal materiale (B16). Senza estratti pertinenti: NO_SOURCE e nessuna chiamata al modello.
        L'aiuto curato è sempre incluso e distinto. Stesso requestId: stessa risposta, nessuna nuova chiamata."""
        return _json(hints.request(db, settings, ai, p, session_id, body, hint_hooks))

    @app.get("/v1/sessions/{session_id}/help/{request_id}", response_model=HelpResponse, tags=["studio"],
             responses=ERRORS)
    def get_help(p: Auth, session_id: UUID, request_id: UUID) -> JSONResponse:
        """Rilegge un indizio già chiesto. Dopo l'eliminazione della fonte citata: 404."""
        with db.household_tx(p) as (cur, _):
            return _json(hints.get(cur, session_id, request_id))

    # --- formulario generato in bozza (B20) ---------------------------------------------

    @app.post("/v1/sessions/{session_id}/formulary", response_model=FormularyView, tags=["studio"],
              responses=ERRORS)
    def ask_formulary(p: Auth, session_id: UUID, body: FormularyAsk) -> JSONResponse:
        """Formulario in bozza dai soli materiali scelti per la sessione (RF14). Stesso requestId, stessa risposta."""
        return _json(formulary.request(db, settings, ai, p, session_id, body))

    @app.get("/v1/sessions/{session_id}/formulary", response_model=FormularyView, tags=["studio"],
             responses=ERRORS)
    def get_formulary(p: Auth, session_id: UUID) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            return _json(formulary.latest(cur, session_id))

    @app.patch("/v1/formulary/entries/{entry_id}", response_model=FormularyEntry, tags=["studio"],
               responses=ERRORS)
    def patch_formulary_entry(p: Auth, entry_id: UUID, body: FormularyEntryPatch,
                              if_match: IfMatch = None) -> JSONResponse:
        """Rettifica e approvazione di una voce (RF14). Una voce corretta dopo l'approvazione torna «proposta»."""
        version = drafts.parse_if_match(if_match, required=True)
        with db.household_tx(p) as (cur, _):
            v = formulary.patch(cur, entry_id, body, version)
        return _json(v, headers=_etag(v.version))

    @app.get("/v1/sessions/{session_id}/summary-items", response_model=list[SummaryItem], tags=["studio"],
             responses=ERRORS)
    def summary_items(p: Auth, session_id: UUID) -> JSONResponse:
        """Voci del riepilogo con la selezione iniziale per famiglia e tutor (RF10)."""
        with db.household_tx(p) as (cur, _):
            return _json([i.model_dump(mode="json", by_alias=True) for i in study.summary_items(cur, session_id)])

    @app.post("/v1/sessions/{session_id}/summaries", response_model=SummaryView, status_code=201, tags=["studio"],
              responses=ERRORS)
    def create_summary(p: Auth, session_id: UUID, body: SummaryRequest, key: IdemKey = None) -> JSONResponse:
        """Anteprima con le sole voci scelte. Nessun invio automatico."""
        key = idempotency.require_key(key)
        payload = body.model_dump(mode="json", by_alias=True)
        with db.household_tx(p) as (cur, ctx):
            status, content_, _ = idempotency.run(
                cur, ctx.household_id, f"summaries.create:{session_id}", key, payload,
                lambda: (201, study.create_summary(cur, ctx.household_id, session_id, body)
                         .model_dump(mode="json", by_alias=True)))
        return _json(content_, status)

    @app.get("/v1/summaries/{summary_id}", response_model=SummaryView, tags=["studio"], responses=ERRORS)
    def get_summary(p: Auth, summary_id: UUID) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            return _json(study.get_summary(cur, summary_id))

    # --- prove ------------------------------------------------------------------

    @app.post("/v1/trials", response_model=TrialView, status_code=201, tags=["prove"], responses=ERRORS)
    def create_trial(p: Auth, body: TrialCreate, key: IdemKey = None) -> JSONResponse:
        key = idempotency.require_key(key)
        payload = body.model_dump(mode="json", by_alias=True)
        with db.household_tx(p) as (cur, ctx):
            status, content, _ = idempotency.run(
                cur, ctx.household_id, "trials.create", key, payload,
                lambda: (201, trials.create(cur, settings, ctx.household_id, body.case_id, body.method.value,
                                            body.order_index).model_dump(mode="json", by_alias=True)))
        return _json(content, status)

    @app.get("/v1/trials", response_model=list[TrialView], tags=["prove"], responses=ERRORS)
    def list_trials(p: Auth) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            return _json([t.model_dump(mode="json", by_alias=True) for t in trials.list_all(cur)])

    @app.get("/v1/trials/{trial_id}", response_model=TrialView, tags=["prove"], responses=ERRORS)
    def get_trial(p: Auth, trial_id: UUID) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            return _json(trials.get(cur, trial_id))

    @app.patch("/v1/trials/{trial_id}", response_model=TrialView, tags=["prove"], responses=ERRORS)
    def patch_trial(p: Auth, trial_id: UUID,
                    body: Annotated[TrialClose | TrialSwitch, Body(discriminator="action")]) -> JSONResponse:
        with db.household_tx(p) as (cur, _):
            if isinstance(body, TrialSwitch):
                return _json(trials.switch_to_manual(cur, trial_id))
            return _json(trials.close(cur, settings, trial_id, body))

    return app


def create_internal_app(settings: Settings | None = None, db: Database | None = None) -> FastAPI:
    settings = settings or Settings()
    settings.validate()
    owns = db is None
    db = db or Database(settings.database_url)
    app = FastAPI(title="Passo core (interno)", version="0.1.0", lifespan=_lifespan(settings, db, owns),
                  docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings
    app.state.db = db
    install(app)
    _access_log(app, "core-internal")
    Service = Depends(auth.service)

    @app.get("/healthz")
    def healthz() -> dict:
        return {"status": "ok"}

    @app.post("/internal/v1/jobs/{job_id}/source", response_model=SourcePayload, dependencies=[Service])
    def job_source(job_id: UUID, body: Annotated[dict, Body()]) -> JSONResponse:
        try:
            attempt, token = int(body["attempt"]), UUID(str(body["token"]))
        except (KeyError, TypeError, ValueError) as exc:
            raise ApiError(422, ErrorCode.VALIDATION_FAILED) from exc
        return JSONResponse(internal.source(db, settings, job_id, attempt, token).model_dump(mode="json"))

    @app.post("/internal/v1/jobs/{job_id}/complete", response_model=CompleteResponse, dependencies=[Service])
    def job_complete(job_id: UUID, body: CompleteRequest) -> JSONResponse:
        return JSONResponse(internal.complete(db, settings, job_id, body).model_dump(mode="json"))

    @app.post("/internal/v1/sweep", dependencies=[Service])
    def sweep() -> JSONResponse:
        """Sweeper (§3.5), chiamato dal worker: prenotazioni scadute, oggetti rimasti, job su fonti eliminate."""
        out = sources.sweep(db, settings, blob_store(settings), recompute=study.recompute)
        if gone := oral_share.sweep(db):
            out["oralSharesExpired"] = gone
        if expired := oral.sweep(db):
            out["oralExpired"] = expired
        return JSONResponse(out)

    return app
