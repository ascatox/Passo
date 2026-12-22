import { describe, expect, it } from "vitest";
import { expiryLabel, needsShrink, NOTICE, NOTICE_VERSION } from "./documents";

describe("documenti veri (Fase 7b)", () => {
  it("nota informativa con versione e voci essenziali", () => {
    expect(NOTICE_VERSION).toMatch(/^\d{4}-\d{2}-\d{2}\.\d+$/);
    const all = NOTICE.map((n) => n.text).join(" ");
    expect(all).toContain("30 giorni");
    expect(all).toContain("Zero Data Retention");
    expect(all).toContain("password");
  });

  it("data di cancellazione in italiano", () => {
    expect(expiryLabel("2027-01-21T10:00:00Z")).toBe("si cancella da solo il 21 gennaio");
    expect(expiryLabel(null)).toBe("");
  });

  it("riduce le foto, non i PNG né i PDF", () => {
    expect(needsShrink({ type: "image/jpeg", name: "IMG_0001.JPG" })).toBe(true);
    expect(needsShrink({ type: "", name: "IMG_0002.HEIC" })).toBe(true);
    expect(needsShrink({ type: "image/png", name: "schermata.png" })).toBe(false);
    expect(needsShrink({ type: "application/pdf", name: "circolare.pdf" })).toBe(false);
  });
});
