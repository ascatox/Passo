"""Uscita dalla simulazione: la prima famiglia vera di un adulto invitato.

Le famiglie del seed sono di prova (app.household.synthetic). Un adulto con un account in Supabase Auth e la sua
email in PASSO_HOUSEHOLD_INVITES crea la propria famiglia al primo accesso: nome della famiglia e pseudonimo dello
studente, nient'altro. Senza invito il core risponde come prima (403 FORBIDDEN): un'iscrizione aperta su Supabase
non basta per entrare.
"""

from __future__ import annotations

import psycopg

from passo_contracts.api import HouseholdCreate
from passo_contracts.errors import ErrorCode

from .db import Database, Principal
from .errors import ApiError
from .settings import Settings


def invited(settings: Settings, principal: Principal) -> bool:
    return bool(principal.email) and principal.email in settings.household_invites


def missing(settings: Settings, principal: Principal) -> ApiError:
    """Errore di /v1/me per chi non ha una famiglia: l'invitato la può creare (HOUSEHOLD_MISSING), gli altri no."""
    if invited(settings, principal):
        return ApiError(403, ErrorCode.HOUSEHOLD_MISSING, "Nessuna famiglia ancora: creala per iniziare")
    return ApiError(403, ErrorCode.FORBIDDEN, "Nessuna famiglia attiva per questo account")


def create(db: Database, settings: Settings, principal: Principal, body: HouseholdCreate) -> None:
    if not invited(settings, principal):
        raise ApiError(403, ErrorCode.FORBIDDEN, "Questo account non è invitato a creare una famiglia")
    try:
        with db.connection() as conn, conn.transaction(), conn.cursor() as cur:
            cur.execute("SELECT app.create_household(%s, %s, %s)",
                        (principal.user_id, body.household_label, body.student_alias))
    except psycopg.errors.UniqueViolation:
        raise ApiError(409, ErrorCode.HOUSEHOLD_EXISTS, "Questo account ha già una famiglia") from None
