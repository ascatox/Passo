import { describe, expect, it } from "vitest";
import type { PlanBlock, PlanView } from "../api/types";
import { carryText, durationLabel, summary, taskStatus, changeText, issueText, itemOrder, move, nowHHMM, reasonText, todayIso } from "./plan";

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

describe("riepilogo del piano (Piano UX I3)", () => {
  const b = (seq: number, type: PlanBlock["type"], start: string, end: string, minutes: number, id: string | null = null,
    label: string | null = null): PlanBlock => ({
    seq, type, start, end, minutes, commitmentId: id, label, reason: null, deadline: null, state: "PENDING",
    actualStart: null, actualEnd: null,
  });

  it("primo compito, durata con pause, ora di fine; margine escluso", () => {
    const s = summary([b(1, "WORK", "15:00:00", "15:25:00", 25, "a", "Fisica"), b(2, "BREAK", "15:25:00", "15:30:00", 5),
      b(3, "WORK", "15:30:00", "15:55:00", 25, "b", "Storia"), b(4, "MARGIN", "15:55:00", "16:05:00", 10)]);
    expect(s.first?.label).toBe("Fisica");
    expect(s).toMatchObject({ minutes: 55, start: "15:00", end: "15:55", tasks: 2 });
    expect(summary([]).first).toBeNull();
  });

  it("durate leggibili", () => {
    expect(durationLabel(55)).toBe("55 minuti");
    expect(durationLabel(60)).toBe("1 ora");
    expect(durationLabel(125)).toBe("2 ore e 5 minuti");
  });
});

describe("stato dei compiti (Piano UX I5)", () => {
  const b = (seq: number, id: string, state: PlanBlock["state"]): PlanBlock => ({
    seq, type: "WORK", start: "15:00:00", end: "15:25:00", minutes: 25, commitmentId: id, label: id, reason: null,
    deadline: null, state, actualStart: null, actualEnd: null,
  });
  const plan = (blocks: PlanBlock[], carry: PlanView["carry"] = []) => ({ blocks, carry }) as unknown as PlanView;

  it("un compito diviso in blocchi conta una volta", () => {
    const t = taskStatus(plan([b(1, "Fisica", "DONE"), b(2, "Fisica", "PENDING"), b(3, "Storia", "DONE")]));
    expect(t).toMatchObject({ total: 2, done: ["Storia"], open: ["Fisica"], skipped: [] });
  });

  it("distingue saltati e rinviati; «fatto» solo se tutti i blocchi lo sono", () => {
    const t = taskStatus(plan([b(1, "Matematica", "SKIPPED"), b(2, "Fisica", "DONE"), b(3, "Fisica", "SKIPPED")],
      [{ commitmentId: "x", label: "Inglese", minutes: 25, deadline: null, suggestedDay: null }]));
    expect(t).toMatchObject({ total: 2, done: [], skipped: ["Matematica", "Fisica"], postponed: ["Inglese"] });
  });
});
