"""Prepara il bucket privato compatibile con S3 (Neon Object Storage): lo crea se manca. Ripetibile.

    PASSO_S3_ENDPOINT=… PASSO_S3_REGION=… PASSO_S3_ACCESS_KEY_ID=… PASSO_S3_SECRET_ACCESS_KEY=… \
        python -m passo_core.bucket
"""

from __future__ import annotations

import sys

from .blobs import BlobStoreError, S3BlobStore
from .settings import Settings


def main() -> int:
    s = Settings()
    store = S3BlobStore(s.s3_endpoint, s.s3_region, s.s3_access_key_id, s.s3_secret_access_key, s.storage_bucket)
    try:
        created = store.ensure_bucket()
    except BlobStoreError as exc:
        print(f"bucket {s.storage_bucket}: {exc}", file=sys.stderr)
        return 1
    print(f"bucket {s.storage_bucket} {'creato, privato' if created else 'già presente'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
