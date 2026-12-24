"""Fonti (B15, B19): caricamento verificato, pagine, ricerca testuale, URL firmati e cancellazione completa.

Caricamento in tre passi (architettura §3.5): prenotazione con tipo, dimensione e sha256 dichiarati, rifiutata
subito se il file non è nel catalogo sintetico; PUT dei byte su un URL firmato; verifica sul server, che
ricalcola tutto sui byte. Solo dopo la verifica la fonte è READY e le sue pagine entrano nella ricerca.

Cancellazione (§3.10): una sola transazione toglie pagine, estratti, bozze non confermate, indizi, note
derivate, riepiloghi che le contengono, risposte memorizzate e collegamenti alle sessioni; annulla i job in
corso; lascia un tombstone senza contenuti. L'oggetto si elimina dopo il commit; se non riesce, lo sweeper.
"""

from __future__ import annotations

import hashlib
import logging
from dataclasses import dataclass
from datetime import UTC, datetime
from uuid import UUID

import psycopg

from passo_contracts.api import (
    DeletionImpact,
    MaterialItem,
    PageLink,
    SearchHit,
    SearchResult,
    SourcePage,
    SourceView,
    UploadRequest,
    UploadTicket,
)
from passo_contracts.errors import ErrorCode

from . import catalog, documents, oral_material, signing
from .blobs import BlobStore
from .db import Database
from .errors import ApiError
from .inspect_file import ALLOWED_MIME, InspectError, chunks, inspect, strip_metadata
from .settings import Settings

log = logging.getLogger("passo.core.sources")

LIVE = ("PENDING_UPLOAD", "READY")
SOURCE_COLUMNS = (
    "s.id, s.origin, s.status, s.reject_code, s.created_at, s.ready_at, s.household_id, s.sha256, s.catalog_id, "
    "s.upload_expires_at, s.blob_state, coalesce(s.label, cat.label) AS label, coalesce(s.mime, cat.mime) AS mime, "
    "coalesce(s.page_count, cat.page_count, 0) AS page_count, cat.subject, cat.printed_from, s.expires_at"
)
# Fase 7b: una fonte vera non ha voce nel catalogo sintetico (catalog_id nullo).
SOURCE_FROM = "ingest.source s LEFT JOIN lab.synthetic_catalog cat ON cat.id = s.catalog_id"


# --- letture --------------------------------------------------------------------------


def _row(cur: psycopg.Cursor, source_id: UUID, *, lock: bool = False, live_only: bool = True) -> dict:
    # FOR NO KEY UPDATE: blocca gli altri scrittori della fonte e chi la legge FOR SHARE (indizi, note derivate),
    # ma non le chiavi esterne (bozze inserite da un complete in corso), così non c'è stallo con il worker.
    cur.execute(f"SELECT {SOURCE_COLUMNS} FROM {SOURCE_FROM} WHERE s.id = %s"  # noqa: S608
                f"{' FOR NO KEY UPDATE OF s' if lock else ''}", (source_id,))
    row = cur.fetchone()
    if row is None or row["status"] == "DELETED" or (live_only and row["status"] == "REJECTED"):
        raise ApiError(404, ErrorCode.NOT_FOUND)  # anche per fonti di un'altra famiglia (RLS) e tombstone
    return row


def _pages(cur: psycopg.Cursor, row: dict) -> list[SourcePage]:
    if row["status"] != "READY":
        return []
    if row["origin"] == "CATALOG":  # immagine del catalogo di import: una pagina, testo nella trascrizione
        return [SourcePage(page_number=1, printed_number=None, text_origin="NONE")]
    cur.execute("SELECT page_index, printed_number, text_origin FROM ingest.source_page WHERE source_id = %s "
                "ORDER BY page_index", (row["id"],))
    return [SourcePage(page_number=r["page_index"] + 1, printed_number=r["printed_number"],
                       text_origin=r["text_origin"]) for r in cur.fetchall()]


def to_view(cur: psycopg.Cursor, row: dict) -> SourceView:
    return SourceView(id=row["id"], origin=row["origin"], status=row["status"], label=row["label"],
                      subject=row["subject"], mime=row["mime"], page_count=row["page_count"],
                      pages=_pages(cur, row), reject_code=row["reject_code"], created_at=row["created_at"],
                      ready_at=row["ready_at"], real=row["catalog_id"] is None, expires_at=row["expires_at"])


