"""B15 · controllo reale del contenuto con file fittizi generati qui (mai documenti reali)."""

from __future__ import annotations

import importlib.util
import struct
import zlib
from pathlib import Path

import pytest

from passo_contracts.errors import ErrorCode
from passo_core.inspect_file import InspectError, chunks, inspect

ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location("render_materials", ROOT / "scripts" / "render_materials.py")
render = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(render)


def png(*, break_crc: bool = False, truncate: bool = False, first: bytes = b"IHDR") -> bytes:
    def chunk(kind: bytes, data: bytes) -> bytes:
        crc = zlib.crc32(kind + data) ^ (1 if break_crc and kind == b"IDAT" else 0)
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", crc)

    data = (b"\x89PNG\r\n\x1a\n" + chunk(first, struct.pack(">IIBBBBB", 4, 4, 8, 0, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(b"\x00\x7f\x7f\x7f\x7f" * 4)) + chunk(b"IEND", b""))
    return data[:-6] if truncate else data


def pdf(pages: int) -> bytes:
    return render.render_pdf([[f"Pagina fittizia {i + 1}. Testo sintetico per prove."] for i in range(pages)], None)


def code(data: bytes, mime: str) -> ErrorCode:
    with pytest.raises(InspectError) as exc:
        inspect(data, mime)
    return exc.value.code


def test_valid_files() -> None:
    assert inspect(png(), "image/png").pages == [None]
    found = inspect(pdf(3), "application/pdf")
    assert found.page_count == 3 and "Pagina fittizia 2" in found.pages[1]


def test_magic_bytes_decide_the_type_not_the_declaration() -> None:
    assert code(png(), "application/pdf") is ErrorCode.UNSUPPORTED_TYPE
    assert code(pdf(1), "image/png") is ErrorCode.UNSUPPORTED_TYPE
    assert code(b"GIF89a" + b"\x00" * 50, "image/png") is ErrorCode.UNSUPPORTED_TYPE
    assert code(b"PK\x03\x04 finto docx", "application/pdf") is ErrorCode.UNSUPPORTED_TYPE


def test_broken_structures_are_unreadable() -> None:
    assert code(png(break_crc=True), "image/png") is ErrorCode.UNREADABLE
    assert code(png(truncate=True), "image/png") is ErrorCode.UNREADABLE
    assert code(png(first=b"IDAT"), "image/png") is ErrorCode.UNREADABLE
    assert code(b"\xff\xd8\xff\xe0" + b"\x00" * 200, "image/jpeg") is ErrorCode.UNREADABLE  # senza fine
    assert code(b"%PDF-1.4\n%%EOF\n", "application/pdf") is ErrorCode.UNREADABLE
    assert code(pdf(2)[:200], "application/pdf") is ErrorCode.UNREADABLE


def test_too_many_pages() -> None:
    assert code(pdf(21), "application/pdf") is ErrorCode.TOO_MANY_PAGES
    assert inspect(pdf(20), "application/pdf").page_count == 20


def test_chunks_follow_paragraphs_and_skip_page_numbers() -> None:
    text = "Titolo del capitolo\nPrima frase che va a\ncapo e finisce qui.\nSeconda frase breve ma completa del testo.\n125"
    assert chunks(text) == ["Titolo del capitolo Prima frase che va a capo e finisce qui.",
                            "Seconda frase breve ma completa del testo."]
    assert all(len(c) <= 600 for c in chunks("parola " * 400))


def test_materials_match_catalog_and_pdfs_are_reproducible() -> None:
    """Gli hash del catalogo sono quelli dei file versionati; i PDF (scritti senza dipendenze) si rigenerano
    identici. Le PNG dipendono da Pillow e dal carattere installato: per quelle basta l'hash."""
    import hashlib
    import json

    mat = ROOT / "synthetic" / "materials"
    catalog = json.loads((mat / "materials.json").read_text(encoding="utf-8"))
    for m in catalog["materials"]:
        data = (mat / m["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == m["sha256"] and len(data) == m["size"]
        if m["file"].endswith(".pdf"):
            stem = m["file"].removesuffix(".pdf")
            assert render.render_pdf(render.pages_of(mat / f"{stem}.txt"), m["printed_from"]) == data
