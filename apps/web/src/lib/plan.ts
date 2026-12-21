import type { PlanBlock, PlanCarry, PlanChange, PlanIssue, PlanView, TimeInterval } from "../api/types";
import { longDate } from "./italian";

/** «16:15» da «16:15:00». */
export const hhmm = (t: string): string => t.slice(0, 5);

export const span = (i: TimeInterval): string => `${hhmm(i.start)}–${hhmm(i.end)}`;

const spans = (ivs: TimeInterval[]): string => ivs.map(span).join(", ");

export function minutesLabel(m: number): string {
  return m === 1 ? "1 minuto" : `${m} minuti`;
}

/** Data locale del dispositivo, senza conversioni UTC. */
export function todayIso(now = new Date()): string {
  const p = (n: number) => String(n).padStart(2, "0");
  return `${now.getFullYear()}-${p(now.getMonth() + 1)}-${p(now.getDate())}`;
}

/** Ora locale arrotondata per difetto a 5 minuti, come la griglia del piano. */
export function nowHHMM(now = new Date()): string {
  const m = now.getHours() * 60 + now.getMinutes();
  const r = m - (m % 5);
  return `${String(Math.floor(r / 60)).padStart(2, "0")}:${String(r % 60).padStart(2, "0")}`;
}

export function blockTitle(b: PlanBlock): string {
  switch (b.type) {
    case "WORK": return b.label ?? "Attività";
    case "BREAK": return "Pausa";
    case "MARGIN": return "Margine";
    case "PINNED": return `${b.label ?? "Impegno"} (fissato)`;
    case "UNAVAILABLE": return "Non disponibile";
  }
}

/** Motivo dell'ordine (RF04). */
export function reasonText(b: PlanBlock): string | null {
  if (b.type !== "WORK" || !b.reason) return null;
  if (b.reason === "USER_ORDER") return "Ordine scelto da te";
  if (b.reason === "EARLIEST_DEADLINE" && b.deadline) return `Scade prima: entro ${longDate(b.deadline)}`;
  return "Senza scadenza: dopo le attività che scadono";
}

export const STATE_LABEL: Record<PlanBlock["state"], string> = {
  PENDING: "da fare",
  IN_PROGRESS: "in corso",
  DONE: "fatto",
  SKIPPED: "saltato",
};

/** «Cosa cambia» rispetto al piano attivo (RF05). */
export function changeText(c: PlanChange): string {
  const label = c.label ?? "Attività";
  const m = c.minutes ?? 0;
  switch (c.type) {
    case "MOVED": return `${label}: da ${spans(c.before)} a ${spans(c.after)}.`;
    case "SHORTENED": return `${label}: ${spans(c.after)}, ${minutesLabel(m)} in meno oggi.`;
    case "REMOVED": return `${label}: oggi non c'è più spazio (${minutesLabel(m)}).`;
    case "ADDED": return `${label}: aggiunta ${spans(c.after)}.`;
    case "BREAKS": return `Pause: ${spans(c.after) || "nessuna"} (prima ${spans(c.before) || "nessuna"}).`;
    case "BREAK_ABSORBED": return `La pausa delle ${spans(c.before)} coincide con un momento non disponibile.`;
    case "MARGIN_CONSUMED": return `Margine di fine giornata usato: ${minutesLabel(m)}.`;
  }
}

/** Lavoro residuo: mai spostato da solo, solo una proposta entro la scadenza. */
export function carryText(c: PlanCarry): string {
  const head = `${c.label}: ${minutesLabel(c.minutes)} da recuperare.`;
  if (c.suggestedDay) return `${head} Proposta: ${longDate(c.suggestedDay)}.`;
  if (c.deadline) return `${head} Non c'è tempo libero entro la scadenza (${longDate(c.deadline)}).`;
  return `${head} Nessun giorno libero nelle prossime due settimane.`;
}