def get(cur: psycopg.Cursor, source_id: UUID) -> SourceView:
    return to_view(cur, _row(cur, source_id, live_only=False))


def list_all(cur: psycopg.Cursor) -> list[SourceView]:
    cur.execute(f"SELECT {SOURCE_COLUMNS} FROM {SOURCE_FROM} WHERE s.status <> 'DELETED' "  # noqa: S608
                "AND NOT (s.status = 'REJECTED' AND s.reject_code = 'UPLOAD_EXPIRED') ORDER BY s.created_at DESC")
    return [to_view(cur, r) for r in cur.fetchall()]


def materials(cur: psycopg.Cursor) -> list[MaterialItem]:
    cur.execute("SELECT id, label, subject, mime, page_count, size_bytes FROM lab.synthetic_catalog "
                "WHERE purpose = 'MATERIAL' ORDER BY id")
    return [MaterialItem(material_id=r["id"], label=r["label"], subject=r["subject"], mime=r["mime"],
                         pages=r["page_count"], size=r["size_bytes"], file_url=f"/v1/materials/{r['id']}/file")
            for r in cur.fetchall()]


def material_bytes(cur: psycopg.Cursor, settings: Settings, material_id: str) -> tuple[bytes, str, str]:
    cur.execute("SELECT file_name, sha256, mime FROM lab.synthetic_catalog WHERE id = %s AND purpose = 'MATERIAL'",
                (material_id,))
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    data = _material_file(settings, row["file_name"], row["sha256"])
    return data, row["mime"], row["file_name"]


def _material_file(settings: Settings, file_name: str, sha256: str) -> bytes:
    base = settings.synthetic_dir / "materials"
    path = (base / file_name).resolve()
    if path.parent != base.resolve():
        raise ApiError(410, ErrorCode.CASE_INTEGRITY_FAILED)
    try:
        data = path.read_bytes()
    except OSError as exc:
        raise ApiError(410, ErrorCode.CASE_INTEGRITY_FAILED) from exc
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ApiError(410, ErrorCode.CASE_INTEGRITY_FAILED, "Il materiale non corrisponde al catalogo")
    return data


# --- caricamento ----------------------------------------------------------------------


def _ticket(settings: Settings, cur: psycopg.Cursor, row: dict) -> UploadTicket:
    if row["status"] != "PENDING_UPLOAD":
        return UploadTicket(source=to_view(cur, row), upload_url=None, expires_at=None)
    token, exp = signing.sign(settings.url_signing_secret, "up", row["household_id"], row["id"],
                              settings.upload_url_ttl_s)
    return UploadTicket(source=to_view(cur, row), upload_url=f"/v1/uploads/{token}",
                        expires_at=datetime.fromtimestamp(exp, UTC))


def reserve(cur: psycopg.Cursor, settings: Settings, household_id: UUID,
            req: UploadRequest) -> tuple[int, UploadTicket]:
    """Passo 1: rifiuti immediati, prima di creare qualsiasi oggetto (TC1). Nessuna chiamata ad AI."""
    if req.mime not in ALLOWED_MIME:
        raise ApiError(415, ErrorCode.UNSUPPORTED_TYPE, "Sono ammessi solo PNG, JPEG e PDF")
    if req.size > settings.max_upload_bytes:
        raise ApiError(413, ErrorCode.TOO_LARGE, "Il file supera 10 MB")
    cur.execute("SELECT id, mime, size_bytes, page_count FROM lab.synthetic_catalog "
                "WHERE sha256 = %s AND purpose = 'MATERIAL'", (req.sha256,))
    cat = cur.fetchone()
    if cat is None:
        return _reserve_real(cur, settings, household_id, req)
    if cat["mime"] != req.mime:
        raise ApiError(415, ErrorCode.UNSUPPORTED_TYPE, "Il tipo dichiarato non è quello del materiale")
    if cat["size_bytes"] != req.size:
        raise ApiError(422, ErrorCode.SIZE_MISMATCH, "La dimensione dichiarata non è quella del materiale")
    cur.execute("SELECT s.id FROM ingest.source s WHERE s.household_id = %s AND s.sha256 = %s "
                "AND s.status IN ('PENDING_UPLOAD', 'READY') FOR UPDATE", (household_id, req.sha256))
    existing = cur.fetchone()
    if existing is not None:  # stesso file nella stessa famiglia: stessa fonte (§3.9)
        cur.execute("UPDATE ingest.source SET upload_expires_at = now() + make_interval(secs => %s) "
                    "WHERE id = %s AND status = 'PENDING_UPLOAD'", (settings.upload_url_ttl_s, existing["id"]))
        return 200, _ticket(settings, cur, _row(cur, existing["id"]))
    cur.execute(
        "INSERT INTO ingest.source (household_id, catalog_id, sha256, origin, status, mime, size_bytes, page_count, "
        "upload_expires_at) VALUES (%s, %s, %s, 'UPLOAD', 'PENDING_UPLOAD', %s, %s, %s, "
        "now() + make_interval(secs => %s)) RETURNING id",
        (household_id, cat["id"], req.sha256, req.mime, req.size, cat["page_count"], settings.upload_url_ttl_s))
    source_id = cur.fetchone()["id"]
    log.info("caricamento prenotato")
    return 201, _ticket(settings, cur, _row(cur, source_id))


