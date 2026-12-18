"""Azzera le prove di una famiglia di prova lasciando intatto il seed (S1-15).

    python -m passo_db.reset fam-1
"""

from __future__ import annotations

import sys

import psycopg

from .config import owner_dsn

TABLES = [
    "app.commitment",
    "ingest.draft_change",
    "ingest.draft",
    "ingest.job_attempt",
    "ingest.import_job",
    "ingest.idempotency",
    "ingest.source",
    "lab.import_trial",
]


def reset(slug: str, dsn: str | None = None) -> dict[str, int]:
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
    return out


def main() -> int:
    if len(sys.argv) != 2:
        print("uso: python -m passo_db.reset <slug-famiglia>", file=sys.stderr)
        return 2
    for table, n in reset(sys.argv[1]).items():
        print(f"{table:22s} righe eliminate={n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
