import { describe, expect, it } from "vitest";
import type { AttemptView } from "../api/types";
import { dayText, resend } from "./attempt";

describe("prossimo passo", () => {
  it("il giorno proposto si legge come oggi, domani o data; uno passato è oggi", () => {
    const today = new Date(2026, 11, 31, 23, 30);
    expect(dayText("2026-12-31", today)).toBe("oggi");
    expect(dayText("2026-12-20", today)).toBe("oggi");
    expect(dayText("2027-01-01", today)).toBe("domani");
    expect(dayText("2027-01-03", today)).toContain("3");
  });

  it("cambiare risposta cancella la conferma dell'errore, cambiare l'aiuto no", () => {
    const a = { id: "a1", answer: "100 m/s²", autonomy: "ALONE", tools: [], usedHelps: [], helpedByPerson: false,
      timeZone: "Europe/Rome", errorConfirmed: true } as unknown as AttemptView;
    expect(resend(a, { autonomy: "WITH_HINT" }).errorConfirmed).toBe(true);
    expect(resend(a, { answer: "4 m/s²" }).errorConfirmed).toBeUndefined();
  });
});
