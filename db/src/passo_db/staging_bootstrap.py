"""Preparazione del database dello staging all'avvio del container (Fase 6b, staging gratuito senza Mac).

Si attiva solo se PASSO_MIGRATION_DATABASE_URL è presente (utente `postgres` di Supabase, via Session pooler).
In ordine, tutti ripetibili:

1. le password dei ruoli runtime si ricavano dalle stringhe di connessione dei servizi
   (PASSO_CORE_DATABASE_URL, PASSO_WORKER_DATABASE_URL, PASSO_AI_SPEND_DATABASE_URL), se non date a parte;
2. `alembic upgrade head`;
3. le password dei ruoli si riallineano a quelle delle stringhe (anche se le migrazioni erano già applicate);
4. bucket privato delle fonti (se PASSO_SUPABASE_URL e PASSO_SUPABASE_SECRET_KEY);
5. dati sintetici; gli account sintetici in Supabase Auth solo se c'è PASSO_DEMO_PASSWORD.

Se migrazioni o ruoli non riescono esce con codice 1: lo script di avvio del container ritenta solo dopo una
lunga pausa e intanto non avvia i servizi, perché tentativi fitti terrebbero attivo il blocco del pooler di
Supabase (ECIRCUITBREAKER).
Dopo il primo avvio riuscito la variabile si toglie.
"""

from __future__ import annotations

import os
import secrets
import subprocess
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROLES = (
    ("passo_core", "PASSO_CORE_DB_PASSWORD", "PASSO_CORE_DATABASE_URL"),
    ("passo_worker", "PASSO_WORKER_DB_PASSWORD", "PASSO_WORKER_DATABASE_URL"),
    ("passo_ai", "PASSO_AI_DB_PASSWORD", "PASSO_AI_SPEND_DATABASE_URL"),
)
# Nel container il pacchetto è installato (non modificabile): la configurazione di alembic sta in /app/db.
_REPO_INI = Path(__file__).resolve().parents[2] / "alembic.ini"
ALEMBIC_INI = Path(os.environ.get("PASSO_ALEMBIC_INI", _REPO_INI if _REPO_INI.exists() else "/app/db/alembic.ini"))


def password_from_url(url: str | None) -> str | None:
    if not url:
        return None
    password = urlsplit(url).password
    return unquote(password) if password else None


def role_passwords(env: dict[str, str]) -> dict[str, str]:
    """Password note per ruolo: quella esplicita, altrimenti quella nella stringa di connessione del servizio."""
    known = {}
    for role, pw_env, url_env in ROLES:
        password = env.get(pw_env) or password_from_url(env.get(url_env))
        if password:
            known[role] = password
    return known


def _log(msg: str) -> None:
    print(f"bootstrap staging: {msg}", file=sys.stderr, flush=True)


def _run(args: list[str], env: dict[str, str]) -> bool:
    _log(" ".join(args[2:] if args[:2] == [sys.executable, "-m"] else args))
    return subprocess.run(args, env=env, check=False).returncode == 0  # noqa: S603 (comandi fissi)


def _sync_passwords(url: str, known: dict[str, str]) -> None:
    import psycopg
    from psycopg import sql

    with psycopg.connect(url, autocommit=True, connect_timeout=15) as conn:
        for role, password in known.items():
            exists = conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (role,)).fetchone()
            if exists:
                conn.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(sql.Identifier(role), sql.Literal(password)))
                _log(f"password del ruolo {role} allineata")


def main() -> int:
    url = os.environ.get("PASSO_MIGRATION_DATABASE_URL")
    if not url:
        return 0
    env = dict(os.environ)
    known = role_passwords(env)
    for role, pw_env, _ in ROLES:
        if role in known:
            env[pw_env] = known[role]
        elif not env.get(pw_env):
            # Ruolo non ancora usato (es. passo_ai in REPLAY): password casuale, si riallinea quando arriva l'URL.
            env[pw_env] = secrets.token_hex(24)
    if not _run(["alembic", "-c", str(ALEMBIC_INI), "upgrade", "head"], env):
        _log("NON riuscito: migrazioni non applicate (vedi i messaggi sopra)")
        return 1
    try:
        _sync_passwords(url, known)
    except Exception as exc:  # noqa: BLE001 (si registra e si ritenta)
        _log(f"NON riuscito: allineamento password: {type(exc).__name__}: {exc}")
        return 1
    # Da qui in poi gli errori si registrano ma non fermano i servizi: il database è pronto.
    ok = True
    if env.get("PASSO_SUPABASE_URL") and env.get("PASSO_SUPABASE_SECRET_KEY"):
        ok = _run([sys.executable, "-m", "passo_db.storage_bucket"], env)
    if env.get("PASSO_DEMO_PASSWORD") and env.get("PASSO_SUPABASE_URL"):
        env.setdefault("PASSO_AUTH_URL", env["PASSO_SUPABASE_URL"].rstrip("/") + "/auth/v1")
        if env.get("PASSO_SUPABASE_SECRET_KEY"):
            env.setdefault("PASSO_AUTH_SERVICE_KEY", env["PASSO_SUPABASE_SECRET_KEY"])
    else:
        env.pop("PASSO_AUTH_URL", None)
        _log("PASSO_DEMO_PASSWORD assente: niente account sintetici in Supabase Auth")
    ok = _run([sys.executable, "-m", "passo_db.seed"], env) and ok
    _log("completato" if ok else "database pronto, ma bucket o dati sintetici NON riusciti (vedi sopra)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
