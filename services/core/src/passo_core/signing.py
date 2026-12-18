"""URL firmati dal core (B15): caricamento di un oggetto e lettura di una pagina, brevi e verificati.

Il token contiene tipo, famiglia, fonte e scadenza, firmati con HMAC-SHA256. Non è un'autorizzazione
permanente: chi serve il file ricontrolla nel database che la fonte esista ancora, quindi dopo
l'eliminazione un URL emesso prima risponde 404 anche se non è ancora scaduto (T08 c).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import time
from uuid import UUID


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def _unb64(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def sign(secret: str, kind: str, household_id: UUID, source_id: UUID, ttl_s: int, *, now: float | None = None,
         **extra: int) -> tuple[str, int]:
    exp = int((now if now is not None else time.time()) + ttl_s)
    body = _b64(json.dumps({"k": kind, "h": str(household_id), "s": str(source_id), "e": exp, **extra},
                           separators=(",", ":")).encode())
    mac = _b64(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest())
    return f"{body}.{mac}", exp


def verify(secret: str, token: str, kind: str, *, now: float | None = None) -> dict | None:
    """Payload se firma, tipo e scadenza sono validi; altrimenti None (il chiamante risponde 404)."""
    try:
        body, mac = token.split(".", 1)
        expected = _b64(hmac.new(secret.encode(), body.encode(), hashlib.sha256).digest())
        if not hmac.compare_digest(mac, expected):
            return None
        data = json.loads(_unb64(body))
        if data.get("k") != kind or int(data["e"]) < (now if now is not None else time.time()):
            return None
        data["h"], data["s"] = UUID(data["h"]), UUID(data["s"])
        return data
    except (ValueError, KeyError, TypeError):
        return None