def _reserve_real(cur: psycopg.Cursor, settings: Settings, household_id: UUID,
                  req: UploadRequest) -> tuple[int, UploadTicket]:
    """Fase 7b: un documento vero (fuori dal catalogo) solo con l'interruttore della famiglia acceso."""
    if not documents.active(cur):
        raise ApiError(403, ErrorCode.CONSENT_REQUIRED,
                       "Per caricare documenti veri serve il consenso di un adulto: Profilo, «Documenti veri»")
    cur.execute("SELECT s.id FROM ingest.source s WHERE s.household_id = %s AND s.sha256 = %s "
                "AND s.status IN ('PENDING_UPLOAD', 'READY') FOR UPDATE", (household_id, req.sha256))
    existing = cur.fetchone()
    if existing is not None:
        cur.execute("UPDATE ingest.source SET upload_expires_at = now() + make_interval(secs => %s) "
                    "WHERE id = %s AND status = 'PENDING_UPLOAD'", (settings.upload_url_ttl_s, existing["id"]))
        return 200, _ticket(settings, cur, _row(cur, existing["id"]))
    cur.execute(
        "INSERT INTO ingest.source (household_id, catalog_id, sha256, origin, status, label, mime, size_bytes, "
        "upload_expires_at) VALUES (%s, NULL, %s, 'UPLOAD', 'PENDING_UPLOAD', %s, %s, %s, "
        "now() + make_interval(secs => %s)) RETURNING id",
        (household_id, req.sha256, (req.label or "Documento").strip() or "Documento", req.mime, req.size,
         settings.upload_url_ttl_s))
    source_id = cur.fetchone()["id"]
    log.info("caricamento prenotato (documento vero)")
    return 201, _ticket(settings, cur, _row(cur, source_id))


def receive(db: Database, settings: Settings, blobs: BlobStore, token: str, data: bytes) -> None:
    """Passo 2: PUT su URL firmato. L'oggetto resta inutilizzabile fino alla verifica."""
    claims = signing.verify(settings.url_signing_secret, token, "up")
    if claims is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    if len(data) > settings.max_upload_bytes:
        raise ApiError(413, ErrorCode.TOO_LARGE, "Il file supera 10 MB")
    with db.job_tx(claims["h"]) as cur:
        cur.execute("SELECT status, upload_expires_at < now() AS expired FROM ingest.source WHERE id = %s "
                    "FOR UPDATE", (claims["s"],))
        row = cur.fetchone()
        if row is None or row["status"] != "PENDING_UPLOAD":
            raise ApiError(404, ErrorCode.NOT_FOUND)
        if row["expired"]:
            raise ApiError(410, ErrorCode.UPLOAD_EXPIRED, "Caricamento scaduto: ricomincia")
        blobs.put(claims["h"], claims["s"], data)
        cur.execute("UPDATE ingest.source SET blob_state = 'PRESENT' WHERE id = %s", (claims["s"],))


@dataclass
class Completed:
    view: SourceView
    error: ApiError | None = None


