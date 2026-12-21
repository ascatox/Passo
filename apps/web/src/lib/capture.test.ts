import { describe, expect, it } from "vitest";
import type { CaptureItem, CaptureView } from "../api/types";
import { confirmLabel, deferredNote, headline, moveRange, outcomeText, shortDay, whenLabel } from "./capture";

function item(p: Partial<CaptureItem>): CaptureItem {
  return {
    id: "p1", action: "CREATE", state: "READY", kind: "HOMEWORK", oral: null, subject: "Fisica", title: "Esercizi",
    due: { kind: "KNOWN", date: "2026-12-15" }, pages: null, exercises: null, reasons: [], provenance: {},
    quote: null, messageSeq: 1, target: null, duplicateOf: null, selected: true, ...p,
  };
}

function view(items: CaptureItem[]): CaptureView {
  return {
    id: "c", state: "REVIEW", revision: 1, referenceAt: "", items, question: null, questionsLeft: 0, notices: [],
    messages: [], selectedIds: items.filter((i) => i.selected).map((i) => i.id), outcome: null, appliedAt: null,
    updatedAt: "",
  };
}

describe("pannello Aggiungi", () => {
  it("scrive giorno e data assoluta", () => {
    expect(shortDay("2026-12-15")).toBe("Mar 15 dic");
    expect(whenLabel({ kind: "UNKNOWN" })).toBe("Data da comunicare");
    expect(moveRange({ kind: "KNOWN", date: "2026-12-15" }, { kind: "KNOWN", date: "2026-12-17" }))
      .toBe("dal 15 al 17 dicembre");
  });

  it("il pulsante dice tutte le operazioni", () => {
    const v = view([item({ id: "p1" }), item({ id: "p2" }), item({ id: "p3", action: "MOVE", selected: false })]);
    expect(confirmLabel(v, new Set(["p1", "p2"]))).toBe("Conferma e aggiungi 2 attività");
    expect(confirmLabel(v, new Set(["p1", "p2", "p3"]))).toBe("Aggiungi 2 e sposta 1");
    expect(confirmLabel(v, new Set(["p3"]))).toBe("Conferma spostamento");
    expect(confirmLabel(view([item({ kind: "EXAM" })]), new Set(["p1"]))).toBe("Aggiungi la verifica");
  });

  it("caso B: la verifica si aggiunge, gli esercizi restano da chiarire", () => {
    const v = view([item({ id: "p1", kind: "EXAM" }),
      item({ id: "p2", state: "NEEDS_CLARIFICATION", exercises: ["31", "32"], due: { kind: "UNKNOWN" }, selected: false })]);
    expect(confirmLabel(v, new Set(["p1"]))).toBe("Aggiungi la verifica");
    expect(deferredNote(v)).toBe("Gli esercizi resteranno in Da chiarire.");
    expect(confirmLabel(v, new Set())).toBe("Conserva per dopo");
  });

  it("niente pulsante vuoto se è già tutto in agenda", () => {
    const v = view([item({ state: "DUPLICATE", selected: false })]);
    expect(confirmLabel(v, new Set())).toBeNull();
    expect(headline(v)).toBe("È già tutto in agenda.");
  });

  it("riassume l'esito", () => {
    expect(headline(view([item({ id: "p1" }), item({ id: "p2" }), item({ id: "p3" })])))
      .toBe("Ho trovato tre attività. Le aggiungo all'agenda?");
    expect(outcomeText({ created: 3, completed: 0, moved: 1, duplicates: 2, deferred: 1, commitmentIds: [] }))
      .toBe("3 attività aggiunte · 1 impegno spostato · 2 già presenti · 1 da chiarire");
  });
});

describe("I6 · collegamento di pagine e conflitti", () => {
  it("il pulsante dice anche i collegamenti", () => {
    const link = item({ id: "p2", action: "LINK", kind: "EXAM", pages: { from: 125, to: 148 }, selected: true });
    const v = view([item({ id: "p1" }), link]);
    expect(confirmLabel(v, new Set(["p1", "p2"]))).toBe("Aggiungi 1 e collega 1");
    expect(confirmLabel(v, new Set(["p2"]))).toBe("Collega le pagine");
    expect(headline(view([{ ...link, selected: false }]))).toBe("Sono pagine di studio, non compiti: le collego alla verifica?");
  });

  it("l'esito dice le pagine collegate", () => {
    expect(outcomeText({ created: 0, completed: 0, moved: 0, linked: 1, duplicates: 0, deferred: 0, commitmentIds: [] }))
      .toBe("pagine collegate a 1 verifica");
  });
});
