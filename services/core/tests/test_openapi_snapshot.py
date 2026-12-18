"""B03 · OpenAPI dell'API pubblica confrontata con lo snapshot (make contracts per aggiornarla)."""

from __future__ import annotations

import json
from pathlib import Path

from passo_core.app import create_public_app
from passo_core.db import Database
from passo_core.settings import Settings

SNAPSHOT = Path(__file__).resolve().parents[1] / "snapshots" / "openapi.json"


def render() -> str:
    settings = Settings(env="test", database_url="postgresql://unused@127.0.0.1:1/x", auth_jwt_secret="x" * 32,
                        service_token="y" * 32, url_signing_secret="z" * 32)
    app = create_public_app(settings, Database(settings.database_url))
    return json.dumps(app.openapi(), indent=2, ensure_ascii=False, sort_keys=True) + "\n"


def test_openapi_snapshot_unchanged() -> None:
    assert SNAPSHOT.read_text(encoding="utf-8") == render(), "OpenAPI cambiata: rivedi e poi make contracts"


if __name__ == "__main__":
    SNAPSHOT.write_text(render(), encoding="utf-8")
    print(f"snapshot scritto: {SNAPSHOT}")
