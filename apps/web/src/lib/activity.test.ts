import { describe, expect, it } from "vitest";
import { activityLabel, EMPTY_DRAFT, quickDates, toFields, typeOf } from "./activity";

describe("inserimento manuale (CR-002 I3.2)", () => {
  it("chiede materia, descrizione e quando, con un errore per campo", () => {
    const { fields, errors } = toFields(EMPTY_DRAFT);
    expect(fields).toBeNull();
    expect(Object.keys(errors).sort()).toEqual(["due", "subject", "title"]);
  });

  it("converte un'interrogazione con data da comunicare", () => {
    const { fields } = toFields({ ...EMPTY_DRAFT, typeId: "oral", subject: " Storia ", title: "Augusto", dueMode: "UNKNOWN" });
    expect(fields).toMatchObject({ kind: "EXAM", variant: "ORAL", subject: "Storia", due: { kind: "UNKNOWN" } });
  });

  it("pagine, esercizi e minuti facoltativi", () => {
    const { fields } = toFields({
      ...EMPTY_DRAFT, subject: "Matematica", title: "Esercizi", dueMode: "DATE", date: "2026-12-22",
      pagesFrom: "142", exercises: "31, 32 e 33", minutes: "40",
    });
    expect(fields).toMatchObject({ pages: { from: 142, to: 142 }, exercises: ["31", "32", "33"], estimateMinutes: 40 });
    expect(toFields({ ...EMPTY_DRAFT, subject: "M", title: "E", dueMode: "NONE", pagesFrom: "20", pagesTo: "10" })
      .errors.pages).toBeTruthy();
    expect(toFields({ ...EMPTY_DRAFT, subject: "M", title: "E", dueMode: "NONE", minutes: "2" }).errors.minutes)
      .toBeTruthy();
  });

  it("date rapide: domani, dopodomani e lunedì se domani è sabato o domenica", () => {
    expect(quickDates("2026-12-21").map((q) => q.date)).toEqual(["2026-12-22", "2026-12-23"]); // lunedì
    expect(quickDates("2026-12-25")).toEqual([ // venerdì
      { id: "tomorrow", label: "Domani", date: "2026-12-26" },
      { id: "after", label: "Dopodomani", date: "2026-12-27" },
      { id: "school", label: "Lunedì", date: "2026-12-28" },
    ]);
  });

  it("etichette dei tipi", () => {
    expect(activityLabel({ kind: "EXAM", variant: null })).toBe("Verifica");
    expect(activityLabel({ kind: "EXAM", variant: "ORAL" })).toBe("Interrogazione");
    expect(typeOf("HOMEWORK", "PROJECT").label).toBe("Progetto o ricerca");
  });
});