def complete(cur: psycopg.Cursor, settings: Settings, blobs: BlobStore, household_id: UUID,
             source_id: UUID) -> Completed:
    """Passo 3: ricalcolo di sha256 e dimensione, magic bytes, struttura, pagine, testo. Se qualcosa non
    torna l'oggetto si elimina e la fonte passa a REJECTED (l'errore si restituisce dopo il commit)."""
    row = _row(cur, source_id, lock=True, live_only=False)
    if row["status"] == "READY":
        return Completed(to_view(cur, row))  # ripetere la conferma non rifà nulla
    if row["status"] != "PENDING_UPLOAD":
        raise ApiError(409, ErrorCode.SOURCE_NOT_READY, "Il caricamento è già stato rifiutato: ricomincia")
    data = blobs.get(household_id, source_id)
    if data is None:
        raise ApiError(409, ErrorCode.UPLOAD_MISSING, "Il file non è ancora arrivato")
    real = row["catalog_id"] is None
    cat = {"printed_from": None}
    if not real:
        cur.execute("SELECT printed_from, page_count FROM lab.synthetic_catalog WHERE id = %s", (row["catalog_id"],))
        cat = cur.fetchone()
    days = documents.retention_days(cur) if real else None
    try:
        if real and days is None:  # consenso ritirato tra prenotazione e conferma
            raise InspectError(ErrorCode.CONSENT_REQUIRED)
        if len(data) != row_size(cur, source_id):
            raise InspectError(ErrorCode.SIZE_MISMATCH)
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise InspectError(ErrorCode.HASH_MISMATCH)
        found = inspect(data, row["mime"], max_pages=settings.max_pages)
        if not real and found.page_count != cat["page_count"]:
            raise InspectError(ErrorCode.UNREADABLE)
        clean = strip_metadata(data, found.mime) if real else data
    except InspectError as exc:
        blobs.delete(household_id, source_id)
        cur.execute("UPDATE ingest.source SET status = 'REJECTED', reject_code = %s, blob_state = 'GONE', "
                    "upload_expires_at = NULL WHERE id = %s", (exc.code.value, source_id))
        log.info("caricamento rifiutato: %s", exc.code.value)
        status = {ErrorCode.UNSUPPORTED_TYPE: 415, ErrorCode.CONSENT_REQUIRED: 403}.get(exc.code, 422)
        return Completed(get(cur, source_id), ApiError(status, exc.code, "Il file non ha superato i controlli"))
    if clean != data:  # foto vera: si conserva solo la copia senza metadati (posizione, dispositivo)
        blobs.put(household_id, source_id, clean)
        cur.execute("UPDATE ingest.source SET size_bytes = %s WHERE id = %s", (len(clean), source_id))
    for index, text in enumerate(found.pages):
        printed = cat["printed_from"] + index if cat["printed_from"] else None
        cur.execute("INSERT INTO ingest.source_page (source_id, household_id, page_index, printed_number, text, "
                    "text_origin) VALUES (%s, %s, %s, %s, %s, %s)",
                    (source_id, household_id, index, printed, text, "DOCUMENT_TEXT" if text else "NONE"))
        for ord_, chunk in enumerate(chunks(text) if text else []):
            cur.execute("INSERT INTO search.chunk (household_id, source_id, page_index, ord, text) "
                        "VALUES (%s, %s, %s, %s, %s)", (household_id, source_id, index, ord_, chunk))
    cur.execute("UPDATE ingest.source SET status = 'READY', ready_at = now(), upload_expires_at = NULL, "
                "page_count = %s, expires_at = CASE WHEN %s::int IS NULL THEN NULL "
                "ELSE now() + make_interval(days => %s::int) END WHERE id = %s",
                (found.page_count, days, days, source_id))
    log.info("fonte verificata: %d pagine", found.page_count)
    return Completed(get(cur, source_id))


def row_size(cur: psycopg.Cursor, source_id: UUID) -> int:
    cur.execute("SELECT size_bytes FROM ingest.source WHERE id = %s", (source_id,))
    return cur.fetchone()["size_bytes"]


# --- pagine e URL firmati -------------------------------------------------------------


