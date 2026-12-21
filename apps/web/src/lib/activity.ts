// CR-002 I3.2 · inserimento manuale: tipi di attività, date rapide, valori del modulo e validazione.
import type { ActivityFields, ActivityVariant, Commitment, DraftKind, Due } from "../api/types";
import { todayIso } from "./plan";

export interface ActivityType {
  id: string;
  label: string;
  kind: DraftKind;
  variant: ActivityVariant | null;
}

/** I sei tipi che lo studente sceglie: ognuno è un kind del dominio, a volte con una precisazione. */
export const ACTIVITY_TYPES: ActivityType[] = [
  { id: "homework", label: "Compito", kind: "HOMEWORK", variant: null },
  { id: "written", label: "Verifica scritta", kind: "EXAM", variant: "WRITTEN" },
  { id: "oral", label: "Interrogazione", kind: "EXAM", variant: "ORAL" },
  { id: "study", label: "Studio", kind: "STUDY", variant: null },
  { id: "project", label: "Progetto o ricerca", kind: "HOMEWORK", variant: "PROJECT" },
  { id: "other", label: "Altra attività", kind: "OTHER", variant: null },
];

export function typeOf(kind: DraftKind, variant: ActivityVariant | null | undefined): ActivityType {
  return ACTIVITY_TYPES.find((t) => t.kind === kind && t.variant === (variant ?? null))
    ?? ACTIVITY_TYPES.find((t) => t.kind === kind && t.variant === (kind === "EXAM" ? "WRITTEN" : null))!;
}

/** «Interrogazione», «Verifica», «Progetto o ricerca»: come mostrare il tipo di un impegno. */
export function activityLabel(c: Pick<Commitment, "kind" | "variant">): string {
  if (c.kind === "EXAM" && !c.variant) return "Verifica";
  return typeOf(c.kind, c.variant).label;
}

export const SUBJECTS = ["Italiano", "Matematica", "Inglese", "Storia", "Geografia", "Scienze", "Fisica", "Chimica",
  "Latino", "Filosofia", "Arte", "Musica", "Tecnologia", "Educazione fisica", "Religione", "Informatica",
  "Francese", "Spagnolo", "Tedesco", "Educazione civica"];

function addDays(iso: string, n: number): string {
  const [y, m, d] = iso.split("-").map(Number);
  return new Date(Date.UTC(y, m - 1, d + n)).toISOString().slice(0, 10);
}

function weekday(iso: string): number {
  const [y, m, d] = iso.split("-").map(Number);
  return (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7; // 0 = lunedì
}

export type QuickDate = { id: string; label: string; date: string };

/** Domani, dopodomani e, se domani è sabato o domenica, il lunedì: il prossimo giorno di scuola certo. */
export function quickDates(today = todayIso()): QuickDate[] {
  const tomorrow = addDays(today, 1);
  const out: QuickDate[] = [
    { id: "tomorrow", label: "Domani", date: tomorrow },
    { id: "after", label: "Dopodomani", date: addDays(today, 2) },
  ];
  const wd = weekday(tomorrow);
  if (wd >= 5) out.push({ id: "school", label: "Lunedì", date: addDays(tomorrow, 7 - wd) });
  return out;
}

/** Valori del modulo come li scrive lo studente (testo), prima della conversione. */
export interface ActivityDraft {
  typeId: string;
  subject: string;
  title: string;
  dueMode: "" | "DATE" | "UNKNOWN" | "NONE";
  date: string;
  pagesFrom: string;
  pagesTo: string;
  exercises: string;
  topic: string;
  minutes: string;
  notes: string;
}

export const EMPTY_DRAFT: ActivityDraft = {
  typeId: "homework", subject: "", title: "", dueMode: "", date: "", pagesFrom: "", pagesTo: "", exercises: "",
  topic: "", minutes: "", notes: "",
};

export function draftOf(c: Commitment): ActivityDraft {
  return {
    typeId: typeOf(c.kind, c.variant).id,
    subject: c.subject,
    title: c.title,
    dueMode: c.due.kind === "KNOWN" ? "DATE" : c.due.kind,
    date: c.due.kind === "KNOWN" ? c.due.date : "",
    pagesFrom: c.pages ? String(c.pages.from) : "",
    pagesTo: c.pages && c.pages.to !== c.pages.from ? String(c.pages.to) : "",
    exercises: (c.exercises ?? []).join(", "),
    topic: c.topic ?? "",
    minutes: c.estimateMinutes ? String(c.estimateMinutes) : "",
    notes: c.notes ?? "",
  };
}

export function hasDetails(d: ActivityDraft): boolean {
  return !!(d.pagesFrom || d.exercises || d.topic || d.minutes || d.notes);
}

export type FieldErrors = Partial<Record<"subject" | "title" | "due" | "pages" | "minutes", string>>;

/** Converte e controlla. Errori in italiano semplice, uno per campo. */
export function toFields(d: ActivityDraft): { fields: ActivityFields | null; errors: FieldErrors } {
  const errors: FieldErrors = {};
  const t = ACTIVITY_TYPES.find((x) => x.id === d.typeId) ?? ACTIVITY_TYPES[0];
  if (!d.subject.trim()) errors.subject = "Scrivi la materia.";
  if (!d.title.trim()) errors.title = "Scrivi cosa devi fare.";
  let due: Due | null = null;
  if (d.dueMode === "DATE") {
    if (/^\d{4}-\d{2}-\d{2}$/.test(d.date)) due = { kind: "KNOWN", date: d.date };
    else errors.due = "Scegli il giorno.";
  } else if (d.dueMode === "UNKNOWN" || d.dueMode === "NONE") {
    due = { kind: d.dueMode };
  } else {
    errors.due = "Scegli quando: un giorno, «Data da comunicare» o «Senza scadenza».";
  }
  const from = d.pagesFrom.trim() ? Number(d.pagesFrom) : null;
  const to = d.pagesTo.trim() ? Number(d.pagesTo) : from;
  if ((from !== null && (!Number.isInteger(from) || from < 1)) || (to !== null && (!Number.isInteger(to) || to < 1))
    || (from === null && d.pagesTo.trim())) errors.pages = "Scrivi le pagine come numeri, per esempio 125 e 148.";
  else if (from !== null && to !== null && to < from) errors.pages = "L'ultima pagina viene prima della prima.";
  const minutes = d.minutes.trim() ? Number(d.minutes) : null;
  if (minutes !== null && (!Number.isInteger(minutes) || minutes < 5 || minutes > 600)) {
    errors.minutes = "Scrivi i minuti, da 5 a 600.";
  }
  if (Object.keys(errors).length || !due) return { fields: null, errors };
  const exercises = d.exercises.split(/[,;\s]+|\se\s/).map((x) => x.trim()).filter((x) => x && x !== "e");
  return {
    errors,
    fields: {
      kind: t.kind,
      variant: t.variant,
      subject: d.subject.trim(),
      title: d.title.trim(),
      due,
      pages: from !== null ? { from, to: to ?? from } : null,
      exercises: exercises.length ? exercises.slice(0, 50) : null,
      topic: d.topic.trim() || null,
      estimateMinutes: minutes,
      notes: d.notes.trim() || null,
    },
  };
}

/** «Matematica · Esercizi 31 e 32» */
export function shortName(f: Pick<ActivityFields, "subject" | "title">): string {
  return `${f.subject} · ${f.title}`;
}
