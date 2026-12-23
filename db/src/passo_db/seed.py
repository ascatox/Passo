"""Seed ripetibile: due famiglie di prova, due account adulti, due profili studente, catalogo chiuso.

Eseguito due volte non crea duplicati (C1): la seconda esecuzione riporta solo righe invariate.
Con PASSO_AUTH_URL impostato crea anche gli account in Supabase Auth locale (B08), con gli stessi id
degli attori: il `sub` del token coincide con app.actor.id.
"""

from __future__ import annotations

import hashlib
import json
import sys
import time

import psycopg

from . import seed_auth
from .config import owner_dsn, synthetic_dir

HOUSEHOLDS = [
    ("00000000-0000-4000-8000-0000000000f1", "fam-1", "Famiglia di prova 1"),
    ("00000000-0000-4000-8000-0000000000f2", "fam-2", "Famiglia di prova 2"),
]
ACTORS = [
    ("00000000-0000-4000-8000-0000000000a1", "profilo-a", "Profilo A", "fam-1"),
    ("00000000-0000-4000-8000-0000000000b1", "profilo-b", "Profilo B", "fam-2"),
]
# Profili studente (RF01): solo uno pseudonimo. Nessuna disponibilità presunta (H2).
PROFILES = [
    ("00000000-0000-4000-8000-0000000000c1", "fam-1", "Profilo A"),
    ("00000000-0000-4000-8000-0000000000c2", "fam-2", "Profilo B"),
]


def _upsert(cur: psycopg.Cursor, sql: str, params: tuple) -> str:
    cur.execute(sql, params)
    row = cur.fetchone()
    if row is None:
        return "unchanged"
    return "inserted" if row[0] else "updated"


def load_catalog() -> list[dict]:
    syn = synthetic_dir()
    catalog = json.loads((syn / "catalog.json").read_text(encoding="utf-8"))
    for case in catalog["cases"]:
        digest = hashlib.sha256((syn / case["file"]).read_bytes()).hexdigest()
        if digest != case["sha256"]:
            raise SystemExit(f"hash del campione {case['id']} diverso dal catalogo: rifiuto il seed")
    return catalog["cases"]


def load_materials() -> list[dict]:
    """Materiali di studio sintetici (Fase 5): gli unici file che si possono caricare come fonti."""
    mat = synthetic_dir() / "materials"
    catalog = json.loads((mat / "materials.json").read_text(encoding="utf-8"))
    for m in catalog["materials"]:
        digest = hashlib.sha256((mat / m["file"]).read_bytes()).hexdigest()
        if digest != m["sha256"]:
            raise SystemExit(f"hash del materiale {m['id']} diverso dal catalogo: rifiuto il seed")
    return catalog["materials"]


