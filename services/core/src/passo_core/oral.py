"""«Ripeti con Passo» (CR-004 O1): prove, turni, segmenti di testo, permessi e revisioni.

Ogni scrittura blocca prima la riga della prova: le richieste e i risultati della trascrizione si mettono in fila.
Gli ID arrivano dal client e rendono ripetibile ogni invio; le risposte non si salvano in ingest.idempotency, perché
contengono testi dello studente. L'audio qui non arriva mai: solo la sua impronta.
"""

from __future__ import annotations

from uuid import UUID, uuid4

import psycopg
from psycopg.types.json import Jsonb

from passo_contracts.api import (
    OralConfig,
    OralHintPut,
    OralHintRequest,
    OralMode,
    OralNext,
    OralSessionCreate,
    OralSessionView,
    OralTextPut,
    OralTurnCreate,
    OralTurnView,
)
from passo_contracts.errors import ErrorCode
from passo_contracts.speech import MAX_AUDIO_BYTES, MAX_SEGMENT_SECONDS, SpeechMode, SpeechResult

from . import (
    oral_ask,
    oral_evidence,
    oral_hint,
    oral_key,
    oral_map,
    oral_material,
    oral_memory,
    oral_review,
    profiles,
)
from .db import Database, HouseholdContext, resolve_membership
from .domain import oral as rules
from .errors import ApiError
from .oral_stt import Job
from .oral_stt_remote import PROVIDERS
from .settings import Settings

RETENTION_HOURS = 24
KEEP_DAYS = 30
MAX_TURNS = 50
MAX_SEGMENTS = 100
MANUAL_ORD = 1000
ACTIVE = f"now() + interval '{RETENTION_HOURS} hours'"
# Le colonne per nome: le migrazioni successive ne aggiungono, e il codice deve andare anche senza.
SESSION_COLUMNS = ("id, profile_id, subject, topic, mode, state, plan_id, block_seq, block_label, active_seconds, "
                   "revision, created_at, expires_at, keep_until")
TURN_COLUMNS = "id, session_id, ord, role, state, revision, confirmed_revision, corrects_turn_id, expected_segments"
SEGMENT_COLUMNS = ("id, ord, started_ms, duration_ms, sha256, state, error_code, text, uncertain, pieces, unresolved, "
                   "edited")


def ready(cur: psycopg.Cursor) -> bool:
    """Il codice può arrivare in produzione prima della 0019: senza, la funzione resta spenta."""
    cur.execute("SELECT to_regclass('app.oral_session') IS NOT NULL AND to_regclass('app.oral_turn') IS NOT NULL "
                "AND to_regclass('app.oral_segment') IS NOT NULL AS ready")
    row = cur.fetchone()
    return row is not None and bool(row["ready"])


def config(settings: Settings, engine: SpeechMode | None, synthetic: bool, materials: bool = False,
           compare: bool = False, review: bool = False, ask: bool = False, map_tool: bool = False,
           memory: bool = False, family: oral_key.Family | None = None,
           remote_settings: bool = False) -> OralConfig:
    blocked = not synthetic and not settings.oral_real_voice
    # La scelta della famiglia ha la precedenza sul motore locale; con una chiave illeggibile la voce non parte.
    if blocked:
        stt, destination = "OFF", None
    elif family is not None:
        stt = SpeechMode.REMOTE.value if family.usable else "OFF"
        destination = PROVIDERS[family.provider].label if family.usable else None
    else:
        stt = "OFF" if engine is None else engine.value
        destination = None if engine is None else settings.stt_label
    modes = [OralMode.LISTEN, *([OralMode.COACH, OralMode.ASK] if ask else [])]
    return OralConfig(stt=stt, destination=destination, real_voice_blocked=blocked, remote_settings=remote_settings,
                      modes=modes, max_segment_seconds=MAX_SEGMENT_SECONDS,
                      max_segment_bytes=MAX_AUDIO_BYTES, retention_hours=RETENTION_HOURS, keep_days=KEEP_DAYS,
                      materials=materials, compare=compare, review=review, map_tool=map_tool and ask,
                      memory=memory and ask)


# --- lettura ---------------------------------------------------------------------------------------------------------


