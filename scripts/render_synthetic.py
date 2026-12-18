"""Genera le PNG sintetiche del catalogo a partire dalle trascrizioni .txt.

Strumento di sviluppo: le PNG generate sono versionate nel repository e il loro
sha256 è fissato in synthetic/catalog.json. Rigenerarle cambia l'hash e richiede
di aggiornare il catalogo (python scripts/render_synthetic.py --update-catalog).
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

ROOT = Path(__file__).resolve().parent.parent
SYN = ROOT / "synthetic"
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"
FONT_BOLD = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def render(txt: Path, png: Path) -> None:
    lines = [ln.rstrip() for ln in txt.read_text(encoding="utf-8").splitlines()]
    img = Image.new("RGB", (900, 620), (252, 252, 248))
    d = ImageDraw.Draw(img)
    regular = ImageFont.truetype(FONT, 24)
    bold = ImageFont.truetype(FONT_BOLD, 26)
    small = ImageFont.truetype(FONT, 18)
    d.rectangle([20, 20, 880, 600], outline=(170, 170, 160), width=2)
    y = 50
    for i, ln in enumerate(lines):
        if not ln:
            continue
        font = bold if i == 0 else (small if i in (1, len(lines) - 1) else regular)
        color = (90, 90, 90) if font is small else (25, 36, 66)
        d.text((50, y), ln, font=font, fill=color)
        y += 58
    img.save(png, format="PNG", optimize=False)


def main() -> None:
    catalog_path = SYN / "catalog.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    for case in catalog["cases"]:
        stem = case["file"].removesuffix(".png")
        render(SYN / f"{stem}.txt", SYN / case["file"])
        case["sha256"] = hashlib.sha256((SYN / case["file"]).read_bytes()).hexdigest()
        print(case["id"], case["file"], case["sha256"])
    if "--update-catalog" in sys.argv:
        catalog_path.write_text(json.dumps(catalog, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
