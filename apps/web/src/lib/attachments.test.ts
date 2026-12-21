import { describe, expect, it } from "vitest";
import { attachmentProblem, attachmentSummary, classify, MAX_BYTES, room } from "./attachments";

describe("allegati", () => {
  it("accetta foto (anche HEIC dell'iPad) e PDF, rifiuta il resto", () => {
    expect(classify({ name: "IMG_0042.HEIC", type: "", size: 3_000_000 })).toBe("IMAGE");
    expect(classify({ name: "registro.png", type: "image/png", size: 200_000 })).toBe("IMAGE");
    expect(classify({ name: "circolare.pdf", type: "application/pdf", size: 900_000 })).toBe("PDF");
    expect(classify({ name: "audio.m4a", type: "audio/mp4", size: 10 })).toEqual({ name: "audio.m4a", reason: "non è una foto né un PDF" });
    expect(classify({ name: "grosso.pdf", type: "application/pdf", size: MAX_BYTES + 1 })).toMatchObject({ reason: "è più grande di 5 MB" });
  });

  it("al massimo sei allegati", () => {
    expect(room(0, 3)).toBe(3);
    expect(room(5, 3)).toBe(1);
    expect(room(6, 1)).toBe(0);
  });

  it("riassume e spiega in parole semplici", () => {
    expect(attachmentSummary(["IMAGE", "IMAGE", "PDF"])).toBe("2 immagini e 1 PDF");
    expect(attachmentSummary(["IMAGE"])).toBe("1 immagine");
    expect(attachmentProblem("TOO_MANY_PAGES")).toBe("ha più di 10 pagine");
    expect(attachmentProblem(null)).toBe("non si legge");
  });
});
