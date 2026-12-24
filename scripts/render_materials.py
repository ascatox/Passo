"""Genera i materiali di studio sintetici (Fase 5, B15) e il loro catalogo chiuso.

Strumento di sviluppo, come render_synthetic.py: i file generati sono versionati e il loro sha256 è fissato in
synthetic/materials/materials.json. Il seed li carica in lab.synthetic_catalog con scopo MATERIAL: solo questi
file si possono caricare come fonti. Nessun testo di libri reali, nessun dato personale.

    python scripts/render_materials.py            # rigenera i file e il catalogo
    python scripts/render_materials.py --check    # verifica che i file versionati siano identici

PDF: scritto a mano, senza dipendenze, con strato di testo (Helvetica, WinAnsiEncoding) e senza date di
creazione, così è identico byte per byte a ogni esecuzione. PNG: «pagina fotografata», senza testo estraibile.
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MAT = ROOT / "synthetic" / "materials"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"

# id opaco, etichetta, sorgente testuale, file generato, numero stampato della prima pagina, materia
MATERIALS = [
    ("mat_dyn5", "Scheda sintetica · Dinamica (pp. 125–126)", "scheda-dinamica.txt", "scheda-dinamica.pdf", 125,
     "Fisica"),
    ("mat_p127", "Pagina fotografata sintetica (p. 127)", "pagina-127.txt", "pagina-127.png", 127, "Fisica"),
    ("mat_sto1", "Appunti sintetici · Storia", "appunti-storia.txt", "appunti-storia.pdf", None, "Storia"),
    ("mat_aug4", "Scheda sintetica · Dalla Repubblica ad Augusto (pp. 1–4)", "repubblica-augusto.txt",
     "repubblica-augusto.pdf", 1, "Storia"),
]
RECEIVED_ON = "2026-12-18"


def pages_of(txt: Path) -> list[list[str]]:
    """Pagine separate da «===», paragrafi separati da una riga vuota."""
    raw = txt.read_text(encoding="utf-8").split("\n===\n")
    return [[p.strip().replace("\n", " ") for p in page.split("\n\n") if p.strip()] for page in raw]


def _pdf_text(s: str) -> bytes:
    data = s.encode("cp1252")
    return data.replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)")


def render_pdf(pages: list[list[str]], first_printed: int | None) -> bytes:
    objects: list[bytes] = []

    def add(body: bytes) -> int:
        objects.append(body)
        return len(objects)

    catalog = add(b"")  # riempito alla fine
    pages_obj = add(b"")
    font = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>")
    bold = add(b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>")
    kids = []
    for index, paragraphs in enumerate(pages):
        ops = [b"BT", b"/F1 11 Tf", b"14 TL", b"60 780 Td"]
        for n, para in enumerate(paragraphs):
            heading = n == 0 and index == 0
            ops.append(b"/F2 14 Tf" if heading else b"/F1 11 Tf")
            for line in textwrap.wrap(para, 80):
                ops.append(b"(" + _pdf_text(line) + b") Tj T*")
            ops.append(b"T*")
        if first_printed is not None:
            ops += [b"ET", b"BT", b"/F1 10 Tf", b"280 40 Td", b"(" + _pdf_text(f"{first_printed + index}") + b") Tj"]
        ops.append(b"ET")
        stream = b"\n".join(ops)
        content = add(b"<< /Length %d >>\nstream\n" % len(stream) + stream + b"\nendstream")
        kids.append(add(b"<< /Type /Page /Parent %d 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 %d 0 R "
                        b"/F2 %d 0 R >> >> /Contents %d 0 R >>" % (pages_obj, font, bold, content)))
    objects[catalog - 1] = b"<< /Type /Catalog /Pages %d 0 R >>" % pages_obj
    objects[pages_obj - 1] = (b"<< /Type /Pages /Kids [" + b" ".join(b"%d 0 R" % k for k in kids)
                              + b"] /Count %d >>" % len(kids))
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
    offsets = []
    for i, body in enumerate(objects, start=1):
        offsets.append(out.tell())
        out.write(b"%d 0 obj\n" % i + body + b"\nendobj\n")
    xref = out.tell()
    out.write(b"xref\n0 %d\n0000000000 65535 f \n" % (len(objects) + 1))
    for off in offsets:
        out.write(b"%010d 00000 n \n" % off)
    out.write(b"trailer\n<< /Size %d /Root %d 0 R >>\nstartxref\n%d\n%%%%EOF\n" % (len(objects) + 1, catalog, xref))
    return out.getvalue()


def render_png(pages: list[list[str]], first_printed: int | None) -> bytes:
    from PIL import Image, ImageDraw, ImageFont

    regular = ImageFont.truetype(FONT, 22)
    img = Image.new("L", (900, 620), 250)
    draw = ImageDraw.Draw(img)
    y = 40
    for para in pages[0]:
        for line in textwrap.wrap(para, 66):
            draw.text((50, y), line, font=regular, fill=20)
            y += 32
        y += 18
    if first_printed is not None:
        draw.text((440, 580), str(first_printed), font=regular, fill=60)
    out = io.BytesIO()
    img.save(out, format="PNG", optimize=False)
    return out.getvalue()


def build() -> tuple[dict[str, bytes], dict]:
    files: dict[str, bytes] = {}
    entries = []
    for mid, label, src, name, first, subject in MATERIALS:
        pages = pages_of(MAT / src)
        data = render_pdf(pages, first) if name.endswith(".pdf") else render_png(pages, first)
        files[name] = data
        entries.append({
            "id": mid, "label": label, "file": name,
            "mime": "application/pdf" if name.endswith(".pdf") else "image/png",
            "pages": len(pages) if name.endswith(".pdf") else 1, "printed_from": first, "subject": subject,
            "received_on": RECEIVED_ON, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(),
        })
    catalog = {"schema": 1, "note": "Materiali di studio sintetici (scopo MATERIAL). Solo questi file si possono "
                                    "caricare come fonti. Nessun testo di libri reali, nessun dato personale.",
               "materials": entries}
    return files, catalog


def main() -> int:
    files, catalog = build()
    text = json.dumps(catalog, indent=2, ensure_ascii=False) + "\n"
    if "--check" in sys.argv:
        bad = [n for n, d in files.items() if not (MAT / n).exists() or (MAT / n).read_bytes() != d]
        if (MAT / "materials.json").read_text(encoding="utf-8") != text:
            bad.append("materials.json")
        for n in bad:
            print(f"{n}: diverso da quanto genera lo script")
        return 1 if bad else 0
    for name, data in files.items():
        (MAT / name).write_bytes(data)
    (MAT / "materials.json").write_text(text, encoding="utf-8")
    for e in catalog["materials"]:
        print(e["id"], e["file"], e["sha256"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
