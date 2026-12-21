"""Profilo dello studente, preferenze e disponibilità (B09, RF01)."""

from __future__ import annotations

from datetime import date
from uuid import UUID

import psycopg

from passo_contracts.api import (
    AvailabilitySlot,
    AvailabilityView,
    EffectiveAvailability,
    ProfilePatch,
    StudentProfile,
    TimeInterval,
)
from passo_contracts.errors import ErrorCode

from . import availability
from .errors import ApiError

PROFILE_COLUMNS = ("id, alias, block_minutes, break_minutes, text_size, show_timer, show_progress, version, "
                   "pin_hash IS NOT NULL AS has_pin")
_PATCH_COLUMNS = {
    "alias": "alias", "block_minutes": "block_minutes", "break_minutes": "break_minutes",
    "text_size": "text_size", "show_timer": "show_timer", "show_progress": "show_progress",
}


def _view(row: dict) -> StudentProfile:
    return StudentProfile.model_validate(row)


def list_all(cur: psycopg.Cursor) -> list[StudentProfile]:
    cur.execute(f"SELECT {PROFILE_COLUMNS} FROM app.student_profile ORDER BY created_at, id")  # noqa: S608
    return [_view(r) for r in cur.fetchall()]


def get(cur: psycopg.Cursor, profile_id: UUID, *, lock: bool = False) -> StudentProfile:
    lock_sql = " FOR UPDATE" if lock else ""
    cur.execute(f"SELECT {PROFILE_COLUMNS} FROM app.student_profile WHERE id = %s{lock_sql}",  # noqa: S608
                (profile_id,))
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)  # anche per profili di un'altra famiglia (RLS)
    return _view(row)


def default_profile_id(cur: psycopg.Cursor) -> UUID | None:
    """Profilo a cui assegnare un nuovo impegno: l'unico della famiglia, altrimenti nessuno."""
    cur.execute("SELECT id FROM app.student_profile ORDER BY created_at, id LIMIT 2")
    rows = cur.fetchall()
    return rows[0]["id"] if len(rows) == 1 else None


def _check_version(current: int, expected: int) -> None:
    if current != expected:
        raise ApiError(412, ErrorCode.VERSION_MISMATCH, "Il profilo è stato modificato altrove",
                       current_version=current)


def patch(cur: psycopg.Cursor, profile_id: UUID, body: ProfilePatch, if_match: int) -> StudentProfile:
    current = get(cur, profile_id, lock=True)
    _check_version(current.version, if_match)
    data = body.model_dump(exclude_unset=True)
    changes = {k: v for k, v in data.items() if v is not None and getattr(current, k) != v}
    if "alias" in changes:
        changes["alias"] = changes["alias"].strip()
        if not changes["alias"]:
            raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Pseudonimo vuoto", fields=["alias"])
    if not changes:
        return current
    sets = ", ".join(f"{_PATCH_COLUMNS[k]} = %s" for k in changes)
    cur.execute(f"UPDATE app.student_profile SET {sets}, version = version + 1, updated_at = now() "  # noqa: S608
                "WHERE id = %s", (*[str(v) if k == "text_size" else v for k, v in changes.items()], profile_id))
    return get(cur, profile_id)


def _slots(cur: psycopg.Cursor, profile_id: UUID) -> list[AvailabilitySlot]:
    cur.execute("SELECT weekday, on_date, start_time AS start, end_time AS end, kind FROM app.availability "
                "WHERE profile_id = %s ORDER BY on_date NULLS FIRST, weekday, start_time, kind", (profile_id,))
    return [AvailabilitySlot.model_validate(r) for r in cur.fetchall()]


def get_availability(cur: psycopg.Cursor, profile_id: UUID) -> AvailabilityView:
    cur.execute("SELECT availability_version FROM app.student_profile WHERE id = %s", (profile_id,))
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    return AvailabilityView(profile_id=profile_id, version=row["availability_version"],
                            slots=_slots(cur, profile_id))


def put_availability(cur: psycopg.Cursor, household_id: UUID, profile_id: UUID, slots: list[AvailabilitySlot],
                     if_match: int) -> AvailabilityView:
    cur.execute("SELECT availability_version FROM app.student_profile WHERE id = %s FOR UPDATE", (profile_id,))
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    _check_version(row["availability_version"], if_match)
    problem, errors = availability.problems(slots)
    if problem == "OVERLAP":
        raise ApiError(422, ErrorCode.AVAILABILITY_OVERLAP, "Fasce sovrapposte", fields=errors)
    if problem:
        raise ApiError(422, ErrorCode.VALIDATION_FAILED, "Fasce non valide", fields=errors)
    cur.execute("DELETE FROM app.availability WHERE profile_id = %s", (profile_id,))
    for s in slots:
        cur.execute("INSERT INTO app.availability (household_id, profile_id, weekday, on_date, start_time, end_time, "
                    "kind) VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (household_id, profile_id, s.weekday, s.on_date, s.start, s.end, s.kind.value))
    cur.execute("UPDATE app.student_profile SET availability_version = availability_version + 1, updated_at = now() "
                "WHERE id = %s", (profile_id,))
    return get_availability(cur, profile_id)


def effective(cur: psycopg.Cursor, profile_id: UUID, day: date) -> EffectiveAvailability:
    view = get_availability(cur, profile_id)
    intervals = availability.effective(view.slots, day)
    return EffectiveAvailability(
        profile_id=profile_id, date=day,
        intervals=[TimeInterval(start=availability.to_time(i.start), end=availability.to_time(i.end))
                   for i in intervals],
        minutes=sum(i.end - i.start for i in intervals))
