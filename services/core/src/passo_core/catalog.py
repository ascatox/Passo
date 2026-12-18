"""Catalogo chiuso dei campioni sintetici. Il client sceglie solo un ID opaco; il
percorso lo risolve il server, e l'hash si verifica sui byte prima di ogni uso (C6, L04)."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import psycopg

from passo_contracts.errors import ErrorCode

from .errors import ApiError


@dataclass(frozen=True)
class Case:
    id: str
    label: str
    file_name: str
    mime: str
    page_count: int
    sha256: str
    received_on: date
    transcript: str
    expected: str


COLUMNS = "id, label, file_name, mime, page_count, sha256, received_on, transcript, expected"


def get_case(cur: psycopg.Cursor, case_id: str, *, status_if_unknown: int = 422) -> Case:
    """Solo i casi di importazione: i materiali di studio (Fase 5) non si importano."""
    cur.execute(f"SELECT {COLUMNS} FROM lab.synthetic_catalog WHERE id = %s AND purpose = 'EXTRACTION'",  # noqa: S608
                (case_id,))
    row = cur.fetchone()
    if row is None:
        raise ApiError(status_if_unknown, ErrorCode.UNKNOWN_CASE, "Esempio sconosciuto")
    return Case(**row)


def list_cases(cur: psycopg.Cursor) -> list[Case]:
    cur.execute(f"SELECT {COLUMNS} FROM lab.synthetic_catalog WHERE purpose = 'EXTRACTION' "  # noqa: S608
                "ORDER BY label, id")
    return [Case(**r) for r in cur.fetchall()]


def _safe(base: Path, name: str) -> Path:
    path = (base / name).resolve()
    if path.parent != base.resolve():
        raise ApiError(422, ErrorCode.CASE_INTEGRITY_FAILED, "Percorso non ammesso")
    return path


def verified_bytes(base: Path, case: Case, *, status: int = 422) -> bytes:
    try:
        data = _safe(base, case.file_name).read_bytes()
    except OSError as exc:
        raise ApiError(status, ErrorCode.CASE_INTEGRITY_FAILED, "Campione non disponibile") from exc
    if hashlib.sha256(data).hexdigest() != case.sha256:
        raise ApiError(status, ErrorCode.CASE_INTEGRITY_FAILED, "Il campione non corrisponde al catalogo")
    return data


def verified_file(base: Path, file_name: str, sha256: str) -> bytes:
    """Byte di un file del catalogo di import per un URL firmato (fonte di origine CATALOG)."""
    try:
        data = _safe(base, file_name).read_bytes()
    except OSError as exc:
        raise ApiError(410, ErrorCode.CASE_INTEGRITY_FAILED, "Campione non disponibile") from exc
    if hashlib.sha256(data).hexdigest() != sha256:
        raise ApiError(410, ErrorCode.CASE_INTEGRITY_FAILED, "Il campione non corrisponde al catalogo")
    return data


def transcript(base: Path, case: Case) -> str:
    return _safe(base, case.transcript).read_text(encoding="utf-8")


def expected_items(base: Path, case: Case) -> list[dict]:
    return json.loads(_safe(base, case.expected).read_text(encoding="utf-8"))["items"]
