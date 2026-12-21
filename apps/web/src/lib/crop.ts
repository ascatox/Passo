import type { BBox } from "../api/types";

/**
 * Ritaglio di evidenza (B18): riquadro della citazione allargato del 20% (10% per lato) e tenuto dentro la
 * pagina. null se il riquadro manca o è incoerente: in quel caso si mostra la pagina intera.
 */
export function cropBox(b: BBox | null | undefined, enlarge = 0.2): BBox | null {
  if (!b) return null;
  const ok = [b.x, b.y, b.w, b.h].every((v) => Number.isFinite(v)) && b.w > 0 && b.h > 0 && b.x >= 0 && b.y >= 0
    && b.x + b.w <= 1.0001 && b.y + b.h <= 1.0001;
  if (!ok) return null;
  const dx = (b.w * enlarge) / 2;
  const dy = (b.h * enlarge) / 2;
  const x = Math.max(0, b.x - dx);
  const y = Math.max(0, b.y - dy);
  return { x, y, w: Math.min(1, b.x + b.w + dx) - x, h: Math.min(1, b.y + b.h + dy) - y };
}

/**
 * Posizione dell'immagine intera dentro un contenitore che mostra solo il ritaglio (percentuali CSS).
 * Il contenitore non supera la dimensione naturale del ritaglio: il testo resta alla scala del documento.
 */
export function cropStyle(c: BBox, imageWidth: number, imageHeight: number) {
  const w = Math.round(c.w * imageWidth * 1000) / 1000;
  const h = Math.round(c.h * imageHeight * 1000) / 1000;
  return {
    // Altezza al massimo 2,5 rem: una parola breve non diventa un titolo enorme accanto al campo.
    container: { aspectRatio: `${w} / ${h}`, width: `min(100%, ${w}px, ${Math.round((w / h) * 250) / 100}rem)` },
    image: { width: `${100 / c.w}%`, left: `${(-c.x / c.w) * 100}%`, top: `${(-c.y / c.h) * 100}%` },
  };
}
