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
  origin: "AI" | "MANUAL" | "CAPTURE";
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
  currentRevision?: number; // CAPTURE_STALE (CR-001)
  commitmentId?: string;
  attemptsLeft?: number; // PIN_WRONG (Fase 7a)
  retryAfterMinutes?: number; // PIN_LOCKED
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
  hasPin?: boolean; // Fase 7a
}

export interface PinUnlocked {
  unlockedUntil: string;
}

export interface PinResetResult {
  deletedNotes: number;
}

export interface Me {
  householdLabel: string;
  profiles: StudentProfile[];
  /** Famiglia di prova: scritta «Simulazione», esempi e materiali sintetici. Una famiglia vera non li mostra. */
  synthetic: boolean;
}

/** Prima famiglia vera dell'adulto invitato (POST /v1/household). */
export interface HouseholdCreate {
  householdLabel: string;
  studentAlias: string;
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
  status: "ACTIVE" | "MERGED" | "DELETED";
  version: number;
  profileId: string | null;
  sourceId: string | null;
  sourceDeleted?: boolean;
  variant?: ActivityVariant | null;
  topic?: string | null;
  estimateMinutes?: number | null;
  notes?: string | null;
}

/** CR-002: verifica scritta o interrogazione (EXAM), progetto o ricerca (HOMEWORK). */
export type ActivityVariant = "WRITTEN" | "ORAL" | "PROJECT";

/** Corpo di POST e PUT /v1/commitments: inserimento manuale. */
export interface ActivityFields {
  kind: DraftKind;
  variant: ActivityVariant | null;
  subject: string;
  title: string;
  due: Due;
  pages: PageRange | null;
  exercises: string[] | null;
  topic: string | null;
  estimateMinutes: number | null;
  notes: string | null;
}