def _session(cur: psycopg.Cursor, session_id: UUID, *, lock: bool = True) -> dict:
    """La riga della prova della famiglia corrente. 404 se non c'è; 410 se scartata o scaduta."""
    cur.execute(f"SELECT {SESSION_COLUMNS}, (state = 'OPEN' AND expires_at <= now()) AS due, "  # noqa: S608
                "(keep_until <= now()) AS text_due FROM app.oral_session WHERE id = %s"
                + (" FOR UPDATE" if lock else ""), (session_id,))
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    if row["state"] == "DISCARDED":
        raise ApiError(410, ErrorCode.ORAL_DISCARDED, "Questa prova è stata eliminata")
    if row["state"] == "EXPIRED" or row["due"]:
        raise ApiError(410, ErrorCode.ORAL_EXPIRED, "Questa prova è scaduta")
    return row


def _open(cur: psycopg.Cursor, session_id: UUID) -> dict:
    row = _session(cur, session_id)
    if row["state"] != "OPEN":
        raise ApiError(409, ErrorCode.SESSION_COMPLETED, "Questa prova è già conclusa")
    return row


def _turn(cur: psycopg.Cursor, turn_id: UUID, *, tutor: bool = False) -> dict:
    """Il turno di una prova aperta, con la prova bloccata. Le domande del tutor non si scrivono né si confermano."""
    cur.execute("SELECT session_id FROM app.oral_turn WHERE id = %s", (turn_id,))
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    _open(cur, row["session_id"])
    cur.execute(f"SELECT {TURN_COLUMNS} FROM app.oral_turn WHERE id = %s", (turn_id,))  # noqa: S608
    turn = cur.fetchone()
    if turn is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    if turn["role"] == "TUTOR" and not tutor:
        raise ApiError(409, ErrorCode.ORAL_QUESTION, "Questa è una domanda, non una tua risposta")
    return turn


def _segments(cur: psycopg.Cursor, settings: Settings, turn_id: UUID) -> list[dict]:
    cur.execute(f"SELECT {SEGMENT_COLUMNS}, extract(epoch FROM now() - attempt_at)::float AS age "  # noqa: S608
                "FROM app.oral_segment WHERE turn_id = %s ORDER BY ord", (turn_id,))
    out = cur.fetchall()
    for s in out:
        state = rules.effective_state(s["state"], s["age"], settings.oral_stt_limit_s)
        if state != s["state"]:
            s["error_code"] = ErrorCode.STT_TIMEOUT.value
        s["state"] = state
    return out


def view(cur: psycopg.Cursor, settings: Settings, session_id: UUID) -> OralSessionView:
    s = _session(cur, session_id, lock=False)
    kept = s["state"] == "COMPLETED" and s["keep_until"] is not None and not s["text_due"]
    turns = []
    if s["state"] == "OPEN" or kept:
        cur.execute(f"SELECT {TURN_COLUMNS} FROM app.oral_turn WHERE session_id = %s ORDER BY ord", (session_id,))  # noqa: S608
        rows_ = cur.fetchall()
        points: dict = {}
        if oral_evidence.ready(cur):
            cur.execute("SELECT id, concept_id, question->>'text' AS question FROM app.oral_turn "
                        "WHERE session_id = %s", (session_id,))
            points = {r["id"]: r for r in cur.fetchall()}
        asking = oral_hint.turns(cur, session_id) if oral_hint.ready(cur) else {}
        for t in rows_:
            segments = [{
                "id": g["id"], "ord": g["ord"], "startedMs": g["started_ms"], "durationMs": g["duration_ms"],
                "state": g["state"], "errorCode": g["error_code"], "text": g["text"], "uncertain": g["uncertain"],
                "unresolved": g["unresolved"], "edited": g["edited"], "pieces": g["pieces"]}
                for g in _segments(cur, settings, t["id"])]
            turns.append(OralTurnView.model_validate({
                "id": t["id"], "ord": t["ord"], "role": t["role"], "state": t["state"], "revision": t["revision"],
                "confirmedRevision": t["confirmed_revision"], "correctsTurnId": t["corrects_turn_id"],
                "conceptId": points[t["id"]]["concept_id"] if points else None,
                "question": points[t["id"]]["question"] if points else None,
                "questionTurnId": asking[str(t["id"])]["question_turn_id"] if asking else None,
                "skipped": asking[str(t["id"])]["skipped"] if asking else False,
                "segments": segments}))
    extra = oral_material.view_fields(cur, session_id) if oral_material.ready(cur) else {}
    if oral_material.ready(cur):
        extra["map_links"] = oral_map.links(cur, session_id)
    extra["tools"] = oral_hint.tools(cur, session_id)
    if oral_evidence.ready(cur):
        extra["comparison"] = oral_evidence.view(cur, session_id, extra["grid"]["state"])
    if oral_review.ready(cur):
        if extra["comparison"]:
            flags = oral_review.contests(cur, session_id)
            for r in extra["comparison"]["results"]:
                r["contested"], r["contestNote"] = flags.get(r["id"], (False, None))
            extra["review"] = oral_review.view(cur, session_id)
        if oral_ask.ready(cur):
            extra |= oral_ask.view_fields(cur, session_id, s["state"] == "OPEN")
            if extra["comparison"]:
                grid_revision = oral_material.meta(cur, session_id)["grid_revision"]
                helps = oral_hint.by_evidence(cur, session_id,
                                              oral_evidence.current(cur, session_id, grid_revision))
                for r in extra["comparison"]["results"]:
                    r["autonomy"] = helps.get(r["id"]) if r["studentQuotes"] else None
            if s["state"] == "OPEN" and extra["comparison"] and oral_memory.ready(cur):
                extra["memory_notes"] = oral_memory.notes(cur, session_id)
            if extra.get("review") and s["state"] == "OPEN":
                extra["review"]["next"] = oral_ask.following(cur, session_id)
        if s["state"] == "COMPLETED":
            extra["outcomes"] = oral_review.outcomes(cur, session_id)
            extra["evidenceKept"] = bool(extra["comparison"])
    return OralSessionView(
        **extra,
        id=s["id"], profile_id=s["profile_id"], subject=s["subject"], topic=s["topic"], mode=s["mode"],
        state=s["state"], plan_id=s["plan_id"], block_seq=s["block_seq"], block_label=s["block_label"],
        active_seconds=s["active_seconds"], revision=s["revision"], created_at=s["created_at"],
        expires_at=s["expires_at"], keep_until=s["keep_until"] if kept else None, text_kept=kept, turns=turns)


