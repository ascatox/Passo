"""BlobStore locale (B15, B19): al posto del bucket privato di Supabase Storage nel prototipo solo locale.

Percorsi come nell'architettura: {famiglia}/{fonte}/original. Solo il core legge e scrive; il browser riceve
i byte unicamente attraverso URL firmati e brevi, dopo il controllo di appartenenza. Un adattatore per
Supabase Storage o S3 avrà gli stessi metodi (§3.15).
"""

from __future__ import annotations

import os
import shutil
import uuid
from collections.abc import Iterator
from pathlib import Path
from uuid import UUID


class LocalBlobStore:
    def __init__(self, root: Path) -> None:
        self.root = root

    def _dir(self, household_id: UUID, source_id: UUID) -> Path:
        # UUID validati: nessun percorso deciso dal client.
        return self.root / str(UUID(str(household_id))) / str(UUID(str(source_id)))

    def put(self, household_id: UUID, source_id: UUID, data: bytes) -> None:
        d = self._dir(household_id, source_id)
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / f".upload-{uuid.uuid4().hex}"
        tmp.write_bytes(data)
        os.replace(tmp, d / "original")  # sostituzione atomica: mai un oggetto a metà

    def get(self, household_id: UUID, source_id: UUID) -> bytes | None:
        try:
            return (self._dir(household_id, source_id) / "original").read_bytes()
        except FileNotFoundError:
            return None

    def exists(self, household_id: UUID, source_id: UUID) -> bool:
        return (self._dir(household_id, source_id) / "original").exists()

    def delete(self, household_id: UUID, source_id: UUID) -> None:
        shutil.rmtree(self._dir(household_id, source_id), ignore_errors=True)
        try:
            self._dir(household_id, source_id).parent.rmdir()  # cartella di famiglia vuota
        except OSError:
            pass

    def objects(self) -> Iterator[tuple[UUID, UUID]]:
        """Tutti gli oggetti presenti, per lo sweeper. Cartelle con nomi non validi: ignorate."""
        if not self.root.exists():
            return
        for hh in self.root.iterdir():
            for src in hh.iterdir() if hh.is_dir() else ():
                try:
                    yield UUID(hh.name), UUID(src.name)
                except ValueError:
                    continue
