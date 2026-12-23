import type { AnswerIssue, AttemptIn, AttemptView, Autonomy, HelpKind, Outcome, SkillDecision } from "../api/types";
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
  // Una risposta diversa cancella la conferma: riguardava l'errore della risposta di prima.
  const confirmed = change.answer === undefined && a.errorConfirmed != null ? { errorConfirmed: a.errorConfirmed } : {};
  return {
    attemptId: a.id, ...(a.answer ? { answer: a.answer } : {}), autonomy: a.autonomy, tools: a.tools,
    usedHelps: a.usedHelps, helpedByPerson: a.helpedByPerson, timeZone: a.timeZone,
    ...(a.stepId ? { stepId: a.stepId } : {}), ...confirmed, ...change,
  };
}

export const deviceZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;

/** Titolo del prossimo passo. Il motivo arriva dal server, insieme alla regola. */
export const ACTION_TITLE: Record<SkillDecision["action"], string> = {
  CLARIFY: "Chiariamo l'ultima prova", INITIAL_CHECK: "Una breve prova iniziale", FIRST_EXERCISE: "Il primo esercizio",
  CHANGE_EXPLANATION: "Vediamolo in un altro modo", ANOTHER_EXAMPLE: "Un altro esempio", HINTS_CLOSED: "Ora con gli aiuti chiusi",
  ASK_HOW: "Come ci sei arrivato?", CHALLENGE: "Una sfida, se ti va", CHANGE_CONTEXT: "Una situazione diversa",
  BACK_TO_LEVEL: "Un esercizio al tuo livello", ANOTHER_DAY: "Una prova in un altro giorno",
};

/** «oggi», «domani» o la data. Il giorno è un suggerimento, non una scadenza. */
export function dayText(iso: string, today = new Date()): string {
  const d = new Date(`${iso}T12:00:00`);
  const t = new Date(today.getFullYear(), today.getMonth(), today.getDate(), 12);
  const n = Math.round((d.getTime() - t.getTime()) / 86_400_000);
  if (n <= 0) return "oggi";
  if (n === 1) return "domani";
  return d.toLocaleDateString("it-IT", { weekday: "long", day: "numeric", month: "long" });
}
