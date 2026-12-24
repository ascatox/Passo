import { describe, expect, it } from "vitest";
import type { OralSegmentView, OralTurnView } from "../../api/types";
import { fragments, names, dates, negations } from "./highlight";
import { changes, confirmBlock, type LocalSegment, rows, startOf, turnText, uncertainOf, sentences } from "./model";

const words = (text: string, spans: { from: number; to: number }[]) => spans.map((s) => text.slice(s.from, s.to));

const seg = (over: Partial<OralSegmentView>): OralSegmentView => ({
  id: "a", ord: 0, startedMs: 0, durationMs: 1000, state: "DONE", errorCode: null, text: "Ad Asio vinse.",
  uncertain: [{ from: 3, to: 7 }], unresolved: false, edited: false, pieces: [{ startMs: 400, endMs: 900, from: 0, to: 14 }],
  ...over,
});
const turn = (segments: OralSegmentView[]): OralTurnView => ({
  id: "t", ord: 0, role: "STUDENT", state: "CLOSED", revision: 1, confirmedRevision: null, correctsTurnId: null, segments,
});
const local = (id: string, ord: number) => ({ id, ord, url: "", durationMs: 1000 }) as LocalSegment;

describe("evidenziazione per la rilettura", () => {
  const text = "Nel 31 avanti Cristo Ottaviano non perse ad Azio. Poi Antonio scappò senza navi.";

  it("nomi: le parole di inizio frase comuni non contano", () => {
    expect(words(text, names(text))).toEqual(["Ottaviano", "Azio", "Antonio"]);
  });
  it("date: anni, giorni e secoli", () => {
    expect(words(text, dates(text))).toEqual(["31 avanti Cristo"]);
    const other = "Il 15 marzo 44 a.C. e nel I secolo, poi 27 a.C.";
    expect(words(other, dates(other))).toEqual(["15 marzo 44 a.C.", "I secolo", "27 a.C."]);
  });
  it("negazioni, anche con l'apostrofo vicino", () => {
    expect(words(text, negations(text))).toEqual(["non", "senza"]);
    expect(words("Non c'è nessuno né mai", negations("Non c'è nessuno né mai"))).toEqual(["Non", "nessuno", "né", "mai"]);
    expect(negations("nonno e Nola")).toEqual([]);
  });
  it("i frammenti ricompongono il testo e tengono insieme le etichette", () => {
    const parts = fragments("Ad Asio non.", [{ from: 3, to: 7 }, { from: 50, to: 60 }]);
    expect(parts.map((p) => p.text).join("")).toBe("Ad Asio non.");
    expect(parts.find((p) => p.text === "Asio")?.kinds).toEqual(["uncertain", "name"]);
    expect(parts.find((p) => p.text === "non")?.kinds).toEqual(["negation"]);
  });
});

describe("segmenti e correzioni", () => {
  it("l'ordine è quello dei segmenti, qualunque sia l'arrivo, e l'audio resta accanto al suo testo", () => {
    const r = rows([local("b", 1), local("a", 0), local("c", 2)], turn([seg({ id: "b", ord: 1 }), seg({ id: "a" })]));
    expect(r.map((x) => [x.id, !!x.local, !!x.server])).toEqual([["a", true, true], ["b", true, true], ["c", true, false]]);
    expect(turnText(turn([seg({ id: "b", ord: 1, text: "due" }), seg({ text: "uno" })]))).toBe("uno due");
  });
  it("si mandano solo le modifiche vere; il testo corretto non ha più punti incerti", () => {
    const t = turn([seg({}), seg({ id: "b", ord: 1, text: "Bene." })]);
    expect(changes(t, { a: { text: "Ad Asio vinse." }, b: {} })).toEqual([]);
    expect(changes(t, { a: { text: "Ad Azio vinse." } })).toEqual([{ id: "a", text: "Ad Azio vinse.", unresolved: false }]);
    expect(changes(t, { b: { unresolved: true } })).toEqual([{ id: "b", text: "Bene.", unresolved: true }]);
    expect(uncertainOf(t.segments[0], {})).toHaveLength(1);
    expect(uncertainOf(t.segments[0], { a: { text: "Ad Azio vinse." } })).toEqual([]);
    expect(startOf(t.segments[0], 3)).toBe(400);
  });
  it("si conferma solo con la trascrizione finita, senza buchi e con un testo", () => {
    expect(confirmBlock(turn([seg({ state: "RUNNING", text: null })]), {}, "")).toBe("TRANSCRIBING");
    expect(confirmBlock(turn([seg({}), seg({ id: "b", state: "FAILED", text: null })]), {}, "")).toBe("FAILED_PARTS");
    expect(confirmBlock(turn([seg({ state: "FAILED", text: null })]), { a: { text: "scritto" } }, "")).toBeNull();
    expect(confirmBlock(turn([seg({ text: "" })]), {}, "")).toBe("EMPTY");
    expect(confirmBlock(null, {}, "")).toBe("EMPTY");
    expect(confirmBlock(null, {}, "a mano")).toBeNull();
  });
});

describe("sentences", () => {
  it("tiene il titolo da parte e non spezza «a.C.» o «d.C.»", () => {
    const page = "Dalla Repubblica ad Augusto\nNel 43 a.C. Ottaviano, Antonio e Lepido formarono il secondo\n"
      + "triumvirato. Augusto morì nel 14 d.C. e gli succedette Tiberio.";
    expect(sentences(page)).toEqual(["Dalla Repubblica ad Augusto",
      "Nel 43 a.C. Ottaviano, Antonio e Lepido formarono il secondo triumvirato.",
      "Augusto morì nel 14 d.C. e gli succedette Tiberio."]);
  });
});
