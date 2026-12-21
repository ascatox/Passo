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

export const WEEKDAYS = ["lunedì", "martedì", "mercoledì", "giovedì", "venerdì", "sabato", "domenica"];
const MONTHS = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre",
  "ottobre", "novembre", "dicembre"];

/** «martedì 15 dicembre 2026». Data di calendario, senza fuso: nessuna conversione d'orario. */
export function longDate(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  const weekday = (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7;
  return `${WEEKDAYS[weekday]} ${d} ${MONTHS[m - 1]} ${y}`;
}

/** Giorno precedente di una data ISO (regola «entro il giorno prima»). */
export function dayBefore(iso: string): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d - 1)).toISOString().slice(0, 10);
}

export function dueSentence(due: { kind: string; date?: string }): string {
  if (due.kind === "KNOWN" && due.date) return longDate(due.date);
  if (due.kind === "UNKNOWN") return "data da comunicare";
  return "nessuna scadenza";
}

/** Ripasso distribuito di una verifica (CR-002 IMP17): quanti giorni restano, oggi compreso. */
export function prepSentence(daysLeft: number | null | undefined): string | null {
  if (daysLeft == null) return null;
  if (daysLeft === 0) return "oggi c'è la verifica: solo un ripasso veloce";
  if (daysLeft === 1) return "ultimo giorno di ripasso";
  return `ripasso diviso su ${daysLeft} giorni, oggi compreso`;
}