def list_for(cur: psycopg.Cursor, settings: Settings, profile_id: UUID, open_only: bool) -> list[OralSessionView]:
    profiles.get(cur, profile_id)  # 404 per un profilo di un'altra famiglia
    cur.execute("SELECT id FROM app.oral_session WHERE profile_id = %s AND ((state = 'OPEN' AND expires_at > now()) "
                "OR (state = 'COMPLETED' AND NOT %s)) ORDER BY created_at DESC LIMIT 50", (profile_id, open_only))
    return [view(cur, settings, r["id"]) for r in cur.fetchall()]


# --- pulizia ----------------------------------------------------------------------------------------------------------


def _drop_content(cur: psycopg.Cursor, session_id: UUID) -> None:
    oral_evidence.drop_session(cur, session_id)  # le prove citano il testo
    cur.execute("DELETE FROM app.oral_turn WHERE session_id = %s", (session_id,))  # i segmenti seguono (cascade)
    if oral_material.ready(cur):
        oral_material.drop_texts(cur, session_id)


def _tombstone(cur: psycopg.Cursor, session_id: UUID, state: str) -> None:
    _drop_content(cur, session_id)
    if oral_material.ready(cur):
        oral_material.drop_all(cur, session_id)
    oral_review.drop(cur, session_id)
    oral_memory.forget(cur, session_id)
    cur.execute("UPDATE app.oral_session SET state = %s, subject = '', topic = NULL, plan_id = NULL, "
                "block_seq = NULL, block_label = NULL, active_seconds = 0, keep_until = NULL, "
                "revision = revision + 1, expires_at = now() WHERE id = %s", (state, session_id))


def expire(cur: psycopg.Cursor, session_id: UUID) -> bool:
    """Toglie ciò che è oltre il termine: la prova aperta dopo 24 ore, il testo conservato dopo 30 giorni."""
    cur.execute("SELECT state, (state = 'OPEN' AND expires_at <= now()) AS due, (keep_until <= now()) AS text_due "
                "FROM app.oral_session WHERE id = %s FOR UPDATE", (session_id,))
    row = cur.fetchone()
    if row is None:
        return False
    if row["due"]:
        _tombstone(cur, session_id, "EXPIRED")
        return True
    if row["state"] == "COMPLETED" and row["text_due"]:
        _drop_content(cur, session_id)
        cur.execute("UPDATE app.oral_session SET keep_until = NULL, revision = revision + 1 WHERE id = %s",
                    (session_id,))
        return True
    return False