export interface Features {
  demo: boolean;
  /** Interpretazione del testo: fornitore reale, replay della demo o spenta (solo inserimento manuale). */
  capture: "LIVE" | "REPLAY" | "OFF";
  /** CR-004: «Ripeti con Passo». Assente o false: l'ingresso non compare. */
  oral?: boolean;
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

/** Piano UX I3: anteprima calcolata senza salvare nulla. */
export interface PlanPreview {
  profileId: string;
  day: string;
  items: PlanItemInput[];
  pinned: PinnedInput[];
  order: PlanOrder;
  blocks: PlanBlock[];
  issues: PlanIssue[];
  carry: PlanCarry[];
  marginMinutes: number;
  inputsHash: string;
}

export interface PlanCandidate {
  commitmentId: string;
  kind: DraftKind;
  subject: string;
  title: string;
  due: Due;
  deadline: string | null;
  suggestedMinutes: number;
  /** Verifiche: giorni di preparazione che restano, oggi compreso (0 = giorno della prova). */
  preparationDaysLeft?: number | null;
  version: number; // versione dell'impegno (I1: una scelta salvata vale solo per questa)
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

export type HelpKind = "REPHRASE" | "HINT" | "FORMULA" | "EXAMPLE" | "HUMAN" | "AI_HINT";
export type SessionState = "ACTIVE" | "PAUSED" | "COMPLETED";
export type SessionEventType =
  | "PAUSE" | "RESUME" | "HEARTBEAT" | "STEP_DONE" | "HELP_OPENED" | "HELP_CLOSED" | "NOTE_SAVED" | "NOTE_DELETED"
  | "FINISH" | "ATTEMPT_SAVED";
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
  skillId?: string | null;
}

/** Competenze e obiettivo (CR-003 I7). OPENED: esercizio già aperto, nessun giudizio su com'è andato. */
export interface Skill {
  id: string;
  version: number;
  subject: string;
  title: string;
  description: string;
  prerequisites: { id: string; title: string }[];
  /** Nullo: non c'è ancora un esercizio, quindi non si può scegliere come obiettivo. */
  exercise: ExerciseSummary | null;
  reviewed: boolean;
  status: "TO_TRY" | "OPENED" | "ATTEMPTED";
  /** Nullo: il server non può ancora proporre (migrazione 0017). */
  decision?: SkillDecision | null;
}

/** Prossimo passo (CR-003 I9): lo calcola il core con regole fisse, a ogni lettura. */
export interface SkillDecision {
  action: "CLARIFY" | "INITIAL_CHECK" | "FIRST_EXERCISE" | "CHANGE_EXPLANATION" | "ANOTHER_EXAMPLE" | "HINTS_CLOSED"
    | "ASK_HOW" | "CHALLENGE" | "CHANGE_CONTEXT" | "BACK_TO_LEVEL" | "ANOTHER_DAY";
  rule: number;
  reason: string;
  proposedOn: string;
  level: number;
  exercise: ExerciseSummary | null;
  basedOn: string[];
  policyVersion: string;
  sessionId: string | null;
  explanation: string | null;
  prerequisite: { skill: { id: string; title: string }; exercise: ExerciseSummary } | null;
  check: { question: number; total: number; started: boolean } | null;
}

export interface LearningView {
  profileId: string;
  catalogVersion: string;
  skills: Skill[];
  goal: { skillId: string; chosenAt: string } | null;
}

export interface OpenedHelp { stepId: string; kind: HelpKind }

export interface SessionNote { id: string; kind: NoteKind; body: string; updatedAt: string; sourceIds?: string[] }

export type AiHelpStatus = "OK" | "NO_SOURCE" | "UNAVAILABLE" | "INVALID" | "SOURCE_DELETED";
export interface AiHelpRef { requestId: string; stepId: string; status: AiHelpStatus }

export interface SessionView {
  id: string;
  profileId: string;
  exerciseId: string;
  training?: TrainingView | null; // CR-003 I10
  book?: Exercise | null; // Piano UX I4: percorso sul libro dai dati confermati, senza aiuti curati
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
  activeSeconds?: number; // assente nelle copie salvate prima di I10
  startedAt: string;
  lastEventAt: string;
  completedAt: string | null;
  events: number;
  sourceIds: string[];
  aiHelps: AiHelpRef[];
  /** null: il server non può ancora salvarli (migrazione 0016). Assente nelle copie salvate prima di I8. */
  attempts?: AttemptView[] | null;
  /** Cresce quando il server toglie dati derivati da una fonte eliminata: la copia in cache non vale più. */
  revision: number;
}

/** Tentativo (CR-003 I8): lo stesso attemptId rettifica, non aggiunge. La correzione la fa solo il server. */
export type Outcome = "CORRECT" | "PARTIAL" | "WRONG" | "NOT_ASSESSED";
export type AnswerIssue = "NUMBER_UNREADABLE" | "UNIT_MISSING" | "UNIT_UNKNOWN" | "UNIT_INCOMPATIBLE";
export type Autonomy = "ALONE" | "ALLOWED_TOOLS" | "WITH_HINT" | "GUIDED" | "UNKNOWN";

export interface AttemptIn {
  attemptId: string;
  answer?: string;
  /** Solo sul libro: lo dice lo studente, Passo non può verificarlo. */
  selfOutcome?: Exclude<Outcome, "NOT_ASSESSED">;
  autonomy?: Autonomy;
  tools?: "FORMULARY"[];
  usedHelps?: OpenedHelp[];
  helpedByPerson?: boolean;
  timeZone?: string;
  /** Lo studente conferma o esclude l'errore ipotizzato dal server. */
  errorConfirmed?: boolean;
  /** Solo negli allenamenti: la fase a cui risponde. */
  stepId?: string;
}

export interface AttemptView {
  id: string;
  ordinal: number;
  at: string;
  timeZone: string;
  localDate: string;
  contentVersion: string;
  answer: string | null;
  outcome: Outcome;
  assessedBy: "RUBRIC" | "SELF" | null;
  issue: AnswerIssue | null;
  autonomy: Autonomy;
  toClarify: boolean;
  tools: "FORMULARY"[];
  usedHelps: OpenedHelp[];
  helpedByPerson: boolean;
  revisions: number;
  errorKind?: string | null;
  errorText?: string | null;
  errorConfirmed?: boolean | null;
  stepId?: string | null;
}

export interface SkillHistory {
  profileId: string;
  skillId: string;
  counts: {
    assessed: number; correct: number; partial: number; wrong: number; autonomyKnown: number; correctAlone: number;
    correctWithTools: number; autonomyUnknown: number; notAssessed: number;
  };
  attempts: { sessionId: string; exerciseTitle: string; counted: boolean; challenge?: boolean; guided?: boolean; attempt: AttemptView }[];
  trainings?: { day: string; status: TrainingStatus; reason: string; minutes: number; exerciseTitle: string; sessionId: string | null }[];
}

/** Allenamento 3-8-4 dentro Oggi (CR-003 I10). Non scrive mai nel piano. */
export type TrainingStatus = "NONE" | "PROPOSED" | "POSTPONED" | "NO_TIME" | "STARTED" | "DONE";

export interface TrainingPlace {
  start: string;
  end: string;
  planId: string | null;
  blockSeq: number | null; // null: tempo libero nella disponibilità
  blockLabel: string | null;
  leftMinutes: number;
}

export interface TrainingOffer {
  day: string;
  status: TrainingStatus;
  skill: { id: string; title: string } | null;
  subject: string | null;
  minutes: number;
  exerciseId: string | null;
  reason: string | null;
  basedOn: string[];
  place: TrainingPlace | null;
  suggestedDay: string | null;
  sessionId: string | null;
  usedMinutes: number;
}

export interface TrainingView {
  skill: { id: string; title: string };
  reason: string;
  minutes: number;
  phases: { stepId: string; minutes: number; statement: string; question: string | null; worked: string[] }[];
  exercise: Exercise;
  explanation: string | null;
  place: TrainingPlace;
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
  sourceIds?: string[];
  attempt?: AttemptIn;
}

export interface SessionEventsResult {
  accepted: number;
  duplicates: number;
  ignored: number;
  rejected: number;
  session: SessionView;
}

export type SummaryAudience = "FAMILY" | "TUTOR";
export type SummaryItemKind = "DONE" | "REMAINING" | "HELPS" | "TIME" | "RESULT" | "QUESTION" | "PRIVATE_NOTE";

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

// --- Fonti (Fase 5: B15, B16, B19) ---

export type SourceMime = "image/png" | "image/jpeg" | "application/pdf";
export type TextOrigin = "DOCUMENT_TEXT" | "OCR" | "NONE";

export interface MaterialItem {
  materialId: string;
  label: string;
  subject: string | null;
  mime: SourceMime;
  pages: number;
  size: number;
  fileUrl: string;
}

export interface SourcePage { pageNumber: number; printedNumber: number | null; textOrigin: TextOrigin }

export interface SourceView {
  id: string;
  origin: "CATALOG" | "UPLOAD";
  status: "PENDING_UPLOAD" | "READY" | "REJECTED";
  label: string;
  subject: string | null;
  mime: SourceMime;
  pageCount: number;
  pages: SourcePage[];
  rejectCode: string | null;
  createdAt: string;
  readyAt: string | null;
  /** Fase 7b: documento vero (non del catalogo sintetico), che si cancella da solo a expiresAt. */
  real?: boolean;
  expiresAt?: string | null;
}

/** Fase 7b (D6): interruttore «Documenti veri» della famiglia. */
export interface DocumentsConsentView {
  status: "OFF" | "ON";
  noticeVersion: string;
  retentionDays: number;
  grantedAt: string | null;
  realSources: number;
  aiLive: boolean;
}

export interface DocumentsRevokeResult { sourcesDeleted: number }
export interface HouseholdEraseResult { rowsDeleted: number; sourcesDeleted: number }

export interface UploadTicket { source: SourceView; uploadUrl: string | null; expiresAt: string | null }

export interface PageLink {
  url: string;
  expiresAt: string;
  mime: SourceMime;
  pageNumber: number;
  printedNumber: number | null;
  textOrigin: TextOrigin;
  text: string | null;
}

export interface DeletionImpact {
  sourceId: string;
  label: string;
  pages: number;
  excerpts: number;
  draftsRemoved: number;
  commitmentsKept: number;
  importsCancelled: number;
  hintsRemoved: number;
  notesRemoved: number;
  summariesRemoved: number;
  sessionsUnlinked: number;
  oralQuotesRemoved?: number;
}

export interface SearchHit { sourceId: string; sourceLabel: string; pageNumber: number; printedNumber: number | null; text: string }
export interface SearchResult { query: string; searchedSources: number; hits: SearchHit[] }

export interface Citation {
  sourceId: string;
  sourceLabel: string;
  pageNumber: number;
  printedNumber: number | null;
  quote: string;
}

export type MissingReason = "NO_SOURCE_SELECTED" | "TEXT_NOT_AVAILABLE" | "PAGES_NOT_UPLOADED" | "NO_RELEVANT_EXCERPT";
export interface MissingItem { reason: MissingReason; printedPages: { from: number; to: number } | null }

export interface HelpResponse {
  requestId: string;
  stepId: string;
  curated: { kind: HelpKind; text: string; provenance: "PASSO_CURATED"; label: string };
  ai: { status: AiHelpStatus; text: string | null; citations: Citation[]; missing: MissingItem[] };
  actions: ("UPLOAD_PAGE" | "SHOW_CURATED" | "ASK_TUTOR" | "RETRY")[];
  createdAt: string;
}

// --- Fase 7a · formulario generato in bozza (B20, RF14, T06) ----------------------

export type FormularyStatus = "READY" | "NO_SOURCE" | "UNAVAILABLE" | "INVALID" | "SOURCE_DELETED";
export type FormularyEntryStatus = "PROPOSED" | "APPROVED" | "REJECTED";

export interface FormularySymbol {
  symbol: string;
  meaning: string;
  unit: string;
}

export interface FormularyEntry {
  id: string;
  name: string;
  formula: string;
  symbols: FormularySymbol[];
  citation: Citation;
  status: FormularyEntryStatus;
  edited: boolean;
  version: number;
}

export interface FormularyView {
  id: string;
  sessionId: string;
  requestId: string;
  status: FormularyStatus;
  entries: FormularyEntry[];
  missing: MissingItem[];
  dropped: number;
  createdAt: string;
}

// --- Acquisizione in linguaggio naturale (CR-001) ---------------------------------

export type CaptureState = "REVIEW" | "APPLIED" | "CANCELLED" | "NOTE";
export type CaptureAction = "CREATE" | "COMPLETE" | "MOVE" | "LINK";
export type CaptureItemState = "READY" | "NEEDS_CLARIFICATION" | "QUESTION" | "DUPLICATE";

export interface CaptureTarget {
  type: "DRAFT" | "COMMITMENT";
  id: string;
  version: number;
  kind: DraftKind | null;
  subject: string | null;
  title: string | null;
  due: Due | null;
  /** LINK: pagine già indicate sulla verifica, prima del collegamento. */
  pages?: PageRange | null;
}

export interface CaptureItem {
  id: string;
  action: CaptureAction;
  state: CaptureItemState;
  kind: DraftKind | null;
  oral: boolean | null;
  subject: string | null;
  title: string | null;
  due: Due | null;
  pages: PageRange | null;
  exercises: string[] | null;
  reasons: string[];
  provenance: Record<string, "INPUT" | "INFERENCE" | "USER">;
  quote: string | null;
  messageSeq: number | null;
  target: CaptureTarget | null;
  duplicateOf: string | null;
  selected: boolean;
}

export interface CaptureChoice { id: string; label: string; detail: string | null }

export interface CaptureQuestion {
  id: string;
  itemId: string | null;
  kind: "MOVE_TARGET" | "MOVE_CREATE" | "CORRECTION_TARGET" | "COMPLETE_TARGET" | "PAST_DATE" | "DATE_MISMATCH" |
    "SIMILAR" | "LINK_TARGET" | "DATE_CONFLICT";
  text: string;
  choices: CaptureChoice[];
}

/** Solo cosa è stato allegato e se si è letto: i file non vengono conservati (CR-002 I3.4). */
export interface CaptureAttachmentInfo {
  kind: "IMAGE" | "PDF";
  pages: number | null;
  status: "SENT" | "READ" | "UNREADABLE" | "REJECTED";
  errorCode: ErrorCode | null;
}

export interface CaptureMessage {
  seq: number;
  /** Vuoto se il messaggio è fatto solo di allegati. */
  text: string;
  sentAt: string;
  status: "PENDING" | "DONE" | "UNHANDLED" | "FAILED" | "SUPERSEDED";
  errorCode: ErrorCode | null;
  attachments: CaptureAttachmentInfo[];
}

export interface CaptureOutcome {
  created: number;
  completed: number;
  moved: number;
  /** Verifiche a cui sono state collegate pagine di studio. */
  linked?: number;
  duplicates: number;
  deferred: number;
  commitmentIds: string[];
}

export interface CaptureView {
  id: string;
  state: CaptureState;
  revision: number;
  referenceAt: string;
  items: CaptureItem[];
  question: CaptureQuestion | null;
  questionsLeft: number;
  notices: string[];
  messages: CaptureMessage[];
  selectedIds: string[];
  outcome: CaptureOutcome | null;
  appliedAt: string | null;
  updatedAt: string;
}

// --- CR-004 O1 · «Ripeti con Passo» (/v1/oral*) --------------------------------------------------

export interface OralConfig {
  stt: "LOCAL" | "REPLAY" | "REMOTE" | "OFF";
  destination: string | null;
  realVoiceBlocked: boolean;
  /** CR-004 O9: un adulto può scegliere un modello esterno in Profilo (serve la migrazione 0026). */
  remoteSettings?: boolean;
  /** CR-004 O8: memoria tra le prove, ripasso veloce, agenda e condivisione. */
  memory: boolean;
  modes: OralMode[];
  maxSegmentSeconds: number;
  maxSegmentBytes: number;
  retentionHours: number;
  keepDays: number;
  /** CR-004 O2: materiale e punti attesi (serve la migrazione 0020). */
  materials?: boolean;
  /** CR-004 O3: confronto con il materiale (serve la migrazione 0021). */
  compare?: boolean;
  /** CR-004 O4: riscontro, nuova prova ed esiti conservati (serve la migrazione 0022). */
  review?: boolean;
  /** CR-004 O7: mappa come strumento consentito (serve la migrazione 0024). */
  mapTool?: boolean;
}

export type OralMode = "LISTEN" | "COACH" | "ASK" | "QUICK";
export interface OralMemoryNote { conceptId: string; text: string }
export interface OralMemoryPoint {
  conceptId: string; title: string; subject: string; sessionId: string; why: string; due: string; dueNow: boolean;
}
export interface OralMemoryView { points: OralMemoryPoint[]; quickSubject: string | null; quick: string[] }
export interface OralReviewLink { commitmentId: string; day: string; minutes: number; title: string; existing: boolean }
export interface OralReviewPreview {
  sessionId: string; subject: string; title: string; day: string; minutes: number; maxMinutes: number;
  existing: { commitmentId: string; day: string; minutes: number } | null;
}
export type OralAudience = "FAMILY" | "TUTOR";
export interface OralShareDraft { sessionId: string; audience: OralAudience; conceptIds: string[]; days: number }
export interface OralShareSnapshot {
  subject: string; topic: string | null; day: string;
  items: { title: string; first: OralStatus; after: OralStatus | null; autonomy: Autonomy | null; pages: number[] }[];
}
export interface OralShare {
  id: string; sessionId: string; audience: OralAudience; createdAt: string; expiresAt: string;
  snapshot: OralShareSnapshot | null;
}
export interface OralQuizQuestion { turnId: string; conceptId: string | null; text: string; why: string; canSkip: boolean }
export interface OralQuiz { question: OralQuizQuestion | null; moveOn: string | null; finished: boolean }
export interface OralHint {
  id: string; turnId: string; conceptId: string; level: number; text: string; reveals: "CUE" | "PARTIAL" | "SOLUTION";
  opened: boolean; used: "YES" | "NO" | null;
}
export interface OralHintPoint { conceptId: string; label: string; levels: number }
export interface OralSpan { from: number; to: number }
export interface OralPiece { startMs: number; endMs: number; from: number; to: number }
export type OralSegmentState = "PENDING" | "RUNNING" | "DONE" | "FAILED" | "MANUAL";

export interface OralSegmentView {
  id: string;
  ord: number;
  startedMs: number;
  durationMs: number;
  state: OralSegmentState;
  errorCode: string | null;
  text: string | null;
  uncertain: OralSpan[];
  unresolved: boolean;
  edited: boolean;
  pieces: OralPiece[];
}

export interface OralTurnView {
  id: string;
  ord: number;
  role: "STUDENT" | "TUTOR";
  state: "OPEN" | "CLOSED" | "CONFIRMED";
  revision: number;
  confirmedRevision: number | null;
  correctsTurnId: string | null;
  /** CR-004 O3: turno su un solo punto. */
  conceptId?: string | null;
  /** La domanda a cui il turno risponde. */
  question?: string | null;
  /** CR-004 O5: la domanda del tutor a cui risponde; una domanda saltata non è un errore. */
  questionTurnId?: string | null;
  skipped?: boolean;
  segments: OralSegmentView[];
}

export interface OralSessionView {
  id: string;
  profileId: string;
  subject: string;
  topic: string | null;
  mode: OralMode;
  state: "OPEN" | "COMPLETED";
  planId: string | null;
  blockSeq: number | null;
  blockLabel: string | null;
  activeSeconds: number;
  revision: number;
  createdAt: string;
  expiresAt: string;
  keepUntil: string | null;
  textKept: boolean;
  /** CR-004 O5: assenti senza la migrazione 0023. */
  quiz?: OralQuiz | null;
  hints?: OralHint[];
  hintPoints?: OralHintPoint[];
  turns: OralTurnView[];
  /** Assente senza la migrazione 0020. */
  grid?: OralGrid | null;
  materials?: OralChosenSource[];
  pastedText?: string | null;
  compareReady?: boolean;
  compareBlocked?: "NO_SOURCE" | "NO_TEXT" | "GRID_NOT_CONFIRMED" | "GRID_STALE" | null;
  /** CR-004 O3: assente senza la migrazione 0021 o finché non c'è un confronto valido. */
  comparison?: OralComparison | null;
  /** CR-004 O4. */
  review?: OralReview | null;
  outcomes?: OralOutcome[];
  evidenceKept?: boolean;
  /** CR-004 O7: collegamenti della mappa sostenuti dalle fonti, strumenti consentiti usati. */
  mapLinks?: OralMapLink[];
  memoryNotes?: OralMemoryNote[];
  tools?: "MAPPA"[];
}

export interface OralMapLink { fromId: string; toId: string; names: string[] }

// --- CR-004 O4 · riscontro ----------------------------------------------------------------------

export interface OralReviewItem {
  conceptId: string; title: string; first: OralStatus; after: OralStatus | null; reason: string;
  help?: Autonomy | null;
}
export interface OralReview {
  headline: string; good: OralReviewItem[]; priorities: OralReviewItem[]; others: OralReviewItem[];
  contested: OralReviewItem[];
  next: { conceptId: string; questionText: string; reason: OralStatus } | null;
}
export interface OralOutcome {
  conceptId: string; title: string; first: OralStatus; after: OralStatus | null; contested: boolean;
  autonomy?: Autonomy | null;
  pages: { sourceId: string; label: string | null; pageNumber: number; printedNumber: number | null;
    available: boolean }[];
  createdAt: string;
}

// --- CR-004 O3 · confronto ----------------------------------------------------------------------

export type OralStatus = "EXPOSED" | "PARTIAL" | "CONTRAST" | "NOT_MENTIONED" | "TO_VERIFY";
export interface OralSourceQuote {
  sourceId: string; label: string | null; pageNumber: number; printedNumber: number | null; quote: string;
}
export interface OralResult {
  id: string; conceptId: string; title: string; status: OralStatus; reason: string; selfCorrected: boolean;
  turnId: string | null; studentQuotes: string[]; sourceQuotes: OralSourceQuote[]; missing: string[];
  autonomy?: Autonomy | null;
  /** CR-004 O4: risposta data ripetendo solo questo punto; contestazione. */
  followUp?: boolean; contested?: boolean; contestNote?: string | null;
}
export interface OralConflictOption extends OralSourceQuote { conceptId: string; title: string }
export interface OralConflict { kind: "REVERSED" | "DATE"; options: OralConflictOption[]; chosen: string | null }
export interface OralComparison {
  mode: "RULES" | "LIVE" | "REPLAY"; engineVersion: string; createdAt: string; outdated: boolean;
  results: OralResult[]; conflicts: OralConflict[];
}

// --- CR-004 O2 · materiale e punti attesi -------------------------------------------------------

export interface OralMaterialPage { pageNumber: number; printedNumber: number | null; hasText: boolean }
export interface OralMaterialSource {
  sourceId: string; label: string; subject: string | null; pages: OralMaterialPage[]; sameSubject: boolean;
}
export interface OralSuggestion {
  sourceId: string; pages: number[]; reason: "PLAN_SESSION" | "SAME_SUBJECT_LAST_USED" | "COMMITMENT_PAGES";
}
export interface OralMaterials { suggested: OralSuggestion[]; sources: OralMaterialSource[] }
export interface OralChosenSource { sourceId: string; label: string | null; pages: OralMaterialPage[]; available: boolean }
export interface OralRef {
  /** ID della fonte, oppure «pasted» per gli appunti incollati. */
  sourceId: string; label: string | null; pageNumber: number; printedNumber: number | null; quote: string | null;
  available: boolean;
}
export interface OralConcept {
  id: string; title: string; idea: string; excluded: boolean; edited: boolean;
  origin: "CURATED" | "RULES" | "STUDENT" | "MODEL"; refs: OralRef[];
}
export interface OralGrid {
  state: "NONE" | "DRAFT" | "CONFIRMED" | "STALE"; revision: number; reconfirm: boolean; concepts: OralConcept[];
}

// --- CR-004 O9 · trascrizione con un modello esterno (/v1/household/oral-stt) ---------------------------------------

export type SttProviderId = "OPENROUTER" | "OPENAI" | "GROQ";
export interface OralSttView {
  configured: boolean;
  provider: SttProviderId | null;
  model: string | null;
  keyLast4: string | null;
  updatedAt: string | null;
  needsKey: boolean;
  realVoiceBlocked: boolean;
  testProvider: boolean;
  providers: { id: SttProviderId; label: string; defaultModel: string; models: string[] }[];
}
