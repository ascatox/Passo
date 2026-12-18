import { describe, expect, it } from "vitest";
import type { PlanBlock } from "../api/types";
import { carryText, changeText, issueText, itemOrder, move, nowHHMM, reasonText, todayIso } from "./plan";

const work = (id: string, extra: Partial<PlanBlock> = {}): PlanBlock => ({
  seq: 1, start: "15:00:00", end: "15:25:00", minutes: 25, type: "WORK", commitmentId: id, label: id, reason: null,
  deadline: null, state: "PENDING", actualStart: null, actualEnd: null, ...extra,
});

describe("piano in italiano", () => {
  it("spiega il motivo dell'ordine", () => {
    expect(reasonText(work("f", { reason: "EARLIEST_DEADLINE", deadline: "2026-12-14" })))
      .toBe("Scade prima: entro lunedì 14 dicembre 2026");
    expect(reasonText(work("s", { reason: "NO_DEADLINE" }))).toBe("Senza scadenza: dopo le attività che scadono");
    expect(reasonText(work("s", { reason: "USER_ORDER" }))).toBe("Ordine scelto da te");
  });
  it("descrive cosa cambia nel T03", () => {
    expect(changeText({ type: "SHORTENED", label: "Storia", minutes: 10, before: [{ start: "16:00:00", end: "16:20:00" }],
      after: [{ start: "16:20:00", end: "16:30:00" }] })).toBe("Storia: 16:20–16:30, 10 minuti in meno oggi.");
    expect(changeText({ type: "BREAKS", before: [{ start: "15:55:00", end: "16:00:00" }],
      after: [{ start: "16:15:00", end: "16:20:00" }] })).toBe("Pause: 16:15–16:20 (prima 15:55–16:00).");
    expect(changeText({ type: "MARGIN_CONSUMED", minutes: 10, before: [], after: [] }))
      .toBe("Margine di fine giornata usato: 10 minuti.");
  });
  it("propone il residuo solo entro la scadenza", () => {
    expect(carryText({ commitmentId: "s", label: "Storia", minutes: 10, deadline: "2026-12-18", suggestedDay: "2026-12-18" }))
      .toBe("Storia: 10 minuti da recuperare. Proposta: venerdì 18 dicembre 2026.");
    expect(carryText({ commitmentId: "s", label: "Storia", minutes: 15, deadline: "2026-12-17", suggestedDay: null }))
      .toBe("Storia: 15 minuti da recuperare. Non c'è tempo libero entro la scadenza (giovedì 17 dicembre 2026).");
    expect(issueText({ code: "DEADLINE_CONFLICT", commitmentId: "s", label: "Storia" }, new Set(["s"]))).toBeNull();
    expect(issueText({ code: "BREAK_NOT_PLACED", minutes: 5 }, new Set())).toBe("Non c'è spazio per una pausa di 5 minuti.");
  });
  it("riordina senza perdere elementi", () => {
    expect(itemOrder([work("b"), work("a"), work("b")], ["a", "b", "c"])).toEqual(["b", "a", "c"]);
    expect(move(["a", "b", "c"], 2, -1)).toEqual(["a", "c", "b"]);
    expect(move(["a", "b", "c"], 0, -1)).toEqual(["a", "b", "c"]);
  });
  it("usa data e ora locali, a passi di 5 minuti", () => {
    const d = new Date(2026, 11, 17, 16, 18);
    expect(todayIso(d)).toBe("2026-12-17");
    expect(nowHHMM(d)).toBe("16:15");
  });
});
