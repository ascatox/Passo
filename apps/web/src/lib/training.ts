import type { TrainingOffer, TrainingPlace } from "../api/types";
import { hhmm, minutesLabel } from "./plan";
import { GAP_S, type LocalSession } from "./study";

/** Fasi dell'allenamento 3-8-4 (CR-003 I10), come in passo_core.study.TRAINING_STEPS. */
export const TOGETHER = "insieme";
export const FINAL = "provo";

/** La sessione vista da una fase: solo le sue risposte e i suoi aiuti. */
export const ofPhase = (s: LocalSession, stepId: string): LocalSession => ({
  ...s, attempts: s.attempts?.filter((a) => a.stepId === stepId), openedHelps: s.openedHelps.filter((h) => h.stepId === stepId),
});

/** Secondi di allenamento fino ad adesso. In pausa non crescono, e nemmeno dopo un silenzio lungo. */
export function elapsed(s: LocalSession, now = Date.now()): number {
  const base = s.activeSeconds ?? 0;
  if (s.state !== "ACTIVE" || !s.lastEventAt) return base;
  const since = (now - Date.parse(s.lastEventAt)) / 1000;
  return base + (since > 0 && since <= GAP_S ? since : 0);
}

/** Dove sta l'allenamento, detto in modo che si capisca che il piano resta com'è. */
export function placeText(p: TrainingPlace, minutes: number): string {
  if (p.blockSeq === null) return `Sta nel tempo libero di oggi, per esempio alle ${hhmm(p.start)}. Il piano non cambia.`;
  return `Usa ${minutes} minuti del blocco «${p.blockLabel}» delle ${hhmm(p.start)}. `
    + `Ne restano ${p.leftMinutes} per il compito. Il piano non cambia.`;
}

/** Quanto resta al compito dopo l'allenamento, contando il tempo usato davvero. */
export function leftText(o: Pick<TrainingOffer, "place" | "usedMinutes" | "minutes">): string | null {
  if (!o.place || o.place.blockSeq === null) return null;
  const left = Math.max(0, o.minutes + o.place.leftMinutes - o.usedMinutes);
  return left > 0 ? `Del blocco «${o.place.blockLabel}» restano ${minutesLabel(left)} per il compito.`
    : `Il blocco «${o.place.blockLabel}» è finito. Il compito è ancora da fare: se vuoi, ripianifica.`;
}

/** Una cosa riuscita, presa da quello che è successo davvero. */
export function wentWell(s: LocalSession): string {
  const last = (stepId: string) => ofPhase(s, stepId).attempts?.at(-1);
  const final = last(FINAL);
  const together = last(TOGETHER);
  if (final?.outcome === "CORRECT") {
    return final.autonomy === "ALONE" || final.autonomy === "ALLOWED_TOOLS"
      ? "Hai risolto l'esercizio finale senza suggerimenti." : "Hai risolto l'esercizio finale.";
  }
  if (final?.outcome === "PARTIAL") return "Nell'esercizio finale il numero torna. Da sistemare c'è solo l'unità.";
  if (together?.outcome === "CORRECT") return "Hai risolto l'esercizio fatto insieme.";
  if (final) return "Hai dato una risposta anche all'esercizio finale.";
  if (s.stepsDone.includes(TOGETHER)) return "Hai letto l'esempio e lavorato sull'esercizio insieme.";
  if (s.stepsDone.length > 0) return "Hai letto l'esempio svolto.";
  return "Hai iniziato, ed è già un passo.";
}
