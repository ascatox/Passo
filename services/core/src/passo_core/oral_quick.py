"""CR-004 O8: «Ripasso veloce». Una prova nuova sui soli punti da rivedere, con le pagine di allora.

I punti si ricavano di nuovo dal materiale (stessi ID, stesse frasi), si tengono solo quelli del ripasso e il perimetro
è quello scelto allora: non c'è una griglia da confermare. Come per la griglia, il motore si chiama fuori transazione.
"""

from __future__ import annotations

from uuid import UUID

import psycopg

from passo_contracts.api import OralQuickStart
from passo_contracts.errors import ErrorCode

from . import oral, oral_grid, oral_material, oral_memory, profiles
from .errors import ApiError
from .settings import Settings


def _no(message: str) -> ApiError:
    return ApiError(409, ErrorCode.ORAL_GRID, message)


def _targets(cur: psycopg.Cursor, profile_id: UUID) -> list:
    day = oral_memory.today()
    return oral_memory.quick_points(oral_memory.proposals(cur, profile_id, day), day)


def prepare(cur: psycopg.Cursor, household_id: UUID, body: OralQuickStart,
            synthetic: bool) -> oral_grid.Pending | None:
    """None: il ripasso è già pronto (invio ripetuto)."""
    profiles.get(cur, body.profile_id, lock=True)
    cur.execute("SELECT profile_id, mode, grid_state FROM app.oral_session WHERE id = %s", (body.id,))
    old = cur.fetchone()
    if old:
        oral._session(cur, body.id)
        if (old["profile_id"], old["mode"]) != (body.profile_id, "QUICK"):
            raise ApiError(409, ErrorCode.IDEMPOTENCY_KEY_REUSED, "ID già usato per un'altra prova")
        if old["grid_state"] == "CONFIRMED":
            return None
        return oral_grid.prepare(cur, body.id, body.id, synthetic)
    targets = _targets(cur, body.profile_id)
    if not targets:
        raise _no("Oggi non ci sono punti da ripassare")
    pages: dict[UUID, tuple[str, set[int]]] = {}
    topic = None
    for _, last in targets:
        cur.execute("SELECT topic FROM app.oral_session WHERE id = %s", (last["session_id"],))
        topic = cur.fetchone()["topic"]
        for s in oral_material.chosen(cur, last["session_id"]):
            if s["available"]:
                pages.setdefault(s["source_id"], (s["source_sha"], set()))[1].update(s["page_index"])
    if not pages:
        raise _no("Le pagine di quei punti non ci sono più: ripeti scegliendo di nuovo il materiale")
    cur.execute("INSERT INTO app.oral_session (id, household_id, profile_id, subject, topic, mode, expires_at) "  # noqa: S608
                f"VALUES (%s, %s, %s, %s, %s, 'QUICK', {oral.ACTIVE}) ON CONFLICT (id) DO NOTHING",
                (body.id, household_id, body.profile_id, targets[0][1]["subject"], topic))
    if not cur.rowcount:  # ID di un'altra famiglia
        raise ApiError(404, ErrorCode.NOT_FOUND)
    for ord_, (source_id, (sha, indexes)) in enumerate(pages.items()):
        cur.execute("INSERT INTO app.oral_source (household_id, session_id, ord, source_id, source_sha, page_index) "
                    "VALUES (%s, %s, %s, %s, %s, %s)", (household_id, body.id, ord_, source_id, sha, sorted(indexes)))
    return oral_grid.prepare(cur, body.id, body.id, synthetic)


def store(cur: psycopg.Cursor, settings: Settings, household_id: UUID, body: OralQuickStart,
          pending: oral_grid.Pending, envelope) -> None:
    oral_grid.store(cur, settings, household_id, body.id, pending, envelope)
    wanted = [p.concept_id for p, _ in _targets(cur, body.profile_id)]
    cur.execute("DELETE FROM app.oral_concept WHERE session_id = %s AND NOT concept_id = ANY(%s)", (body.id, wanted))
    kept = oral_material.concepts(cur, body.id)
    if not kept:
        raise _no("Non riesco a ritrovare quei punti nel materiale: ripeti scegliendo le pagine")
    for c in kept:  # l'ordine è quello del ripasso
        cur.execute("UPDATE app.oral_concept SET ord = %s WHERE session_id = %s AND concept_id = %s",
                    (wanted.index(c["concept_id"]), body.id, c["concept_id"]))
    cur.execute("UPDATE app.oral_session SET grid_state = 'CONFIRMED', grid_confirmed_revision = grid_revision "
                "WHERE id = %s", (body.id,))
