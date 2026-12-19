"""Bucket privato delle fonti in Supabase Storage (B22). Ripetibile: se esiste, ne riallinea le impostazioni.

    PASSO_SUPABASE_URL=https://<progetto>.supabase.co PASSO_SUPABASE_SECRET_KEY=sb_secret_… \
        python -m passo_db.storage_bucket

Privato, limite di 11 MB (il core rifiuta già oltre 10). Nessuna policy su storage.objects per anon o
authenticated: il browser non raggiunge mai il bucket, solo il core con la chiave segreta.
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request

# Niente allowed_mime_types: il core carica i byte come application/octet-stream prima di ispezionarli, e il
# controllo del tipo lo fa lui (magic number, struttura, pagine) in /complete.
BUCKET = {"public": False, "file_size_limit": 11 * 1024 * 1024, "allowed_mime_types": None}


def _call(base: str, key: str, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
    headers = {"apikey": key, "Content-Type": "application/json"}
    if key.startswith("eyJ"):
        headers["Authorization"] = f"Bearer {key}"
    req = urllib.request.Request(f"{base}/storage/v1/{path}", method=method, headers=headers,  # noqa: S310
                                 data=None if body is None else json.dumps(body).encode())
    try:
        with urllib.request.urlopen(req, timeout=10) as res:  # noqa: S310
            return res.status, json.loads(res.read() or b"{}")
    except urllib.error.HTTPError as exc:
        return exc.code, json.loads(exc.read() or b"{}")


def main() -> int:
    base = os.environ["PASSO_SUPABASE_URL"].rstrip("/")
    key = os.environ["PASSO_SUPABASE_SECRET_KEY"]
    name = os.environ.get("PASSO_STORAGE_BUCKET", "sources")
    status, body = _call(base, key, "GET", f"bucket/{name}")
    if status == 200:
        if body.get("public"):
            print(f"ATTENZIONE: il bucket {name} era pubblico, lo rendo privato")
        status, body = _call(base, key, "PUT", f"bucket/{name}", {"id": name, **BUCKET})
        action = "aggiornato"
    else:
        status, body = _call(base, key, "POST", "bucket", {"id": name, "name": name, **BUCKET})
        action = "creato"
    if status not in (200, 201):
        print(f"bucket {name}: HTTP {status} {body.get('error') or body.get('message')}", file=sys.stderr)
        return 1
    print(f"bucket {name} {action}: privato, limite 11 MB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
