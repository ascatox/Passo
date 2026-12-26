"""Supabase Auth (GoTrue, open source) dentro il container dello staging, sul nostro database (Neon).

Si attiva con PASSO_AUTH_SECRET: una sola stringa casuale da cui si ricavano, sempre uguali a ogni avvio, la chiave
ES256 che firma i token (il core la legge da JWKS, come con il progetto ospitato), il segreto dell'API di
amministrazione e la password del ruolo `passo_auth`. Cambiarla chiude tutte le sessioni e chiede un nuovo avvio con
PASSO_MIGRATION_DATABASE_URL; gli account restano.

    python -m passo_db.integrated_auth server-env   # righe `export` per GoTrue (contengono segreti: mai nel log)
    python -m passo_db.integrated_auth admin-env    # righe `export` per creare gli account
    python -m passo_db.integrated_auth accounts     # account dell'adulto da PASSO_ACCOUNT_EMAIL e _PASSWORD
"""

from __future__ import annotations

import base64
import json
import os
import shlex
import sys
from dataclasses import dataclass
from urllib.parse import parse_qsl, quote, urlencode, urlsplit, urlunsplit

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

DB_ROLE = "passo_auth"
LISTEN = "127.0.0.1:9999"
ISSUER = "passo-auth"
# Ordine del gruppo della curva P-256: la chiave privata è un intero in [1, ordine).
P256_ORDER = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551


@dataclass(frozen=True)
class Derived:
    signing_jwk: dict
    admin_secret: str
    db_password: str


def _derive(secret: str, info: str, length: int) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=b"passo-auth-v1", info=info.encode()).derive(
        secret.encode())


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def derive(secret: str) -> Derived:
    if len(secret) < 32:
        raise SystemExit("PASSO_AUTH_SECRET più corta di 32 caratteri")
    # 48 byte ridotti modulo l'ordine: scostamento dall'uniforme trascurabile (FIPS 186-5, A.2.1).
    d = int.from_bytes(_derive(secret, "es256", 48)) % (P256_ORDER - 1) + 1
    pub = ec.derive_private_key(d, ec.SECP256R1()).public_key().public_numbers()
    x, y = _b64(pub.x.to_bytes(32)), _b64(pub.y.to_bytes(32))
    digest = hashes.Hash(hashes.SHA256())
    digest.update(json.dumps({"crv": "P-256", "kty": "EC", "x": x, "y": y}, separators=(",", ":")).encode())
    jwk = {"kty": "EC", "crv": "P-256", "x": x, "y": y, "d": _b64(d.to_bytes(32)), "alg": "ES256", "use": "sig",
           "kid": _b64(digest.finalize()), "key_ops": ["sign", "verify"]}
    return Derived(jwk, _derive(secret, "admin-hs256", 32).hex(), _derive(secret, "db-password", 32).hex())


def database_url(core_url: str, password: str) -> str:
    """Stesso server e database del core, con il ruolo di GoTrue. Connessione diretta (GoTrue usa istruzioni
    preparate e blocchi di sessione per le sue migrazioni) e senza channel_binding, che il suo driver non conosce."""
    u = urlsplit(core_url)
    host = (u.hostname or "").replace("-pooler.", ".", 1)
    netloc = f"{DB_ROLE}:{quote(password, safe='')}@{host}" + (f":{u.port}" if u.port else "")
    query = [(k, v) for k, v in parse_qsl(u.query) if k != "channel_binding"]
    return urlunsplit(("postgres", netloc, u.path, urlencode(query), ""))


