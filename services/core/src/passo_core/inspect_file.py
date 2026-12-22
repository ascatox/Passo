"""Controllo reale del contenuto di un file caricato (B15, architettura §3.5 passo 3).

Il valore dichiarato dal client non è fidato: tipo dai magic bytes, struttura del file letta davvero
(PNG con CRC di ogni blocco, JPEG con marcatori di inizio, frame e fine, PDF aperto e contato), numero di
pagine e testo delle pagine dal file stesso. Nessun messaggio di eccezione nei log: solo codici.
"""

from __future__ import annotations

import io
import logging
import re
import struct
import zlib
from dataclasses import dataclass

from passo_contracts.errors import ErrorCode

# pypdf scrive avvisi sulla struttura del file: possono citarne frammenti. Mai nei log (S1-10, TI08).
logging.getLogger("pypdf").setLevel(logging.CRITICAL)
logging.getLogger("pypdf").propagate = False

PNG_MAGIC = b"\x89PNG\r\n\x1a\n"
MIME_BY_MAGIC = ((PNG_MAGIC, "image/png"), (b"\xff\xd8\xff", "image/jpeg"), (b"%PDF-", "application/pdf"))
ALLOWED_MIME = {"image/png", "image/jpeg", "application/pdf"}


class InspectError(Exception):
    def __init__(self, code: ErrorCode) -> None:
        super().__init__(code.value)
        self.code = code


@dataclass(frozen=True)
class Inspection:
    mime: str
    pages: list[str | None]  # testo di ogni pagina; None se il file non ha testo (immagini)

    @property
    def page_count(self) -> int:
        return len(self.pages)


def sniff(data: bytes) -> str | None:
    return next((mime for magic, mime in MIME_BY_MAGIC if data.startswith(magic)), None)


def _png(data: bytes) -> None:
    pos, first = len(PNG_MAGIC), True
    while pos + 12 <= len(data):
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        ctype = data[pos + 4:pos + 8]
        end = pos + 12 + length
        if end > len(data):
            break
        (crc,) = struct.unpack(">I", data[end - 4:end])
        if zlib.crc32(data[pos + 4:end - 4]) != crc:
            raise InspectError(ErrorCode.UNREADABLE)
        if first:
            if ctype != b"IHDR" or length != 13:
                raise InspectError(ErrorCode.UNREADABLE)
            w, h = struct.unpack(">II", data[pos + 8:pos + 16])
            if not (0 < w <= 10000 and 0 < h <= 10000):
                raise InspectError(ErrorCode.UNREADABLE)
            first = False
        if ctype == b"IEND":
            return
        pos = end
    raise InspectError(ErrorCode.UNREADABLE)  # troncato o senza IEND


def _jpeg(data: bytes) -> None:
    if not data.endswith(b"\xff\xd9") or len(data) < 128:
        raise InspectError(ErrorCode.UNREADABLE)
    # Un marcatore SOFn (dimensioni del fotogramma) deve esserci.
    if not re.search(rb"\xff[\xc0-\xc3\xc5-\xc7\xc9-\xcb\xcd-\xcf]", data[2:]):
        raise InspectError(ErrorCode.UNREADABLE)


def _pdf(data: bytes, max_pages: int) -> list[str | None]:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(io.BytesIO(data), strict=False)
        if reader.is_encrypted:
            raise InspectError(ErrorCode.UNREADABLE)
        count = len(reader.pages)
        if count == 0:
            raise InspectError(ErrorCode.UNREADABLE)
        if count > max_pages:
            raise InspectError(ErrorCode.TOO_MANY_PAGES)
        texts = [(page.extract_text() or "").strip() for page in reader.pages]
    except InspectError:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, IndexError, struct.error, OSError,
            RecursionError, ZeroDivisionError):
        raise InspectError(ErrorCode.UNREADABLE) from None
    return [t or None for t in texts]