/** Conflitti. Le scadenze del lavoro residuo sono già spiegate da carryText. */
export function issueText(i: PlanIssue, carried: Set<string>): string | null {
  const label = i.label ?? "Attività";
  switch (i.code) {
    case "DEADLINE_CONFLICT":
      return i.commitmentId && carried.has(i.commitmentId) ? null : `${label}: la scadenza è già passata.`;
    case "BREAK_NOT_PLACED": return `Non c'è spazio per una pausa di ${minutesLabel(i.minutes ?? 0)}.`;
    case "PINNED_CONFLICT": return `${label} (fissato) cade in un momento non disponibile.`;
    case "ACTUAL_OVERLAPS_PINNED": return `${label} è finita dopo l'inizio di un blocco fissato.`;
  }
}

/** Ordine delle attività in una proposta: come compaiono nel piano, poi quelle rimaste fuori. */
export function itemOrder(blocks: PlanBlock[], ids: string[]): string[] {
  const seen: string[] = [];
  for (const b of blocks) if (b.type === "WORK" && b.commitmentId && !seen.includes(b.commitmentId)) seen.push(b.commitmentId);
  return [...seen, ...ids.filter((id) => !seen.includes(id))];
}

/** Sposta un elemento di una posizione; restituisce una nuova lista. */
export function move<T>(list: T[], index: number, delta: -1 | 1): T[] {
  const j = index + delta;
  if (j < 0 || j >= list.length) return list;
  const out = [...list];
  [out[index], out[j]] = [out[j], out[index]];
  return out;
}

/** Piano UX I3: in breve, il primo compito, quanto dura tutto con le pause e a che ora si finisce. */
export interface PlanSummary {
  first: PlanBlock | null;
  minutes: number;
  start: string | null;
  end: string | null;
  tasks: number;
}

export function summary(blocks: PlanBlock[]): PlanSummary {
  const work = blocks.filter((b) => b.type === "WORK");
  if (work.length === 0) return { first: null, minutes: 0, start: null, end: null, tasks: 0 };
  const first = work[0];
  const last = work[work.length - 1];
  // Dal primo all'ultimo blocco di lavoro: pause comprese, margine e fissati esclusi.
  const minutes = blocks.filter((b) => (b.type === "WORK" || b.type === "BREAK") && b.start >= first.start && b.end <= last.end)
    .reduce((n, b) => n + b.minutes, 0);
  return { first, minutes, start: hhmm(first.start), end: hhmm(last.end), tasks: new Set(work.map((b) => b.commitmentId)).size };
}

export function durationLabel(m: number): string {
  if (m < 60) return minutesLabel(m);
  const h = Math.floor(m / 60);
  const r = m % 60;
  return `${h === 1 ? "1 ora" : `${h} ore`}${r ? ` e ${minutesLabel(r)}` : ""}`;
}

/** Piano UX I5: lo stato di ogni compito, non dei singoli blocchi (un compito diviso conta una volta). */
export interface TaskStatus { done: string[]; open: string[]; skipped: string[]; postponed: string[]; total: number }

export function taskStatus(plan: PlanView): TaskStatus {
  const byTask = new Map<string, { label: string; states: PlanBlock["state"][] }>();
  for (const b of plan.blocks) {
    if (b.type !== "WORK") continue;
    const id = b.commitmentId ?? b.label ?? String(b.seq);
    const t = byTask.get(id) ?? { label: b.label ?? "Attività", states: [] };
    t.states.push(b.state);
    byTask.set(id, t);
  }
  const out: TaskStatus = { done: [], open: [], skipped: [], postponed: [], total: byTask.size };
  for (const t of byTask.values()) {
    if (t.states.every((x) => x === "DONE")) out.done.push(t.label);
    else if (t.states.some((x) => x === "PENDING" || x === "IN_PROGRESS")) out.open.push(t.label);
    else out.skipped.push(t.label);
  }
  // Rinviati: lavoro che oggi non sta nel piano (lavoro residuo), proposto per un altro giorno.
  out.postponed = plan.carry.map((c) => c.label).filter((l) => !out.open.includes(l));
  return out;
}

