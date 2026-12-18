// Tipi dell'API pubblica /v1 (vedi services/core/snapshots/openapi.json).
import type { ErrorCode } from "./errorCodes";

export type DraftKind = "EXAM" | "HOMEWORK" | "STUDY" | "OTHER";
export type Due = { kind: "KNOWN"; date: string; time?: string | null } | { kind: "UNKNOWN" } | { kind: "NONE" };
export type PageRange = { from: number; to: number };
export type Basis = "EVIDENCE" | "INFERENCE" | "MISSING";

export interface DraftFields {
  kind: DraftKind | null;
  subject: string | null;
  title: string | null;
  due: Due | null;
  pages: PageRange | null;
  exercises: string[] | null;
}

export type FieldName = keyof DraftFields;

export interface FieldSource {
  basis: Basis;
  evidence: { page_index: number; quote: string }[];
  inferenceNote?: string | null;
}

export interface DraftView {
  id: string;
  origin: "AI" | "MANUAL";
  status: "TO_CONFIRM" | "CONFIRMED" | "DISCARDED";
  deferred: boolean;
  toClarify: boolean;
  missingFields: FieldName[];
  version: number;
  slot: number | null;
  importId: string | null;
  trialId: string | null;
  fields: DraftFields;
  provenance: Partial<Record<FieldName, "AI" | "USER">>;
  sources: Partial<Record<FieldName, FieldSource>>;
  issues: string[];
  commitmentId: string | null;
  updatedAt: string;
}

export type ImportStatus = "QUEUED" | "RUNNING" | "READY" | "FAILED" | "CANCELLED";

export interface ImportView {
  id: string;
  caseId: string;
  status: ImportStatus;
  errorCode: ErrorCode | null;
  attempts: number;
  previousJobId: string | null;
  preexisting: boolean;
  overdue: boolean;
  deadlineAt: string;
  createdAt: string;
  drafts: DraftView[];
}

export interface CatalogItem {
  caseId: string;
  label: string;
  imageUrl: string;
  transcriptUrl: string;
  pages: number;
}

export type TrialMethod = "MANUAL" | "ASSISTED";

export interface TrialView {
  id: string;
  caseId: string;
  method: TrialMethod;
  mode: "REPLAY" | "MANUAL" | "LIVE";
  orderIndex: number;
  startedAt: string;
  endedAt: string | null;
  durationActiveMs: number | null;
  durationWallMs: number | null;
  corrections: number | null;
  omissions: number | null;
  invented: number | null;
  correctConfirmations: number | null;
  attempts: number;
  costEur: number | null;
  costKnown: boolean;
  unitCostEur: number | null;
  outcome: string | null;
  methodSwitched: boolean;
  transcriptOpened: boolean;
  preexistingResult: boolean;
  exclusionReason: string | null;
  summary: { confirmed: number; deferred: number; discarded: number };
}

export interface ConfirmResult {
  draft: DraftView;
  commitment: { id: string; title: string };
}

export interface Problem {
  status: number;
  code: ErrorCode;
  title: string;
  detail?: string;
  fields?: FieldName[];
  currentVersion?: number;
  commitmentId?: string;
}
