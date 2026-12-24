import { readFileSync } from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import type { SessionEventIn } from "../api/types";
import { fold, initial } from "./study";

// Stessi casi di services/core/tests/test_study.py: client e server devono dare lo stesso stato.
const HERE = path.dirname(fileURLToPath(import.meta.url));
const vectors = JSON.parse(readFileSync(
  path.resolve(HERE, "../../../../packages/contracts/fixtures/study_replay.json"), "utf-8"));

function events(raw: Record<string, string>[]): SessionEventIn[] {
  const date = (vectors.startedAt as string).slice(0, 10);
  return raw.map((e, k) => ({ ...e, eventId: `e${k}`, seq: k, at: `${date}T${e.at}+01:00` }) as SessionEventIn);
}

describe("sessione di studio: casi condivisi con il server", () => {
  for (const c of vectors.cases) {
    it(c.name, () => {
      const s = fold(vectors.steps, initial(vectors.steps, vectors.startedAt), events(c.events), vectors.gapS);
      expect(Math.trunc(s.activeSeconds!)).toBe(c.expect.activeSeconds);
      expect({
        state: s.state, currentStepId: s.currentStepId, stepsDone: s.stepsDone,
        openedHelps: s.openedHelps.map((h) => [h.stepId, h.kind]),
        visibleHelp: s.visibleHelp ? [s.visibleHelp.stepId, s.visibleHelp.kind] : null,
      }).toEqual({
        state: c.expect.state, currentStepId: c.expect.currentStepId, stepsDone: c.expect.stepsDone,
        openedHelps: c.expect.openedHelps, visibleHelp: c.expect.visibleHelp,
      });
    });
  }

  it("le note: vale l'ultima scrittura, una nota vuota si cancella", () => {
    const steps = vectors.steps as string[];
    const s = fold(steps, initial(steps), events([
      { type: "NOTE_SAVED", at: "15:01:00", noteId: "n1", noteKind: "PRIVATE", body: "prima" },
      { type: "NOTE_SAVED", at: "15:02:00", noteId: "n1", noteKind: "PRIVATE", body: "dopo" },
      { type: "NOTE_SAVED", at: "15:03:00", noteId: "n2", noteKind: "QUESTION", body: "  " },
    ]));
    expect(s.notes.map((n) => [n.id, n.body])).toEqual([["n1", "dopo"]]);
  });

  it("una nota salvata da un indizio tiene le fonti citate anche se riscritta", () => {
    const steps = vectors.steps as string[];
    const s = fold(steps, initial(steps), events([
      { type: "NOTE_SAVED", at: "15:01:00", noteId: "n1", noteKind: "PRIVATE", body: "indizio", sourceIds: ["s1"] } as never,
      { type: "NOTE_SAVED", at: "15:02:00", noteId: "n1", noteKind: "PRIVATE", body: "indizio e mio commento" },
    ]));
    expect(s.notes.map((n) => [n.id, n.sourceIds])).toEqual([["n1", ["s1"]]]);
  });

  // CR-003 I8 · AL05: il dispositivo conta come il server, ma non corregge: la soluzione non esce dal core.
  const steps = vectors.steps as string[];
  const tried = (at: string, attempt: object) => ({ type: "ATTEMPT_SAVED", at, attempt }) as never;

  it("tentativi: lo stesso id rettifica, un id nuovo aggiunge, anche a sessione conclusa", () => {
    const s = fold(steps, initial(steps), events([
      { type: "FINISH", at: "15:01:00" },
      tried("15:02:00", { attemptId: "a1", answer: "100 m/s²" }),
      tried("15:03:00", { attemptId: "a1", answer: " 4 m/s² " }),
      tried("15:04:00", { attemptId: "a2", answer: "5 m/s²" }),
    ]));
    expect(s.attempts?.map((a) => [a.id, a.ordinal, a.answer, a.pending, a.outcome])).toEqual([
      ["a1", 1, "4 m/s²", true, "NOT_ASSESSED"], ["a2", 2, "5 m/s²", true, "NOT_ASSESSED"]]);
    expect(s.state).toBe("COMPLETED");
  });

  it("cambiare solo «come ci sei arrivato» non cancella la correzione ricevuta; cambiare risposta sì", () => {
    const [graded] = fold(steps, initial(steps), events([tried("15:01:00", { attemptId: "a1", answer: "4 m/s²" })])).attempts!;
    const from = { ...initial(steps), attempts: [{ ...graded!, outcome: "CORRECT" as const, assessedBy: "RUBRIC" as const, pending: undefined }] };
    const how = fold(steps, from, events([tried("15:02:00", { attemptId: "a1", answer: "4 m/s²", autonomy: "ALONE" })]));
    expect(how.attempts?.[0]).toMatchObject({ outcome: "CORRECT", autonomy: "ALONE" });
    expect(how.attempts?.[0]?.pending).toBeFalsy();
    const other = fold(steps, from, events([tried("15:02:00", { attemptId: "a1", answer: "5 m/s²" })]));
    expect(other.attempts?.[0]).toMatchObject({ outcome: "NOT_ASSESSED", assessedBy: null, pending: true });
  });
});