def page_link(cur: psycopg.Cursor, settings: Settings, household_id: UUID, source_id: UUID, page: int) -> PageLink:
    row = _row(cur, source_id)
    if row["status"] != "READY" or not 1 <= page <= row["page_count"]:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    printed, origin, text = None, "NONE", None
    if row["origin"] == "UPLOAD":
        cur.execute("SELECT printed_number, text_origin, text FROM ingest.source_page "
                    "WHERE source_id = %s AND page_index = %s", (source_id, page - 1))
        p = cur.fetchone()
        printed, origin, text = p["printed_number"], p["text_origin"], p["text"]
    token, exp = signing.sign(settings.url_signing_secret, "pg", household_id, source_id, settings.page_url_ttl_s)
    suffix = f"#page={page}" if row["mime"] == "application/pdf" else ""
    return PageLink(url=f"/v1/files/{token}{suffix}", expires_at=datetime.fromtimestamp(exp, UTC), mime=row["mime"],
                    page_number=page, printed_number=printed, text_origin=origin, text=text)


def file_bytes(db: Database, settings: Settings, blobs: BlobStore, token: str) -> tuple[bytes, str]:
    """URL firmato: ricontrolla la fonte a ogni richiesta. Fonte eliminata o firma scaduta: 404."""
    claims = signing.verify(settings.url_signing_secret, token, "pg")
    if claims is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    with db.job_tx(claims["h"]) as cur:
        cur.execute(f"SELECT {SOURCE_COLUMNS}, cat.file_name FROM {SOURCE_FROM} WHERE s.id = %s",  # noqa: S608
                    (claims["s"],))
        row = cur.fetchone()
    if row is None or row["status"] != "READY":
        raise ApiError(404, ErrorCode.NOT_FOUND)
    if row["origin"] == "CATALOG":
        data = catalog.verified_file(settings.synthetic_dir, row["file_name"], row["sha256"])
    else:
        data = blobs.get(claims["h"], claims["s"])
        if data is None:
            raise ApiError(404, ErrorCode.NOT_FOUND)
    return data, row["mime"]


# --- sessione: materiali scelti e ricerca (RF14) --------------------------------------


def session_sources(cur: psycopg.Cursor, session_id: UUID) -> list[UUID]:
    cur.execute("SELECT ss.source_id FROM app.session_source ss JOIN ingest.source s ON s.id = ss.source_id "
                "WHERE ss.session_id = %s AND s.status = 'READY' ORDER BY ss.added_at, ss.source_id", (session_id,))
    return [r["source_id"] for r in cur.fetchall()]


def set_session_sources(cur: psycopg.Cursor, household_id: UUID, session_id: UUID, ids: list[UUID]) -> list[UUID]:
    cur.execute("SELECT id FROM app.study_session WHERE id = %s FOR UPDATE", (session_id,))
    if cur.fetchone() is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    wanted = list(dict.fromkeys(ids))
    if wanted:
        cur.execute("SELECT id FROM ingest.source WHERE id = ANY(%s) AND status = 'READY' FOR SHARE", (wanted,))
        ok = {r["id"] for r in cur.fetchall()}
        bad = [str(i) for i in wanted if i not in ok]
        if bad:  # anche fonti di altre famiglie o eliminate: non si distinguono
            raise ApiError(422, ErrorCode.SOURCE_NOT_READY, "Materiale non disponibile", fields=["sourceIds"])
    cur.execute("DELETE FROM app.session_source WHERE session_id = %s AND NOT (source_id = ANY(%s))",
                (session_id, wanted))
    for sid in wanted:
        cur.execute("INSERT INTO app.session_source (household_id, session_id, source_id) VALUES (%s, %s, %s) "
                    "ON CONFLICT DO NOTHING", (household_id, session_id, sid))
    return session_sources(cur, session_id)


HIT_SELECT = (
    "SELECT c.id, c.source_id, c.page_index, c.text, p.printed_number, coalesce(s.label, cat.label) AS label "
    "FROM search.chunk c JOIN ingest.source s ON s.id = c.source_id "
    "LEFT JOIN lab.synthetic_catalog cat ON cat.id = s.catalog_id "
    "JOIN ingest.source_page p ON p.source_id = c.source_id AND p.page_index = c.page_index "
)


