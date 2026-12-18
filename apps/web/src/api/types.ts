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

export interface BBox { x: number; y: number; w: number; h: number }

export interface Evidence { page_index: number; quote: string; bbox?: BBox | null }

export interface FieldSource {
  basis: Basis;
  evidence: Evidence[];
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
  sourceId: string | null;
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
  fields?: string[];
  currentVersion?: number;
  commitmentId?: string;
}

// --- Fase 2: identità, profilo, agenda ---------------------------------------------

export type TextSize = "NORMAL" | "LARGE" | "XLARGE";

export interface StudentProfile {
  id: string;
  alias: string;
  blockMinutes: number;
  breakMinutes: number;
  textSize: TextSize;
  showTimer: boolean;
  showProgress: boolean;
  version: number;
}

export interface Me {
  householdLabel: string;
  profiles: StudentProfile[];
}

export type AvailabilityKind = "AVAILABLE" | "UNAVAILABLE";

export interface AvailabilitySlot {
  weekday?: number | null;
  onDate?: string | null;
  start: string;
  end: string;
  kind: AvailabilityKind;
}

export interface AvailabilityView {
  profileId: string;
  version: number;
  slots: AvailabilitySlot[];
}

export interface Commitment {
  id: string;
  draftId: string;
  kind: DraftKind;
  subject: string;
  title: string;
  due: Due;
  pages: PageRange | null;
  exercises: string[] | null;
  createdAt: string;
  status: "ACTIVE" | "MERGED";
  version: number;
  profileId: string | null;
  sourceId: string | null;
}

export interface Preparation {
  deadline: string;
  rule: "DAY_BEFORE" | "CUSTOM";
  version: number;
}

export interface ConflictView {
  id: string;
  commitmentId: string;
  otherCommitmentId: string;
  field: "due";
  kept: Due;
  other: Due;
  otherSourceLabel: string | null;
  status: "OPEN" | "RESOLVED";
  resolution: "KEEP" | "OTHER" | null;
  createdAt: string;
  resolvedAt: string | null;
}

export interface AgendaItem {
  commitment: Commitment;
  sourceLabel: string | null;
  preparation: Preparation | null;
  similar: string[];
  openConflict: ConflictView | null;
}

export interface Agenda {
  items: AgendaItem[];
  toClarify: DraftView[];
  toConfirm: DraftView[];
}

export interface SameAsResult {
  kept: AgendaItem;
  conflict: ConflictView | null;
}

// --- Pianificazione (B11, B12) ---------------------------------------------------------

export interface TimeInterval { start: string; end: string }

export type BlockType = "WORK" | "BREAK" | "MARGIN" | "PINNED" | "UNAVAILABLE";
export type BlockState = "PENDING" | "IN_PROGRESS" | "DONE" | "SKIPPED";
export type OrderReason = "EARLIEST_DEADLINE" | "NO_DEADLINE" | "USER_ORDER";
export type PlanOrder = "AUTO" | "AS_GIVEN";
export type PlanIssueCode = "DEADLINE_CONFLICT" | "BREAK_NOT_PLACED" | "PINNED_CONFLICT" | "ACTUAL_OVERLAPS_PINNED";
export type PlanChangeType = "MOVED" | "SHORTENED" | "REMOVED" | "ADDED" | "BREAKS" | "BREAK_ABSORBED"
  | "MARGIN_CONSUMED";

export interface PlanItemInput { commitmentId: string; minutes: number; splittable: boolean }
export interface PinnedInput { label: string; start: string; end: string }

export interface PlanBlock {
  seq: number;
  start: string;
  end: string;
  minutes: number;
  type: BlockType;
  commitmentId: string | null;
  label: string | null;
  reason: OrderReason | null;
  deadline: string | null;
  state: BlockState;
  actualStart: string | null;
  actualEnd: string | null;
}

export interface PlanIssue {
  code: PlanIssueCode;
  commitmentId?: string | null;
  label?: string | null;
  minutes?: number | null;
  start?: string | null;
  end?: string | null;
}

