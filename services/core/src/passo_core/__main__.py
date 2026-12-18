"""Avvio: API pubblica e API interna su due porte dello stesso processo."""

from __future__ import annotations

import asyncio
import logging

import uvicorn

from .app import create_internal_app, create_public_app
from .db import Database
from .settings import Settings


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    settings = Settings()
    settings.validate()
    db = Database(settings.database_url)
    public = create_public_app(settings, db)
    internal = create_internal_app(settings, db)

    async def serve() -> None:
        db.open()
        try:
            servers = [
                uvicorn.Server(uvicorn.Config(public, host=settings.host, port=settings.public_port,
                                              access_log=False, log_config=None)),
                uvicorn.Server(uvicorn.Config(internal, host=settings.host, port=settings.internal_port,
                                              access_log=False, log_config=None)),
            ]
            await asyncio.gather(*(s.serve() for s in servers))
        finally:
            db.close()

    asyncio.run(serve())


if __name__ == "__main__":
    main()