def sweep(db: Database) -> int:
    with db.tx() as cur:
        if not ready(cur):
            return 0
        cur.execute("SELECT household_id, session_id FROM app.oral_expired()")
        due = cur.fetchall()
    n = 0
    for d in due:
        with db.job_tx(d["household_id"]) as cur:
            n += expire(cur, d["session_id"])
    return n


# --- prova e turni ----------------------------------------------------------------------------------------------------


def _block_label(cur: psycopg.Cursor, body: OralSessionCreate) -> str | None:
    """Il blocco deve essere di questo profilo e della stessa materia. Il piano non cambia."""
    if body.plan_id is None:
        return None
    cur.execute("SELECT b.label, c.subject, c.title FROM app.plan p "
                "JOIN app.plan_block b ON b.plan_id = p.id "
                "LEFT JOIN app.commitment c ON c.id = b.commitment_id "
                "WHERE p.id = %s AND p.profile_id = %s AND b.seq = %s", (body.plan_id, body.profile_id, body.block_seq))
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    if row["subject"] is None or row["subject"].strip().casefold() != body.subject.strip().casefold():
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Il blocco del piano non è di questa materia")
    return row["label"] or row["title"]


def create(cur: psycopg.Cursor, settings: Settings, household_id: UUID,
           body: OralSessionCreate) -> tuple[int, OralSessionView]:
    profiles.get(cur, body.profile_id)
    if body.mode is OralMode.QUICK:  # nasce solo da /v1/oral/quick
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Il ripasso veloce si avvia dai punti da rivedere")
    if body.mode is not OralMode.LISTEN and not oral_ask.ready(cur):
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Questa modalità non è ancora disponibile")
    wanted = (body.profile_id, body.subject, body.topic, body.mode.value, body.plan_id, body.block_seq)
    cur.execute("SELECT 1 FROM app.oral_session WHERE id = %s", (body.id,))
    if cur.fetchone() is None:
        label = _block_label(cur, body)
        cur.execute("INSERT INTO app.oral_session (id, household_id, profile_id, subject, topic, mode, plan_id, "  # noqa: S608
                    "block_seq, block_label, expires_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, "
                    f"{ACTIVE}) ON CONFLICT (id) DO NOTHING", (body.id, household_id, *wanted, label))
        if cur.rowcount:
            return 201, view(cur, settings, body.id)
    s = _session(cur, body.id)  # ID di un'altra famiglia: 404, senza dire altro
    if (s["profile_id"], s["subject"], s["topic"], s["mode"], s["plan_id"], s["block_seq"]) != wanted:
        raise ApiError(409, ErrorCode.IDEMPOTENCY_KEY_REUSED, "ID già usato per un'altra prova")
    return 200, view(cur, settings, body.id)


def _touch(cur: psycopg.Cursor, session_id: UUID) -> None:
    cur.execute(f"UPDATE app.oral_session SET revision = revision + 1, expires_at = {ACTIVE} "  # noqa: S608
                "WHERE id = %s AND state = 'OPEN'", (session_id,))


