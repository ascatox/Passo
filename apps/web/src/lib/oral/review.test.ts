import { describe, expect, it } from "vitest";
import type { OralSessionView } from "../../api/types";
import { confirmedTurns, helpText, reasonText, STATUS_WORD } from "./review";

const turn = (id: string, extra: object) => ({ id, ord: 1, role: "STUDENT", state: "CONFIRMED", revision: 3,
  confirmedRevision: 3, correctsTurnId: null, segments: [], ...extra });

describe("parole del confronto", () => {
  it("manda solo i turni confermati dell'intera risposta", () => {
    const view = { turns: [turn("b", { ord: 2 }), turn("a", { ord: 1 }), turn("c", { state: "CLOSED" }),
      turn("d", { conceptId: "aug-azio" })] } as unknown as OralSessionView;
    expect(confirmedTurns(view)).toEqual([{ turnId: "a", revision: 3 }, { turnId: "b", revision: 3 }]);
  });

  it("non usa numeri e non accusa", () => {
    for (const word of Object.values(STATUS_WORD)) expect(word).not.toMatch(/\d|errore/i);
    expect(reasonText({ status: "EXPOSED", reason: "ALL_PRESENT", selfCorrected: true })).toContain("corretto tu");
    expect(reasonText({ status: "TO_VERIFY", reason: "NUOVO", selfCorrected: false })).toBe("Preferisco non giudicare.");
  });
});

describe("aiuto avuto (CR-004 O5)", () => {
  it("non scrive niente se è andata da sola", () => {
    expect(helpText("ALONE")).toBeNull();
    expect(helpText(null)).toBeNull();
  });
  it("dice l'indizio, la soluzione vista e il dubbio", () => {
    expect(helpText("WITH_HINT")).toBe("Con un indizio.");
    expect(helpText("GUIDED")).toContain("esposizione guidata");
    expect(helpText("UNKNOWN")).toContain("non so se l'hai usato");
  });
});
