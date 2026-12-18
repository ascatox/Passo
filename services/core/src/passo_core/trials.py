"""Prove del laboratorio (C7, S1-14). Nessun testo personale: solo conteggi, tempi e codici."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

import psycopg

from passo_contracts.api import TrialClose, TrialSummary, TrialView
from passo_contracts.errors import ErrorCode

from . import scoring
from .catalog import expected_items, get_case
from .errors import ApiError
from .settings import Settings


def _row(cur: psycopg.Cursor, trial_id: UUID, *, lock: bool = False) -> dict:
    cur.execute("SELECT * FROM lab.import_trial WHERE id = %s" + (" FOR UPDATE" if lock else ""), (trial_id,))  # noqa: S608
    row = cur.fetchone()
    if row is None:
        raise ApiError(404, ErrorCode.NOT_FOUND)
    return row


def _summary(cur: psycopg.Cursor, trial_id: UUID) -> TrialSummary:
    cur.execute(
        "SELECT count(*) FILTER (WHERE status = 'CONFIRMED') AS confirmed, "
        "count(*) FILTER (WHERE status = 'TO_CONFIRM' AND deferred_at IS NOT NULL) AS deferred, "
        "count(*) FILTER (WHERE status = 'DISCARDED') AS discarded FROM ingest.draft WHERE trial_id = %s",
        (trial_id,))
    return TrialSummary(**cur.fetchone())


def to_view(cur: psycopg.Cursor, row: dict) -> TrialView:
    cost = float(row["cost_eur"]) if row["cost_eur"] is not None else None
    correct = row["correct_confirmations"]
    unit = None
    if row["ended_at"] is not None and row["cost_known"] and cost is not None and correct:
        unit = round(cost / correct, 4)
    return TrialView(
        id=row["id"], case_id=row["catalog_id"], method=row["method"], mode=row["mode"],
        order_index=row["order_index"], started_at=row["started_at"], ended_at=row["ended_at"],
        duration_active_ms=row["duration_active_ms"], duration_wall_ms=row["duration_wall_ms"],
        corrections=row["corrections"], omissions=row["omissions"], invented=row["invented"],
        correct_confirmations=correct, attempts=row["attempts"], cost_eur=cost, cost_known=row["cost_known"],
        unit_cost_eur=unit, outcome=row["outcome"], method_switched=row["method_switched"],
        transcript_opened=row["transcript_opened"], preexisting_result=row["preexisting_result"],
        exclusion_reason=row["exclusion_reason"], summary=_summary(cur, row["id"]),
    )


def create(cur: psycopg.Cursor, settings: Settings, household_id: UUID, case_id: str, method: str,
           order_index: int) -> TrialView:
    case = get_case(cur, case_id)
    mode = "REPLAY" if method == "ASSISTED" else "MANUAL"
    cur.execute(
        "INSERT INTO lab.import_trial (household_id, catalog_id, method, mode, order_index) "
        "VALUES (%s, %s, %s, %s, %s) RETURNING *",
        (household_id, case.id, method, mode, order_index))
    return to_view(cur, cur.fetchone())


def switch_to_manual(cur: psycopg.Cursor, trial_id: UUID) -> TrialView:
    row = _row(cur, trial_id, lock=True)
    if row["ended_at"] is not None:
        raise ApiError(409, ErrorCode.TRIAL_CLOSED, "Prova già chiusa")
    cur.execute("UPDATE lab.import_trial SET method_switched = true WHERE id = %s RETURNING *", (trial_id,))
    return to_view(cur, cur.fetchone())


def close(cur: psycopg.Cursor, settings: Settings, trial_id: UUID, body: TrialClose) -> TrialView:
    row = _row(cur, trial_id, lock=True)
    if row["ended_at"] is not None:
        return to_view(cur, row)  # chiusura idempotente
    cur.execute("SELECT count(*) AS n FROM ingest.draft WHERE trial_id = %s AND status = 'TO_CONFIRM' "
                "AND deferred_at IS NULL", (trial_id,))
    if cur.fetchone()["n"]:
        raise ApiError(409, ErrorCode.TRIAL_OPEN_ITEMS, "Ci sono ancora consegne da decidere")

    cur.execute("SELECT status, deferred_at IS NOT NULL AS deferred, fields FROM ingest.draft WHERE trial_id = %s "
                "ORDER BY created_at, slot NULLS LAST, id", (trial_id,))
    trial_drafts = cur.fetchall()
    case = get_case(cur, row["catalog_id"])
    s = scoring.score(trial_drafts, expected_items(settings.synthetic_dir, case))

    # Correzione: modifica salvata di un campo che aveva già un valore, contata una volta per campo e bozza.
    cur.execute(
        "SELECT count(*) AS n FROM (SELECT DISTINCT ON (c.draft_id, c.field) c.had_value FROM ingest.draft_change c "
        "JOIN ingest.draft d ON d.id = c.draft_id WHERE d.trial_id = %s ORDER BY c.draft_id, c.field, c.id) f "
        "WHERE f.had_value", (trial_id,))
    corrections = cur.fetchone()["n"]

    cur.execute(
        "SELECT count(*) AS attempts, "
        "coalesce(bool_and(a.mode = 'REPLAY' OR a.cost_known), true) AS cost_known, "
        "coalesce(sum(CASE WHEN a.mode = 'REPLAY' THEN 0 ELSE a.cost_eur END), 0) AS cost "
        "FROM ingest.job_attempt a JOIN ingest.import_job j ON j.id = a.job_id WHERE j.trial_id = %s",
        (trial_id,))
    usage = cur.fetchone()
    cost: Decimal = usage["cost"]
    summary = _summary(cur, trial_id)
    outcome = f"CONFERMATE_{summary.confirmed}_DA_CHIARIRE_{summary.deferred}_SCARTATE_{summary.discarded}"
    cur.execute(
        "UPDATE lab.import_trial SET ended_at = now(), duration_active_ms = %s, duration_wall_ms = %s, "
        "corrections = %s, omissions = %s, invented = %s, correct_confirmations = %s, attempts = %s, "
        "cost_eur = %s, cost_known = %s, outcome = %s, transcript_opened = transcript_opened OR %s, "
        "method_switched = method_switched OR %s WHERE id = %s RETURNING *",
        (body.duration_active_ms, body.duration_wall_ms, corrections, s.omissions, s.invented,
         s.correct_confirmations, usage["attempts"], cost, usage["cost_known"], outcome, body.transcript_opened,
         body.method_switched, trial_id))
    return to_view(cur, cur.fetchone())


def get(cur: psycopg.Cursor, trial_id: UUID) -> TrialView:
    return to_view(cur, _row(cur, trial_id))


def list_all(cur: psycopg.Cursor) -> list[TrialView]:
    cur.execute("SELECT * FROM lab.import_trial ORDER BY started_at, id")
    return [to_view(cur, r) for r in cur.fetchall()]