export interface PlanCarry {
  commitmentId: string;
  label: string;
  minutes: number;
  deadline: string | null;
  suggestedDay: string | null;
}

export interface PlanChange {
  type: PlanChangeType;
  commitmentId?: string | null;
  label?: string | null;
  before: TimeInterval[];
  after: TimeInterval[];
  minutes?: number | null;
}

export interface PlanView {
  id: string;
  profileId: string;
  day: string;
  kind: "DAY" | "REPLAN";
  status: "PROPOSED" | "ACTIVE" | "SUPERSEDED" | "REJECTED";
  version: number;
  basedOnId: string | null;
  order: PlanOrder;
  items: PlanItemInput[];
  pinned: PinnedInput[];
  blocks: PlanBlock[];
  issues: PlanIssue[];
  carry: PlanCarry[];
  changes: PlanChange[];
  marginMinutes: number;
  marginConsumed: number;
  inputsHash: string;
  createdAt: string;
  decidedAt: string | null;
}

export interface PlanCandidate {
  commitmentId: string;
  kind: DraftKind;
  subject: string;
  title: string;
  due: Due;
  deadline: string | null;
  suggestedMinutes: number;
}

export interface PlanDay {
  profileId: string;
  day: string;
  availability: TimeInterval[];
  unavailable: TimeInterval[];
  blockMinutes: number;
  breakMinutes: number;
  active: PlanView | null;
  proposal: PlanView | null;
  candidates: PlanCandidate[];
}

// --- Studio (Fase 4: B13, B14, B17) ---

export type HelpKind = "REPHRASE" | "HINT" | "FORMULA" | "EXAMPLE" | "HUMAN";
export type SessionState = "ACTIVE" | "PAUSED" | "COMPLETED";
export type SessionEventType =
  | "PAUSE" | "RESUME" | "HEARTBEAT" | "STEP_DONE" | "HELP_OPENED" | "HELP_CLOSED" | "NOTE_SAVED" | "NOTE_DELETED"
  | "FINISH";
export type PauseReason = "USER" | "HIDDEN" | "RECOVERED";
export type NoteKind = "PRIVATE" | "QUESTION";

export interface StudyStep {
  id: string;
  title: string;
  prompt: string;
  helps: Partial<Record<HelpKind, string>>;
}

export interface ExerciseSummary { id: string; subject: string; topic: string; title: string; steps: number }

export interface Exercise {
  id: string;
  subject: string;
  topic: string;
  title: string;
  statement: string;
  steps: StudyStep[];
  contentVersion: string;
  reviewed: boolean;
}

export interface OpenedHelp { stepId: string; kind: HelpKind }

export interface SessionNote { id: string; kind: NoteKind; body: string; updatedAt: string }

export interface SessionView {
  id: string;
  profileId: string;
  exerciseId: string;
  planId: string | null;
  blockSeq: number | null;
  blockLabel: string | null;
  state: SessionState;
  currentStepId: string | null;
  stepsDone: string[];
  openedHelps: OpenedHelp[];
  visibleHelp: OpenedHelp | null;
  notes: SessionNote[];
  activeMinutes: number;
  startedAt: string;
  lastEventAt: string;
  completedAt: string | null;
  events: number;
}

export interface SessionEventIn {
  eventId: string;
  seq: number;
  type: SessionEventType;
  at: string;
  stepId?: string;
  kind?: HelpKind;
  reason?: PauseReason;
  noteId?: string;
  noteKind?: NoteKind;
  body?: string;
}

export interface SessionEventsResult { accepted: number; duplicates: number; ignored: number; session: SessionView }

export type SummaryAudience = "FAMILY" | "TUTOR";
export type SummaryItemKind = "DONE" | "REMAINING" | "HELPS" | "TIME" | "QUESTION" | "PRIVATE_NOTE";

export interface SummaryItem {
  id: string;
  kind: SummaryItemKind;
  label: string;
  text: string;
  defaultFor: SummaryAudience[];
}

export interface SummaryView {
  id: string;
  sessionId: string;
  audience: SummaryAudience;
  title: string;
  items: SummaryItem[];
  createdAt: string;
}