def server_env(env: dict[str, str]) -> dict[str, str]:
    d = derive(env["PASSO_AUTH_SECRET"])
    # Solo verifica: senza questa voce GoTrue, che firma con ES256, rifiuta i token HS256 dell'amministrazione.
    # GoTrue non pubblica le chiavi simmetriche in JWKS e il core accetta solo quelle asimmetriche.
    admin_jwk = {"kty": "oct", "k": _b64(d.admin_secret.encode()), "alg": "HS256", "use": "sig",
                 "kid": "admin-hs256", "key_ops": ["verify"]}
    site = env.get("RENDER_EXTERNAL_URL") or "http://localhost"
    host, port = LISTEN.split(":")
    return {
        "GOTRUE_API_HOST": host, "GOTRUE_API_PORT": port,
        "API_EXTERNAL_URL": f"{site}/auth/v1", "GOTRUE_SITE_URL": site,
        "GOTRUE_DB_DRIVER": "postgres", "GOTRUE_DB_DATABASE_URL": database_url(env["PASSO_CORE_DATABASE_URL"],
                                                                                 d.db_password),
        "GOTRUE_DB_MAX_POOL_SIZE": "5",
        # Solo accesso con password per account creati dall'amministratore: niente iscrizioni né email.
        "GOTRUE_DISABLE_SIGNUP": "true", "GOTRUE_EXTERNAL_EMAIL_ENABLED": "true", "GOTRUE_MAILER_AUTOCONFIRM": "true",
        "GOTRUE_JWT_SECRET": d.admin_secret, "GOTRUE_JWT_KEYS": json.dumps([d.signing_jwk, admin_jwk]),
        "GOTRUE_JWT_ISSUER": ISSUER, "GOTRUE_JWT_AUD": "authenticated",
        "GOTRUE_JWT_DEFAULT_GROUP_NAME": "authenticated", "GOTRUE_JWT_ADMIN_ROLES": "service_role",
        "GOTRUE_JWT_EXP": "3600",
        # nginx scrive l'indirizzo di chi chiama in questo header: limita i tentativi di password per indirizzo.
        "GOTRUE_RATE_LIMIT_HEADER": "X-Passo-Client-Ip",
        "GOTRUE_LOG_LEVEL": "warn",
    }


def admin_env(env: dict[str, str]) -> dict[str, str]:
    secret = derive(env["PASSO_AUTH_SECRET"]).admin_secret
    return {"PASSO_AUTH_URL": f"http://{LISTEN}", "PASSO_AUTH_JWT_SECRET": secret}


def prepare_role(conn, password: str) -> None:
    """Ruolo e schema di GoTrue. Lo schema resta del proprietario del database; il ruolo vede solo questo."""
    from psycopg import sql

    role = sql.Identifier(DB_ROLE)
    if not conn.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", (DB_ROLE,)).fetchone():
        conn.execute(sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(role, sql.Literal(password)))
    else:
        conn.execute(sql.SQL("ALTER ROLE {} PASSWORD {}").format(role, sql.Literal(password)))
    conn.execute(sql.SQL("ALTER ROLE {} SET search_path = auth").format(role))
    conn.execute("CREATE SCHEMA IF NOT EXISTS auth")
    conn.execute("REVOKE ALL ON SCHEMA auth FROM PUBLIC")
    conn.execute(sql.SQL("GRANT USAGE, CREATE ON SCHEMA auth TO {}").format(role))


def ensure_account(base: str, secret: str, email: str, password: str) -> str:
    """Crea l'account confermato, o ne cambia la password se esiste già."""
    from .seed_auth import _call, service_token

    if len(password) < 12:
        raise SystemExit("PASSO_ACCOUNT_PASSWORD più corta di 12 caratteri")
    token, email = service_token(secret), email.strip().lower()
    status, body = _call(f"{base}/admin/users", token, "POST",
                         {"email": email, "password": password, "email_confirm": True})
    if status in (200, 201):
        return "creato"
    if body.get("error_code") != "email_exists":
        raise SystemExit(f"creazione account non riuscita: HTTP {status} {body.get('error_code')}")
    page = 1
    while True:
        status, body = _call(f"{base}/admin/users?page={page}&per_page=100", token)
        users = body.get("users", []) if status == 200 else []
        for user in users:
            if (user.get("email") or "").lower() == email:
                status, body = _call(f"{base}/admin/users/{user['id']}", token, "PUT", {"password": password})
                if status != 200:
                    raise SystemExit(f"cambio password non riuscito: HTTP {status} {body.get('error_code')}")
                return "password aggiornata"
        if not users:
            raise SystemExit(f"account non trovato: HTTP {status}")
        page += 1


def main(argv: list[str]) -> int:
    env = dict(os.environ)
    command = argv[0] if argv else ""
    if command in ("server-env", "admin-env"):
        values = server_env(env) if command == "server-env" else admin_env(env)
        for key, value in values.items():
            print(f"export {key}={shlex.quote(value)}")
        return 0
    if command == "accounts":
        admin = admin_env(env)
        outcome = ensure_account(admin["PASSO_AUTH_URL"], admin["PASSO_AUTH_JWT_SECRET"],
                                 env["PASSO_ACCOUNT_EMAIL"], env["PASSO_ACCOUNT_PASSWORD"])
        print(f"account dell'adulto: {outcome}")  # mai l'email nel log
        return 0
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
