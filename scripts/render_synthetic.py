"""Genera le PNG sintetiche del catalogo dalle trascrizioni .txt e misura i riquadri delle citazioni.

Strumento di sviluppo: le PNG generate sono versionate nel repository e il loro sha256 è fissato in
synthetic/catalog.json. Rigenerarle cambia l'hash e richiede di aggiornare il catalogo
(python scripts/render_synthetic.py --update-catalog).

L01 / B18: `--bbox` misura, con la stessa impaginazione usata per disegnare le PNG, il riquadro di ogni
citazione dei replay (`*.replay.json`) e lo scrive nel campo `bbox` delle evidenze (frazioni 0–1 della
pagina). `--check` verifica senza scrivere: PNG identiche byte per byte e riquadri aggiornati.
"""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SYN = ROOT / "synthetic"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
SIZE = (900, 620)
LEFT = 50


@dataclass(frozen=True)
class Line:
    text: str
    y: int
    font: ImageFont.FreeTypeFont
    color: tuple[int, int, int]


def layout(txt: Path) -> list[Line]:
    lines = [ln.rstrip() for ln in txt.read_text(encoding="utf-8").splitlines()]
    regular = ImageFont.truetype(FONT, 24)
    bold = ImageFont.truetype(FONT_BOLD, 26)
    small = ImageFont.truetype(FONT, 18)
    out, y = [], 50
    for i, ln in enumerate(lines):
        if not ln:
            continue
        font = bold if i == 0 else (small if i in (1, len(lines) - 1) else regular)
        color = (90, 90, 90) if font is small else (25, 36, 66)
        out.append(Line(ln, y, font, color))
        y += 58
    return out


def render(txt: Path, png: Path) -> None:
    img = Image.new("RGB", SIZE, (252, 252, 248))
    d = ImageDraw.Draw(img)
    d.rectangle([20, 20, 880, 600], outline=(170, 170, 160), width=2)
    for ln in layout(txt):
        d.text((LEFT, ln.y), ln.text, font=ln.font, fill=ln.color)
    img.save(png, format="PNG", optimize=False)


def quote_bbox(txt: Path, quote: str) -> dict[str, float]:
    """Riquadro della prima riga che contiene la citazione, in frazioni della pagina."""
    d = ImageDraw.Draw(Image.new("RGB", SIZE))
    for ln in layout(txt):
        idx = ln.text.find(quote)
        if idx < 0:
            continue
        x0 = LEFT + ln.font.getlength(ln.text[:idx])
        x1 = LEFT + ln.font.getlength(ln.text[: idx + len(quote)])
        _, top, _, bottom = d.textbbox((LEFT, ln.y), ln.text, font=ln.font)
        w, h = SIZE
        return {"x": round(x0 / w, 4), "y": round(top / h, 4), "w": round((x1 - x0) / w, 4),
                "h": round((bottom - top) / h, 4)}
    raise SystemExit(f"citazione non trovata in {txt.name}: {quote!r}")


def measured_replay(case: dict) -> dict:
    replay = json.loads((SYN / case["replay"]).read_text(encoding="utf-8"))
    txt = SYN / case["transcript"]
    for draft in replay["drafts"]:
        for field in draft.values():
            if isinstance(field, dict):
                for ev in field.get("evidence", []):
                    ev["bbox"] = quote_bbox(txt, ev["quote"])
    return replay


def main() -> int:
    catalog_path = SYN / "catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    check = "--check" in sys.argv
    failures = 0
    for case in catalog["cases"]:
        stem = case["file"].removesuffix(".png")
        target = SYN / case["file"]
        if check:
            tmp = SYN / f".{stem}.check.png"
            render(SYN / f"{stem}.txt", tmp)
            same = tmp.read_bytes() == target.read_bytes()
            tmp.unlink()
            if not same:
                print(f"{case['id']}: PNG diversa dall'impaginazione corrente")
                failures += 1
        elif "--bbox" not in sys.argv:
            render(SYN / f"{stem}.txt", target)
            case["sha256"] = hashlib.sha256(target.read_bytes()).hexdigest()
            print(case["id"], case["file"], case["sha256"])
        if "--bbox" in sys.argv or check:
            replay = measured_replay(case)
            text = json.dumps(replay, indent=2, ensure_ascii=False) + "\n"
            if check:
                if json.loads((SYN / case["replay"]).read_text(encoding="utf-8")) != replay:
                    print(f"{case['id']}: riquadri del replay non aggiornati (--bbox)")
                    failures += 1
            else:
                (SYN / case["replay"]).write_text(text, encoding="utf-8")
                print(case["id"], case["replay"], "riquadri misurati")
    if "--update-catalog" in sys.argv:
        catalog_path.write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
