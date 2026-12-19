"""Account di prova in Supabase Auth locale (B08), tramite l'API di amministrazione di GoTrue.

Solo sviluppo locale: la chiave di amministrazione è un JWT `service_role` firmato con il segreto
locale di Supabase Auth, mai una chiave di un progetto ospitato. Ripetibile: un account esistente
con lo stesso id viene lasciato com'è (la password viene riallineata se diversa).

Variabili: PASSO_AUTH_URL (es. http://localhost:9999), PASSO_AUTH_JWT_SECRET, PASSO_DEMO_PASSWORD.

Staging (B22): con PASSO_AUTH_SERVICE_KEY (chiave segreta del progetto Supabase, `sb_secret_…`) e
PASSO_AUTH_URL=https://<progetto>.supabase.co/auth/v1 gli stessi account sintetici si creano nell'Auth ospitata.
La chiave si passa solo al comando di seed, mai ai servizi che non ne hanno bisogno.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import time
import urllib.error
import urllib.request

EMAIL_DOMAIN = "passo.test"  # dominio riservato ai test (RFC 2606): nessuna email reale
DEFAULT_PASSWORD = "passo-locale-2026"  # noqa: S105 (solo account sintetici locali)


def configured() -> bool:
    return bool(os.environ.get("PASSO_AUTH_URL"))


def email_for(handle: str) -> str:
    return f"{handle}@{EMAIL_DOMAIN}"


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def service_token(secret: str, ttl_s: int = 300) -> str:
    header = _b64(json.dumps({"alg": "HS256", "typ": "JWT"}).encode())
    payload = _b64(json.dumps({"role": "service_role", "iss": "passo-seed", "exp": int(time.time()) + ttl_s}).encode())
    sig = hmac.new(secret.encode(), f"{header}.{payload}".encode(), hashlib.sha256).digest()
    return f"{header}.{payload}.{_b64(sig)}"


def _headers(token: str) -> dict[str, str]:
    """Locale: JWT service_role in Authorization. Staging: la chiave segreta va in apikey; una chiave legacy
    (JWT) anche in Authorization, una nuova `sb_secret_…` mai."""
    headers = {"Content-Type": "application/json"}
    hosted = os.environ.get("PASSO_AUTH_SERVICE_KEY")
    if hosted:
        headers["apikey"] = hosted
        if hosted.startswith("eyJ"):
            headers["Authorization"] = f"Bearer {hosted}"
    else:
        headers["Authorization"] = f"Bearer {token}"
    return headers


def _call(url: str, token: str, method: str = "GET", body: dict | None = None) -> tuple[int, dict]:
    req = urllib.request.Request(  # noqa: S310 (URL da configurazione)
        url, method=method, data=None if body is None else json.dumps(body).encode(), headers=_headers(token))
    try:
        with urllib.request.urlopen(req, timeout=10) as res:  # noqa: S310
            return res.status, json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def wait_ready(base: str, timeout_s: float = 60) -> None:
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            probe = urllib.request.Request(f"{base}/health", headers={  # noqa: S310
                k: v for k, v in _headers("").items() if k != "Authorization"})
            with urllib.request.urlopen(probe, timeout=3):  # noqa: S310
                return
        except OSError:
            if time.monotonic() > deadline:
                raise SystemExit(f"Supabase Auth non raggiungibile su {base}") from None
            time.sleep(1)


def seed_users(actors: list[tuple[str, str, str, str]], base: str | None = None, secret: str | None = None,
               password: str | None = None) -> dict[str, dict[str, int]]:
    base = (base or os.environ["PASSO_AUTH_URL"]).rstrip("/")
    secret = secret or os.environ.get("PASSO_AUTH_JWT_SECRET", "")
    if not secret and not os.environ.get("PASSO_AUTH_SERVICE_KEY"):
        raise SystemExit("servono PASSO_AUTH_JWT_SECRET (locale) o PASSO_AUTH_SERVICE_KEY (Supabase ospitato)")
    password = password or os.environ.get("PASSO_DEMO_PASSWORD", DEFAULT_PASSWORD)
    wait_ready(base)
    token = service_token(secret) if secret else ""
    stats = {"inserted": 0, "updated": 0, "unchanged": 0}
    for actor_id, handle, _label, _fam in actors:
        status, _ = _call(f"{base}/admin/users/{actor_id}", token)
        if status == 404:
            status, body = _call(f"{base}/admin/users", token, "POST", {
                "id": actor_id, "email": email_for(handle), "password": password, "email_confirm": True})
            if status not in (200, 201):
                raise SystemExit(f"creazione account {handle} non riuscita: {status} {body.get('error_code')}")
            stats["inserted"] += 1
            continue
        if status != 200:
            raise SystemExit(f"lettura account {handle} non riuscita: {status}")
        # Password riallineata solo se il login con quella attesa non riesce.
        if _password_ok(base, email_for(handle), password):
            stats["unchanged"] += 1
        else:
            _call(f"{base}/admin/users/{actor_id}", token, "PUT", {"password": password})
            stats["updated"] += 1
    return {"auth.users (Supabase)": stats}


def _password_ok(base: str, email: str, password: str) -> bool:
    req = urllib.request.Request(  # noqa: S310
        f"{base}/token?grant_type=password", method="POST",
        data=json.dumps({"email": email, "password": password}).encode(),
        headers={k: v for k, v in _headers("").items() if k != "Authorization"})
    try:
        with urllib.request.urlopen(req, timeout=10) as res:  # noqa: S310
            return res.status == 200
    except urllib.error.HTTPError:
        return False