def search(cur: psycopg.Cursor, session_id: UUID, q: str) -> SearchResult:
    cur.execute("SELECT id FROM app.study_session WHERE id = %s", (session_id,))
    if cur.fetchone() is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    ids = session_sources(cur, session_id)
    hits: list[SearchHit] = []
    if ids and q.strip():
        # Parole in OR (una domanda in linguaggio naturale non contiene tutte le parole del testo), ordinate
        # per copertura: prima gli estratti che contengono più parole della domanda.
        cur.execute("WITH q AS (SELECT nullif(replace(websearch_to_tsquery('italian', %s)::text, ' & ', ' | '), '')"
                    "::tsquery AS tq) " + HIT_SELECT + ", q WHERE c.source_id = ANY(%s) AND s.status = 'READY' "
                    "AND c.tsv @@ q.tq ORDER BY ts_rank_cd(c.tsv, q.tq, 1) DESC, c.page_index, c.ord LIMIT 5",
                    (q, ids))
        hits = [SearchHit(source_id=r["source_id"], source_label=r["label"], page_number=r["page_index"] + 1,
                          printed_number=r["printed_number"], text=r["text"]) for r in cur.fetchall()]
    return SearchResult(query=q, searched_sources=len(ids), hits=hits)


@dataclass(frozen=True)
class Excerpt:
    chunk_id: UUID
    source_id: UUID
    label: str
    page_index: int
    printed_number: int | None
    text: str


def retrieve(cur: psycopg.Cursor, source_ids: list[UUID], terms: list[str], *, limit: int = 3,
             min_terms: int = 2) -> list[Excerpt]:
    """Estratti pertinenti a un passaggio: conta quanti termini curati del passaggio compaiono nell'estratto.
    Sotto la soglia nessun estratto, quindi nessuna chiamata al modello (RF15)."""
    if not source_ids or not terms:
        return []
    need = min(min_terms, len(terms))
    matches = " + ".join(["(c.tsv @@ plainto_tsquery('italian', %s))::int"] * len(terms))
    cur.execute(
        "SELECT * FROM (SELECT c.id, c.source_id, c.page_index, c.text, p.printed_number, "  # noqa: S608
        f"coalesce(s.label, cat.label) AS label, {matches} AS n "
        "FROM search.chunk c JOIN ingest.source s ON s.id = c.source_id "
        "LEFT JOIN lab.synthetic_catalog cat ON cat.id = s.catalog_id "
        "JOIN ingest.source_page p ON p.source_id = c.source_id AND p.page_index = c.page_index "
        "WHERE c.source_id = ANY(%s) AND s.status = 'READY') x WHERE x.n >= %s "
        "ORDER BY x.n DESC, x.page_index, x.id LIMIT %s",
        (*terms, source_ids, need, limit))
    rows = cur.fetchall()
    return [Excerpt(r["id"], r["source_id"], r["label"], r["page_index"], r["printed_number"], r["text"])
            for r in rows]


# --- cancellazione (B19, RF11) --------------------------------------------------------


def _ids(cur: psycopg.Cursor, sql: str, params: tuple) -> list:
    cur.execute(sql, params)
    return [next(iter(r.values())) for r in cur.fetchall()]


