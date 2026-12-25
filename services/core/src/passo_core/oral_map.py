"""CR-004 O7: la mappa di ripasso. I collegamenti da disegnare e la mappa come strumento consentito (OR19-OR21).

La mappa non salva niente di suo: punti, frasi ed esiti sono quelli della prova. Senza la 0024 la mappa si vede lo
stesso dopo la prova; mancano solo la preferenza «Posso usare una mappa mentre ripeto» e il suo uso prima di iniziare.
"""

from __future__ import annotations

from uuid import UUID

import psycopg

from passo_contracts.api import OralProfileSettings
from passo_contracts.errors import ErrorCode

from . import oral_hint, oral_material, profiles
from .domain import oral_map as rules
from .errors import ApiError

MAP = "MAPPA"


def ready(cur: psycopg.Cursor) -> bool:
    """La 0024 è applicata."""
    cur.execute("SELECT to_regclass('app.oral_pref') IS NOT NULL AS ready")
    row = cur.fetchone()
    return row is not None and bool(row["ready"])


def require(cur: psycopg.Cursor) -> None:
    if not (ready(cur) and oral_hint.ready(cur)):
        raise ApiError(404, ErrorCode.NOT_FOUND)


def settings_of(cur: psycopg.Cursor, profile_id: UUID) -> OralProfileSettings:
    profiles.get(cur, profile_id)  # 404 per un profilo di un'altra famiglia
    cur.execute("SELECT map_allowed FROM app.oral_pref WHERE profile_id = %s", (profile_id,))
    row = cur.fetchone()
    return OralProfileSettings(map_allowed=bool(row and row["map_allowed"]))


def put_settings(cur: psycopg.Cursor, household_id: UUID, profile_id: UUID,
                 body: OralProfileSettings) -> OralProfileSettings:
    profiles.get(cur, profile_id)
    cur.execute("INSERT INTO app.oral_pref (profile_id, household_id, map_allowed) VALUES (%s, %s, %s) "
                "ON CONFLICT (profile_id) DO UPDATE SET map_allowed = excluded.map_allowed, updated_at = now()",
                (profile_id, household_id, body.map_allowed))
    return body


def use(cur: psycopg.Cursor, session_id: UUID) -> bool:
    """La mappa aperta prima di ripetere, in «Aiutami a ripetere»: resta scritto sulla prova. Non è un aiuto.

    Chi chiama ha già bloccato la prova (aperta). True se è la prima volta."""
    cur.execute("SELECT profile_id, mode, tools FROM app.oral_session WHERE id = %s", (session_id,))
    s = cur.fetchone()
    if MAP in s["tools"]:
        return False
    if not settings_of(cur, s["profile_id"]).map_allowed:
        raise ApiError(409, ErrorCode.ORAL_QUESTION, "La mappa mentre ripeti non è tra i tuoi strumenti")
    if s["mode"] != "COACH":
        raise ApiError(409, ErrorCode.ORAL_QUESTION, "La mappa prima di ripetere c'è solo in «Aiutami a ripetere»")
    cur.execute("SELECT 1 FROM app.oral_turn WHERE session_id = %s AND role = 'STUDENT' LIMIT 1", (session_id,))
    if cur.fetchone():
        raise ApiError(409, ErrorCode.ORAL_QUESTION, "La mappa si guarda prima di iniziare a ripetere")
    if oral_material.meta(cur, session_id)["grid_state"] != "CONFIRMED":
        raise ApiError(409, ErrorCode.ORAL_QUESTION, "Per la mappa servono i punti confermati")
    cur.execute("UPDATE app.oral_session SET tools = array_append(tools, %s) WHERE id = %s", (MAP, session_id))
    return True


def links(cur: psycopg.Cursor, session_id: UUID) -> list[dict]:
    """I collegamenti sostenuti dalle frasi ancora verificabili dei punti non esclusi."""
    meta = oral_material.meta(cur, session_id)
    if meta["grid_state"] != "CONFIRMED":
        return []
    sources, pasted = oral_material.chosen(cur, session_id), meta["pasted_text"]
    return rules.links([
        {"id": c["concept_id"], "links": c["body"].get("links", []), "elements": c["body"].get("elements", []),
         "quotes": [r["quote"] for r in c["refs"] if r["quote"] and oral_material.ref_available(r, sources, pasted)]}
        for c in oral_material.concepts(cur, session_id) if not c["excluded"]])
