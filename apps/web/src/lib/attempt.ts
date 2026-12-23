import type { AnswerIssue, AttemptIn, AttemptView, Autonomy, HelpKind, Outcome } from "../api/types";
import { HELP_LABEL } from "./study";

export const OUTCOME_LABEL: Record<Outcome, string> = {
  CORRECT: "Giusta", PARTIAL: "Giusta in parte", WRONG: "Da rivedere", NOT_ASSESSED: "Non valutata",
};

/** Una risposta da sistemare non è un errore: si dice cosa manca, senza dire se il numero torna. */
export const ISSUE_TEXT: Record<AnswerIssue, string> = {
  NUMBER_UNREADABLE: "Non riesco a leggere il numero. Scrivi solo il risultato, per esempio «12 kg».",
  UNIT_MISSING: "Manca l'unità di misura. Aggiungila dopo il numero.",
  UNIT_UNKNOWN: "Non riconosco l'unità di misura. Controlla come l'hai scritta.",
  UNIT_INCOMPATIBLE: "Questa unità misura un'altra grandezza. Rileggi che cosa chiede l'esercizio.",
};

export const AUTONOMY_LABEL: Record<Exclude<Autonomy, "UNKNOWN">, string> = {
  ALONE: "Da solo", ALLOWED_TOOLS: "Con il formulario", WITH_HINT: "Con un suggerimento", GUIDED: "Passo dopo passo",
};

export function autonomyText(a: AttemptView): string {
  if (a.toClarify) return "da chiarire: le risposte non vanno d'accordo";
  if (a.autonomy === "UNKNOWN") return "non indicato";
  const who = [...new Set(a.usedHelps.map((h) => HELP_LABEL[h.kind as HelpKind].toLowerCase())),
    ...(a.helpedByPerson ? ["una persona"] : [])];
  return AUTONOMY_LABEL[a.autonomy].toLowerCase() + (who.length ? ` (${who.join(", ")})` : "");
}

/** Lo stato completo del tentativo già salvato, da rimandare con una modifica: niente si perde per strada. */
export function resend(a: AttemptView, change: Partial<AttemptIn>): AttemptIn {
  return {
    attemptId: a.id, ...(a.answer ? { answer: a.answer } : {}), autonomy: a.autonomy, tools: a.tools,
    usedHelps: a.usedHelps, helpedByPerson: a.helpedByPerson, timeZone: a.timeZone, ...change,
  };
}

export const deviceZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;
