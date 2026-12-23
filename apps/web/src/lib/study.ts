import type { AttemptIn, AttemptView, HelpKind, OpenedHelp, SessionEventIn, SessionNote, SessionView } from "../api/types";

/**
 * Stato della sessione sul dispositivo (B13, B14): lo stato ricevuto dal server più gli eventi ancora in coda.
 * Stesse regole di passo_core.domain.study (casi condivisi in packages/contracts/fixtures/study_replay.json),
 * senza il calcolo del tempo, che fa solo il server e non si mostra durante lo studio (RN02).
 */
export type LocalSession = Pick<SessionView,
  "state" | "currentStepId" | "stepsDone" | "openedHelps" | "visibleHelp" | "notes"> & { attempts?: LocalAttempt[] | null };

/** `pending`: salvato sul dispositivo, non ancora corretto dal server. */
export type LocalAttempt = AttemptView & { pending?: boolean };

/** Il dispositivo non conosce la soluzione: una risposta nuova resta «da controllare» finché non risponde il server.
 *  Se cambia solo il modo in cui ci si è arrivati, la correzione già ricevuta vale ancora. */
function saveAttempt(attempts: LocalAttempt[], a: AttemptIn, at: string): LocalAttempt[] {
  const old = attempts.find((x) => x.id === a.attemptId);
  const answer = a.answer?.trim() || null;
  const kept = old && old.answer === answer && !a.selfOutcome;
  const next: LocalAttempt = {
    id: a.attemptId, ordinal: old?.ordinal ?? attempts.length + 1, at: old?.at ?? at, timeZone: a.timeZone ?? "Europe/Rome",
    localDate: old?.localDate ?? at.slice(0, 10), contentVersion: old?.contentVersion ?? "", answer,
    outcome: a.selfOutcome ?? (kept ? old.outcome : "NOT_ASSESSED"),
    assessedBy: a.selfOutcome ? "SELF" : kept ? old.assessedBy : null, issue: kept ? old.issue : null,
    autonomy: a.autonomy ?? "UNKNOWN", toClarify: false, tools: a.tools ?? [], usedHelps: a.usedHelps ?? [],
    helpedByPerson: !!a.helpedByPerson, revisions: old?.revisions ?? 0,
    errorKind: kept ? old.errorKind : null, errorText: kept ? old.errorText : null,
    errorConfirmed: kept ? a.errorConfirmed ?? null : null,
    pending: a.selfOutcome ? false : kept ? old.pending : true,
  };
  return old ? attempts.map((x) => (x.id === old.id ? next : x)) : [...attempts, next];
}

export function initial(steps: string[]): LocalSession {
  return { state: "ACTIVE", currentStepId: steps[0] ?? null, stepsDone: [], openedHelps: [], visibleHelp: null,
    notes: [] };
}

const same = (h: OpenedHelp | null, stepId?: string, kind?: HelpKind) =>
  !!h && h.stepId === stepId && h.kind === kind;

/** Applica un evento. `ignored` vale true se l'evento non cambia nulla (es. passaggio non corrente). */
export function apply(steps: string[], s: LocalSession, e: SessionEventIn): { s: LocalSession; ignored: boolean } {
  if (e.type === "NOTE_SAVED" || e.type === "NOTE_DELETED") {
    if (!e.noteId) return { s, ignored: true };
    const others = s.notes.filter((n) => n.id !== e.noteId);
    const body = (e.body ?? "").trim();
    // Una nota salvata da un indizio con fonte resta legata alle fonti citate (come sul server, B19).
    const prev = s.notes.find((n) => n.id === e.noteId)?.sourceIds ?? [];
    const sourceIds = [...new Set([...prev, ...(e.sourceIds ?? [])])];
    const notes: SessionNote[] = e.type === "NOTE_DELETED" || !body || !e.noteKind ? others
      : [...others, { id: e.noteId, kind: e.noteKind, body, updatedAt: e.at, sourceIds }];
    return { s: { ...s, notes }, ignored: false };
  }
  if (e.type === "ATTEMPT_SAVED") {
    return e.attempt ? { s: { ...s, attempts: saveAttempt(s.attempts ?? [], e.attempt, e.at) }, ignored: false }
      : { s, ignored: true };
  }
  if (s.state === "COMPLETED") return { s, ignored: e.type !== "HEARTBEAT" };
  switch (e.type) {
    case "PAUSE":
      return s.state === "ACTIVE" ? { s: { ...s, state: "PAUSED" }, ignored: false } : { s, ignored: true };
    case "RESUME":
      return s.state === "PAUSED" ? { s: { ...s, state: "ACTIVE" }, ignored: false } : { s, ignored: true };
    case "HEARTBEAT":
      return { s, ignored: false };
    case "STEP_DONE": {
      if (s.state !== "ACTIVE" || !e.stepId || e.stepId !== s.currentStepId) return { s, ignored: true };
      const stepsDone = [...s.stepsDone, e.stepId];
      const last = stepsDone.length === steps.length;
      return { s: { ...s, stepsDone, visibleHelp: null, state: last ? "COMPLETED" : s.state,
        currentStepId: last ? null : steps[stepsDone.length] }, ignored: false };
    }
    case "HELP_OPENED": {
      if (s.state !== "ACTIVE" || !e.kind || e.stepId !== s.currentStepId) return { s, ignored: true };
      const h = { stepId: e.stepId, kind: e.kind };
      const openedHelps = s.openedHelps.some((x) => same(x, h.stepId, h.kind)) ? s.openedHelps : [...s.openedHelps, h];
      return { s: { ...s, openedHelps, visibleHelp: h }, ignored: false };
    }
    case "HELP_CLOSED":
      return same(s.visibleHelp, e.stepId, e.kind) ? { s: { ...s, visibleHelp: null }, ignored: false }
        : { s, ignored: true };
    case "FINISH":
      return { s: { ...s, state: "COMPLETED", currentStepId: null, visibleHelp: null }, ignored: false };
  }
}

export function fold(steps: string[], base: LocalSession, events: SessionEventIn[]): LocalSession {
  const ordered = [...events].sort((a, b) => (a.at < b.at ? -1 : a.at > b.at ? 1 : a.seq - b.seq));
  return ordered.reduce((s, e) => apply(steps, s, e).s, base);
}

export const HELP_LABEL: Record<HelpKind, string> = {
  REPHRASE: "Riformula",
  HINT: "Indizio",
  FORMULA: "Formula",
  EXAMPLE: "Esempio diverso",
  HUMAN: "Chiedi a una persona",
  AI_HINT: "Indizio dal tuo materiale",
};

export const HELP_ORDER: HelpKind[] = ["REPHRASE", "HINT", "FORMULA", "EXAMPLE", "HUMAN"];