def add_turn(cur: psycopg.Cursor, settings: Settings, household_id: UUID, session_id: UUID,
             body: OralTurnCreate) -> OralSessionView:
    _open(cur, session_id)
    cur.execute("SELECT session_id, corrects_turn_id FROM app.oral_turn WHERE id = %s", (body.id,))
    old = cur.fetchone()
    if old:
        if (old["session_id"], old["corrects_turn_id"]) != (session_id, body.corrects_turn_id):
            raise ApiError(409, ErrorCode.IDEMPOTENCY_KEY_REUSED, "ID già usato per un altro turno")
        if body.question_turn_id is not None and oral_hint.ready(cur):
            cur.execute("SELECT question_turn_id FROM app.oral_turn WHERE id = %s", (body.id,))
            if cur.fetchone()["question_turn_id"] != body.question_turn_id:
                raise ApiError(409, ErrorCode.IDEMPOTENCY_KEY_REUSED, "ID già usato per un altro turno")
        if body.concept_id is not None:
            cur.execute("SELECT concept_id FROM app.oral_turn WHERE id = %s", (body.id,))
            if cur.fetchone()["concept_id"] != body.concept_id:
                raise ApiError(409, ErrorCode.IDEMPOTENCY_KEY_REUSED, "ID già usato per un altro turno")
        return view(cur, settings, session_id)
    point, concept_id = None, body.concept_id
    if body.question_turn_id is not None:  # risposta a una domanda: punto e domanda vengono da lì
        concept_id, point = oral_ask.answer_to(cur, session_id, body.question_turn_id)
        if body.concept_id not in (None, concept_id):
            raise ApiError(409, ErrorCode.ORAL_QUESTION, "La risposta è di un'altra domanda")
    elif body.concept_id is not None:
        oral_review.require(cur)  # prima della 0022 non si ripete un punto
        point = oral_review.turn_question(cur, session_id, body.concept_id)
    cur.execute("SELECT count(*) FILTER (WHERE role = 'STUDENT') AS n, coalesce(max(ord), 0) AS last, "
                "bool_or(state = 'OPEN') AS open "
                "FROM app.oral_turn WHERE session_id = %s", (session_id,))
    row = cur.fetchone()
    if row["open"]:
        raise ApiError(409, ErrorCode.ORAL_TURN_OPEN, "C'è già un turno aperto")
    if row["n"] >= MAX_TURNS:
        raise ApiError(409, ErrorCode.ORAL_LIMIT, "Troppi turni in questa prova")
    if body.corrects_turn_id:
        cur.execute("SELECT 1 FROM app.oral_turn WHERE id = %s AND session_id = %s AND role = 'STUDENT'",
                    (body.corrects_turn_id, session_id))
        if cur.fetchone() is None:
            raise ApiError(404, ErrorCode.NOT_FOUND)
    cur.execute("INSERT INTO app.oral_turn (id, household_id, session_id, ord, corrects_turn_id) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (id) DO NOTHING",
                (body.id, household_id, session_id, row["last"] + 1, body.corrects_turn_id))
    if not cur.rowcount:  # ID di un'altra famiglia
        raise ApiError(404, ErrorCode.NOT_FOUND)
    if concept_id is not None:
        cur.execute("UPDATE app.oral_turn SET concept_id = %s, question = %s WHERE id = %s",
                    (concept_id, Jsonb(point) if point else None, body.id))
    if body.question_turn_id is not None:
        cur.execute("UPDATE app.oral_turn SET question_turn_id = %s WHERE id = %s", (body.question_turn_id, body.id))
    _touch(cur, session_id)
    return view(cur, settings, session_id)


def _changed(cur: psycopg.Cursor, turn: dict) -> None:
    """Il contenuto del turno è cambiato: nuova revisione, e un testo confermato torna da confermare."""
    cur.execute("UPDATE app.oral_turn SET revision = revision + 1, state = %s, confirmed_revision = NULL "
                "WHERE id = %s", (rules.turn_after_change(turn["state"]), turn["id"]))
    oral_evidence.drop_turn(cur, turn["session_id"], turn["id"])
    _touch(cur, turn["session_id"])


def remove_point_turn(cur: psycopg.Cursor, settings: Settings, turn_id: UUID) -> OralSessionView:
    """«Scarta» la risposta a una domanda: se ne va solo quel turno, con ciò che aveva prodotto."""
    oral_review.require(cur)
    t = _turn(cur, turn_id)
    cur.execute("SELECT concept_id FROM app.oral_turn WHERE id = %s", (turn_id,))
    if cur.fetchone()["concept_id"] is None:
        raise ApiError(409, ErrorCode.ORAL_COMPARE, "La risposta principale si scarta con tutta la prova")
    oral_evidence.drop_turn(cur, t["session_id"], turn_id)
    if oral_hint.ready(cur):  # scartare la risposta a una domanda è come saltarla
        cur.execute("UPDATE app.oral_turn SET skipped = true WHERE id = "
                    "(SELECT question_turn_id FROM app.oral_turn WHERE id = %s)", (turn_id,))
    cur.execute("DELETE FROM app.oral_turn WHERE id = %s", (turn_id,))  # i segmenti seguono (cascade)
    _touch(cur, t["session_id"])
    return view(cur, settings, t["session_id"])


def use_map(cur: psycopg.Cursor, settings: Settings, session_id: UUID) -> OralSessionView:
    """CR-004 O7: la mappa come strumento consentito, prima di iniziare."""
    _open(cur, session_id)
    if oral_map.use(cur, session_id):
        _touch(cur, session_id)
    return view(cur, settings, session_id)


# --- domande e indizi (CR-004 O5) -------------------------------------------------------------------------------------


def next_question(cur: psycopg.Cursor, settings: Settings, session_id: UUID, body: OralNext) -> OralSessionView:
    _open(cur, session_id)
    if oral_ask.next_question(cur, session_id, body):
        _touch(cur, session_id)
    return view(cur, settings, session_id)


