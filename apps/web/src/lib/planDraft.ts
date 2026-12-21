// Piano UX I1 · «Posso interrompermi senza perdere le scelte». Le scelte del piano in preparazione (attività incluse,
// minuti, divisibilità, blocchi fissati) restano nella memoria della scheda quando si cambia schermata, come le
// modifiche delle bozze (draftStash). Una chiave per utente, profilo e giorno: il profilo appartiene a una sola
// famiglia, quindi famiglie diverse non condividono mai una bozza. Alla rilettura valgono solo le scelte di impegni
// ancora pianificabili e con la stessa versione; le altre si scartano e si segnalano.
// Si cancella dopo un piano accettato, con «Ricomincia» e all'uscita dall'account.
import type { PlanCandidate } from "../api/types";
import type { StashStorage } from "./draftStash";

const PREFIX = "passo.planDraft.";

export interface PlanChoice { include: boolean; minutes: number; splittable: boolean }
export interface PlanPin { label: string; start: string; end: string }

export interface PlanDraft {
  choices: Record<string, PlanChoice & { version: number; label: string }>;
  pinned: PlanPin[];
  editing: boolean;
}

export interface Restored {
  choices: Record<string, PlanChoice>;
  pinned: PlanPin[];
  editing: boolean;
  /** Attività le cui scelte non valgono più: cambiate o non più da pianificare. */
  dropped: string[];
  /** C'era una bozza salvata per questo giorno. */
  found: boolean;
}

function storage(s?: StashStorage): StashStorage {
  return s ?? sessionStorage;
}

export const planDraftKey = (userId: string, profileId: string, day: string): string =>
  `${PREFIX}${userId}.${profileId}.${day}`;

export function defaultChoice(c: PlanCandidate, known?: { minutes: number; splittable: boolean }): PlanChoice {
  return { include: true, minutes: known?.minutes ?? c.suggestedMinutes, splittable: known?.splittable ?? true };
}

export function savePlanDraft(key: string, draft: PlanDraft, s?: StashStorage): void {
  try {
    storage(s).setItem(key, JSON.stringify(draft));
  } catch {
    // Memoria piena o non disponibile: le scelte valgono finché la schermata resta aperta, come prima.
  }
}

export function loadPlanDraft(key: string, s?: StashStorage): PlanDraft | null {
  try {
    const raw = storage(s).getItem(key);
    if (!raw) return null;
    const d = JSON.parse(raw) as Partial<PlanDraft>;
    return { choices: d.choices ?? {}, pinned: Array.isArray(d.pinned) ? d.pinned : [], editing: !!d.editing };
  } catch {
    return null;
  }
}

export function clearPlanDraft(key: string, s?: StashStorage): void {
  try {
    storage(s).removeItem(key);
  } catch {
    /* niente da fare */
  }
}

/** All'uscita dall'account: nessuna scelta di piano resta sul dispositivo. */
export function clearAllPlanDrafts(s?: StashStorage): void {
  try {
    const st = storage(s);
    const keys: string[] = [];
    for (let i = 0; i < st.length; i++) {
      const k = st.key(i);
      if (k?.startsWith(PREFIX)) keys.push(k);
    }
    keys.forEach((k) => st.removeItem(k));
  } catch {
    /* niente da fare */
  }
}

/** Unisce la bozza salvata ai candidati appena letti dal server. */
export function restore(
  draft: PlanDraft | null,
  candidates: PlanCandidate[],
  fallback: (c: PlanCandidate) => PlanChoice,
): Restored {
  const byId = new Map(candidates.map((c) => [c.commitmentId, c]));
  const choices: Record<string, PlanChoice> = {};
  for (const c of candidates) {
    const saved = draft?.choices[c.commitmentId];
    choices[c.commitmentId] = saved && saved.version === c.version
      ? { include: saved.include, minutes: saved.minutes, splittable: saved.splittable }
      : fallback(c);
  }
  const dropped = Object.entries(draft?.choices ?? {})
    .filter(([id, saved]) => byId.get(id)?.version !== saved.version)
    .map(([, saved]) => saved.label);
  return { choices, pinned: draft?.pinned ?? [], editing: draft?.editing ?? false, dropped, found: !!draft };
}

/** Dal formato della schermata al formato salvato, con la versione di ogni impegno. */
export function toDraft(
  choices: Record<string, PlanChoice>,
  candidates: PlanCandidate[],
  pinned: PlanPin[],
  editing: boolean,
): PlanDraft {
  const out: PlanDraft["choices"] = {};
  for (const c of candidates) {
    const ch = choices[c.commitmentId];
    if (ch) out[c.commitmentId] = { ...ch, version: c.version, label: c.subject };
  }
  return { choices: out, pinned, editing };
}

export function droppedText(labels: string[]): string {
  if (labels.length === 0) return "";
  const list = [...new Set(labels)].join(", ");
  return labels.length === 1
    ? `Ho ripreso le tue scelte, tranne ${list}: è cambiata o non è più da pianificare.`
    : `Ho ripreso le tue scelte, tranne ${list}: sono cambiate o non sono più da pianificare.`;
}
