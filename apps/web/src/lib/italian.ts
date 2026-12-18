import type { DraftKind, TrialView } from "../api/types";

export const KIND_LABEL: Record<DraftKind, string> = {
  EXAM: "Verifica",
  HOMEWORK: "Compito",
  STUDY: "Studio",
  OTHER: "Altro",
};

const NUMBERS = ["Nessuna", "Una", "Due", "Tre", "Quattro", "Cinque", "Sei", "Sette", "Otto", "Nove", "Dieci"];

function n(count: number): string {
  return NUMBERS[count] ?? String(count);
}

/** «Una verifica confermata. Una consegna da chiarire.» */
export function closingSentence(s: TrialView["summary"], confirmedKinds: DraftKind[]): string {
  const parts: string[] = [];
  if (s.confirmed > 0) {
    const allExams = confirmedKinds.length > 0 && confirmedKinds.every((k) => k === "EXAM");
    const noun = allExams ? (s.confirmed === 1 ? "verifica" : "verifiche") : s.confirmed === 1 ? "consegna" : "consegne";
    parts.push(`${n(s.confirmed)} ${noun} ${s.confirmed === 1 ? "confermata" : "confermate"}.`);
  }
  if (s.deferred > 0) parts.push(`${n(s.deferred)} ${s.deferred === 1 ? "consegna" : "consegne"} da chiarire.`);
  if (s.discarded > 0) parts.push(`${n(s.discarded)} ${s.discarded === 1 ? "scartata" : "scartate"}.`);
  return parts.join(" ") || "Nessuna consegna registrata.";
}

export function foundSentence(count: number): string {
  if (count === 1) return "Ho trovato un'attività. Controlliamola insieme.";
  return `Ho trovato ${n(count).toLowerCase()} attività. Controlliamole insieme.`;
}

export function formatDate(iso: string): string {
  const [y, m, d] = iso.split("-");
  return `${d}/${m}/${y}`;
}