def delete(cur: psycopg.Cursor, household_id: UUID, source_id: UUID, *, dry_run: bool,
           recompute) -> DeletionImpact:
    row = _row(cur, source_id, lock=True, live_only=False)
    label = row["label"]
    pages = _ids(cur, "SELECT page_index FROM ingest.source_page WHERE source_id = %s", (source_id,))
    excerpts = _ids(cur, "SELECT id FROM search.chunk WHERE source_id = %s", (source_id,))
    jobs = _ids(cur, "SELECT id FROM ingest.import_job WHERE source_id = %s FOR UPDATE", (source_id,))
    active_jobs = _ids(cur, "SELECT id FROM ingest.import_job WHERE source_id = %s AND status IN "
                            "('QUEUED', 'RUNNING')", (source_id,))
    drafts = _ids(cur, "SELECT id FROM ingest.draft WHERE source_id = %s AND status <> 'CONFIRMED' FOR UPDATE",
                  (source_id,))
    confirmed = _ids(cur, "SELECT id FROM ingest.draft WHERE source_id = %s AND status = 'CONFIRMED' FOR UPDATE",
                     (source_id,))
    commitments = _ids(cur, "SELECT id FROM app.commitment WHERE source_id = %s OR draft_id = ANY(%s)",
                       (source_id, confirmed))
    hints = _ids(cur, "SELECT request_id FROM app.help_event WHERE %s = ANY(source_ids)", (source_id,))
    cur.execute("SELECT session_id, id FROM app.note WHERE %s = ANY(source_ids)", (source_id,))
    notes = [(r["session_id"], r["id"]) for r in cur.fetchall()]
    # Note derivate già eliminate dalla vista ma ancora negli eventi (riscritte o tolte): si cercano negli eventi.
    cur.execute("SELECT DISTINCT session_id, (payload->>'noteId')::uuid AS id FROM app.session_event "
                "WHERE type = 'NOTE_SAVED' AND payload->'sourceIds' ? %s", (str(source_id),))
    notes = sorted(set(notes) | {(r["session_id"], r["id"]) for r in cur.fetchall()})
    note_items = [f"note:{n}" for _, n in notes]
    summaries = _ids(cur, "SELECT id FROM app.summary WHERE selected_ids && %s::text[]", (note_items,))
    sessions = _ids(cur, "SELECT session_id FROM app.session_source WHERE source_id = %s", (source_id,))
    formulas = _ids(cur, "SELECT id FROM app.formulary_entry WHERE source_id = %s", (source_id,))
    impact = DeletionImpact(source_id=source_id, label=label, pages=len(pages), excerpts=len(excerpts),
                            drafts_removed=len(drafts), commitments_kept=len(commitments),
                            imports_cancelled=len(active_jobs), hints_removed=len(hints), notes_removed=len(notes),
                            summaries_removed=len(summaries), sessions_unlinked=len(sessions),
                            formulary_entries_removed=len(formulas),
                            oral_quotes_removed=oral_material.forget_source(cur, source_id, dry_run=True))
    if dry_run:
        return impact

    # Job in corso: annullati qui, sotto lock. Un complete tardivo trova CANCELLED e non crea bozze (T08 b).
    cur.execute("UPDATE ingest.import_job SET status = 'CANCELLED', error_code = 'SOURCE_DELETED', updated_at = now(), "
                "finished_at = now() WHERE id = ANY(%s)", (active_jobs,))
    cur.execute("UPDATE ingest.job_attempt SET outcome = 'CANCELLED', finished_at = now() "
                "WHERE job_id = ANY(%s) AND outcome = 'RUNNING'", (active_jobs,))
    # Risposte memorizzate per l'idempotenza che contengono dati della fonte (bozze, evidenze, indizi).
    refs = [str(x) for x in (source_id, *jobs, *drafts, *confirmed, *hints, *summaries, *(n for _, n in notes))]
    cur.execute("DELETE FROM ingest.idempotency WHERE response IS NOT NULL AND EXISTS "
                "(SELECT 1 FROM unnest(%s::text[]) r WHERE response::text LIKE '%%' || r || '%%')", (refs,))
    cur.execute("DELETE FROM ingest.draft_change WHERE draft_id = ANY(%s)", (drafts,))
    cur.execute("DELETE FROM ingest.draft WHERE id = ANY(%s)", (drafts,))
    # Bozze confermate: restano come base dell'impegno, senza evidenze né legame con la fonte.
    cur.execute("UPDATE ingest.draft SET source_id = NULL, sources = '{}'::jsonb, updated_at = now() "
                "WHERE id = ANY(%s)", (confirmed,))
    cur.execute("UPDATE app.commitment SET source_id = NULL, source_deleted_at = now(), updated_at = now() "
                "WHERE id = ANY(%s)", (commitments,))
    cur.execute("DELETE FROM app.help_event WHERE request_id = ANY(%s)", (hints,))
    # B20: le voci del formulario citano la fonte (formula, frase, pagina): spariscono con lei.
    cur.execute("DELETE FROM app.formulary_entry WHERE id = ANY(%s)", (formulas,))
    touched = sorted({s for s, _ in notes})
    for session_id in touched:
        ids = [str(n) for s, n in notes if s == session_id]
        cur.execute("DELETE FROM app.session_event WHERE session_id = %s AND type IN ('NOTE_SAVED', 'NOTE_DELETED') "
                    "AND payload->>'noteId' = ANY(%s)", (session_id, ids))
    cur.execute("DELETE FROM app.summary WHERE id = ANY(%s)", (summaries,))
    cur.execute("DELETE FROM app.session_source WHERE source_id = %s", (source_id,))
    oral_material.forget_source(cur, source_id, dry_run=False)
    cur.execute("DELETE FROM search.chunk WHERE source_id = %s", (source_id,))
    cur.execute("DELETE FROM ingest.source_page WHERE source_id = %s", (source_id,))
    for session_id in sorted(set(touched) | set(sessions) | set(_ids(
            cur, "SELECT DISTINCT session_id FROM app.help_event WHERE request_id = ANY(%s)", (hints,)))):
        recompute(cur, household_id, session_id, bump=True)
    blob = "PRESENT" if row["blob_state"] == "PRESENT" else row["blob_state"]
    cur.execute("UPDATE ingest.source SET status = 'DELETED', deleted_at = now(), label = NULL, reject_code = NULL, "
                "upload_expires_at = NULL, blob_state = %s WHERE id = %s", (blob, source_id))
    log.info("fonte eliminata: %d pagine, %d estratti, %d bozze, %d indizi, %d note", len(pages), len(excerpts),
             len(drafts), len(hints), len(notes))
    return impact


