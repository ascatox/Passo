"""Solo locale e test (e2e): l'account «famiglia-vera@passo.test» per provare l'uscita dalla simulazione.

Crea l'account in Supabase Auth locale (stesso meccanismo degli account di prova) e cancella la famiglia vera che
quell'account aveva creato in una prova precedente, con tutti i suoi dati: al prossimo accesso l'app chiede di
nuovo «Crea la tua famiglia». Le famiglie di prova (synthetic) non si toccano mai.

Uso: python -m passo_db.real_family
"""

from __future__ import annotations

import sys

import psycopg

from . import reset as reset_mod
from . import seed_auth
from .config import owner_dsn

ACTOR_ID = "00000000-0000-4000-8000-0000000000d1"
HANDLE = "famiglia-vera"


def drop_households(actor_id: str = ACTOR_ID, dsn: str | None = None) -> int:
    dsn = dsn or owner_dsn()
    with psycopg.connect(dsn) as conn:
        rows = conn.execute(
            "SELECT h.slug FROM app.member m JOIN app.household h ON h.id = m.household_id "
            "WHERE m.actor_id = %s AND NOT h.synthetic", (actor_id,)).fetchall()
    for (slug,) in rows:
        reset_mod.reset(slug, dsn, profiles=True)
        with psycopg.connect(dsn) as conn:
            hid = conn.execute("SELECT id FROM app.household WHERE slug = %s", (slug,)).fetchone()[0]
            for table in ("app.availability", "app.student_profile", "app.member"):
                conn.execute(f"DELETE FROM {table} WHERE household_id = %s", (hid,))  # noqa: S608 (nomi fissi)
            conn.execute("DELETE FROM app.household WHERE id = %s", (hid,))
    return len(rows)


def main() -> int:
    if seed_auth.configured():
        seed_auth.seed_users([(ACTOR_ID, HANDLE, "Famiglia vera", "")])
    print(f"famiglie vere eliminate: {drop_households()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
