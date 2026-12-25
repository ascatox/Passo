"""Azzera prove, bozze, agenda, conflitti, piani, sessioni di studio e fonti di una famiglia di prova (S1-15).

Gli oggetti caricati nel BlobStore locale (var/blobs/<famiglia>) li elimina lo sweeper alla prima passata.

Il seed resta intatto.

Profilo e disponibilità restano: sono configurazione, non dati di una prova.

    python -m passo_db.reset fam-1
"""

from __future__ import annotations

import sys

import psycopg

from .config import owner_dsn

TABLES = [
    "app.oral_stt",
    "app.oral_share",
    "app.oral_agenda",
    "app.oral_result",
    "app.oral_pref",
    "app.oral_hint",
    "app.oral_outcome",
    "app.oral_evidence",
    "app.oral_concept",
    "app.oral_source",
    "app.oral_segment",
    "app.oral_turn",
    "app.oral_session",
    "app.training_decision",
    "app.learning_goal",
    "app.skill_check",
    "app.formulary_entry",
    "app.formulary",
    "app.help_event",
    "app.session_source",
    "lab.ai_usage",
    "search.chunk",
    "ingest.source_page",
    "app.summary",
    "app.note",
    "app.session_event",
    "app.study_session",
    "app.plan_block",
    "app.plan",
    "ingest.conflict",
    "app.commitment_distinct",
    "app.work_item",
    "app.commitment",
    "ingest.draft_change",
    "ingest.draft",
    "ingest.capture_message",
    "ingest.capture",
    "ingest.job_attempt",
    "ingest.import_job",
    "ingest.idempotency",
    "ingest.source",
    "lab.import_trial",
    "app.document_consent",
]


def reset(slug: str, dsn: str | None = None, *, profiles: bool = False) -> dict[str, int]:
    out: dict[str, int] = {}
    with psycopg.connect(dsn or owner_dsn()) as conn, conn.cursor() as cur:
        cur.execute("SELECT id FROM app.household WHERE slug = %s", (slug,))
        row = cur.fetchone()
        if row is None:
            raise SystemExit(f"famiglia sconosciuta: {slug}")
        hid = row[0]
        cur.execute("SELECT id FROM ingest.import_job WHERE household_id = %s", (hid,))
        job_ids = [str(r[0]) for r in cur.fetchall()]
        # Messaggi in coda dei job cancellati: archiviati, così il worker non li ritrova.
        if job_ids:
            cur.execute(
                "SELECT pgmq.archive('import_jobs', msg_id) FROM pgmq.q_import_jobs "
                "WHERE message->>'job_id' = ANY(%s)", (job_ids,))
        cur.execute("UPDATE ingest.import_job SET previous_job_id = NULL WHERE household_id = %s", (hid,))
        for table in TABLES:
            cur.execute(f"DELETE FROM {table} WHERE household_id = %s", (hid,))  # noqa: S608 (nomi fissi)
            out[table] = cur.rowcount
        if profiles:  # anche preferenze, disponibilità e PIN tornano ai valori del seed
            cur.execute("DELETE FROM app.availability WHERE household_id = %s", (hid,))
            out["app.availability"] = cur.rowcount
            cur.execute("UPDATE app.student_profile SET block_minutes = 25, break_minutes = 5, text_size = 'NORMAL', "
                        "show_timer = true, show_progress = true, version = version + 1, "
                        "pin_hash = NULL, pin_failures = 0, pin_locked_until = NULL, "
                        "availability_version = availability_version + 1, updated_at = now() "
                        "WHERE household_id = %s", (hid,))
            out["app.student_profile"] = cur.rowcount
    return out


def main() -> int:
    args = [a for a in sys.argv[1:] if a != "--profili"]
    if len(args) != 1:
        print("uso: python -m passo_db.reset <slug-famiglia> [--profili]", file=sys.stderr)
        return 2
    for table, n in reset(args[0], profiles="--profili" in sys.argv).items():
        print(f"{table:22s} righe={n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
