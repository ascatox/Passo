/** Logica di «Ripeti con Passo» senza React: ordine dei segmenti, correzioni locali, cosa si può confermare. */
import type { OralSegmentView, OralSessionView, OralSpan, OralTurnView } from "../../api/types";
import type { Segment } from "./recorder";

/** Un segmento registrato in questa pagina. L'audio vive solo qui, in memoria. */
export interface LocalSegment extends Segment { id: string; url: string }

export type UploadState = "waiting" | "uploading" | "sent" | "failed";

export interface Row {
  id: string;
  ord: number;
  local?: LocalSegment;
  server?: OralSegmentView;
}

/** Correzioni non ancora salvate, per segmento. Restano solo in memoria. */
export type Edits = Record<string, { text?: string; unresolved?: boolean }>;

export function rows(local: readonly LocalSegment[], turn: OralTurnView | null | undefined): Row[] {
  const byId = new Map<string, Row>();
  for (const s of turn?.segments ?? []) byId.set(s.id, { id: s.id, ord: s.ord, server: s });
  for (const l of local) byId.set(l.id, { ...byId.get(l.id), id: l.id, ord: l.ord, local: l });
  return [...byId.values()].sort((a, b) => a.ord - b.ord || a.id.localeCompare(b.id));
}

export const transcribing = (turn: OralTurnView | null | undefined): boolean =>
  !!turn?.segments.some((s) => s.state === "PENDING" || s.state === "RUNNING");

export const textOf = (s: OralSegmentView, edits: Edits): string => edits[s.id]?.text ?? s.text ?? "";
export const unresolvedOf = (s: OralSegmentView, edits: Edits): boolean => edits[s.id]?.unresolved ?? s.unresolved;

/** Le modifiche da mandare: solo ciò che è diverso da quello che il server ha. */
export function changes(turn: OralTurnView, edits: Edits): { id: string; text: string; unresolved: boolean }[] {
  return turn.segments
    .filter((s) => textOf(s, edits) !== (s.text ?? "") || unresolvedOf(s, edits) !== s.unresolved)
    .map((s) => ({ id: s.id, text: textOf(s, edits), unresolved: unresolvedOf(s, edits) }));
}

/** Gli intervalli incerti valgono solo per il testo così come l'ha scritto il motore. */
export const uncertainOf = (s: OralSegmentView, edits: Edits): OralSpan[] =>
  s.edited || textOf(s, edits) !== (s.text ?? "") ? [] : s.uncertain;

/** Da dove riascoltare per risentire un punto del testo (millisecondi nel segmento). */
export function startOf(s: OralSegmentView, at: number): number {
  return s.pieces.find((p) => at >= p.from && at < p.to)?.startMs ?? 0;
}

export type ConfirmBlock = "TRANSCRIBING" | "FAILED_PARTS" | "EMPTY" | null;

/** Perché non si può ancora confermare. `manual` è il testo scritto a mano per tutto il turno. */
export function confirmBlock(turn: OralTurnView | null | undefined, edits: Edits, manual: string): ConfirmBlock {
  const segments = turn?.segments ?? [];
  if (transcribing(turn)) return "TRANSCRIBING";
  if (!manual.trim()) {
    // Una parte non trascritta si può lasciare in sospeso («Non ho capito questo punto»): resta fuori.
    if (segments.some((s) => s.state === "FAILED" && !textOf(s, edits).trim() && !unresolvedOf(s, edits))) {
      return "FAILED_PARTS";
    }
    if (!segments.some((s) => textOf(s, edits).trim() && !unresolvedOf(s, edits))) return "EMPTY";
  }
  return null;
}

export const turnText = (turn: OralTurnView, edits: Edits = {}): string =>
  [...turn.segments].sort((a, b) => a.ord - b.ord).map((s) => textOf(s, edits).trim()).filter(Boolean).join(" ");

/** Testo scritto a mano per tutto il turno: un segmento senza audio. */
export const hasTurnManual = (turn: OralTurnView | null | undefined): boolean =>
  !!turn?.segments.some((s) => s.state === "MANUAL" && s.durationMs === 0);

/** Quanti segmenti audio ha registrato il dispositivo, anche se il server non li ha ricevuti tutti. */
export function recordedSegments(local: readonly LocalSegment[], turn: OralTurnView): number {
  return Math.max(local.length, turn.segments.filter((s) => s.durationMs > 0).length);
}

/** Il turno su cui si lavora: l'ultimo dello studente. */
export function currentTurn(view: OralSessionView | null, turnId: string | null): OralTurnView | null {
  return view?.turns.find((t) => t.id === turnId) ?? null;
}

export function lastStudentTurn(view: OralSessionView): OralTurnView | null {
  return [...view.turns].filter((t) => t.role === "STUDENT").sort((a, b) => a.ord - b.ord).pop() ?? null;
}

export function clock(ms: number): string {
  const s = Math.max(0, Math.round(ms / 1000));
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}
