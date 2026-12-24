import { describe, expect, it } from "vitest";
import type { TrainingPlace } from "../api/types";
import { fold, initial, type LocalAttempt, type LocalSession } from "./study";
import { elapsed, leftText, placeText, wentWell } from "./training";

const STEPS = ["mostro", "insieme", "provo"];
const T0 = "2026-12-23T15:00:00.000Z";
const at = (s: number) => new Date(Date.parse(T0) + s * 1000).toISOString();
const ev = (s: number, type: string, more = {}) => ({ eventId: `e${s}`, seq: s, at: at(s), type, ...more }) as never;
const beats = (from: number, to: number) => Array.from({ length: (to - from) / 30 }, (_, i) => ev(from + 30 * (i + 1), "HEARTBEAT"));
const answered = (stepId: string, outcome: string, autonomy = "UNKNOWN") => ({ stepId, outcome, autonomy }) as LocalAttempt;

describe("allenamento 3-8-4", () => {
  it("AL11 · pausa al minuto 6: il tempo in pausa non consuma il blocco", () => {
    const paused = fold(STEPS, initial(STEPS, T0), [...beats(0, 360), ev(360, "PAUSE", { reason: "USER" })]);
    expect(elapsed(paused, Date.parse(at(4000)))).toBe(360);
    const back = fold(STEPS, paused, [ev(4000, "RESUME"), ...beats(4000, 4060)]);
    expect(elapsed(back, Date.parse(at(4070)))).toBe(430);
    expect(elapsed(back, Date.parse(at(9000)))).toBe(420); // dispositivo fermo senza segnali: non si conta
  });

  it("dice dove sta e quanto resta al compito", () => {
    const place: TrainingPlace = { start: "15:00:00", end: "15:15:00", planId: "p", blockSeq: 1, blockLabel: "Fisica", leftMinutes: 10 };
    expect(placeText(place, 15)).toBe("Usa 15 minuti del blocco «Fisica» delle 15:00. Ne restano 10 per il compito. Il piano non cambia.");
    expect(leftText({ place, minutes: 15, usedMinutes: 15 })).toBe("Del blocco «Fisica» restano 10 minuti per il compito.");
    expect(leftText({ place, minutes: 15, usedMinutes: 6 })).toContain("restano 19 minuti");
    expect(leftText({ place, minutes: 15, usedMinutes: 40 })).toContain("Il compito è ancora da fare");
    expect(leftText({ place: { ...place, blockSeq: null }, minutes: 15, usedMinutes: 15 })).toBeNull();
  });

  it("la cosa riuscita viene solo da ciò che è registrato", () => {
    const s = (stepsDone: string[], ...attempts: LocalAttempt[]): LocalSession => ({ ...initial(STEPS), stepsDone, attempts });
    expect(wentWell(s([]))).toBe("Hai iniziato, ed è già un passo.");
    expect(wentWell(s(["mostro"]))).toBe("Hai letto l'esempio svolto.");
    expect(wentWell(s(["mostro", "insieme"], answered("insieme", "WRONG")))).toContain("lavorato sull'esercizio insieme");
    expect(wentWell(s(STEPS, answered("insieme", "CORRECT"), answered("provo", "WRONG")))).toBe("Hai risolto l'esercizio fatto insieme.");
    expect(wentWell(s(STEPS, answered("provo", "CORRECT", "ALONE")))).toContain("senza suggerimenti");
    expect(wentWell(s(STEPS, answered("provo", "CORRECT")))).toBe("Hai risolto l'esercizio finale.");
    expect(wentWell(s(STEPS, answered("provo", "NOT_ASSESSED")))).toBe("Hai dato una risposta anche all'esercizio finale.");
  });
});