def inspect(data: bytes, declared_mime: str, *, max_pages: int = 20) -> Inspection:
    mime = sniff(data)
    if mime is None or mime != declared_mime:
        raise InspectError(ErrorCode.UNSUPPORTED_TYPE)
    if mime == "image/png":
        _png(data)
        return Inspection(mime, [None])
    if mime == "image/jpeg":
        _jpeg(data)
        return Inspection(mime, [None])
    return Inspection(mime, _pdf(data, max_pages))


_NUMBER_ONLY = re.compile(r"^\s*[-–—]?\s*\d{1,4}\s*[-–—]?\s*$")


def chunks(text: str, max_chars: int = 600) -> list[str]:
    """Un estratto per paragrafo: le righe si uniscono finché una non chiude la frase. Il numero di pagina
    stampato (riga con il solo numero) non è un estratto."""
    out: list[str] = []
    buf: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if not line or _NUMBER_ONLY.match(line):
            if buf:
                out.append(" ".join(buf))
                buf = []
            continue
        buf.append(line)
        if line.endswith((".", "!", "?")) and len(" ".join(buf)) >= 40:
            out.append(" ".join(buf))
            buf = []
    if buf:
        out.append(" ".join(buf))
    result: list[str] = []
    for c in out:
        while len(c) > max_chars:  # paragrafo lunghissimo: si taglia all'ultimo spazio
            cut = c.rfind(" ", 0, max_chars)
            cut = cut if cut > 0 else max_chars
            result.append(c[:cut])
            c = c[cut:].strip()
        if c:
            result.append(c)
    return result


# --- metadati delle foto (Fase 7b) -------------------------------------------------------

# JPEG: APP0 (JFIF), APP2 (profilo colore) e APP14 (Adobe, trasformazione dei colori) servono a disegnare
# l'immagine; gli altri APPn (EXIF con posizione e dispositivo, XMP, IPTC) e i commenti no.
_JPEG_KEEP_APP = {0xE0, 0xE2, 0xEE}
_PNG_DROP = {b"eXIf", b"tEXt", b"zTXt", b"iTXt", b"tIME"}


def strip_metadata(data: bytes, mime: str) -> bytes:
    """Toglie da una foto i metadati che non servono a vederla: posizione GPS, data, dispositivo, testi. Il
    file deve aver già superato `inspect`. Un PDF resta com'è (limite dichiarato nel rapporto)."""
    if mime == "image/jpeg":
        return _strip_jpeg(data)
    if mime == "image/png":
        return _strip_png(data)
    return data


def _strip_jpeg(data: bytes) -> bytes:
    out = bytearray(data[:2])  # SOI
    pos = 2
    while pos + 4 <= len(data):
        if data[pos] != 0xFF:
            raise InspectError(ErrorCode.UNREADABLE)
        marker = data[pos + 1]
        if marker == 0xFF:  # riempimento tra segmenti
            pos += 1
            continue
        if marker == 0xDA:  # inizio dei dati dell'immagine: il resto si copia com'è
            out += data[pos:]
            return bytes(out)
        (length,) = struct.unpack(">H", data[pos + 2:pos + 4])
        end = pos + 2 + length
        if length < 2 or end > len(data):
            raise InspectError(ErrorCode.UNREADABLE)
        drop = (0xE0 <= marker <= 0xEF and marker not in _JPEG_KEEP_APP) or marker == 0xFE
        if not drop:
            out += data[pos:end]
        pos = end
    raise InspectError(ErrorCode.UNREADABLE)


def _strip_png(data: bytes) -> bytes:
    out = bytearray(PNG_MAGIC)
    pos = len(PNG_MAGIC)
    while pos + 12 <= len(data):
        (length,) = struct.unpack(">I", data[pos:pos + 4])
        ctype = data[pos + 4:pos + 8]
        end = pos + 12 + length
        if ctype not in _PNG_DROP:
            out += data[pos:end]
        if ctype == b"IEND":
            return bytes(out)
        pos = end
    raise InspectError(ErrorCode.UNREADABLE)