def drop_blob(db: Database, blobs: BlobStore, household_id: UUID, source_id: UUID) -> bool:
    """Dopo il commit: elimina l'oggetto e lo registra. Se fallisce, lo sweeper riprova."""
    try:
        blobs.delete(household_id, source_id)
        if blobs.exists(household_id, source_id):
            return False
    except OSError:
        log.warning("eliminazione dell'oggetto non riuscita: ci riproverà lo sweeper")
        return False
    with db.job_tx(household_id) as cur:
        cur.execute("UPDATE ingest.source SET blob_state = 'GONE' WHERE id = %s AND status IN ('DELETED', 'REJECTED')",
                    (source_id,))
    return True


# --- sweeper (§3.5) -------------------------------------------------------------------


def sweep(db: Database, settings: Settings, blobs: BlobStore, recompute=None) -> dict[str, int]:
    out = {"pendingExpired": 0, "blobsRemoved": 0, "jobsCancelled": 0, "orphansRemoved": 0, "retentionExpired": 0}
    with db.tx() as cur:
        cur.execute("SELECT household_id, source_id, reason FROM ingest.sweep_candidates(%s)",
                    (settings.pending_upload_age_s,))
        candidates = cur.fetchall()
    for c in candidates:
        hh, sid = c["household_id"], c["source_id"]
        if c["reason"] == "PENDING_EXPIRED":
            blobs.delete(hh, sid)
            with db.job_tx(hh) as cur:
                cur.execute("UPDATE ingest.source SET status = 'REJECTED', reject_code = 'UPLOAD_EXPIRED', "
                            "blob_state = 'GONE', upload_expires_at = NULL WHERE id = %s AND status = 'PENDING_UPLOAD'",
                            (sid,))
                out["pendingExpired"] += cur.rowcount
        elif c["reason"] == "BLOB_LEFT":
            out["blobsRemoved"] += drop_blob(db, blobs, hh, sid)
        elif c["reason"] == "RETENTION_EXPIRED":
            # Fase 7b: documento vero scaduto. Stessa cancellazione completa del pulsante «Elimina» (B19).
            if recompute is None:
                continue
            with db.job_tx(hh) as cur:
                cur.execute("SELECT 1 FROM ingest.source WHERE id = %s AND status = 'READY' AND expires_at <= now() "
                            "FOR NO KEY UPDATE", (sid,))
                if cur.fetchone() is None:
                    continue
                delete(cur, hh, sid, dry_run=False, recompute=recompute)
            drop_blob(db, blobs, hh, sid)
            out["retentionExpired"] += 1
        else:
            with db.job_tx(hh) as cur:
                cur.execute("UPDATE ingest.import_job SET status = 'CANCELLED', error_code = 'SOURCE_DELETED', "
                            "updated_at = now(), finished_at = now() WHERE source_id = %s "
                            "AND status IN ('QUEUED', 'RUNNING')", (sid,))
                out["jobsCancelled"] += cur.rowcount
    for hh, sid in list(blobs.objects()):
        with db.tx() as cur:
            cur.execute("SELECT ingest.blob_is_live(%s, %s) AS live", (hh, sid))
            live = cur.fetchone()["live"]
        if not live:
            blobs.delete(hh, sid)
            out["orphansRemoved"] += 1
    if any(out.values()):
        log.info("sweeper: %s", ", ".join(f"{k}={v}" for k, v in out.items()))
    return out

