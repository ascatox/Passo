// CR-001 · testi del pannello «Aggiungi»: date brevi, etichetta del pulsante di conferma, esito.
import type { CaptureItem, CaptureOutcome, CaptureView, Due } from "../api/types";

const WD = ["Lun", "Mar", "Mer", "Gio", "Ven", "Sab", "Dom"];
const MONTHS = ["gen", "feb", "mar", "apr", "mag", "giu", "lug", "ago", "set", "ott", "nov", "dic"];
const MONTHS_LONG = ["gennaio", "febbraio", "marzo", "aprile", "maggio", "giugno", "luglio", "agosto", "settembre",
  "ottobre", "novembre", "dicembre"];
const NUMBERS = ["nessuna", "una", "due", "tre", "quattro", "cinque", "sei", "sette", "otto", "nove", "dieci"];

function parts(iso: string): { y: number; m: number; d: number; wd: number } {
  const [y, m, d] = iso.split("-").map(Number);
  return { y, m, d, wd: (new Date(Date.UTC(y, m - 1, d)).getUTCDay() + 6) % 7 };
}

/** «Mar 15 dic»: giorno e data assoluta, sempre visibili prima di applicare. */
export function shortDay(iso: string): string {
  const p = parts(iso);
  return `${WD[p.wd]} ${p.d} ${MONTHS[p.m - 1]}`;
}

export function whenLabel(due: Due | null): string {
  if (!due) return "Data da chiarire";
  if (due.kind === "KNOWN") return shortDay(due.date);
  return due.kind === "UNKNOWN" ? "Data da comunicare" : "Senza scadenza";
}

/** «dal 15 al 17 dicembre» per uno spostamento. */
export function moveRange(before: Due | null, after: Due | null): string {
  if (before?.kind !== "KNOWN" || after?.kind !== "KNOWN") return `${whenLabel(before)} → ${whenLabel(after)}`;
  const a = parts(before.date);
  const b = parts(after.date);
  if (a.m === b.m && a.y === b.y) return `dal ${a.d} al ${b.d} ${MONTHS_LONG[b.m - 1]}`;
  return `dal ${a.d} ${MONTHS_LONG[a.m - 1]} al ${b.d} ${MONTHS_LONG[b.m - 1]}`;
}

/** Pagine ed esercizi essenziali: «pag. 801», «pp. 125–148». */
export function detail(it: Pick<CaptureItem, "pages" | "exercises" | "title">): string {
  const out: string[] = [];
  if (it.pages) out.push(it.pages.from === it.pages.to ? `pag. ${it.pages.from}` : `pp. ${it.pages.from}–${it.pages.to}`);
  if (it.exercises?.length && !(it.title ?? "").includes(it.exercises[0])) out.push(`es. ${it.exercises.join(", ")}`);
  return out.join(" · ");
}

const REASON: Record<string, string> = {
  DUE_UNKNOWN: "La data deve ancora essere comunicata",
  DUE_MISSING: "Manca la data",
  SUBJECT_MISSING: "Manca la materia",
  TITLE_MISSING: "Manca l'attività",
  KIND_MISSING: "Manca il tipo di attività",
  PAST_DATE: "La data è già passata",
  DATE_MISMATCH: "Giorno e data non coincidono",
  SIMILAR: "Forse è già in agenda",
  DATE_CONFLICT: "Due date diverse per la stessa verifica",
};

export function reasonText(it: CaptureItem): string {
  return it.reasons.map((r) => REASON[r] ?? r).join(" · ");
}

/** Modifica a un impegno già in agenda (spostamento o pagine collegate): mai selezionata da sola. */
export function isChange(it: CaptureItem): boolean {
  return it.action === "MOVE" || it.action === "LINK";
}

/** «pp. 125–148» */
export function pagesText(p: { from: number; to: number } | null | undefined): string {
  if (!p) return "nessuna pagina";
  return p.from === p.to ? `pag. ${p.from}` : `pp. ${p.from}–${p.to}`;
}

export function isNew(it: CaptureItem): boolean {
  return it.action === "CREATE" || it.action === "COMPLETE";
}

export function toClarify(it: CaptureItem): boolean {
  return it.action === "CREATE" && (it.state === "NEEDS_CLARIFICATION" || it.state === "QUESTION");
}

function nounFor(it: CaptureItem | undefined): string {
  if (!it) return "l'attività";
  if (it.kind === "EXAM") return it.oral ? "l'interrogazione" : "la verifica";
  if (it.kind === "HOMEWORK") return it.exercises?.length ? "gli esercizi" : "il compito";
  return "l'attività";
}