def skip_question(cur: psycopg.Cursor, settings: Settings, turn_id: UUID) -> OralSessionView:
    t = _turn(cur, turn_id, tutor=True)
    if oral_ask.skip(cur, t["session_id"], turn_id):
        _touch(cur, t["session_id"])
    return view(cur, settings, t["session_id"])


def request_hint(cur: psycopg.Cursor, settings: Settings, turn_id: UUID, body: OralHintRequest) -> OralSessionView:
    t = _turn(cur, turn_id, tutor=True)
    if oral_ask.request_hint(cur, t["session_id"], turn_id, body):
        _touch(cur, t["session_id"])
    return view(cur, settings, t["session_id"])


def put_hint(cur: psycopg.Cursor, settings: Settings, turn_id: UUID, hint_id: UUID,
             body: OralHintPut) -> OralSessionView:
    t = _turn(cur, turn_id, tutor=True)
    if oral_ask.put_hint(cur, t["session_id"], turn_id, hint_id, body):
        _touch(cur, t["session_id"])
    return view(cur, settings, t["session_id"])


def close_turn(cur: psycopg.Cursor, settings: Settings, turn_id: UUID, segments: int) -> OralSessionView:
    """«Ho finito»: l'unico modo di concludere un turno."""
    t = _turn(cur, turn_id)
    if t["state"] == rules.OPEN:
        cur.execute("UPDATE app.oral_turn SET state = 'CLOSED', expected_segments = %s WHERE id = %s",
                    (segments, turn_id))
        _touch(cur, t["session_id"])
    return view(cur, settings, t["session_id"])


def check_turn(cur: psycopg.Cursor, turn_id: UUID) -> None:
    """Prima di leggere l'audio: il turno è di questa famiglia e la prova è aperta."""
    _turn(cur, turn_id)


def start_segment(cur: psycopg.Cursor, settings: Settings, ctx: HouseholdContext, turn_id: UUID, segment_id: UUID, *,
                  ord_: int, started_ms: int, duration_ms: int, mime: str, sha256: str, engine: SpeechMode | None,
                  reserve, family: oral_key.Family | None = None) -> tuple[UUID, UUID | None]:
    """Registra il segmento. Ritorna (prova, token del nuovo tentativo); token None se non serve lavoro nuovo."""
    t = _turn(cur, turn_id)
    sid = t["session_id"]
    old = next((g for g in _segments(cur, settings, turn_id) if g["id"] == segment_id), None)
    if old is None:
        cur.execute("SELECT 1 FROM app.oral_segment WHERE id = %s OR (turn_id = %s AND ord = %s)",
                    (segment_id, turn_id, ord_))
        if cur.fetchone():
            raise ApiError(409, ErrorCode.ORAL_SEGMENT_CONFLICT, "Questo segmento è diverso da quello già inviato")
        cur.execute("SELECT count(*) AS n FROM app.oral_segment WHERE turn_id = %s", (turn_id,))
        if cur.fetchone()["n"] >= MAX_SEGMENTS:
            raise ApiError(409, ErrorCode.ORAL_LIMIT, "Troppi segmenti in questo turno")
    elif (old["sha256"], old["ord"]) != (sha256, ord_):
        raise ApiError(409, ErrorCode.ORAL_SEGMENT_CONFLICT, "Questo segmento è diverso da quello già inviato")
    elif old["state"] != rules.FAILED:
        return sid, None  # in lavorazione o già scritto: nessun secondo lavoro
    if config(settings, engine, ctx.synthetic, family=family).stt == "OFF":
        raise ApiError(503, ErrorCode.STT_UNAVAILABLE, "La trascrizione non è disponibile: puoi scrivere il testo")
    if not reserve():
        raise ApiError(503, ErrorCode.ORAL_BUSY, "Sto trascrivendo altre parti: riprova tra poco")
    token = uuid4()
    if old is None:
        cur.execute("INSERT INTO app.oral_segment (id, household_id, turn_id, ord, started_ms, duration_ms, mime, "
                    "sha256, state, attempt_token, attempt_at) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, 'RUNNING', "
                    "%s, now()) ON CONFLICT (id) DO NOTHING",
                    (segment_id, ctx.household_id, turn_id, ord_, started_ms, duration_ms, mime, sha256, token))
        if not cur.rowcount:  # ID di un'altra famiglia
            raise ApiError(404, ErrorCode.NOT_FOUND)
    else:
        cur.execute("UPDATE app.oral_segment SET state = 'RUNNING', error_code = NULL, attempt_token = %s, "
                    "attempt_at = now() WHERE id = %s", (token, segment_id))
    _changed(cur, t)
    return sid, token


