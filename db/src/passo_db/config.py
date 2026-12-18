from __future__ import annotations

import os
from pathlib import Path


def owner_dsn() -> str:
    return os.environ.get("PASSO_MIGRATION_DATABASE_URL", "postgresql://postgres:postgres@localhost:54322/postgres")


def synthetic_dir() -> Path:
    default = Path(__file__).resolve().parents[3] / "synthetic"
    return Path(os.environ.get("PASSO_SYNTHETIC_DIR", str(default)))