/** Testo del pulsante principale: indica tutte le operazioni («Aggiungi 2 e sposta 1»). null = nessun pulsante. */
export function confirmLabel(view: CaptureView, selected: Set<string>): string | null {
  const chosen = view.items.filter((i) => selected.has(i.id) && i.state === "READY");
  const adds = chosen.filter(isNew);
  const moves = chosen.filter((i) => i.action === "MOVE");
  const links = chosen.filter((i) => i.action === "LINK");
  const parts: string[] = [];
  if (adds.length) parts.push(`Aggiungi ${adds.length}`);
  if (moves.length) parts.push(`sposta ${moves.length}`);
  if (links.length) parts.push(`collega ${links.length}`);
  if (parts.length > 1) return parts.join(" e ").replace(/^./, (c) => c.toUpperCase());
  if (adds.length === 1) return `Aggiungi ${nounFor(adds[0])}`;
  if (adds.length > 1) return `Conferma e aggiungi ${adds.length} attività`;
  if (moves.length === 1) return "Conferma spostamento";
  if (moves.length > 1) return `Sposta ${moves.length} impegni`;
  if (links.length === 1) return "Collega le pagine";
  if (links.length > 1) return `Collega ${links.length} gruppi di pagine`;
  if (view.items.some(toClarify)) return "Conserva per dopo";
  return null;
}

/** «Ho trovato 3 attività. Le aggiungo all'agenda?» */
export function headline(view: CaptureView): string {
  const ready = view.items.filter((i) => i.state === "READY" && isNew(i)).length;
  const moves = view.items.filter((i) => i.state === "READY" && i.action === "MOVE").length;
  const links = view.items.filter((i) => i.state === "READY" && i.action === "LINK").length;
  const total = view.items.filter((i) => i.state !== "DUPLICATE" && !isChange(i)).length;
  if (!view.items.length) return "";
  if (view.items.every((i) => i.state === "DUPLICATE")) return "È già tutto in agenda.";
  if (links && !moves && !total) return "Sono pagine di studio, non compiti: le collego alla verifica?";
  if (moves && !total) return moves === 1 ? "Ecco lo spostamento. Lo confermo?" : "Ecco gli spostamenti.";
  if (ready === total && ready > 0) {
    return ready === 1 ? "Ho trovato un'attività. La aggiungo all'agenda?"
      : `Ho trovato ${NUMBERS[ready] ?? ready} attività. Le aggiungo all'agenda?`;
  }
  if (ready === 0) return "Ho trovato qualcosa, ma serve un chiarimento.";
  return `Ho trovato ${NUMBERS[total] ?? total} attività: ${NUMBERS[ready] ?? ready} ${ready === 1 ? "è pronta" : "sono pronte"}.`;
}

/** CR-002: «Ho aggiunto 3 attività alla tua agenda.» (null se non è entrato nulla di nuovo). */
export function addedSentence(o: CaptureOutcome): string | null {
  const added = o.created + o.completed;
  if (!added) return null;
  return added === 1 ? "Ho aggiunto 1 attività alla tua agenda." : `Ho aggiunto ${added} attività alla tua agenda.`;
}

/** «3 attività aggiunte · 1 spostata · 2 già presenti · 1 da chiarire» */
export function outcomeText(o: CaptureOutcome): string {
  const out: string[] = [];
  const added = o.created + o.completed;
  if (added) out.push(added === 1 ? "1 attività aggiunta" : `${added} attività aggiunte`);
  if (o.moved) out.push(o.moved === 1 ? "1 impegno spostato" : `${o.moved} impegni spostati`);
  if (o.linked) out.push(o.linked === 1 ? "pagine collegate a 1 verifica" : `pagine collegate a ${o.linked} verifiche`);
  if (o.duplicates) out.push(o.duplicates === 1 ? "1 già presente" : `${o.duplicates} già presenti`);
  if (o.deferred) out.push(`${o.deferred} da chiarire`);
  return out.join(" · ") || "Nessuna modifica all'agenda";
}

/** Testo vicino al pulsante quando alcune righe non entrano in agenda. */
export function deferredNote(view: CaptureView): string | null {
  const rows = view.items.filter(toClarify);
  if (!rows.length) return null;
  if (rows.length === 1) {
    const noun = nounFor(rows[0]);
    const plural = noun.startsWith("gli ");
    return `${noun.charAt(0).toUpperCase()}${noun.slice(1)} ${plural ? "resteranno" : "resterà"} in Da chiarire.`;
  }
  return `${rows.length} attività resteranno in Da chiarire.`;
}