def store_result(db: Database, settings: Settings, job: Job, result: SpeechResult | None,
                 error: ErrorCode | None) -> None:
    """Il risultato vale solo se tutto è ancora com'era: membership, prova aperta, stesso tentativo, entro il limite."""
    try:
        with db.tx() as cur:
            ctx = resolve_membership(cur, job.user_id)
    except ApiError:
        return  # accesso revocato: non si scrive nulla
    if ctx.household_id != job.household_id:
        return
    with db.job_tx(job.household_id) as cur:
        cur.execute("SELECT t.id, t.state, t.session_id FROM app.oral_segment g "
                    "JOIN app.oral_turn t ON t.id = g.turn_id WHERE g.id = %s", (job.segment_id,))
        turn = cur.fetchone()
        if turn is None:
            return
        try:
            _open(cur, turn["session_id"])
        except ApiError:
            return
        cur.execute("SELECT state FROM app.oral_turn WHERE id = %s", (turn["id"],))
        row = cur.fetchone()
        if row is None:
            return
        turn["state"] = row["state"]
        current = ("WHERE id = %s AND attempt_token = %s AND state = 'RUNNING' "
                   "AND attempt_at > now() - make_interval(secs => %s)")
        key = (job.segment_id, job.token, settings.oral_stt_limit_s)
        if result is None:
            assert error is not None
            cur.execute("UPDATE app.oral_segment SET state = 'FAILED', error_code = %s, attempt_token = NULL "  # noqa: S608
                        + current, (error.value, *key))
        else:
            j = rules.join([(p.start_ms, p.end_ms, p.text, [(u.from_, u.to) for u in p.uncertain])
                            for p in result.pieces])
            cur.execute("UPDATE app.oral_segment SET state = 'DONE', error_code = NULL, attempt_token = NULL, "  # noqa: S608
                        "text = %s, uncertain = %s, pieces = %s " + current,
                        (j.text[:40000], Jsonb(j.uncertain), Jsonb(j.pieces), *key))
        if cur.rowcount:
            _changed(cur, turn)


def put_text(cur: psycopg.Cursor, settings: Settings, household_id: UUID, turn_id: UUID,
             body: OralTextPut) -> OralSessionView:
    t = _turn(cur, turn_id)
    rows = {g["id"]: g for g in _segments(cur, settings, turn_id)}
    edits = []
    for s in body.segments:
        g = rows.get(s.id)
        if g is None:
            raise ApiError(404, ErrorCode.NOT_FOUND)
        e = rules.edit(g["state"], g["text"], g["unresolved"], s.text, s.unresolved)
        if e:
            edits.append((g, e))
    manual = next((g for g in rows.values() if g["sha256"] is None), None)
    manual_changed = body.manual is not None and body.manual != (manual["text"] if manual else "")
    if not edits and not manual_changed:  # invio ripetuto: nulla da fare, anche con la revisione di prima
        return view(cur, settings, t["session_id"])
    if body.revision != t["revision"]:
        raise ApiError(412, ErrorCode.VERSION_MISMATCH, "Il testo è cambiato: rileggilo prima di salvare",
                       current_revision=t["revision"])
    for g, e in edits:
        taken = e.state == rules.MANUAL and g["state"] != rules.MANUAL
        cur.execute(
            "UPDATE app.oral_segment SET text = %s, state = %s, unresolved = %s, edited = edited OR %s, "
            "uncertain = CASE WHEN %s THEN '[]'::jsonb ELSE uncertain END, "
            "pieces = CASE WHEN %s THEN '[]'::jsonb ELSE pieces END, "
            "error_code = CASE WHEN %s THEN NULL ELSE error_code END, "
            "attempt_token = CASE WHEN %s THEN NULL ELSE attempt_token END WHERE id = %s",
            (e.text, e.state, e.unresolved, e.text_changed, e.text_changed, e.text_changed, taken, taken, g["id"]))
    if manual_changed:
        if not body.manual:
            cur.execute("DELETE FROM app.oral_segment WHERE id = %s", (manual["id"],))
        elif manual:
            cur.execute("UPDATE app.oral_segment SET text = %s WHERE id = %s", (body.manual, manual["id"]))
        else:
            cur.execute("INSERT INTO app.oral_segment (id, household_id, turn_id, ord, state, text) "
                        "VALUES (%s, %s, %s, %s, 'MANUAL', %s)",
                        (uuid4(), household_id, turn_id, MANUAL_ORD, body.manual))
    _changed(cur, t)
    return view(cur, settings, t["session_id"])


