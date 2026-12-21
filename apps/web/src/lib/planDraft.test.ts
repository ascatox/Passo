import { describe, expect, it } from "vitest";
import type { PlanCandidate } from "../api/types";
import {
  clearAllPlanDrafts, clearPlanDraft, defaultChoice, droppedText, loadPlanDraft, planDraftKey, restore, savePlanDraft,
  toDraft,
} from "./planDraft";

class Mem {
  private m = new Map<string, string>();
  getItem(k: string) { return this.m.get(k) ?? null; }
  setItem(k: string, v: string) { this.m.set(k, v); }
  removeItem(k: string) { this.m.delete(k); }
  key(i: number) { return [...this.m.keys()][i] ?? null; }
  get length() { return this.m.size; }
}

const cand = (id: string, subject: string, version = 1): PlanCandidate => ({
  commitmentId: id, kind: "HOMEWORK", subject, title: "Esercizi", due: { kind: "KNOWN", date: "2026-12-23" } as never,
  deadline: "2026-12-22", suggestedMinutes: 25, version,
});

describe("bozza del piano (I1)", () => {
  const fis = cand("c1", "Fisica");
  const ing = cand("c2", "Inglese");

  it("separa utente, profilo e giorno", () => {
    expect(planDraftKey("u1", "p1", "2026-12-21")).not.toBe(planDraftKey("u2", "p1", "2026-12-21"));
    expect(planDraftKey("u1", "p1", "2026-12-21")).not.toBe(planDraftKey("u1", "p2", "2026-12-21"));
    expect(planDraftKey("u1", "p1", "2026-12-21")).not.toBe(planDraftKey("u1", "p1", "2026-12-22"));
  });

  it("riprende le quattro scelte", () => {
    const s = new Mem();
    const key = planDraftKey("u", "p", "2026-12-21");
    const choices = { c1: { include: true, minutes: 45, splittable: false }, c2: { include: false, minutes: 25, splittable: true } };
    savePlanDraft(key, toDraft(choices, [fis, ing], [{ label: "Calcio", start: "17:00", end: "18:00" }], false), s);
    const r = restore(loadPlanDraft(key, s), [fis, ing], (c) => defaultChoice(c));
    expect(r.found).toBe(true);
    expect(r.choices).toEqual(choices);
    expect(r.pinned).toEqual([{ label: "Calcio", start: "17:00", end: "18:00" }]);
    expect(r.dropped).toEqual([]);
  });

  it("scarta e segnala le scelte di impegni cambiati o non più da pianificare", () => {
    const s = new Mem();
    const key = planDraftKey("u", "p", "2026-12-21");
    const choices = { c1: { include: true, minutes: 45, splittable: false }, c2: { include: false, minutes: 25, splittable: true } };
    savePlanDraft(key, toDraft(choices, [fis, ing], [], false), s);
    const r = restore(loadPlanDraft(key, s), [cand("c1", "Fisica", 2)], (c) => defaultChoice(c));
    expect(r.choices).toEqual({ c1: { include: true, minutes: 25, splittable: true } });
    expect(r.dropped).toEqual(["Fisica", "Inglese"]);
    expect(droppedText(r.dropped)).toContain("tranne Fisica, Inglese");
  });

  it("senza bozza usa i valori proposti", () => {
    const r = restore(null, [fis], (c) => defaultChoice(c, { minutes: 30, splittable: false }));
    expect(r.found).toBe(false);
    expect(r.choices.c1).toEqual({ include: true, minutes: 30, splittable: false });
  });

  it("si cancella da sola o tutta insieme all'uscita", () => {
    const s = new Mem();
    s.setItem("altro", "x");
    savePlanDraft("passo.planDraft.u.p.2026-12-21", toDraft({}, [], [], false), s);
    savePlanDraft("passo.planDraft.u.p.2026-12-22", toDraft({}, [], [], false), s);
    clearPlanDraft("passo.planDraft.u.p.2026-12-21", s);
    expect(loadPlanDraft("passo.planDraft.u.p.2026-12-21", s)).toBeNull();
    clearAllPlanDrafts(s);
    expect(s.length).toBe(1);
    expect(loadPlanDraft("rotto", { ...s, getItem: () => "{" } as never)).toBeNull();
  });
});
