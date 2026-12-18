from __future__ import annotations

import logging

import httpx

from .worker import Settings, Worker


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    s = Settings()
    if not s.service_token:
        raise SystemExit("PASSO_SERVICE_TOKEN mancante")
    with httpx.Client(base_url=s.core_internal_url, timeout=10) as core, httpx.Client(base_url=s.ai_url) as ai:
        Worker(s, core, ai).run_forever()


if __name__ == "__main__":
    main()