def confirm(cur: psycopg.Cursor, settings: Settings, turn_id: UUID, revision: int) -> OralSessionView:
    t = _turn(cur, turn_id)
    if revision != t["revision"]:
        raise ApiError(412, ErrorCode.VERSION_MISMATCH, "Il testo è cambiato: rileggilo prima di confermare",
                       current_revision=t["revision"])
    if t["state"] != rules.CONFIRMED:
        segments = [rules.Segment(g["state"], g["text"], g["unresolved"], g["sha256"] is not None)
                    for g in _segments(cur, settings, turn_id)]
        problem = rules.confirm_problem(t["state"], segments, t["expected_segments"])
        if problem:
            raise ApiError(409, ErrorCode.ORAL_NOT_CONFIRMABLE, problem)
        cur.execute("UPDATE app.oral_turn SET state = 'CONFIRMED', confirmed_revision = revision WHERE id = %s",
                    (turn_id,))
        _touch(cur, t["session_id"])
    return view(cur, settings, t["session_id"])


def active(cur: psycopg.Cursor, settings: Settings, session_id: UUID, seconds: int) -> OralSessionView:
    _open(cur, session_id)
    cur.execute(f"UPDATE app.oral_session SET active_seconds = greatest(active_seconds, %s), "  # noqa: S608
                f"expires_at = {ACTIVE} WHERE id = %s", (seconds, session_id))
    return view(cur, settings, session_id)


def finish(cur: psycopg.Cursor, settings: Settings, session_id: UUID, keep_text: bool,
           keep_results: list[str] | None = None) -> OralSessionView:
    s = _session(cur, session_id)
    if s["state"] == "OPEN":
        if keep_results and oral_review.ready(cur):  # prima che il testo (e le prove) se ne vadano
            cur.execute("SELECT household_id FROM app.oral_session WHERE id = %s", (session_id,))
            oral_review.keep(cur, cur.fetchone()["household_id"], session_id, keep_results)
            if oral_memory.ready(cur):
                oral_memory.remember(cur, session_id, keep_results)
        if keep_text:
            cur.execute("UPDATE app.oral_segment SET state = 'FAILED', error_code = 'STT_UNAVAILABLE', "
                        "attempt_token = NULL WHERE state IN ('PENDING', 'RUNNING') "
                        "AND turn_id IN (SELECT id FROM app.oral_turn WHERE session_id = %s)", (session_id,))
            cur.execute("UPDATE app.oral_turn SET state = 'CLOSED' WHERE session_id = %s AND state = 'OPEN'",
                        (session_id,))
        else:
            _drop_content(cur, session_id)
        cur.execute("UPDATE app.oral_session SET state = 'COMPLETED', revision = revision + 1, "
                    "keep_until = CASE WHEN %s THEN now() + make_interval(days => %s) END WHERE id = %s",
                    (keep_text, KEEP_DAYS, session_id))
        cur.execute("UPDATE app.oral_session SET expires_at = coalesce(keep_until, now()) WHERE id = %s",
                    (session_id,))
    elif not keep_text and s["keep_until"] is not None:  # ripensamento: il testo conservato si toglie subito
        _drop_content(cur, session_id)
        cur.execute("UPDATE app.oral_session SET keep_until = NULL, expires_at = now(), revision = revision + 1 "
                    "WHERE id = %s", (session_id,))
    return view(cur, settings, session_id)


def remove(cur: psycopg.Cursor, session_id: UUID, *, completed_too: bool) -> None:
    """Scarta (prova aperta) o elimina (anche conclusa). Ripeterlo non cambia nulla; i lavori in corso si perdono."""
    cur.execute("SELECT state FROM app.oral_session WHERE id = %s FOR UPDATE", (session_id,))
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    if row["state"] in ("DISCARDED", "EXPIRED"):
        return
    if row["state"] == "COMPLETED" and not completed_too:
        raise ApiError(409, ErrorCode.SESSION_COMPLETED, "Questa prova è già conclusa: puoi eliminarla")
    _tombstone(cur, session_id, "DISCARDED")