def seed(dsn: str | None = None) -> dict[str, dict[str, int]]:
    stats: dict[str, dict[str, int]] = {}

    def count(table: str, outcome: str) -> None:
        stats.setdefault(table, {"inserted": 0, "updated": 0, "unchanged": 0})[outcome] += 1

    cases = load_catalog()
    materials = load_materials()
    with psycopg.connect(dsn or owner_dsn()) as conn, conn.cursor() as cur:
        for hid, slug, label in HOUSEHOLDS:
            count("app.household", _upsert(cur, """
                INSERT INTO app.household (id, slug, label, synthetic) VALUES (%s, %s, %s, true)
                ON CONFLICT (id) DO UPDATE SET slug = excluded.slug, label = excluded.label, synthetic = true
                WHERE (app.household.slug, app.household.label, app.household.synthetic)
                  IS DISTINCT FROM (excluded.slug, excluded.label, true)
                RETURNING (xmax = 0)""", (hid, slug, label)))
        slug_to_id = {slug: hid for hid, slug, _ in HOUSEHOLDS}
        for aid, handle, label, fam in ACTORS:
            count("app.actor", _upsert(cur, """
                INSERT INTO app.actor (id, handle, label) VALUES (%s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET handle = excluded.handle, label = excluded.label
                WHERE (app.actor.handle, app.actor.label) IS DISTINCT FROM (excluded.handle, excluded.label)
                RETURNING (xmax = 0)""", (aid, handle, label)))
            count("app.member", _upsert(cur, """
                INSERT INTO app.member (household_id, actor_id) VALUES (%s, %s)
                ON CONFLICT (household_id, actor_id) DO UPDATE SET revoked_at = NULL
                WHERE app.member.revoked_at IS NOT NULL
                RETURNING (xmax = 0)""", (slug_to_id[fam], aid)))
        for pid, fam, alias in PROFILES:
            count("app.student_profile", _upsert(cur, """
                INSERT INTO app.student_profile (id, household_id, alias) VALUES (%s, %s, %s)
                ON CONFLICT (id) DO NOTHING
                RETURNING (xmax = 0)""", (pid, slug_to_id[fam], alias)))
        for c in cases:
            params = (c["id"], c["label"], c["file"], c["mime"], c["pages"], c["sha256"], c["received_on"],
                      c["transcript"], c["expected"])
            count("lab.synthetic_catalog", _upsert(cur, """
                INSERT INTO lab.synthetic_catalog
                  (id, label, file_name, mime, page_count, sha256, received_on, transcript, expected)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET label = excluded.label, file_name = excluded.file_name,
                  mime = excluded.mime, page_count = excluded.page_count, sha256 = excluded.sha256,
                  received_on = excluded.received_on, transcript = excluded.transcript, expected = excluded.expected
                WHERE (s.label, s.file_name, s.mime, s.page_count, s.sha256, s.received_on, s.transcript, s.expected)
                  IS DISTINCT FROM (excluded.label, excluded.file_name, excluded.mime, excluded.page_count,
                  excluded.sha256, excluded.received_on, excluded.transcript, excluded.expected)
                RETURNING (xmax = 0)""".replace("lab.synthetic_catalog\n", "lab.synthetic_catalog AS s\n", 1),
                params))
        for m in materials:
            params = (m["id"], m["label"], m["file"], m["mime"], m["pages"], m["sha256"], m["received_on"],
                      m["printed_from"], m["subject"], m["size"])
            count("lab.synthetic_catalog", _upsert(cur, """
                INSERT INTO lab.synthetic_catalog AS s
                  (id, label, file_name, mime, page_count, sha256, received_on, purpose, printed_from, subject,
                   size_bytes)
                VALUES (%s, %s, %s, %s, %s, %s, %s, 'MATERIAL', %s, %s, %s)
                ON CONFLICT (id) DO UPDATE SET label = excluded.label, file_name = excluded.file_name,
                  mime = excluded.mime, page_count = excluded.page_count, sha256 = excluded.sha256,
                  received_on = excluded.received_on, printed_from = excluded.printed_from,
                  subject = excluded.subject, size_bytes = excluded.size_bytes
                WHERE (s.label, s.file_name, s.mime, s.page_count, s.sha256, s.received_on, s.printed_from,
                       s.subject, s.size_bytes)
                  IS DISTINCT FROM (excluded.label, excluded.file_name, excluded.mime, excluded.page_count,
                  excluded.sha256, excluded.received_on, excluded.printed_from, excluded.subject,
                  excluded.size_bytes)
                RETURNING (xmax = 0)""", params))
    return stats


def main() -> int:
    t0 = time.monotonic()
    stats = seed()
    if seed_auth.configured():
        stats.update(seed_auth.seed_users(ACTORS))
    for table, s in stats.items():
        print(f"{table:24s} inserite={s['inserted']} aggiornate={s['updated']} invariate={s['unchanged']}")
    print(f"seed completato in {time.monotonic() - t0:.2f} s")
    return 0


if __name__ == "__main__":
    sys.exit(main())
