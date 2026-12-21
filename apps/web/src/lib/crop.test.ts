import { describe, expect, it } from "vitest";
import { cropBox, cropStyle } from "./crop";

describe("ritaglio di evidenza", () => {
  it("allarga del 20% restando nella pagina", () => {
    const c = cropBox({ x: 0.5, y: 0.5, w: 0.2, h: 0.1 })!;
    expect(c.x).toBeCloseTo(0.48);
    expect(c.y).toBeCloseTo(0.49);
    expect(c.w).toBeCloseTo(0.24);
    expect(c.h).toBeCloseTo(0.12);
    const edge = cropBox({ x: 0, y: 0.95, w: 0.5, h: 0.05 })!;
    expect(edge.x).toBe(0);
    expect(edge.y + edge.h).toBeLessThanOrEqual(1);
  });
  it("riquadro assente o incoerente: pagina intera", () => {
    expect(cropBox(null)).toBeNull();
    expect(cropBox({ x: 0.9, y: 0.1, w: 0.3, h: 0.1 })).toBeNull();
    expect(cropBox({ x: 0.1, y: 0.1, w: 0, h: 0.1 })).toBeNull();
    expect(cropBox({ x: Number.NaN, y: 0.1, w: 0.1, h: 0.1 })).toBeNull();
  });
  it("posiziona l'immagine per mostrare solo il ritaglio", () => {
    const s = cropStyle({ x: 0.25, y: 0.5, w: 0.5, h: 0.25 }, 900, 620);
    expect(s.image).toEqual({ width: "200%", left: "-50%", top: "-200%" });
    expect(s.container).toEqual({ aspectRatio: "450 / 155", width: "min(100%, 450px, 7.26rem)" });
  });
});
